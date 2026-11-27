"""`GET /api/coach/stress`: past crashes applied to today's holdings (plan M-B).

Synthetic tickers (AAA/CCC) and catalog ETFs only. The FakeProvider's own random walks start in
2015, so the index, Bitcoin and USD/KRW series the scenarios need are replaced here by
piecewise-linear synthetic closes with known peak/trough ratios. Every service clock is pinned
to `TODAY` (`tests/clocks.py`).
"""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.data.fake_provider import FakeProvider
from app.data.provider import Bar, Quote
from app.db.models import AssetType, Side, Transaction
from app.learn.model import BANNED_PATTERN, GRADE_PATTERN
from app.strategy import stress as engine
from app.strategy.stress import BTC_USD, NDX, SP500

from .clocks import pin_service_clocks
from .conftest import TODAY
from .test_coach_api import put_policy
from .test_portfolio_api import buy, krw_trade

D = date.fromisoformat


def knots(points: dict[str, float], *, every_day: bool = False) -> dict[date, float]:
    """Linear interpolation between dated values; weekdays only unless `every_day`."""
    ks = sorted((D(k), v) for k, v in points.items())
    out: dict[date, float] = {}
    for (d0, v0), (d1, v1) in zip(ks, ks[1:], strict=False):
        d = d0
        while d < d1:
            if every_day or d.weekday() < 5:
                out[d] = v0 + (v1 - v0) * (d - d0).days / (d1 - d0).days
            d += timedelta(days=1)
    last_d, last_v = ks[-1]
    out[last_d] = last_v
    return out


# Ratios at the troughs: dot-com 0.5, GFC 0.5, COVID 0.7, 2022 0.8.
GSPC = knots(
    {
        "1999-06-01": 80,
        "2000-03-24": 100,
        "2002-10-09": 50,
        "2007-05-30": 100,  # dot-com recovery (first close at the prior peak)
        "2007-10-09": 110,
        "2009-03-09": 55,
        "2013-03-28": 110,
        "2020-02-19": 200,
        "2020-03-23": 140,
        "2020-08-18": 200,
        "2022-01-03": 300,
        "2022-10-12": 240,
        "2024-01-19": 300,
        TODAY.isoformat(): 350,
    }
)
# Dot-com 0.2, GFC 0.5, COVID 0.75, 2022 0.65.
NDX_CLOSES = knots(
    {
        "1999-06-01": 60,
        "2000-03-24": 100,
        "2002-10-09": 20,
        "2007-10-09": 50,
        "2009-03-09": 25,
        "2015-01-02": 100,
        "2020-02-19": 200,
        "2020-03-23": 150,
        "2020-08-18": 200,
        "2022-01-03": 400,
        "2022-10-12": 260,
        "2024-06-03": 400,
        TODAY.isoformat(): 450,
    }
)
# Coin winter 0.2, COVID 0.5, 2022 0.5.
BTC = knots(
    {
        "2014-09-17": 10,
        "2017-12-17": 100,
        "2018-12-15": 20,
        "2020-02-19": 50,
        "2020-03-23": 25,
        "2020-12-01": 100,
        "2022-01-03": 200,
        "2022-10-12": 100,
        "2024-03-01": 250,
        TODAY.isoformat(): 300,
    },
    every_day=True,
)
# GFC 1.5 (won weakness), COVID 1.0, 2022 1.2.
FX_POINTS = {
    "2003-12-01": 1200,
    "2007-10-09": 1000,
    "2009-03-09": 1500,
    "2020-02-19": 1200,
    "2020-03-23": 1200,
    "2022-01-03": 1200,
    "2022-10-12": 1440,
    TODAY.isoformat(): 1400,
}
FX = knots(FX_POINTS, every_day=True)
# The real KRW=X series has no bars 2008-08-01..2008-08-25 (assets.FX_USDKRW_FIRST note).
FX_GAPPED = {d: v for d, v in FX.items() if not D("2008-08-01") <= d <= D("2008-08-25")}

SERIES = {SP500: GSPC, NDX: NDX_CLOSES, BTC_USD: BTC, "KRW=X": FX}
HANGUL = re.compile(r"[가-힣]")


class StressProvider(FakeProvider):
    """FakeProvider with fixed closes for the long series."""

    def __init__(self, series: dict[str, dict[date, float]], **kw) -> None:
        super().__init__(today=TODAY, unknown={"ZZZZ", *kw.pop("unknown", ())}, **kw)
        self.series = series

    def get_history(self, symbol: str, start: date, end: date) -> list[Bar]:
        if symbol in self.unknown or symbol not in self.series:
            return super().get_history(symbol, start, end)
        self.history_calls.append((symbol, start, end))
        end = min(end, self.today)
        return [
            Bar(d, c, c, c, c, c, 1_000_000.0)
            for d, c in sorted(self.series[symbol].items())
            if start <= d <= end
        ]

    def get_quote(self, symbol: str) -> Quote | None:
        if symbol in self.series and symbol not in self.unknown:
            d, c = max(self.series[symbol].items())
            return Quote(symbol=symbol, price=c, as_of=datetime.combine(d, datetime.min.time()))
        return super().get_quote(symbol)


@pytest.fixture
def provider() -> StressProvider:
    return StressProvider(dict(SERIES))


@pytest.fixture(autouse=True)
def _fixed_clock(client, tmp_path):
    pin_service_clocks(client.app, TODAY, tmp_path)


def stress(client) -> dict:
    res = client.get("/api/coach/stress")
    assert res.status_code == 200, res.text
    return res.json()


def scenario(body: dict, sid: str) -> dict:
    return next(s for s in body["scenarios"] if s["id"] == sid)


def row(sc: dict, symbol: str) -> dict:
    return next(h for h in sc["holdings"] + sc["excluded"] if h["symbol"] == symbol)


def asof(closes: dict[date, float], d: date) -> float:
    return closes[max(k for k in closes if k <= d)]


def window_ratio(closes: dict[date, float], start: date, end: date) -> float:
    return asof(closes, end) / asof(closes, start)


def fake_closes(provider: FakeProvider, symbol: str) -> dict[date, float]:
    bars = FakeProvider.get_history(provider, symbol, date(2015, 1, 1), TODAY)
    return {b.date: b.adj_close for b in bars}


BY_ID = {s.id: s for s in engine.SCENARIOS}


# --- empty book ------------------------------------------------------------------------------


def test_empty_book_answers_without_loading_history(client, provider):
    body = stress(client)
    assert body["empty"] is True and body["scenarios"] == []
    assert body["empty_ko"] and body["total_value_krw"] == 0
    assert body["tolerance_pct"] == pytest.approx(float(get_settings().risk_max_drawdown) * 100)
    assert (body["saved"], body["policy_set"], body["stale"]) == (False, False, False)
    assert body["intro_ko"] == engine.INTRO_KO and body["past_ko"] == engine.PAST_KO
    assert body["labels"]["missing_ko"]["no_proxy"] == "대리 지표를 정하지 못한 자산"
    assert not any(sym in (SP500, NDX) for sym, *_ in provider.history_calls)


# --- one stock -------------------------------------------------------------------------------


def test_one_stock_uses_its_own_closes_and_the_sp500_before_it_existed(client, provider):
    assert buy(client, "AAA", 10, 100).status_code == 201
    body = stress(client)
    invested = client.get("/api/coach/diagnosis").json()["invested_krw"]
    assert body["empty"] is False and body["total_value_krw"] == pytest.approx(invested)
    assert [s["id"] for s in body["scenarios"]] == [s.id for s in engine.SCENARIOS]
    assert body["cash_excluded_ko"] == "현금은 빼고 지금 가진 종목만 계산했어요."

    covid = scenario(body, "covid")
    h = row(covid, "AAA")
    own = fake_closes(provider, "AAA")
    expect = window_ratio(own, BY_ID["covid"].start, BY_ID["covid"].end)  # FX flat
    assert (h["path"], h["source"], h["path_label_ko"]) == ("own", "AAA", "실제로 겪은 값")
    assert h["ratio"] == pytest.approx(expect)
    assert h["value_trough_krw"] == pytest.approx(invested * expect)
    assert covid["fx_mode"] == "path" and covid["fx_ratio"] == pytest.approx(1.0)

    dot = scenario(body, "dotcom")
    h = row(dot, "AAA")
    assert (h["path"], h["source"]) == ("proxy", SP500)
    assert h["source_name_ko"] == engine.SERIES_NAMES_KO[SP500]
    assert h["ratio"] == pytest.approx(0.5) and h["fx_applied"] is False
    assert dot["fx_mode"] == "fixed"
    codes = [c["code"] for c in dot["caveats"]]
    assert {"fx_fixed", "proxy", "price_index"} <= set(codes)
    assert all(c["text_ko"] == body["labels"]["caveats_ko"][c["code"]] for c in dot["caveats"])
    rec = dot["recovery"]
    assert (rec["status"], rec["recovery_date"]) == ("recovered", "2007-05-30")
    assert rec["days_from_peak"] == (D("2007-05-30") - BY_ID["dotcom"].start).days
    assert rec["label_ko"] == "이전 고점을 되찾음"

    gfc = scenario(body, "gfc")
    assert row(gfc, "AAA")["ratio"] == pytest.approx(0.5 * 1.5)  # the won weakened 1.5x
    assert gfc["drop_pct"] == pytest.approx(25.0)
    assert gfc["status"] == "over"  # the default tolerance is 20%
    assert gfc["biggest_drop"] == "AAA"


def test_a_cached_tech_sector_moves_a_stock_onto_the_nasdaq100(client):
    assert buy(client, "AAA", 10, 100).status_code == 201
    sector = client.get("/api/fundamentals/AAA").json()["sector"]  # fills the cache
    body = stress(client)
    want = NDX if (sector or "").casefold() in engine.NASDAQ_SECTORS else SP500
    assert row(scenario(body, "dotcom"), "AAA")["source"] == want


# --- ETFs --------------------------------------------------------------------------------------


def test_index_etfs_follow_their_index_and_leveraged_ones_reset_daily(client):
    assert buy(client, "QQQ", 2, 400).status_code == 201
    assert buy(client, "TQQQ", 5, 50).status_code == 201
    body = stress(client)
    dot = scenario(body, "dotcom")
    q, t = row(dot, "QQQ"), row(dot, "TQQQ")
    assert (q["path"], q["source"], q["ratio"]) == ("proxy", NDX, pytest.approx(0.2))
    assert q["name_ko"] == "나스닥100 ETF"
    start, end = BY_ID["dotcom"].start, BY_ID["dotcom"].end
    window = [c for d, c in sorted(NDX_CLOSES.items()) if start <= d <= end]
    assert (t["path"], t["source"], t["multiple"]) == ("leveraged", NDX, 3.0)
    assert t["ratio"] == pytest.approx(engine.daily_reset_ratio(window, 3.0))
    assert t["path_label_ko"] == "지수를 매일 배수로 다시 맞춰 계산"
    assert "leveraged" in [c["code"] for c in dot["caveats"]]
    # From 2015 the funds' own (synthetic) closes cover the window.
    assert row(scenario(body, "covid"), "QQQ")["path"] == "own"
    assert body["unmapped"] == []


def test_an_etf_without_a_known_index_is_left_out_not_proxied(client, provider):
    provider.fundamentals["CCC"] = None  # a fund outside the catalog: no statements
    assert client.get("/api/fundamentals/CCC").status_code == 200
    assert buy(client, "AAA", 10, 100).status_code == 201
    assert buy(client, "VTI", 3, 250).status_code == 201  # catalog: a total-market index
    assert buy(client, "CCC", 4, 80).status_code == 201
    body = stress(client)
    assert {u["symbol"] for u in body["unmapped"]} == {"VTI", "CCC"}
    dot = scenario(body, "dotcom")
    for sym in ("VTI", "CCC"):
        h = row(dot, sym)
        assert (h["path"], h["missing_reason"]) == ("missing", "no_proxy")
        assert h["missing_label_ko"] == "대리 지표를 정하지 못한 자산"
        assert h["ratio"] is None and h["drop_krw"] is None
    codes = [c["code"] for c in dot["caveats"]]
    assert "no_proxy" in codes and "no_data" not in codes
    assert [h["symbol"] for h in dot["holdings"]] == ["AAA"]
    assert dot["value_now_krw"] == pytest.approx(row(dot, "AAA")["value_now_krw"])
    assert dot["excluded_value_krw"] == pytest.approx(
        row(dot, "VTI")["value_now_krw"] + row(dot, "CCC")["value_now_krw"]
    )
    # Where its own closes cover the window, the fund is in with what it really did.
    assert row(scenario(body, "covid"), "VTI")["path"] == "own"


def test_a_series_that_cannot_be_fetched_is_reported_not_replaced(client, provider):
    provider.unknown.add(NDX)
    assert buy(client, "QQQ", 2, 400).status_code == 201
    body = stress(client)
    assert body["stale"] is True and body["error_ko"]
    assert [m["key"] for m in body["missing_series"]] == [NDX]
    dot = scenario(body, "dotcom")
    h = row(dot, "QQQ")
    assert (h["path"], h["missing_reason"]) == ("missing", "no_data")
    assert "no_data" in [c["code"] for c in dot["caveats"]]
    assert dot["status"] == "unknown"


# --- coins -----------------------------------------------------------------------------------


def test_coins_did_not_exist_in_the_dotcom_crash(client, provider):
    assert buy(client, "AAA", 10, 100).status_code == 201
    assert buy(client, "BTC", "0.01", 60000, asset_type="crypto").status_code == 201
    assert krw_trade(client, "ETH", "0.5", "4000000").status_code == 201
    body = stress(client)
    dot = scenario(body, "dotcom")
    for sym in ("BTC-USD", "ETH-USD"):
        h = row(dot, sym)
        assert (h["missing_reason"], h["missing_label_ko"]) == ("not_existed", "그때는 없던 자산")
    assert "not_existed" in [c["code"] for c in dot["caveats"]]
    assert [h["symbol"] for h in dot["holdings"]] == ["AAA"]

    winter = scenario(body, "crypto2018")
    btc = row(winter, "BTC-USD")
    fx = window_ratio(FX, BY_ID["crypto2018"].start, BY_ID["crypto2018"].end)
    assert (btc["path"], btc["fx_applied"]) == ("own", True)
    assert btc["ratio"] == pytest.approx(0.2 * fx)
    # The won coin is shown under its ledger name and walks its own Upbit won closes.
    eth = row(winter, "ETH-USD")
    upbit = fake_closes(provider, "KRW-ETH")
    assert (eth["path"], eth["source"], eth["fx_applied"]) == ("own", "ETH-USD", False)
    assert eth["ratio"] == pytest.approx(
        window_ratio(upbit, BY_ID["crypto2018"].start, BY_ID["crypto2018"].end)
    )
    assert "kimchi" in [c["code"] for c in winter["caveats"]]
    assert winter["recovery"]["reference"] == BTC_USD
    assert winter["recovery"]["recovery_date"] == "2020-12-01"


# --- tolerance -------------------------------------------------------------------------------


def test_status_follows_the_saved_or_default_tolerance(client):
    assert buy(client, "AAA", 10, 100).status_code == 201
    body = stress(client)
    assert (body["saved"], body["policy_set"]) == (False, False)
    assert scenario(body, "gfc")["status"] == "over"  # 25% against the default 20%
    put_policy(client, drawdown_tolerance_pct="27")
    body = stress(client)
    assert (body["saved"], body["policy_set"], body["tolerance_pct"]) == (True, True, 27)
    assert scenario(body, "gfc")["status"] == "near"  # past 90% of 27
    put_policy(client, drawdown_tolerance_pct="50")
    assert scenario(stress(client), "gfc")["status"] == "inside"


# --- wording ---------------------------------------------------------------------------------


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for k, v in obj.items() for s in _strings(k) + _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def test_no_advice_grade_or_gain_loss_words_anywhere_in_the_answer(client, provider):
    provider.fundamentals["CCC"] = None
    client.get("/api/fundamentals/CCC")
    for args in (("AAA", 10, 100), ("TQQQ", 5, 50), ("VTI", 3, 250), ("CCC", 4, 80)):
        assert buy(client, *args).status_code == 201
    assert buy(client, "BTC", "0.01", 60000, asset_type="crypto").status_code == 201
    korean = [s for s in _strings(stress(client)) if HANGUL.search(s)]
    assert len(korean) > 30
    for text in korean:
        assert not BANNED_PATTERN.search(text), text
        assert not GRADE_PATTERN.search(text), text
        for word in ("사고 나", "사고 난", "▲", "▼", "AM_"):
            assert word not in text, text


# --- FX gap (risk2 is changing the module so FX reads only the start and end closes) -----------


def test_the_real_fx_gap_in_2008_does_not_drop_dollar_holdings(client, provider):
    provider.series["KRW=X"] = FX_GAPPED
    assert buy(client, "AAA", 10, 100).status_code == 201
    gfc = scenario(stress(client), "gfc")
    assert gfc["fx_mode"] == "path"
    assert row(gfc, "AAA")["ratio"] == pytest.approx(0.5 * 1.5)


# --- demo ------------------------------------------------------------------------------------


def test_the_read_only_demo_answers(db, provider, tmp_path):
    from .test_demo_mode import make_client, settings

    db.add(
        Transaction(
            asset_type=AssetType.STOCK,
            symbol="AAA",
            side=Side.BUY,
            trade_date=date(2026, 10, 1),
            quantity=Decimal("10"),
            price=Decimal("100"),
        )
    )
    db.commit()
    with make_client(db, provider, settings(demo_mode=True)) as demo:
        assert isinstance(demo, TestClient)
        pin_service_clocks(demo.app, TODAY, tmp_path)
        res = demo.get("/api/coach/stress")
        assert res.status_code == 200, res.text
        assert res.json()["empty"] is False
