"""UpbitProvider: parsing, and staying under Upbit's request limit when callers pile up
(ISSUE-066).

No network and no real waiting. `FakeUpbit` is an httpx transport that answers like the live
API did when it was probed on 2026-11-17: at most 10 requests per second per group ("ticker",
"candles"), the rest of that second 429 `{"name":"too_many_requests"}` with `sec=0` and no
Retry-After; one ticker request may name several markets; an unknown market is 404.

`VirtualTime` is the clock: it only moves for a thread when that thread sleeps, and every
thread starts at the same instant. So "N callers arrive together" is exact however the OS
schedules the threads, and the fake can tell which second each request falls in. It counts
whole milliseconds, so the tests compare integers: the provider's float arithmetic
(1000.4 - 1000.0 is 0.39999999999997726) never reaches an assertion.

Nothing here reads a real clock. Every provider that sends a request is given the virtual
clock and sleep, and `no_real_clock` makes any pacing against the real one fail the test, so
the results cannot depend on the date, on the wall clock moving, or on how fast the machine
is. The only real time is the safety timeout of a thread wait, which is never reached.
"""

import json
import threading
from collections import Counter
from datetime import UTC, date, datetime, timedelta

import httpx2 as httpx
import pytest

from app.data import upbit_provider
from app.data.provider import Bar, MarketDataError, Quote
from app.data.upbit_provider import (
    MIN_INTERVAL,
    RATE_LIMIT_ATTEMPTS,
    RATE_LIMIT_MESSAGE,
    RATE_LIMIT_WAIT,
    RATE_LIMIT_WAIT_MAX,
    TICKER_MARKETS,
    Throttle,
    UpbitProvider,
)

T0 = 1_000.0  # what the virtual clock reads, in seconds, before anyone has slept


def ms(seconds: float) -> int:
    """Seconds as whole milliseconds, the unit every wait and request time is compared in."""
    return round(seconds * 1000)


STEP_MS = ms(MIN_INTERVAL)  # 125: the spacing between request starts
WAIT_MS = ms(RATE_LIMIT_WAIT)  # 1000: the wait after a 429
SECOND_MS = 1000
TRADED_MS = 1_794_873_600_000  # 2026-11-17 00:00:00 UTC
TRADED = datetime(2026, 11, 17, 0, 0, 0)
PRICES = {
    "KRW-BTC": 150_000_000.0,
    "KRW-ETH": 5_000_000.0,
    "KRW-XRP": 3_000.0,
    "KRW-SOL": 250_000.0,
}
ALL_MARKETS = "KRW-BTC,KRW-ETH,KRW-XRP,KRW-SOL"
LISTED = date(2017, 10, 1)  # the fake has daily candles from this day on
UPBIT_LIMIT = 10  # requests per second per group


class VirtualTime:
    """Per-thread time that passes only in `sleep`; every thread starts at T0.

    Kept as a whole number of milliseconds. `now` and `sleep` speak seconds, as the provider
    expects of a clock; the tests read `elapsed_ms` and `slept_ms`, which are integers.
    """

    def __init__(self) -> None:
        self._local = threading.local()
        self._lock = threading.Lock()
        self.slept_ms: list[int] = []  # every sleep, by any thread, in the order they began

    def elapsed_ms(self) -> int:
        """Milliseconds the calling thread has slept since it started (its own "now")."""
        return getattr(self._local, "elapsed", 0)

    def now(self) -> float:
        return T0 + self.elapsed_ms() / 1000

    def sleep(self, seconds: float) -> None:
        self._local.elapsed = self.elapsed_ms() + ms(seconds)
        with self._lock:
            self.slept_ms.append(ms(seconds))


def _real_clock_used(*_args, **_kwargs):
    raise AssertionError("a test paced itself against the real clock instead of VirtualTime")


@pytest.fixture(autouse=True)
def no_real_clock(monkeypatch):
    """The process-wide throttles are what a provider built without test hooks uses, and
    they read `time.monotonic` and call `time.sleep`. For the length of each test they are
    swapped for ones that fail on either, so no test in this file can wait, or decide how
    long to wait, by the real clock."""
    guarded = upbit_provider._Throttles(
        MIN_INTERVAL, clock=_real_clock_used, sleep=_real_clock_used
    )
    monkeypatch.setattr(upbit_provider, "_PROCESS_THROTTLES", guarded)


class FakeUpbit:
    """httpx transport handler modelled on the live API's answers (see the module docstring).

    `script` overrides the next answers in order (a status code, or a `httpx.Response`, or an
    exception to raise); after it runs out the fake answers by its own rules. `gate` makes
    every request wait until the test opens it, to hold a request "in flight".
    """

    def __init__(self, vt: VirtualTime, script: list | None = None) -> None:
        self.vt = vt
        self.script = list(script or [])
        self.gate: threading.Event | None = None
        self.requests: list[tuple[str, int, int, dict]] = []  # group, time in ms, status, params
        self._accepted: Counter = Counter()  # (group, second) -> requests let through
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.upbit.com"
        path = request.url.path.removeprefix("/v1")
        group = path.strip("/").split("/")[0]
        params = dict(request.url.params)
        now = self.vt.elapsed_ms()
        if self.gate is not None:
            assert self.gate.wait(timeout=10), "the test never opened the gate"
        with self._lock:
            scripted = self.script.pop(0) if self.script else None
            if scripted is None:
                second = (group, now // SECOND_MS)
                if self._accepted[second] >= UPBIT_LIMIT:
                    scripted = 429
                else:
                    self._accepted[second] += 1
        if isinstance(scripted, Exception):
            self._record(group, now, 0, params)
            raise scripted
        if isinstance(scripted, httpx.Response):
            response = scripted
        elif scripted == 429:
            response = httpx.Response(
                429,
                json={"name": "too_many_requests"},
                headers={"Remaining-Req": f"group={group}; min=600; sec=0"},
            )
        elif scripted is not None:
            response = httpx.Response(scripted, text=f"scripted {scripted}")
        elif group == "ticker":
            response = self._ticker(params)
        else:
            response = self._candles(params)
        self._record(group, now, response.status_code, params)
        return response

    def _record(self, group: str, now: int, status: int, params: dict) -> None:
        with self._lock:
            self.requests.append((group, now, status, params))

    @staticmethod
    def _ticker(params: dict) -> httpx.Response:
        markets = params["markets"].split(",")
        if any(m not in PRICES for m in markets):
            return httpx.Response(404, json={"error": {"name": 404, "message": "Code not found"}})
        rows = [
            {"market": m, "trade_price": PRICES[m], "trade_timestamp": TRADED_MS, "change": "RISE"}
            for m in markets
        ]
        return httpx.Response(200, json=rows)

    @staticmethod
    def _candles(params: dict) -> httpx.Response:
        if params["market"] not in PRICES:
            return httpx.Response(404, json={"error": {"name": 404, "message": "Code not found"}})
        before = datetime.fromisoformat(params["to"]).date()  # exclusive
        rows = []
        day = before - timedelta(days=1)
        while day >= LISTED and len(rows) < int(params["count"]):
            n = float((day - LISTED).days)
            rows.append(
                {
                    "market": params["market"],
                    "candle_date_time_utc": f"{day.isoformat()}T00:00:00",
                    "opening_price": 100.0 + n,
                    "high_price": 102.0 + n,
                    "low_price": 99.0 + n,
                    "trade_price": 101.0 + n,
                    "candle_acc_trade_volume": 10.0 + n,
                }
            )
            day -= timedelta(days=1)
        return httpx.Response(200, json=rows)

    # --- what the test reads back ---

    def statuses(self) -> list[int]:
        return [status for _, _, status, _ in self.requests]

    def busiest_second(self, group: str) -> int:
        """The most requests of one group whose start times fall inside any one-second
        stretch (a sliding window, stricter than Upbit's own counting)."""
        times = sorted(t for g, t, _, _ in self.requests if g == group)
        return max(
            (sum(1 for u in times if t <= u < t + SECOND_MS) for t in times),
            default=0,
        )

    def starts_ms(self, group: str) -> list[int]:
        """When each request of a group started, in milliseconds since the callers arrived."""
        return sorted(t for g, t, _, _ in self.requests if g == group)


def make(script: list | None = None, **kw) -> tuple[UpbitProvider, FakeUpbit, VirtualTime]:
    vt = VirtualTime()
    fake = FakeUpbit(vt, script)
    client = httpx.Client(transport=httpx.MockTransport(fake))
    return UpbitProvider(http=client, sleep=vt.sleep, clock=vt.now, **kw), fake, vt


def run_together(n: int, call) -> tuple[list, list[BaseException]]:
    """`call(i)` from n threads released at the same moment: their results and errors."""
    barrier = threading.Barrier(n)
    results: list = [None] * n
    errors: list[BaseException] = []

    def worker(i: int) -> None:
        barrier.wait(timeout=10)
        try:
            results[i] = call(i)
        except BaseException as exc:  # handed to the test, which asserts on it
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not any(t.is_alive() for t in threads)
    return results, errors


def hold_in_flight(
    p: UpbitProvider, fake: FakeUpbit, n: int, call
) -> tuple[list, list[BaseException]]:
    """Like `run_together`, but no request is answered until every one of the n callers is
    either sending a request or waiting for somebody else's: the worst case of a burst."""
    fake.gate = threading.Event()

    def everyone_is_in() -> bool:
        with p._flights_lock:
            flights = list(p._flights.values())
        return len(flights) + sum(f.waiters for f in flights) == n

    def opener() -> None:
        pause = threading.Event()
        for _ in range(10_000):  # 10 seconds at most
            if everyone_is_in():
                break
            pause.wait(0.001)
        fake.gate.set()

    opening = threading.Thread(target=opener)
    opening.start()
    out = run_together(n, call)
    opening.join(timeout=30)
    return out


# --- quotes ----------------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", TICKER_MARKETS)
def test_quote_of_a_supported_market(symbol):
    p, fake, _ = make()
    assert p.get_quote(symbol) == Quote(symbol, PRICES[symbol], TRADED)
    # One request, naming every supported market.
    assert [(g, params) for g, _, _, params in fake.requests] == [
        ("ticker", {"markets": ALL_MARKETS})
    ]


def test_ticker_markets_are_the_supported_coins():
    assert ",".join(TICKER_MARKETS) == ALL_MARKETS


def test_quote_time_is_naive_utc_from_the_trade_timestamp():
    p, _, _ = make()
    quote = p.get_quote("KRW-BTC")
    assert quote.as_of == datetime.fromtimestamp(TRADED_MS / 1000, tz=UTC).replace(tzinfo=None)
    assert quote.as_of.tzinfo is None


def test_market_outside_the_supported_set_is_asked_for_alone():
    p, fake, _ = make()
    assert p.get_quote("KRW-DOGE") is None  # the fake does not know it: 404
    assert [params for _, _, _, params in fake.requests] == [{"markets": "KRW-DOGE"}]


def test_one_delisted_market_does_not_take_the_others_down():
    """If the request for all markets is refused as "not found", each coin is asked for on
    its own, so the ones that still trade keep their price."""
    not_found = httpx.Response(404, json={"error": {"name": 404, "message": "Code not found"}})
    p, fake, _ = make(script=[not_found])
    assert p.get_quote("KRW-ETH") == Quote("KRW-ETH", PRICES["KRW-ETH"], TRADED)
    assert [params for _, _, _, params in fake.requests] == [
        {"markets": ALL_MARKETS},
        {"markets": "KRW-ETH"},
    ]


def test_market_missing_from_the_answer_is_none():
    def only_btc() -> httpx.Response:
        row = {"market": "KRW-BTC", "trade_price": 1.0, "trade_timestamp": TRADED_MS}
        return httpx.Response(200, json=[row])

    p, fake, _ = make(script=[only_btc(), only_btc()])
    assert p.get_quote("KRW-ETH") is None  # neither the joint answer nor its own has it
    assert [params for _, _, _, params in fake.requests] == [
        {"markets": ALL_MARKETS},
        {"markets": "KRW-ETH"},
    ]


def test_two_quotes_one_after_the_other_are_two_requests():
    """Nothing is kept between requests: the second caller gets a price fetched for it, not
    the first caller's. (The 60-second quote cache lives in MarketDataService.)"""
    p, fake, _ = make()
    p.get_quote("KRW-BTC")
    p.get_quote("KRW-BTC")
    assert fake.statuses() == [200, 200]
    assert p._flights == {}


# --- history ---------------------------------------------------------------------------------


def test_history_within_one_page():
    p, fake, vt = make()
    bars = p.get_history("KRW-BTC", date(2026, 11, 1), date(2026, 11, 10))
    assert [b.date for b in bars] == [date(2026, 11, d) for d in range(1, 11)]
    n = float((date(2026, 11, 10) - LISTED).days)
    assert bars[-1] == Bar(
        date(2026, 11, 10), 100.0 + n, 102.0 + n, 99.0 + n, 101.0 + n, 101.0 + n, 10.0 + n
    )
    # `to` is exclusive, so the day after `end`. The page reached back past `start`: no more.
    assert [params for _, _, _, params in fake.requests] == [
        {"market": "KRW-BTC", "count": "200", "to": "2026-11-11T00:00:00"}
    ]
    assert vt.slept_ms == []


def test_history_pages_back_to_the_start_and_is_paced_by_the_throttle():
    p, fake, vt = make()
    start, end = date(2025, 1, 1), date(2026, 11, 10)
    bars = p.get_history("KRW-BTC", start, end)
    days = (end - start).days + 1
    assert [b.date for b in bars] == [start + timedelta(days=i) for i in range(days)]
    assert [params["to"] for _, _, _, params in fake.requests] == [
        "2026-11-11T00:00:00",
        "2026-04-25T00:00:00",  # the oldest day of the page before, exclusive again
        "2025-10-07T00:00:00",
        "2025-03-21T00:00:00",
    ]
    # Pages follow each other at the throttle's pace, not faster.
    assert vt.slept_ms == [STEP_MS] * 3
    assert fake.starts_ms("candles") == [0, STEP_MS, 2 * STEP_MS, 3 * STEP_MS]
    assert fake.busiest_second("candles") <= UPBIT_LIMIT


def test_history_stops_where_the_listing_starts():
    p, fake, _ = make()
    bars = p.get_history("KRW-BTC", date(2017, 1, 1), date(2017, 10, 20))
    assert [b.date for b in bars] == [LISTED + timedelta(days=i) for i in range(20)]
    assert len(fake.requests) == 1  # a short page: nothing older exists


def test_history_of_nothing_is_empty():
    p, _, _ = make()
    assert p.get_history("KRW-BTC", date(2016, 1, 1), date(2016, 12, 31)) == []


# --- errors ----------------------------------------------------------------------------------


def test_server_error_is_a_market_data_error():
    p, _, _ = make(script=[500])
    with pytest.raises(MarketDataError, match="Upbit error 500"):
        p.get_quote("KRW-BTC")


def test_unknown_market_in_history_is_an_error():
    p, _, _ = make()
    with pytest.raises(MarketDataError, match="Upbit error 404"):
        p.get_history("KRW-DOGE", date(2026, 11, 1), date(2026, 11, 10))


def test_network_failure_is_a_market_data_error():
    p, _, _ = make(script=[httpx.ConnectError("no route")])
    with pytest.raises(MarketDataError, match="Upbit request failed: no route"):
        p.get_quote("KRW-BTC")


@pytest.mark.parametrize(
    "response",
    [httpx.Response(200, text="<html>maintenance</html>"), httpx.Response(200, json={"name": "x"})],
)
def test_answer_that_is_not_a_list_of_rows_is_a_market_data_error(response):
    p, _, _ = make(script=[response])
    with pytest.raises(MarketDataError, match="Upbit sent an un"):
        p.get_quote("KRW-BTC")


# --- 429: wait out the window, try again, give up after a bounded wait -----------------------


def test_429_then_success_is_retried_once_and_succeeds():
    p, fake, vt = make(script=[429])
    assert p.get_quote("KRW-BTC") == Quote("KRW-BTC", PRICES["KRW-BTC"], TRADED)
    assert fake.statuses() == [429, 200]
    assert vt.slept_ms == [WAIT_MS]  # one wait of one second, the length of the window
    assert fake.starts_ms("ticker") == [0, WAIT_MS]


def test_persistent_429_surfaces_as_the_usual_error_after_a_bounded_wait():
    p, fake, vt = make(script=[429] * 10)
    with pytest.raises(MarketDataError) as caught:
        p.get_quote("KRW-BTC")
    assert str(caught.value) == RATE_LIMIT_MESSAGE == "Upbit rate limit reached; try again shortly"
    assert fake.statuses() == [429] * RATE_LIMIT_ATTEMPTS  # and not one request more
    assert vt.slept_ms == [WAIT_MS] * (RATE_LIMIT_ATTEMPTS - 1)
    assert vt.elapsed_ms() == 2000  # the whole wait before giving up


def test_429_holds_the_next_caller_back_too():
    """The window is closed for everyone, not only for the caller that found out."""
    p, fake, vt = make(script=[429] * RATE_LIMIT_ATTEMPTS)
    with pytest.raises(MarketDataError):
        p.get_quote("KRW-BTC")
    vt.slept_ms.clear()
    assert p.get_quote("KRW-ETH") is not None
    assert vt.slept_ms == [WAIT_MS]
    assert fake.statuses()[-1] == 200


def test_429_in_one_group_does_not_hold_the_other():
    p, fake, vt = make(script=[429])
    p.get_quote("KRW-BTC")  # ticker: 429, wait, 200
    vt.slept_ms.clear()
    p.get_history("KRW-BTC", date(2026, 11, 1), date(2026, 11, 10))
    assert vt.slept_ms == []  # candles have their own window


@pytest.mark.parametrize(
    ("retry_after", "waited_ms"),
    [
        ("0.4", 400),  # the provider's hint, when it gives one
        ("1", 1000),
        ("0.001", STEP_MS),  # shorter than the spacing between requests: the spacing stands
        ("30", ms(RATE_LIMIT_WAIT_MAX)),  # capped: a large value must not stall the request
        ("0", WAIT_MS),
        ("-3", WAIT_MS),
        ("soon", WAIT_MS),
        ("nan", WAIT_MS),
        ("inf", WAIT_MS),
        (None, WAIT_MS),  # what Upbit sends today: no header at all
    ],
)
def test_retry_after_is_respected_within_bounds(retry_after, waited_ms):
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    limited = httpx.Response(429, json={"name": "too_many_requests"}, headers=headers)
    p, fake, vt = make(script=[limited])
    assert p.get_quote("KRW-BTC") is not None
    assert vt.slept_ms == [waited_ms] and fake.statuses() == [429, 200]
    assert ms(RATE_LIMIT_WAIT_MAX) == 2000


def test_429_during_paging_resumes_the_same_page():
    p, fake, _ = make(script=[None, 429])  # first page as usual, then one 429, then as usual
    start, end = date(2026, 1, 1), date(2026, 11, 10)
    bars = p.get_history("KRW-BTC", start, end)
    assert len(bars) == (end - start).days + 1
    tos = [params["to"] for _, _, _, params in fake.requests]
    assert fake.statuses() == [200, 429, 200] and tos[1] == tos[2]


# --- callers that arrive together ------------------------------------------------------------


def test_home_screen_burst_of_quotes_is_one_request_and_no_error():
    """Eight endpoints each pricing the four coins at the same moment (what the home screen
    does when the quote cache has expired): 32 calls, one request to Upbit."""
    p, fake, _ = make()
    symbols = list(TICKER_MARKETS) * 8
    results, errors = hold_in_flight(p, fake, len(symbols), lambda i: p.get_quote(symbols[i]))
    assert errors == []
    assert results == [Quote(s, PRICES[s], TRADED) for s in symbols]
    assert fake.statuses() == [200]
    assert p._flights == {}


def test_callers_of_the_same_history_share_one_request():
    p, fake, _ = make()
    window = (date(2026, 11, 1), date(2026, 11, 10))
    results, errors = hold_in_flight(p, fake, 12, lambda i: p.get_history("KRW-ETH", *window))
    assert errors == []
    assert all(r == results[0] and len(r) == 10 for r in results)
    assert fake.statuses() == [200]


def test_waiters_get_the_error_of_the_request_they_waited_for():
    p, fake, _ = make(script=[httpx.ConnectError("no route")])
    results, errors = hold_in_flight(p, fake, 6, lambda i: p.get_quote("KRW-BTC"))
    assert results == [None] * 6
    assert len(errors) == 6 and len({id(e) for e in errors}) == 6  # one exception each
    assert all(
        isinstance(e, MarketDataError) and "Upbit request failed: no route" in str(e)
        for e in errors
    )
    assert len(fake.requests) == 1
    # The failure is not remembered: the next caller sends a new request.
    fake.gate = None
    assert p.get_quote("KRW-BTC") is not None


def test_waiters_share_a_retried_429_instead_of_each_retrying():
    p, fake, vt = make(script=[429])
    results, errors = hold_in_flight(p, fake, 10, lambda i: p.get_quote("KRW-SOL"))
    assert errors == [] and all(r == Quote("KRW-SOL", PRICES["KRW-SOL"], TRADED) for r in results)
    assert fake.statuses() == [429, 200] and vt.slept_ms == [WAIT_MS]


def distinct_history(p: UpbitProvider, i: int) -> list[Bar]:
    """A request no other caller makes (its own end day), so nothing can be shared."""
    end = date(2026, 11, 10) - timedelta(days=i)
    return p.get_history("KRW-BTC", end - timedelta(days=5), end)


def test_forty_different_requests_at_once_stay_under_the_limit_and_none_fails():
    p, fake, _ = make()
    results, errors = run_together(40, lambda i: distinct_history(p, i))
    assert errors == []
    assert all(len(r) == 6 for r in results)
    assert fake.statuses() == [200] * 40  # not one 429 to recover from
    # Starts 125 ms apart, one caller per slot: 8 a second, under Upbit's 10.
    assert fake.starts_ms("candles") == [i * STEP_MS for i in range(40)]
    assert STEP_MS == 125
    assert fake.busiest_second("candles") == 8 <= UPBIT_LIMIT


def test_the_same_burst_without_pacing_or_retry_fails_like_before(monkeypatch):
    """The control for the test above, and the behaviour before ISSUE-066 was fixed: with
    the spacing, the hold after a 429 and the retry all switched off, the fake refuses 30 of
    the 40, as Upbit would, and those callers get the error. So the fake's limit is real,
    and it is the pacing that keeps the burst under it."""
    monkeypatch.setattr(upbit_provider, "RATE_LIMIT_ATTEMPTS", 1)
    monkeypatch.setattr(Throttle, "hold", lambda self, seconds: None)
    p, fake, _ = make(min_interval=0.0)
    results, errors = run_together(40, lambda i: distinct_history(p, i))
    assert fake.busiest_second("candles") == 40 > UPBIT_LIMIT
    assert Counter(fake.statuses()) == {200: UPBIT_LIMIT, 429: 30}
    assert len(errors) == 30 and all(str(e) == RATE_LIMIT_MESSAGE for e in errors)
    assert sum(r is not None for r in results) == 10


def test_ticker_and_candles_are_paced_separately():
    """Upbit counts the two groups separately, so a queue of candle requests does not make
    a price wait."""
    p, fake, vt = make()
    for i in range(5):
        distinct_history(p, i)
    assert vt.slept_ms == [STEP_MS] * 4  # the five candle requests queued behind each other
    vt.slept_ms.clear()
    assert p.get_quote("KRW-BTC") is not None
    assert vt.slept_ms == []  # the ticker request did not wait
    assert [g for g, _, _, _ in fake.requests] == ["candles"] * 5 + ["ticker"]


def test_mixed_burst_like_a_first_home_load():
    """Prices for four coins from eight endpoints plus a 10-day refresh of each coin's
    candles from five of them, all at once: no error, one ticker request, and the candle
    requests under the limit."""
    p, fake, _ = make()
    window = (date(2026, 11, 1), date(2026, 11, 10))
    calls = [lambda s=s: p.get_quote(s) for s in list(TICKER_MARKETS) * 8]
    calls += [lambda s=s: p.get_history(s, *window) for s in list(TICKER_MARKETS) * 5]
    results, errors = hold_in_flight(p, fake, len(calls), lambda i: calls[i]())
    assert errors == [] and all(r for r in results)
    by_group = Counter(g for g, _, _, _ in fake.requests)
    assert by_group == {"ticker": 1, "candles": 4}  # one per coin, shared by its five callers
    assert set(fake.statuses()) == {200}
    assert fake.starts_ms("candles") == [0, STEP_MS, 2 * STEP_MS, 3 * STEP_MS]
    assert fake.busiest_second("candles") <= UPBIT_LIMIT


# --- the throttle itself ---------------------------------------------------------------------


def test_throttle_spaces_starts_and_sleeps_only_when_needed():
    vt = VirtualTime()
    throttle = Throttle(0.125, clock=vt.now, sleep=vt.sleep)
    starts = []
    for _ in range(4):
        throttle.wait()
        starts.append(vt.elapsed_ms())
    assert starts == [0, 125, 250, 375]
    assert vt.slept_ms == [125] * 3
    vt.sleep(5.0)  # the caller was busy elsewhere for a while
    vt.slept_ms.clear()
    throttle.wait()
    assert vt.slept_ms == []  # the gate has been open for long: no wait


def test_throttle_hold_closes_the_gate_but_never_reopens_it_early():
    vt = VirtualTime()
    throttle = Throttle(0.125, clock=vt.now, sleep=vt.sleep)
    throttle.hold(1.0)
    throttle.wait()
    assert vt.elapsed_ms() == 1000
    throttle.hold(0.01)  # shorter than the spacing already reserved
    throttle.wait()
    assert vt.elapsed_ms() == 1125


def test_throttle_gives_each_of_many_threads_its_own_slot():
    vt = VirtualTime()
    throttle = Throttle(0.125, clock=vt.now, sleep=vt.sleep)
    results, errors = run_together(50, lambda i: (throttle.wait(), vt.elapsed_ms())[1])
    assert errors == []
    assert sorted(results) == [i * 125 for i in range(50)]


@pytest.mark.parametrize("interval", [0.1, 0.3, 1 / 3, 0.07])
def test_throttle_with_an_interval_floats_cannot_hold_exactly(interval):
    """0.1 and 1/3 have no exact binary form, so the slots drift by a few 1e-13 s. Counted
    in whole milliseconds that never shows: 200 starts land where integer arithmetic says."""
    vt = VirtualTime()
    throttle = Throttle(interval, clock=vt.now, sleep=vt.sleep)
    starts = []
    for _ in range(200):
        throttle.wait()
        starts.append(vt.elapsed_ms())
    assert starts[0] == 0 and starts == sorted(starts)
    steps = {b - a for a, b in zip(starts, starts[1:], strict=False)}
    assert steps <= {ms(interval) - 1, ms(interval), ms(interval) + 1}  # within a millisecond
    assert abs(starts[-1] - 199 * interval * 1000) <= 100  # and no drift worth the name


def test_providers_built_without_test_hooks_share_the_process_throttles():
    """The limit is per IP address: two provider objects in one process (the app's and, say,
    a script's) must pace against the same clock."""
    a, b = UpbitProvider(http=object()), UpbitProvider(http=object())
    assert a._throttles is b._throttles is upbit_provider._PROCESS_THROTTLES
    assert a._throttles.group("/ticker") is b._throttles.group("/ticker")
    assert a._throttles.group("/ticker") is not a._throttles.group("/candles/days")
    assert ms(a._throttles.group("/ticker").interval) == STEP_MS == 125
    assert a._flights is not b._flights
    vt = VirtualTime()
    private = UpbitProvider(http=object(), sleep=vt.sleep, clock=vt.now)
    assert private._throttles is not upbit_provider._PROCESS_THROTTLES


# --- which clock ------------------------------------------------------------------------------


def test_default_pacing_reads_the_monotonic_clock_never_the_wall_clock():
    """Left alone, the provider paces by `time.monotonic` and `time.sleep`. The monotonic
    clock does not follow the date or the wall clock, so a clock change (a time sync, a
    time zone or daylight-saving switch, a test that moves the date) cannot stretch or
    skip a wait."""
    import time

    for throttle in (
        Throttle(MIN_INTERVAL),
        upbit_provider._Throttles(MIN_INTERVAL).group("/ticker"),
    ):
        assert throttle.clock is time.monotonic
        assert throttle.sleep is time.sleep


def test_provider_given_a_clock_never_reaches_for_the_real_one(monkeypatch):
    """Retries, a hold and paged history, with the module's own `time` rigged to fail: the
    clock and sleep the provider was given are the only ones it uses."""
    from types import SimpleNamespace

    rigged = SimpleNamespace(monotonic=_real_clock_used, sleep=_real_clock_used)
    monkeypatch.setattr(upbit_provider, "time", rigged)
    p, fake, vt = make(script=[429, 429])
    assert p.get_quote("KRW-BTC") is not None
    assert len(p.get_history("KRW-BTC", date(2025, 1, 1), date(2026, 11, 10))) == 679
    assert fake.statuses() == [429, 429, 200] + [200] * 4
    assert vt.slept_ms == [WAIT_MS, WAIT_MS] + [STEP_MS] * 3


def test_the_guard_fails_a_request_paced_by_the_real_clock():
    """What `no_real_clock` is for: a provider built without the test hooks would wait on
    the real clock, and in this file that is an error, not a slow test."""
    fake = FakeUpbit(VirtualTime())
    unhooked = UpbitProvider(http=httpx.Client(transport=httpx.MockTransport(fake)))
    with pytest.raises(AssertionError, match="real clock"):
        unhooked.get_quote("KRW-BTC")
    assert fake.requests == []  # it failed before anything was sent


def test_fake_upbit_refuses_the_eleventh_request_of_a_second():
    """The fake's limit, checked on its own so the tests above mean something."""
    vt = VirtualTime()
    fake = FakeUpbit(vt)
    client = httpx.Client(transport=httpx.MockTransport(fake))
    for _ in range(12):
        client.get("https://api.upbit.com/v1/ticker", params={"markets": "KRW-BTC"})
    assert fake.statuses() == [200] * 10 + [429] * 2
    limited = client.get("https://api.upbit.com/v1/ticker", params={"markets": "KRW-BTC"})
    assert json.loads(limited.text) == {"name": "too_many_requests"}
    assert limited.headers["Remaining-Req"] == "group=ticker; min=600; sec=0"
    assert "Retry-After" not in limited.headers
    vt.sleep(1.0)
    again = client.get("https://api.upbit.com/v1/ticker", params={"markets": ALL_MARKETS})
    assert again.status_code == 200
    # Candles are counted separately.
    params = {"market": "KRW-BTC", "count": 1, "to": "2026-11-11T00:00:00"}
    assert client.get("https://api.upbit.com/v1/candles/days", params=params).status_code == 200
