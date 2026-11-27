"""S3: the seasonal rule "Sell in May" (registered in docs/dev/STRATEGIES.md).

Hold the index from November through April, cash from May through October:

    f(D) = 1 if the calendar month of D is Nov, Dec, Jan, Feb, Mar or Apr, else 0

Only the date D is read, never a price or the exchange calendar, so a decision cannot see
the future and the same rule runs on 1928 index data. With next-bar fills the position is
bought at the second November session's open and sold at the second May session's open.

Every value here is fixed by the registration. Changing one after seeing results is a new
strategy configuration: raise STRATEGY_CONFIGS_TRIED and log it in STRATEGIES.md.
"""

from collections.abc import Iterable
from datetime import date

import pandas as pd

from app.strategy.timing import as_dates

NAME = "S3"
HELD_MONTHS = frozenset({11, 12, 1, 2, 3, 4})
# Instruments of the two scoring layers (KRW judgement, USD era consistency).
KRW_SYMBOLS = ("SPY",)
ERA_SYMBOLS = ("^GSPC",)


def fraction(day: date | pd.Timestamp) -> float:
    """Share of the base weight to hold after the close of `day`."""
    return 1.0 if pd.Timestamp(day).month in HELD_MONTHS else 0.0


def fractions(dates: Iterable) -> pd.Series:
    """f(D) for every date given (a symbol's bar dates), indexed by date."""
    idx = as_dates(dates)
    return pd.Series([fraction(d) for d in idx], index=idx, name=NAME, dtype=float)
