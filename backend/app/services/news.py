"""News collection (GDELT + Finnhub), FinBERT scoring and leakage-safe daily news features.

Time boundary rules (a feature dated t may only use news published before the close of t):
- Stocks: the US close is 16:00 America/New_York. An article published at or after the close
  belongs to the next trading day.
- GDELT days are UTC calendar days, which run past the US close, so a stock's GDELT day d is
  only used from the first trading day after d.
- Crypto daily bars close at 00:00 UTC, so UTC calendar days line up with bars directly.

Opening a page never waits for a source (ISSUE-135: GDELT held a request for 12 seconds before
refusing it and for 19 before answering). `summary` returns what is stored and refreshes what
is due in a background thread on its own session; only with nothing stored for the symbol does
it wait, at most `first_wait`. One refresh runs per source at a time, so pages opened one after
another do not turn into a burst. A failure is remembered: that symbol's source is not asked
again for `error_ttl` (1 hour, like `services/events.py`), and when the source itself is down
or refuses us (`NewsSourceDown`) no symbol asks it for `SOURCE_PAUSE`. What is remembered lives
in this process, not in a column: the app is one process (DECISIONS.md D-035) and a restart
costs one more attempt. `warnings` says for each source that is due why its newest data is not
there: the remembered error, or that it is still being fetched.
"""

import importlib.util
import logging
import re
import threading
import time as clocktime
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.data.assets import CRYPTO_ASSETS, trades_every_day
from app.data.calendar import us_close_utc
from app.data.news_sources import (
    Article,
    FinnhubClient,
    GdeltClient,
    GdeltDay,
    NewsDataError,
    NewsSourceDown,
)
from app.data.provider import MarketDataProvider
from app.db.models import GdeltDaily, NewsArticle, NewsCoverage, NewsSync
from app.ml.sentiment import SentimentScorer

log = logging.getLogger(__name__)

GDELT, FINNHUB = "GDELT", "Finnhub"
# The columns of `news_syncs` each source owns: their refreshes run side by side.
_SYNC_COLUMNS = {
    GDELT: ("gdelt_from", "gdelt_synced_at"),
    FINNHUB: ("finnhub_from", "finnhub_synced_at"),
}
# A day has both of its values. GDELT gives them in two requests and the second can fail.
_GDELT_COMPLETE = (GdeltDaily.tone.is_not(None), GdeltDaily.volume.is_not(None))
DEFAULT_ERROR_TTL = timedelta(hours=1)
SOURCE_PAUSE = timedelta(minutes=10)
FIRST_WAIT = 5.0  # seconds a first visit with nothing stored may wait
STILL_FETCHING = "still being fetched"

NEW_YORK = ZoneInfo("America/New_York")
US_CLOSE = time(16, 0)
GDELT_TTL = timedelta(hours=6)
# GDELT returns sub-daily buckets for ranges of a week or less; always ask for more.
GDELT_MIN_SPAN = timedelta(days=8)
FINNHUB_TTL = timedelta(minutes=30)
FINNHUB_LOOKBACK = timedelta(days=365)

NEWS_FEATURES = [
    "finbert_score",
    "article_count",
    "gdelt_tone",
    "gdelt_volume",
    "has_finbert",
    "has_gdelt",
    # 1 where headline collection covered the date. Separates "no articles" from "no data":
    # Finnhub's free tier only reaches back about a year.
    "finbert_covered",
]

# Why a background sync stops on a server without the FinBERT libraries (the deployment image
# leaves out torch and transformers, DECISIONS.md D-035).
SENTIMENT_UNAVAILABLE = (
    "FinBERT sentiment model is not installed (transformers and torch); "
    "headlines cannot be scored on this server"
)


def finbert_installed() -> bool:
    """FinBERT needs both libraries. Checked without importing them (torch takes seconds)."""

    def found(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):  # a half-removed install counts as missing
            return False

    return found("transformers") and found("torch")


# GDELT rejects short phrases ("The specified phrase is too short"), so tickers like "AAPL"
# or "BTC" cannot be searched; queries use names of at least MIN_PHRASE characters.
MIN_PHRASE = 5
_GDELT_OVERRIDES = {
    "BTC-USD": '"Bitcoin"',
    "ETH-USD": '"Ethereum"',
    # Bare "Ripple" matches "ripple effect" and "Solana" matches place names.
    "XRP-USD": '("XRP price" OR "XRP Ledger" OR "Ripple Labs")',
    "SOL-USD": '("Solana blockchain" OR "Solana network" OR "Solana price")',
    "SPY": '"S&P 500"',
    "VOO": '"S&P 500"',
    "IVV": '"S&P 500"',
    "QQQ": '"Nasdaq 100"',
}
# Words used to pick a coin's headlines out of Finnhub's general crypto feed.
_CRYPTO_KEYWORDS = {
    "BTC-USD": ("Bitcoin", "BTC"),
    "ETH-USD": ("Ethereum", "Ether", "ETH"),
    "XRP-USD": ("XRP", "Ripple"),
    "SOL-USD": ("Solana", "SOL"),
}
_CORP_SUFFIX = re.compile(
    r"[,.]?\s+(inc|corp|corporation|co|company|ltd|plc|holdings|group|class [a-z])\.?$", re.I
)


def gdelt_query(symbol: str, name: str | None) -> str:
    if symbol in _GDELT_OVERRIDES:
        return f"{_GDELT_OVERRIDES[symbol]} sourcelang:english"
    full = re.sub(r"[^\w&.\- ]", "", name or symbol).strip()
    base = full
    while (stripped := _CORP_SUFFIX.sub("", base)) != base:
        base = stripped
    # "Meta" or "Visa" alone is too short for GDELT: fall back to the full official name.
    phrase = base if len(base) >= MIN_PHRASE else full.rstrip(".")
    return f'"{phrase}" sourcelang:english'


def article_feature_date(published_at: datetime, every_day: bool) -> date:
    """Calendar date whose close is the first one after publication (before trading-day roll)."""
    utc = published_at.replace(tzinfo=UTC) if published_at.tzinfo is None else published_at
    if every_day:
        return utc.astimezone(UTC).date()
    local = utc.astimezone(NEW_YORK)
    # Early-close days (13:00 ET) are honored: later articles belong to the next session.
    close = us_close_utc(local.date())
    return local.date() + timedelta(days=1) if utc >= close else local.date()


def _to_index(dates: Sequence[date], index: pd.DatetimeIndex) -> np.ndarray:
    """Position of the first index date >= each date (len(index) when after the last bar)."""
    return np.searchsorted(index.values, pd.to_datetime(list(dates)).values, side="left")


@dataclass
class NewsSummary:
    articles: list[NewsArticle]
    days: list[dict]
    finnhub_enabled: bool
    # False: no sentiment model on this server, so no new headlines are fetched or scored
    # (those already stored with a score are still returned).
    sentiment_enabled: bool
    # One "<source>: <reason>" per source whose newest data is not in this answer: its last
    # attempt failed, or a refresh is still running (`refreshing`).
    warnings: list[str]
    # A refresh is running, so asking again in a few seconds can bring more. False while the
    # sources that are due are held back after a failure.
    refreshing: bool = False


@dataclass
class _Refreshes:
    """What this process remembers about the sources: running refreshes and failures."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    turns: dict[str, threading.Lock] = field(
        default_factory=lambda: {name: threading.Lock() for name in _SYNC_COLUMNS}
    )
    running: dict[tuple[str, str], threading.Event] = field(default_factory=dict)
    failed: dict[tuple[str, str], tuple[datetime, str]] = field(default_factory=dict)
    down: dict[str, tuple[datetime, str]] = field(default_factory=dict)

    def failure(self, source: str, symbol: str, now: datetime, error_ttl: timedelta) -> str | None:
        """Why the source is not to be asked about this symbol yet, or None when it may be."""
        for record, hold in (
            (self.failed.get((source, symbol)), error_ttl),
            (self.down.get(source), SOURCE_PAUSE),
        ):
            if record is not None and now - record[0] < hold:
                return record[1]
        return None

    def note_failure(self, source: str, symbol: str, now: datetime, exc: Exception) -> None:
        record = (now, str(exc) or type(exc).__name__)
        self.failed[source, symbol] = record
        if isinstance(exc, NewsSourceDown):
            self.down[source] = record

    def note_success(self, source: str, symbol: str) -> None:
        self.failed.pop((source, symbol), None)
        self.down.pop(source, None)


# Per GDELT client, which `app/deps.py` makes once per process: the service is built for every
# request and could not remember anything itself, and tests with their own client share nothing.
_REFRESHES: WeakKeyDictionary[GdeltClient, _Refreshes] = WeakKeyDictionary()
_REFRESHES_LOCK = threading.Lock()


def _refreshes(gdelt: GdeltClient) -> _Refreshes:
    with _REFRESHES_LOCK:
        return _REFRESHES.setdefault(gdelt, _Refreshes())


class NewsService:
    def __init__(
        self,
        db: Session,
        provider: MarketDataProvider,
        gdelt: GdeltClient,
        finnhub: FinnhubClient | None,
        scorer: SentimentScorer | None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC).replace(tzinfo=None),
        error_ttl: timedelta = DEFAULT_ERROR_TTL,
        first_wait: float = FIRST_WAIT,
    ) -> None:
        self.error_ttl = error_ttl
        self.first_wait = first_wait
        self.db = db
        self.provider = provider
        self.gdelt = gdelt
        self.finnhub = finnhub
        self.scorer = scorer
        self.now = now

    # ---- syncing -------------------------------------------------------------------------

    def sync(self, symbol: str, start: date) -> None:
        """Fetch any news for `symbol` since `start` that is not cached yet, waiting out rate
        limits, and raise when a source fails. For collection jobs that need the data now; a
        page goes through `summary`.

        Without a sentiment model (`scorer` is None) headlines are not fetched at all: a
        headline is only ever stored with its score, and no score is made up. The caller of
        this wants the sentiment features, so it raises.
        """
        if self.finnhub is not None and self.scorer is None:
            raise NewsDataError(SENTIMENT_UNAVAILABLE)
        self._sync(symbol, start, self._sources(), attempts=4)

    def _sources(self) -> tuple[str, ...]:
        """The sources this server can use: headlines need both a key and a model."""
        headlines = self.finnhub is not None and self.scorer is not None
        return (GDELT, FINNHUB) if headlines else (GDELT,)

    def _sync(self, symbol: str, start: date, sources: Sequence[str], attempts: int) -> None:
        state = self._state(symbol, GDELT in sources)
        today = self.now().date()
        # Phase 1: network and FinBERT only. Each step returns a write to apply later, so the
        # SQLite write lock is never held while waiting on GDELT, Finnhub or the model.
        writes = []
        if GDELT in sources:
            writes.append(self._fetch_gdelt(state, start, today, attempts))
        if FINNHUB in sources:
            writes.append(self._fetch_finnhub(state, start, today))
        # Phase 2: one short write transaction.
        self._apply_purge()
        for write in writes:
            if write is not None:
                write()
        self._persist_state(state, sources)
        self.db.commit()

    def _apply_purge(self) -> None:
        purge = getattr(self, "_purge_gdelt", None)
        if purge is not None:
            self.db.execute(
                delete(GdeltDaily).where(
                    GdeltDaily.symbol == purge[0], GdeltDaily.query != purge[1]
                )
            )
            self._purge_gdelt = None

    def _state(self, symbol: str, gdelt: bool) -> NewsSync:
        """The sync state. A new symbol gets a transient object, persisted in the write phase.
        Only a sync of GDELT (`gdelt`) acts on a changed query."""
        state = self.db.get(NewsSync, symbol)
        if state is None:
            name = None if symbol in CRYPTO_ASSETS else self.provider.get_name(symbol)
            return NewsSync(symbol=symbol, name=name, query=gdelt_query(symbol, name))
        query = gdelt_query(symbol, state.name)
        if gdelt and query != state.query:
            # The query changed (e.g. a better phrase): old rows answer a different question.
            self._purge_gdelt = (symbol, query)
            state.query = query
            state.gdelt_from = state.gdelt_synced_at = None
        return state

    def _persist_state(self, state: NewsSync, sources: Sequence[str]) -> None:
        if state in self.db:
            return
        # Upsert: the first refreshes of both sources must neither collide on the primary key
        # nor wipe what the other one has just written.
        cols = ("name", "query", *(c for s in sources for c in _SYNC_COLUMNS[s]))
        values = {"symbol": state.symbol} | {c: getattr(state, c) for c in cols}
        stmt = sqlite_insert(NewsSync).values(**values)
        self.db.execute(
            stmt.on_conflict_do_update(
                index_elements=["symbol"], set_={c: stmt.excluded[c] for c in cols}
            )
        )

    @staticmethod
    def _gdelt_due(state: NewsSync, start: date, now: datetime) -> bool:
        return (
            state.gdelt_from is None
            or start < state.gdelt_from
            or state.gdelt_synced_at is None
            or now - state.gdelt_synced_at > GDELT_TTL
        )

    @staticmethod
    def _finnhub_due(state: NewsSync, start: date, now: datetime) -> bool:
        if state.finnhub_synced_at is None or now - state.finnhub_synced_at > FINNHUB_TTL:
            return True
        if state.symbol in CRYPTO_ASSETS:
            # The general crypto feed has no history to backfill: only the TTL matters.
            return False
        return state.finnhub_from is None or start < state.finnhub_from

    def _fetch_gdelt(
        self, state: NewsSync, start: date, today: date, attempts: int
    ) -> Callable[[], None] | None:
        now = self.now()
        if not self._gdelt_due(state, start, now):
            return None
        if state.gdelt_from is None or start < state.gdelt_from:
            fetch_from = start
        else:
            fetch_from = self._last_gdelt_date(state.symbol) or start
        fetch_from = min(fetch_from, today - GDELT_MIN_SPAN)
        try:
            days = self.gdelt.daily(state.query, fetch_from, today, attempts=attempts)
        except NewsDataError as exc:
            if exc.partial:
                # The tones came and the volumes did not: kept for the page, in a transaction of
                # their own. `gdelt_from` and `gdelt_synced_at` stay as they were, so the same
                # days are asked for again, and the failure goes on to whoever remembers it.
                self._apply_purge()
                self._write_gdelt(state, exc.partial, now)
                self._persist_state(state, (GDELT,))
                self.db.commit()
            raise

        def write() -> None:
            self._write_gdelt(state, days, now)
            state.gdelt_from = min(state.gdelt_from or fetch_from, fetch_from)
            state.gdelt_synced_at = now

        return write

    def _write_gdelt(self, state: NewsSync, days: Sequence[GdeltDay], now: datetime) -> None:
        """A value that is missing from `days` never wipes a stored one."""
        if days:
            stmt = sqlite_insert(GdeltDaily).values(
                [
                    {
                        "symbol": state.symbol,
                        "date": d.date,
                        "tone": d.tone,
                        "volume": d.volume,
                        "volume_norm": d.volume_norm,
                        "query": state.query,
                        "first_seen_at": now,
                    }
                    for d in days
                ]
            )
            new = stmt.excluded
            self.db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["symbol", "date"],
                    set_={
                        "tone": func.coalesce(new.tone, GdeltDaily.tone),
                        "volume": func.coalesce(new.volume, GdeltDaily.volume),
                        "volume_norm": case(  # goes with its volume
                            (new.volume.is_(None), GdeltDaily.volume_norm), else_=new.volume_norm
                        ),
                        "query": new.query,
                        # Kept from the first insert on purpose; but a day that had only one of
                        # its values was not known until the other one came.
                        "first_seen_at": case(
                            (
                                GdeltDaily.tone.is_(None) | GdeltDaily.volume.is_(None),
                                new.first_seen_at,
                            ),
                            else_=GdeltDaily.first_seen_at,
                        ),
                    },
                )
            )

    def _fetch_finnhub(
        self, state: NewsSync, start: date, today: date
    ) -> Callable[[], None] | None:
        now = self.now()
        start = max(start, today - FINNHUB_LOOKBACK)
        if not self._finnhub_due(state, start, now):
            return None
        if state.finnhub_from is None or start < state.finnhub_from:
            fetch_from = start
        else:
            last = self.db.scalar(
                select(NewsArticle.published_at)
                .where(NewsArticle.symbol == state.symbol)
                .order_by(NewsArticle.published_at.desc())
                .limit(1)
            )
            fetch_from = last.date() if last else start

        if state.symbol in CRYPTO_ASSETS:
            feed = self.finnhub.crypto_news()
            articles = self._for_coin(state.symbol, feed)
            # The general crypto feed only holds recent items: this sync covers the span of
            # the whole feed (before keyword filtering), not the requested start.
            covered_from = min((a.published_at.date() for a in feed), default=None)
        else:
            articles = self.finnhub.company_news(state.symbol, fetch_from, today)
            covered_from = fetch_from
        rows = self._score_articles(state.symbol, articles)

        def write() -> None:
            self.db.add_all(rows)
            if covered_from is not None:
                self.db.add(
                    NewsCoverage(
                        symbol=state.symbol, source="finnhub", start=covered_from, end=today
                    )
                )
                state.finnhub_from = min(state.finnhub_from or covered_from, covered_from)
            state.finnhub_synced_at = now

        return write

    @staticmethod
    def _for_coin(symbol: str, feed: list[Article]) -> list[Article]:
        words = _CRYPTO_KEYWORDS[symbol]
        return [
            a
            for a in feed
            if any(re.search(rf"\b{re.escape(w)}\b", a.headline, re.I) for w in words)
        ]

    def _score_articles(self, symbol: str, articles: list[Article]) -> list[NewsArticle]:
        known = set(self.db.scalars(select(NewsArticle.url).where(NewsArticle.symbol == symbol)))
        fresh = list({a.url: a for a in articles if a.url not in known}.values())
        if not fresh:
            return []
        scores = self.scorer.score([a.headline for a in fresh])
        return [
            NewsArticle(
                symbol=symbol,
                published_at=a.published_at.astimezone(UTC).replace(tzinfo=None),
                source=a.source[:100],
                headline=a.headline[:500],
                url=a.url[:1000],
                positive=s.positive,
                negative=s.negative,
                neutral=s.neutral,
            )
            for a, s in zip(fresh, scores, strict=True)
        ]

    def _last_gdelt_date(self, symbol: str) -> date | None:
        """The last day with both values: the next refresh starts there, so that days a failed
        one left with a tone only are asked for again."""
        return self.db.scalar(
            select(GdeltDaily.date)
            .where(GdeltDaily.symbol == symbol, *_GDELT_COMPLETE)
            .order_by(GdeltDaily.date.desc())
            .limit(1)
        )

    # ---- background refresh --------------------------------------------------------------

    def _due(self, symbol: str, start: date) -> list[str]:
        """The sources whose newest data is not stored. Reads the database only."""
        state = self.db.get(NewsSync, symbol, populate_existing=True)
        if state is None:
            return list(self._sources())
        now = self.now()
        due = []
        if state.query != gdelt_query(symbol, state.name) or self._gdelt_due(state, start, now):
            due.append(GDELT)
        if FINNHUB in self._sources() and self._finnhub_due(
            state, max(start, now.date() - FINNHUB_LOOKBACK), now
        ):
            due.append(FINNHUB)
        return due

    def _start_refresh(self, source: str, symbol: str, start: date) -> threading.Event | None:
        """The refresh of one source in a daemon thread, on a session of its own: the running
        one if there is one, None while a failure holds it back."""
        memory = _refreshes(self.gdelt)
        with memory.lock:
            running = memory.running.get((source, symbol))
            if running is not None:
                return running
            if memory.failure(source, symbol, self.now(), self.error_ttl) is not None:
                return None
            done = memory.running[source, symbol] = threading.Event()
        bind = self.db.get_bind()

        def run() -> None:
            # One at a time: the sources are rate limited. The outcome is noted before the turn
            # is given up, so that the next one sees that the source is down.
            with memory.turns[source]:
                try:
                    if memory.failure(source, symbol, self.now(), self.error_ttl) is not None:
                        return
                    with Session(bind, autoflush=False, expire_on_commit=False) as db:
                        job = NewsService(
                            db, self.provider, self.gdelt, self.finnhub, self.scorer, self.now
                        )
                        job._sync(symbol, start, (source,), attempts=2)
                    memory.note_success(source, symbol)
                except Exception as exc:  # noqa: BLE001 - the page reads it from `warnings`
                    log.warning("news refresh of %s from %s failed: %s", symbol, source, exc)
                    memory.note_failure(source, symbol, self.now(), exc)
                finally:
                    with memory.lock:
                        memory.running.pop((source, symbol), None)
                    done.set()

        threading.Thread(target=run, name=f"news-{source}-{symbol}", daemon=True).start()
        return done

    # ---- reading -------------------------------------------------------------------------

    def summary(self, symbol: str, days: int = 30, limit: int = 30) -> NewsSummary:
        """What is stored, at once; what is due is refreshed behind it (see the top of this
        module). With nothing stored to show, waits up to `first_wait` seconds in all."""
        start = self.now().date() - timedelta(days=days)
        due = self._due(symbol, start)
        articles, tones = self._stored(symbol, start, limit)
        self.db.commit()  # ends the read before the jobs write; a later read sees their rows
        jobs = [self._start_refresh(source, symbol, start) for source in due]
        if not articles and not tones:
            deadline = clocktime.monotonic() + self.first_wait
            for job in jobs:
                if job is not None:
                    job.wait(max(0.0, deadline - clocktime.monotonic()))
            due = self._due(symbol, start)
            articles, tones = self._stored(symbol, start, limit)
        memory, now = _refreshes(self.gdelt), self.now()
        warnings, refreshing = [], False
        for source in due:
            failure = memory.failure(source, symbol, now, self.error_ttl)
            refreshing = refreshing or failure is None
            warnings.append(f"{source}: {failure or STILL_FETCHING}")
        return NewsSummary(
            articles=articles,
            days=[{"date": g.date, "tone": g.tone, "volume": g.volume} for g in tones],
            finnhub_enabled=self.finnhub is not None,
            sentiment_enabled=self.scorer is not None,
            warnings=warnings,
            refreshing=refreshing,
        )

    def _stored(
        self, symbol: str, start: date, limit: int
    ) -> tuple[list[NewsArticle], list[GdeltDaily]]:
        articles = self.db.scalars(
            select(NewsArticle)
            .where(NewsArticle.symbol == symbol)
            .order_by(NewsArticle.published_at.desc())
            .limit(limit)
        )
        tones = self.db.scalars(
            select(GdeltDaily)
            .where(GdeltDaily.symbol == symbol, GdeltDaily.date >= start)
            .order_by(GdeltDaily.date)
            .execution_options(populate_existing=True)
        )
        return list(articles), list(tones)

    def daily_features(self, symbol: str, index: pd.DatetimeIndex) -> pd.DataFrame:
        """News features aligned to a symbol's bar dates, using only pre-close information."""
        every_day = trades_every_day(symbol)
        out = pd.DataFrame(0.0, index=index, columns=NEWS_FEATURES)
        if len(index) == 0:
            return out
        start = index[0].date() - timedelta(days=7)
        n = len(index)

        rows = self.db.execute(
            select(NewsArticle.published_at, NewsArticle.positive, NewsArticle.negative).where(
                NewsArticle.symbol == symbol,
                NewsArticle.published_at >= datetime.combine(start, time.min),
            )
        ).all()
        if rows:
            pos = _to_index([article_feature_date(r[0], every_day) for r in rows], index)
            score = np.array([r[1] - r[2] for r in rows])
            keep = pos < n
            sums = np.bincount(pos[keep], weights=score[keep], minlength=n)
            counts = np.bincount(pos[keep], minlength=n)
            has = counts > 0
            out.loc[has, "finbert_score"] = sums[has] / counts[has]
            out["article_count"] = np.log1p(counts)
            out["has_finbert"] = has.astype(float)

        # Coverage is the union of the date ranges actually collected, so gaps (e.g. weeks
        # the app was not opened while the crypto feed rolled over) stay uncovered.
        covered = np.zeros(n, dtype=bool)
        for start_d, end_d in self.db.execute(
            select(NewsCoverage.start, NewsCoverage.end).where(
                NewsCoverage.symbol == symbol, NewsCoverage.source == "finnhub"
            )
        ):
            covered |= (index >= pd.Timestamp(start_d)) & (index <= pd.Timestamp(end_d))
        out["finbert_covered"] = covered.astype(float)

        gd = self.db.execute(
            select(GdeltDaily.date, GdeltDaily.tone, GdeltDaily.volume, GdeltDaily.volume_norm)
            .where(
                GdeltDaily.symbol == symbol,
                GdeltDaily.date >= start,
                # A day with one value only would read as "no articles at all" (volume 0).
                *_GDELT_COMPLETE,
                GdeltDaily.query
                == select(NewsSync.query).where(NewsSync.symbol == symbol).scalar_subquery(),
            )
            .order_by(GdeltDaily.date)
        ).all()
        if gd:
            # A UTC day ends after the US close, so stocks may only use it from the next day.
            shift = timedelta(days=0 if every_day else 1)
            pos = _to_index([g[0] + shift for g in gd], index)
            tone = np.full(n, np.nan)
            vol = np.full(n, np.nan)
            for p, (_, t, v, norm) in zip(pos, gd, strict=True):
                if p >= n:
                    continue
                # Several UTC days can map onto one trading day (weekends): the latest wins.
                if t is not None:
                    tone[p] = t
                if v is not None and norm:
                    vol[p] = np.log1p(v / norm * 1e5)
            has = ~np.isnan(tone)
            out["gdelt_tone"] = np.where(has, tone, 0.0)
            out["gdelt_volume"] = np.nan_to_num(vol)
            out["has_gdelt"] = has.astype(float)
        return out
