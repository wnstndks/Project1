"""Buy-more / stop-loss rule checks (app/strategy/rules.py, D-027): pure functions."""

import math
import os
from datetime import date, timedelta
from itertools import pairwise

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.strategy.risk import Book, RiskLimits
from app.strategy.rules import (
    BLOCK_LABELS,
    CRYPTO_DEFAULTS,
    HOLD_LABEL_KO,
    NO_CASH_NOTE_KO,
    PROB_CAVEAT_KO,
    STATUS_LABELS,
    STOP_BASIS_LABELS_KO,
    AssetClassRule,
    LimitState,
    PositionView,
    RuleSettings,
    SymbolRule,
    bars_below_ma,
    display_symbol,
    evaluate,
    money_ko,
    over_cap_pt,
    prob_below,
    prob_below_label,
    prob_bucket_ko,
    sma,
    weight_room_ko,
)

SETTINGS = RuleSettings()
# The original defaults (10% × 3): useful where a step below the stop-loss is the point.
WIDE_STEPS = RuleSettings(add_step_pct=10.0, add_max_steps=3)
NO_LIMITS = LimitState()
START = date(2026, 1, 1)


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


def bars(closes, highs=None, start=START) -> pd.DataFrame:
    df = pd.DataFrame(
        {"date": [start + timedelta(days=i) for i in range(len(closes))], "close": closes}
    )
    if highs is not None:
        df["high"] = highs
    return df


def flat(level: float, n: int = 100) -> pd.DataFrame:
    return bars([float(level)] * n)


def position(
    price: float,
    avg_cost: float = 100.0,
    weight: float = 10.0,
    steps: int = 0,
    symbol: str = "AAPL",
    asset_class: str = "stock",
    quantity: float = 1.0,
) -> PositionView:
    return PositionView(symbol, asset_class, quantity, avg_cost, price, weight, steps)


def codes(check) -> list[str]:
    return [t.code for t in check.triggers]


# Rallied to 150, then 130: the 60-bar high is 150, the stop 120.
RALLIED = bars([100.0] * 40 + [150.0] + [130.0] * 30)


# --- stop-loss conditions --------------------------------------------------------------


def test_cut_loss_fires_at_and_below_the_threshold():
    at = evaluate(position(85.0), flat(100), SETTINGS, NO_LIMITS)
    below = evaluate(position(84.0), flat(100), SETTINGS, NO_LIMITS)
    above = evaluate(position(85.5), flat(100), SETTINGS, NO_LIMITS)
    assert at.status == below.status == "cut"
    assert "cut_loss" in codes(at) and "cut_loss" in codes(below)
    assert above.status != "cut" and "cut_loss" not in codes(above)
    assert at.levels.cut_loss_price == pytest.approx(85.0)
    assert at.triggers[0].kind == "cut" and "−15%" in at.triggers[0].detail
    assert at.label_ko == "손절선 아래" and at.chip_ko == "팔지 다시 볼 때"
    assert at.below_stop and at.stop_basis == "avg_cost"
    assert at.triggers[0].label_ko == "손절선 아래"
    assert below.triggers[0].detail == "평균단가 기준: 평균단가보다 16.0% 아래예요(손절선 −15%)"
    assert not above.below_stop


def test_trailing_stop_measures_from_the_window_high_even_in_profit():
    # +19% on cost but −20.7% from the 60-bar high.
    check = evaluate(position(119.0), RALLIED, SETTINGS, NO_LIMITS)
    assert check.status == "cut"
    assert codes(check) == ["trailing_stop"]
    assert check.levels.trailing_high == 150.0
    assert check.levels.trailing_stop_price == pytest.approx(120.0)
    # The stop-loss level is the higher of the two legs.
    assert check.levels.cut_price == pytest.approx(120.0)
    assert check.cut_distance_pct == pytest.approx((120.0 / 119.0 - 1) * 100)
    # In profit too, the label is the fact that fired, never a stop-loss or "sell".
    assert check.label_ko == "고점에서 내려옴" and check.chip_ko == "팔지 다시 볼 때"
    assert STATUS_LABELS[check.status] == "팔지 다시 볼 때"  # compatibility value
    assert check.triggers[0].label_ko == "고점에서 내려옴"
    assert check.triggers[0].detail == (
        "최근 고점 기준: 최근 60거래일 중 가장 높았던 값 150보다 20.7% 내려왔어요(손절선 −20%)"
    )
    # in profit: not "손절선 아래", not counted on home
    assert check.below_stop is False and check.stop_basis == "trailing"


def test_trailing_stop_in_a_loss_is_the_one_stop_line_below():
    # Spiked to 115 then settled at 101 (above the 60-day average); price 88 is −12% on
    # cost, so only the trailing stop (115 × 0.8 = 92) fires. The screen names one stop
    # line, 92 (the higher one, 최근 고점 기준), and the price is under it in a loss: the review
    # is "손절선 아래" and the home count reads `below_stop` (lead's live-page finding).
    closes = [100.0] * 59 + [115.0] + [101.0] * 4
    check = evaluate(position(88.0), bars(closes), SETTINGS, NO_LIMITS)
    assert codes(check) == ["trailing_stop"]
    assert check.levels.cut_price == pytest.approx(92.0)
    assert check.below_stop is True and check.stop_basis == "trailing"
    assert check.label_ko == "손절선 아래" and check.chip_ko == "팔지 다시 볼 때"
    assert check.triggers[0].label_ko == "손절선 아래"
    assert check.triggers[0].detail.startswith(
        "최근 고점 기준: 최근 60거래일 중 가장 높았던 값 115"
    )
    assert STOP_BASIS_LABELS_KO == {"avg_cost": "평균단가 기준", "trailing": "최근 고점 기준"}
    # at the average cost exactly (no loss): the trailing stop reads "고점에서 내려옴"
    even = evaluate(position(88.0, avg_cost=88.0), bars(closes), SETTINGS, NO_LIMITS)
    assert codes(even) == ["trailing_stop"] and even.below_stop is False
    assert even.label_ko == even.triggers[0].label_ko == "고점에서 내려옴"
    # under the cut-loss line too: both legs say "손절선 아래", with their basis
    deep = evaluate(position(80.0), bars(closes), SETTINGS, NO_LIMITS)
    assert codes(deep) == ["cut_loss", "trailing_stop"] and deep.below_stop
    assert [t.label_ko for t in deep.triggers[:2]] == ["손절선 아래", "손절선 아래"]
    assert deep.triggers[0].detail.startswith("평균단가 기준:")
    assert deep.triggers[1].detail.startswith("최근 고점 기준:")
    # the moving average alone never sets `below_stop`
    ma_only = evaluate(position(96.0), bars([100.0] * 65 + [90.0] * 5), SETTINGS, NO_LIMITS)
    assert codes(ma_only) == ["below_ma"] and ma_only.below_stop is False


def test_trailing_high_uses_the_high_column_and_the_current_price():
    closes = [100.0] * 60
    highs = [100.0] * 59 + [160.0]
    with_highs = evaluate(position(127.0), bars(closes, highs), SETTINGS, NO_LIMITS)
    assert with_highs.levels.trailing_high == 160.0
    assert "trailing_stop" in codes(with_highs)  # 127 < 160 × 0.8 = 128
    # A current price above every bar becomes the high: a fresh high never trips the stop.
    new_high = evaluate(position(170.0), bars(closes, highs), SETTINGS, NO_LIMITS)
    assert new_high.levels.trailing_high == 170.0
    assert new_high.status == "hold" and "trailing_stop" not in codes(new_high)


def test_trailing_window_ignores_highs_older_than_the_lookback():
    closes = [200.0] + [100.0] * 60  # the 200 is the 61st bar back
    check = evaluate(position(100.0), bars(closes), SETTINGS, NO_LIMITS)
    assert check.levels.trailing_high == 100.0
    assert check.status == "hold"
    longer = RuleSettings(trailing_lookback_days=61)
    assert evaluate(position(100.0), bars(closes), longer, NO_LIMITS).levels.trailing_high == 200.0


def test_below_ma_counts_consecutive_closes_under_the_long_average():
    five = bars([100.0] * 65 + [90.0] * 5)
    four = bars([100.0] * 65 + [90.0] * 4)
    # Price 96 keeps the other stop-loss legs and the buy-more step (95) quiet.
    hit = evaluate(position(96.0), five, SETTINGS, NO_LIMITS)
    miss = evaluate(position(96.0), four, SETTINGS, NO_LIMITS)
    assert hit.status == "cut" and codes(hit) == ["below_ma"]
    assert hit.triggers[0].label_ko == "60일 평균 아래"
    # The two counts named in plain words, never "(기준 N거래일)".
    assert hit.triggers[0].detail == "60일 평균 가격 아래로 5거래일째예요 (5거래일 이어지면 알려요)"
    assert (hit.triggers[0].run_days, hit.triggers[0].need_days) == (5, 5)
    assert "(기준" not in hit.triggers[0].detail
    assert hit.label_ko == "60일 평균 아래" and hit.chip_ko == "팔지 다시 볼 때"
    assert miss.status == "hold" and "below_ma" not in codes(miss)
    assert hit.levels.ma_long == pytest.approx((55 * 100 + 5 * 90) / 60)


def test_below_ma_uses_closes_not_the_live_price():
    # Closes are above the average; only the live quote dipped. No stop-loss on that.
    check = evaluate(position(96.0), flat(100), SETTINGS, NO_LIMITS)
    assert "below_ma" not in codes(check)


def test_bars_below_ma_helper():
    assert bars_below_ma(np.array([1.0, 2.0]), 3) is None
    closes = np.array([100.0] * 10 + [90.0, 90.0, 110.0, 90.0])
    assert bars_below_ma(closes, 5) == 1
    assert sma(closes, 2) == pytest.approx(100.0)
    assert sma(closes, 100) is None


# --- precedence -------------------------------------------------------------------------


def test_cut_wins_over_add_and_add_conditions_are_not_listed():
    # Bars at 50 put the 20-day average far below the price, so the step rule would fire.
    check = evaluate(position(84.0), flat(50), SETTINGS, NO_LIMITS)
    assert check.status == "cut"
    assert "cut_loss" in codes(check)
    assert "add_step" not in codes(check)
    # Buy-more levels are still reported for the UI.
    assert check.levels.add_price == pytest.approx(95.0)
    assert check.levels.next_add_step == 1


def test_labels_cover_every_status():
    assert set(STATUS_LABELS) == {"cut", "add", "hold"}
    assert "kill_switch" in BLOCK_LABELS and "max_position_weight" in BLOCK_LABELS
    add = evaluate(position(94.0), flat(50), SETTINGS, NO_LIMITS)
    hold = evaluate(position(100.0), flat(50), SETTINGS, NO_LIMITS)
    assert (add.status, add.label_ko, add.chip_ko) == ("add", "더 살지 볼 때", "더 살지 볼 때")
    assert STATUS_LABELS["add"] == "더 살지 볼 때"
    assert (hold.status, hold.label_ko, hold.chip_ko) == ("hold", "그대로 두기", "그대로 두기")
    assert STATUS_LABELS["hold"] == HOLD_LABEL_KO == "그대로 두기"


# --- buy-more: steps ----------------------------------------------------------------------


def test_add_step_price_moves_with_steps_done_and_stops_at_the_maximum():
    first = evaluate(position(94.0), flat(50), SETTINGS, NO_LIMITS)
    assert first.status == "add" and codes(first) == ["add_step"]
    assert first.levels.add_price == pytest.approx(95.0)
    assert first.levels.next_add_step == 1
    assert first.triggers[0].label_ko == "추가 매수 1번째 가격에 왔어요"

    second_pending = evaluate(position(94.0, steps=1), flat(50), SETTINGS, NO_LIMITS)
    assert second_pending.status == "hold"
    assert second_pending.levels.add_price == pytest.approx(90.0)
    assert second_pending.levels.next_add_step == 2
    assert second_pending.add_distance_pct == pytest.approx((90.0 / 94.0 - 1) * 100)

    second = evaluate(position(89.0, steps=1), flat(50), SETTINGS, NO_LIMITS)
    assert second.status == "add" and second.levels.next_add_step == 2

    exhausted = evaluate(position(86.0, steps=2), flat(50), SETTINGS, NO_LIMITS)
    assert exhausted.status == "hold"
    assert exhausted.levels.add_price is None
    assert exhausted.levels.next_add_step is None
    assert exhausted.add_distance_pct is None


def test_default_steps_all_sit_above_the_default_stop_loss():
    # 2 × 5% = 10% < 15%: no step can be a cut first, and the settings say so.
    assert SETTINGS.add_step_pct * SETTINGS.add_max_steps < SETTINGS.cut_loss_pct
    assert SETTINGS.validate_notes() == () and SETTINGS.warnings == ()
    for steps in (0, 1):
        check = evaluate(position(96.0, steps=steps), flat(50), SETTINGS, NO_LIMITS)
        assert check.levels.add_price > check.levels.cut_price
        assert "add_below_cut" not in codes(check)


def test_validate_notes_flag_a_last_step_below_the_stop_loss():
    (note,) = WIDE_STEPS.validate_notes()
    assert note.startswith("전역") and "−30%" in note and "−15%" in note
    assert WIDE_STEPS.warnings == WIDE_STEPS.validate_notes()
    # The crypto layer is checked on its own values when it differs from the global ones.
    crypto = RuleSettings(crypto=AssetClassRule(cut_loss_pct=8.0))
    assert [n.split(":")[0] for n in crypto.validate_notes()] == ["코인"]
    # A symbol that overrides one of the three values involved is checked too.
    symbol = RuleSettings(targets={"MSFT": SymbolRule(add_max_steps=4)})
    assert [n.split(":")[0] for n in symbol.validate_notes()] == ["MSFT"]
    quiet = RuleSettings(targets={"MSFT": SymbolRule(target_weight_pct=20.0)})
    assert quiet.validate_notes() == ()


def test_next_add_price_below_the_cut_price_is_pointed_out():
    # With 10% steps the second (−20%) is under the −15% stop-loss: the user should know.
    check = evaluate(position(95.0, steps=1), flat(50), WIDE_STEPS, NO_LIMITS)
    assert check.status == "hold"
    assert codes(check) == ["add_below_cut"]
    assert check.levels.add_price == pytest.approx(80.0)
    assert check.levels.cut_price == pytest.approx(85.0)
    # The first step (−10%) is above it: nothing to point out.
    assert "add_below_cut" not in codes(evaluate(position(95.0), flat(50), WIDE_STEPS, NO_LIMITS))
    # A trailing high can push the cut price above the step price as well.
    check = evaluate(position(125.0), RALLIED, SETTINGS, NO_LIMITS)
    assert check.status == "hold" and codes(check) == ["add_below_cut"]
    # Once the position is under review for cutting the note is moot.
    assert "add_below_cut" not in codes(evaluate(position(119.0), RALLIED, SETTINGS, NO_LIMITS))


def test_add_step_requires_the_price_above_the_short_average():
    # Price 94 is under the 20-day average (100): the step price is reached but held back.
    held = evaluate(position(94.0), flat(100), SETTINGS, NO_LIMITS)
    assert held.status == "hold"
    assert codes(held) == ["add_below_ma_short"]
    assert held.triggers[0].kind == "info"
    assert held.levels.ma_short == pytest.approx(100.0)

    without_filter = RuleSettings(add_requires_above_ma_short=False)
    assert evaluate(position(94.0), flat(100), without_filter, NO_LIMITS).status == "add"


def test_add_step_fires_only_at_or_below_the_step_price():
    assert evaluate(position(95.0), flat(50), SETTINGS, NO_LIMITS).status == "add"
    assert evaluate(position(95.5), flat(50), SETTINGS, NO_LIMITS).status == "hold"


# --- buy-more: target weight --------------------------------------------------------------


def test_below_target_weight_fires_at_the_gap_regardless_of_the_average():
    targets = {"AAPL": SymbolRule(target_weight_pct=20.0)}
    settings = RuleSettings(targets=targets)
    # Price at cost: the step price (95) is not reached, so only the weight rule can fire.
    low = evaluate(position(100.0, weight=15.0), flat(100), settings, NO_LIMITS)
    assert low.status == "add" and codes(low) == ["below_target"]
    assert low.levels.target_weight_pct == 20.0
    near = evaluate(position(100.0, weight=15.5), flat(100), settings, NO_LIMITS)
    assert near.status == "hold" and "below_target" not in codes(near)
    # No target for the symbol: the rule is off.
    other = evaluate(position(100.0, weight=1.0, symbol="MSFT"), flat(100), settings, NO_LIMITS)
    assert other.status == "hold" and other.levels.target_weight_pct is None


# --- limits ---------------------------------------------------------------------------------


def test_weight_blocks_an_add_only_at_the_cap_or_over_it():
    # ISSUE-127: inside the cap (19.3% of 20%) a smaller buy still fits, as the before-buy
    # check says, so the weight is no reason there, however little room is left.
    for weight in (15.0, 15.1, 19.3, 19.999):
        inside = evaluate(position(94.0, weight=weight), flat(50), SETTINGS, NO_LIMITS)
        assert inside.status == "add" and inside.blocked_by == (), weight
        assert inside.cap_status != "over" and inside.weight_room_pt > 0
    for weight in (20.0, 20.0 - 1e-12, 20.1, 35.0):
        full = evaluate(position(94.0, weight=weight), flat(50), SETTINGS, NO_LIMITS)
        assert full.status == "hold", weight
        assert codes(full) == ["add_step"]  # the condition stays visible
        assert full.blocked_by == ("max_position_weight",)


def test_weight_room_is_the_distance_to_the_cap():
    room = evaluate(position(100.0, weight=12.0), flat(50), SETTINGS, NO_LIMITS).weight_room_pt
    assert room == pytest.approx(8.0)
    over = evaluate(position(100.0, weight=25.0), flat(50), SETTINGS, NO_LIMITS).weight_room_pt
    assert over == 0.0
    spy = evaluate(position(100.0, weight=20.0, symbol="SPY"), flat(50), SETTINGS, NO_LIMITS)
    assert spy.weight_room_pt == pytest.approx(60.0)


def test_over_cap_is_reported_and_worded_instead_of_a_clipped_zero():
    under = evaluate(position(100.0, weight=12.0), flat(50), SETTINGS, NO_LIMITS)
    assert (under.weight_room_pt, under.over_cap_pt) == (pytest.approx(8.0), 0.0)
    # The weight beside the cap, never a gap in "%포인트" (ISSUE-100).
    assert weight_room_ko(under.weight_room_pt, under.over_cap_pt, 12.0) == (
        "지금 비중 12.0%예요. 최대 비중은 20%예요"
    )
    over = evaluate(position(100.0, weight=25.0), flat(50), SETTINGS, NO_LIMITS)
    # `weight_room_pt` keeps its old meaning (clipped at 0) for existing callers.
    assert over.weight_room_pt == 0.0 and over.over_cap_pt == pytest.approx(5.0)
    over_words = weight_room_ko(over.weight_room_pt, over.over_cap_pt, 25.0)
    assert over_words == "지금 비중 25.0%예요. 최대 비중 20%보다 많아요"
    at = evaluate(position(100.0, weight=20.0), flat(50), SETTINGS, NO_LIMITS)
    assert (at.weight_room_pt, at.over_cap_pt) == (0.0, 0.0)
    assert weight_room_ko(at.weight_room_pt, at.over_cap_pt, 20.0) == "최대 비중에 딱 닿아 있어요"
    assert over_cap_pt(position(100.0, weight=20.0, symbol="SPY"), NO_LIMITS) == 0.0
    assert weight_room_ko(None, 0.0, 12.0) is None
    # Without the weight (an older row): the verdict in words only.
    assert weight_room_ko(8.0, 0.0) == "최대 비중보다 적어요"
    assert weight_room_ko(0.0, 5.0) == "최대 비중보다 많아요"
    # Never a clipped "0.0" for a holding over its cap, never "포인트".
    assert "0.0%" not in over_words and "포인트" not in over_words
    # Where one decimal would read level with the cap, the weight gets more.
    assert weight_room_ko(0.04, 0.0, 19.96) == "최대 비중에 딱 닿아 있어요"
    assert weight_room_ko(0.06, 0.0, 19.94) == "지금 비중 19.9%예요. 최대 비중은 20%예요"
    assert weight_room_ko(0.0, 0.06, 20.06) == "지금 비중 20.1%예요. 최대 비중 20%보다 많아요"
    from app.strategy.rules import weight_cap_texts

    assert weight_cap_texts(19.96, 20.0, over=False) == ("19.96", "20")
    assert weight_cap_texts(20.04, 20.0, over=True) == ("20.04", "20")
    assert weight_cap_texts(12.5, 12.5, over=True) == ("12.5", "12.5")  # no digits help


def test_index_fund_uses_its_own_cap():
    spy = evaluate(position(94.0, weight=20.0, symbol="SPY"), flat(50), SETTINGS, NO_LIMITS)
    assert spy.status == "add" and spy.blocked_by == ()
    room = evaluate(position(94.0, weight=76.0, symbol="SPY"), flat(50), SETTINGS, NO_LIMITS)
    assert room.status == "add" and room.blocked_by == ()
    capped = evaluate(position(94.0, weight=80.0, symbol="SPY"), flat(50), SETTINGS, NO_LIMITS)
    assert capped.status == "hold" and capped.blocked_by == ("max_index_fund_weight",)


def test_tighter_limits_from_settings_apply():
    limits = LimitState(limits=RiskLimits(max_position_weight=0.10))
    check = evaluate(position(94.0, weight=10.0), flat(50), SETTINGS, limits)
    assert check.status == "hold" and check.blocked_by == ("max_position_weight",)
    inside = evaluate(position(94.0, weight=8.6), flat(50), SETTINGS, limits)
    assert inside.status == "add" and inside.blocked_by == ()


def test_kill_switch_blocks_adds_but_still_reports_cuts():
    tripped = LimitState(kill_switch_tripped=True, kill_switch_reason="max_drawdown")
    add = evaluate(position(94.0), flat(50), SETTINGS, tripped)
    assert add.status == "hold"
    assert codes(add) == ["add_step"]
    assert add.blocked_by == ("kill_switch",)
    cut = evaluate(position(84.0), flat(50), SETTINGS, tripped)
    assert cut.status == "cut" and cut.blocked_by == ("kill_switch",)


def test_book_runs_the_same_pre_trade_check_as_paper_trading():
    # No cash: the order check rejects on cash, so the add is blocked.
    broke = LimitState(book=Book(cash=0.0, positions={"AAPL": 1_000_000.0, "MSFT": 9_000_000.0}))
    check = evaluate(position(94.0, weight=10.0), flat(50), SETTINGS, broke)
    assert check.blocked_by == ("cash",) and check.status == "hold"
    assert check.add_cap_krw is None
    assert check.notes == ()

    # Cash on hand: the largest single buy is the per-order cap (5% of equity).
    funded = LimitState(book=Book(cash=10_000_000.0, positions={"AAPL": 1_000_000.0}))
    check = evaluate(position(94.0, weight=100 / 11), flat(50), SETTINGS, funded)
    assert check.status == "add" and check.blocked_by == ()
    assert check.add_cap_krw == pytest.approx(0.05 * 11_000_000)

    # Position already at the symbol cap inside the book.
    full = LimitState(book=Book(cash=8_000_000.0, positions={"AAPL": 2_000_000.0}))
    check = evaluate(position(94.0, weight=20.0), flat(50), SETTINGS, full)
    assert check.status == "hold" and check.blocked_by == ("max_position_weight",)


def test_a_room_smaller_than_one_order_cuts_the_buy_to_the_room():
    # ISSUE-127: 1,930,000 of 10,000,000 is 19.3%; one order is 500,000, the room 70,000.
    book = Book(cash=8_070_000.0, positions={"AAPL": 1_930_000.0})
    check = evaluate(position(94.0, weight=19.3), flat(50), SETTINGS, LimitState(book=book))
    assert check.status == "add" and check.blocked_by == ()
    assert check.add_cap_krw == pytest.approx(70_000.0)
    # No cash: the refusal is the cash, not the weight that only cut the order first.
    broke = Book(cash=0.0, positions={"AAPL": 1_930_000.0, "MSFT": 8_070_000.0})
    check = evaluate(position(94.0, weight=19.3), flat(50), SETTINGS, LimitState(book=broke))
    assert check.blocked_by == ("cash",) and check.add_cap_krw is None
    # The book itself at the cap: its refusal is kept whatever the weight passed in says.
    full = Book(cash=8_000_000.0, positions={"AAPL": 2_000_000.0})
    check = evaluate(position(94.0, weight=19.3), flat(50), SETTINGS, LimitState(book=full))
    assert check.status == "hold" and check.blocked_by == ("max_position_weight",)


def test_absolute_order_cap_bounds_the_add_size():
    limits = LimitState(
        limits=RiskLimits(max_order_krw=100_000.0),
        book=Book(cash=10_000_000.0, positions={"AAPL": 1_000_000.0}),
    )
    check = evaluate(position(94.0, weight=100 / 11), flat(50), SETTINGS, limits)
    assert check.add_cap_krw == pytest.approx(100_000.0)
    check = evaluate(position(94.0, weight=19.5), flat(50), SETTINGS, limits)
    assert "max_position_weight" not in check.blocked_by
    check = evaluate(position(94.0, weight=20.0), flat(50), SETTINGS, limits)
    assert "max_position_weight" in check.blocked_by


def test_missing_cash_record_is_noted():
    check = evaluate(position(100.0), flat(50), SETTINGS, NO_LIMITS)
    assert check.notes == (NO_CASH_NOTE_KO,)
    assert "현금 기록" in NO_CASH_NOTE_KO


# --- risk at the stop -----------------------------------------------------------------------


def test_risk_amount_is_the_loss_at_the_cut_price():
    check = evaluate(position(100.0, quantity=10.0), flat(50), SETTINGS, NO_LIMITS)
    assert check.levels.risk_amount == pytest.approx(150.0)  # (100 − 85) × 10
    assert check.risk_pct_equity is None and "risk_over_limit" not in codes(check)
    # A stop above the price (review already open) carries no further risk.
    assert evaluate(position(119.0), RALLIED, SETTINGS, NO_LIMITS).levels.risk_amount == 0.0


def test_risk_share_of_equity_warns_past_the_limit():
    fine = evaluate(position(100.0, quantity=10.0), flat(50), SETTINGS, NO_LIMITS, equity=10_000.0)
    assert fine.risk_pct_equity == pytest.approx(1.5)
    assert "risk_over_limit" not in codes(fine)
    over = evaluate(position(100.0, quantity=10.0), flat(50), SETTINGS, NO_LIMITS, equity=5_000.0)
    assert over.risk_pct_equity == pytest.approx(3.0)
    warn = next(t for t in over.triggers if t.code == "risk_over_limit")
    assert warn.kind == "info" and "3.0%" in warn.detail and "한도 2%" in warn.detail
    assert over.status == "hold"  # a warning, not a review
    looser = RuleSettings(max_risk_pct=5.0)
    assert "risk_over_limit" not in codes(
        evaluate(position(100.0, quantity=10.0), flat(50), looser, NO_LIMITS, equity=5_000.0)
    )
    with pytest.raises(ValueError):
        evaluate(position(100.0), flat(50), SETTINGS, NO_LIMITS, equity=0.0)


# --- asset-class layer ------------------------------------------------------------------------


def test_crypto_defaults_widen_the_stops_and_steps():
    coin = position(80.0, symbol="BTC-USD", asset_class="crypto")
    stock = position(80.0)
    assert evaluate(stock, flat(100), SETTINGS, NO_LIMITS).status == "cut"
    check = evaluate(coin, flat(100), SETTINGS, NO_LIMITS)
    assert check.status == "hold" and "cut_loss" not in codes(check)
    assert check.levels.cut_loss_price == pytest.approx(75.0)  # 25%
    assert check.levels.trailing_stop_price == pytest.approx(70.0)  # 30% of the high 100
    assert check.levels.add_price == pytest.approx(92.0)  # 8%
    at = evaluate(
        position(75.0, symbol="BTC-USD", asset_class="crypto"), flat(100), SETTINGS, NO_LIMITS
    )
    assert at.status == "cut" and at.label_ko == "손절선 아래"


def test_resolve_layers_global_crypto_symbol():
    settings = RuleSettings(targets={"BTC-USD": SymbolRule(cut_loss_pct=40.0)})
    assert settings.resolve("ETH-USD").cut_loss_pct == 15.0  # no asset class: global
    assert settings.resolve("ETH-USD", "crypto").cut_loss_pct == 25.0
    assert settings.resolve("ETH-USD", "stock").cut_loss_pct == 15.0
    assert settings.resolve("BTC-USD", "crypto").cut_loss_pct == 40.0  # symbol wins
    assert settings.resolve("BTC-USD", "crypto").add_step_pct == 8.0  # untouched: crypto
    partial = RuleSettings(crypto=AssetClassRule(trailing_drop_pct=35.0))
    assert partial.resolve("X", "crypto").cut_loss_pct == 15.0  # None falls to global
    assert partial.resolve("X", "crypto").trailing_drop_pct == 35.0
    assert AssetClassRule(25.0, 30.0, 8.0) == CRYPTO_DEFAULTS


def test_crypto_config_blank_means_global(clean_env):
    clean_env.setenv("AM_RULES_CRYPTO_CUT_LOSS_PCT", "")
    settings = RuleSettings.from_config(config())
    assert settings.crypto.cut_loss_pct is None
    assert settings.resolve("BTC-USD", "crypto").cut_loss_pct == 15.0
    assert settings.resolve("BTC-USD", "crypto").trailing_drop_pct == 30.0


# --- history ----------------------------------------------------------------------------------


def test_short_history_skips_the_moving_average_rules_but_not_the_others():
    check = evaluate(position(84.0), flat(100, n=30), SETTINGS, NO_LIMITS)
    assert check.status == "cut" and "cut_loss" in codes(check)
    assert "insufficient_history" in codes(check)
    info = next(t for t in check.triggers if t.code == "insufficient_history")
    assert info.kind == "info" and "60일 평균 가격(60일치 시세가 필요한데" in info.detail
    assert check.levels.ma_long is None
    assert check.levels.ma_short == pytest.approx(100.0)  # 30 bars are enough for 20


def test_sixty_bars_give_the_average_but_not_five_consecutive_days():
    # All 60 closes below their own average is impossible; 62 bars give 3 average points.
    check = evaluate(position(96.0), bars([100.0] * 59 + [90.0] * 3), SETTINGS, NO_LIMITS)
    assert check.levels.ma_long is not None
    assert "below_ma" not in codes(check)
    info = next(t for t in check.triggers if t.code == "insufficient_history")
    assert "64일치 시세가 필요한데 62일치만 있음" in info.detail and "봉" not in info.detail


def test_fewer_bars_than_the_short_average_withholds_the_step_add():
    check = evaluate(position(94.0), flat(100, n=10), SETTINGS, NO_LIMITS)
    assert check.status == "hold"
    assert codes(check) == ["insufficient_history"]
    assert "20일 평균 가격 위 조건(추가 매수 1번째 가격에는 왔어요)" in check.triggers[0].detail


def test_no_bars_needs_an_as_of_date():
    with pytest.raises(ValueError):
        evaluate(position(84.0), None, SETTINGS, NO_LIMITS)
    check = evaluate(position(84.0), None, SETTINGS, NO_LIMITS, as_of=date(2026, 10, 22))
    assert check.status == "cut" and check.as_of == date(2026, 10, 22)
    assert check.levels.trailing_high == 84.0


def test_as_of_is_the_last_bar_date_whatever_the_row_order():
    frame = flat(100).iloc[::-1].reset_index(drop=True)
    check = evaluate(position(100.0), frame, SETTINGS, NO_LIMITS)
    assert check.as_of == START + timedelta(days=99)
    stamped = frame.assign(date=pd.to_datetime(frame["date"]))
    assert evaluate(position(100.0), stamped, SETTINGS, NO_LIMITS).as_of == check.as_of


def test_distances_are_percent_moves_from_the_current_price():
    check = evaluate(position(100.0), flat(100), SETTINGS, NO_LIMITS)
    assert check.cut_distance_pct == pytest.approx(-15.0)
    assert check.add_distance_pct == pytest.approx(-5.0)
    assert check.status == "hold"


# --- input validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        position(0.0),
        position(float("nan")),
        position(100.0, avg_cost=0.0),
        PositionView("AAPL", "stock", 0.0, 100.0, 100.0, 10.0),
        PositionView("AAPL", "stock", 1.0, 100.0, 100.0, -1.0),
        PositionView("AAPL", "stock", 1.0, 100.0, 100.0, 10.0, -1),
    ],
)
def test_invalid_positions_fail_closed(bad):
    with pytest.raises(ValueError):
        evaluate(bad, flat(100), SETTINGS, NO_LIMITS)


def test_bars_without_a_close_column_are_rejected():
    with pytest.raises(ValueError):
        evaluate(
            position(100.0), pd.DataFrame({"date": [START], "open": [1.0]}), SETTINGS, NO_LIMITS
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cut_loss_pct": 0},
        {"cut_loss_pct": 100},
        {"add_step_pct": -1},
        {"add_max_steps": -1},
        {"ma_long": 1},
        {"below_ma_days": 0},
        {"max_risk_pct": 0},
        {"crypto": AssetClassRule(cut_loss_pct=100.0)},
        {"targets": {"AAPL": SymbolRule(target_weight_pct=0.0)}},
    ],
)
def test_rule_settings_reject_nonsense(kwargs):
    with pytest.raises(ValueError):
        RuleSettings(**kwargs)


# --- settings -------------------------------------------------------------------------------


def test_defaults_match_config_defaults(clean_env):
    assert RuleSettings.from_config(config()) == RuleSettings()
    assert RuleSettings().add_step_pct == 5.0 and RuleSettings().add_max_steps == 2
    assert RuleSettings().crypto == CRYPTO_DEFAULTS and RuleSettings().max_risk_pct == 2.0


def test_config_values_change_the_check(clean_env):
    clean_env.setenv("AM_RULES_CUT_LOSS_PCT", "10")
    clean_env.setenv("AM_RULES_ADD_MAX_STEPS", "1")
    clean_env.setenv("AM_RULES_ADD_REQUIRES_ABOVE_MA_SHORT", "false")
    clean_env.setenv("AM_RULES_MAX_RISK_PCT", "5")
    tight = RuleSettings.from_config(config())
    assert tight.cut_loss_pct == 10.0 and tight.add_max_steps == 1
    assert tight.add_requires_above_ma_short is False and tight.max_risk_pct == 5.0
    assert evaluate(position(90.0), flat(100), tight, NO_LIMITS).status == "cut"
    assert evaluate(position(90.0), flat(100), SETTINGS, NO_LIMITS).status != "cut"
    # One step only, and no average filter: the step fires under the average, then no more.
    assert evaluate(position(94.0), flat(100), tight, NO_LIMITS).status == "add"
    assert evaluate(position(94.0, steps=1), flat(100), tight, NO_LIMITS).levels.add_price is None


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("AM_RULES_CUT_LOSS_PCT", "150"),
        ("AM_RULES_CUT_LOSS_PCT", "0"),
        ("AM_RULES_ADD_MAX_STEPS", "-1"),
        ("AM_RULES_MA_LONG", "1"),
        ("AM_RULES_CRYPTO_CUT_LOSS_PCT", "0"),
        ("AM_RULES_MAX_RISK_PCT", "100"),
    ],
)
def test_config_rejects_out_of_range_values(clean_env, key, value):
    clean_env.setenv(key, value)
    with pytest.raises(ValidationError):
        config()


def test_per_symbol_overrides_apply_to_that_symbol_only():
    settings = RuleSettings(targets={"AAPL": SymbolRule(cut_loss_pct=5.0, add_max_steps=0)})
    aapl = evaluate(position(95.0), flat(50), settings, NO_LIMITS)
    msft = evaluate(position(95.0, symbol="MSFT"), flat(50), settings, NO_LIMITS)
    assert aapl.status == "cut" and aapl.levels.cut_loss_price == pytest.approx(95.0)
    assert aapl.levels.add_price is None
    assert msft.status == "add" and msft.levels.cut_loss_price == pytest.approx(85.0)
    assert msft.levels.add_price == pytest.approx(95.0)


def test_from_config_takes_targets_from_the_caller(clean_env):
    settings = RuleSettings.from_config(config(), {"BTC-USD": SymbolRule(target_weight_pct=10.0)})
    assert settings.resolve("BTC-USD").target_weight_pct == 10.0
    assert settings.resolve("ETH-USD").target_weight_pct is None


# --- forecast range as a reference ---------------------------------------------------------


def test_prob_below_matches_the_quantiles():
    base, p10, p50, p90 = 100.0, 90.0, 100.0, 115.0
    assert prob_below(p50, base, p10, p50, p90) == pytest.approx(0.5)
    assert prob_below(p10, base, p10, p50, p90) == pytest.approx(0.1)
    assert prob_below(p90, base, p10, p50, p90) == pytest.approx(0.9)


def test_prob_below_is_monotone_and_clipped_in_the_tails():
    args = (100.0, 90.0, 101.0, 115.0)
    levels = [40.0, 60.0, 80.0, 90.0, 95.0, 101.0, 108.0, 115.0, 130.0, 200.0, 500.0]
    probs = [prob_below(x, *args) for x in levels]
    assert all(a <= b for a, b in pairwise(probs))
    assert probs[0] == 0.01 and probs[-1] == 0.99
    # Just outside a quantile the slope continues instead of jumping to the clip.
    assert 0.01 < prob_below(88.0, *args) < 0.1
    assert 0.9 < prob_below(118.0, *args) < 0.99


def test_prob_below_interpolates_in_log_space():
    # Midpoint in log space between p10 and p50 maps to 0.3.
    base, p10, p50, p90 = 100.0, 80.0, 100.0, 120.0
    mid = math.exp((math.log(0.8) + math.log(1.0)) / 2) * base
    assert prob_below(mid, base, p10, p50, p90) == pytest.approx(0.3)


def test_prob_below_returns_none_for_bad_inputs():
    assert prob_below(100.0, 100.0, 110.0, 100.0, 120.0) is None  # out of order
    assert prob_below(0.0, 100.0, 90.0, 100.0, 110.0) is None
    assert prob_below(100.0, 100.0, float("nan"), 100.0, 110.0) is None
    assert prob_below(100.0, -1.0, 90.0, 100.0, 110.0) is None


def test_prob_below_handles_a_degenerate_quantile_pair():
    # q10 == q50: everything strictly below is at most 0.1, the point itself 0.5.
    assert prob_below(99.0, 100.0, 100.0, 100.0, 110.0) == pytest.approx(0.1)
    assert prob_below(100.0, 100.0, 100.0, 100.0, 110.0) == pytest.approx(0.5)
    expected = 0.5 + 0.4 * (math.log(1.05) / math.log(1.10))
    assert prob_below(105.0, 100.0, 100.0, 100.0, 110.0) == pytest.approx(expected)


def test_prob_below_label_is_an_interval_in_words_never_a_number():
    args = (100.0, 90.0, 100.0, 115.0)
    lead = "1개월 뒤 손절선 아래로 끝날 가능성: "
    assert prob_below_label(100.0, *args) == lead + "중간(10번 중 3~6번)"  # 0.5
    assert prob_below_label(90.0, *args) == lead + "낮은 편(10번 중 1~3번)"  # 0.1
    assert prob_below_label(92.0, *args) == lead + "낮은 편(10번 중 1~3번)"  # 0.18
    assert prob_below_label(115.0, *args) == lead + "높은 편(10번 중 6~9번)"  # 0.9
    # Bucket edges: below 0.3 is low, 0.3 up to below 0.6 middle, from 0.6 high.
    for p, words in ((0.29, "낮은 편"), (0.3, "중간"), (0.59, "중간"), (0.6, "높은 편")):
        # Level whose interpolated probability is p (between q10 and q50: linear in log).
        x = math.log(90.0 / 100.0) + (p - 0.1) / 0.4 * (0.0 - math.log(90.0 / 100.0))
        if p > 0.5:
            x = (p - 0.5) / 0.4 * math.log(115.0 / 100.0)
        level = 100.0 * math.exp(x)
        assert prob_below(level, *args) == pytest.approx(p)
        assert prob_bucket_ko(level * (1 + 1e-12), *args).startswith(words), p
    # Outside the forecast range the extrapolation is named, never shown.
    assert prob_below_label(89.0, *args) == lead + "아주 낮은 편(10번 중 1번 미만)"
    assert prob_below_label(50.0, *args) == lead + "아주 낮은 편(10번 중 1번 미만)"
    assert prob_below_label(116.0, *args) == lead + "아주 높은 편(10번 중 9번 넘게)"
    assert prob_below_label(500.0, *args) == lead + "아주 높은 편(10번 중 9번 넘게)"
    assert prob_below_label(100.0, 100.0, 110.0, 100.0, 120.0) is None
    assert prob_bucket_ko(100.0, 100.0, 110.0, 100.0, 120.0) is None
    # Other horizons and levels keep the same shape.
    assert prob_below_label(100.0, *args, horizon_ko="1주 뒤", level_ko="추가 매수 가격") == (
        "1주 뒤 추가 매수 가격 아래로 끝날 가능성: 중간(10번 중 3~6번)"
    )
    # No bare probability anywhere: no "%" in the words, no "두 배" in the caveat.
    words = [prob_below_label(x, *args) for x in (50.0, 90.0, 100.0, 115.0, 500.0)]
    for text in words + [PROB_CAVEAT_KO]:
        assert "%" not in text and "두 배" not in text and "확률" not in text
    assert "종가 기준" in PROB_CAVEAT_KO


# --- wording (plan L-7: one name per concept) ---------------------------------------------

# Second names for a concept the screen already names one way, and words a first-time
# investor does not know ("상한" in any of them, the per-order cap included).
OLD_NAMES = ("봉", "손절가", "손절 기준", "손절 검토 가격", "상한", "벤치마크", "%p", "AM_")


def test_every_rule_sentence_uses_one_name_per_concept():
    targets = {"AAPL": SymbolRule(target_weight_pct=30.0)}
    checks = [
        evaluate(position(84.0), flat(100, n=30), SETTINGS, NO_LIMITS),  # cut_loss + short
        evaluate(position(96.0), bars([100.0] * 59 + [90.0] * 3), SETTINGS, NO_LIMITS),
        evaluate(position(125.0), RALLIED, SETTINGS, NO_LIMITS),  # add_below_cut
        evaluate(position(119.0), RALLIED, SETTINGS, NO_LIMITS),  # trailing stop
        evaluate(position(94.0), flat(100), SETTINGS, NO_LIMITS),  # add held below ma
        evaluate(position(94.0, weight=20.0), flat(50), SETTINGS, NO_LIMITS),  # blocked
        evaluate(position(100.0, weight=5.0), flat(100), RuleSettings(targets=targets), NO_LIMITS),
        evaluate(position(90.0, quantity=100.0), flat(100), SETTINGS, NO_LIMITS, equity=10_000.0),
        evaluate(position(94.0, weight=15.0), flat(50), SETTINGS, NO_LIMITS, as_of=None),
    ]
    found = {t.code for c in checks for t in c.triggers}
    assert {
        "cut_loss",
        "trailing_stop",
        "add_below_cut",
        "add_below_ma_short",
        "below_target",
        "insufficient_history",
        "risk_over_limit",
    } <= found
    text = " ".join(f"{t.label_ko} {t.detail}" for c in checks for t in c.triggers)
    text += " ".join(n for c in checks for n in c.notes)
    text += " ".join(BLOCK_LABELS.values()) + " ".join(WIDE_STEPS.validate_notes())
    for word in OLD_NAMES:
        assert word not in text, word
    cut = next(t for t in checks[0].triggers if t.code == "cut_loss")
    assert cut.label_ko == "손절선 아래" and "손절선 −15%" in cut.detail
    trail = next(t for t in checks[3].triggers if t.code == "trailing_stop")
    assert "최근 60거래일 중 가장 높았던 값" in trail.detail
    # Sell reviews are named by the fact, never "검토"/"매도"/"이탈" (read as "sell!").
    labels = " ".join(f"{c.label_ko} {c.chip_ko}" for c in checks)
    labels += " ".join(STATUS_LABELS.values())
    labels += " ".join(t.label_ko + t.detail for c in checks for t in c.triggers)
    labels += " ".join(RuleSettings(add_step_pct=10.0, add_max_steps=3).validate_notes())
    for word in ("손절 검토", "매도 검토", "이익 보전", "추세 이탈", "손절 검토가 먼저"):
        assert word not in labels, word
    # one name per thing on the beginner page: no "봉", "N일선", "이동평균", "회차",
    # "분할매수", "손절선 도달" or "고점 대비 하락" in what the card shows (app2's request)
    words = ("일선", "이동평균", "회차", "분할매수", "손절선 도달", "고점 대비 하락", "추매")
    for word in words:
        assert word not in labels + text, word
    assert "추매" not in NO_CASH_NOTE_KO and "추매" not in " ".join(STATUS_LABELS.values())
    assert BLOCK_LABELS["max_position_weight"] == "한 종목 최대 비중"
    target = next(t for t in checks[6].triggers if t.code == "below_target")
    # The two weights side by side, never "%포인트" (ISSUE-100).
    assert target.detail.endswith("보다 5% 이상 적어요") and "포인트" not in target.detail


def test_coin_detail_counts_days_and_names_prices_in_the_position_currency():
    # A coin (CCC-USD) trades every day: its closes are "일", never "거래일".
    closes = [100.0] * 59 + [115.0] + [101.0] * 4
    # coins use the wider 30% drop from the high: 78 is 32.2% under 115, above the 25% stop
    coin = PositionView("CCC-USD", "crypto", 1.0, 100.0, 78.0, 10.0, 0, "USD")
    check = evaluate(coin, bars(closes), SETTINGS, NO_LIMITS)
    trail = next(t for t in check.triggers if t.code == "trailing_stop")
    assert trail.detail.startswith("최근 고점 기준: 최근 60일 중 가장 높았던 값 $115.00보다")
    assert "거래일" not in trail.detail
    # a stock in USD names the high like the stop line, "$359.98"
    stock = PositionView("AAA", "stock", 1.0, 400.0, 271.0, 10.0, 0, "USD")
    rally = bars([300.0] * 59 + [359.98] + [300.0] * 4)
    s = evaluate(stock, rally, SETTINGS, NO_LIMITS)
    st = next(t for t in s.triggers if t.code == "trailing_stop")
    assert "최근 60거래일 중 가장 높았던 값 $359.98보다 24.7% 내려왔어요" in st.detail
    # a coin bought in won: "N원"
    krw = PositionView("BBB-USD", "crypto", 1.0, 70_000.0, 65_000.0, 10.0, 0, "KRW")
    k = evaluate(krw, bars([100_000.0] * 64), SETTINGS, NO_LIMITS)
    kt = next(t for t in k.triggers if t.code == "trailing_stop")
    assert "가장 높았던 값 100,000원보다" in kt.detail
    # no currency given: a bare number, as before
    bare = evaluate(position(88.0), bars(closes), SETTINGS, NO_LIMITS)
    assert "가장 높았던 값 115보다" in bare.triggers[0].detail
    assert money_ko(359.98, "USD") == "$359.98" and money_ko(52_000_000, "KRW") == "52,000,000원"
    with pytest.raises(ValueError):
        money_ko(1.0, "EUR")
    # a ticker in a sentence is the name the reader sees
    assert display_symbol("CCC-USD") == "CCC" and display_symbol("AAA") == "AAA"
    assert display_symbol("KRW-CCC") == "CCC"
    notes = RuleSettings(
        targets={"CCC-USD": SymbolRule(add_step_pct=10.0, add_max_steps=3)}
    ).validate_notes()
    assert any(n.startswith("CCC: ") for n in notes) and not any("CCC-USD" in n for n in notes)


# --- no ASCII dash before a number in what the screen shows (ISSUE-085) ---------------------


def _strings(value):
    """Every string inside a result: dataclass fields, mappings and sequences, recursively."""
    import dataclasses

    if isinstance(value, str):
        yield value
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for f in dataclasses.fields(value):
            yield from _strings(getattr(value, f.name))
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list | tuple):
        for v in value:
            yield from _strings(v)


def test_rule_sentences_never_put_an_ascii_dash_before_a_number():
    """Over prices from far below to far above the average cost and the recent high, in each
    currency and with the weight over its cap, no shown string has "-12.3" (an ASCII dash
    reads as a dash, the app writes "−"), and the `*_KO` constants end their sentences."""
    import re

    from app.strategy import rules as rules_module

    hyphen_number = re.compile(r"(?<![A-Za-z0-9])-\d")
    run_on = re.compile(
        r"(?:어요|아요|에요|예요|해요|돼요|워요|니다|세요|져요|봐요|줘요)\s+[가-힣]"
    )
    constants = [
        (name, s)
        for name in dir(rules_module)
        if name.endswith("_KO")
        for s in _strings(getattr(rules_module, name))
    ]
    assert constants
    for name, s in constants:
        assert hyphen_number.search(s) is None, (name, s)
        assert run_on.search(s) is None, (name, s)
    capped = LimitState(limits=RiskLimits(max_position_weight=0.2))
    seen = 0
    for history in (flat(100), RALLIED, bars([100.0] * 59 + [90.0] * 3)):
        for price in (40.0, 70.0, 84.0, 85.0, 94.0, 99.9, 100.0, 119.0, 125.0, 160.0):
            for currency in (None, "USD", "KRW"):
                for weight, limits in ((10.0, NO_LIMITS), (35.0, capped)):
                    view = PositionView("AAA", "stock", 3.0, 100.0, price, weight, 1, currency)
                    check = evaluate(view, history, WIDE_STEPS, limits, equity=10_000.0)
                    for text in _strings(check):
                        seen += 1
                        assert hyphen_number.search(text) is None, text
    assert seen > 100
    assert rules_module.signed_ko(-0.04) == "0.0" and rules_module.signed_ko(-7.25) == "−7.2"


# --- the short moving average is shorter than the long one (ISSUE-089) -----------------------


def test_reversed_or_equal_moving_averages_are_refused_globally():
    from dataclasses import replace

    from app.strategy.rules import MovingAverageOrderError

    assert issubclass(MovingAverageOrderError, ValueError)
    for short, long in ((200, 20), (60, 60), (21, 20), (2, 2)):
        with pytest.raises(MovingAverageOrderError) as info:
            RuleSettings(ma_short=short, ma_long=long)
        message = str(info.value)
        assert "전역" in message and str(short) in message and str(long) in message, message
        e = info.value
        assert (e.scope, e.symbol, e.short, e.long, e.scope_ko) == (
            "global",
            None,
            short,
            long,
            "전역",
        )
    # Changing one of the two later is checked the same way (`replace` re-runs the check).
    with pytest.raises(MovingAverageOrderError):
        replace(RuleSettings(), ma_long=20)
    with pytest.raises(MovingAverageOrderError):
        replace(RuleSettings(), ma_short=60)
    # From the settings, too (`Settings` itself refuses the pair at startup; `model_copy`
    # skips that validation, so this reaches the rules' own check).
    unchecked = Settings(_env_file=None).model_copy(
        update={"rules_ma_short": 60, "rules_ma_long": 20}
    )
    with pytest.raises(MovingAverageOrderError):
        RuleSettings.from_config(unchecked)
    # The edge just inside: short = long − 1.
    for long in (3, 20, 60, 200):
        r = RuleSettings(ma_short=long - 1, ma_long=long).resolve("AAA")
        assert (r.ma_short, r.ma_long) == (long - 1, long)


def test_moving_average_order_is_checked_on_every_resolved_layer():
    """The order holds for the values in use after global → coin → symbol overrides. The
    override layers have no moving-average fields today, so a reversal can only come from the
    global pair; the per-layer check is what catches one if a layer gains them."""
    from dataclasses import fields

    from app.strategy.rules import MovingAverageOrderError, ResolvedRule, check_moving_average_order

    for layer in (SymbolRule, AssetClassRule):
        assert not {f.name for f in fields(layer)} & {"ma_short", "ma_long"}, layer
    s = RuleSettings(
        ma_short=59,
        ma_long=60,
        targets={"AAA": SymbolRule(cut_loss_pct=10.0), "BTC-USD": SymbolRule(add_step_pct=9.0)},
        crypto=AssetClassRule(cut_loss_pct=30.0),
    )
    for symbol in ("", "AAA", "BTC-USD", "NVDA"):
        for cls in (None, "stock", "crypto"):
            r = s.resolve(symbol, cls)
            assert r.ma_short < r.ma_long, (symbol, cls)
    base = s.resolve("AAA")
    # A symbol whose resolved pair is reversed (global 20/60, the symbol's long 10): refused
    # with that symbol's name.
    with pytest.raises(MovingAverageOrderError) as info:
        check_moving_average_order(replace_rule(base, ma_short=20, ma_long=10), "symbol", "BTC-USD")
    e = info.value
    assert (e.scope, e.symbol, e.short, e.long, e.scope_ko) == ("symbol", "BTC-USD", 20, 10, "BTC")
    assert str(e) == "BTC 규칙의 짧은 평균 기간(20일)이 긴 평균 기간(10일)보다 짧아야 해요"
    # The coin layer: refused with "코인", equal counts too.
    with pytest.raises(MovingAverageOrderError) as info:
        check_moving_average_order(replace_rule(base, ma_short=20, ma_long=20), "crypto")
    e = info.value
    assert (e.scope, e.symbol, e.scope_ko) == ("crypto", None, "코인") and "코인" in str(e)
    # Just inside passes.
    check_moving_average_order(replace_rule(base, ma_short=19, ma_long=20), "symbol", "AAA")
    assert isinstance(base, ResolvedRule)


def replace_rule(rule, **changes):
    from dataclasses import replace

    return replace(rule, **changes)


def test_default_and_preset_moving_averages_pass_the_order_check():
    from app.strategy import coach

    settings = Settings(_env_file=None)
    base = RuleSettings.from_config(settings)
    assert base.ma_short < base.ma_long
    assert RuleSettings().ma_short < RuleSettings().ma_long
    for name in coach.PRESETS:
        r = coach.preset_rule_settings(name, settings, base)
        assert r.ma_short < r.ma_long, name
        for symbol, cls in (("", None), ("", "crypto"), ("AAA", "stock")):
            resolved = r.resolve(symbol, cls)
            assert resolved.ma_short < resolved.ma_long, (name, symbol, cls)


def test_settings_refuse_reversed_moving_averages_at_startup_without_printing_values():
    """ISSUE-089 at startup: `AM_RULES_MA_SHORT` ≥ `AM_RULES_MA_LONG` fails like any other bad
    setting, naming the settings but not their values (hide_input_in_errors)."""
    import re

    for short, long in ((60, 60), (200, 20), (61, 60)):
        with pytest.raises(ValidationError) as info:
            Settings(_env_file=None, rules_ma_short=short, rules_ma_long=long)
        text = re.sub(r"https?://\S+", "", str(info.value))  # the docs link holds a version
        assert "AM_RULES_MA_SHORT" in text and "AM_RULES_MA_LONG" in text, text
        for value in {short, long}:
            assert re.search(rf"(?<!\d){value}(?!\d)", text) is None, (value, text)
    # Defaults and the edge just inside start.
    s = Settings(_env_file=None)
    assert s.rules_ma_short < s.rules_ma_long
    assert Settings(_env_file=None, rules_ma_short=59, rules_ma_long=60).rules_ma_short == 59


def test_below_ma_detail_counts_a_coin_in_days_and_names_both_counts():
    """The run so far and the run the rule waits for, in plain words: "거래일" for a stock,
    "일" for a coin, never "(기준 N…)" (the screen used to re-read that with a pattern)."""
    closes = [100.0] * 65 + [90.0] * 7
    coin = PositionView("CCC-USD", "crypto", 1.0, 100.0, 96.0, 10.0, 0, "USD")
    check = evaluate(coin, bars(closes), SETTINGS, NO_LIMITS)
    trigger = next(t for t in check.triggers if t.code == "below_ma")
    assert trigger.detail == "60일 평균 가격 아래로 7일째예요 (5일 이어지면 알려요)"
    assert (trigger.run_days, trigger.need_days) == (7, 5)
    assert "거래일" not in trigger.detail
    # Other triggers carry no counts.
    assert all(t.run_days is None for t in check.triggers if t.code != "below_ma")


# --- one share and one verdict against the cap (ISSUE-123) --------------------------------------


def test_cap_status_is_over_above_the_cap_and_near_above_its_last_tenth():
    for weight, expected in (
        (17.9, "ok"),
        (18.0, "ok"),  # exactly 90% of the 20% cap
        (18.01, "warn"),
        (20.0, "warn"),  # exactly on the cap
        (20.0 + 1e-12, "warn"),  # float noise is not "over"
        (20.02, "over"),
    ):
        check = evaluate(position(100.0, weight=weight), flat(100), SETTINGS, NO_LIMITS)
        assert check.cap_status == expected, weight
        assert (check.over_cap_pt > 0) == (expected == "over")
    # "조심스럽게" (10%): 8.5 is 1.5 points under the cap and not near it.
    ten = LimitState(limits=RiskLimits(max_position_weight=0.10))
    assert evaluate(position(100.0, weight=8.5), flat(100), SETTINGS, ten).cap_status == "ok"
    assert evaluate(position(100.0, weight=9.2), flat(100), SETTINGS, ten).cap_status == "warn"


def test_weight_sentence_names_the_whole_when_cash_is_in_it():
    assert weight_room_ko(3.3, 0.0, 16.7, includes_cash=True) == (
        "현금까지 넣은 전체의 16.7%예요. 최대 비중은 20%예요"
    )
    assert weight_room_ko(0.0, 5.0, 25.0, includes_cash=True) == (
        "현금까지 넣은 전체의 25.0%예요. 최대 비중 20%보다 많아요"
    )
    at = weight_room_ko(0.0, 0.0, 20.0, includes_cash=True)
    assert at == "현금까지 넣은 전체로 보면 최대 비중에 딱 닿아 있어요"
    # Any excess says so, as the verdict does; one no figure can show is said in words.
    assert weight_room_ko(0.0, 0.02, 20.02) == "지금 비중 20.02%예요. 최대 비중 20%보다 많아요"
    assert weight_room_ko(0.0, 0.0002, 20.0002) == "최대 비중 20%를 아주 조금 넘어요"


def test_own_target_is_read_on_its_own_base_and_the_note_knows_about_cash():
    from dataclasses import replace

    from app.strategy.rules import CASH_ELSEWHERE_NOTE_KO

    rules = RuleSettings(targets={"AAPL": SymbolRule(target_weight_pct=30.0)})

    def detail(view):
        found = evaluate(view, flat(100), rules, NO_LIMITS).triggers
        return next((t.detail for t in found if t.code == "below_target"), None)

    # 14% of everything with cash in it, 28% of the holdings: not below a 30% target (gap 5).
    view = replace(position(100.0, weight=14.0), includes_cash=True, target_share_pct=28.0)
    assert detail(view) is None
    low = detail(replace(view, target_share_pct=20.0))
    assert low == "가진 종목 안에서 지금 비중 20.0% · 목표 30%보다 5% 이상 적어요"
    whole = detail(replace(view, target_share_pct=None))
    assert whole.startswith("현금까지 넣은 전체에서 지금 비중 14.0% · ")
    assert detail(position(100.0, weight=14.0)).startswith("지금 비중 14.0% · ")
    with pytest.raises(ValueError):
        evaluate(replace(view, target_share_pct=-1.0), flat(100), rules, NO_LIMITS)
    check = evaluate(view, flat(100), rules, LimitState(cash_recorded=True))
    assert check.notes == (CASH_ELSEWHERE_NOTE_KO,)


def test_coins_at_their_cap_together_hold_back_a_coin_add():
    """ISSUE-137: coins 35% of 30% gave no room in the before-buy check while the symbol
    screen showed a buy-more with no reason. The verdict is the symbol cap's: at it or over."""
    from dataclasses import replace

    coin = position(90.0, weight=5.0, symbol="XXX", asset_class="crypto")  # past the 8% step
    for together in (30.0, 30.0 - 1e-12, 35.0):
        limits = LimitState(crypto_weight_pct=together, max_crypto_weight_pct=30.0)
        held = evaluate(coin, flat(50), SETTINGS, limits)
        assert held.status == "hold" and codes(held) == ["add_step"], together
        assert held.blocked_by == ("max_crypto_weight",) and held.add_cap_krw is None
        assert BLOCK_LABELS["max_crypto_weight"] == "코인 전체 최대 비중"
        # A stock is not held back by the coins.
        stock = evaluate(
            replace(coin, symbol="AAA", asset_class="stock"), flat(50), SETTINGS, limits
        )
        assert stock.status == "add" and stock.blocked_by == ()
    # Under the coins' cap, or with it not known, nothing changes.
    for limits in (
        LimitState(crypto_weight_pct=29.9, max_crypto_weight_pct=30.0),
        LimitState(crypto_weight_pct=35.0),
        NO_LIMITS,
    ):
        free = evaluate(coin, flat(50), SETTINGS, limits)
        assert free.status == "add" and free.blocked_by == ()
    # With a book the amount is not given either: the coins have no room.
    book = Book(1_000.0, {"XXX": 350.0, "AAA": 650.0})
    limits = LimitState(book=book, crypto_weight_pct=35.0 / 2, max_crypto_weight_pct=15.0)
    held = evaluate(coin, flat(50), SETTINGS, limits)
    assert held.blocked_by == ("max_crypto_weight",) and held.add_cap_krw is None
    # The kill switch is still said first.
    both = evaluate(coin, flat(50), SETTINGS, replace(limits, kill_switch_tripped=True))
    assert both.blocked_by == ("kill_switch", "max_crypto_weight")


def test_a_coin_add_is_no_larger_than_what_the_coins_together_have_room_for():
    """ISSUE-138 (b): coins 29% of 30% leave 1% of the whole, less than one order and less
    than the coin's own room; stocks keep theirs."""
    from dataclasses import replace

    book = Book(660_000.0, {"XXX": 150_000.0, "YYY": 140_000.0, "AAA": 50_000.0})
    coin = position(90.0, weight=15.0, symbol="XXX", asset_class="crypto")
    stock = replace(coin, symbol="AAA", asset_class="stock", weight_pct=5.0)
    limits = LimitState(book=book, crypto_weight_pct=29.0, max_crypto_weight_pct=30.0)
    assert evaluate(coin, flat(50), SETTINGS, limits).add_cap_krw == pytest.approx(10_000.0)
    assert evaluate(stock, flat(50), SETTINGS, limits).add_cap_krw == pytest.approx(50_000.0)
    # With more room than one order of 5%, the order is the limit as before.
    free = replace(limits, crypto_weight_pct=20.0)
    assert evaluate(coin, flat(50), SETTINGS, free).add_cap_krw == pytest.approx(50_000.0)
