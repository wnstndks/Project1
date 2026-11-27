"""S3, S4 and S5 scored in two layers (STRATEGIES.md "S3~S5 공통", plan M-A).

    py -3.11 -m uv run python -m app.strategy.assess_s3_5 [--strategy S3|S4|S5|all]
        [--out DIR] [--open-holdout]                                     # from backend/

Layer 1 (KRW, the verdict): `run_backtest` with the default costs, taxes and fills from the
day after the first USD/KRW rate (the engine needs the previous day's rate) to the day
before the holdout.
- Single-index wrapper per judged symbol: base weight 1.0 x f against the same symbol held
  (`run_buy_and_hold(..., rebalance=True)`), both with limits=None; decisions on the same
  month ends as the hold plus every change of f (`timing.decisions`).
- Baseline ① wrapper: SPY 0.8 x f_SPY + BTC 0.2 (x f_BTC for S5) with the settings' risk
  limits, 2017-01-01 to the day before the holdout, against baseline ①, its volatility-
  matched copy and baseline ② (G-Research port, weekly, decisions to its own last
  walk-forward row as in `baselines.final`).
Layer 2 (USD price indices, era consistency): `evaluation.era_path` on ^GSPC / ^IXIC
closes, outside the engine (an index cannot be bought; 0.1% per switch).
The gate is `evaluation.timing_gate`. The holdout is opened only with `--open-holdout`,
once per strategy (logged), and only its drawdown is used (D-007, D-015 ②).

Results are written outside the repository (default: the system temp folder): a JSON and
a short markdown table per strategy. Nothing here changes a registered value.
"""

import argparse
import hashlib
import json
import math
import re
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.strategy import baselines as bl
from app.strategy import s3, s4, s5, timing
from app.strategy.backtest import (
    BacktestConfig,
    BacktestInputs,
    BacktestResult,
    run_backtest,
    summarize,
    with_costs,
)
from app.strategy.evaluation import TimingWrapper, volatility_scale
from app.strategy.risk import RiskLimits

REPO_ROOT = Path(__file__).resolve().parents[3]
REGISTERED_AT = "2026-11-27T00:56Z"
FIRST_DAY_1 = date(2017, 1, 1)  # the baseline ① wrapper's window (S1, S2, baseline ②)
EARLIEST_HISTORY = date(1993, 1, 1)  # SPY lists 1993-01-29; S5 replays from the first bar
CLASSES = {"SPY": "stock", "QQQ": "stock", "BTC-USD": "crypto"}
ERA_CLASS = "stock"  # ^GSPC and ^IXIC are scored with the stock bar counts (504)
# The holdout log refuses a new strategy configuration whose counter is not above every
# earlier one. S3-S5 raised the counter 3 -> 6 together, one each, so each is logged with
# its own place in that count (opened in this order); the gate's multiplier stays 6.
HOLDOUT_COUNTER = {"S3": 4, "S4": 5, "S5": 6}
# The loader asks for USD/KRW from 10 days before a start and accepts a late first bar of
# up to 7 days, so a backtest can start a few days after the first rate at the earliest.
LAYER1_START_TRIES = 10


@dataclass(frozen=True)
class Rule:
    name: str
    krw_symbols: tuple[str, ...]  # single-index wrappers (layer 1)
    era_symbols: tuple[str, ...]  # layer 2 indices
    wrapper_1_symbols: tuple[str, ...]  # symbols of baseline ① the rule's f applies to
    fractions: Callable[[pd.Series, str], pd.Series]  # (closes, asset class) -> f
    description: str


def _dated(module) -> Callable[[pd.Series, str], pd.Series]:
    return lambda closes, _cls: module.fractions(closes.index)


RULES: dict[str, Rule] = {
    "S3": Rule("S3", s3.KRW_SYMBOLS, s3.ERA_SYMBOLS, ("SPY",), _dated(s3),
               f"held months {sorted(s3.HELD_MONTHS)}"),
    "S4": Rule("S4", s4.KRW_SYMBOLS, s4.ERA_SYMBOLS, ("SPY",), _dated(s4),
               f"midterm remainder {s4.MIDTERM_REMAINDER}, months "
               f"{sorted(s4.REDUCED_MONTHS)}, fraction {s4.REDUCED_FRACTION}"),
    "S5": Rule("S5", s5.KRW_SYMBOLS, s5.ERA_SYMBOLS, ("SPY", "BTC-USD"),
               lambda closes, cls: s5.fractions(closes, cls), repr(s5.s5())),
}  # fmt: skip


# --- pure helpers (tested on synthetic data) --------------------------------------------


def rebalance_dates(start: date, end: date) -> list[pd.Timestamp]:
    """The month ends buy and hold rebalances on (`buy_and_hold_decisions`), start left
    out: the wrapper decides on the same days, so drift and dividend cash reset together."""
    d = bl.buy_and_hold_decisions({"_": 1.0}, start, end)
    return [t for t in pd.to_datetime(d["date"]) if t > pd.Timestamp(start)]


def window(f: pd.Series, start: date, end: date) -> pd.Series:
    f = timing.check_fractions(f)
    return f[(f.index >= pd.Timestamp(start)) & (f.index <= pd.Timestamp(end))]


def judged_symbols(
    fractions: Mapping[str, pd.Series], windows: Mapping[str, tuple[date, date]]
) -> tuple[list[str], list[str]]:
    """(judged, left out): a symbol whose f never dropped below 1 inside its layer-1 window
    is its own buy and hold and is left out (S5; S3 and S4 always act on SPY)."""
    judged, out = [], []
    for s, f in fractions.items():
        a, b = windows[s]
        (judged if (window(f, a, b) < 1.0).any() else out).append(s)
    return judged, out


def active_years(fractions: Mapping[str, pd.Series], start: date, end: date) -> list[int]:
    """Union over a wrapper's symbols of the years with some f below 1 inside the window."""
    years: set[int] = set()
    for f in fractions.values():
        years |= set(timing.active_years(window(f, start, end)))
    return sorted(years)


def single_runs(
    symbol: str,
    f: pd.Series,
    inputs: BacktestInputs,
    config: BacktestConfig,
    start: date,
    end: date,
) -> dict:
    """Single-index wrapper, the same symbol held, the hold scaled to the wrapper's realized
    volatility (`_k`), and the hold at the wrapper's mean f (`_mean_f`, a diagnostic). All
    without limits, as the registration asks."""
    require_known_at_start({symbol: f}, start)
    dec = timing.decisions({symbol: f}, {symbol: 1.0}, start, end,
                           rebalance_dates=rebalance_dates(start, end))  # fmt: skip
    wrapper = run_backtest(dec, inputs, config, start=start, end=end)
    hold = bl.run_buy_and_hold({symbol: 1.0}, inputs, config, start, end)
    k = volatility_scale(wrapper.returns, hold.returns)
    mean_f = float(window(f, start, end).mean())
    return {
        "wrapper": wrapper,
        "hold": hold,
        "vol_matched": bl.run_buy_and_hold({symbol: k}, inputs, config, start, end),
        "fixed_mean_f": bl.run_buy_and_hold({symbol: mean_f}, inputs, config, start, end),
        "_k": k,
        "_mean_f": mean_f,
    }


def daily_dates(inputs: BacktestInputs, symbols, start: date, end: date) -> list[pd.Timestamp]:
    """Every bar date of `symbols` in [start, end] (a decision on every bar, sensitivity)."""
    days: set[pd.Timestamp] = set()
    for s in symbols:
        idx = pd.DatetimeIndex(inputs.bars[s].index).normalize()
        days |= set(idx[(idx >= pd.Timestamp(start)) & (idx <= pd.Timestamp(end))])
    return sorted(days)


def require_known_at_start(fractions: Mapping[str, pd.Series], start: date) -> None:
    """A wrapper must decide on the same first day as the hold it is compared with:
    `timing.decisions` gives no row before a symbol's first f, which would start the
    wrapper later than the hold. Fail closed instead."""
    for s, f in fractions.items():
        if not (timing.check_fractions(f).index <= pd.Timestamp(start)).any():
            raise ValueError(f"{s}: no f on or before the window start {start}")


def wrapper_1_decisions(
    fractions: Mapping[str, pd.Series], base: Mapping[str, float], start: date, end: date
) -> pd.DataFrame:
    require_known_at_start(fractions, start)
    return timing.decisions(fractions, base, start, end,
                            rebalance_dates=rebalance_dates(start, end))  # fmt: skip


def switch_list(f: pd.Series, start: date, end: date) -> list[dict]:
    sw = timing.switches(window(f, start, end))
    return [
        {
            "date": str(pd.Timestamp(r.date).date()),
            "before": float(r.before),
            "after": float(r.after),
        }
        for r in sw.itertuples(index=False)
    ]


BLOCKED_NOTE = (
    "layer 1 single-index wrappers could not be run, so this is not a verdict. The checks "
    "shown are those of the baseline ① wrapper and layer 2. Their Holm p values come from a "
    "smaller group and adding the single-index comparisons can only raise them, so a check "
    "that fails here also fails in the full gate; a pass here is provisional."
)


def blocked_gate(partial: dict, reason: str) -> dict:
    """`timing_gate(...)` run without the single-index wrappers, relabelled: status
    "blocked", the judged-symbol check (unknown, not failed) dropped, the reason kept."""
    out = dict(partial)
    checks = {k: v for k, v in partial["checks"].items() if k != "1_judged_symbols"}
    out.update(
        status="blocked",
        checks=checks,
        reasons=[k for k, ok in checks.items() if not ok],
        blocked=reason,
        note=BLOCKED_NOTE,
    )
    return out


RESULT_BLOCK = re.compile(r"^### 결과 \(.*?(?=^---|^## |\Z)", re.M | re.S)


def registration_hash(text: str) -> str:
    """sha256 (16 hex) of the S3-S5 registration: from the common section to the change log.

    Result blocks appended after a registration (a line starting with "### 결과 (" up to the
    next "---" or "## " line) are left out, so writing the results does not change the hash
    while any edit to the registration text itself still does.
    """
    a = text.index("## S3~S5 공통")
    b = text.index("## 변경 이력", a)
    span = RESULT_BLOCK.sub("", text[a:b])
    return hashlib.sha256(span.encode("utf-8")).hexdigest()[:16]


def out_folder(path: str | None) -> Path:
    """Where results go: outside the repository only (real data never lands in the repo)."""
    out = Path(path) if path else Path(tempfile.gettempdir()) / "assess_s3_5"
    out = out.resolve()
    if out == REPO_ROOT or REPO_ROOT in out.parents:
        raise ValueError(f"write results outside the repository, not {out}")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _pct(x) -> str:
    return "–" if x is None or not math.isfinite(float(x)) else f"{float(x) * 100:.2f}%"


def _num(x, nd: int = 3) -> str:
    return "–" if x is None or not math.isfinite(float(x)) else f"{float(x):.{nd}f}"


def markdown(report: dict) -> str:
    """A short table of the verdict and the headline numbers of each wrapper."""
    g = report["gate"]
    lines = [
        f"# {report['strategy']} — {g['status']}",
        "",
        f"- registration {report['registered_at']} (sha {report['registration_sha']}), "
        f"STRATEGY_CONFIGS_TRIED {g['configs_tried']}",
        f"- layer 1 {report['layer1']['start']} .. {report['layer1']['end']}; "
        f"judged {g['judged'] or 'none'}; left out {report['layer1']['left_out'] or 'none'}",
        f"- not applicable: {g['not_applicable']}; pending: {g['pending']}",
        f"- reasons: {g['reasons'] or 'none'}",
        *([f"- BLOCKED: {g['blocked']}", f"- {g['note']}"] if g.get("blocked") else []),
        "",
        "| check | result |",
        "|---|---|",
        *[f"| {k} | {'pass' if v else 'FAIL'} |" for k, v in g["checks"].items()],
        "",
        "| wrapper | CAGR | hold CAGR | Sharpe | vol-matched Sharpe | DSR p | excess p_adj "
        "| active years + | MDD | hold MDD | cost share |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, w in report["wrappers"].items():
        sh, ex, yr = g["sharpe"][name], g["excess"][name], g["years"][name]
        lines.append(
            f"| {name} | {_pct(w['summary']['cagr'])} | {_pct(w['hold_summary']['cagr'])} "
            f"| {_num(sh['strategy_sharpe'])} | {_num(sh['baseline_sharpe'])} "
            f"| {_num(sh['deflated_p'])} | {_num(ex['p_adjusted'])} "
            f"| {yr['positive']}/{yr['years']} | {_pct(w['summary']['max_drawdown'])} "
            f"| {_pct(w['hold_summary']['max_drawdown'])} | {_num(g['cost_share'][name])} |"
        )
    b2 = g["excess"].get("baseline_2")
    if b2:
        lines.append(f"\nbaseline_1 wrapper vs baseline ②: mean daily {b2['mean_daily']:.6f}, "
                     f"p_adj {_num(b2['p_adjusted'])}")  # fmt: skip
    era = g.get("era") or {}
    lines += [
        "",
        f"Layer 2 passed: {era.get('passed')} (judged {era.get('judged')})",
        "",
        "| index | decade | active | rule | hold | beats |",
        "|---|---|---|---|---|---|",
    ]
    for sym, v in (era.get("indices") or {}).items():
        for d in v["decades"]:
            lines.append(
                f"| {sym} | {d['decade']} | {d['active']} | {_pct(d['rule_return'])} "
                f"| {_pct(d['hold_return'])} | {d['beats_hold']} |"
            )
    lines += ["", "| index | episode | rule | hold | rule MDD | hold MDD | mean held |",
              "|---|---|---|---|---|---|---|"]  # fmt: skip
    for sym, eps in (era.get("episodes") or {}).items():
        for name, e in eps.items():
            if e is None:
                lines.append(f"| {sym} | {name} | – | – | – | – | – |")
                continue
            lines.append(
                f"| {sym} | {name} | {_pct(e['rule_return'])} | {_pct(e['hold_return'])} "
                f"| {_pct(e['rule_mdd'])} | {_pct(e['hold_mdd'])} | {_num(e['mean_held'], 2)} |"
            )
    return "\n".join(lines) + "\n"


def _clean(obj):
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_clean(v) for v in obj]
    if isinstance(obj, float | np.floating):
        return float(obj) if math.isfinite(obj) else None
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


# --- the run on real data ---------------------------------------------------------------


class Layer1Blocked(RuntimeError):
    """The strict loader refused the registered layer-1 window (no rate is invented)."""

    def __init__(self, tried: list[dict]):
        super().__init__(f"layer 1 refused by the strict loader: {tried}")
        self.tried = tried


def _layer1_inputs(  # pragma: no cover - needs market data
    market, symbols: Mapping[str, str], fx_first: date, end: date
):
    """Inputs from the earliest start the strict loader accepts after the first USD/KRW
    rate. Only a late-first-bar refusal moves the start a day; any other refusal (a gap in
    the rates) blocks layer 1. Every refusal is recorded and nothing is filled in."""
    from app.forecast.data import DataUnavailableError
    from app.strategy.backtest import load_inputs

    tried = []
    for k in range(1, LAYER1_START_TRIES + 1):
        start = fx_first + timedelta(days=k)
        try:
            return start, load_inputs(market, symbols, start, end), tried
        except DataUnavailableError as exc:
            tried.append({"start": str(start), "error": str(exc)})
            if "history starts" not in str(exc):
                break
    raise Layer1Blocked(tried)


def assess_rule(  # pragma: no cover - needs market data
    rule: Rule, market, settings, *, open_holdout: bool = False, seed: int = 0
) -> dict:
    from app.data import assets
    from app.forecast.cv import HOLDOUT_START
    from app.forecast.data import load_daily
    from app.forecast.universe import strategy_symbols
    from app.strategy.backtest import load_inputs
    from app.strategy.evaluation import (
        STRATEGY_CONFIGS_TRIED,
        era_path,
        era_verdict,
        holdout_window,
        open_strategy_holdout,
        strategy_config_hash,
        timing_gate,
        walk_forward_decision_end,
    )
    from app.strategy.risk import budgets_from_settings

    fx_first = getattr(assets, "FX_USDKRW_FIRST", None)
    if fx_first is None:
        raise RuntimeError("assets.FX_USDKRW_FIRST is not set (data-engineer)")
    limits = RiskLimits.from_settings(settings)
    budgets = budgets_from_settings(settings)
    last = pd.Timestamp(HOLDOUT_START).date() - timedelta(days=1)
    cfg = BacktestConfig()
    universe = strategy_symbols()

    def closes_until(end: date) -> dict[str, pd.Series]:
        syms = sorted(set(rule.krw_symbols) | set(rule.wrapper_1_symbols))
        loaded = load_daily(market, syms, EARLIEST_HISTORY, end, allow_late_start=True)
        return {s: loaded[s].bars["close"].astype(float) for s in syms}

    closes = closes_until(last)
    f = {s: rule.fractions(c, CLASSES[s]) for s, c in closes.items()}

    # Layer 1, single-index wrappers (blocked, not shortened, when the loader refuses).
    blocked = None
    start1, inputs1, tried, windows, judged, left_out, runs = None, None, [], {}, [], [], {}
    try:
        start1, inputs1, tried = _layer1_inputs(
            market, {s: CLASSES[s] for s in rule.krw_symbols}, fx_first, last
        )
    except Layer1Blocked as exc:
        blocked, tried = str(exc), exc.tried
    if inputs1 is not None:
        windows = {
            s: (max(start1, pd.Timestamp(inputs1.bars[s].index[0]).date()), last)
            for s in rule.krw_symbols
        }
        judged, left_out = judged_symbols({s: f[s] for s in rule.krw_symbols}, windows)
        runs = {s: single_runs(s, f[s], inputs1, cfg, *windows[s]) for s in rule.krw_symbols}
    if blocked and open_holdout:
        raise RuntimeError("layer 1 is blocked: the holdout stays closed until it can be scored")

    # Layer 1, baseline ① wrapper (same inputs and baselines as S1/S2).
    inputs = load_inputs(market, universe, date(2015, 1, 1), last)
    base = bl.baseline_1_weights(budgets)
    f1 = {s: f[s] for s in rule.wrapper_1_symbols}
    w1_dec = wrapper_1_decisions(f1, base, FIRST_DAY_1, last)
    w1 = run_backtest(w1_dec, inputs, cfg, limits=limits, start=FIRST_DAY_1, end=last)
    suite = bl.baseline_1_suite(
        inputs, cfg, FIRST_DAY_1, last, strategy_returns=w1.returns, budgets=budgets
    )
    gr = bl.GResearchConfig()
    gr_oos = bl.gresearch_oos(bl.gresearch_panel(inputs.bars, dict(universe), gr), gr)
    gr_end = walk_forward_decision_end(gr_oos)
    gr_dec = bl.gresearch_decisions(gr_oos, FIRST_DAY_1, gr_end, freq="W", budgets=budgets)
    base2 = run_backtest(gr_dec, inputs, cfg, limits=limits, start=FIRST_DAY_1, end=last)
    base2_free = run_backtest(gr_dec, inputs, cfg, start=FIRST_DAY_1, end=last)

    # Holdout: once per strategy, logged, drawdown only.
    holdout: dict[str, BacktestResult] = {}
    holdout_info: dict = {"opened": False}
    config_hash = strategy_config_hash(
        {"strategy": rule.name, "registered_at": REGISTERED_AT, "rule": rule.description}
    )
    if open_holdout:
        data_end = market.now().date()
        access = open_strategy_holdout(
            {"strategy": rule.name, "registered_at": REGISTERED_AT, "rule": rule.description},
            data_end,
            configs_tried=HOLDOUT_COUNTER[rule.name],
            note=f"{rule.name} drawdown only (STRATEGIES.md S3~S5 falsification 5)",
        )
        h_start, h_end = holdout_window(access, data_end)
        full = closes_until(h_end)
        fh = {s: rule.fractions(c, CLASSES[s]) for s, c in full.items()}
        h_in = load_inputs(market, {s: CLASSES[s] for s in closes}, h_start, h_end)
        for s in judged:
            dec = timing.decisions({s: fh[s]}, {s: 1.0}, h_start, h_end,
                                   rebalance_dates=rebalance_dates(h_start, h_end))  # fmt: skip
            holdout[s] = run_backtest(dec, h_in, cfg, start=h_start, end=h_end)
        dec1 = wrapper_1_decisions({s: fh[s] for s in rule.wrapper_1_symbols}, base, h_start, h_end)
        holdout["baseline_1"] = run_backtest(
            dec1, h_in, cfg, limits=limits, start=h_start, end=h_end
        )
        holdout_info = {"opened": True, "entry": access.entry, "window": [str(h_start), str(h_end)]}

    # Layer 2.
    paths = {}
    for idx in rule.era_symbols:
        first = assets.INTERNAL_INDEXES[idx][1]
        bars = load_daily(market, [idx], first, last, allow_late_start=True, require_open=False)
        c = bars[idx].bars["close"].astype(float)
        paths[idx] = era_path(c, rule.fractions(c, ERA_CLASS))
    era = era_verdict(paths)

    def tw(s: str) -> TimingWrapper:
        r = runs[s]
        return TimingWrapper(
            f"hold:{s}", r["wrapper"], r["hold"], r["vol_matched"],
            timing.active_years(window(f[s], *windows[s])), holdout.get(s),
        )  # fmt: skip

    w1_wrap = TimingWrapper(
        "baseline_1", w1, suite["baseline_1"], suite["baseline_1_vol_matched"],
        active_years(f1, FIRST_DAY_1, last), holdout.get("baseline_1"),
    )  # fmt: skip
    common = dict(era=era, limits=limits, seed=seed)
    gate = timing_gate([tw(s) for s in judged], w1_wrap, base2, **common)
    # Sensitivity, not the verdict: the ① wrapper re-deciding base x f on every bar date
    # (the registration's "결정일은 모든 봉 날짜" and its "about 16 sessions" refill), since
    # the engine does not retry an order the 5% cap clipped until the next decision row.
    daily = daily_dates(inputs, rule.wrapper_1_symbols + tuple(base), FIRST_DAY_1, last)
    w1d_dec = timing.decisions(f1, base, FIRST_DAY_1, last, rebalance_dates=daily)
    w1d = run_backtest(w1d_dec, inputs, cfg, limits=limits, start=FIRST_DAY_1, end=last)
    k_d = volatility_scale(w1d.returns, suite["baseline_1"].returns)
    vm_d = bl.run_buy_and_hold({s: w * k_d for s, w in base.items()}, inputs, cfg,
                               FIRST_DAY_1, last)  # fmt: skip
    w1d_wrap = TimingWrapper("baseline_1", w1d, suite["baseline_1"], vm_d,
                             active_years(f1, FIRST_DAY_1, last))  # fmt: skip
    gate_daily = timing_gate([tw(s) for s in judged], w1d_wrap, base2, **common)
    gate_all = None
    if blocked:
        gate = blocked_gate(gate.to_dict(), blocked)
        gate_daily = blocked_gate(gate_daily.to_dict(), blocked)
    else:
        # Sensitivity, not the verdict: every symbol judged, the left-out ones included.
        gate_all = timing_gate([tw(s) for s in rule.krw_symbols], w1_wrap, base2, **common)

    cheap = with_costs(cfg, 0.5)
    wrappers = {}
    for s in runs:
        r, (a, b) = runs[s], windows[s]
        cheap_runs = single_runs(s, f[s], inputs1, cheap, a, b)
        wrappers[f"hold:{s}"] = {
            "judged": s in judged,
            "window": [str(a), str(b)],
            "summary": summarize(r["wrapper"], {"hold": r["hold"]}, limits=limits),
            "hold_summary": summarize(r["hold"], {}, limits=limits),
            "vol_matched_k": r["_k"],
            "vol_matched_summary": summarize(r["vol_matched"], {}, limits=limits),
            "mean_f": r["_mean_f"],
            "fixed_mean_f_summary": summarize(r["fixed_mean_f"], {}, limits=limits),
            "mdd_minus_hold": summarize(r["wrapper"], limits=limits)["max_drawdown"]
            - summarize(r["hold"], limits=limits)["max_drawdown"],
            "switches": switch_list(f[s], a, b),
            "costs_x0.5": {
                "wrapper": summarize(
                    cheap_runs["wrapper"], {"hold": cheap_runs["hold"]}, limits=limits
                ),
                "hold": summarize(cheap_runs["hold"], {}, limits=limits),
            },
        }
    wrappers["baseline_1"] = {
        "judged": True,
        "window": [str(FIRST_DAY_1), str(last)],
        "summary": summarize(
            w1, {"baseline_1": suite["baseline_1"], "baseline_2": base2}, limits=limits
        ),
        "hold_summary": summarize(suite["baseline_1"], {}, limits=limits),
        "vol_matched_k": volatility_scale(w1.returns, suite["baseline_1"].returns),
        "vol_matched_summary": summarize(suite["baseline_1_vol_matched"], {}, limits=limits),
        "baseline_2_summary": summarize(base2, {}, limits=limits),
        "baseline_2_no_limits_sensitivity": summarize(base2_free, {}, limits=limits),
        "baseline_2_decision_end": str(gr_end),
        "mean_f": {s: float(window(v, FIRST_DAY_1, last).mean()) for s, v in f1.items()},
        "switches": {s: switch_list(v, FIRST_DAY_1, last) for s, v in f1.items()},
    }
    text = (REPO_ROOT / "docs" / "dev" / "STRATEGIES.md").read_text(encoding="utf-8")
    report = {
        "strategy": rule.name,
        "registered_at": REGISTERED_AT,
        "registration_sha": registration_hash(text),
        "rule": rule.description,
        "strategy_configs_tried": STRATEGY_CONFIGS_TRIED,
        "config_hash": config_hash,
        "seed": seed,
        "limits": asdict(limits),
        "budgets": budgets,
        "costs": {
            "commission": dict(cfg.costs.commission),
            "slippage_bps": dict(cfg.costs.slippage_bps),
            "sec_fee": cfg.costs.sec_fee,
            "fx_spread": cfg.costs.fx_spread,
        },
        "taxes": {k: str(v) for k, v in asdict(cfg.taxes).items()},
        "layer1": {
            "fx_first": str(fx_first),
            "start": str(start1),
            "start_refused": tried,
            "end": str(last),
            "windows": {s: [str(a), str(b)] for s, (a, b) in windows.items()},
            "judged": judged,
            "left_out": left_out,
            "blocked": blocked,
        },
        "wrappers": wrappers,
        "gate": gate if isinstance(gate, dict) else gate.to_dict(),
        "gate_every_symbol_judged_sensitivity": gate_all.to_dict() if gate_all else None,
        "wrapper_1_every_bar_sensitivity": {
            "summary": summarize(w1d, {"baseline_1": suite["baseline_1"]}, limits=limits),
            "vol_matched_k": k_d,
            "gate": gate_daily if isinstance(gate_daily, dict) else gate_daily.to_dict(),
        },
        "holdout": holdout_info,
    }
    return _clean(report)


def assess(  # pragma: no cover - needs market data
    names: list[str], out: str | None = None, *, open_holdout: bool = False
) -> dict:
    from app.config import get_settings
    from app.db.session import SessionLocal
    from app.deps import get_provider, get_quote_cache
    from app.services.market_data import MarketDataService

    folder = out_folder(out)
    settings = get_settings()
    reports = {}
    with SessionLocal() as db:
        market = MarketDataService(db, get_provider(), get_quote_cache())
        for name in names:
            report = assess_rule(RULES[name], market, settings, open_holdout=open_holdout)
            (folder / f"{name}.json").write_text(
                json.dumps(report, indent=2, default=str, ensure_ascii=False), encoding="utf-8"
            )
            (folder / f"{name}.md").write_text(markdown(report), encoding="utf-8")
            reports[name] = report
    print(f"written to {folder}")
    return reports


def main(argv: list[str] | None = None) -> None:  # pragma: no cover
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--strategy", default="all", choices=["all", *RULES])
    p.add_argument("--out", default=None, help="folder outside the repository")
    p.add_argument("--open-holdout", action="store_true",
                   help="log and open the holdout once per strategy (drawdown only)")  # fmt: skip
    a = p.parse_args(argv)
    names = list(RULES) if a.strategy == "all" else [a.strategy]
    assess(names, a.out, open_holdout=a.open_holdout)


if __name__ == "__main__":  # pragma: no cover
    main()
