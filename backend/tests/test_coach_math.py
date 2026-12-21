"""Hand-computed answers for the portfolio coach (app/strategy/coach.py, D-033).

Written by the evaluation engineer, apart from the module's author (CLAUDE.md: whoever
builds a module and whoever checks its numbers are different people). Every expected value
is worked out by hand or from a one-line formula written next to the assertion, never by
running the module; the module's behavioural tests live in test_coach.py. All inputs are
synthetic (AAA, BBB, XXX...); none is a real holding.

Where the module's figure differs from the hand value, the test stays as
`xfail(strict=True)` and the gap is reported instead of bending the expectation.

Sections 11 to 13 cover D-039 (which holdings make the swing, what-if weights, the check
before a buy), written by the risk engineer and checked here the same way; those sections use
the tickers AAA, BBB and CCC only.

Sections 14 to 16 cover plan L-4/L-5: the stop-line loss a buy adds to a held position (V-1),
the "이 종목을 지금 알기" price facts, and the three presets of "내 기준".
"""

import dataclasses
import math
import os
import re
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.config import Settings, get_settings
from app.forecast.aggregate import correlation
from app.learn.model import BANNED_PATTERN
from app.strategy import coach
from app.strategy.coach import (
    NO_PICK_NOTE_KO,
    Excluded,
    HoldingView,
    MonthCount,
    Policy,
    TargetPlan,
    TradeView,
    averaging_down_below_cut,
    beta,
    cap_class_weights,
    chasing_buys,
    concentration,
    construct_targets,
    krw_return_frame,
    monthly_trade_counts,
    overtrading,
    period_review,
    pretrade_check,
    price_facts,
    quick_rebuy_after_loss,
    rebalance_plan,
    required_annual_return_pct,
    risk_contributions,
    risk_window,
    rule_lag,
    twr_index,
    weights,
    what_if_weights,
)
from app.strategy.risk import Book, RiskLimits, max_drawdown
from app.strategy.rules import (
    AssetClassRule,
    LimitState,
    PositionView,
    RuleSettings,
    blocked_reasons,
    evaluate,
)
from app.strategy.skills import class_drift_evidence

SQRT252 = math.sqrt(252)
D0 = date(2024, 1, 1)
# Caps wide enough that only the rule under test binds.
WIDE = RiskLimits(max_position_weight=1.0, max_order_fraction=1.0)
NO_FX = pd.Series(dtype=float)
STOCK_80_CASH_20 = Policy(target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20)


# --- helpers (they build inputs only; no expected value comes from the module) ------------------


def alternating(std: float, rows: int, start: date = D0) -> pd.Series:
    """A +c, −c, +c... sequence: its mean is exactly 0 and Σx² = rows·c², so the sample
    (ddof=1) standard deviation is c·√(rows/(rows−1)); c is chosen to make that `std`."""
    assert rows % 2 == 0
    c = std * math.sqrt((rows - 1) / rows)
    return pd.Series([c, -c] * (rows // 2), index=pd.bdate_range(start, periods=rows))


def daily(values, start: date) -> pd.Series:
    """Closes on consecutive calendar days from `start`."""
    index = pd.to_datetime([start + timedelta(days=i) for i in range(len(values))])
    return pd.Series([float(v) for v in values], index=index)


def krw_returns(**closes: pd.Series) -> pd.DataFrame:
    """Daily returns of KRW close series (no exchange rate enters) on the union of dates."""
    return krw_return_frame(closes, NO_FX, dict.fromkeys(closes, "KRW"), "all")


def holding(
    symbol: str,
    asset_class: str = "stock",
    value: float = 100.0,
    target: float | None = None,
    currency: str = "USD",
) -> HoldingView:
    return HoldingView(
        symbol=symbol,
        asset_class=asset_class,
        currency=currency,
        quantity=1.0,
        price=value,
        price_krw=value,
        value_krw=value,
        cost_basis_krw=value,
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
) -> TradeView:
    return TradeView(
        id=id,
        symbol=symbol,
        asset_class="stock",
        side=side,
        date=day,
        quantity=1.0,
        price=price,
        currency="USD",
        avg_cost_before=avg_before,
        qty_before=qty_before,
    )


def plan_of(**targets: float) -> TargetPlan:
    """A TargetPlan with the given fractions; rebalance_plan reads only `targets`."""
    return TargetPlan(
        targets=dict(targets),
        source=dict.fromkeys(targets, "symbol"),
        class_targets={"stock": 100.0, "crypto": 0.0, "cash": 0.0},
        unallocated_pct=0.0,
        capped=(),
    )


def rebalanced(
    holdings, policy: Policy, cash: float | None, base: RiskLimits | None = None
) -> tuple[dict[str, float], float, tuple[str, ...]]:
    """The rebalance of a book as its screen asks for it, followed to the letter: (won moved
    per symbol, sells negative; the cash after them; what `rebalance_notes` says). The moves
    are added up here, not by the module."""
    limits = policy.limits(base or RiskLimits())
    plan = construct_targets(holdings, policy, limits, cash_known=cash is not None, cash_krw=cash)
    now = Book(cash or 0.0, {h.symbol: h.value_krw for h in holdings})
    orders = rebalance_plan(now, plan, limits, policy.rebalance_band_pt)
    moved: dict[str, float] = {}
    for d in orders:
        assert d.order.symbol not in moved, "two orders for one symbol"
        moved[d.order.symbol] = -d.notional if d.order.side == "sell" else d.notional
    notes = coach.rebalance_notes(holdings, plan, orders, policy, cash, limits)
    return moved, (cash or 0.0) - sum(moved.values()), notes


def left_unwritten(pct: str, names: str) -> str:
    """The one line about what the sells leave when cash is not written down: its share, and who
    goes on reading above a cap until it is."""
    share = coach.REBALANCE_LEFT_OVER_KO.format(pct=pct)
    return f"{share}. {coach.REBALANCE_WRITE_CASH_KO.format(names=names)}"


def still_outside(parts: str, why: str, of_invested: bool = False) -> str:
    """The one line about the classes the orders leave outside their ranges, with its reason.
    `of_invested`: the shares leave cash out (no cash target, or cash not written down), which
    the line has to say first (ISSUE-138)."""
    head = coach.REBALANCE_OUTSIDE_KO.format(parts=parts)
    if of_invested:
        head = coach.CLASS_OF_INVESTED_KO + head
    return f"{head}. {coach.REBALANCE_OUTSIDE_WHY_KO[why]}"


STOCK_LESS_COIN_MORE = ", ".join(
    coach.REBALANCE_OUTSIDE_PART_KO[side].format(classes=cls)
    for side, cls in (("below", "주식"), ("above", "코인"))
)


@pytest.fixture
def fixed_correlation(monkeypatch):
    """Swap the Ledoit-Wolf estimate for a given matrix so σ_p = √(wᵀ·D·C·D·w) can be
    checked against a closed form with a known ρ."""

    def install(matrix) -> None:
        m = np.asarray(matrix, dtype=float)
        monkeypatch.setattr(coach, "correlation", lambda returns, min_rows=120: m)

    return install


# --- 1. portfolio volatility ---------------------------------------------------------------------


class TestPortfolioVolatility:
    """σ_p² = w₁²σ₁² + w₂²σ₂² + 2·w₁·w₂·ρ·σ₁·σ₂ with w = (0.6, 0.4), σ = (0.20, 0.50) a year."""

    def two_assets(self, fixed_correlation, rho: float, equity: float = 1_000_000.0):
        fixed_correlation([[1.0, rho], [rho, 1.0]])
        a = alternating(0.20 / SQRT252, 300)
        b = alternating(0.50 / SQRT252, 300)
        return risk_window(
            pd.DataFrame({"A": a, "B": b}),
            {"A": 60, "B": 40},
            equity,
            name="1y",
            periods_per_year=252,
        )

    def test_rho_0_3_gives_26_2298_percent(self, fixed_correlation):
        w = self.two_assets(fixed_correlation, 0.3)
        # 0.36·0.04 + 0.16·0.25 + 2·0.6·0.4·0.3·0.2·0.5 = 0.0144 + 0.04 + 0.0144 = 0.0688
        assert w.annual_vol_pct == pytest.approx(26.2298, abs=1e-3)
        assert w.annual_vol_pct == pytest.approx(math.sqrt(0.0688) * 100, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(math.sqrt(0.0688) * 1_000_000, abs=1e-6)
        assert w.usable and w.rows == 300 and w.included == ("A", "B") and w.excluded == ()
        assert w.grid == "stock" and w.periods_per_year == 252

    @pytest.mark.parametrize(
        "rho,expected_pct",
        [
            (1.0, 32.0),  # 0.6·0.2 + 0.4·0.5
            (-1.0, 8.0),  # |0.6·0.2 − 0.4·0.5|
            (0.0, math.sqrt(0.0144 + 0.04) * 100),
        ],
    )
    def test_the_correlation_term_enters_as_in_the_formula(
        self, fixed_correlation, rho, expected_pct
    ):
        w = self.two_assets(fixed_correlation, rho)
        assert w.annual_vol_pct == pytest.approx(expected_pct, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(expected_pct / 100 * 1_000_000, abs=1e-6)

    def test_single_asset_is_its_sample_deviation_times_sqrt_252(self):
        a = alternating(0.20 / SQRT252, 300)
        w = risk_window(
            pd.DataFrame({"A": a}), {"A": 100}, 2_500_000, name="1y", periods_per_year=252
        )
        assert w.annual_vol_pct == pytest.approx(20.0, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(500_000.0, abs=1e-6)
        assert w.method == "single"

    def test_coin_only_grid_annualises_by_sqrt_365(self):
        a = alternating(0.20 / SQRT252, 300)
        w = risk_window(pd.DataFrame({"A": a}), {"A": 100}, 1000, name="1y", periods_per_year=365)
        assert w.annual_vol_pct == pytest.approx(20.0 * math.sqrt(365 / 252), abs=1e-9)
        assert w.grid == "all"

    def test_cash_half_of_the_base_halves_the_volatility(self):
        a = alternating(0.20 / SQRT252, 300)
        w = risk_window(
            pd.DataFrame({"A": a}), {"A": 50}, 1_000_000, name="1y", periods_per_year=252
        )
        assert w.annual_vol_pct == pytest.approx(10.0, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(100_000.0, abs=1e-6)


# --- 2. fixed-weight drawdown ---------------------------------------------------------------------


class TestFixedWeightDrawdown:
    """Index Π(1 + Σᵢ wᵢ rᵢₜ) from 1.0; drawdown = 1 − trough / running peak. The correlation
    does not enter, so it is pinned to the identity to keep sklearn out of the picture."""

    def test_closes_100_120_90_110_fall_25_percent_from_120_to_90(self, fixed_correlation):
        fixed_correlation(np.eye(1))
        d = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
        r = krw_returns(A=daily([100, 120, 90, 110], d[0]))
        assert r["A"].tolist() == pytest.approx([0.2, -0.25, 110 / 90 - 1])
        w = risk_window(r, {"A": 100}, 1000, name="w", periods_per_year=252, min_rows=2)
        assert w.max_drawdown_pct == pytest.approx(25.0, abs=1e-9)  # 1.2 → 0.9
        assert w.drawdown_peak == d[1]  # the 120 close
        assert w.drawdown_trough == d[2]  # the 90 close
        assert w.peak_at_window_start is False  # the peak is inside the window, so it is dated
        assert w.usable and w.rows == 3 and w.start == d[1] and w.end == d[3]

    def test_half_half_mix_of_a_mover_and_a_flat_asset_falls_10_percent(self, fixed_correlation):
        fixed_correlation(np.eye(2))
        d0 = date(2026, 1, 1)
        r = krw_returns(A=daily([100, 110, 88], d0), B=daily([100, 100, 100], d0))
        assert r["A"].tolist() == pytest.approx([0.10, -0.20]) and r["B"].tolist() == [0.0, 0.0]
        w = risk_window(r, {"A": 50, "B": 50}, 1000, name="w", periods_per_year=252, min_rows=2)
        # portfolio returns (0.05, −0.10) → index 1.05 then 0.945 → 1 − 0.945/1.05 = 0.10
        assert w.max_drawdown_pct == pytest.approx(10.0, abs=1e-9)
        assert w.drawdown_peak == d0 + timedelta(days=1)
        assert w.drawdown_trough == d0 + timedelta(days=2)

    def test_half_cash_damps_the_fall_to_12_5_percent(self, fixed_correlation):
        fixed_correlation(np.eye(1))
        r = krw_returns(A=daily([100, 120, 90, 110], date(2026, 1, 1)))
        w = risk_window(r, {"A": 50}, 1000, name="w", periods_per_year=252, min_rows=2)
        # portfolio returns (0.10, −0.125, 0.111) → 1.10 then 0.9625 → 1 − 0.9625/1.10 = 0.125
        assert w.max_drawdown_pct == pytest.approx(12.5, abs=1e-9)

    def test_a_rising_series_has_no_drawdown_and_no_dates(self, fixed_correlation):
        fixed_correlation(np.eye(1))
        r = krw_returns(A=daily([100, 110, 121], date(2026, 1, 1)))
        w = risk_window(r, {"A": 100}, 1000, name="w", periods_per_year=252, min_rows=2)
        assert w.max_drawdown_pct == 0.0
        assert w.drawdown_peak is None and w.drawdown_trough is None

    def test_peak_at_the_window_start_has_no_date_and_sets_the_flag(self, fixed_correlation):
        # The frame holds returns only, so the bar before the first return (the 100 close, the
        # real peak) has no date: the module says so instead of dating the peak one bar late.
        fixed_correlation(np.eye(1))
        d0 = date(2026, 1, 1)
        r = krw_returns(A=daily([100, 90, 95], d0))
        w = risk_window(r, {"A": 100}, 1000, name="w", periods_per_year=252, min_rows=2)
        assert w.max_drawdown_pct == pytest.approx(10.0, abs=1e-9)  # 1.0 → 0.9
        assert w.drawdown_trough == d0 + timedelta(days=1)  # the 90 close
        assert w.drawdown_peak is None
        assert w.peak_at_window_start is True


# --- 3. concentration -----------------------------------------------------------------------------


class TestConcentration:
    """HHI = Σ wᵢ² over invested fractions; effective_n = 1/HHI."""

    def test_50_30_20(self):
        hs = [holding("AAA", value=500), holding("BBB", value=300), holding("CCC", value=200)]
        c = concentration(weights(hs, None))
        assert c.hhi == pytest.approx(0.38, abs=1e-12)  # 0.25 + 0.09 + 0.04
        assert c.effective_n == pytest.approx(1 / 0.38, abs=1e-9)
        assert c.effective_n == pytest.approx(2.6316, abs=1e-4)
        assert c.top1_pct == pytest.approx(50.0) and c.top3_pct == pytest.approx(100.0)
        assert c.top1_symbol == "AAA" and c.count == 3

    def test_four_equal_holdings(self):
        hs = [holding(s, value=250) for s in ("AAA", "BBB", "CCC", "DDD")]
        c = concentration(weights(hs, None))
        assert c.hhi == pytest.approx(0.25, abs=1e-12)
        assert c.effective_n == pytest.approx(4.0, abs=1e-9)
        assert c.top1_pct == pytest.approx(25.0) and c.top3_pct == pytest.approx(75.0)

    def test_five_holdings_40_20_20_10_10(self):
        values = {"AAA": 400, "BBB": 200, "CCC": 200, "DDD": 100, "EEE": 100}
        c = concentration(weights([holding(s, value=v) for s, v in values.items()], None))
        assert c.top3_pct == pytest.approx(80.0)
        assert c.top1_pct == pytest.approx(40.0) and c.top1_symbol == "AAA"
        assert c.hhi == pytest.approx(0.16 + 0.04 + 0.04 + 0.01 + 0.01, abs=1e-12)  # 0.26
        assert c.effective_n == pytest.approx(1 / 0.26, abs=1e-9)  # 3.846

    def test_cash_changes_weight_pct_but_not_the_invested_basis(self):
        hs = [holding("AAA", value=500), holding("BBB", value=300), holding("CCC", value=200)]
        with_cash = weights(hs, cash_krw=1000)
        assert [w.weight_pct for w in with_cash] == pytest.approx([25.0, 15.0, 10.0])
        assert [w.invested_weight_pct for w in with_cash] == pytest.approx([50.0, 30.0, 20.0])
        assert concentration(with_cash).hhi == pytest.approx(0.38, abs=1e-12)


# --- 4. beta --------------------------------------------------------------------------------------


class TestBeta:
    """β = cov(y, x) / var(x); r² = cov² / (var(x)·var(y)); both with ddof=1."""

    @pytest.fixture
    def x(self) -> pd.Series:
        return pd.Series(np.sin(np.arange(60)) * 0.01, index=pd.bdate_range(D0, periods=60))

    def test_y_equals_2x(self, x):
        b = beta(2 * x, x)
        assert b is not None
        assert b.beta == pytest.approx(2.0, abs=1e-12)
        assert b.r2 == pytest.approx(1.0, abs=1e-12)
        assert b.rows == 60

    def test_slope_half_with_an_intercept_and_a_negative_slope(self, x):
        half = beta(0.5 * x + 0.001, x)
        assert half is not None and half.beta == pytest.approx(0.5, abs=1e-12)
        assert half.r2 == pytest.approx(1.0, abs=1e-12)
        neg = beta(-x, x)
        assert neg is not None and neg.beta == pytest.approx(-1.0, abs=1e-12)
        assert neg.r2 == pytest.approx(1.0, abs=1e-12)

    def test_none_for_a_zero_benchmark_or_fewer_than_60_rows(self, x):
        assert beta(2 * x, pd.Series(0.0, index=x.index)) is None
        assert beta((2 * x).iloc[:59], x.iloc[:59]) is None
        assert beta((2 * x).iloc[:59], x.iloc[:59], min_rows=59) is not None

    @pytest.mark.parametrize("level", [0.01, 0.3, -0.007])
    def test_none_for_a_benchmark_flat_at_a_non_zero_level(self, x, level):
        # Mathematically var(x) = 0, but pandas var(ddof=1) of a constant 0.01 series is about
        # 3e-36 from rounding; the guard must treat that as flat rather than divide by it.
        assert beta(2 * x, pd.Series(level, index=x.index)) is None

    def test_rows_are_the_common_dates(self, x):
        b = beta(2 * x, x.iloc[:59], min_rows=10)
        assert b is not None and b.rows == 59 and b.beta == pytest.approx(2.0, abs=1e-12)

    def test_hand_values_for_four_points(self):
        # x = 1,2,3,4 (mean 2.5), y = 2,4,5,9 (mean 5):
        # cov = (4.5 + 0.5 + 0 + 6)/3 = 11/3, var x = 5/3, var y = 26/3
        index = pd.bdate_range(D0, periods=4)
        b = beta(
            pd.Series([2.0, 4.0, 5.0, 9.0], index=index),
            pd.Series([1.0, 2.0, 3.0, 4.0], index=index),
            min_rows=4,
        )
        assert b is not None
        assert b.beta == pytest.approx(11 / 5, abs=1e-12)  # 2.2
        assert b.r2 == pytest.approx(121 / 130, abs=1e-12)  # 0.930769...
        assert b.rows == 4


# --- 5. time-weighted index and period review -----------------------------------------------------


class TestTwrAndPeriodReview:
    DAYS = [date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 3)]

    def series(self, values, flows) -> tuple[pd.Series, pd.Series]:
        index = pd.to_datetime(self.DAYS)
        return pd.Series(values, index=index, dtype=float), pd.Series(
            flows, index=index, dtype=float
        )

    def test_twr_index_strips_the_deposit(self):
        values, flows = self.series([100, 210, 200], [0, 100, 0])
        idx = twr_index(values, flows)
        # r₁ = (210 − 100 − 100)/100 = 0.10; r₂ = (200 − 210 − 0)/210 = −1/21
        assert idx.tolist() == pytest.approx([1.0, 1.10, 1.10 * (1 - 1 / 21)], abs=1e-12)
        assert idx.iloc[-1] == pytest.approx(1.047619, abs=1e-6)
        assert max_drawdown(idx) == pytest.approx(1 / 21, abs=1e-6)  # 4.7619%
        assert max_drawdown(idx) * 100 == pytest.approx(4.7619, abs=1e-4)

    def test_period_review_from_the_first_point(self):
        values, flows = self.series([100, 210, 200], [0, 100, 0])
        r = period_review(values, flows, self.DAYS[0], self.DAYS[-1])
        assert r.start_point == self.DAYS[0] and r.end_point == self.DAYS[-1]
        assert r.start_value_krw == 100.0 and r.end_value_krw == 200.0
        assert r.change_krw == 100.0
        assert r.contributions_krw == 100.0  # the day-2 flow lies in (start, end]
        assert r.market_pnl_krw == 0.0  # (200 − 100) − 100

    def test_period_review_before_the_first_point_counts_the_first_buy(self):
        values, flows = self.series([100, 210, 200], [100, 100, 0])
        r = period_review(values, flows, self.DAYS[0] - timedelta(days=1), self.DAYS[-1])
        assert r.start_point is None and r.start_value_krw == 0.0
        assert r.contributions_krw == 200.0  # both flows are inside (start, end]
        assert r.change_krw == 200.0 and r.market_pnl_krw == 0.0

    def test_period_review_with_a_market_gain(self):
        values, flows = self.series([100, 210, 231], [0, 100, 0])
        r = period_review(values, flows, self.DAYS[0], self.DAYS[-1])
        assert r.change_krw == 131.0 and r.contributions_krw == 100.0
        assert r.market_pnl_krw == pytest.approx(31.0)


# --- 6. target construction -----------------------------------------------------------------------


class TestTargetConstruction:
    def test_a_explicit_15_and_the_remainder_65_add_up_to_the_class_80(self):
        hs = [holding("AAA", target=15), holding("BBB")]
        plan = construct_targets(hs, STOCK_80_CASH_20, WIDE, cash_known=True)
        assert plan.targets == pytest.approx({"AAA": 0.15, "BBB": 0.65})
        assert plan.source == {"AAA": "symbol", "BBB": "remainder"}
        assert sum(plan.targets.values()) == pytest.approx(0.80)
        assert plan.capped == () and plan.unallocated_pct == 0.0 and plan.notes == ()
        # D-042 4: no coin is held, so the coin class has no target (None); stock 80 and cash
        # 20 already add up to 100 and stay as written.
        assert plan.class_targets == {"stock": 80.0, "crypto": None, "cash": 20.0}

    def test_a_under_the_default_20_percent_cap_the_remainder_stops_at_20(self):
        hs = [holding("AAA", target=15), holding("BBB")]
        plan = construct_targets(hs, STOCK_80_CASH_20, RiskLimits(), cash_known=True)
        assert plan.targets == pytest.approx({"AAA": 0.15, "BBB": 0.20})
        assert plan.capped == ("BBB",)
        assert sum(plan.targets.values()) <= 1 + 1e-9
        # ISSUE-126: what stays cash is read off the book after the orders. 100 + 100 won and
        # 0 of cash: both are over the cap of 40 and go down to it, 60 each → cash 120 of 200 =
        # 60%, past its target of 40 (20%). AAA is then 10 above its 30, exactly the band, and
        # nothing is to be bought, so it is not sold on just to be cash (ISSUE-138).
        assert plan.notes == ()
        sold, cash, notes = rebalanced(hs, STOCK_80_CASH_20, 0.0)
        assert sold == pytest.approx({"AAA": -60.0, "BBB": -60.0}) and cash == pytest.approx(120.0)
        # Stock 40% against 80 and cash 60% against 20, both stocks on their caps.
        low_high = ", ".join(
            coach.REBALANCE_OUTSIDE_PART_KO[side].format(classes=cls)
            for side, cls in (("below", "주식"), ("above", "현금"))
        )
        assert notes == (
            coach.REBALANCE_LEFT_OVER_CASH_KO.format(pct="60.0%"),
            still_outside(low_high, "cap"),
        )

    def test_b_two_explicit_15s_with_no_free_symbol_scale_up_to_40_each(self):
        hs = [holding("AAA", target=15), holding("BBB", target=15)]
        plan = construct_targets(hs, STOCK_80_CASH_20, WIDE, cash_known=True)
        assert plan.targets == pytest.approx({"AAA": 0.40, "BBB": 0.40})  # ×(80/30)
        assert plan.source == {"AAA": "scaled", "BBB": "scaled"}
        assert any("30%" in n and "80%" in n and "못 미쳐" in n for n in plan.notes)
        assert sum(plan.targets.values()) == pytest.approx(0.80)

    def test_c_a_zero_crypto_target_closes_the_coins(self):
        hs = [holding("AAA", value=800), holding("XXX", "crypto", value=200, currency="KRW")]
        plan = construct_targets(hs, STOCK_80_CASH_20, WIDE, cash_known=True)
        assert plan.targets["XXX"] == 0.0 and plan.source["XXX"] == "class_zero"
        assert plan.targets["AAA"] == pytest.approx(0.80) and plan.source["AAA"] == "remainder"
        assert plan.unallocated_pct == 0.0

    def test_d_a_crypto_target_with_no_coin_held_is_shared_by_the_held_classes(self):
        # D-042 4 and ISSUE-109: Policy() is 80/20/0. A cash target of 0 is "no cash target
        # set", so recorded cash has no class line and no target; no coin is held, so the
        # coin's 20 is left out: stock alone, 80/80 × 100 = 100 of the invested money.
        # AAA 100 won, cash 0: invested = equity, so AAA = 100% of equity under WIDE (cap 1.0).
        plan = construct_targets([holding("AAA")], Policy(), WIDE, cash_known=True, cash_krw=0.0)
        assert plan.class_targets == {"stock": 100.0, "crypto": None, "cash": None}
        assert plan.unallocated_pct == 0.0 and plan.cash_kept is False
        empty = coach.EMPTY_CLASS_NOTE_KO.format(cls="코인", target="20")
        assert empty in plan.notes and NO_PICK_NOTE_KO in empty
        assert plan.targets == pytest.approx({"AAA": 1.0})  # no new symbol
        assert sum(plan.targets.values()) <= 1 + 1e-9
        # AAA 100 beside 300 of cash: the cash stays where it is. 100% of the invested 100 is
        # 100/400 = 25% of equity, exactly what AAA is today.
        kept = construct_targets([holding("AAA")], Policy(), WIDE, cash_known=True, cash_krw=300.0)
        assert kept.cash_kept is True and kept.targets == pytest.approx({"AAA": 0.25})
        # Under the default 20% cap (of equity, cash in it) it stops at 20%.
        capped = construct_targets(
            [holding("AAA")], Policy(), RiskLimits(), cash_known=True, cash_krw=300.0
        )
        assert capped.targets == pytest.approx({"AAA": 0.20}) and capped.capped == ("AAA",)
        assert capped.unallocated_pct == 0.0

    def test_d_seventy_twenty_ten_with_cash_and_no_coin_is_87_5_and_12_5(self):
        # 70/20/10 with cash recorded and stocks only: stock 70 and cash 10 kept, scaled by
        # 100/80: 87.5 and 12.5; the coin's 20 is left out.
        pol = Policy(target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10)
        got = coach.held_class_targets(pol, True, {"stock"})
        assert got == pytest.approx({"stock": 87.5, "crypto": None, "cash": 12.5})
        plan = construct_targets([holding("AAA")], pol, WIDE, cash_known=True)
        assert plan.class_targets == pytest.approx({"stock": 87.5, "crypto": None, "cash": 12.5})
        assert plan.targets == pytest.approx({"AAA": 0.875})
        # Without a cash record: 70/(70 + 20) of the invested amount = 77.78 → alone 100.
        blind = coach.held_class_targets(pol, False, {"stock"})
        assert blind == pytest.approx({"stock": 100.0, "crypto": None, "cash": None})
        # Holding both: unchanged from the written targets (70/20/10; 77.78/22.22 blind).
        both = coach.held_class_targets(pol, True, {"stock", "crypto"})
        assert both == pytest.approx({"stock": 70.0, "crypto": 20.0, "cash": 10.0})

    def test_d_a_held_class_with_a_target_of_zero_stays_zero(self):
        # STOCK_80_CASH_20 holding a coin only, no cash record: written 80/0 of the invested
        # amount → kept crypto 0, the sum kept is 0 and stays 0 (not divided by zero).
        got = coach.held_class_targets(STOCK_80_CASH_20, False, {"crypto"})
        assert got == {"stock": None, "crypto": 0.0, "cash": None}

    def test_e_a_single_stock_with_an_80_percent_class_target_is_capped_at_20(self):
        plan = construct_targets([holding("AAA")], STOCK_80_CASH_20, RiskLimits(), cash_known=True)
        assert plan.targets == pytest.approx({"AAA": 0.20}) and plan.capped == ("AAA",)
        # AAA 100 won and 0 of cash: down to 20, so 80 of 100 is cash (the class's unplaced 60
        # and the cash target's 20), said from the book after the orders (ISSUE-126).
        assert plan.notes == ()
        moved, cash, notes = rebalanced([holding("AAA")], STOCK_80_CASH_20, 0.0)
        assert moved == pytest.approx({"AAA": -80.0}) and cash == pytest.approx(80.0)
        assert coach.REBALANCE_LEFT_OVER_CASH_KO.format(pct="80.0%") in notes

    def test_e_explicit_coin_targets_of_25_each_shrink_to_the_30_percent_class(self):
        pol = Policy(
            target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0, max_crypto_weight_pct=30
        )
        hs = [
            holding("AAA", target=70),
            holding("XXX", "crypto", target=25, currency="KRW"),
            holding("YYY", "crypto", target=25, currency="KRW"),
        ]
        # cash recorded as 0: not compared (no cash target), so the base is the 300 invested
        plan = construct_targets(hs, pol, WIDE, cash_known=True, cash_krw=0.0)
        assert plan.targets == pytest.approx({"AAA": 0.70, "XXX": 0.15, "YYY": 0.15})  # ×(30/50)
        assert plan.source["XXX"] == "scaled" and plan.source["YYY"] == "scaled"
        assert sum(plan.targets.values()) == pytest.approx(1.0)
        assert sum(plan.targets.values()) <= 1 + 1e-9

    def test_e_crypto_cap_binds_when_cash_unknown_renormalises_the_classes(self):
        pol = Policy(
            target_stock_pct=50, target_crypto_pct=25, target_cash_pct=25, max_crypto_weight_pct=30
        )
        hs = [
            holding("AAA", value=500),
            holding("XXX", "crypto", value=125, currency="KRW"),
            holding("YYY", "crypto", value=125, currency="KRW"),
        ]
        plan = construct_targets(hs, pol, RiskLimits(), cash_known=False)
        # 50/25 of the invested amount = 66.67/33.33; coins 16.67 each → class cap 30 → 15 each;
        # the stock 66.67 → symbol cap 20.
        assert plan.class_targets["stock"] == pytest.approx(200 / 3)
        assert plan.class_targets["crypto"] == pytest.approx(100 / 3)
        assert plan.class_targets["cash"] is None
        assert plan.targets == pytest.approx({"AAA": 0.20, "XXX": 0.15, "YYY": 0.15})
        assert set(plan.capped) == {"AAA", "XXX", "YYY"}
        assert sum(plan.targets.values()) == pytest.approx(0.50)
        # The orders (band 5% × 750 = 37.5): AAA 500 → 150. Each coin is 125 − 112.5 = 12.5 over
        # its target, inside the band, but together they are 33.33% of a 30% cap: 25 won too
        # many, shared 12.5 and 12.5. Cash 350 + 25 = 375 of 750 = 50%.
        assert not any("현금으로 남" in n for n in plan.notes)
        moved, cash, notes = rebalanced(hs, pol, None)
        assert moved == pytest.approx({"AAA": -350.0, "XXX": -12.5, "YYY": -12.5})
        assert cash == pytest.approx(375.0)
        # Unwritten, the whole is the 375 held: AAA 150 is 40%, each coin 112.5 is 30% and both
        # 60%, all above 20/20/20/30. Stock 40 against 66.7 and coins 60 against 33.3: out, and
        # AAA, the only stock, is on its cap.
        assert notes == (
            left_unwritten("50.0%", "AAA·XXX·YYY·코인 전체"),
            still_outside(STOCK_LESS_COIN_MORE, "cap", of_invested=True),
        )

    def test_cap_class_weights_scales_only_the_class_over_its_cap(self):
        out = cap_class_weights(
            {"XXX": 0.25, "YYY": 0.25, "AAA": 0.5},
            {"XXX": "crypto", "YYY": "crypto", "AAA": "stock"},
            {"crypto": 0.30},
        )
        assert out == pytest.approx({"XXX": 0.15, "YYY": 0.15, "AAA": 0.5})

    def test_spy_uses_the_80_percent_index_fund_cap(self):
        plan = construct_targets([holding("SPY")], STOCK_80_CASH_20, RiskLimits(), cash_known=True)
        assert plan.targets == pytest.approx({"SPY": 0.80}) and plan.capped == ()
        pol = Policy(target_stock_pct=90, target_crypto_pct=0, target_cash_pct=10)
        over = construct_targets([holding("SPY")], pol, RiskLimits(), cash_known=True)
        assert over.targets == pytest.approx({"SPY": 0.80}) and over.capped == ("SPY",)
        # SPY 100 won, cash 0: 80 stays, 20 is cash (10 the cap leaves over and the 10 target).
        assert over.notes == ()
        moved, cash, notes = rebalanced([holding("SPY")], pol, 0.0)
        assert moved == pytest.approx({"SPY": -20.0}) and cash == pytest.approx(20.0)
        assert coach.REBALANCE_LEFT_OVER_CASH_KO.format(pct="20.0%") in notes

    def test_policy_limits_narrow_the_symbol_cap_to_10_percent(self):
        pol = Policy(
            target_stock_pct=80, target_crypto_pct=0, target_cash_pct=20, max_position_weight_pct=10
        )
        plan = construct_targets([holding("AAA")], pol, pol.limits(RiskLimits()), cash_known=True)
        assert plan.targets == pytest.approx({"AAA": 0.10}) and plan.capped == ("AAA",)


# --- 7. rebalance band and cash -------------------------------------------------------------------


class TestRebalanceBand:
    """Equity 1,000,000, band 5 → min notional 50,000; a change of exactly 50,000 is skipped."""

    PLAN = plan_of(AAA=0.5, BBB=0.5)

    def test_four_points_of_drift_inside_a_five_point_band_means_no_orders(self):
        book = Book(0.0, {"AAA": 540_000.0, "BBB": 460_000.0})
        assert rebalance_plan(book, self.PLAN, WIDE, band_pt=5) == []

    def test_exactly_the_band_is_not_traded(self):
        book = Book(0.0, {"AAA": 550_000.0, "BBB": 450_000.0})
        assert rebalance_plan(book, self.PLAN, WIDE, band_pt=5) == []

    def test_six_points_of_drift_sells_60000_first_then_buys_60000(self):
        book = Book(0.0, {"AAA": 560_000.0, "BBB": 440_000.0})
        orders = rebalance_plan(book, self.PLAN, WIDE, band_pt=5)
        assert [(d.order.symbol, d.order.side, d.status) for d in orders] == [
            ("AAA", "sell", "accepted"),
            ("BBB", "buy", "accepted"),
        ]
        assert [d.notional for d in orders] == pytest.approx([60_000.0, 60_000.0])
        assert all(d.reasons == () for d in orders)

    def test_a_buy_beyond_the_sale_proceeds_is_clipped_to_cash(self):
        plan = plan_of(AAA=0.5, BBB=0.3, CCC=0.2)
        book = Book(0.0, {"AAA": 540_000.0, "BBB": 400_000.0, "CCC": 60_000.0})
        orders = rebalance_plan(book, plan, WIDE, band_pt=5)
        # AAA: −40,000 is inside the band; BBB: −100,000 sold; CCC: +140,000 wanted, 100,000 cash.
        assert [(d.order.symbol, d.order.side) for d in orders] == [("BBB", "sell"), ("CCC", "buy")]
        sell, buy = orders
        assert sell.status == "accepted" and sell.notional == pytest.approx(100_000.0)
        assert buy.order.notional == pytest.approx(140_000.0)
        assert buy.status == "clipped" and buy.notional == pytest.approx(100_000.0)
        assert buy.reasons == ("cash",)

    def test_a_buy_with_nothing_sold_and_no_cash_is_rejected(self):
        plan = plan_of(AAA=0.5, BBB=0.4, CCC=0.1)
        book = Book(0.0, {"AAA": 530_000.0, "BBB": 430_000.0, "CCC": 40_000.0})
        orders = rebalance_plan(book, plan, WIDE, band_pt=5)
        assert [(d.order.symbol, d.order.side, d.status, d.notional) for d in orders] == [
            ("CCC", "buy", "rejected", 0.0)
        ]
        assert orders[0].order.notional == pytest.approx(60_000.0)
        assert "cash" in orders[0].reasons

    def test_the_per_order_cap_clips_a_buy_to_5_percent_of_equity(self):
        limits = RiskLimits(max_position_weight=1.0, max_order_fraction=0.05)
        book = Book(0.0, {"AAA": 560_000.0, "BBB": 440_000.0})
        sell, buy = rebalance_plan(book, self.PLAN, limits, band_pt=5)
        # 5% of 1,000,000 is all BBB may buy at once, and AAA is sold only to pay for it: the
        # other 10,000 above its target would just sit as cash (ISSUE-138).
        assert sell.status == "accepted" and sell.notional == pytest.approx(50_000.0)
        assert buy.status == "clipped" and buy.notional == pytest.approx(50_000.0)
        assert buy.reasons == ("max_order_fraction",)


# --- 8. required annual return --------------------------------------------------------------------


class TestRequiredReturn:
    def test_doubling_in_ten_years_needs_7_1773_percent(self):
        r = required_annual_return_pct(1e7, 0, 2e7, 10)
        assert r == pytest.approx((2 ** (1 / 10) - 1) * 100, abs=1e-9)
        assert r == pytest.approx(7.1773, abs=1e-3)

    def test_contributions_that_reach_the_goal_at_zero_need_no_return(self):
        # 12 × 1,000,000 × 10 = 120,000,000 exactly → f(0) = 0 ≥ 0 → None
        assert required_annual_return_pct(0, 1_000_000, 120_000_000, 10) is None
        r = required_annual_return_pct(0, 1_000_000, 120_000_001, 10)
        assert r is not None and 0 < r < 1e-3

    def test_a_mixed_case_inverts_the_annuity_formula(self):
        # At 5% a year for 10 years: c·1.05¹⁰ + 12·m·(1.05¹⁰ − 1)/0.05
        growth = 1.05**10
        goal = 10_000_000 * growth + 12 * 1_000_000 * (growth - 1) / 0.05
        assert required_annual_return_pct(10_000_000, 1_000_000, goal, 10) == pytest.approx(
            5.0, abs=1e-9
        )

    def test_none_when_the_goal_is_below_the_current_value_or_there_is_no_time(self):
        assert required_annual_return_pct(2e7, 0, 1e7, 10) is None
        assert required_annual_return_pct(1e7, 0, 2e7, 0) is None


# --- 9. habits in the trade log -------------------------------------------------------------------


class TestChasingBuys:
    START = date(2026, 1, 1)

    def bars(self, last: float) -> pd.Series:
        # 30 daily bars; for a buy on day 31 the last close is bar 29 and the close 20 bars
        # earlier is bar 9, which stays at 100.
        values = [100.0] * 30
        values[29] = last
        return daily(values, self.START)

    def test_plus_20_percent_is_flagged_plus_10_and_exactly_15_are_not(self):
        buy_day = self.START + timedelta(days=30)
        trades = [
            trade(1, "UP", "buy", buy_day, 120.0),
            trade(2, "MILD", "buy", buy_day, 110.0),
            trade(3, "EDGE", "buy", buy_day, 115.0),
        ]
        closes = {"UP": self.bars(120), "MILD": self.bars(110), "EDGE": self.bars(115)}
        flags, skipped = chasing_buys(trades, closes, lookback=20, threshold_pct=15)
        assert [(f.trade_id, f.symbol) for f in flags] == [(1, "UP")]
        assert flags[0].value == pytest.approx(20.0, abs=1e-9)
        assert skipped == 0

    def test_buys_without_21_prior_bars_are_skipped_not_judged(self):
        trades = [
            trade(1, "UP", "buy", self.START, 100.0),  # first bar: nothing before it
            trade(2, "UP", "buy", self.START + timedelta(days=20), 100.0),  # 20 bars before
            trade(3, "UP", "buy", self.START + timedelta(days=21), 100.0),  # 21 bars: judged
        ]
        flags, skipped = chasing_buys(trades, {"UP": self.bars(120)})
        assert skipped == 2 and flags == []


class TestAveragingDownBelowCut:
    def test_84_and_85_are_at_or_below_the_15_percent_line_86_is_not(self):
        d = date(2026, 3, 2)
        trades = [
            trade(1, "AAA", "buy", d, 84.0, avg_before=100.0, qty_before=10),
            trade(2, "AAA", "buy", d, 86.0, avg_before=100.0, qty_before=10),
            trade(3, "AAA", "buy", d, 85.0, avg_before=100.0, qty_before=10),
            trade(4, "AAA", "buy", d, 84.0, avg_before=None, qty_before=0),  # first buy
            trade(5, "AAA", "buy", d, 84.0, avg_before=100.0, qty_before=0),  # nothing held
        ]
        flags = averaging_down_below_cut(trades, lambda symbol, cls: 15.0)
        assert [f.trade_id for f in flags] == [1, 3]
        assert flags[0].value == pytest.approx(-16.0, abs=1e-9)
        assert flags[1].value == pytest.approx(-15.0, abs=1e-9)
        # (84 − 100)/100 and (85 − 100)/100, no "-" sign; the stop line with a true minus.
        assert flags[0].detail == "평균단가보다 16.0% 낮은 가격(손절선 −15%)에서 추가 매수했습니다"
        assert flags[1].detail == "평균단가보다 15.0% 낮은 가격(손절선 −15%)에서 추가 매수했습니다"


class TestRuleLag:
    START = date(2026, 4, 1)

    def test_five_trailing_closes_at_or_below_85(self):
        closes = daily([100, 100, 100, 85, 84, 83, 85, 80], self.START)
        flags = rule_lag([("AAA", 100.0, 15.0)], {"AAA": closes}, min_days=5)
        assert len(flags) == 1
        f = flags[0]
        assert f.symbol == "AAA" and f.days == 5
        assert f.cut_price == pytest.approx(85.0)
        assert f.since == self.START + timedelta(days=3) and f.last_close == 80.0

    def test_four_trailing_closes_are_under_the_five_day_minimum(self):
        closes = daily([80, 80, 100, 84, 84, 84, 84], self.START)  # the early dip does not count
        assert rule_lag([("AAA", 100.0, 15.0)], {"AAA": closes}) == []
        f = rule_lag([("AAA", 100.0, 15.0)], {"AAA": closes}, min_days=4)[0]
        assert f.days == 4 and f.since == self.START + timedelta(days=3)


class TestOvertrading:
    QUIET = [MonthCount(f"2025-{m:02d}", 2, 2, 4) for m in range(1, 13)]

    def test_14_trades_after_12_months_of_4_is_flagged(self):
        out = overtrading([*self.QUIET, MonthCount("2026-01", 7, 7, 14)])
        assert [(m.month, m.total) for m in out] == [("2026-01", 14)]

    def test_5_trades_is_under_min_trades_and_8_is_not_above_twice_the_average(self):
        assert overtrading([*self.QUIET, MonthCount("2026-01", 3, 2, 5)]) == []
        assert overtrading([*self.QUIET, MonthCount("2026-01", 4, 4, 8)]) == []
        assert [m.total for m in overtrading([*self.QUIET, MonthCount("2026-01", 5, 4, 9)])] == [9]

    def test_from_the_trade_log(self):
        trades, n = [], 0
        for m in range(1, 13):
            for k in range(4):
                n += 1
                side = "buy" if k < 2 else "sell"
                trades.append(trade(n, "AAA", side, date(2025, m, 1 + k), 10.0))
        for k in range(14):
            n += 1
            side = "buy" if k % 2 == 0 else "sell"
            trades.append(trade(n, "AAA", side, date(2026, 1, 1 + k), 10.0))
        counts = monthly_trade_counts(trades)
        assert len(counts) == 13 and counts[-1] == MonthCount("2026-01", 7, 7, 14)
        assert [m.month for m in overtrading(counts)] == ["2026-01"]


class TestQuickRebuyAfterLoss:
    def test_seven_and_ten_days_are_flagged_eleven_is_not(self):
        d = date(2026, 5, 1)
        trades = [
            trade(1, "AAA", "sell", d, 90.0, avg_before=100.0, qty_before=5),
            trade(2, "AAA", "buy", d + timedelta(days=7), 91.0),
            trade(3, "BBB", "sell", d, 90.0, avg_before=100.0, qty_before=5),
            trade(4, "BBB", "buy", d + timedelta(days=11), 91.0),
            trade(5, "CCC", "sell", d, 100.0, avg_before=100.0, qty_before=5),  # not a loss
            trade(6, "CCC", "buy", d + timedelta(days=1), 99.0),
            trade(7, "DDD", "sell", d, 90.0, avg_before=100.0, qty_before=5),
            trade(8, "DDD", "buy", d + timedelta(days=10), 91.0),  # on the window's edge
        ]
        flags = quick_rebuy_after_loss(trades, days=10)
        assert [(f.trade_id, f.symbol, f.value) for f in flags] == [
            (2, "AAA", 7.0),
            (8, "DDD", 10.0),
        ]
        # (90 − 100)/100 = −10.0%, worded without a sign as "10.0% 낮은" (ISSUE-085); 7 and
        # 10 days from 2026-05-01.
        assert flags[0].detail == (
            "평균단가보다 10.0% 낮은 가격에 손실 매도한 7일 뒤 같은 종목을 다시 샀습니다"
        )
        assert flags[1].detail == (
            "평균단가보다 10.0% 낮은 가격에 손실 매도한 10일 뒤 같은 종목을 다시 샀습니다"
        )


# --- 10. short history, coverage, grid ------------------------------------------------------------


class TestShortHistoryAndCoverage:
    def frame(self, c_bars: int = 50) -> pd.DataFrame:
        a = alternating(0.20 / SQRT252, 300)
        b = alternating(0.50 / SQRT252, 300)
        c = pd.Series(np.nan, index=a.index)
        c.iloc[-c_bars:] = alternating(0.30 / SQRT252, c_bars).to_numpy()
        return pd.DataFrame({"A": a, "B": b, "C": c})

    def test_the_short_symbol_is_excluded_and_the_rest_renormalised(self, fixed_correlation):
        fixed_correlation(np.ones((2, 2)))  # ρ = 1 makes σ_p = Σ wᵢσᵢ, so the weights show
        w = risk_window(
            self.frame(), {"A": 50, "B": 30, "C": 20}, 1_000_000, name="3y", periods_per_year=252
        )
        assert w.excluded == (Excluded("C", 50),) and w.included == ("A", "B")
        assert w.coverage_pct == pytest.approx(80.0)
        # 50/80 = 62.5% and 30/80 = 37.5% of the whole: 0.625·0.20 + 0.375·0.50 = 0.3125
        assert w.annual_vol_pct == pytest.approx(31.25, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(312_500.0, abs=1e-6)
        assert w.usable and w.rows == 300 and w.method == "ledoit_wolf"

    def test_70_percent_coverage_is_not_usable_but_the_figure_is_still_computed(
        self, fixed_correlation
    ):
        fixed_correlation(np.ones((2, 2)))
        w = risk_window(
            self.frame(), {"A": 40, "B": 30, "C": 30}, 1000, name="3y", periods_per_year=252
        )
        assert w.coverage_pct == pytest.approx(70.0)
        assert w.usable is False
        assert w.reason is not None and "C" in w.reason and "70%" in w.reason and "75%" in w.reason
        # 40/70·0.20 + 30/70·0.50 = 0.32857
        assert w.annual_vol_pct == pytest.approx((40 / 70 * 0.2 + 30 / 70 * 0.5) * 100, abs=1e-9)

    def test_fewer_than_120_common_rows_uses_the_identity_correlation(self):
        index = pd.bdate_range(D0, periods=300)
        a = pd.Series(np.nan, index=index)
        b = pd.Series(np.nan, index=index)
        # A has rows 0..149, B rows 100..299: 50 common rows (100..149). Each run is tiled from
        # a 50-row ±c block, so the block on the overlap has mean 0 and the exact deviation.
        a.iloc[:150] = np.tile(alternating(0.20 / SQRT252, 50).to_numpy(), 3)
        b.iloc[100:] = np.tile(alternating(0.50 / SQRT252, 50).to_numpy(), 4)
        w = risk_window(
            pd.DataFrame({"A": a, "B": b}),
            {"A": 50, "B": 50},
            1000,
            name="3y",
            periods_per_year=252,
        )
        assert w.included == ("A", "B") and w.excluded == ()
        assert w.rows == 50 and w.method == "identity"
        assert w.start == index[100].date() and w.end == index[149].date()
        # identity: √(0.25·0.04 + 0.25·0.25) = √0.0725 = 0.26926
        assert w.annual_vol_pct == pytest.approx(math.sqrt(0.0725) * 100, abs=1e-9)
        assert w.usable is False and w.reason is not None and "50일" in w.reason


class TestKrwReturnFrame:
    def test_usd_close_times_the_rate_of_the_day_and_krw_as_is(self):
        days = pd.to_datetime([date(2026, 2, 2), date(2026, 2, 3)])
        closes = {
            "AAA": pd.Series([100.0, 110.0], index=days),
            "XXX": pd.Series([50_000.0, 55_000.0], index=days),
        }
        fx = pd.Series([1300.0, 1400.0], index=days)
        r = krw_return_frame(closes, fx, {"AAA": "USD", "XXX": "KRW"}, "all")
        assert len(r) == 1 and r.index[0] == days[1]
        # 100 × 1300 = 130,000 → 110 × 1400 = 154,000
        assert r.iloc[0]["AAA"] == pytest.approx(154_000 / 130_000 - 1, abs=1e-12)
        assert r.iloc[0]["AAA"] == pytest.approx(0.1846154, abs=1e-7)
        assert r.iloc[0]["XXX"] == pytest.approx(0.10, abs=1e-12)

    def test_stock_grid_folds_the_coin_weekend_into_monday(self):
        fri = date(2026, 1, 9)
        assert fri.weekday() == 4
        sat, sun, mon = (fri + timedelta(days=i) for i in (1, 2, 3))
        coin = pd.Series([100.0, 105.0, 110.0, 115.0], index=pd.to_datetime([fri, sat, sun, mon]))
        stock = pd.Series([50.0, 52.0], index=pd.to_datetime([fri, mon]))
        fx = pd.Series([1000.0, 1100.0], index=pd.to_datetime([fri, mon]))
        currency = {"S": "USD", "C": "KRW"}
        on_stock = krw_return_frame(
            {"S": stock, "C": coin},
            fx,
            currency,
            "stock",
            asset_class={"S": "stock", "C": "crypto"},
        )
        assert [d.date() for d in on_stock.index] == [mon]
        assert on_stock.iloc[0]["C"] == pytest.approx(0.15, abs=1e-12)  # 100 → 115 over the weekend
        assert on_stock.iloc[0]["S"] == pytest.approx(57_200 / 50_000 - 1, abs=1e-12)  # 0.144
        every_day = krw_return_frame({"S": stock, "C": coin}, fx, currency, "all")
        assert [d.date() for d in every_day.index] == [sat, sun, mon]
        assert every_day["C"].tolist() == pytest.approx([0.05, 110 / 105 - 1, 115 / 110 - 1])
        assert every_day["S"].tolist() == pytest.approx([0.0, 0.0, 0.144])  # carried over Sat/Sun


# --- 11. which holdings make the swing: risk_contributions (D-039) --------------------------------


def vol_frame(rows: int = 300, **annual_vol: float) -> pd.DataFrame:
    """One ±c column per symbol whose sample deviation is exactly `annual_vol`/√252 a day. The
    columns move in step, so every test that uses two of them pins the correlation."""
    return pd.DataFrame({s: alternating(v / SQRT252, rows) for s, v in annual_vol.items()})


def zero_returns(rows: int = 300) -> pd.Series:
    return pd.Series(0.0, index=pd.bdate_range(D0, periods=rows))


def short_history_frame(ccc_bars: int = 50) -> pd.DataFrame:
    """AAA (20% a year) and BBB (50%) over 300 rows; CCC (30%) only on the last `ccc_bars`."""
    frame = vol_frame(AAA=0.20, BBB=0.50)
    ccc = pd.Series(np.nan, index=frame.index)
    ccc.iloc[-ccc_bars:] = alternating(0.30 / SQRT252, ccc_bars).to_numpy()
    return frame.assign(CCC=ccc)


def contributions(frame: pd.DataFrame, weights_pct, **kwargs):
    return risk_contributions(frame, weights_pct, name="1y", periods_per_year=252, **kwargs)


def window_of(frame: pd.DataFrame, weights_pct, equity: float = 1_000_000.0, **kwargs):
    return risk_window(frame, weights_pct, equity, name="1y", periods_per_year=252, **kwargs)


def shares(result) -> dict[str, float]:
    return {i.symbol: i.contribution_pct for i in result.items}


def vol_points(result) -> dict[str, float]:
    return {i.symbol: i.vol_contribution_pct for i in result.items}


# RiskContributions' docstring: these "are equal to those of `risk_window` called with the same
# arguments".
SHARED_WITH_RISK_WINDOW = (
    "name",
    "grid",
    "periods_per_year",
    "rows",
    "start",
    "end",
    "coverage_pct",
    "included",
    "excluded",
    "method",
    "usable",
    "reason",
)


def assert_same_window(c, w) -> None:
    for name in SHARED_WITH_RISK_WINDOW:
        assert getattr(c, name) == getattr(w, name), name
    assert c.annual_vol_pct == pytest.approx(w.annual_vol_pct, rel=1e-12, abs=1e-12)


class TestRiskContributions:
    """Share of the variance cᵢ = wᵢ(Σw)ᵢ / wᵀΣw with Σᵢⱼ = ρᵢⱼσᵢσⱼ; the same split in
    volatility points is wᵢ(Σw)ᵢ / √(wᵀΣw). Base case: w = (0.6, 0.4), σ = (0.20, 0.50)."""

    def two(self, fixed_correlation, rho: float, weights_pct=None):
        fixed_correlation([[1.0, rho], [rho, 1.0]])
        frame = vol_frame(AAA=0.20, BBB=0.50)
        weights_pct = weights_pct or {"AAA": 60, "BBB": 40}
        return contributions(frame, weights_pct), window_of(frame, weights_pct)

    def test_rho_0_3_splits_the_variance_31_4_to_68_6(self, fixed_correlation):
        c, w = self.two(fixed_correlation, 0.3)
        # Σ = [[0.04, 0.03], [0.03, 0.25]]  (0.3·0.2·0.5 = 0.03)
        # (Σw)_A = 0.04·0.6 + 0.03·0.4 = 0.024 + 0.012 = 0.036 → w_A·(Σw)_A = 0.0216
        # (Σw)_B = 0.03·0.6 + 0.25·0.4 = 0.018 + 0.100 = 0.118 → w_B·(Σw)_B = 0.0472
        # wᵀΣw = 0.0216 + 0.0472 = 0.0688 (the 0.0144 + 0.04 + 0.0144 of section 1)
        assert shares(c) == pytest.approx({"AAA": 31.3953, "BBB": 68.6047}, abs=1e-4)
        assert shares(c) == pytest.approx({"AAA": 100 * 27 / 86, "BBB": 100 * 59 / 86}, abs=1e-9)
        assert c.annual_vol_pct == pytest.approx(26.2298, abs=1e-4)
        # 0.0216/√0.0688 = 0.082349 and 0.0472/√0.0688 = 0.179948; together √0.0688 = 0.262298
        assert vol_points(c) == pytest.approx({"AAA": 8.2349, "BBB": 17.9948}, abs=1e-4)
        assert sum(vol_points(c).values()) == pytest.approx(math.sqrt(0.0688) * 100, abs=1e-9)
        assert [i.symbol for i in c.items] == ["AAA", "BBB"]
        assert [i.weight_pct for i in c.items] == pytest.approx([60.0, 40.0], abs=1e-12)
        assert [i.standalone_vol_pct for i in c.items] == pytest.approx([20.0, 50.0], abs=1e-9)
        assert c.usable and c.reason is None and c.rows == 300 and c.method == "ledoit_wolf"
        assert_same_window(c, w)

    @pytest.mark.parametrize(
        "rho,share,points,vol",
        [
            # ρ = 1: parts ∝ wᵢσᵢ = 0.12 and 0.20 of 0.32
            (1.0, (37.5, 62.5), (12.0, 20.0), 32.0),
            # ρ = −1: (Σw)_A = 0.024 − 0.1·0.4 = −0.016 → −0.0096; (Σw)_B = −0.06 + 0.1 = 0.04
            # → 0.016; variance 0.0064 = (0.12 − 0.20)²; −0.0096/0.0064 and 0.016/0.0064
            (-1.0, (-150.0, 250.0), (-12.0, 20.0), 8.0),
            # ρ = 0: 0.0144 and 0.04 of 0.0544 = 9/34 and 25/34
            (
                0.0,
                (26.470588, 73.529412),
                (1.44 / math.sqrt(0.0544), 4.0 / math.sqrt(0.0544)),
                math.sqrt(0.0544) * 100,
            ),
        ],
    )
    def test_the_correlation_moves_the_split(self, fixed_correlation, rho, share, points, vol):
        c, w = self.two(fixed_correlation, rho)
        assert [i.contribution_pct for i in c.items] == pytest.approx(share, abs=1e-6)
        assert [i.vol_contribution_pct for i in c.items] == pytest.approx(points, abs=1e-8)
        assert c.annual_vol_pct == pytest.approx(vol, abs=1e-8)
        assert sum(shares(c).values()) == pytest.approx(100.0, abs=1e-8)
        assert sum(vol_points(c).values()) == pytest.approx(c.annual_vol_pct, abs=1e-8)
        assert c.usable
        assert_same_window(c, w)

    def test_a_holding_that_moves_against_the_rest_has_a_negative_share(self, fixed_correlation):
        c, _ = self.two(fixed_correlation, -1.0)
        assert shares(c)["AAA"] < 0 < shares(c)["BBB"]
        assert vol_points(c)["AAA"] == pytest.approx(-12.0, abs=1e-8)

    def test_equal_uncorrelated_holdings_split_50_50(self, fixed_correlation):
        fixed_correlation(np.eye(2))
        c = contributions(vol_frame(AAA=0.30, BBB=0.30), {"AAA": 50, "BBB": 50})
        assert shares(c) == pytest.approx({"AAA": 50.0, "BBB": 50.0}, abs=1e-9)
        # √(2·0.25·0.09) = √0.045 = 0.212132, half of it each
        assert c.annual_vol_pct == pytest.approx(21.2132, abs=1e-4)
        assert vol_points(c) == pytest.approx({"AAA": 10.6066, "BBB": 10.6066}, abs=1e-4)

    def test_a_single_holding_carries_all_of_it(self):
        frame = vol_frame(AAA=0.20)
        c = contributions(frame, {"AAA": 50})
        assert shares(c) == {"AAA": pytest.approx(100.0, abs=1e-9)}
        assert vol_points(c) == {"AAA": pytest.approx(10.0, abs=1e-9)}  # 0.5 × 20%
        assert c.annual_vol_pct == pytest.approx(10.0, abs=1e-9)
        assert c.items[0].weight_pct == 50.0
        assert c.items[0].standalone_vol_pct == pytest.approx(20.0, abs=1e-9)
        assert c.method == "single" and c.usable
        assert_same_window(c, window_of(frame, {"AAA": 50}))

    def test_three_holdings_where_a_20_percent_weight_weighs_as_much_as_the_50(
        self, fixed_correlation
    ):
        fixed_correlation([[1.0, 0.5, 0.0], [0.5, 1.0, -0.5], [0.0, -0.5, 1.0]])
        frame = vol_frame(AAA=0.10, BBB=0.20, CCC=0.40)
        weights_pct = {"AAA": 50, "BBB": 30, "CCC": 20}
        c = contributions(frame, weights_pct)
        # Σ = [[0.01, 0.01, 0], [0.01, 0.04, −0.04], [0, −0.04, 0.16]]
        # Σw = (0.005 + 0.003, 0.005 + 0.012 − 0.008, −0.012 + 0.032) = (0.008, 0.009, 0.020)
        # w∘Σw = (0.0040, 0.0027, 0.0040), variance 0.0107
        assert shares(c) == pytest.approx(
            {"AAA": 40 / 1.07, "BBB": 27 / 1.07, "CCC": 40 / 1.07}, abs=1e-8
        )
        assert shares(c) == pytest.approx(
            {"AAA": 37.3832, "BBB": 25.2336, "CCC": 37.3832}, abs=1e-4
        )
        assert c.annual_vol_pct == pytest.approx(10.3441, abs=1e-4)  # √0.0107
        assert vol_points(c) == pytest.approx(
            {"AAA": 3.8669, "BBB": 2.6102, "CCC": 3.8669}, abs=1e-4
        )
        assert_same_window(c, window_of(frame, weights_pct))

    def test_items_keep_the_order_of_the_weights(self, fixed_correlation):
        c, _ = self.two(fixed_correlation, 0.3, {"BBB": 40, "AAA": 60})
        assert [i.symbol for i in c.items] == ["BBB", "AAA"] and c.included == ("BBB", "AAA")
        # The pinned matrix is symmetric, so the split is the same with the order turned round.
        assert shares(c) == pytest.approx({"AAA": 100 * 27 / 86, "BBB": 100 * 59 / 86}, abs=1e-9)

    def test_cash_scales_the_volatility_but_not_the_shares(self, fixed_correlation):
        full, _ = self.two(fixed_correlation, 0.3)
        half, w = self.two(fixed_correlation, 0.3, {"AAA": 30, "BBB": 20})
        assert shares(half) == pytest.approx(shares(full), abs=1e-9)
        assert half.annual_vol_pct == pytest.approx(math.sqrt(0.0688) * 50, abs=1e-9)  # 13.1149
        assert sum(vol_points(half).values()) == pytest.approx(half.annual_vol_pct, abs=1e-9)
        assert [i.weight_pct for i in half.items] == pytest.approx([30.0, 20.0])
        assert_same_window(half, w)

    def test_a_short_history_is_excluded_and_the_rest_renormalised_as_in_risk_window(
        self, fixed_correlation
    ):
        fixed_correlation(np.ones((2, 2)))  # ρ = 1 → parts ∝ wᵢσᵢ
        frame, weights_pct = short_history_frame(), {"AAA": 50, "BBB": 30, "CCC": 20}
        c = contributions(frame, weights_pct)
        assert c.excluded == (Excluded("CCC", 50),) and c.included == ("AAA", "BBB")
        assert [i.symbol for i in c.items] == ["AAA", "BBB"]  # nothing made up for CCC
        assert c.coverage_pct == pytest.approx(80.0)
        # 50/80 and 30/80 of the whole: wσ = 0.625·0.20 = 0.125 and 0.375·0.50 = 0.1875
        assert [i.weight_pct for i in c.items] == pytest.approx([62.5, 37.5])
        assert shares(c) == pytest.approx({"AAA": 40.0, "BBB": 60.0}, abs=1e-9)
        assert vol_points(c) == pytest.approx({"AAA": 12.5, "BBB": 18.75}, abs=1e-9)
        assert c.annual_vol_pct == pytest.approx(31.25, abs=1e-9)
        assert c.usable
        assert_same_window(c, window_of(frame, weights_pct))

    def test_70_percent_coverage_is_not_usable(self, fixed_correlation):
        fixed_correlation(np.ones((2, 2)))
        frame, weights_pct = short_history_frame(), {"AAA": 40, "BBB": 30, "CCC": 30}
        c = contributions(frame, weights_pct)
        assert c.coverage_pct == pytest.approx(70.0) and c.usable is False
        assert c.reason is not None and "CCC" in c.reason and "70%" in c.reason
        # wσ = 4/7·0.20 and 3/7·0.50 → 0.8 : 1.5 of 2.3
        assert shares(c) == pytest.approx({"AAA": 80 / 2.3, "BBB": 150 / 2.3}, abs=1e-9)
        assert_same_window(c, window_of(frame, weights_pct))

    def test_exactly_75_percent_coverage_is_usable(self, fixed_correlation):
        fixed_correlation(np.ones((2, 2)))
        c = contributions(short_history_frame(), {"AAA": 45, "BBB": 30, "CCC": 25})
        assert c.coverage_pct == pytest.approx(75.0) and c.usable and c.reason is None
        # wσ = 45/75·0.20 = 0.12 and 30/75·0.50 = 0.20 of 0.32
        assert shares(c) == pytest.approx({"AAA": 37.5, "BBB": 62.5}, abs=1e-9)
        assert c.annual_vol_pct == pytest.approx(32.0, abs=1e-9)

    def test_exactly_120_rows_are_enough_and_119_are_not(self, fixed_correlation):
        fixed_correlation([[1.0, 0.3], [0.3, 1.0]])
        frame, weights_pct = vol_frame(AAA=0.20, BBB=0.50), {"AAA": 60, "BBB": 40}
        enough = contributions(frame.iloc[:120], weights_pct)
        assert enough.rows == 120 and enough.usable and enough.method == "ledoit_wolf"
        # both deviations scale by the same factor on the shorter run, so the split stays
        assert shares(enough) == pytest.approx(
            {"AAA": 100 * 27 / 86, "BBB": 100 * 59 / 86}, abs=1e-8
        )
        short = contributions(frame.iloc[:119], weights_pct)
        assert short.usable is False and short.items == ()
        assert short.excluded == (Excluded("AAA", 119), Excluded("BBB", 119))

    def test_fewer_than_120_common_rows_uses_the_identity_and_is_not_usable(self):
        index = pd.bdate_range(D0, periods=300)
        a = pd.Series(np.nan, index=index)
        b = pd.Series(np.nan, index=index)
        a.iloc[:150] = np.tile(alternating(0.20 / SQRT252, 50).to_numpy(), 3)
        b.iloc[100:] = np.tile(alternating(0.50 / SQRT252, 50).to_numpy(), 4)
        frame, weights_pct = pd.DataFrame({"AAA": a, "BBB": b}), {"AAA": 50, "BBB": 50}
        c = contributions(frame, weights_pct)
        assert c.rows == 50 and c.method == "identity" and c.usable is False
        assert c.reason is not None and "50일" in c.reason
        # identity: 0.25·0.04 = 0.01 and 0.25·0.25 = 0.0625 of 0.0725
        assert shares(c) == pytest.approx({"AAA": 100 / 7.25, "BBB": 625 / 7.25}, abs=1e-9)
        assert shares(c) == pytest.approx({"AAA": 13.7931, "BBB": 86.2069}, abs=1e-4)
        assert c.annual_vol_pct == pytest.approx(math.sqrt(0.0725) * 100, abs=1e-9)
        assert_same_window(c, window_of(frame, weights_pct))

    def test_rows_with_a_gap_are_dropped_for_every_symbol(self, fixed_correlation):
        fixed_correlation([[1.0, 0.3], [0.3, 1.0]])
        frame = vol_frame(AAA=0.20, BBB=0.50)
        frame.iloc[10:20, 0] = np.nan  # five (+c, −c) pairs of AAA
        c = contributions(frame, {"AAA": 60, "BBB": 40})
        # 290 common rows of ±c with c = σ·√(299/300): the sample deviation of both columns
        # becomes σ·√(299/300 · 290/289), so the split stays and the volatility scales.
        k = math.sqrt(299 / 300 * 290 / 289)
        assert c.rows == 290 and c.usable
        assert shares(c) == pytest.approx({"AAA": 100 * 27 / 86, "BBB": 100 * 59 / 86}, abs=1e-8)
        assert c.annual_vol_pct == pytest.approx(math.sqrt(0.0688) * 100 * k, abs=1e-8)
        assert [i.standalone_vol_pct for i in c.items] == pytest.approx([20 * k, 50 * k], abs=1e-8)
        assert_same_window(c, window_of(frame, {"AAA": 60, "BBB": 40}))

    def test_nothing_to_compute_gives_no_items_and_says_why(self):
        frame = vol_frame(AAA=0.20, BBB=0.50)
        cases = [
            (frame.iloc[:119], {"AAA": 60, "BBB": 40}, {}, ("AAA", "BBB")),  # all too short
            (frame, {"AAA": 0, "BBB": 0}, {}, ()),  # nothing held
            (frame, {}, {}, ()),
            (frame, {"CCC": 100}, {}, ("CCC",)),  # no such column
            (frame.iloc[:1], {"AAA": 60, "BBB": 40}, {"min_rows": 1}, ()),  # a single row
        ]
        for data, weights_pct, kwargs, short in cases:
            c = contributions(data, weights_pct, **kwargs)
            assert c.items == () and c.rows == 0 and c.annual_vol_pct == 0.0
            assert c.usable is False and c.reason
            assert tuple(e.symbol for e in c.excluded) == short
            assert c.start is None and c.end is None and c.method == "none"
            assert_same_window(c, window_of(data, weights_pct, **kwargs))

    def test_a_flat_single_holding_is_not_usable_and_has_zero_everywhere(self):
        frame = pd.DataFrame({"AAA": zero_returns()})
        c = contributions(frame, {"AAA": 100})
        assert c.usable is False and c.reason is not None and coach.FLAT_WINDOW_KO in c.reason
        assert c.annual_vol_pct == 0.0 and c.rows == 300
        item = c.items[0]
        assert (item.symbol, item.weight_pct) == ("AAA", 100.0)
        assert item.contribution_pct == 0.0 and item.vol_contribution_pct == 0.0
        assert item.standalone_vol_pct == 0.0
        w = window_of(frame, {"AAA": 100})
        assert w.annual_vol_pct == 0.0 and w.swing_1sigma_krw == 0.0 and w.max_drawdown_pct == 0.0
        assert_same_window(c, w)

    def test_a_constant_non_zero_return_is_flat_too(self):
        # +0.1% every day: the deviation is rounding noise (about 1e-18), not a swing.
        frame = pd.DataFrame({"AAA": zero_returns() + 0.001})
        c = contributions(frame, {"AAA": 100})
        assert c.usable is False and coach.FLAT_WINDOW_KO in (c.reason or "")
        assert c.annual_vol_pct == 0.0 and shares(c) == {"AAA": 0.0}
        assert_same_window(c, window_of(frame, {"AAA": 100}))

    @pytest.mark.filterwarnings("ignore:invalid value encountered:RuntimeWarning")
    def test_two_flat_holdings_with_the_real_correlation_give_zeros_not_nan(self):
        # Not pinned: `aggregate.correlation` divides 0 by 0 here, and no NaN may come out.
        frame = pd.DataFrame({"AAA": zero_returns(), "BBB": zero_returns()})
        c = contributions(frame, {"AAA": 50, "BBB": 50})
        w = window_of(frame, {"AAA": 50, "BBB": 50})
        assert c.usable is False and coach.FLAT_WINDOW_KO in (c.reason or "")
        assert c.annual_vol_pct == 0.0 and w.annual_vol_pct == 0.0 and w.swing_1sigma_krw == 0.0
        assert shares(c) == {"AAA": 0.0, "BBB": 0.0} and vol_points(c) == {"AAA": 0.0, "BBB": 0.0}
        assert_same_window(c, w)

    @pytest.mark.filterwarnings("ignore:invalid value encountered:RuntimeWarning")
    def test_one_constant_column_beside_a_mover_is_not_flat(self):
        # Not pinned (`aggregate.correlation` warns about its 0/0 for the constant column).
        # BBB's row and column of Σ are 0 whatever the correlation, so AAA carries everything:
        # 0.5 × 20% = 10%.
        frame = vol_frame(AAA=0.20).assign(BBB=zero_returns())
        c = contributions(frame, {"AAA": 50, "BBB": 50})
        assert c.usable and c.reason is None
        assert shares(c) == pytest.approx({"AAA": 100.0, "BBB": 0.0}, abs=1e-9)
        assert vol_points(c) == pytest.approx({"AAA": 10.0, "BBB": 0.0}, abs=1e-9)
        assert c.annual_vol_pct == pytest.approx(10.0, abs=1e-9)
        assert c.items[1].standalone_vol_pct == 0.0
        assert_same_window(c, window_of(frame, {"AAA": 50, "BBB": 50}))

    def test_with_the_real_shrunk_correlation_the_parts_add_up(self):
        # No pinning: Σ is rebuilt here from the sample deviations and `aggregate.correlation`
        # (the estimator the module is documented to use), and the split from one numpy line.
        rng = np.random.default_rng(20261124)
        common = rng.normal(0, 0.01, 300)
        frame = pd.DataFrame(
            {
                "AAA": common + rng.normal(0, 0.005, 300),
                "BBB": 0.5 * common + rng.normal(0, 0.02, 300),
                "CCC": -0.3 * common + rng.normal(0, 0.03, 300),
            },
            index=pd.bdate_range(D0, periods=300),
        )
        mixes = [
            {"AAA": 50, "BBB": 30, "CCC": 20},
            {"AAA": 10, "BBB": 10, "CCC": 5},  # 75% cash
            {"AAA": 98, "BBB": 1, "CCC": 1},
            {"CCC": 40, "AAA": 60},
            {"BBB": 100},
        ]
        for weights_pct in mixes:
            c = contributions(frame, weights_pct)
            cols = list(weights_pct)
            sigma = frame[cols].std(ddof=1).to_numpy()
            rho = correlation(frame[cols]) if len(cols) > 1 else np.eye(1)
            cov = np.outer(sigma, sigma) * rho
            x = np.array([weights_pct[s] / 100 for s in cols])
            variance = float(x @ cov @ x)
            assert [i.symbol for i in c.items] == cols
            assert [i.contribution_pct for i in c.items] == pytest.approx(
                (x * (cov @ x) / variance * 100).tolist(), abs=1e-9
            )
            assert [i.standalone_vol_pct for i in c.items] == pytest.approx(
                (sigma * SQRT252 * 100).tolist(), abs=1e-9
            )
            assert c.annual_vol_pct == pytest.approx(math.sqrt(variance * 252) * 100, abs=1e-9)
            assert sum(shares(c).values()) == pytest.approx(100.0, abs=1e-9)
            assert sum(vol_points(c).values()) == pytest.approx(c.annual_vol_pct, abs=1e-9)
            assert c.usable
            assert_same_window(c, window_of(frame, weights_pct))

    def test_a_mirror_pair_with_the_real_correlation_goes_below_0_and_above_100(self):
        # BBB = −0.4 × AAA held 30/70, not pinned. wσ = 0.30σ and 0.28σ pull against each
        # other: at ρ = −1 the parts would be 0.30·(0.30 − 0.28) and 0.28·(0.28 − 0.30) of
        # 0.02², i.e. +1500% and −1400%; the shrunk ρ is a little above −1, so the figures are
        # smaller but still outside 0..100. They are what the formula says, and they add up.
        rng = np.random.default_rng(7)
        aaa = pd.Series(rng.normal(0, 0.01, 300), index=pd.bdate_range(D0, periods=300))
        frame = pd.DataFrame({"AAA": aaa, "BBB": -0.4 * aaa})
        c = contributions(frame, {"AAA": 30, "BBB": 70})
        sigma = frame.std(ddof=1).to_numpy()
        cov = np.outer(sigma, sigma) * correlation(frame)
        x = np.array([0.3, 0.7])
        expected = x * (cov @ x) / float(x @ cov @ x) * 100
        assert [i.contribution_pct for i in c.items] == pytest.approx(expected.tolist(), abs=1e-6)
        assert shares(c)["AAA"] > 100 and shares(c)["BBB"] < 0
        assert sum(shares(c).values()) == pytest.approx(100.0, abs=1e-9)
        assert sum(vol_points(c).values()) == pytest.approx(c.annual_vol_pct, abs=1e-9)
        assert c.usable

    def test_invalid_input_fails_closed(self):
        frame = vol_frame(AAA=0.20, BBB=0.50)
        with pytest.raises(ValueError):
            contributions(frame, {"AAA": -1, "BBB": 50})
        with pytest.raises(ValueError):
            contributions(frame, {"AAA": float("nan"), "BBB": 50})
        with pytest.raises(ValueError):
            contributions(frame.iloc[:0], {"AAA": 50})
        bad = frame.copy()
        bad.iloc[5, 1] = np.inf
        with pytest.raises(ValueError):
            contributions(bad, {"AAA": 50, "BBB": 50})
        with pytest.raises(ValueError):
            risk_contributions(frame, {"AAA": 50}, name="1y", periods_per_year=0)


# --- 12. what-if weights (D-039) ------------------------------------------------------------------


class TestWhatIfWeights:
    HELD = ["AAA", "BBB", "CCC"]

    def test_held_order_zero_for_an_omitted_symbol_and_the_rest_is_cash(self):
        out = what_if_weights({"CCC": 10, "AAA": 40}, self.HELD)
        assert list(out.weights_pct.items()) == [("AAA", 40.0), ("BBB", 0.0), ("CCC", 10.0)]
        assert out.invested_pct == 50.0 and out.cash_pct == 50.0

    def test_a_full_100_leaves_no_cash(self):
        out = what_if_weights({"AAA": 50, "BBB": 30, "CCC": 20}, self.HELD)
        assert out.invested_pct == 100.0 and out.cash_pct == 0.0
        assert out.weights_pct == {"AAA": 50.0, "BBB": 30.0, "CCC": 20.0}

    def test_float_noise_above_100_is_scaled_back_and_more_than_that_refused(self):
        out = what_if_weights({"AAA": 60, "BBB": 40 + 5e-7}, ["AAA", "BBB"])
        assert out.invested_pct == 100.0 and out.cash_pct == 0.0
        assert sum(out.weights_pct.values()) == pytest.approx(100.0, abs=1e-12)
        # each weight × 100/(100 + 5e-7)
        assert out.weights_pct["AAA"] == pytest.approx(60 / (1 + 5e-9), abs=1e-12)
        with pytest.raises(ValueError):
            what_if_weights({"AAA": 60, "BBB": 40 + 2e-6}, ["AAA", "BBB"])

    @pytest.mark.parametrize(
        "weights_pct,held",
        [
            ({"AAA": 50, "DDD": 10}, ["AAA", "BBB"]),  # a symbol that is not held
            ({"AAA": -1, "BBB": 50}, ["AAA", "BBB"]),
            ({"AAA": float("nan")}, ["AAA", "BBB"]),
            ({"AAA": float("inf")}, ["AAA", "BBB"]),
            ({"AAA": None}, ["AAA", "BBB"]),
            ({"AAA": True}, ["AAA", "BBB"]),
            ({"AAA": 60, "BBB": 41}, ["AAA", "BBB"]),  # 101: no leverage
            ({"AAA": 0, "BBB": 0}, ["AAA", "BBB"]),
            ({}, ["AAA", "BBB"]),  # nothing above zero
            ({"AAA": 50}, []),
            ({"AAA": 50}, ["AAA", "BBB", "AAA"]),
        ],
    )
    def test_fails_closed(self, weights_pct, held):
        with pytest.raises(ValueError):
            what_if_weights(weights_pct, held)

    def test_the_refusals_name_the_problem(self):
        with pytest.raises(ValueError, match="DDD"):
            what_if_weights({"AAA": 50, "DDD": 10}, ["AAA", "BBB"])
        with pytest.raises(ValueError, match="101"):
            what_if_weights({"AAA": 60, "BBB": 41}, ["AAA", "BBB"])


class TestWhatIfThroughRiskWindow:
    """What the service does with a what-if: `risk_window(frame, what_if.weights_pct, equity)`.
    AAA closes 100 → 110 → 88 (returns +10%, −20%); the correlation is pinned to the identity
    as in section 2, and the sample deviation of (+0.10, −0.20) is √((0.15² + 0.15²)/1) = √0.045.
    """

    D0 = date(2026, 1, 1)

    def run(self, fixed_correlation, weights_pct, bbb_closes, equity=1_000_000.0):
        fixed_correlation(np.eye(2))
        r = krw_returns(AAA=daily([100, 110, 88], self.D0), BBB=daily(bbb_closes, self.D0))
        what_if = what_if_weights(weights_pct, ["AAA", "BBB"])
        w = risk_window(r, what_if.weights_pct, equity, name="w", periods_per_year=252, min_rows=2)
        return what_if, w

    def test_25_75_beside_a_flat_holding_falls_5_percent(self, fixed_correlation):
        what_if, w = self.run(fixed_correlation, {"AAA": 25, "BBB": 75}, [100, 100, 100])
        assert what_if.cash_pct == 0.0
        # portfolio returns (0.025, −0.05) → index 1.025 then 0.97375 → 1 − 0.97375/1.025 = 0.05
        # (the 50/50 mix of section 2 fell 10%)
        assert w.max_drawdown_pct == pytest.approx(5.0, abs=1e-9)
        assert w.drawdown_peak == self.D0 + timedelta(days=1)
        assert w.drawdown_trough == self.D0 + timedelta(days=2)
        # σ = 0.25·√0.045 a day → ×√252 = 0.25·√11.34 = 0.841873
        assert w.annual_vol_pct == pytest.approx(84.1873, abs=1e-4)
        assert w.annual_vol_pct == pytest.approx(0.25 * math.sqrt(0.045 * 252) * 100, abs=1e-9)
        assert w.swing_1sigma_krw == pytest.approx(841_873, abs=1)
        assert w.usable

    def test_half_invested_half_cash_is_the_same_as_a_flat_holding(self, fixed_correlation):
        # 25% AAA + 25% flat BBB + 50% cash: cash and a flat holding both earn zero.
        what_if, w = self.run(fixed_correlation, {"AAA": 25, "BBB": 25}, [100, 100, 100])
        assert what_if.invested_pct == 50.0 and what_if.cash_pct == 50.0
        assert w.max_drawdown_pct == pytest.approx(5.0, abs=1e-9)
        assert w.annual_vol_pct == pytest.approx(84.1873, abs=1e-4)
        assert w.coverage_pct == pytest.approx(100.0)

    def test_25_75_with_a_second_mover(self, fixed_correlation):
        # BBB closes 100 → 90 → 99: returns (−0.10, +0.10), deviation √(0.01 + 0.01) = √0.02.
        what_if, w = self.run(fixed_correlation, {"AAA": 25, "BBB": 75}, [100, 90, 99])
        # portfolio (0.025 − 0.075, −0.05 + 0.075) = (−0.05, +0.025) → 0.95 then 0.97375:
        # the fall is 5% from the start of the window, bottoming on the first day.
        assert w.max_drawdown_pct == pytest.approx(5.0, abs=1e-9)
        assert w.peak_at_window_start is True and w.drawdown_peak is None
        assert w.drawdown_trough == self.D0 + timedelta(days=1)
        # variance = 0.0625·0.045 + 0.5625·0.02 = 0.0028125 + 0.01125 = 0.0140625 a day
        assert w.annual_vol_pct == pytest.approx(math.sqrt(0.0140625 * 252) * 100, abs=1e-9)
        assert w.annual_vol_pct == pytest.approx(188.2485, abs=1e-4)  # √3.54375

    def test_half_cash_with_a_second_mover(self, fixed_correlation):
        what_if, w = self.run(
            fixed_correlation, {"AAA": 25, "BBB": 25}, [100, 90, 99], equity=2_000_000
        )
        assert what_if.cash_pct == 50.0
        # portfolio (0.025 − 0.025, −0.05 + 0.025) = (0, −0.025) → 1.0 then 0.975
        assert w.max_drawdown_pct == pytest.approx(2.5, abs=1e-9)
        assert w.drawdown_trough == self.D0 + timedelta(days=2)
        # variance = 0.0625·(0.045 + 0.02) = 0.0040625 a day → √(0.0040625·252) = √1.02375
        assert w.annual_vol_pct == pytest.approx(101.1805, abs=1e-4)
        assert w.swing_1sigma_krw == pytest.approx(math.sqrt(1.02375) * 2_000_000, abs=1e-3)
        assert w.swing_1sigma_krw == pytest.approx(2_023_611, abs=1)

    def test_a_symbol_left_out_moves_to_cash(self, fixed_correlation):
        what_if, w = self.run(fixed_correlation, {"AAA": 25}, [100, 90, 99])
        assert what_if.weights_pct == {"AAA": 25.0, "BBB": 0.0} and what_if.cash_pct == 75.0
        assert w.included == ("AAA",) and w.excluded == () and w.method == "single"
        assert w.max_drawdown_pct == pytest.approx(5.0, abs=1e-9)  # (0.025, −0.05) again
        assert w.annual_vol_pct == pytest.approx(84.1873, abs=1e-4)

    def test_the_shares_of_a_what_if_do_not_depend_on_the_cash(self, fixed_correlation):
        fixed_correlation([[1.0, 0.3], [0.3, 1.0]])
        frame = vol_frame(AAA=0.20, BBB=0.50)
        what_if = what_if_weights({"AAA": 15, "BBB": 10}, ["AAA", "BBB"])  # 60:40, 75% cash
        c = contributions(frame, what_if.weights_pct)
        assert shares(c) == pytest.approx({"AAA": 100 * 27 / 86, "BBB": 100 * 59 / 86}, abs=1e-9)
        assert c.annual_vol_pct == pytest.approx(math.sqrt(0.0688) * 25, abs=1e-9)  # a quarter


# --- 13. before a buy: pretrade_check (D-039) -----------------------------------------------------

# The book: AAA 600,000 and BBB 200,000 (USD stocks), CCC 200,000 (a KRW coin): holdings H =
# 1,000,000. Policy: symbol cap 20, coin cap 30, targets 60/30/10, band 5, stop-line total 8.
PRE_POLICY = Policy(
    max_position_weight_pct=20,
    max_crypto_weight_pct=30,
    max_total_risk_pct=8,
    rebalance_band_pt=5,
    target_stock_pct=60,
    target_crypto_pct=30,
    target_cash_pct=10,
)
# The same caps with targets the book already meets when 250,000 of cash is recorded.
# Without a cash record they renormalise to 81.25/18.75, which book() (80/20) meets too.
CALM_POLICY = dataclasses.replace(
    PRE_POLICY, target_stock_pct=65, target_crypto_pct=15, target_cash_pct=20
)
# For a book of stocks only (book(900_000, 100_000, None)): stock 97 is within the ±5 band
# of 98.04% (cash 20,000) and of 100% (cash 0 or not recorded, renormalised to 100), so the
# stock class is not above its target and the room is given (ISSUE-097).
STOCKS_POLICY = dataclasses.replace(
    PRE_POLICY, target_stock_pct=97, target_crypto_pct=0, target_cash_pct=3
)
KIND = {"AAA": ("stock", "USD"), "BBB": ("stock", "USD"), "CCC": ("crypto", "KRW")}
# PretradeCheck's docstring: "`status` is the worst of `checks` (over > warn > unknown > ok)".
STATUS_RANK = {"ok": 0, "unknown": 1, "warn": 2, "over": 3}


def book(
    aaa: float | None = 600_000.0, bbb: float | None = 200_000.0, ccc: float | None = 200_000.0
) -> list[HoldingView]:
    """AAA and BBB as USD stocks, CCC as a KRW coin; None leaves a symbol out."""
    out = []
    for symbol, value in (("AAA", aaa), ("BBB", bbb), ("CCC", ccc)):
        if value is not None:
            asset_class, currency = KIND[symbol]
            out.append(holding(symbol, asset_class, value=value, currency=currency))
    return out


# A trailing drop so wide that the trailing stop p·(1 − t) = p·1e-12 never binds.
TRAIL_OFF = 99.9999999999


def cost_stop_basis(h: HoldingView) -> "coach.StopBasis | None":
    """The rule check's basis for a `holding()` (1 unit, price = value, fx 1) bought at its
    own price: average = price = high and the trailing stop out of reach, so the
    average-cost stop p(1 − c) binds before and after any buy (the new units cost the
    average, so a′ = p). The added loss is then (p − (1−c)p)(1 + Δq) − (p − (1−c)p)·1 =
    c·p·Δq = c × buy: the buy × cut arithmetic section 13's hand values are written in.
    None for a holding worth nothing: a stop basis needs a positive price, so such a buy
    takes the "no stop basis" path."""
    if h.price <= 0:
        return None
    return coach.StopBasis(
        quantity=h.quantity,
        avg_cost=h.price,
        price=h.price,
        trailing_high=h.price,
        trailing_drop_pct=TRAIL_OFF,
        fx_krw=h.price_krw / h.price,
    )


def pretrade(
    holdings,
    cash,
    symbol: str,
    buy: float,
    *,
    cut: float = 10.0,
    risk: float | None = 5.0,
    cap: float = 20.0,
    policy: Policy = PRE_POLICY,
    **overrides,
):
    """`pretrade_check` with a held symbol's stop basis on the average-cost stop (see
    `cost_stop_basis`) unless `stop_basis` is passed, None included."""
    asset_class, currency = KIND[symbol]
    args = {
        "symbol": symbol,
        "asset_class": asset_class,
        "currency": currency,
        "buy_krw": buy,
        "cut_loss_pct": cut,
        "total_risk_pct_equity": risk,
    }
    held_now = next((h for h in holdings if h.symbol == symbol), None)
    if held_now is not None and "stop_basis" not in overrides:
        args["stop_basis"] = cost_stop_basis(held_now)
    args.update(overrides)
    return pretrade_check(holdings, cash, policy, lambda s: cap, **args)


def line(result, code: str, subject: str | None = None):
    found = [c for c in result.checks if c.code == code and subject in (None, c.subject)]
    assert len(found) == 1, (code, subject, [(c.code, c.subject) for c in result.checks])
    return found[0]


def status_of(result, code: str, subject: str | None = None) -> str:
    return line(result, code, subject).status


def assert_class(result, asset_class: str, before, after, target, drift, inside) -> None:
    row = next(c for c in result.classes if c.asset_class == asset_class)
    got = (row.before_pct, row.after_pct, row.target_pct, row.drift_pt)
    assert got == pytest.approx((before, after, target, drift), abs=1e-9), asset_class
    assert row.within_band is inside, asset_class


def pretrade_texts(result) -> list[str]:
    out = [result.headline_ko, *result.caveats]
    for c in result.checks:
        out += [c.label_ko, c.detail_ko]
    return out + [c.label_ko for c in result.classes]


class TestPretradeCashRecordedAndEnough:
    """Cash 250,000 → equity 1,250,000 before and after: the buy only moves cash into BBB."""

    def test_every_figure_of_a_10000_buy_of_bbb(self):
        r = pretrade(book(), 250_000, "BBB", 10_000, cut=10, risk=5)
        assert r.cash_known and not r.is_new_symbol and r.holdings_after == 3
        assert r.equity_before_krw == 1_250_000 and r.equity_after_krw == 1_250_000
        assert r.invested_before_krw == 1_000_000 and r.invested_after_krw == 1_010_000
        assert r.new_money_krw == 0.0
        assert r.buy_pct_equity == pytest.approx(0.8)  # 10,000 / 1,250,000
        # BBB: 200,000/1,250,000 = 16% → 210,000/1,250,000 = 16.8%
        assert r.weight_before_pct == pytest.approx(16.0) and r.weight_after_pct == pytest.approx(
            16.8
        )
        # ISSUE-112, the smallest of three: the symbol cap, 20% of 1,250,000 = 250,000 → 50,000
        # more; the stock class range, 60 + 5 = 65% of 1,250,000 = 812,500 − 800,000 = 12,500;
        # the cash range, 250,000 − (10 − 5)% × 1,250,000 = 187,500 (coins are already under
        # their 25%: not this buy's doing). Stock first: 12,500, 2,500 after this buy.
        assert r.cap_pct == 20.0
        assert r.room_limit == "class_range"
        assert r.room_krw == pytest.approx(12_500) and r.room_after_krw == pytest.approx(2_500)
        # coins: 200,000/1,250,000 = 16% untouched; 30% of 1,250,000 = 375,000 → 175,000 fits
        assert r.crypto_before_pct == pytest.approx(16.0)
        assert r.crypto_after_pct == pytest.approx(16.0) and r.crypto_cap_pct == 30.0
        assert r.crypto_room_krw == pytest.approx(175_000) and r.crypto_room_after_krw is None
        # USD holdings: 800,000 → 810,000 of 1,250,000
        assert r.usd_before_pct == pytest.approx(64.0) and r.usd_after_pct == pytest.approx(64.8)
        assert_class(r, "stock", 64.0, 64.8, 60.0, 4.8, True)
        assert_class(r, "crypto", 16.0, 16.0, 30.0, -14.0, False)
        assert_class(r, "cash", 20.0, 19.2, 10.0, 9.2, False)  # 250,000 → 240,000
        # stop lines: (5% × 1,000,000 + 10,000 × 10%) / 1,010,000 = 51,000/1,010,000
        assert r.buy_risk_krw == pytest.approx(1_000) and r.cut_loss_pct == 10.0
        assert r.total_risk_before_pct == 5.0 and r.total_risk_cap_pct == 8.0
        assert r.total_risk_after_pct == pytest.approx(5.049505, abs=1e-6)
        assert r.cash_before_krw == 250_000 and r.cash_after_krw == 240_000
        assert r.cash_shortfall_krw == 0.0 and r.band_pt == 5.0

    def test_its_checks_in_the_documented_order(self):
        r = pretrade(book(), 250_000, "BBB", 10_000, cut=10, risk=5)
        assert [(c.code, c.status) for c in r.checks] == [
            ("position_cap", "ok"),  # 16.8 ≤ 18 = 90% of the cap
            ("crypto_cap", "ok"),  # 16 ≤ 27
            ("class_drift", "ok"),  # stock +4.8 inside ±5
            ("class_drift", "over"),  # crypto −14 outside and no nearer than before
            ("class_drift", "over"),  # cash +9.2 outside, though nearer than +10
            ("total_risk", "ok"),  # 5.05 ≤ 7.2
            ("cash", "ok"),
        ]
        assert [c.subject for c in r.checks if c.code == "class_drift"] == [
            "stock",
            "crypto",
            "cash",
        ]
        position = line(r, "position_cap")
        assert position.subject == "BBB" and position.limit == 20.0
        assert position.value == pytest.approx(16.8)
        assert (line(r, "crypto_cap").value, line(r, "crypto_cap").limit) == (
            pytest.approx(16.0),
            30.0,
        )
        assert line(r, "class_drift", "cash").value == pytest.approx(19.2)
        assert line(r, "class_drift", "cash").limit == 10.0  # limit = the class target
        assert line(r, "total_risk").value == pytest.approx(5.049505, abs=1e-6)
        assert line(r, "total_risk").limit == 8.0
        assert (line(r, "cash").value, line(r, "cash").limit) == (10_000, 250_000)
        # A class the buy does not touch but that sits outside its band makes the whole
        # answer "over": the status describes the state after the buy, not the buy's effect.
        assert r.status == "over"
        assert all(c.label_ko == coach.PRETRADE_LABELS_KO[c.code] for c in r.checks)

    def test_the_same_buy_under_targets_the_book_already_meets_is_ok(self):
        r = pretrade(book(), 250_000, "BBB", 10_000, policy=CALM_POLICY)
        assert_class(r, "stock", 64.0, 64.8, 65.0, -0.2, True)
        assert_class(r, "crypto", 16.0, 16.0, 15.0, 1.0, True)
        assert_class(r, "cash", 20.0, 19.2, 20.0, -0.8, True)
        assert {c.status for c in r.checks} == {"ok"} and r.status == "ok"

    def test_a_coin_buy_sets_the_coin_room_after(self):
        r = pretrade(book(), 250_000, "CCC", 50_000)
        # CCC and the coins as a whole: 200,000 → 250,000 of 1,250,000 = 20%
        assert r.weight_after_pct == pytest.approx(20.0) and r.crypto_after_pct == pytest.approx(
            20.0
        )
        assert r.room_krw == pytest.approx(50_000) and r.room_after_krw == pytest.approx(0.0)
        assert r.crypto_room_krw == pytest.approx(175_000)
        assert r.crypto_room_after_krw == pytest.approx(125_000)
        assert r.usd_before_pct == pytest.approx(64.0) and r.usd_after_pct == pytest.approx(64.0)
        assert status_of(r, "position_cap") == "warn"  # exactly on the 20% cap
        assert status_of(r, "crypto_cap") == "ok"  # 20 ≤ 27
        assert_class(r, "stock", 64.0, 64.0, 60.0, 4.0, True)
        assert_class(r, "crypto", 16.0, 20.0, 30.0, -10.0, False)
        assert_class(r, "cash", 20.0, 16.0, 10.0, 6.0, False)  # 200,000 left
        # Outside the ±5 band after the buy is "over" even though nearer than before; that
        # the buy brings them nearer is `effect` "better".
        assert status_of(r, "class_drift", "crypto") == "over"  # −10, nearer than −14
        assert status_of(r, "class_drift", "cash") == "over"  # +6, nearer than +10
        assert line(r, "class_drift", "crypto").effect == "better"
        assert line(r, "class_drift", "cash").effect == "better"
        assert r.status == "over"


class TestPretradeRoom:
    """`room_krw`: the largest buy x of a bucket worth v that ends at or below the cap c.

    Paid from recorded cash C the equity E = H + C does not change: (v + x)/E ≤ c gives
    x = c·E − v, valid while x ≤ C. Beyond the cash (and always when cash is not recorded) the
    buy is new money and equity becomes H + x: (v + x)/(H + x) ≤ c gives x = (c·H − v)/(1 − c).
    The two meet at x = C. Already above the cap: the excess v − c·E as a negative number.
    Since ISSUE-097 the room is given only when the bought symbol's class is not above its
    target by more than the band, so these books run under a policy whose targets they meet
    (CALM_POLICY, STOCKS_POLICY); the withheld cases are in TestRoomWithheld. Since ISSUE-112
    the room is the smallest of the symbol cap, the coin cap (a coin buy) and the class
    ranges; these tests are the symbol-cap ones, the other two are in TestRoomSmallestOfThree.
    """

    def test_paid_from_cash(self):
        # CALM_POLICY 65/15/20: the class ranges allow 70% × 1,250,000 − 800,000 = 75,000
        # (stock) and 250,000 − 15% × 1,250,000 = 62,500 (cash): the symbol cap comes first.
        r = pretrade(book(), 250_000, "BBB", 10_000, policy=CALM_POLICY)
        assert r.room_limit == "position_cap"
        assert r.room_krw == pytest.approx(0.20 * 1_250_000 - 200_000)  # 50,000

    def test_cash_not_recorded_and_a_new_symbol(self):
        r = pretrade(book(600_000, 400_000, None), None, "CCC", 100_000, cut=20)
        assert r.room_krw == pytest.approx(250_000)  # (0.2·1,000,000 − 0)/0.8
        assert r.room_after_krw == pytest.approx(150_000)
        # coins as a whole against 30%: (0.3·1,000,000 − 0)/0.7 = 428,571.43
        assert r.crypto_room_krw == pytest.approx(3_000_000 / 7)
        assert r.crypto_room_after_krw == pytest.approx(3_000_000 / 7 - 100_000)

    def test_cash_recorded_but_smaller_than_the_room(self):
        # v = 100,000, H = 1,000,000, C = 20,000: c·E − v = 204,000 − 100,000 = 104,000 > C, so
        # the new-money form applies: (200,000 − 100,000)/0.8 = 125,000.
        holdings = book(900_000, 100_000, None)
        r = pretrade(holdings, 20_000, "BBB", 10_000, policy=STOCKS_POLICY)
        assert r.room_krw == pytest.approx(125_000) and r.room_withheld is None
        # Buying exactly that: 20,000 from cash + 105,000 new → 225,000 / 1,125,000 = 20%.
        on_cap = pretrade(holdings, 20_000, "BBB", 125_000, policy=STOCKS_POLICY)
        assert on_cap.new_money_krw == pytest.approx(105_000)
        assert on_cap.equity_after_krw == pytest.approx(1_125_000)
        assert on_cap.weight_after_pct == pytest.approx(20.0, abs=1e-9)
        assert on_cap.room_after_krw == pytest.approx(0.0, abs=1e-6)
        assert status_of(on_cap, "position_cap") == "warn"

    def test_cash_recorded_as_zero_is_the_new_money_form(self):
        r = pretrade(book(900_000, 100_000, None), 0.0, "BBB", 10_000, policy=STOCKS_POLICY)
        assert r.room_krw == pytest.approx(125_000)

    def test_already_above_the_cap_is_negative(self):
        with_cash = pretrade(book(), 250_000, "AAA", 10_000, policy=CALM_POLICY)
        assert with_cash.room_krw == pytest.approx(-350_000)  # 0.2·1,250,000 − 600,000
        assert with_cash.room_after_krw == pytest.approx(-360_000)
        assert status_of(with_cash, "position_cap") == "over"
        without = pretrade(book(), None, "AAA", 10_000, policy=CALM_POLICY)
        assert without.room_krw == pytest.approx(-400_000)  # 0.2·1,000,000 − 600,000

    def test_exactly_on_the_cap_today_leaves_no_room(self):
        # BBB is 200,000 of 1,000,000 with no cash record: exactly 20%.
        r = pretrade(book(), None, "BBB", 1.0, policy=CALM_POLICY)
        assert r.weight_before_pct == pytest.approx(20.0)
        assert r.room_krw == pytest.approx(0.0, abs=1e-6)
        assert r.weight_after_pct > 20.0 and status_of(r, "position_cap") == "over"

    def test_coins_as_a_whole_with_and_without_a_cash_record(self):
        # coins 200,000 against 30%: (300,000 − 200,000)/0.7 without cash, 375,000 − 200,000
        # with 250,000 of cash
        assert pretrade(book(), None, "BBB", 1_000).crypto_room_krw == pytest.approx(1_000_000 / 7)
        assert pretrade(book(), 250_000, "BBB", 1_000).crypto_room_krw == pytest.approx(175_000)

    def test_a_cap_of_100_never_binds(self):
        r = pretrade(book(), None, "AAA", 10_000, cap=100.0)
        assert r.room_krw is None and r.room_after_krw is None

    def test_no_holdings_and_no_cash_record_any_buy_is_the_whole_book(self):
        r = pretrade([], None, "AAA", 100_000)
        assert r.room_krw == pytest.approx(0.0, abs=1e-9)  # x/x = 100% for every x > 0
        assert r.weight_before_pct == 0.0 and r.weight_after_pct == pytest.approx(100.0)
        assert r.equity_before_krw == 0.0 and r.equity_after_krw == 100_000
        assert r.is_new_symbol and r.holdings_after == 1
        assert status_of(r, "position_cap") == "over"
        with_cash = pretrade([], 1_000_000, "AAA", 100_000)
        assert with_cash.room_krw == pytest.approx(200_000)  # 20% of the cash
        assert with_cash.weight_after_pct == pytest.approx(10.0)


class TestPretradeCashNotRecorded:
    """`cash_krw=None`: the buy is new money, equity 1,000,000 → 1,000,000 + buy."""

    def test_every_figure_of_a_250000_buy_of_the_coin(self):
        r = pretrade(book(), None, "CCC", 250_000, cut=20, risk=6)
        assert r.cash_known is False
        assert r.equity_before_krw == 1_000_000 and r.equity_after_krw == 1_250_000
        assert r.new_money_krw == 250_000 and r.buy_pct_equity == pytest.approx(20.0)
        # CCC and the coins: 200,000/1,000,000 = 20% → 450,000/1,250,000 = 36%
        assert r.weight_before_pct == pytest.approx(20.0)
        assert r.weight_after_pct == pytest.approx(36.0)
        assert r.crypto_before_pct == pytest.approx(20.0)
        assert r.crypto_after_pct == pytest.approx(36.0)
        assert r.room_krw == pytest.approx(0.0, abs=1e-6)  # exactly on the cap today
        assert r.room_after_krw == pytest.approx(-250_000)
        assert r.crypto_room_krw == pytest.approx(1_000_000 / 7)  # (300,000 − 200,000)/0.7
        assert r.crypto_room_after_krw == pytest.approx(1_000_000 / 7 - 250_000)  # −107,142.86
        # USD holdings 800,000: 80% → 64% of 1,250,000
        assert r.usd_before_pct == pytest.approx(80.0) and r.usd_after_pct == pytest.approx(64.0)
        # targets 60 and 30 renormalised to the invested amount: 66.67 and 33.33
        assert_class(r, "stock", 80.0, 64.0, 200 / 3, 64 - 200 / 3, True)
        assert_class(r, "crypto", 20.0, 36.0, 100 / 3, 36 - 100 / 3, True)
        cash_row = next(c for c in r.classes if c.asset_class == "cash")
        assert (cash_row.before_pct, cash_row.after_pct, cash_row.target_pct) == (None, None, None)
        assert cash_row.drift_pt is None and cash_row.within_band is None
        # stop lines: (6% × 1,000,000 + 250,000 × 20%) / 1,250,000 = 110,000/1,250,000
        assert r.buy_risk_krw == pytest.approx(50_000)
        assert r.total_risk_after_pct == pytest.approx(8.8)
        assert r.cash_before_krw is None and r.cash_after_krw is None
        assert r.cash_shortfall_krw is None

    def test_its_checks(self):
        r = pretrade(book(), None, "CCC", 250_000, cut=20, risk=6)
        assert [(c.code, c.status) for c in r.checks] == [
            ("position_cap", "over"),  # 36 > 20
            ("crypto_cap", "over"),  # 36 > 30
            ("class_drift", "ok"),  # stock −2.67
            ("class_drift", "ok"),  # crypto +2.67; no line for cash
            ("total_risk", "over"),  # 8.8 > 8
            ("cash", "unknown"),
        ]
        cash = line(r, "cash")
        assert cash.value == 250_000 and cash.limit is None
        assert r.status == "over"
        assert coach.PRETRADE_CASH_UNKNOWN_KO in r.caveats
        assert coach.CASH_UNKNOWN_TARGET_NOTE_KO in r.caveats
        assert r.caveats[-1] == coach.DISCLAIMER_KO

    def test_a_new_symbol_is_only_a_note(self):
        r = pretrade(book(600_000, 400_000, None), None, "CCC", 100_000, cut=20, risk=5)
        assert r.is_new_symbol and r.holdings_after == 3
        assert coach.PRETRADE_NEW_SYMBOL_KO.format(n=3) in r.caveats
        # 0 → 100,000/1,100,000 = 9.09%, for CCC and for the coins
        assert r.weight_before_pct == 0.0 and r.crypto_before_pct == 0.0
        assert r.weight_after_pct == pytest.approx(100 / 11)
        assert r.crypto_after_pct == pytest.approx(100 / 11)
        assert r.usd_before_pct == pytest.approx(100.0)
        assert r.usd_after_pct == pytest.approx(1000 / 11)  # the coin is bought in won
        # D-042 4 (supplement): today only stocks are held, so today's stock target is 100 and
        # stock 100% is on it (inside, 0 away); the coin had no line today (counted 0 away).
        # After the buy both are held: 66.67/33.33, outside both. What the buy did is measured
        # against those after-targets (ISSUE-113): stock 33.33 → 24.24 away, crypto 33.33 →
        # 24.24 away, both nearer. Only the re-shared targets put them outside, so they are
        # not counted as what this buy made worse.
        assert_class(r, "stock", 100.0, 1000 / 11, 200 / 3, 1000 / 11 - 200 / 3, False)
        assert_class(r, "crypto", 0.0, 100 / 11, 100 / 3, 100 / 11 - 100 / 3, False)
        assert trio(r, "class_drift", "stock") == ("over", "ok", "better")
        assert trio(r, "class_drift", "crypto") == ("over", "ok", "better")
        targets_before = {c.asset_class: c.target_before_pct for c in r.classes}
        assert targets_before == {"stock": 100.0, "crypto": None, "cash": None}
        assert status_of(r, "position_cap") == "ok" and status_of(r, "crypto_cap") == "ok"
        # (5% × 1,000,000 + 100,000 × 20%) / 1,100,000 = 70,000/1,100,000 = 6.36%
        assert r.total_risk_after_pct == pytest.approx(700 / 110)
        assert status_of(r, "total_risk") == "ok"
        assert r.status == "over" and r.status_from_buy == "ok" and r.already_outside == 0


class TestPretradeStatusPrecedence:
    """over > warn > unknown > ok, and an unknown is never folded into ok (D-039 §1).

    Book AAA 650,000, BBB 150,000, CCC 200,000, no cash record; targets 70/20/10 renormalised
    to 77.78/22.22 so that the class lines stay inside the band.
    """

    POLICY = dataclasses.replace(
        PRE_POLICY, target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10
    )

    def run(self, buy: float, risk: float | None = 5.0):
        holdings = book(650_000, 150_000, 200_000)
        return pretrade(holdings, None, "BBB", buy, risk=risk, policy=self.POLICY)

    def test_everything_else_ok_with_cash_unknown_is_unknown_not_ok(self):
        r = self.run(10_000)
        # BBB 160,000/1,010,000 = 15.84; coins 200,000/1,010,000 = 19.80; stock 80.20 against
        # 77.78 (+2.42), crypto 19.80 against 22.22 (−2.42); stop lines 51,000/1,010,000 = 5.05
        assert r.weight_after_pct == pytest.approx(16_000 / 1010)
        assert_class(r, "stock", 80.0, 81_000 / 1010, 700 / 9, 81_000 / 1010 - 700 / 9, True)
        assert [(c.code, c.status) for c in r.checks] == [
            ("position_cap", "ok"),
            ("crypto_cap", "ok"),
            ("class_drift", "ok"),
            ("class_drift", "ok"),
            ("total_risk", "ok"),
            ("cash", "unknown"),
        ]
        assert r.status == "unknown"

    def test_a_warn_outranks_the_unknown(self):
        r = self.run(40_000)
        # BBB 190,000/1,040,000 = 18.27: above 18 (90% of the cap), not above 20
        assert r.weight_after_pct == pytest.approx(19_000 / 1040)
        assert sorted({c.status for c in r.checks}) == ["ok", "unknown", "warn"]
        assert status_of(r, "position_cap") == "warn"
        assert r.status == "warn"

    def test_an_over_outranks_both(self):
        r = self.run(70_000, risk=7.5)
        # BBB 220,000/1,070,000 = 20.56 > 20; stop lines (75,000 + 7,000)/1,070,000 = 7.66,
        # between 7.2 and 8
        assert r.weight_after_pct == pytest.approx(22_000 / 1070)
        assert r.total_risk_after_pct == pytest.approx(8_200 / 1070)
        assert status_of(r, "position_cap") == "over" and status_of(r, "total_risk") == "warn"
        assert {c.status for c in r.checks} == {"ok", "unknown", "warn", "over"}
        assert r.status == "over"

    def test_an_unknown_stop_line_total_alone_is_unknown(self):
        r = pretrade(book(), 250_000, "BBB", 10_000, risk=None, policy=CALM_POLICY)
        assert [c.status for c in r.checks if c.code != "total_risk"] == ["ok"] * 6
        assert status_of(r, "total_risk") == "unknown" and r.status == "unknown"


class TestPretradeCashShort:
    """Cash 30,000 recorded, BBB bought for 50,000: the 20,000 missing counts as new money."""

    def test_every_figure(self):
        r = pretrade(book(), 30_000, "BBB", 50_000, cut=10, risk=5)
        assert r.cash_known
        assert r.equity_before_krw == 1_030_000 and r.equity_after_krw == 1_050_000
        assert r.new_money_krw == 20_000 and r.cash_shortfall_krw == 20_000
        assert r.cash_before_krw == 30_000 and r.cash_after_krw == 0.0
        assert r.buy_pct_equity == pytest.approx(5000 / 1050)
        # BBB 200,000/1,030,000 = 19.42% → 250,000/1,050,000 = 23.81%
        assert r.weight_before_pct == pytest.approx(20_000 / 1030)
        assert r.weight_after_pct == pytest.approx(25_000 / 1050)
        # Stock 800,000/1,030,000 = 77.67% is 17.67 points above its 60% target, more than the
        # ±5 band: no room is given for a stock (ISSUE-097).
        assert r.room_krw is None and r.room_after_krw is None
        assert r.room_withheld == "class_over"
        # Under targets 75/15/10 the stock class is 2.67 points above, inside the band, but cash
        # is 30,000/1,030,000 = 2.91%, 7.09 under its 10: already below its range, so there is
        # still no room, for that reason (ISSUE-132 b).
        low = dataclasses.replace(
            PRE_POLICY, target_stock_pct=75, target_crypto_pct=15, target_cash_pct=10
        )
        held_back = pretrade(book(), 30_000, "BBB", 50_000, cut=10, risk=5, policy=low)
        assert held_back.room_withheld == "cash_under" and held_back.room_krw is None
        # Under 80/15/5 every class is inside (stock −2.33, coins +4.42, cash −2.09): the room
        # is 20% of 1,030,000 = 206,000 − 200,000 → 6,000 fits (inside the cash), and this buy
        # is 44,000 too much. (Stock up to 85%: 75,500; cash and coins down to 0 and 10%.)
        fit = dataclasses.replace(
            PRE_POLICY, target_stock_pct=80, target_crypto_pct=15, target_cash_pct=5
        )
        given = pretrade(book(), 30_000, "BBB", 50_000, cut=10, risk=5, policy=fit)
        assert given.room_withheld is None
        assert given.room_krw == pytest.approx(6_000)
        assert given.room_after_krw == pytest.approx(-44_000)
        assert_class(r, "stock", 80_000 / 1030, 85_000 / 1050, 60.0, 85_000 / 1050 - 60, False)
        assert_class(r, "crypto", 20_000 / 1030, 20_000 / 1050, 30.0, 20_000 / 1050 - 30, False)
        assert_class(r, "cash", 3_000 / 1030, 0.0, 10.0, -10.0, False)
        assert sum(c.after_pct for c in r.classes) == pytest.approx(100.0, abs=1e-9)
        assert sum(c.before_pct for c in r.classes) == pytest.approx(100.0, abs=1e-9)
        # stop lines: (50,000 + 5,000)/1,050,000 = 5.24%
        assert r.total_risk_after_pct == pytest.approx(5_500 / 1050)

    def test_its_checks(self):
        r = pretrade(book(), 30_000, "BBB", 50_000, cut=10, risk=5)
        assert [(c.code, c.status) for c in r.checks] == [
            ("position_cap", "over"),  # 23.81 > 20
            ("crypto_cap", "ok"),  # 19.05 ≤ 27
            ("class_drift", "over"),  # stock +20.95, was +17.67
            ("class_drift", "over"),  # crypto −10.95, was −10.58
            ("class_drift", "over"),  # cash −10, was −7.09
            ("total_risk", "ok"),
            ("cash", "over"),
        ]
        cash = line(r, "cash")
        assert (cash.value, cash.limit) == (50_000, 30_000)
        assert "20,000" in cash.detail_ko
        assert coach.PRETRADE_CASH_SHORT_KO.format(short="20,000") in r.caveats
        assert r.status == "over"

    def test_cash_recorded_as_zero_makes_the_whole_buy_a_shortfall(self):
        r = pretrade(book(), 0.0, "BBB", 10_000)
        assert r.cash_known and r.cash_shortfall_krw == 10_000 and r.new_money_krw == 10_000
        assert r.equity_after_krw == 1_010_000 and r.cash_after_krw == 0.0
        assert status_of(r, "cash") == "over"

    def test_one_won_short_is_already_over(self):
        r = pretrade(book(), 10_000, "BBB", 10_001)
        assert r.cash_shortfall_krw == pytest.approx(1.0) and status_of(r, "cash") == "over"
        exact = pretrade(book(), 10_000, "BBB", 10_000)
        assert exact.cash_shortfall_krw == 0.0 and exact.cash_after_krw == 0.0
        assert status_of(exact, "cash") == "ok"


class TestPretradeStopLineTotal:
    """(R/100 × H + buy × cut/100) / (H + buy) × 100 on the holdings' value H, the base the
    rule check uses, whatever the cash."""

    def test_the_base_is_the_holdings_with_or_without_cash(self):
        # (4% × 1,000,000 + 500,000 × 30%) / 1,500,000 = 190,000/1,500,000 = 12.67%
        for cash in (None, 1_000_000.0):
            r = pretrade(book(), cash, "AAA", 500_000, cut=30, risk=4)
            assert r.buy_risk_krw == pytest.approx(150_000)
            assert r.total_risk_before_pct == 4.0
            assert r.total_risk_after_pct == pytest.approx(190 / 15)
            assert status_of(r, "total_risk") == "over"
            assert line(r, "total_risk").value == pytest.approx(190 / 15)

    def test_exactly_on_the_cap_is_warn_not_over(self):
        # R = 8 and cut = 8: (80,000 + 250,000 × 8%) / 1,250,000 = 8% for any buy
        r = pretrade(book(), None, "BBB", 250_000, cut=8, risk=8)
        assert r.total_risk_after_pct == pytest.approx(8.0, abs=1e-9)
        assert status_of(r, "total_risk") == "warn"

    def test_a_buy_with_a_tight_stop_lowers_the_total(self):
        # (8.5% × 1,000,000 + 1,000,000 × 1%) / 2,000,000 = 95,000/2,000,000 = 4.75%
        r = pretrade(book(), None, "BBB", 1_000_000, cut=1, risk=8.5)
        assert r.total_risk_after_pct == pytest.approx(4.75)
        assert status_of(r, "total_risk") == "ok"

    def test_unknown_with_holdings_is_not_compared(self):
        r = pretrade(book(), 250_000, "BBB", 10_000, cut=10, risk=None)
        assert r.total_risk_before_pct is None and r.total_risk_after_pct is None
        total = line(r, "total_risk")
        assert (total.status, total.value, total.limit) == ("unknown", None, 8.0)
        assert r.buy_risk_krw == pytest.approx(1_000)  # still reported
        assert coach.PRETRADE_RISK_UNKNOWN_KO in total.detail_ko

    def test_with_no_holdings_the_total_before_is_zero(self):
        over = pretrade([], None, "AAA", 100_000, cut=10, risk=None)
        assert over.total_risk_before_pct == 0.0
        assert over.total_risk_after_pct == pytest.approx(10.0)  # 10,000/100,000
        assert status_of(over, "total_risk") == "over"
        ok = pretrade([], 1_000_000, "AAA", 100_000, cut=5, risk=None)
        assert ok.total_risk_after_pct == pytest.approx(5.0) and status_of(ok, "total_risk") == "ok"

    @pytest.mark.parametrize("risk", [100.000001, 150.0, 1e308])
    def test_a_total_above_100_percent_of_the_holdings_is_refused(self, risk):
        # The loss at the stop lines cannot be more than what is held. 1e308 used to pass as
        # a finite number and come back as inf (R/100 × H overflows): reported, now refused.
        with pytest.raises(coach.InputError) as exc:
            pretrade(book(), None, "BBB", 10_000, risk=risk)
        assert_input_error(exc.value, "total_risk_pct_equity")

    def test_a_total_of_exactly_100_is_accepted_and_finite(self):
        r = pretrade(book(), None, "BBB", 10_000, cut=10, risk=100.0)
        # (100% × 1,000,000 + 10,000 × 10%) / 1,010,000 = 1,001,000/1,010,000 = 99.1089%
        assert r.total_risk_before_pct == 100.0
        assert r.total_risk_after_pct == pytest.approx(100_100 / 1010)
        assert r.total_risk_after_pct == pytest.approx(99.1089, abs=1e-4)
        assert math.isfinite(r.total_risk_after_pct)
        total = line(r, "total_risk")
        # over before and after, and the buy brings it down: outside already, not from the buy
        assert (total.status, total.status_before, total.effect) == ("over", "over", "better")

    def test_amounts_that_overflow_are_refused_not_returned_as_inf(self):
        # 1e308 + 1e308 + 1e308 is not a float: no figure of the answer could be finite.
        with pytest.raises(ValueError):
            pretrade(book(1e308, 1e308, 1e308), None, "BBB", 10_000)

    @pytest.mark.parametrize("cut", [1e-9, 99.999999])
    def test_a_stop_distance_near_either_end(self, cut):
        r = pretrade(book(), None, "BBB", 250_000, cut=cut, risk=5)
        # A held symbol goes through the rule check's p − p(1 − c): at c = 1e-11 that
        # difference keeps only about five significant digits (2.49998e-6 for 2.5e-6 won),
        # float cancellation in a figure far under one won, hence the relative 1e-4.
        assert r.buy_risk_krw == pytest.approx(250_000 * cut / 100, rel=1e-4)
        assert r.total_risk_after_pct == pytest.approx((50_000 + 2_500 * cut) / 12_500)


class TestPretradeBoundaries:
    """Cash 250,000 → equity 1,250,000; BBB 200,000 = 16%; the 20% cap is 250,000."""

    def bbb(self, buy: float, **kwargs):
        return pretrade(book(), 250_000, "BBB", buy, **kwargs)

    def test_exactly_on_the_cap_is_warn_and_one_won_more_is_over(self):
        # CALM_POLICY: the symbol cap is the smallest of the three rooms (test_paid_from_cash)
        on = self.bbb(50_000, policy=CALM_POLICY)
        assert on.weight_after_pct == pytest.approx(20.0, abs=1e-12)
        assert status_of(on, "position_cap") == "warn"
        assert on.room_after_krw == pytest.approx(0.0, abs=1e-6)
        above = self.bbb(50_001, policy=CALM_POLICY)  # 250,001/1,250,000 = 20.00008%
        assert status_of(above, "position_cap") == "over"
        assert above.room_after_krw == pytest.approx(-1.0)

    def test_the_last_tenth_before_the_cap_is_warn_and_starts_above_90_percent(self):
        # 90% of the cap is 18% = 225,000. "Above this share of its limit" is warn, so the
        # 18.0% itself is still ok.
        assert status_of(self.bbb(24_999), "position_cap") == "ok"  # 17.99992%
        exact = self.bbb(25_000)
        assert exact.weight_after_pct == pytest.approx(18.0, abs=1e-12)
        assert status_of(exact, "position_cap") == "ok"
        assert status_of(self.bbb(25_001), "position_cap") == "warn"  # 18.00008%

    def test_one_part_in_a_trillion_above_the_cap_counts_as_on_it(self):
        # PCT_TOL = 1e-9 percentage points of float noise is allowed before "over".
        near = self.bbb(10_000, cap=16.8 - 1e-12)
        assert status_of(near, "position_cap") == "warn"
        clear = self.bbb(10_000, cap=16.8 - 1e-6)
        assert status_of(clear, "position_cap") == "over"

    def test_a_drift_exactly_on_the_band_is_inside(self):
        r = self.bbb(12_500)  # stock 812,500/1,250,000 = 65.0 against 60
        assert_class(r, "stock", 64.0, 65.0, 60.0, 5.0, True)
        assert status_of(r, "class_drift", "stock") == "ok"

    def test_a_buy_that_moves_a_class_away_from_its_target_is_over(self):
        r = pretrade(book(), 250_000, "AAA", 100_000)
        # stock 800,000 → 900,000 of 1,250,000: +4 (inside) → +12; cash 150,000 = 12%: +2
        assert_class(r, "stock", 64.0, 72.0, 60.0, 12.0, False)
        assert_class(r, "cash", 20.0, 12.0, 10.0, 2.0, True)
        assert status_of(r, "class_drift", "stock") == "over"
        assert status_of(r, "class_drift", "cash") == "ok"

    def test_passing_through_the_target_to_outside_the_far_side_is_worse_though_nearer(self):
        # cash 250,000 (20%, +10) → 25,000 (2%, −8): outside the band on the other side. It is 8
        # away instead of 10, but the buy went past the target and out: "worse" (ISSUE-130).
        # Spending all of it (0%, −10), just as far as before, is "worse" for the same reason.
        through = self.bbb(225_000)
        assert_class(through, "cash", 20.0, 2.0, 10.0, -8.0, False)
        assert trio(through, "class_drift", "cash") == ("over", "over", "worse")
        assert line(through, "class_drift", "cash").passed_target is True
        emptied = self.bbb(250_000)
        assert_class(emptied, "cash", 20.0, 0.0, 10.0, -10.0, False)
        assert trio(emptied, "class_drift", "cash") == ("over", "over", "worse")
        # Past the target but inside the range is not that: 187,500 leaves 62,500 = 5.0%, −5
        # exactly, 5 away instead of 10 → "better"; one won more is out (4.99992%) → "worse".
        edge = self.bbb(187_500)
        assert_class(edge, "cash", 20.0, 5.0, 10.0, -5.0, True)
        assert trio(edge, "class_drift", "cash") == ("ok", "over", "better")
        assert line(edge, "class_drift", "cash").passed_target is False
        assert trio(self.bbb(187_501), "class_drift", "cash") == ("over", "over", "worse")

    def test_a_holding_worth_nothing_is_held_not_new(self):
        # CALM_POLICY renormalised: stock 81.25 against 80% held, inside the band.
        r = pretrade(book(800_000, 0.0, 200_000), None, "BBB", 100_000, policy=CALM_POLICY)
        assert not r.is_new_symbol and r.holdings_after == 3
        assert r.weight_before_pct == 0.0
        assert r.weight_after_pct == pytest.approx(100 / 11)  # 100,000/1,100,000
        assert r.room_krw == pytest.approx(250_000)

    def test_a_cap_of_zero_is_over_for_any_buy(self):
        held = self.bbb(1.0, cap=0.0)
        assert status_of(held, "position_cap") == "over"
        assert held.room_krw == pytest.approx(-200_000)  # all of BBB is above a 0% cap
        new = pretrade(book(600_000, 400_000, None), 250_000, "CCC", 1.0, cap=0.0)
        assert status_of(new, "position_cap") == "over" and new.room_krw == pytest.approx(0.0)

    def test_a_cap_of_100_still_warns_in_its_last_tenth(self):
        r = pretrade(book(950_000, 50_000, None), None, "AAA", 1.0, cap=100.0)
        assert r.weight_after_pct == pytest.approx(95.0, abs=1e-3)  # 950,001/1,000,001
        assert status_of(r, "position_cap") == "warn"
        assert r.room_krw is None

    @pytest.mark.parametrize("buy", [1.0, 1e13])
    def test_one_won_and_ten_trillion_won(self, buy):
        r = pretrade(book(), None, "BBB", buy, cut=10, risk=5)
        assert r.equity_after_krw == 1_000_000 + buy
        assert r.weight_after_pct == pytest.approx((200_000 + buy) / (1_000_000 + buy) * 100)
        assert r.total_risk_after_pct == pytest.approx(
            (50_000 + buy * 0.10) / (1_000_000 + buy) * 100
        )
        assert 20.0 < r.weight_after_pct < 100.0
        assert sum(c.after_pct for c in r.classes if c.after_pct is not None) == pytest.approx(
            100.0, abs=1e-9
        )
        assert status_of(r, "position_cap") == "over"


def trio(result, code: str, subject: str | None = None) -> tuple[str, str, str]:
    """(status after the buy, status before it, what the buy did) of one check."""
    c = line(result, code, subject)
    return (c.status, c.status_before, c.effect)


ORIGIN_TAILS = (
    coach.PRETRADE_ALREADY_OUT_KO,
    coach.PRETRADE_ALREADY_OUT_BETTER_KO,
    coach.PRETRADE_ALREADY_OUT_WORSE_KO,
    coach.PRETRADE_PUSHED_OVER_KO,
    coach.PRETRADE_PUSHED_OUT_KO,
    coach.PRETRADE_PASSED_TARGET_KO,
)


class TestPretradeWhatTheBuyDid:
    """`status` is the state after the buy; `status_before` the same check on today's book;
    `effect` whether the buy moved its figure away from the limit or target ("worse"), toward
    it ("better") or not at all ("same"). `status_from_buy` is the worst status among the
    checks the buy made worse (unknown ones left out, "ok" when there is none) and
    `already_outside` counts the checks outside the policy before and after that the buy did
    not make worse. Every triple below is worked out from the before/after figures."""

    def test_one_won_into_a_stock_only_book_is_inside_its_held_class(self):
        # AAA 900,000 + BBB 100,000, no coin, no cash record. Targets 60/30 renormalised to
        # 66.67/33.33; D-042 4: after this buy only stocks are held, so the coin target is
        # left out and stock alone is scaled to 100. Stock sits at 100% = its target.
        r = pretrade(book(900_000, 100_000, None), None, "BBB", 1.0, cut=10, risk=5)
        # BBB 10% → 100,001/1,000,001 = 10.00009%: far under the 20% cap, a hair higher
        assert trio(r, "position_cap") == ("ok", "ok", "worse")
        assert trio(r, "crypto_cap") == ("ok", "ok", "same")  # 0% → 0%
        assert trio(r, "class_drift", "stock") == ("ok", "ok", "same")  # 100 → 100 against 100
        assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
        assert_class(r, "stock", 100.0, 100.0, 100.0, 0.0, True)
        crypto = next(c for c in r.classes if c.asset_class == "crypto")
        assert (crypto.target_pct, crypto.drift_pt, crypto.within_band) == (None, None, None)
        # stop lines 5% → (50,000 + 0.1)/1,000,001 = 5.000005%
        assert trio(r, "total_risk") == ("ok", "ok", "worse")
        assert trio(r, "cash") == ("unknown", "unknown", "unknown")
        assert r.status == "unknown"  # only the cash is unknown; nothing is over
        assert r.status_from_buy == "ok" and r.already_outside == 0

    def test_one_won_of_a_first_coin_leaves_both_classes_outside_by_the_new_targets_alone(self):
        # The same book buying 1 won of CCC. Today (stocks only) stock 100% is on its target
        # 100 and the coin has no line (inside). After the buy both are held: 60/30
        # renormalised, 66.67/33.33. Stock 1,000,000/1,000,001 = 99.9999% and crypto 0.0001%
        # are both outside ±5. Against those same after-targets the buy moved both a hair
        # nearer (33.3333 → 33.3332 away): "better" (ISSUE-113), so it is the re-shared
        # targets that put them outside, not this buy: not in `status_from_buy`.
        r = pretrade(book(900_000, 100_000, None), None, "CCC", 1.0, cut=10, risk=5)
        stock_after = 100_000_000 / 1_000_001  # 1,000,000 of 1,000,001, in percent
        assert_class(r, "stock", 100.0, stock_after, 200 / 3, stock_after - 200 / 3, False)
        assert_class(r, "crypto", 0.0, 100 / 1_000_001, 100 / 3, 100 / 1_000_001 - 100 / 3, False)
        assert trio(r, "class_drift", "stock") == ("over", "ok", "better")
        assert trio(r, "class_drift", "crypto") == ("over", "ok", "better")
        assert r.already_outside == 0 and r.status == "over"
        for cls in ("stock", "crypto"):
            detail = line(r, "class_drift", cls).detail_ko
            assert detail.endswith(coach.PRETRADE_RETARGET_OUT_BETTER_KO)
        # The coin is new: 0 → 1/1,000,001 of the cap, a hair higher; (50,000 + 0.1)/1,000,001
        # = 5.000005% of the stop lines (a 10% lot on a 5% total raises it).
        assert trio(r, "position_cap") == ("ok", "ok", "worse")
        assert trio(r, "total_risk") == ("ok", "ok", "worse")
        assert r.status_from_buy == "ok"  # the worse lines (cap, stop total) end inside
        # The coin is not held today, so no "class_over" can withhold its room. The smallest
        # of: symbol cap (0.2 × 1,000,000 − 0)/0.8 = 250,000; coin cap (0.3 × 1,000,000)/0.7 =
        # 428,571; the ranges, crypto up to 38.33% and stock down to 61.67%, both 621,622.
        assert r.room_withheld is None and r.room_limit == "position_cap"
        assert r.room_krw == pytest.approx(250_000)

    def test_the_base_buy_from_cash(self):
        # Section "cash recorded and enough": BBB 16 → 16.8, coins 16 → 16, stock +4 → +4.8,
        # crypto −14 → −14, cash +10 → +9.2, stop lines 5 → 5.05.
        r = pretrade(book(), 250_000, "BBB", 10_000, cut=10, risk=5)
        assert trio(r, "position_cap") == ("ok", "ok", "worse")
        assert trio(r, "crypto_cap") == ("ok", "ok", "same")
        assert trio(r, "class_drift", "stock") == ("ok", "ok", "worse")
        assert trio(r, "class_drift", "crypto") == ("over", "over", "same")
        assert trio(r, "class_drift", "cash") == ("over", "over", "better")
        assert trio(r, "total_risk") == ("ok", "ok", "worse")
        assert trio(r, "cash") == ("ok", "ok", "same")
        assert r.status == "over" and r.status_from_buy == "ok"
        # crypto (untouched) and cash (nearer, effect "better", but still outside its band)
        assert r.already_outside == 2
        assert line(r, "class_drift", "crypto").detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_KO)
        assert line(r, "class_drift", "cash").detail_ko.endswith(
            coach.PRETRADE_ALREADY_OUT_BETTER_KO
        )
        # a line that ends inside the policy has no such tail
        for code, subject in (("position_cap", None), ("class_drift", "stock"), ("cash", None)):
            assert not any(tail in line(r, code, subject).detail_ko for tail in ORIGIN_TAILS)

    def test_a_buy_that_pushes_the_symbol_over_its_cap_is_over_from_the_buy(self):
        # Targets the book meets (65/15/20), so only the cap line can end outside.
        # BBB 16% → 250,001/1,250,000 = 20.00008%
        r = pretrade(book(), 250_000, "BBB", 50_001, policy=CALM_POLICY)
        assert trio(r, "position_cap") == ("over", "ok", "worse")
        assert line(r, "position_cap").detail_ko.endswith(coach.PRETRADE_PUSHED_OVER_KO)
        # stock 64 → 68.00008 against 65 and cash 20 → 15.99992 against 20: further, inside
        assert trio(r, "class_drift", "stock") == ("ok", "ok", "worse")
        assert trio(r, "class_drift", "cash") == ("ok", "ok", "worse")
        assert [c.status for c in r.checks].count("over") == 1
        assert r.status == "over" and r.status_from_buy == "over" and r.already_outside == 0

    def test_a_buy_that_lands_exactly_on_the_cap_is_warn_from_the_buy(self):
        r = pretrade(book(), 250_000, "BBB", 50_000, policy=CALM_POLICY)
        assert trio(r, "position_cap") == ("warn", "ok", "worse")
        assert r.status == "warn" and r.status_from_buy == "warn" and r.already_outside == 0

    def test_moving_an_out_of_band_class_toward_its_target_is_better(self):
        # A coin buy from cash: crypto −14 → −10 and cash +10 → +6, both still outside ±5.
        r = pretrade(book(), 250_000, "CCC", 50_000)
        assert trio(r, "class_drift", "crypto") == ("over", "over", "better")
        assert trio(r, "class_drift", "cash") == ("over", "over", "better")
        assert trio(r, "class_drift", "stock") == ("ok", "ok", "same")  # 64 → 64
        assert trio(r, "position_cap") == ("warn", "ok", "worse")  # CCC 16 → 20, on the cap
        assert trio(r, "crypto_cap") == ("ok", "ok", "worse")  # coins 16 → 20, under 27
        assert r.already_outside == 2  # nearer but still outside: they count
        # "over" from the class lines the buy brings nearer; the buy itself only makes the
        # cap line "warn"
        assert r.status == "over" and r.status_from_buy == "warn"
        # Under a cap that does not bind, nothing the buy worsens ends warn or over.
        free = pretrade(book(), 250_000, "CCC", 50_000, cap=100.0)
        assert trio(free, "position_cap") == ("ok", "ok", "worse")
        assert free.status == "over" and free.status_from_buy == "ok"
        assert free.already_outside == 2

    def test_moving_a_class_out_of_its_band_and_a_capped_symbol_further_up(self):
        # AAA 100,000 from cash: AAA 48 → 56 against 20; stock +4 → +12; cash +10 → +2.
        r = pretrade(book(), 250_000, "AAA", 100_000)
        assert trio(r, "position_cap") == ("over", "over", "worse")
        assert line(r, "position_cap").detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_WORSE_KO)
        assert trio(r, "class_drift", "stock") == ("over", "ok", "worse")
        assert line(r, "class_drift", "stock").detail_ko.endswith(coach.PRETRADE_PUSHED_OUT_KO)
        assert trio(r, "class_drift", "cash") == ("ok", "over", "better")  # back inside
        assert trio(r, "class_drift", "crypto") == ("over", "over", "same")
        # Only crypto: AAA was over but is made worse, cash ends inside.
        assert r.already_outside == 1
        assert r.status == "over" and r.status_from_buy == "over"

    def test_new_money_into_a_stock_dilutes_the_coin_share(self):
        # No cash record, BBB 250,000: equity 1,000,000 → 1,250,000.
        r = pretrade(book(), None, "BBB", 250_000, cut=10, risk=5)
        # BBB 20% (exactly on the cap: warn) → 450,000/1,250,000 = 36%
        assert trio(r, "position_cap") == ("over", "warn", "worse")
        assert line(r, "position_cap").detail_ko.endswith(coach.PRETRADE_PUSHED_OVER_KO)
        assert trio(r, "crypto_cap") == ("ok", "ok", "better")  # coins 20% → 16%
        # stock 80 → 84 against 66.67 and crypto 20 → 16 against 33.33: 13.33 → 17.33 away
        assert trio(r, "class_drift", "stock") == ("over", "over", "worse")
        assert trio(r, "class_drift", "crypto") == ("over", "over", "worse")
        assert trio(r, "total_risk") == ("ok", "ok", "worse")  # 5 → 75,000/1,250,000 = 6
        assert r.already_outside == 0  # both class lines were outside but are made worse
        assert r.status_from_buy == "over"

    def test_the_cash_line_is_worse_only_on_a_shortfall(self):
        covered = pretrade(book(), 10_000, "BBB", 10_000)  # all of the cash, none missing
        assert trio(covered, "cash") == ("ok", "ok", "same")
        short = pretrade(book(), 10_000, "BBB", 10_001)
        assert trio(short, "cash") == ("over", "ok", "worse")
        assert short.status_from_buy == "over"
        barely = pretrade(book(), 10_000, "BBB", 10_000.4)
        assert trio(barely, "cash") == ("over", "ok", "worse")
        assert coach.PRETRADE_SUB_WON_KO in line(barely, "cash").detail_ko
        assert coach.PRETRADE_CASH_SHORT_SUB_WON_KO in barely.caveats

    def test_unknown_checks_are_left_out_of_status_from_buy(self):
        # The precedence book (650/150/200, targets 70/20/10, no cash record), BBB 10,000:
        # everything that can be compared ends ok, the cash line is unknown.
        holdings = book(650_000, 150_000, 200_000)
        r = pretrade(holdings, None, "BBB", 10_000, policy=TestPretradeStatusPrecedence.POLICY)
        assert trio(r, "cash") == ("unknown", "unknown", "unknown")
        assert trio(r, "crypto_cap") == ("ok", "ok", "better")  # 20% → 200,000/1,010,000
        assert r.status == "unknown" and r.status_from_buy == "ok" and r.already_outside == 0
        # and the stop-line total when it is not known
        blind = pretrade(book(), 250_000, "BBB", 10_000, risk=None, policy=CALM_POLICY)
        assert trio(blind, "total_risk") == ("unknown", "unknown", "unknown")
        assert blind.status == "unknown" and blind.status_from_buy == "ok"

    def test_an_empty_book_is_inside_its_classes_and_outside_its_caps_after_the_buy(self):
        r = pretrade([], None, "AAA", 100_000, cut=10, risk=None)
        # D-042 4: after the buy only stocks are held (no cash record): the stock target is
        # 66.67 scaled alone to 100 and there is no coin line. Today nothing is held, so the
        # stock class had no line (inside). Against the after-target the buy takes it from 0%
        # (100 away) onto it: ok, ok, better (ISSUE-113).
        assert trio(r, "class_drift", "stock") == ("ok", "ok", "better")
        assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
        assert trio(r, "position_cap") == ("over", "ok", "worse")  # 0% → 100%
        assert trio(r, "total_risk") == ("over", "ok", "worse")  # 0% → 10%
        assert r.already_outside == 0
        assert r.status == "over" and r.status_from_buy == "over"

    def test_an_excess_under_one_won_never_reads_as_zero_won(self):
        # 250,000.4/1,250,000 = 20.000032%: over, by 0.4 won more than fits.
        r = pretrade(book(), 250_000, "BBB", 50_000.4, policy=CALM_POLICY)
        detail = line(r, "position_cap").detail_ko
        assert trio(r, "position_cap") == ("over", "ok", "worse")
        assert coach.PRETRADE_SUB_WON_KO in detail and "50,000원" in detail
        assert detail.endswith(coach.PRETRADE_PUSHED_OVER_KO)


PROPERTY_BOOKS = {
    "three": book(),
    "stocks_only": book(ccc=None),
    "coin_only": book(aaa=None, bbb=None),
    "one_worth_nothing": book(aaa=0.0),
    "empty": [],
    "ten_trillion": book(1e13, 2e12, 3e12),
    "one_won_each": book(1.0, 1.0, 1.0),
}
PROPERTY_BUYS = (1.0, 1_000.0, 50_000.0, 300_000.0, 2_000_000.0, 1e13)


class TestPretradeProperties:
    """Things that must hold for any input; every expectation is recomputed here from the
    result's own before/after figures, not taken from its statuses."""

    @pytest.mark.parametrize("name", list(PROPERTY_BOOKS))
    # 60,000: the one amount smaller than most buys that leaves the 1,000,000 book's cash inside
    # its 5-15% range (5.66%), so the room is still given and tested there (ISSUE-132 b).
    @pytest.mark.parametrize("cash", [None, 0.0, 50_000.0, 60_000.0, 1_000_000.0, 1e13])
    def test_over_a_grid(self, name, cash):
        holdings = PROPERTY_BOOKS[name]
        for symbol in KIND:
            for cap in (0.0, 20.0, 80.0, 100.0):
                previous = -1.0
                for buy in PROPERTY_BUYS:
                    r = pretrade(holdings, cash, symbol, buy, cap=cap, cut=15, risk=5)
                    where = (name, cash, symbol, cap, buy)
                    self.numbers_are_sane(r, where)
                    self.status_is_the_worst_check(r, where)
                    self.statuses_are_not_lenient(r, cap, where)
                    self.room_is_the_largest_buy_under_the_cap(r, cap, buy, where)
                    if cash is None:
                        assert status_of(r, "cash") == "unknown" and r.status != "ok", where
                    assert r.weight_after_pct >= previous - 1e-12, where  # monotone in the buy
                    previous = r.weight_after_pct
                room = pretrade(holdings, cash, symbol, 1.0, cap=cap).room_krw
                if room is not None and room >= 1.0:  # under one won is no buy at all
                    on = pretrade(holdings, cash, symbol, room, cap=cap)
                    where = (name, cash, symbol, cap, "room", room, on.room_limit)
                    assert on.room_after_krw == pytest.approx(0.0, abs=1e-6), where
                    assert status_of(on, "position_cap") != "over", where
                    assert self.crossed(on, cap) == [], where
                    self.the_limit_named_is_at_its_edge(on, cap, where)

    @staticmethod
    def crossed(r, cap) -> list[str]:
        """The weight lines this buy takes over, by the rule of ISSUE-112, from the result's
        own shares: the symbol over its cap; a coin buy taking all coins over the coin cap;
        the bought class above its range; another class (cash too when it has a target) that
        was not under its range, now under it. Ranges are around the after-buy targets."""
        tol, out = 1e-9, []
        if r.weight_after_pct > cap + tol:
            out.append("position_cap")
        if r.asset_class == "crypto" and r.crypto_after_pct > r.crypto_cap_pct + tol:
            out.append("crypto_cap")
        for row in r.classes:
            if row.target_pct is None:
                continue
            low, high = row.target_pct - r.band_pt, row.target_pct + r.band_pt
            if row.asset_class == r.asset_class:
                if row.after_pct > high + tol:
                    out.append("class_range")
            elif row.before_pct >= low - tol and row.after_pct < low - tol:
                out.append("class_range")
        return out

    @staticmethod
    def the_limit_named_is_at_its_edge(r, cap, where) -> None:
        if r.room_limit == "position_cap":
            assert r.weight_after_pct == pytest.approx(cap, abs=1e-6), where
        elif r.room_limit == "crypto_cap":
            assert r.crypto_after_pct == pytest.approx(r.crypto_cap_pct, abs=1e-6), where
        else:
            assert r.room_limit == "class_range", where
            edges = [abs(c.drift_pt) for c in r.classes if c.drift_pt is not None]
            assert any(e == pytest.approx(r.band_pt, abs=1e-6) for e in edges), where

    @staticmethod
    def numbers_are_sane(r, where) -> None:
        for f in dataclasses.fields(r):
            value = getattr(r, f.name)
            if isinstance(value, float):
                assert math.isfinite(value), (f.name, value, where)
        for name in (
            "weight_before_pct",
            "weight_after_pct",
            "crypto_before_pct",
            "crypto_after_pct",
            "usd_before_pct",
            "usd_after_pct",
            "buy_pct_equity",
        ):
            assert -1e-9 <= getattr(r, name) <= 100 + 1e-9, (name, getattr(r, name), where)
        after = [c.after_pct for c in r.classes if c.after_pct is not None]
        assert all(-1e-9 <= x <= 100 + 1e-9 for x in after), where
        assert sum(after) == pytest.approx(100.0, abs=1e-9), where
        assert r.equity_after_krw == pytest.approx(r.equity_before_krw + r.new_money_krw), where
        assert r.invested_after_krw == pytest.approx(r.invested_before_krw + r.buy_krw), where

    @staticmethod
    def status_is_the_worst_check(r, where) -> None:
        worst = max((c.status for c in r.checks), key=STATUS_RANK.__getitem__)
        assert r.status == worst, where
        # What the buy did can never read worse than the state it leaves behind.
        assert r.status_from_buy in ("ok", "warn", "over"), where
        assert STATUS_RANK[r.status_from_buy] <= STATUS_RANK[r.status], where
        assert 0 <= r.already_outside <= len(r.checks), where
        for c in r.checks:
            assert c.status_before in STATUS_RANK, (c, where)
            assert c.effect in ("worse", "same", "better", "unknown"), (c, where)
            # D-042 5: the effect is unknown exactly when either status is.
            either = "unknown" in (c.status, c.status_before)
            assert (c.effect == "unknown") is either, (c, where)
        # What the buy made worse: the effect is "worse", or no direction is known and the
        # status rose. A status that rose while the figure did not move away (ISSUE-113) is
        # only possible on a class line whose targets a first buy of a class re-shared.
        counted = []
        for c in r.checks:
            raised = STATUS_RANK[c.status] > STATUS_RANK[c.status_before]
            if c.status != "unknown" and (
                c.effect == "worse" or (c.effect == "unknown" and raised)
            ):
                counted.append(c.status)
            elif c.status != "unknown" and raised:
                row = next(x for x in r.classes if x.asset_class == c.subject)
                assert c.code == "class_drift", (c, where)
                assert row.target_before_pct != row.target_pct, (c, where)
        want = max(counted, key=STATUS_RANK.__getitem__, default="ok")
        assert r.status_from_buy == want, (counted, where)

    @staticmethod
    def statuses_are_not_lenient(r, cap, where) -> None:
        margin = 1e-6
        if r.weight_after_pct > cap + margin:
            assert status_of(r, "position_cap") == "over", where
        if r.crypto_after_pct > r.crypto_cap_pct + margin:
            assert status_of(r, "crypto_cap") == "over", where
        risk_after = r.total_risk_after_pct
        if risk_after is not None and risk_after > r.total_risk_cap_pct + margin:
            assert status_of(r, "total_risk") == "over", where
        if r.cash_before_krw is not None and r.buy_krw > r.cash_before_krw + margin:
            assert status_of(r, "cash") == "over", where
        for row in r.classes:
            if row.drift_pt is None:
                continue
            status = status_of(r, "class_drift", row.asset_class)
            away = abs(row.after_pct - row.target_pct)
            # Outside the band after the buy is "over", however much nearer than before: a
            # class line has no "warn" ("기준 가까움" reads as inside).
            assert status != "warn", (row, where)
            if away > r.band_pt + margin:
                assert status == "over", (row, where)
            elif away < r.band_pt - margin:
                assert status == "ok", (row, where)

    @staticmethod
    def room_is_the_largest_buy_under_the_cap(r, cap, buy, where) -> None:
        # ISSUE-097, from the result's own before-figures: the bought symbol's class above its
        # target by more than the band withholds the room ("class_over"); otherwise, for a
        # coin, coins as a whole above the coin cap ("crypto_over_cap"); otherwise cash already
        # under its target by more than the band ("cash_under", ISSUE-132 b). The grid has no
        # stop line under the price and no rebalance list: those two reasons cannot occur.
        # At a cap of 100% there is no room to give, so none is withheld either (D-042 rule 3:
        # `room_withheld` and its sentence are None whatever the reason).
        if cap >= 100.0:
            assert r.room_krw is None and r.room_after_krw is None, where
            assert r.room_withheld is None and r.room_withheld_ko is None, where
            return
        margin = 1e-6
        own = next(c for c in r.classes if c.asset_class == r.asset_class)
        # today's book against today's held-class target (None for a class first bought)
        above = None if own.target_before_pct is None else own.before_pct - own.target_before_pct
        coins_over = r.crypto_before_pct - r.crypto_cap_pct
        cash = next(c for c in r.classes if c.asset_class == "cash")
        # how far cash is under its target today; None when cash is not a compared class
        short = None if cash.target_before_pct is None else cash.target_before_pct - cash.before_pct
        if above is not None and above > r.band_pt + margin:
            assert r.room_withheld == "class_over", where
        elif above is None or above < r.band_pt - margin:
            if r.asset_class == "crypto" and coins_over > margin:
                assert r.room_withheld == "crypto_over_cap", where
            elif r.asset_class == "stock" or coins_over < -margin:
                if short is not None and short > r.band_pt + margin:
                    assert r.room_withheld == "cash_under", where
                elif short is None or short < r.band_pt - margin:
                    assert r.room_withheld is None, where
        if r.room_withheld is not None:
            assert r.room_withheld in ("class_over", "crypto_over_cap", "cash_under"), where
            assert r.room_krw is None and r.room_after_krw is None, where
            return
        assert r.room_krw is not None, where  # under 100% with no reason, a room is given
        assert r.room_after_krw == pytest.approx(r.room_krw - buy), where
        # ISSUE-112: a buy under the room takes no weight line over, one above it takes the
        # line `room_limit` names over (once it is more than float noise of the base).
        over = TestPretradeProperties.crossed(r, cap)
        if buy < r.room_krw * (1 - 1e-9):
            assert over == [], where
        elif (buy - r.room_krw) / r.equity_after_krw * 100 > 1e-6:
            assert r.room_limit in over, (r.room_limit, over, where)

    @pytest.mark.parametrize("cash", [None, 0.0, 50_000.0, 1_000_000.0])
    def test_buying_exactly_the_coin_room_lands_on_the_coin_cap(self, cash):
        for name in ("three", "stocks_only", "coin_only", "ten_trillion"):
            holdings = PROPERTY_BOOKS[name]
            room = pretrade(holdings, cash, "CCC", 1.0).crypto_room_krw
            if room is None or room <= 0:
                continue
            r = pretrade(holdings, cash, "CCC", room, cap=100.0)
            assert r.crypto_after_pct == pytest.approx(30.0, abs=1e-6), (name, cash, room)
            assert r.crypto_room_after_krw == pytest.approx(0.0, abs=1e-6), (name, cash)
            assert status_of(r, "crypto_cap") == "warn", (name, cash)


def recomputed(values: dict[str, float], cash, symbol, buy, cap, cut, risk, policy) -> dict:
    """The before-buy figures written again from the docstring of `pretrade_check`, with no
    tolerance: the random inputs below never sit exactly on a limit. CCC is the only coin."""
    held, coins = sum(values.values()), values.get("CCC", 0.0)
    recorded = cash or 0.0
    equity = held + recorded
    equity_after = max(equity, held + buy)  # cash first; what is missing is new money
    is_coin = symbol == "CCC"
    coins_after = coins + (buy if is_coin else 0.0)
    position = values.get(symbol, 0.0)

    def pct(amount: float, base: float) -> float:
        return amount / base * 100 if base > 0 else 0.0

    def room(bucket: float, limit_pct: float) -> float | None:
        if limit_pct >= 100:
            return None
        c = limit_pct / 100
        from_cash = c * equity - bucket
        return from_cash if from_cash <= recorded else (c * held - bucket) / (1 - c)

    def against(value: float, limit: float) -> str:
        return "over" if value > limit else "warn" if value > 0.9 * limit else "ok"

    def moved(was: float, now: float) -> str:
        # "same" within 1e-9 percentage points, as the docstring of PretradeItem says
        return "worse" if now > was + 1e-9 else "better" if now < was - 1e-9 else "same"

    weight_before, weight_after = pct(position, equity), pct(position + buy, equity_after)
    coins_before_pct, coins_after_pct = pct(coins, equity), pct(coins_after, equity_after)
    coin_cap = policy.max_crypto_weight_pct
    statuses = [against(weight_after, cap), against(coins_after_pct, coin_cap)]
    befores = [against(weight_before, cap), against(coins_before_pct, coin_cap)]
    effects = [moved(weight_before, weight_after), moved(coins_before_pct, coins_after_pct)]
    outside = [(b == "over", s == "over") for b, s in zip(befores, statuses, strict=True)]
    # ISSUE-109: cash is one of the compared classes only when it is recorded and has a target
    # above 0; otherwise the class shares and targets are of the invested money alone.
    compared = cash is not None and policy.target_cash_pct > 0

    def class_shares(bought: float) -> dict[str, float]:
        """Percent of the class base after buying `bought` (0: today)."""
        left = max(recorded - bought, 0.0) if compared else 0.0
        base = held + bought + left
        out = {
            "stock": pct(held - coins + (0.0 if is_coin else bought), base),
            "crypto": pct(coins + (bought if is_coin else 0.0), base),
        }
        return {**out, "cash": pct(left, base)} if compared else out

    if not compared:
        invested_target = policy.target_stock_pct + policy.target_crypto_pct
        written = {
            "stock": policy.target_stock_pct / invested_target * 100,
            "crypto": policy.target_crypto_pct / invested_target * 100,
        }
    else:
        written = {
            "stock": policy.target_stock_pct,
            "crypto": policy.target_crypto_pct,
            "cash": policy.target_cash_pct,
        }

    # D-042 4: only the classes held (cash when recorded) keep a target, scaled back to 100
    # (a kept sum of 0 stays 0); a class nobody holds has no line. Today's book is judged
    # against the classes held today, the book after the buy against those held after it.
    def over_held(held_classes: set[str]) -> dict[str, float]:
        kept = [c for c in written if c == "cash" or c in held_classes]
        kept_sum = sum(written[c] for c in kept)
        return {c: written[c] / kept_sum * 100 if kept_sum > 0 else written[c] for c in kept}

    held_today = {"crypto" if s == "CCC" else "stock" for s in values}
    targets_today = over_held(held_today)
    targets = over_held(held_today | {"crypto" if is_coin else "stock"})
    before, after = class_shares(0.0), class_shares(buy)
    band = policy.rebalance_band_pt
    for asset_class, target in targets.items():
        away = abs(after[asset_class] - target)
        # a class this buy adds had no line today: inside
        today = targets_today.get(asset_class)
        inside = away <= band
        inside_before = today is None or abs(before[asset_class] - today) <= band
        statuses.append("ok" if inside else "over")  # no "warn" on a class line
        befores.append("ok" if inside_before else "over")
        # ISSUE-113: what the buy did, both distances against the target after it. ISSUE-130:
        # out on the other side of that target from where it started is worse, however near.
        crossed = (before[asset_class] - target) * (after[asset_class] - target) < 0
        effects.append(
            "worse" if crossed and not inside else moved(abs(before[asset_class] - target), away)
        )
        outside.append((not inside_before, not inside))
    risk_after = None
    if risk is None and held > 0:
        statuses.append("unknown")
        befores.append("unknown")
        effects.append("unknown")
        outside.append((False, False))
    else:
        risk_before = risk or 0.0
        risk_after = (risk_before / 100 * held + buy * cut / 100) / (held + buy) * 100
        statuses.append(against(risk_after, policy.max_total_risk_pct))
        befores.append(against(risk_before, policy.max_total_risk_pct))
        effects.append(moved(risk_before, risk_after))
        outside.append((befores[-1] == "over", statuses[-1] == "over"))
    statuses.append("unknown" if cash is None else "over" if buy > recorded else "ok")
    befores.append("unknown" if cash is None else "ok")
    effects.append("unknown" if cash is None else "worse" if buy > recorded else "same")
    outside.append((False, False))
    from_buy = [
        s
        for s, b, e in zip(statuses, befores, effects, strict=True)
        if s != "unknown" and (e == "worse" or (e == "unknown" and STATUS_RANK[s] > STATUS_RANK[b]))
    ]
    already = sum(
        1
        for (was_out, is_out), e in zip(outside, effects, strict=True)
        if was_out and is_out and e not in ("worse", "unknown")  # ISSUE-128
    )
    coin_room = room(coins, policy.max_crypto_weight_pct)

    # ISSUE-112, found by search and not by the module's formulas: the largest buy after which
    # no weight line is newly over. Shares move one way in the buy, so bisection finds it.
    def newly_over(bought: float) -> set[str]:
        out = set()
        base = max(equity, held + bought)
        if pct(position + bought, base) > cap:
            out.add("position_cap")
        if is_coin and pct(coins + bought, base) > coin_cap:
            out.add("crypto_cap")
        now = class_shares(bought)
        for c, target in targets.items():
            if c == ("crypto" if is_coin else "stock"):
                if now[c] > target + band:
                    out.add("class_range")
            elif before[c] >= target - band > now[c]:
                out.add("class_range")
        return out

    if cap >= 100:
        smallest, limits = None, set()
    elif weight_before > cap:  # above the cap today: the won above it, as a negative room
        smallest, limits = cap / 100 * equity - position, {"position_cap"}
    else:
        low, high = 0.0, 1e14
        for _ in range(200):
            middle = (low + high) / 2
            low, high = (low, middle) if newly_over(middle) else (middle, high)
        smallest, limits = low, newly_over(high)
    # ISSUE-097: no room beside a reason the same standard gives to hold back. Here (no stop
    # line under the price, no rebalance list) the reasons are the bought symbol's class
    # above its target by more than the band, then, for the coin, coins above the coin cap, then
    # cash (a compared class) already under its target by more than the band (ISSUE-132 b).
    own = "crypto" if is_coin else "stock"
    withheld = None
    if cap >= 100:
        pass  # no room to withhold at a cap of 100% (D-042 rule 3)
    elif own in targets_today and before[own] - targets_today[own] > policy.rebalance_band_pt:
        # judged on today's book against today's held classes; never for a class first bought
        withheld = "class_over"
    elif is_coin and coins_before_pct > coin_cap:
        withheld = "crypto_over_cap"
    elif compared and targets_today["cash"] - before["cash"] > policy.rebalance_band_pt:
        withheld = "cash_under"
    if withheld is not None:
        smallest, limits = None, set()
    return {
        "room_withheld": withheld,
        "room_limits": limits,
        "equity_after_krw": equity_after,
        "weight_before_pct": weight_before,
        "weight_after_pct": weight_after,
        "crypto_before_pct": coins_before_pct,
        "crypto_after_pct": coins_after_pct,
        "usd_after_pct": pct(held - coins + (0.0 if is_coin else buy), equity_after),
        "room_krw": smallest,
        "room_after_krw": None if smallest is None else smallest - buy,
        "crypto_room_krw": coin_room,
        "crypto_room_after_krw": coin_room - buy if is_coin and coin_room is not None else None,
        "total_risk_after_pct": risk_after,
        "cash_after_krw": None if cash is None else max(recorded - buy, 0.0),
        "cash_shortfall_krw": None if cash is None else max(buy - recorded, 0.0),
        "classes": [x for c in targets for x in (after[c], targets[c])],
        "statuses": statuses,
        "status": max(statuses, key=STATUS_RANK.__getitem__),
        "statuses_before": befores,
        "effects": effects,
        "status_from_buy": max(from_buy, key=STATUS_RANK.__getitem__, default="ok"),
        "already_outside": already,
    }


class TestPretradeAgainstARecomputation:
    def test_400_seeded_random_books_and_buys(self):
        rng = np.random.default_rng(39)
        policies = [PRE_POLICY, CALM_POLICY, Policy()]  # the last one: 80/20/0, defaults

        def amount(lo: float, hi: float) -> float:
            return float(10 ** rng.uniform(lo, hi))

        withheld_cases = 0
        limits_seen: dict[str, int] = {}
        for case in range(400):
            values = {s: amount(3, 8) for s in KIND if rng.random() < 0.8}
            cash = None if rng.random() < 0.4 else amount(3, 8)
            symbol = str(rng.choice(list(KIND)))
            buy = amount(2, 8)
            cap = 100.0 if rng.random() < 0.1 else float(rng.uniform(1, 99))
            cut = float(rng.uniform(1, 50))
            risk = None if rng.random() < 0.2 else float(rng.uniform(0, 12))
            policy = policies[case % 3]
            holdings = book(values.get("AAA"), values.get("BBB"), values.get("CCC"))
            r = pretrade(holdings, cash, symbol, buy, cap=cap, cut=cut, risk=risk, policy=policy)
            want = recomputed(values, cash, symbol, buy, cap, cut, risk, policy)
            where = (case, values, cash, symbol, buy, cap, cut, risk)
            judged = (
                "room_withheld",
                "room_limits",
                "classes",
                "statuses",
                "status",
                "statuses_before",
                "effects",
                "status_from_buy",
                "already_outside",
            )
            for name, expected in want.items():
                if name in judged:
                    continue
                got = getattr(r, name)
                if expected is None:
                    assert got is None, (name, got, where)
                else:
                    assert got == pytest.approx(expected, rel=1e-9, abs=1e-6), (name, where)
            compared = [c for c in r.classes if c.target_pct is not None]
            rows = [x for c in compared for x in (c.after_pct, c.target_pct)]
            assert rows == pytest.approx(want["classes"], rel=1e-9, abs=1e-9), where
            assert [c.status for c in r.checks] == want["statuses"], where
            assert r.status == want["status"], where
            assert [c.status_before for c in r.checks] == want["statuses_before"], where
            assert [c.effect for c in r.checks] == want["effects"], where
            assert r.status_from_buy == want["status_from_buy"], where
            assert r.already_outside == want["already_outside"], where
            assert r.room_withheld == want["room_withheld"], where
            withheld_cases += want["room_withheld"] is not None
            if want["room_limits"]:
                assert r.room_limit in want["room_limits"], (r.room_limit, where)
                limits_seen[r.room_limit] = limits_seen.get(r.room_limit, 0) + 1
            else:
                assert r.room_limit is None, where
        # The draws must reach both sides of the rule and each of the three limits, or this
        # proves nothing about them.
        assert 50 < withheld_cases < 350, withheld_cases
        assert set(limits_seen) == {"position_cap", "crypto_cap", "class_range"}, limits_seen
        assert min(limits_seen.values()) >= 10, limits_seen


class TestPretradeFailsClosed:
    # What the user types in (symbol, amount, cash, stop distance, stop total) is refused with
    # `coach.InputError` naming its field (`field`); the service's own wiring (class, currency,
    # cap, near, held-as) stays a plain English ValueError (`match`).
    @pytest.mark.parametrize(
        "change,field,match",
        [
            ({"buy": 0}, "buy_krw", None),
            ({"buy": -1}, "buy_krw", None),
            ({"buy": float("nan")}, "buy_krw", None),
            ({"buy": float("inf")}, "buy_krw", None),
            ({"cash": -1.0}, "cash_krw", None),
            ({"cash": float("nan")}, "cash_krw", None),
            ({"cash": float("inf")}, "cash_krw", None),
            ({"cap": -0.1}, None, "cap_pct_of"),
            ({"cap": 100.1}, None, "cap_pct_of"),
            ({"cap": float("nan")}, None, "cap_pct_of"),
            ({"cut": -1}, "cut_loss_pct", None),
            ({"cut": float("nan")}, "cut_loss_pct", None),
            ({"cut": float("inf")}, "cut_loss_pct", None),
            ({"risk": -0.1}, "total_risk_pct_equity", None),
            ({"risk": float("nan")}, "total_risk_pct_equity", None),
            ({"risk": float("inf")}, "total_risk_pct_equity", None),
            ({"asset_class": "cash"}, None, "asset_class"),
            ({"currency": "EUR"}, None, "currency"),
            ({"currency": "KRW"}, None, "USD only"),  # BBB is a stock
            ({"symbol": "AAA", "asset_class": "crypto"}, None, "held as stock"),
            ({"symbol": "CCC", "currency": "USD"}, None, "held in KRW"),
            ({"symbol": ""}, "symbol", None),
            ({"symbol": "   "}, "symbol", None),
            ({"near": 0.0}, None, "near"),
            ({"near": 1.5}, None, "near"),
            ({"near": float("nan")}, None, "near"),
        ],
    )
    def test_each_documented_refusal(self, change, field, match):
        # A valid call (BBB, 10,000 from 250,000 of cash) with one thing changed.
        symbol = change.get("symbol", "BBB")
        asset_class, currency = KIND.get(symbol, KIND["BBB"])
        args = {
            "cash": 250_000.0,
            "cap": 20.0,
            "symbol": symbol,
            "asset_class": asset_class,
            "currency": currency,
            "buy_krw": change.get("buy", 10_000.0),
            "cut_loss_pct": change.get("cut", 10.0),
            "total_risk_pct_equity": change.get("risk", 5.0),
        }
        args.update({k: v for k, v in change.items() if k not in ("buy", "cut", "risk")})
        cash, cap = args.pop("cash"), args.pop("cap")
        with pytest.raises(ValueError) as exc:
            pretrade_check(book(), cash, PRE_POLICY, lambda s: cap, **args)
        if field is not None:
            assert_input_error(exc.value, field)
        else:
            assert not isinstance(exc.value, coach.InputError), exc.value
            assert re.search(match, str(exc.value)), str(exc.value)

    @pytest.mark.parametrize("symbol", [" AAA", "AAA ", "\tAAA", "aaa", "Aaa", "bbb", "ccc"])
    def test_a_symbol_that_is_not_in_its_resolved_form_is_refused(self, symbol):
        # "aaa" against a held AAA (48% of equity, cap 20) used to pass as a new symbol with
        # a weight of 0 and an "ok" cap line: reported, now refused.
        asset_class, currency = KIND[symbol.strip().upper()]
        with pytest.raises(coach.InputError) as exc:
            pretrade_check(
                book(),
                250_000,
                PRE_POLICY,
                lambda s: 20.0,
                symbol=symbol,
                asset_class=asset_class,
                currency=currency,
                buy_krw=10_000,
                cut_loss_pct=10,
                total_risk_pct_equity=5,
            )
        assert_input_error(exc.value, "symbol")

    def test_a_lower_case_symbol_that_matches_no_holding_is_a_new_symbol(self):
        # Only whitespace and case-only matches of a held symbol are refused: with CCC not
        # held, "ccc" is simply a symbol the book does not have.
        r = pretrade_check(
            book(600_000, 400_000, None),
            None,
            PRE_POLICY,
            lambda s: 20.0,
            symbol="ccc",
            asset_class="crypto",
            currency="KRW",
            buy_krw=100_000,
            cut_loss_pct=20,
            total_risk_pct_equity=5,
        )
        assert r.is_new_symbol and r.symbol == "ccc" and r.holdings_after == 3
        assert r.weight_after_pct == pytest.approx(100 / 11)  # 100,000/1,100,000

    def test_the_same_symbol_twice_in_the_holdings(self):
        with pytest.raises(ValueError):
            pretrade([*book(), holding("BBB", value=1.0)], None, "BBB", 10_000)

    @pytest.mark.parametrize("cut", [0, 100, 150])
    def test_a_stop_distance_of_0_or_100_is_refused_too(self, cut):
        # The open interval (0, 100): 0 and 100 are refused too (the docstring now says so).
        with pytest.raises(coach.InputError) as exc:
            pretrade(book(), None, "BBB", 10_000, cut=cut)
        assert_input_error(exc.value, "cut_loss_pct")

    def test_nothing_is_changed_in_the_holdings(self):
        holdings = book()
        before = [dataclasses.astuple(h) for h in holdings]
        pretrade(holdings, 250_000, "BBB", 10_000)
        assert [dataclasses.astuple(h) for h in holdings] == before


class TestD039Wording:
    """D-039 §5: the coach's banned words stay out and no ▲▼. The pattern is the one the
    learn tests import (`app.learn.model.BANNED_PATTERN`); it starts with the coach's five
    words (추천·사세요·파세요·오를·예상 수익) and adds the stronger ones."""

    def texts(self) -> list[str]:
        results = [
            pretrade(book(), 250_000, "BBB", 10_000),  # cash ok, class over (one nearer)
            pretrade(book(), 250_000, "BBB", 10_000, policy=CALM_POLICY),  # all ok
            pretrade(book(), None, "CCC", 250_000, cut=20, risk=6),  # cash unknown, over
            pretrade(book(), 30_000, "BBB", 50_000),  # cash short
            pretrade(book(), 250_000, "BBB", 10_000, risk=None),  # stop lines unknown
            pretrade(book(600_000, 400_000, None), None, "CCC", 100_000),  # new symbol
            pretrade(book(), 250_000, "AAA", 10_000),  # above the cap already
            pretrade(book(), None, "AAA", 10_000, cap=100.0),  # no room line
            pretrade([], None, "AAA", 100_000, risk=None),  # nothing held
            pretrade(book(), 250_000, "AAA", 100_000),  # outside already and worse; pushed out
            pretrade(book(), 250_000, "CCC", 50_000),  # outside already and nearer
            pretrade(book(), 250_000, "BBB", 225_000),  # past the cash target and out
            pretrade(book(), 30_000, "BBB", 1_000, policy=CALM_POLICY),  # cash under its range
            pretrade(book(), 250_000, "BBB", 50_001, policy=CALM_POLICY),  # pushed over
            pretrade(book(), 250_000, "BBB", 50_000.4, policy=CALM_POLICY),  # under one won
            pretrade(book(), 10_000, "BBB", 10_000.4),  # short by under one won
            pretrade(book(), None, "BBB", 10_000, risk=100.0),  # stop lines over, coming down
            pretrade(book(), None, "BBB", 10_000, stop_basis=None),  # held, no stop basis
            held_buy(  # held and already under its stop line (section 14)
                (held("AAA", "stock", "USD", 10, 80.0, USD_KRW), holding("BBB", value=880_000)),
                "AAA",
                "stock",
                "USD",
                1_120_000,
                15,
                3.0,
                stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW),
            ),
        ]
        out = [s for r in results for s in pretrade_texts(r)]
        out += coach.PRETRADE_LABELS_KO.values()
        out += coach.PRETRADE_STATUS_LABELS_KO.values()
        out += coach.PRETRADE_EFFECT_LABELS_KO.values()
        out += ORIGIN_TAILS
        out += [coach.PRETRADE_SUB_WON_KO, coach.PRETRADE_CASH_SHORT_SUB_WON_KO]
        out += [coach.FLAT_WINDOW_KO, coach.WHAT_IF_CASH_NOTE_KO, coach.PRETRADE_HEADLINE_KO]
        # reasons of the contribution windows: flat, short, low coverage, nothing held
        frame = short_history_frame()
        windows = [
            contributions(pd.DataFrame({"AAA": zero_returns()}), {"AAA": 100}),
            contributions(frame.iloc[:60], {"AAA": 50, "BBB": 50}),
            contributions(frame[["AAA", "CCC"]], {"AAA": 40, "CCC": 60}),
            contributions(frame, {"AAA": 0}),
        ]
        out += [w.reason for w in windows]
        # the what-if refusals written in Korean
        for weights_pct in ({"AAA": 50, "DDD": 10}, {"AAA": 60, "BBB": 41}, {"AAA": 0}):
            with pytest.raises(ValueError) as caught:
                what_if_weights(weights_pct, ["AAA", "BBB"])
            out.append(str(caught.value))
        return out

    def test_no_banned_word_and_no_arrows(self):
        texts = self.texts()
        assert len(texts) > 100 and all(isinstance(s, str) and s for s in texts)
        for s in texts:
            assert not BANNED_PATTERN.search(s), s
            assert "▲" not in s and "▼" not in s, s

    def test_the_headline_says_what_it_is_not(self):
        r = pretrade(book(), 250_000, "BBB", 10_000)
        assert r.headline_ko == coach.PRETRADE_HEADLINE_KO
        assert "예측이 아니고" in r.headline_ko and "주문은 내지 않습니다" in r.headline_ko
        assert r.caveats[-1] == coach.DISCLAIMER_KO
        assert set(coach.PRETRADE_STATUS_LABELS_KO) == set(STATUS_RANK)
        assert set(coach.PRETRADE_EFFECT_LABELS_KO) == {"worse", "same", "better", "unknown"}

    def test_every_origin_tail_is_reached_by_the_cases_above(self):
        # so the banned-word check really reads each of the new sentences in a full line
        details = [s for s in self.texts() if " · " in s]
        for tail in ORIGIN_TAILS:
            assert any(s.endswith(tail) for s in details), tail
        assert any(coach.PRETRADE_SUB_WON_KO in s for s in details)


# --- 14. the stop-line loss a buy adds to a held position (V-1) ----------------------------------
#
# The rule check's stop for a position is s = max(a(1 − c), H(1 − t)) with a the average cost,
# H the trailing high (never below the price p), c the stop-loss distance and t the trailing
# drop; the position's loss at the stop line is max(p − s, 0)·q. Buying Δq = buy / (p·fx) more
# units at p moves the average to a′ = (a·q + p·Δq) / (q + Δq); H does not move. The added
# loss is [max(p − s′, 0)·(q + Δq) − max(p − s, 0)·q]·fx. Every figure below is worked out
# from those lines by hand; `rules.evaluate` is called only as a second, separate witness.

USD_KRW = 1_400.0
WIDE_RISK = Policy(max_total_risk_pct=60)  # 80/20/0, caps 20/30: only the risk figure matters


def held(symbol: str, asset_class: str, currency: str, q: float, p: float, fx: float):
    """A position of q units at price p (trade currency), worth q·p·fx won."""
    return HoldingView(symbol, asset_class, currency, q, p, p * fx, q * p * fx, q * p * fx)


def stop_basis(q: float, a: float, p: float, high: float, trail: float, fx: float):
    return coach.StopBasis(
        quantity=q, avg_cost=a, price=p, trailing_high=high, trailing_drop_pct=trail, fx_krw=fx
    )


def held_buy(holdings, symbol, asset_class, currency, buy, cut, risk, basis=None):
    return pretrade_check(
        holdings,
        None,
        WIDE_RISK,
        lambda s: 100.0,
        symbol=symbol,
        asset_class=asset_class,
        currency=currency,
        buy_krw=buy,
        cut_loss_pct=cut,
        total_risk_pct_equity=risk,
        stop_basis=basis,
    )


def rule_check_risk(symbol, asset_class, q, a, p, high, cut, trail) -> float:
    """`levels.risk_amount` (trade currency) of the rule check for q units at average a, with
    one past close at `high` and today's close at p, so its trailing high is max(high, p)."""
    bars = pd.DataFrame({"date": [date(2026, 3, 2), date(2026, 3, 3)], "close": [high, p]})
    rules = RuleSettings(cut_loss_pct=cut, trailing_drop_pct=trail)
    if asset_class == "crypto":  # the coin layer must not override the distances under test
        rules = dataclasses.replace(rules, crypto=AssetClassRule())
    position = PositionView(symbol, asset_class, q, a, p, 10.0)
    return evaluate(position, bars, rules, LimitState()).levels.risk_amount


class TestHeldBuyTrailingStopInProfit:
    """(a) AAA, a USD stock at 1,400 won: 20 units at an average of 50, price 80 = the high.
    c = 10, t = 25 → stops 50·0.9 = 45 and 80·0.75 = 60: the trailing stop binds.
    Before: (80 − 60)·20 = 400 USD = 560,000 won. BBB 760,000 won carries no stop risk, so the
    holdings are 2,240,000 + 760,000 = 3,000,000 and the rule check's total is 56/3 %.

    Buy 1,120,000 won = 10 units (1,120,000 / (80 × 1,400)). a′ = (50·20 + 80·10)/30 = 60,
    a′·0.9 = 54 < 60: the trailing stop still binds. After: 20·30 = 600 USD. Added: 200 USD =
    280,000 won. The old buy × cut was 1,120,000 × 10% = 112,000 won: 2.5 times too low."""

    HOLDINGS = (held("AAA", "stock", "USD", 20, 80.0, USD_KRW), holding("BBB", value=760_000))
    BASIS = stop_basis(20, 50.0, 80.0, 80.0, trail=25.0, fx=USD_KRW)
    RISK = 560_000 / 3_000_000 * 100

    def check(self, basis=BASIS):
        return held_buy(self.HOLDINGS, "AAA", "stock", "USD", 1_120_000, 10, self.RISK, basis)

    def test_the_added_loss_is_280000_not_the_old_112000(self):
        r = self.check()
        assert r.buy_risk_basis == "rule_check" and r.below_stop_before is False
        assert r.buy_risk_krw == pytest.approx(280_000.0, abs=1e-6)
        old = 1_120_000 * 10 / 100
        assert old == pytest.approx(112_000.0) and old < r.buy_risk_krw
        assert (r.stop_price_before, r.stop_price_after) == pytest.approx((60.0, 60.0))
        # (560,000 + 280,000) / (3,000,000 + 1,120,000) = 840,000 / 4,120,000 = 20.388%
        assert r.total_risk_after_pct == pytest.approx(84_000 / 4_120, abs=1e-9)
        assert r.total_risk_after_pct == pytest.approx(20.3883, abs=1e-4)
        total = line(r, "total_risk")
        assert "280,000원" in total.detail_ko and "약" not in total.detail_ko

    def test_the_rule_check_itself_says_400_then_600_usd(self):
        before = rule_check_risk("AAA", "stock", 20, 50.0, 80.0, 80.0, 10, 25)
        after = rule_check_risk("AAA", "stock", 30, 60.0, 80.0, 80.0, 10, 25)
        assert (before, after) == pytest.approx((400.0, 600.0), abs=1e-9)
        assert self.check().buy_risk_krw == pytest.approx((after - before) * USD_KRW, abs=1e-6)

    def test_without_the_basis_no_figure_is_given(self):
        # (f) held without a basis. buy × cut would say 112,000 won and a total of
        # (560,000 + 112,000) / 4,120,000 = 16.31%, against the 20.39% the rule check will
        # show: buy × cut is no bound for a held symbol, so nothing is shown at all.
        r = self.check(basis=None)
        assert r.buy_risk_basis == "no_stop_basis" and r.below_stop_before is False
        assert r.buy_risk_krw is None and r.total_risk_after_pct is None
        assert r.stop_price_before is None and r.stop_price_after is None
        assert r.total_risk_before_pct == pytest.approx(56 / 3)
        assert trio(r, "total_risk") == ("unknown", "unknown", "unknown")
        total = line(r, "total_risk")
        assert total.value is None and total.limit == 60.0
        # the current total (56/3 = 18.7%) and the cap are still told
        assert total.detail_ko == coach.PRETRADE_RISK_NO_BASIS_KO + " (지금 18.7% · 한도 60%)"
        # an unknown line does not make the buy look bad, but it does keep `status` off "ok"
        assert r.status != "ok"

    def test_without_the_basis_and_without_a_current_total(self):
        r = held_buy(self.HOLDINGS, "AAA", "stock", "USD", 1_120_000, 10, None, None)
        assert r.buy_risk_krw is None and r.total_risk_after_pct is None
        assert line(r, "total_risk").detail_ko == coach.PRETRADE_RISK_NO_BASIS_KO


class TestHeldBuyAverageCostStop:
    """(b) XXX, a won coin (fx 1): 4 units at an average of 1,000,000, price 1,050,000 = the
    high, c = 25, t = 30 → stops 750,000 and 735,000: the average-cost stop binds.
    Before: (1,050,000 − 750,000)·4 = 1,200,000 won. With BBB 800,000 the holdings are
    5,000,000 and the total is 24%. On the average-cost stop before and after, the added loss
    is (p − (1−c)a′)(q+Δq) − (p − (1−c)a)q = p·Δq − (1−c)·p·Δq = c·p·Δq = c × buy exactly."""

    HOLDINGS = (held("XXX", "crypto", "KRW", 4, 1_050_000.0, 1.0), holding("BBB", value=800_000))
    BASIS = stop_basis(4, 1_000_000.0, 1_050_000.0, 1_050_000.0, trail=30.0, fx=1.0)

    @pytest.mark.parametrize(
        "buy,units,stop_after,added",
        [
            # Δq = 2: a′ = (4,000,000 + 2,100,000)/6 = 1,016,666.67 → stop 762,500 (> 735,000)
            # after (1,050,000 − 762,500)·6 = 1,725,000 → added 525,000 = 2,100,000 × 25%
            (2_100_000.0, 2, 762_500.0, 525_000.0),
            # Δq = 1: a′ = 5,050,000/5 = 1,010,000 → stop 757,500
            # after 292,500·5 = 1,462,500 → added 262,500 = 1,050,000 × 25%
            (1_050_000.0, 1, 757_500.0, 262_500.0),
        ],
    )
    def test_exactly_buy_times_cut(self, buy, units, stop_after, added):
        r = held_buy(self.HOLDINGS, "XXX", "crypto", "KRW", buy, 25, 24.0, self.BASIS)
        assert buy / 1_050_000 == units
        assert r.buy_risk_basis == "rule_check"
        assert r.buy_risk_krw == pytest.approx(added, abs=1e-6)
        assert r.buy_risk_krw == pytest.approx(buy * 0.25, abs=1e-6)
        assert r.stop_price_before == pytest.approx(750_000.0)
        assert r.stop_price_after == pytest.approx(stop_after)
        assert r.total_risk_after_pct == pytest.approx(
            (1_200_000 + added) / (5_000_000 + buy) * 100, abs=1e-9
        )

    def test_the_rule_check_agrees(self):
        before = rule_check_risk("XXX", "crypto", 4, 1_000_000.0, 1_050_000.0, 1_050_000.0, 25, 30)
        after = rule_check_risk("XXX", "crypto", 6, 6_100_000 / 6, 1_050_000.0, 1_050_000.0, 25, 30)
        assert (before, after) == pytest.approx((1_200_000.0, 1_725_000.0), abs=1e-6)


class TestHeldBuySwitchesToTheAverageCostStop:
    """(c) AAA, a USD stock at 1,400 won: 10 units at an average of 40, price 100 = the high,
    c = 20, t = 30 → stops 32 and 70: the trailing stop binds; before (100 − 70)·10 = 300 USD
    = 420,000 won on holdings of 1,400,000 + 600,000 = 2,000,000 (21%).
    The average-cost stop reaches 70 when a′ = 87.5: (400 + 100Δq)/(10 + Δq) = 87.5 →
    12.5·Δq = 475 → Δq = 38. Below that the trailing stop binds, above it the buy lifts the
    average-cost stop over it."""

    HOLDINGS = (held("AAA", "stock", "USD", 10, 100.0, USD_KRW), holding("BBB", value=600_000))
    BASIS = stop_basis(10, 40.0, 100.0, 100.0, trail=30.0, fx=USD_KRW)

    @pytest.mark.parametrize(
        "units,stop_after,added_usd",
        [
            # a′ = 4,000/46 = 86.957 → 69.565 < 70: trailing; 36 new units × 30 = 1,080 USD
            (36, 70.0, 1_080.0),
            # a′ = 4,200/48 = 87.5 → 70.0 = 70: the two stops meet; 38 × 30 = 1,140 USD
            (38, 70.0, 1_140.0),
            # a′ = 4,400/50 = 88 → 70.4 > 70: the average-cost stop binds now;
            # after (100 − 70.4)·50 = 1,480 → added 1,180 USD (1,200 if it had stayed at 70)
            (40, 70.4, 1_180.0),
        ],
    )
    def test_the_added_loss_on_either_side_of_the_switch(self, units, stop_after, added_usd):
        buy = units * 100 * USD_KRW
        r = held_buy(self.HOLDINGS, "AAA", "stock", "USD", buy, 20, 21.0, self.BASIS)
        assert r.stop_price_before == pytest.approx(70.0)
        assert r.stop_price_after == pytest.approx(stop_after, abs=1e-9)
        assert r.buy_risk_krw == pytest.approx(added_usd * USD_KRW, abs=1e-6)
        # always above the old buy × 20% (each new unit risks 29.6 to 30 USD, not 20)
        assert r.buy_risk_krw > buy * 0.20

    def test_forty_units_against_the_rule_check(self):
        before = rule_check_risk("AAA", "stock", 10, 40.0, 100.0, 100.0, 20, 30)
        after = rule_check_risk("AAA", "stock", 50, 88.0, 100.0, 100.0, 20, 30)
        assert (before, after) == pytest.approx((300.0, 1_480.0), abs=1e-9)
        r = held_buy(self.HOLDINGS, "AAA", "stock", "USD", 5_600_000, 20, 21.0, self.BASIS)
        assert r.buy_risk_krw == pytest.approx(1_652_000.0, abs=1e-6)  # 1,180 × 1,400
        # (420,000 + 1,652,000) / (2,000,000 + 5,600,000) = 27.263%
        assert r.total_risk_after_pct == pytest.approx(2_072_000 / 76_000, abs=1e-9)


class TestHeldBuyAlreadyUnderItsStop:
    """A held price at or under its stop: the rule check counts that position's loss as 0
    (max(p − s, 0)). Two cases:
    - The price stays at or under the stop after the buy: the added loss really is 0, and
      "늘어나는 손실 0원" would read as "no risk", so no added figure is handed out
      (`buy_risk_krw` None) and the `total_risk` line ends with `PRETRADE_RISK_NOT_COUNTED_KO`.
    - The buy lowers the average cost and so the stop under the price: the rule check counts
      the whole position again, all of it from this buy, so the amount is handed out and both
      lines say the stop moved (`PRETRADE_RISK_STOP_MOVED_KO` / `_TAIL_KO`).
    Either way the total after is the rule check's own after-figure, and being under the stop
    is its own line, "below_stop" (over / over / worse since ISSUE-097: under the stop line is
    outside the standard, not near it; no value or limit, right after `total_risk` and before
    `cash`), which makes `status_from_buy` "over" and is never counted as outside already.
    The `total_risk` line (ISSUE-097): while a held symbol is under its stop line its loss is
    past the line, so the total of the rest cannot be called inside the limit: "over" when
    that total is over the limit, else "unknown" with no value. A buy that pulls AAA's stop
    under the price counts AAA again after the buy, so the after-status is the plain one
    while the before-status stays "unknown".
    AAA is a USD stock at 1,400 won with BBB 880,000 / 824,000 won beside it so the
    holdings are 2,000,000; the other holdings' loss at their stops is 3% of that."""

    def check(self, aaa: HoldingView, bbb: float, basis, buy: float, cut: float, risk):
        holdings = (aaa, holding("BBB", value=bbb))
        return held_buy(holdings, "AAA", "stock", "USD", buy, cut, risk, basis)

    @staticmethod
    def assert_below_line(
        r,
        price: str,
        stop: str,
        *,
        stop_after: str | None = None,
        added: str | None = None,
        basis: str = "평균단가 기준",
    ) -> None:
        """`stop_after` and `added` (won texts) when the buy moves the stop under the price.
        `basis` is which stop is the higher one (ISSUE-121), worked out in each test; only the
        average-cost stop can move down with a buy, so a moved stop is always that one."""
        codes = [c.code for c in r.checks]
        i = codes.index("total_risk")
        assert codes[i + 1 : i + 3] == ["below_stop", "cash"], codes
        below = line(r, "below_stop")
        assert (below.status, below.status_before, below.effect) == ("over", "over", "worse")
        assert (below.value, below.limit, below.subject) == (None, None, "AAA")
        assert below.label_ko == "이미 손절선 아래"
        if added is None:
            want = coach.PRETRADE_RISK_BELOW_STOP_KO.format(price=price, stop=stop, basis=basis)
            note = coach.PRETRADE_RISK_NOT_COUNTED_KO
        else:
            want = coach.PRETRADE_RISK_STOP_MOVED_KO.format(
                price=price, stop=stop, basis=basis, stop_after=stop_after, added=added
            )
            note = coach.PRETRADE_RISK_STOP_MOVED_TAIL_KO.format(added=added)
        assert below.detail_ko == want
        assert r.status_from_buy == "over"
        # held_buy's cap is 100%: no room, and so nothing withheld (D-042 rule 3).
        assert r.room_krw is None and r.room_after_krw is None
        assert r.room_withheld is None and r.room_withheld_ko is None
        # The note closes the total line's own sentence; a line that ends outside the policy
        # still gets the usual origin tail after it (see test_over_stays_over).
        total = line(r, "total_risk")
        if total.status == "over":
            assert note in total.detail_ko
        elif added is None:
            assert total.detail_ko.endswith(note)
        else:
            assert total.detail_ko.endswith(f"{note})")
        # `already_outside` from the other lines alone: over (class_drift: outside its band is
        # always "over") before and after, and not made worse by the buy
        others = [c for c in r.checks if c.code != "below_stop"]
        out_after = [c.status == "over" for c in others]
        expected = sum(
            1
            for c, after in zip(others, out_after, strict=True)
            if c.status_before == "over" and after and c.effect != "worse"
        )
        assert r.already_outside == expected

    def test_under_the_stop_before_and_after(self):
        # 10 units at an average of 100, price 80, high 100; c = 15, t = 20 → stops 85 and 80:
        # s = 85 > 80, so the price is under it. Buy 1,120,000 won = 10 units at 80:
        # a′ = (1,000 + 800)/20 = 90 → 76.5; trailing 80 → s′ = 80 = p → still 0 after.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)  # 1,120,000 won
        basis = stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW)
        r = self.check(aaa, 880_000, basis, 1_120_000, 15, 3.0)
        assert r.below_stop_before is True and r.buy_risk_basis == "rule_check"
        assert r.buy_risk_krw is None
        assert (r.stop_price_before, r.stop_price_after) == pytest.approx((85.0, 80.0))
        # (3% × 2,000,000 + 0) / 3,120,000 = 60,000 / 3,120,000 = 1.923%
        assert r.total_risk_after_pct == pytest.approx(60_000 / 3_120_000 * 100, abs=1e-9)
        # AAA stays under its stop, so the 1.923% counts the rest only: under the 60% cap, so
        # "unknown" (not "ok") before (3%) and after, with no value beside it (ISSUE-097).
        total = line(r, "total_risk")
        assert (total.status, total.status_before, total.value) == ("unknown", "unknown", None)
        assert total.detail_ko.startswith(
            coach.PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=1)
            + ". "
            + coach.PRETRADE_RISK_REST_KO
            + "모든 손절선에 닿으면 가진 종목 평가액의 1.9% · 한도 60% (지금 3.0%)"
        )
        self.assert_below_line(r, "112,000원", "119,000원")  # 80 × 1,400 and 85 × 1,400
        assert rule_check_risk("AAA", "stock", 10, 100.0, 80.0, 100.0, 15, 20) == 0.0
        assert rule_check_risk("AAA", "stock", 20, 90.0, 80.0, 100.0, 15, 20) == 0.0

    def test_under_the_stop_before_and_above_it_after(self):
        # 10 units at 100, price 84 = the high; c = 15, t = 20 → stops 85 and 67.2: s = 85 >
        # 84. Buy 1,176,000 won = 10 units at 84: a′ = 92 → 78.2 > 67.2, so s′ = 78.2 < 84
        # and the rule check after the buy counts (84 − 78.2)·20 = 116 USD = 162,400 won.
        aaa = held("AAA", "stock", "USD", 10, 84.0, USD_KRW)  # 1,176,000 won
        basis = stop_basis(10, 100.0, 84.0, 84.0, trail=20.0, fx=USD_KRW)
        r = self.check(aaa, 824_000, basis, 1_176_000, 15, 3.0)
        assert r.below_stop_before is True
        # the stop moved under the price: the whole 116 USD is from this buy and is shown
        assert r.buy_risk_krw == pytest.approx(162_400.0, abs=1e-6)
        assert r.stop_price_before == pytest.approx(85.0)
        assert r.stop_price_after == pytest.approx(78.2, abs=1e-9)
        # (60,000 + 162,400) / 3,176,000 = 7.0025%
        assert r.total_risk_after_pct == pytest.approx(222_400 / 3_176_000 * 100, abs=1e-9)
        # Before: AAA under its stop, the rest 3% under the cap → "unknown". After: AAA counted
        # again, nobody left out, 7.0% of a 60% cap → "ok". With the before-status unknown the
        # buy's effect is not told either (D-042 5), though it adds 162,400 won.
        assert trio(r, "total_risk") == ("ok", "unknown", "unknown")
        assert line(r, "total_risk").value == pytest.approx(222_400 / 31_760, abs=1e-9)
        assert coach.PRETRADE_RISK_REST_KO not in line(r, "total_risk").detail_ko
        after = rule_check_risk("AAA", "stock", 20, 92.0, 84.0, 84.0, 15, 20)
        assert after == pytest.approx(116.0, abs=1e-9)
        # 84 × 1,400 = 117,600; 85 × 1,400 = 119,000; 78.2 × 1,400 = 109,480
        self.assert_below_line(
            r, "117,600원", "119,000원", stop_after="109,480원", added="162,400원"
        )

    def test_exactly_on_the_stop_counts_as_under_it(self):
        # 10 units at 100, price 80 = the high; c = 20, t = 20 → stops 100·0.8 = 80 and 64:
        # s = 80 = p exactly ("at or under"). Buy 1,120,000 won = 10 units: a′ = 90 → 72, so
        # the rule check after counts (80 − 72)·20 = 160 USD = 224,000 won.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 80.0, trail=20.0, fx=USD_KRW)
        assert 100.0 * (1 - 20 / 100) == 80.0  # no float slack on the boundary
        r = self.check(aaa, 880_000, basis, 1_120_000, 20, 3.0)
        assert r.below_stop_before is True
        assert r.buy_risk_krw == pytest.approx(224_000.0, abs=1e-6)  # 160 USD × 1,400
        assert r.stop_price_before == 80.0
        assert r.stop_price_after == pytest.approx(72.0, abs=1e-9)
        # (60,000 + 224,000) / 3,120,000 = 9.103%
        assert r.total_risk_after_pct == pytest.approx(284_000 / 3_120_000 * 100, abs=1e-9)
        # before: AAA left out, the rest 3% → "unknown"; after: counted again, 9.1% → "ok";
        # one side unknown → effect unknown (D-042 5)
        assert trio(r, "total_risk") == ("ok", "unknown", "unknown")
        # the price is the stop: 80 × 1,400 = 112,000; the new stop 72 × 1,400 = 100,800
        self.assert_below_line(
            r, "112,000원", "112,000원", stop_after="100,800원", added="224,000원"
        )
        assert rule_check_risk("AAA", "stock", 20, 90.0, 80.0, 80.0, 20, 20) == pytest.approx(160.0)

    def test_over_stays_over(self):
        # The same position on a book already at 95%: (1,900,000 + 224,000) / 3,120,000 =
        # 68.08% > 60%: "over", not lowered to "warn"; over before and after and brought
        # down by the buy, so the total line counts as outside already (the below line not).
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 80.0, trail=20.0, fx=USD_KRW)
        r = self.check(aaa, 880_000, basis, 1_120_000, 20, 95.0)
        assert r.total_risk_after_pct == pytest.approx(2_124_000 / 3_120_000 * 100, abs=1e-9)
        assert trio(r, "total_risk") == ("over", "over", "better")
        assert r.buy_risk_krw == pytest.approx(224_000.0, abs=1e-6)
        self.assert_below_line(
            r, "112,000원", "112,000원", stop_after="100,800원", added="224,000원"
        )
        moved = coach.PRETRADE_RISK_STOP_MOVED_TAIL_KO.format(added="224,000원")
        assert line(r, "total_risk").detail_ko.endswith(
            f"{moved}) · {coach.PRETRADE_ALREADY_OUT_BETTER_KO}"
        )
        assert r.status == "over"

    def test_with_no_current_total(self):
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW)
        r = self.check(aaa, 880_000, basis, 1_120_000, 15, None)
        assert r.total_risk_after_pct is None and r.buy_risk_krw is None
        assert trio(r, "total_risk") == ("unknown", "unknown", "unknown")
        total = line(r, "total_risk")
        assert total.detail_ko == (
            coach.PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=1)
            + ". "
            + coach.PRETRADE_RISK_UNKNOWN_KO
            + " · "
            + coach.PRETRADE_RISK_NOT_COUNTED_KO
        )
        self.assert_below_line(r, "112,000원", "119,000원")

    @pytest.mark.parametrize(
        "avg,high,cut,trail,stop_won,name,code",
        [
            # 100 × 0.85 = 85 over 100 × 0.80 = 80: the average-cost stop, 85 × 1,400
            (100.0, 100.0, 15, 20, "119,000원", "평균단가 기준", "avg_cost"),
            # 100 × 0.85 = 85 under 120 × 0.80 = 96: the recent-high stop, 96 × 1,400
            (100.0, 120.0, 15, 20, "134,400원", "최근 고점 기준", "trailing"),
            # 90 × 0.90 = 81 = 108 × 0.75: a tie is the average cost, 81 × 1,400
            (90.0, 108.0, 10, 25, "113,400원", "평균단가 기준", "avg_cost"),
        ],
        ids=["average_cost", "recent_high", "tie"],
    )
    def test_the_line_names_the_stop_that_is_the_higher_one(
        self, avg, high, cut, trail, stop_won, name, code
    ):
        # 10 units at price 80, in a loss and under the higher stop each time. Ten more units
        # at 80 leave it there: after-averages 90, 90, 85 → 76.5 each, against the recent-high
        # stops 80, 96, 81 that no buy moves.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, avg, 80.0, high, trail=trail, fx=USD_KRW)
        r = self.check(aaa, 880_000, basis, 1_120_000, cut, 3.0)
        assert r.below_stop_before is True and r.buy_risk_krw is None
        self.assert_below_line(r, "112,000원", stop_won, basis=name)
        assert f"손절선 {stop_won}, {name}" in line(r, "below_stop").detail_ko
        # The rule check, the second witness, picks the same one.
        bars = pd.DataFrame({"date": [date(2026, 3, 2), date(2026, 3, 3)], "close": [high, 80.0]})
        rules = RuleSettings(cut_loss_pct=cut, trailing_drop_pct=trail)
        position = PositionView("AAA", "stock", 10, avg, 80.0, 10.0)
        rule = evaluate(position, bars, rules, LimitState())
        assert rule.below_stop is True and rule.stop_basis == code


class TestNewSymbolIsAnUpperBound:
    """(e) DDD is not held: buy × cut, whatever its recent high, and never below what the rule
    check shows for the new position. Buy 1,400,000 won at 100 USD × 1,400 = 10 units with an
    average of 100; c = 15, t = 20."""

    HOLDINGS = (holding("BBB", value=1_000_000),)

    def test_buy_times_cut_and_no_stop_prices(self):
        r = held_buy(self.HOLDINGS, "DDD", "stock", "USD", 1_400_000, 15, 0.0)
        assert r.is_new_symbol and r.buy_risk_basis == "new_lot"
        assert r.below_stop_before is False
        assert r.buy_risk_krw == pytest.approx(210_000.0)  # 1,400,000 × 15%
        assert r.stop_price_before is None and r.stop_price_after is None
        assert r.total_risk_after_pct == pytest.approx(210_000 / 2_400_000 * 100)  # 8.75%

    @pytest.mark.parametrize(
        "high,rule_risk_usd",
        [
            (100.0, 150.0),  # stops 85 and 80: 85 binds → 15 × 10 = 150 USD = 210,000 won
            (110.0, 120.0),  # stops 85 and 88: 88 binds → 12 × 10 = 120 USD = 168,000 won
            (130.0, 0.0),  # trailing stop 104 above the price: the rule check counts 0
        ],
    )
    def test_the_rule_check_after_the_buy_is_at_most_that(self, high, rule_risk_usd):
        got = rule_check_risk("DDD", "stock", 10, 100.0, 100.0, high, 15, 20)
        assert got == pytest.approx(rule_risk_usd, abs=1e-9)
        r = held_buy(self.HOLDINGS, "DDD", "stock", "USD", 1_400_000, 15, 0.0)
        assert got * USD_KRW <= r.buy_risk_krw + 1e-6


# --- 15. "이 종목을 지금 알기": price_facts -----------------------------------------------------

FACTS_DAY = date(2026, 10, 16)  # a Friday; the one-year window is (2025-10-16, 2026-10-16]


def session_rows(values, end: date = FACTS_DAY) -> list[tuple[date, float]]:
    """One row per weekday (a stock's sessions, holidays ignored), the last on `end`."""
    days = pd.bdate_range(end=end, periods=len(values))
    return [(d.date(), float(v)) for d, v in zip(days, values, strict=True)]


def calendar_rows(values, end: date = FACTS_DAY) -> list[tuple[date, float]]:
    """One row per calendar day (a coin), the last on `end`."""
    n = len(values)
    return [(end - timedelta(days=n - 1 - i), float(v)) for i, v in enumerate(values)]


# 262 sessions from Thu 2025-10-16 to Fri 2026-10-16. Row 0 is the window's start date and so
# outside the window (rows dated after today − 365 days count): the window is rows 1..261.
#   row 0: 500 (outside: must not be the high)  rows 1..59: 100   row 60: 160 (the high)
#   rows 61..119: 120   row 120: 88 (the trough)  rows 121..240: 110   row 241: 100
#   rows 242..260: 105  row 261 (today): 120
YEAR_VALUES = (
    [500.0] + [100.0] * 59 + [160.0] + [120.0] * 59 + [88.0] + [110.0] * 120 + [100.0]
) + ([105.0] * 19 + [120.0])


class TestPriceFactsOnAYearOfSessions:
    def rows(self):
        rows = session_rows(YEAR_VALUES)
        assert len(rows) == 262 and rows[0][0] == date(2025, 10, 16)
        assert rows[1][0] == date(2025, 10, 17) and rows[-1][0] == FACTS_DAY
        return rows

    def test_every_figure_by_hand(self):
        rows = self.rows()
        f = price_facts(rows, 1_000_000, today=FACTS_DAY)
        assert f.usable and f.reason_ko is None
        assert f.rows == 261 and f.full_year is True and f.change_rows == 20
        assert (f.first_date, f.as_of) == (date(2025, 10, 17), FACTS_DAY)
        assert f.last_close_krw == 120.0
        # 20 rows back from row 261 is row 241 (100): 120/100 − 1 = +20% > 15% → flagged
        assert f.change_pct == pytest.approx(20.0, abs=1e-9)
        assert f.chasing is True and f.chasing_threshold_pct == 15.0
        # the high of the window is 160 (row 60), not the 500 of row 0: 1 − 120/160 = 25%
        assert (f.high_52w_krw, f.high_52w_date) == (160.0, rows[60][0])
        assert f.below_high_pct == pytest.approx(25.0, abs=1e-9)
        # running high 160, lowest later close 88: 1 − 88/160 = 45%
        assert f.worst_drop_pct == pytest.approx(45.0, abs=1e-9)
        assert (f.worst_drop_peak_date, f.worst_drop_trough_date) == (rows[60][0], rows[120][0])
        assert f.worst_value_krw == pytest.approx(550_000.0, abs=1e-6)  # 1,000,000 × 0.55
        change, high, drop, term = f.sentences_ko
        assert "20거래일" in change and "20.0%" in change and "올랐어요" in change
        assert "지난 1년" in high and "25.0%" in high
        assert "100만원" in drop and "55만원" in drop and "45.0%" in drop
        # the term line names the rule (20 days, 15%) and does not repeat the 20.0%
        assert "급등 뒤 매수" in term and "15%" in term and "20.0%" not in term
        assert f.caveats_ko == (coach.PRICE_FACTS_CAVEAT_KO,)

    def test_without_the_row_on_the_window_start_it_is_not_a_full_year(self):
        rows = self.rows()[1:]  # first row 2025-10-17, after today − 365
        f = price_facts(rows, 1_000_000, today=FACTS_DAY)
        assert f.rows == 261 and f.full_year is False
        assert f.worst_drop_pct == pytest.approx(45.0) and f.high_52w_krw == 160.0
        assert all("지난 1년" not in s for s in f.sentences_ko)
        assert "2025-10-17" in f.caveats_ko[0] and f.caveats_ko[-1] == coach.PRICE_FACTS_CAVEAT_KO

    @pytest.mark.parametrize("amount,left", [(1_000_000, 550_000.0), (3_000_000, 1_650_000.0)])
    def test_the_worst_value_scales_with_the_amount(self, amount, left):
        f = price_facts(self.rows(), amount, today=FACTS_DAY)
        assert f.worst_value_krw == pytest.approx(left, abs=1e-6)


class TestPriceFactsChasingBoundary:
    """`chasing` is True only when the 20-row change is strictly above 15% (the coach's habit
    check flags "more than", so exactly +15% is not flagged)."""

    @pytest.mark.parametrize(
        "last,flag",
        [(114.99, False), (115.0, False), (115.01, True)],
    )
    def test_around_15_percent(self, last, flag):
        f = price_facts(session_rows([100.0] * 30 + [last]), 1_000_000, today=FACTS_DAY)
        # 20 rows back is 100: the change is last − 100 percent
        assert f.change_pct == pytest.approx(last - 100.0, abs=1e-9)
        assert f.chasing is flag
        assert len(f.sentences_ko) == (4 if flag else 3)
        assert f"{last - 100:.1f}%" in f.sentences_ko[0]

    def test_the_card_shows_the_number_it_flags(self):
        # One window for the change line and the flag: whatever the 20-row change, the flag
        # is exactly "change > 15". 21 rows back (95) no longer enters at all.
        values = [95.0] * 11 + [100.0] * 20 + [114.0]
        f = price_facts(session_rows(values), 1_000_000, today=FACTS_DAY)
        assert f.change_pct == pytest.approx(14.0, abs=1e-9)
        assert f.chasing is False and "14.0%" in f.sentences_ko[0]

    def test_a_flat_change_and_a_fall_read_as_such(self):
        flat = price_facts(session_rows([100.0] * 20 + [100.04]), 1_000_000, today=FACTS_DAY)
        assert flat.change_pct == pytest.approx(0.04, abs=1e-9)  # under 0.05: "거의 그대로"
        assert "거의 그대로" in flat.sentences_ko[0] and "%" not in flat.sentences_ko[0]
        down = price_facts(session_rows([100.0] * 20 + [80.0]), 1_000_000, today=FACTS_DAY)
        assert down.change_pct == pytest.approx(-20.0) and down.chasing is False
        assert "20.0%" in down.sentences_ko[0] and "내렸어요" in down.sentences_ko[0]


class TestPriceFactsTradeCurrencyBasis:
    """With `closes_trade` the change, the flag and the distance from the high are of the
    trade-currency closes (the habit check's series); the won closes give only the amounts
    (last close, the high's won close, the worst drop and what the typed amount became)."""

    def test_a_14_percent_dollar_rise_with_a_1_5_percent_rate_rise(self):
        # USD: 100 for 20 sessions, then 114 → +14.0% over 20 closes (not above 15%).
        # Rate: 1,400 for 20 sessions, then 1,421 (+1.5%). Won: 140,000 then 114 × 1,421 =
        # 161,994 → 1.14 × 1.015 − 1 = +15.71% in won, which alone would be flagged.
        usd = session_rows([100.0] * 20 + [114.0])
        won = session_rows([140_000.0] * 20 + [161_994.0])
        assert 114 * 1_421 == 161_994
        f = price_facts(won, 1_000_000, today=FACTS_DAY, closes_trade=usd)
        assert f.price_basis == "trade"
        assert f.change_pct == pytest.approx(14.0, abs=1e-9) and f.chasing is False
        assert len(f.sentences_ko) == 3 and "14.0%" in f.sentences_ko[0]
        assert f.last_close_krw == 161_994.0 and f.high_52w_krw == 161_994.0
        assert f.below_high_pct == 0.0 and f.high_52w_date == FACTS_DAY
        assert coach.PRICE_FACTS_BASIS_KO in f.caveats_ko
        assert f.caveats_ko[-1] == coach.PRICE_FACTS_CAVEAT_KO
        won_only = price_facts(won, 1_000_000, today=FACTS_DAY)
        assert won_only.price_basis == "krw"
        assert won_only.change_pct == pytest.approx((1.14 * 1.015 - 1) * 100, abs=1e-9)
        assert won_only.change_pct == pytest.approx(15.71, abs=1e-9)
        assert won_only.chasing is True and len(won_only.sentences_ko) == 4
        assert coach.PRICE_FACTS_BASIS_KO not in won_only.caveats_ko

    def test_the_high_from_dollars_and_the_drop_from_won(self):
        # USD: 100 for 20 sessions, then 95. Rate: 1,400, except 1,330 on session 10 and
        # 1,470 on the last. Won: 140,000 (133,000 on session 10), last 95 × 1,470 = 139,650.
        # Dollars: change 95/100 − 1 = −5%, 5% below the high 100 (first on session 0).
        # Won: the deepest fall 140,000 → 133,000 = 5%, so 1,000,000 → 950,000; the last won
        # close is only 0.25% under 140,000, but the card's "below the high" is the dollar 5%.
        usd_values = [100.0] * 20 + [95.0]
        rate = [1_400.0] * 21
        rate[10], rate[20] = 1_330.0, 1_470.0
        won_values = [u * x for u, x in zip(usd_values, rate, strict=True)]
        assert won_values[10] == 133_000.0 and won_values[20] == 139_650.0
        usd, won = session_rows(usd_values), session_rows(won_values)
        f = price_facts(won, 1_000_000, today=FACTS_DAY, closes_trade=usd)
        assert f.change_pct == pytest.approx(-5.0, abs=1e-9) and f.chasing is False
        assert f.below_high_pct == pytest.approx(5.0, abs=1e-9)
        assert f.high_52w_date == usd[0][0] and f.high_52w_krw == 140_000.0
        assert f.last_close_krw == 139_650.0
        assert f.worst_drop_pct == pytest.approx(5.0, abs=1e-9)
        assert f.worst_drop_trough_date == won[10][0]
        assert f.worst_value_krw == pytest.approx(950_000.0, abs=1e-6)


class TestPriceFactsRowsNeeded:
    """lookback + 1 = 21 rows in the window, for stocks and coins alike."""

    @pytest.mark.parametrize("rows_of", [session_rows, calendar_rows])
    def test_21_rows_are_needed(self, rows_of):
        short = price_facts(rows_of([100.0] * 20), 1_000_000, today=FACTS_DAY)
        assert short.usable is False and short.rows == 20 and short.change_rows == 20
        assert short.change_pct is None and short.worst_value_krw is None
        assert short.chasing is False and short.sentences_ko == ()
        assert "20" in short.reason_ko and "21" in short.reason_ko
        ok = price_facts(rows_of([100.0] * 20 + [120.0]), 1_000_000, today=FACTS_DAY)
        assert ok.usable and ok.change_pct == pytest.approx(20.0) and ok.chasing is True

    def test_a_coin_year_on_the_same_20_rows(self):
        # 400 calendar days at 1,000, except 800 twenty rows (days) before today. The window
        # is the last 365 days. Change (20 rows back = 800): 1,000/800 − 1 = +25% → flagged.
        # Worst drop 1,000 → 800 = 20%, so 1,000,000 → 800,000.
        values = [1_000.0] * 400
        values[-21] = 800.0
        f = price_facts(calendar_rows(values), 1_000_000, today=FACTS_DAY)
        assert f.rows == 365 and f.full_year is True
        assert f.first_date == FACTS_DAY - timedelta(days=364)
        assert f.change_pct == pytest.approx(25.0, abs=1e-9) and f.chasing is True
        assert f.worst_drop_pct == pytest.approx(20.0, abs=1e-9)
        # The high of 1,000 was reached on every day before the dip; the module dates the
        # peak on the first of them (the window's first day), not the day before the dip.
        # The docstring does not say which; see the report.
        assert f.worst_drop_peak_date == FACTS_DAY - timedelta(days=364)
        assert f.worst_drop_trough_date == FACTS_DAY - timedelta(days=20)
        assert f.worst_value_krw == pytest.approx(800_000.0, abs=1e-6)
        assert f.high_52w_krw == 1_000.0 and f.below_high_pct == 0.0
        # The same dip ten days earlier (30 rows back) is outside the 20-row change: 0%,
        # though the year's drop is the same 20%.
        values = [1_000.0] * 400
        values[-31] = 800.0
        g = price_facts(calendar_rows(values), 1_000_000, today=FACTS_DAY)
        assert g.change_pct == 0.0 and g.chasing is False
        assert g.worst_drop_pct == pytest.approx(20.0, abs=1e-9)


# --- 16. the three presets of "내 기준" --------------------------------------------------------

# The shipped defaults, copied by hand from app/config.py (AM_RISK_*, AM_COACH_*,
# AM_STRATEGY_BUDGET_*, AM_RULES_*), not read from the module.
SHIPPED_POLICY = {
    "drawdown_tolerance_pct": 20.0,
    "max_position_weight_pct": 20.0,
    "max_crypto_weight_pct": 30.0,
    "max_total_risk_pct": 8.0,
    "rebalance_band_pt": 5.0,
    "target_crypto_pct": 20.0,
}
SHIPPED_RULES = {
    "cut_loss_pct": 15.0,
    "trailing_drop_pct": 20.0,
    "add_step_pct": 5.0,
    "add_max_steps": 2,
    "max_risk_pct": 2.0,
    "crypto_cut_loss_pct": 25.0,
    "crypto_trailing_drop_pct": 30.0,
    "crypto_add_step_pct": 8.0,
}


@pytest.fixture
def shipped(monkeypatch) -> Settings:
    """Settings with the shipped defaults only: no backend/.env, no AM_ variables."""
    for key in list(os.environ):
        if key.upper().startswith("AM_"):
            monkeypatch.delenv(key)
    get_settings.cache_clear()
    yield Settings(_env_file=None)
    get_settings.cache_clear()


class TestPresets:
    def test_normal_is_the_shipped_defaults(self, shipped):
        normal = coach.PRESETS["normal"]
        for name, value in {**SHIPPED_POLICY, **SHIPPED_RULES}.items():
            assert getattr(normal, name) == value, name
        assert coach.resolved_preset("normal", shipped) == normal
        policy = coach.preset_policy("normal", shipped)
        assert policy == Policy.from_config(shipped) == Policy()  # 80/20/0 and the caps
        rules = coach.preset_rule_settings("normal", shipped)
        assert rules == RuleSettings.from_config(shipped) == RuleSettings()
        assert coach.DEFAULT_PRESET == "normal"

    @pytest.mark.parametrize("name", ["careful", "normal", "bold"])
    def test_every_preset_builds_a_valid_policy_and_rule_settings(self, shipped, name):
        p = coach.PRESETS[name]
        # Built directly from the preset's numbers: the constructors validate.
        Policy(
            **{f: getattr(p, f) for f in coach.PRESET_POLICY_FIELDS},
            target_stock_pct=100 - p.target_crypto_pct,
            target_crypto_pct=p.target_crypto_pct,
            target_cash_pct=0,
        )
        rules = RuleSettings(
            **{f: getattr(p, f) for f in coach.PRESET_RULE_FIELDS},
            crypto=AssetClassRule(
                p.crypto_cut_loss_pct, p.crypto_trailing_drop_pct, p.crypto_add_step_pct
            ),
        )
        # careful 5×1 ≤ 10 and 8×1 ≤ 20; normal 5×2 ≤ 15 and 8×2 ≤ 25; bold 8×3 ≤ 25 and
        # 10×3 ≤ 35: no buy-more step below the stop line.
        assert rules.validate_notes() == ()
        assert p.target_crypto_pct <= p.max_crypto_weight_pct
        assert p.max_position_weight_pct <= 20.0  # never above AM_RISK_MAX_POSITION_WEIGHT
        coach.preset_policy(name, shipped)
        coach.preset_rule_settings(name, shipped)

    @pytest.mark.parametrize(
        "cash,name,crypto,stock",
        [
            # What cash leaves, shared as the preset shares 100 (D-042 13): coins 10%, 20%, 30%
            # of it, to one decimal; stocks the rest. Without a cash target the old numbers.
            (0.0, "careful", 10.0, 90.0),
            (0.0, "normal", 20.0, 80.0),
            (0.0, "bold", 30.0, 70.0),
            (25.0, "careful", 7.5, 67.5),  # 75 × 0.1
            (25.0, "normal", 15.0, 60.0),  # 75 × 0.2
            (25.0, "bold", 22.5, 52.5),  # 75 × 0.3
            (33.3, "normal", 13.3, 53.4),  # 66.7 × 0.2 = 13.34
            (80.0, "careful", 2.0, 18.0),  # 20 × 0.1
            (80.0, "normal", 4.0, 16.0),  # 20 × 0.2
            (80.0, "bold", 6.0, 14.0),  # 20 × 0.3
            (95.0, "careful", 0.5, 4.5),  # 5 × 0.1
            (95.0, "bold", 1.5, 3.5),  # 5 × 0.3
            (100.0, "bold", 0.0, 0.0),  # all cash: the one target that leaves nothing
        ],
    )
    def test_preset_policy_keeps_goal_contribution_and_cash(
        self, shipped, cash, name, crypto, stock
    ):
        current = Policy(
            goal_krw=50_000_000,
            goal_date=date(2030, 1, 1),
            monthly_contribution_krw=300_000,
            target_stock_pct=100 - cash - min(cash, 100 - cash, 5.0),
            target_crypto_pct=min(cash, 100 - cash, 5.0),
            target_cash_pct=cash,
            drawdown_tolerance_pct=12.0,
            max_total_risk_pct=3.0,
        )
        got = coach.preset_policy(name, shipped, current)
        assert (got.goal_krw, got.goal_date) == (50_000_000, date(2030, 1, 1))
        assert got.monthly_contribution_krw == 300_000
        assert got.target_cash_pct == cash
        assert got.target_crypto_pct == pytest.approx(crypto)
        assert got.target_stock_pct == pytest.approx(stock)
        p = coach.PRESETS[name]
        for f in coach.PRESET_POLICY_FIELDS:
            assert getattr(got, f) == getattr(p, f), f

    @pytest.mark.parametrize("name,share", [("careful", 0.1), ("normal", 0.2), ("bold", 0.3)])
    def test_no_cash_target_under_100_makes_a_class_target_of_zero(self, shipped, name, share):
        # A class target of 0% is read as "not wanted" and sells the class, so a preset may not
        # write one the user did not (ISSUE-139).
        for cash in [*(t / 10 for t in range(0, 1000, 3)), 99.9, 99.95, 99.99]:
            rest = 100 - cash
            now = Policy(target_stock_pct=rest, target_crypto_pct=0, target_cash_pct=cash)
            got = coach.preset_policy(name, shipped, now)
            assert got.target_cash_pct == cash
            assert got.target_stock_pct > 0 and got.target_crypto_pct > 0, (cash, got)
            assert got.target_crypto_pct == pytest.approx(rest * share, abs=0.05 + 1e-9), cash
            assert got.target_stock_pct == pytest.approx(rest - got.target_crypto_pct), cash

    @pytest.mark.parametrize("name", ["careful", "normal", "bold"])
    def test_matching_preset_round_trips(self, shipped, name):
        policy = coach.preset_policy(name, shipped)
        rules = coach.preset_rule_settings(name, shipped)
        assert coach.matching_preset(policy, rules, shipped) == name
        # fields a preset does not set keep the match
        own = dataclasses.replace(policy, goal_krw=10_000_000, monthly_contribution_krw=1)
        assert coach.matching_preset(own, dataclasses.replace(rules, ma_long=90), shipped) == name
        # one preset number changed by hand is no preset any more
        coin = dataclasses.replace(rules.crypto, cut_loss_pct=rules.crypto.cut_loss_pct + 1)
        hand = dataclasses.replace(rules, crypto=coin)
        assert coach.matching_preset(policy, hand, shipped) is None
        band = dataclasses.replace(policy, rebalance_band_pt=policy.rebalance_band_pt + 1)
        assert coach.matching_preset(band, rules, shipped) is None

    def test_a_policy_of_one_preset_with_the_rules_of_another_matches_none(self, shipped):
        policy = coach.preset_policy("careful", shipped)
        rules = coach.preset_rule_settings("bold", shipped)
        assert coach.matching_preset(policy, rules, shipped) is None
        assert coach.matching_preset(Policy.from_config(shipped), RuleSettings(), shipped) == (
            "normal"
        )


class TestPretradeClassLineNearerButStillOutside:
    """A class line that is outside its band before the buy and is brought nearer its target
    but stays outside is "over" after the buy (no "warn": "기준 가까움" reads as inside), with
    effect "better". It counts as outside already and does not raise `status_from_buy`.

    Book AAA 600,000 + BBB 200,000 (stocks) + CCC 200,000 (coin), cash 250,000 recorded:
    equity 1,250,000; stock 64%, crypto 16%, cash 20%. Targets 62/26/12, band ±5:
    stock +2 (inside), crypto −10 (outside), cash +8 (outside). Buy CCC 43,750 from cash
    (3.5% of the equity, which does not change):
    - crypto 243,750/1,250,000 = 19.5% → −6.5: nearer than −10, still outside → "over"
    - cash 206,250/1,250,000 = 16.5% → +4.5: back inside → "ok" (was "over", better)
    - stock 800,000/1,250,000 = 64% → +2: inside, same
    - CCC under a 30% cap: 16% → 19.5% ≤ 27% (90% of 30) → "ok", worse
    - coins as a whole 16% → 19.5% against 30% → "ok", worse
    - stop lines (5% × 1,000,000 + 43,750 × 10%) / 1,043,750 = 54,375/1,043,750 = 5.2096%
      against 8% (warn above 7.2%) → "ok", worse
    - cash 250,000 covers 43,750 → "ok", same."""

    POLICY = dataclasses.replace(
        PRE_POLICY, target_stock_pct=62, target_crypto_pct=26, target_cash_pct=12
    )

    def test_nearer_but_outside_is_over_and_better_and_counts_as_outside_already(self):
        r = pretrade(book(), 250_000, "CCC", 43_750, cap=30.0, cut=10, risk=5, policy=self.POLICY)
        assert_class(r, "stock", 64.0, 64.0, 62.0, 2.0, True)
        assert_class(r, "crypto", 16.0, 19.5, 26.0, -6.5, False)
        assert_class(r, "cash", 20.0, 16.5, 12.0, 4.5, True)
        assert r.weight_before_pct == pytest.approx(16.0)
        assert r.weight_after_pct == pytest.approx(19.5)
        assert r.crypto_after_pct == pytest.approx(19.5)
        assert r.total_risk_after_pct == pytest.approx(54_375 / 1_043_750 * 100, abs=1e-9)
        assert [(c.code, c.subject, c.status, c.status_before, c.effect) for c in r.checks] == [
            ("position_cap", "CCC", "ok", "ok", "worse"),
            ("crypto_cap", "crypto", "ok", "ok", "worse"),
            ("class_drift", "stock", "ok", "ok", "same"),
            ("class_drift", "crypto", "over", "over", "better"),  # −10 → −6.5, still out
            ("class_drift", "cash", "ok", "over", "better"),  # +8 → +4.5, back inside
            ("total_risk", None, "ok", "ok", "worse"),
            ("cash", None, "ok", "ok", "same"),
        ]
        # The state after the buy is outside on the coin line, so the answer is "over"
        # (it was "warn" under the old rule) ...
        assert r.status == "over"
        assert coach.PRETRADE_STATUS_LABELS_KO[status_of(r, "class_drift", "crypto")] == (
            "기준 넘음"
        )
        # ... but the buy makes nothing worse that ends warn or over, and the coin line was
        # outside before it: it is the one line outside already.
        assert r.status_from_buy == "ok"
        assert r.already_outside == 1
        crypto = line(r, "class_drift", "crypto")
        # The two weights side by side (ISSUE-100): 26.0 − 19.5 = 6.5.
        assert "지금 16.0%, 사면 19.5%로 목표 26.0%보다 적어요" in crypto.detail_ko
        assert coach.drift_pt_ko(-6.5, 26.0) in crypto.detail_ko
        assert crypto.detail_ko.endswith(coach.PRETRADE_ALREADY_OUT_BETTER_KO)
        assert coach.pretrade_effect_label_ko("class_drift", crypto.effect) == (
            "이 매수로 목표 비중에 가까워져요"
        )
        # the cash class line ends inside: its words, and no origin tail
        cash_class = line(r, "class_drift", "cash")
        assert "16.5%로 목표 12.0%보다 많아요" in cash_class.detail_ko
        assert not any(tail in cash_class.detail_ko for tail in ORIGIN_TAILS)


# --- 17. class line words at the band's edge (ISSUE-082) ------------------------------------------

# How a reader takes a class line (ISSUE-100: two weights side by side, no "%포인트"): the
# difference between the weight after "사면" and the target, against the band in "목표와
# B%까지 차이는 기준 안이에요" ("목표와 같아야 기준 안이에요" is B = 0). "같아요"/"거의 같아요"
# read as inside; a printed difference reads inside when it is ≤ B; "B% 넘게" and "조금
# 많아요/적어요" (only printed with B = 0) read as outside.
_DRIFT_WORDS = re.compile(
    r"사면 (?:(?P<now>[\d.]+)%로 )?목표 (?P<t>[\d.]+)%(?:와 (?P<same>거의 )?같아요|보다 "
    r"(?:(?P<n>[\d.]+)% (?P<more>넘게) |(?P<little>조금) )?(?:많아요|적어요))\. 목표와 "
    r"(?:(?P<band>[\d.]+)%까지 차이는|같아야) 기준 안이에요"
)


def reads_inside(detail: str) -> bool:
    m = _DRIFT_WORDS.search(detail)
    assert m is not None, detail
    band = float(m["band"]) if m["band"] is not None else 0.0
    if m["more"]:
        assert float(m["n"]) == band, detail
        return False
    if m["little"]:
        assert band == 0.0, detail
        return False
    if m["now"] is None:
        assert m["same"] is not None or "와 같아요" in detail, detail
        return True  # 같아요 / 거의 같아요
    return float(abs(Decimal(m["now"]) - Decimal(m["t"]))) <= band


class TestPretradeClassWordsAtTheBandEdge:
    """The class line's words must read the way its chip does (ISSUE-082): "ok" inside the
    band, "over" outside, "같아요" only when the weight is on the target. Cash is recorded
    and covers every buy, so the equity E does not move and each weight is value / E.

    Band 0: AAA 790,000 + CCC 200,000 + cash 10,000 (E = 1,000,000), targets 79/20/1 met
    exactly. AAA 100 from cash → stock 790,100/E = 79.01% (+0.01), cash 9,900/E = 0.99%
    (−0.01): both outside ±0 → "over", made so by the buy; the coin line stays 20.0 = 20.

    Band 10: AAA 600,000 + CCC 200,000 + cash 200,000, targets 60/20/20 met exactly. AAA x
    from cash → stock (600,000 + x)/E and cash (200,000 − x)/E, both x/10,000 points off:
    x = 100,000 → ±10 exactly (inside), 100,400 → ±10.04, 100,040 → ±10.004 (outside)."""

    BAND0 = dataclasses.replace(
        PRE_POLICY,
        rebalance_band_pt=0,
        target_stock_pct=79,
        target_crypto_pct=20,
        target_cash_pct=1,
    )
    BAND10 = dataclasses.replace(
        PRE_POLICY,
        rebalance_band_pt=10,
        target_stock_pct=60,
        target_crypto_pct=20,
        target_cash_pct=20,
    )

    def band10(self, buy: float):
        holdings = book(600_000, None, 200_000)
        return pretrade(holdings, 200_000, "AAA", buy, cap=100, policy=self.BAND10)

    def triples(self, r) -> list:
        drift = [c for c in r.checks if c.code == "class_drift"]
        return [(c.subject, c.status, c.status_before, c.effect) for c in drift]

    def assert_reads_as_chip(self, r) -> None:
        for c in r.checks:
            if c.code == "class_drift":
                assert reads_inside(c.detail_ko) is (c.status == "ok"), c.detail_ko

    def test_band_0_and_a_hundredth_of_a_point_is_over_and_not_the_same(self):
        r = pretrade(book(790_000, None, 200_000), 10_000, "AAA", 100, cap=100, policy=self.BAND0)
        assert r.equity_before_krw == 1_000_000 and r.equity_after_krw == 1_000_000
        assert_class(r, "stock", 79.0, 79.01, 79.0, 0.01, False)
        assert_class(r, "cash", 1.0, 0.99, 1.0, -0.01, False)
        assert_class(r, "crypto", 20.0, 20.0, 20.0, 0.0, True)
        assert self.triples(r) == [
            ("stock", "over", "ok", "worse"),
            ("crypto", "ok", "ok", "same"),
            ("cash", "over", "ok", "worse"),
        ]
        stock, cash = line(r, "class_drift", "stock"), line(r, "class_drift", "cash")
        assert stock.detail_ko == (
            "주식은 지금 79.0%, 사면 79.01%로 목표 79.0%보다 많아요. 목표와 같아야 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        assert cash.detail_ko == (
            "현금은 지금 1.0%, 사면 0.99%로 목표 1.0%보다 적어요. 목표와 같아야 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        assert "와 같아요" not in stock.detail_ko and "와 같아요" not in cash.detail_ko
        assert line(r, "class_drift", "crypto").detail_ko == (
            "코인은 지금 20.0%, 사면 목표 20.0%와 같아요. 목표와 같아야 기준 안이에요"
        )
        assert coach.PRETRADE_STATUS_LABELS_KO[stock.status] == "기준 넘음"
        self.assert_reads_as_chip(r)

    def test_band_10_and_10_04_points_reads_10_04(self):
        r = self.band10(100_400)
        assert_class(r, "stock", 60.0, 70.04, 60.0, 10.04, False)
        assert_class(r, "cash", 20.0, 9.96, 20.0, -10.04, False)
        assert self.triples(r) == [
            ("stock", "over", "ok", "worse"),
            ("crypto", "ok", "ok", "same"),
            ("cash", "over", "ok", "worse"),
        ]
        assert line(r, "class_drift", "stock").detail_ko == (
            "주식은 지금 60.0%, 사면 70.04%로 목표 60.0%보다 많아요. "
            "목표와 10%까지 차이는 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        assert line(r, "class_drift", "cash").detail_ko == (
            "현금은 지금 20.0%, 사면 9.96%로 목표 20.0%보다 적어요. "
            "목표와 10%까지 차이는 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        self.assert_reads_as_chip(r)

    def test_band_10_and_10_004_points_reads_as_more_than_10(self):
        # 10.004 rounds to "10.0" and "10.00", neither above the band: the words say "넘게".
        r = self.band10(100_040)
        assert_class(r, "stock", 60.0, 70.004, 60.0, 10.004, False)
        assert self.triples(r) == [
            ("stock", "over", "ok", "worse"),
            ("crypto", "ok", "ok", "same"),
            ("cash", "over", "ok", "worse"),
        ]
        assert line(r, "class_drift", "stock").detail_ko == (
            "주식은 지금 60.0%, 사면 목표 60.0%보다 10% 넘게 많아요. "
            "목표와 10%까지 차이는 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        assert line(r, "class_drift", "cash").detail_ko == (
            "현금은 지금 20.0%, 사면 목표 20.0%보다 10% 넘게 적어요. "
            "목표와 10%까지 차이는 기준 안이에요"
            f" · {coach.PRETRADE_PUSHED_OUT_KO}"
        )
        self.assert_reads_as_chip(r)

    def test_band_10_and_exactly_10_points_is_inside_with_no_tail(self):
        r = self.band10(100_000)
        assert_class(r, "stock", 60.0, 70.0, 60.0, 10.0, True)
        assert_class(r, "cash", 20.0, 10.0, 20.0, -10.0, True)
        assert self.triples(r) == [
            ("stock", "ok", "ok", "worse"),
            ("crypto", "ok", "ok", "same"),
            ("cash", "ok", "ok", "worse"),
        ]
        assert line(r, "class_drift", "stock").detail_ko == (
            "주식은 지금 60.0%, 사면 70.0%로 목표 60.0%보다 많아요. "
            "목표와 10%까지 차이는 기준 안이에요"
        )
        assert line(r, "class_drift", "cash").detail_ko == (
            "현금은 지금 20.0%, 사면 10.0%로 목표 20.0%보다 적어요. "
            "목표와 10%까지 차이는 기준 안이에요"
        )
        self.assert_reads_as_chip(r)


# ISSUE-088: bands with seven or more decimals. The rules below were written before reading
# the engine (evaluation-engineer, scratch eval-fix6/RULES.txt) and judge the words by reading
# the printed numbers back; no expected sentence is copied from the engine.
#   b = actual band, d = |drift|, B = the number in band_pt_ko(b), X = the number in the words,
#   u_B / u_X = one unit in the last printed decimal of B / X.
#   R0  |B − b| < u_B                       (the band text does not contradict the band)
#   (ISSUE-100: X is now the difference of the two printed weights, or the "X% 넘게" number)
#   R1  over, "…로 목표 …보다 많아요": X > B and |X − d| ≤ u_X / 2   (reads outside, rounds d)
#   R2  over, "X% 넘게 …":           B ≤ X ≤ d               ("more than X" is true and outside)
#   R3  inside, "…로 목표 …보다 …":  X ≤ B and |X − d| < u_X  (reads inside, within a unit)
#       "같아요" only when d == 0; "거의 같아요" carries no number.
#   R4  "많아요" when the weight is above the target, "적어요" below.
# ISSUE-100: the words print the weight beside the target ("53.03%로 목표 50.0%보다 많아요");
# X is the difference of the two printed numbers, or the number in "목표 …보다 X% 넘게".
_GAP_WORDS = re.compile(
    r"(?:(?P<now>\d+(?:\.\d+)?)%로 )?목표 (?P<t>\d+(?:\.\d+)?)%(?:와 (?P<same>거의 )?같아요|"
    r"보다 (?:(?P<n>\d+(?:\.\d+)?)% (?P<more>넘게) |(?P<little>조금) )?(?P<dir>많아요|적어요))"
)
_BAND_TEXT = re.compile(r"\d+(?:\.\d+)?")


def _unit(text: str) -> Decimal:
    """One unit in the last printed decimal: "5.032922" → 0.000001, "10" → 1."""
    return Decimal(1).scaleb(-len(text.partition(".")[2]))


def assert_band_words_hold(drift: float, band: float, *, inside: bool) -> str:
    """Check R0–R4 for one gap and return the words (for the failure message only)."""
    b, d = Decimal(band), Decimal(abs(drift))
    band_text = coach.band_pt_ko(band)
    assert _BAND_TEXT.fullmatch(band_text), band_text
    big_b, u_b = Decimal(band_text), _unit(band_text)
    assert abs(big_b - b) < u_b, f"R0: band {band!r} printed ±{band_text}"

    words = coach.drift_pt_ko(drift, 50.0, band, inside=inside)
    m = _GAP_WORDS.search(words)
    assert m is not None, words
    assert "-" not in words, words
    ctx = f"drift {drift!r}, band {band!r} (±{band_text}): {words}"
    if m["dir"] is not None:
        assert m["dir"] == ("많아요" if drift > 0 else "적어요"), f"R4: {ctx}"
    if m["n"] is None and m["now"] is None:
        if m["little"]:
            assert not inside and big_b == 0, f"조금: {ctx}"
        elif m["same"]:
            assert inside, f"거의 같아요 while over: {ctx}"
        else:
            assert inside and d == 0, f"같아요: {ctx}"
        return words
    if m["n"] is not None:
        x, u_x = Decimal(m["n"]), _unit(m["n"])
    else:
        x, u_x = abs(Decimal(m["now"]) - Decimal(m["t"])), _unit(m["now"])
    if not inside and m["more"]:
        assert big_b <= x <= d, f"R2: {ctx}"
    elif not inside:
        assert x > big_b and abs(x - d) <= u_x / 2, f"R1: {ctx}"
    else:
        assert not m["more"], f"넘게 while inside: {ctx}"
        assert x <= big_b and abs(x - d) < u_x, f"R3: {ctx}"
    return words


class TestBandWordsWithManyDecimals:
    """ISSUE-088 hand cases (inputs fixed before reading the engine, RULES.txt A–D), then a
    seeded sweep over 7–10 decimal bands with the gap a hair either side of the band."""

    def test_issue_088_reproduction_over(self):
        # b = 5.032922998279121, d = b + 1e-9: over. Rounding the band text up to 5.032923
        # puts it above d, and "5.032923%포인트 넘게" would claim more than the actual gap.
        b, d = 5.032922998279121, 5.032922999279121
        assert d > b
        assert_band_words_hold(d, b, inside=False)
        assert_band_words_hold(-d, b, inside=False)

    def test_seven_decimal_band_over(self):
        assert_band_words_hold(1.23456781, 1.2345678, inside=False)
        assert_band_words_hold(-1.23456781, 1.2345678, inside=False)

    def test_seven_decimal_band_inside(self):
        assert_band_words_hold(1.23456779, 1.2345678, inside=True)
        assert_band_words_hold(-1.23456779, 1.2345678, inside=True)

    def test_ten_decimal_band_over(self):
        assert_band_words_hold(2.71828182841, 2.7182818284, inside=False)
        assert_band_words_hold(-2.71828182841, 2.7182818284, inside=False)

    def test_ten_decimal_band_inside(self):
        assert_band_words_hold(2.71828182839, 2.7182818284, inside=True)
        assert_band_words_hold(-2.71828182839, 2.7182818284, inside=True)

    def test_band_that_would_round_up_to_the_next_integer(self):
        # b = 9.9999999 printed to six decimals rounds to "10", above d = 9.99999991.
        assert_band_words_hold(9.99999991, 9.9999999, inside=False)
        assert_band_words_hold(9.99999989, 9.9999999, inside=True)

    def test_seeded_sweep_of_long_bands_either_side_of_the_edge(self):
        rng = np.random.default_rng(20261203)
        failures = []
        for _ in range(3000):
            decimals = int(rng.integers(7, 11))
            band = round(float(rng.uniform(0.001, 30.0)), decimals)
            step = float(10.0 ** rng.uniform(-12, -5))
            for gap, inside in ((band + step, False), (max(band - step, 0.0), True)):
                sign = 1.0 if rng.random() < 0.5 else -1.0
                try:
                    assert_band_words_hold(sign * gap, band, inside=inside)
                except AssertionError as exc:
                    failures.append(str(exc).splitlines()[0])
        assert failures == [], f"{len(failures)} of 6000 failed, e.g. {failures[:3]}"


_HANGUL = re.compile(r"[가-힣]")


def assert_input_error(err: BaseException, field: str) -> None:
    """A refusal of what the user typed in: `coach.InputError` naming `field`, worded as one
    Korean sentence ending in "요" that does not show the engine's field name."""
    assert isinstance(err, coach.InputError), repr(err)
    assert err.field == field, (err.field, field)
    assert str(err) == err.message_ko
    assert _HANGUL.search(err.message_ko) and err.message_ko.endswith("요"), err.message_ko
    assert field not in err.message_ko, err.message_ko


class TestPretradeInputBoundariesUnchanged:
    """The InputError switch changed the words of the before-buy refusals, not where they
    start (hand bounds from the HEAD engine, evaluation-engineer): buy ≥ 1 won, stop distance
    in the open interval (0, 100), stop total in [0, 100], cash ≥ 0. Just inside is accepted,
    just outside is refused naming the field. BBB is not held, so no stop basis is involved."""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"buy": 1.0},
            {"cut": 1e-9},
            {"cut": 99.999999},
            {"risk": 0.0},
            {"risk": 100.0},
            {"cash": 0.0},
        ],
    )
    def test_just_inside_is_accepted(self, kwargs):
        cash = kwargs.pop("cash", 250_000.0)
        buy = kwargs.pop("buy", 10_000.0)
        r = pretrade(book(), cash, "BBB", buy, **kwargs)
        assert math.isfinite(r.weight_after_pct)

    @pytest.mark.parametrize(
        "kwargs,field",
        [
            ({"buy": 0.999999}, "buy_krw"),
            ({"cut": 0.0}, "cut_loss_pct"),
            ({"cut": 100.0}, "cut_loss_pct"),
            ({"risk": -1e-9}, "total_risk_pct_equity"),
            ({"risk": 100.000001}, "total_risk_pct_equity"),
            ({"cash": -1e-9}, "cash_krw"),
            ({"buy": True}, "buy_krw"),
        ],
    )
    def test_just_outside_is_refused_naming_the_field(self, kwargs, field):
        cash = kwargs.pop("cash", 250_000.0)
        buy = kwargs.pop("buy", 10_000.0)
        with pytest.raises(coach.InputError) as exc:
            pretrade(book(), cash, "BBB", buy, **kwargs)
        assert_input_error(exc.value, field)


# --- 17. ISSUE-097: no "더 넣을 수 있는 돈" beside a reason to hold back -------------------------
#
# The rule (ISSUE-097, `pretrade_check` docstring): `room_krw`/`room_after_krw` are None and
# `room_withheld` names why when (a) the bought symbol is under its stop line, (b) the
# rebalance of the same policy and book would reduce it, (c) its asset class is above its
# target by more than the band, (d) it is a coin and coins as a whole are above the coin cap.
# Every expectation below is worked from that rule and the room formula of TestPretradeRoom.
# The base book is book() with 250,000 of cash under CALM_POLICY: stock 64 against 65, crypto
# 16 against 15, cash 20 against 20, all inside ±5, coins 16% under the 30% cap; BBB is
# 200,000 of 1,250,000 = 16%, so the symbol cap leaves 0.2 × 1,250,000 − 200,000 = 50,000,
# less than the class ranges (stock 75,000, cash 62,500; ISSUE-112): that is its room.


def withheld_ko(reason: str, asset_class: str) -> str:
    return coach.ROOM_WITHHELD_KO[reason].format(cls=coach.CLASS_LABELS_KO[asset_class])


def assert_withheld(r, reason: str) -> None:
    assert r.room_krw is None and r.room_after_krw is None, reason
    assert r.room_withheld == reason
    sentence = withheld_ko(reason, r.asset_class)
    assert r.room_withheld_ko == sentence
    cap_line = line(r, "position_cap").detail_ko
    assert sentence in cap_line and "남음" not in cap_line, cap_line


class TestRoomWithheld:
    def base(self, symbol: str = "BBB", buy: float = 10_000, **kwargs):
        kwargs.setdefault("policy", CALM_POLICY)
        return pretrade(book(), 250_000, symbol, buy, **kwargs)

    def test_the_base_book_gives_the_room(self):
        r = self.base()
        assert r.room_withheld is None and r.room_withheld_ko is None
        assert r.room_krw == pytest.approx(50_000) and r.room_after_krw == pytest.approx(40_000)
        assert "산 뒤 최대까지 40,000원 남음" in line(r, "position_cap").detail_ko

    def test_under_its_stop_line_by_its_own_basis(self):
        # BBB 1 unit at 200,000 (fx 1), average 250,000, high 250,000, c = 10, t = 20: stops
        # 225,000 and 200,000 → s = 225,000 ≥ p and p < a: under the stop line. The buy of
        # 10,000 is 0.05 unit: a′ = 260,000/1.05 = 247,619.05 → a′·0.9 = 234,000/1.05 =
        # 222,857.14, still above p, so the price stays under it.
        basis = coach.StopBasis(
            quantity=1.0,
            avg_cost=250_000.0,
            price=200_000.0,
            trailing_high=250_000.0,
            trailing_drop_pct=20.0,
            fx_krw=1.0,
        )
        r = self.base(stop_basis=basis, cut=10, risk=5)
        assert r.below_stop_before is True and r.buy_risk_krw is None
        assert r.stop_price_before == pytest.approx(225_000.0)
        assert r.stop_price_after == pytest.approx(234_000 / 1.05)
        assert_withheld(r, "below_stop")
        assert trio(r, "below_stop") == ("over", "over", "worse")
        assert r.status_from_buy == "over"
        # The rest: 5% × 1,000,000 = 50,000 and nothing added, over 1,010,000 = 4.95% < 8:
        # with BBB left out it is "unknown", no value, before and after.
        total = line(r, "total_risk")
        assert (total.status, total.status_before, total.value) == ("unknown", "unknown", None)
        assert r.total_risk_after_pct == pytest.approx(5_000 / 1_010)

    def test_under_its_stop_line_as_the_rule_check_lists_it(self):
        r = self.base(below_stop_symbols={"BBB"})
        assert_withheld(r, "below_stop")

    def test_a_symbol_the_rebalance_would_reduce(self):
        # construct_targets: stock 65 split by value (AAA 600 : BBB 200) → 48.75 and 16.25,
        # CCC 15; AAA capped at 20. Equity 1,250,000, band 5% = 62,500. AAA 250,000 −
        # 600,000 = −350,000 → sell; BBB 203,125 − 200,000 = +3,125 and CCC 187,500 − 200,000
        # = −12,500 are inside the band. So the rebalance reduces AAA only.
        limits = CALM_POLICY.limits(RiskLimits())
        reduce = coach.rebalance_reduces(book(), 250_000, CALM_POLICY, limits)
        assert reduce == frozenset({"AAA"})
        r = self.base("AAA", reduce_symbols=reduce)
        assert_withheld(r, "rebalance_reduce")
        # AAA is above its cap today: that fact stays, 600,000 − 250,000 = 350,000 above it.
        assert "지금도 최대보다 350,000원 많음" in line(r, "position_cap").detail_ko
        # The same list does not touch BBB.
        other = self.base("BBB", reduce_symbols=reduce)
        assert other.room_withheld is None and other.room_krw == pytest.approx(50_000)

    def test_a_stock_class_exactly_on_the_band_is_given_and_past_it_withheld(self):
        # stock 64%: against 59 the drift is exactly 5 (inside), against 58 it is 6. On the
        # edge the room is given, and it is 0 won: 64% × 1,250,000 − 800,000 (ISSUE-112).
        edge = dataclasses.replace(
            PRE_POLICY, target_stock_pct=59, target_crypto_pct=21, target_cash_pct=20
        )
        past = dataclasses.replace(
            PRE_POLICY, target_stock_pct=58, target_crypto_pct=22, target_cash_pct=20
        )
        given = self.base(policy=edge)
        assert given.room_withheld is None and given.room_limit == "class_range"
        assert given.room_krw == pytest.approx(0.0, abs=1e-6)
        assert_withheld(self.base(policy=past), "class_over")

    def test_a_coin_class_exactly_on_the_band_is_given_and_past_it_withheld(self):
        # crypto 16%: against 11 the drift is exactly 5, against 10 it is 6. On the edge the
        # room is 16% × 1,250,000 − 200,000 = 0 won: given, not withheld.
        edge = dataclasses.replace(
            PRE_POLICY, target_stock_pct=69, target_crypto_pct=11, target_cash_pct=20
        )
        past = dataclasses.replace(
            PRE_POLICY, target_stock_pct=70, target_crypto_pct=10, target_cash_pct=20
        )
        given = self.base("CCC", policy=edge)
        assert given.room_withheld is None and given.room_limit == "class_range"
        assert given.room_krw == pytest.approx(0.0, abs=1e-6)
        r = self.base("CCC", policy=past)
        assert_withheld(r, "class_over")
        assert "코인 비중이 이미 목표를 넘어" in r.room_withheld_ko
        # The coin class above its target does not hold back a stock (stock 64 vs 70: under).
        stock = self.base("BBB", policy=past)
        assert stock.room_withheld is None and stock.room_krw == pytest.approx(50_000)

    def test_a_class_below_its_target_is_not_withheld(self):
        # PRE_POLICY: crypto 16 against 30 (−14, outside the band but below the target).
        r = self.base("CCC", policy=PRE_POLICY)
        assert r.room_withheld is None and r.room_krw == pytest.approx(50_000)

    def test_a_cap_of_100_withholds_nothing_whatever_the_reason(self):
        # The class-over case above (stock 64 against 58) and the rebalance case, at a cap of
        # 100%: no room exists, so nothing is withheld (D-042 rule 3).
        past = dataclasses.replace(
            PRE_POLICY, target_stock_pct=58, target_crypto_pct=22, target_cash_pct=20
        )
        for r in (
            self.base(policy=past, cap=100.0),
            self.base("AAA", cap=100.0, reduce_symbols={"AAA"}),
        ):
            assert r.room_krw is None and r.room_after_krw is None
            assert r.room_withheld is None and r.room_withheld_ko is None
            cap_line = line(r, "position_cap").detail_ko
            assert not any(
                withheld_ko(k, r.asset_class) in cap_line for k in coach.ROOM_WITHHELD_KO
            )

    def test_coins_over_the_coin_cap_and_exactly_on_it(self):
        # No cash record, targets 70/30/0 → 70/30 of the invested amount, coin cap 30, band 5,
        # symbol cap 50 here so that the symbol room would be positive.
        policy = dataclasses.replace(
            PRE_POLICY, target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0
        )
        # AAA 450,000, BBB 220,000, CCC 330,000: coins 33% > 30 (drift +3, inside the band).
        # Without the rule CCC's room would be (0.5 × 1,000,000 − 330,000)/0.5 = 340,000.
        over = book(450_000, 220_000, 330_000)
        r = pretrade(over, None, "CCC", 10_000, cap=50.0, policy=policy)
        assert_withheld(r, "crypto_over_cap")
        # A stock is not held back by the coin cap: stock 67 vs 70; AAA (500,000 − 450,000)/0.5.
        stock = pretrade(over, None, "AAA", 10_000, cap=50.0, policy=policy)
        assert stock.room_withheld is None and stock.room_krw == pytest.approx(100_000)
        # Coins exactly on the cap (300,000 of 1,000,000): given, not withheld, and 0 won: the
        # coin cap comes before the symbol cap's (500,000 − 300,000)/0.5 = 400,000 (ISSUE-112).
        on = pretrade(book(480_000, 220_000, 300_000), None, "CCC", 10_000, cap=50.0, policy=policy)
        assert on.room_withheld is None and on.room_limit == "crypto_cap"
        assert on.room_krw == pytest.approx(0.0, abs=1e-6)


class TestStopLineTotalWithSymbolsUnderTheirStops:
    """`total_risk` while held symbols are under their stop lines (ISSUE-097): their loss is
    past the line, so the total of the rest is never "ok" nor "warn" — "over" when the rest
    alone is over the limit (8% here), else "unknown" with no value. The rule check's total
    (`risk`) already counts those symbols as 0; AAA is the one under its stop line, BBB is
    bought on the average-cost stop (buy × cut). No cash record: H = 1,000,000."""

    def run(self, buy: float, cut: float, risk: float):
        return pretrade(
            book(),
            None,
            "BBB",
            buy,
            cut=cut,
            risk=risk,
            policy=CALM_POLICY,
            below_stop_symbols={"AAA"},
        )

    def test_the_rest_inside_the_limit_is_unknown(self):
        # (5% × 1,000,000 + 10,000 × 10%) / 1,010,000 = 51,000/1,010,000 = 5.05% < 8
        r = self.run(10_000, 10, 5.0)
        assert r.total_risk_after_pct == pytest.approx(5_100 / 1_010)
        total = line(r, "total_risk")
        assert (total.status, total.status_before, total.value) == ("unknown", "unknown", None)
        assert total.effect == "unknown"  # D-042 5
        assert total.detail_ko.startswith(
            coach.PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=1) + ". " + coach.PRETRADE_RISK_REST_KO
        )
        # AAA under its stop does not hold back BBB's room: 0.2 × 1,000,000 = 200,000 = BBB
        # today, so 0 (CALM_POLICY renormalised: stock 81.25 against 80, inside).
        assert r.room_withheld is None and r.room_krw == pytest.approx(0.0, abs=1e-6)

    def test_the_rest_over_the_limit_after_the_buy_is_over(self):
        # (79,000 + 300,000 × 10%) / 1,300,000 = 109,000/1,300,000 = 8.38% > 8. Before:
        # 7.9% would be "warn", but with AAA left out it is "unknown".
        r = self.run(300_000, 10, 7.9)
        assert r.total_risk_after_pct == pytest.approx(1_090 / 130)
        # before unknown → effect unknown (D-042 5); "over" above "unknown" still counts as
        # what the buy did, so `status_from_buy` is "over".
        assert trio(r, "total_risk") == ("over", "unknown", "unknown")
        assert line(r, "total_risk").value == pytest.approx(1_090 / 130)
        assert r.status_from_buy == "over"

    def test_the_rest_over_the_limit_before_and_after_is_over_both(self):
        # 9% before; (90,000 + 1,000) / 1,010,000 = 9.0099% after (the new 10% lot raises
        # the 9% ratio): over, over, worse. With a 1% stop instead: (90,000 + 100) /
        # 1,010,000 = 8.92%, over, over, better.
        r = self.run(10_000, 10, 9.0)
        assert r.total_risk_after_pct == pytest.approx(9_100 / 1_010)
        assert trio(r, "total_risk") == ("over", "over", "worse")
        tight = self.run(10_000, 1, 9.0)
        assert tight.total_risk_after_pct == pytest.approx(9_010 / 1_010)
        assert trio(tight, "total_risk") == ("over", "over", "better")

    def test_the_rest_brought_under_the_limit_is_unknown_after(self):
        # 9% before; (90,000 + 1,000,000 × 1%) / 2,000,000 = 5% after: no longer "over", and
        # with AAA left out not "ok" either.
        r = self.run(1_000_000, 1, 9.0)
        assert r.total_risk_after_pct == pytest.approx(5.0)
        total = line(r, "total_risk")
        assert (total.status, total.value) == ("unknown", None)
        # The rest alone was over the limit before (a sure fact), unknown after; no effect
        # is told beside an unknown (D-042 5).
        assert trio(r, "total_risk") == ("unknown", "over", "unknown")

    def test_a_stop_pulled_under_the_price_counts_again_but_another_stays_out(self):
        # TestHeldBuyAlreadyUnderItsStop's second case (AAA 10 at 100, price 84, c 15, t 20;
        # buy 10 units → stop 78.2 < 84, added 116 USD = 162,400 won) with BBB also under its
        # stop line: 2 left out before, 1 after. (60,000 + 162,400)/3,176,000 = 7.0% of 60%:
        # not over, so "unknown" after as well.
        aaa = held("AAA", "stock", "USD", 10, 84.0, USD_KRW)
        basis = stop_basis(10, 100.0, 84.0, 84.0, trail=20.0, fx=USD_KRW)
        r = pretrade_check(
            (aaa, holding("BBB", value=824_000)),
            None,
            WIDE_RISK,
            lambda s: 100.0,
            symbol="AAA",
            asset_class="stock",
            currency="USD",
            buy_krw=1_176_000,
            cut_loss_pct=15,
            total_risk_pct_equity=3.0,
            stop_basis=basis,
            below_stop_symbols={"BBB"},
        )
        assert r.buy_risk_krw == pytest.approx(162_400.0, abs=1e-6)
        assert r.total_risk_after_pct == pytest.approx(222_400 / 31_760, abs=1e-9)
        total = line(r, "total_risk")
        assert (total.status, total.status_before, total.value) == ("unknown", "unknown", None)
        assert total.detail_ko.startswith(coach.PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=1))
        assert trio(r, "below_stop") == ("over", "over", "worse")

    def test_an_unknown_total_line_does_not_say_the_buy_lowers_it(self):
        # TestHeldBuyAlreadyUnderItsStop's first case: AAA stays under its stop after the buy.
        # Buying more there grows only the uncounted position, so the rest's ratio falls
        # (3% → 1.92%); that must not read "이 매수로 손절선 손실 비율이 작아져요" beside
        # "확인 못 함" (was xfail; D-042 5 made the effect unknown).
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW)
        r = held_buy(
            (aaa, holding("BBB", value=880_000)), "AAA", "stock", "USD", 1_120_000, 15, 3.0, basis
        )
        assert trio(r, "total_risk") == ("unknown", "unknown", "unknown")


class TestStocksOnlyUnderTheDefaultStandard:
    """Someone holding stocks only under the default standard (D-042 4, after eval-097's
    report that the old rule withheld every stock's room). Policy() is the shipped default
    (80/20/0, band 5, symbol cap 20, coin cap 30). With no cash record the written targets are
    80/(80 + 20) = 80 and 20 of the invested amount; nobody holds a coin, so the coin's 20 is
    left out and stock alone is scaled to 100. A stocks-only book is 100% stock = its target:
    no "class_over", so the room is computed (or withheld only because the rebalance of the
    same standard reduces the symbol), and construct_targets leaves nothing unallocated."""

    FIVE = [holding(s, value=200_000) for s in ("AAA", "BBB", "XXX", "YYY", "ZZZ")]
    # AAA 100,000 (10%) beside four stocks of 225,000 (22.5%): 1,000,000.
    MIXED = [holding("AAA", value=100_000)] + [
        holding(s, value=225_000) for s in ("BBB", "XXX", "YYY", "ZZZ")
    ]

    @staticmethod
    def reduces(holdings, cash, policy):
        return coach.rebalance_reduces(holdings, cash, policy, policy.limits(RiskLimits()))

    def test_a_stocks_only_book_gets_the_room_under_the_default(self):
        # Rebalance: stock 100 split by value → AAA 10, the others 22.5 capped at 20, i.e.
        # 25,000 each above it. That is inside the 5% × 1,000,000 = 50,000 band, but a cap is a
        # limit: each goes down to it, by exactly 25,000, and AAA is left alone (ISSUE-126).
        reduce = self.reduces(self.MIXED, None, Policy())
        assert reduce == frozenset({"BBB", "XXX", "YYY", "ZZZ"})
        moved, cash, _ = rebalanced(self.MIXED, Policy(), None)
        assert moved == pytest.approx(dict.fromkeys(reduce, -25_000.0))
        assert cash == pytest.approx(100_000.0)
        r = pretrade(self.MIXED, None, "AAA", 10_000, policy=Policy(), reduce_symbols=reduce)
        assert_class(r, "stock", 100.0, 100.0, 100.0, 0.0, True)
        assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
        # AAA: (0.2 × 1,000,000 − 100,000)/0.8 = 125,000; after this buy 115,000.
        assert r.room_withheld is None
        assert r.room_krw == pytest.approx(125_000) and r.room_after_krw == pytest.approx(115_000)

    def test_recording_cash_keeps_the_room(self):
        # 250,000 of cash under 80/20/0: no cash target was set, so writing cash down changes
        # no class line (ISSUE-109): stock is 100% of the invested money against 100, no cash
        # line. The symbol cap does count the cash: 0.2 × 1,250,000 − 100,000 = 150,000.
        r = pretrade(self.MIXED, 250_000, "AAA", 10_000, policy=Policy())
        assert_class(r, "stock", 100.0, 100.0, 100.0, 0.0, True)
        assert [c.subject for c in r.checks if c.code == "class_drift"] == ["stock"]
        cash = next(c for c in r.classes if c.asset_class == "cash")
        assert (cash.before_pct, cash.after_pct, cash.target_pct) == (None, None, None)
        assert r.room_withheld is None and r.room_limit == "position_cap"
        assert r.room_krw == pytest.approx(150_000)

    def test_five_equal_stocks_the_rebalance_and_the_check_agree(self):
        # stock 100 split by value → 20% each = the cap: no order, nothing unallocated, the
        # empty coin share named in a note. AAA sits on its 20% cap: room 0, not withheld.
        limits = Policy().limits(RiskLimits())
        plan = construct_targets(self.FIVE, Policy(), limits, cash_known=False)
        assert plan.class_targets == pytest.approx({"stock": 100.0, "crypto": None, "cash": None})
        assert plan.unallocated_pct == 0.0
        assert plan.targets == pytest.approx(dict.fromkeys(plan.targets, 0.20))
        assert coach.EMPTY_CLASS_NOTE_KO.format(cls="코인", target="20") in plan.notes
        assert self.reduces(self.FIVE, None, Policy()) == frozenset()
        r = pretrade(self.FIVE, None, "AAA", 10_000, policy=Policy())
        assert r.room_withheld is None and r.room_krw == pytest.approx(0.0, abs=1e-6)

    def test_two_stocks_above_their_caps_are_reduced_and_withheld_for_that(self):
        # AAA 600,000 and BBB 400,000: stock 100 split 60/40, both capped at 20 → 200,000
        # each: −400,000 and −200,000, past the 50,000 band → both reduced. The room of
        # either is then withheld as "rebalance_reduce", not as "class_over" (stock 100 = 100).
        holdings = book(600_000, 400_000, None)
        reduce = self.reduces(holdings, None, Policy())
        assert reduce == frozenset({"AAA", "BBB"})
        for symbol in ("AAA", "BBB"):
            r = pretrade(holdings, None, symbol, 10_000, policy=Policy(), reduce_symbols=reduce)
            assert_withheld(r, "rebalance_reduce")

    @pytest.mark.parametrize(
        "name,reason",
        [("careful", "rebalance_reduce"), ("normal", None), ("bold", None)],
    )
    def test_under_every_preset(self, name, reason):
        # FIVE (20% each), no cash record: stock alone → 100 under every preset, so never
        # "class_over". careful's 10% cap makes the rebalance take each to 10% (−100,000,
        # past its 50,000 band): all reduced, room withheld for that. normal and bold keep
        # the 20% cap: targets 20 = holdings, nothing reduced, room 0.
        p = coach.PRESETS[name]
        policy = Policy(
            max_position_weight_pct=p.max_position_weight_pct,
            max_crypto_weight_pct=p.max_crypto_weight_pct,
            max_total_risk_pct=p.max_total_risk_pct,
            rebalance_band_pt=p.rebalance_band_pt,
            target_stock_pct=100 - p.target_crypto_pct,
            target_crypto_pct=p.target_crypto_pct,
            target_cash_pct=0,
        )
        reduce = self.reduces(self.FIVE, None, policy)
        assert reduce == (frozenset() if reason is None else frozenset(h.symbol for h in self.FIVE))
        r = pretrade(
            self.FIVE,
            None,
            "AAA",
            10_000,
            cap=p.max_position_weight_pct,
            policy=policy,
            reduce_symbols=reduce,
        )
        assert_class(r, "stock", 100.0, 100.0, 100.0, 0.0, True)
        if reason is None:
            assert r.room_withheld is None and r.room_krw == pytest.approx(0.0, abs=1e-6)
        else:
            assert_withheld(r, reason)


# --- 18. ISSUE-109/110/112/114: one base for the classes, the room as the smallest of three -----


class TestFourPlacesSayTheSame:
    """The same book through the four places that compare classes with their targets: the
    before-buy check, the rebalance, the diagnosis (`violations`) and the learn page
    (`class_drift_evidence`). Six stocks of 100,000 (600,000) and 600,000 of cash."""

    SIX = [holding(s, value=100_000) for s in ("AAA", "BBB", "DDD", "XXX", "YYY", "ZZZ")]
    CASH = 600_000.0

    def places(self, policy: Policy):
        limits = policy.limits(RiskLimits())
        check = pretrade(self.SIX, self.CASH, "AAA", 10_000, policy=policy, risk=0, cut=1)
        plan = construct_targets(self.SIX, policy, limits, cash_known=True, cash_krw=self.CASH)
        book_now = Book(self.CASH, {h.symbol: h.value_krw for h in self.SIX})
        orders = rebalance_plan(book_now, plan, limits, policy.rebalance_band_pt)
        shares = coach.exposure(self.SIX, self.CASH)
        found = coach.violations(
            policy,
            weights(self.SIX, self.CASH),
            shares,
            None,
            None,
            coach.CashRecord(krw=self.CASH, as_of=D0),
            D0,
            False,
            limits,
        )
        drifted = {v.subject for v in found if v.code == "class_drift"}
        learn = class_drift_evidence(shares, policy, True, D0, holdings_count=len(self.SIX))
        return check, plan, orders, drifted, learn

    def test_under_the_default_every_place_is_inside_and_nothing_is_ordered(self):
        # 80/20/0: no cash target, no coin held → stock alone, 100 against 100% of the
        # 600,000 invested. Half of the equity is cash and no place calls that "over".
        check, plan, orders, drifted, learn = self.places(Policy())
        assert trio(check, "class_drift") == ("ok", "ok", "same")  # one line, stock
        assert_class(check, "stock", 100.0, 100.0, 100.0, 0.0, True)
        # AAA: 100,000 of 1,200,000 = 8.33%; the symbol cap leaves 240,000 − 100,000.
        assert check.weight_before_pct == pytest.approx(100 / 12)
        assert check.room_krw == pytest.approx(140_000) and check.room_limit == "position_cap"
        # Each target: 100%/6 of the invested money × 600,000/1,200,000 = 1/12 of equity =
        # 100,000, what is held: no order, the cash is left where it is.
        assert plan.cash_kept is True
        assert plan.targets == pytest.approx(dict.fromkeys(plan.targets, 1 / 12))
        assert orders == []
        assert drifted == set()
        assert (learn.level, learn.lines[0].value) == ("none", pytest.approx(0.0))

    def test_with_a_cash_target_every_place_is_outside_by_the_same_figure(self):
        # 72/18/10, cash compared: the coin left out, stock 72/82 = 87.80 and cash 10/82 =
        # 12.20. The book is 50/50: 37.80 away, both classes, far past ±5.
        pol = Policy(target_stock_pct=72, target_crypto_pct=18, target_cash_pct=10)
        check, plan, orders, drifted, learn = self.places(pol)
        away = 7_200 / 82 - 50
        for cls in ("stock", "cash"):
            assert trio(check, "class_drift", cls) == ("over", "over", "better")
            row = next(c for c in check.classes if c.asset_class == cls)
            assert abs(row.before_pct - row.target_before_pct) == pytest.approx(away)
        assert drifted == {"stock", "cash"}
        assert learn.level == "strong" and learn.lines[0].value == pytest.approx(away)
        # Each stock target 87.80/6 = 14.63% of 1,200,000 = 175,610: 75,610 more, past the
        # 60,000 band: six buys, paid from the cash that is over its target.
        assert plan.cash_kept is False
        assert [d.order.side for d in orders] == ["buy"] * 6
        assert all(d.order.notional == pytest.approx(900_000 * 8 / 41 - 100_000) for d in orders)


class TestRebalanceLeavesTheCash:
    """Recorded cash with no cash target (80/20/0): the targets are shares of the invested
    money and buys are paid from the sells alone (ISSUE-109). WIDE limits: no symbol cap."""

    @staticmethod
    def orders(holdings, cash: float):
        plan = construct_targets(holdings, Policy(), WIDE, cash_known=True, cash_krw=cash)
        assert plan.cash_kept is True
        now = Book(cash, {h.symbol: h.value_krw for h in holdings})
        return plan, rebalance_plan(now, plan, WIDE, band_pt=5)

    def test_the_sell_pays_the_buy_and_the_cash_is_untouched(self):
        # AAA 900,000 + CCC 100,000 of 1,000,000 invested, cash 500,000. Targets 800,000 and
        # 200,000 = 8/15 and 2/15 of the 1,500,000 equity: sell 100,000, buy 100,000.
        plan, orders = self.orders(book(900_000, None, 100_000), 500_000)
        assert plan.class_targets == pytest.approx({"stock": 80.0, "crypto": 20.0, "cash": None})
        assert plan.targets == pytest.approx({"AAA": 8 / 15, "CCC": 2 / 15})
        assert [(d.order.symbol, d.order.side, d.status) for d in orders] == [
            ("AAA", "sell", "accepted"),
            ("CCC", "buy", "accepted"),
        ]
        assert [d.notional for d in orders] == pytest.approx([100_000, 100_000])

    def test_a_buy_with_no_sell_to_pay_it_is_not_taken_from_the_cash(self):
        # Three stocks of 313,333.33 (94%) and CCC 60,000 (6%). Stock 80% → 266,666.67 each:
        # −46,666.67, inside the 5% × 1,000,000 = 50,000 band, no sell. CCC wants 200,000 −
        # 60,000 = 140,000: nothing was sold, so it is refused although 500,000 of cash lies
        # beside it.
        three = [holding(s, value=940_000 / 3) for s in ("AAA", "BBB", "XXX")]
        coin = holding("CCC", "crypto", value=60_000, currency="KRW")
        _, orders = self.orders([*three, coin], 500_000)
        assert [(d.order.symbol, d.order.side, d.status) for d in orders] == [
            ("CCC", "buy", "rejected")
        ]
        assert orders[0].order.notional == pytest.approx(140_000) and orders[0].notional == 0.0
        assert "cash_kept" in orders[0].reasons

    def test_a_symbol_target_is_a_share_of_the_invested_money_too(self):
        # AAA and BBB 500,000 each, AAA's own target 60, cash 1,000,000: 60% of the invested
        # 1,000,000 = 600,000 = 30% of the equity; BBB gets the other 40% = 400,000 = 20%.
        pair = [holding("AAA", value=500_000, target=60), holding("BBB", value=500_000)]
        plan, orders = self.orders(pair, 1_000_000)
        assert plan.targets == pytest.approx({"AAA": 0.30, "BBB": 0.20})
        assert [(d.order.symbol, d.order.side) for d in orders] == [("BBB", "sell"), ("AAA", "buy")]
        assert [d.notional for d in orders] == pytest.approx([100_000, 100_000])


# Coins 25% of 1,000,000 with no cash record, targets 70/30: the coin cap is the near limit.
COIN_BOOK = book(520_000, 230_000, 250_000)
COIN_POLICY = dataclasses.replace(
    PRE_POLICY, target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0
)


class TestRoomSmallestOfThree:
    """ISSUE-112: the room is the smallest of the symbol cap, the coin cap (a coin buy) and
    the class ranges. Buying exactly that takes nothing over; one won more takes over the
    limit it named, and only that. The stop total is kept out of the way (risk 0, cut 1%)."""

    # (holdings, cash, symbol, policy, symbol cap), the room, its limit, the line one won more
    # takes over and that line's class.
    CASES = {
        # Symbol cap 50,000 < cash range 250,000 − 15% × 1,250,000 = 62,500 < stock range
        # 875,000 − 800,000 = 75,000.
        "symbol_cap": (
            (book(), 250_000, "BBB", CALM_POLICY, 20.0),
            (50_000.0, "position_cap", "position_cap", None),
        ),
        # Coin cap (300,000 − 250,000)/0.7 = 71,428.57 < coins up to 35%: 100,000/0.65 =
        # 153,846 < symbol cap 50%: 250,000/0.5 = 500,000.
        "coin_cap": (
            (COIN_BOOK, None, "CCC", COIN_POLICY, 50.0),
            (500_000 / 7, "crypto_cap", "crypto_cap", None),
        ),
        # Stock range 65% × 1,250,000 − 800,000 = 12,500 < symbol cap 50,000 < cash range
        # 250,000 − 5% × 1,250,000 = 187,500.
        "stock_range": (
            (book(), 250_000, "BBB", PRE_POLICY, 20.0),
            (12_500.0, "class_range", "class_drift", "stock"),
        ),
        # Cash range 62,500 < stock range 75,000 < symbol cap 30%: 175,000.
        "cash_range": (
            (book(), 250_000, "BBB", CALM_POLICY, 30.0),
            (62_500.0, "class_range", "class_drift", "cash"),
        ),
    }

    @pytest.mark.parametrize("name", list(CASES))
    def test_the_room_and_the_won_after_it(self, name):
        (holdings, cash, symbol, policy, cap), expected = self.CASES[name]
        room, limit, code, subject = expected

        def check(buy: float):
            return pretrade(holdings, cash, symbol, buy, policy=policy, cap=cap, risk=0.0, cut=1)

        def newly_over(r) -> list[tuple[str, str | None]]:
            return [
                (c.code, c.subject if c.code == "class_drift" else None)
                for c in r.checks
                if c.status == "over" and c.status_before != "over"
            ]

        today = check(1_000)
        assert today.room_krw == pytest.approx(room) and today.room_limit == limit
        on = check(today.room_krw)
        assert newly_over(on) == [] and on.status_from_buy != "over"
        assert on.room_after_krw == pytest.approx(0.0, abs=1e-6)
        past = check(today.room_krw + 1)
        assert newly_over(past) == [(code, subject)]
        assert trio(past, code, subject) == ("over", trio(on, code, subject)[1], "worse")
        assert past.status_from_buy == "over"

    def test_the_stop_total_is_not_in_the_room(self):
        # Written down on purpose (`pretrade_check` docstring): within the 50,000 of the first
        # case, a 50% stop distance takes the stop total over: (7.9% × 1,000,000 + 25,000)/
        # 1,050,000 = 104,000/1,050,000 = 9.90% > 8.
        r = pretrade(book(), 250_000, "BBB", 50_000, policy=CALM_POLICY, risk=7.9, cut=50)
        assert r.room_krw == pytest.approx(50_000)
        assert r.total_risk_after_pct == pytest.approx(10_400 / 1_050)
        assert trio(r, "total_risk") == ("over", "warn", "worse")


class TestStopTotalEffectAndCount:
    """ISSUE-114: no direction when the buy's own loss is not counted; how many are left out."""

    def test_in_profit_under_the_recent_high_stop_the_effect_is_not_told(self):
        # 10 units at 50, price 80, recent high 120, c = 15, t = 20 → stops 42.5 and 96: the
        # price is under the 96 but above the average: "고점에서 내려옴", loss counted as 0.
        # After 10 more at 80 the average is 65 (55.25) and the stop still 96: still 0. The
        # total falls 3% → 60,000/3,120,000 = 1.92% only because the base grew.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 50.0, 80.0, 120.0, trail=20.0, fx=USD_KRW)
        r = held_buy(
            (aaa, holding("BBB", value=880_000)), "AAA", "stock", "USD", 1_120_000, 15, 3.0, basis
        )
        assert r.below_stop_before is False and r.total_risk_left_out == 0
        assert r.total_risk_after_pct == pytest.approx(6_000 / 3_120)
        assert trio(r, "total_risk") == ("ok", "ok", "unknown")

    def test_over_already_and_buying_under_the_stop_is_not_better(self):
        # The rest at 70% of a 60% limit; AAA (average 100, price 80, stop 85) stays under its
        # stop: 1,400,000/3,120,000 = 44.9% of the rest alone → "unknown" after, "over" before.
        # At 95%: 1,900,000/3,120,000 = 60.9%, "over" both times, and no "better".
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW)
        holdings = (aaa, holding("BBB", value=880_000))
        low = held_buy(holdings, "AAA", "stock", "USD", 1_120_000, 15, 70.0, basis)
        assert trio(low, "total_risk") == ("unknown", "over", "unknown")
        high = held_buy(holdings, "AAA", "stock", "USD", 1_120_000, 15, 95.0, basis)
        assert high.total_risk_after_pct == pytest.approx(190_000 / 3_120)
        assert trio(high, "total_risk") == ("over", "over", "unknown")
        assert low.total_risk_left_out == high.total_risk_left_out == 1

    def test_a_stop_pulled_under_the_price_is_counted_again(self):
        # Average 100, price 84 = the high: stop 85 → 78.2 after 10 more (a′ = 92): left out
        # today, counted after the buy.
        aaa = held("AAA", "stock", "USD", 10, 84.0, USD_KRW)
        basis = stop_basis(10, 100.0, 84.0, 84.0, trail=20.0, fx=USD_KRW)
        r = held_buy(
            (aaa, holding("BBB", value=824_000)), "AAA", "stock", "USD", 1_176_000, 15, 3.0, basis
        )
        assert r.below_stop_before is True and r.total_risk_left_out == 0


# --- 19. a cap is a limit, not a target (ISSUE-126/127/128/130/131/132) ---------------------------
#
# The rules the figures below are worked from: (1) what is above the symbol cap or the coin cap
# is sold down to it with no allowed difference, and no further; coins too many as a whole are
# cut in proportion to how far each stands above its own target. (2) The weight holds a buy back
# only at or over the cap. (3) An "unknown" line is never counted as outside already. (4) Past
# the target and out on the far side is worse. (5) Cash already under its range: no room. (6) The
# leftover is read off the book after the orders. (7) An index fund has its own cap (SPY, 80%).

COINS = ("XXX", "YYY", "ZZZ", "CCC", "FFF")


def won_book(targets: dict[str, float] | None = None, **won: float) -> list[HoldingView]:
    """Holdings by value in won; the names of `COINS` are coins, `targets` symbol targets."""
    return [
        holding(
            s,
            "crypto" if s in COINS else "stock",
            value=float(v),
            target=(targets or {}).get(s),
            currency="KRW" if s in COINS else "USD",
        )
        for s, v in won.items()
    ]


def order_notes(
    holdings, policy: Policy, cash: float | None, below=(), base: RiskLimits | None = None
) -> dict[str, str]:
    """The remark beside each order, by the key it has in `REBALANCE_ORDER_NOTES_KO`."""
    limits = policy.limits(base or RiskLimits())
    plan = construct_targets(holdings, policy, limits, cash_known=cash is not None, cash_krw=cash)
    now = Book(cash or 0.0, {h.symbol: h.value_krw for h in holdings})
    orders = rebalance_plan(now, plan, limits, policy.rebalance_band_pt)
    keys = {text: key for key, text in coach.REBALANCE_ORDER_NOTES_KO.items()}
    got = coach.rebalance_order_notes(plan, now, orders, limits, policy.rebalance_band_pt, below)
    return {s: keys[text] for s, text in got.items()}


class TestOverACapIsSoldDownToIt:
    """Rule 1, the symbol cap. Policy() is 80/20/0, symbol cap 20, coin cap 30, band 5."""

    def test_a_tenth_of_a_point_over(self):
        # 1,000,000 in stocks: AAA 20.1%, three of 20.0%, ZED 19.9%. Targets: the same shares,
        # AAA cut to 20. Only AAA moves, by 201,000 − 200,000 = 1,000.
        hs = won_book(AAA=201_000, BBB=200_000, DDD=200_000, EEE=200_000, ZED=199_000)
        moved, cash, notes = rebalanced(hs, Policy(), None)
        assert moved == pytest.approx({"AAA": -1_000.0}) and cash == pytest.approx(1_000.0)
        assert order_notes(hs, Policy(), None) == {"AAA": "to_symbol_cap"}
        # Cash is then 0.1% of the whole. Left unwritten, the whole is 999,000 and each 200,000
        # is 20.02% of it: four, more than three names, so the heaviest and how many. All four
        # are level, so the first in the book stands for them.
        assert notes == (left_unwritten("0.1%", "AAA 등 4개"),)

    def test_exactly_on_the_cap_nothing_moves_and_one_won_over_moves_one_won(self):
        on = won_book(AAA=200_000, BBB=200_000, DDD=200_000, EEE=200_000, ZED=200_000)
        assert rebalanced(on, Policy(), None) == ({}, 0.0, ())
        over = won_book(AAA=200_001, BBB=200_000, DDD=200_000, EEE=200_000, ZED=199_999)
        assert rebalanced(over, Policy(), None)[0] == pytest.approx({"AAA": -1.0}, abs=1e-6)

    @pytest.mark.parametrize(
        "held_won,target,sold",
        [
            # Own target 17: 21 − 17 = 4 is inside the band, so only the cap asks: 21 → 20.
            (210_000, 17, 10_000),
            # Own target 10: 21 − 10 = 11 is past the band, but the 10,000 the cap brings in
            # already finds nothing to buy: of the 990,000 left the others are to have 90%/4 =
            # 222,750, capped at 200,000, against 197,500 held. No buy, so no sell for one.
            (210_000, 10, 10_000),
            # Own target 0 is closed whatever the rest does.
            (210_000, 0, 210_000),
            # 19 against 17: under the cap and inside the band: nothing. 19 against 10 is past
            # the band, and the five others (16.2 held, 18 asked) are short by less than it.
            (190_000, 17, 0),
            (190_000, 10, 0),
        ],
    )
    def test_no_further_than_the_cap_when_there_is_nothing_to_buy(self, held_won, target, sold):
        # The others share the rest evenly and stay under the cap: four of 19.75% (targets
        # 20.75 and more, capped at 20), or in the last rows five of 16.2%.
        others = ("BBB", "DDD", "EEE", "ZED", "YES")[: 4 if held_won > 200_000 else 5]
        each = (1_000_000 - held_won) / len(others)
        hs = won_book({"AAA": target}, AAA=held_won, **dict.fromkeys(others, each))
        moved, _, _ = rebalanced(hs, Policy(), None)
        assert moved == (pytest.approx({"AAA": -float(sold)}) if sold else {})

    @pytest.mark.parametrize(
        "most_per_order,aaa,spy",
        [
            # A buy is at most 5% = 50,000. The cap brings 10,000, so 40,000 more of AAA.
            (0.05, -50_000, 50_000),
            # The whole 191,000 asked for: 181,000 more is needed, and only AAA is past the band
            # above its target (200,000 − 99,000 = 101,000; the three by 30,000 each, inside):
            # all of it. 10,000 + 101,000 go to SPY.
            (1.0, -111_000, 111_000),
        ],
    )
    def test_past_the_cap_only_by_what_the_buys_still_need(self, most_per_order, aaa, spy):
        # AAA 21% with its own target 10, SPY 20.5% with 40, three others of 19.5% on the rest.
        # AAA first goes to its cap, 200,000; of the 990,000 left AAA is to have 99,000, SPY
        # 396,000 and the others 165,000 each. SPY is 191,000 short, past the 49,500 band.
        hs = won_book(
            {"AAA": 10, "SPY": 40}, AAA=210_000, SPY=205_000, BBB=195_000, DDD=195_000, EEE=195_000
        )
        limits = RiskLimits(max_order_fraction=most_per_order)
        moved, left, _ = rebalanced(hs, Policy(), None, limits)
        assert moved == pytest.approx({"AAA": float(aaa), "SPY": float(spy)})
        assert left == pytest.approx(0.0, abs=1e-6)

    @pytest.mark.parametrize(
        "cash,cash_target,sold,left_pct",
        [
            # Not written down: AAA is 250/1,000 = 25%. 25 − 20 = 5 is exactly the band, which
            # alone would leave it; the cap does not: 50,000, cash 50/1,000 = 5.0%.
            (None, 0, 50_000, "5.0%"),
            # Written down: 250/1,200 = 20.83% → 240,000 is the cap: 10,000; 210/1,200 = 17.5%.
            (200_000.0, 0, 10_000, "17.5%"),
            # With a cash target of 10 the cap is of the same whole: the same 10,000.
            (200_000.0, 10, 10_000, "17.5%"),
        ],
    )
    def test_the_same_holdings_with_cash_unwritten_written_and_targeted(
        self, cash, cash_target, sold, left_pct
    ):
        # AAA 250,000 and four of 187,500. The four: targets 18.75 (of the holdings) or, with
        # the cash target, 72/82 × 18.75 = 16.46 against 15.63 held: no order.
        policy = Policy(
            target_stock_pct=80 if cash_target == 0 else 72,
            target_crypto_pct=20 if cash_target == 0 else 18,
            target_cash_pct=cash_target,
        )
        four = dict.fromkeys(("BBB", "DDD", "EEE", "ZED"), 187_500)
        hs = won_book(AAA=250_000, **four)
        moved, left, notes = rebalanced(hs, policy, cash)
        assert moved == pytest.approx({"AAA": -float(sold)})
        assert left == pytest.approx((cash or 0.0) + sold)
        # Unwritten, the whole is the 950,000 held: AAA 21.1% is over, the others 19.7% are not.
        written = coach.REBALANCE_LEFT_OVER_CASH_KO.format(pct=left_pct)
        assert (left_unwritten(left_pct, "AAA") if cash is None else written) in notes


class TestCoinsOverTheirCapShareTheCut:
    """Rule 1, the coin cap (30% of 1,000,000 = 300,000), targets 70/30, band 5."""

    POLICY = Policy(
        target_stock_pct=70, target_crypto_pct=30, target_cash_pct=0, max_crypto_weight_pct=30
    )
    STOCKS = dict.fromkeys(("AAA", "BBB", "DDD", "EEE"), 167_500)  # 16.75% each, target 17.5

    def test_in_proportion_to_the_gap_and_only_those_above_their_target(self):
        # Coins of 110,000 each, 330,000: 30,000 too many. Own targets 8, 10 and 12%: XXX is
        # 30,000 over its own, YYY 10,000, ZZZ 10,000 under. 30,000 of the 40,000 = three
        # quarters of each gap: 22,500 and 7,500; ZZZ is not touched.
        hs = won_book(
            {"XXX": 8, "YYY": 10, "ZZZ": 12}, **self.STOCKS, XXX=110_000, YYY=110_000, ZZZ=110_000
        )
        moved, cash, _ = rebalanced(hs, self.POLICY, None)
        assert moved == pytest.approx({"XXX": -22_500.0, "YYY": -7_500.0})
        assert cash == pytest.approx(30_000.0)
        assert order_notes(hs, self.POLICY, None) == dict.fromkeys(("XXX", "YYY"), "to_crypto_cap")

    # CCC 100,000, XXX 90,000, YYY 80,000, FFF 60,000 = 330,000 of coins; own targets 6, 6, 6
    # and 12%. Above their targets by 40,000, 30,000 and 20,000 (90,000 in all).
    #
    # First the 30,000 above the coin cap, a third of each gap: 13,333, 10,000 and 6,667. Of the
    # 970,000 that stays invested the targets are 58,200 three times and 116,400. FFF is 56,400
    # short, past the 5% × 970,000 = 48,500 band. Coins stand on their cap, so each won into FFF
    # has to leave another coin: the gaps are now 28,467, 21,800 and 15,133, 65,400 in all.
    FOUR = {"CCC": 100_000, "XXX": 90_000, "YYY": 80_000, "FFF": 60_000}
    OWN = {"CCC": 6, "XXX": 6, "YYY": 6, "FFF": 12}

    @staticmethod
    def moves(bought: float) -> dict[str, float]:
        first = {"CCC": 40_000 / 3, "XXX": 30_000 / 3, "YYY": 20_000 / 3}
        gaps = {"CCC": 260_000 / 3 - 58_200, "XXX": 21_800, "YYY": 220_000 / 3 - 58_200}
        assert sum(gaps.values()) == pytest.approx(65_400)
        sold = {s: -(first[s] + bought / 65_400 * gaps[s]) for s in gaps}
        return sold | {"FFF": float(bought)}

    def test_three_coins_cut_and_another_bought_with_the_money(self):
        # A buy is at most 5% = 50,000: 50,000 changes places (CCC −35,097, XXX −26,667, YYY
        # −18,236) and the 30,000 of the cap stays cash.
        hs = won_book(self.OWN, **self.STOCKS, **self.FOUR)
        moved, cash, notes = rebalanced(hs, self.POLICY, None)
        assert moved == pytest.approx(self.moves(50_000))
        assert cash == pytest.approx(30_000.0)
        coins = sum(v + moved.get(s, 0.0) for s, v in self.FOUR.items())
        assert coins == pytest.approx(300_000.0)  # on the cap, not under it
        assert order_notes(hs, self.POLICY, None) == dict.fromkeys(
            ("CCC", "XXX", "YYY"), "to_crypto_cap"
        )
        # After: stock 670/970 = 69.1 and coins 30.9 against 70/30, inside. What is said: FFF
        # only changes places with the other coins; 3.0% is cash; unwritten, coins read 30.9%.
        assert notes == (
            coach.REBALANCE_WITHIN_CLASS_KO.format(cls="코인", symbols="FFF"),
            left_unwritten("3.0%", "코인 전체"),
        )

    def test_without_the_per_order_maximum_the_bought_coin_lands_on_its_target(self):
        # The buy may be the whole 56,400: FFF ends at 116,400, its 12% of the 970,000 held (the
        # 60,000 of the book before the cuts would put it at 12.4%). 30,000 stays cash.
        hs = won_book(self.OWN, **self.STOCKS, **self.FOUR)
        moved, cash, _ = rebalanced(hs, self.POLICY, None, RiskLimits(max_order_fraction=1.0))
        assert moved == pytest.approx(self.moves(56_400))
        assert (60_000 + moved["FFF"]) / (1_000_000 - cash) == pytest.approx(0.12)
        assert cash == pytest.approx(30_000.0)

    def test_coins_exactly_on_the_cap_are_left_alone(self):
        hs = won_book(
            {"XXX": 8, "YYY": 10, "ZZZ": 12},
            **dict.fromkeys(("AAA", "BBB", "DDD", "EEE"), 175_000),
            XXX=100_000,
            YYY=100_000,
            ZZZ=100_000,
        )
        assert rebalanced(hs, self.POLICY, None) == ({}, 0.0, ())


class TestAnIndexFundAStockAndTwoCoins:
    """SPY 600,000, AAA 210,000, XXX 110,000, YYY 80,000 = 1,000,000, cash not written down.
    SPY's cap is 80% whatever the symbol cap is (rule 7)."""

    BOOK = won_book(SPY=600_000, AAA=210_000, XXX=110_000, YYY=80_000)
    # The same numbers as "조심스럽게": symbol cap 10, coin cap 10, targets 90/10, band 5.
    TIGHT = Policy(
        max_position_weight_pct=10,
        max_crypto_weight_pct=10,
        target_stock_pct=90,
        target_crypto_pct=10,
        target_cash_pct=0,
    )

    def test_under_the_default_only_the_stock_is_over(self):
        # Stock 80 split 600:210 → SPY 59.26, AAA 20.74 → 20 (the cap). Coins 19% of 20.
        moved, cash, notes = rebalanced(self.BOOK, Policy(), None)
        assert moved == pytest.approx({"AAA": -10_000.0}) and cash == pytest.approx(10_000.0)
        # Of the 990,000 left AAA is 20.2%; SPY 60.6% is under its own 80%.
        assert notes == (left_unwritten("1.0%", "AAA"),)

    def test_under_a_tight_standard(self):
        # Caps first: AAA 210,000 → 100,000 and XXX 110,000 → 100,000. Coins are then 180,000,
        # 80,000 above their cap. Their targets split by value, so the gaps are as 100 to 80 and
        # so is the cut: XXX −44,444 more and YYY −35,556, left with 5/9 and 4/9 of 100,000.
        # 600 + 100 + 100 = 800,000 stays invested. SPY is to have 90% of it × 600/700 =
        # 617,143: 17,143 short, inside the 5% × 800,000 band. Nothing is bought.
        moved, cash, notes = rebalanced(self.BOOK, self.TIGHT, None)
        assert moved == pytest.approx(
            {
                "AAA": -110_000.0,
                "XXX": 500_000 / 9 - 110_000,
                "YYY": 400_000 / 9 - 80_000,
            }
        )
        assert order_notes(self.BOOK, self.TIGHT, None) == {
            "AAA": "to_symbol_cap",
            "XXX": "to_crypto_cap",
            "YYY": "to_crypto_cap",
        }
        assert cash == pytest.approx(200_000.0)
        # Of the 800,000 left: AAA 100,000 and coins 100,000 are 12.5% each, over 10; SPY 75%
        # is under 80. Stock 87.5 and coins 12.5 against 90/10: inside.
        assert notes == (left_unwritten("20.0%", "AAA·코인 전체"),)


class TestLeftoverIsReadOffTheBookAfterTheOrders:
    def test_targets_that_leave_cash_say_nothing_when_nothing_is_sold(self):
        # 64/16/20 without a cash record is 80/20 of the holdings, and the coin cap is 18: the
        # target weights add up to 80 + 18 = 98. But five stocks of 16.4 (target 16) and two
        # coins of 9 (target 9) need no order: no money is left over, so no sentence may say
        # that 2% stays cash (rule 6).
        policy = Policy(
            target_stock_pct=64, target_crypto_pct=16, target_cash_pct=20, max_crypto_weight_pct=18
        )
        stocks = dict.fromkeys(("AAA", "BBB", "DDD", "EEE", "ZED"), 164_000)
        hs = won_book(**stocks, XXX=90_000, YYY=90_000)
        assert rebalanced(hs, policy, None) == ({}, 0.0, ())


class TestTheWeightHoldsABuyBackOnlyAtItsCap:
    """Rule 2 (ISSUE-127). Equity 1,000,000: the symbol, BBB 100,000, the rest cash. One order
    is at most 5% = 50,000. AAA's cap is 200,000, SPY's 800,000."""

    @pytest.mark.parametrize(
        "symbol,won,blocked,amount",
        [
            ("AAA", 100_000, (), 50_000),  # room 100,000: one whole order
            ("AAA", 150_000, (), 50_000),  # room exactly one order
            ("AAA", 151_000, (), 49_000),  # room under one order: the room
            ("AAA", 193_000, (), 7_000),  # 19.3% of 20
            ("AAA", 199_999, (), 1),
            ("AAA", 200_000, ("max_position_weight",), None),  # on the cap
            ("AAA", 201_000, ("max_position_weight",), None),
            ("SPY", 793_000, (), 7_000),
            ("SPY", 800_000, ("max_index_fund_weight",), None),
        ],
    )
    def test_around_the_cap(self, symbol, won, blocked, amount):
        now = Book(900_000.0 - won, {symbol: float(won), "BBB": 100_000.0})
        # Average 100, price 94, under the first step 95 and above the stop 85 (high 94 → 75.2):
        # the buy-more condition is met, so a weight that holds back shows in the status.
        position = PositionView(symbol, "stock", won / 94, 100.0, 94.0, won / 10_000)
        bars = pd.DataFrame({"date": [date(2026, 3, 2), date(2026, 3, 3)], "close": [94.0, 94.0]})
        rules = RuleSettings(add_requires_above_ma_short=False)
        with_book = evaluate(position, bars, rules, LimitState(book=now))
        assert with_book.blocked_by == blocked
        assert with_book.add_cap_krw == (None if amount is None else pytest.approx(amount))
        assert with_book.status == ("hold" if blocked else "add")
        # No book (cash not written down): the same reasons and no amount.
        without = evaluate(position, bars, rules, LimitState())
        assert (without.blocked_by, without.add_cap_krw) == (blocked, None)

    def test_no_cash_is_its_own_reason_and_does_not_bring_the_weight_with_it(self):
        # 19.3%, 7,000 of room, but nothing to pay with: only "cash".
        now = Book(0.0, {"AAA": 193_000.0, "BBB": 807_000.0})
        position = PositionView("AAA", "stock", 1.0, 193_000.0, 193_000.0, 19.3)
        got = evaluate(position, None, RuleSettings(), LimitState(book=now), as_of=D0)
        assert got.blocked_by == ("cash",) and got.add_cap_krw is None

    @pytest.mark.parametrize("won,room", [(193_000, 7_000), (200_000, 0), (201_000, -1_000)])
    def test_the_before_buy_check_gives_the_same_room(self, won, room):
        # Stocks only, no cash target: the class is on its target, so the cap is the limit.
        hs = won_book(AAA=won, BBB=100_000)
        r = pretrade(hs, 900_000.0 - won, "AAA", 1_000, policy=Policy())
        assert r.room_withheld is None and r.room_limit == "position_cap"
        assert r.room_krw == pytest.approx(room, abs=1e-6)


class TestAnUnknownLineIsNotOutsideAlready:
    """Rule 3 (ISSUE-128): AAA (10 units, average 100, price 80, stop 85) is worth 1,120,000,
    BBB 880,000; the stop total is 95% of a 60% limit today."""

    def test_the_buy_whose_loss_is_not_counted(self):
        # 1,120,000 more of AAA stays under its stop: (1,900,000 + 0)/3,120,000 = 60.9%, over
        # before and after, and nobody can say it does not get worse.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        basis = stop_basis(10, 100.0, 80.0, 100.0, trail=20.0, fx=USD_KRW)
        hs = (aaa, holding("BBB", value=880_000))
        r = held_buy(hs, "AAA", "stock", "USD", 1_120_000, 15, 95.0, basis)
        assert trio(r, "total_risk") == ("over", "over", "unknown")
        assert r.already_outside == 0
        assert r.status_from_buy == "over"  # the below_stop line

    def test_the_same_total_with_a_known_direction_counts(self):
        # 1,120,000 of BBB at its own price: (1,900,000 + 168,000)/3,120,000 = 66.3%: over
        # before and after and lower than 95: outside already.
        aaa = held("AAA", "stock", "USD", 10, 80.0, USD_KRW)
        bbb = holding("BBB", value=880_000)
        hs = (aaa, bbb)
        r = held_buy(hs, "BBB", "stock", "USD", 1_120_000, 15, 95.0, cost_stop_basis(bbb))
        assert r.total_risk_after_pct == pytest.approx(206_800 / 3_120)
        assert trio(r, "total_risk") == ("over", "over", "better")
        assert r.already_outside == 1


class TestPastTheTargetAndOut:
    """Rule 4 (ISSUE-130). AAA 750,000 alone, no cash, 80/20, band 5; the buy is a first coin,
    so the targets after it are 80/20: coins go up from 0%, stock down from 100%."""

    def buy(self, won: float):
        r = pretrade(won_book(AAA=750_000), None, "CCC", won, policy=Policy(), cap=100.0)
        return r, line(r, "class_drift", "crypto"), line(r, "class_drift", "stock")

    def test_past_the_target_and_exactly_on_the_far_edge_is_nearer(self):
        # 250,000/1,000,000 = 25% = 20 + 5; stock 75 = 80 − 5. Both 20 away before, 5 after.
        r, coin, stock = self.buy(250_000)
        for c in (coin, stock):
            assert (c.status, c.status_before, c.effect) == ("ok", "ok", "better")
            assert c.passed_target is False
        assert r.status_from_buy != "over"

    def test_one_won_more_is_out_and_worse_though_four_times_nearer(self):
        r, coin, stock = self.buy(250_001)  # 25.000075% and 74.999925%
        for c in (coin, stock):
            assert (c.status, c.status_before, c.effect) == ("over", "ok", "worse")
            assert c.passed_target is True
            assert c.detail_ko.endswith(coach.PRETRADE_PASSED_TARGET_KO)
        assert r.status_from_buy == "over" and r.already_outside == 0

    def test_short_of_the_target_and_still_out_is_nearer_not_passed(self):
        # 100,000/850,000 = 11.76% (−8.24) and stock 88.24% (+8.24): out, on the same side.
        r, coin, stock = self.buy(100_000)
        for c in (coin, stock):
            assert (c.status, c.effect, c.passed_target) == ("over", "better", False)
        assert r.status_from_buy == "ok"


class TestCashAlreadyUnderItsRange:
    """Rule 5 (ISSUE-132 b). Targets 65/25/10, band 5: cash is inside from 5%. Equity is
    1,000,000: BBB 170,000, CCC 300,000 (30% = 25 + 5, inside), AAA and cash share the rest."""

    POLICY = dataclasses.replace(
        PRE_POLICY, target_stock_pct=65, target_crypto_pct=25, target_cash_pct=10
    )

    def check(self, cash: float, symbol: str = "BBB", **kwargs):
        kwargs.setdefault("policy", self.POLICY)
        hs = book(530_000 - cash, 170_000, 300_000)
        return pretrade(hs, cash, symbol, 1_000, **kwargs)

    def test_inside_the_range_the_room_is_what_cash_may_still_give(self):
        # Cash 6%: 60,000 − 50,000 = 10,000 before its edge; the symbol cap would leave 30,000.
        r = self.check(60_000)
        assert r.room_withheld is None and r.room_limit == "class_range"
        assert r.room_krw == pytest.approx(10_000)

    def test_exactly_on_the_edge_is_no_room_but_not_withheld(self):
        r = self.check(50_000)
        assert r.room_withheld is None and r.room_krw == pytest.approx(0.0, abs=1e-6)

    @pytest.mark.parametrize("symbol", ["BBB", "CCC"])
    def test_one_won_under_the_edge_is_withheld(self, symbol):
        assert_withheld(self.check(49_999, symbol), "cash_under")

    def test_only_when_cash_is_compared(self):
        # 75/25/0: no cash target, so 4.9999% is under nothing: 200,000 − 170,000 = 30,000.
        none = dataclasses.replace(
            PRE_POLICY, target_stock_pct=75, target_crypto_pct=25, target_cash_pct=0
        )
        r = self.check(49_999, policy=none)
        assert r.room_withheld is None and r.room_krw == pytest.approx(30_000)
        # And a cap of 100% has no room to withhold.
        assert self.check(49_999, cap=100.0).room_withheld is None


class TestTheTermExampleNamesTheSymbolsOwnCap:
    """Rule 7 (ISSUE-131), the term card's example: the largest holding beside its cap."""

    @pytest.mark.parametrize(
        "symbol,words,cap", [("SPY", "CAP_INDEX_KO", "80"), ("AAA", "CAP_KO", "20")]
    )
    def test_the_largest_holding_at_48_percent(self, monkeypatch, symbol, words, cap):
        from types import SimpleNamespace

        from app.services import glossary

        monkeypatch.setattr(glossary, "recorded_cash_krw", lambda db, market: None)
        monkeypatch.setattr(glossary, "effective_limits", lambda db, settings: RiskLimits())
        stub = SimpleNamespace(db=None, market=None, settings=None, get_policy=lambda: None)
        service = glossary.GlossaryService(portfolio=None, benchmarks=None, coach=stub)
        rows = [
            SimpleNamespace(symbol=symbol, weight=48.0, market_value_krw=480_000),
            SimpleNamespace(symbol="BBB", weight=30.0, market_value_krw=300_000),
        ]
        got = service._concentration("concentration", rows)
        assert got.lines_ko == (
            glossary.TOP_WEIGHT_KO.format(symbol=symbol, pct="48"),
            getattr(glossary, words).format(cap=cap),
        )


# An independent reckoning for random books: these two do not call the module.


def shares_of_whole(values: dict[str, float], cash: float) -> dict[str, float]:
    whole = sum(values.values()) + cash
    return {s: v / whole * 100 for s, v in values.items()}


def class_drifts(values: dict[str, float], cash: float | None, policy: Policy) -> dict[str, float]:
    """Each compared class's share minus its target, in points: the classes held, plus cash when
    it is written down and has a target, against the written targets scaled to 100 over them."""
    amounts: dict[str, float] = {}
    for s, v in values.items():
        cls = "crypto" if s in COINS else "stock"
        amounts[cls] = amounts.get(cls, 0.0) + v
    if cash is not None and policy.target_cash_pct > 0:
        amounts["cash"] = cash
    written = {
        "stock": policy.target_stock_pct,
        "crypto": policy.target_crypto_pct,
        "cash": policy.target_cash_pct,
    }
    base, total = sum(amounts.values()), sum(written[c] for c in amounts)
    return {c: v / base * 100 - written[c] / total * 100 for c, v in amounts.items()}


def settled_targets(
    values: dict[str, float],
    own: dict[str, float],
    policy: Policy,
    cash: float | None,
    whole: float,
) -> tuple[dict[str, float], float, float]:
    """(won each symbol is to have, what the targets and the band are shares of, the cash no buy
    may go under), for a book of `values` inside `whole`, `cash` being what was written down
    before any order. With a cash target and cash written down the shares are of `whole` and
    the cash to keep is the target's; otherwise they are of what is invested (the sum of
    `values`) and the cash already there stays. Caps are shares of `whole`. Own targets count
    first, scaled down when they ask for more than the class has and up when they are all there
    is; the other symbols of the class split the rest by value."""
    compared = cash is not None and policy.target_cash_pct > 0
    invested = whole if compared else sum(values.values())
    written = {"stock": policy.target_stock_pct, "crypto": policy.target_crypto_pct}
    members = {"stock": [s for s in values if s not in COINS]}
    members["crypto"] = [s for s in values if s in COINS]
    total = sum(written[c] for c in members if members[c])
    total += policy.target_cash_pct if compared else 0.0
    out: dict[str, float] = {}
    for c, names in members.items():
        if not names:
            continue
        share = written[c] / total * 100
        mine = {s: own[s] for s in names if s in own}
        rest = [s for s in names if s not in own]
        asked = sum(mine.values())
        if asked > share or (asked > 0 and not rest):
            mine = {s: t * share / asked for s, t in mine.items()}
            asked = share
        out |= {s: t / 100 * invested for s, t in mine.items()}
        worth = sum(values[s] for s in rest)
        out |= {s: (share - asked) / 100 * invested * values[s] / worth for s in rest}
    coins, coin_cap = sum(out[s] for s in members["crypto"]), policy.max_crypto_weight_pct / 100
    if coins > coin_cap * whole:
        out |= {s: out[s] * coin_cap * whole / coins for s in members["crypto"]}
    caps = {s: 0.8 if s == "SPY" else policy.max_position_weight_pct / 100 for s in out}
    floor = policy.target_cash_pct / total * whole if compared else (cash or 0.0)
    return {s: min(v, caps[s] * whole) for s, v in out.items()}, invested, floor


def random_books(n: int, seed: int):
    """(holdings, policy, cash, base limits): the three presets' caps in turn, with and without
    a cash target, cash unwritten / 0 / some, SPY and two or more coins often in it."""
    rng = np.random.default_rng(seed)
    shapes = ((10, 10, 5, 10), (20, 30, 5, 20), (20, 40, 10, 30))  # caps, band, coin target
    for case in range(n):
        cap, coin_cap, band, coin_target = shapes[case % 3]
        cash_target = 10 if rng.random() < 0.4 else 0
        policy = Policy(
            max_position_weight_pct=cap,
            max_crypto_weight_pct=coin_cap,
            rebalance_band_pt=band,
            target_stock_pct=100 - coin_target - cash_target,
            target_crypto_pct=coin_target,
            target_cash_pct=cash_target,
        )
        names = [s for s in ("SPY", "AAA", "BBB", "DDD", "EEE", "ZED") if rng.random() < 0.6]
        names += [s for s in COINS if rng.random() < 0.5]
        if not names:
            continue
        won = {s: float(10 ** rng.uniform(5, 6.5)) for s in names}
        own = {
            s: 0.0 if rng.random() < 0.15 else float(rng.uniform(0, 25))
            for s in names
            if rng.random() < 0.2
        }
        draw = rng.random()
        cash = None if draw < 0.4 else 0.0 if draw < 0.5 else float(10 ** rng.uniform(4, 7))
        base = RiskLimits() if rng.random() < 0.7 else RiskLimits(max_order_fraction=1.0)
        yield won_book(own, **won), policy, cash, base


class TestFollowingEveryOrderOfRandomBooks:
    BOOKS = 600

    def test_no_cap_is_left_crossed_and_nothing_is_sold_beyond_the_rule(self):
        seen = dict.fromkeys(("shared", "buys", "index_fund", "cap_only", "sold_to_buy"), 0)
        seen |= dict.fromkeys(("cash_compared", "cash_zero", "sold_for_cash", "cash_used"), 0)
        for hs, policy, cash, base in random_books(4 * self.BOOKS, 126):
            moved, left, _ = rebalanced(hs, policy, cash, base)
            values = {h.symbol: h.value_krw for h in hs}
            where = (values, cash, policy, moved)
            whole = sum(values.values()) + (cash or 0.0)
            after = {s: v + moved.get(s, 0.0) for s, v in values.items()}
            assert min(after.values()) > -1e-6 * whole and left > -1e-6 * whole, where
            caps = {s: 80.0 if s == "SPY" else policy.max_position_weight_pct for s in values}
            # 1. With the money counted as cash, every symbol and the coins are within the caps.
            shares = shares_of_whole(after, left)
            assert all(shares[s] <= caps[s] + 1e-7 for s in shares), where
            coins = sum(p for s, p in shares.items() if s in COINS)
            assert coins <= policy.max_crypto_weight_pct + 1e-7, where
            # 2. Without a cash target (or a cash record) buys are paid from the sells alone;
            # with one, from the cash as well.
            bought = sum(x for x in moved.values() if x > 0)
            sold = -sum(x for x in moved.values() if x < 0)
            spare = (cash or 0.0) if policy.target_cash_pct > 0 else 0.0
            assert bought <= sold + spare + 1e-6 * whole, where
            seen["buys"] += bought > 0
            seen["index_fund"] += "SPY" in values
            # 3. No more is sold than the caps, the buys and the cash target ask.
            self.nothing_beyond_what_is_needed(hs, policy, cash, base, moved, seen)
        # Each of these must really occur, or the checks above prove nothing about them. (Sold
        # for the cash target alone is the rare one: the caps mostly bring in more than that.)
        assert min(seen.values()) >= 20, seen

    @staticmethod
    def nothing_beyond_what_is_needed(hs, policy, cash, base, moved, seen) -> None:
        """The rule of ISSUE-136 and ISSUE-138, reckoned here from the moves alone."""
        values = {h.symbol: h.value_krw for h in hs}
        own = {h.symbol: h.target_pct for h in hs if h.target_pct is not None}
        where = (values, own, cash, policy, moved)
        whole = sum(values.values()) + (cash or 0.0)
        tol = 1e-6 * whole
        after = {s: v + moved.get(s, 0.0) for s, v in values.items()}
        caps = {
            s: (0.8 if s == "SPY" else policy.max_position_weight_pct / 100) * whole for s in values
        }
        # What must go whatever else happens: an own target of 0, what is above a symbol cap,
        # and what coins, with the coins bought counted in, then have above the coin cap.
        kept = {s: 0.0 if own.get(s) == 0 else min(v, caps[s]) for s, v in values.items()}
        coins = sum(v + max(moved.get(s, 0.0), 0.0) for s, v in kept.items() if s in COINS)
        coin_cut = max(coins - policy.max_crypto_weight_pct / 100 * whole, 0.0)
        must = sum(values.values()) - sum(kept.values()) + coin_cut
        bought = sum(x for x in moved.values() if x > 0)
        sold = -sum(x for x in moved.values() if x < 0)
        # Where the book ends: the targets, the band and the cash to keep are those of the
        # classes still held there.
        ends = {s: v for s, v in after.items() if v > tol}
        goal, shares_of, floor = settled_targets(ends, own, policy, cash, whole)
        band = policy.rebalance_band_pt / 100 * shares_of
        left = whole - sum(after.values())
        # No buy takes cash under its target, and the sells beyond `must` bring in what the buys
        # and the cash target miss, not one won more. Less only when nobody is left to sell.
        assert bought < tol or left >= floor - tol, (left, floor, where)
        missing = bought + floor - (cash or 0.0)
        assert sold <= max(must, missing) + tol, (must, missing, sold, where)
        if sold < max(must, missing) - tol:
            assert all(v - goal[s] <= band + tol for s, v in ends.items()), (goal, where)
        compared = cash is not None and policy.target_cash_pct > 0
        seen["cash_compared"] += compared
        seen["cash_zero"] += compared and cash == 0
        seen["sold_for_cash"] += compared and sold > max(must, bought) + tol
        seen["cash_used"] += compared and bought > sold + tol
        for s in values:
            assert own.get(s) != 0 or after[s] < tol, where
            if moved.get(s, 0.0) <= 0:
                assert after[s] <= kept[s] + tol, where
                if sold <= must + tol and bought == 0 and s not in COINS:
                    assert after[s] == pytest.approx(kept[s], abs=tol), where
        seen["cap_only"] += bought == 0 and tol < sold <= must + tol
        seen["sold_to_buy"] += bought > must + tol
        # Coins cut with nothing else to sell for: the same part of each one's gap to its
        # target, the targets being of what the symbol caps leave.
        held = {s: v for s, v in kept.items() if v > 0}
        if bought == 0 and coin_cut > tol and sold <= must + tol:
            first = settled_targets(held, own, policy, cash, whole)[0]
            gaps = {s: v - first[s] for s, v in held.items() if s in COINS}
            parts = [(held[s] - after[s]) / g for s, g in gaps.items() if g > 1e-4 * whole]
            assert max(parts) - min(parts) < 1e-6 and max(parts) <= 1 + 1e-9, (parts, where)
            assert all(after[s] == pytest.approx(held[s]) for s, g in gaps.items() if g <= 0), where
            seen["shared"] += 1
        # Who is still short by more than the band afterwards is short for a reason: it was
        # bought up to the per-order maximum, or no money is left.
        for s, v in ends.items():
            if goal[s] - v > band + tol:
                at_most = moved.get(s, 0.0) >= base.max_order_fraction * whole - tol
                assert at_most or left - floor < tol, (s, goal[s], where)

    def test_once_followed_there_is_nothing_more_to_do(self):
        # ISSUE-136 and ISSUE-138. The cash after the orders is written down and the list asked
        # for again. Without a buy at the per-order maximum the second list is empty; with one
        # the buying may go on, but nothing sold is ever bought back nor anything bought sold
        # again. With a cash target and cash not written down, writing it down is the first the
        # app hears of it: the settling is asked from there on (the list's first line says so).
        seen = {"settled": 0, "settled_after_buys": 0, "went_on": 0, "own_targets": 0}
        seen |= {"cash_target": 0, "cash_target_zero": 0, "first_heard_of_cash": 0}
        for hs, policy, cash, base in random_books(4 * self.BOOKS, 136):
            values = {h.symbol: h.value_krw for h in hs}
            own = {h.symbol: h.target_pct for h in hs if h.target_pct is not None}
            whole = sum(values.values()) + (cash or 0.0)
            if policy.target_cash_pct > 0 and cash is None:
                moved, cash, _ = rebalanced(hs, policy, None, base)
                values = {s: v + moved.get(s, 0.0) for s, v in values.items()}
                values = {s: v for s, v in values.items() if v > 1e-6 * whole}
                cash = max(cash, 0.0)
                if not values:
                    continue
                seen["first_heard_of_cash"] += 1
            elif policy.target_cash_pct > 0:
                seen["cash_target"] += 1
                seen["cash_target_zero"] += cash == 0
            side: dict[str, float] = {}
            money, again = cash, True
            for visit in range(40):
                moved, left, _ = rebalanced(won_book(own, **values), policy, money, base)
                moved = {s: x for s, x in moved.items() if abs(x) > 1e-6 * whole}
                where = (visit, values, own, money, policy, moved, side)
                if visit > 0 and not again:
                    assert moved == {}, where
                if not moved:
                    break
                for s, x in moved.items():
                    assert side.setdefault(s, x) * x > 0, where
                at_most = base.max_order_fraction * whole
                again = any(x > at_most * (1 - 1e-9) for x in moved.values())
                seen["went_on"] += visit > 0
                if visit == 0 and not again:
                    seen["settled"] += 1
                    seen["settled_after_buys"] += any(x > 0 for x in moved.values())
                    seen["own_targets"] += bool(own)
                values = {s: v + moved.get(s, 0.0) for s, v in values.items()}
                values = {s: v for s, v in values.items() if v > 1e-6 * whole}
                money = max(left, 0.0)
                if not values:
                    break
            else:
                raise AssertionError(("still going after 40 visits", where))
        assert min(seen.values()) >= 40, seen

    def test_the_weight_holds_back_exactly_the_symbols_at_or_over_their_caps(self):
        # Before the orders and after them, with and without the book: "no reason" means within
        # the cap, the weight as a reason means at it or over it.
        free, held_back = 0, 0
        for hs, policy, cash, base in random_books(self.BOOKS, 127):
            moved, left, _ = rebalanced(hs, policy, cash, base)
            values = {h.symbol: h.value_krw for h in hs}
            after = {s: v + moved.get(s, 0.0) for s, v in values.items()}
            after = {s: v for s, v in after.items() if v > 1.0}
            limits = policy.limits(base)
            for now, money in ((values, cash or 0.0), (after, left)):
                for s, share in shares_of_whole(now, money).items():
                    gap = share - (80.0 if s == "SPY" else policy.max_position_weight_pct)
                    if 1e-10 < abs(gap) < 1e-6:
                        continue  # float noise decides; the exact cases are above
                    cls = "crypto" if s in COINS else "stock"
                    view = PositionView(s, cls, 1.0, now[s], now[s], share)
                    for state in (LimitState(limits), LimitState(limits, book=Book(money, now))):
                        reasons, _ = blocked_reasons(view, state)
                        by_weight = {"max_position_weight", "max_index_fund_weight"} & set(reasons)
                        assert bool(by_weight) is (gap >= -1e-10), (s, share, reasons, policy)
                        held_back += bool(by_weight)
                        free += not by_weight
        assert min(free, held_back) >= 1_000, (free, held_back)

    def test_a_class_outside_its_range_after_the_orders_never_goes_without_a_sentence(self):
        newly = 0
        for hs, policy, cash, base in random_books(self.BOOKS, 128):
            moved, left, notes = rebalanced(hs, policy, cash, base)
            values = {h.symbol: h.value_krw for h in hs}
            after = {s: v + moved.get(s, 0.0) for s, v in values.items()}
            after = {s: v for s, v in after.items() if v > 1.0}
            if not after:
                continue
            band = policy.rebalance_band_pt
            was = {c for c, x in class_drifts(values, cash, policy).items() if abs(x) > band}
            now = class_drifts(after, None if cash is None else left, policy)
            out = {c for c, x in now.items() if abs(x) > band + 1e-6}
            # Named, every one of them and no other, on the right side of its target.
            found = [
                (names.split("·"), side)
                for n in notes
                for names, side in re.findall(r"([가-힣·]+) 비중은 목표보다 (적게|많게)", n)
            ]
            got = {(name, side) for names, side in found for name in names}
            due = {(coach.CLASS_LABELS_KO[c], "적게" if now[c] < 0 else "많게") for c in out}
            assert got == due, (values, cash, policy, moved, now, notes)
            newly += bool(out - was)
        assert newly >= 40, newly


class TestAClassTheCapsPushOut:
    """AAA 800,000 and XXX 200,000: exactly on 80/20, every class inside. AAA is over its 20%
    cap, so 600,000 of it is sold: of the 400,000 left stock and coins are 50/50, 30 points
    out on both sides, put there by the orders themselves."""

    BOOK = won_book(AAA=800_000, XXX=200_000)

    @pytest.mark.parametrize("cash", [None, 0.0])
    def test_the_orders_and_the_money_left(self, cash):
        moved, left, notes = rebalanced(self.BOOK, Policy(), cash)
        assert moved == pytest.approx({"AAA": -600_000.0}) and left == pytest.approx(600_000.0)
        drift = class_drifts({"AAA": 200_000, "XXX": 200_000}, cash, Policy())
        assert drift == pytest.approx({"stock": -30.0, "crypto": 30.0})
        assert notes and "60.0%" in notes[0]

    @pytest.mark.parametrize("cash", [None, 0.0])
    def test_a_sentence_names_the_class_that_went_out(self, cash):
        # Both classes, and why: AAA, the only stock, is on its cap, so the reason is true.
        _, _, notes = rebalanced(self.BOOK, Policy(), cash)
        assert notes[1:] == (still_outside(STOCK_LESS_COIN_MORE, "cap", of_invested=True),)

    def test_asked_again_the_coin_is_left_alone(self):
        # ISSUE-136, the case it was reported with: XXX used to go 200,000 → 80,000 → 56,000.
        after = won_book(AAA=200_000, XXX=200_000)
        assert rebalanced(after, Policy(), 600_000.0)[0] == {}

    def test_the_reason_is_not_the_caps_while_a_holding_has_room(self):
        # AAA 800,000, SPY 50,000, XXX 150,000. AAA → 200,000: of the 400,000 left stock is 62.5%
        # (80 asked) and coins 37.5%. Stock's 320,000 split 200:50 is 256,000 for AAA (its cap
        # holds it at 200,000) and 64,000 for SPY: 14,000 short, inside the 20,000 band, so SPY
        # is not bought. But it stands at 5% of an 80% cap: it is not a cap that stops it.
        hs = won_book(AAA=800_000, SPY=50_000, XXX=150_000)
        moved, _, notes = rebalanced(hs, Policy(), 0.0)
        assert moved == pytest.approx({"AAA": -600_000.0})
        assert STOCK_LESS_COIN_MORE in notes[1]
        assert coach.REBALANCE_OUTSIDE_WHY_KO["cap"] not in notes[1]
        # What is missing is 70,000: 56,000 that AAA's cap keeps out and is not passed on to SPY,
        # and SPY's own 14,000. The first is the larger part, so that is the reason.
        assert notes[1] == still_outside(STOCK_LESS_COIN_MORE, "cap_rest", of_invested=True)


class TestCoinsTogetherHoldABuyBack:
    """ISSUE-137, the rule check: coins as a whole on or over their cap hold a coin's buy back.
    XXX 150,000 and YYY the rest of the coins, AAA and cash up to 1,000,000; coin cap 30%,
    symbol cap 20%, one order at most 50,000."""

    def states(self, coins: float, symbol: str = "XXX", cap: float = 30.0):
        held_won = {"AAA": 100_000.0, "XXX": 150_000.0, "YYY": coins - 150_000.0}
        now = Book(1_000_000.0 - sum(held_won.values()), held_won)
        cls = "crypto" if symbol in COINS else "stock"
        won = held_won[symbol]
        view = PositionView(symbol, cls, won / 94, 100.0, 94.0, won / 10_000)
        both = {"crypto_weight_pct": coins / 10_000, "max_crypto_weight_pct": cap}
        return view, LimitState(book=now, **both), LimitState(**both)

    @pytest.mark.parametrize(
        "coins,held_back",
        [(299_999, False), (300_000, True), (300_001, True), (330_000, True), (200_000, False)],
    )
    def test_around_the_cap(self, coins, held_back):
        view, with_book, without = self.states(coins)
        for state in (with_book, without):
            reasons, amount = blocked_reasons(view, state)
            assert reasons == (("max_crypto_weight",) if held_back else ())
            assert amount is None or not held_back
        # The before-buy check has no room to give at the same shares, and some below them
        # (targets 70/30 with stocks for the rest, so the class line is inside throughout).
        hs = won_book(AAA=1_000_000 - coins, CCC=150_000, XXX=coins - 150_000)
        policy = Policy(target_stock_pct=70, target_crypto_pct=30, rebalance_band_pt=20)
        room = pretrade(hs, None, "CCC", 1, policy=policy).room_krw
        assert (room is None or room < 1e-6) is held_back, room

    def test_under_the_cap_the_amount_is_what_the_coins_may_still_add(self):
        # 290,000 of coins: 10,000 to the cap, less than one order (50,000) and than XXX's own
        # room (200,000 − 150,000 = 50,000).
        view, with_book, _ = self.states(290_000)
        assert blocked_reasons(view, with_book) == ((), pytest.approx(10_000))

    def test_a_stock_is_not_held_back_by_the_coins(self):
        view, *both = self.states(330_000, "AAA")
        assert [blocked_reasons(view, state)[0] for state in both] == [(), ()]

    def test_both_caps_are_both_said_and_an_unknown_total_is_not(self):
        # XXX alone 21% (over 20) inside coins of 35% (over 30).
        view = PositionView("XXX", "crypto", 1.0, 210_000.0, 210_000.0, 21.0)
        state = LimitState(crypto_weight_pct=35.0, max_crypto_weight_pct=30.0)
        assert blocked_reasons(view, state)[0] == ("max_position_weight", "max_crypto_weight")
        # Unknown coin total: no coin reason is made up.
        assert blocked_reasons(view, LimitState())[0] == ("max_position_weight",)


class TestBuysStopAtTheCashTarget:
    """ISSUE-138 with a cash target, by hand: 80% stocks, 20% cash, 1,000,000 in all, so cash is
    to stay at 200,000 and the band is 50,000. No per-order maximum unless said."""

    FREE = RiskLimits(max_order_fraction=1.0)

    def ask(self, hs, cash, base=FREE):
        """The moves and the sentences, and the moves when asked again with the cash written."""
        moved, left, notes = rebalanced(hs, STOCK_80_CASH_20, cash, base)
        after = won_book(
            {h.symbol: h.target_pct for h in hs if h.target_pct is not None},
            **{h.symbol: h.value_krw + moved.get(h.symbol, 0.0) for h in hs},
        )
        again, _, _ = rebalanced(after, STOCK_80_CASH_20, left, base)
        return moved, left, notes, {s: x for s, x in again.items() if x != 0}

    def test_the_cash_above_the_target_buys_and_no_more(self):
        # SPY 600,000 of its 800,000 (its cap too): 200,000 of the 400,000 cash, all there is
        # above 200,000.
        moved, left, notes, again = self.ask(won_book(SPY=600_000), 400_000.0)
        assert moved == pytest.approx({"SPY": 200_000.0}) and left == pytest.approx(200_000.0)
        assert notes == (coach.REBALANCE_CASH_USED_KO.format(pct="20.0%"),)
        assert again == {}

    def test_cash_written_as_zero_is_raised_to_the_target_and_nothing_is_left_over(self):
        moved, left, notes, again = self.ask(won_book(SPY=1_000_000), 0.0)
        assert moved == pytest.approx({"SPY": -200_000.0}) and left == pytest.approx(200_000.0)
        assert notes == (coach.REBALANCE_CASH_RAISED_KO.format(pct="20.0%"),)
        assert again == {}

    def test_scarce_money_is_shared_by_what_each_still_needs(self):
        # Targets 40/20/10/10. SPY is 110,000 short and AAA 60,000; BBB and DDD are 40,000 above,
        # inside the band, so nothing is sold. Cash 290,000 gives 90,000: 90/170 of each need.
        own = {"SPY": 40, "AAA": 20, "BBB": 10, "DDD": 10}
        hs = won_book(own, SPY=290_000, AAA=140_000, BBB=140_000, DDD=140_000)
        moved, left, notes, again = self.ask(hs, 290_000.0)
        assert moved == pytest.approx(
            {"SPY": 110_000 * 90 / 170, "AAA": 60_000 * 90 / 170}
        )  # 58,235 and 31,765
        assert left == pytest.approx(200_000.0)
        assert notes == (coach.REBALANCE_CASH_USED_KO.format(pct="20.0%"),)
        # SPY is still 51,765 short, past the band, but the money is gone: nothing moves.
        assert again == {}


class TestWhatTheListPromises:
    """Sentences of the list read against the book they are said of (ISSUE-138 a, ISSUE-139)."""

    def test_the_rest_next_time_is_followed_by_a_next_time(self):
        # 80/20, no cash target, 5% an order, 100,000 of cash. DDD 400,000 → its cap 200,000.
        # XXX 50,000 is to be 20% of the 700,000 left: one order of 50,000, so XXX 100,000 of
        # 750,000, 50,000 short of 150,000 (band 37,500). Next time SPY is 34,615 and DDD 15,385
        # above, both inside the band: nothing is sold, so nothing is bought.
        hs = won_book(SPY=450_000, DDD=400_000, XXX=50_000)
        moved, left, notes = rebalanced(hs, Policy(), 100_000.0)
        assert moved == pytest.approx({"DDD": -200_000.0, "XXX": 50_000.0})
        after = won_book(SPY=450_000, DDD=200_000, XXX=100_000)
        again, _, _ = rebalanced(after, Policy(), left)
        assert not any(again.values())
        # Stock is 650 of 750 = 86.7% (80 + 6.7) and coins 13.3: both out. The per-order maximum
        # is why (90,000 at once would bring them nearer), but there is no next time to promise.
        more_less = ", ".join(
            coach.REBALANCE_OUTSIDE_PART_KO[side].format(classes=cls)
            for side, cls in (("above", "주식"), ("below", "코인"))
        )
        assert notes[1] == still_outside(more_less, "max_order_only", of_invested=True)

    def test_next_time_is_promised_exactly_when_the_next_list_buys(self):
        # With cash not written down the promise has to hold whether the leftover is written
        # down or not.
        promise = coach.REBALANCE_OUTSIDE_WHY_KO["max_order"]
        only = coach.REBALANCE_OUTSIDE_WHY_KO["max_order_only"]
        assert promise.startswith(only) and promise != only
        seen = {"promised": 0, "not_promised": 0, "promised_unwritten": 0}
        for hs, policy, cash, base in random_books(1_200, 139):
            moved, left, notes = rebalanced(hs, policy, cash, base)
            if not any(only in n for n in notes):
                continue
            own = {h.symbol: h.target_pct for h in hs if h.target_pct is not None}
            whole = sum(h.value_krw for h in hs) + (cash or 0.0)
            after = {h.symbol: h.value_krw + moved.get(h.symbol, 0.0) for h in hs}
            after = won_book(own, **{s: v for s, v in after.items() if v > 1e-6 * whole})
            at_most = base.max_order_fraction * whole * (1 - 1e-9)
            cut = {s for s, x in moved.items() if x >= at_most}
            following = [rebalanced(after, policy, max(left, 0.0), base)[0]]
            if cash is None:
                following.append(rebalanced(after, policy, None, base)[0])
            where = (hs, policy, cash, moved, following, notes)
            if any(promise in n for n in notes):
                assert all(any(x > 1e-6 * whole for x in m.values()) for m in following), where
                seen["promised"] += 1
                seen["promised_unwritten"] += cash is None
            else:
                goes = [any(m.get(s, 0.0) > 1e-6 * whole for s in cut) for m in following]
                assert not all(goes), where
                seen["not_promised"] += 1
        assert min(seen.values()) >= 20, seen

    def test_within_the_class_is_said_only_when_the_class_does_not_grow(self):
        seen = 0
        for hs, policy, cash, base in random_books(1_200, 140):
            moved, _, notes = rebalanced(hs, policy, cash, base)
            whole = sum(h.value_krw for h in hs) + (cash or 0.0)
            for cls, word in coach.CLASS_LABELS_KO.items():
                if any(f"{word} 전체를 늘리는 게 아니라" in n for n in notes):
                    net = sum(x for s, x in moved.items() if (s in COINS) == (cls == "crypto"))
                    assert net <= 1e-6 * whole, (hs, policy, cash, moved, notes)
                    seen += 1
        assert seen >= 40, seen

    def test_a_typed_target_kept_while_more_selling_would_only_sit_as_cash(self):
        # Stocks only, no cash target, 5% an order. AAA 900,000 (typed 5%) → its cap 200,000. BBB
        # 100,000 is to have the other 95%, up to its cap 200,000: one order of 50,000 → 150,000.
        # AAA is then far above 5% of the 350,000 left and is named. BBB is still 50,000 short
        # (band 17,500), but its buy this time is cut by the per-order maximum and 650,000 of
        # AAA's sale already sits as cash: selling more AAA now would only add to it. That is
        # what is said (ISSUE-139, risk-097's wording), not "there is no symbol to put it in".
        hs = won_book({"AAA": 5}, AAA=900_000, BBB=100_000)
        moved, left, notes = rebalanced(hs, Policy(), 0.0)
        assert moved == pytest.approx({"AAA": -700_000.0, "BBB": 50_000.0})
        assert left == pytest.approx(650_000.0)
        own = coach.REBALANCE_OWN_TARGET_KO.format(names="AAA")
        why = "지금 더 줄이면 그 돈이 현금으로만 남아서, 여기까지만 계산했어요"
        assert coach.REBALANCE_OWN_TARGET_WHY_KO["no_use"] == why
        assert f"{own}. {why}" in notes
        # The next list keeps the written 650,000 (cash target 0) and pays BBB's last 50,000 by
        # selling AAA: 150,000 and 200,000. BBB is then on its cap and nothing is left to do.
        after = won_book({"AAA": 5}, AAA=200_000, BBB=150_000)
        moved, left, notes = rebalanced(after, Policy(), left)
        assert moved == pytest.approx({"AAA": -50_000.0, "BBB": 50_000.0})
        assert f"{own}. {why}" in notes
        settled = won_book({"AAA": 5}, AAA=150_000, BBB=200_000)
        assert rebalanced(settled, Policy(), left)[0] == {}

    def test_changing_places_inside_a_class_does_not_make_the_class_grow(self):
        # 70/20/10, cash written as 0, 900,000 in all. Coins 250,000 (27.8%, above 25). XXX asks
        # 15% = 135,000: one order of 45,000. Coins may be 270,000, so YYY gives up 25,000: coins
        # end at 270,000 (30%), 20,000 more than before.
        policy = Policy(target_stock_pct=70, target_crypto_pct=20, target_cash_pct=10)
        hs = won_book({"XXX": 15}, BBB=650_000, XXX=50_000, YYY=200_000)
        moved, _, notes = rebalanced(hs, policy, 0.0)
        assert moved == pytest.approx({"BBB": -470_000.0, "XXX": 45_000.0, "YYY": -25_000.0})
        within = coach.REBALANCE_WITHIN_CLASS_KO.format(symbols="XXX", cls="코인")
        assert within not in notes


class TestAClassTargetOfZero:
    """D-042 13: 0% typed for stocks or coins means "not wanted". Outside the allowed range the
    class is sold in full; inside it is left, unsaid, and not sold to pay for buys either."""

    ALL_STOCK = Policy(target_stock_pct=100, target_crypto_pct=0, target_cash_pct=0)
    FREE = RiskLimits(max_order_fraction=1.0)

    @pytest.mark.parametrize("cash", [None, 0.0])
    @pytest.mark.parametrize("coin,sold", [(50_000, False), (50_100, True), (100_000, True)])
    def test_sold_in_full_outside_the_range_and_left_inside(self, cash, coin, sold):
        # 1,000,000 in all, band 5: exactly 5% is inside. AAA is on its cap, SPY under 80%.
        hs = won_book(SPY=800_000 - coin, AAA=200_000, XXX=coin)
        moved, left, notes = rebalanced(hs, self.ALL_STOCK, cash, self.FREE)
        assert moved == pytest.approx({"XXX": -coin} if sold else {})
        assert left == pytest.approx(coin if sold else 0.0)
        assert not any("코인 비중" in n for n in notes) and (sold or notes == ())

    def test_a_class_the_other_sells_put_outside_goes_too(self):
        # AAA 500,000 → its cap 200,000. XXX was 5% of 1,000,000, inside; of the 700,000 left it
        # is 7.1%, outside: it goes as well, now and not on the next visit.
        hs = won_book(SPY=450_000, AAA=500_000, XXX=50_000)
        moved, left, _ = rebalanced(hs, self.ALL_STOCK, 0.0, self.FREE)
        assert moved == pytest.approx({"AAA": -300_000.0, "XXX": -50_000.0})
        after = won_book(SPY=450_000, AAA=200_000)
        assert rebalanced(after, self.ALL_STOCK, left, self.FREE)[0] == {}

    def test_inside_the_range_it_does_not_pay_for_a_buy(self):
        # 80/0/20: SPY asks 70%, 100,000 short (band 50,000). Cash is on its 200,000, AAA 50,000
        # above its 10%, just inside: no money. XXX's 50,000 is 5%, inside, and stays.
        hs = won_book({"SPY": 70, "AAA": 10}, SPY=600_000, AAA=150_000, XXX=50_000)
        moved, left, _ = rebalanced(hs, STOCK_80_CASH_20, 200_000.0, self.FREE)
        assert not any(moved.values()) and left == pytest.approx(200_000.0)

    def test_stocks_at_zero(self):
        # 0/30/70: AAA is 10% and goes; XXX, 20% of 30 asked, is on its own cap.
        policy = Policy(target_stock_pct=0, target_crypto_pct=30, target_cash_pct=70)
        hs = won_book(AAA=100_000, XXX=200_000)
        moved, left, _ = rebalanced(hs, policy, 700_000.0, self.FREE)
        assert moved == pytest.approx({"AAA": -100_000.0}) and left == pytest.approx(800_000.0)
        assert order_notes(hs, policy, 700_000.0) == {"AAA": "stock_zero"}

    def test_the_row_says_which_zero_sold_it(self):
        # XXX and YYY are 20% of the whole under a coin target of 0%; YYY has a 0% of its own,
        # which is the nearer reason. AAA goes only down to its cap.
        hs = won_book({"YYY": 0}, SPY=500_000, AAA=300_000, XXX=100_000, YYY=100_000)
        moved, _, _ = rebalanced(hs, self.ALL_STOCK, None)
        assert moved == pytest.approx({"AAA": -100_000.0, "XXX": -100_000.0, "YYY": -100_000.0})
        keys = {"AAA": "to_symbol_cap", "XXX": "crypto_zero", "YYY": "own_zero"}
        assert order_notes(hs, self.ALL_STOCK, None) == keys
        # With coins wanted (80/20) only the symbol's own 0% says so.
        hs = won_book({"YYY": 0}, SPY=700_000, AAA=100_000, XXX=100_000, YYY=100_000)
        assert order_notes(hs, Policy(), None) == {"YYY": "own_zero"}

    def test_random_books(self):
        seen = {"sold_whole": 0, "left_inside": 0, "put_outside": 0, "stocks": 0, "went_on": 0}
        seen |= {"own_zero": 0, "stock_zero": 0, "crypto_zero": 0}
        for case, (hs, policy, cash, base) in enumerate(random_books(2_400, 141)):
            self.zero_remarks(hs, policy, cash, base, None, {})  # both classes wanted
            if case % 3:
                unwanted = "crypto"
                kept = {"target_stock_pct": 100 - policy.target_cash_pct, "target_crypto_pct": 0}
            else:
                unwanted = "stock"
                kept = {"target_stock_pct": 0, "target_crypto_pct": 30, "target_cash_pct": 70}
                kept["max_crypto_weight_pct"] = max(policy.max_crypto_weight_pct, 30)
            policy = dataclasses.replace(policy, **kept)
            self.zero_remarks(hs, policy, cash, base, unwanted, seen)
            own = {h.symbol: h.target_pct for h in hs if h.target_pct is not None}
            values = {h.symbol: h.value_krw for h in hs}
            members = {s for s in values if (s in COINS) == (unwanted == "crypto")}
            whole = sum(values.values()) + (cash or 0.0)
            tol = 1e-6 * whole
            side: dict[str, float] = {}
            money, again = cash, True
            for visit in range(40):
                moved, left, _ = rebalanced(won_book(own, **values), policy, money, base)
                moved = {s: x for s, x in moved.items() if abs(x) > tol}
                where = (visit, values, own, money, policy, moved, side)
                compared = money is not None and policy.target_cash_pct > 0
                assert visit == 0 or again or moved == {}, where
                before = sum(v for s, v in values.items() if s in members)
                band = policy.rebalance_band_pt / 100
                was_inside = before <= band * (whole if compared else sum(values.values()))
                values = {s: v + moved.get(s, 0.0) for s, v in values.items()}
                values = {s: v for s, v in values.items() if v > tol}
                ends = sum(v for s, v in values.items() if s in members)
                assert ends <= band * (whole if compared else sum(values.values())) + tol, where
                if ends > 0:  # left: not one of it was touched but for a typed 0% of its own
                    assert all(own.get(s) == 0 for s in moved if s in members), where
                    seen["left_inside"] += visit == 0
                elif before > 0:
                    seen["sold_whole"] += 1
                    seen["put_outside"] += was_inside and not any(own.get(s) == 0 for s in members)
                    seen["stocks"] += unwanted == "stock"
                # No cap crossed, nothing borrowed, no buy under the cash target.
                shares = shares_of_whole(values, left)
                cap = {"SPY": 80.0}
                for s, p in shares.items():
                    assert p <= cap.get(s, policy.max_position_weight_pct) + 1e-7, where
                coins = sum(p for s, p in shares.items() if s in COINS)
                assert coins <= policy.max_crypto_weight_pct + 1e-7 and left > -tol, where
                if compared and any(x > 0 for x in moved.values()):
                    assert left >= policy.target_cash_pct / 100 * whole - tol, where
                if not moved or not values:
                    break
                first_cash = policy.target_cash_pct > 0 and money is None
                side = {} if first_cash else side
                if not first_cash:
                    for s, x in moved.items():
                        assert side.setdefault(s, x) * x > 0, where
                at_most = base.max_order_fraction * whole * (1 - 1e-9)
                again = first_cash or any(x >= at_most for x in moved.values())
                seen["went_on"] += visit > 0
                money = max(left, 0.0)
            else:
                raise AssertionError(("still going after 40 visits", where))
        assert min(seen.values()) >= 20, seen

    @staticmethod
    def zero_remarks(hs, policy, cash, base, unwanted, seen) -> None:
        """The three "0%" remarks stand on the rows sold in full because of a 0%, and nowhere
        else; the symbol's own 0% goes before its class's."""
        moved, _, _ = rebalanced(hs, policy, cash, base)
        due = {}
        for h in hs:
            if moved.get(h.symbol, 0.0) > -h.value_krw * (1 - 1e-9):
                continue  # not sold in full
            if h.target_pct == 0:
                due[h.symbol] = "own_zero"
            elif (h.symbol in COINS) == (unwanted == "crypto") and unwanted is not None:
                due[h.symbol] = f"{unwanted}_zero"
        rows = order_notes(hs, policy, cash, base=base)
        got = {s: key for s, key in rows.items() if key.endswith("_zero")}
        assert got == due, (hs, policy, cash, moved, rows)
        for key in due.values():
            seen[key] = seen.get(key, 0) + 1
