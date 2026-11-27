"""Trading calendars: when a daily bar is final, and which dates are trading days.

US stocks follow the NYSE calendar (holidays and 13:00 ET early closes). Coins trade 24/7
and their daily bars close at 00:00 UTC; the USD/KRW series is treated the same way.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd

from app.data.assets import FX_USDKRW, trades_every_day

# Which dates a symbol is expected to have a bar on: NYSE sessions (stocks, ETFs, US
# indices), every day (coins, Upbit markets), or weekdays (Yahoo FX, which also skips some
# London holidays).
CalendarKind = Literal["xnys", "daily", "weekdays"]

NEW_YORK = ZoneInfo("America/New_York")
REGULAR_CLOSE = time(16, 0)
SETTLE_DELAY = timedelta(minutes=30)
# The calendar starts here instead of exchange_calendars' default (20 years back), so the
# long index histories (`assets.INTERNAL_INDEXES`, ^GSPC from 1927-12-30) are checked against
# real NYSE sessions: the 1933 bank holiday, the 2001-09-11 closure, old holidays such as
# Lincoln's Birthday (see `_sessions`). Weekdays stood in for sessions before 2006, which
# made every old holiday look missing. Saturday sessions (the NYSE traded Saturday mornings
# until 1952) are not modelled, and Yahoo's ^GSPC has no Saturday bars either (checked
# 2026-11: 0 weekend bars in 1927-12-30..2026-11-25), so the two agree.
CALENDAR_START = "1927-01-01"


@lru_cache
def _nyse():
    # Imported lazily: building the calendar takes well under a second.
    import exchange_calendars as xc

    return xc.get_calendar("XNYS", start=CALENDAR_START)


@lru_cache
def _sessions() -> frozenset[date]:
    """NYSE sessions in the calendar's window, as dates.

    exchange_calendars 4.13 leaves its regular holidays out of the session list only from
    1970-01-01 on. Before that, New Year's Day, Christmas, Lincoln's Birthday, Election Day
    and the rest are listed as sessions (426 dates in 1927-1969), while its ad hoc closures
    (the 1933 bank holiday, 1945 V-J days) are applied. Its holiday rules give the right
    dates, so they are removed here; from 1970 on this removes nothing. Checked 2026-11
    against Yahoo ^GSPC 1927-12-30..2026-11-25: every session has a bar and no bar falls on a
    non-session.
    """
    cal = _nyse()
    sessions = pd.DatetimeIndex(cal.sessions).tz_localize(None)
    holidays = pd.DatetimeIndex(
        cal.regular_holidays.holidays(cal.first_session, cal.last_session)
    ).normalize()
    return frozenset(sessions[~sessions.isin(holidays)].date)


def is_24_7(symbol: str) -> bool:
    return trades_every_day(symbol) or symbol == FX_USDKRW


def _in_window(ts: pd.Timestamp) -> bool:
    cal = _nyse()
    return bool(cal.first_session <= ts <= cal.last_session)


def _is_session(d: date) -> bool:
    if _in_window(pd.Timestamp(d)):
        return d in _sessions()
    # Outside the calendar's window (before CALENDAR_START, or more than a year ahead):
    # weekdays only.
    return d.weekday() < 5


def nyse_close_utc(d: date) -> datetime | None:
    """Session close for a NYSE trading day (early closes included); None on holidays."""
    if not _is_session(d):
        return None
    ts = pd.Timestamp(d)
    if not _in_window(ts):
        return datetime.combine(d, REGULAR_CLOSE, tzinfo=NEW_YORK).astimezone(UTC)
    return _nyse().session_close(ts).to_pydatetime()


def us_close_utc(d: date) -> datetime:
    """The close that news published on New York date `d` is measured against."""
    close = nyse_close_utc(d)
    if close is not None:
        return close
    return datetime.combine(d, REGULAR_CLOSE, tzinfo=NEW_YORK).astimezone(UTC)


@dataclass(frozen=True)
class Closure:
    """A weekday on which the NYSE is closed or closes early (`close_utc` set, UTC-aware)."""

    date: date
    kind: Literal["holiday", "early_close"]
    close_utc: datetime | None


def upcoming_closures(start: date, days: int) -> list[Closure]:
    """NYSE holidays and early closes among the weekdays in [start, start + days). Offline."""
    out: list[Closure] = []
    for i in range(max(0, days)):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        close = nyse_close_utc(d)
        if close is None:
            out.append(Closure(d, "holiday", None))
        elif close.astimezone(NEW_YORK).time() < REGULAR_CLOSE:
            out.append(Closure(d, "early_close", close))
    return out


def bar_is_final(symbol: str, bar_date: date, now_utc: datetime) -> bool:
    """True once the bar for `bar_date` can no longer change (its session has closed)."""
    if is_24_7(symbol):
        return now_utc >= datetime.combine(bar_date + timedelta(days=1), time.min, tzinfo=UTC)
    close = nyse_close_utc(bar_date)
    if close is None:
        return True  # no session that day, so nothing in progress
    # The closing auction print and final volume reach Yahoo a little after the bell.
    return now_utc >= close + SETTLE_DELAY


def calendar_kind(symbol: str) -> CalendarKind:
    if symbol == FX_USDKRW:
        return "weekdays"
    return "daily" if trades_every_day(symbol) else "xnys"


def expected_dates(symbol: str, start: date, end: date) -> list[date]:
    """Dates in [start, end] on which `symbol` should have a daily bar."""
    if end < start:
        return []
    days = pd.date_range(start, end, freq="D")
    kind = calendar_kind(symbol)
    if kind == "daily":
        return [d.date() for d in days]
    if kind == "weekdays":
        return [d.date() for d in days if d.dayofweek < 5]
    cal = _nyse()
    lo, hi = cal.first_session, cal.last_session
    sessions = _sessions()
    # Outside the calendar's window: weekdays, as in _is_session.
    return [d.date() for d in days if (d.date() in sessions if lo <= d <= hi else d.dayofweek < 5)]


def last_final_date(symbol: str, on_or_before: date, now_utc: datetime) -> date | None:
    """The newest date up to `on_or_before` whose bar should exist and be final by now."""
    for d in reversed(expected_dates(symbol, on_or_before - timedelta(days=14), on_or_before)):
        if bar_is_final(symbol, d, now_utc):
            return d
    return None


def next_trading_dates(symbol: str, after: date, n: int) -> list[date]:
    """The next n dates with a bar after `after` (NYSE sessions for stocks)."""
    if is_24_7(symbol):
        return [after + timedelta(days=i) for i in range(1, n + 1)]
    out: list[date] = []
    d = after
    while len(out) < n:
        d += timedelta(days=1)
        if _is_session(d):
            out.append(d)
    return out
