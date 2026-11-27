"""Whether a backtested strategy beats its baselines: the pre-registered rule of D-015.

Gate ① (walk-forward, decides "candidate"):
  1. forecast edge: the signal's point-in-time edge held on enough decision dates,
  2. excess return over baselines ① and ② after costs and taxes: p = max(HAC t,
     stationary block bootstrap), Holm over the two baselines, x STRATEGY_CONFIGS_TRIED,
     below 0.05,
  3. net Sharpe above the volatility-matched baseline ① and Deflated Sharpe p < 0.05,
  4. excess over baseline ① with the same sign in two thirds of full-enough years,
  5. MDD <= 20% with the kill switch off (D-003),
  6. costs and taxes below half the profit before them.
Gate ② (the holdout, reference only) is opened once per strategy configuration through
`open_strategy_holdout`; only its MDD can reject. Gate ③ is the forward paper test.

S3-S5 (fixed timing rules without forecast input) have their own gate, `timing_gate`, and
the layer-2 era check on USD indices (`era_verdict`); see the end of this module.
"""

import hashlib
import json
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.forecast import cv, metrics
from app.strategy.backtest import BacktestResult, cost_share, sharpe
from app.strategy.risk import RiskLimits, adopt_strategy, max_drawdown

# Strategy configurations (signal rules and thresholds) tried on this data, the holdout
# included: the Bonferroni factor of the excess-return test and the N of the Deflated
# Sharpe (D-004). Raise it whenever a rule or threshold changes after seeing results and
# log the change in STRATEGIES.md.
# 2: S1-1w and S1-1m registered 2026-10-20 before any backtest.
# 3: S2-1d registered 2026-10-22 before any backtest (D-024; one configuration, its d1/d2
#    variants are diagnostics and not counted).
# 6: S3, S4 and S5 registered 2026-11-27T00:56Z before any backtest (plan M-A; one
#    configuration each: symbols, wrappers and scoring layers must all pass, never counted).
STRATEGY_CONFIGS_TRIED = 6

ALPHA = 0.05
MIN_YEAR_SHARE = 2 / 3
MAX_COST_SHARE = 0.5
# S1 falsification 1: rejected when 50% or more of the decision dates have no edge, so the
# edge must be on for strictly more than half of them.
MIN_EDGE_SHARE = 0.5
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_SAMPLES = 2000
# HAC lag for daily strategy returns (a week of overlap from weekly rebalancing).
RETURN_LAGS = 7


@dataclass
class ExcessTest:
    baseline: str
    days: int
    mean_daily: float
    hac_t: float
    hac_p: float
    bootstrap_p: float
    p_value: float  # the larger of the two
    p_adjusted: float = 1.0
    passed: bool = False


@dataclass
class SharpeTest:
    strategy_sharpe: float  # annualized
    baseline_sharpe: float
    stat: float
    p_value: float
    deflated_sr0: float  # benchmark daily Sharpe of the best of N unskilled trials
    deflated_p: float
    passed: bool = False


@dataclass
class GateVerdict:
    status: str  # "candidate" | "rejected"
    reasons: list[str]
    edge_share: float
    excess: dict[str, ExcessTest]
    sharpe: SharpeTest
    year_share: float
    years: int
    max_drawdown: float
    cost_share: float
    configs_tried: int
    checks: dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        return _finite(d)


def _finite(obj):
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_finite(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def _aligned(a: pd.Series, b: pd.Series) -> tuple[pd.Series, pd.Series]:
    a, b = a.align(b, join="inner")
    keep = a.notna() & b.notna()
    return a[keep], b[keep]


def excess_return_test(
    strategy: pd.Series,
    baseline: pd.Series,
    name: str = "baseline",
    *,
    lags: int = RETURN_LAGS,
    block: float = BOOTSTRAP_BLOCK,
    n_boot: int = BOOTSTRAP_SAMPLES,
    seed: int = 0,
) -> ExcessTest:
    """One-sided tests that daily strategy returns exceed the baseline's on common days."""
    s, b = _aligned(strategy, baseline)
    diff = (s - b).to_numpy(dtype=float)
    t, p_hac = metrics.mean_test(diff, lags)
    p_boot = metrics.stationary_bootstrap_p(diff, block, n_boot, seed)
    return ExcessTest(
        name, len(diff), float(diff.mean()) if len(diff) else 0.0, t, p_hac, p_boot,
        max(p_hac, p_boot),
    )  # fmt: skip


def sharpe_test(
    strategy: pd.Series,
    baseline: pd.Series,
    *,
    n_trials: int = STRATEGY_CONFIGS_TRIED,
    lags: int = RETURN_LAGS,
) -> SharpeTest:
    s, b = _aligned(strategy, baseline)
    _, stat, p = metrics.sharpe_difference(s.to_numpy(), b.to_numpy(), lags)
    _, sr0, dp = metrics.deflated_sharpe(s.to_numpy(), n_trials)
    ann = np.sqrt(365)

    def sr(x: pd.Series) -> float:
        sd = x.std(ddof=0)
        return float(x.mean() / sd * ann) if sd > 0 else 0.0

    return SharpeTest(sr(s), sr(b), stat, p, sr0, dp)


def year_consistency(strategy: pd.Series, baseline: pd.Series) -> tuple[float, int]:
    s, b = _aligned(strategy, baseline)
    return metrics.year_share(s - b)


def volatility_scale(strategy: pd.Series, baseline: pd.Series) -> float:
    """Exposure k <= 1 that gives baseline weights x k (rest cash) the strategy's realized
    volatility. Capped at 1: no leverage, even for a benchmark."""
    s, b = _aligned(strategy, baseline)
    sb = float(b.std())
    if sb <= 0:
        return 1.0
    return float(min(1.0, float(s.std()) / sb))


def adoption_gate(
    strategy: BacktestResult,
    baseline_1: BacktestResult,
    baseline_2: BacktestResult,
    vol_matched_1: BacktestResult,
    *,
    edge_share: float,
    limits: RiskLimits,
    configs_tried: int = STRATEGY_CONFIGS_TRIED,
    seed: int = 0,
    ablation: BacktestResult | None = None,
    symbol_dm: Mapping[str, float] | None = None,
) -> GateVerdict:
    """D-015 gate ① on walk-forward backtests run over the same days with the same costs.

    `edge_share` is the share of decision dates on which the point-in-time edge was on.
    `limits` is required (`RiskLimits.from_settings(settings)`), never the defaults quietly.
    Extra conditions a strategy registered (stricter, never replacing 1-6):
    - `ablation`: the same rule fed by the baseline forecast (S2: ewma_t widths); the
      strategy's net Sharpe must be above it (point estimate, S2 falsification 7),
    - `symbol_dm`: walk-forward DM statistic per traded symbol; each must be above 0
      (S2 falsification 8).
    """
    r = strategy.returns
    excess = {
        "baseline_1": excess_return_test(r, baseline_1.returns, "baseline_1", seed=seed),
        "baseline_2": excess_return_test(r, baseline_2.returns, "baseline_2", seed=seed),
    }
    adjusted = metrics.holm({k: e.p_value for k, e in excess.items()})
    for k, e in excess.items():
        e.p_adjusted = min(1.0, adjusted[k] * configs_tried)
        e.passed = e.p_adjusted < ALPHA
    sh = sharpe_test(r, vol_matched_1.returns, n_trials=configs_tried)
    sh.passed = sh.strategy_sharpe > sh.baseline_sharpe and sh.deflated_p < ALPHA
    share, years = year_consistency(r, baseline_1.returns)
    mdd = max_drawdown(np.r_[strategy.initial_capital_krw, strategy.equity.to_numpy()])
    mdd_verdict = adopt_strategy(mdd, limits)
    costs = cost_share(strategy)
    checks = {
        "1_forecast_edge": edge_share > MIN_EDGE_SHARE,
        "2_excess_baseline_1": excess["baseline_1"].passed,
        "2_excess_baseline_2": excess["baseline_2"].passed,
        "3_risk_adjusted": sh.passed,
        "4_yearly_consistency": years > 0 and share >= MIN_YEAR_SHARE,
        "5_max_drawdown": mdd_verdict.adopted,
        "6_costs": costs < MAX_COST_SHARE,
    }
    if ablation is not None:
        s, a = _aligned(r, ablation.returns)
        ss, sa = sharpe(s), sharpe(a)
        # Equal is not better; a Sharpe that cannot be computed rejects (S2 N-6).
        checks["7_beats_ablation"] = math.isfinite(ss) and math.isfinite(sa) and ss > sa
    if symbol_dm is not None:
        checks["8_traded_symbol_dm"] = bool(symbol_dm) and all(
            math.isfinite(v) and v > 0 for v in symbol_dm.values()
        )
    reasons = [k for k, ok in checks.items() if not ok]
    return GateVerdict(
        status="candidate" if not reasons else "rejected",
        reasons=reasons,
        edge_share=edge_share,
        excess=excess,
        sharpe=sh,
        year_share=share,
        years=years,
        max_drawdown=mdd,
        cost_share=costs,
        configs_tried=configs_tried,
        checks=checks,
    )


def holdout_mdd_ok(holdout: BacktestResult, *, limits: RiskLimits) -> bool:
    """D-015 ②: the only holdout result that can reject (a stricter direction)."""
    mdd = max_drawdown(np.r_[holdout.initial_capital_krw, holdout.equity.to_numpy()])
    return adopt_strategy(mdd, limits).adopted


# --- segments and the holdout -----------------------------------------------------------


def strategy_config_hash(config: dict) -> str:
    raw = json.dumps(config, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class HoldoutAccess:
    """Proof that a strategy's holdout look was logged; needed to get holdout dates."""

    config_hash: str
    entry: dict


def walk_forward_window(first: date, data_end: date) -> tuple[date, date]:
    """Days a walk-forward backtest may cover: up to the day before the holdout."""
    last = min(data_end, pd.Timestamp(cv.HOLDOUT_START).date() - timedelta(days=1))
    if last < first:
        raise ValueError("no walk-forward days before the holdout")
    return first, last


def walk_forward_decision_end(oos: pd.DataFrame) -> date:
    """Last date a walk-forward decision may be taken: the newest walk-forward OOS row.

    Walk-forward rows stop `horizon_days` before the holdout (ISSUE-029). A decision date
    after the last row would find no rows and sell the class (S1's too_few_assets; the
    baseline ② rule does the same), so decisions of the strategy and of baseline ② are
    cut here; the simulation itself still runs to the day before the holdout
    (`walk_forward_window`), holding the last decision's positions.
    """
    wf = oos[oos["segment"] == "walk_forward"]
    if wf.empty:
        raise ValueError("no walk-forward rows")
    return pd.Timestamp(wf["date"].max()).date()


def holdout_window(access: HoldoutAccess, data_end: date) -> tuple[date, date]:
    if not isinstance(access, HoldoutAccess):
        raise cv.HoldoutViewError("the holdout needs an access from open_strategy_holdout")
    return pd.Timestamp(cv.HOLDOUT_START).date(), data_end


def open_strategy_holdout(
    config: dict,
    data_end: date,
    *,
    configs_tried: int = STRATEGY_CONFIGS_TRIED,
    note: str = "",
    path: Path = cv.HOLDOUT_LOG,
) -> HoldoutAccess:
    """Log the single holdout look of a strategy configuration (D-007) or refuse it."""
    h = strategy_config_hash(config)
    entry = cv.open_holdout(
        "strategy",
        h,
        holdout_start=cv.HOLDOUT_START,
        data_end=str(data_end),
        configs_tried=configs_tried,
        note=note,
        path=path,
    )
    return HoldoutAccess(h, entry)


def edge_share(statuses) -> float:
    """Share of edge lookups that were on. Pass one lookup per (decision date, asset class)
    in the walk-forward decision window, both classes together, the early dates that are
    structurally `insufficient_history` included (S1 falsification 1, read literally)."""
    statuses = list(statuses)
    if not statuses:
        return 0.0
    return sum(1 for s in statuses if s.edge) / len(statuses)


def symbol_dm(oos: pd.DataFrame, symbol: str, kind: str = "vol", lags: int = 5) -> float:
    """Walk-forward DM statistic of one symbol's rows for a comparison kind (S2
    falsification 8: the class edge must also hold, as a point estimate, for what is
    traded). Holdout rows are dropped first, so this never looks at the holdout."""
    from app.forecast.report import COMPARISON_SPECS, compare

    spec = next(s for s in COMPARISON_SPECS if s[0] == kind)
    rows = oos[(oos["segment"] == "walk_forward") & (oos["symbol"] == symbol)]
    if rows.empty:
        return math.nan
    return compare(rows, spec[1], spec[2], spec[3], lags).dm_stat


# --- S3-S5: fixed timing rules scored on indices (STRATEGIES.md "S3~S5 공통") ------------
#
# The rules take no forecast input, so gate ①-1 does not apply. It is recorded as "not
# applicable" and never as a pass; a rule needs at least one judged symbol (layer 1) and
# the era check on USD indices (layer 2, falsification 7) instead. `adoption_gate` above is
# left as it was for S1 and S2.

FORECAST_EDGE_NOT_APPLICABLE = "not applicable: no forecast input (S3-S5 falsification 1)"
FORWARD_TEST_PENDING = "gate ③, the 26-week forward paper test (falsification 8), runs apart"
HOLDOUT_PENDING = "holdout not opened: falsification 5 is judged on layer 1 only so far"


def _two_thirds(hits: int, n: int) -> bool:
    """hits / n >= 2/3 in integers (no float edge at 4/6, 6/9)."""
    return n > 0 and 3 * hits >= 2 * n


@dataclass
class TimingWrapper:
    """One wrapper of a timing rule over layer 1 and what falsifications 2-6 compare it with.

    `hold` is the same index held (single-index wrapper) or baseline ① (the ① wrapper),
    `vol_matched` that comparison scaled with cash to the wrapper's realized volatility,
    `active_years` the calendar years in which some f of the wrapper was below 1
    (`timing.active_years`, the union over symbols for a wrapper with two), `holdout` the
    same wrapper over the holdout once that look was logged (its MDD can only reject).
    """

    name: str
    strategy: BacktestResult
    hold: BacktestResult
    vol_matched: BacktestResult
    active_years: Collection[int]
    holdout: BacktestResult | None = None


@dataclass
class TimingVerdict:
    status: str  # "candidate" | "rejected"
    reasons: list[str]
    checks: dict[str, bool]
    not_applicable: dict[str, str]
    pending: list[str]
    judged: list[str]
    excess: dict[str, ExcessTest]
    sharpe: dict[str, SharpeTest]
    years: dict[str, dict]
    max_drawdown: dict[str, float]
    holdout_max_drawdown: dict[str, float | None]
    cost_share: dict[str, float]
    era: dict | None
    configs_tried: int

    def to_dict(self) -> dict:
        return _finite(asdict(self))


def active_year_consistency(
    strategy: pd.Series, baseline: pd.Series, active_years: Collection[int]
) -> dict:
    """Falsification 4 of S3-S5: of the calendar years in which the rule was active, the
    share whose mean daily excess over the comparison is above zero.

    Years in which the rule held the base all along are left out (their excess is only the
    timing of tax payments). Partial years follow ISSUE-031 (`metrics.yearly_means`); a
    mean of exactly 0 is not above zero; no active year at all rejects (`passed` False).
    """
    s, b = _aligned(strategy, baseline)
    yearly = metrics.yearly_means(s - b)
    active = {int(y) for y in active_years}
    yearly = yearly[[int(y) in active for y in yearly.index]]
    by_year = {int(y): float(v) for y, v in yearly.items()}
    hits = int((yearly > 0).sum())
    n = len(yearly)
    return {
        "share": hits / n if n else 0.0,
        "years": n,
        "positive": hits,
        "by_year": by_year,
        "passed": _two_thirds(hits, n),
    }


def _mdd(result: BacktestResult) -> float:
    return max_drawdown(np.r_[result.initial_capital_krw, result.equity.to_numpy()])


def timing_gate(
    singles: Sequence[TimingWrapper],
    wrapper_1: TimingWrapper,
    baseline_2: BacktestResult,
    *,
    era: Mapping | None,
    limits: RiskLimits,
    configs_tried: int = STRATEGY_CONFIGS_TRIED,
    seed: int = 0,
) -> TimingVerdict:
    """Gate ① of S3-S5 (falsifications 1-7 of the common registration).

    `singles` are the single-index wrappers of the judged symbols (S5 leaves out a symbol
    whose f never dropped below 1 in layer 1; the caller decides that and passes only the
    judged ones), each against the same symbol held. `wrapper_1` is the baseline ① wrapper
    against baseline ① (`hold`) and its volatility-matched copy, and against `baseline_2`.
    `era` is `era_verdict(...)` for the registered indices (layer 2). `limits` is required.

    - 1: the forecast edge is recorded under `not_applicable`; no judged symbol rejects.
    - 2: one-sided p = max(HAC t, stationary bootstrap) of the daily excess for every
      single wrapper against its hold and the ① wrapper against ① and ②; Holm over that
      whole group, x `configs_tried`; each must be below ALPHA.
    - 3: each wrapper's net Sharpe above its volatility-matched comparison and its
      Deflated Sharpe (N = `configs_tried`) p below ALPHA.
    - 4: active-year consistency (`active_year_consistency`) of each wrapper >= 2/3.
    - 5: each wrapper's MDD (kill switch off) within the limit on layer 1 and, once opened,
      on the holdout.
    - 6: each wrapper's costs and taxes below half its profit before them.
    - 7: layer 2 passed (`era["passed"]`); a missing era result rejects.
    """
    wrappers = [*singles, wrapper_1]
    names = [w.name for w in wrappers]
    if len(set(names)) != len(names) or "baseline_2" in names:
        raise ValueError(f"wrapper names must be unique and not 'baseline_2': {names}")
    if wrapper_1.name != "baseline_1":
        raise ValueError("the baseline ① wrapper is named 'baseline_1'")

    excess = {
        w.name: excess_return_test(w.strategy.returns, w.hold.returns, w.name, seed=seed)
        for w in wrappers
    }
    excess["baseline_2"] = excess_return_test(
        wrapper_1.strategy.returns, baseline_2.returns, "baseline_2", seed=seed
    )
    adjusted = metrics.holm({k: e.p_value for k, e in excess.items()})
    for k, e in excess.items():
        e.p_adjusted = min(1.0, adjusted[k] * configs_tried)
        e.passed = e.p_adjusted < ALPHA

    checks: dict[str, bool] = {"1_judged_symbols": bool(singles)}
    sharpes, years, mdds, holdout_mdds, costs = {}, {}, {}, {}, {}
    for w in wrappers:
        checks[f"2_excess_{w.name}"] = excess[w.name].passed
        if w is wrapper_1:
            checks["2_excess_baseline_2"] = excess["baseline_2"].passed
        sh = sharpe_test(w.strategy.returns, w.vol_matched.returns, n_trials=configs_tried)
        sh.passed = sh.strategy_sharpe > sh.baseline_sharpe and sh.deflated_p < ALPHA
        sharpes[w.name] = sh
        checks[f"3_risk_adjusted_{w.name}"] = sh.passed
        yc = active_year_consistency(w.strategy.returns, w.hold.returns, w.active_years)
        years[w.name] = yc
        checks[f"4_yearly_consistency_{w.name}"] = yc["passed"]
        mdds[w.name] = _mdd(w.strategy)
        ok = adopt_strategy(mdds[w.name], limits).adopted
        holdout_mdds[w.name] = None
        if w.holdout is not None:
            holdout_mdds[w.name] = _mdd(w.holdout)
            ok = ok and holdout_mdd_ok(w.holdout, limits=limits)
        checks[f"5_max_drawdown_{w.name}"] = ok
        costs[w.name] = cost_share(w.strategy)
        checks[f"6_costs_{w.name}"] = costs[w.name] < MAX_COST_SHARE
    checks["7_era_consistency"] = bool(era is not None and era.get("passed") is True)

    pending = [FORWARD_TEST_PENDING]
    if any(w.holdout is None for w in wrappers):
        pending.append(HOLDOUT_PENDING)
    reasons = [k for k, ok in checks.items() if not ok]
    return TimingVerdict(
        status="candidate" if not reasons else "rejected",
        reasons=reasons,
        checks=checks,
        not_applicable={"1_forecast_edge": FORECAST_EDGE_NOT_APPLICABLE},
        pending=pending,
        judged=[w.name for w in singles],
        excess=excess,
        sharpe=sharpes,
        years=years,
        max_drawdown=mdds,
        holdout_max_drawdown=holdout_mdds,
        cost_share=costs,
        era=dict(era) if era is not None else None,
        configs_tried=configs_tried,
    )


# --- layer 2: the same rule on USD price indices across eras (falsification 7) ----------

# Indices cannot be bought: a change of the held fraction costs |change| x 0.1% of value.
ERA_SWITCH_COST = 0.001
# Descriptive episodes (not a gate); each from the last close before its first day.
ERA_EPISODES: dict[str, tuple[str, str]] = {
    "1929": ("1929-01-01", "1932-12-31"),
    "1973_74": ("1973-01-01", "1974-12-31"),
    "1987": ("1987-01-01", "1988-12-31"),
    "2000": ("1999-01-01", "2002-12-31"),
    "2008": ("2007-01-01", "2009-12-31"),
    "2020": ("2020-01-01", "2020-12-31"),
    "2022": ("2022-01-01", "2022-12-31"),
}


def era_path(
    closes: pd.Series, fractions: pd.Series, *, switch_cost: float = ERA_SWITCH_COST
) -> pd.DataFrame:
    """Layer 2 of S3-S5 on a USD price index: closes only (no dividends, taxes or interest).

    f(D), decided at D's close, is switched to at D+1's close and earns from D+1's close to
    D+2's close (a day later than layer 1's next open, against the rule). Each switch costs
    |change of the held fraction| x `switch_cost` of the value, charged at that close. The
    position after the first close is f of that close (the rule's first state, no cost).

    Columns per close date: close, f, position (fraction held after that close), held (the
    fraction that earned the return dated that day), index_return, cost, rule_return.
    """
    from app.strategy.timing import as_dates, check_fractions

    if not isinstance(closes, pd.Series):
        raise TypeError("closes must be a pandas Series indexed by date")
    c = pd.Series(closes.to_numpy(dtype=float), index=as_dates(closes.index))
    if not np.all(np.isfinite(c.to_numpy()) & (c.to_numpy() > 0)):
        raise ValueError("closes must be positive finite numbers")
    f = check_fractions(fractions).reindex(c.index)
    if f.isna().any():
        raise ValueError(f"no fraction for the close of {f.index[f.isna().to_numpy()][0].date()}")
    position = f.shift(1)
    position.iloc[0] = f.iloc[0]
    held = position.shift(1)
    r = c / c.shift(1) - 1
    cost = (position - position.shift(1)).abs().fillna(0.0) * switch_cost
    rule = (1 + held * r) * (1 - cost) - 1
    return pd.DataFrame(
        {"close": c, "f": f, "position": position, "held": held, "index_return": r,
         "cost": cost, "rule_return": rule}
    )  # fmt: skip


def era_window(path: pd.DataFrame, start, end) -> dict | None:
    """Rule against buy and hold over the returns dated in [start, end], i.e. from the last
    close before `start` to the last close up to `end`; None without a close before
    `start` or without a close inside."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    idx = path.index
    inside = (idx >= start) & (idx <= end)
    if not (idx < start).any() or not inside.any():
        return None
    seg = path[inside]
    rule = (1 + seg["rule_return"]).cumprod().to_numpy()
    hold = (1 + seg["index_return"]).cumprod().to_numpy()
    return {
        "first": str(seg.index[0].date()),
        "last": str(seg.index[-1].date()),
        "days": len(seg),
        "rule_return": float(rule[-1] - 1),
        "hold_return": float(hold[-1] - 1),
        "rule_mdd": max_drawdown(np.r_[1.0, rule]),
        "hold_mdd": max_drawdown(np.r_[1.0, hold]),
        "mean_held": float(seg["held"].mean()),
        "active": bool((seg["f"] < 1.0).any()),
        "switches": int((seg["cost"] > 0).sum()),
        "costs": float(seg["cost"].sum()),
    }


def era_decades(path: pd.DataFrame) -> list[dict]:
    """Every complete decade (1930-01-01..1939-12-31 and so on) of an index: a close before
    its first day and a close on or after its last day. Each row says whether the rule was
    active in it (some f below 1) and whether its 10-year return after costs beat holding
    (strictly)."""
    if path.empty:
        return []
    first, last = path.index[0], path.index[-1]
    out = []
    for y in range(first.year // 10 * 10, last.year // 10 * 10 + 10, 10):
        start, end = pd.Timestamp(y, 1, 1), pd.Timestamp(y + 9, 12, 31)
        if last < end:
            continue
        w = era_window(path, start, end)
        if w is None:
            continue
        out.append({"decade": f"{y}s", **w, "beats_hold": w["rule_return"] > w["hold_return"]})
    return out


def era_index_verdict(path: pd.DataFrame) -> dict:
    """One index of layer 2: judged when the rule was active in a complete decade; passes
    when it beat holding in at least 2/3 of those active decades."""
    decades = era_decades(path)
    active = [d for d in decades if d["active"]]
    hits = sum(1 for d in active if d["beats_hold"])
    return {
        "complete_decades": len(decades),
        "active_decades": len(active),
        "beats_hold": hits,
        "share": hits / len(active) if active else None,
        "judged": bool(active),
        "passed": _two_thirds(hits, len(active)),
        "decades": decades,
    }


def era_verdict(paths: Mapping[str, pd.DataFrame]) -> dict:
    """Layer 2 (falsification 7): every judged index passes, and at least one is judged.
    An index with no active complete decade is left out; the episode table is descriptive."""
    per = {s: era_index_verdict(p) for s, p in paths.items()}
    judged = [s for s, v in per.items() if v["judged"]]
    episodes = {
        s: {name: era_window(p, a, b) for name, (a, b) in ERA_EPISODES.items()}
        for s, p in paths.items()
    }
    return {
        "passed": bool(judged) and all(per[s]["passed"] for s in judged),
        "judged": judged,
        "indices": per,
        "episodes": episodes,
        "switch_cost": ERA_SWITCH_COST,
    }
