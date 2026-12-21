"""Portfolio coach pure module (app/strategy/coach.py, D-033): validation, fail-closed
behaviour, target construction, rebalance tolerance, patterns. Synthetic values only; the
hand-computed "answer" tests live in test_coach_math.py (written by someone else)."""

import json
import math
import os
import re
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.config import Settings, get_settings
from app.strategy import coach
from app.strategy.coach import (
    NO_PICK_NOTE_KO,
    PATTERN_LABELS_KO,
    VIOLATION_LABELS_KO,
    CashRecord,
    Exposure,
    HoldingView,
    InputError,
    MonthCount,
    Policy,
    TradeView,
    Weights,
    averaging_down_below_cut,
    beta,
    cap_class_weights,
    chasing_buys,
    choose_grid,
    concentration,
    construct_targets,
    correlation_table,
    exposure,
    krw_return_frame,
    monthly_trade_counts,
    overtrading,
    period_review,
    pretrade_check,
    quick_rebuy_after_loss,
    rebalance_plan,
    required_annual_return_pct,
    risk_contributions,
    risk_window,
    rule_lag,
    twr_index,
    violations,
    weights,
    what_if_weights,
)
from app.strategy.risk import Book, RiskLimits

TODAY = date(2026, 10, 16)
# Wide limits isolate the target-construction rules from the symbol caps.
WIDE = RiskLimits(max_position_weight=1.0, max_order_fraction=1.0)
BANNED_WORDS = ("추천", "사세요", "파세요", "오를", "예상 수익")


@pytest.fixture
def clean_env(monkeypatch):
    """Settings built here never see backend/.env or the shell's AM_ variables (ISSUE-014)."""
    for key in list(os.environ):
        if key.upper().startswith("AM_"):
            monkeypatch.delenv(key)
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def config(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)


def holding(
    symbol: str,
    asset_class: str = "stock",
    value: float = 100.0,
    target: float | None = None,
    currency: str = "USD",
    cost: float | None = None,
) -> HoldingView:
    return HoldingView(
        symbol=symbol,
        asset_class=asset_class,
        currency=currency,
        quantity=1.0,
        price=value,
        price_krw=value,
        value_krw=value,
        cost_basis_krw=value if cost is None else cost,
        target_pct=target,
    )


def trade(
    id: int,
    symbol: str,
    side: str,
    day: date,
    price: float,
    *,
    avg_before: float | None = None,
    qty_before: float = 0.0,
    quantity: float = 1.0,
    asset_class: str = "stock",
) -> TradeView:
    return TradeView(
        id=id,
        symbol=symbol,
        asset_class=asset_class,
        side=side,
        date=day,
        quantity=quantity,
        price=price,
        currency="USD",
        avg_cost_before=avg_before,
        qty_before=qty_before,
    )


def closes(values, start: date = date(2026, 1, 1), freq: str = "D") -> pd.Series:
    return pd.Series(
        [float(v) for v in values], index=pd.date_range(start, periods=len(values), freq=freq)
    )


def returns_frame(seed: int, rows: int, symbols: tuple[str, ...], scale: float = 0.01):
    rng = np.random.default_rng(seed)
    data = rng.normal(0.0, scale, size=(rows, len(symbols)))
    index = pd.bdate_range(date(2023, 1, 2), periods=rows)
    return pd.DataFrame(data, index=index, columns=list(symbols))


def policy(**kwargs) -> Policy:
    base = {"target_stock_pct": 80.0, "target_crypto_pct": 20.0, "target_cash_pct": 0.0}
    base.update(kwargs)
    return Policy(**base)


def text_of(obj) -> str:
    return " ".join(str(v) for v in asdict(obj).values())


# --- Policy --------------------------------------------------------------------------------


def test_policy_defaults_are_valid():
    p = Policy()
    assert p.target_stock_pct + p.target_crypto_pct + p.target_cash_pct == 100.0
    assert p.notes() == []


@pytest.mark.parametrize("stock,crypto,cash", [(80, 20, 5), (50, 20, 20), (0, 0, 0), (100, 1, 0)])
def test_policy_rejects_class_targets_not_summing_to_100(stock, crypto, cash):
    with refused_input(None) as info:
        Policy(target_stock_pct=stock, target_crypto_pct=crypto, target_cash_pct=cash)
    assert "합이 100" in str(info.value) and f"{stock + crypto + cash:g}%" in str(info.value)


def test_policy_accepts_float_noise_in_the_sum():
    Policy(
        target_stock_pct=33.3333333,
        target_crypto_pct=33.3333333,
        target_cash_pct=33.3333334,
        max_crypto_weight_pct=40,
    )


def test_policy_rejects_crypto_target_above_crypto_cap():
    with refused_input("target_crypto_pct") as info:
        Policy(
            target_stock_pct=50, target_crypto_pct=40, target_cash_pct=10, max_crypto_weight_pct=30
        )
    assert "40%" in str(info.value) and "30%" in str(info.value)


@pytest.mark.parametrize(
    "field",
    [
        "drawdown_tolerance_pct",
        "max_position_weight_pct",
        "max_crypto_weight_pct",
        "max_total_risk_pct",
        "rebalance_band_pt",
        "target_stock_pct",
        "monthly_contribution_krw",
        "goal_krw",
    ],
)
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_policy_rejects_non_finite_numbers(field, bad):
    with refused_input(field):
        Policy(**{field: bad})


@pytest.mark.parametrize(
    "field",
    [
        "drawdown_tolerance_pct",
        "max_position_weight_pct",
        "max_crypto_weight_pct",
        "max_total_risk_pct",
    ],
)
@pytest.mark.parametrize("bad", [0, 100, -1, 150])
def test_policy_caps_must_be_strictly_between_0_and_100(field, bad):
    with refused_input(field) as info:
        Policy(**{field: bad})
    assert "0보다 크고 100보다 작은" in str(info.value)


def test_policy_crypto_cap_may_equal_the_crypto_target():
    p = Policy(
        target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0, max_crypto_weight_pct=30
    )
    assert p.target_crypto_pct == p.max_crypto_weight_pct


@pytest.mark.parametrize("bad", [-1, 100, 250])
def test_policy_band_is_zero_or_more_and_below_100(bad):
    with refused_input("rebalance_band_pt"):
        Policy(rebalance_band_pt=bad)
    assert Policy(rebalance_band_pt=0).rebalance_band_pt == 0.0


def test_policy_rejects_negative_contribution_and_non_positive_goal():
    with refused_input("monthly_contribution_krw"):
        Policy(monthly_contribution_krw=-1)
    for bad in (0, -5):
        with refused_input("goal_krw"):
            Policy(goal_krw=bad)


def test_policy_goal_date_checks_only_the_type():
    with refused_input("goal_date"):
        Policy(goal_date="2030-01-01")
    assert Policy(goal_date=date(2020, 1, 1)).goal_date == date(2020, 1, 1)  # past: service's job


def test_policy_coerces_decimal_and_int_to_float():
    p = Policy(
        drawdown_tolerance_pct=Decimal("15"),
        target_stock_pct=Decimal("60"),
        target_crypto_pct=20,
        target_cash_pct=Decimal("20.0"),
        goal_krw=Decimal("5000000"),
    )
    assert isinstance(p.drawdown_tolerance_pct, float) and p.drawdown_tolerance_pct == 15.0
    assert isinstance(p.goal_krw, float)
    assert p.target_stock_pct + p.target_crypto_pct + p.target_cash_pct == 100.0


def test_policy_is_frozen():
    with pytest.raises(AttributeError):
        Policy().target_cash_pct = 5  # type: ignore[misc]


def test_from_config_maps_risk_limits_and_budgets(clean_env):
    p = Policy.from_config(config())
    assert p.max_position_weight_pct == 20.0
    assert p.drawdown_tolerance_pct == 20.0
    assert p.max_crypto_weight_pct == 30.0
    assert p.max_total_risk_pct == 8.0
    assert p.rebalance_band_pt == 5.0
    assert (p.target_stock_pct, p.target_crypto_pct, p.target_cash_pct) == (80.0, 20.0, 0.0)
    assert p.goal_krw is None and p.goal_date is None and p.monthly_contribution_krw == 0.0


def test_from_config_reads_coach_settings_and_leaves_cash_as_the_rest(clean_env):
    s = config(
        coach_max_crypto_weight_pct=Decimal("40"),
        coach_max_total_risk_pct=Decimal("5"),
        strategy_budget_stock=Decimal("0.5"),
        strategy_budget_crypto=Decimal("0.3"),
        rules_target_weight_gap_pt=Decimal("3"),
        risk_max_position_weight=Decimal("0.15"),
    )
    p = Policy.from_config(s)
    assert (p.max_crypto_weight_pct, p.max_total_risk_pct) == (40.0, 5.0)
    assert (p.target_stock_pct, p.target_crypto_pct) == (50.0, 30.0)
    assert p.target_cash_pct == pytest.approx(20.0)
    assert p.rebalance_band_pt == 3.0 and p.max_position_weight_pct == 15.0


def test_from_config_clamps_crypto_budget_to_the_crypto_cap(clean_env):
    # Limits bind, targets yield: a 50% crypto budget with a 30% cap gives a 30% target.
    s = config(strategy_budget_stock=Decimal("0.4"), strategy_budget_crypto=Decimal("0.5"))
    p = Policy.from_config(s)
    assert p.target_crypto_pct == 30.0
    assert p.target_cash_pct == pytest.approx(30.0)


def test_coach_settings_reject_out_of_range(clean_env):
    from pydantic import ValidationError

    for bad in ("0", "100", "-3"):
        with pytest.raises(ValidationError):
            config(coach_max_crypto_weight_pct=Decimal(bad))
        with pytest.raises(ValidationError):
            config(coach_max_total_risk_pct=Decimal(bad))


def test_limits_only_narrow_the_symbol_cap():
    base = RiskLimits(max_position_weight=0.20, max_index_fund_weight=0.80)
    narrow = policy(max_position_weight_pct=10).limits(base)
    assert narrow.max_position_weight == pytest.approx(0.10)
    assert narrow.max_index_fund_weight == 0.80  # SPY cap untouched (D-025)
    wide = policy(max_position_weight_pct=50).limits(base)
    assert wide.max_position_weight == 0.20  # never widened
    assert wide.max_drawdown == base.max_drawdown


def test_notes_flag_a_tolerance_looser_than_the_project_limit():
    assert policy(drawdown_tolerance_pct=20).notes() == []
    notes = policy(drawdown_tolerance_pct=35).notes()
    assert "견딜 수 있는 하락 35%는 이 앱의 기본 안전 한도(20%)보다 커요" in notes
    # No hint of a paper-trading account the user never opened.
    assert not any("모의투자" in n or "느슨" in n for n in notes)
    assert coach.DRAWDOWN_TOLERANCE_EXPLAIN_KO == (
        "내 돈 전체가 가장 높았을 때보다 이만큼 줄어도 버틸 수 있다는 뜻이에요"
    )


def test_notes_flag_a_goal_without_a_date_and_vice_versa():
    assert any("목표일" in n for n in policy(goal_krw=1_000_000).notes())
    assert any("목표일" in n for n in policy(goal_date=date(2030, 1, 1)).notes())
    assert policy(goal_krw=1_000_000, goal_date=date(2030, 1, 1)).notes() == []


# --- CashRecord ----------------------------------------------------------------------------


@pytest.mark.parametrize("krw,usd", [(-1, 0), (0, -1), (float("nan"), 0), (0, float("inf"))])
def test_cash_record_rejects_negative_or_non_finite(krw, usd):
    with pytest.raises(ValueError):
        CashRecord(krw=krw, usd=usd, as_of=TODAY)


def test_cash_record_total_and_staleness():
    c = CashRecord(krw=1_000, usd=2, as_of=TODAY - timedelta(days=31))
    assert c.total_krw(1_400) == 1_000 + 2 * 1_400
    with pytest.raises(ValueError):
        c.total_krw(0)
    assert c.stale(TODAY) is True
    assert CashRecord(krw=1, as_of=TODAY - timedelta(days=30)).stale(TODAY) is False
    assert CashRecord(krw=1).stale(TODAY) is False  # no date: "missing", not "stale"


# --- views fail closed -----------------------------------------------------------------------


def test_holding_view_rejects_nan_negative_and_bad_class():
    with pytest.raises(ValueError):
        holding("A", value=float("nan"))
    with pytest.raises(ValueError):
        holding("A", value=-1)
    with pytest.raises(ValueError, match="asset_class"):
        holding("A", asset_class="bond")
    with pytest.raises(ValueError, match="target_pct"):
        holding("A", target=120)


def test_trade_view_rejects_nan_negative_and_bad_side():
    with pytest.raises(ValueError):
        trade(1, "A", "buy", TODAY, 10.0, quantity=float("nan"))
    with pytest.raises(ValueError):
        trade(1, "A", "buy", TODAY, 10.0, quantity=-1)
    with pytest.raises(ValueError):
        trade(1, "A", "buy", TODAY, 10.0, qty_before=-1)
    with pytest.raises(ValueError, match="side"):
        trade(1, "A", "short", TODAY, 10.0)
    with pytest.raises(ValueError, match="date"):
        trade(1, "A", "buy", "2026-01-01", 10.0)  # type: ignore[arg-type]


# --- weights, concentration, exposure -----------------------------------------------------------


def test_weights_on_both_bases():
    hs = [holding("A", value=300), holding("B", "crypto", value=100, currency="KRW")]
    w = weights(hs, cash_krw=100)
    by = {x.symbol: x for x in w}
    assert by["A"].weight_pct == pytest.approx(60.0)
    assert by["A"].invested_weight_pct == pytest.approx(75.0)
    assert by["B"].weight_pct == pytest.approx(20.0)
    assert sum(x.weight_pct for x in w) == pytest.approx(80.0)  # the rest is cash
    assert sum(x.invested_weight_pct for x in w) == pytest.approx(100.0)


def test_weights_without_cash_use_the_invested_base():
    w = weights([holding("A", value=300), holding("B", value=100)], cash_krw=None)
    for x in w:
        assert x.weight_pct == x.invested_weight_pct


def test_weights_reject_duplicates_negative_cash_and_handle_empty():
    with pytest.raises(ValueError, match="twice"):
        weights([holding("A"), holding("A")], None)
    with pytest.raises(ValueError):
        weights([holding("A")], cash_krw=-1)
    assert weights([], cash_krw=None) == []
    assert weights([], cash_krw=100) == []


def test_concentration_structure():
    w = weights([holding("A", value=500), holding("B", value=300), holding("C", value=200)], None)
    c = concentration(w)
    assert c.count == 3 and c.top1_symbol == "A"
    assert c.top1_pct == pytest.approx(50.0) and c.top3_pct == pytest.approx(100.0)
    assert 1.0 <= c.effective_n <= c.count
    assert 1.0 / c.count <= c.hhi <= 1.0
    empty = concentration([])
    assert (empty.count, empty.top1_symbol, empty.hhi, empty.effective_n) == (0, None, 0.0, 0.0)


def test_concentration_of_one_holding_is_total():
    c = concentration(weights([holding("A", value=42)], None))
    assert c.hhi == pytest.approx(1.0) and c.effective_n == pytest.approx(1.0)


def test_exposure_shares_add_up_and_track_usd():
    hs = [
        holding("A", value=300),
        holding("B", "crypto", value=100, currency="KRW"),
        holding("C", "crypto", value=100, currency="USD"),
    ]
    e = exposure(hs, cash_krw=500)
    assert e.equity_krw == 1000 and e.invested_krw == 500
    assert e.stock_pct + e.crypto_pct + e.cash_pct == pytest.approx(100.0)
    assert e.usd_pct == pytest.approx(40.0)  # A and C
    no_cash = exposure(hs, cash_krw=None)
    assert no_cash.cash_pct is None
    assert no_cash.stock_pct + no_cash.crypto_pct == pytest.approx(100.0)


def test_exposure_of_nothing_is_zero():
    e = exposure([], cash_krw=None)
    assert (e.equity_krw, e.stock_pct, e.crypto_pct, e.usd_pct) == (0.0, 0.0, 0.0, 0.0)


# --- krw_return_frame --------------------------------------------------------------------------


def test_return_frame_fails_closed_on_empty_or_nan_input():
    fx = closes([1400.0] * 10)
    with pytest.raises(ValueError, match="empty"):
        krw_return_frame({}, fx, {}, "all")
    bad = closes([1, 2, float("nan"), 4])
    with pytest.raises(ValueError, match="missing"):
        krw_return_frame({"A": bad}, fx, {"A": "USD"}, "all")
    with pytest.raises(ValueError, match="fx"):
        krw_return_frame({"A": closes([1, 2, 3])}, pd.Series(dtype=float), {"A": "USD"}, "all")
    with pytest.raises(ValueError, match="currency"):
        krw_return_frame({"A": closes([1, 2, 3])}, fx, {}, "all")
    with pytest.raises(ValueError, match="asset_class"):
        krw_return_frame({"A": closes([1, 2, 3])}, fx, {"A": "USD"}, "stock")
    with pytest.raises(ValueError, match="no symbol is a stock"):
        krw_return_frame(
            {"A": closes([1, 2, 3])}, fx, {"A": "USD"}, "stock", asset_class={"A": "crypto"}
        )


def test_return_frame_converts_usd_with_the_rate_and_keeps_krw():
    days = pd.bdate_range(date(2026, 1, 5), periods=6)
    usd = pd.Series([10.0, 11.0, 11.0, 12.0, 12.0, 13.0], index=days)
    fx = pd.Series([1000.0, 1000.0, 1100.0, 1100.0, 1100.0, 1100.0], index=days)
    krw = pd.Series([100.0, 100.0, 90.0, 90.0, 99.0, 99.0], index=days)
    r = krw_return_frame({"A": usd, "K": krw}, fx, {"A": "USD", "K": "KRW"}, "all")
    assert list(r.columns) == ["A", "K"] and len(r) == 5  # first grid date dropped
    assert r["A"].iloc[0] == pytest.approx(0.10)  # price up, rate flat
    assert r["A"].iloc[1] == pytest.approx(0.10)  # price flat, rate up 10%
    assert r["K"].iloc[1] == pytest.approx(-0.10)  # KRW series used as it is


def test_return_frame_stock_grid_folds_the_weekend_into_monday():
    fri, sat, sun, mon = (date(2026, 1, 9) + timedelta(days=i) for i in range(4))
    stock = pd.Series([100.0, 101.0], index=pd.to_datetime([fri, mon]))
    coin = pd.Series([100.0, 110.0, 99.0, 120.0], index=pd.to_datetime([fri, sat, sun, mon]))
    fx = pd.Series([1000.0, 1000.0], index=pd.to_datetime([fri, mon]))
    r = krw_return_frame(
        {"S": stock, "C": coin},
        fx,
        {"S": "USD", "C": "USD"},
        "stock",
        asset_class={"S": "stock", "C": "crypto"},
    )
    assert [d.date() for d in r.index] == [mon]
    assert r.loc[pd.Timestamp(mon), "C"] == pytest.approx(0.20)
    everyday = krw_return_frame({"S": stock, "C": coin}, fx, {"S": "USD", "C": "USD"}, "all")
    assert len(everyday) == 3
    assert everyday["S"].isna().sum() == 0  # stock forward-filled over the weekend


def test_return_frame_short_history_is_nan_before_the_first_bar():
    days = pd.bdate_range(date(2026, 1, 5), periods=8)
    a = pd.Series(np.linspace(10, 17, 8), index=days)
    b = pd.Series([5.0, 6.0, 7.0], index=days[-3:])
    fx = pd.Series(1000.0, index=days)
    r = krw_return_frame({"A": a, "B": b}, fx, {"A": "USD", "B": "USD"}, "all")
    assert r["A"].notna().all()
    assert r["B"].isna().sum() == 5 and r["B"].notna().sum() == 2


def test_return_frame_accepts_date_indexes_and_explicit_grids():
    days = [date(2026, 1, 5) + timedelta(days=i) for i in range(5)]
    a = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0], index=days)
    fx = pd.Series([1.0] * 5, index=days)
    r = krw_return_frame({"A": a}, fx, {"A": "KRW"}, days[::2])
    assert len(r) == 2 and r["A"].iloc[0] == pytest.approx(2.0)
    with pytest.raises(ValueError, match="fewer than two"):
        krw_return_frame({"A": a}, fx, {"A": "KRW"}, days[:1])


def test_choose_grid():
    assert choose_grid({"A": "stock", "B": "crypto"}) == ("stock", 252)
    assert choose_grid({"B": "crypto"}) == ("all", 365)
    assert choose_grid({}) == ("all", 365)


# --- risk_window -----------------------------------------------------------------------------


def test_risk_window_fails_closed_on_empty_frame_and_bad_numbers():
    frame = returns_frame(1, 300, ("A", "B"))
    with pytest.raises(ValueError, match="empty"):
        risk_window(pd.DataFrame(), {"A": 50}, 1000, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="infinite"):
        bad = frame.copy()
        bad.iloc[3, 0] = np.inf
        risk_window(bad, {"A": 50, "B": 50}, 1000, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="weights_pct"):
        risk_window(frame, {"A": float("nan")}, 1000, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="equity_krw"):
        risk_window(frame, {"A": 50}, -1, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="duplicate"):
        dup = pd.concat([frame, frame["A"]], axis=1)
        risk_window(dup, {"A": 50}, 1000, name="1y", periods_per_year=252)


def test_risk_window_usable_with_two_full_columns():
    frame = returns_frame(2, 300, ("A", "B"))
    w = risk_window(frame, {"A": 60, "B": 40}, 1_000_000, name="1y", periods_per_year=252)
    assert w.usable and w.reason is None
    assert w.method == "ledoit_wolf" and w.rows == 300
    assert w.included == ("A", "B") and w.excluded == ()
    assert w.coverage_pct == pytest.approx(100.0)
    assert w.annual_vol_pct > 0
    assert w.swing_1sigma_krw == pytest.approx(w.annual_vol_pct / 100 * 1_000_000)
    assert 0 <= w.max_drawdown_pct <= 100
    if w.peak_at_window_start:
        assert w.drawdown_peak is None and w.drawdown_trough is not None
    else:
        assert w.drawdown_peak <= w.drawdown_trough
    assert w.start == frame.index[0].date() and w.end == frame.index[-1].date()
    assert w.grid == "stock" and w.periods_per_year == 252


def test_risk_window_excludes_short_history_and_renormalises():
    frame = returns_frame(3, 300, ("A", "B"))
    frame.iloc[:250, 1] = np.nan  # B has 50 finite rows
    w = risk_window(frame, {"A": 80, "B": 20}, 1000, name="3y", periods_per_year=252)
    assert w.included == ("A",)
    assert [asdict(e) for e in w.excluded] == [{"symbol": "B", "bars": 50}]
    assert w.coverage_pct == pytest.approx(80.0)
    assert w.usable is True and w.method == "single"
    assert w.rows == 300  # A alone, all its rows
    only_a = risk_window(frame[["A"]], {"A": 100}, 1000, name="3y", periods_per_year=252)
    # A stands in for the whole invested part: same volatility as holding A alone.
    assert w.annual_vol_pct == pytest.approx(only_a.annual_vol_pct)


def test_risk_window_not_usable_below_min_coverage():
    frame = returns_frame(4, 300, ("A", "B"))
    frame.iloc[:250, 1] = np.nan
    w = risk_window(frame, {"A": 60, "B": 40}, 1000, name="3y", periods_per_year=252)
    assert w.coverage_pct == pytest.approx(60.0)
    assert w.usable is False
    assert w.reason is not None and "B" in w.reason and "75%" in w.reason
    assert w.annual_vol_pct > 0  # still reported, just flagged


def test_risk_window_identity_when_too_few_common_rows():
    frame = returns_frame(5, 300, ("A", "B"))
    frame.iloc[150:, 0] = np.nan  # A: rows 0..149
    frame.iloc[:100, 1] = np.nan  # B: rows 100..299, overlap 50
    w = risk_window(frame, {"A": 50, "B": 50}, 1000, name="3y", periods_per_year=252)
    assert w.included == ("A", "B") and w.excluded == ()
    assert w.rows == 50 and w.method == "identity"
    assert w.usable is False and "겹치는" in w.reason


def test_risk_window_without_weights_or_history():
    frame = returns_frame(6, 300, ("A",))
    none = risk_window(frame, {"A": 0}, 1000, name="1y", periods_per_year=252)
    assert none.usable is False and none.reason == "보유 종목이 없습니다"
    assert none.method == "none" and none.rows == 0
    unknown = risk_window(frame, {"Z": 100}, 1000, name="1y", periods_per_year=365)
    assert unknown.usable is False and unknown.excluded[0].bars == 0
    assert unknown.grid == "all"


def test_risk_window_cash_share_earns_zero():
    frame = returns_frame(7, 300, ("A",))
    full = risk_window(frame, {"A": 100}, 1000, name="1y", periods_per_year=252)
    half = risk_window(frame, {"A": 50}, 1000, name="1y", periods_per_year=252)
    assert half.annual_vol_pct == pytest.approx(full.annual_vol_pct / 2)
    assert half.max_drawdown_pct < full.max_drawdown_pct


def one_symbol_returns(prices: list[float]):
    days = pd.bdate_range(date(2026, 3, 2), periods=len(prices))
    series = pd.Series(prices, index=days, dtype=float)
    return (series / series.shift(1) - 1).iloc[1:].to_frame("A"), days


def test_risk_window_peak_at_window_start_has_a_flag_and_no_date():
    # The fall starts from the bar before the first return, which the frame does not hold.
    frame, days = one_symbol_returns([100.0, 80.0, 85.0])
    w = risk_window(frame, {"A": 100}, 1000, name="t", periods_per_year=252, min_rows=2)
    assert w.max_drawdown_pct > 0
    assert w.peak_at_window_start is True and w.drawdown_peak is None
    assert w.drawdown_trough == days[1].date() == w.start
    assert asdict(w)["peak_at_window_start"] is True


def test_risk_window_peak_inside_the_window_is_dated():
    frame, days = one_symbol_returns([100.0, 130.0, 91.0, 120.0])
    w = risk_window(frame, {"A": 100}, 1000, name="t", periods_per_year=252, min_rows=2)
    assert w.peak_at_window_start is False
    assert w.drawdown_peak == days[1].date() and w.drawdown_trough == days[2].date()
    assert w.drawdown_peak < w.drawdown_trough
    rising, _ = one_symbol_returns([100.0, 110.0, 120.0])
    flat = risk_window(rising, {"A": 100}, 1000, name="t", periods_per_year=252, min_rows=2)
    assert flat.max_drawdown_pct == 0.0
    assert (flat.drawdown_peak, flat.drawdown_trough, flat.peak_at_window_start) == (
        None,
        None,
        False,
    )


def test_risk_window_serialises_with_asdict():
    frame = returns_frame(8, 200, ("A", "B"))
    w = risk_window(frame, {"A": 50, "B": 50}, 1000, name="1y", periods_per_year=252)
    d = asdict(w)
    assert set(d) >= {"name", "annual_vol_pct", "max_drawdown_pct", "coverage_pct", "usable"}
    assert d["excluded"] == () and d["included"] == ("A", "B")  # asdict keeps tuples


# --- correlation_table, beta -------------------------------------------------------------------


def test_correlation_table_structure_and_exclusion():
    frame = returns_frame(9, 300, ("A", "B", "C"))
    frame.iloc[:250, 2] = np.nan
    t = correlation_table(frame)
    assert t.symbols == ("A", "B") and t.excluded == ("C",)
    assert t.method == "ledoit_wolf" and t.rows == 300
    m = np.array(t.matrix)
    assert m.shape == (2, 2)
    assert np.allclose(np.diag(m), 1.0) and np.allclose(m, m.T)
    assert correlation_table(frame[["C"]]).method == "none"
    assert correlation_table(frame[["A"]]).method == "single"


def test_beta_none_when_short_or_flat_and_structure_otherwise():
    x = returns_frame(10, 200, ("X",))["X"]
    y = 1.5 * x + returns_frame(11, 200, ("N",))["N"] * 0.1
    assert beta(y.iloc[:30], x.iloc[:30]) is None
    assert beta(y, pd.Series(0.0, index=x.index)) is None
    for level in (0.01, 0.3):
        # A constant benchmark: var(ddof=1) is ~1e-36, not exactly 0, and must still be "flat".
        assert beta(y, pd.Series(level, index=x.index)) is None
    b = beta(y, x)
    assert b is not None and b.rows == 200 and 0.0 <= b.r2 <= 1.0 and b.beta > 0
    shifted = beta(y, x.iloc[100:])
    assert shifted is not None and shifted.rows == 100  # common dates only
    with pytest.raises(ValueError):
        beta(y.replace(y.iloc[0], np.inf), x)


# --- twr_index, period_review -------------------------------------------------------------------


def test_twr_index_starts_at_one_and_ignores_deposits():
    days = pd.date_range(date(2026, 1, 1), periods=3)
    idx = twr_index(
        pd.Series([100.0, 200.0, 220.0], index=days), pd.Series([0, 100, 0], index=days)
    )
    assert idx.iloc[0] == 1.0
    assert idx.iloc[1] == pytest.approx(1.0)  # the day's change was all deposit
    assert idx.iloc[2] == pytest.approx(1.10)


def test_twr_index_aligns_flows_by_date_and_handles_zero_value():
    days = pd.date_range(date(2026, 1, 1), periods=3)
    flows = pd.Series([50.0], index=[date(2026, 1, 2)])  # plain dates, values by Timestamp
    idx = twr_index(pd.Series([0.0, 50.0, 55.0], index=days), flows)
    assert idx.iloc[1] == pytest.approx(1.0)  # previous value 0: return counted as 0
    assert idx.iloc[2] == pytest.approx(1.10)
    assert twr_index(pd.Series([100.0, 90.0], index=days[:2])).iloc[-1] == pytest.approx(0.9)


def test_twr_index_fails_closed():
    days = pd.date_range(date(2026, 1, 1), periods=2)
    with pytest.raises(ValueError):
        twr_index(pd.Series([100.0, np.nan], index=days))
    with pytest.raises(ValueError, match="empty"):
        twr_index(pd.Series(dtype=float))
    with pytest.raises(ValueError, match="flows"):
        twr_index(pd.Series([1.0, 2.0], index=days), pd.Series([np.nan, 0.0], index=days))


def test_twr_index_fails_closed_when_a_day_would_take_the_index_to_or_below_zero():
    # N-COACH-1: a deposit larger than the day's value (an imported trade priced orders of
    # magnitude too high) used to give a negative index and a drawdown of many thousand %.
    days = pd.date_range(date(2026, 1, 1), periods=3)
    with pytest.raises(ValueError, match="2026-01-02") as info:
        twr_index(pd.Series([100.0, 50.0, 60.0], index=days), pd.Series([0, 200, 0], index=days))
    message = str(info.value)
    assert message.startswith("2026-01-02: ")
    # the Unicode minus the screen writes, never an ASCII dash before the number (ISSUE-085)
    assert "−100%" in message and "-100%" not in message and "거래 페이지" in message
    # Exactly −100% (the value equals the deposit) is refused as well ...
    with pytest.raises(ValueError, match="2026-01-02"):
        twr_index(pd.Series([100.0, 200.0, 60.0], index=days), pd.Series([0, 200, 0], index=days))
    # ... while a hair above it is a (terrible but finite) return, and the date is the first
    # offending day, not the last.
    idx = twr_index(pd.Series([100.0, 201.0, 60.0], index=days), pd.Series([0, 200, 0], index=days))
    assert idx.iloc[1] == pytest.approx(0.01) and idx.iloc[2] == pytest.approx(0.01 * 60 / 201)
    with pytest.raises(ValueError, match="2026-01-03"):
        twr_index(pd.Series([100.0, 90.0, 10.0], index=days), pd.Series([0, 0, 20], index=days))
    # A negative value cannot come from the ledger: refused with its date.
    with pytest.raises(ValueError, match="2026-01-01") as neg:
        twr_index(pd.Series([-1.0, 90.0], index=days[:2]))
    assert "음수" in str(neg.value)
    # A zero value means nothing was held: the curve starts again and the day counts as 0.
    idx = twr_index(
        pd.Series([100.0, 0.0, 50.0, 55.0], index=pd.date_range(date(2026, 1, 1), periods=4)),
        pd.Series([0, -100, 50, 0], index=pd.date_range(date(2026, 1, 1), periods=4)),
    )
    assert idx.tolist() == pytest.approx([1.0, 1.0, 1.0, 1.1])


def test_period_review_splits_change_into_contributions_and_market():
    days = [date(2026, 2, 27), date(2026, 3, 5), date(2026, 3, 20), date(2026, 3, 31)]
    history = pd.Series([1000.0, 1500.0, 1450.0, 1600.0], index=days)
    flows = pd.Series([1000.0, 500.0, 0.0, 0.0], index=days)
    r = period_review(history, flows, date(2026, 2, 28), date(2026, 3, 31))
    assert r.start_point == date(2026, 2, 27) and r.end_point == date(2026, 3, 31)
    assert r.start_value_krw == 1000.0 and r.end_value_krw == 1600.0
    assert r.contributions_krw == 500.0  # the 2/27 flow is before (start, end]
    assert r.change_krw == 600.0 and r.market_pnl_krw == 100.0


def test_period_review_first_month_counts_the_first_buy_as_contribution():
    days = [date(2026, 3, 5), date(2026, 3, 31)]
    history = pd.Series([1000.0, 1100.0], index=pd.to_datetime(days))
    flows = pd.Series([1000.0, 0.0], index=days)
    r = period_review(history, flows, date(2026, 2, 28), date(2026, 3, 31))
    assert r.start_point is None and r.start_value_krw == 0.0
    assert r.contributions_krw == 1000.0 and r.market_pnl_krw == pytest.approx(100.0)


def test_period_review_fails_closed():
    history = pd.Series([1.0], index=[date(2026, 3, 5)])
    with pytest.raises(ValueError, match="empty"):
        period_review(pd.Series(dtype=float), None, date(2026, 1, 1), date(2026, 1, 31))
    with pytest.raises(ValueError, match="before"):
        period_review(history, None, date(2026, 3, 31), date(2026, 3, 1))
    with pytest.raises(ValueError, match="no point"):
        period_review(history, None, date(2026, 1, 1), date(2026, 1, 31))
    with pytest.raises(ValueError):
        period_review(
            pd.Series([np.nan], index=[date(2026, 3, 5)]), None, date(2026, 3, 1), date(2026, 3, 31)
        )


# --- cap_class_weights, construct_targets -------------------------------------------------------


def test_cap_class_weights_scales_only_the_class_over_its_cap():
    target = {"A": 0.5, "B": 0.3, "C": 0.2}
    cls = {"A": "stock", "B": "crypto", "C": "crypto"}
    out = cap_class_weights(target, cls, {"crypto": 0.3})
    assert out["A"] == 0.5
    assert out["B"] + out["C"] == pytest.approx(0.3)
    assert out["B"] / out["C"] == pytest.approx(1.5)  # proportions kept
    assert cap_class_weights(target, cls, {"crypto": 0.6}) == target
    assert cap_class_weights(target, cls, {}) == target


def test_cap_class_weights_fails_closed():
    with pytest.raises(ValueError, match="asset_class"):
        cap_class_weights({"A": 0.5}, {}, {"crypto": 0.3})
    with pytest.raises(ValueError):
        cap_class_weights({"A": float("nan")}, {"A": "stock"}, {})
    with pytest.raises(ValueError):
        cap_class_weights({"A": 0.5}, {"A": "crypto"}, {"crypto": -0.1})


def test_targets_explicit_plus_remainder_split_by_current_value():
    hs = [holding("A", value=100, target=15), holding("B", value=300), holding("C", value=100)]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20),
        WIDE,
        cash_known=True,
    )
    assert plan.targets["A"] == pytest.approx(0.15)
    assert plan.targets["B"] + plan.targets["C"] == pytest.approx(0.65)
    assert plan.targets["B"] == pytest.approx(0.65 * 0.75)
    assert plan.source == {"A": "symbol", "B": "remainder", "C": "remainder"}
    assert plan.unallocated_pct == 0.0 and plan.capped == ()
    # No coin held: the coin class is left out (its target is 0 here anyway), D-042 4.
    assert plan.class_targets == {"stock": 80.0, "crypto": None, "cash": 20.0}


def test_targets_explicit_over_class_are_scaled_down_with_a_note():
    hs = [holding("A", target=50), holding("B", target=50), holding("C")]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20),
        WIDE,
        cash_known=True,
    )
    assert plan.targets["A"] == pytest.approx(0.40) and plan.targets["B"] == pytest.approx(0.40)
    assert plan.targets["C"] == 0.0
    assert plan.source == {"A": "scaled", "B": "scaled", "C": "remainder"}
    assert any("넘어" in n for n in plan.notes)
    # N-COACH-9: C ends at 0% (a rebalance would close it), and the note says which symbols.
    note = next(n for n in plan.notes if "목표 0%" in n)
    assert "주식" in note and "1개(C)" in note


def test_targets_remainder_zero_when_explicit_targets_fill_the_class_is_noted():
    # Explicit targets add up to exactly the class target: the symbol without one gets 0.
    hs = [holding("A", target=50), holding("B", target=30), holding("C", value=400)]
    pol = policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20)
    plan = construct_targets(hs, pol, WIDE, cash_known=True)
    assert plan.targets == pytest.approx({"A": 0.5, "B": 0.3, "C": 0.0})
    assert plan.source == {"A": "symbol", "B": "symbol", "C": "remainder"}
    note = next(n for n in plan.notes if "목표 0%" in n)
    assert "주식" in note and "1개(C)" in note
    assert set(plan.targets) == {"A", "B", "C"}  # still no new symbol
    # Several symbols are listed together; a positive remainder gets no such note.
    many = construct_targets(
        [holding("A", target=60), holding("B", target=30), holding("C"), holding("D")],
        pol,
        WIDE,
        cash_known=True,
    )
    assert "2개(C·D)" in next(n for n in many.notes if "목표 0%" in n)
    some = construct_targets([holding("A", target=50), holding("C")], pol, WIDE, cash_known=True)
    assert some.targets["C"] == pytest.approx(0.30)
    assert not any("목표 0%" in n for n in some.notes)


def test_targets_explicit_under_class_without_remainder_are_scaled_up_with_a_note():
    hs = [holding("A", target=15), holding("B", target=15)]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20),
        WIDE,
        cash_known=True,
    )
    assert plan.targets == pytest.approx({"A": 0.40, "B": 0.40})
    assert plan.source == {"A": "scaled", "B": "scaled"}
    assert any("못 미쳐" in n for n in plan.notes)


def test_targets_matching_explicit_are_taken_as_written():
    hs = [holding("A", target=50), holding("B", target=30)]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20),
        WIDE,
        cash_known=True,
    )
    assert plan.targets == pytest.approx({"A": 0.5, "B": 0.3})
    assert plan.source == {"A": "symbol", "B": "symbol"} and plan.notes == ()


def test_targets_class_zero_closes_the_class_and_rebalance_sells_it_all():
    hs = [holding("A", value=800), holding("X", "crypto", value=200, currency="KRW")]
    pol = policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20)
    plan = construct_targets(hs, pol, WIDE, cash_known=True)
    assert plan.targets["X"] == 0.0 and plan.source["X"] == "class_zero"
    book = Book(cash=0.0, positions={"A": 800.0, "X": 200.0})
    orders = rebalance_plan(book, plan, WIDE, band_pt=5)
    sells = [d for d in orders if d.order.side == "sell"]
    assert [(d.order.symbol, d.notional, d.status) for d in sells] == [("X", 200.0, "accepted")]


def test_targets_class_without_holdings_is_left_out_and_names_no_symbol():
    # D-042 4: no stock held, so the 70% stock target is left out and the held classes are
    # scaled back to 100 (coin 30 → coin 100). Nothing unallocated, no new symbol. A cash
    # target of 0 is no cash target (ISSUE-109): cash is not a class here.
    hs = [holding("X", "crypto", value=100, currency="KRW")]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0),
        WIDE,
        cash_known=True,
        cash_krw=0.0,
    )
    assert plan.unallocated_pct == 0.0
    assert plan.class_targets == {"stock": None, "crypto": pytest.approx(100.0), "cash": None}
    # The coin cap (30%) still holds the coin at 30%: that is the cap, not the empty class.
    assert plan.targets == pytest.approx({"X": 0.30}) and plan.capped == ("X",)
    assert any(NO_PICK_NOTE_KO in n and "주식 목표 70%" in n for n in plan.notes)
    assert set(plan.targets) == {"X"}  # no new symbol


def test_targets_apply_symbol_and_crypto_caps_and_sum_to_at_most_one():
    hs = [
        holding("A", value=500),
        holding("X", "crypto", value=125, currency="KRW"),
        holding("Y", "crypto", value=125, currency="KRW"),
    ]
    pol = policy(
        target_stock_pct=50, target_crypto_pct=25, target_cash_pct=25, max_crypto_weight_pct=30
    )
    # Cash unknown: 50/25 renormalise to 66.7/33.3 of the invested amount, so the crypto cap
    # (30%) binds on the class and the symbol cap (20%) on the single stock.
    plan = construct_targets(hs, pol, RiskLimits(max_position_weight=0.20), cash_known=False)
    assert plan.class_targets["cash"] is None
    assert plan.class_targets["crypto"] == pytest.approx(100 / 3)
    assert plan.targets["X"] == pytest.approx(0.15) and plan.targets["Y"] == pytest.approx(0.15)
    assert plan.targets["A"] == pytest.approx(0.20)
    assert set(plan.capped) == {"A", "X", "Y"}
    assert sum(plan.targets.values()) == pytest.approx(0.50)
    # What stays cash is said from the book after the orders, not from the targets (ISSUE-126).
    assert not any("현금으로 남" in n for n in plan.notes)
    assert plan.crypto == ("X", "Y") and plan.max_crypto_weight == pytest.approx(0.30)
    # One line about cash: the before-buy check's sentence and where the buys' money comes from.
    assert plan.notes == (coach.REBALANCE_CASH_UNKNOWN_KO,)


def test_targets_all_explicit_zero_leaves_class_unallocated():
    hs = [holding("A", target=0), holding("B", target=0)]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20),
        WIDE,
        cash_known=True,
    )
    assert plan.targets == {"A": 0.0, "B": 0.0}
    assert plan.unallocated_pct == pytest.approx(80.0)


@pytest.mark.parametrize("seed", range(6))
def test_targets_never_exceed_one_or_a_cap(seed):
    rng = np.random.default_rng(seed)
    hs = []
    for i in range(int(rng.integers(1, 7))):
        cls = "stock" if rng.random() < 0.6 else "crypto"
        target = float(rng.integers(0, 60)) if rng.random() < 0.5 else None
        hs.append(holding(f"S{i}", cls, value=float(rng.integers(1, 1000)), target=target))
    crypto = float(rng.integers(0, 31))
    stock = float(rng.integers(0, int(100 - crypto) + 1))
    pol = policy(
        target_stock_pct=stock, target_crypto_pct=crypto, target_cash_pct=100 - stock - crypto
    )
    limits = RiskLimits(max_position_weight=0.20)
    recorded = bool(rng.integers(0, 2))
    plan = construct_targets(
        hs, pol, limits, cash_known=recorded, cash_krw=100.0 if recorded else None
    )
    assert sum(plan.targets.values()) <= 1.0 + 1e-9
    assert all(w <= 0.20 + 1e-9 for w in plan.targets.values())
    crypto_total = sum(
        w
        for s, w in plan.targets.items()
        if s in {h.symbol for h in hs if h.asset_class == "crypto"}
    )
    assert crypto_total <= pol.max_crypto_weight_pct / 100 + 1e-9
    assert set(plan.targets) == {h.symbol for h in hs}
    assert set(plan.source.values()) <= {"symbol", "remainder", "scaled", "class_zero"}


def test_targets_reject_duplicate_holdings():
    with pytest.raises(ValueError, match="twice"):
        construct_targets([holding("A"), holding("A")], policy(), WIDE, cash_known=True)


# --- rebalance_plan ------------------------------------------------------------------------------


def two_stock_plan():
    hs = [holding("A", target=50), holding("B", target=50)]
    return construct_targets(
        hs,
        policy(target_stock_pct=100, target_crypto_pct=0, target_cash_pct=0),
        WIDE,
        cash_known=True,
        cash_krw=0.0,
    )


def test_rebalance_drift_inside_the_band_means_no_orders():
    plan = two_stock_plan()
    assert rebalance_plan(Book(0.0, {"A": 54.0, "B": 46.0}), plan, WIDE, band_pt=5) == []


def test_rebalance_drift_beyond_the_band_sells_first_then_buys():
    plan = two_stock_plan()
    orders = rebalance_plan(Book(0.0, {"A": 56.0, "B": 44.0}), plan, WIDE, band_pt=5)
    assert [(d.order.symbol, d.order.side) for d in orders] == [("A", "sell"), ("B", "buy")]
    assert orders[0].notional == pytest.approx(6.0) and orders[1].notional == pytest.approx(6.0)
    assert all(d.status == "accepted" for d in orders)


def test_rebalance_without_cash_funds_buys_from_sales_only():
    hs = [holding("A", target=40), holding("B", target=40), holding("C", target=20)]
    plan = construct_targets(
        hs,
        policy(target_stock_pct=100, target_crypto_pct=0, target_cash_pct=0),
        WIDE,
        cash_known=False,
    )
    # The two small overweights sit inside the band, so nothing is sold and the buy has no cash.
    orders = rebalance_plan(Book(0.0, {"A": 44.0, "B": 44.0, "C": 12.0}), plan, WIDE, band_pt=5)
    assert [(d.order.symbol, d.order.side, d.status) for d in orders] == [("C", "buy", "rejected")]
    assert "cash" in orders[0].reasons
    # With no cash target, cash in the book is not spent either (ISSUE-136); with one, it is.
    unfunded = rebalance_plan(Book(10.0, {"A": 44.0, "B": 44.0, "C": 12.0}), plan, WIDE, band_pt=5)
    assert [(d.order.symbol, d.status, d.notional) for d in unfunded] == [("C", "rejected", 0.0)]
    pol = policy(target_stock_pct=90, target_crypto_pct=0, target_cash_pct=10)
    plan = construct_targets(hs, pol, WIDE, cash_known=True, cash_krw=20.0)
    funded = rebalance_plan(Book(20.0, {"A": 44.0, "B": 44.0, "C": 12.0}), plan, WIDE, band_pt=5)
    # 20 of 120 is cash and 12 of it is the cash target: 8 is what a buy may take (ISSUE-138 d).
    (buy,) = funded
    assert (buy.order.symbol, buy.order.side, buy.status) == ("C", "buy", "clipped")
    assert buy.notional == pytest.approx(8.0) and buy.reasons == ("cash_target",)


def test_rebalance_band_zero_trades_every_difference_and_rejects_bad_band():
    plan = two_stock_plan()
    orders = rebalance_plan(Book(0.0, {"A": 50.5, "B": 49.5}), plan, WIDE, band_pt=0)
    assert len(orders) == 2
    with pytest.raises(ValueError):
        rebalance_plan(Book(0.0, {"A": 50.0, "B": 50.0}), plan, WIDE, band_pt=-1)


# --- violations ----------------------------------------------------------------------------------


def w_of(
    symbol: str, pct: float, asset_class: str = "stock", target: float | None = None
) -> Weights:
    return Weights(symbol, asset_class, "USD", pct, pct, pct, target)


def expo(stock: float, crypto: float, cash: float | None, usd: float = 0.0) -> Exposure:
    return Exposure(100.0, stock + crypto, stock, crypto, cash, usd)


def codes(found) -> list[str]:
    return [v.code for v in found]


def check(**overrides):
    args = {
        "policy": policy(target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10),
        "weights": [w_of("A", 20), w_of("B", 20), w_of("X", 20, "crypto")],
        "exposure": expo(70, 20, 10),  # exactly on target: no class drift by default
        "risk3y": None,
        "total_risk_pct": None,
        "cash": CashRecord(krw=400, as_of=TODAY),
        "today": TODAY,
        "kill_tripped": False,
        "limits": RiskLimits(max_position_weight=0.20),
    }
    args.update(overrides)
    return violations(**args)


def test_violations_position_over_cap_only_above_the_cap():
    # (a coin is held, as the exposure says: a class nobody holds is left out of the targets)
    found = check(weights=[w_of("A", 20), w_of("B", 20.5), w_of("X", 20, "crypto")])
    assert codes(found) == ["position_over_cap"]  # A sits exactly on the cap
    over = found[0]
    assert over.subject == "B" and over.severity == "warn"
    assert over.value == 20.5 and over.limit == 20.0
    assert over.label_ko == VIOLATION_LABELS_KO["position_over_cap"] and "B" in over.detail


def test_violations_index_fund_uses_its_own_cap():
    found = check(weights=[w_of("SPY", 60)], exposure=expo(60, 0, 40))
    assert "position_over_cap" not in codes(found)


def test_violations_crypto_over_cap_and_class_drift():
    found = check(exposure=expo(40, 35, 25))
    assert "crypto_over_cap" in codes(found)
    drift = [v for v in found if v.code == "class_drift"]
    assert {v.subject for v in drift} == {"stock", "crypto", "cash"}
    assert all(v.value is not None and v.limit is not None for v in drift)
    quiet = check(exposure=expo(72, 18, 10))
    assert codes(quiet) == []


def test_violations_class_drift_without_cash_uses_the_invested_base():
    # Targets 70/20/10 become 77.8/22.2 of the invested amount; 78/22 is inside the band.
    found = check(cash=None, exposure=expo(78, 22, None))
    assert codes(found) == ["cash_missing"]
    assert found[0].severity == "info"


def test_violations_drawdown_only_when_usable():
    frame = returns_frame(12, 300, ("A",))
    window = risk_window(frame, {"A": 100}, 1000, name="3y", periods_per_year=252)
    deep = coach.RiskWindow(**{**asdict(window), "max_drawdown_pct": 33.0, "excluded": ()})
    found = check(risk3y=deep)
    assert "drawdown_over_tolerance" in codes(found)
    v = next(x for x in found if x.code == "drawdown_over_tolerance")
    assert v.value == 33.0 and v.limit == 20.0
    # N-COACH-7: the sentence carries the Korean label, the subject keeps the window code.
    assert "지난 3년을" in v.detail and "3y" not in v.detail and v.subject == "3y"
    unusable = coach.RiskWindow(**{**asdict(deep), "usable": False})
    assert "drawdown_over_tolerance" not in codes(check(risk3y=unusable))


def test_window_label_ko_maps_known_names_and_keeps_the_rest():
    assert coach.window_label_ko("1y") == "1년" and coach.window_label_ko("3y") == "3년"
    assert coach.window_label_ko("6m") == "6m"
    assert coach.WINDOW_LABELS_KO == {"1y": "1년", "3y": "3년"}


def test_violations_total_risk_cash_stale_targets_and_kill_switch():
    found = check(
        total_risk_pct=9.5,
        cash=CashRecord(krw=1, as_of=TODAY - timedelta(days=45)),
        kill_tripped=True,
        weights=[w_of("A", 20, target=50), w_of("B", 20, target=30), w_of("X", 20, "crypto")],
    )
    assert codes(found) == [
        "total_risk_over_cap",
        "cash_stale",
        "targets_exceed_class",
        "kill_switch_tripped",
    ]
    by = {v.code: v for v in found}
    assert by["total_risk_over_cap"].severity == "warn" and by["total_risk_over_cap"].limit == 8.0
    assert by["cash_stale"].value == 45.0 and by["cash_stale"].severity == "info"
    assert by["targets_exceed_class"].value == 80.0 and by["targets_exceed_class"].limit == 70.0
    assert by["kill_switch_tripped"].severity == "info"
    assert "total_risk_over_cap" not in codes(check(total_risk_pct=8.0))


def test_violations_wording_avoids_advice_words():
    found = check(
        exposure=expo(40, 35, 25),
        total_risk_pct=9.5,
        kill_tripped=True,
        weights=[w_of("B", 30, target=90)],
    )
    text = " ".join(text_of(v) for v in found) + " ".join(VIOLATION_LABELS_KO.values())
    for word in BANNED_WORDS:
        assert word not in text
    assert all(v.severity in ("warn", "info") for v in found)
    assert set(VIOLATION_LABELS_KO) >= set(codes(found))


def test_violations_fail_closed_on_bad_total_risk():
    with pytest.raises(ValueError):
        check(total_risk_pct=float("nan"))


# --- required_annual_return_pct -----------------------------------------------------------------


def test_required_return_none_when_not_needed_or_impossible():
    assert required_annual_return_pct(2_000, 0, 1_000, 10) is None  # already there
    assert required_annual_return_pct(1_000, 100, 2_000, 1) is None  # contributions alone do it
    assert required_annual_return_pct(1_000, 0, 2_000, 0) is None  # no time
    assert required_annual_return_pct(1_000, 0, 1e12, 3) is None  # not even at +100%/yr


def test_required_return_solves_the_equation_and_falls_with_contributions():
    r = required_annual_return_pct(1_000, 0, 3_000, 5)
    assert r is not None and 0 < r < 100
    assert 1_000 * (1 + r / 100) ** 5 == pytest.approx(3_000, rel=1e-9)
    with_saving = required_annual_return_pct(1_000, 10, 3_000, 5)
    assert with_saving is not None and with_saving < r
    n, m = 5, 10.0
    growth = (1 + with_saving / 100) ** n
    annuity = 12 * m * (growth - 1) / (with_saving / 100)
    assert 1_000 * growth + annuity == pytest.approx(3_000, rel=1e-9)


def test_required_return_fails_closed():
    for args in [
        (float("nan"), 0, 1, 1),
        (-1, 0, 1, 1),
        (1, -1, 1, 1),
        (1, 0, 0, 1),
        (1, 0, 1, float("nan")),
    ]:
        with pytest.raises(ValueError):
            required_annual_return_pct(*args)


# --- patterns -----------------------------------------------------------------------------------


def test_chasing_buys_flags_run_ups_and_counts_skips():
    start = date(2026, 1, 1)
    rising = closes(np.linspace(100, 125, 30), start)  # +25% over the window
    flat = closes([100.0] * 30, start)
    buy_day = start + timedelta(days=30)
    trades = [
        trade(1, "UP", "buy", buy_day, 125.0),
        trade(2, "FLAT", "buy", buy_day, 100.0),
        trade(3, "NOBARS", "buy", buy_day, 1.0),
        trade(4, "UP", "sell", buy_day, 125.0),
        trade(5, "UP", "buy", start + timedelta(days=5), 100.0),  # too few bars before it
    ]
    flags, skipped = chasing_buys(
        trades, {"UP": rising, "FLAT": flat}, lookback=20, threshold_pct=15
    )
    assert [f.trade_id for f in flags] == [1]
    assert flags[0].code == "chasing_buy" and flags[0].label_ko == PATTERN_LABELS_KO["chasing_buy"]
    assert flags[0].value is not None and flags[0].value > 15
    assert flags[0].detail.startswith("매수 전 20거래일 동안 +") and "봉" not in flags[0].detail
    assert skipped == 2
    assert chasing_buys(trades, {"UP": rising, "FLAT": flat}, threshold_pct=40)[0] == []


def test_coin_sentences_count_calendar_days_and_use_the_short_name():
    assert coach.day_unit_ko("stock") == "거래일" and coach.day_unit_ko("crypto") == "일"
    with pytest.raises(ValueError):
        coach.day_unit_ko("bond")
    assert coach.display_symbol("CCC-USD") == "CCC" and coach.display_symbol("AAA") == "AAA"
    assert coach.display_symbol("KRW-CCC") == "CCC"  # the won quote of the same coin
    # only a leading "KRW-" and a trailing "-USD": a ticker merely containing them stays
    assert coach.display_symbol("AKRW-B") == "AKRW-B" and coach.display_symbol("A-USDX") == "A-USDX"
    # a coin trades every day: its run-up is "20일", never "20거래일"
    start = date(2026, 1, 1)
    rising = closes(np.linspace(100, 125, 30), start)
    buy = trade(1, "CCC-USD", "buy", start + timedelta(days=30), 125.0, asset_class="crypto")
    flags, _ = chasing_buys([buy], {"CCC-USD": rising}, lookback=20, threshold_pct=15)
    assert flags[0].detail.startswith("매수 전 20일 동안 +") and "거래일" not in flags[0].detail
    # the weight-limit line names the coin the way the reader sees it
    book = [holding("AAA", value=900.0), holding("CCC-USD", "crypto", value=100.0)]
    r = pre(book, None, symbol="CCC-USD", asset_class="crypto", cap_pct_of=no_cap)
    cap = item(r, "position_cap")
    assert cap.detail_ko.startswith("CCC 사면 비중") and "CCC-USD" not in cap.detail_ko
    assert cap.subject == "CCC-USD"


def test_chasing_buys_uses_only_bars_before_the_trade_date():
    start = date(2026, 1, 1)
    # Flat until the buy date, then a jump: nothing before the buy says "run-up".
    series = closes([100.0] * 25 + [200.0] * 5, start)
    buy_day = start + timedelta(days=25)
    flags, skipped = chasing_buys([trade(1, "A", "buy", buy_day, 200.0)], {"A": series})
    assert flags == [] and skipped == 0


def test_chasing_buys_fails_closed_on_nan_closes_and_bad_lookback():
    series = closes([100.0, float("nan"), 101.0])
    with pytest.raises(ValueError):
        chasing_buys([trade(1, "A", "buy", TODAY, 1.0)], {"A": series})
    with pytest.raises(ValueError):
        chasing_buys([], {}, lookback=0)


def test_averaging_down_below_cut():
    cut = {"stock": 15.0, "crypto": 25.0}
    trades = [
        trade(1, "A", "buy", TODAY, 80.0, avg_before=100.0, qty_before=10),  # 85 is the line
        trade(2, "A", "buy", TODAY, 90.0, avg_before=100.0, qty_before=10),
        trade(3, "A", "buy", TODAY, 80.0, avg_before=None, qty_before=0),  # first buy
        trade(4, "X", "buy", TODAY, 76.0, avg_before=100.0, qty_before=1, asset_class="crypto"),
        trade(5, "X", "buy", TODAY, 75.0, avg_before=100.0, qty_before=1, asset_class="crypto"),
        trade(6, "A", "sell", TODAY, 50.0, avg_before=100.0, qty_before=10),
    ]
    flags = averaging_down_below_cut(trades, lambda symbol, cls: cut[cls])
    assert [f.trade_id for f in flags] == [1, 5]
    assert flags[0].value == pytest.approx(-20.0) and "−15%" in flags[0].detail
    with pytest.raises(ValueError):
        averaging_down_below_cut(trades, lambda s, c: float("nan"))


def estimated(t: TradeView) -> TradeView:
    """The same trade with a roughly picked date (ISSUE-069)."""
    from dataclasses import replace

    return replace(t, date_estimated=True)


def test_trade_view_date_estimated_defaults_to_false_and_must_be_a_bool():
    assert trade(1, "A", "buy", TODAY, 1.0).date_estimated is False
    assert estimated(trade(1, "A", "buy", TODAY, 1.0)).date_estimated is True
    for bad in (1, "yes", None):
        with pytest.raises(ValueError, match="date_estimated"):
            TradeView(1, "A", "stock", "buy", TODAY, 1.0, 1.0, "USD", None, 0.0, date_estimated=bad)


def test_date_based_habits_leave_guessed_dates_out():
    start = date(2026, 1, 1)
    rising = closes(np.linspace(100, 125, 30), start)
    buy_day = start + timedelta(days=30)
    run_up = [
        trade(1, "UP", "buy", buy_day, 125.0),
        estimated(trade(2, "UP", "buy", buy_day, 125.0)),
    ]
    flags, skipped = chasing_buys(run_up, {"UP": rising})
    # The guessed buy is not judged and is counted among the skipped buys, so the
    # service's "buys − skipped" denominator stays right.
    assert [f.trade_id for f in flags] == [1] and skipped == 1
    assert coach.count_date_estimated(run_up) == 1

    cut = {"stock": 15.0}
    below = trade(1, "A", "buy", TODAY, 80.0, avg_before=100.0, qty_before=10)
    assert [f.trade_id for f in averaging_down_below_cut([below], lambda s, c: cut[c])] == [1]
    assert averaging_down_below_cut([estimated(below)], lambda s, c: cut[c]) == []

    sell = trade(1, "A", "sell", date(2026, 3, 1), 80.0, avg_before=100.0, qty_before=1)
    rebuy = trade(2, "A", "buy", date(2026, 3, 4), 80.0)
    assert [f.trade_id for f in quick_rebuy_after_loss([sell, rebuy])] == [2]
    assert quick_rebuy_after_loss([estimated(sell), rebuy]) == []
    assert quick_rebuy_after_loss([sell, estimated(rebuy)]) == []

    # Ten imported buys on one guessed day would read as a busy month: they are left out.
    batch = [estimated(trade(i, f"S{i}", "buy", date(2026, 5, 1), 1.0)) for i in range(10)]
    dated = [
        trade(100, "A", "buy", date(2026, 2, 1), 1.0),
        trade(101, "A", "buy", date(2026, 4, 1), 1.0),
    ]
    counts = monthly_trade_counts(dated + batch)
    assert [c.month for c in counts] == ["2026-02", "2026-03", "2026-04"]
    assert overtrading(counts) == []
    assert monthly_trade_counts(batch) == []


def imported(t: TradeView) -> TradeView:
    """The same trade brought in by an import (a snapshot of holdings, not a decision)."""
    from dataclasses import replace

    return replace(t, origin="import")


def test_decision_habits_leave_imported_holdings_out():
    start = date(2026, 1, 1)
    rising = closes(np.linspace(100, 125, 30), start)
    buy_day = start + timedelta(days=30)
    run_up = [
        trade(1, "UP", "buy", buy_day, 125.0),
        imported(trade(2, "UP", "buy", buy_day, 125.0)),
    ]
    flags, skipped = chasing_buys(run_up, {"UP": rising})
    assert [f.trade_id for f in flags] == [1] and skipped == 1  # counted among the skipped
    assert coach.count_imported(run_up) == 1 and coach.is_imported(run_up[1])
    assert not coach.is_imported(run_up[0])

    cut = {"stock": 15.0}
    below = trade(1, "A", "buy", TODAY, 80.0, avg_before=100.0, qty_before=10)
    assert averaging_down_below_cut([imported(below)], lambda s, c: cut[c]) == []

    # a loss sell is the user's own; an imported holding after it is not a re-buy
    sell = trade(1, "A", "sell", date(2026, 3, 1), 80.0, avg_before=100.0, qty_before=1)
    rebuy = trade(2, "A", "buy", date(2026, 3, 4), 80.0)
    assert quick_rebuy_after_loss([sell, imported(rebuy)]) == []
    assert [f.trade_id for f in quick_rebuy_after_loss([sell, rebuy])] == [2]

    # ten holdings brought in on one (exact) day would read as a busy month
    batch = [imported(trade(i, f"S{i}", "buy", date(2026, 5, 1), 1.0)) for i in range(10)]
    dated = [
        trade(100, "A", "buy", date(2026, 2, 1), 1.0),
        trade(101, "A", "buy", date(2026, 4, 1), 1.0),
    ]
    counts = monthly_trade_counts(dated + batch)
    assert [c.month for c in counts] == ["2026-02", "2026-03", "2026-04"]
    assert overtrading(counts) == [] and monthly_trade_counts(batch) == []


def test_imported_note_is_plain_and_only_when_needed():
    assert coach.imported_note_ko(0) is None
    assert coach.imported_note_ko(2) == (
        "가져오기로 넣은 보유 2건은 그날 가진 것을 옮겨 적은 기록이라 "
        "거래 습관을 따질 때 쓰지 않아요"
    )
    for bad in (-1, True, 1.5):
        with pytest.raises(ValueError):
            coach.imported_note_ko(bad)


def test_date_estimated_note_is_plain_and_only_when_needed():
    assert coach.date_estimated_note_ko(0) is None
    assert coach.date_estimated_note_ko(3) == (
        "언제 샀는지 대략 고른 거래 3건은 날짜를 따지는 점검에서 뺐어요"
    )
    for bad in (-1, True, 1.5):
        with pytest.raises(ValueError):
            coach.date_estimated_note_ko(bad)


def test_rule_lag_counts_consecutive_closes_at_or_below_the_stop():
    start = date(2026, 1, 1)
    below = closes([100.0] * 10 + [84.0] * 6, start)  # stop at 85 with cut 15
    brief = closes([100.0] * 13 + [84.0] * 3, start)
    flags = rule_lag(
        [("A", 100.0, 15.0), ("B", 100.0, 15.0), ("Z", 100.0, 15.0)], {"A": below, "B": brief}
    )
    assert len(flags) == 1
    f = flags[0]
    assert f.symbol == "A" and f.days == 6 and f.cut_price == pytest.approx(85.0)
    assert f.since == start + timedelta(days=10) and f.last_close == 84.0
    assert f.since_window_start is False  # the run started inside the bars passed in
    assert rule_lag([("B", 100.0, 15.0)], {"B": brief}, min_days=3)[0].days == 3
    with pytest.raises(ValueError):
        rule_lag([("A", float("nan"), 15.0)], {"A": below})


def test_rule_lag_marks_a_run_that_was_already_under_way_at_the_first_bar():
    # N-COACH-6: when every bar is at or below the stop, `since`/`days` are only the start
    # and length of the range looked at, and the flag says so (the UI shows "N일 이상").
    start = date(2026, 1, 1)
    all_below = closes([84.0] * 6, start)
    from_middle = closes([100.0] * 3 + [84.0] * 6, start)
    flags = rule_lag([("A", 100.0, 15.0), ("B", 100.0, 15.0)], {"A": all_below, "B": from_middle})
    by = {f.symbol: f for f in flags}
    assert by["A"].since_window_start is True
    assert by["A"].since == start and by["A"].days == 6
    assert by["B"].since_window_start is False
    assert by["B"].since == start + timedelta(days=3) and by["B"].days == 6
    # The field is last and defaults to False, so existing field order and callers hold.
    assert list(asdict(by["A"])) == [
        "symbol",
        "cut_price",
        "days",
        "since",
        "last_close",
        "since_window_start",
    ]
    assert coach.LagFlag("A", 85.0, 5, start, 80.0).since_window_start is False


def test_monthly_trade_counts_fill_gaps():
    trades = [
        trade(1, "A", "buy", date(2026, 1, 5), 1.0),
        trade(2, "A", "sell", date(2026, 1, 20), 1.0),
        trade(3, "A", "buy", date(2026, 3, 2), 1.0),
    ]
    counts = monthly_trade_counts(trades)
    assert [asdict(c) for c in counts] == [
        {"month": "2026-01", "buys": 1, "sells": 1, "total": 2},
        {"month": "2026-02", "buys": 0, "sells": 0, "total": 0},
        {"month": "2026-03", "buys": 1, "sells": 0, "total": 1},
    ]
    assert monthly_trade_counts([]) == []


def test_overtrading_compares_a_month_with_its_trailing_average():
    quiet = [MonthCount(f"2025-{m:02d}", 1, 1, 2) for m in range(1, 13)]
    burst = quiet + [MonthCount("2026-01", 6, 2, 8)]
    assert [m.month for m in overtrading(burst)] == ["2026-01"]
    small = quiet + [MonthCount("2026-01", 3, 2, 5)]  # above 2x but under min_trades
    assert overtrading(small) == []
    assert overtrading(quiet) == []
    assert overtrading([MonthCount("2026-01", 10, 10, 20)]) == []  # nothing to compare with
    assert [m.month for m in overtrading(burst, factor=3.0)] == ["2026-01"]
    assert overtrading(burst, factor=4.0) == []


def test_quick_rebuy_after_loss():
    d = date(2026, 3, 1)
    trades = [
        trade(1, "A", "sell", d, 90.0, avg_before=100.0, qty_before=5),
        trade(2, "A", "buy", d + timedelta(days=4), 92.0),
        trade(3, "A", "buy", d + timedelta(days=6), 93.0),  # only the first rebuy is flagged
        trade(4, "B", "sell", d, 110.0, avg_before=100.0, qty_before=5),  # sold at a gain
        trade(5, "B", "buy", d + timedelta(days=1), 111.0),
        trade(6, "C", "sell", d, 90.0, avg_before=100.0, qty_before=5),
        trade(7, "C", "buy", d + timedelta(days=15), 80.0),  # too late
    ]
    flags = quick_rebuy_after_loss(trades, days=10)
    assert [f.trade_id for f in flags] == [2]
    assert flags[0].value == 4.0 and flags[0].code == "quick_rebuy_after_loss"
    assert quick_rebuy_after_loss(trades, days=20)[0].trade_id == 2
    assert [f.trade_id for f in quick_rebuy_after_loss(trades, days=20)] == [2, 7]
    with pytest.raises(ValueError):
        quick_rebuy_after_loss(trades, days=-1)


def test_pattern_labels_cover_every_code_and_avoid_advice_words():
    assert set(PATTERN_LABELS_KO) == {
        "chasing_buy",
        "averaging_down_below_cut",
        "rule_lag",
        "overtrading",
        "quick_rebuy_after_loss",
    }
    text = " ".join(PATTERN_LABELS_KO.values()) + " ".join(
        getattr(coach, name)
        for name in dir(coach)
        if name.endswith("_KO") and isinstance(getattr(coach, name), str)
    )
    for word in BANNED_WORDS:
        assert word not in text


def test_module_imports_no_database_or_http():
    import inspect

    source = inspect.getsource(coach)
    for forbidden in (
        "sqlalchemy",
        "httpx",
        "requests",
        "fastapi",
        "app.db.session",
        "app.services",
    ):
        assert forbidden not in source
    for forbidden in ("execute(", "Broker", "KillSwitch.trip", "AM_LIVE_TRADING"):
        assert forbidden not in source
    assert math.isfinite(coach.PROJECT_MAX_DRAWDOWN_PCT)


# --- risk_contributions ---------------------------------------------------------------------------

SQRT_252 = math.sqrt(252)


def uncorrelated_pair(scale_b: float = 1.0) -> pd.DataFrame:
    """Two columns with a sample correlation of exactly 0 and (at scale 1) equal volatility."""
    a = np.array([1, -1, 1, -1, 1, -1, 1, -1]) * 0.01
    b = np.array([1, 1, -1, -1, 1, 1, -1, -1]) * 0.01 * scale_b
    index = pd.bdate_range(date(2026, 3, 2), periods=8)
    return pd.DataFrame({"AAA": a, "BBB": b}, index=index)


def shares(result) -> dict[str, float]:
    return {i.symbol: i.contribution_pct for i in result.items}


def test_risk_contributions_fail_closed_like_risk_window():
    frame = returns_frame(21, 300, ("AAA", "BBB"))
    with pytest.raises(ValueError, match="empty"):
        risk_contributions(pd.DataFrame(), {"AAA": 50}, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="infinite"):
        bad = frame.copy()
        bad.iloc[3, 0] = np.inf
        risk_contributions(bad, {"AAA": 50, "BBB": 50}, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="weights_pct"):
        risk_contributions(frame, {"AAA": float("nan")}, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="weights_pct"):
        risk_contributions(frame, {"AAA": -1}, name="1y", periods_per_year=252)
    with pytest.raises(ValueError, match="periods_per_year"):
        risk_contributions(frame, {"AAA": 50}, name="1y", periods_per_year=0)


def test_risk_contributions_two_uncorrelated_equal_assets_split_evenly():
    frame = uncorrelated_pair()
    c = risk_contributions(
        frame, {"AAA": 50, "BBB": 50}, name="t", periods_per_year=252, min_rows=4
    )
    assert c.usable and c.method == "ledoit_wolf" and c.rows == 8
    assert shares(c) == pytest.approx({"AAA": 50.0, "BBB": 50.0})
    own = 0.01 * math.sqrt(8 / 7) * SQRT_252 * 100  # sample sd of ±1%, annualised
    assert [i.standalone_vol_pct for i in c.items] == pytest.approx([own, own])
    # Uncorrelated halves: portfolio vol = own / √2, split evenly between the two.
    assert c.annual_vol_pct == pytest.approx(own / math.sqrt(2))
    assert [i.vol_contribution_pct for i in c.items] == pytest.approx([c.annual_vol_pct / 2] * 2)
    assert [i.weight_pct for i in c.items] == pytest.approx([50.0, 50.0])


def test_risk_contributions_follow_weight_squared_times_variance_when_uncorrelated():
    # 60/40 at equal vol: 0.36 : 0.16 = 9/13 : 4/13.
    c = risk_contributions(
        uncorrelated_pair(), {"AAA": 60, "BBB": 40}, name="t", periods_per_year=252, min_rows=4
    )
    assert shares(c) == pytest.approx({"AAA": 900 / 13, "BBB": 400 / 13})
    # 50/50 with BBB twice as volatile: 1 : 4.
    d = risk_contributions(
        uncorrelated_pair(2.0), {"AAA": 50, "BBB": 50}, name="t", periods_per_year=252, min_rows=4
    )
    assert shares(d) == pytest.approx({"AAA": 20.0, "BBB": 80.0})
    assert d.items[1].standalone_vol_pct == pytest.approx(2 * d.items[0].standalone_vol_pct)


def test_risk_contributions_single_asset_is_everything():
    frame = returns_frame(22, 300, ("AAA",))
    full = risk_contributions(frame, {"AAA": 100}, name="1y", periods_per_year=252)
    assert shares(full) == pytest.approx({"AAA": 100.0}) and full.method == "single"
    assert full.items[0].standalone_vol_pct == pytest.approx(full.annual_vol_pct)
    assert full.items[0].vol_contribution_pct == pytest.approx(full.annual_vol_pct)
    # Half in cash: half the swing, still all of it from the one holding.
    half = risk_contributions(frame, {"AAA": 50}, name="1y", periods_per_year=252)
    assert shares(half) == pytest.approx({"AAA": 100.0})
    assert half.annual_vol_pct == pytest.approx(full.annual_vol_pct / 2)
    assert half.items[0].standalone_vol_pct == pytest.approx(full.items[0].standalone_vol_pct)
    assert half.items[0].weight_pct == pytest.approx(50.0)


@pytest.mark.parametrize("seed", [31, 32, 33])
def test_risk_contributions_agree_with_risk_window(seed):
    frame = returns_frame(seed, 300, ("AAA", "BBB", "CCC"))
    frame["BBB"] = frame["BBB"] * 3 + frame["AAA"]  # correlated and more volatile
    held = {"AAA": 50, "BBB": 30, "CCC": 10}  # 10% cash
    window = risk_window(frame, held, 1_000_000, name="1y", periods_per_year=252)
    c = risk_contributions(frame, held, name="1y", periods_per_year=252)
    assert c.annual_vol_pct == pytest.approx(window.annual_vol_pct, rel=1e-12)
    assert sum(shares(c).values()) == pytest.approx(100.0)
    assert sum(i.vol_contribution_pct for i in c.items) == pytest.approx(window.annual_vol_pct)
    assert [i.symbol for i in c.items] == list(c.included) == list(window.included)
    for field in ("name", "grid", "periods_per_year", "rows", "start", "end", "coverage_pct"):
        assert getattr(c, field) == getattr(window, field)
    assert (c.excluded, c.method, c.usable, c.reason) == (
        window.excluded,
        window.method,
        window.usable,
        window.reason,
    )
    assert [i.weight_pct for i in c.items] == pytest.approx([50.0, 30.0, 10.0])


def test_risk_contributions_do_not_depend_on_the_cash_share():
    frame = returns_frame(34, 300, ("AAA", "BBB"))
    full = risk_contributions(frame, {"AAA": 60, "BBB": 40}, name="1y", periods_per_year=252)
    half = risk_contributions(frame, {"AAA": 30, "BBB": 20}, name="1y", periods_per_year=252)
    assert shares(half) == pytest.approx(shares(full))
    assert half.annual_vol_pct == pytest.approx(full.annual_vol_pct / 2)


def test_risk_contributions_of_a_hedge_are_negative_and_still_sum_to_100():
    frame = returns_frame(35, 300, ("AAA",))
    frame["BBB"] = -frame["AAA"]
    c = risk_contributions(frame, {"AAA": 80, "BBB": 20}, name="1y", periods_per_year=252)
    by = shares(c)
    assert by["BBB"] < 0 < by["AAA"] and by["AAA"] > 100
    assert sum(by.values()) == pytest.approx(100.0)
    assert c.annual_vol_pct < c.items[0].standalone_vol_pct * 0.8  # less than AAA alone


def test_risk_contributions_exclusion_and_coverage_match_the_window():
    frame = returns_frame(36, 300, ("AAA", "BBB", "CCC"))
    frame.iloc[:250, 2] = np.nan  # CCC has 50 finite rows
    c = risk_contributions(
        frame, {"AAA": 50, "BBB": 30, "CCC": 20}, name="3y", periods_per_year=252
    )
    assert c.included == ("AAA", "BBB") and [i.symbol for i in c.items] == ["AAA", "BBB"]
    assert [asdict(e) for e in c.excluded] == [{"symbol": "CCC", "bars": 50}]
    assert c.coverage_pct == pytest.approx(80.0) and c.usable
    # The two included symbols stand in for the whole invested part: 50:30 of 100.
    assert [i.weight_pct for i in c.items] == pytest.approx([62.5, 37.5])
    assert sum(shares(c).values()) == pytest.approx(100.0)

    low = risk_contributions(
        frame, {"AAA": 30, "BBB": 30, "CCC": 40}, name="3y", periods_per_year=252
    )
    window = risk_window(
        frame, {"AAA": 30, "BBB": 30, "CCC": 40}, 1000, name="3y", periods_per_year=252
    )
    assert low.usable is False and low.reason == window.reason and "CCC" in low.reason
    assert sum(shares(low).values()) == pytest.approx(100.0)  # still reported, just flagged


# Two constant columns make `aggregate.correlation` divide 0 by 0 (a NaN correlation); the
# function under test must still answer "flat" with finite numbers.
@pytest.mark.filterwarnings("ignore:invalid value encountered in divide:RuntimeWarning")
def test_risk_contributions_without_weights_history_or_variance():
    frame = returns_frame(37, 300, ("AAA", "BBB"))
    none = risk_contributions(frame, {"AAA": 0}, name="1y", periods_per_year=252)
    assert (none.usable, none.items, none.rows, none.method) == (False, (), 0, "none")
    assert none.reason == "보유 종목이 없습니다"
    unknown = risk_contributions(frame, {"ZZZ": 100}, name="1y", periods_per_year=365)
    assert unknown.usable is False and unknown.items == () and unknown.grid == "all"
    assert unknown.excluded[0].bars == 0

    for columns in (("AAA",), ("AAA", "BBB")):
        flat = pd.DataFrame(0.0, index=frame.index, columns=list(columns))
        c = risk_contributions(
            flat, dict.fromkeys(columns, 100 / len(columns)), name="1y", periods_per_year=252
        )
        assert c.usable is False and coach.FLAT_WINDOW_KO in c.reason
        assert c.annual_vol_pct == 0.0
        assert all(i.contribution_pct == 0.0 and i.vol_contribution_pct == 0.0 for i in c.items)
        assert all(math.isfinite(i.standalone_vol_pct) for i in c.items)


# --- flat windows: risk_window and risk_contributions fail closed together ------------------------

FLAT_DIVIDE = "ignore:invalid value encountered in divide:RuntimeWarning"


def assert_no_nan(result) -> None:
    """Every number in the result is finite: strict JSON refuses NaN and Infinity."""
    json.dumps(asdict(result), default=str, allow_nan=False)


def constant_frame(columns: dict[str, float], rows: int = 200) -> pd.DataFrame:
    index = pd.bdate_range(date(2023, 1, 2), periods=rows)
    return pd.DataFrame({s: np.full(rows, r) for s, r in columns.items()}, index=index)


@pytest.mark.filterwarnings(FLAT_DIVIDE)
@pytest.mark.parametrize(
    "columns",
    [
        {"AAA": 0.0},
        {"AAA": 0.0, "BBB": 0.0},
        {"AAA": 0.001, "BBB": 0.001},
        {"AAA": -0.001, "BBB": 0.0, "CCC": 0.002},
    ],
)
def test_risk_window_all_columns_constant_is_flat_and_not_usable(columns):
    frame = constant_frame(columns)
    held = dict.fromkeys(columns, 100 / len(columns))
    w = risk_window(frame, held, 1_000_000, name="1y", periods_per_year=252)
    assert w.usable is False and w.reason == coach.FLAT_WINDOW_KO
    assert w.annual_vol_pct == 0.0 and w.swing_1sigma_krw == 0.0
    assert math.isfinite(w.max_drawdown_pct) and 0.0 <= w.max_drawdown_pct < 100.0
    assert w.included == tuple(columns) and w.rows == 200 and w.coverage_pct == 100.0
    assert_no_nan(w)
    c = risk_contributions(frame, held, name="1y", periods_per_year=252)
    assert (c.usable, c.reason, c.annual_vol_pct) == (w.usable, w.reason, 0.0)
    assert_no_nan(c)


def test_risk_window_flat_window_keeps_a_real_fall_in_the_drawdown():
    # A steady −0.1% a day has no variance but the index does fall: the drawdown is a fact
    # of the window and stays; only the volatility and the swing are 0.
    falling = risk_window(
        constant_frame({"AAA": -0.001}), {"AAA": 100}, 1000, name="1y", periods_per_year=252
    )
    assert falling.usable is False and falling.annual_vol_pct == 0.0
    assert falling.max_drawdown_pct == pytest.approx((1 - 0.999**200) * 100)
    assert falling.peak_at_window_start is True and falling.drawdown_trough == falling.end


def test_risk_window_one_constant_column_among_moving_ones_stays_usable():
    frame = returns_frame(51, 300, ("AAA", "BBB"))
    frame["CCC"] = 0.0
    held = {"AAA": 40, "BBB": 30, "CCC": 30}
    w = risk_window(frame, held, 1_000_000, name="1y", periods_per_year=252)
    assert w.usable is True and w.reason is None and w.method == "ledoit_wolf"
    assert w.included == ("AAA", "BBB", "CCC") and w.annual_vol_pct > 0
    assert_no_nan(w)
    c = risk_contributions(frame, held, name="1y", periods_per_year=252)
    assert (c.usable, c.reason) == (True, None)
    assert c.annual_vol_pct == pytest.approx(w.annual_vol_pct, rel=1e-12)
    by = shares(c)
    assert by["CCC"] == pytest.approx(0.0, abs=1e-9)  # it does not move, so it adds nothing
    assert sum(by.values()) == pytest.approx(100.0)
    assert c.items[2].standalone_vol_pct == 0.0
    assert_no_nan(c)

    # With a single mover the constant half is the same as cash: half the swing of AAA alone.
    pair = returns_frame(52, 300, ("AAA",))
    pair["BBB"] = 0.0
    mixed = risk_window(pair, {"AAA": 50, "BBB": 50}, 1000, name="1y", periods_per_year=252)
    alone = risk_window(pair[["AAA"]], {"AAA": 100}, 1000, name="1y", periods_per_year=252)
    assert mixed.usable is True
    assert mixed.annual_vol_pct == pytest.approx(alone.annual_vol_pct / 2)


def test_risk_window_non_finite_covariance_fails_closed(monkeypatch):
    # Whatever makes the correlation unusable, no NaN leaves either function.
    monkeypatch.setattr(coach, "correlation", lambda data, min_rows: np.full((2, 2), np.nan))
    frame = returns_frame(53, 300, ("AAA", "BBB"))
    held = {"AAA": 60, "BBB": 40}
    w = risk_window(frame, held, 1_000_000, name="1y", periods_per_year=252)
    c = risk_contributions(frame, held, name="1y", periods_per_year=252)
    assert w.usable is False and w.reason == coach.FLAT_WINDOW_KO
    assert (c.usable, c.reason) == (w.usable, w.reason)
    assert w.annual_vol_pct == 0.0 and w.swing_1sigma_krw == 0.0 and c.annual_vol_pct == 0.0
    assert_no_nan(w)
    assert_no_nan(c)


@pytest.mark.filterwarnings(FLAT_DIVIDE)
def test_risk_window_and_contributions_agree_on_usable_and_reason():
    moving = returns_frame(54, 300, ("AAA", "BBB", "CCC"))
    one_flat = moving.copy()
    one_flat["CCC"] = 0.0
    short = moving.copy()
    short.iloc[:250, 2] = np.nan  # CCC: 50 rows, 40% of the weight → below coverage
    flat = constant_frame({"AAA": 0.0, "BBB": 0.0, "CCC": 0.0}, rows=300)
    flat_and_short = flat.copy()
    flat_and_short.iloc[:250, 2] = np.nan
    few = constant_frame({"AAA": 0.0, "BBB": 0.0, "CCC": 0.0}, rows=30)
    held = {"AAA": 30, "BBB": 30, "CCC": 40}
    expected_usable = {
        "moving": True,
        "one_flat": True,
        "short": False,
        "flat": False,
        "flat_and_short": False,
        "few": False,
    }
    frames = {
        "moving": moving,
        "one_flat": one_flat,
        "short": short,
        "flat": flat,
        "flat_and_short": flat_and_short,
        "few": few,
    }
    for label, frame in frames.items():
        w = risk_window(frame, held, 1000, name="3y", periods_per_year=252)
        c = risk_contributions(frame, held, name="3y", periods_per_year=252)
        assert (c.usable, c.reason) == (w.usable, w.reason), label
        assert w.usable is expected_usable[label], label
        assert_no_nan(w)
        assert_no_nan(c)
    both = risk_window(flat_and_short, held, 1000, name="3y", periods_per_year=252)
    # Every reason is kept, the flat one last.
    assert "CCC" in both.reason and both.reason.endswith(coach.FLAT_WINDOW_KO)


def test_risk_contributions_serialise_with_asdict():
    frame = returns_frame(38, 200, ("AAA", "BBB"))
    d = asdict(risk_contributions(frame, {"AAA": 50, "BBB": 50}, name="1y", periods_per_year=252))
    assert set(d["items"][0]) == {
        "symbol",
        "weight_pct",
        "standalone_vol_pct",
        "contribution_pct",
        "vol_contribution_pct",
    }
    assert d["included"] == ("AAA", "BBB") and d["excluded"] == ()


# --- what_if_weights ------------------------------------------------------------------------------


def test_what_if_weights_fill_missing_symbols_with_zero_and_report_cash():
    w = what_if_weights({"BBB": 20, "AAA": Decimal("30")}, ["AAA", "BBB", "CCC"])
    assert w.weights_pct == {"AAA": 30.0, "BBB": 20.0, "CCC": 0.0}
    assert list(w.weights_pct) == ["AAA", "BBB", "CCC"]  # the holdings' order
    assert w.invested_pct == pytest.approx(50.0) and w.cash_pct == pytest.approx(50.0)
    full = what_if_weights({"AAA": 100}, ["AAA", "BBB"])
    assert full.cash_pct == 0.0 and full.weights_pct == {"AAA": 100.0, "BBB": 0.0}


def test_what_if_weights_fail_closed():
    held = ["AAA", "BBB"]
    with refused_input("weights_pct") as info:
        what_if_weights({"AAA": 50, "ZZZ": 10}, held)
    assert "ZZZ" in str(info.value)
    for bad in (-1, float("nan"), float("inf"), "x", None, True):
        with refused_input("weights_pct") as info:
            what_if_weights({"AAA": bad}, held)
        assert str(info.value).startswith("AAA 비중")
    with refused_input("weights_pct", match="100%"):
        what_if_weights({"AAA": 60, "BBB": 40.01}, held)
    with refused_input("weights_pct", match="0보다 큰"):
        what_if_weights({"AAA": 0, "BBB": 0}, held)
    with refused_input("weights_pct", match="0보다 큰"):
        what_if_weights({}, held)
    with pytest.raises(ValueError, match="empty"):
        what_if_weights({"AAA": 50}, [])
    with pytest.raises(ValueError, match="duplicate"):
        what_if_weights({"AAA": 50}, ["AAA", "AAA"])


def test_what_if_weights_scale_float_noise_back_to_100():
    w = what_if_weights({"AAA": 60.0000004, "BBB": 40.0000004}, ["AAA", "BBB"])
    assert sum(w.weights_pct.values()) == pytest.approx(100.0, abs=1e-12)
    assert w.invested_pct == 100.0 and w.cash_pct == 0.0
    exact = what_if_weights({"AAA": 0.1, "BBB": 0.2}, ["AAA", "BBB"])
    assert exact.weights_pct == {"AAA": 0.1, "BBB": 0.2}  # below 100: taken as written


def test_what_if_weights_feed_risk_window_with_the_rest_as_cash():
    frame = returns_frame(41, 300, ("AAA", "BBB"))
    now = risk_window(frame, {"AAA": 60, "BBB": 40}, 1_000_000, name="1y", periods_per_year=252)
    halved = what_if_weights({"AAA": 30, "BBB": 20}, ["AAA", "BBB"])
    w = risk_window(frame, halved.weights_pct, 1_000_000, name="1y", periods_per_year=252)
    assert halved.cash_pct == pytest.approx(50.0)
    assert w.annual_vol_pct == pytest.approx(now.annual_vol_pct / 2)
    assert w.swing_1sigma_krw == pytest.approx(now.swing_1sigma_krw / 2)
    assert 0 < w.max_drawdown_pct < now.max_drawdown_pct
    assert w.usable and w.coverage_pct == pytest.approx(100.0)

    # A symbol set to 0 is out of the mix: neither included nor reported as short history.
    only_a = what_if_weights({"AAA": 40}, ["AAA", "BBB"])
    alone = risk_window(frame, only_a.weights_pct, 1_000_000, name="1y", periods_per_year=252)
    assert alone.included == ("AAA",) and alone.excluded == () and alone.usable
    same = risk_window(frame[["AAA"]], {"AAA": 40}, 1_000_000, name="1y", periods_per_year=252)
    assert alone.annual_vol_pct == pytest.approx(same.annual_vol_pct)
    c = risk_contributions(frame, only_a.weights_pct, name="1y", periods_per_year=252)
    assert shares(c) == pytest.approx({"AAA": 100.0})


# --- pretrade_check -------------------------------------------------------------------------------

POLICY_70_20_10 = {"target_stock_pct": 70, "target_crypto_pct": 20, "target_cash_pct": 10}
# A stock-only book against this is never above its class target, so the room is given
# (ISSUE-097 withholds it for a class above its target).
STOCKS_ONLY = {"target_stock_pct": 100, "target_crypto_pct": 0, "target_cash_pct": 0}


def cap_20(symbol: str) -> float:
    return 20.0


def no_cap(symbol: str) -> float:
    return 100.0


def pre(holdings, cash, **overrides):
    args = {
        "symbol": "AAA",
        "asset_class": "stock",
        "currency": "USD",
        "buy_krw": 100.0,
        "cut_loss_pct": 15.0,
        "total_risk_pct_equity": 0.0,
    }
    args.update(overrides)
    pol = args.pop("policy", policy(**POLICY_70_20_10))
    cap = args.pop("cap_pct_of", cap_20)
    return pretrade_check(holdings, cash, pol, cap, **args)


def avg_basis(h: HoldingView) -> coach.StopBasis:
    """A stop basis for `h` where the average-cost stop binds before and after any buy at
    today's price (average = price = high, trailing drop 90%): the rule check's added loss
    is then exactly buy × cut%, the arithmetic these tests check."""
    return coach.StopBasis(
        quantity=h.quantity,
        avg_cost=h.price,
        price=h.price,
        trailing_high=h.price,
        trailing_drop_pct=90.0,
        fx_krw=h.price_krw / h.price,
    )


def item(result, code: str, subject: str | None = None):
    found = [c for c in result.checks if c.code == code and subject in (None, c.subject)]
    assert len(found) == 1, (code, subject, [c.code for c in result.checks])
    return found[0]


def two_stocks() -> list[HoldingView]:
    return [holding("AAA", value=100.0), holding("BBB", value=300.0)]


def mixed_book() -> list[HoldingView]:
    """Stock 600, coin 200; with cash 200 the base is 1,000 (60 / 20 / 20)."""
    return [holding("AAA", value=600.0), holding("XXX", "crypto", value=200.0, currency="KRW")]


@pytest.mark.parametrize("bad", [0, -1, 0.5, 0.999, float("nan"), float("inf"), True, "x", None])
def test_pretrade_rejects_a_buy_that_is_not_a_positive_number(bad):
    with refused_input("buy_krw", match="넣을 금액"):
        pre(two_stocks(), 1000.0, buy_krw=bad)


def test_pretrade_fails_closed_on_bad_inputs():
    with refused_input("cash_krw"):
        pre(two_stocks(), -1.0)
    with refused_input("cash_krw"):
        pre(two_stocks(), float("nan"))
    for bad in (0, 100, -5, float("nan")):
        with refused_input("cut_loss_pct"):
            pre(two_stocks(), 1000.0, cut_loss_pct=bad)
    for bad in (-0.1, float("nan"), float("inf")):
        with refused_input("total_risk_pct_equity"):
            pre(two_stocks(), 1000.0, total_risk_pct_equity=bad)
    for bad in (float("nan"), -1.0, 150.0):
        with pytest.raises(ValueError, match="cap_pct_of"):
            pre(two_stocks(), 1000.0, cap_pct_of=lambda s, bad=bad: bad)
    for bad in (0, 1.5, float("nan")):
        with pytest.raises(ValueError, match="near"):
            pre(two_stocks(), 1000.0, near=bad)
    with refused_input("symbol"):
        pre(two_stocks(), 1000.0, symbol=" ")
    with pytest.raises(ValueError, match="asset_class"):
        pre(two_stocks(), 1000.0, symbol="CCC", asset_class="bond")
    with pytest.raises(ValueError, match="currency"):
        pre(two_stocks(), 1000.0, symbol="CCC", currency="EUR")
    with pytest.raises(ValueError, match="USD only"):
        pre(two_stocks(), 1000.0, symbol="CCC", asset_class="stock", currency="KRW")
    with pytest.raises(ValueError, match="held as stock"):
        pre(two_stocks(), 1000.0, symbol="AAA", asset_class="crypto", currency="USD")
    with pytest.raises(ValueError, match="held in KRW"):
        pre(mixed_book(), 1000.0, symbol="XXX", asset_class="crypto", currency="USD")
    with pytest.raises(ValueError, match="twice"):
        pre([holding("AAA"), holding("AAA")], 1000.0)


def test_pretrade_with_cash_keeps_equity_and_moves_cash_into_the_position():
    r = pre(two_stocks(), 600.0, buy_krw=50.0)
    assert r.cash_known and not r.is_new_symbol and r.holdings_after == 2
    assert (r.equity_before_krw, r.equity_after_krw) == (1000.0, 1000.0)
    assert (r.invested_before_krw, r.invested_after_krw) == (400.0, 450.0)
    assert r.new_money_krw == 0.0 and r.buy_pct_equity == pytest.approx(5.0)
    assert r.weight_before_pct == pytest.approx(10.0)
    assert r.weight_after_pct == pytest.approx(15.0) and r.cap_pct == 20.0
    # 20% of 1,000 is 200; 100 is held, so 100 more fits and 50 is left after this buy.
    assert r.room_krw == pytest.approx(100.0) and r.room_after_krw == pytest.approx(50.0)
    assert (r.cash_before_krw, r.cash_after_krw, r.cash_shortfall_krw) == (600.0, 550.0, 0.0)
    cap = item(r, "position_cap")
    assert (cap.status, cap.subject, cap.limit) == ("ok", "AAA", 20.0)
    assert cap.value == pytest.approx(15.0)
    assert "사면 비중 15.0%" in cap.detail_ko and "최대 20%" in cap.detail_ko
    assert "산 뒤 최대까지 50원 남음" in cap.detail_ko and "상한" not in cap.detail_ko
    cash = item(r, "cash")
    assert (cash.status, cash.value, cash.limit) == ("ok", 50.0, 600.0)
    assert sum(c.after_pct for c in r.classes) == pytest.approx(100.0)


def test_pretrade_cap_edge_exactly_on_the_cap_is_not_over():
    on = pre(two_stocks(), 600.0, buy_krw=100.0)
    assert on.weight_after_pct == pytest.approx(20.0) and on.room_after_krw == pytest.approx(0.0)
    assert item(on, "position_cap").status == "warn"  # inside, in the last tenth
    over = pre(two_stocks(), 600.0, buy_krw=101.0)
    assert item(over, "position_cap").status == "over" and over.status == "over"
    assert over.room_after_krw == pytest.approx(-1.0)
    # 100 is the largest buy that fits; the text names it and how far this buy is past it.
    over_cap = item(over, "position_cap").detail_ko
    assert "최대 비중 안에서 살 수 있는 금액 100원보다 1원 많음" in over_cap
    # The "warn" zone starts above 90% of the cap: 18% of 1,000 is 180 held.
    assert item(pre(two_stocks(), 600.0, buy_krw=80.0), "position_cap").status == "ok"
    assert item(pre(two_stocks(), 600.0, buy_krw=81.0), "position_cap").status == "warn"
    assert item(pre(two_stocks(), 600.0, buy_krw=81.0, near=1.0), "position_cap").status == "ok"


def test_pretrade_without_cash_counts_the_buy_as_new_money():
    book = [holding("AAA", value=50.0), holding("BBB", value=450.0)]
    r = pre(book, None, buy_krw=62.5)
    # No coin held: the coin target is left out and stocks are judged against 100%, so the
    # room is given under 70/20/10 too (lead decision 2026-12-04), as under a stock-only one.
    given = pre(book, None, buy_krw=62.5, policy=policy(**STOCKS_ONLY))
    assert r.room_withheld is None and r.room_krw == pytest.approx(given.room_krw)
    assert r.cash_known is False
    assert (r.equity_before_krw, r.equity_after_krw) == (500.0, 562.5)
    assert r.new_money_krw == 62.5
    assert r.weight_before_pct == pytest.approx(10.0)
    # (50 + x) / (500 + x) = 20%  →  x = (100 − 50) / 0.8 = 62.5
    assert given.room_krw == pytest.approx(62.5) and given.room_after_krw == pytest.approx(0.0)
    assert given.room_withheld is None
    assert r.weight_after_pct == pytest.approx(20.0)
    assert (r.cash_before_krw, r.cash_after_krw, r.cash_shortfall_krw) == (None, None, None)
    cash = item(r, "cash")
    assert (cash.status, cash.value, cash.limit) == ("unknown", 62.5, None)
    assert coach.PRETRADE_CASH_UNKNOWN_KO in r.caveats
    assert coach.CASH_UNKNOWN_TARGET_NOTE_KO in r.caveats
    cash_row = next(c for c in r.classes if c.asset_class == "cash")
    assert (cash_row.before_pct, cash_row.after_pct, cash_row.target_pct) == (None, None, None)
    assert cash_row.within_band is None
    # No coin held: only the stock line, against the targets scaled back without coins.
    assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
    assert item(r, "class_drift", "stock").limit == pytest.approx(100.0)
    assert next(c for c in r.classes if c.asset_class == "crypto").target_pct is None
    # With a coin held, targets 70/20/10 renormalised to the invested amount: 77.8 / 22.2.
    coin = pre([*book, holding("XXX", "crypto", value=100.0, currency="KRW")], None, buy_krw=1.0)
    assert [c.subject for c in coin.checks if c.code == "class_drift"] == ["stock", "crypto"]
    assert item(coin, "class_drift", "stock").limit == pytest.approx(70 / 90 * 100)


def test_pretrade_already_over_the_cap_has_negative_room():
    book = [holding("AAA", value=300.0), holding("BBB", value=700.0)]
    r = pre(book, None, buy_krw=10.0, policy=policy(**STOCKS_ONLY))
    assert r.room_krw == pytest.approx(-100.0)  # 300 held against 20% of 1,000
    assert r.room_after_krw == pytest.approx(-110.0)
    assert item(r, "position_cap").status == "over"


def test_pretrade_buy_larger_than_cash_treats_the_shortfall_as_new_money():
    r = pre(two_stocks(), 100.0, buy_krw=150.0)
    assert (r.equity_before_krw, r.equity_after_krw) == (500.0, 550.0)
    assert r.new_money_krw == 50.0 and r.cash_shortfall_krw == 50.0 and r.cash_after_krw == 0.0
    assert r.weight_after_pct == pytest.approx(250 / 550 * 100)
    cash = item(r, "cash")
    assert (cash.status, cash.value, cash.limit) == ("over", 150.0, 100.0)
    assert "50원 적습니다" in cash.detail_ko
    assert any("50원" in c and "새로 넣는 돈" in c for c in r.caveats)
    assert sum(c.after_pct for c in r.classes) == pytest.approx(100.0)
    exact = pre(two_stocks(), 100.0, buy_krw=100.0)
    assert item(exact, "cash").status == "ok" and exact.cash_after_krw == 0.0


@pytest.mark.parametrize("seed", range(12))
def test_pretrade_room_is_the_largest_buy_that_stays_within_the_cap(seed):
    rng = np.random.default_rng(seed)
    value, other = float(rng.uniform(0, 300)), float(rng.uniform(200, 2000))
    cash = None if seed % 3 == 0 else float(rng.uniform(0, 800))
    cap = float(rng.uniform(5, 60))
    book = [holding("AAA", value=value), holding("BBB", value=other)]

    def after(buy: float):
        return pre(book, cash, buy_krw=buy, cap_pct_of=lambda s: cap, policy=policy(**STOCKS_ONLY))

    room = after(1.0).room_krw
    assert room is not None
    if room <= 1e-6:
        assert item(after(1.0), "position_cap").status == "over"
        return
    inside, outside = after(room * 0.999), after(room * 1.001 + 0.01)
    assert inside.weight_after_pct <= cap and item(inside, "position_cap").status != "over"
    assert outside.weight_after_pct > cap and item(outside, "position_cap").status == "over"
    assert after(room).weight_after_pct == pytest.approx(cap)
    assert after(room).room_after_krw == pytest.approx(0.0, abs=1e-6)


def test_pretrade_new_symbol_is_marked_and_nothing_else_changes():
    r = pre(two_stocks(), 600.0, symbol="CCC", buy_krw=50.0)
    assert r.is_new_symbol and r.holdings_after == 3
    assert r.weight_before_pct == 0.0 and r.weight_after_pct == pytest.approx(5.0)
    assert r.room_krw == pytest.approx(200.0)
    assert coach.PRETRADE_NEW_SYMBOL_KO.format(n=3) in r.caveats
    held = pre(two_stocks(), 600.0, symbol="AAA", buy_krw=50.0)
    assert [c.code for c in r.checks] == [c.code for c in held.checks]
    assert not any("보유하지 않은" in c for c in held.caveats)


def test_pretrade_from_nothing_is_one_position_at_100_percent():
    r = pre([], None, symbol="AAA", buy_krw=500.0, total_risk_pct_equity=None)
    assert (r.equity_before_krw, r.equity_after_krw) == (0.0, 500.0)
    assert r.weight_before_pct == 0.0 and r.weight_after_pct == pytest.approx(100.0)
    assert r.room_krw == pytest.approx(0.0) and item(r, "position_cap").status == "over"
    # No holdings: the stop-line risk today is 0, not unknown; after, the one lot's stop.
    assert r.total_risk_before_pct == 0.0 and r.total_risk_after_pct == pytest.approx(15.0)
    assert r.is_new_symbol and r.holdings_after == 1


def test_pretrade_index_fund_uses_its_own_cap():
    limits = policy().limits(RiskLimits(max_position_weight=0.20))

    def cap(symbol: str) -> float:
        return limits.symbol_cap(symbol) * 100

    book = [holding("SPY", value=500.0), holding("AAA", value=100.0)]
    fund = pre(book, 400.0, symbol="SPY", buy_krw=100.0, cap_pct_of=cap)
    assert fund.cap_pct == pytest.approx(80.0) and fund.weight_after_pct == pytest.approx(60.0)
    assert item(fund, "position_cap").status == "ok"
    single = pre(book, 400.0, symbol="AAA", buy_krw=200.0, cap_pct_of=cap)
    assert single.cap_pct == pytest.approx(20.0) and item(single, "position_cap").status == "over"


def test_pretrade_cap_of_100_never_binds():
    r = pre(mixed_book(), 200.0, buy_krw=100.0, cap_pct_of=no_cap)
    assert r.room_krw is None and r.room_after_krw is None
    cap = item(r, "position_cap")
    assert cap.status == "ok" and "남음" not in cap.detail_ko and "많음" not in cap.detail_ko


def test_pretrade_crypto_total_against_the_policy_cap():
    r = pre(mixed_book(), 200.0, symbol="XXX", asset_class="crypto", currency="KRW", buy_krw=150.0)
    assert (r.crypto_before_pct, r.crypto_cap_pct) == (pytest.approx(20.0), 30.0)
    assert r.crypto_after_pct == pytest.approx(35.0)
    # 30% of 1,000 is 300 of coins; 200 are held, so 100 more fits and this buy is 50 over.
    assert r.crypto_room_krw == pytest.approx(100.0)
    assert r.crypto_room_after_krw == pytest.approx(-50.0)
    crypto = item(r, "crypto_cap")
    assert (crypto.status, crypto.limit) == ("over", 30.0)
    assert "코인 전체 사면 35.0%" in crypto.detail_ko and "최대 30%" in crypto.detail_ko
    assert r.usd_before_pct == pytest.approx(60.0) and r.usd_after_pct == pytest.approx(60.0)

    near = pre(mixed_book(), 200.0, symbol="XXX", asset_class="crypto", currency="KRW", buy_krw=80)
    assert item(near, "crypto_cap").status == "warn"  # 28% is above 27% (the last tenth)
    stock = pre(mixed_book(), 200.0, buy_krw=100.0, cap_pct_of=no_cap)
    assert item(stock, "crypto_cap").status == "ok"
    assert stock.crypto_after_pct == pytest.approx(20.0)
    assert stock.crypto_room_krw == pytest.approx(100.0) and stock.crypto_room_after_krw is None
    assert stock.usd_after_pct == pytest.approx(70.0)


def test_pretrade_class_weights_against_targets_and_band():
    # Before: stock 60 / coin 20 / cash 20 against 70 / 20 / 10 with a ±5%p band.
    to_target = pre(mixed_book(), 200.0, buy_krw=100.0, cap_pct_of=no_cap)
    rows = {c.asset_class: c for c in to_target.classes}
    assert [c.asset_class for c in to_target.classes] == ["stock", "crypto", "cash"]
    assert (rows["stock"].before_pct, rows["stock"].after_pct) == pytest.approx((60.0, 70.0))
    assert (rows["cash"].before_pct, rows["cash"].after_pct) == pytest.approx((20.0, 10.0))
    assert rows["stock"].drift_pt == pytest.approx(0.0) and rows["stock"].within_band
    assert to_target.band_pt == 5.0
    assert [item(to_target, "class_drift", c).status for c in coach.CLASSES] == ["ok"] * 3

    # Still outside the band, though nearer the target than before: "over" ("warn" is
    # "기준 가까움", inside); the buy's part is `effect` "better".
    closer = pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap)
    stock = item(closer, "class_drift", "stock")
    assert (stock.status, stock.limit) == ("over", 70.0) and stock.value == pytest.approx(63.0)
    assert stock.effect == "better"
    assert "지금 60.0%, 사면 63.0%로 목표 70.0%보다 적어요" in stock.detail_ko
    assert "-7.0" not in stock.detail_ko and "−7.0" not in stock.detail_ko
    assert "%p" not in stock.detail_ko and "포인트" not in stock.detail_ko
    assert item(closer, "class_drift", "cash").status == "over"
    assert "17.0%로 목표 10.0%보다 많아요" in item(closer, "class_drift", "cash").detail_ko
    assert item(closer, "class_drift", "crypto").status == "ok"

    # A coin buy pushes coins out of the band and leaves stocks as far out as they were.
    away = pre(
        mixed_book(),
        200.0,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        buy_krw=100.0,
        cap_pct_of=no_cap,
    )
    assert item(away, "class_drift", "crypto").status == "over"
    assert item(away, "class_drift", "stock").status == "over"
    assert item(away, "class_drift", "cash").status == "ok"
    row = next(c for c in away.classes if c.asset_class == "crypto")
    assert row.drift_pt == pytest.approx(10.0) and row.within_band is False


def test_pretrade_stop_line_risk_uses_the_rule_check_base():
    book = [holding("AAA", value=400.0), holding("BBB", value=600.0)]
    sb = avg_basis(book[0])
    # 6% of the 1,000 held is 60; the buy adds 200 × 15% = 30 → 90 / 1,200 = 7.5%.
    r = pre(
        book, 1000.0, buy_krw=200.0, total_risk_pct_equity=6.0, cap_pct_of=no_cap, stop_basis=sb
    )
    assert r.buy_risk_krw == pytest.approx(30.0) and r.cut_loss_pct == 15.0
    assert r.total_risk_before_pct == 6.0 and r.total_risk_cap_pct == 8.0
    assert r.total_risk_after_pct == pytest.approx(7.5)
    risk = item(r, "total_risk")
    assert (risk.status, risk.limit) == ("warn", 8.0) and risk.value == pytest.approx(7.5)
    assert "7.5%" in risk.detail_ko and "한도 8%" in risk.detail_ko and "30원" in risk.detail_ko
    assert r.buy_risk_basis == "rule_check" and "약" not in risk.detail_ko
    assert coach.PRETRADE_RISK_BASIS_KO.format(cut="15") not in r.caveats
    # A symbol not held: buy × cut%, an upper bound.
    new = pre(book, 1000.0, symbol="CCC", buy_krw=200.0, total_risk_pct_equity=6.0)
    assert new.buy_risk_basis == "new_lot" and new.below_stop_before is False
    assert new.buy_risk_krw == pytest.approx(30.0)
    assert coach.PRETRADE_RISK_BASIS_KO.format(cut="15") in new.caveats
    assert "약" not in item(new, "total_risk").detail_ko

    # The same buy without a cash record gives the same figure: the base is the holdings.
    assert pre(
        book, None, buy_krw=200.0, total_risk_pct_equity=6.0, cap_pct_of=no_cap, stop_basis=sb
    ).total_risk_after_pct == pytest.approx(7.5)
    over = pre(
        book, 1000.0, buy_krw=400.0, total_risk_pct_equity=6.0, cap_pct_of=no_cap, stop_basis=sb
    )
    assert over.total_risk_after_pct == pytest.approx(120 / 1400 * 100)
    assert item(over, "total_risk").status == "over"
    low = pre(
        book, 1000.0, buy_krw=200.0, total_risk_pct_equity=2.0, cap_pct_of=no_cap, stop_basis=sb
    )
    assert item(low, "total_risk").status == "ok"
    wide = pre(
        book, 1000.0, buy_krw=200.0, cut_loss_pct=25.0, total_risk_pct_equity=2.0, stop_basis=sb
    )
    assert wide.buy_risk_krw == pytest.approx(50.0)


def test_pretrade_unknown_total_risk_is_not_compared():
    book = two_stocks()
    r = pre(book, 600.0, buy_krw=50.0, total_risk_pct_equity=None, stop_basis=avg_basis(book[0]))
    assert r.total_risk_before_pct is None and r.total_risk_after_pct is None
    risk = item(r, "total_risk")
    assert (risk.status, risk.value, risk.limit) == ("unknown", None, 8.0)
    assert coach.PRETRADE_RISK_UNKNOWN_KO in risk.detail_ko and "8원" in risk.detail_ko
    assert r.buy_risk_krw == pytest.approx(7.5)


def test_pretrade_overall_status_is_the_worst_check():
    book = [holding(s, value=140.0) for s in ("AAA", "BBB", "CCC", "DDD", "EEE")]
    book.append(holding("XXX", "crypto", value=200.0, currency="KRW"))
    calm = pre(book, 100.0, buy_krw=10.0, total_risk_pct_equity=2.0, stop_basis=avg_basis(book[0]))
    assert {c.status for c in calm.checks} == {"ok"} and calm.status == "ok"
    assert [c.code for c in calm.checks] == [
        "position_cap",
        "crypto_cap",
        "class_drift",
        "class_drift",
        "class_drift",
        "total_risk",
        "cash",
    ]
    unknown = pre(book, 100.0, buy_krw=10.0, total_risk_pct_equity=None)
    assert unknown.status == "unknown"
    warn = pre(book, 100.0, buy_krw=45.0, total_risk_pct_equity=None)
    assert item(warn, "position_cap").status == "warn" and warn.status == "warn"
    over = pre(book, 100.0, buy_krw=70.0, total_risk_pct_equity=None)
    assert over.status == "over"


def test_pretrade_wording_and_labels():
    results = [
        pre(two_stocks(), 600.0, buy_krw=50.0),
        pre(two_stocks(), None, symbol="CCC", buy_krw=500.0, total_risk_pct_equity=None),
        pre(two_stocks(), 100.0, buy_krw=150.0, total_risk_pct_equity=9.0),
        pre(mixed_book(), 200.0, symbol="XXX", asset_class="crypto", currency="KRW", buy_krw=150),
    ]
    statuses = set(coach.PRETRADE_STATUS_LABELS_KO)
    assert statuses == {"ok", "warn", "over", "unknown"}
    text = " ".join(coach.PRETRADE_LABELS_KO.values())
    text += " ".join(coach.PRETRADE_STATUS_LABELS_KO.values())
    for r in results:
        assert r.headline_ko == coach.PRETRADE_HEADLINE_KO
        assert r.caveats[-1] == coach.DISCLAIMER_KO
        assert r.status in statuses
        for c in r.checks:
            assert c.status in statuses
            assert c.label_ko == coach.PRETRADE_LABELS_KO[c.code]
            text += f" {c.label_ko} {c.detail_ko}"
        text += " ".join(r.caveats) + r.headline_ko
        asdict(r)  # serialises
    for word in BANNED_WORDS:
        assert word not in text
    assert "예측이 아니고" in coach.PRETRADE_HEADLINE_KO
    assert "주문은 내지 않습니다" in coach.PRETRADE_HEADLINE_KO


# --- pretrade_check: what the buy itself does (status_before, effect, status_from_buy) ---------

EFFECTS = {"worse", "same", "better", "unknown"}


def five_stocks() -> list[HoldingView]:
    """Stocks only, 1,000 in all, AAA at 10%. No coin is held, so the default 80/20 policy
    leaves the coin target out and reads stocks against 100% (lead decision 2026-12-04):
    no class line is outside. (It used to read stock +20 and coin −20, both outside.)"""
    values = {"AAA": 100.0, "BBB": 150.0, "CCC": 250.0, "DDD": 250.0, "EEE": 250.0}
    return [holding(s, value=v) for s, v in values.items()]


def stock_only(buy: float):
    book = five_stocks()
    return pre(
        book,
        None,
        buy_krw=buy,
        total_risk_pct_equity=2.0,
        policy=policy(),
        stop_basis=avg_basis(book[0]),
    )


def test_pretrade_a_class_outside_already_does_not_make_the_buy_itself_over():
    # Stocks only on the default 80/20: the empty coin share is left out, so the one class
    # line (stocks, 100% against 100%) is inside and nothing is outside already. The worst
    # state after the buy is the cash line that cannot be compared. ("Outside already and not
    # made worse" is pinned on a mixed book in
    # test_pretrade_outside_already_and_the_buy_brings_it_nearer.)
    r = stock_only(1.0)
    assert r.status == "unknown"
    assert r.status_from_buy == "ok" and r.already_outside == 0
    assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
    line = item(r, "class_drift", "stock")
    assert (line.status, line.status_before, line.effect) == ("ok", "ok", "same")
    cap = item(r, "position_cap")
    assert (cap.status, cap.status_before, cap.effect) == ("ok", "ok", "worse")
    assert "기준 밖" not in cap.detail_ko and "이 매수로" not in cap.detail_ko
    crypto = item(r, "crypto_cap")
    assert (crypto.status, crypto.status_before, crypto.effect) == ("ok", "ok", "same")
    risk = item(r, "total_risk")
    assert (risk.status, risk.status_before, risk.effect) == ("ok", "ok", "worse")
    cash = item(r, "cash")
    assert (cash.status, cash.status_before, cash.effect) == ("unknown", "unknown", "unknown")


def test_pretrade_status_from_buy_follows_what_the_buy_worsens():
    near = stock_only(120.0)  # AAA 220 / 1,120 = 19.6%: in the last tenth before 20%
    assert item(near, "position_cap").status == "warn"
    assert (near.status, near.status_from_buy, near.already_outside) == ("warn", "warn", 0)
    past = stock_only(200.0)  # 300 / 1,200 = 25%
    cap = item(past, "position_cap")
    assert (cap.status, cap.status_before, cap.effect) == ("over", "ok", "worse")
    assert cap.detail_ko.endswith(coach.PRETRADE_PUSHED_OVER_KO)
    assert (past.status, past.status_from_buy, past.already_outside) == ("over", "over", 0)


def test_pretrade_already_above_the_cap_and_pushed_further():
    book = [holding("AAA", value=300.0), holding("BBB", value=700.0)]
    r = pre(book, None, buy_krw=10.0, policy=policy())
    cap = item(r, "position_cap")
    assert (cap.status, cap.status_before, cap.effect) == ("over", "over", "worse")
    # 300 held against 20% of 1,000: 100 above the cap at today's equity, before the buy.
    assert "지금도 최대보다 100원 많음" in cap.detail_ko
    assert cap.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_WORSE_KO)
    assert r.status_from_buy == "over"
    # Made worse by the buy, so it is not among the "outside already, untouched" lines; a
    # stock-only book has no class outside (the coin target is left out).
    assert r.already_outside == 0
    assert r.room_withheld is None  # no class above its target: the over-cap fact is given


def test_pretrade_outside_already_and_the_buy_brings_it_nearer():
    r = pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap)
    for cls in ("stock", "cash"):  # 60 → 63 against 70, 20 → 17 against 10
        line = item(r, "class_drift", cls)
        assert (line.status, line.status_before, line.effect) == ("over", "over", "better")
        assert line.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_BETTER_KO)
    coin = item(r, "class_drift", "crypto")
    assert (coin.status, coin.status_before, coin.effect) == ("ok", "ok", "same")
    assert "기준 밖" not in coin.detail_ko
    # Still outside their band after the buy, and not because of it.
    assert (r.status, r.status_from_buy, r.already_outside) == ("over", "ok", 2)


def test_pretrade_a_buy_that_takes_a_class_out_of_its_band_says_so():
    r = pre(
        mixed_book(),
        200.0,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        buy_krw=100.0,
        cap_pct_of=no_cap,
    )
    coin = item(r, "class_drift", "crypto")  # 20 → 30 against a target of 20
    assert (coin.status, coin.status_before, coin.effect) == ("over", "ok", "worse")
    assert coin.detail_ko.endswith(coach.PRETRADE_PUSHED_OUT_KO)
    stock = item(r, "class_drift", "stock")  # 60 against 70, untouched
    assert (stock.status, stock.status_before, stock.effect) == ("over", "over", "same")
    assert stock.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_KO)
    cash = item(r, "class_drift", "cash")  # 20 → 10, onto its target
    assert (cash.status, cash.status_before, cash.effect) == ("ok", "over", "better")
    assert (r.status_from_buy, r.already_outside) == ("over", 1)


def test_pretrade_passing_the_target_out_the_other_side_is_worse():
    # Cash 20% against 10%: +10 → −8 and +10 → −10 both end outside on the other side of the
    # target, so this buy went too far, nearer by distance or not (ISSUE-130).
    for buy in (180.0, 200.0):
        r = pre(mixed_book(), 200.0, buy_krw=buy, cap_pct_of=no_cap)
        cash = item(r, "class_drift", "cash")
        assert (cash.status, cash.status_before, cash.effect) == ("over", "over", "worse")
        assert cash.passed_target
        assert cash.detail_ko.endswith(" · 이 매수로 목표를 지나쳐 허용 범위를 벗어나요")
        assert "가까워" not in cash.detail_ko
        assert r.status_from_buy == "over"
    # Inside the range on the far side: the distance decides, as before (+10 → −4, band 5).
    inside = item(pre(mixed_book(), 200.0, buy_krw=140.0, cap_pct_of=no_cap), "class_drift", "cash")
    assert (inside.status, inside.effect, inside.passed_target) == ("ok", "better", False)
    label = coach.pretrade_effect_label_ko
    assert label("class_drift", "worse", True) == "이 매수로 목표를 지나쳐요"
    assert label("class_drift", "worse") == "이 매수로 목표 비중에서 멀어져요"


def test_a_first_buy_of_a_class_past_its_target_says_so():
    # ISSUE-130: 0% → 400,000 / 1,400,000 = 28.6% against a target of 20%.
    book = [holding(s, value=200_000.0) for s in ("AAA", "BBB", "CCC", "DDD", "EEE")]
    coin = {"symbol": "XXX", "asset_class": "crypto", "currency": "KRW", "policy": policy()}
    r = pre(book, None, buy_krw=400_000.0, **coin)
    for cls in ("stock", "crypto"):
        line = item(r, "class_drift", cls)
        assert (line.status, line.status_before, line.effect) == ("over", "ok", "worse")
        assert line.detail_ko.endswith(coach.PRETRADE_PASSED_TARGET_KO)
        assert "가까워" not in line.detail_ko
    assert r.status_from_buy == "over"


def test_pretrade_coin_cap_outside_already_diluted_or_untouched_by_a_stock_buy():
    book = [holding("AAA", value=500.0), holding("XXX", "crypto", value=500.0, currency="KRW")]
    diluted = pre(book, None, buy_krw=100.0, cap_pct_of=no_cap, policy=policy())
    coin = item(diluted, "crypto_cap")  # 50% → 500 / 1,100 = 45.5% against 30%
    assert (coin.status, coin.status_before, coin.effect) == ("over", "over", "better")
    assert coin.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_BETTER_KO)
    untouched = pre(book, 500.0, buy_krw=100.0, cap_pct_of=no_cap)
    coin = item(untouched, "crypto_cap")  # 500 / 1,500 before and after
    assert (coin.status, coin.status_before, coin.effect) == ("over", "over", "same")
    assert coin.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_KO)
    # Diluted book: the coin cap and both classes (50/50 against 80/20) were outside before
    # the buy and end nearer; nothing the buy worsens ends warn or over.
    assert (diluted.status_from_buy, diluted.already_outside) == ("ok", 3)


def test_pretrade_stop_line_total_before_and_after():
    book = [holding("AAA", value=400.0), holding("BBB", value=600.0)]
    sb = avg_basis(book[0])
    # 9% is above the 8% cap already; a lot with a 1% stop lowers it: (90 + 0.5) / 1,050.
    eased = pre(
        book,
        1000.0,
        buy_krw=50.0,
        cut_loss_pct=1.0,
        total_risk_pct_equity=9.0,
        cap_pct_of=no_cap,
        stop_basis=sb,
    )
    risk = item(eased, "total_risk")
    assert (risk.status, risk.status_before, risk.effect) == ("over", "over", "better")
    assert risk.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_BETTER_KO)
    assert eased.already_outside >= 1
    # 7.9% is inside (warn); 200 with a 15% stop takes it to 109 / 1,200 = 9.1%.
    pushed = pre(
        book, 1000.0, buy_krw=200.0, total_risk_pct_equity=7.9, cap_pct_of=no_cap, stop_basis=sb
    )
    risk = item(pushed, "total_risk")
    assert (risk.status, risk.status_before, risk.effect) == ("over", "warn", "worse")
    assert risk.detail_ko.endswith(coach.PRETRADE_PUSHED_OVER_KO)
    assert pushed.status_from_buy == "over"
    unknown = pre(two_stocks(), 600.0, buy_krw=50.0, total_risk_pct_equity=None)
    risk = item(unknown, "total_risk")
    assert (risk.status_before, risk.effect) == ("unknown", "unknown")


def test_pretrade_cash_effect_is_worse_only_on_a_shortfall():
    covered = item(pre(two_stocks(), 600.0, buy_krw=50.0), "cash")
    assert (covered.status, covered.status_before, covered.effect) == ("ok", "ok", "same")
    short = pre(two_stocks(), 100.0, buy_krw=150.0)
    cash = item(short, "cash")
    assert (cash.status, cash.status_before, cash.effect) == ("over", "ok", "worse")
    assert short.status_from_buy == "over"
    # The sentence already says the buy is larger than the cash: no second explanation.
    assert "이 매수로" not in cash.detail_ko and "기준 밖" not in cash.detail_ko


def test_pretrade_a_figure_that_does_not_move_is_same_and_not_from_the_buy():
    # One holding, no cash record: its weight is 100% before and after any buy of it.
    r = pre([holding("AAA", value=1000.0)], None, buy_krw=10.0, cap_pct_of=no_cap, policy=policy())
    cap = item(r, "position_cap")
    assert (cap.status, cap.status_before, cap.effect) == ("warn", "warn", "same")
    assert r.status_from_buy == "ok"  # nothing the buy worsens ends warn or over


@pytest.mark.parametrize("seed", range(20))
def test_pretrade_summaries_are_consistent_with_the_checks(seed):
    rng = np.random.default_rng(100 + seed)
    book = [
        holding("AAA", value=float(rng.uniform(0, 500))),
        holding("BBB", value=float(rng.uniform(100, 900))),
        holding("XXX", "crypto", value=float(rng.uniform(0, 600)), currency="KRW"),
    ]
    cash = None if seed % 4 == 0 else float(rng.uniform(0, 600))
    choices = [("AAA", "stock", "USD"), ("XXX", "crypto", "KRW"), ("CCC", "stock", "USD")]
    symbol, asset_class, currency = choices[seed % 3]
    r = pre(
        book,
        cash,
        symbol=symbol,
        asset_class=asset_class,
        currency=currency,
        buy_krw=float(rng.uniform(1, 700)),
        total_risk_pct_equity=None if seed % 5 == 0 else float(rng.uniform(0, 12)),
        cap_pct_of=lambda s: 25.0,
    )
    rank = {"ok": 0, "unknown": 1, "warn": 2, "over": 3}
    statuses = set(coach.PRETRADE_STATUS_LABELS_KO)
    for c in r.checks:
        assert c.status in statuses and c.status_before in statuses and c.effect in EFFECTS
        assert (c.status == "unknown") == (c.effect == "unknown") == (c.status_before == "unknown")
    worsened = [
        c.status
        for c in r.checks
        if c.status != "unknown" and (c.effect == "worse" or rank[c.status] > rank[c.status_before])
    ]
    assert r.status_from_buy == max(worsened, key=rank.get, default="ok")
    assert rank[r.status_from_buy] <= rank[r.status]
    assert r.status == max((c.status for c in r.checks), key=rank.get)
    assert 0 <= r.already_outside <= sum(c.status in ("warn", "over") for c in r.checks)
    assert_no_nan(r)


def test_pretrade_effect_labels_and_new_sentences():
    assert set(coach.PRETRADE_EFFECT_LABELS_KO) == EFFECTS
    text = " ".join(coach.PRETRADE_EFFECT_LABELS_KO.values())
    for word in BANNED_WORDS:
        assert word not in text
    # The new fields come last with defaults: an item built the old way still works.
    built = coach.PretradeItem("cash", "ok", "현금", "", 1.0, 2.0)
    assert (built.subject, built.status_before, built.effect) == (None, "unknown", "unknown")


# --- pretrade_check: nothing non-finite, symbol form, wording -----------------------------------


def test_pretrade_refuses_a_stop_line_total_above_what_is_held():
    assert coach.MAX_TOTAL_RISK_PCT == 100.0
    for bad in (100.01, 1e6, 1e308):
        with refused_input("total_risk_pct_equity"):
            pre(two_stocks(), 600.0, total_risk_pct_equity=bad)
    book = two_stocks()
    edge = pre(
        book, 600.0, total_risk_pct_equity=100.0, cap_pct_of=no_cap, stop_basis=avg_basis(book[0])
    )
    assert edge.total_risk_before_pct == 100.0 and math.isfinite(edge.total_risk_after_pct)


def test_pretrade_never_returns_a_non_finite_number():
    huge = [holding("AAA", value=1e308), holding("BBB", value=1e308)]
    with pytest.raises(ValueError, match="not a finite number"):
        pre(huge, None, buy_krw=100.0)
    with pytest.raises(ValueError, match="not a finite number"):
        pre([holding("AAA", value=1e308)], None, buy_krw=1e308)
    # A cap a hair under 100% divides the room by 1e-8: 1e307 of holdings overflows there.
    with pytest.raises(ValueError, match="room_krw is not a finite number"):
        pre(
            [holding("AAA", value=1.0), holding("BBB", value=1e307)],
            None,
            buy_krw=1.0,
            cap_pct_of=lambda s: 99.999999,
            # stocks only, so the room is not withheld for a class above its target
            policy=policy(**STOCKS_ONLY),
        )
    # Large but representable amounts still answer, with every number finite.
    for buy, cash in ((1e13, None), (1e13, 5e12), (1.0, 1e15)):
        assert_no_nan(pre(two_stocks(), cash, buy_krw=buy))


def test_pretrade_refuses_a_symbol_that_is_not_in_its_resolved_form():
    with refused_input("symbol", match="대소문자만") as info:
        pre(two_stocks(), 600.0, symbol="aaa")
    assert "(AAA)" in str(info.value)
    with refused_input("symbol", match="대소문자만") as info:
        pre(mixed_book(), 600.0, symbol="Xxx", asset_class="crypto", currency="KRW")
    assert "(XXX)" in str(info.value)
    for spaced in (" AAA", "AAA ", "\tAAA\n", " CCC"):
        with refused_input("symbol", match="빈칸"):
            pre(two_stocks(), 600.0, symbol=spaced)
    # The exact spelling of the holding is the held position, not a new symbol.
    assert pre(two_stocks(), 600.0, symbol="AAA").is_new_symbol is False


def test_pretrade_excess_under_one_won_never_reads_as_zero():
    r = pre(two_stocks(), 600.0, buy_krw=100.4)  # 0.4 past the 100 that fits
    cap = item(r, "position_cap")
    assert cap.status == "over" and r.room_after_krw == pytest.approx(-0.4)
    assert "살 수 있는 금액 100원보다 1원 미만 많음" in cap.detail_ko
    assert "0원 많음" not in cap.detail_ko
    short = pre(two_stocks(), 100.0, buy_krw=100.4)
    cash = item(short, "cash")
    assert cash.status == "over" and "1원 미만 적습니다" in cash.detail_ko
    assert "0원 적습니다" not in cash.detail_ko
    assert coach.PRETRADE_CASH_SHORT_SUB_WON_KO in short.caveats
    assert not any("모자란 0원" in c for c in short.caveats)


def test_pretrade_room_text_follows_the_status_on_the_cap_itself():
    on = item(pre(two_stocks(), 600.0, buy_krw=100.0), "position_cap")
    assert on.status == "warn" and "산 뒤 최대까지 0원 남음" in on.detail_ko
    assert "많음" not in on.detail_ko and "이 매수로" not in on.detail_ko


def test_what_if_over_100_message_shows_the_sum_it_refuses():
    with pytest.raises(ValueError) as caught:
        what_if_weights({"AAA": 60, "BBB": 40.000002}, ["AAA", "BBB"])
    assert "100.000002" in str(caught.value) and "(합 100%)" not in str(caught.value)
    with pytest.raises(ValueError, match="합 101%"):
        what_if_weights({"AAA": 60, "BBB": 41}, ["AAA", "BBB"])


def test_pretrade_result_is_frozen_and_does_not_touch_the_holdings():
    book = two_stocks()
    r = pre(book, 600.0, buy_krw=50.0)
    with pytest.raises(AttributeError):
        r.buy_krw = 1.0
    assert [h.value_krw for h in book] == [100.0, 300.0]


# --- V-5: the smallest buy ----------------------------------------------------------------------


def test_pretrade_takes_one_won_and_refuses_anything_below():
    assert coach.PRETRADE_MIN_BUY_KRW == 1.0
    assert pre(two_stocks(), 600.0, buy_krw=1.0).buy_krw == 1.0
    for bad in (0.999999, 0.5, 1e-9):
        with refused_input("buy_krw", match="1원 이상"):
            pre(two_stocks(), 600.0, buy_krw=bad)


# --- V-1: the stop line of a held symbol after the buy ------------------------------------------

FX = 1000.0  # KRW per USD in these books


def held_aaa(quantity: float, price_usd: float) -> HoldingView:
    value = quantity * price_usd * FX
    return HoldingView(
        symbol="AAA",
        asset_class="stock",
        currency="USD",
        quantity=quantity,
        price=price_usd,
        price_krw=price_usd * FX,
        value_krw=value,
        cost_basis_krw=value,
    )


def basis(q: float, avg: float, price: float, high: float, trail: float = 20.0, fx: float = FX):
    return coach.StopBasis(
        quantity=q,
        avg_cost=avg,
        price=price,
        trailing_high=high,
        trailing_drop_pct=trail,
        fx_krw=fx,
    )


def test_pretrade_held_symbol_without_a_stop_basis_shows_no_figure():
    # Case (a) of the hand check: the real added loss is 280,000 (trailing stop binding),
    # buy × cut says 112,000. That is no bound, so no number is shown at all.
    book = [held_aaa(10, 150.0), holding("BBB", value=1_500_000.0)]
    r = pre(book, None, buy_krw=750_000.0, total_risk_pct_equity=10.0, cap_pct_of=no_cap)
    assert r.buy_risk_basis == "no_stop_basis" and r.below_stop_before is False
    assert r.buy_risk_krw is None and r.total_risk_after_pct is None
    assert r.total_risk_before_pct == 10.0
    risk = item(r, "total_risk")
    assert (risk.status, risk.status_before, risk.effect) == ("unknown", "unknown", "unknown")
    assert risk.value is None and risk.limit == 8.0
    assert risk.detail_ko == f"{coach.PRETRADE_RISK_NO_BASIS_KO} (지금 10.0% · 한도 8%)"
    assert "원" not in risk.detail_ko and "약" not in risk.detail_ko
    # Not a line the buy is blamed for, and no basis caveat claims a method.
    assert r.status_from_buy == "ok"
    assert not any("손절선 손실은" in c for c in r.caveats)
    # With the current total unknown too, the line still names the missing stop line.
    both = pre(book, None, buy_krw=750_000.0, total_risk_pct_equity=None, cap_pct_of=no_cap)
    assert item(both, "total_risk").detail_ko == coach.PRETRADE_RISK_NO_BASIS_KO
    assert both.buy_risk_krw is None
    assert_no_nan(r)


def test_pretrade_held_symbol_on_the_high_stop_in_profit_is_not_under_the_stop_line():
    # ISSUE-073. Price 110 under the trailing stop 150 × 0.8 = 120 but above the average
    # cost 100: the rule check counts this position's loss as 0 ("늘어나는 손실 0원" would
    # read as "no risk", so no figure), yet it calls this "고점에서 내려옴" (grey), not
    # "손절선 아래" (`RuleCheck.below_stop` needs a loss). No warning line, no warn.
    book = [held_aaa(10, 110.0), holding("BBB", value=1_000_000.0)]
    r = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=1.0,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 110.0, 150.0),
    )
    assert r.below_stop_before is False and r.buy_risk_basis == "rule_check"
    assert r.buy_risk_krw is None  # the arithmetic is unchanged: the added loss is 0
    assert r.stop_price_before == pytest.approx(120.0)
    risk = item(r, "total_risk")
    # 1% of 2,100,000 = 21,000, nothing added: 21,000 / 2,650,000 = 0.79%, far under the
    # 8% limit, so the line keeps its own "ok". The share fell only because the base grew: the
    # buy's own loss is not counted, so no direction is said (ISSUE-114).
    assert risk.value == pytest.approx(21_000 / 2_650_000 * 100)
    assert (risk.status, risk.status_before, risk.effect) == ("ok", "ok", "unknown")
    assert risk.detail_ko == (
        f"모든 손절선에 닿으면 가진 종목 평가액의 0.8% · 한도 8% (지금 1.0%) · "
        f"{coach.PRETRADE_RISK_OFF_HIGH_KO}"
    )
    assert "손실 0원" not in risk.detail_ko
    assert "고점에서 내려옴" in coach.PRETRADE_RISK_OFF_HIGH_KO
    assert "손절선 아래" not in coach.PRETRADE_RISK_OFF_HIGH_KO
    # No "이미 손절선 아래" line anywhere, and nothing warns because of it.
    assert "below_stop" not in [c.code for c in r.checks]
    assert not any("손절선 아래" in c.detail_ko for c in r.checks)
    assert r.status_from_buy == "ok"
    # A stock-only book: no coin held, so the coin target is left out and stocks are judged
    # against 100% (lead decision 2026-12-04): nothing is outside already.
    assert r.already_outside == 0
    assert {c.code for c in r.checks if c.status_before == "over"} == set()
    # Over the limit stays over, still without a below_stop line.
    high = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=12.0,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 110.0, 150.0),
    )
    assert item(high, "total_risk").status == "over"
    assert "below_stop" not in [c.code for c in high.checks]
    # The current total unknown: the total line is "unknown" with the trend words.
    unknown = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=None,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 110.0, 150.0),
    )
    total = item(unknown, "total_risk")
    assert (total.status, total.value) == ("unknown", None)
    assert total.detail_ko == (
        f"{coach.PRETRADE_RISK_UNKNOWN_KO} · {coach.PRETRADE_RISK_OFF_HIGH_KO}"
    )
    assert "below_stop" not in [c.code for c in unknown.checks]
    # Exactly on the stop counts as at it (the rule check's `price <= stop`): the loss is
    # not counted, but in profit it is still not "under the stop line".
    on = pre(
        [held_aaa(10, 120.0), holding("BBB", value=1_000_000.0)],
        None,
        buy_krw=600_000.0,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 120.0, 150.0),
    )
    assert on.below_stop_before is False and on.buy_risk_krw is None
    # Just above the stop: a figure again.
    above = pre(
        [held_aaa(10, 121.0), holding("BBB", value=1_000_000.0)],
        None,
        buy_krw=605_000.0,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 121.0, 150.0),
    )
    assert above.below_stop_before is False and above.buy_risk_krw is not None
    assert "below_stop" not in [c.code for c in above.checks]
    assert "below_stop" not in [c.code for c in on.checks]
    assert coach.PRETRADE_RISK_OFF_HIGH_KO in item(on, "total_risk").detail_ko


def test_new_symbol_trailing_caveat_names_the_window_before_the_buy():
    text = coach.pretrade_new_symbol_trail_ko(60, "20", "stock")
    assert "산 날 이전을 포함한 최근 60거래일 고점" in text and "20%" in text
    # the rule check's own label for a trailing stop hit at the average cost (no loss yet)
    assert "'고점에서 내려옴'" in text and "고점 대비 하락" not in text
    for word in BANNED_WORDS + VERDICT_WORDS:
        assert word not in text


def test_pretrade_held_symbol_moves_the_trailing_stop_line_like_the_rule_check():
    # AAA: 10 units, average 100, price 150 = the 60-day high. Stops: 100 × 0.85 = 85 and
    # 150 × 0.80 = 120, so 120 binds and each unit risks 30 (the rule check: 300 USD).
    # BBB 1,500,000 KRW with no risk: the rule check's total is 300,000 / 3,000,000 = 10%.
    book = [held_aaa(10, 150.0), holding("BBB", value=1_500_000.0)]
    buy = 750_000.0  # 5 more units at 150 USD × 1,000
    r = pre(
        book,
        None,
        buy_krw=buy,
        total_risk_pct_equity=10.0,
        cap_pct_of=no_cap,
        policy=policy(max_total_risk_pct=20.0),
        stop_basis=basis(10, 100.0, 150.0, 150.0),
    )
    # a′ = (10 × 100 + 5 × 150) / 15 = 116.67; a′ × 0.85 = 99.17 < 120: the trailing stop
    # still binds, so the 5 new units risk 5 × 30 = 150 USD = 150,000 KRW (not 112,500).
    assert r.buy_risk_basis == "rule_check" and r.below_stop_before is False
    assert r.buy_risk_krw == pytest.approx(150_000.0)
    assert buy * 0.15 == pytest.approx(112_500.0)  # what the old formula said
    assert (r.stop_price_before, r.stop_price_after) == pytest.approx((120.0, 120.0))
    # (300,000 + 150,000) / (3,000,000 + 750,000) = 12%, not 11%.
    assert r.total_risk_after_pct == pytest.approx(12.0)
    risk = item(r, "total_risk")
    assert risk.value == pytest.approx(12.0) and "150,000원" in risk.detail_ko
    assert "약" not in risk.detail_ko
    assert coach.PRETRADE_RISK_HELD_KO.format(cut="15", trail="20") in r.caveats

    # Without the basis the old figure (112,500, 11%) is not shown: it is no bound.
    rough = pre(book, None, buy_krw=buy, total_risk_pct_equity=10.0, cap_pct_of=no_cap)
    assert rough.buy_risk_basis == "no_stop_basis"
    assert rough.buy_risk_krw is None and rough.total_risk_after_pct is None
    assert item(rough, "total_risk").status == "unknown"
    assert "112,500" not in item(rough, "total_risk").detail_ko


def test_pretrade_held_symbol_on_the_average_cost_stop_equals_buy_times_cut():
    # Average 100, price 100, high 100: stops 85 and 80, so 85 binds before and after (the
    # new units cost the average). The identity (p − (1−c)a′)q′ − (p − (1−c)a)q = c·p·Δq.
    book = [held_aaa(10, 100.0), holding("BBB", value=1_000_000.0)]
    r = pre(
        book,
        None,
        buy_krw=500_000.0,
        total_risk_pct_equity=7.5,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 100.0, 100.0),
    )
    assert r.buy_risk_krw == pytest.approx(75_000.0)  # 500,000 × 15%
    assert (r.stop_price_before, r.stop_price_after) == pytest.approx((85.0, 85.0))


def test_pretrade_held_symbol_a_big_buy_lifts_the_average_cost_stop_above_the_trailing_one():
    # A won coin (fx 1): 10 units at average 50, price 100 = high, trail 30 → stops 42.5 and
    # 70; 70 binds and the position risks 300. Buying 9,000 (90 units) moves the average to
    # (500 + 9,000) / 100 = 95, so the average-cost stop 80.75 now binds:
    # (100 − 80.75) × 100 − 300 = 1,625, more than 9,000 × 15% = 1,350.
    coin = HoldingView("XXX", "crypto", "KRW", 10.0, 100.0, 100.0, 1000.0, 500.0)
    r = pre(
        [coin],
        None,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        buy_krw=9000.0,
        total_risk_pct_equity=30.0,
        cap_pct_of=no_cap,
        policy=policy(max_total_risk_pct=50.0),
        stop_basis=basis(10, 50.0, 100.0, 100.0, trail=30.0, fx=1.0),
    )
    assert r.buy_risk_krw == pytest.approx(1625.0)
    assert r.stop_price_before == pytest.approx(70.0)
    assert r.stop_price_after == pytest.approx(80.75)
    assert r.total_risk_after_pct == pytest.approx((300 + 1625) / 10_000 * 100)


def test_pretrade_held_symbol_under_its_stop_adds_nothing_or_at_most_buy_times_cut():
    # Price 110 under the trailing stop 150 × 0.8 = 120: the rule check counts 0 before and
    # after (the high does not move), so the total after holds nothing for this buy. The
    # won figure is withheld, the total is still the rule check's. In profit (110 > 100) it
    # is not "under the stop line" (ISSUE-073), so `below_stop_before` is False.
    book = [held_aaa(10, 110.0), holding("BBB", value=1_000_000.0)]
    under_trail = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=0.0,
        cap_pct_of=no_cap,
        stop_basis=basis(10, 100.0, 110.0, 150.0),
    )
    assert not under_trail.below_stop_before and under_trail.buy_risk_krw is None
    assert under_trail.total_risk_after_pct == 0.0
    # Price 100 under the average-cost stop 200 × 0.85 = 170: a small buy keeps the price
    # under the new stop (a′ = 150, stop 127.5) and adds 0; a large one (a′ = 110, stop
    # 93.5) adds (100 − 93.5) × 100 = 650 USD, still under buy × 15% = 1,350 USD.
    book = [held_aaa(10, 100.0), holding("BBB", value=1_000_000.0)]
    under_avg = basis(10, 200.0, 100.0, 100.0)
    small = pre(book, None, buy_krw=1_000_000.0, cap_pct_of=no_cap, stop_basis=under_avg)
    assert small.below_stop_before and small.total_risk_after_pct == 0.0
    assert small.stop_price_after == pytest.approx(127.5)
    assert small.buy_risk_krw is None  # really 0: no figure that would read "no risk"
    large = pre(book, None, buy_krw=9_000_000.0, cap_pct_of=no_cap, stop_basis=under_avg)
    # the stop moved under the price, so the added loss is real and all from this buy
    assert large.below_stop_before and large.buy_risk_krw == pytest.approx(650_000.0)
    assert large.total_risk_after_pct == pytest.approx(650_000.0 / 11_000_000.0 * 100)
    assert 650_000.0 <= 9_000_000.0 * 0.15


def test_pretrade_buy_that_pulls_the_stop_under_the_price_reports_the_added_loss():
    # Verifier F2: AAA 10 units at average 100, price 80, high 90, cut 15, trail 20, fx 1,400.
    # Stop before max(85, 72) = 85 > 80: under it, the rule check counts 0. Buying
    # 1,400,000 won = 12.5 units at 80 moves the average to 2,000 / 22.5 = 88.89 and the
    # stop to max(75.56, 72) = 75.56 < 80, so the rule check counts the position again:
    # (80 − 75.56) × 22.5 = 100 USD = 140,000 won, all of it from this buy.
    fx = 1400.0
    aaa = HoldingView("AAA", "stock", "USD", 10.0, 80.0, 80.0 * fx, 800.0 * fx, 1000.0 * fx)
    bbb = holding("BBB", value=1_000_000.0)
    stop = basis(10, 100.0, 80.0, 90.0, fx=fx)
    r = pre(
        [aaa, bbb],
        None,
        buy_krw=1_400_000.0,
        total_risk_pct_equity=0.0,
        cap_pct_of=no_cap,
        stop_basis=stop,
    )
    assert r.below_stop_before is True
    assert r.buy_risk_krw == pytest.approx(140_000.0)
    assert r.stop_price_before == pytest.approx(85.0)
    assert r.stop_price_after == pytest.approx(2000.0 / 22.5 * 0.85)
    assert r.total_risk_after_pct == pytest.approx(140_000.0 / 3_520_000.0 * 100)  # 4.0%
    risk = item(r, "total_risk")
    tail = coach.PRETRADE_RISK_STOP_MOVED_TAIL_KO.format(added="140,000원")
    # Before the buy AAA was under its stop and left out of the total, so the state before is
    # "unknown" and so is the effect (eval-097); after it the stop moved under the price and
    # the total counts it again: "ok" on its own figures.
    assert tail in risk.detail_ko
    assert (risk.status, risk.status_before, risk.effect) == ("ok", "unknown", "unknown")
    assert coach.PRETRADE_RISK_NOT_COUNTED_KO not in risk.detail_ko
    line = item(r, "below_stop")
    assert (line.status, line.effect) == ("over", "worse")
    assert line.detail_ko == coach.PRETRADE_RISK_STOP_MOVED_KO.format(
        price="112,000원",
        stop="119,000원",
        basis="평균단가 기준",
        stop_after="105,778원",
        added="140,000원",
    )
    assert "숫자로 보여 줄 수 없어요" not in line.detail_ko
    for word in BANNED_WORDS + VERDICT_WORDS:
        assert word not in line.detail_ko and word not in risk.detail_ko
    assert_no_nan(r)


def test_pretrade_trailing_high_below_the_price_is_lifted_to_the_price():
    # The rule check's trailing high is never below the price (`rules.trailing_high`).
    book = [held_aaa(10, 150.0), holding("BBB", value=1_500_000.0)]
    low_high = pre(book, None, buy_krw=750_000.0, stop_basis=basis(10, 100.0, 150.0, 140.0))
    at_price = pre(book, None, buy_krw=750_000.0, stop_basis=basis(10, 100.0, 150.0, 150.0))
    assert low_high.buy_risk_krw == pytest.approx(at_price.buy_risk_krw)


@pytest.mark.parametrize("seed", range(30))
def test_pretrade_held_risk_matches_the_rule_check_after_the_buy(seed):
    """The figure equals what `rules.evaluate` reports for the position after the buy."""
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate

    rng = np.random.default_rng(500 + seed)
    q, avg = float(rng.uniform(1, 50)), float(rng.uniform(20, 200))
    price = float(avg * rng.uniform(0.6, 1.8))
    high = float(price * rng.uniform(1.0, 1.6))
    cut, trail = float(rng.uniform(5, 30)), float(rng.uniform(5, 40))
    buy = float(rng.uniform(1_000, 5_000_000))
    rules = RuleSettings(cut_loss_pct=cut, trailing_drop_pct=trail)
    frame = pd.DataFrame({"date": [date(2026, 1, 2), date(2026, 1, 5)], "close": [high, price]})

    def rule_check(quantity: float, cost: float):
        p = PositionView("AAA", "stock", quantity, cost, price, 10.0)
        return evaluate(p, frame, rules, LimitState())

    def rule_risk(quantity: float, cost: float) -> float:
        return rule_check(quantity, cost).levels.risk_amount

    book = [held_aaa(q, price), holding("BBB", value=1_000_000.0)]
    invested = q * price * FX + 1_000_000.0
    before = rule_risk(q, avg)
    r = pre(
        book,
        None,
        buy_krw=buy,
        cut_loss_pct=cut,
        total_risk_pct_equity=before * FX / invested * 100,
        cap_pct_of=no_cap,
        policy=policy(max_total_risk_pct=99.0),
        stop_basis=basis(q, avg, price, high, trail=trail),
    )
    dq = buy / (price * FX)
    after = rule_risk(q + dq, (avg * q + price * dq) / (q + dq))
    # The total after is the rule check's after the buy, in either branch.
    assert r.total_risk_after_pct * (invested + buy) / 100 == pytest.approx(
        after * FX, rel=1e-9, abs=1e-6
    )
    # Under the stop before (the rule check counts 0) the won figure is withheld only when
    # the rule check still counts 0 after the buy; when the buy pulls the stop under the
    # price, the figure is the rule check's whole new amount (verifier F2). "Under the stop
    # line" is the rule check's own flag: at or under the stop AND in a loss (ISSUE-073).
    at_stop = before == 0.0
    assert r.below_stop_before is (at_stop and price < avg)
    assert r.below_stop_before is rule_check(q, avg).below_stop
    assert ("below_stop" in [c.code for c in r.checks]) is r.below_stop_before
    if at_stop and after == 0.0:
        assert r.buy_risk_krw is None
    elif at_stop:
        assert r.buy_risk_krw == pytest.approx(after * FX, rel=1e-9, abs=1e-6)
    else:
        assert r.buy_risk_krw == pytest.approx((after - before) * FX, rel=1e-9, abs=1e-6)
        assert r.buy_risk_krw >= 0.0


def test_pretrade_stop_basis_must_belong_to_the_held_position():
    book = [held_aaa(10, 150.0), holding("BBB", value=1_500_000.0)]
    with pytest.raises(ValueError, match="not held"):
        pre(book, None, symbol="CCC", stop_basis=basis(10, 100.0, 150.0, 150.0))
    with pytest.raises(ValueError, match="differs from the held quantity"):
        pre(book, None, stop_basis=basis(11, 100.0, 150.0, 150.0))
    with pytest.raises(ValueError, match="StopBasis"):
        pre(book, None, stop_basis={"quantity": 10})
    for field, bad in (
        ("quantity", 0.0),
        ("avg_cost", -1.0),
        ("price", float("nan")),
        ("trailing_high", float("inf")),
        ("fx_krw", 0.0),
        ("trailing_drop_pct", 100.0),
        ("trailing_drop_pct", 0.0),
    ):
        args = {
            "quantity": 10.0,
            "avg_cost": 100.0,
            "price": 150.0,
            "trailing_high": 150.0,
            "trailing_drop_pct": 20.0,
            "fx_krw": FX,
        }
        args[field] = bad
        with pytest.raises(ValueError, match=field):
            coach.StopBasis(**args)


def test_pretrade_new_risk_fields_default_for_results_built_by_hand():
    r = pre(two_stocks(), 600.0, symbol="CCC", buy_krw=50.0)
    assert (r.buy_risk_basis, r.below_stop_before) == ("new_lot", False)
    assert (r.stop_price_before, r.stop_price_after) == (None, None)
    assert_no_nan(r)


# --- V-4: effect words per line --------------------------------------------------------------


def test_pretrade_effect_words_name_the_figure_of_each_line():
    codes_ = ("position_cap", "crypto_cap", "class_drift", "total_risk", "cash")
    for code in codes_:
        for effect in EFFECTS:
            words = coach.pretrade_effect_label_ko(code, effect)
            assert words and not any(w in words for w in BANNED_WORDS)
    for code in ("position_cap", "crypto_cap", "total_risk"):
        assert "커져요" in coach.pretrade_effect_label_ko(code, "worse")
        assert "작아져요" in coach.pretrade_effect_label_ko(code, "better")
        # A cap line never says "moves away from the standard" for a figure that grows
        # toward its cap (V-4).
        assert "멀어" not in coach.pretrade_effect_label_ko(code, "worse")
    assert "멀어져요" in coach.pretrade_effect_label_ko("class_drift", "worse")
    assert "가까워져요" in coach.pretrade_effect_label_ko("class_drift", "better")
    assert "현금보다 큰" in coach.pretrade_effect_label_ko("cash", "worse")
    generic = coach.PRETRADE_EFFECT_LABELS_KO["same"]
    assert coach.pretrade_effect_label_ko("other", "same") == generic
    with pytest.raises(ValueError, match="unknown effect"):
        coach.pretrade_effect_label_ko("cash", "bad")


# --- wording: one name per concept (plan L-7) -----------------------------------------------------

OLD_NAMES = (
    "봉",
    "%p",
    "손절가",
    "손절 기준",
    "손절 검토 가격",
    "종목 비중 상한",
    "손절 합산",
    "프로젝트 전략",
    "허용 낙폭",
    "시간가중",
    "자산군",
    "AM_",
    "정책 안",
    "정책 밖",
    "확인 불가",
    "이 매수 전부터 기준 밖이었고",
    # "사고 나면 / 사고 난 뒤" also reads as "after an accident" (사고): "사면 / 산 뒤"
    "사고 나",
    "사고 난",
    # ISSUE-100: no gap in "%포인트" on the easy screens, two values side by side instead
    "%포인트",
    "포인트 많아요",
    "포인트 적어요",
    "포인트 남았어요",
    "허용 ±",
)
# Verdict words the frontend keeps out of every status sentence (`lib/pretrade.ts` rule).
VERDICT_WORDS = ("좋아요", "괜찮", "하세요", "마세요")


def module_sentences() -> str:
    """Every Korean constant of the module: strings, dict values and nested dict values."""
    parts: list[str] = []
    for name in dir(coach):
        if not name.endswith("_KO"):
            continue
        value = getattr(coach, name)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, dict):
            for v in value.values():
                parts.extend(v.values() if isinstance(v, dict) else [v])
    return " ".join(parts)


def test_every_coach_sentence_uses_one_name_per_concept():
    from app.learn.model import BANNED_PATTERN

    book = [held_aaa(10, 150.0), holding("XXX", "crypto", value=900_000.0, currency="KRW")]
    results = [
        pre(book, None, buy_krw=750_000.0, total_risk_pct_equity=9.0, policy=policy()),
        pre(book, 10.0, buy_krw=750_000.0, stop_basis=basis(10, 100.0, 150.0, 150.0)),
        pre(book, None, symbol="CCC", buy_krw=2_000_000.0, total_risk_pct_equity=None),
        pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap),
        pre(mixed_book(), 200.0, buy_krw=100.4),
    ]
    text = module_sentences()
    for r in results:
        text += " ".join(f"{c.label_ko} {c.detail_ko}" for c in r.checks)
        text += " ".join(r.caveats) + r.headline_ko
    found = violations(
        policy(drawdown_tolerance_pct=10.0, max_total_risk_pct=5.0),
        weights([holding("A", value=600.0), holding("X", "crypto", value=400.0)], None),
        exposure([holding("A", value=600.0), holding("X", "crypto", value=400.0)], None),
        None,
        9.0,
        CashRecord(krw=100.0, as_of=TODAY - timedelta(days=40)),
        TODAY,
        True,
        RiskLimits(max_position_weight=0.20),
    )
    text += " ".join(text_of(v) for v in found)
    text += " ".join(policy(drawdown_tolerance_pct=30.0).notes())
    for word in OLD_NAMES:
        assert word not in text, word
    for word in BANNED_WORDS + VERDICT_WORDS:
        assert word not in text, word
    assert BANNED_PATTERN.search(text) is None, BANNED_PATTERN.search(text)
    assert coach.PRETRADE_STATUS_LABELS_KO == {
        "ok": "기준 안",
        "warn": "기준 가까움",
        "over": "기준 넘음",
        "unknown": "확인 못 함",
    }
    assert coach.PRETRADE_LABELS_KO["position_cap"] == "한 종목 최대 비중"


# --- price facts ("이 종목을 지금 알기") -------------------------------------------------

FACTS_TODAY = date(2026, 10, 16)


def day_rows(values, end: date = FACTS_TODAY) -> list[tuple[date, float]]:
    """One row per calendar day, the last on `end`."""
    n = len(values)
    return [(end - timedelta(days=n - 1 - i), float(v)) for i, v in enumerate(values)]


def facts(rows, amount=1_000_000.0, **kwargs):
    kwargs.setdefault("today", FACTS_TODAY)
    return coach.price_facts(rows, amount, **kwargs)


def test_price_facts_hand_computed_short_series():
    rows = day_rows([100, 120, 150, 90, 60, 75, 80, 84, 90, 99])
    f = facts(rows, lookback=5)
    assert f.usable and f.reason_ko is None and f.rows == 10 and f.full_year is False
    assert (f.first_date, f.as_of) == (FACTS_TODAY - timedelta(days=9), FACTS_TODAY)
    assert f.last_close_krw == 99.0 and f.change_rows == 5
    assert f.change_pct == pytest.approx((99 / 60 - 1) * 100)  # 5 rows back: 60
    assert (f.high_52w_krw, f.high_52w_date) == (150.0, FACTS_TODAY - timedelta(days=7))
    assert f.below_high_pct == pytest.approx(34.0)  # 1 − 99 / 150
    assert f.worst_drop_pct == pytest.approx(60.0)  # 150 → 60
    assert f.worst_drop_peak_date == FACTS_TODAY - timedelta(days=7)
    assert f.worst_drop_trough_date == FACTS_TODAY - timedelta(days=5)
    assert f.worst_value_krw == pytest.approx(400_000.0)
    assert f.chasing is True  # the same 65.0% the first sentence shows, above 15%
    assert f.sentences_ko[0] == "최근 5거래일 동안 65.0% 올랐어요"
    assert f.sentences_ko[1] == "시세가 있는 기간 중 가장 높았던 값보다 34.0% 아래예요(종가 기준)"
    assert f.sentences_ko[2] == (
        "시세가 있는 기간 중 가장 크게 내린 구간에서는 100만원이 40만원까지 줄었어요"
        "(고점 대비 60.0% 하락)"
    )
    # Won closes only: the term is named, but the habit's basis is not claimed (F3).
    assert f.price_basis == "krw"
    assert f.sentences_ko[3] == (
        "5거래일 동안 15% 넘게 오른 직후에 사는 것을 '급등 뒤 매수'라고 불러요"
    )
    assert f.caveats_ko == (
        coach.PRICE_FACTS_PARTIAL_KO.format(first=(FACTS_TODAY - timedelta(days=9)).isoformat()),
        coach.PRICE_FACTS_CAVEAT_KO,
    )
    # Row order does not matter.
    assert facts(list(reversed(rows)), lookback=5) == f


def test_price_facts_names_a_coins_count_in_calendar_days():
    rows = day_rows([100, 120, 150, 90, 60, 75, 80, 84, 90, 99])
    coin = facts(rows, lookback=5, day_unit=coach.day_unit_ko("crypto"))
    assert coin.sentences_ko[0] == "최근 5일 동안 65.0% 올랐어요"
    term = "5일 동안 15% 넘게 오른 직후에 사는 것을 '급등 뒤 매수'라고 불러요"
    assert coin.sentences_ko[3] == term
    assert not any("거래일" in s for s in coin.sentences_ko)
    # only the unit changes: every figure is the stock wording's
    stock = facts(rows, lookback=5)
    assert coin.change_pct == stock.change_pct and coin.worst_value_krw == stock.worst_value_krw
    assert coach.change_sentence_ko(0.0, 20, day_unit="일") == "최근 20일 동안 거의 그대로였어요"
    for bad in ("봉", "days", ""):
        with pytest.raises(ValueError, match="day_unit"):
            facts(rows, lookback=5, day_unit=bad)
        with pytest.raises(ValueError, match="day_unit"):
            coach.chasing_sentence_ko(15.0, 20, day_unit=bad)


def test_price_facts_measures_the_price_on_the_trade_currency_like_the_habit_check():
    # Verifier F3: a USD stock up 14% over 20 closes while the rate rose 1.5%. In won that is
    # 1.14 × 1.015 − 1 = 15.71% (> 15%) but the habit check (trade-currency closes) sees
    # 14% and flags nothing, so the card must not name "급등 뒤 매수".
    usd = [100.0] * 30 + [114.0]
    rate = [1400.0] * 30 + [1400.0 * 1.015]
    won = [p * r for p, r in zip(usd, rate, strict=True)]
    mixed = facts(day_rows(won), closes_trade=day_rows(usd))
    assert mixed.price_basis == "trade"
    assert mixed.change_pct == pytest.approx(14.0) and mixed.chasing is False
    assert mixed.sentences_ko[0] == "최근 20거래일 동안 14.0% 올랐어요"
    assert len(mixed.sentences_ko) == 3  # no "급등 뒤 매수" sentence
    assert coach.PRICE_FACTS_BASIS_KO in mixed.caveats_ko
    assert mixed.caveats_ko[-1] == coach.PRICE_FACTS_CAVEAT_KO
    # won amounts stay in won: the last close and the high's won close
    assert mixed.last_close_krw == pytest.approx(114.0 * 1400.0 * 1.015)
    assert mixed.high_52w_date == FACTS_TODAY and mixed.high_52w_krw == pytest.approx(won[-1])
    won_only = facts(day_rows(won))
    assert won_only.chasing is True and won_only.change_pct == pytest.approx(15.71)
    # A real run-up on the trade currency is named, and then the habit's basis is claimed.
    rise = [100.0] * 30 + [116.0]
    up = facts(day_rows([p * 1400.0 for p in rise]), closes_trade=day_rows(rise))
    assert up.chasing is True and up.sentences_ko[3] == (
        "20거래일 동안 15% 넘게 오른 직후에 사는 것을 '급등 뒤 매수'라고 불러요. "
        "습관 점검도 같은 기준을 써요"
    )
    # The worst drop is what the typed won amount went through: the won series.
    usd_flat = [100.0] * 40
    won_dip = [140_000.0] * 20 + [126_000.0] + [140_000.0] * 19  # the rate fell 10% one day
    dip = facts(day_rows(won_dip), closes_trade=day_rows(usd_flat))
    assert dip.worst_drop_pct == pytest.approx(10.0) and dip.below_high_pct == 0.0
    assert dip.worst_value_krw == pytest.approx(900_000.0)
    with pytest.raises(ValueError, match="closes_trade"):
        facts(day_rows(won), closes_trade=[(FACTS_TODAY, -1.0)])
    # An explicit flag wins over the inference; anything but a bool is refused.
    told = facts(day_rows(won), closes_trade=day_rows(usd), fx_converted=True)
    assert told.price_basis == "trade" and coach.PRICE_FACTS_BASIS_KO in told.caveats_ko
    with pytest.raises(ValueError, match="fx_converted"):
        facts(day_rows(won), closes_trade=day_rows(usd), fx_converted=1)


def test_price_facts_for_a_krw_coin_never_mentions_a_rate():
    # A coin traded in won: the habit check's series is the won series itself, so the same
    # rows go in twice. No rate was used, so "그날 환율로 바꾼 값" would be false.
    krw = day_rows([50_000_000.0] * 30 + [58_000_000.0])  # +16%
    for f in (
        facts(krw, closes_trade=krw),
        facts(krw, closes_trade=list(reversed(krw))),  # same rows in another order
        facts(krw, closes_trade=krw, fx_converted=False),
    ):
        assert f.price_basis == "krw" and coach.PRICE_FACTS_BASIS_KO not in f.caveats_ko
        assert not any("환율" in c for c in f.caveats_ko + f.sentences_ko)
        # still the habit's own basis, so the term sentence says so
        assert f.chasing and f.sentences_ko[3].endswith("습관 점검도 같은 기준을 써요")
    # told it is the same series even if the numbers differ a hair: no rate sentence
    nudged = [(d, c * (1 + 1e-12)) for d, c in krw]
    assert facts(krw, closes_trade=nudged, fx_converted=False).price_basis == "krw"


def test_pretrade_and_rebalance_headlines_do_not_claim_a_chosen_standard():
    # Someone who never picked a standard is checked on the default one.
    for text in (coach.PRETRADE_HEADLINE_KO, coach.REBALANCE_HEADLINE_KO):
        assert "내 기준" not in text and text.startswith("점검 기준과 ")
        assert "예측이 아니고, 주문은 내지 않습니다." in text
        assert "사고" not in text  # "사고 난 뒤" also reads as "after an accident"
    assert coach.PRETRADE_HEADLINE_KO == (
        "점검 기준과 산 뒤 모습의 차이예요. 예측이 아니고, 주문은 내지 않습니다."
    )
    r = pre([held_aaa(10, 150.0), holding("BBB", value=1_500_000.0)], None, buy_krw=750_000.0)
    assert r.headline_ko == coach.PRETRADE_HEADLINE_KO


def test_price_facts_one_year_window_excludes_older_rows():
    # 400 days: 35 old days at 500 (outside the window) and 365 days at 100 with one dip to
    # 80. The 52-week high is 100, not 500, and the worst drop is 20%, not 84%.
    values = [500.0] * 35 + [100.0] * 365
    values[35 + 200] = 80.0
    rows = day_rows(values)
    f = facts(rows)
    assert f.rows == 365 and f.full_year is True and f.first_date == FACTS_TODAY - timedelta(364)
    assert f.high_52w_krw == 100.0 and f.below_high_pct == 0.0
    assert f.worst_drop_pct == pytest.approx(20.0) and f.worst_value_krw == pytest.approx(800_000)
    assert f.change_pct == 0.0 and f.chasing is False
    assert f.sentences_ko == (
        "최근 20거래일 동안 거의 그대로였어요",
        "지금 값이 지난 1년 중 가장 높아요(종가 기준)",
        "지난 1년 중 가장 크게 내린 구간에서는 100만원이 80만원까지 줄었어요(고점 대비 20.0% 하락)",
    )
    assert f.caveats_ko == (coach.PRICE_FACTS_CAVEAT_KO,)
    # The row exactly 365 days back is outside; one day later is inside.
    edge = facts(day_rows([100.0] * 366))
    assert edge.rows == 365 and edge.full_year is True


def test_price_facts_steady_rise_has_no_drop_and_falls_read_as_falls():
    up = facts(day_rows([100.0 + i for i in range(40)]))
    assert up.worst_drop_pct == 0.0 and up.worst_drop_peak_date is None
    assert up.worst_value_krw == 1_000_000.0
    assert up.sentences_ko[2] == "시세가 있는 기간 동안 고점보다 내려간 적이 없어요(종가 기준)"
    down = facts(day_rows([200.0 - i for i in range(40)]))
    assert down.change_pct < 0 and down.sentences_ko[0].endswith("내렸어요")
    assert down.chasing is False


def test_price_facts_chasing_uses_the_coach_thresholds_and_their_boundary():
    import inspect

    sig = inspect.signature(coach.chasing_buys).parameters
    assert sig["lookback"].default == coach.CHASING_LOOKBACK == 20
    assert sig["threshold_pct"].default == coach.CHASING_THRESHOLD_PCT == 15.0
    sig = inspect.signature(coach.price_facts).parameters
    assert sig["lookback"].default == coach.CHASING_LOOKBACK
    assert sig["chasing_threshold_pct"].default == coach.CHASING_THRESHOLD_PCT
    base = [100.0] * 30
    at = facts(day_rows(base + [115.0]))  # exactly +15% over 20 rows: not above it
    assert at.change_pct == pytest.approx(15.0) and at.chasing is False
    assert at.sentences_ko[0] == "최근 20거래일 동안 15.0% 올랐어요" and len(at.sentences_ko) == 3
    above = facts(day_rows(base + [115.1]))
    assert above.chasing is True and len(above.sentences_ko) == 4
    assert above.sentences_ko[0] == "최근 20거래일 동안 15.1% 올랐어요"


def test_price_facts_card_never_shows_a_rise_above_the_threshold_without_the_flag():
    # The evaluator's case: +20% over 21 rows (a stock month) but under 15% over 20 rows
    # used to read "최근 1개월 동안 20.0% 올랐어요" with no "급등 뒤 매수". One window now.
    values = [100.0] * 30 + [105.0] + [110.0] * 19 + [120.0]
    assert values[-1] / values[-22] == pytest.approx(1.20)  # 21 rows back: +20%
    f = facts(day_rows(values))
    assert f.change_pct == pytest.approx((120 / 105 - 1) * 100) and f.chasing is False
    assert f.sentences_ko[0] == "최근 20거래일 동안 14.3% 올랐어요" and len(f.sentences_ko) == 3
    rng = np.random.default_rng(7)
    for _ in range(200):
        series = [float(x) for x in 100.0 * np.cumprod(1 + rng.normal(0, 0.03, 60))]
        g = facts(day_rows(series))
        assert g.chasing is (g.change_pct > coach.CHASING_THRESHOLD_PCT + 1e-9)
        assert g.chasing is (len(g.sentences_ko) == 4)
        # The card's flag is the habit check's flag for a buy at the last close.
        start = FACTS_TODAY - timedelta(days=len(series) - 1)
        buy = trade(1, "UP", "buy", FACTS_TODAY + timedelta(days=1), series[-1])
        flags, _ = chasing_buys([buy], {"UP": closes(series, start)})
        assert (len(flags) == 1) is g.chasing


def test_price_facts_too_few_rows_is_not_usable():
    f = facts(day_rows([100.0] * 20))  # 20 closes back needs 21 rows
    assert f.usable is False and f.reason_ko == coach.PRICE_FACTS_SHORT_KO.format(n=20, need=21)
    assert f.sentences_ko == () and f.change_pct is None and f.worst_value_krw is None
    assert f.rows == 20 and f.caveats_ko == (coach.PRICE_FACTS_CAVEAT_KO,)
    assert facts(day_rows([100.0] * 21)).usable is True
    empty = facts([])
    assert empty.usable is False and empty.rows == 0 and empty.as_of is None
    # Rows older than a year do not count towards the minimum.
    old = facts(day_rows([100.0] * 30, end=FACTS_TODAY - timedelta(days=400)))
    assert old.usable is False and old.rows == 0 and old.full_year is True


def test_price_facts_fail_closed():
    good = day_rows([100.0] * 30)
    for bad in (0.5, 0, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match="amount_krw"):
            facts(good, amount=bad)
    for bad_close in (0.0, -5.0, float("nan"), float("inf"), "x"):
        rows = list(good)
        rows[3] = (rows[3][0], bad_close)
        with pytest.raises(ValueError, match="close"):
            facts(rows)
    with pytest.raises(ValueError, match="after today"):
        facts(good + [(FACTS_TODAY + timedelta(days=1), 100.0)])
    with pytest.raises(ValueError, match="twice"):
        facts(good + [good[-1]])
    with pytest.raises(ValueError, match="pair"):
        facts(good + [(FACTS_TODAY,)])
    for bad_n in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="lookback"):
            facts(good, lookback=bad_n)
    with pytest.raises(TypeError):
        facts(good, periods_per_month=21)  # gone: one window for the whole card
    with pytest.raises(ValueError, match="chasing_threshold_pct"):
        facts(good, chasing_threshold_pct=-1.0)
    with pytest.raises(ValueError, match="today"):
        coach.price_facts(good, 1_000_000.0, today="2026-10-16")
    # Huge but finite closes still answer with finite figures.
    assert_no_nan(facts(day_rows([1e300] * 30)))


def test_price_facts_wording_says_facts_not_directions():
    from app.learn.model import BANNED_PATTERN

    cases = [
        facts(day_rows([100, 120, 150, 90, 60, 75, 80, 84, 90, 99]), 2_500_000, lookback=3),
        facts(day_rows([100.0] * 30 + [130.0])),
        facts(day_rows([200.0 - i for i in range(40)]), 55_000),
        facts(day_rows([100.0] * 10)),
    ]
    text = " ".join(" ".join(f.sentences_ko + f.caveats_ko + (f.reason_ko or "",)) for f in cases)
    assert BANNED_PATTERN.search(text) is None
    for word in VERDICT_WORDS + ("▲", "▼", "봉", "%p", "오를", "예상"):
        assert word not in text, word
    assert "과거는 미래를 보장하지 않습니다" in coach.PRICE_FACTS_CAVEAT_KO


@pytest.mark.parametrize(
    ("amount", "words"),
    [
        (0, "0원"),
        (8_500, "8,500원"),
        (10_000, "1만원"),
        (55_000, "5만 5,000원"),
        (550_000, "55만원"),
        (999_600, "100만원"),
        (1_000_000, "100만원"),
        (12_340_000, "1,234만원"),
        (100_000_000, "1억원"),
        (120_000_000, "1억 2,000만원"),
    ],
)
def test_won_ko_reads_amounts_the_way_people_say_them(amount, words):
    assert coach.won_ko(amount) == words


def test_won_ko_fails_closed():
    for bad in (-1, float("nan"), float("inf"), "x"):
        with pytest.raises(ValueError):
            coach.won_ko(bad)


# --- presets ("내 기준") ---------------------------------------------------------------------


def test_presets_are_three_with_plain_labels():
    assert coach.PRESET_NAMES == ("careful", "normal", "bold")
    assert set(coach.PRESETS) == set(coach.PRESET_NAMES) and coach.DEFAULT_PRESET == "normal"
    assert {n: p.label_ko for n, p in coach.PRESETS.items()} == {
        "careful": "조심스럽게",
        "normal": "보통",
        "bold": "과감하게",
    }
    for name, p in coach.PRESETS.items():
        assert p.name == name


def test_normal_preset_is_todays_defaults(clean_env):
    from app.strategy.rules import RuleSettings

    s = config()
    assert coach.preset_policy("normal", s) == Policy.from_config(s)
    assert coach.preset_rule_settings("normal", s) == RuleSettings.from_config(s)
    # The numbers written down for "normal" are the shipped defaults.
    assert coach.resolved_preset("normal", s) == coach.PRESETS["normal"]


def test_normal_preset_follows_settings_that_differ_from_the_shipped_defaults(clean_env):
    from app.strategy.rules import RuleSettings

    s = config(rules_cut_loss_pct="12", coach_max_total_risk_pct="6")
    normal = coach.resolved_preset("normal", s)
    assert normal.cut_loss_pct == 12.0 and normal.max_total_risk_pct == 6.0
    assert coach.PRESETS["normal"].cut_loss_pct == 15.0
    assert coach.preset_policy("normal", s) == Policy.from_config(s)
    assert coach.preset_rule_settings("normal", s) == RuleSettings.from_config(s)


def test_every_preset_passes_policy_and_rule_validation(clean_env):
    from app.strategy.rules import RuleSettings

    s = config()
    for name in coach.PRESET_NAMES:
        pol = coach.preset_policy(name, s)
        assert isinstance(pol, Policy)
        assert pol.target_stock_pct + pol.target_crypto_pct + pol.target_cash_pct == 100.0
        rules = coach.preset_rule_settings(name, s)
        assert isinstance(rules, RuleSettings)
        # No preset contradicts itself (a buy-more step under the stop line).
        assert rules.validate_notes() == (), name
        assert coach.matching_preset(pol, rules, s) == name


def test_presets_order_from_careful_to_bold(clean_env):
    s = config()
    careful, normal, bold = (coach.resolved_preset(n, s) for n in coach.PRESET_NAMES)
    for field in (
        "drawdown_tolerance_pct",
        "max_position_weight_pct",
        "max_crypto_weight_pct",
        "max_total_risk_pct",
        "target_crypto_pct",
        "cut_loss_pct",
        "trailing_drop_pct",
        "max_risk_pct",
        "crypto_cut_loss_pct",
        "crypto_trailing_drop_pct",
    ):
        a, b, c = (getattr(p, field) for p in (careful, normal, bold))
        assert a <= b <= c, field
        assert a < c, field  # bold's drawdown equals normal's (the 20% limit), above careful
    # The symbol cap never widens past the risk layer's: the policy can only narrow it.
    assert bold.max_position_weight_pct <= float(s.risk_max_position_weight) * 100
    # No choice the app offers trips the app's own safety limit (verifier F6): bold stops
    # at the 20% drawdown limit, so it never shows "이 앱의 기본 안전 한도(20%)보다 커요".
    limit = float(s.risk_max_drawdown) * 100
    for name in coach.PRESET_NAMES:
        p = coach.resolved_preset(name, s)
        assert p.drawdown_tolerance_pct <= limit, name
        assert not any("안전 한도" in n for n in coach.preset_policy(name, s).notes()), name
    assert bold.drawdown_tolerance_pct == 20.0 == normal.drawdown_tolerance_pct
    assert "20%까지" in coach.PRESETS["bold"].blurb_ko


def test_preset_keeps_goal_contribution_cash_target_and_symbol_rules(clean_env):
    from app.strategy.rules import RuleSettings, SymbolRule

    s = config()
    current = Policy(
        goal_krw=100_000_000.0,
        goal_date=date(2030, 1, 1),
        monthly_contribution_krw=500_000.0,
        target_stock_pct=60.0,
        target_crypto_pct=20.0,
        target_cash_pct=20.0,
    )
    careful = coach.preset_policy("careful", s, current)
    assert (careful.goal_krw, careful.goal_date, careful.monthly_contribution_krw) == (
        100_000_000.0,
        date(2030, 1, 1),
        500_000.0,
    )
    assert (careful.target_stock_pct, careful.target_crypto_pct, careful.target_cash_pct) == (
        72.0,
        8.0,
        20.0,
    )
    bold = coach.preset_policy("bold", s, current)
    bold_classes = (bold.target_stock_pct, bold.target_crypto_pct, bold.target_cash_pct)
    assert bold_classes == (56.0, 24.0, 20.0)
    # Little is left beside the cash: still shared 70:30, never all of it coins.
    mostly_cash = Policy(target_stock_pct=0.0, target_crypto_pct=5.0, target_cash_pct=95.0)
    squeezed = coach.preset_policy("bold", s, mostly_cash)
    assert (squeezed.target_stock_pct, squeezed.target_crypto_pct) == (3.5, 1.5)

    rules = RuleSettings(ma_long=100, targets={"AAA": SymbolRule(cut_loss_pct=12.0)})
    after = coach.preset_rule_settings("careful", s, rules)
    assert after.ma_long == 100 and after.targets == {"AAA": SymbolRule(cut_loss_pct=12.0)}
    assert (after.cut_loss_pct, after.trailing_drop_pct, after.add_max_steps) == (10.0, 15.0, 1)
    assert after.crypto.cut_loss_pct == 20.0 and after.target_weight_gap_pt == 5.0
    # A number changed by hand afterwards is no preset any more.
    assert coach.matching_preset(careful, after, s) == "careful"
    assert coach.matching_preset(replace_policy(careful, max_total_risk_pct=6.0), after, s) is None


def test_a_preset_shares_what_the_cash_target_leaves_in_its_own_proportion(clean_env):
    """ISSUE-139: coins first gave "과감하게" 5/30/65 with 65% cash and no stocks from 70%."""
    from decimal import Decimal

    s = config()

    def split(name, cash, settings=s):
        rest = round(100.0 - cash, 10)
        current = Policy(target_stock_pct=rest, target_crypto_pct=0.0, target_cash_pct=cash)
        p = coach.preset_policy(name, settings, current)
        assert p.target_cash_pct == cash and p.target_crypto_pct <= p.max_crypto_weight_pct
        assert coach.matching_preset(p, coach.preset_rule_settings(name, settings), settings) == (
            name
        )
        return p.target_stock_pct, p.target_crypto_pct

    coin = {"careful": 10.0, "normal": 20.0, "bold": 30.0}
    for name, share in coin.items():
        assert split(name, 0.0) == (100.0 - share, share)  # without a cash target, as before
        assert split(name, 100.0) == (0.0, 0.0)
        for tenths in range(1, 1000):
            cash = tenths / 10
            stock, crypto = split(name, cash)
            assert stock > 0 and crypto > 0, (name, cash)
            assert crypto == pytest.approx((100 - cash) * share / 100, abs=0.0501)
            # What is stored (the decimal text of each) adds up to exactly 100.
            assert sum(Decimal(str(x)) for x in (stock, crypto, cash)) == 100, (name, cash)
    assert split("normal", 10.0) == (72.0, 18.0)
    assert split("bold", 65.0) == (24.5, 10.5)
    # Settings whose own split leaves cash: "normal" is that split, and keeps its proportion
    # (60:30 here) with another cash target, inside the coin cap of 30.
    other = config(strategy_budget_stock="0.6", strategy_budget_crypto="0.3")
    assert coach.preset_policy("normal", other) == Policy.from_config(other)
    assert split("normal", 55.0, other) == (30.0, 15.0)
    assert split("normal", 0.0, other) == (70.0, 30.0)


def replace_policy(p: Policy, **kwargs) -> Policy:
    from dataclasses import replace

    return replace(p, **kwargs)


def test_preset_clamps_the_symbol_cap_to_the_risk_layer(clean_env):
    s = config(risk_max_position_weight="0.15")
    assert coach.resolved_preset("bold", s).max_position_weight_pct == 15.0
    assert coach.resolved_preset("normal", s).max_position_weight_pct == 15.0
    assert coach.resolved_preset("careful", s).max_position_weight_pct == 10.0
    assert "최대 15%" in coach.preset_summary_ko("bold", s)


def test_preset_rule_overrides_use_the_rule_settings_field_names(clean_env):
    from dataclasses import fields as dc_fields

    from app.strategy.rules import AssetClassRule, RuleSettings

    over = coach.preset_rule_overrides("bold", config())
    assert set(over) == {"global", "crypto"}
    assert set(over["global"]) <= {f.name for f in dc_fields(RuleSettings)}
    assert set(over["crypto"]) == {f.name for f in dc_fields(AssetClassRule)}
    assert over["global"]["target_weight_gap_pt"] == coach.PRESETS["bold"].rebalance_band_pt


def test_preset_summaries_are_one_plain_line_in_won(clean_env):
    from app.learn.model import BANNED_PATTERN

    s = config()
    assert coach.preset_summary_ko("normal", s) == (
        "한 종목은 전체의 최대 20%, 산 값보다 15% 내리거나(100만원어치가 85만원) "
        "최근 고점보다 20% 내리면 다시 생각해 보기"
    )
    assert "10% 내리거나(100만원어치가 90만원) 최근 고점보다 15% 내리면" in (
        coach.preset_summary_ko("careful", s)
    )
    assert coach.preset_crypto_summary_ko("normal", s) == (
        "코인은 합쳐서 전체의 최대 30%, 산 값보다 25% 내리거나 최근 고점보다 30% 내리면 "
        "다시 생각해 보기"
    )
    text = " ".join(
        coach.preset_summary_ko(n, s) + coach.preset_crypto_summary_ko(n, s) + p.blurb_ko
        for n, p in coach.PRESETS.items()
    )
    assert BANNED_PATTERN.search(text) is None
    for word in VERDICT_WORDS + OLD_NAMES:
        assert word not in text, word


def test_unknown_preset_is_refused(clean_env):
    s = config()
    for fn in (coach.resolved_preset, coach.preset_policy, coach.preset_summary_ko):
        with refused_input("preset", match="조심스럽게·보통·과감하게"):
            fn("wild", s)


# --- ISSUE-073: "이미 손절선 아래" only in a loss, as the rule check says it ---------------------


def test_pretrade_held_symbol_under_its_stop_in_a_loss_warns_with_its_own_line():
    # AAA 10 units at average 150, price 110, high 150, cut 15, trail 20: stops 127.5 and
    # 120, so 127.5 binds and 110 is under it while in a loss: "손절선 아래" for the rule
    # check too. Buying 550,000 won = 5 units at 110 moves the average to 2,050 / 15 = 136.67,
    # its stop to 116.17, so the trailing 120 binds: still above 110, the added loss is 0 and
    # no won figure is given.
    book = [held_aaa(10, 110.0), holding("BBB", value=1_000_000.0)]
    stop = basis(10, 150.0, 110.0, 150.0)
    r = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=1.0,
        cap_pct_of=no_cap,
        stop_basis=stop,
    )
    assert r.below_stop_before is True and r.buy_risk_basis == "rule_check"
    assert r.buy_risk_krw is None
    assert r.stop_price_before == pytest.approx(127.5)
    assert r.stop_price_after == pytest.approx(120.0)
    assert 2050.0 / 15 * 0.85 < 120.0
    risk = item(r, "total_risk")
    # ISSUE-097: with a held symbol under its stop the total leaves it out: never "ok".
    # Nothing compared, so no direction either (eval-097).
    assert (risk.status, risk.status_before, risk.effect) == ("unknown", "unknown", "unknown")
    assert risk.value is None
    assert risk.effect != "better"  # never "이 매수로 손절선 손실 비율이 작아져요" here
    assert risk.detail_ko.startswith(
        coach.PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=1) + ". " + coach.PRETRADE_RISK_REST_KO
    )
    assert risk.detail_ko.endswith(coach.PRETRADE_RISK_NOT_COUNTED_KO)
    assert coach.PRETRADE_RISK_OFF_HIGH_KO not in risk.detail_ko
    line = item(r, "below_stop")
    order = [c.code for c in r.checks]
    assert order.index("below_stop") == order.index("total_risk") + 1
    # ISSUE-097: under the stop line is "기준 넘음", never "기준 가까움".
    assert (line.status, line.status_before, line.effect) == ("over", "over", "worse")
    assert line.label_ko == "이미 손절선 아래"
    assert line.detail_ko == coach.PRETRADE_RISK_BELOW_STOP_KO.format(
        price="110,000원", stop="127,500원", basis="평균단가 기준"
    )
    assert (line.value, line.limit, line.subject) == (None, None, "AAA")
    assert coach.pretrade_effect_label_ko("below_stop", "worse") == (
        "손절선 아래에서 더 사는 매수예요"
    )
    assert r.status_from_buy == "over"
    # The same flag as the rule check for this position.
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate

    frame = pd.DataFrame({"date": [date(2026, 1, 2), date(2026, 1, 5)], "close": [150.0, 110.0]})
    rules = RuleSettings(cut_loss_pct=15.0, trailing_drop_pct=20.0)

    def rule_flag(avg: float) -> bool:
        p = PositionView("AAA", "stock", 10, avg, 110.0, 10.0)
        return evaluate(p, frame, rules, LimitState()).below_stop

    assert rule_flag(150.0) is True
    assert rule_flag(100.0) is False
    profit = basis(10, 100.0, 110.0, 150.0)
    in_profit = pre(book, None, buy_krw=550_000.0, cap_pct_of=no_cap, stop_basis=profit)
    assert in_profit.below_stop_before is rule_flag(100.0)
    assert_no_nan(r)


# --- ISSUE-075: a coin's daily closes are "일", never "거래일" ------------------------------------


def test_new_symbol_trail_note_uses_the_day_unit_of_the_asset_class():
    stock = coach.pretrade_new_symbol_trail_ko(60, "20", "stock")
    crypto = coach.pretrade_new_symbol_trail_ko(60, "25", "crypto")
    assert "산 날 이전을 포함한 최근 60거래일 고점" in stock and "20%" in stock
    assert "산 날 이전을 포함한 최근 60일 고점" in crypto and "25%" in crypto
    assert "거래일" not in crypto
    # The stock-only alias is gone: the unit is always filled by asset class.
    assert not hasattr(coach, "PRETRADE_NEW_SYMBOL_TRAIL_KO")
    assert "{unit}" in coach.PRETRADE_NEW_SYMBOL_TRAIL_UNIT_KO
    for bad_class in ("bond", "", "Crypto"):
        with pytest.raises(ValueError):
            coach.pretrade_new_symbol_trail_ko(60, "20", bad_class)
    for bad_days in (0, -1, 2.5, True):
        with pytest.raises(ValueError):
            coach.pretrade_new_symbol_trail_ko(bad_days, "20", "stock")  # type: ignore[arg-type]
    for word in BANNED_WORDS + VERDICT_WORDS:
        assert word not in crypto


def test_no_coin_reachable_coach_string_hardcodes_trading_days():
    # Every `*_KO` constant that names a count of daily closes takes the unit from
    # `day_unit_ko`; only the unit table itself says "거래일" literally.
    allowed = {"DAY_UNIT_KO"}
    for name in dir(coach):
        if not name.endswith("_KO") or name in allowed:
            continue
        value = getattr(coach, name)
        texts = [value] if isinstance(value, str) else []
        if isinstance(value, dict):
            for v in value.values():
                texts.extend(v.values() if isinstance(v, dict) else [v])
        for t in texts:
            assert "거래일" not in str(t), name


# --- ISSUE-074: the renamed rule labels never come back -----------------------------------------

RETIRED_RULE_NAMES = re.compile(r"손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토")


def test_coach_and_rule_strings_never_use_the_retired_rule_names():
    import ast
    import inspect

    from app.strategy import rules as rules_module

    for module in (coach, rules_module):
        # Every Korean constant and label table of the module.
        for name in dir(module):
            if not (name.endswith("_KO") or "LABEL" in name):
                continue
            value = getattr(module, name)
            stack = [value]
            while stack:
                v = stack.pop()
                if isinstance(v, str):
                    assert not RETIRED_RULE_NAMES.search(v), (module.__name__, name, v)
                elif isinstance(v, dict):
                    stack.extend(v.values())
                elif isinstance(v, (tuple, list, frozenset, set)):
                    stack.extend(v)
        # And every string literal in the source (`label_ko=...` arguments, f-strings,
        # docstrings), so a label built inline cannot bring an old name back either.
        tree = ast.parse(inspect.getsource(module))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not RETIRED_RULE_NAMES.search(node.value), (module.__name__, node.value)


# --- class lines outside their band: the chip and the sentence agree -----------------------


def test_pretrade_class_outside_before_and_unchanged_or_nearer_is_over_not_near():
    """A class outside its band before the buy that the buy leaves outside reads "기준 넘음"
    beside "사기 전부터 기준 밖…", never "기준 가까움" (the screen draws the chip from
    `status`). Same: a coin buy leaves stocks at 60 against 70. Nearer: a stock buy of 30
    from cash takes stocks 60 → 63 and cash 20 → 17 (targets 70 / 10, band ±5)."""
    labels = coach.PRETRADE_STATUS_LABELS_KO
    same = pre(
        mixed_book(),
        200.0,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        buy_krw=100.0,
        cap_pct_of=no_cap,
    )
    nearer = pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap)
    cases = [
        (item(same, "class_drift", "stock"), "same", coach.PRETRADE_ALREADY_OUT_KO),
        (item(nearer, "class_drift", "stock"), "better", coach.PRETRADE_ALREADY_OUT_BETTER_KO),
        (item(nearer, "class_drift", "cash"), "better", coach.PRETRADE_ALREADY_OUT_BETTER_KO),
    ]
    for line, effect, tail in cases:
        assert (line.status, line.status_before, line.effect) == ("over", "over", effect)
        assert labels[line.status] == "기준 넘음"
        assert line.detail_ko.endswith(tail) and "사기 전부터 기준 밖" in line.detail_ko
    # Neither buy makes those lines worse: they are "outside already", not "from the buy".
    assert (same.already_outside, nearer.already_outside) == (1, 2)
    assert nearer.status_from_buy == "ok"


def test_pretrade_class_lines_are_never_warn_and_outside_words_mean_over():
    """Over many buys and books: a `class_drift` line is "ok" or "over" (or "unknown"), and
    a line whose words say it is outside the band is "over"."""
    books = [mixed_book(), two_stocks(), [holding("XXX", "crypto", value=500.0, currency="KRW")]]
    seen_better_outside = 0
    for book in books:
        for cash in (None, 0.0, 50.0, 200.0, 1_000.0):
            for buy in (1.0, 30.0, 100.0, 180.0, 400.0, 2_000.0):
                for cls, cur, sym in (("stock", "USD", "AAA"), ("crypto", "KRW", "XXX")):
                    if any(h.symbol == sym and h.asset_class != cls for h in book):
                        continue
                    r = pre(
                        book,
                        cash,
                        symbol=sym,
                        asset_class=cls,
                        currency=cur,
                        buy_krw=buy,
                        cap_pct_of=no_cap,
                    )
                    for line in (c for c in r.checks if c.code == "class_drift"):
                        assert line.status != "warn", line
                        if "기준 밖" in line.detail_ko or "허용 범위를 벗어나요" in line.detail_ko:
                            assert line.status == "over", line
                        if line.status == "over" and line.effect == "better":
                            seen_better_outside += 1
    assert seen_better_outside > 0  # the case the chip used to read "기준 가까움"


def test_drift_words_name_the_gap_without_a_hyphen():
    # Two values side by side, no gap in "%포인트" (ISSUE-100).
    assert coach.drift_pt_ko(-11.94, 70.0) == "58.1%로 목표 70.0%보다 적어요"
    assert coach.drift_pt_ko(7.0, 20.0) == "27.0%로 목표 20.0%보다 많아요"
    # Rounds to zero: no "−0.0", no direction; "같아요" only when it really is (ISSUE-082).
    assert coach.drift_pt_ko(-0.04, 70.0) == "목표 70.0%와 거의 같아요"
    assert coach.drift_pt_ko(0.0, 10.0) == "목표 10.0%와 같아요"


def test_class_sentences_never_put_an_ascii_hyphen_before_a_number():
    hyphen_number = re.compile(r"(?<![A-Za-z0-9])-\d")
    book = [holding("A", value=600.0), holding("X", "crypto", value=400.0)]
    found = violations(
        policy(**POLICY_70_20_10),
        weights(book, None),
        exposure(book, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    drift = [v for v in found if v.code == "class_drift"]
    assert drift, [v.code for v in found]
    for v in drift:
        assert hyphen_number.search(v.detail) is None, v.detail
        assert "보다 적어요" in v.detail or "보다 많아요" in v.detail, v.detail
        assert "포인트" not in v.detail, v.detail
    r = pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap)
    for c in r.checks:
        assert hyphen_number.search(c.detail_ko) is None, c.detail_ko


def test_rule_detail_signs_use_the_unicode_minus():
    from app.strategy import rules as rules_module

    assert rules_module.signed_ko(-12.34) == "−12.3"
    assert rules_module.signed_ko(3.21) == "+3.2"
    assert rules_module.signed_ko(-0.04) == "0.0"
    assert "-" not in rules_module.signed_ko(-5.0)


# --- the drift words never read against the band verdict (ISSUE-082) ------------------------

DRIFT_WORDS = re.compile(
    r"(?:(?P<now>\d+(?:\.\d+)?)%로 )?목표 (?P<t>\d+(?:\.\d+)?)%(?:(?P<eq>와 같아요)|"
    r"(?P<near>와 거의 같아요)|보다 (?:(?P<bit>조금) |(?P<past>\d+(?:\.\d+)?)% 넘게 )?"
    r"(?P<dir>많아요|적어요))"
)


def shown_gap(m) -> Decimal | None:
    """The gap a reader works out from the two printed weights (ISSUE-100), or None when
    the words print no weight."""
    if m["now"] is None:
        return None
    return abs(Decimal(m["now"]) - Decimal(m["t"]))


def drift_words_agree(text: str, drift: float, band: float, inside: bool) -> bool:
    """Whether the drift words in `text` read the way the verdict `inside` says, against the
    band rule printed beside them ("목표와 N%까지 차이는 기준 안이에요"): "같아요" only inside
    and within PCT_TOL; two printed weights whose difference is at or under the band only
    inside, above it (or "N% 넘게", "조금") only outside; the direction word follows the
    sign; the printed difference is the real gap to its rounding."""
    m = DRIFT_WORDS.search(text)
    assert m, text
    assert coach.band_rule_ko(band) in text, text
    shown = float(coach.band_pt_ko(band))
    if m["eq"]:
        return inside and abs(drift) <= coach.PCT_TOL
    if m["near"]:
        return inside and abs(drift) < 0.05
    direction = (m["dir"] == "많아요") == (drift > 0)
    if m["bit"]:
        return direction and not inside and shown == 0.0
    if m["past"]:
        n = float(m["past"])
        return direction and not inside and n == shown and abs(drift) > shown
    n = shown_gap(m)
    assert n is not None, text
    return direction and (float(n) <= shown) == inside and abs(float(n) - abs(drift)) <= 0.05 + 1e-9


def test_drift_words_agree_with_the_band_verdict_at_the_edges():
    words = coach.drift_pt_ko
    # A band of 0 (the API takes it): "같아요" within PCT_TOL only, else the gap or "조금".
    assert words(0.0, 80.0, 0.0) == "목표 80.0%와 같아요"
    assert words(5e-10, 80.0, 0.0) == "목표 80.0%와 같아요"
    assert words(1e-6, 80.0, 0.0) == "목표 80.0%보다 조금 많아요"
    assert words(-1e-6, 20.0, 0.0) == "목표 20.0%보다 조금 적어요"
    assert words(0.008, 80.0, 0.0) == "80.01%로 목표 80.0%보다 많아요"
    assert words(-0.04, 20.0, 0.0) == "19.96%로 목표 20.0%보다 적어요"
    # Just over a band of 10: one more digit, else "N% 넘게".
    assert words(10.04, 70.0, 10.0) == "80.04%로 목표 70.0%보다 많아요"
    assert words(-10.004, 70.0, 10.0) == "목표 70.0%보다 10% 넘게 적어요"
    assert words(10 + 1e-6, 70.0, 10.0) == "목표 70.0%보다 10% 넘게 많아요"
    assert words(10.06, 70.0, 10.0) == "80.1%로 목표 70.0%보다 많아요"
    # Just inside it (within PCT_TOL counts as inside, as the verdict does).
    assert words(10 - 1e-6, 70.0, 10.0) == "80.0%로 목표 70.0%보다 많아요"
    assert words(10 + 5e-10, 70.0, 10.0) == "80.0%로 목표 70.0%보다 많아요"
    assert words(-9.96, 70.0, 10.0) == "60.0%로 목표 70.0%보다 적어요"
    # Inside, but one digit rounds past the band: two digits, else the band itself.
    assert words(2.5500000001, 70.0, 2.55) == "72.55%로 목표 70.0%보다 많아요"
    assert words(2.5550000005, 70.0, 2.555) == "72.555%로 목표 70.0%보다 많아요"
    # A target with more decimals than one is printed to the gap's decimals, so the two
    # printed numbers differ by exactly the printed gap.
    assert words(-10.04, 77.77, 10.0) == "67.73%로 목표 77.77%보다 적어요"
    assert words(-11.94, 77.7777, 5.0) == "65.9%로 목표 77.8%보다 적어요"
    # Inside, rounds to zero, not zero: "거의 같아요".
    assert words(0.03, 70.0, 5.0) == "목표 70.0%와 거의 같아요"
    # The caller's verdict wins over the default one (the violations list uses EPS).
    assert words(5e-10, 80.0, 0.0, inside=False) == "목표 80.0%보다 조금 많아요"
    # The band as printed beside the words.
    assert [coach.band_pt_ko(b) for b in (5.0, 2.5, 0.0, 1e-5, 99.5)] == [
        "5",
        "2.5",
        "0",
        "0.00001",
        "99.5",
    ]


def test_pretrade_band_zero_never_reads_equal_beside_an_outside_chip():
    """ISSUE-082: with a band of 0 a buy of 400 on 1,000,000 moves stocks 80.0 → 80.008, which
    is outside: the line used to say "목표 80.0%와 같아요 … 허용 범위를 벗어나요"."""
    book = [holding("AAA", value=800_000.0), holding("XXX", "crypto", value=200_000.0)]
    r = pre(book, None, policy=policy(rebalance_band_pt=0.0), buy_krw=400.0, cap_pct_of=no_cap)
    stock, crypto = item(r, "class_drift", "stock"), item(r, "class_drift", "crypto")
    for line in (stock, crypto):
        assert (line.status, line.status_before, line.effect) == ("over", "ok", "worse")
        assert "같아요" not in line.detail_ko, line.detail_ko
        assert line.detail_ko.endswith(coach.PRETRADE_PUSHED_OUT_KO)
    assert stock.detail_ko.startswith(
        "주식은 지금 80.0%, 사면 80.01%로 목표 80.0%보다 많아요. 목표와 같아야 기준 안이에요"
    )
    assert "사면 19.99%로 목표 20.0%보다 적어요. 목표와 같아야 기준 안이에요" in crypto.detail_ko
    # The violations list reads the same way, with the space before the bracket.
    after = [holding("AAA", value=800_100.0), holding("XXX", "crypto", value=199_900.0)]
    found = violations(
        policy(rebalance_band_pt=0.0),
        weights(after, None),
        exposure(after, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    drift = {v.subject: v.detail for v in found if v.code == "class_drift"}
    assert (
        drift["stock"] == "주식 비중이 80.01%로 목표 80.0%보다 많아요. 목표와 같아야 기준 안이에요"
    )
    assert (
        drift["crypto"] == "코인 비중이 19.99%로 목표 20.0%보다 적어요. 목표와 같아야 기준 안이에요"
    )


def test_drift_words_agree_with_the_verdict_over_random_books():
    """A seeded sweep that lands class weights on, just inside and just outside the band
    (float noise, the rounding edges ±0.004/0.04/0.05/0.06) and anywhere: every pretrade
    `class_drift` line reads as its status says, and every violation reads as outside."""
    import random

    rng = random.Random(20261130)
    seen = {"ok": 0, "over": 0, "eq": 0, "near": 0, "bit": 0, "past": 0, "two_digits": 0}
    for _ in range(1500):
        odd_band = round(rng.uniform(0, 12), rng.choice([0, 1, 2, 3]))
        band = rng.choice([0.0, 0.5, 1.0, 2.5, 5.0, 10.0, odd_band])
        t_crypto = rng.choice([10.0, 20.0, 25.0, 30.0, round(rng.uniform(1, 40), 1)])
        pol = policy(
            target_stock_pct=100.0 - t_crypto,
            target_crypto_pct=t_crypto,
            target_cash_pct=0.0,
            rebalance_band_pt=band,
            max_crypto_weight_pct=99.0,
        )
        total = rng.choice([1_000.0, 1_000_000.0, 12_345_678.0])
        mode = rng.random()
        if mode < 0.15:  # next to the target itself: "같아요" / "거의 같아요" / "조금"
            share = pol.target_stock_pct + rng.choice([0.0, 1e-10, 1e-7, -0.004, 0.03, -0.049])
        elif mode < 0.75:  # next to the band's edge
            delta = rng.choice(
                [0.0, 1e-10, -1e-10, 1e-7, -1e-7, 0.004, -0.004, 0.04, -0.04, 0.05, -0.05]
                + [0.06, -0.06, rng.uniform(-0.1, 0.1)]
            )
            share = pol.target_stock_pct + rng.choice([1, -1]) * (band + delta)
        else:
            share = rng.uniform(1.0, 99.0)
        if not 1.0 < share < 99.0:
            continue
        stock_after = share / 100 * total
        buy = rng.choice([1.0, 100.0, total * rng.uniform(0.001, 0.2)])
        stock_before, crypto = stock_after - buy, total - stock_after
        if stock_before <= 0 or crypto <= 0:
            continue
        book = [holding("AAA", value=stock_before), holding("XXX", "crypto", value=crypto)]
        r = pre(book, None, policy=pol, buy_krw=buy, cap_pct_of=no_cap)
        for line in (c for c in r.checks if c.code == "class_drift"):
            assert line.status in ("ok", "over"), line
            inside = line.status == "ok"
            assert drift_words_agree(line.detail_ko, line.value - line.limit, band, inside), (
                band,
                line,
            )
            seen[line.status] += 1
            m = DRIFT_WORDS.search(line.detail_ko)
            for key in ("eq", "near", "bit", "past"):
                seen[key] += bool(m[key])
            seen["two_digits"] += bool(m["now"] and re.fullmatch(r"\d+\.\d\d", m["now"]))
        after = [holding("AAA", value=stock_after), holding("XXX", "crypto", value=crypto)]
        found = violations(
            pol,
            weights(after, None),
            exposure(after, None),
            None,
            None,
            None,
            TODAY,
            True,
            RiskLimits(max_position_weight=1.0),
        )
        for v in (v for v in found if v.code == "class_drift"):
            assert drift_words_agree(v.detail, v.value - v.limit, band, False), (band, v)
    # every edge the words have was reached
    assert all(n > 0 for n in seen.values()), seen


# --- server sentences: no ASCII dash before a number, sentences end before the next ---------

HYPHEN_NUMBER = re.compile(r"(?<![A-Za-z0-9])-\d")
# A polite sentence ending followed by a space and the next sentence: the period is missing.
RUN_ON = re.compile(r"(?:어요|아요|에요|예요|해요|돼요|워요|니다|세요|져요|봐요|줘요)\s+[가-힣]")


def ko_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from ko_strings(v)
    elif isinstance(value, tuple | list):
        for v in value:
            yield from ko_strings(v)


def module_ko_strings(module):
    for name in dir(module):
        if name.endswith("_KO"):
            for s in ko_strings(getattr(module, name)):
                yield name, s


def test_coach_ko_constants_have_no_ascii_dash_and_end_their_sentences():
    found = list(module_ko_strings(coach))
    assert len(found) > 50
    for name, s in found:
        assert HYPHEN_NUMBER.search(s) is None, (name, s)
        assert RUN_ON.search(s) is None, (name, s)


def test_coach_generated_sentences_have_no_ascii_dash_before_a_number():
    """ISSUE-085: the habit lines said "평균단가보다 -27.4% 아래" and "-20.0%로 손실 매도한";
    the violation put no space before "(허용"; the price-facts caveats ran into each other."""
    avg = averaging_down_below_cut(
        [trade(1, "AAA", "buy", TODAY, 72.6, avg_before=100.0, qty_before=10)],
        lambda symbol, cls: 25.0,
    )
    assert avg[0].detail == "평균단가보다 27.4% 낮은 가격(손절선 −25%)에서 추가 매수했습니다"
    sell = trade(1, "AAA", "sell", date(2026, 3, 1), 80.0, avg_before=100.0, qty_before=1)
    rebuy = trade(2, "AAA", "buy", date(2026, 3, 4), 80.0)
    again = quick_rebuy_after_loss([sell, rebuy])
    assert again[0].detail == (
        "평균단가보다 20.0% 낮은 가격에 손실 매도한 3일 뒤 같은 종목을 다시 샀습니다"
    )
    book = [holding("AAA", value=600.0), holding("XXX", "crypto", value=400.0)]
    found = violations(
        policy(**POLICY_70_20_10),
        weights(book, None),
        exposure(book, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    drift = [v.detail for v in found if v.code == "class_drift"]
    band_rule = coach.band_rule_ko(5.0)
    assert drift and all(f"요. {band_rule}" in d and "포인트" not in d for d in drift), drift
    texts = [v.detail for v in found] + [f.detail for f in avg + again]
    for r in (
        pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap),
        pre(mixed_book(), None, buy_krw=500.0, cap_pct_of=cap_20),
        pre(two_stocks(), 50.0, symbol="CCC", buy_krw=400.0),
    ):
        texts += [c.detail_ko for c in r.checks] + list(r.caveats)
    for text in texts:
        assert HYPHEN_NUMBER.search(text) is None, text
    # float noise below zero is "0", never "-0"
    assert coach._won(-1e-9) == "0원" and coach._won(-2_000.0) == "−2,000원"
    assert coach._fmt_pct(-1e-12) == "0.0%" and coach._fmt_pct(-3.0) == "−3.0%"


def test_price_facts_caveats_read_as_sentences_when_joined():
    """The screen joins `caveats_ko` with a space: each one ends with a period."""
    usd = [100.0] * 10 + [114.0]
    won = [p * 1400.0 for p in usd]
    f = facts(day_rows(won), closes_trade=day_rows(usd), lookback=5)
    assert f.price_basis == "trade" and not f.full_year and len(f.caveats_ko) == 3
    assert all(c.endswith(".") for c in f.caveats_ko), f.caveats_ko
    joined = " ".join(f.caveats_ko)
    assert RUN_ON.search(joined) is None, joined
    assert "바꾼 값이에요. 지난 종가로" in joined


def test_drift_words_inside_a_three_decimal_band_never_print_more_than_the_gap():
    """Both roundings pass a band like ±12.589: the gap is rounded down to the band's
    decimals (printed ≤ real gap ≤ band), never printed as the band itself."""
    words = coach.drift_pt_ko
    assert words(12.585, 70.0, 12.589, inside=True) == "82.585%로 목표 70.0%보다 많아요"
    assert words(-2.995, 70.0, 2.996, inside=True) == "67.005%로 목표 70.0%보다 적어요"
    for gap, band in ((12.585, 12.589), (2.995, 2.996)):
        m = DRIFT_WORDS.search(words(gap, 70.0, band, inside=True))
        assert float(shown_gap(m)) <= gap <= band


# --- the band text never rounds past the verdict (ISSUE-088) -------------------------------


def band_words_hold(drift: float, band: float, inside: bool) -> str | None:
    """None when the drift words and the band text beside them read as the verdict says,
    else what is wrong. Exact decimal arithmetic, no float re-reading:

    - the band text stands for the band within the verdict's own tolerance (PCT_TOL);
    - outside: the printed gap reads above the band text, and "N%포인트 넘게" has N at or
      under the real gap (strictly under: "넘게");
    - inside: the printed gap is at or under the band text, never "넘게"/"조금"."""
    from decimal import localcontext

    text = coach.drift_pt_ko(drift, 70.0, band, inside=inside)
    band_text = coach.band_pt_ko(band)
    shown = Decimal(band_text)
    with localcontext() as ctx:
        ctx.prec = 80  # exact: the float's Decimal has ~50 digits
        if abs(shown - Decimal(band)) > Decimal(coach.PCT_TOL):
            return f"band text {band_text} is not band {band!r}"
    m = DRIFT_WORDS.search(text)
    if m is None:
        return f"unparsed: {text}"
    gap = Decimal(abs(drift))
    if m["eq"]:
        return None if inside and abs(drift) <= coach.PCT_TOL else f"같아요: {text}"
    if m["near"]:
        return None if inside else f"거의 같아요 outside: {text}"
    if (m["dir"] == "많아요") != (drift > 0):
        return f"direction: {text}"
    if m["bit"]:
        return None if not inside else f"조금 inside: {text}"
    if m["past"]:
        n = Decimal(m["past"])
        if inside:
            return f"inside but 넘게: {text}"
        if n != shown or not n < gap:
            return f"넘게 {n} vs gap {gap} band {band_text}: {text}"
        return None
    n = shown_gap(m)
    if n is None:
        # Only a weight below 0 (a gap past the target of 70 downwards, which no real book
        # has) drops the printed weight.
        return None if drift < -69.9 else f"no weight printed: {text}"
    if inside:
        return None if n <= shown else f"inside but {n} > band {band_text}: {text}"
    return None if n > shown else f"outside but {n} <= band {band_text}: {text}"


def test_band_text_with_many_decimals_never_overstates_the_gap():
    """ISSUE-088: the band rounded to six decimals ("5.032923") was the floor of "넘게"
    while the real gap was 5.0329229993. The band text now stays within PCT_TOL of the band
    and at or under what the outside verdict needs."""
    words, band_ko = coach.drift_pt_ko, coach.band_pt_ko
    band, gap = 5.032922998279121, 5.032922999279121
    # The violations list (EPS) calls this outside; the pretrade line (PCT_TOL) inside.
    assert band_ko(band) == "5.032922998"
    assert words(gap, 80.0, band, inside=False) == "목표 80.0%보다 5.032922998% 넘게 많아요"
    for inside in (True, False):
        assert band_words_hold(gap, band, inside) is None
        assert band_words_hold(-gap, band, inside) is None
    # 7, 8 and 10 decimals: printed as typed while that is within PCT_TOL, else to 9.
    assert band_ko(1.2345678) == "1.2345678"
    assert band_ko(3.14159265) == "3.14159265"
    assert band_ko(2.7182818284) == "2.718281828"
    assert words(1.2345678 + 2e-9, 70.0, 1.2345678) == "목표 70.0%보다 1.2345678% 넘게 많아요"
    assert words(-(3.14159265 + 2e-9), 70.0, 3.14159265) == (
        "목표 70.0%보다 3.14159265% 넘게 적어요"
    )
    # Two digits already read above the nine-decimal text: no "넘게" needed.
    assert words(2.7182818284 + 2e-9, 70.0, 2.7182818284) == "72.72%로 목표 70.0%보다 많아요"
    assert words(2.718281828 + 2e-9, 70.0, 2.718281828) == "72.72%로 목표 70.0%보다 많아요"
    assert words(12.34167891 + 2e-9, 70.0, 12.34167891) == (
        "목표 70.0%보다 12.34167891% 넘게 많아요"
    )
    # Just inside a ten-decimal band, above its nine-decimal text: printed at the text.
    assert words(2.7182818289, 70.0, 2.7182818284, inside=True) == "72.7%로 목표 70.0%보다 많아요"
    for band in (1.2345678, 3.14159265, 2.7182818284, 0.1234567, 12.34567891):
        for delta in (0.0, 1e-13, 2e-12, 5e-10, 1e-9, 1.5e-9, 2e-9, 5e-9, 1e-8, 5e-8, 1e-7):
            for sign in (1, -1):
                drift = sign * (band + delta)
                for inside in (
                    abs(drift) <= band + coach.PCT_TOL,
                    not abs(drift) > band + coach.EPS,
                ):
                    assert band_words_hold(drift, band, inside) is None, (band, delta)
    # Bands the screen sends: unchanged.
    assert [band_ko(b) for b in (0.0, 5.0, 10.0, 2.5, 2.55, 1e-5, 99.5)] == [
        "0",
        "5",
        "10",
        "2.5",
        "2.55",
        "0.00001",
        "99.5",
    ]
    assert words(5.0 + 1e-6, 70.0, 5.0) == "목표 70.0%보다 5% 넘게 많아요"
    assert words(1e-6, 70.0, 0.0) == "목표 70.0%보다 조금 많아요"


def test_band_words_hold_for_any_real_band():
    """A seeded sweep like the 1,500-book one, but on the words themselves: bands of 0 to 12
    decimals and raw floats (15+), gaps on, one float either side of, and around both
    verdict edges (band + EPS, band + PCT_TOL) and the rounding edges of every digit."""
    import random

    rng = random.Random(20261203)
    checked = {"inside": 0, "outside": 0, "past": 0}
    for _ in range(4000):
        places = rng.randint(0, 13)
        raw = rng.uniform(0.0, 99.99)
        band = raw if places == 13 else round(raw, places)
        if rng.random() < 0.05:
            band = rng.choice([0.0, 1e-9, 2e-9, 1e-10, 1e-5, 99.999999999])
        edges = [band, band + coach.EPS, band + coach.PCT_TOL]
        gaps = [math.nextafter(e, d) for e in edges for d in (0.0, math.inf)] + edges
        gaps += [
            band + rng.choice([1, -1]) * 10.0**-k * rng.choice([0.5, 1, 1.5, 4.99, 5.01])
            for k in range(0, 14)
        ]
        gaps += [rng.uniform(0.0, 100.0), band * rng.uniform(0.9, 1.1)]
        for gap in gaps:
            if gap < 0:
                continue
            for sign in (1, -1):
                drift = sign * gap
                for inside in (gap <= band + coach.PCT_TOL, not gap > band + coach.EPS):
                    problem = band_words_hold(drift, band, inside)
                    assert problem is None, (band, drift, inside, problem)
                    checked["inside" if inside else "outside"] += 1
                    if not inside and "넘게" in coach.drift_pt_ko(drift, 70.0, band, inside=False):
                        checked["past"] += 1
    assert min(checked.values()) > 1000, checked


# --- InputError: refusals of what the user typed in, in Korean ----------------------------------
# The service shows a 422's sentence as it is, so a refusal the user can reach (the policy form,
# the cash record, a preset, the before-buy check, the what-if weights) is `InputError` with one
# Korean sentence naming the field by its on-screen label. Internal invariants stay ValueError.


@contextmanager
def refused_input(field: str | None, match: str | None = None):
    """Expect `InputError` for `field` (None: a refusal about several fields at once)."""
    with pytest.raises(InputError) as info:
        yield info
    assert info.value.field == field, (info.value.field, str(info.value))
    if match is not None:
        assert match in str(info.value), str(info.value)


INPUT_ENGLISH_3 = re.compile(r"[A-Za-z]+\s+[A-Za-z]+\s+[A-Za-z]+")
INPUT_SNAKE = re.compile(r"[a-z]+_[a-z]")
INPUT_BANNED = re.compile(r"추천|사세요|파세요|오를|예상 수익|반드시|확실히|무조건|틀림없이")


def input_sentence_problem(exc: BaseException) -> str | None:
    """Why `exc` is not a plain Korean refusal the screen can show as it is, or None."""
    if not isinstance(exc, InputError):
        return f"not InputError: {type(exc).__name__}"
    if not isinstance(exc, ValueError):
        return "not a ValueError"
    msg = exc.message_ko
    if str(exc) != msg:
        return "str(exc) differs from message_ko"
    if not re.search(r"[가-힣]", msg):
        return "no Hangul"
    if not msg.endswith("요"):
        return "does not end in 요"
    for name, pattern in (
        ("three English words", INPUT_ENGLISH_3),
        ("snake_case", INPUT_SNAKE),
        ("banned word", INPUT_BANNED),
    ):
        if pattern.search(msg):
            return name
    if "AM_" in msg or "`" in msg or re.search(r"-\d", msg):
        return "setting name, backtick or ASCII minus"
    for word in VERDICT_WORDS + OLD_NAMES:
        if word in msg:
            return f"old name or verdict word {word!r}"
    return None


def _input_cases(clean_settings) -> list[tuple[str, str | None, Callable]]:
    """Every check that became `InputError`, each with one call that trips it."""
    held = ["AAA", "BBB"]
    cases: list[tuple[str, str | None, Callable]] = [
        # Policy: the four open percentages, the band, the class targets, the money, the date
        (
            "cap not a number",
            "max_position_weight_pct",
            lambda: Policy(max_position_weight_pct="x"),
        ),
        ("cap at 0", "drawdown_tolerance_pct", lambda: Policy(drawdown_tolerance_pct=0)),
        ("cap at 100", "max_crypto_weight_pct", lambda: Policy(max_crypto_weight_pct=100)),
        ("cap negative", "max_total_risk_pct", lambda: Policy(max_total_risk_pct=-1)),
        ("band negative", "rebalance_band_pt", lambda: Policy(rebalance_band_pt=-1)),
        ("band 100", "rebalance_band_pt", lambda: Policy(rebalance_band_pt=100)),
        ("band NaN", "rebalance_band_pt", lambda: Policy(rebalance_band_pt=math.nan)),
        ("target negative", "target_stock_pct", lambda: Policy(target_stock_pct=-1)),
        ("target above 100", "target_cash_pct", lambda: Policy(target_cash_pct=101)),
        ("target NaN", "target_crypto_pct", lambda: Policy(target_crypto_pct=math.nan)),
        (
            "targets not 100",
            None,
            lambda: Policy(target_stock_pct=50, target_crypto_pct=20, target_cash_pct=20),
        ),
        (
            "coin target over coin cap",
            "target_crypto_pct",
            lambda: Policy(
                target_stock_pct=50,
                target_crypto_pct=40,
                target_cash_pct=10,
                max_crypto_weight_pct=30,
            ),
        ),
        (
            "contribution negative",
            "monthly_contribution_krw",
            lambda: Policy(monthly_contribution_krw=-1),
        ),
        (
            "contribution inf",
            "monthly_contribution_krw",
            lambda: Policy(monthly_contribution_krw=math.inf),
        ),
        ("goal zero", "goal_krw", lambda: Policy(goal_krw=0)),
        ("goal NaN", "goal_krw", lambda: Policy(goal_krw=math.nan)),
        ("goal date text", "goal_date", lambda: Policy(goal_date="2030-01-01")),
        # CashRecord
        ("cash krw negative", "krw", lambda: CashRecord(krw=-1)),
        ("cash usd NaN", "usd", lambda: CashRecord(usd=math.nan)),
        ("cash date text", "as_of", lambda: CashRecord(as_of="2026-01-01")),
        # preset
        ("unknown preset", "preset", lambda: coach.preset_policy("wild", clean_settings)),
        # before-buy check
        ("symbol empty", "symbol", lambda: pre(two_stocks(), 600.0, symbol="")),
        ("symbol spaces", "symbol", lambda: pre(two_stocks(), 600.0, symbol=" AAA")),
        ("symbol case", "symbol", lambda: pre(two_stocks(), 600.0, symbol="aaa")),
        ("buy NaN", "buy_krw", lambda: pre(two_stocks(), 600.0, buy_krw=math.nan)),
        ("buy below one won", "buy_krw", lambda: pre(two_stocks(), 600.0, buy_krw=0.5)),
        ("cash negative", "cash_krw", lambda: pre(two_stocks(), -1.0)),
        ("stop distance 100", "cut_loss_pct", lambda: pre(two_stocks(), 600.0, cut_loss_pct=100)),
        (
            "stop-line total above 100",
            "total_risk_pct_equity",
            lambda: pre(two_stocks(), 600.0, total_risk_pct_equity=100.5),
        ),
        # what-if weights
        ("what-if not held", "weights_pct", lambda: what_if_weights({"ZZZ": 10}, held)),
        ("what-if negative", "weights_pct", lambda: what_if_weights({"AAA": -1}, held)),
        ("what-if NaN", "weights_pct", lambda: what_if_weights({"AAA": math.nan}, held)),
        ("what-if over 100", "weights_pct", lambda: what_if_weights({"AAA": 60, "BBB": 41}, held)),
        ("what-if all zero", "weights_pct", lambda: what_if_weights({"AAA": 0}, held)),
    ]
    return cases


def test_every_input_refusal_is_one_korean_sentence_naming_the_field(clean_env):
    cases = _input_cases(config())
    assert len({name for name, _, _ in cases}) == len(cases)
    for name, field, call in cases:
        with pytest.raises(ValueError) as info:
            call()
        exc = info.value
        assert input_sentence_problem(exc) is None, (name, input_sentence_problem(exc), str(exc))
        assert exc.field == field, (name, exc.field)
        label = coach.INPUT_FIELD_LABELS_KO.get(field or "")
        if label is not None:
            # The form's own label, so the reader finds the box to fix.
            assert label in exc.message_ko, (name, label, exc.message_ko)


def test_input_field_labels_are_the_screen_labels():
    labels = coach.INPUT_FIELD_LABELS_KO
    for name, label in labels.items():
        assert re.search(r"[가-힣]", label) and not INPUT_SNAKE.search(label), (name, label)
    # Every policy and cash field has its label (the coach form, src/lib/coach.ts).
    policy_fields = set(Policy.__dataclass_fields__)
    cash_fields = set(CashRecord.__dataclass_fields__)
    assert policy_fields | cash_fields <= set(labels)


# Bad values for every field, by kind. A bool is refused as a number although it is an int.
_BAD_NUMBERS = (math.nan, math.inf, -math.inf, "x", None, True, [1])
_POLICY_BAD: dict[str, tuple] = {
    "drawdown_tolerance_pct": (*_BAD_NUMBERS, 0, 100, -1, 150),
    "max_position_weight_pct": (*_BAD_NUMBERS, 0, 100, -1, 150),
    "max_crypto_weight_pct": (*_BAD_NUMBERS, 0, 100, -1, 150),
    "max_total_risk_pct": (*_BAD_NUMBERS, 0, 100, -1, 150),
    "rebalance_band_pt": (*_BAD_NUMBERS, -0.001, 100, 250),
    "target_stock_pct": (*_BAD_NUMBERS, -1, 100.5),
    "target_crypto_pct": (*_BAD_NUMBERS, -1, 100.5),
    "target_cash_pct": (*_BAD_NUMBERS, -1, 100.5),
    "monthly_contribution_krw": (*_BAD_NUMBERS, -1, -1e9),
    "goal_krw": (math.nan, math.inf, -math.inf, "x", True, [1], 0, -1),
    "goal_date": ("2030-01-01", 20300101, 2030.0, True),
}
_CASH_BAD: dict[str, tuple] = {
    "krw": (*_BAD_NUMBERS, -1, -0.01),
    "usd": (*_BAD_NUMBERS, -1, -0.01),
    "as_of": ("2026-01-01", 20260101, True),
}


def test_every_policy_field_refuses_bad_values_as_input_error():
    assert set(_POLICY_BAD) == set(Policy.__dataclass_fields__)
    seen = 0
    for field, bads in _POLICY_BAD.items():
        for bad in bads:
            with pytest.raises(ValueError) as info:
                Policy(**{field: bad})
            problem = input_sentence_problem(info.value)
            assert problem is None, (field, bad, problem, str(info.value))
            assert info.value.field == field, (field, bad, info.value.field, str(info.value))
            assert coach.INPUT_FIELD_LABELS_KO[field] in str(info.value), (field, bad)
            seen += 1
    assert seen > 100


def test_every_cash_field_refuses_bad_values_as_input_error():
    assert set(_CASH_BAD) == set(CashRecord.__dataclass_fields__)
    for field, bads in _CASH_BAD.items():
        for bad in bads:
            with pytest.raises(ValueError) as info:
                CashRecord(**{field: bad})
            problem = input_sentence_problem(info.value)
            assert problem is None, (field, bad, problem, str(info.value))
            assert info.value.field == field, (field, bad, info.value.field)
            assert coach.INPUT_FIELD_LABELS_KO[field] in str(info.value), (field, bad)


def test_good_values_at_the_edges_still_pass():
    # The refusals moved to InputError without moving a boundary.
    Policy(rebalance_band_pt=0, monthly_contribution_krw=0, goal_krw=0.01)
    Policy(drawdown_tolerance_pct=99.9, max_position_weight_pct=0.1)
    Policy(target_stock_pct=0, target_crypto_pct=0, target_cash_pct=100)
    CashRecord(krw=0, usd=0, as_of=date(2026, 1, 1))
    assert pre(two_stocks(), 0.0, buy_krw=1.0, cut_loss_pct=99.9, total_risk_pct_equity=100.0)


def test_internal_invariants_stay_plain_value_errors():
    # Things the user cannot fix (the ledger's holdings, the service's wiring, a market rate)
    # are not InputError: the service words those itself and logs the raw text.
    calls = [
        lambda: pre([holding("AAA"), holding("AAA")], 600.0),
        lambda: pre(two_stocks(), 600.0, near=1.5),
        lambda: pre(two_stocks(), 600.0, cap_pct_of=lambda s: 150.0),
        lambda: pre(two_stocks(), 600.0, symbol="CCC", asset_class="bond"),
        lambda: pre(two_stocks(), 600.0, symbol="CCC", asset_class="stock", currency="KRW"),
        lambda: pre(two_stocks(), 600.0, symbol="AAA", asset_class="crypto", currency="USD"),
        lambda: what_if_weights({"AAA": 50}, []),
        lambda: what_if_weights({"AAA": 50}, ["AAA", "AAA"]),
        lambda: CashRecord(krw=1.0).total_krw(0.0),
        lambda: HoldingView("AAA", "bond", "USD", 1, 1, 1, 1, 1),
    ]
    for i, call in enumerate(calls):
        with pytest.raises(ValueError) as info:
            call()
        assert not isinstance(info.value, InputError), (i, str(info.value))


def test_input_error_keeps_value_error_callers_working():
    exc = InputError("목표일은 날짜로 적어 주세요", "goal_date")
    assert isinstance(exc, ValueError)
    assert str(exc) == exc.message_ko == exc.args[0]
    assert exc.field == "goal_date"
    assert InputError("합이 100이 되게 적어 주세요").field is None


# --- ISSUE-097: under the stop line is "기준 넘음", the stop total is never "기준 안" with a
# symbol under its stop, and no room beside a reason the same standard gives to hold back -----


def under_stop_aaa():
    """AAA 10 units at average 150, price 110, high 150, cut 15, trail 20: under its stop
    line (127.5) while in a loss, the rule check's `below_stop`."""
    book = [held_aaa(10, 110.0), holding("BBB", value=1_000_000.0)]
    return book, basis(10, 150.0, 110.0, 150.0)


def test_pretrade_buy_under_the_stop_line_is_over_and_says_it_plainly():
    book, stop = under_stop_aaa()
    r = pre(book, None, buy_krw=550_000.0, cap_pct_of=no_cap, stop_basis=stop)
    line = item(r, "below_stop")
    assert (line.status, line.status_before, line.effect) == ("over", "over", "worse")
    assert coach.PRETRADE_STATUS_LABELS_KO[line.status] == "기준 넘음"
    assert r.status_from_buy == "over" and r.status == "over"
    # "worse": the buy's own doing, never among the lines "outside already, untouched".
    assert r.already_outside == sum(
        c.status_before == "over" and c.status == "over" and c.effect != "worse" for c in r.checks
    )
    assert line.detail_ko.startswith(
        "이미 손절선 아래예요(현재가 110,000원 · 손절선 127,500원, 평균단가 기준). "
    )
    assert "손절선 아래에서 더 사면, 가격이 더 내려갈 때 잃는 돈도 커져요" in line.detail_ko
    from app.learn.model import BANNED_PATTERN

    assert BANNED_PATTERN.search(line.detail_ko) is None, line.detail_ko
    for word in BANNED_WORDS + VERDICT_WORDS + OLD_NAMES:
        assert word not in line.detail_ko, word


def test_pretrade_stop_total_is_never_ok_while_a_held_symbol_is_under_its_stop():
    # A first buy of CCC; BBB is under its stop line in the rule check. The total of the
    # rest is 0.0%, far under the 8% limit: the line used to read "기준 안 · 0.0%".
    book = two_stocks()
    plain = pre(book, 600.0, symbol="CCC", buy_krw=50.0)
    assert item(plain, "total_risk").status == "ok"  # nobody under a stop: as before
    r = pre(book, 600.0, symbol="CCC", buy_krw=50.0, below_stop_symbols=["BBB"])
    risk = item(r, "total_risk")
    assert (risk.status, risk.status_before) == ("unknown", "unknown")
    assert risk.value is None and risk.limit == 8.0
    assert risk.detail_ko.startswith(
        "손절선 아래 종목 1개는 이미 손절선을 지나 이 합계에 넣지 못했어요. 나머지 종목만 세어, "
        "모든 손절선에 닿으면"
    )
    assert coach.PRETRADE_STATUS_LABELS_KO[risk.status] == "확인 못 함"
    # The figure is still in the answer for whoever needs it; the line just does not judge it.
    assert r.total_risk_after_pct == pytest.approx(plain.total_risk_after_pct)
    # Two under their stops: the count says so.
    two = pre(book, 600.0, symbol="CCC", buy_krw=50.0, below_stop_symbols=["AAA", "BBB"])
    assert item(two, "total_risk").detail_ko.startswith("손절선 아래 종목 2개는")
    # Over the limit on the rest alone is known for sure: "over", with its figure.
    over = pre(
        book,
        600.0,
        symbol="CCC",
        buy_krw=50.0,
        total_risk_pct_equity=20.0,
        below_stop_symbols=["BBB"],
    )
    line = item(over, "total_risk")
    assert (line.status, line.status_before) == ("over", "over")
    assert line.value == pytest.approx(over.total_risk_after_pct)
    # Not held: refused (the service passes the rule check's own held symbols).
    with pytest.raises(ValueError, match="not held"):
        pre(book, 600.0, below_stop_symbols=["ZZZ"])
    with pytest.raises(ValueError, match="not held"):
        pre(book, 600.0, reduce_symbols=["ZZZ"])


def test_pretrade_bought_symbol_under_its_stop_counts_itself_in_the_left_out_total():
    book, stop = under_stop_aaa()
    r = pre(book, None, buy_krw=550_000.0, total_risk_pct_equity=1.0, stop_basis=stop)
    risk = item(r, "total_risk")
    assert risk.status == "unknown" and risk.detail_ko.startswith("손절선 아래 종목 1개는")
    # The rule check's list may name it too: still one.
    again = pre(
        book,
        None,
        buy_krw=550_000.0,
        total_risk_pct_equity=1.0,
        stop_basis=stop,
        below_stop_symbols=["AAA"],
    )
    assert item(again, "total_risk").detail_ko == risk.detail_ko


def withheld_line(r) -> str:
    return item(r, "position_cap").detail_ko


def test_pretrade_room_is_withheld_with_its_reason():
    # Under its stop line.
    book, stop = under_stop_aaa()
    r = pre(book, None, buy_krw=1_000.0, stop_basis=stop, policy=policy(**STOCKS_ONLY))
    assert (r.room_krw, r.room_after_krw, r.room_withheld) == (None, None, "below_stop")
    assert r.room_withheld_ko == coach.ROOM_WITHHELD_KO["below_stop"]
    assert f" · {r.room_withheld_ko}" in withheld_line(r)
    # Named by the rule check only (no stop basis): the same.
    named = pre(two_stocks(), 600.0, below_stop_symbols=["AAA"], policy=policy(**STOCKS_ONLY))
    assert named.room_withheld == "below_stop" and named.room_krw is None
    # Reduced by the rebalance of the same standard.
    reduced = pre(two_stocks(), 600.0, reduce_symbols=["AAA"])
    assert reduced.room_withheld == "rebalance_reduce" and reduced.room_krw is None
    # Its class above its target outside the band: coins 50% against 20% (band ±5).
    coins = [holding("AAA", value=500.0), holding("XXX", "crypto", value=500.0, currency="KRW")]
    over_class = pre(coins, None, symbol="XXX", asset_class="crypto", currency="KRW")
    assert over_class.room_withheld == "class_over"
    # A cap of 100% has no room to withhold: no reason, whatever the cause (the field note).
    no_room = pre(
        coins, None, symbol="XXX", asset_class="crypto", currency="KRW", cap_pct_of=no_cap
    )
    assert (no_room.room_krw, no_room.room_withheld, no_room.room_withheld_ko) == (None,) * 3
    assert "더 넣을 수 있는 돈" not in withheld_line(no_room)
    book, stop = under_stop_aaa()
    under_no_cap = pre(book, None, buy_krw=1_000.0, stop_basis=stop, cap_pct_of=no_cap)
    assert under_no_cap.room_withheld is None
    assert item(under_no_cap, "below_stop").status == "over"  # said on its own line
    assert (
        over_class.room_withheld_ko
        == "코인 비중이 이미 목표를 넘어 더 넣을 수 있는 돈을 계산하지 않아요"
    )
    # Above the target but inside the band: the room is given (the class line says "기준 안").
    inside = pre(
        [holding("AAA", value=760.0), holding("XXX", "crypto", value=240.0, currency="KRW")],
        None,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        policy=policy(),
    )
    assert inside.room_withheld is None and inside.room_krw is not None
    # Coins over their 30% cap while their class is inside its band (cash unknown: targets
    # 62.5 / 37.5, coins 50% is 12.5 over a ±20 band): the crypto cap reason.
    cap_only = pre(
        coins,
        None,
        symbol="XXX",
        asset_class="crypto",
        currency="KRW",
        policy=policy(
            target_stock_pct=50.0,
            target_crypto_pct=30.0,
            target_cash_pct=20.0,
            rebalance_band_pt=20.0,
        ),
    )
    assert cap_only.room_withheld == "crypto_over_cap"
    assert cap_only.room_withheld_ko == coach.ROOM_WITHHELD_KO["crypto_over_cap"]
    # A stock buy in that book is not held back by the coins.
    stock = pre(
        coins,
        None,
        policy=policy(target_stock_pct=70.0, target_crypto_pct=30.0, target_cash_pct=0.0),
    )
    assert stock.room_withheld is None and stock.room_krw is not None
    for each in (r, named, reduced, over_class, cap_only):
        text = withheld_line(each)
        assert "남음" not in text and "살 수 있는 금액" not in text, text
        assert "더 넣을 수 있는 돈을 계산하지 않아요" in text, text
        for word in BANNED_WORDS + OLD_NAMES:
            assert word not in text, word


def test_pretrade_room_already_above_the_cap_keeps_that_fact_when_withheld():
    # 300 of 1,001 against a 20% cap, stocks 99.9% against 80% (a coin worth 1 is held): no
    # room, the excess stays.
    book = [
        holding("AAA", value=300.0),
        holding("BBB", value=700.0),
        holding("XXX", "crypto", value=1.0, currency="KRW"),
    ]
    r = pre(book, None, policy=policy())
    assert r.room_withheld == "class_over" and r.room_krw is None
    text = withheld_line(r)
    assert "지금도 최대보다 100원 많음 · 주식 비중이 이미 목표를 넘어" in text


def test_pretrade_and_rebalance_never_say_opposite_things_over_random_books():
    """The same book and standard: a symbol the rebalance reduces ("줄이기") never gets
    "더 넣을 수 있는 돈" from the before-buy check, which takes the rebalance's own list
    (`rebalance_reduces`, as the service passes it), and a symbol with a given room is never
    one the rebalance reduces."""
    import random

    rng = random.Random(20261204)
    seen = {"reduced": 0, "given": 0, "class_over": 0}
    for _ in range(300):
        t_crypto = rng.choice([0.0, 10.0, 20.0, 30.0])
        t_cash = rng.choice([0.0, 10.0])
        pol = policy(
            target_stock_pct=100.0 - t_crypto - t_cash,
            target_crypto_pct=t_crypto,
            target_cash_pct=t_cash,
            max_crypto_weight_pct=rng.choice([30.0, 50.0]),
            rebalance_band_pt=rng.choice([0.0, 2.5, 5.0, 10.0]),
        )
        book = [
            holding("AAA", value=rng.uniform(1, 1000)),
            holding("BBB", value=rng.uniform(1, 1000)),
            holding("XXX", "crypto", value=rng.uniform(1, 1000), currency="KRW"),
        ]
        cash = rng.choice([None, 0.0, rng.uniform(0, 1000)])
        limits = pol.limits(RiskLimits(max_position_weight=rng.choice([0.2, 0.4, 1.0])))
        sells = coach.rebalance_reduces(book, cash, pol, limits)
        # The same list as the rebalance answer builds it.
        plan = coach.construct_targets(
            book, pol, limits, cash_known=cash is not None, cash_krw=cash
        )
        orders = coach.rebalance_plan(
            Book(cash or 0.0, {h.symbol: h.value_krw for h in book}),
            plan,
            limits,
            pol.rebalance_band_pt,
        )
        assert sells == {d.order.symbol for d in orders if d.order.side == "sell"}
        for h in book:
            cur = "KRW" if h.asset_class == "crypto" else "USD"
            r = pre(
                book,
                cash,
                symbol=h.symbol,
                asset_class=h.asset_class,
                currency=cur,
                buy_krw=rng.uniform(1, 500),
                policy=pol,
                cap_pct_of=lambda s, lim=limits: lim.symbol_cap(s) * 100,
                reduce_symbols=sells,
            )
            if h.symbol in sells:
                assert r.room_krw is None and r.room_withheld is not None, (h, r.room_withheld)
                seen["reduced"] += 1
            if r.room_krw is not None and r.room_krw > 0:
                assert h.symbol not in sells
                seen["given"] += 1
            if r.room_withheld == "class_over":
                cls = next(c for c in r.classes if c.asset_class == h.asset_class)
                assert cls.before_pct - cls.target_pct > pol.rebalance_band_pt
                seen["class_over"] += 1
    assert all(n > 0 for n in seen.values()), seen


def test_server_sentences_never_print_a_gap_in_percentage_points():
    """ISSUE-100: the easy screens print two values side by side ("지금 23.0%예요. 최대
    비중은 20%예요", "목표와 5%까지 차이는 기준 안이에요"), never "N%포인트"."""
    from app.services import learn as learn_service
    from app.strategy import rules as rules_module
    from app.strategy import skills as skills_module

    for module in (coach, rules_module, learn_service, skills_module):
        for name, s in module_ko_strings(module):
            for old in ("%포인트", "포인트 많아요", "포인트 남았어요", "허용 ±", "%p"):
                assert old not in s, (module.__name__, name, s)
    texts = [
        rules_module.weight_room_ko(8.0, 0.0, 12.0),
        rules_module.weight_room_ko(0.0, 3.0, 23.0),
        coach.band_rule_ko(5.0),
        coach.band_rule_ko(0.0),
        coach.drift_pt_ko(-11.94, 70.0, 5.0),
        coach.drift_pt_ko(10.0 + 1e-6, 70.0, 10.0),
    ]
    found = violations(
        policy(**POLICY_70_20_10),
        weights([holding("A", value=600.0), holding("X", "crypto", value=400.0)], None),
        exposure([holding("A", value=600.0), holding("X", "crypto", value=400.0)], None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=0.2),
    )
    texts += [v.detail for v in found]
    plan = construct_targets(
        [holding("A", value=500.0)], policy(**STOCKS_ONLY), RiskLimits(), cash_known=False
    )
    texts += list(plan.notes)
    for r in (
        pre(mixed_book(), 200.0, buy_krw=30.0, cap_pct_of=no_cap),
        pre(mixed_book(), None, buy_krw=500.0),
    ):
        texts += [c.detail_ko for c in r.checks]
    for text in texts:
        assert "포인트" not in text and "%p" not in text and "허용 ±" not in text, text


# --- lead decision 2026-12-04: a class nobody holds is left out of the class targets ----------


def test_stock_only_book_on_the_default_standard_gets_its_room():
    """A beginner on the default 80/20 with stocks only: the empty coin share they never
    chose does not make stocks "over" — no class line for coins, the stock line against 100%,
    no "class_over", and the room is given, with the rebalance's own list passed as the
    service does (five equal stocks: 20% each against 16% targets, inside the ±5 band)."""
    book = [holding(s, value=200.0) for s in ("AAA", "BBB", "CCC", "DDD", "EEE")]
    pol = policy()  # 80 / 20 / 0
    limits = pol.limits(RiskLimits())
    for cash in (None, 0.0):
        sells = coach.rebalance_reduces(book, cash, pol, limits)
        assert sells == frozenset()
        r = pre(
            book,
            cash,
            policy=pol,
            buy_krw=10.0,
            cap_pct_of=lambda s: limits.symbol_cap(s) * 100,
            reduce_symbols=sells,
        )
        assert r.room_withheld is None and r.room_krw == pytest.approx(0.0, abs=1e-6)
        lines = [c for c in r.checks if c.code == "class_drift"]
        # A cash target of 0 is no cash target: no cash line, recorded or not (ISSUE-109).
        assert [c.subject for c in lines] == ["stock"]
        stock = item(r, "class_drift", "stock")
        assert stock.limit == pytest.approx(100.0) and stock.status == "ok"
    # A room above 0: AAA smaller than the others.
    smaller = [holding("AAA", value=100.0)] + book[1:]
    r = pre(smaller, None, policy=pol, buy_krw=10.0, reduce_symbols=())
    assert r.room_withheld is None and r.room_krw is not None and r.room_krw > 0
    # The coach diagnosis reads the same way: no class line outside for that book.
    found = violations(
        pol,
        weights(book, None),
        exposure(book, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    assert [v for v in found if v.code == "class_drift"] == []
    # With a coin held, the coin target counts again: 100% stocks would be outside.
    with_coin = [*book, holding("XXX", "crypto", value=1.0, currency="KRW")]
    found = violations(
        pol,
        weights(with_coin, None),
        exposure(with_coin, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    assert {v.subject for v in found if v.code == "class_drift"} == {"stock", "crypto"}


def test_stock_only_book_on_the_default_standard_has_no_class_driven_reduce():
    """D-042 4: the rebalance leaves an empty coin share out as well, so a stock-only book on
    80/20 is not told to move 20% of its stocks into cash. A reduce from the symbol cap alone
    (one stock above 20%) stays: that is the cap, not the class."""
    pol = policy()  # 80 / 20 / 0
    for cash in (None, 0.0):
        book = [holding("AAA", value=500.0), holding("BBB", value=500.0)]
        wide = RiskLimits(max_position_weight=1.0)
        plan = construct_targets(book, pol, wide, cash_known=cash is not None, cash_krw=cash)
        assert plan.class_targets["stock"] == pytest.approx(100.0)
        assert plan.class_targets["crypto"] is None and plan.unallocated_pct == 0.0
        assert plan.targets == pytest.approx({"AAA": 0.5, "BBB": 0.5})
        assert any(coach.NO_PICK_NOTE_KO in n and "코인 목표 20%" in n for n in plan.notes)
        assert coach.rebalance_reduces(book, cash, pol, wide) == frozenset()
        # Five equal stocks under the 20% cap: nothing to reduce either.
        five = [holding(s, value=200.0) for s in ("AAA", "BBB", "CCC", "DDD", "EEE")]
        assert coach.rebalance_reduces(five, cash, pol, pol.limits(RiskLimits())) == frozenset()
    # One stock: the 20% symbol cap still reduces it (not the class).
    one = [holding("AAA", value=1000.0)]
    plan = construct_targets(one, pol, RiskLimits(), cash_known=False)
    assert plan.class_targets["stock"] == pytest.approx(100.0)
    assert plan.targets == pytest.approx({"AAA": 0.20}) and plan.capped == ("AAA",)
    assert coach.rebalance_reduces(one, None, pol, RiskLimits()) == frozenset({"AAA"})
    # With cash recorded and a cash target, cash is a held class: 70/20/10 → 87.5 / 12.5.
    mixed = policy(target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10)
    plan = construct_targets(
        [holding("AAA", value=500.0)], mixed, RiskLimits(max_position_weight=1.0), cash_known=True
    )
    assert plan.class_targets == {
        "stock": pytest.approx(87.5),
        "crypto": None,
        "cash": pytest.approx(12.5),
    }
    # A held class whose every holding has an explicit target of 0 cannot place its target:
    # that alone is unallocated now.
    zeros = [holding("AAA", value=500.0, target=0.0)]
    plan = construct_targets(zeros, pol, RiskLimits(max_position_weight=1.0), cash_known=False)
    assert plan.unallocated_pct == pytest.approx(100.0)


def test_price_facts_say_the_fall_once_when_today_is_its_bottom():
    """The last close is the bottom of the deepest fall and both figures read the same: one
    sentence for the high and the fall (the screen used to merge the two with a pattern)."""
    bottom = facts(day_rows([100, 150, 140, 120, 100, 90, 82.5]), lookback=5)
    assert bottom.below_high_pct == pytest.approx(45.0)
    assert bottom.worst_drop_pct == pytest.approx(45.0)
    assert len(bottom.sentences_ko) == 2
    assert bottom.sentences_ko[1] == coach.low_point_sentence_ko(
        1_000_000.0, 550_000.0, 45.0, "시세가 있는 기간"
    )
    assert bottom.sentences_ko[1] == (
        "지금이 시세가 있는 기간 중 가장 크게 내린 때예요: 가장 높았던 값보다 45.0% 아래라, "
        "고점에 넣은 100만원이 55만원이 된 셈이에요(종가 기준)"
    )
    # Recovered a little from the bottom: two different facts, two sentences as before.
    after = facts(day_rows([100, 150, 140, 120, 82.5, 90, 99]), lookback=5)
    assert len(after.sentences_ko) == 3
    assert "가장 높았던 값보다 34.0% 아래예요" in after.sentences_ko[1]
    assert "고점 대비 45.0% 하락" in after.sentences_ko[2]
    from app.learn.model import BANNED_PATTERN

    assert BANNED_PATTERN.search(" ".join(bottom.sentences_ko)) is None


def test_first_coin_buy_judges_today_on_todays_classes_and_after_on_the_new_ones():
    """D-042 4 (eval-097 case): stocks only on 60/30/10 with no cash record. Today the coin
    target is left out, stocks read 100 against 100: inside, as the coach diagnosis says. One
    won of a first coin re-shares the targets to 66.7 / 33.3, so both lines end outside: the
    re-sharing did that, and against the new target the buy moved them nearer (ISSUE-113). So
    they are "better", not from this buy, and not "outside already" either."""
    pol = policy(target_stock_pct=60, target_crypto_pct=30, target_cash_pct=10)
    book = [holding("AAA", value=500.0), holding("BBB", value=500.0)]
    r = pre(book, None, symbol="XXX", asset_class="crypto", currency="KRW", buy_krw=1.0, policy=pol)
    stock, coin = item(r, "class_drift", "stock"), item(r, "class_drift", "crypto")
    assert (stock.status, stock.status_before, stock.effect) == ("over", "ok", "better")
    assert (coin.status, coin.status_before, coin.effect) == ("over", "ok", "better")
    for line in (stock, coin):
        assert line.detail_ko.endswith(coach.PRETRADE_RETARGET_OUT_BETTER_KO)
        assert coach.PRETRADE_PUSHED_OUT_KO not in line.detail_ko
    assert stock.limit == pytest.approx(60 / 90 * 100) and coin.limit == pytest.approx(
        30 / 90 * 100
    )
    assert r.already_outside == 0 and r.status_from_buy == "ok" and r.status == "over"
    rows = {c.asset_class: c for c in r.classes}
    assert rows["stock"].target_before_pct == pytest.approx(100.0)
    assert rows["stock"].target_pct == pytest.approx(60 / 90 * 100)
    assert rows["crypto"].target_before_pct is None
    # The words read the targets after the buy; the re-sharing is said once, on the coin line.
    note = "코인을 처음 사면 목표가 주식 66.7%·코인 33.3%로 다시 맞춰져요"
    assert note in coin.detail_ko and note not in stock.detail_ko
    assert "목표 66.7%보다" in stock.detail_ko
    # The coach diagnosis of today's book says the same: no class line outside.
    found = violations(
        pol,
        weights(book, None),
        exposure(book, None),
        None,
        None,
        None,
        TODAY,
        True,
        RiskLimits(max_position_weight=1.0),
    )
    assert [v for v in found if v.code == "class_drift"] == []
    # No first buy of a class: no re-sharing, no note, the two targets the same.
    more = pre(book, None, buy_krw=1.0, policy=pol)
    assert all(c.target_before_pct == c.target_pct for c in more.classes)
    assert not any("다시 맞춰져요" in c.detail_ko for c in more.checks)


def test_class_over_reads_todays_targets():
    """ "class_over" is a fact about today's book: a coin buy into a stock-only book is not
    held back by a coin share that exists only after the buy."""
    pol = policy(target_stock_pct=60, target_crypto_pct=30, target_cash_pct=10)
    book = [holding("AAA", value=500.0), holding("BBB", value=500.0)]
    r = pre(book, None, symbol="XXX", asset_class="crypto", currency="KRW", policy=pol)
    assert r.room_withheld is None and r.room_krw is not None


def test_held_class_targets_scale_the_held_classes_back_to_100():
    pol = policy(target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10)
    assert coach.held_class_targets(pol, False, {"stock"}) == {
        "stock": pytest.approx(100.0),
        "crypto": None,
        "cash": None,
    }
    assert coach.held_class_targets(pol, True, {"stock"}) == {
        "stock": pytest.approx(70 / 80 * 100),
        "crypto": None,
        "cash": pytest.approx(10 / 80 * 100),
    }
    both = coach.held_class_targets(pol, True, {"stock", "crypto"})
    assert both == {"stock": 70.0, "crypto": 20.0, "cash": 10.0}
    assert coach.held_class_targets(pol, False, set()) == dict.fromkeys(coach.CLASSES)
    # A held class whose target is 0, alone: kept at 0 (it stays outside), never divided by 0.
    zero = policy(target_stock_pct=100, target_crypto_pct=0, target_cash_pct=0)
    assert coach.held_class_targets(zero, False, {"crypto"})["crypto"] == 0.0


def test_pretrade_effect_is_unknown_whenever_a_state_is_unknown():
    """eval-097: a line with either state "unknown" compares nothing, so its effect is
    "unknown" too (`PretradeItem`): never "이 매수로 … 작아져요" read off a partial figure."""
    book, stop = under_stop_aaa()
    seen = set()
    for buy in (1_000.0, 550_000.0, 5_000_000.0):
        for risk in (None, 0.0, 1.0, 20.0):
            for below in ((), ("BBB",)):
                r = pre(
                    book,
                    None,
                    buy_krw=buy,
                    total_risk_pct_equity=risk,
                    stop_basis=stop,
                    below_stop_symbols=below,
                    cap_pct_of=no_cap,
                )
                for c in r.checks:
                    if "unknown" in (c.status, c.status_before):
                        assert c.effect == "unknown", c
                        seen.add((c.code, c.status, c.status_before))
                # Both states known and still no direction: only the stop total that leaves the
                # bought symbol's own loss out (ISSUE-114), already over on the rest alone.
                for c in r.checks:
                    if c.effect == "unknown" and c.status_before == c.status == "over":
                        assert c.code == "total_risk" and r.buy_risk_krw is None, c
    assert ("total_risk", "unknown", "unknown") in seen


# --- ISSUE-109/110: one base and one set of class targets everywhere ------------------------------

SIX = ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")


def random_book(rng, shape: str) -> list[HoldingView]:
    """Synthetic holdings: "stock", "crypto" or "mixed"."""
    out = []
    if shape != "crypto":
        out += [holding(s, value=rng.uniform(1e4, 1e6)) for s in SIX[: rng.randint(1, 6)]]
    if shape != "stock":
        out += [
            holding(s, "crypto", value=rng.uniform(1e4, 1e6), currency="KRW")
            for s in ("XXX", "YYY", "ZZZ")[: rng.randint(1, 3)]
        ]
    return out


def found_now(book, cash, pol, below_stop_count=0, total_risk=None):
    return violations(
        pol,
        weights(book, cash),
        exposure(book, cash),
        None,
        total_risk,
        None if cash is None else CashRecord(krw=cash, as_of=TODAY),
        TODAY,
        False,
        RiskLimits(max_position_weight=1.0),
        below_stop_count=below_stop_count,
    )


def test_class_basis_gives_shares_and_targets_one_base():
    pol = policy()  # 80 / 20 / 0: no cash target
    # Recorded cash is in neither the shares nor the targets.
    b = coach.class_basis(pol, 600.0, 200.0, 800.0)
    assert (b.base, b.cash_compared, b.cash_left_out) == (800.0, False, True)
    assert b.shares == {"stock": pytest.approx(75.0), "crypto": pytest.approx(25.0), "cash": None}
    assert b.targets == {"stock": 80.0, "crypto": 20.0, "cash": None}
    # The same book without a cash record compares the same way.
    none = coach.class_basis(pol, 600.0, 200.0, None)
    assert (none.shares, none.targets) == (b.shares, b.targets) and not none.cash_left_out
    # With a cash target the recorded cash is a class: the base takes it in.
    c = coach.class_basis(policy(**POLICY_70_20_10), 600.0, 200.0, 200.0)
    assert c.base == 1000.0 and c.cash_compared and not c.cash_left_out
    assert c.shares == {
        "stock": pytest.approx(60.0),
        "crypto": pytest.approx(20.0),
        "cash": pytest.approx(20.0),
    }
    assert c.targets == {"stock": 70.0, "crypto": 20.0, "cash": 10.0}
    # A class worth nothing is held when the caller says so, else not.
    assert coach.class_basis(pol, 1.0, 0.0, None).targets["crypto"] is None
    assert coach.class_basis(pol, 1.0, 0.0, None, {"stock", "crypto"}).targets["crypto"] == 20.0
    for bad in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            coach.class_basis(pol, bad, 0.0, None)


def test_writing_down_cash_on_the_default_standard_moves_nothing():
    """ISSUE-109: six stocks worth 600,000 and 600,000 of cash on 80/20/0. Cash used to be
    "over its target", stocks "under theirs", and the rebalance put all the cash to work."""
    book = [holding(s, value=100_000.0) for s in SIX]
    pol = policy()
    limits = pol.limits(RiskLimits())
    assert [v for v in found_now(book, 600_000.0, pol) if v.code == "class_drift"] == []
    r = pre(book, 600_000.0, policy=pol, buy_krw=10_000.0)
    drift = [c for c in r.checks if c.code == "class_drift"]
    assert [(c.subject, c.status, c.status_before, c.value, c.limit) for c in drift] == [
        ("stock", "ok", "ok", 100.0, 100.0)
    ]
    assert drift[0].detail_ko.startswith("가진 종목 안에서 주식은 지금 100.0%")
    assert coach.CASH_NO_TARGET_NOTE_KO in r.caveats
    cash_row = next(c for c in r.classes if c.asset_class == "cash")
    assert (cash_row.before_pct, cash_row.after_pct, cash_row.target_pct) == (None, None, None)
    plan = construct_targets(book, pol, limits, cash_known=True, cash_krw=600_000.0)
    assert plan.cash_kept and plan.class_targets == {"stock": 100.0, "crypto": None, "cash": None}
    assert plan.targets == pytest.approx({s: 1 / 12 for s in SIX})  # of everything, cash in it
    assert coach.CASH_KEPT_NOTE_KO in plan.notes
    orders = rebalance_plan(
        Book(600_000.0, {h.symbol: h.value_krw for h in book}), plan, limits, band_pt=5
    )
    assert orders == []


def test_rebalance_keeps_the_written_down_cash_and_pays_buys_from_sells():
    """A per-symbol target is a share of the invested money here, like the class target it is
    added up against: 40 / 60 of 1,000, whatever the cash."""
    book = [holding("AAA", value=700.0, target=40.0), holding("BBB", value=300.0, target=60.0)]
    pol = policy(**STOCKS_ONLY)
    plan = construct_targets(book, pol, WIDE, cash_known=True, cash_krw=1_000.0)
    assert plan.targets == pytest.approx({"AAA": 0.20, "BBB": 0.30})  # of 2,000
    # In the one line about cash, not a line of its own.
    assert plan.notes == (f"{coach.CASH_KEPT_NOTE_KO}. {coach.CASH_KEPT_SYMBOL_TARGET_NOTE_KO}",)
    orders = rebalance_plan(Book(1_000.0, {"AAA": 700.0, "BBB": 300.0}), plan, WIDE, band_pt=5)
    assert [(d.order.symbol, d.order.side, d.status) for d in orders] == [
        ("AAA", "sell", "accepted"),
        ("BBB", "buy", "accepted"),
    ]
    assert [d.notional for d in orders] == pytest.approx([300.0, 300.0])
    # The small overweights sit inside the range, so nothing is sold and nothing is bought:
    # the cash is not offered.
    hs = [
        holding("AAA", value=440.0, target=40.0),
        holding("BBB", value=440.0, target=40.0),
        holding("CCC", value=120.0, target=20.0),
    ]
    plan = construct_targets(hs, pol, WIDE, cash_known=True, cash_krw=1_000.0)
    orders = rebalance_plan(
        Book(1_000.0, {h.symbol: h.value_krw for h in hs}), plan, WIDE, band_pt=5
    )
    assert [(d.order.symbol, d.status, d.notional, d.reasons) for d in orders] == [
        ("CCC", "rejected", 0.0, ("cash_kept",))
    ]
    from app.strategy.rules import BLOCK_LABELS

    assert "현금은 그대로" in BLOCK_LABELS["cash_kept"]
    # Recorded cash the caller forgot to pass, or cash passed while none is recorded: refused.
    with pytest.raises(ValueError, match="cash_krw is needed"):
        construct_targets(hs, pol, WIDE, cash_known=True)
    with pytest.raises(ValueError, match="not recorded"):
        construct_targets(hs, pol, WIDE, cash_known=False, cash_krw=1.0)


def test_four_screens_judge_the_classes_the_same_over_random_books():
    """ISSUE-109/110: the before-buy check, the diagnosis, the rebalance and the learn page
    name the same class targets and the same classes outside, for any book, cash record and
    cash target; without a cash target the rebalance never spends the written-down cash."""
    import random

    from app.strategy.skills import class_drift_evidence

    rng = random.Random(20261210)
    seen = {"outside": 0, "inside": 0, "kept": 0, "kept_trades": 0, "cash_line": 0}
    for i in range(540):
        shape = ("stock", "crypto", "mixed")[i % 3]
        cash_target = (0.0, 10.0, 30.0)[i // 3 % 3]
        cash = (None, rng.uniform(0.0, 5e4), rng.uniform(1e6, 9e6))[i // 9 % 3]
        t_crypto = rng.choice([5.0, 20.0, 30.0])
        pol = policy(
            target_stock_pct=100.0 - t_crypto - cash_target,
            target_crypto_pct=t_crypto,
            target_cash_pct=cash_target,
            max_crypto_weight_pct=90.0,
            rebalance_band_pt=rng.choice([1.0, 5.0, 10.0]),
        )
        book = random_book(rng, shape)
        held = {h.asset_class for h in book}
        outside = {
            v.subject: (v.value, v.limit)
            for v in found_now(book, cash, pol)
            if v.code == "class_drift"
        }
        # the before-buy check, for a symbol already held (no class is added)
        h = rng.choice(book)
        r = pre(
            book,
            cash,
            symbol=h.symbol,
            asset_class=h.asset_class,
            currency=h.currency,
            policy=pol,
            buy_krw=rng.uniform(1.0, 1e6),
            cap_pct_of=no_cap,
        )
        lines = {c.subject: c for c in r.checks if c.code == "class_drift"}
        assert {s for s, c in lines.items() if c.status_before == "over"} == set(outside)
        before = {c.asset_class: (c.before_pct, c.target_before_pct) for c in r.classes}
        for cls, (value, limit) in outside.items():
            assert before[cls] == pytest.approx((value, limit))
        # the rebalance
        plan = construct_targets(book, pol, WIDE, cash_known=cash is not None, cash_krw=cash)
        assert plan.class_targets == pytest.approx(
            {c.asset_class: c.target_before_pct for c in r.classes}
        )
        assert set(lines) == {c for c, t in plan.class_targets.items() if t is not None}
        # the learn page
        e = class_drift_evidence(exposure(book, cash), pol, True, TODAY, held_classes=held)
        assert (e.level == "none") == (not outside), (e, outside)
        for cls in coach.CLASSES:
            assert (f"{coach.CLASS_LABELS_KO[cls]} " in e.lines[0].text_ko.split("현금은")[0]) == (
                cls in lines
            )
        seen["outside" if outside else "inside"] += 1
        seen["cash_line"] += "cash" in lines
        assert ("cash" in lines) == (cash is not None and cash_target > 0)
        orders = rebalance_plan(
            Book(cash or 0.0, {x.symbol: x.value_krw for x in book}),
            plan,
            WIDE,
            pol.rebalance_band_pt,
        )
        if cash_target == 0.0:
            sold = sum(d.notional for d in orders if d.order.side == "sell")
            bought = sum(d.notional for d in orders if d.order.side == "buy")
            assert bought <= sold * (1 + 1e-9), (book, cash)
            seen["kept"] += plan.cash_kept
            seen["kept_trades"] += plan.cash_kept and bought > 0
    assert all(n > 0 for n in seen.values()), seen


# --- ISSUE-112: the room takes no weight check over -----------------------------------------------


def test_room_stops_at_the_first_weight_check_it_runs_into():
    # Verifier case: stocks 77% / coins 23%, cap 20%, coin cap 30%, 80/20 ±5. YYY (8%) has
    # 150 up to its own cap, 100 up to the coin cap, and (250 − 230)/0.75 = 26.67 up to 25%
    # coins, the edge of the class range.
    book = [
        holding("AAA", value=500.0),
        holding("BBB", value=270.0),
        holding("XXX", "crypto", value=150.0, currency="KRW"),
        holding("YYY", "crypto", value=80.0, currency="KRW"),
    ]
    coin = {"symbol": "YYY", "asset_class": "crypto", "currency": "KRW"}
    r = pre(book, None, policy=policy(), buy_krw=1.0, **coin)
    assert r.room_krw == pytest.approx(20.0 / 0.75) and r.room_limit == "class_range"
    assert r.room_limit_ko == "코인 목표 비중의 허용 범위에 먼저 닿는 금액이에요"
    assert "산 뒤 코인 목표 비중의 허용 범위까지 26원 남음" in item(r, "position_cap").detail_ko
    # A wider range: the coin cap comes first, and the detail names it.
    wide = policy(rebalance_band_pt=15.0)
    r = pre(book, None, policy=wide, buy_krw=1.0, **coin)
    assert r.room_krw == pytest.approx(70.0 / 0.7) and r.room_limit == "crypto_cap"
    assert r.room_limit_ko == "코인 전체 최대 비중에 먼저 닿는 금액이에요"
    past = item(pre(book, None, policy=wide, buy_krw=150.0, **coin), "position_cap")
    assert past.status == "warn"  # the symbol's own cap is not the one that binds
    assert "코인 전체 최대 비중 안에서 살 수 있는 금액 100원보다 50원 많음" in past.detail_ko
    # A stock-only book: only the symbol cap, worded as before.
    r = pre(two_stocks(), 600.0, policy=policy(), buy_krw=50.0)
    assert (r.room_krw, r.room_limit) == (pytest.approx(100.0), "position_cap")
    assert "산 뒤 최대까지 50원 남음" in item(r, "position_cap").detail_ko
    # Withheld: no figure, so nothing it runs into first.
    held_back = pre(book, None, policy=policy(), reduce_symbols=["YYY"], **coin)
    assert (held_back.room_krw, held_back.room_limit, held_back.room_limit_ko) == (None,) * 3


def test_no_room_left_names_the_limit_already_reached():
    # Coins are exactly at 25%, the edge of 20 ± 5 (and stocks at 75, the lower edge of 80 ± 5,
    # with two classes the two edges meet): nothing more fits, so no "금액이에요".
    book = [
        holding("AAA", value=750.0),
        holding("XXX", "crypto", value=125.0, currency="KRW"),
        holding("YYY", "crypto", value=125.0, currency="KRW"),
    ]
    coin = {"symbol": "YYY", "asset_class": "crypto", "currency": "KRW"}
    r = pre(book, None, policy=policy(), buy_krw=10.0, **coin)
    assert r.room_krw == pytest.approx(0.0, abs=1e-9) and r.room_limit == "class_range"
    assert r.room_limit_ko in {
        "이미 코인 목표 비중의 허용 범위에 닿아 있어요",
        "이미 주식 목표 비중의 허용 범위에 닿아 있어요",
    }
    # One won of room still has an amount to name.
    r = pre(book, None, policy=policy(rebalance_band_pt=5.1), buy_krw=10.0, **coin)
    assert r.room_krw >= 1.0 and r.room_limit_ko.endswith("먼저 닿는 금액이에요")


def test_buying_the_whole_room_takes_no_weight_check_over(clean_env):
    """Random books on the three presets, with and without cash and a cash target: after a buy
    of exactly `room_krw` no cap line and no class line is newly outside by this buy."""
    import random

    rng = random.Random(112)
    seen = {"position_cap": 0, "crypto_cap": 0, "class_range": 0}
    settings = config()
    for i in range(1_500):
        pol = coach.preset_policy(coach.PRESET_NAMES[i % 3], settings)
        if i % 4 == 0:
            pol = policy(**POLICY_70_20_10, rebalance_band_pt=rng.choice([2.0, 5.0, 10.0]))
        book = random_book(rng, rng.choice(["stock", "crypto", "mixed", "mixed"]))
        cash = rng.choice([None, 0.0, rng.uniform(0.0, 3e6)])
        limits = pol.limits(RiskLimits())
        sym, cls, cur = rng.choice(
            [(h.symbol, h.asset_class, h.currency) for h in book]
            + [("NEW", "stock", "USD"), ("NEWC", "crypto", "KRW")]
        )
        args = {
            "symbol": sym,
            "asset_class": cls,
            "currency": cur,
            "policy": pol,
            "cap_pct_of": lambda s, lim=limits: lim.symbol_cap(s) * 100,
            "reduce_symbols": coach.rebalance_reduces(book, cash, pol, limits),
        }
        room = pre(book, cash, buy_krw=1.0, **args).room_krw
        if room is None or room < 1.0:
            continue
        r = pre(book, cash, buy_krw=room, **args)
        seen[r.room_limit] += 1
        for c in r.checks:
            if c.code in ("position_cap", "crypto_cap", "class_drift"):
                newly = c.status == "over" and c.status_before != "over" and c.effect == "worse"
                assert not newly, (i, room, r.room_limit, c)
        assert r.room_after_krw == pytest.approx(0.0, abs=1e-6)
        # and one that is 1% larger does take one over: the room is the largest such buy
        bigger = pre(book, cash, buy_krw=room * 1.01 + 1.0, **args)
        assert any(
            c.status == "over" and c.code in ("position_cap", "crypto_cap", "class_drift")
            for c in bigger.checks
        )
    assert all(n > 20 for n in seen.values()), seen


def test_rebalance_notes_say_what_the_orders_leave_unsaid():
    """ISSUE-112 (b)(c): the class is judged as a whole, the orders symbol by symbol."""
    pol = policy()  # 80 / 20, ±5

    def notes(book):
        plan = construct_targets(book, pol, WIDE, cash_known=False)
        orders = rebalance_plan(
            Book(0.0, {h.symbol: h.value_krw for h in book}), plan, WIDE, pol.rebalance_band_pt
        )
        return orders, coach.rebalance_notes(book, plan, orders, pol, None, WIDE)

    # Coins 26% against 20%, each 3 points over: outside as a class, nothing to reduce.
    book = [
        holding("AAA", value=740.0),
        holding("XXX", "crypto", value=130.0, currency="KRW"),
        holding("YYY", "crypto", value=130.0, currency="KRW"),
    ]
    orders, said = notes(book)
    assert not any(d.order.side == "sell" for d in orders)
    assert said == (
        "가진 종목 안에서 주식 비중은 목표보다 적게, 코인 비중은 목표보다 많게 남아요. "
        "목표보다 많은 종목은 모두 그대로 두는 범위 안이라, 줄여서 늘릴 돈으로 쓰지 않았어요",
    )
    # Stocks 90% against 80% and AAA short of its own 50%: AAA takes BBB's place.
    book = [
        holding("AAA", value=300.0, target=50.0),
        holding("BBB", value=600.0),
        holding("XXX", "crypto", value=100.0, currency="KRW"),
    ]
    orders, said = notes(book)
    assert {(d.order.symbol, d.order.side) for d in orders} >= {("AAA", "buy"), ("BBB", "sell")}
    assert said == (
        "AAA 늘리기는 주식 전체를 늘리는 게 아니라, 주식 안에서 종목끼리 몫을 옮기는 거예요",
    )
    # Inside its range: nothing to explain.
    book = [holding("AAA", value=800.0), holding("XXX", "crypto", value=200.0, currency="KRW")]
    assert notes(book)[1] == ()


# --- ISSUE-113: a first buy of a class is measured against one target -----------------------------


def test_a_first_buy_that_moves_toward_the_new_target_does_not_push_it_out():
    pol = policy()  # 80 / 20
    coin = {"symbol": "XXX", "asset_class": "crypto", "currency": "KRW", "policy": pol}
    book = [holding(s, value=200_000.0) for s in SIX[:5]]
    r = pre(book, None, buy_krw=10_000.0, **coin)
    for cls in ("stock", "crypto"):
        line = item(r, "class_drift", cls)
        assert (line.status, line.status_before, line.effect) == ("over", "ok", "better")
        assert line.detail_ko.endswith(coach.PRETRADE_RETARGET_OUT_BETTER_KO)
        assert "벗어나요" not in line.detail_ko
    assert (r.status_from_buy, r.already_outside) == ("ok", 0)
    # Coins only, a first stock: the same on the other side.
    coins = [holding("XXX", "crypto", value=500_000.0, currency="KRW")]
    r = pre(coins, None, policy=pol, buy_krw=50_000.0)
    assert {item(r, "class_drift", c).effect for c in ("stock", "crypto")} == {"better"}
    # A class already held that the buy really takes out of its range: as before.
    mixed = [holding("AAA", value=840.0), holding("XXX", "crypto", value=160.0, currency="KRW")]
    r = pre(mixed, None, policy=pol, buy_krw=200.0, cap_pct_of=no_cap)
    stock = item(r, "class_drift", "stock")
    assert (stock.status, stock.status_before, stock.effect) == ("over", "ok", "worse")
    assert stock.detail_ko.endswith(coach.PRETRADE_PUSHED_OUT_KO)
    assert r.status_from_buy == "over"


# --- ISSUE-114: a total that leaves symbols out says so, and claims no direction from it ----------


def test_stop_total_does_not_read_nearer_when_the_bought_loss_is_not_counted():
    book, stop = under_stop_aaa()
    r = pre(
        book,
        None,
        buy_krw=50_000.0,
        total_risk_pct_equity=10.0,
        stop_basis=stop,
        cap_pct_of=no_cap,
        below_stop_symbols=["AAA"],
    )
    line = item(r, "total_risk")
    assert (line.status, line.status_before, line.effect) == ("over", "over", "unknown")
    assert "가까워져요" not in line.detail_ko and line.value < 10.0
    assert r.total_risk_left_out == 1
    assert coach.pretrade_effect_label_ko("total_risk", line.effect) == "확인 못 함"


def test_the_stop_total_violation_names_how_many_it_leaves_out():
    book = two_stocks()

    def detail(count):
        found = found_now(book, None, policy(), below_stop_count=count, total_risk=12.0)
        return next(v.detail for v in found if v.code == "total_risk_over_cap")

    assert detail(2).startswith("손절선 아래 2종목은 빼고 모든 손절선에 닿으면 전체의 12.0%")
    assert detail(0).startswith("모든 손절선에 닿으면 전체의 12.0%")


def test_a_price_on_the_stop_line_to_the_last_digit_is_under_it_as_in_the_rule_check():
    """33.33 × (1 − 7%) is 30.996899999999997 in floats: the rule check calls 30.9969 "under"
    with its 1e-12 slack, and so does the before-buy check."""
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate

    price, avg = 30.9969, 33.33
    assert avg * (1 - 7.0 / 100) < price
    frame = pd.DataFrame({"date": [date(2026, 1, 2)], "close": [price]})
    rules = RuleSettings(cut_loss_pct=7.0, trailing_drop_pct=20.0)
    p = PositionView("AAA", "stock", 10, avg, price, 10.0)
    assert evaluate(p, frame, rules, LimitState()).below_stop is True
    book = [held_aaa(10, price), holding("BBB", value=1_000_000.0)]
    r = pre(
        book,
        None,
        buy_krw=1_000.0,
        cut_loss_pct=7.0,
        stop_basis=basis(10, avg, price, price),
        below_stop_symbols=["AAA"],
    )
    assert r.below_stop_before is True and item(r, "below_stop").status == "over"


def test_drawdown_sentence_claims_no_choice_the_reader_did_not_make():
    """ISSUE-117: it shows before a standard was saved too."""
    import inspect

    assert "적어 둔 견딜 수 있는" not in inspect.getsource(coach)


# --- ISSUE-123: one share and one "near / over" against the one-stock cap -------------------------


def test_every_check_gives_the_same_verdict_on_the_one_stock_cap():
    """Random books on the three presets, with no, little or much cash, some weights put right
    on the cap or on 90% of it: the rule check, the diagnosis, the before-buy check and the
    learn page (habit and week) agree on over and near for every holding, and a holding over
    its cap never comes with an amount that can still be added."""
    import random

    from app.services.learn import build_watch
    from app.strategy.caps import holding_shares
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate
    from app.strategy.skills import concentration_evidence

    rng = random.Random(123)
    settings = config()
    frame = pd.DataFrame({"date": [TODAY - timedelta(days=1)], "close": [100.0]})
    seen = {"ok": 0, "warn": 0, "over": 0, "flipped by cash": 0}
    for i in range(400):
        pol = coach.preset_policy(coach.PRESET_NAMES[i % 3], settings)
        limits = pol.limits(RiskLimits())
        book = random_book(rng, rng.choice(["stock", "crypto", "mixed"]))
        cash = (None, rng.uniform(0.0, 5e4), rng.uniform(1e6, 2e7))[i // 3 % 3]
        if i % 5 == 0 and len(book) > 1:  # the first one exactly on the cap, or on its 90%
            cap = limits.symbol_cap(book[0].symbol) * rng.choice([1.0, 0.9])
            rest = sum(h.value_krw for h in book[1:]) + (cash or 0.0)
            edge = rest * cap / (1 - cap)
            book[0] = holding(
                book[0].symbol, book[0].asset_class, value=edge, currency=book[0].currency
            )
        shares = holding_shares({h.symbol: h.value_krw for h in book}, cash)
        rows = []
        for h in book:
            view = PositionView(
                h.symbol, h.asset_class, 1.0, 100.0, 100.0, shares[h.symbol], 0, h.currency
            )
            check = evaluate(view, frame, RuleSettings(), LimitState(limits=limits))
            rows.append(asdict(check) | {"weight_pct": shares[h.symbol]})
        verdict = {r["symbol"]: r["cap_status"] for r in rows}
        over = {s for s, v in verdict.items() if v == "over"}

        found = violations(
            pol, weights(book, cash), exposure(book, cash), None, None, None, TODAY, False, limits
        )
        assert {v.subject for v in found if v.code == "position_over_cap"} == over
        reduce = coach.rebalance_reduces(book, cash, pol, limits)
        for h in book:
            r = pre(
                book,
                cash,
                symbol=h.symbol,
                asset_class=h.asset_class,
                currency=h.currency,
                policy=pol,
                cap_pct_of=lambda s, lim=limits: lim.symbol_cap(s) * 100,
                reduce_symbols=reduce,
            )
            assert item(r, "position_cap").status_before == verdict[h.symbol], (i, h.symbol)
            if h.symbol in over:
                assert r.room_krw is None or r.room_krw <= 0, (i, h.symbol, r.room_krw)
        habit = concentration_evidence(
            book, cash, pol, lambda s, lim=limits: lim.symbol_cap(s) * 100, TODAY
        )
        assert not over or habit.level in ("some", "strong")
        week = build_watch(
            today=TODAY,
            days=7,
            events=[],
            checks=rows,
            closures=[],
            pending_actions=0,
            suspicious_count=0,
            kill_tripped=False,
            cash_missing=False,
            cash_stale=False,
            stale_symbols=[],
        )
        assert {w.symbol for w in week if w.title_ko.endswith("최대 비중 넘음")} == over
        near = {s for s, v in verdict.items() if v == "warn"}
        assert {w.symbol for w in week if w.kind == "near_cap"} == near
        alone = holding_shares({h.symbol: h.value_krw for h in book})
        for s, v in verdict.items():
            seen[v] += 1
            cap_pct = limits.symbol_cap(s) * 100
            seen["flipped by cash"] += v != "over" and alone[s] > cap_pct + 1e-9
    assert all(n > 20 for n in seen.values()), seen


def test_server_sentences_name_the_holdings_value_not_the_money_put_in():
    """ISSUE-124: "투자한 돈" read as the money put in; the figure is today's value."""
    import inspect

    from app.strategy import rules as rules_module
    from app.strategy import skills

    for module in (coach, skills, rules_module):
        source = inspect.getsource(module)
        assert "투자한 돈" not in source and "투자금" not in source, module.__name__
    r = pre(two_stocks(), None, policy=policy())
    assert any("산 뒤 전체 = 가진 종목의 지금 가치 + 매수 금액" in c for c in r.caveats)


def test_the_below_stop_line_says_which_stop_set_it_as_the_rule_check_does():
    """ISSUE-121: 7% under the average cost yet under the stop line: the recent high set it."""
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate

    for avg, price, high, name in ((100.0, 93.0, 130.0, "trailing"), (150.0, 110, 150, "avg_cost")):
        frame = pd.DataFrame({"date": [date(2026, 1, 2)], "close": [high]})
        view = PositionView("AAA", "stock", 10, avg, price, 10.0)
        check = evaluate(view, frame, RuleSettings(), LimitState())
        assert (check.below_stop, check.stop_basis) == (True, name)
        book = [held_aaa(10, price), holding("BBB", value=1_000_000.0)]
        stop = basis(10, avg, price, high)
        r = pre(book, None, buy_krw=10_000.0, cap_pct_of=no_cap, stop_basis=stop)
        said = item(r, "below_stop").detail_ko
        assert f", {coach.STOP_BASIS_NAMES_KO[name]}). " in said, said


def test_preset_crypto_stops_fall_back_to_the_stock_distances():
    from dataclasses import replace

    p = coach.PRESETS["normal"]
    assert coach.preset_crypto_stops(p) == (25.0, 30.0)
    bare = replace(p, crypto_cut_loss_pct=None, crypto_trailing_drop_pct=None)
    assert coach.preset_crypto_stops(bare) == (p.cut_loss_pct, p.trailing_drop_pct)


# --- ISSUE-126, 127, 131, 132: the caps are limits, the same ones everywhere ----------------------


def rebalance_of(book, cash, pol, limits):
    """(plan, book before, decisions, book after, notes) as the rebalance answer builds them."""
    plan = construct_targets(book, pol, limits, cash_known=cash is not None, cash_krw=cash)
    before = Book(cash or 0.0, {h.symbol: h.value_krw for h in book})
    orders = rebalance_plan(before, plan, limits, pol.rebalance_band_pt)
    after = coach.book_after(before, orders)
    return plan, before, orders, after, coach.rebalance_notes(book, plan, orders, pol, cash, limits)


def test_a_symbol_above_its_cap_by_less_than_the_difference_comes_down_to_the_cap():
    # Stocks only, cap 20: AAA 24% is above its cap by 4 points, inside the 5 of the band.
    pol = policy()
    limits = RiskLimits()
    book = [holding("AAA", value=240.0)] + [holding(s, value=190.0) for s in SIX[1:5]]
    plan, before, orders, after, notes = rebalance_of(book, None, pol, limits)
    (sell,) = orders
    assert (sell.order.symbol, sell.order.side, sell.status) == ("AAA", "sell", "accepted")
    assert sell.notional == pytest.approx(40.0)
    assert after.positions["AAA"] / after.equity == pytest.approx(0.20)
    rows = coach.rebalance_order_notes(plan, before, orders, limits, pol.rebalance_band_pt)
    assert rows == {"AAA": "한 종목 최대 비중을 넘은 만큼만 줄여요"}
    # 40 of 1,000 stays cash; without it in the whole AAA reads 200 / 960 = 20.8%. One line.
    assert notes == (
        "모두 맞추고 나면 전체의 4.0%는 현금으로 남아요. 남은 돈을 어디에 넣을지는 정하지 "
        "않아요. 맞춘 뒤에는 남은 돈을 세부 조정의 현금 칸에 더해 주세요. 그러지 않으면 AAA "
        "비중이 최대 비중보다 많다고 나와요",
    )
    # With cash written down the share after is the one beside "현금" on the same screen.
    *_, after, notes = rebalance_of(book, 100.0, pol, limits)
    share = after.cash / after.equity * 100
    assert notes == (
        f"줄이고 남은 돈이 현금에 더해져, 현금이 전체의 {share:.1f}%가 돼요. "
        "남은 돈을 어디에 넣을지는 정하지 않아요",
    )


def test_coins_over_their_cap_together_share_the_excess():
    # Coins 34% against a 30% cap (target 25), each one's own gap inside the band. The gaps
    # above the targets are 3 + 4 + 2 = 9 points; 4 of them have to go, in that proportion.
    pol = policy(target_stock_pct=75.0, target_crypto_pct=25.0, max_crypto_weight_pct=30.0)
    coins = {"XXX": 100.0, "YYY": 140.0, "ZZZ": 100.0}
    target = {"XXX": 7.0, "YYY": 10.0, "ZZZ": 8.0}
    book = [holding(s, value=165.0) for s in SIX[:4]] + [
        holding(s, "crypto", value=v, target=target[s], currency="KRW") for s, v in coins.items()
    ]
    limits = pol.limits(RiskLimits())
    plan, before, orders, after, notes = rebalance_of(book, None, pol, limits)
    sold = {d.order.symbol: d.notional for d in orders}
    assert sold == {
        "XXX": pytest.approx(40 * 3 / 9),
        "YYY": pytest.approx(40 * 4 / 9),
        "ZZZ": pytest.approx(40 * 2 / 9),
    }
    assert sum(after.positions[s] for s in coins) / after.equity == pytest.approx(0.30)
    rows = coach.rebalance_order_notes(plan, before, orders, limits, pol.rebalance_band_pt)
    assert set(rows.values()) == {"코인 전체가 최대 비중을 넘은 만큼 나눠서 줄여요"}
    assert any("코인 전체 비중이 최대 비중보다 많다고" in n for n in notes)


def test_an_increase_under_the_stop_line_carries_a_note():
    pol = policy()
    book = [holding("AAA", value=300.0, target=60.0), holding("BBB", value=700.0)]
    plan, before, orders, *_ = rebalance_of(book, None, pol, WIDE)
    assert {d.order.side for d in orders if d.order.symbol == "AAA"} == {"buy"}
    rows = coach.rebalance_order_notes(plan, before, orders, WIDE, 5.0, ["AAA", "BBB"])
    assert rows == {"AAA": "지금 손절선 아래인 종목이에요. 늘리기 전에 손절선부터 확인해 보세요"}
    assert coach.rebalance_order_notes(plan, before, orders, WIDE, 5.0) == {}


def test_the_per_order_maximum_that_leaves_a_class_outside_says_the_rest_is_for_next_time():
    # Coins 60 of 100 against 20: one stock buy stops at 5%, so coins come down to their cap of
    # 30 and no further, the sale money past the buy being cash already.
    pol = policy(max_crypto_weight_pct=30.0)
    book = [holding("AAA", value=400.0), holding("XXX", "crypto", value=600.0, currency="KRW")]
    said = "나머지는 다음에 이어서 맞추면 돼요"
    tight = RiskLimits(max_position_weight=1.0, max_order_fraction=0.05)
    *_, notes = rebalance_of(book, 0.0, replace_targets(pol, 70, 20, 10), tight)
    (note,) = [n for n in notes if said in n]
    assert note.startswith("주식 비중은 목표보다 적게, 코인·현금 비중은 목표보다 많게 남아요. ")
    assert "한 번에 살 수 있는 최대 금액까지만" in note
    *_, notes = rebalance_of(book, 0.0, replace_targets(pol, 70, 20, 10), WIDE)
    assert not any(said in n for n in notes)


def test_a_class_still_above_after_sells_down_to_a_cap_says_why_the_rest_stays():
    # Stocks 91% against 80 ± 5: only AAA is above its cap (23% of 20%), the others' own gaps
    # are inside the difference, and the 3 points AAA brings in are all the coin can buy with.
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 80, 20, 0)
    book = [holding("AAA", value=230.0), *(holding(s, value=136.0) for s in SIX[1:6])]
    book += [holding("XXX", "crypto", value=90.0, currency="KRW")]
    *_, orders, after, notes = rebalance_of(book, None, pol, pol.limits(RiskLimits()))
    assert [(d.order.symbol, d.order.side) for d in orders] == [("AAA", "sell"), ("XXX", "buy")]
    assert after.positions["XXX"] / after.equity == pytest.approx(0.12)
    assert notes == (
        "가진 종목 안에서 주식 비중은 목표보다 많게, 코인 비중은 목표보다 적게 남아요. "
        "맞추고 나면 목표보다 많은 종목은 모두 그대로 두는 범위 안이라, 더 줄여서 늘릴 돈을 "
        "만들지는 않았어요",
    )


def test_no_order_at_all_still_says_which_classes_are_outside():
    # Cash 40% against 20 ± 5, and every holding within 5 points of its own target.
    pol = replace_targets(policy(), 60, 20, 20)
    book = [holding(s, value=90.0) for s in SIX[:5]]
    book += [holding("XXX", "crypto", value=150.0, currency="KRW")]
    *_, orders, _after, notes = rebalance_of(book, 400.0, pol, pol.limits(RiskLimits()))
    assert orders == []
    assert notes == (
        "주식 비중은 목표보다 적게, 현금 비중은 목표보다 많게 남아요. "
        "종목마다 보면 목표와 벌어진 정도가 그대로 두는 범위 안이라서예요",
    )


def replace_targets(pol, stock, crypto, cash):
    from dataclasses import replace

    return replace(
        pol,
        target_stock_pct=float(stock),
        target_crypto_pct=float(crypto),
        target_cash_pct=float(cash),
    )


def test_cash_under_its_range_withholds_the_room():
    # ISSUE-132 (b): 30 / 1,000 = 3% of cash against 20% ± 5.
    pol = replace_targets(policy(), 60, 20, 20)
    book = [
        *(holding(s, value=153.0) for s in SIX[:5]),
        holding("XXX", "crypto", value=205.0, currency="KRW"),
    ]
    r = pre(book, 30.0, buy_krw=10.0, policy=pol, symbol="FFF")
    assert item(r, "class_drift", "stock").status_before == "over"
    assert r.room_withheld == "class_over"  # the class reason comes first
    pol = replace_targets(policy(), 60, 20, 20)
    book = [
        *(holding(s, value=130.0) for s in SIX[:5]),
        holding("XXX", "crypto", value=220.0, currency="KRW"),
    ]
    r = pre(book, 130.0, buy_krw=10.0, policy=pol, symbol="FFF")
    assert (r.room_krw, r.room_withheld) == (None, "cash_under")
    assert r.room_withheld_ko == (
        "현금 비중이 이미 목표보다 적어 더 넣을 수 있는 돈을 계산하지 않아요"
    )
    assert r.room_withheld_ko in item(r, "position_cap").detail_ko
    # No cash target: cash has no range to be under.
    assert pre(book, 130.0, buy_krw=10.0, policy=policy(), symbol="FFF").room_withheld is None


def test_a_line_whose_effect_is_unknown_is_not_counted_as_outside_already():
    # ISSUE-128: AAA sits under its stop, so its loss is left out of a total that is over.
    book = [held_aaa(10, 100.0), holding("BBB", value=1_000_000.0)]
    r = pre(
        book,
        None,
        buy_krw=10_000.0,
        policy=policy(),
        cap_pct_of=no_cap,
        stop_basis=basis(10, 150.0, 100.0, 150.0),
        below_stop_symbols=["AAA"],
        total_risk_pct_equity=12.0,
    )
    line = item(r, "total_risk")
    assert (line.status_before, line.status, line.effect) == ("over", "over", "unknown")
    others = [
        c
        for c in r.checks
        if (c.status_before, c.status) == ("over", "over") and c.effect in ("same", "better")
    ]
    assert r.already_outside == len(others) and line not in others


def test_the_stop_total_names_its_whole_when_cash_is_written_down():
    pol = policy()
    book = two_stocks()

    def said(cash):
        record = None if cash is None else CashRecord(krw=cash, as_of=TODAY)
        found = violations(
            pol, weights(book, cash), exposure(book, cash), None, 12.0, record, TODAY, False, WIDE
        )
        return next(v.detail for v in found if v.code == "total_risk_over_cap")

    assert "모든 손절선에 닿으면 전체의 12.0%를" in said(None)
    assert "모든 손절선에 닿으면 현금을 뺀 가진 종목의 12.0%를" in said(100.0)


@pytest.mark.parametrize("cash_target", [0.0, 20.0])
@pytest.mark.parametrize("preset", coach.PRESET_NAMES)
def test_random_books_end_inside_the_caps_and_every_place_names_the_same_cap(
    preset, cash_target, monkeypatch
):
    """The mistake that came back three times: one place's idea of a cap. Random books of an
    index fund, several stocks and two or three coins, with no, some and a lot of cash:
    (i) the book after every rebalance order, judged again, is above no cap, and a row left as
        it is never was;
    (ii) nobody holds a buy back for the weight of a symbol another place calls inside;
    (iii) the rule check, the diagnosis, the before-buy check, the learn page and the
        glossary example name the same cap for a symbol."""
    import random
    from types import SimpleNamespace

    from app.services import glossary as gs
    from app.strategy.caps import holding_shares, limit_status
    from app.strategy.rules import LimitState, PositionView, RuleSettings, evaluate
    from app.strategy.skills import concentration_evidence

    settings = config()
    current = replace_targets(Policy.from_config(settings), 80 - cash_target, 20, cash_target)
    pol = coach.preset_policy(preset, settings, current)
    limits = pol.limits(RiskLimits())
    frame = pd.DataFrame({"date": [TODAY - timedelta(days=1)], "close": [100.0]})
    card = gs.GlossaryService(
        None, None, SimpleNamespace(db=None, market=None, settings=None, get_policy=dict)
    )
    monkeypatch.setattr(gs, "effective_limits", lambda db, s: limits)

    def cap_of(symbol: str) -> float:
        return limits.symbol_cap(symbol) * 100

    def view(h, share):
        return PositionView(h.symbol, h.asset_class, 1.0, 100.0, 100.0, share, 0, h.currency)

    rng = random.Random(f"{preset}{cash_target}")
    seen = {"reduced to a cap": 0, "coins shared": 0, "inside, near": 0, "still over": 0}
    for i in range(240):
        names = ["SPY", *SIX[: rng.randint(2, 6)]]
        book = [holding(s, value=10 ** rng.uniform(4.5, 6.5)) for s in names]
        book += [
            holding(s, "crypto", value=10 ** rng.uniform(4.0, 6.0), currency="KRW")
            for s in ("XXX", "YYY", "ZZZ")[: rng.randint(2, 3)]
        ]
        invested = sum(h.value_krw for h in book)
        cash = (None, invested * rng.uniform(0.0, 0.3), invested * rng.uniform(1.0, 5.0))[i % 3]
        where = (preset, cash_target, i)
        shares = holding_shares({h.symbol: h.value_krw for h in book}, cash)

        # (i) after every order nothing is above a cap
        plan, before, orders, after, notes = rebalance_of(book, cash, pol, limits)
        assert after.equity == pytest.approx(before.equity), where
        assert min(after.positions.values()) >= 0 and after.cash >= -1e-6, where
        for s, value in after.positions.items():
            assert limit_status(value / after.equity * 100, cap_of(s)) != "over", (where, s)
        coins = sum(after.positions.get(s, 0.0) for s in plan.crypto)
        assert limit_status(coins / after.equity * 100, pol.max_crypto_weight_pct) != "over", where
        left = [
            holding(h.symbol, h.asset_class, value=after.positions[h.symbol], currency=h.currency)
            for h in book
            if h.symbol in after.positions
        ]
        again = violations(
            pol,
            weights(left, after.cash),
            exposure(left, after.cash),
            None,
            None,
            None,
            TODAY,
            False,
            limits,
        )
        assert not {v.code for v in again} & {"position_over_cap", "crypto_over_cap"}, where
        for d in orders:
            assert d.order.side == "buy" or d.status == "accepted", where
        moved = {d.order.symbol for d in orders}
        for s in shares:
            assert s in moved or limit_status(shares[s], cap_of(s)) != "over", (where, s)
        # The leftover sentence is the book's own cash, and the unwritten leftover is said.
        pct = f"{after.cash / after.equity * 100:.1f}%"
        grew = after.cash - before.cash >= 1.0 and after.cash / after.equity >= 5e-4
        said = [n for n in notes if "현금으로 남아요" in n or "현금에 더해져" in n]
        assert (len(said) == 1 and pct in said[0]) if grew else not said, (where, notes)
        alone = holding_shares(after.positions)
        still = {s for s in alone if limit_status(alone[s], cap_of(s)) == "over"}
        warned = [n for n in notes if "현금 칸에 더해 주세요" in n]
        if cash is None and grew and still:
            top = max(alone[s] for s in still)
            heaviest = [s for s in still if alone[s] > top - 1e-5]  # some share a cap
            counted = any(f"{s} 등 {len(still)}개" in warned[0] for s in heaviest)
            named = all(s in warned[0] for s in still) if len(still) <= 3 else counted
            assert len(warned) == 1 and named, (where, warned)
            seen["still over"] += 1
        if any(g > 1e-6 for g in coach._class_gaps(pol, plan, after, cash is not None).values()):
            assert notes, (where, "a class ends outside its range and nothing says so")
        rows = coach.rebalance_order_notes(plan, before, orders, limits, pol.rebalance_band_pt)
        seen["reduced to a cap"] += sum("한 종목" in n for n in rows.values())
        seen["coins shared"] += sum("코인 전체" in n for n in rows.values())
        # (iv) ISSUE-136: one rebalance followed is the end of it. Asked again with the leftover
        # written down as cash: no order unless a per-order maximum cut the first, and then
        # never one that turns a first-round order back (ISSUE-138 d: with a cash target too).
        # Not with a cash target and cash not written down: writing the leftover down is the
        # first the app hears of cash, which then has a target to meet.
        _, _, second, _, _ = rebalance_of(left, after.cash, pol, limits)
        tiny = 1e-6 * after.equity
        first = {d.order.symbol: d.order.side for d in orders if d.notional > tiny}
        moves = [d for d in second if d.notional > tiny]
        clipped = any(r.startswith("max_order") for d in orders for r in d.reasons)
        if cash_target == 0.0 or cash is not None:
            assert clipped or not moves, (where, moves)
            assert all(first.get(d.order.symbol, d.order.side) == d.order.side for d in moves), (
                where
            )
        # (v) without a cash target, or with cash not written down, buys are paid by the sells
        bought = sum(d.notional for d in orders if d.order.side == "buy")
        sold = sum(d.notional for d in orders if d.order.side == "sell")
        if cash_target == 0.0 or cash is None:
            assert bought <= sold + tiny, where
        # (vi) every class still outside its range is named with "목표" in one sentence
        sentences = [s for n in notes for s in n.split(". ")]
        for c, gap in coach._class_gaps(pol, plan, after, cash is not None).items():
            if gap > 1e-6:
                label = coach.CLASS_LABELS_KO[c]
                assert any(f"{label}" in s and "목표" in s for s in sentences), (where, c, notes)

        # (ii) and (iii), symbol by symbol
        reduce = coach.rebalance_reduces(book, cash, pol, limits)
        assert reduce == {d.order.symbol for d in orders if d.order.side == "sell"}
        diagnosed = violations(
            pol, weights(book, cash), exposure(book, cash), None, None, None, TODAY, False, limits
        )
        over = {v.subject: v.limit for v in diagnosed if v.code == "position_over_cap"}
        for h in book:
            s = h.symbol
            checked = evaluate(view(h, shares[s]), frame, RuleSettings(), LimitState(limits=limits))
            named = shares[s] + checked.weight_room_pt - checked.over_cap_pt
            r = pre(
                book,
                cash,
                symbol=s,
                asset_class=h.asset_class,
                currency=h.currency,
                policy=pol,
                cap_pct_of=cap_of,
                reduce_symbols=reduce,
            )
            line = item(r, "position_cap")
            assert named == pytest.approx(cap_of(s)), (where, s)
            assert r.cap_pct == line.limit == pytest.approx(named), (where, s)
            assert line.status_before == checked.cap_status, (where, s)
            assert (s in over) == (checked.cap_status == "over"), (where, s)
            if s in over:
                assert over[s] == pytest.approx(named)
                assert s in reduce, (where, s)
            at_cap = shares[s] >= cap_of(s) - 1e-9
            weight_codes = {"max_position_weight", "max_index_fund_weight"}
            assert bool(weight_codes & set(checked.blocked_by)) == at_cap, (where, s)
            assert (rows.get(s) or "").startswith("한 종목") <= at_cap, (where, s)
            if r.room_withheld is None and not at_cap and r.room_limit == "position_cap":
                assert r.room_krw > 0, (where, s)
            seen["inside, near"] += checked.cap_status == "warn"

        # The learn habit and the glossary card name the largest holding beside its cap.
        top = max(book, key=lambda h: h.value_krw)
        habit = concentration_evidence(book, cash, pol, cap_of, TODAY)
        assert f"최대 비중 {cap_of(top.symbol):g}%" in habit.lines[0].text_ko, (where, habit)
        monkeypatch.setattr(gs, "recorded_cash_krw", lambda db, m, cash=cash: cash)
        lines = card._concentration(
            "weight",
            [
                SimpleNamespace(
                    symbol=h.symbol,
                    weight=h.value_krw / invested * 100,
                    market_value_krw=h.value_krw,
                )
                for h in book
            ],
        ).lines_ko
        assert lines[0].startswith(f"가장 큰 종목은 {top.symbol}, ")
        assert f" {cap_of(top.symbol):g}%예요." in lines[1], (where, lines)
    assert seen["reduced to a cap"] > 20 and seen["inside, near"] > 20, seen
    assert seen["still over"] > 20, seen
    # "보통" aims coins 10 points under their cap, more than the allowed difference.
    assert seen["coins shared"] > 5 or preset == "normal", seen


# --- ISSUE-136, 138: one rebalance is the end of it, and it says little ---------------------------


@pytest.mark.parametrize("cash", [None, 0.0])
def test_following_the_rebalance_once_leaves_nothing_to_do(cash):
    # AAA 80% (cap 20) and XXX 20% on its 20% target. XXX is not below its target, so nothing
    # can be bought: only AAA's excess is sold, and XXX is not touched by the second pass.
    settings = config()
    pol = coach.preset_policy("normal", settings, Policy.from_config(settings))
    limits = pol.limits(RiskLimits())
    book = [holding("AAA", value=800_000.0)]
    book += [holding("XXX", "crypto", value=200_000.0, currency="KRW")]
    _, _, orders, after, notes = rebalance_of(book, cash, pol, limits)
    (sell,) = [d for d in orders if d.notional > 1]
    assert (sell.order.symbol, sell.order.side) == ("AAA", "sell")
    assert sell.notional == pytest.approx(600_000.0)
    assert after.cash == pytest.approx(600_000.0)
    # Stocks end outside their range and the sentence gives the cap as the reason.
    assert any("주식 비중은 목표보다 적게" in n for n in notes), notes
    assert any(
        n.endswith("지금 가진 종목으로는 최대 비중까지만 담을 수 있어서예요") for n in notes
    ), notes
    left = [
        holding(h.symbol, h.asset_class, value=after.positions[h.symbol], currency=h.currency)
        for h in book
    ]
    _, _, second, _, _ = rebalance_of(left, after.cash, pol, limits)
    assert [d for d in second if d.notional > 1] == []


@pytest.mark.parametrize("preset", coach.PRESET_NAMES)
def test_the_rebalance_notes_stay_short(preset):
    """At most four lines with the fee line the service adds (ISSUE-136), or five when stocks or
    coins trade places inside their class, without a target of one's own on a symbol."""
    import random

    settings = config()
    pol = coach.preset_policy(preset, settings, Policy.from_config(settings))
    limits = pol.limits(RiskLimits())
    rng = random.Random(f"short {preset}")
    moved = coach.REBALANCE_WITHIN_CLASS_KO.split("{cls}")[-1]
    for i in range(300):
        book = random_book(rng, ("mixed", "stock", "crypto")[i % 3])
        invested = sum(h.value_krw for h in book)
        for cash in (None, invested * rng.uniform(0.0, 1.0)):
            plan, *_, notes = rebalance_of(book, cash, pol, limits)
            lines = (*plan.notes, *notes)
            inside = sum(n.endswith(moved) for n in lines)
            assert inside <= 1 and len(lines) + 1 - inside <= 4, (preset, i, lines)
            assert len(set(lines)) == len(lines), lines
            assert not any(n.endswith("니다") for n in lines), lines


ONE_ORDER = RiskLimits(max_order_fraction=1.0)


def won(**values: float) -> list[HoldingView]:
    """Holdings by value; XXX, YYY and ZZZ are coins."""
    coins = ("XXX", "YYY", "ZZZ")
    return [
        holding(s, "crypto", value=v, currency="KRW") if s in coins else holding(s, value=v)
        for s, v in values.items()
    ]


def amounts(orders) -> dict[str, float]:
    return {
        d.order.symbol: d.notional if d.order.side == "buy" else -d.notional
        for d in orders
        if d.notional > 0
    }


def test_the_reason_for_a_class_left_outside_is_true_of_the_book():
    """ISSUE-138 (a): the caps are the reason only when nothing held in the class has room."""
    pol = policy(max_crypto_weight_pct=30.0)
    limits = pol.limits(RiskLimits())
    why = coach.REBALANCE_OUTSIDE_WHY_KO
    # SPY stands at 5% of an 80% cap; what AAA cannot take is not passed on to it.
    *_, notes = rebalance_of(won(AAA=800_000, SPY=50_000, XXX=150_000), 0.0, pol, limits)
    assert notes[-1] == (
        "가진 종목 안에서 주식 비중은 목표보다 적게, 코인 비중은 목표보다 많게 남아요. "
        "최대 비중 때문에 다 담지 못한 몫을 다른 종목에 더 넣으라고 하지는 않아서예요"
    )
    # AAA is the only stock and on its cap.
    *_, notes = rebalance_of(won(AAA=800_000, XXX=200_000), 0.0, pol, limits)
    assert notes[-1].endswith(why["cap"])
    # XXX is 10 points over and five stocks are 2 short each: no one to spend XXX's money on.
    five = won(**dict.fromkeys(SIX[:5], 140_000), XXX=300_000)
    wide = policy(max_crypto_weight_pct=40.0)
    *_, orders, _, notes = rebalance_of(five, None, wide, WIDE)
    assert orders == [] and notes[-1].endswith(why["no_use"])


def test_a_typed_target_left_unmet_is_named():
    """ISSUE-138 (c): AAA is cut to its cap, not to the 10% the user typed, and a line says so."""
    pol = policy(max_crypto_weight_pct=30.0)
    limits = pol.limits(RiskLimits())
    book = [holding("AAA", value=210_000.0, target=10.0)]
    book += won(BBB=200_000, DDD=200_000, EEE=190_000, XXX=200_000)
    *_, orders, _, notes = rebalance_of(book, None, pol, limits)
    assert amounts(orders) == pytest.approx({"AAA": -10_000.0})
    said = (
        "AAA 비중은 적어 둔 목표보다 많게 남아요. "
        "지금 더 줄이면 그 돈이 현금으로만 남아서, 여기까지만 계산했어요"
    )
    assert notes[-1] == said
    # Two such symbols share the line.
    book[1] = holding("BBB", value=200_000.0, target=5.0)
    *_, notes = rebalance_of(book, None, pol, limits)
    assert [n for n in notes if "적어 둔 목표보다" in n] == [said.replace("AAA", "AAA·BBB")]
    # SPY can be bought, 50,000 at a time: the rest is for the next visit.
    book = [holding("AAA", value=210_000.0, target=10.0), *won(SPY=590_000, XXX=200_000)]
    *_, orders, _, notes = rebalance_of(book, None, pol, limits)
    assert amounts(orders) == pytest.approx({"AAA": -50_000.0, "SPY": 50_000.0})
    (line,) = [n for n in notes if "적어 둔 목표보다" in n]
    assert "한 번에 살 수 있는 최대 금액까지만" in line and "다음에" in line
    # Within the allowed difference of the typed target there is nothing to say.
    book = [holding("AAA", value=140_000.0, target=10.0), *won(SPY=660_000, XXX=200_000)]
    *_, notes = rebalance_of(book, None, pol, limits)
    assert not any("적어 둔 목표보다" in n for n in notes)


@pytest.mark.parametrize("base", [RiskLimits(), ONE_ORDER])
def test_with_a_cash_target_nothing_just_sold_is_bought_back(base):
    """ISSUE-138 (d): SPY was sold for 71,493 and bought back the next time. The list is the
    difference between the book and where following it stops."""
    pol = Policy(
        max_position_weight_pct=10,
        max_crypto_weight_pct=10,
        target_stock_pct=80,
        target_crypto_pct=10,
        target_cash_pct=10,
    )
    limits = pol.limits(base)
    *_, orders, after, notes = rebalance_of(won(SPY=700_000, AAA=290_000), 10_000.0, pol, limits)
    # No coin is held: stock 80/90 and cash 10/90 of everything. AAA comes down to its 10%,
    # then SPY's share of the stock target is 700/800 of 888,889 = 777,778.
    bought = min(700_000 / 9, base.max_order_fraction * 1_000_000)
    assert amounts(orders) == pytest.approx({"AAA": -190_000.0, "SPY": bought}, rel=1e-5)
    assert after.cash == pytest.approx(200_000 - bought)
    assert any(f"현금이 전체의 {after.cash / 10_000:.1f}%가 돼요" in n for n in notes)
    left = [holding(s, value=v) for s, v in after.positions.items()]
    _, _, second, *_ = rebalance_of(left, after.cash, pol, limits)
    assert amounts(second) == {}


def test_cash_spent_on_increases_says_its_share_after():
    """The screen prints no cash share after the orders, so the line does."""
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 70, 20, 10)
    book = won(SPY=600_000, XXX=100_000)
    *_, orders, after, notes = rebalance_of(book, 300_000.0, pol, WIDE)
    assert amounts(orders) == pytest.approx({"SPY": 100_000.0, "XXX": 100_000.0})
    assert after.cash == pytest.approx(100_000.0)  # its target, not under it
    assert notes == ("늘리는 데 적어 둔 현금을 써서, 현금이 전체의 10.0%가 돼요",)
    # Sells that only bring cash up to its target leave nothing over.
    *_, after, notes = rebalance_of(won(SPY=800_000, XXX=200_000), 0.0, pol, WIDE)
    assert after.cash == pytest.approx(100_000.0)
    assert notes == ("줄인 돈이 현금에 더해져, 현금이 전체의 10.0%가 돼요",)
    # Nothing moves: no line about cash.
    *_, orders, _, notes = rebalance_of(won(SPY=700_000, XXX=200_000), 100_000.0, pol, WIDE)
    assert orders == [] and notes == ()


def test_too_little_money_is_shared_by_what_each_still_needs():
    """ISSUE-138, the proportional share: not in the order of the alphabet."""
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 90, 0, 10)
    book = [
        holding("AAA", value=100_000.0, target=20.0),  # 100,000 short
        holding("BBB", value=100_000.0, target=40.0),  # 300,000 short
        holding("DDD", value=340_000.0, target=30.0),  # 40,000 above, inside the difference
    ]
    plan = construct_targets(book, pol, WIDE, cash_known=True, cash_krw=460_000.0)
    assert plan.targets == pytest.approx({"AAA": 0.2, "BBB": 0.4, "DDD": 0.3})
    # 460,000 of cash less the 100,000 it is to keep = 360,000 for 400,000: nine tenths each.
    orders = rebalance_plan(
        Book(460_000.0, {h.symbol: h.value_krw for h in book}), plan, WIDE, band_pt=5
    )
    assert amounts(orders) == pytest.approx({"AAA": 90_000.0, "BBB": 270_000.0})
    assert all(d.reasons == ("cash_target",) for d in orders)


def test_unwritten_cash_says_the_list_changes_only_with_a_cash_target():
    """With a cash target, writing the leftover down gives a new list (ISSUE-138): the first
    line says so beforehand. Without one it gives no new list, and nothing is said."""
    said = (
        "먼저 세부 조정에 현금을 적어 보세요. "
        "적으면 현금 목표까지 넣어 계산해서 줄이거나 늘릴 금액이 달라져요. "
    )
    book = won(SPY=800_000, XXX=200_000)
    for cash_target, shown in ((0, False), (10, True)):
        pol = replace_targets(policy(max_crypto_weight_pct=30.0), 80 - cash_target, 20, cash_target)
        plan, *_, notes = rebalance_of(book, None, pol, WIDE)
        lines = (*plan.notes, *notes)
        assert sum(said in n for n in lines) == shown, lines
        assert (coach.REBALANCE_CASH_UNKNOWN_KO in lines) == shown, lines
        assert (coach.REBALANCE_NO_CASH_TARGET_KO in lines) != shown, lines
        # Written down, the cash is known and the line is gone.
        plan, *_, notes = rebalance_of(book, 0.0, pol, WIDE)
        assert not any(said in n for n in (*plan.notes, *notes))


# --- ISSUE-139: every reason is true of the book it is said of ------------------------------------

NEXT_TIME = "나머지는 다음에 이어서 맞추면 돼요"


def following(book, after):
    """The holdings after the orders, with the targets the user typed kept."""
    return [
        holding(
            h.symbol,
            h.asset_class,
            value=after.positions[h.symbol],
            target=h.target_pct,
            currency=h.currency,
        )
        for h in book
        if h.symbol in after.positions
    ]


def test_the_rest_is_for_next_time_only_when_the_next_list_goes_on():
    """DDD comes down to its 20%, XXX takes one order of 50,000, and the 150,000 left over is
    cash the next list does not touch: it buys nothing, so nothing is promised."""
    book = won(SPY=450_000, DDD=400_000, XXX=50_000)
    *_, orders, after, notes = rebalance_of(book, 100_000.0, policy(), RiskLimits())
    assert amounts(orders) == pytest.approx({"DDD": -200_000.0, "XXX": 50_000.0})
    assert notes[-1] == (
        "가진 종목 안에서 주식 비중은 목표보다 많게, 코인 비중은 목표보다 적게 남아요. "
        "한 번에 살 수 있는 최대 금액까지만 계산해서예요"
    )
    _, _, second, *_ = rebalance_of(following(book, after), after.cash, policy(), RiskLimits())
    assert amounts(second) == {}


@pytest.mark.parametrize("cash_target", [0, 10])
def test_next_time_is_promised_exactly_when_it_is_kept(cash_target):
    """Both lines that can say it, on random books with symbol targets: said when the next list
    buys a symbol the per-order maximum cut (with the leftover written down, and also without
    when it was not), and only the maximum is named when it does not."""
    import random

    rng = random.Random(f"next {cash_target}")
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 80 - cash_target, 20, cash_target)
    limits = pol.limits(RiskLimits())
    only = coach.REBALANCE_OUTSIDE_WHY_KO["max_order_only"]
    seen = {"kept": 0, "not promised": 0, "typed, kept": 0}
    for i in range(400):
        book = [
            holding(
                h.symbol,
                h.asset_class,
                value=h.value_krw,
                target=rng.choice([0.0, 5.0, 10.0, 20.0]) if rng.random() < 0.3 else None,
                currency=h.currency,
            )
            for h in random_book(rng, "mixed")
        ]
        invested = sum(h.value_krw for h in book)
        cash = (None, 0.0, invested * rng.uniform(0.0, 1.0))[i % 3]
        *_, orders, after, notes = rebalance_of(book, cash, pol, limits)
        cut = {d.order.symbol for d in orders if any(r.startswith("max_order") for r in d.reasons)}
        promised = [n for n in notes if NEXT_TIME in n]
        named = [n for n in notes if n.endswith(only)]
        assert cut or not (promised or named), (i, notes)
        if not promised and not named:
            continue
        kept = True
        for then in {after.cash, cash if cash is None else after.cash}:
            _, _, second, *_ = rebalance_of(following(book, after), then, pol, limits)
            kept &= any(
                d.order.side == "buy" and amounts([d]) for d in second if d.order.symbol in cut
            )
        assert kept == bool(promised) and not (promised and named), (i, notes)
        seen["kept"] += bool(promised)
        seen["not promised"] += bool(named)
        seen["typed, kept"] += any("적어 둔 목표보다" in n for n in promised)
    # The typed-target line keeps its own reason only where no class line has just given it.
    assert seen["kept"] > 20 and seen["not promised"] > 20 and seen["typed, kept"], seen


def test_a_class_that_grows_is_not_said_to_change_places():
    """XXX +45,000 with YYY −25,000: there are more coins in all, so the line is not said."""
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 70, 20, 10)
    book = [holding("XXX", "crypto", value=50_000.0, target=15.0, currency="KRW")]
    book += won(BBB=650_000, YYY=200_000)
    *_, orders, _, notes = rebalance_of(book, 0.0, pol, RiskLimits())
    assert amounts(orders) == pytest.approx({"BBB": -470_000.0, "XXX": 45_000.0, "YYY": -25_000.0})
    assert not any("늘리는 게 아니라" in n for n in notes), notes
    # Coins that only change places still say so.
    book = [holding("XXX", "crypto", value=50_000.0, target=15.0, currency="KRW")]
    book += won(SPY=700_000, YYY=250_000)
    *_, orders, _, notes = rebalance_of(book, 0.0, replace_targets(pol, 80, 20, 0), WIDE)
    moved = amounts(orders)
    assert moved["XXX"] > 0 and moved["XXX"] + moved["YYY"] <= 1e-6
    assert any(n.startswith("XXX 늘리기는 코인 전체를 늘리는 게 아니라") for n in notes), notes


def test_the_coin_total_is_named_when_it_is_the_cap_that_binds():
    """Coins only, a 40% cash target: coins stop at 30% together, not at a symbol's own cap."""
    said = "코인은 코인 전체 최대 비중까지만 담을 수 있어서예요"
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 30, 30, 40)
    for book in (
        won(XXX=500_000, YYY=500_000, ZZZ=500_000),  # each at 10%: only the total binds
        won(XXX=750_000, YYY=750_000),  # each at 15%
    ):
        *_, after, notes = rebalance_of(book, 0.0, pol, RiskLimits())
        assert sum(after.positions.values()) / after.equity == pytest.approx(0.30)
        assert notes[-1].endswith(said), notes
    # One coin on its own 20%: the total has room, the symbol's cap is the reason.
    *_, after, notes = rebalance_of(won(XXX=1_000_000), 0.0, pol, RiskLimits())
    assert after.positions["XXX"] / after.equity == pytest.approx(0.20)
    assert notes[-1].endswith("지금 가진 종목으로는 최대 비중까지만 담을 수 있어서예요")


@pytest.mark.parametrize("preset", coach.PRESET_NAMES)
def test_a_class_target_of_zero_keeps_the_guarantees(preset):
    """Random books with stocks or coins targeted at 0%, per-order maximum or not: no cap is
    crossed, nothing is borrowed, nothing is reversed, and the second list is empty unless the
    first was cut by the per-order maximum. The class ends sold or inside its allowed range,
    and a sell of part of it is only down to a cap (ISSUE-139 F)."""
    import random

    from app.strategy.caps import limit_status

    settings = config()
    base = coach.preset_policy(preset, settings, Policy.from_config(settings))
    coin = base.max_crypto_weight_pct
    seen = {"sold": 0, "left": 0}
    rng = random.Random(f"zero {preset}")
    for i in range(400):
        split = ((100, 0, 0), (90, 0, 10), (0, coin, 100 - coin), (0, 0, 100))[i // 2 % 4]
        pol = replace_targets(base, *split)
        limits = pol.limits(ONE_ORDER if i % 2 else RiskLimits())
        book = random_book(rng, "mixed")
        invested = sum(h.value_krw for h in book)
        if i % 5 == 0 and split[1] == 0:  # coins small enough to stand inside the range
            book = [
                holding(h.symbol, "crypto", value=h.value_krw / 100, currency=h.currency)
                if h.asset_class == "crypto"
                else h
                for h in book
            ]
            invested = sum(h.value_krw for h in book)
        cash = (None, 0.0, invested * rng.uniform(0.0, 1.0), invested * 20)[i // 8 % 4]
        where = (preset, i, split, cash)
        plan, before, orders, after, _ = rebalance_of(book, cash, pol, limits)
        tiny = 1e-6 * before.equity
        whole = after.equity if cash is not None and split[2] else sum(after.positions.values())
        moved = {d.order.symbol for d in orders}
        for cls, target in zip(("stock", "crypto"), split[:2], strict=True):
            if target:
                continue
            names = [h.symbol for h in book if h.asset_class == cls]
            left = sum(after.positions.get(s, 0.0) for s in names)
            assert left <= pol.rebalance_band_pt / 100 * whole + tiny, (where, cls)
            seen["sold"] += bool(names) and not left
            seen["left"] += left > 0
            for s in moved & after.positions.keys() & set(names):
                assert after.positions[s] == pytest.approx(limits.symbol_cap(s) * after.equity)
        if cash is None and split[2]:
            continue  # written down, the leftover meets the cash target for the first time
        assert after.equity == pytest.approx(before.equity) and after.cash >= -tiny, where
        for s, value in after.positions.items():
            over = limit_status(value / after.equity * 100, limits.symbol_cap(s) * 100)
            assert over != "over", (where, s)
        coins = sum(after.positions.get(s, 0.0) for s in plan.crypto)
        assert limit_status(coins / after.equity * 100, coin) != "over", where
        first = {d.order.symbol: d.order.side for d in orders if d.notional > tiny}
        _, _, second, *_ = rebalance_of(following(book, after), after.cash, pol, limits)
        moves = [d for d in second if d.notional > tiny]
        cut = any(r.startswith("max_order") for d in orders for r in d.reasons)
        assert cut or not moves, (where, moves)
        assert all(first.get(d.order.symbol, d.order.side) == d.order.side for d in moves), where
    assert seen["sold"] > 50 and seen["left"] > 10, seen


@pytest.mark.parametrize("cash", [None, 0.0])
def test_a_class_written_as_zero_is_sold_outside_its_range_and_left_inside(cash):
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 100, 0, 0)
    # 10% of coins against 0 ± 5, each coin's own gap on the edge: both are sold in full.
    book = won(AAA=900_000, XXX=50_000, YYY=50_000)
    *_, orders, after, notes = rebalance_of(book, cash, pol, WIDE)
    assert amounts(orders) == pytest.approx({"XXX": -50_000.0, "YYY": -50_000.0})
    assert set(after.positions) == {"AAA"}
    assert not any("코인" in n for n in notes), notes
    # 4%: inside, left, and nothing is said of it.
    plan, *_, orders, after, notes = rebalance_of(won(AAA=960_000, XXX=40_000), cash, pol, WIDE)
    assert orders == [] and notes == ()
    # 4% again, until AAA's excess over its cap leaves the holdings: 40,000 of 240,000 is 17%.
    limits = pol.limits(RiskLimits())
    *_, orders, after, _ = rebalance_of(won(AAA=960_000, XXX=40_000), cash, pol, limits)
    assert amounts(orders) == pytest.approx({"AAA": -760_000.0, "XXX": -40_000.0})
    # Stocks written as 0% the same.
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 0, 30, 70)
    *_, orders, after, _ = rebalance_of(won(SPY=200_000, XXX=150_000), 650_000.0, pol, limits)
    assert amounts(orders)["SPY"] == pytest.approx(-200_000.0)


@pytest.mark.parametrize("cash", [None, 0.0])
def test_a_row_sold_in_full_for_a_target_of_zero_says_so(cash):
    def remarks(book, pol, cash=cash):
        plan, before, orders, after, _ = rebalance_of(book, cash, pol, WIDE)
        full = {d.order.symbol for d in orders} - set(after.positions)
        rows = coach.rebalance_order_notes(plan, before, orders, WIDE, pol.rebalance_band_pt)
        return full, rows

    own = "이 종목의 목표를 0%로 적어 둬서 모두 줄여요"
    of_class = (
        "{} 목표를 0%로 정해 둬서 모두 줄여요. "
        "그럴 생각이 아니었다면 세부 조정에서 목표를 바꿔 주세요"
    )
    coins, stocks = of_class.format("코인"), of_class.format("주식")
    wide = policy(max_crypto_weight_pct=90.0)

    no_coins = replace_targets(wide, 100, 0, 0)
    book = won(AAA=900_000, XXX=60_000, YYY=40_000)
    assert remarks(book, no_coins) == ({"XXX", "YYY"}, {"XXX": coins, "YYY": coins})
    # Inside the allowed range: no row, so no remark.
    assert remarks(won(AAA=960_000, XXX=40_000), no_coins) == (set(), {})
    # The old split of a large cash target left no stocks.
    no_stocks = replace_targets(wide, 0, 30, 70)
    assert remarks(won(AAA=300_000, XXX=100_000), no_stocks)[1]["AAA"] == stocks
    # Cash 100%: each row names its own class, once.
    all_cash = replace_targets(wide, 0, 0, 100)
    assert remarks(won(AAA=600_000, XXX=400_000), all_cash)[1] == {"AAA": stocks, "XXX": coins}

    # The symbol's own 0%, alone and with its class at 0% too.
    typed = [holding("AAA", value=400_000.0, target=0.0), *won(BBB=600_000)]
    assert remarks(typed, replace_targets(wide, 80, 20, 0)) == ({"AAA"}, {"AAA": own})
    both = [*won(AAA=900_000, YYY=60_000), holding("XXX", "crypto", value=40_000.0, target=0.0)]
    assert remarks(both, no_coins)[1] == {"XXX": own, "YYY": coins}


@pytest.mark.parametrize(
    "cash,split", [(None, (80, 20, 0)), (0.0, (80, 20, 0)), (0.0, (72, 8, 20))]
)
def test_a_typed_target_left_above_says_more_would_only_be_cash(cash, split):
    """Never "no symbol to put it in": BBB is still short, its buy cut by the per-order maximum."""
    pol = replace_targets(policy(), *split)
    limits = pol.limits(RiskLimits(max_order_fraction=0.05))
    book = [holding("AAA", value=900_000.0, target=5.0), *won(BBB=100_000)]
    *_, orders, _, notes = rebalance_of(book, cash, pol, limits)
    assert amounts(orders)["BBB"] == pytest.approx(50_000.0)
    (line,) = [n for n in notes if n.startswith("AAA 비중은 적어 둔 목표보다 많게 남아요")]
    assert line.endswith(". 지금 더 줄이면 그 돈이 현금으로만 남아서, 여기까지만 계산했어요")
    assert not any("넣을 종목이 없어" in n for n in notes)


def test_a_class_typed_as_zero_does_not_hide_why_the_other_is_short():
    pol = replace_targets(policy(max_position_weight_pct=10.0), 72, 8, 20)
    coin = holding("YYY", "crypto", value=50_000.0, target=0.0)
    plan, _, orders, after, notes = rebalance_of(
        [*won(AAA=100_000), coin], 850_000.0, pol, pol.limits(RiskLimits())
    )
    assert plan.unallocated_pct == pytest.approx(8.0)
    assert amounts(orders) == pytest.approx({"YYY": -50_000.0}) and set(after.positions) == {"AAA"}
    (line,) = [n for n in notes if "주식" in n and "목표보다" in n]
    assert line.endswith(coach.REBALANCE_OUTSIDE_WHY_KO["cap"])


def test_cash_filled_to_the_target_made_again_is_not_called_left_over():
    # 9/1/90 with the coins typed as 0%: once they are sold, cash is to be 90 of 99 = 90.9%.
    pol = replace_targets(policy(), 9, 1, 90)
    book = [*won(AAA=200_000), holding("XXX", "crypto", value=100_000.0, target=0.0)]
    *_, after, notes = rebalance_of(book, 700_000.0, pol, WIDE)
    assert after.cash == pytest.approx(1_000_000 * 90 / 99)
    assert coach.REBALANCE_CASH_RAISED_KO.format(pct="90.9%") in notes
    assert not any("남은 돈" in n for n in notes), notes


def test_a_reason_does_not_deny_the_rows_above_it():
    """No symbol to increase, under a 늘리기 row, or nothing reduced, under a 줄이기 row: the
    reasons are then said of what is left after the list."""
    import random

    rng = random.Random("deny")
    why = coach.REBALANCE_OUTSIDE_WHY_KO
    seen = dict.fromkeys(("no_use", "no_use_after", "no_money", "no_money_after"), 0)
    for i in range(900):
        book = random_book(rng, "mixed")
        if i % 3:  # targets of the user's own pull symbols apart inside a class
            book = [
                holding(
                    h.symbol,
                    h.asset_class,
                    value=h.value_krw,
                    target=rng.choice([5.0, 10.0, 20.0]) if rng.random() < 0.5 else None,
                    currency=h.currency,
                )
                for h in book
            ]
        pol = policy(max_crypto_weight_pct=40.0)
        *_, orders, _, notes = rebalance_of(book, (None, 0.0)[i % 2], pol, WIDE)
        sides = {d.order.side for d in orders if d.notional > 0}
        for key in seen:
            if any(n.endswith(f"남아요. {why[key]}") for n in notes):
                seen[key] += 1
                row = "buy" if key.startswith("no_use") else "sell"
                assert (row in sides) == key.endswith("_after"), (i, notes, amounts(orders))
    assert seen["no_use"] and seen["no_money"] and seen["no_use_after"] + seen["no_money_after"]


def test_two_lines_with_one_reason_give_it_once():
    """Coins 30% against 15 and AAA above its typed 10%, with no one short enough to buy."""
    pol = replace_targets(policy(max_crypto_weight_pct=40.0), 80, 20, 0)
    typed = "AAA 비중은 적어 둔 목표보다 많게 남아요"
    book = [holding("AAA", value=200_000.0, target=10.0)]
    book += [*won(**dict.fromkeys(SIX[1:6], 100_000)), *won(XXX=300_000)]
    *_, orders, _, notes = rebalance_of(book, None, pol, WIDE)
    assert orders == []
    assert notes[-2].endswith(coach.REBALANCE_OUTSIDE_WHY_KO["no_use"]) and notes[-1] == typed
    # The per-order maximum behind both, once.
    book = [holding("AAA", value=290_000.0, target=10.0), *won(SPY=210_000, XXX=500_000)]
    wide = RiskLimits(max_position_weight=1.0, max_order_fraction=0.05)
    *_, orders, _, notes = rebalance_of(book, None, pol, wide)
    assert sum("한 번에 살 수 있는 최대 금액까지만" in n for n in notes) == 1, notes
    assert notes[-1] == typed


def test_the_unwritten_leftover_names_three_symbols_or_counts_them():
    limits = RiskLimits(max_position_weight=0.1, max_order_fraction=1.0)
    pol = policy(max_crypto_weight_pct=20.0)

    def named(book):
        *_, notes = rebalance_of(book, None, pol, limits)
        (line,) = [n for n in notes if "현금 칸에 더해 주세요" in n]
        return line.split("그러지 않으면 ")[1]

    tail = " 비중이 최대 비중보다 많다고 나와요"
    assert named(won(AAA=500_000, BBB=400_000)) == "AAA·BBB" + tail
    five = won(AAA=200_000, BBB=200_000, DDD=200_000, EEE=200_000, FFF=200_000)
    assert named(five) == "AAA 등 5개" + tail
    # Coins as a whole are no symbol: beside the count, not in it.
    mixed = won(AAA=200_000, BBB=200_000, DDD=200_000, XXX=200_000, YYY=200_000)
    assert named(mixed) == "AAA 등 5개와 코인 전체" + tail
    assert named(won(AAA=600_000, XXX=200_000, YYY=200_000)) == "AAA·XXX·YYY·코인 전체" + tail


def test_notes_print_short_targets_and_display_names():
    """The scaled-target note read "11.1111%" and "BTC-USD, ETH-USD" (ISSUE-139 K)."""
    pol = replace_targets(policy(max_crypto_weight_pct=30.0), 80, 10, 10)  # coins 10/90 = 11.1%
    book = [
        holding("AAA", value=800_000.0),
        holding("XRP-USD", "crypto", value=50_000.0, target=15.0),
        holding("BTC-USD", "crypto", value=100_000.0),
        holding("ETH-USD", "crypto", value=50_000.0),
    ]
    plan = construct_targets(book, pol, WIDE, cash_known=False)
    (note,) = [n for n in plan.notes if "비례로" in n]
    assert note.startswith(
        "코인 종목 목표의 합 15%가 코인 전체 목표 11.1%를 넘어 비례로 줄였어요. "
        "코인에서 목표를 적지 않은 종목 2개(BTC·ETH)는 "
    )
    # A class nobody holds: its scaled target too.
    (note,) = [
        n
        for n in construct_targets(book[:1], pol, WIDE, cash_known=False).notes
        if "보유가 없어" in n
    ]
    assert note.startswith("코인 목표 11.1%가")
    # Two targets that would read the same keep the digits that tell them apart.
    assert coach._short_pcts(11.14, 11.1111) == ("11.14", "11.11")
    found = violations(
        pol, weights(book, None), exposure(book, None), None, None, None, TODAY, False, RiskLimits()
    )
    details = [v.detail for v in found]
    assert any("목표의 합 15%가 코인 전체 목표 11.1%를" in d for d in details), details
    assert not any("-USD" in d or ".11111" in d for d in details), details
