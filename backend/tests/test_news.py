import threading
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import httpx2 as httpx
import pandas as pd
import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.data.news_sources import (
    Article,
    FinnhubClient,
    GdeltClient,
    GdeltDay,
    NewsDataError,
    NewsSourceDown,
)
from app.data.provider import MarketDataProvider
from app.db.base import Base
from app.db.models import GdeltDaily, NewsSync
from app.db.session import get_db, make_engine
from app.deps import get_finnhub, get_gdelt, get_news_service, get_provider, get_scorer
from app.ml.sentiment import KeywordScorer, SentimentScorer
from app.services import news as news_module
from app.services.news import NewsService, article_feature_date, gdelt_query
from tests.conftest import TODAY
from tests.fakes import FakeFinnhub, FakeGdelt

NOW = datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=22)  # UTC


def et(y, m, d, hh, mm=0):
    """A New York wall-clock time (EDT, UTC-4 in October) as an aware UTC datetime."""
    return datetime(y, m, d, hh + 4, mm, tzinfo=UTC)


def art(symbol_url, when, headline="Apple shares surge on record sales"):
    return Article(published_at=when, headline=headline, source="Test", url=symbol_url)


@pytest.fixture
def engine(tmp_path):
    """A database file, as in the app: a page's refreshes run in threads with sessions of their
    own, and the suite's usual in-memory database has one connection for all of them."""
    engine = make_engine(f"sqlite:///{tmp_path / 'news.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """Stands in for the suite's `db`, also under `client`."""
    with Session(engine, autoflush=False, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def gdelt():
    return FakeGdelt()


@pytest.fixture
def finnhub():
    return FakeFinnhub(
        {
            "AAPL": [
                art("u1", et(2026, 10, 15, 10), "Apple shares surge on record sales"),
                art(
                    "u2", et(2026, 10, 16, 17), "Apple faces EU probe, stock falls"
                ),  # Fri after close
            ],
            "crypto": [
                art("c1", datetime(2026, 10, 16, 23, tzinfo=UTC), "Bitcoin rally extends"),
                art("c2", datetime(2026, 10, 16, 12, tzinfo=UTC), "Dogecoin memes again"),
            ],
        }
    )


@pytest.fixture
def service(db, provider, gdelt, finnhub):
    return NewsService(db, provider, gdelt, finnhub, KeywordScorer(), now=lambda: NOW)


@pytest.mark.parametrize(
    ("symbol", "name", "expected"),
    [
        ("AAPL", "Apple Inc.", '"Apple" sourcelang:english'),
        ("NVDA", "NVIDIA Corporation", '"NVIDIA" sourcelang:english'),
        ("META", "Meta Platforms, Inc.", '"Meta Platforms" sourcelang:english'),
        ("V", "Visa Inc.", '"Visa Inc" sourcelang:english'),
        ("BTC-USD", None, '"Bitcoin" sourcelang:english'),
        ("VOO", "Vanguard S&P 500 ETF", '"S&P 500" sourcelang:english'),
    ],
)
def test_gdelt_query(symbol, name, expected):
    assert gdelt_query(symbol, name) == expected


def test_article_feature_date_respects_early_close():
    # 2026-11-27 (day after Thanksgiving) closes at 13:00 ET; 14:00 ET news is after the close.
    after_early_close = datetime(2026, 11, 27, 19, 0, tzinfo=UTC)  # 14:00 EST
    assert article_feature_date(after_early_close, every_day=False) == date(2026, 11, 28)


def test_article_feature_date_respects_us_close():
    assert article_feature_date(et(2026, 10, 15, 15, 59), every_day=False) == date(2026, 10, 15)
    assert article_feature_date(et(2026, 10, 15, 16, 0), every_day=False) == date(2026, 10, 16)
    # Crypto bars close at 00:00 UTC, so the UTC date is used as is.
    late = datetime(2026, 10, 15, 23, 30, tzinfo=UTC)
    assert article_feature_date(late, every_day=True) == date(2026, 10, 15)


def test_sync_scores_dedupes_and_is_incremental(service, gdelt, finnhub, db):
    service.sync("AAPL", date(2026, 10, 1))
    service.sync("AAPL", date(2026, 10, 1))  # within TTLs: no new calls
    assert len(gdelt.calls) == 1
    assert len(finnhub.calls) == 1

    summary = service.summary("AAPL")
    by_url = {a.url: a for a in summary.articles}
    assert set(by_url) == {"u1", "u2"}
    assert by_url["u1"].positive > by_url["u1"].negative
    assert by_url["u2"].negative > by_url["u2"].positive


def test_a_failed_source_is_a_warning_on_the_page(service, gdelt):
    gdelt.fail = True
    summary = service.summary("AAPL")
    assert summary.warnings and "GDELT" in summary.warnings[0]
    assert [a.url for a in summary.articles]  # Finnhub data still returned
    with pytest.raises(NewsDataError):
        service.sync("AAPL", date(2026, 9, 1))  # background sync surfaces the error


def test_crypto_news_respects_ttl(service, finnhub):
    service.sync("BTC-USD", date(2026, 9, 1))
    service.sync("BTC-USD", date(2026, 9, 1))
    assert [c for c in finnhub.calls if c[0] == "crypto"] == [("crypto", date.min, date.min)]


def test_crypto_news_filters_by_coin(service):
    service.sync("BTC-USD", date(2026, 10, 1))
    urls = [a.url for a in service.summary("BTC-USD").articles]
    assert urls == ["c1"]


def test_daily_features_never_use_post_close_news(service):
    service.sync("AAPL", date(2026, 10, 1))
    index = pd.DatetimeIndex(pd.bdate_range("2026-10-12", "2026-10-19"))  # Mon..Mon
    f = service.daily_features("AAPL", index)

    # Thursday 10:00 ET positive headline counts on Thursday.
    assert f.loc["2026-10-15", "finbert_score"] > 0
    # Friday 17:00 ET negative headline is after the close: it belongs to Monday, not Friday.
    assert f.loc["2026-10-16", "has_finbert"] == 0
    assert f.loc["2026-10-19", "finbert_score"] < 0

    # GDELT UTC day d is only usable from the next trading day for stocks.
    # FakeGdelt tone = weekday of the UTC day: Wed (2) shows up on Thu.
    assert f.loc["2026-10-15", "gdelt_tone"] == 2.0
    # Friday's UTC day (4) is only usable from Monday. (Data ends on "today", a Friday,
    # so the weekend days that would also map to Monday do not exist yet.)
    assert f.loc["2026-10-16", "gdelt_tone"] == 3.0
    assert f.loc["2026-10-19", "gdelt_tone"] == 4.0


def test_crypto_daily_features_use_same_utc_day(service):
    service.sync("BTC-USD", date(2026, 10, 1))
    index = pd.DatetimeIndex(pd.date_range("2026-10-12", "2026-10-16"))
    f = service.daily_features("BTC-USD", index)
    assert f.loc["2026-10-15", "gdelt_tone"] == 3.0  # Thursday's own UTC day
    assert f.loc["2026-10-16", "finbert_score"] > 0


def _news_as_of_now(
    db: Session = Depends(get_db),
    provider: MarketDataProvider = Depends(get_provider),
    gdelt: GdeltClient = Depends(get_gdelt),
    finnhub: FinnhubClient | None = Depends(get_finnhub),
    scorer: SentimentScorer | None = Depends(get_scorer),
) -> NewsService:
    """`get_news_service` with its clock on the fixtures' NOW. The fixture headlines are dated
    2026-10-15/16 and the endpoint reads the 30 days before "now": on the real clock they
    drop out of the window a month later and the list comes back empty (ISSUE-062)."""
    return NewsService(db, provider, gdelt, finnhub, scorer, now=lambda: NOW)


def test_news_endpoint(client, gdelt, finnhub):
    client.app.dependency_overrides[get_news_service] = _news_as_of_now
    client.app.dependency_overrides[get_gdelt] = lambda: gdelt
    client.app.dependency_overrides[get_finnhub] = lambda: finnhub
    client.app.dependency_overrides[get_scorer] = lambda: KeywordScorer()
    body = client.get("/api/news/aapl").json()
    assert body["symbol"] == "AAPL"
    assert body["finnhub_enabled"] is True
    assert {"headline", "positive", "negative"} <= set(body["articles"][0])

    client.app.dependency_overrides[get_finnhub] = lambda: None
    assert client.get("/api/news/MSFT").json()["finnhub_enabled"] is False


def test_gdelt_client_retries_rate_limit_and_parses():
    responses = iter(
        [
            httpx.Response(429, text="Please limit requests"),
            httpx.Response(
                200,
                json={"timeline": [{"data": [{"date": "20261015T000000Z", "value": 1.5}]}]},
            ),
        ]
        * 2
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda req: next(responses)))
    sleeps = []
    client = GdeltClient(http=http, sleep=sleeps.append, clock=lambda: 1e9)
    days = client.daily("x", date(2026, 10, 15), date(2026, 10, 15))
    assert days[0].tone == 1.5
    assert 10 in sleeps  # backed off after the 429


def test_gdelt_client_gives_up_with_clear_error():
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(429)))
    client = GdeltClient(http=http, sleep=lambda s: None, clock=lambda: 1e9)
    with pytest.raises(NewsDataError, match="rate limit"):
        client.daily("x", date(2026, 10, 15), date(2026, 10, 15))


def test_finnhub_key_sent_as_header_not_url():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=[])

    client = FinnhubClient("secret-key", http=None)
    client.http = httpx.Client(
        transport=httpx.MockTransport(handler), headers={"X-Finnhub-Token": "secret-key"}
    )
    client.company_news("AAPL", date(2026, 1, 1), date(2026, 1, 10))
    assert "secret-key" not in str(seen[0].url)
    assert seen[0].headers["X-Finnhub-Token"] == "secret-key"


def test_gdelt_sub_daily_points_are_aggregated_per_day():
    from app.data.news_sources import _daily

    tone = _daily(
        [
            {"date": "20261015T000000Z", "value": 1.0},
            {"date": "20261015T120000Z", "value": 3.0},
            {"date": "20261016T000000Z", "value": -2.0},
        ],
        "timelinetone",
    )
    assert tone[date(2026, 10, 15)]["value"] == 2.0
    vol = _daily(
        [
            {"date": "20261015T000000Z", "value": 5, "norm": 100},
            {"date": "20261015T060000Z", "value": 7, "norm": 300},
        ],
        "timelinevolraw",
    )
    assert vol[date(2026, 10, 15)] == {"value": 12, "norm": 400}


def test_short_gdelt_syncs_request_at_least_eight_days(service, gdelt):
    service.sync("AAPL", TODAY - timedelta(days=2))
    _, start, end = gdelt.calls[0]
    assert (end - start).days >= 8


def test_finbert_coverage_mask_separates_no_data_from_no_articles(service):
    service.sync("AAPL", date(2026, 10, 1))
    index = pd.DatetimeIndex(pd.bdate_range("2026-09-28", "2026-10-16"))
    f = service.daily_features("AAPL", index)
    assert f.loc["2026-09-30", "finbert_covered"] == 0  # before collection started
    assert f.loc["2026-10-14", "finbert_covered"] == 1  # covered, even with no articles
    assert f.loc["2026-10-14", "has_finbert"] == 0


def test_crypto_coverage_spans_the_whole_feed_and_keeps_gaps(service, db, finnhub):
    from app.db.models import NewsSync

    service.sync("BTC-USD", date(2026, 9, 1))
    # Oldest item in the whole feed (c2, a Dogecoin story) sets the start, not the match.
    assert db.get(NewsSync, "BTC-USD").finnhub_from == date(2026, 10, 16)
    index = pd.DatetimeIndex(pd.date_range("2026-10-10", "2026-10-16"))
    f = service.daily_features("BTC-USD", index)
    assert f.loc["2026-10-15", "finbert_covered"] == 0
    assert f.loc["2026-10-16", "finbert_covered"] == 1


def test_gdelt_query_change_purges_old_rows(service, gdelt, db):
    from app.db.models import GdeltDaily, NewsSync

    service.sync("XRP-USD", date(2026, 10, 1))
    state = db.get(NewsSync, "XRP-USD")
    state.query = '"Ripple" sourcelang:english'  # simulate a row from the old query
    db.execute(GdeltDaily.__table__.update().values(query=state.query))
    db.commit()
    service.sync("XRP-USD", date(2026, 10, 1))
    queries = {r.query for r in db.query(GdeltDaily).filter_by(symbol="XRP-USD")}
    assert queries == {db.get(NewsSync, "XRP-USD").query}
    assert "Ripple Labs" in db.get(NewsSync, "XRP-USD").query


def test_gdelt_first_seen_is_kept_on_refetch(service, gdelt, db):
    from app.db.models import GdeltDaily

    service.sync("AAPL", date(2026, 10, 1))
    first = {r.date: r.first_seen_at for r in db.query(GdeltDaily).filter_by(symbol="AAPL")}
    later = NOW + timedelta(hours=7)
    service.now = lambda: later
    service.sync("AAPL", date(2026, 10, 1))  # GDELT TTL expired: refetches recent days
    db.expire_all()
    again = {r.date: r.first_seen_at for r in db.query(GdeltDaily).filter_by(symbol="AAPL")}
    assert all(again[d] == first[d] for d in first)


# --- opening a page does not wait for a source (ISSUE-135) -------------------------------------


class SlowGdelt(FakeGdelt):
    """Answers (or fails) only when the test lets it, like GDELT holding a request."""

    def __init__(self, error: Exception | None = None) -> None:
        super().__init__()
        self.error = error
        self.asked = threading.Event()
        self.answer = threading.Event()

    def daily(self, query, start, end, attempts=4):
        self.asked.set()
        assert self.answer.wait(30)
        days = super().daily(query, start, end, attempts)
        if self.error is not None:
            raise self.error
        return days


@pytest.fixture
def open_page(engine, provider):
    """`open_page(gdelt, now=, symbol=, first_wait=)`: one page opening on its own session."""

    def opening(gdelt, now=NOW, symbol="AAPL", first_wait=0.05, finnhub=None):
        scorer = KeywordScorer() if finnhub is not None else None
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            return NewsService(
                db, provider, gdelt, finnhub, scorer, now=lambda: now, first_wait=first_wait
            ).summary(symbol)

    return opening


def wait_for_refreshes(gdelt) -> None:
    for job in list(news_module._refreshes(gdelt).running.values()):
        assert job.wait(30)


def test_first_visit_waits_a_bounded_time_and_the_answer_is_there_next_time(open_page):
    gdelt = SlowGdelt()
    first = open_page(gdelt)
    assert first.days == [] and first.articles == []
    assert first.warnings == ["GDELT: still being fetched"] and first.refreshing
    second = open_page(gdelt)  # joins the running refresh instead of asking again
    assert second.refreshing and second.days == []
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    third = open_page(gdelt)
    assert len(gdelt.calls) == 1
    assert third.days and third.warnings == [] and not third.refreshing


def test_first_visit_shows_an_answer_that_comes_within_the_wait(open_page):
    summary = open_page(FakeGdelt(), first_wait=30)
    assert summary.days and summary.warnings == [] and not summary.refreshing


def test_stored_data_is_returned_without_waiting_while_it_is_refreshed(open_page):
    gdelt = SlowGdelt()
    gdelt.answer.set()
    stored = open_page(gdelt, first_wait=30).days
    gdelt.answer.clear()
    gdelt.asked.clear()
    later = NOW + timedelta(hours=7)  # past the 6 hours
    # `first_wait` is far longer than the test: it plays no part with something to show.
    summary = open_page(gdelt, now=later, first_wait=3600)
    assert gdelt.asked.wait(30) and not gdelt.answer.is_set()
    assert summary.days == stored[1:]  # it is the next day: the 30 days moved by one
    assert summary.warnings == ["GDELT: still being fetched"] and summary.refreshing
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    assert open_page(gdelt, now=later).warnings == []
    assert len(gdelt.calls) == 2


def test_a_failure_is_remembered_for_an_hour(open_page):
    gdelt = FakeGdelt()
    stored = open_page(gdelt, first_wait=30).days
    gdelt.fail = True
    failed_at = NOW + timedelta(hours=7)
    open_page(gdelt, now=failed_at)
    wait_for_refreshes(gdelt)
    assert len(gdelt.calls) == 2
    for minutes in (0, 1, 59):
        summary = open_page(gdelt, now=failed_at + timedelta(minutes=minutes), first_wait=3600)
        assert summary.warnings == ["GDELT: GDELT rate limit: try again in a minute"]
        assert not summary.refreshing
        assert summary.days == stored[1:]  # the next day, without a newest one
    assert len(gdelt.calls) == 2  # not asked again
    gdelt.fail = False
    retry = failed_at + timedelta(minutes=60)
    open_page(gdelt, now=retry)
    wait_for_refreshes(gdelt)
    assert len(gdelt.calls) == 3
    assert open_page(gdelt, now=retry).warnings == []


def test_a_failed_first_visit_does_not_wait_again(open_page):
    gdelt = FakeGdelt()
    gdelt.fail = True
    first = open_page(gdelt, first_wait=30)
    again = open_page(gdelt, first_wait=3600)  # would hang if it waited
    assert first.warnings == again.warnings == ["GDELT: GDELT rate limit: try again in a minute"]
    assert again.days == [] and again.articles == []  # nothing is made up
    assert len(gdelt.calls) == 1


def test_a_source_that_is_down_is_not_asked_about_other_symbols(open_page):
    gdelt = SlowGdelt(NewsSourceDown("GDELT rate limit: try again in a minute"))
    open_page(gdelt, symbol="AAPL")
    open_page(gdelt, symbol="MSFT")  # waits for its turn behind the first
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    assert len(gdelt.calls) == 1
    summary = open_page(gdelt, symbol="NVDA", now=NOW + timedelta(minutes=9), first_wait=3600)
    assert summary.warnings == ["GDELT: GDELT rate limit: try again in a minute"]
    assert len(gdelt.calls) == 1
    # After the pause another symbol may try; the one that failed still waits out its hour.
    gdelt.error = None
    later = NOW + timedelta(minutes=10)
    assert open_page(gdelt, symbol="NVDA", now=later, first_wait=30).days
    assert open_page(gdelt, symbol="AAPL", now=later, first_wait=3600).days == []
    assert len(gdelt.calls) == 2


def test_an_error_about_one_symbol_does_not_hold_the_others_back(open_page):
    gdelt = SlowGdelt(NewsDataError("GDELT error 200: The specified phrase is too short"))
    gdelt.answer.set()
    open_page(gdelt, symbol="AAPL", first_wait=30)
    gdelt.error = None
    assert open_page(gdelt, symbol="MSFT", first_wait=30).days


def test_headlines_do_not_wait_for_gdelt_and_neither_wipes_the_other(open_page, finnhub):
    gdelt = SlowGdelt()
    open_page(gdelt, finnhub=finnhub)
    news_module._refreshes(gdelt).running.get(("Finnhub", "AAPL"), _Done).wait(30)
    summary = open_page(gdelt, finnhub=finnhub, first_wait=3600)
    assert {a.url for a in summary.articles} == {"u1", "u2"}
    assert summary.warnings == ["GDELT: still being fetched"]
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    summary = open_page(gdelt, finnhub=finnhub)
    assert summary.days and summary.articles and summary.warnings == []
    assert len(finnhub.calls) == 1 and len(gdelt.calls) == 1


class _Done:
    """A refresh that has already finished."""

    @staticmethod
    def wait(timeout: float) -> bool:
        return True


def test_gdelt_interval_runs_from_the_end_of_the_answer(monkeypatch):
    """GDELT held the first request for 19 seconds; the next one, sent at once, was dropped."""
    now = [1000.0]

    def handler(_: httpx.Request) -> httpx.Response:
        now[0] += 19.0
        return httpx.Response(200, json={"timeline": []})

    sleeps = []
    monkeypatch.setattr(GdeltClient, "_last_request", 0.0)
    client = GdeltClient(
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=sleeps.append,
        clock=lambda: now[0],
    )
    client.daily("x", date(2026, 10, 8), date(2026, 10, 16))
    assert sleeps == [GdeltClient.MIN_INTERVAL]


@pytest.mark.parametrize(
    ("status", "text", "down"),
    [
        (429, "Please limit requests", True),
        (503, "busy", True),
        (200, "The specified phrase is too short.", False),
        (404, "no", False),
    ],
)
def test_gdelt_errors_say_whether_the_source_itself_is_down(status, text, down):
    http = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(status, text=text))
    )
    client = GdeltClient(http=http, sleep=lambda s: None, clock=lambda: 1e9)
    with pytest.raises(NewsDataError) as caught:
        client.daily("x", date(2026, 10, 8), date(2026, 10, 16), attempts=1)
    assert isinstance(caught.value, NewsSourceDown) is down
    assert caught.value.partial == ()


# --- the tone came and the volume did not -------------------------------------------------------


def test_gdelt_error_on_the_volume_carries_the_tones():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.params["mode"] == "timelinevolraw":
            return httpx.Response(429, text="Please limit requests")
        points = [{"date": f"202610{d}T000000Z", "value": v} for d, v in ((16, -0.5), (15, 1.5))]
        return httpx.Response(200, json={"timeline": [{"data": points}]})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GdeltClient(http=http, sleep=lambda s: None, clock=lambda: 1e9)
    with pytest.raises(NewsSourceDown) as caught:
        client.daily("x", date(2026, 10, 8), date(2026, 10, 16), attempts=2)
    assert caught.value.partial == [
        GdeltDay(date(2026, 10, 15), 1.5, None, None),
        GdeltDay(date(2026, 10, 16), -0.5, None, None),
    ]


class ToneOnlyGdelt(FakeGdelt):
    """While `tone_only`, the volume request fails. Tones are `shift` above the usual ones."""

    def __init__(self) -> None:
        super().__init__()
        self.tone_only = True
        self.shift = 0.0

    def daily(self, query, start, end, attempts=4):
        days = [replace(d, tone=d.tone + self.shift) for d in super().daily(query, start, end)]
        if not self.tone_only:
            return days
        error = NewsSourceDown("GDELT rate limit: try again in a minute")
        error.partial = [replace(d, volume=None, volume_norm=None) for d in days]
        raise error


def gdelt_rows(engine, symbol="AAPL") -> dict[date, GdeltDaily]:
    with Session(engine, expire_on_commit=False) as db:
        return {r.date: r for r in db.query(GdeltDaily).filter_by(symbol=symbol)}


def test_tones_without_volumes_are_shown_but_not_taken_for_a_finished_fetch(open_page, engine):
    gdelt = ToneOnlyGdelt()
    first = open_page(gdelt, first_wait=30)
    assert first.days and all(d["volume"] is None for d in first.days)
    assert [d["tone"] for d in first.days] == [float(d["date"].weekday()) for d in first.days]
    assert first.warnings == ["GDELT: GDELT rate limit: try again in a minute"]
    assert not first.refreshing
    with Session(engine) as db:
        state = db.get(NewsSync, "AAPL")
        assert (state.gdelt_from, state.gdelt_synced_at) == (None, None)
    open_page(gdelt, now=NOW + timedelta(minutes=59))
    assert len(gdelt.calls) == 1  # the failure is remembered

    gdelt.tone_only = False
    later = NOW + timedelta(hours=1)
    open_page(gdelt, now=later)
    wait_for_refreshes(gdelt)
    done = open_page(gdelt, now=later)
    assert done.warnings == [] and not done.refreshing
    assert [d["date"] for d in done.days] == [d["date"] for d in first.days]
    assert all(d["volume"] is not None for d in done.days)
    assert gdelt.calls[0] == gdelt.calls[1]  # the whole range again, not its last days
    # No backtest may take a volume for known before it was.
    assert {r.first_seen_at for r in gdelt_rows(engine).values()} == {later}


def test_tones_without_volumes_never_wipe_a_stored_volume(open_page, engine):
    gdelt = ToneOnlyGdelt()
    gdelt.tone_only = False
    open_page(gdelt, first_wait=30)
    before = gdelt_rows(engine)
    gdelt.tone_only, gdelt.shift = True, 0.25
    failed_at = NOW + timedelta(days=12)  # longer than the 8 days every refresh covers
    open_page(gdelt, now=failed_at)
    wait_for_refreshes(gdelt)
    after = gdelt_rows(engine)
    last = max(before)
    assert after[last].tone == before[last].tone + 0.25  # revised by GDELT
    for d, row in before.items():
        assert (after[d].volume, after[d].volume_norm) == (row.volume, row.volume_norm)
        assert after[d].first_seen_at == row.first_seen_at
    new = [row for d, row in after.items() if d > last]
    assert len(new) == 12 and all(r.volume is None and r.tone is not None for r in new)

    # The next refresh starts at the last whole day, not at the last tone.
    gdelt.tone_only = False
    open_page(gdelt, now=failed_at + timedelta(hours=1))
    wait_for_refreshes(gdelt)
    assert gdelt.calls[-1][1] == last
    assert all(r.volume is not None for r in gdelt_rows(engine).values())


def test_a_day_with_a_tone_only_is_no_day_without_articles_to_a_model(
    db, provider, open_page, engine
):
    """Its volume is not known, and a feature of 0 would say that nobody wrote anything."""
    index = pd.DatetimeIndex(pd.bdate_range("2026-10-12", "2026-10-16"))
    gdelt = ToneOnlyGdelt()
    service = NewsService(db, provider, gdelt, None, None, now=lambda: NOW)
    nothing = service.daily_features("AAPL", index)
    open_page(gdelt, first_wait=30)
    assert gdelt_rows(engine)
    pd.testing.assert_frame_equal(service.daily_features("AAPL", index), nothing)
    assert (nothing["has_gdelt"] == 0).all()

    gdelt.tone_only = False
    service.sync("AAPL", date(2026, 10, 1))
    whole = service.daily_features("AAPL", index)
    assert (whole["has_gdelt"] == 1).all() and (whole["gdelt_volume"] > 0).all()


def test_collection_still_fails_when_only_the_tones_came(db, provider, engine):
    service = NewsService(db, provider, ToneOnlyGdelt(), None, None, now=lambda: NOW)
    with pytest.raises(NewsSourceDown):
        service.sync("AAPL", date(2026, 10, 1))
    assert gdelt_rows(engine)


def test_tones_of_a_changed_query_replace_the_old_rows(db, provider, engine):
    gdelt = ToneOnlyGdelt()
    gdelt.tone_only = False
    service = NewsService(db, provider, gdelt, None, None, now=lambda: NOW)
    service.sync("XRP-USD", date(2026, 9, 1))
    db.get(NewsSync, "XRP-USD").query = '"Ripple" sourcelang:english'
    db.execute(GdeltDaily.__table__.update().values(query='"Ripple" sourcelang:english'))
    db.commit()
    gdelt.tone_only = True
    with pytest.raises(NewsSourceDown):
        service.sync("XRP-USD", date(2026, 10, 1))
    rows = gdelt_rows(engine, "XRP-USD").values()
    with Session(engine) as fresh:
        state = fresh.get(NewsSync, "XRP-USD")
        assert "Ripple Labs" in state.query
        assert (state.gdelt_from, state.gdelt_synced_at) == (None, None)
        # No volume of the old question beside a tone of the new one.
        assert {(r.query, r.volume) for r in rows} == {(state.query, None)}


# --- `refreshing` on the wire: the screen asks again only while it is true ----------------------


@pytest.fixture
def news_api(client):
    """`get(gdelt, now=)`: the endpoint's JSON, with a first visit that hardly waits."""

    def get(gdelt, now=NOW):
        def service(
            db: Session = Depends(get_db), provider: MarketDataProvider = Depends(get_provider)
        ) -> NewsService:
            return NewsService(db, provider, gdelt, None, None, now=lambda: now, first_wait=0.05)

        client.app.dependency_overrides[get_news_service] = service
        res = client.get("/api/news/AAPL")
        assert res.status_code == 200
        return res.json()

    return get


def test_the_endpoint_says_while_news_is_being_fetched(news_api):
    gdelt = SlowGdelt()
    body = news_api(gdelt)
    assert body["refreshing"] is True and body["days"] == []
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    body = news_api(gdelt)
    assert body["refreshing"] is False and body["days"] and body["warnings"] == []


def test_the_endpoint_is_not_refreshing_while_a_failure_holds_it_back(news_api):
    gdelt = SlowGdelt(NewsSourceDown("GDELT rate limit: try again in a minute"))
    assert news_api(gdelt)["refreshing"] is True
    gdelt.answer.set()
    wait_for_refreshes(gdelt)
    for minutes in (0, 1, 30, 59):
        body = news_api(gdelt, now=NOW + timedelta(minutes=minutes))
        assert body["refreshing"] is False
        assert body["warnings"] == ["GDELT: GDELT rate limit: try again in a minute"]
    assert len(gdelt.calls) == 1
