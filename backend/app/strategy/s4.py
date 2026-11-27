"""S4: the US presidential cycle (registered in docs/dev/STRATEGIES.md).

In a midterm-election year (a presidential election year + 2, i.e. year % 4 == 2, such as
2018, 2022, 2026) hold half of the base weight from April through October; hold all of it
otherwise:

    f(D) = 0.5 if year(D) % 4 == 2 and month(D) in Apr..Oct, else 1

US presidential elections have been held in every year divisible by four since 1792. Only
the date D is read, so a decision cannot see the future. With next-bar fills half is sold
at the second April session's open and bought back at the second November session's open.

Every value here is fixed by the registration. Changing one after seeing results is a new
strategy configuration: raise STRATEGY_CONFIGS_TRIED and log it in STRATEGIES.md.
"""

from collections.abc import Iterable
from datetime import date

import pandas as pd

from app.strategy.timing import as_dates

NAME = "S4"
MIDTERM_REMAINDER = 2
REDUCED_MONTHS = frozenset(range(4, 11))  # April through October
REDUCED_FRACTION = 0.5
KRW_SYMBOLS = ("SPY",)
ERA_SYMBOLS = ("^GSPC",)


def is_midterm_year(year: int) -> bool:
    return int(year) % 4 == MIDTERM_REMAINDER


def fraction(day: date | pd.Timestamp) -> float:
    """Share of the base weight to hold after the close of `day`."""
    t = pd.Timestamp(day)
    if is_midterm_year(t.year) and t.month in REDUCED_MONTHS:
        return REDUCED_FRACTION
    return 1.0


def fractions(dates: Iterable) -> pd.Series:
    """f(D) for every date given (a symbol's bar dates), indexed by date."""
    idx = as_dates(dates)
    return pd.Series([fraction(d) for d in idx], index=idx, name=NAME, dtype=float)
