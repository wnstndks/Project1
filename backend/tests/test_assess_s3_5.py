"""The S3-S5 gate (`evaluation.timing_gate`), the layer-2 era check and the assessment
script's helpers, on synthetic data only (synthetic tickers, no network)."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.strategy import assess_s3_5 as a35
from app.strategy import baselines as bl
from app.strategy import s3, s4, timing
from app.strategy.backtest import BacktestConfig, BacktestResult
from app.strategy.evaluation import (
    FORECAST_EDGE_NOT_APPLICABLE,
    HOLDOUT_PENDING,
    STRATEGY_CONFIGS_TRIED,
    TimingWrapper,
    active_year_consistency,
    era_decades,
    era_index_verdict,
    era_path,
    era_verdict,
    era_window,
    open_strategy_holdout,
    timing_gate,
)
from app.strategy.risk import RiskLimits
from tests.test_backtest import FREE, NO_TAX, market

CAP = 100_000_000.0


def result(returns: pd.Series, costs: float = 0.0) -> BacktestResult:
    eq = CAP * (1 + returns).cumprod()
    empty = pd.DataFrame(index=returns.index)
    return BacktestResult(eq, empty, empty, pd.DataFrame(), CAP, costs_krw=costs)


DAYS = pd.date_range("2010-01-01", "2016-12-31", freq="D")


def hold_returns(seed: int = 1) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(rng.normal(0.0002, 0.004, len(DAYS)), index=DAYS)


def better(base: pd.Series, seed: int = 2, lift: float = 0.002) -> pd.Series:
    rng = np.random.default_rng(seed)
    return base * 0.5 + pd.Series(rng.normal(lift, 0.001, len(base)), index=base.index)


ALL_YEARS = list(range(2010, 2017))
ERA_OK = {"passed": True, "judged": ["^AAA"]}


def wrappers(strategy: pd.Series, base: pd.Series, years=ALL_YEARS, holdout=None):
    s, b = result(strategy), result(base)
    single = TimingWrapper("hold:AAA", s, b, b, years, holdout)
    one = TimingWrapper("baseline_1", s, b, b, years, holdout)
    return single, one, b


def test_counter_was_raised_for_s3_s4_s5_before_any_backtest():
    assert STRATEGY_CONFIGS_TRIED == 6
    assert sorted(a35.HOLDOUT_COUNTER.values()) == [4, 5, 6]
    assert max(a35.HOLDOUT_COUNTER.values()) == STRATEGY_CONFIGS_TRIED


def test_forecast_edge_is_not_applicable_never_a_pass():
    base = hold_returns()
    single, one, b = wrappers(better(base), base)
    v = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits())
    assert "1_forecast_edge" not in v.checks
    assert v.not_applicable == {"1_forecast_edge": FORECAST_EDGE_NOT_APPLICABLE}
    assert v.status == "candidate", v.reasons
    # No judged symbol: nothing to test, rejected (S1 falsification 1 in spirit).
    none = timing_gate([], one, b, era=ERA_OK, limits=RiskLimits())
    assert none.status == "rejected" and "1_judged_symbols" in none.reasons


def test_same_index_hold_joins_the_holm_group_with_both_baselines():
    base = hold_returns()
    single, one, b = wrappers(better(base), base)
    tie = TimingWrapper("hold:BBB", result(base), result(base), result(base), ALL_YEARS)
    v = timing_gate([single, tie], one, b, era=ERA_OK, limits=RiskLimits())
    assert set(v.excess) == {"hold:AAA", "hold:BBB", "baseline_1", "baseline_2"}
    raw = sorted(e.p_value for e in v.excess.values())
    # Holm over four, then x 6: the smallest p is multiplied by at least 4 x 6.
    smallest = min(v.excess.values(), key=lambda e: e.p_value)
    assert smallest.p_adjusted == pytest.approx(min(1.0, raw[0] * 4 * 6))
    assert not v.checks["2_excess_hold:BBB"]  # the same returns as the hold
    assert v.checks["2_excess_hold:AAA"] and v.checks["2_excess_baseline_2"]
    assert "2_excess_hold:BBB" in v.reasons and v.status == "rejected"


def test_excess_needs_the_multiplier_of_six():
    base = hold_returns(5)
    rng = np.random.default_rng(6)
    weak = base + pd.Series(rng.normal(0.00012, 0.002, len(base)), index=base.index)
    single, one, b = wrappers(weak, base)
    v1 = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits(), configs_tried=1)
    v6 = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits())
    p = v1.excess["hold:AAA"].p_adjusted
    assert v6.excess["hold:AAA"].p_adjusted == pytest.approx(min(1.0, p * 6))


def test_sharpe_against_the_vol_matched_hold_and_deflated_with_n_six():
    base = hold_returns()
    s = better(base)
    single, one, b = wrappers(s, base)
    v = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits())
    sh = v.sharpe["hold:AAA"]
    assert sh.passed and sh.strategy_sharpe > sh.baseline_sharpe and sh.deflated_p < 0.05
    v1 = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits(), configs_tried=1)
    assert v1.sharpe["hold:AAA"].deflated_sr0 == 0.0 < sh.deflated_sr0
    # Below the vol-matched comparison's Sharpe: rejected even with a big excess.
    rich = TimingWrapper("hold:AAA", result(base), result(base), result(s), ALL_YEARS)
    w = timing_gate([rich], one, b, era=ERA_OK, limits=RiskLimits())
    assert not w.checks["3_risk_adjusted_hold:AAA"]


def test_year_consistency_counts_active_years_only():
    days = pd.date_range("2010-01-01", "2015-12-31", freq="D")
    sign = {2010: 1, 2011: 1, 2012: -1, 2013: 0, 2014: 1, 2015: -1}
    diff = pd.Series([0.001 * sign[d.year] for d in days], index=days)
    base = pd.Series(0.0, index=days)
    every = active_year_consistency(diff, base, range(2010, 2016))
    assert every["years"] == 6 and every["positive"] == 3 and not every["passed"]
    # A zero-excess year is not above zero (and would count against the rule if active).
    assert every["by_year"][2013] == 0.0
    some = active_year_consistency(diff, base, [2010, 2011, 2012])
    assert (some["positive"], some["years"], some["passed"]) == (2, 3, True)
    assert active_year_consistency(diff, base, [])["passed"] is False
    # 4 of 6 is exactly two thirds: passes; 3 of 5 does not.
    four = pd.Series([0.001 if d.year != 2012 and d.year != 2015 else -0.001 for d in days],
                     index=days)  # fmt: skip
    assert active_year_consistency(four, base, range(2010, 2016))["passed"]
    assert not active_year_consistency(diff, base, [2010, 2011, 2012, 2013, 2015])["passed"]


def test_year_consistency_drops_partial_years():
    days = pd.date_range("2010-09-01", "2012-12-31", freq="D")
    diff = pd.Series([-0.001 if d.year == 2010 else 0.001 for d in days], index=days)
    yc = active_year_consistency(diff, pd.Series(0.0, index=days), [2010, 2011, 2012])
    assert yc["years"] == 2 and yc["passed"]  # 2010 spans < 182 days (ISSUE-031)


def test_drawdown_on_layer_one_and_holdout_and_costs_per_wrapper():
    base = hold_returns()
    s = better(base)
    crash = pd.Series(np.r_[np.full(10, -0.03), np.zeros(20)],
                      index=pd.date_range("2025-10-19", periods=30, freq="D"))  # fmt: skip
    single, one, b = wrappers(s, base, holdout=result(crash))
    v = timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits())
    assert v.max_drawdown["hold:AAA"] < 0.2 and v.holdout_max_drawdown["hold:AAA"] > 0.2
    assert not v.checks["5_max_drawdown_hold:AAA"] and not v.checks["5_max_drawdown_baseline_1"]
    assert HOLDOUT_PENDING not in v.pending
    plain = timing_gate([wrappers(s, base)[0]], one, b, era=ERA_OK, limits=RiskLimits())
    assert HOLDOUT_PENDING in plain.pending
    gain = float(result(s).equity.iloc[-1]) - CAP
    costly = TimingWrapper("hold:AAA", result(s, costs=gain), result(base), result(base),
                           ALL_YEARS)  # fmt: skip
    c = timing_gate([costly], one, b, era=ERA_OK, limits=RiskLimits())
    assert c.cost_share["hold:AAA"] == pytest.approx(0.5) and not c.checks["6_costs_hold:AAA"]


def test_era_result_is_required():
    base = hold_returns()
    single, one, b = wrappers(better(base), base)
    for era in (None, {"passed": False}, {}):
        v = timing_gate([single], one, b, era=era, limits=RiskLimits())
        assert v.reasons == ["7_era_consistency"]
    misnamed = TimingWrapper("x", one.strategy, one.hold, one.vol_matched, ALL_YEARS)
    with pytest.raises(ValueError):
        timing_gate([single], misnamed, b, era=ERA_OK, limits=RiskLimits())
    with pytest.raises(ValueError):
        timing_gate([single, single], one, b, era=ERA_OK, limits=RiskLimits())
    assert timing_gate([single], one, b, era=ERA_OK, limits=RiskLimits()).to_dict()["era"]


# --- layer 2 -----------------------------------------------------------------------------


def test_era_path_switches_a_day_late_and_charges_point_one_percent():
    idx = pd.date_range("2000-01-03", periods=5, freq="B")
    c = pd.Series([100.0, 110.0, 121.0, 133.1, 146.41], index=idx)
    f = pd.Series([1.0, 0.0, 0.0, 0.0, 0.0], index=idx)
    p = era_path(c, f)
    assert p["position"].tolist() == [1.0, 1.0, 0.0, 0.0, 0.0]
    assert np.isnan(p["held"].iloc[0]) and p["held"].iloc[1:].tolist() == [1.0, 1.0, 0.0, 0.0]
    # f(D0) = 1 and f(D1) = 0: switched at D2's close, so D2's return is still earned.
    assert p["rule_return"].iloc[1] == pytest.approx(0.1)
    assert p["rule_return"].iloc[2] == pytest.approx(1.1 * 0.999 - 1)
    assert p["rule_return"].iloc[3:].tolist() == [0.0, 0.0]
    half = era_path(c, pd.Series([1.0, 0.5, 0.5, 1.0, 1.0], index=idx))
    assert half["cost"].tolist() == pytest.approx([0, 0, 0.0005, 0, 0.0005])
    w = era_window(p, "2000-01-04", "2000-01-07")
    assert w["hold_return"] == pytest.approx(0.4641)
    assert w["rule_return"] == pytest.approx(1.1 * 1.1 * 0.999 - 1)
    assert era_window(p, "2000-01-03", "2000-01-07") is None  # no close before the start
    with pytest.raises(ValueError):
        era_path(c, f.iloc[:-1])  # a close without f
    with pytest.raises(ValueError):
        era_path(c.where(c < 140, -1.0), f)


def test_era_path_does_not_look_ahead():
    idx = pd.bdate_range("2000-01-03", periods=300)
    rng = np.random.default_rng(0)
    c = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))), index=idx)
    f = pd.Series(rng.choice([0.0, 0.5, 1.0], len(idx)), index=idx)
    full = era_path(c, f)
    cut = era_path(c.iloc[:150], f.iloc[:150])
    pd.testing.assert_frame_equal(full.iloc[:150], cut)


def seasonal_index(start: str, end: str, good: float, bad: float) -> pd.Series:
    idx = pd.bdate_range(start, end)
    r = np.where(idx.month.isin(sorted(s3.HELD_MONTHS)), good, bad)
    return pd.Series(100 * np.cumprod(1 + r), index=idx)


def test_era_decades_and_the_two_thirds_rule():
    c = seasonal_index("1927-12-30", "2025-10-17", 0.0004, -0.0002)
    path = era_path(c, s3.fractions(c.index))
    decades = era_decades(path)
    assert [d["decade"] for d in decades] == [f"{y}s" for y in range(1930, 2020, 10)]
    v = era_index_verdict(path)
    assert v["active_decades"] == 9 and v["beats_hold"] == 9 and v["passed"]
    # The same index when May-October is the good half: the rule loses every decade.
    worse = era_index_verdict(era_path(seasonal_index("1927-12-30", "2025-10-17", -0.0002,
                                                      0.0004), s3.fractions(c.index)))  # fmt: skip
    assert worse["judged"] and not worse["passed"]
    nasdaq = seasonal_index("1971-02-05", "2025-10-17", 0.0004, -0.0002)
    nv = era_index_verdict(era_path(nasdaq, s3.fractions(nasdaq.index)))
    assert nv["complete_decades"] == 4


def test_era_verdict_leaves_out_inactive_indices_and_rejects_with_none_judged():
    c = seasonal_index("1971-02-05", "2025-10-17", 0.0004, -0.0002)
    flat = era_path(c, pd.Series(1.0, index=c.index))
    v = era_verdict({"^AAA": flat})
    assert v["judged"] == [] and v["passed"] is False
    good = era_path(c, s3.fractions(c.index))
    both = era_verdict({"^AAA": flat, "^BBB": good})
    assert both["judged"] == ["^BBB"] and both["passed"] is True
    assert both["episodes"]["^BBB"]["1929"] is None  # before the index existed
    assert both["episodes"]["^BBB"]["2008"]["days"] > 700
    s4_path = era_path(c, s4.fractions(c.index))
    assert era_index_verdict(s4_path)["active_decades"] == 4  # a midterm year per decade


# --- the assessment script's helpers -------------------------------------------------------


def test_rebalance_dates_are_the_buy_and_hold_month_ends():
    start, end = date(2019, 1, 1), date(2019, 6, 15)
    got = a35.rebalance_dates(start, end)
    d = bl.buy_and_hold_decisions({"SPY": 1.0}, start, end)
    assert got == [t for t in pd.to_datetime(d["date"]) if t > pd.Timestamp(start)]
    assert got[0] == pd.Timestamp("2019-01-31") and len(got) == 5


def test_a_wrapper_holding_all_along_is_the_hold():
    inputs = market()
    cfg = BacktestConfig()
    start, end = date(2019, 1, 1), date(2021, 12, 31)
    f = pd.Series(1.0, index=pd.bdate_range("2018-12-03", "2021-12-31"))
    runs = a35.single_runs("SPY", f, inputs, cfg, start, end)
    pd.testing.assert_series_equal(runs["wrapper"].equity, runs["hold"].equity)
    assert runs["_k"] == pytest.approx(1.0) and runs["_mean_f"] == 1.0
    # An f that starts after the window start would start the wrapper a session later
    # than the hold (2019-01-01 is a holiday): refused rather than compared unevenly.
    spy = inputs.bars["SPY"].index
    with pytest.raises(ValueError, match="no f on or before"):
        a35.single_runs("SPY", pd.Series(1.0, index=spy), inputs, cfg, start, end)


def test_s3_wrapper_fills_at_the_next_open():
    inputs = market()
    cfg = BacktestConfig(costs=FREE, taxes=NO_TAX, liquidate_at_end=False)
    start, end = date(2019, 1, 2), date(2019, 12, 31)
    f = s3.fractions(inputs.bars["SPY"].index)
    runs = a35.single_runs("SPY", f, inputs, cfg, start, end)
    w = runs["wrapper"].weights["SPY"]
    assert w.loc["2019-05-01"] > 0.95  # first May session: decided, not yet filled
    assert w.loc["2019-05-02"] == 0.0  # second May session's open
    assert w.loc["2019-11-01"] == 0.0 and w.loc["2019-11-04"] > 0.95
    assert runs["_mean_f"] == pytest.approx(float(f.loc["2019"].mean()))


def test_judged_symbols_and_active_years_union():
    idx = pd.bdate_range("2019-01-01", "2021-12-31")
    always = pd.Series(1.0, index=idx)
    once = always.copy()
    once.loc["2020-03-02":"2020-03-31"] = 0.5
    late = always.copy()
    late.loc["2021-06-01":"2021-06-30"] = 0.5
    windows = {s: (date(2019, 1, 1), date(2021, 12, 31)) for s in ("AAA", "BBB", "CCC")}
    judged, out = a35.judged_symbols({"AAA": always, "BBB": once, "CCC": late}, windows)
    assert judged == ["BBB", "CCC"] and out == ["AAA"]
    windows["CCC"] = (date(2019, 1, 1), date(2020, 12, 31))  # its change falls outside
    assert a35.judged_symbols({"CCC": late}, windows)[0] == []
    assert a35.active_years({"BBB": once, "CCC": late}, date(2019, 1, 1),
                            date(2021, 12, 31)) == [2020, 2021]  # fmt: skip
    assert timing.active_years(always) == []


def test_holdout_is_logged_once_per_rule_in_counter_order(tmp_path):
    log = tmp_path / "holdout_log.jsonl"
    end = date(2026, 11, 20)
    for name in ("S3", "S4", "S5"):
        cfg = {"strategy": name, "registered_at": a35.REGISTERED_AT}
        open_strategy_holdout(cfg, end, configs_tried=a35.HOLDOUT_COUNTER[name], path=log)
        with pytest.raises(Exception, match="already scored"):
            open_strategy_holdout(cfg, end, configs_tried=6, path=log)
    # One shared counter for three new configurations would be refused by the log.
    log2 = tmp_path / "same.jsonl"
    open_strategy_holdout({"strategy": "S3"}, end, configs_tried=6, path=log2)
    with pytest.raises(Exception, match="raise it"):
        open_strategy_holdout({"strategy": "S4"}, end, configs_tried=6, path=log2)


def test_results_go_outside_the_repository(tmp_path):
    with pytest.raises(ValueError):
        a35.out_folder(str(a35.REPO_ROOT / "backend"))
    with pytest.raises(ValueError):
        a35.out_folder(str(a35.REPO_ROOT))
    assert a35.out_folder(str(tmp_path / "m-a")).is_dir()


def test_registration_hash_covers_the_s3_s5_sections():
    text = (a35.REPO_ROOT / "docs" / "dev" / "STRATEGIES.md").read_text(encoding="utf-8")
    h = a35.registration_hash(text)
    assert len(h) == 16 and h == a35.registration_hash(text)
    changed = text.replace("R2(D) > 1.00", "R2(D) > 0.90")
    assert changed != text and a35.registration_hash(changed) != h
    assert a35.registration_hash(text + "\n- later note\n") == h  # after the change log


def test_markdown_renders_a_verdict():
    base = hold_returns()
    single, one, b = wrappers(better(base), base)
    c = seasonal_index("1971-02-05", "2025-10-17", 0.0004, -0.0002)
    era = era_verdict({"^AAA": era_path(c, s3.fractions(c.index))})
    gate = timing_gate([single], one, b, era=era, limits=RiskLimits())
    summary = {"cagr": 0.1, "max_drawdown": 0.15}
    report = {
        "strategy": "S3", "registered_at": a35.REGISTERED_AT, "registration_sha": "x",
        "layer1": {"start": "2003-12-02", "end": "2025-10-18", "left_out": []},
        "wrappers": {n: {"summary": summary, "hold_summary": summary}
                     for n in ("hold:AAA", "baseline_1")},
        "gate": a35._clean(gate.to_dict()),
    }  # fmt: skip
    md = a35.markdown(report)
    assert "# S3 — candidate" in md and "| 7_era_consistency | pass |" in md
    assert "1980s" in md and "| ^AAA | 1929 | – |" in md


def test_blocked_layer_one_is_not_a_verdict():
    base = hold_returns()
    _, one, b = wrappers(better(base), base)
    partial = timing_gate([], one, b, era=ERA_OK, limits=RiskLimits()).to_dict()
    g = a35.blocked_gate(partial, "KRW=X gap")
    assert g["status"] == "blocked" and "1_judged_symbols" not in g["checks"]
    assert g["reasons"] == [] and g["blocked"] == "KRW=X gap"
    assert g["not_applicable"] == {"1_forecast_edge": FORECAST_EDGE_NOT_APPLICABLE}
    summary = {"cagr": 0.1, "max_drawdown": 0.15}
    report = {
        "strategy": "S4", "registered_at": a35.REGISTERED_AT, "registration_sha": "x",
        "layer1": {"start": "None", "end": "2025-10-18", "left_out": []},
        "wrappers": {"baseline_1": {"summary": summary, "hold_summary": summary}},
        "gate": a35._clean(g),
    }  # fmt: skip
    assert "BLOCKED: KRW=X gap" in a35.markdown(report)


def test_holm_adjusted_p_never_falls_when_comparisons_are_added():
    """Why a failure of the blocked (smaller) group is final: Holm adjusted p values can
    only rise when more hypotheses join the group."""
    from app.forecast import metrics

    rng = np.random.default_rng(0)
    for _ in range(200):
        ps = {f"h{i}": float(p) for i, p in enumerate(rng.uniform(0, 0.2, 3))}
        more = {**ps, **{f"x{i}": float(p) for i, p in enumerate(rng.uniform(0, 0.2, 3))}}
        small, big = metrics.holm(ps), metrics.holm(more)
        assert all(big[k] >= small[k] - 1e-15 for k in ps)


def test_order_cap_refills_only_on_decision_rows():
    """Why the ① wrapper has an every-bar sensitivity: the engine does not retry an order
    the 5% cap clipped. With month-end rows the SPY refill takes months; with a row on every
    bar it takes about 0.8 / 0.05 = 16 sessions, as the registration expected."""
    inputs = market()
    cfg = BacktestConfig(costs=FREE, taxes=NO_TAX, liquidate_at_end=False)
    start, end = date(2019, 1, 2), date(2019, 12, 31)
    limits = RiskLimits()
    f = pd.Series(0.0, index=pd.bdate_range("2018-12-03", "2019-12-31"))
    f.loc["2019-06-03":] = 1.0
    base = {"SPY": 0.8, "BTC-USD": 0.2}
    from app.strategy.backtest import run_backtest

    monthly = a35.wrapper_1_decisions({"SPY": f}, base, start, end)
    every = a35.daily_dates(inputs, ["SPY"], start, end)
    daily = timing.decisions({"SPY": f}, base, start, end, rebalance_dates=every)
    m = run_backtest(monthly, inputs, cfg, limits=limits, start=start, end=end)
    d = run_backtest(daily, inputs, cfg, limits=limits, start=start, end=end)
    assert m.weights.loc["2019-07-15", "SPY"] < 0.2  # two or three 5% steps so far
    assert d.weights.loc["2019-07-15", "SPY"] > 0.7
    days = a35.daily_dates(inputs, ["SPY", "BTC-USD"], start, date(2019, 1, 31))
    assert days[0] == pd.Timestamp("2019-01-02") and len(days) == 30  # coin days included


def test_registration_hash_ignores_appended_result_blocks_only():
    text = (
        "intro\n\n## S3~S5 공통 — x\n\n- rule A\n\n---\n\n## S3 — y\n\n- rule B\n\n---\n\n"
        "## S5 — z\n\n- rule C\n\n## 변경 이력\n- old\n"
    )
    h = a35.registration_hash(text)
    block = "### 결과 (2026-11-27)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- 기각\n\n"
    with_results = text.replace("- rule B\n\n---", "- rule B\n\n" + block + "---").replace(
        "- rule C\n\n## 변경", "- rule C\n\n" + block + "## 변경"
    )
    assert with_results != text and a35.registration_hash(with_results) == h
    assert a35.registration_hash(with_results.replace("- rule B", "- rule B2")) != h
    assert a35.registration_hash(text.replace("- rule C", "- rule C2")) != h
    other = text.replace("- rule B\n\n---", "- rule B\n\n### 결과 없음\n\n---")
    assert a35.registration_hash(other) != h  # only "### 결과 (" blocks are left out


def test_registration_hash_changes_when_a_result_heading_swallows_registration_lines():
    text = (
        "## S3~S5 공통 — x\n\n- rule A\n\n---\n\n## S3 — y\n\n- rule B1\n- rule B2\n\n---\n\n"
        "## S5 — z\n\n- rule C\n\n## 변경 이력\n- old\n"
    )
    h = a35.registration_hash(text)
    mid = text.replace("- rule B2\n", "### 결과 (2026-11-27)\n- rule B2\n")
    assert a35.registration_hash(mid) != h  # rule B2 would be dropped from the hash
    early = text.replace("- rule B1\n", "### 결과 (2026-11-27)\n- rule B1\n")
    assert a35.registration_hash(early) != h
    last = text.replace("- rule C\n", "### 결과 (2026-11-27)\n- rule C\n")
    assert a35.registration_hash(last) != h  # the S5 section runs up to the change log
