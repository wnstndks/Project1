"""Upbit (Korean exchange) public market data: KRW prices for the supported coins.

No API key is needed. Daily candles roll over at 00:00 UTC (09:00 KST), the same boundary
as yfinance's crypto bars.

Rate limit, as the live API answered on 2026-11-17 (ISSUE-066): 10 requests per second per
group, the groups here being "ticker" and "candles", reported on every response as
`Remaining-Req: group=ticker; min=600; sec=9`. The 11th request inside a second gets 429
`{"name":"too_many_requests"}` with `sec=0` and no Retry-After; the window is open again
about a second later. One ticker request may name several markets and counts as one.

The home screen asks for the same KRW prices from about eight endpoints at once, each of
them once per held coin, which is several times that limit in a few milliseconds. Three
things here keep concurrent callers under it, none of which invents or reuses a price:

- one ticker request covers all supported markets, whichever coin was asked for;
- callers asking for the same thing while a request is in flight share its answer instead
  of sending their own (they are not served anything older than that request);
- request starts are spaced out per group for the whole process, and a 429 is waited out
  and retried a bounded number of times before it surfaces as the usual error.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2 as httpx

from app.data.assets import UPBIT_MARKETS
from app.data.provider import (
    Bar,
    CorporateEvent,
    Fundamentals,
    MarketDataError,
    Quote,
    UpcomingEvent,
)

log = logging.getLogger(__name__)

UPBIT_URL = "https://api.upbit.com/v1"
PAGE = 200  # Upbit's maximum candles per request
# Seconds between request starts within one group: 8 a second, under Upbit's 10.
MIN_INTERVAL = 0.125
# A 429 is retried this many times in all, each after the group has been held back.
RATE_LIMIT_ATTEMPTS = 3
RATE_LIMIT_WAIT = 1.0  # the window is one second and Upbit sends no Retry-After
RATE_LIMIT_WAIT_MAX = 2.0  # the most a Retry-After is honoured for
RATE_LIMIT_MESSAGE = "Upbit rate limit reached; try again shortly"
# Every supported KRW market, asked for together.
TICKER_MARKETS = tuple(UPBIT_MARKETS.values())


class Throttle:
    """Spaces request starts at least `interval` seconds apart across threads.

    `wait()` reserves the next free start time under a lock and sleeps until it, outside the
    lock, so callers queue up without blocking each other's bookkeeping. `hold()` closes the
    gate for everyone for a while (after the provider said "too many requests").
    """

    def __init__(
        self,
        interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self.clock()
            start = max(now, self._next)
            self._next = start + self.interval
        if start > now:
            self.sleep(start - now)

    def hold(self, seconds: float) -> None:
        with self._lock:
            self._next = max(self._next, self.clock() + seconds)


class _Throttles:
    """One `Throttle` per rate-limit group ("ticker", "candles"), created on first use."""

    def __init__(
        self,
        interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._make = lambda: Throttle(interval, clock, sleep)
        self._groups: dict[str, Throttle] = {}
        self._lock = threading.Lock()

    def group(self, path: str) -> Throttle:
        name = path.strip("/").split("/", 1)[0]  # "/candles/days" -> "candles"
        with self._lock:
            if name not in self._groups:
                self._groups[name] = self._make()
            return self._groups[name]


# Shared by every provider object in the process: the limit is per IP address, not per object.
_PROCESS_THROTTLES = _Throttles(MIN_INTERVAL)


class _Flight:
    """One request in progress and the callers waiting for its answer."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.rows: list[dict] = []
        self.error: BaseException | None = None
        self.waiters = 0  # callers sharing this request besides the one that sends it


class UpbitProvider:
    def __init__(
        self,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
        min_interval: float = MIN_INTERVAL,
    ) -> None:
        """`sleep`, `clock` and `min_interval` are for tests; left alone, the provider paces
        itself against the process-wide throttles."""
        self.http = http or httpx.Client(timeout=20)
        if sleep is None and clock is None and min_interval == MIN_INTERVAL:
            self._throttles = _PROCESS_THROTTLES
        else:
            self._throttles = _Throttles(min_interval, clock or time.monotonic, sleep or time.sleep)
        self._flights: dict[tuple, _Flight] = {}
        self._flights_lock = threading.Lock()

    def get_history(self, symbol: str, start: date, end: date) -> list[Bar]:
        bars: dict[date, Bar] = {}
        cursor = end + timedelta(days=1)  # `to` is exclusive
        while cursor > start:
            rows = self._get(
                "/candles/days",
                {"market": symbol, "count": PAGE, "to": f"{cursor.isoformat()}T00:00:00"},
            )
            if not rows:
                break
            for r in rows:
                d = datetime.fromisoformat(r["candle_date_time_utc"]).date()
                if start <= d <= end:
                    bars[d] = Bar(
                        date=d,
                        open=float(r["opening_price"]),
                        high=float(r["high_price"]),
                        low=float(r["low_price"]),
                        close=float(r["trade_price"]),
                        adj_close=float(r["trade_price"]),
                        volume=float(r["candle_acc_trade_volume"]),
                    )
            oldest = min(datetime.fromisoformat(r["candle_date_time_utc"]).date() for r in rows)
            if len(rows) < PAGE or oldest <= start:
                break
            cursor = oldest  # the next page is paced by the throttle in `_request`
        return [bars[d] for d in sorted(bars)]

    def get_quote(self, symbol: str) -> Quote | None:
        """Latest trade of one market. A supported market is read from one request for all of
        them, so the calls for the other coins (the same request, or another endpoint's at
        the same moment) share it. If that request is refused as "not found" (a market was
        delisted), or the symbol is not one of them, the market is asked for alone."""
        r = None
        if symbol in TICKER_MARKETS:
            together = self._get("/ticker", {"markets": ",".join(TICKER_MARKETS)}, missing_ok=True)
            r = _market_row(together, symbol)
        if r is None:
            r = _market_row(self._get("/ticker", {"markets": symbol}, missing_ok=True), symbol)
        if r is None:
            return None
        as_of = datetime.fromtimestamp(r["trade_timestamp"] / 1000, tz=UTC).replace(tzinfo=None)
        return Quote(symbol=symbol, price=float(r["trade_price"]), as_of=as_of)

    def get_name(self, symbol: str) -> str | None:
        return None

    def get_actions(self, symbol: str) -> list[CorporateEvent]:
        return []

    def get_upcoming_events(self, symbol: str) -> list[UpcomingEvent]:
        return []  # coins have no earnings or dividends

    def get_fundamentals(self, symbol: str) -> Fundamentals | None:
        return None  # coins have no financial statements; no request is made

    def _get(self, path: str, params: dict, missing_ok: bool = False) -> list[dict]:
        """One GET, shared: a caller that asks for exactly what another thread is already
        fetching waits for that answer (or that error) instead of sending the same request.
        Nothing is kept once the request is over, so nobody gets an answer older than a
        request that was in flight while they asked. The rows are shared: read, don't edit.
        """
        key = (path, tuple(sorted(params.items())), missing_ok)
        with self._flights_lock:
            flight = self._flights.get(key)
            leader = flight is None
            if leader:
                flight = self._flights[key] = _Flight()
            else:
                flight.waiters += 1
        if not leader:
            flight.done.wait()
            if flight.error is not None:
                # A fresh exception per waiter: one object raised in several threads would
                # share its traceback between them.
                raise MarketDataError(str(flight.error)) from flight.error
            return flight.rows
        try:
            flight.rows = self._request(path, params, missing_ok)
            return flight.rows
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with self._flights_lock:
                del self._flights[key]
            flight.done.set()

    def _request(self, path: str, params: dict, missing_ok: bool) -> list[dict]:
        """The request itself, paced by the group's throttle. On 429 the whole group is held
        back for the provider's window (its Retry-After if it ever sends one, else a second)
        and the request is tried again, `RATE_LIMIT_ATTEMPTS` times in all."""
        throttle = self._throttles.group(path)
        for _ in range(RATE_LIMIT_ATTEMPTS):
            throttle.wait()
            try:
                res = self.http.get(UPBIT_URL + path, params=params)
            except httpx.HTTPError as exc:
                raise MarketDataError(f"Upbit request failed: {exc}") from exc
            if res.status_code != 429:
                break
            wait = _retry_after(res)
            log.warning(
                "Upbit answered 429 for %s (Remaining-Req: %s); holding that group for %.1f s",
                path,
                res.headers.get("Remaining-Req"),
                wait,
            )
            throttle.hold(wait)
        else:
            raise MarketDataError(RATE_LIMIT_MESSAGE)
        if res.status_code == 404 and missing_ok:
            return []
        if res.status_code != 200:
            raise MarketDataError(f"Upbit error {res.status_code}: {res.text[:120]}")
        try:
            rows = res.json()
        except ValueError as exc:
            raise MarketDataError(f"Upbit sent an unreadable answer: {exc}") from exc
        if not isinstance(rows, list):
            raise MarketDataError(f"Upbit sent an unexpected answer: {str(rows)[:120]}")
        return rows


def _market_row(rows: list[dict], symbol: str) -> dict | None:
    return next((row for row in rows if row.get("market") == symbol), None)


def _retry_after(res: Any) -> float:
    """Seconds to stay away after a 429: the Retry-After header when it is a usable number
    (capped, so a large value cannot stall a request), otherwise the one-second window."""
    try:
        seconds = float(res.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        return RATE_LIMIT_WAIT
    if not 0 < seconds < float("inf"):
        return RATE_LIMIT_WAIT
    return min(seconds, RATE_LIMIT_WAIT_MAX)


class RoutingProvider:
    """Sends Upbit market symbols ("KRW-BTC") to Upbit and everything else to the default."""

    def __init__(self, default, upbit) -> None:
        self.default = default
        self.upbit = upbit

    def _for(self, symbol: str):
        return self.upbit if symbol.startswith("KRW-") else self.default

    def get_history(self, symbol: str, start: date, end: date) -> list[Bar]:
        return self._for(symbol).get_history(symbol, start, end)

    def get_quote(self, symbol: str) -> Quote | None:
        return self._for(symbol).get_quote(symbol)

    def get_name(self, symbol: str) -> str | None:
        return self._for(symbol).get_name(symbol)

    def get_actions(self, symbol: str) -> list[CorporateEvent]:
        return self._for(symbol).get_actions(symbol)

    def get_upcoming_events(self, symbol: str) -> list[UpcomingEvent]:
        return self._for(symbol).get_upcoming_events(symbol)

    def get_fundamentals(self, symbol: str) -> Fundamentals | None:
        return self._for(symbol).get_fundamentals(symbol)
