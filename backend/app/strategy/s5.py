"""S5: hold half of an index in a boom's overheated phase (registered in STRATEGIES.md).

One rule for every index and every era (the "pooled" reading of past booms). Per symbol,
on its own bars, with c(D) the split-adjusted close (USD, dividends not included):

    R2(D)  = c(D) / c(D - n bars) - 1          n = 504 (stocks, indices), 730 (coins)
    MA(D)  = mean of the last 200 closes, D included
    full -> half  when R2(D) > 1.00 and c(D) / MA(D) > 1.30
    half -> full  when c(D) / MA(D) < 1.00
    otherwise the state is kept;  f(D) = 0.5 (half) or 1 (full)

All three comparisons are strict; values within a relative 1e-12 of a threshold count as
equal to it (not across). The state starts "full" on the symbol's first bar and is
replayed bar by bar, so f(D) depends only on closes up to D and never on where a backtest
window starts. Before n bars (and 200 bars) of history exist the entry test is false.
Closes that are not positive finite numbers, duplicate dates or unsorted dates raise.

Every value here is fixed by the registration. Changing one after seeing results is a new
strategy configuration: raise STRATEGY_CONFIGS_TRIED and log it in STRATEGIES.md.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from app.forecast.panel import AssetClass
from app.strategy.timing import as_dates

NAME = "S5"
KRW_SYMBOLS = ("QQQ", "SPY", "BTC-USD")
ERA_SYMBOLS = ("^IXIC", "^GSPC")

FULL, HALF = "full", "half"


@dataclass(frozen=True)
class S5Config:
    name: str = NAME
    # Two years of the symbol's own bars: about 504 NYSE sessions, 730 coin days.
    two_year_bars: Mapping[AssetClass, int] = field(
        default_factory=lambda: {"stock": 504, "crypto": 730}
    )
    ma_bars: int = 200
    boom_return: float = 1.00  # R2 above +100%
    overheat_ratio: float = 1.30  # close above 1.30 x MA
    exit_ratio: float = 1.00  # back to full below MA
    cut_fraction: float = 0.5
    tolerance: float = 1e-12  # relative float noise treated as equality


def s5() -> S5Config:
    """The registered configuration."""
    return S5Config()


def _over(value: float, threshold: float, tol: float) -> bool:
    return math.isfinite(value) and value > threshold * (1 + tol)


def _under(value: float, threshold: float, tol: float) -> bool:
    return math.isfinite(value) and value < threshold * (1 - tol)


def enters(growth: float, ratio: float, config: S5Config) -> bool:
    """The full -> half test. `growth` = c(D) / c(D - n) (so R2 = growth - 1) and
    `ratio` = c(D) / MA(D); NaN (not enough history) is never an entry."""
    return _over(growth, 1 + config.boom_return, config.tolerance) and _over(
        ratio, config.overheat_ratio, config.tolerance
    )


def exits(ratio: float, config: S5Config) -> bool:
    """The half -> full test: the close below its 200-bar average."""
    return _under(ratio, config.exit_ratio, config.tolerance)


def step(state: str, growth: float, ratio: float, config: S5Config) -> str:
    """The state after D's close from the state after D-1's close."""
    if state == FULL:
        return HALF if enters(growth, ratio, config) else FULL
    if state == HALF:
        return FULL if exits(ratio, config) else HALF
    raise ValueError(f"unknown S5 state: {state!r}")


def _closes(closes: pd.Series) -> pd.Series:
    if not isinstance(closes, pd.Series):
        raise TypeError("closes must be a pandas Series indexed by date")
    c = pd.Series(closes.to_numpy(dtype=float), index=as_dates(closes.index))
    bad = ~c.map(lambda v: math.isfinite(v) and v > 0)
    if bad.any():
        raise ValueError(f"close is not a positive number on {c.index[bad.to_numpy()][0].date()}")
    return c


def frame(
    closes: pd.Series, asset_class: AssetClass, config: S5Config | None = None
) -> pd.DataFrame:
    """The rule replayed over a symbol's whole history: close, growth (1 + R2), ma, ratio,
    state and fraction for every bar. Row D uses closes up to D only."""
    config = config or s5()
    if asset_class not in config.two_year_bars:
        raise ValueError(f"unknown asset class: {asset_class!r}")
    c = _closes(closes)
    n = int(config.two_year_bars[asset_class])
    ma = c.rolling(config.ma_bars, min_periods=config.ma_bars).mean()
    growth = c / c.shift(n)
    ratio = c / ma
    states: list[str] = []
    state = FULL
    for g, r in zip(growth.to_numpy(), ratio.to_numpy(), strict=True):
        state = step(state, float(g), float(r), config)
        states.append(state)
    out = pd.DataFrame({"close": c, "growth": growth, "ma": ma, "ratio": ratio})
    out["state"] = states
    out["fraction"] = [config.cut_fraction if s == HALF else 1.0 for s in states]
    out["evaluable"] = growth.notna() & ma.notna()
    return out


def fractions(
    closes: pd.Series, asset_class: AssetClass, config: S5Config | None = None
) -> pd.Series:
    """f(D) for every bar of `closes` (0.5 in the overheated phase, else 1)."""
    out = frame(closes, asset_class, config)["fraction"]
    return out.rename(NAME)


def first_evaluable(
    closes: pd.Series, asset_class: AssetClass, config: S5Config | None = None
) -> pd.Timestamp | None:
    """First bar on which the entry test can be true (enough history for R2 and MA)."""
    ok = frame(closes, asset_class, config)["evaluable"]
    return ok.index[ok.to_numpy()][0] if ok.any() else None
