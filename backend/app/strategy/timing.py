"""Shared pieces of the calendar and boom rules S3-S5 (registered in docs/dev/STRATEGIES.md).

Pure functions: no database, no network. Each rule gives a symbol a holding fraction f(D)
for every bar date D, decided from what was known at D's close (S3 and S4 use the date
alone, S5 the closes up to D). A wrapper's target weight for the symbol is its base weight
x f(D); the rest stays cash. Fills are the backtest engine's: the next bar's open.

Everything here is fixed by the registration. Changing a rule after seeing results is a
new strategy configuration: raise STRATEGY_CONFIGS_TRIED and log it in STRATEGIES.md.
"""

import math
from collections.abc import Iterable, Mapping

import pandas as pd

DECISION_COLUMNS = ["date", "symbol", "weight"]


def as_dates(dates: Iterable) -> pd.DatetimeIndex:
    """Normalized, strictly increasing dates; anything else raises (fail closed)."""
    idx = pd.DatetimeIndex(pd.to_datetime(list(dates))).normalize()
    if idx.has_duplicates:
        raise ValueError("dates contain duplicates")
    if not idx.is_monotonic_increasing:
        raise ValueError("dates are not sorted")
    return idx


def check_fractions(f: pd.Series) -> pd.Series:
    """A copy of a rule's output with a clean date index and values in [0, 1]."""
    if not isinstance(f, pd.Series):
        raise TypeError("fractions must be a pandas Series indexed by date")
    out = pd.Series(f.to_numpy(dtype=float), index=as_dates(f.index), name=f.name)
    bad = ~out.map(lambda v: math.isfinite(v) and 0.0 <= v <= 1.0)
    if bad.any():
        raise ValueError(f"fraction outside [0, 1] on {out.index[bad.to_numpy()][0].date()}")
    return out


def _check_base(base: Mapping[str, float]) -> dict[str, float]:
    out = {str(s): float(w) for s, w in base.items()}
    if not out:
        raise ValueError("no base weights")
    if not all(math.isfinite(w) and w >= 0 for w in out.values()):
        raise ValueError("base weights must be finite and non-negative")
    if sum(out.values()) > 1 + 1e-9:
        raise ValueError("base weights add up to more than 1 (leverage)")
    return out


def decisions(
    fractions: Mapping[str, pd.Series],
    base: Mapping[str, float],
    start,
    end,
    *,
    rebalance_dates: Iterable = (),
) -> pd.DataFrame:
    """Backtest decisions [date, symbol, weight] for a wrapper: weight = base x f.

    A symbol gets a row on `start`, on every date in (start, end] where its f changes, and
    on every rebalance date in [start, end] (the baseline's month ends, so drift and
    dividend cash are reset on the same days as the buy-and-hold it is compared with).
    The f of a date is the latest one at or before it; a symbol with no f yet on that
    date gets no row. Symbols of `base` without fractions are held at f = 1 throughout.
    """
    weights = _check_base(base)
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if end < start:
        raise ValueError("end is before start")
    unknown = set(fractions) - set(weights)
    if unknown:
        raise ValueError(f"fractions for symbols without a base weight: {sorted(unknown)}")
    rebalance = [d for d in as_dates(sorted(set(pd.to_datetime(list(rebalance_dates)))))
                 if start <= d <= end]  # fmt: skip
    rows: list[tuple[pd.Timestamp, str, float]] = []
    for symbol, w in weights.items():
        if symbol not in fractions:
            rows += [(d, symbol, w) for d in sorted({start, *rebalance})]
            continue
        f = check_fractions(fractions[symbol])
        inside = f[(f.index > start) & (f.index <= end)]
        before = f[f.index <= start]
        changed = inside.index[inside.ne(inside.shift(1)).to_numpy()]
        if len(before) and len(inside) and inside.iloc[0] == before.iloc[-1]:
            changed = changed[changed != inside.index[0]]
        for d in sorted({start, *rebalance, *changed}):
            known = f[f.index <= d]
            if len(known):
                rows.append((d, symbol, w * float(known.iloc[-1])))
    out = pd.DataFrame(rows, columns=DECISION_COLUMNS)
    return out.sort_values(["date", "symbol"], kind="stable", ignore_index=True)


def active_years(f: pd.Series) -> list[int]:
    """Calendar years in which the rule held less than the base on at least one day: the
    years its yearly consistency is judged on (falsification 4 of S3-S5)."""
    f = check_fractions(f)
    return sorted({int(d.year) for d in f.index[(f < 1.0).to_numpy()]})


def switches(f: pd.Series) -> pd.DataFrame:
    """Dates on which f changed, with the fraction before and after (a diagnostic)."""
    f = check_fractions(f)
    prev = f.shift(1)
    moved = prev.notna() & f.ne(prev)
    return pd.DataFrame(
        {"date": f.index[moved.to_numpy()], "before": prev[moved].to_numpy(),
         "after": f[moved].to_numpy()}
    )  # fmt: skip
