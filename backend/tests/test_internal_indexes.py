"""Long index histories (^GSPC, ^IXIC, ^NDX) for internal research only (plan M-A).

Internal code reaches them through `MarketDataService.get_history` into `price_bars`; no user
or API path accepts a "^" symbol; the 1929/1987 crash days are kept as real data; old NYSE
closures are calendar facts, not missing bars; and a backtest refuses to trade an index.
Offline: a stub provider with synthetic bars shaped like Yahoo's early index data.
"""

from datetime import UTC, date, datetime
from urllib.parse import quote

import pytest
from sqlalchemy import func, select

from app.data.assets import (
    FX_USDKRW_FIRST,
    INTERNAL_INDEXES,
    UnsupportedSymbolError,
    is_reference_index,
    normalize_symbol,
    resolve_symbol,
)
from app.data.calendar import CALENDAR_START, expected_dates, next_trading_dates, nyse_close_utc
from app.data.provider import Bar
from app.data.quality import check_bars, validate_bars
from app.db.models import AssetType, PriceBar
from app.forecast.data import bars_frame, load_daily
from app.services.market_data import MarketDataService, QuoteCache
from app.strategy.backtest import NotTradableError, instrument


def _bar(d: date, close: float, prev: float | None = None) -> Bar:
    # Early Yahoo index bars: no volume, and often no intraday range (open 0 or = close).
    opened = prev or close
    return Bar(d, opened, max(close, opened), min(close, opened), close, close, 0.0)


# 1987-10-16 (Fri) -> 10-19 (Mon, about -20.5%) -> 10-20, 10-21: synthetic levels.
CRASH = [
    _bar(date(1987, 10, 15), 298.08),
    _bar(date(1987, 10, 16), 282.70, 298.08),
    _bar(date(1987, 10, 19), 224.84, 282.70),
    _bar(date(1987, 10, 20), 236.83, 224.84),
    _bar(date(1987, 10, 21), 258.38, 236.83),
]
# 2001-09-07 (Fri), 09-10 (Mon), then the market was shut 09-11..09-14 and reopened 09-17.
NINE_ELEVEN = [
    _bar(date(2001, 9, 7), 1085.78),
    _bar(date(2001, 9, 10), 1092.54, 1085.78),
    _bar(date(2001, 9, 17), 1038.77, 1092.54),
]


class IndexStub:
    """Answers only for the bars it was given; records what was asked."""

    def __init__(self, bars: dict[str, list[Bar]]) -> None:
        self.bars = bars
        self.asked: list[str] = []

    def get_history(self, symbol, start, end):
        self.asked.append(symbol)
        return [b for b in self.bars.get(symbol, []) if start <= b.date <= end]

    def get_quote(self, symbol):
        return None

    def get_actions(self, symbol):
        return []


def _market(db, bars) -> tuple[MarketDataService, IndexStub]:
    stub = IndexStub(bars)
    now = datetime(2026, 10, 16, 23, 0, tzinfo=UTC)
    return MarketDataService(db, stub, QuoteCache(), now=lambda: now, utc_now=lambda: now), stub


def test_internal_indexes_are_reference_series():
    assert set(INTERNAL_INDEXES) == {"^GSPC", "^IXIC", "^NDX"}
    for symbol, (name, first) in INTERNAL_INDEXES.items():
        assert is_reference_index(symbol) and name and first.year < 1990
    assert not is_reference_index("SPY") and not is_reference_index("KRW=X")


@pytest.mark.parametrize("symbol", sorted(INTERNAL_INDEXES))
def test_users_cannot_name_an_index(symbol):
    with pytest.raises(UnsupportedSymbolError):
        normalize_symbol(AssetType.STOCK, symbol)
    with pytest.raises(UnsupportedSymbolError):
        resolve_symbol(symbol)


def test_public_api_refuses_index_symbols(client, db):
    s = quote("^GSPC", safe="")
    gets = [
        f"/api/market/{s}/history",
        f"/api/market/{s}/quote",
        f"/api/market/{s}/info",
        f"/api/fundamentals/{s}",
        f"/api/forecasts/{s}",
        f"/api/news/{s}",
        f"/api/portfolio/benchmark?symbols={s}",
        f"/api/coach/pretrade?symbol={s}&amount_krw=1000000",
    ]
    for path in gets:
        res = client.get(path)
        assert 400 <= res.status_code < 500, (path, res.status_code, res.text)
    res = client.post(
        "/api/transactions",
        json={
            "asset_type": "stock",
            "symbol": "^GSPC",
            "side": "buy",
            "trade_date": "2026-10-01",
            "quantity": "1",
            "price": "100",
        },
    )
    assert 400 <= res.status_code < 500
    # Nothing reached the cache through a user path.
    n = db.scalar(select(func.count()).select_from(PriceBar).where(PriceBar.symbol == "^GSPC"))
    assert n == 0


def test_internal_path_caches_the_long_history_and_keeps_the_crash(db):
    market, stub = _market(db, {"^GSPC": CRASH})
    rows = market.get_history("^GSPC", date(1987, 10, 1), date(1987, 10, 31), final_only=True)
    assert [r.date for r in rows] == [b.date for b in CRASH]
    assert stub.asked == ["^GSPC"]
    stored = db.scalar(select(func.count()).select_from(PriceBar).where(PriceBar.symbol == "^GSPC"))
    assert stored == len(CRASH)
    monday = next(r for r in rows if r.date == date(1987, 10, 19))
    assert monday.close / 282.70 - 1 == pytest.approx(-0.2047, abs=1e-3)


def test_validate_bars_keeps_crash_days_and_zero_volume():
    kept = validate_bars("^GSPC", CRASH)
    assert kept == CRASH  # nothing dropped, nothing rewritten


def test_quality_report_does_not_call_the_crash_bad_data():
    rep = check_bars("^GSPC", bars_frame(CRASH))
    # A -20.5% day is a log return of -0.229, inside the review threshold for NYSE series.
    assert rep.extreme_returns == []
    assert rep.missing == [] and rep.extra == []


def test_old_nyse_closures_are_calendar_facts():
    assert expected_dates("^GSPC", date(2001, 9, 7), date(2001, 9, 17)) == [
        date(2001, 9, 7),
        date(2001, 9, 10),
        date(2001, 9, 17),
    ]
    # The 1933 bank holiday: closed 1933-03-04 .. 03-14.
    march = expected_dates("^GSPC", date(1933, 3, 1), date(1933, 3, 16))
    assert march == [date(1933, 3, d) for d in (1, 2, 3, 15, 16)]


def test_strict_loader_accepts_an_old_closure_without_open(db):
    market, _ = _market(db, {"^GSPC": NINE_ELEVEN})
    out = load_daily(market, ["^GSPC"], date(2001, 9, 7), date(2001, 9, 17), require_open=False)
    assert list(out["^GSPC"].bars.index.date) == [b.date for b in NINE_ELEVEN]
    assert out["^GSPC"].missing == ()


@pytest.mark.parametrize("symbol", sorted(INTERNAL_INDEXES))
def test_backtest_refuses_to_trade_an_index(symbol):
    with pytest.raises(NotTradableError):
        instrument(symbol, "stock")
    assert instrument("SPY", "stock").venue == "us_stock"


# 1929-10-25 (Fri) -> 10-28 (Mon, about -12.9%) -> 10-29 (about -10.2%) -> 10-30 rebound.
# The NYSE also traded on Saturday 1929-10-26; Yahoo has no Saturday bars and the calendar
# does not model Saturday sessions, so the weekend is not a hole. Synthetic levels.
CRASH_1929 = [
    _bar(date(1929, 10, 24), 25.75),
    _bar(date(1929, 10, 25), 26.12, 25.75),
    _bar(date(1929, 10, 28), 22.74, 26.12),
    _bar(date(1929, 10, 29), 20.43, 22.74),
    _bar(date(1929, 10, 30), 22.99, 20.43),
]
# The 1933 bank holiday: last bar 03-03, reopening 03-15 (about +16.6%, a real day).
BANK_HOLIDAY = [
    _bar(date(1933, 3, 2), 5.65),
    _bar(date(1933, 3, 3), 5.84, 5.65),
    _bar(date(1933, 3, 15), 6.81, 5.84),
    _bar(date(1933, 3, 16), 6.93, 6.81),
]


def test_calendar_covers_every_internal_index():
    start = date.fromisoformat(CALENDAR_START)
    for first in (first for _, first in INTERNAL_INDEXES.values()):
        assert start < first
        assert expected_dates("^GSPC", first, first) == [first]  # each first bar is a session


@pytest.mark.parametrize("bars", [CRASH, CRASH_1929, BANK_HOLIDAY], ids=["1987", "1929", "1933"])
def test_real_extreme_days_and_closures_are_kept_and_not_flagged(bars):
    assert validate_bars("^GSPC", bars) == bars
    rep = check_bars("^GSPC", bars_frame(bars))
    assert rep.missing == [] and rep.extra == [] and rep.broken_ohlc == []
    assert rep.extreme_returns == []


def test_bank_holiday_gap_is_the_longest_gap_and_not_missing():
    rep = check_bars("^GSPC", bars_frame(BANK_HOLIDAY))
    assert rep.max_gap_days == 12
    assert rep.missing == []


def test_crash_days_pass_through_the_cache(db):
    market, _ = _market(db, {"^GSPC": CRASH_1929})
    rows = market.get_history("^GSPC", date(1929, 10, 1), date(1929, 10, 31), final_only=True)
    assert [r.date for r in rows] == [b.date for b in CRASH_1929]
    by_day = {r.date: r.close for r in rows}
    assert by_day[date(1929, 10, 28)] / by_day[date(1929, 10, 25)] - 1 == pytest.approx(
        -0.129, abs=1e-3
    )


@pytest.mark.parametrize(
    "holiday",
    [
        date(1928, 1, 2),  # New Year's Day observed (Jan 1 was a Sunday)
        date(1929, 2, 12),  # Lincoln's Birthday (until 1953)
        date(1928, 10, 12),  # Columbus Day (until 1953)
        date(1928, 11, 6),  # Election Day (every year until 1967)
        date(1950, 12, 25),
        date(1969, 12, 25),  # the last regular holiday the library leaves as a session
        date(1970, 12, 25),
    ],
)
def test_pre_1970_regular_holidays_are_not_sessions(holiday):
    # exchange_calendars 4.13 lists its pre-1970 regular holidays as sessions; calendar.py
    # removes them (checked against Yahoo ^GSPC, 2026-11).
    assert holiday.weekday() < 5
    assert expected_dates("^GSPC", holiday, holiday) == []
    assert nyse_close_utc(holiday) is None


def test_old_sessions_follow_real_nyse_days():
    # 1950: 249 weekday sessions, the same count as Yahoo's ^GSPC bars that year.
    assert len(expected_dates("^GSPC", date(1950, 1, 1), date(1950, 12, 31))) == 249
    # Saturday sessions (until 1952) are not modelled: Yahoo has no Saturday bars.
    assert expected_dates("^GSPC", date(1928, 1, 7), date(1928, 1, 7)) == []
    assert next_trading_dates("^GSPC", date(1933, 3, 3), 1) == [date(1933, 3, 15)]
    assert next_trading_dates("^GSPC", date(1927, 12, 30), 1) == [date(1928, 1, 3)]


def test_quality_report_marks_close_only_bars():
    # Early Yahoo index bars carry the close in every price field.
    old = [Bar(date(1961, 12, 29), 71.55, 71.55, 71.55, 71.55, 71.55, 0.0)]
    ranged = [Bar(date(1962, 1, 2), 71.55, 71.96, 70.71, 70.96, 70.96, 3.12e6)]
    rep = check_bars("^GSPC", bars_frame(old + ranged))
    assert rep.no_range == 1
    assert rep.first_range == date(1962, 1, 2)
    assert check_bars("^GSPC", bars_frame(old)).first_range is None


def test_won_rate_history_start_is_a_weekday():
    assert FX_USDKRW_FIRST.isoformat() == "2003-12-01"
    assert FX_USDKRW_FIRST.weekday() < 5
