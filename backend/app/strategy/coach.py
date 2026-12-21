"""Portfolio coach: checks of the user's own investment policy (DECISIONS.md D-033).

This is not a strategy and not a signal. The forecaster has no verified edge, so nothing here
says what will go up. The coach takes the policy the user wrote down (asset class targets,
caps, the drawdown they can bear, a goal) and reports where today's holdings stand against it:
weights, concentration, how much the current mix moved in the past, the orders a rebalance to
the targets would mean (sizes and what blocks them, never placed), and habits seen in the
trade log. Every past-data figure carries its window; the UI adds "past results do not
guarantee the future".

Pure functions: no database, no network, no HTTP. Amounts are KRW floats, weights are percent
of equity unless a name says `fraction`. Invalid input (NaN, negative quantities, an empty
frame) fails closed with ValueError, as in `risk.py`. No new symbol is ever introduced: targets
are built only over the holdings passed in, and an asset class the user wants but does not
hold is left out of the class targets, the held classes scaled back to 100 (D-042 4), with a
note that names nothing to buy.

Korean labels live at the top of the module and are used as they are by the service and the
UI (`src/lib/coach.ts`); they avoid "추천·사세요·파세요·오를·예상 수익" by rule.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, localcontext
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from app.forecast.aggregate import correlation
from app.forecast.panel import AssetClass
from app.strategy.caps import NEAR_LIMIT, PCT_TOL, holding_shares, limit_status
from app.strategy.risk import (
    EPS,
    MIN_ORDER_SHARE,
    Book,
    Order,
    OrderDecision,
    RiskLimits,
    apply_decision,
    cap_weights,
    check_order,
    max_drawdown,
)

if TYPE_CHECKING:
    from app.config import Settings
    from app.strategy.rules import RuleSettings

Grid = Literal["stock", "all"]
Severity = Literal["warn", "info"]
TargetSource = Literal["symbol", "remainder", "scaled", "class_zero"]
CheckStatus = Literal["ok", "warn", "over", "unknown"]
Effect = Literal["worse", "same", "better", "unknown"]

# Trading days per year by return grid (D-033): stock sessions, or every calendar day when
# only coins are held.
PERIODS_PER_YEAR: dict[Grid, int] = {"stock": 252, "all": 365}
# The project's own strategy limit (D-002); a looser personal tolerance is allowed but noted.
PROJECT_MAX_DRAWDOWN_PCT = 20.0
CLASSES: tuple[str, ...] = ("stock", "crypto", "cash")
# `pretrade_check`: a value above this share of its limit is "warn", above the limit "over"
# (`caps.limit_status`, the one threshold of every screen; `PCT_TOL` is its tolerance).
PRETRADE_NEAR_LIMIT = NEAR_LIMIT
# The loss if every stop-loss fired cannot be more than what is held (a stop price is never
# below 0), so the rule check's total is at most 100% of the holdings' value. `pretrade_check`
# refuses anything above: it is not a figure the rule check can produce.
MAX_TOTAL_RISK_PCT = 100.0
# A daily variance at or below this is a flat window: no swing to split between symbols.
FLAT_VARIANCE = 1e-24
# Slack on the sum of what-if weights (percent) for float noise in the input.
WHAT_IF_SUM_TOL = 1e-6
# "급등 뒤 매수": a close more than this much above the close this many rows earlier. One
# pair of thresholds for the habit check (`chasing_buys`) and the price facts card
# (`price_facts`), so the two never disagree on what a run-up is.
CHASING_LOOKBACK = 20
CHASING_THRESHOLD_PCT = 15.0

# --- Korean labels (single source for the service and src/lib/coach.ts) ----------------

# One name per concept in every sentence below (plan L-7): 평균단가, 손절선, 한 종목 최대
# 비중, 코인 전체 최대 비중, 흔들림, 고점 대비 하락, 견딜 수 있는 하락, 손절선 손실 (the loss
# if every stop line were reached); never "%p" nor "%포인트" in a sentence sent to the screen
# (ISSUE-100: two weights side by side, "목표와 5% 넘게 벌어지면"); a lookback counted in daily bars
# is "N거래일" for a stock and "N일" for a coin (it trades every day; `day_unit_ko`), never
# "봉". A symbol in a sentence is the name the reader sees (`display_symbol`: "BTC-USD" →
# "BTC", as on the home screen and in `services/learn.display_symbol`).
DAY_UNIT_KO: dict[str, str] = {"stock": "거래일", "crypto": "일"}


def day_unit_ko(asset_class: str) -> str:
    """ "거래일" for a stock, "일" for a coin (every calendar day is one of its daily closes);
    ValueError for anything else."""
    if asset_class not in DAY_UNIT_KO:
        raise ValueError(f"asset_class must be stock or crypto, not {asset_class!r}")
    return DAY_UNIT_KO[asset_class]


def display_symbol(symbol: str) -> str:
    """The name a reader sees in a sentence: "BTC-USD" and the won quote "KRW-BTC" are both
    "BTC" (fields keep the ticker)."""
    return symbol.removesuffix("-USD").removeprefix("KRW-")


VIOLATION_LABELS_KO: dict[str, str] = {
    "position_over_cap": "한 종목 최대 비중 넘음",
    "crypto_over_cap": "코인 전체 최대 비중 넘음",
    "class_drift": "주식·코인·현금 목표 비중에서 벗어남",
    "drawdown_over_tolerance": "견딜 수 있는 하락보다 큼",
    "total_risk_over_cap": "손절선 손실 한도 넘음",
    "cash_missing": "현금 안 적음",
    "cash_stale": "현금 적은 날이 오래됨",
    "targets_exceed_class": "종목 목표 합이 주식·코인 목표보다 큼",
    "kill_switch_tripped": "킬스위치 발동 중",
}
PATTERN_LABELS_KO: dict[str, str] = {
    "chasing_buy": "급등 뒤 매수",
    "averaging_down_below_cut": "손절선 아래 물타기",
    "rule_lag": "손절선 아래 보유 지속",
    "overtrading": "거래 횟수 급증",
    "quick_rebuy_after_loss": "손실 매도 뒤 재매수",
}
CLASS_LABELS_KO: dict[str, str] = {"stock": "주식", "crypto": "코인", "cash": "현금"}
CASH_UNKNOWN_TARGET_NOTE_KO = (
    "현금을 적지 않아 주식·코인 목표 비중을 가진 종목 안에서 다시 맞췄어요(현금 목표는 확인 못 함)"
)
# A cash target of 0 is "no cash target set" (ISSUE-109): cash has no class line and the
# stock and coin shares are of the invested money, whether or not cash is written down.
CASH_NO_TARGET_NOTE_KO = (
    "현금 목표를 정하지 않아 주식·코인 비중은 현금을 빼고 가진 종목 안에서 목표와 견줬어요"
)
# The same on the rebalance, where the written-down cash also stays where it is.
CASH_KEPT_NOTE_KO = (
    "현금 목표를 정하지 않아, 적어 둔 현금은 그대로 두고 가진 종목 안에서만 맞췄어요. "
    "종목 옆 비중은 적어 둔 현금까지 넣은 전체에서 차지하는 몫이에요"
)
# Added to the line above, not a line of its own, when a symbol has a target of its own.
CASH_KEPT_SYMBOL_TARGET_NOTE_KO = (
    "종목마다 적은 목표 비중도 현금을 빼고 가진 종목 안에서의 몫으로 봤어요"
)
# The two lines of the before-buy check each said together with where the buys' money comes
# from, so the rebalance list opens with one line about cash.
REBALANCE_NO_CASH_TARGET_KO = (
    "현금 목표를 정하지 않아 가진 종목 안에서만 목표와 견줬고, 살 금액은 판 돈 안에서만 계산했어요"
)
# With a cash target, writing the cash down (the leftover too) is the first the app hears of it:
# the list is then worked out against that target as well, so writing it down comes first.
REBALANCE_CASH_UNKNOWN_KO = (
    "먼저 세부 조정에 현금을 적어 보세요. "
    "적으면 현금 목표까지 넣어 계산해서 줄이거나 늘릴 금액이 달라져요. "
    "지금은 현금을 빼고 가진 종목 안에서만 맞췄고, 늘릴 금액은 줄인 돈 안에서만 계산했어요"
)
# Every class still outside its range once the orders are followed, in one sentence that is
# always there ("주식 비중은 목표보다 적게, 코인 비중은 목표보다 많게 남아요"), and why.
REBALANCE_OUTSIDE_KO = "{parts} 남아요"
REBALANCE_OUTSIDE_PART_KO: dict[str, str] = {
    "below": "{classes} 비중은 목표보다 적게",
    "above": "{classes} 비중은 목표보다 많게",
}
# "그대로 두는 범위" is the screen's own "목표와 5만큼 벌어지기 전까지는 그대로 둬요".
REBALANCE_OUTSIDE_WHY_KO: dict[str, str] = {
    "max_order": (
        "한 번에 살 수 있는 최대 금액까지만 계산해서예요. 나머지는 다음에 이어서 맞추면 돼요"
    ),
    # The same when the next list would not go on with it (ISSUE-139 A).
    "max_order_only": "한 번에 살 수 있는 최대 금액까지만 계산해서예요",
    "cap": "지금 가진 종목으로는 최대 비중까지만 담을 수 있어서예요",
    "cap_coins": "코인은 코인 전체 최대 비중까지만 담을 수 있어서예요",
    "cap_rest": "최대 비중 때문에 다 담지 못한 몫을 다른 종목에 더 넣으라고 하지는 않아서예요",
    "no_use": (
        "목표보다 적은 종목은 모두 그대로 두는 범위 안이라, "
        "더 줄여도 그 돈으로 늘릴 종목이 없어서예요"
    ),
    "no_money": (
        "목표보다 많은 종목은 모두 그대로 두는 범위 안이라, 줄여서 늘릴 돈으로 쓰지 않았어요"
    ),
    "small": "종목마다 보면 목표와 벌어진 정도가 그대로 두는 범위 안이라서예요",
    # Under a list that does increase (no_use) or reduce (no_money) something, the two above
    # would deny the row; they are about what is left after it.
    "no_use_after": (
        "맞추고 나면 목표보다 적은 종목은 모두 그대로 두는 범위 안이라, "
        "더 줄여도 그 돈으로 늘릴 종목이 없어서예요"
    ),
    "no_money_after": (
        "맞추고 나면 목표보다 많은 종목은 모두 그대로 두는 범위 안이라, "
        "더 줄여서 늘릴 돈을 만들지는 않았어요"
    ),
}
# The symbols that stay above the target the user typed for them (ISSUE-138 c): nothing is sold
# only to sit as cash, so without this line a target typed yesterday reads as ignored. The
# reason follows unless the line before it has just given the same one.
REBALANCE_OWN_TARGET_KO = "{names} 비중은 적어 둔 목표보다 많게 남아요"
REBALANCE_OWN_TARGET_WHY_KO: dict[str, str] = {
    "max_order": REBALANCE_OUTSIDE_WHY_KO["max_order"],
    "max_order_only": REBALANCE_OUTSIDE_WHY_KO["max_order_only"],
    # Not "no symbol to put it in": one may still be short, its buy cut by the per-order maximum.
    "no_use": "지금 더 줄이면 그 돈이 현금으로만 남아서, 여기까지만 계산했어요",
}
REBALANCE_WITHIN_CLASS_KO = (
    "{symbols} 늘리기는 {cls} 전체를 늘리는 게 아니라, {cls} 안에서 종목끼리 몫을 옮기는 거예요"
)
# What the orders do to cash, read off the book after them (ISSUE-126). The screen prints no
# cash share after the orders when cash is written down, so these lines are the one place that
# says it; with cash not written down the share is the one behind its "남는 돈 X".
REBALANCE_LEFT_OVER_KO = (
    "모두 맞추고 나면 전체의 {pct}는 현금으로 남아요. 남은 돈을 어디에 넣을지는 정하지 않아요"
)
REBALANCE_LEFT_OVER_CASH_KO = (
    "줄이고 남은 돈이 현금에 더해져, 현금이 전체의 {pct}가 돼요. "
    "남은 돈을 어디에 넣을지는 정하지 않아요"
)
# With a cash target, when the sells only bring cash up to it: nothing is left over.
REBALANCE_CASH_RAISED_KO = "줄인 돈이 현금에 더해져, 현금이 전체의 {pct}가 돼요"
# With a cash target, when buys are paid from the written-down cash above it.
REBALANCE_CASH_USED_KO = "늘리는 데 적어 둔 현금을 써서, 현금이 전체의 {pct}가 돼요"
# Cash not written down: the leftover is in no screen's whole until it is, so the same holdings
# would go on reading "기준 넘음" after every order was followed. Said in the line above.
REBALANCE_WRITE_CASH_KO = (
    "맞춘 뒤에는 남은 돈을 세부 조정의 현금 칸에 더해 주세요. "
    "그러지 않으면 {names} 비중이 최대 비중보다 많다고 나와요"
)
# More symbols than this are "VOO 등 7개", the heaviest first.
REBALANCE_MAX_NAMES = 3
# `_settle` ends long before this: each pass moves only gaps larger than the allowed
# difference. A bound for an allowed difference of 0.
REBALANCE_ROUNDS = 200
# One short remark on an order row (`rebalance_order_notes`).
REBALANCE_ORDER_NOTES_KO: dict[str, str] = {
    "to_symbol_cap": "한 종목 최대 비중을 넘은 만큼만 줄여요",
    "to_crypto_cap": "코인 전체가 최대 비중을 넘은 만큼 나눠서 줄여요",
    "below_stop": "지금 손절선 아래인 종목이에요. 늘리기 전에 손절선부터 확인해 보세요",
    "own_zero": "이 종목의 목표를 0%로 적어 둬서 모두 줄여요",
    "stock_zero": (
        "주식 목표를 0%로 정해 둬서 모두 줄여요. "
        "그럴 생각이 아니었다면 세부 조정에서 목표를 바꿔 주세요"
    ),
    "crypto_zero": (
        "코인 목표를 0%로 정해 둬서 모두 줄여요. "
        "그럴 생각이 아니었다면 세부 조정에서 목표를 바꿔 주세요"
    ),
}
# Before a stop-line total that leaves out holdings already under their stop lines (ISSUE-114).
STOP_TOTAL_LEFT_OUT_KO = "손절선 아래 {n}종목은 빼고"
# Before a class line whose shares leave the written-down cash out.
CLASS_OF_INVESTED_KO = "가진 종목 안에서 "
NO_PICK_NOTE_KO = "어떤 종목을 살지는 제안하지 않아요"
# A class target with no holding behind it (D-042 4): left out, the held classes share it.
EMPTY_CLASS_NOTE_KO = (
    "{cls} 목표 {target}%가 있지만 보유가 없어, 가진 자산의 목표를 합 100%로 다시 맞췄어요. "
    + NO_PICK_NOTE_KO
)
REBALANCE_HEADLINE_KO = "점검 기준과 지금 비중의 차이예요. 예측이 아니고, 주문은 내지 않습니다."
DISCLAIMER_KO = "투자 조언이 아닙니다. 수수료·세금 미포함."
PAST_CAVEAT_KO = "과거 데이터로 추정한 값이며, 과거는 미래를 보장하지 않습니다."
LOOSER_THAN_PROJECT_KO = "견딜 수 있는 하락 {pct}%는 이 앱의 기본 안전 한도(20%)보다 커요"
# What "견딜 수 있는 하락" means, in one plain sentence for the policy form.
DRAWDOWN_TOLERANCE_EXPLAIN_KO = (
    "내 돈 전체가 가장 높았을 때보다 이만큼 줄어도 버틸 수 있다는 뜻이에요"
)
GOAL_INCOMPLETE_NOTE_KO = "목표 금액과 목표일을 둘 다 적어야 필요 수익률을 계산합니다"
NOT_A_FORECAST_KO = "산수이지 예측이 아닙니다"
# Risk window names as the UI shows them; `window_label_ko` falls back to the name itself.
WINDOW_LABELS_KO: dict[str, str] = {"1y": "1년", "3y": "3년"}
REMAINDER_ZERO_NOTE_KO = (
    "{cls}에서 목표를 적지 않은 종목 {n}개({symbols})는 종목 목표 합이 {cls} 전체 목표를 "
    "다 채워 목표 0%가 돼요"
)
TWR_NEGATIVE_VALUE_KO = "{day}: 평가액이 음수라 입금을 뺀 수익 흐름을 계산할 수 없습니다"
TWR_RETURN_FLOOR_KO = (
    "{day}: 입금을 뺀 수익률이 −100% 이하라 입금을 뺀 수익 흐름을 계산할 수 없습니다"
    "(단가가 틀린 거래가 있는지 거래 페이지에서 확인해 주세요)"
)
# "사기 전 확인" (`pretrade_check`): the buy the user types in against their own policy.
PRETRADE_LABELS_KO: dict[str, str] = {
    "position_cap": "한 종목 최대 비중",
    "crypto_cap": "코인 전체 최대 비중",
    "class_drift": "주식·코인·현금 목표 비중",
    "total_risk": "손절선 손실 한도",
    "below_stop": "이미 손절선 아래",
    "cash": "현금",
}
# The one set of status chips (plan L principle 6), shared with the coach and checklists.
PRETRADE_STATUS_LABELS_KO: dict[str, str] = {
    "ok": "기준 안",
    "warn": "기준 가까움",
    "over": "기준 넘음",
    "unknown": "확인 못 함",
}
# Neutral "점검 기준": a user who never picked a standard is checked on the default one, so
# "내 기준" would claim a choice they did not make.
# "산 뒤", never "사고 난 뒤" (which also reads as "after an accident").
PRETRADE_HEADLINE_KO = "점검 기준과 산 뒤 모습의 차이예요. 예측이 아니고, 주문은 내지 않습니다."
PRETRADE_CASH_UNKNOWN_KO = (
    "현금을 적지 않아 매수 금액을 새로 넣는 돈으로 보고 계산했어요"
    "(산 뒤 전체 = 가진 종목의 지금 가치 + 매수 금액)"
)
PRETRADE_CASH_SHORT_KO = (
    "적어 둔 현금보다 큰 매수라 모자란 {short}원은 새로 넣는 돈으로 보고 계산했어요"
)
PRETRADE_CASH_SHORT_SUB_WON_KO = (
    "적어 둔 현금보다 1원 미만 큰 매수라 모자란 금액은 새로 넣는 돈으로 보고 계산했어요"
)
# How `buy_risk_krw` was found (`PretradeCheck.buy_risk_basis`), one sentence per basis.
# ISSUE-105: named by the screen that shows the stop line today (the asset page), never the
# rules page that is gone, and without "내" (it shows before a standard was chosen too).
PRETRADE_RISK_BASIS_KO = (
    "손절선 손실은 종목 화면의 손절선과 같은 기준(가진 종목 평가액 대비)이에요. 처음 사는 종목이라 "
    "이 매수분은 매수 금액 × 손절선 {cut}%로 계산했고, 최근 고점 때문에 손절선이 더 높으면 "
    "실제 손실은 이보다 작아요"
)
PRETRADE_RISK_HELD_KO = (
    "손절선 손실은 종목 화면의 손절선과 같은 기준(가진 종목 평가액 대비)이에요. 이미 가진 종목이라 "
    "산 뒤 평균단가로 손절선(평균단가 −{cut}%와 최근 고점 −{trail}% 중 높은 쪽)을 "
    "다시 계산했어요"
)
# A held symbol without its stop basis: buy × cut% is not a bound there (it can be several
# times too low when the recent-high stop binds), so no figure is shown at all.
PRETRADE_RISK_NO_BASIS_KO = (
    "이 종목의 손절선 정보를 받지 못해 이 매수로 늘어나는 손실을 계산하지 못했어요"
)
# Which of the two stops set the stop line (`rules.RuleCheck.stop_basis`, ISSUE-121).
STOP_BASIS_NAMES_KO: dict[str, str] = {
    "avg_cost": "평균단가 기준",
    "trailing": "최근 고점 기준",
}
# A held symbol whose price is already at or under its stop line and stays there after the
# buy: the rule check counts that position's loss as 0, so "늘어나는 손실 0원" would read as
# "no risk". The `below_stop` line is "기준 넘음" (ISSUE-097): a fact, then what more money
# there means if the price goes on down (a condition, not a forecast of the direction).
# `{basis}` is one of `STOP_BASIS_NAMES_KO`.
PRETRADE_BELOW_STOP_HEAD_KO = (
    "이미 손절선 아래예요(현재가 {price} · 손절선 {stop}, {basis}). "
    "손절선 아래에서 더 사면, 가격이 더 내려갈 때 잃는 돈도 커져요"
)
PRETRADE_RISK_BELOW_STOP_KO = (
    PRETRADE_BELOW_STOP_HEAD_KO
    + ". 이미 손절선을 지나 이 매수로 늘어나는 손실은 숫자로 셀 수 없어요"
)
# The `total_risk` line when held symbols sit under their stop lines (`below_stop_symbols`):
# their loss is past the line, so the total leaves them out and is never "기준 안" (ISSUE-097).
PRETRADE_RISK_BELOW_STOP_COUNT_KO = (
    "손절선 아래 종목 {n}개는 이미 손절선을 지나 이 합계에 넣지 못했어요"
)
PRETRADE_RISK_REST_KO = "나머지 종목만 세어, "
# Why `room_krw` is not given (ISSUE-097): "더 넣을 수 있는 돈" never sits beside a reason
# the same standard gives to hold back or reduce.
ROOM_WITHHELD_KO: dict[str, str] = {
    "below_stop": "이미 손절선 아래라 더 넣을 수 있는 돈을 계산하지 않아요",
    "rebalance_reduce": (
        "비중 맞추기에서 줄이기로 나온 종목이라 더 넣을 수 있는 돈을 계산하지 않아요"
    ),
    "class_over": "{cls} 비중이 이미 목표를 넘어 더 넣을 수 있는 돈을 계산하지 않아요",
    "crypto_over_cap": (
        "코인 전체 비중이 이미 최대 비중을 넘어 더 넣을 수 있는 돈을 계산하지 않아요"
    ),
    "cash_under": "현금 비중이 이미 목표보다 적어 더 넣을 수 있는 돈을 계산하지 않아요",
}
# Which check the room runs into first (ISSUE-112), `PretradeCheck.room_limit`.
ROOM_LIMIT_NAMES_KO: dict[str, str] = {
    "position_cap": "한 종목 최대 비중",
    "crypto_cap": "코인 전체 최대 비중",
    "class_range": "{cls} 목표 비중의 허용 범위",
}
ROOM_LIMIT_KO = "{limit}에 먼저 닿는 금액이에요"
# The same when there is no room (under the smallest buy): beside "없음" there is no amount.
ROOM_LIMIT_REACHED_KO = "이미 {limit}에 닿아 있어요"
# The tail of the `total_risk` line in that case: the "below_stop" line says the rest.
PRETRADE_RISK_NOT_COUNTED_KO = (
    "이 종목은 이미 손절선 아래라 이 매수로 늘어나는 손실을 따로 세지 않았어요"
)
# The same tail in profit: the price is at or under the recent-high stop but above the
# average cost, which the rule check calls "고점에서 내려옴" (grey, not "손절선 아래";
# ISSUE-073). Its loss is counted as 0 all the same, so no won figure is given.
PRETRADE_RISK_OFF_HIGH_KO = (
    "이 종목은 아직 평균단가보다 높지만 고점에서 내려와 손절선에 닿아 있어(고점에서 내려옴), "
    "이 매수로 늘어나는 손실을 따로 세지 않았어요"
)
# Under the stop before the buy, but the buy pulls the average cost (and so the stop line)
# down under today's price: the rule check counts the position again, all of it from this
# buy, so the amount is shown.
PRETRADE_RISK_STOP_MOVED_KO = (
    PRETRADE_BELOW_STOP_HEAD_KO + ". 이 매수로 평균단가가 내려가 손절선도 {stop_after}으로 "
    "내려가요. 그러면 현재가가 손절선 위가 되어, 손절선에 닿을 때 잃는 돈 {added}이 새로 생겨요"
)
# The tail of the `total_risk` line in that case.
PRETRADE_RISK_STOP_MOVED_TAIL_KO = "이 매수로 손절선이 내려가 늘어나는 손실 {added}"
PRETRADE_RISK_UNKNOWN_KO = "지금의 손절선 손실을 계산하지 못해 한도와 비교하지 못했어요"
# For a symbol not held yet: the rule check's recent high is the last N daily closes, also
# the ones before the buy, so a buy far below that high can be under its stop on day one.
# `{unit}` is the daily-close unit by asset class (`day_unit_ko`: "거래일" for a stock, "일"
# for a coin, ISSUE-075); `pretrade_new_symbol_trail_ko` fills it.
PRETRADE_NEW_SYMBOL_TRAIL_UNIT_KO = (
    "처음 사는 종목도 손절선은 산 날 이전을 포함한 최근 {days}{unit} 고점에서 정해져요. "
    "그 고점보다 {trail}% 넘게 내린 값에 사면, 사자마자 종목 화면에 '고점에서 내려옴'이 뜰 수 "
    "있어요"
)
PRETRADE_NEW_SYMBOL_KO = "지금 갖고 있지 않은 종목이에요(사면 {n}종목)"
# A buy that adds a class not held today (D-042 4): the class targets are shared out again over
# the classes held after it, and the line's words read those. On that class's line only.
PRETRADE_RETARGET_KO = "{cls}을 처음 사면 목표가 {shares}로 다시 맞춰져요"
# The tail of a class line that only the re-shared targets put outside its range (ISSUE-113):
# the buy did not push it out, it moved toward the new target.
PRETRADE_RETARGET_OUT_BETTER_KO = (
    "목표가 다시 맞춰져 아직 허용 범위 밖이지만, 이 매수로 그 목표에 가까워져요"
)
PRETRADE_RETARGET_OUT_KO = "목표가 다시 맞춰져 아직 허용 범위 밖이에요"
# Whether the buy itself moves a check (`PretradeItem.effect`). The generic words fit every
# line (effect "worse" means the figure moves away from its limit or target, whichever the
# line has); `pretrade_effect_label_ko(code, effect)` names the figure itself and is what
# the screen should show (V-4: "기준에서 멀어짐" read wrong on a cap line).
PRETRADE_EFFECT_LABELS_KO: dict[str, str] = {
    "worse": "이 매수로 나빠져요",
    "same": "이 매수로 달라지지 않아요",
    "better": "이 매수로 나아져요",
    "unknown": "확인 못 함",
}
PRETRADE_EFFECT_BY_CODE_KO: dict[str, dict[str, str]] = {
    "position_cap": {
        "worse": "이 매수로 이 종목 비중이 커져요",
        "better": "이 매수로 이 종목 비중이 작아져요",
    },
    "crypto_cap": {
        "worse": "이 매수로 코인 전체 비중이 커져요",
        "better": "이 매수로 코인 전체 비중이 작아져요",
    },
    "class_drift": {
        "worse": "이 매수로 목표 비중에서 멀어져요",
        "better": "이 매수로 목표 비중에 가까워져요",
    },
    "total_risk": {
        "worse": "이 매수로 손절선 손실 비율이 커져요",
        "better": "이 매수로 손절선 손실 비율이 작아져요",
    },
    "below_stop": {
        "worse": "손절선 아래에서 더 사는 매수예요",
    },
    "cash": {
        "worse": "적어 둔 현금보다 큰 매수예요",
        "same": "적어 둔 현금 안에서 사는 매수예요",
    },
}
# The plain-words tail of a line that ends outside the policy: was it there already, or
# does this buy put it there.
PRETRADE_ALREADY_OUT_KO = "사기 전부터 기준 밖이에요"
PRETRADE_ALREADY_OUT_BETTER_KO = "사기 전부터 기준 밖이지만, 이 매수로 기준에 가까워져요"
PRETRADE_ALREADY_OUT_WORSE_KO = "사기 전부터 기준 밖인데, 이 매수로 더 멀어져요"
PRETRADE_PUSHED_OVER_KO = "이 매수로 기준을 넘어요"
PRETRADE_PUSHED_OUT_KO = "이 매수로 허용 범위를 벗어나요"
# A class that ends outside its range on the other side of its target from where it started
# (ISSUE-130): neither "가까워져요" nor "더 멀어져요" says that.
PRETRADE_PASSED_TARGET_KO = "이 매수로 목표를 지나쳐 허용 범위를 벗어나요"
PRETRADE_PASSED_TARGET_LABEL_KO = "이 매수로 목표를 지나쳐요"
PRETRADE_SUB_WON_KO = "1원 미만"
# The smallest buy the check takes (V-5): below one won no line can be worded honestly.
PRETRADE_MIN_BUY_KRW = 1.0
# "어느 종목이 흔들림을 만드나" (`risk_contributions`) and the what-if weights.
FLAT_WINDOW_KO = "이 기간 동안 값이 거의 움직이지 않아 종목별 흔들림 몫을 나눌 수 없습니다"
WHAT_IF_UNKNOWN_SYMBOL_KO = (
    "보유하지 않은 종목은 넣을 수 없어요({symbols}). 가진 종목만 적어 주세요"
)
WHAT_IF_OVER_100_KO = "비중의 합이 100%를 넘어요(합 {total}%). 합이 100% 이하가 되게 줄여 주세요"
WHAT_IF_ALL_ZERO_KO = "비중이 0보다 큰 종목이 하나는 있어야 해요"
WHAT_IF_CASH_NOTE_KO = "비중의 합이 100%보다 작으면 나머지는 수익률 0인 현금으로 계산합니다"


# --- refusals of what the user typed in ---------------------------------------------------


class InputError(ValueError):
    """A refusal of something the user typed in or chose (the policy form, the cash record, a
    preset, the before-buy check, the what-if weights), worded for them: `message_ko` is one
    Korean sentence ending in "요" that names the field by its on-screen label and says what
    to fix. `field` is the engine's field name (None when the refusal is about several
    fields at once), for the service and tests; it is never shown. `str(exc)` is
    `message_ko`, so a service may show it as it is.

    A ValueError still, so every caller that catches ValueError keeps working. Internal
    invariants the user cannot fix (trade views, price frames, duplicate holdings, a rate
    from the market) stay plain ValueError in English, and the service words those itself.
    """

    def __init__(self, message_ko: str, field: str | None = None) -> None:
        super().__init__(message_ko)
        self.message_ko = message_ko
        self.field = field


# The on-screen label of each field `InputError` can name: the coach policy form and cash
# record (`POLICY_LABELS_KO` / `CASH_LABELS_KO` in src/lib/coach.ts, without the unit), the
# amount box of the before-buy check, and the rule page's stop-loss distance.
INPUT_FIELD_LABELS_KO: dict[str, str] = {
    "goal_krw": "목표 금액",
    "goal_date": "목표일",
    "monthly_contribution_krw": "월 적립",
    "drawdown_tolerance_pct": "견딜 수 있는 하락",
    "max_position_weight_pct": "한 종목 최대 비중",
    "max_crypto_weight_pct": "코인 전체 비중",
    "max_total_risk_pct": "손절선 손실 한도",
    "rebalance_band_pt": "비중 맞추기 허용 차이",
    "target_stock_pct": "주식 목표 비중",
    "target_crypto_pct": "코인 목표 비중",
    "target_cash_pct": "현금 목표 비중",
    "krw": "원화 현금",
    "usd": "달러 현금",
    "as_of": "현금 기준일",
    "cash_krw": "현금",
    "buy_krw": "넣을 금액",
    "cut_loss_pct": "손절선(평균단가 대비)",
    "total_risk_pct_equity": "지금의 손절선 손실",
    "symbol": "종목",
}
INPUT_NOT_NUMBER_KO = "{label}에는 숫자를 적어 주세요"
INPUT_AT_LEAST_KO = "{label}에는 {lo} 이상의 숫자를 적어 주세요"
INPUT_AT_MOST_KO = "{label}에는 {hi} 이하의 숫자를 적어 주세요"
INPUT_OPEN_PCT_KO = "{label}에는 0보다 크고 100보다 작은 값을 적어 주세요"
INPUT_BAND_KO = "{label}에는 0 이상 100 미만의 값을 적어 주세요"
INPUT_POSITIVE_KO = "{label}에는 0보다 큰 금액을 적어 주세요"
INPUT_NOT_DATE_KO = "{label}은 날짜로 적어 주세요"
INPUT_CLASS_SUM_KO = (
    "주식·코인·현금 목표 비중의 합이 지금 {total}%예요. 합이 100이 되게 적어 주세요"
)
INPUT_CRYPTO_OVER_CAP_KO = (
    "코인 목표 비중({target}%)은 코인 전체 비중 칸의 값({cap}%) 이하로 적어 주세요"
)
INPUT_PRESET_UNKNOWN_KO = "고를 수 있는 기준은 조심스럽게·보통·과감하게 세 가지예요"
INPUT_SYMBOL_EMPTY_KO = "종목을 적어 주세요"
INPUT_SYMBOL_SPACES_KO = "종목 이름 앞뒤의 빈칸을 지우고 다시 적어 주세요"
INPUT_SYMBOL_CASE_KO = (
    "가진 종목과 대소문자만 다른 이름이에요. 가진 종목 이름 그대로({held}) 적어 주세요"
)
INPUT_BUY_MIN_KO = "넣을 금액에는 1원 이상의 금액을 적어 주세요"
# ISSUE-105: the rules page is gone; the stop distance is changed under "세부 조정" of "내 기준".
INPUT_CUT_LOSS_KO = (
    "내 기준 화면의 세부 조정에서 손절선(평균단가 대비)을 0보다 크고 100보다 작은 값으로 "
    "고쳐 주세요"
)
INPUT_TOTAL_RISK_KO = (
    "지금의 손절선 손실이 0%에서 100% 사이가 아니라 계산할 수 없어요. 잠시 뒤 다시 확인해 주세요"
)


def _label(field: str) -> str:
    return INPUT_FIELD_LABELS_KO.get(field, field)


def _bound_text(x: float) -> str:
    return f"{x:,.10g}" if abs(x) >= 1000 else f"{x:.10g}"


# --- validation helpers -----------------------------------------------------------------


def _finite(x: object) -> bool:
    try:
        return math.isfinite(float(x))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def _input_num(
    field: str,
    value: object,
    *,
    lo: float | None = None,
    hi: float | None = None,
    label: str | None = None,
) -> float:
    """`_num` for a value the user typed in: the same checks, refused with `InputError` in
    Korean naming the field by its on-screen label (`label` overrides the table)."""
    name = label if label is not None else _label(field)
    if isinstance(value, bool) or not _finite(value):
        raise InputError(INPUT_NOT_NUMBER_KO.format(label=name), field)
    x = float(value)  # type: ignore[arg-type]
    if lo is not None and x < lo:
        raise InputError(INPUT_AT_LEAST_KO.format(label=name, lo=_bound_text(lo)), field)
    if hi is not None and x > hi:
        raise InputError(INPUT_AT_MOST_KO.format(label=name, hi=_bound_text(hi)), field)
    return x


def _input_open_pct(field: str, value: object) -> float:
    x = _input_num(field, value)
    if not 0.0 < x < 100.0:
        raise InputError(INPUT_OPEN_PCT_KO.format(label=_label(field)), field)
    return x


def _num(name: str, value: object, *, lo: float | None = None, hi: float | None = None) -> float:
    """`value` as a finite float within [lo, hi]; ValueError otherwise."""
    if isinstance(value, bool) or not _finite(value):
        raise ValueError(f"{name} must be a finite number")
    x = float(value)  # type: ignore[arg-type]
    if lo is not None and x < lo:
        raise ValueError(f"{name} must be >= {lo}")
    if hi is not None and x > hi:
        raise ValueError(f"{name} must be <= {hi}")
    return x


def _open_pct(name: str, value: object) -> float:
    x = _num(name, value)
    if not 0.0 < x < 100.0:
        raise ValueError(f"{name} must be a percentage in (0, 100)")
    return x


def _set(obj: object, name: str, value: object) -> None:
    object.__setattr__(obj, name, value)


def _to_date(d: object) -> date:
    if isinstance(d, pd.Timestamp | datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return pd.Timestamp(d).date()  # type: ignore[arg-type]


def _fmt_pct(x: float, digits: int = 1) -> str:
    """A percentage as the sentences print it. The figures passed here are shares (never
    signed on purpose); float noise below zero reads "0.0%", not "-0.0%", and a real negative
    gets the Unicode minus, never an ASCII dash before a number (ISSUE-085)."""
    text = f"{abs(x):.{digits}f}"
    return f"−{text}%" if x < 0 and float(text) != 0.0 else f"{text}%"


def _short_pct(x: float) -> str:
    """A target without its percent sign, as the user wrote it or at one decimal when it was
    worked out ("20", "11.1", never "11.1111")."""
    return f"{round(x, 1):g}"


def _short_pcts(a: float, b: float) -> tuple[str, str]:
    """Two targets said to differ: `_short_pct`, with more decimals only while they read the
    same."""
    for digits in (1, 2, 3, 4):
        if round(a, digits) != round(b, digits):
            break
    return f"{round(a, digits):g}", f"{round(b, digits):g}"


def _names_ko(symbols: Iterable[str]) -> str:
    """Symbols as a sentence lists them: "BTC·ETH"."""
    return "·".join(display_symbol(s) for s in symbols)


# Most decimals `band_pt_ko` prints: one candidate at this many decimals is always within
# PCT_TOL (1e-9) of the band, so the loop below always ends by then.
_BAND_MAX_DIGITS = 9


def band_pt_ko(band: float) -> str:
    """A rebalance band as the sentences print it ("5", "2.5", "0", never "1e-05"). The
    drift words compare their rounded gap against this same text (`drift_pt_ko`).

    The text is the band with the fewest decimals (at most nine) that both
    - stays within PCT_TOL of the band, the tolerance the verdicts themselves use, so the
      text never says something the verdict contradicts beyond float noise, and
    - is at or under `band + EPS` (the lowest edge any caller's outside verdict uses: the
      violations list), so every gap called outside reads above the text and
      "N%포인트 넘게" never names more than the real gap (ISSUE-088: six rounded-up
      decimals made "5.032923 넘게" out of a 5.0329229993 gap).
    Rounded to nearest first, else rounded down; exact Decimal arithmetic throughout."""
    if not math.isfinite(band):
        return f"{band}"
    exact = Decimal(band)
    with localcontext() as ctx:
        ctx.prec = 80
        low = exact - Decimal(PCT_TOL)
        high = min(exact + Decimal(PCT_TOL), Decimal(band + EPS))
        for digits in range(_BAND_MAX_DIGITS + 1):
            places = Decimal(1).scaleb(-digits)
            for rounding in (ROUND_HALF_EVEN, ROUND_FLOOR):
                candidate = exact.quantize(places, rounding)
                if low <= candidate <= high:
                    if candidate == 0:
                        return "0"
                    text = f"{candidate:f}"
                    return text.rstrip("0").rstrip(".") if "." in text else text
    # Not reachable for a band under 1e6 (the floor at nine decimals is within 1e-9 below);
    # the exact value is never wrong.
    return f"{exact.normalize():f}"


# Digits the drift words may use before they fall back to words (ISSUE-082): "10.04%포인트"
# is still readable, "10.0004%포인트" is not.
_DRIFT_DIGITS = (1, 2)


def band_rule_ko(band: float) -> str:
    """The rebalance band as a plain rule beside a class line (ISSUE-100: no "%포인트" on
    the easy screens): "목표와 5%까지 차이는 기준 안이에요", or for a band of 0 "목표와 같아야
    기준 안이에요". The number is `band_pt_ko`'s, the text the drift words are checked
    against. It states the rule only; the line's status says which side it is on."""
    band_text = band_pt_ko(band)
    if Decimal(band_text) == 0:
        return "목표와 같아야 기준 안이에요"
    return f"목표와 {band_text}%까지 차이는 기준 안이에요"


def _gap_text(drift: float, band: float | None, inside: bool | None) -> tuple[str, str]:
    """(kind, number) for how far a class weight is from its target: "eq" (within PCT_TOL),
    "near" (rounds to 0.0), "bit" (outside a band of 0 by less than the digits show), "past"
    (outside, but every digit count rounds to the band text: number = the band text), or
    "n" (number = the gap as printed). With `band` the number never reads against the
    verdict `inside` (ISSUE-082/088): inside at or under the band text, outside above it."""
    gap = abs(drift)
    if band is None:
        if gap <= PCT_TOL:
            return "eq", ""
        size = f"{gap:.1f}"
        return ("near", "") if float(size) == 0.0 else ("n", size)
    if inside is None:
        inside = gap <= band + PCT_TOL
    band_text = band_pt_ko(band)
    shown_band = float(band_text)
    if inside:
        if gap <= PCT_TOL:
            return "eq", ""
        for digits in _DRIFT_DIGITS:
            size = f"{gap:.{digits}f}"
            if float(size) == 0.0:
                return "near", ""
            if float(size) <= shown_band:
                return "n", size
        # A band with three or more decimals that both roundings pass: the gap rounded down
        # to the band text's decimals, never above the gap nor the band (12.585 against
        # ±12.589 is "12.585", not the band's "12.589").
        places = Decimal(1).scaleb(-max(len(band_text.partition(".")[2]), 1))
        floored = min(Decimal(repr(gap)).quantize(places, ROUND_FLOOR), Decimal(band_text))
        return "n", f"{floored:f}"
    for digits in _DRIFT_DIGITS:
        size = f"{gap:.{digits}f}"
        if float(size) > shown_band:
            return "n", size
    if shown_band == 0.0 or (math.isfinite(gap) and not Decimal(gap) > Decimal(band_text)):
        # The second case only for a caller whose outside verdict sits under `band + EPS`
        # (none does): "넘게" would then name more than the real gap.
        return "bit", ""
    return "past", band_text


def drift_pt_ko(
    drift: float, target_pct: float, band: float | None = None, *, inside: bool | None = None
) -> str:
    """How a class weight stands against its target, as two values side by side rather than
    a gap in percentage points (ISSUE-100) and in words rather than a sign (ISSUE-085):
    "58.1%로 목표 70.0%보다 적어요" / "… 많아요", "목표 70.0%와 같아요", "목표 70.0%와 거의
    같아요".

    The weight printed is the target as printed plus or minus the gap as `_gap_text` prints
    it, so the difference a reader works out from the two numbers is exactly that gap: with
    `band` (`band_rule_ko` beside it) it is at or under the band text when `inside` and above
    it when not (`abs(drift) <= band + PCT_TOL` unless the caller passes its own verdict,
    ISSUE-082/088). The target is printed to one decimal, or to the gap's decimals when it
    needs more ("80.04%로 목표 70.0%보다 많아요"). Outside by less than any shown digit:
    "목표 70.0%보다 5% 넘게 많아요" (the band text), or "목표 80.0%보다 조금 많아요" against a
    band of 0. The rare weight that would print below 0 drops the weight and keeps the words.
    """
    kind, size = _gap_text(drift, band, inside)
    word = "많아요" if drift > 0 else "적어요"
    target_1 = _fmt_pct(target_pct)
    if kind == "eq":
        return f"목표 {target_1}와 같아요"
    if kind == "near":
        return f"목표 {target_1}와 거의 같아요"
    if kind == "bit":
        return f"목표 {target_1}보다 조금 {word}"
    if kind == "past":
        return f"목표 {target_1}보다 {size}% 넘게 {word}"
    digits = max(len(size.partition(".")[2]), 1)
    places = Decimal(1).scaleb(-digits)
    exact = Decimal(repr(float(target_pct)))
    target_dec = exact.quantize(places, ROUND_HALF_EVEN)
    one = exact.quantize(Decimal("0.1"), ROUND_HALF_EVEN)
    # A target that reads the same at one decimal is printed so ("목표 70.0%"), else to the
    # gap's decimals, so the two printed numbers differ by exactly the printed gap.
    target_text = f"{one:f}%" if one == target_dec else f"{target_dec:f}%"
    step = Decimal(size)
    now_dec = target_dec + step if drift > 0 else target_dec - step
    if now_dec < 0:
        return f"목표 {target_text}보다 {word}"
    return f"{now_dec.quantize(places):f}%로 목표 {target_text}보다 {word}"


def window_label_ko(name: str) -> str:
    """The Korean label of a risk window name ("1y" → "1년", "3y" → "3년"); a name without
    a label is returned as it is. Every sentence shown to the user goes through this."""
    return WINDOW_LABELS_KO.get(name, name)


# --- the user's policy -------------------------------------------------------------------


@dataclass(frozen=True)
class Policy:
    """What the user wrote down. Percentages are of total equity (cash included).

    `drawdown_tolerance_pct` is the fall from a peak the user says they can bear; it may be
    looser than the project's 20% strategy limit, which `notes()` points out without blocking
    the number. `max_total_risk_pct` is the loss, as a share of total assets, if every
    stop-loss fired at once. `rebalance_band_pt` is the drift (percentage points) below which
    no rebalance order is proposed. Class targets add up to 100.
    """

    goal_krw: float | None = None
    goal_date: date | None = None
    monthly_contribution_krw: float = 0.0
    drawdown_tolerance_pct: float = 20.0
    max_position_weight_pct: float = 20.0
    max_crypto_weight_pct: float = 30.0
    max_total_risk_pct: float = 8.0
    rebalance_band_pt: float = 5.0
    target_stock_pct: float = 80.0
    target_crypto_pct: float = 20.0
    target_cash_pct: float = 0.0

    def __post_init__(self) -> None:
        # Every refusal here is the user's to fix in the policy form: `InputError` in Korean
        # naming the form's own label.
        for name in (
            "drawdown_tolerance_pct",
            "max_position_weight_pct",
            "max_crypto_weight_pct",
            "max_total_risk_pct",
        ):
            _set(self, name, _input_open_pct(name, getattr(self, name)))
        band = _input_num("rebalance_band_pt", self.rebalance_band_pt)
        if not 0.0 <= band < 100.0:
            raise InputError(
                INPUT_BAND_KO.format(label=_label("rebalance_band_pt")), "rebalance_band_pt"
            )
        _set(self, "rebalance_band_pt", band)
        for name in ("target_stock_pct", "target_crypto_pct", "target_cash_pct"):
            _set(self, name, _input_num(name, getattr(self, name), lo=0.0, hi=100.0))
        total = self.target_stock_pct + self.target_crypto_pct + self.target_cash_pct
        if abs(total - 100.0) > 1e-6:
            raise InputError(INPUT_CLASS_SUM_KO.format(total=f"{total:.10g}"))
        if self.target_crypto_pct > self.max_crypto_weight_pct + 1e-9:
            raise InputError(
                INPUT_CRYPTO_OVER_CAP_KO.format(
                    target=f"{self.target_crypto_pct:.10g}",
                    cap=f"{self.max_crypto_weight_pct:.10g}",
                ),
                "target_crypto_pct",
            )
        _set(
            self,
            "monthly_contribution_krw",
            _input_num("monthly_contribution_krw", self.monthly_contribution_krw, lo=0.0),
        )
        if self.goal_krw is not None:
            goal = _input_num("goal_krw", self.goal_krw)
            if goal <= 0:
                raise InputError(INPUT_POSITIVE_KO.format(label=_label("goal_krw")), "goal_krw")
            _set(self, "goal_krw", goal)
        if self.goal_date is not None and not isinstance(self.goal_date, date):
            raise InputError(INPUT_NOT_DATE_KO.format(label=_label("goal_date")), "goal_date")

    @classmethod
    def from_config(cls, settings: "Settings") -> "Policy":
        """Defaults before the user saves a policy: the risk limits and strategy budgets.

        The crypto target comes from the strategy budget but never above the coach's crypto
        cap (limits bind, targets yield); whatever the two class budgets leave is cash.
        """
        crypto_cap = float(settings.coach_max_crypto_weight_pct)
        stock = float(settings.strategy_budget_stock) * 100.0
        crypto = min(float(settings.strategy_budget_crypto) * 100.0, crypto_cap)
        cash = max(100.0 - stock - crypto, 0.0)
        return cls(
            drawdown_tolerance_pct=float(settings.risk_max_drawdown) * 100.0,
            max_position_weight_pct=float(settings.risk_max_position_weight) * 100.0,
            max_crypto_weight_pct=crypto_cap,
            max_total_risk_pct=float(settings.coach_max_total_risk_pct),
            rebalance_band_pt=float(settings.rules_target_weight_gap_pt),
            target_stock_pct=stock,
            target_crypto_pct=crypto,
            target_cash_pct=cash,
        )

    def limits(self, base: RiskLimits) -> RiskLimits:
        """`base` with the symbol cap narrowed to the policy's; never widened. The index fund
        cap (SPY, D-025) is left alone."""
        return replace(
            base,
            max_position_weight=min(base.max_position_weight, self.max_position_weight_pct / 100),
        )

    def notes(self) -> list[str]:
        """Plain-language remarks about the policy itself (not about the holdings)."""
        out: list[str] = []
        if self.drawdown_tolerance_pct > PROJECT_MAX_DRAWDOWN_PCT + EPS:
            out.append(LOOSER_THAN_PROJECT_KO.format(pct=f"{self.drawdown_tolerance_pct:g}"))
        if (self.goal_krw is None) != (self.goal_date is None):
            out.append(GOAL_INCOMPLETE_NOTE_KO)
        return out


@dataclass(frozen=True)
class CashRecord:
    """Cash the user typed in (the app cannot see bank or broker balances)."""

    krw: float = 0.0
    usd: float = 0.0
    as_of: date | None = None

    def __post_init__(self) -> None:
        # The user's own numbers: `InputError` in Korean (the rate in `total_krw` is the
        # market's, so it stays a plain ValueError).
        _set(self, "krw", _input_num("krw", self.krw, lo=0.0))
        _set(self, "usd", _input_num("usd", self.usd, lo=0.0))
        if self.as_of is not None and not isinstance(self.as_of, date):
            raise InputError(INPUT_NOT_DATE_KO.format(label=_label("as_of")), "as_of")

    def total_krw(self, fx: float) -> float:
        """KRW plus USD at `fx` (KRW per USD). A bad rate is a plain ValueError: it comes from
        the market, not from the user."""
        rate = _num("fx", fx)
        if rate <= 0:
            raise ValueError("fx must be positive")
        return self.krw + self.usd * rate

    def stale(self, today: date, days: int = 30) -> bool:
        """True when the record is older than `days`; False without a date."""
        return self.as_of is not None and (today - self.as_of).days > days


# --- inputs -------------------------------------------------------------------------------


@dataclass(frozen=True)
class HoldingView:
    """One held position as the service builds it from the ledger. `price` is in `currency`,
    the KRW fields at today's rate; `target_pct` is the user's per-symbol target weight
    (percent of equity) from the rule settings, None when not set."""

    symbol: str
    asset_class: AssetClass
    currency: str
    quantity: float
    price: float
    price_krw: float
    value_krw: float
    cost_basis_krw: float
    target_pct: float | None = None

    def __post_init__(self) -> None:
        if self.asset_class not in ("stock", "crypto"):
            raise ValueError(f"{self.symbol}: asset_class must be stock or crypto")
        for name in ("quantity", "price", "price_krw", "value_krw", "cost_basis_krw"):
            _set(self, name, _num(f"{self.symbol}: {name}", getattr(self, name), lo=0.0))
        if self.target_pct is not None:
            _set(
                self,
                "target_pct",
                _num(f"{self.symbol}: target_pct", self.target_pct, lo=0.0, hi=100.0),
            )


TradeOrigin = Literal["manual", "import", "demo"]
TRADE_ORIGINS: tuple[str, ...] = ("manual", "import", "demo")


@dataclass(frozen=True)
class TradeView:
    """One trade with the position state just before it (the ledger replay knows both).

    The last four fields have defaults so older callers keep working (D-034): `fee` is in
    the trade currency; `fx_krw` is the KRW per trade-currency rate the ledger used for this
    trade (`ledger.trade_fx`; 1.0 for KRW trades), None when the caller did not look it up;
    `origin` says where the record came from (the service decides from its note, the pure
    modules never see the magic strings); `note` is the user's own memo, None when empty.

    `date_estimated` (ISSUE-069) is True for a trade whose date the user only picked roughly
    on import ("3개월쯤"). Such a trade stays in every position replay (quantities and cost
    must stay right) but is left out of the checks that judge *when* something happened:
    `chasing_buys` (counted in its `skipped`), `averaging_down_below_cut`,
    `quick_rebuy_after_loss`, `monthly_trade_counts` here, and the holding-time and rebuy
    figures of `strategy/skills.py`. `date_estimated_note_ko(n)` is the caveat to show.

    `origin == "import"` (a screenshot or the typed-in holdings list) is a picture of one
    day, not a trade decided then. It stays in every replay too and is left out of the same
    checks plus every trade-based habit in `strategy/skills.py`; `imported_note_ko(n)`.
    """

    id: int
    symbol: str
    asset_class: AssetClass
    side: str
    date: date
    quantity: float
    price: float
    currency: str
    avg_cost_before: float | None
    qty_before: float
    fee: float = 0.0
    fx_krw: float | None = None
    origin: str = "manual"
    note: str | None = None
    date_estimated: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.date_estimated, bool):
            raise ValueError(f"trade {self.id}: date_estimated must be True or False")
        if self.side not in ("buy", "sell"):
            raise ValueError(f"trade {self.id}: side must be buy or sell")
        if not isinstance(self.date, date):
            raise ValueError(f"trade {self.id}: date must be a date")
        q = _num(f"trade {self.id}: quantity", self.quantity, lo=0.0)
        if q <= 0:
            raise ValueError(f"trade {self.id}: quantity must be positive")
        _set(self, "quantity", q)
        _set(self, "price", _num(f"trade {self.id}: price", self.price, lo=0.0))
        _set(self, "qty_before", _num(f"trade {self.id}: qty_before", self.qty_before, lo=0.0))
        if self.avg_cost_before is not None:
            _set(
                self,
                "avg_cost_before",
                _num(f"trade {self.id}: avg_cost_before", self.avg_cost_before, lo=0.0),
            )
        _set(self, "fee", _num(f"trade {self.id}: fee", self.fee, lo=0.0))
        if self.fx_krw is not None:
            fx = _num(f"trade {self.id}: fx_krw", self.fx_krw)
            if fx <= 0:
                raise ValueError(f"trade {self.id}: fx_krw must be positive")
            _set(self, "fx_krw", fx)
        if self.origin not in TRADE_ORIGINS:
            raise ValueError(f"trade {self.id}: origin must be one of {', '.join(TRADE_ORIGINS)}")
        if self.note is not None and not isinstance(self.note, str):
            raise ValueError(f"trade {self.id}: note must be a string or None")


# Trades whose date was only picked roughly (`TradeView.date_estimated`).
DATE_ESTIMATED_NOTE_KO = "언제 샀는지 대략 고른 거래 {n}건은 날짜를 따지는 점검에서 뺐어요"


def count_date_estimated(trades: Iterable[TradeView]) -> int:
    """How many of `trades` carry a roughly picked date."""
    return sum(1 for t in trades if t.date_estimated)


def date_estimated_note_ko(n: int) -> str | None:
    """The caveat for `n` trades left out of date-based checks; None when there are none."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("n must be a non-negative integer")
    return DATE_ESTIMATED_NOTE_KO.format(n=n) if n else None


# Holdings brought in by an import (`origin == "import"`: a screenshot or the typed-in list)
# are a picture of one day, not trades the user made then: no habit check judges them.
IMPORTED_NOTE_KO = (
    "가져오기로 넣은 보유 {n}건은 그날 가진 것을 옮겨 적은 기록이라 거래 습관을 따질 때 쓰지 않아요"
)


def is_imported(t: TradeView) -> bool:
    """Whether `t` came from an import (a snapshot of holdings, not a trading decision)."""
    return t.origin == "import"


def count_imported(trades: Iterable[TradeView]) -> int:
    """How many of `trades` came from an import."""
    return sum(1 for t in trades if is_imported(t))


def imported_note_ko(n: int) -> str | None:
    """The caveat for `n` imported records left out of the habit checks; None for none."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("n must be a non-negative integer")
    return IMPORTED_NOTE_KO.format(n=n) if n else None


def _not_judged(t: TradeView) -> bool:
    """Left out of the checks that judge a decision and its timing: a roughly picked date
    or an imported snapshot."""
    return t.date_estimated or is_imported(t)


# --- weights, concentration, exposure --------------------------------------------------------


@dataclass(frozen=True)
class Weights:
    """One holding's share of equity (`weight_pct`, cash included when known) and of the
    invested amount alone (`invested_weight_pct`, cash is not a bet)."""

    symbol: str
    asset_class: AssetClass
    currency: str
    value_krw: float
    weight_pct: float
    invested_weight_pct: float
    target_pct: float | None


@dataclass(frozen=True)
class Concentration:
    """Invested-basis concentration: largest holding, top three, HHI and 1/HHI."""

    count: int
    top1_symbol: str | None
    top1_pct: float
    top3_pct: float
    hhi: float
    effective_n: float


@dataclass(frozen=True)
class Exposure:
    """Share of equity by asset class and in USD-denominated holdings. `cash_pct` is None
    when no cash record exists; then every share is of the invested amount."""

    equity_krw: float
    invested_krw: float
    stock_pct: float
    crypto_pct: float
    cash_pct: float | None
    usd_pct: float


def _check_holdings(holdings: Sequence[HoldingView]) -> None:
    seen: set[str] = set()
    for h in holdings:
        if h.symbol in seen:
            raise ValueError(f"{h.symbol} appears twice in holdings")
        seen.add(h.symbol)


def _cash(cash_krw: float | None) -> float | None:
    """The cash the user wrote down (`CashRecord.total_krw`): refused with `InputError`."""
    return None if cash_krw is None else _input_num("cash_krw", cash_krw, lo=0.0)


def weights(holdings: Sequence[HoldingView], cash_krw: float | None) -> list[Weights]:
    """Each holding's weight on both bases, in the order given. With no cash record the
    equity base is the invested amount, so both weights agree."""
    _check_holdings(holdings)
    values = {h.symbol: h.value_krw for h in holdings}
    of_equity = holding_shares(values, _cash(cash_krw))
    of_invested = holding_shares(values)
    out: list[Weights] = []
    for h in holdings:
        out.append(
            Weights(
                symbol=h.symbol,
                asset_class=h.asset_class,
                currency=h.currency,
                value_krw=h.value_krw,
                weight_pct=of_equity[h.symbol],
                invested_weight_pct=of_invested[h.symbol],
                target_pct=h.target_pct,
            )
        )
    return out


def concentration(invested: Sequence[Weights]) -> Concentration:
    """Concentration of the invested amount (HHI = Σ wᵢ² over fractions; 1/HHI is how many
    equal-sized holdings would be as concentrated)."""
    shares = sorted((w.invested_weight_pct / 100 for w in invested), reverse=True)
    for s in shares:
        if not _finite(s) or s < 0:
            raise ValueError("invested_weight_pct must be non-negative numbers")
    hhi = float(sum(s * s for s in shares))
    top = max(invested, key=lambda w: w.invested_weight_pct, default=None)
    return Concentration(
        count=len(shares),
        top1_symbol=top.symbol if top is not None else None,
        top1_pct=shares[0] * 100 if shares else 0.0,
        top3_pct=sum(shares[:3]) * 100,
        hhi=hhi,
        effective_n=1.0 / hhi if hhi > 0 else 0.0,
    )


def exposure(holdings: Sequence[HoldingView], cash_krw: float | None) -> Exposure:
    """Shares of equity by asset class, cash, and USD-denominated holdings (currency risk is
    inside the KRW figures, so it is shown separately). USD cash is not counted in `usd_pct`;
    the cash record is a KRW total here."""
    _check_holdings(holdings)
    cash = _cash(cash_krw)
    invested = sum(h.value_krw for h in holdings)
    equity = invested + (cash or 0.0)

    def share(amount: float) -> float:
        return amount / equity * 100 if equity > 0 else 0.0

    return Exposure(
        equity_krw=equity,
        invested_krw=invested,
        stock_pct=share(sum(h.value_krw for h in holdings if h.asset_class == "stock")),
        crypto_pct=share(sum(h.value_krw for h in holdings if h.asset_class == "crypto")),
        cash_pct=None if cash is None else share(cash),
        usd_pct=share(sum(h.value_krw for h in holdings if h.currency == "USD")),
    )


# --- returns in KRW -------------------------------------------------------------------------


def _as_series(name: str, s: pd.Series) -> pd.Series:
    """`s` as a float series on a normalized, sorted, duplicate-free DatetimeIndex. NaN or
    infinite values fail closed; an empty series is allowed (a symbol with no bars)."""
    if not isinstance(s, pd.Series):
        raise ValueError(f"{name}: expected a pandas Series")
    if s.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    values = pd.to_numeric(s, errors="coerce").astype(float).to_numpy()
    if not np.isfinite(values).all():
        raise ValueError(f"{name}: closes have missing or infinite values")
    index = pd.DatetimeIndex(pd.to_datetime(s.index)).normalize()
    out = pd.Series(values, index=index).sort_index()
    return out[~out.index.duplicated(keep="last")]


def _on_grid(s: pd.Series, grid: pd.DatetimeIndex) -> pd.Series:
    """`s` at each grid date: the last value on or before it (NaN before the first bar)."""
    if s.empty:
        return pd.Series(np.nan, index=grid, dtype=float)
    return s.reindex(grid.union(s.index)).ffill().reindex(grid)


def choose_grid(asset_class: Mapping[str, AssetClass]) -> tuple[Grid, int]:
    """The return grid for these holdings and its periods per year: stock sessions when any
    stock is held (coins forward-filled, Monday carries the weekend), else every day."""
    grid: Grid = "stock" if any(c == "stock" for c in asset_class.values()) else "all"
    return grid, PERIODS_PER_YEAR[grid]


def krw_return_frame(
    closes: Mapping[str, pd.Series],
    fx: pd.Series,
    currency: Mapping[str, str],
    grid: Grid | pd.DatetimeIndex | Sequence[date],
    *,
    asset_class: Mapping[str, AssetClass] | None = None,
) -> pd.DataFrame:
    """Daily simple returns of each symbol in KRW (columns = symbols, index = grid dates).

    USD closes are multiplied by the USD/KRW rate of the same date (last known rate on or
    before it); KRW closes are used as they are. `grid` is "stock" (union of the dates with a
    stock bar; needs `asset_class`), "all" (union of every symbol's dates) or an explicit set
    of dates. Prices are forward-filled onto the grid so a coin's Monday return covers the
    weekend; before a symbol's first bar its returns are NaN (short history, reported by
    `risk_window`). The first grid date has no return and is dropped.
    """
    if not closes:
        raise ValueError("closes is empty")
    series = {sym: _as_series(sym, s) for sym, s in closes.items()}
    for sym in series:
        if sym not in currency:
            raise ValueError(f"{sym}: currency is unknown")
        if currency[sym] not in ("USD", "KRW"):
            raise ValueError(f"{sym}: currency must be USD or KRW")
    rate = _as_series("fx", fx)
    if not (rate.empty or (rate > 0).all()):
        raise ValueError("fx: rates must be positive")
    if rate.empty and any(currency[s] == "USD" for s in series):
        raise ValueError("fx is empty but a USD symbol needs it")

    if isinstance(grid, str):
        if grid == "stock":
            if asset_class is None:
                raise ValueError('grid="stock" needs asset_class')
            members = [s for s in series if asset_class.get(s) == "stock"]
            if not members:
                raise ValueError('grid="stock" but no symbol is a stock; use grid="all"')
        elif grid == "all":
            members = list(series)
        else:
            raise ValueError('grid must be "stock", "all" or dates')
        dates = pd.DatetimeIndex([])
        for s in members:
            dates = dates.union(series[s].index)
    else:
        dates = pd.DatetimeIndex(pd.to_datetime(list(grid))).normalize().unique().sort_values()
    if len(dates) < 2:
        raise ValueError("fewer than two grid dates: no returns can be computed")

    fx_on_grid = _on_grid(rate, dates) if not rate.empty else None
    prices = {}
    for sym, s in series.items():
        p = _on_grid(s, dates)
        if currency[sym] == "USD":
            p = p * fx_on_grid
        prices[sym] = p
    frame = pd.DataFrame(prices, index=dates)
    returns = frame / frame.shift(1) - 1.0
    return returns.iloc[1:]


# --- portfolio risk from past returns -----------------------------------------------------------


@dataclass(frozen=True)
class Excluded:
    """A symbol left out of a window for having fewer finite returns than `min_rows`."""

    symbol: str
    bars: int


@dataclass(frozen=True)
class RiskWindow:
    """Volatility and fixed-weight drawdown of the current mix over one past window.

    `weights_pct` and `equity_krw` share one base (equity with cash, or invested only): the
    cash share earns zero, so `annual_vol_pct` and `max_drawdown_pct` are of that base and
    `swing_1sigma_krw = annual_vol × equity_krw`. Symbols with too short a history are
    `excluded`; the others stand in for the whole invested part (renormalised), and
    `coverage_pct` says how much of the invested weight they cover.

    `start`/`end` are the first and last return dates. The index starts at 1.0 on the bar
    before `start`, which is not in the frame: when the deepest fall began there,
    `drawdown_peak` is None and `peak_at_window_start` is True ("창 시작부터").
    """

    name: str
    grid: str
    periods_per_year: int
    rows: int
    start: date | None
    end: date | None
    annual_vol_pct: float
    swing_1sigma_krw: float
    max_drawdown_pct: float
    drawdown_peak: date | None
    drawdown_trough: date | None
    coverage_pct: float
    included: tuple[str, ...]
    excluded: tuple[Excluded, ...]
    method: str
    usable: bool
    reason: str | None
    # Last, with a default, so callers that build a RiskWindow by hand keep working.
    peak_at_window_start: bool = False


def _check_returns(returns: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(returns, pd.DataFrame):
        raise ValueError("returns must be a DataFrame")
    if returns.empty:
        raise ValueError("returns is empty")
    if returns.columns.duplicated().any():
        raise ValueError("returns has duplicate columns")
    frame = returns.astype(float)
    if np.isinf(frame.to_numpy()).any():
        raise ValueError("returns have infinite values")
    return frame


def _drawdown_points(index: pd.Series) -> tuple[float, date | None, date | None, bool]:
    """Max drawdown of the fixed-weight index with the dates of its peak and trough. Row 0 is
    the 1.0 start, whose date is the first return's (the real bar is the one before, which
    the frame does not hold): a peak there has no date and sets the `at_start` flag."""
    values = index.to_numpy(dtype=float)
    dd = max_drawdown(values)
    if dd <= 0 or len(values) == 0:
        return dd, None, None, False
    peaks = np.maximum.accumulate(values)
    falls = np.where(peaks > 0, 1 - values / peaks, 0.0)
    trough = int(np.argmax(falls))
    peak = int(np.argmax(values[: trough + 1]))
    trough_date = _to_date(index.index[trough])
    if peak == 0:
        return dd, None, trough_date, True
    return dd, _to_date(index.index[peak]), trough_date, False


@dataclass(frozen=True, eq=False)
class _WindowBasis:
    """What `risk_window` and `risk_contributions` both stand on, built once by
    `_window_basis` so the two can never disagree: which symbols are in, the common rows
    (`data`), their weights as fractions of the base (`w`, the included symbols standing in
    for the whole invested part) and the covariance Σ = D·C·D (`cov`). `data`, `w` and `cov`
    are None when nothing can be computed; then `reasons[0]` says why. Otherwise `reasons`
    lists what makes the window not usable (empty = usable). `flat` is True when the mix has
    no variance in the window (every included column constant) or the variance is not a
    finite number: `FLAT_WINDOW_KO` is then among the reasons and both callers report a
    volatility of 0 instead of a NaN. `cov` never holds a NaN or an infinity."""

    grid: str
    included: tuple[str, ...]
    excluded: tuple[Excluded, ...]
    coverage_pct: float
    method: str = "none"
    data: pd.DataFrame | None = None
    w: np.ndarray | None = None
    cov: np.ndarray | None = None
    reasons: tuple[str, ...] = ()
    flat: bool = False


def _window_basis(
    frame: pd.DataFrame,
    weights_pct: Mapping[str, float],
    periods_per_year: int,
    min_rows: int,
    min_coverage: float,
    grid: str | None,
) -> _WindowBasis:
    """Inclusion, coverage, weights and covariance for one window; `frame` has already been
    through `_check_returns`."""
    if periods_per_year <= 0:
        raise ValueError("periods_per_year must be positive")
    grid_name = grid or ("stock" if periods_per_year == PERIODS_PER_YEAR["stock"] else "all")
    w_all = {s: _num(f"weights_pct[{s}]", w, lo=0.0) for s, w in weights_pct.items()}
    held = {s: w for s, w in w_all.items() if w > 0}

    included: list[str] = []
    excluded: list[Excluded] = []
    for s in held:
        bars = int(np.isfinite(frame[s].to_numpy()).sum()) if s in frame.columns else 0
        if bars >= min_rows:
            included.append(s)
        else:
            excluded.append(Excluded(s, bars))
    total = sum(held.values())
    covered = sum(held[s] for s in included)
    coverage_pct = covered / total * 100 if total > 0 else 0.0

    def empty(reason: str) -> _WindowBasis:
        return _WindowBasis(
            grid_name, tuple(included), tuple(excluded), coverage_pct, reasons=(reason,)
        )

    if not held:
        return empty("보유 종목이 없습니다")
    if not included:
        short = _names_ko(e.symbol for e in excluded)
        return empty(f"모든 종목의 이력이 {min_rows}일보다 짧습니다({short})")

    data = frame[included].dropna()
    rows = len(data)
    if rows < 2:
        return empty(f"겹치는 날이 {rows}일로 계산할 수 없습니다")

    # The included symbols stand in for the whole invested part; cash (the rest of the base)
    # earns zero.
    w = np.array([held[s] / covered * (total / 100.0) for s in included])
    sigma = data.std(ddof=1).to_numpy(dtype=float)
    if len(included) == 1:
        method = "single"
        corr = np.eye(1)
    else:
        corr = correlation(data, min_rows)
        method = "ledoit_wolf" if rows >= min_rows else "identity"
    cov = np.outer(sigma, sigma) * corr
    # A constant column has no correlation (0/0 in `aggregate.correlation`), and its standard
    # deviation is exactly 0, so the NaN sits only where the true covariance is 0.
    cov = np.where(np.isfinite(cov), cov, 0.0)
    variance = float(w @ cov @ w)
    # `not >` so a variance that is not a number counts as flat too: fail closed.
    flat = not (math.isfinite(variance) and variance > FLAT_VARIANCE)

    reasons: list[str] = []
    if coverage_pct < min_coverage * 100 - EPS:
        short = _names_ko(e.symbol for e in excluded)
        reasons.append(
            f"이력이 {min_rows}일보다 짧은 종목({short})을 빼면 비중의 "
            f"{coverage_pct:.0f}%만 남아 {min_coverage:.0%}에 못 미칩니다"
        )
    if rows < min_rows:
        reasons.append(f"겹치는 날이 {rows}일로 {min_rows}일보다 적습니다")
    if flat:
        reasons.append(FLAT_WINDOW_KO)
    return _WindowBasis(
        grid_name,
        tuple(included),
        tuple(excluded),
        coverage_pct,
        method=method,
        data=data,
        w=w,
        cov=cov,
        reasons=tuple(reasons),
        flat=flat,
    )


def risk_window(
    returns: pd.DataFrame,
    weights_pct: Mapping[str, float],
    equity_krw: float,
    *,
    name: str,
    periods_per_year: int,
    min_rows: int = 120,
    min_coverage: float = 0.75,
    grid: str | None = None,
) -> RiskWindow:
    """Risk of holding today's weights through the past returns in `returns` (already cut to
    the window).

    Σ = D·C·D with C the shrunk correlation (`aggregate.correlation`, identity when the
    window has fewer than `min_rows` common rows) and D the sample standard deviations;
    `annual_vol = √(wᵀΣw)·√periods_per_year`. The drawdown is that of the fixed-weight index
    `Π(1 + Σᵢ wᵢ rᵢₜ)` (rebalanced daily, costs ignored). Not usable when the included
    symbols cover less than `min_coverage` of the invested weight or fewer than `min_rows`
    rows remain; the reason is spelled out in Korean. Nothing is replaced by a proxy.

    A flat window fails closed: when the mix has no variance (every included column is
    constant) or the variance is not a finite number, the volatility and the swing are 0,
    `usable` is False and `FLAT_WINDOW_KO` is among the reasons, exactly as in
    `risk_contributions`. One constant column among moving ones is not flat: it adds
    nothing to the variance and the window stays usable.
    """
    frame = _check_returns(returns)
    equity = _num("equity_krw", equity_krw, lo=0.0)
    basis = _window_basis(frame, weights_pct, periods_per_year, min_rows, min_coverage, grid)
    grid_name, coverage_pct = basis.grid, basis.coverage_pct
    included, excluded = basis.included, basis.excluded

    def empty(reason: str) -> RiskWindow:
        return RiskWindow(
            name=name,
            grid=grid_name,
            periods_per_year=periods_per_year,
            rows=0,
            start=None,
            end=None,
            annual_vol_pct=0.0,
            swing_1sigma_krw=0.0,
            max_drawdown_pct=0.0,
            drawdown_peak=None,
            drawdown_trough=None,
            peak_at_window_start=False,
            coverage_pct=coverage_pct,
            included=tuple(included),
            excluded=tuple(excluded),
            method="none",
            usable=False,
            reason=reason,
        )

    if basis.data is None or basis.w is None or basis.cov is None:
        return empty(basis.reasons[0])
    data, w, cov, method = basis.data, basis.w, basis.cov, basis.method
    rows = len(data)
    variance = float(w @ cov @ w)
    # A flat window (no variance, or one that is not a number) reports 0 and is not usable
    # (`FLAT_WINDOW_KO` in the reasons): a NaN must not reach the response.
    annual_vol = 0.0 if basis.flat else math.sqrt(max(variance, 0.0)) * math.sqrt(periods_per_year)

    portfolio = data.to_numpy(dtype=float) @ w
    index = pd.Series(np.cumprod(1.0 + portfolio), index=data.index)
    index = pd.concat([pd.Series([1.0], index=[data.index[0]]), index])
    dd, peak, trough, peak_at_start = _drawdown_points(index)

    reasons = basis.reasons
    return RiskWindow(
        name=name,
        grid=grid_name,
        periods_per_year=periods_per_year,
        rows=rows,
        start=_to_date(data.index[0]),
        end=_to_date(data.index[-1]),
        annual_vol_pct=annual_vol * 100,
        swing_1sigma_krw=annual_vol * equity,
        max_drawdown_pct=dd * 100,
        drawdown_peak=peak,
        drawdown_trough=trough,
        peak_at_window_start=peak_at_start,
        coverage_pct=coverage_pct,
        included=tuple(included),
        excluded=tuple(excluded),
        method=method,
        usable=not reasons,
        reason="; ".join(reasons) if reasons else None,
    )


@dataclass(frozen=True)
class RiskContribution:
    """One symbol's part in the swing of the mix over a past window.

    `weight_pct` is the weight the calculation used (percent of the base; the input weight
    when nothing was excluded, otherwise renormalised over the included symbols as in
    `risk_window`). `standalone_vol_pct` is the symbol's own annualised volatility on the
    window's common rows. `contribution_pct` is its share of the portfolio variance,
    `wᵢ(Σw)ᵢ / wᵀΣw × 100`: the shares add up to 100 and one can be negative (a holding that
    moved against the rest). `vol_contribution_pct` is the same split in volatility points,
    `wᵢ(Σw)ᵢ / √(wᵀΣw) · √periods_per_year × 100`, adding up to the window's
    `annual_vol_pct`. Both are 0 when the window is flat.
    """

    symbol: str
    weight_pct: float
    standalone_vol_pct: float
    contribution_pct: float
    vol_contribution_pct: float


@dataclass(frozen=True)
class RiskContributions:
    """`risk_contributions` of one window: `items` in the order of `included` (the order the
    weights were given in), nothing sorted. The other fields mean what they mean on
    `RiskWindow` and are equal to those of `risk_window` called with the same arguments.
    Excluded symbols have no item. Not usable for the reasons `risk_window` gives, or when
    the window is flat (no variance to split; `annual_vol_pct` is then 0)."""

    name: str
    grid: str
    periods_per_year: int
    rows: int
    start: date | None
    end: date | None
    annual_vol_pct: float
    coverage_pct: float
    included: tuple[str, ...]
    excluded: tuple[Excluded, ...]
    method: str
    usable: bool
    reason: str | None
    items: tuple[RiskContribution, ...]


def risk_contributions(
    returns: pd.DataFrame,
    weights_pct: Mapping[str, float],
    *,
    name: str,
    periods_per_year: int,
    min_rows: int = 120,
    min_coverage: float = 0.75,
    grid: str | None = None,
) -> RiskContributions:
    """Which holdings made the swing of this mix in the past window: each symbol's share of
    the portfolio variance and its own volatility.

    Takes the arguments of `risk_window` (without the equity) and stands on the same
    `_window_basis`: same included and excluded symbols, same common rows, same weights and
    the same Σ = D·C·D with the shrunk correlation, so `annual_vol_pct` here equals the
    window's and the `vol_contribution_pct` add up to it. Cash (weights adding up to less
    than 100) earns zero: it lowers the volatility but not the shares, which depend only on
    the proportions between holdings. A past-data description, not a forecast.
    """
    frame = _check_returns(returns)
    basis = _window_basis(frame, weights_pct, periods_per_year, min_rows, min_coverage, grid)

    def result(
        rows: int,
        start: date | None,
        end: date | None,
        annual_vol_pct: float,
        reasons: Sequence[str],
        items: Sequence[RiskContribution],
    ) -> RiskContributions:
        return RiskContributions(
            name=name,
            grid=basis.grid,
            periods_per_year=periods_per_year,
            rows=rows,
            start=start,
            end=end,
            annual_vol_pct=annual_vol_pct,
            coverage_pct=basis.coverage_pct,
            included=basis.included,
            excluded=basis.excluded,
            method=basis.method,
            usable=not reasons,
            reason="; ".join(reasons) if reasons else None,
            items=tuple(items),
        )

    if basis.data is None or basis.w is None or basis.cov is None:
        return result(0, None, None, 0.0, basis.reasons, ())
    data, w, cov = basis.data, basis.w, basis.cov
    annualise = math.sqrt(periods_per_year)
    variance = float(w @ cov @ w)
    parts = w * (cov @ w)  # wᵢ(Σw)ᵢ, adding up to the variance
    own = np.sqrt(np.clip(np.diag(cov), 0.0, None))
    flat = basis.flat  # decided once in `_window_basis`, so `risk_window` agrees
    sd = 0.0 if flat else math.sqrt(variance)
    items = [
        RiskContribution(
            symbol=s,
            weight_pct=float(w[i]) * 100,
            standalone_vol_pct=float(own[i]) * annualise * 100,
            contribution_pct=0.0 if flat else float(parts[i]) / variance * 100,
            vol_contribution_pct=0.0 if flat else float(parts[i]) / sd * annualise * 100,
        )
        for i, s in enumerate(basis.included)
    ]
    return result(
        len(data),
        _to_date(data.index[0]),
        _to_date(data.index[-1]),
        sd * annualise * 100,
        basis.reasons,
        items,
    )


@dataclass(frozen=True)
class WhatIfWeights:
    """Weights the user typed in for a what-if, checked. `weights_pct` has every held symbol
    in the order of the holdings (0 for one left out or set to 0) and can be passed to
    `risk_window` and `risk_contributions` as it is; `invested_pct` is their sum and
    `cash_pct = 100 − invested_pct` is what those functions treat as cash earning zero."""

    weights_pct: dict[str, float]
    invested_pct: float
    cash_pct: float


def what_if_weights(weights_pct: Mapping[str, float], held: Iterable[str]) -> WhatIfWeights:
    """Validate what-if weights (percent of the same base as the diagnosis: equity with cash
    when cash is recorded, the invested amount otherwise) over the symbols held today.

    Fails closed with `InputError` (a ValueError, in Korean for the screen): a weight that is
    not a finite number or is negative, a symbol that is not held (a what-if never brings in
    a new symbol), a sum above 100 (no leverage), or no positive weight at all. An empty or
    duplicated `held` (the ledger's, not the user's) is a plain ValueError. A held symbol
    left out counts as 0 (moved to cash). A sum above 100 by float noise only
    (`WHAT_IF_SUM_TOL`) is scaled back to 100.

    Cash: whatever the weights leave below 100 is cash at zero return. `risk_window` already
    works that way (weights are fractions of the base, the rest earns nothing), so the
    service calls it with `.weights_pct` and the same equity as the diagnosis to get the
    volatility, `swing_1sigma_krw` and the fixed-weight drawdown of the what-if mix.
    """
    symbols = list(held)
    # `held` is the ledger's (internal: plain ValueError); the weights are the user's
    # (`InputError` in Korean).
    if not symbols:
        raise ValueError("held is empty")
    if len(set(symbols)) != len(symbols):
        raise ValueError("held has duplicate symbols")
    unknown = [s for s in weights_pct if s not in symbols]
    if unknown:
        names = ", ".join(display_symbol(str(s)) for s in unknown)
        raise InputError(WHAT_IF_UNKNOWN_SYMBOL_KO.format(symbols=names), "weights_pct")
    out = {
        s: _input_num(
            "weights_pct",
            weights_pct[s],
            lo=0.0,
            label=f"{display_symbol(s)} 비중",
        )
        if s in weights_pct
        else 0.0
        for s in symbols
    }
    total = sum(out.values())
    if total > 100.0 + WHAT_IF_SUM_TOL:
        # Ten significant digits: the smallest refused sum (100.000001…) must not print "100".
        raise InputError(WHAT_IF_OVER_100_KO.format(total=f"{total:.10g}"), "weights_pct")
    if not any(v > 0 for v in out.values()):
        raise InputError(WHAT_IF_ALL_ZERO_KO, "weights_pct")
    if total > 100.0:
        out = {s: v * (100.0 / total) for s, v in out.items()}
        total = 100.0
    return WhatIfWeights(weights_pct=out, invested_pct=total, cash_pct=100.0 - total)


@dataclass(frozen=True)
class CorrelationTable:
    """Shrunk correlation of the symbols with enough rows; `excluded` had fewer."""

    symbols: tuple[str, ...]
    matrix: tuple[tuple[float, ...], ...]
    method: str
    rows: int
    excluded: tuple[str, ...]


def correlation_table(returns: pd.DataFrame, min_rows: int = 120) -> CorrelationTable:
    """Pairwise correlation of daily returns for the UI heatmap (Ledoit-Wolf shrinkage; the
    identity when fewer than `min_rows` common rows remain)."""
    frame = _check_returns(returns)
    counts = {c: int(np.isfinite(frame[c].to_numpy()).sum()) for c in frame.columns}
    symbols = [c for c in frame.columns if counts[c] >= min_rows]
    excluded = tuple(c for c in frame.columns if counts[c] < min_rows)
    if not symbols:
        return CorrelationTable((), (), "none", 0, excluded)
    data = frame[symbols].dropna()
    rows = len(data)
    if len(symbols) == 1:
        corr, method = np.eye(1), "single"
    elif rows < min_rows:
        corr, method = np.eye(len(symbols)), "identity"
    else:
        corr, method = correlation(data, min_rows), "ledoit_wolf"
    matrix = tuple(tuple(float(x) for x in row) for row in corr)
    return CorrelationTable(tuple(symbols), matrix, method, rows, excluded)


@dataclass(frozen=True)
class Beta:
    """OLS slope of a symbol's returns on a benchmark's, with the fit's r² and row count."""

    beta: float
    r2: float
    rows: int


def beta(y: pd.Series, x: pd.Series, min_rows: int = 60) -> Beta | None:
    """`cov(y, x) / var(x)` on the dates both have; None with fewer than `min_rows` common
    rows or a flat benchmark. Pass returns in one currency so the rate does not enter."""
    ys, xs = y.astype(float), x.astype(float)
    if np.isinf(ys.to_numpy()).any() or np.isinf(xs.to_numpy()).any():
        raise ValueError("returns have infinite values")
    both = pd.concat([ys.rename("y"), xs.rename("x")], axis=1, join="inner").dropna()
    rows = len(both)
    if rows < max(min_rows, 2):
        return None
    var_x = float(both["x"].var(ddof=1))
    # A constant non-zero benchmark has a variance of about 1e-36, not 0, so "flat" is judged
    # relative to the size of x (mean of x²), not against exact zero.
    scale = float((both["x"] ** 2).mean())
    if not math.isfinite(var_x) or var_x <= 1e-12 * max(scale, 1e-300):
        return None
    cov = float(both["y"].cov(both["x"]))
    var_y = float(both["y"].var(ddof=1))
    r2 = cov * cov / (var_x * var_y) if var_y > 0 else 0.0
    return Beta(beta=cov / var_x, r2=r2, rows=rows)


# --- the actual value curve ---------------------------------------------------------------------


def _aligned(values: pd.Series, flows: pd.Series | None) -> tuple[pd.Series, np.ndarray]:
    """`values` on a normalized DatetimeIndex and the flow of each of its days (0 where
    none), whether the two were indexed by Timestamps or by dates."""
    if not isinstance(values, pd.Series):
        raise ValueError("values must be a Series")
    if values.empty:
        raise ValueError("values is empty")
    data = values.astype(float).to_numpy()
    if not np.isfinite(data).all():
        raise ValueError("values have missing or infinite values")
    index = pd.DatetimeIndex(pd.to_datetime(values.index)).normalize()
    if index.duplicated().any():
        raise ValueError("values has duplicate dates")
    v = pd.Series(data, index=index).sort_index()
    if flows is None or flows.empty:
        return v, np.zeros(len(v))
    f = flows.astype(float)
    if not np.isfinite(f.to_numpy()).all():
        raise ValueError("flows have missing or infinite values")
    f.index = pd.DatetimeIndex(pd.to_datetime(f.index)).normalize()
    f = f.groupby(level=0).sum().reindex(v.index).fillna(0.0)
    return v, f.to_numpy(dtype=float)


def twr_index(values: pd.Series, flows: pd.Series | None = None) -> pd.Series:
    """Time-weighted index of a value curve, 1.0 on the first date.

    `r_d = (V_d − V_{d−1} − f_d) / V_{d−1}` with `f_d` the net cash that entered that day
    (buys positive, sells negative), so deposits do not look like gains. A day after a zero
    value (nothing was held; the curve starts again) counts as 0. Drawdowns and kill-switch
    triggers are then read off this index (`risk.max_drawdown`, `risk.kill_switch_triggers`),
    for information only.

    Fails closed rather than producing an index at or below zero: a negative value, or a day
    with `V_{d−1} > 0` whose `1 + r_d = (V_d − f_d) / V_{d−1}` is not positive (the day's
    deposit alone is at least the value, as happens when an imported trade's price is off by
    orders of magnitude), raises ValueError naming the date, and the caller shows the reason
    instead of a drawdown figure.
    """
    v, f = _aligned(values, flows)
    vals = v.to_numpy(dtype=float)
    negative = np.flatnonzero(vals < 0)
    if len(negative):
        raise ValueError(TWR_NEGATIVE_VALUE_KO.format(day=_to_date(v.index[int(negative[0])])))
    prev = vals[:-1]
    after = vals[1:] - f[1:]  # V_d − f_d = V_{d−1} · (1 + r_d)
    floored = np.flatnonzero((prev > 0) & (after <= 0))
    if len(floored):
        day = _to_date(v.index[int(floored[0]) + 1])
        raise ValueError(TWR_RETURN_FLOOR_KO.format(day=day))
    r = np.zeros(len(vals))
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = np.where(prev > 0, after / prev - 1.0, 0.0)
    return pd.Series(np.cumprod(1.0 + r), index=v.index)


@dataclass(frozen=True)
class PeriodReview:
    """Change of the value curve over (start, end] split into cash put in and market result."""

    start: date
    end: date
    start_point: date | None
    end_point: date
    start_value_krw: float
    end_value_krw: float
    change_krw: float
    contributions_krw: float
    market_pnl_krw: float


def period_review(
    history: pd.Series, flows: pd.Series | None, start: date, end: date
) -> PeriodReview:
    """Value at the last point on or before `start` and on or before `end`, the net cash
    that entered in (start, end], and `market_pnl = change − contributions`. With no point on
    or before `start` the start value is 0 (nothing was held yet), so the first buy counts as
    a contribution and not as a market gain."""
    if end < start:
        raise ValueError("end must not be before start")
    h = history.astype(float)
    if h.empty:
        raise ValueError("history is empty")
    if not np.isfinite(h.to_numpy()).all():
        raise ValueError("history has missing or infinite values")
    dates = [_to_date(d) for d in h.index]
    h = pd.Series(h.to_numpy(dtype=float), index=dates).sort_index()
    before_start = h[[d <= start for d in h.index]]
    before_end = h[[d <= end for d in h.index]]
    if before_end.empty:
        raise ValueError("history has no point on or before end")
    start_point = _to_date(before_start.index[-1]) if not before_start.empty else None
    start_value = float(before_start.iloc[-1]) if not before_start.empty else 0.0
    end_value = float(before_end.iloc[-1])
    contributions = 0.0
    if flows is not None and not flows.empty:
        f = flows.astype(float)
        if not np.isfinite(f.to_numpy()).all():
            raise ValueError("flows have missing or infinite values")
        for d, amount in f.items():
            when = _to_date(d)
            if start < when <= end:
                contributions += float(amount)
    change = end_value - start_value
    return PeriodReview(
        start=start,
        end=end,
        start_point=start_point,
        end_point=_to_date(before_end.index[-1]),
        start_value_krw=start_value,
        end_value_krw=end_value,
        change_krw=change,
        contributions_krw=contributions,
        market_pnl_krw=change - contributions,
    )


# --- targets and rebalancing -----------------------------------------------------------------


@dataclass(frozen=True)
class TargetPlan:
    """Target weights over the current holdings only (fractions of equity, sum ≤ 1).

    `source[symbol]`: "symbol" (the user's own target), "remainder" (the class target left
    after explicit ones, split by current value), "scaled" (explicit targets scaled to fit
    the class), "class_zero" (the class target is 0, so the position is to be closed).
    `class_targets` are percent of the class base (`class_basis`: invested + cash when cash is
    compared, else the invested amount), over the held classes: None for a class not held,
    and for cash when it is not recorded or no cash target is set. `unallocated_pct` (same
    base) is what a held class cannot place (every holding of it has an explicit target of 0
    while the class target is above 0); it stays cash. `cash_kept`: recorded cash is left
    where it is (no cash target set), and `rebalance_plan` pays for buys from sells alone.
    `crypto` (the coins of the book) and `max_crypto_weight` (the crypto cap, a fraction of
    equity) are what `rebalance_plan` needs to keep coins as a whole at or under that cap.
    `holdings`, `policy`, `limits` and `cash_known` are what the plan was made from:
    `rebalance_plan` makes the targets again from them as the book moves. Without them (a plan
    written by hand) the targets stay as they are.
    """

    targets: dict[str, float]
    source: dict[str, TargetSource]
    class_targets: dict[str, float | None]
    unallocated_pct: float
    capped: tuple[str, ...]
    notes: tuple[str, ...] = ()
    cash_kept: bool = False
    crypto: tuple[str, ...] = ()
    max_crypto_weight: float = 1.0
    holdings: tuple["HoldingView", ...] = ()
    policy: "Policy | None" = None
    limits: RiskLimits | None = None
    cash_known: bool = False


def cap_class_weights(
    target: Mapping[str, float], asset_class: Mapping[str, str], caps: Mapping[str, float]
) -> dict[str, float]:
    """Scale each asset class's weights down proportionally when their sum exceeds the
    class's cap (fractions). Classes without a cap are untouched."""
    out: dict[str, float] = {}
    for s, w in target.items():
        out[s] = _num(f"target[{s}]", w, lo=0.0)
        if s not in asset_class:
            raise ValueError(f"{s}: asset_class is unknown")
    for cls, cap in caps.items():
        limit = _num(f"caps[{cls}]", cap, lo=0.0)
        members = [s for s in out if asset_class[s] == cls]
        total = sum(out[s] for s in members)
        if total > limit + EPS and total > 0:
            scale = limit / total
            for s in members:
                out[s] *= scale
    return out


def _class_targets(policy: Policy, cash_compared: bool) -> dict[str, float | None]:
    """Class targets in percent of the base: as written when cash is compared; otherwise
    stock and crypto renormalised to the invested amount and no cash target."""
    if cash_compared:
        return {
            "stock": policy.target_stock_pct,
            "crypto": policy.target_crypto_pct,
            "cash": policy.target_cash_pct,
        }
    invested = policy.target_stock_pct + policy.target_crypto_pct
    if invested <= 0:
        return {"stock": 0.0, "crypto": 0.0, "cash": None}
    return {
        "stock": policy.target_stock_pct / invested * 100,
        "crypto": policy.target_crypto_pct / invested * 100,
        "cash": None,
    }


def cash_is_compared(policy: Policy, cash_known: bool) -> bool:
    """Whether cash is one of the compared classes: it is recorded and the policy has a cash
    target. A cash target of 0 means "no cash target was set", not "I want 0% cash"
    (ISSUE-109): every preset leaves it at 0, so writing down an emergency fund must not turn
    into "cash over its target"."""
    return cash_known and policy.target_cash_pct > EPS


def held_class_targets(
    policy: Policy, cash_known: bool, held: Iterable[str]
) -> dict[str, float | None]:
    """The target half of `class_basis` (callers use that one, so the shares they compare have
    the same base): `_class_targets` with the stock or crypto target of a class nobody holds
    left out (None) and the rest scaled back to 100 (lead decision 2026-12-04, ISSUE-097). A
    beginner on the default 80/20 who holds no coin is not "above the stock target" because
    of an empty coin share they never chose, the same principle as `construct_targets`, which
    never proposes what to buy for that share. Cash is in only when `cash_is_compared`; else
    it is None and the targets are over the invested money. When the kept targets add up to
    0 they are kept as they are (a held class with a target of 0 stays outside)."""
    compared = cash_is_compared(policy, cash_known)
    base = _class_targets(policy, compared)
    have = set(held)
    keep = [c for c in ("stock", "crypto") if c in have]
    if compared:
        keep.append("cash")
    out: dict[str, float | None] = {c: None for c in CLASSES}
    total = sum(base[c] or 0.0 for c in keep)
    for c in keep:
        value = base[c] or 0.0
        out[c] = value / total * 100 if total > EPS else value
    return out


@dataclass(frozen=True)
class ClassBasis:
    """What a class comparison stands on: the targets and the shares, over one base.

    `targets` (percent, None for a class with no line) and `shares` (percent of `base`; cash
    None when it is not compared) always have the same denominator. `base` is the invested
    amount, plus cash only when `cash_compared`, in the unit of the amounts given.
    `cash_left_out`: cash is recorded but not compared, because no cash target is set."""

    targets: dict[str, float | None]
    shares: dict[str, float | None]
    base: float
    cash_compared: bool
    cash_left_out: bool


def class_basis(
    policy: Policy,
    stock: float,
    crypto: float,
    cash: float | None,
    held: Iterable[str] | None = None,
) -> ClassBasis:
    """The one place that says what a class weight is a share of and what it is compared with
    (ISSUE-109/110). The before-buy check (before and after the buy, "class_over"), the
    diagnosis' `class_drift`, the rebalance and the learn page's `class_drift_evidence` all
    read it, so the same book is never outside its targets on one screen and inside on
    another.

    `stock`, `crypto` and `cash` are amounts in any one shared unit (won, or percent of
    equity); `cash` None: not recorded. `held` are the classes held (a position worth nothing
    is still held); None: the classes with an amount above 0.

    Cash compared (recorded, and a cash target above 0): shares of invested + cash. Otherwise
    shares of the invested amount alone, against the stock and crypto targets scaled to 100,
    and cash has neither a share nor a target."""
    for name, value in (("stock", stock), ("crypto", crypto), ("cash", cash)):
        if value is not None and not (_finite(value) and value >= 0):
            raise ValueError(f"class_basis: {name} is negative or not a finite number")
    amounts = {"stock": float(stock), "crypto": float(crypto)}
    recorded = None if cash is None else float(cash)
    have = {c for c, v in amounts.items() if v > 0} if held is None else set(held)
    compared = cash_is_compared(policy, recorded is not None)
    base = sum(amounts.values()) + ((recorded or 0.0) if compared else 0.0)

    def share(amount: float) -> float:
        return amount / base * 100 if base > 0 else 0.0

    return ClassBasis(
        targets=held_class_targets(policy, recorded is not None, have),
        shares={
            "stock": share(amounts["stock"]),
            "crypto": share(amounts["crypto"]),
            "cash": share(recorded or 0.0) if compared else None,
        },
        base=base,
        cash_compared=compared,
        cash_left_out=recorded is not None and not compared,
    )


def _cash_left_out_note(policy: Policy) -> str:
    """Why cash has no class line: no cash target was set, or one was but cash is not written
    down."""
    if policy.target_cash_pct > EPS:
        return CASH_UNKNOWN_TARGET_NOTE_KO
    return CASH_NO_TARGET_NOTE_KO


def _remainder_zero_note(label: str, rest: Sequence[HoldingView]) -> str:
    """Note for symbols without a target that end at 0% because the explicit targets of
    their class already fill the class target."""
    return REMAINDER_ZERO_NOTE_KO.format(
        cls=label, n=len(rest), symbols=_names_ko(h.symbol for h in rest)
    )


def construct_targets(
    holdings: Sequence[HoldingView],
    policy: Policy,
    limits: RiskLimits,
    *,
    cash_known: bool,
    cash_krw: float | None = None,
    proceeds_krw: float = 0.0,
) -> TargetPlan:
    """Target weights from the policy's class targets and the user's per-symbol targets,
    over the holdings passed in and nothing else.

    `proceeds_krw`: money from the sells so far that is in the book while cash is not recorded
    (`_settle` only). It is part of equity, which the caps are fractions of, and of no class.

    `cash_known`: cash is recorded. `cash_krw` is its amount; it is needed (ValueError
    without it) when cash is recorded but the policy has no cash target (ISSUE-109), and
    refused when cash is not recorded. In that case (`cash_kept`) the recorded cash stays
    where it is: class targets and explicit symbol targets are shares of the invested money
    (`class_basis`), and `targets` converts them to fractions of equity, cash included, so
    they add up to at most what is invested today. Explicit symbol targets share that base
    because they are added up against the class target, and because the rule check compares
    them with the same weight (`below_target`: share of the holdings, no cash). The symbol
    cap and the crypto cap stay fractions of equity with cash in it.

    Per class: explicit symbol targets (percent of the class base) are kept; if they exceed the
    class target they are scaled down (note `targets_exceed_class`); what the class has left
    goes to the symbols without a target in proportion to their current value; if every
    symbol has a target and they fall short, they are scaled up (note). When the explicit
    targets already fill (or exceed) the class, the symbols without a target get 0, which a
    rebalance reads as closing them, so a note names them. Then `cap_class_weights` applies
    the crypto cap and `risk.cap_weights` the symbol caps and the no-leverage rule.

    Class targets are over the classes held (`class_basis`, D-042 4): the target of a
    stock or crypto class nobody holds is left out and the held classes (cash too when it is
    compared) are scaled back to 100, so a stock-only book on 80/20 is not told to move 20%
    of its stocks into cash for a coin share it never chose; a note says so and still names
    nothing to buy. `class_targets` are these targets (None for a class not held or not
    compared). `unallocated_pct` is only what a held class cannot place: a class target above
    0 whose every holding has an explicit target of 0 (it stays cash).
    """
    _check_holdings(holdings)
    cash = _cash(cash_krw)
    if not cash_known and cash is not None:
        raise ValueError("cash_krw given while cash is not recorded")
    if cash_known and cash is None and not cash_is_compared(policy, True):
        raise ValueError("cash_krw is needed: recorded cash stays out of the targets")
    invested = {
        c: sum(h.value_krw for h in holdings if h.asset_class == c) for c in ("stock", "crypto")
    }
    basis = class_basis(
        policy,
        invested["stock"],
        invested["crypto"],
        (cash or 0.0) if cash_known else None,
        {h.asset_class for h in holdings},
    )
    classes = basis.targets
    written = _class_targets(policy, basis.cash_compared)
    # Fractions of the class base → fractions of equity (the orders, the caps): less than 1
    # only when cash is left out of the base.
    equity = sum(invested.values()) + (cash or 0.0) + proceeds_krw
    to_equity = basis.base / equity if not basis.cash_compared and equity > 0 else 1.0
    cash_kept = basis.cash_left_out and (cash or 0.0) > 0
    pct: dict[str, float] = {}
    source: dict[str, TargetSource] = {}
    notes: list[str] = []
    unallocated = 0.0
    if cash_kept:
        own = any(h.target_pct is not None for h in holdings)
        more = f". {CASH_KEPT_SYMBOL_TARGET_NOTE_KO}" if own else ""
        notes.append(CASH_KEPT_NOTE_KO + more)
    elif not basis.cash_compared:
        unknown = policy.target_cash_pct > EPS
        notes.append(REBALANCE_CASH_UNKNOWN_KO if unknown else REBALANCE_NO_CASH_TARGET_KO)

    for cls in ("stock", "crypto"):
        target = classes[cls] or 0.0
        members = [h for h in holdings if h.asset_class == cls]
        label = CLASS_LABELS_KO[cls]
        if not members:
            if (written[cls] or 0.0) > EPS:
                notes.append(EMPTY_CLASS_NOTE_KO.format(cls=label, target=_short_pct(written[cls])))
            continue
        if target <= EPS:
            for h in members:
                pct[h.symbol], source[h.symbol] = 0.0, "class_zero"
            continue
        explicit = {h.symbol: h.target_pct for h in members if h.target_pct is not None}
        rest = [h for h in members if h.target_pct is None]
        total_explicit = sum(explicit.values())
        sum_ko, target_ko = _short_pcts(total_explicit, target)
        if total_explicit > target + EPS:
            scale = target / total_explicit
            for s, t in explicit.items():
                pct[s], source[s] = t * scale, "scaled"
            for h in rest:
                pct[h.symbol], source[h.symbol] = 0.0, "remainder"
            scaled_ko = (
                f"{label} 종목 목표의 합 {sum_ko}%가 {label} 전체 목표 {target_ko}%를 "
                f"넘어 비례로 줄였어요"
            )
            # One line with what it does to the symbols without a target.
            notes.append(scaled_ko + (f". {_remainder_zero_note(label, rest)}" if rest else ""))
        elif rest:
            for s, t in explicit.items():
                pct[s], source[s] = t, "symbol"
            remainder = max(target - total_explicit, 0.0)
            value = sum(h.value_krw for h in rest)
            for h in rest:
                share = h.value_krw / value if value > 0 else 1.0 / len(rest)
                pct[h.symbol], source[h.symbol] = remainder * share, "remainder"
            if remainder <= EPS:
                notes.append(_remainder_zero_note(label, rest))
        elif total_explicit <= EPS:
            for s in explicit:
                pct[s], source[s] = 0.0, "symbol"
            unallocated += target
            notes.append(
                f"{label} 종목 목표가 모두 0%라 {label} 전체 목표 {target_ko}%를 나누지 못했어요"
            )
        elif total_explicit < target - EPS:
            scale = target / total_explicit
            for s, t in explicit.items():
                pct[s], source[s] = t * scale, "scaled"
            notes.append(
                f"{label} 종목 목표의 합 {sum_ko}%가 {label} 전체 목표 {target_ko}%에 "
                f"못 미쳐 비례로 늘렸어요"
            )
        else:
            for s, t in explicit.items():
                pct[s], source[s] = t, "symbol"

    fractions = {s: v / 100 * to_equity for s, v in pct.items()}
    asset_class = {h.symbol: h.asset_class for h in holdings}
    after_class = cap_class_weights(
        fractions, asset_class, {"crypto": policy.max_crypto_weight_pct / 100}
    )
    final = cap_weights(after_class, limits)
    capped = tuple(s for s in final if final[s] < fractions[s] - EPS)
    # How much stays cash is not said here: the targets are not where the book ends (the
    # allowed difference, the per-order maximum). `rebalance_notes` says it (ISSUE-126).
    return TargetPlan(
        targets=final,
        source=source,
        class_targets=classes,
        unallocated_pct=unallocated,
        capped=capped,
        notes=tuple(notes),
        cash_kept=cash_kept,
        crypto=tuple(h.symbol for h in holdings if h.asset_class == "crypto"),
        max_crypto_weight=policy.max_crypto_weight_pct / 100,
        holdings=tuple(holdings),
        policy=policy,
        limits=limits,
        cash_known=cash_known,
    )


def _retarget(plan: TargetPlan, positions: Mapping[str, float], equity: float) -> TargetPlan:
    """`plan` made again for `positions` (won) inside the same `equity`, the rest being cash."""
    if plan.policy is None or plan.limits is None:
        return plan
    held = [
        replace(h, value_krw=positions[h.symbol]) for h in plan.holdings if h.symbol in positions
    ]
    cash = max(equity - sum(positions.values()), 0.0)
    if plan.cash_known:
        return construct_targets(held, plan.policy, plan.limits, cash_known=True, cash_krw=cash)
    return construct_targets(held, plan.policy, plan.limits, cash_known=False, proceeds_krw=cash)


def _cash_floor(plan: TargetPlan, book: Book) -> float:
    """The cash (won) no buy may go under: the cash target when cash is compared with one, else
    the cash already there, which the orders leave alone."""
    if plan.policy is None:
        return max(1.0 - sum(plan.targets.values()), 0.0) * book.equity
    target = plan.class_targets["cash"]
    return book.cash if target is None else target / 100 * book.equity


def _settle(book: Book, plan: TargetPlan, limits: RiskLimits, band: float) -> list[OrderDecision]:
    """The orders from `book` to where following this standard stops, one per symbol.

    1. Sold whatever else happens: what stands above a symbol cap, the whole of a symbol whose
       target the user wrote as 0%, the whole of a class whose target is 0% once it is outside
       its allowed range (ISSUE-139 F: "not wanted"; inside the range it is left alone, and it
       is looked at again after every move), and what coins have above the crypto cap together.
    2. The targets are then made again for what is left: a class target is split by value, and
       without a cash target each target is a share of what stays invested, not of the book
       before those sells. A coin bought up to 20% of a book that is about to become half cash
       would stand at 40%, and the next visit would sell it again.
    3. Holdings short of that target by more than `band` percent are bought, each up to the
       per-order maximum, with the cash above `_cash_floor` (the money of (1) first). When that
       is not enough, for the buys or for the cash target itself, the holdings above their
       targets by more than `band` are reduced by the same share of their gaps, by no more than
       is missing: nothing is sold only to sit as cash above its target. Buys that share too
       little money get the same share of what each still needs.
    4. Every move changes the targets a little, so 2 and 3 repeat until nothing moves. Asking
       again with the cash of the book after the orders starts where this ended: no orders,
       unless a per-order maximum cut one."""
    equity = book.equity
    tiny = MIN_ORDER_SHARE * max(equity, 1.0)
    now = {s: v for s, v in book.positions.items() if v > 0}
    per_order = limits.max_order_fraction * equity
    if limits.max_order_krw is not None:
        per_order = min(per_order, limits.max_order_krw)
    coin_cap = plan.max_crypto_weight * equity
    cash = book.cash
    floor = cash
    cash_compared = plan.policy is None or plan.class_targets["cash"] is not None

    def sell(s: str, amount: float) -> None:
        nonlocal cash
        left = now[s] - amount
        cash += now[s] if left <= tiny else amount
        if left <= tiny:
            del now[s]
        else:
            now[s] = left

    def sell_shared(amount: float, gaps: Mapping[str, float]) -> None:
        gaps = {s: g for s, g in gaps.items() if g > 0}
        total = sum(gaps.values())
        if amount > 0 and total > 0:
            for s, gap in gaps.items():
                sell(s, min(amount / total, 1.0) * gap)

    def targets() -> dict[str, float]:
        """What each holding is to be worth now; the cash to keep goes to `floor`."""
        nonlocal floor
        if not now:
            return {}
        made = _retarget(plan, now, equity)
        floor = _cash_floor(made, book)
        return {s: made.targets.get(s, 0.0) * equity for s in now}

    def coins_over(buys: Mapping[str, float]) -> float:
        coins = sum(now.get(s, 0.0) + buys.get(s, 0.0) for s in plan.crypto)
        over = limit_status(coins / equity * 100, plan.max_crypto_weight * 100) == "over"
        return coins - coin_cap if over else 0.0

    def allowed_gap() -> float:
        # `tiny` past it: a gap on the edge to the last digit must read the same on every visit.
        return band / 100 * (equity if cash_compared else sum(now.values())) + tiny

    coins = set(plan.crypto)
    unwanted: list[set[str]] = []  # the classes whose target is 0%
    if plan.policy is not None and plan.policy.target_crypto_pct <= EPS:
        unwanted.append(coins)
    if plan.policy is not None and plan.policy.target_stock_pct <= EPS:
        unwanted.append(set(book.positions) - coins)
    in_unwanted = set().union(*unwanted)

    def sell_unwanted() -> None:
        """Again after each one: without cash in the base, selling one raises the other's share."""
        while True:
            over = [c for c in unwanted if sum(now.get(s, 0.0) for s in c) > allowed_gap()]
            if not over:
                return
            for s in over[0] & now.keys():
                sell(s, now[s])

    closing = {h.symbol for h in plan.holdings if h.target_pct is not None and h.target_pct <= EPS}
    for s, held in list(now.items()):
        cap = limits.symbol_cap(s)
        if s in closing:
            sell(s, held)
        elif limit_status(held / equity * 100, cap * 100) == "over":
            sell(s, held - cap * equity)
    goal = targets()
    sell_shared(coins_over({}), {s: now[s] - goal[s] for s in plan.crypto if s in now})

    wanted: dict[str, float] = {}
    asked: dict[str, float] = {}  # the whole buy to the target when it was last bought
    broke = False  # the money ran out with holdings still short
    for _ in range(REBALANCE_ROUNDS):
        sell_unwanted()
        goal = targets()
        allowed = allowed_gap()
        wanted = {s: goal[s] - now[s] for s in sorted(now) if goal[s] - now[s] > allowed}
        buys = {s: min(w, per_order - (now[s] - book.positions[s])) for s, w in wanted.items()}
        buys = {s: n for s, n in buys.items() if n > tiny}
        had = cash
        # Coins at their cap change places among themselves only.
        if buys:
            sell_shared(coins_over(buys), {s: now[s] - goal[s] for s in plan.crypto if s in now})
        above = {
            s: v - goal[s]
            for s, v in now.items()
            if v - goal[s] > allowed or (goal[s] <= 0 and s not in in_unwanted)
        }
        sell_shared(sum(buys.values()) + floor - cash, above)
        spare = cash - floor
        if spare <= tiny or not buys:
            if cash - had > tiny:
                continue  # sold for the cash target alone: the targets have moved
            broke = bool(buys)
            break
        part = min(spare / sum(buys.values()), 1.0)
        for s, n in buys.items():
            asked[s] = goal[s] - book.positions[s]
            now[s] += part * n
            cash -= part * n

    out: list[OrderDecision] = []
    for s in sorted(book.positions):
        sold = book.positions[s] - now.get(s, 0.0)
        if sold > tiny or (sold > 0 and s not in now):
            out.append(OrderDecision(Order(s, "sell", sold), "accepted", sold))
    no_money = "cash_kept" if plan.cash_kept else "cash"
    if cash_compared and floor > tiny:
        no_money = "cash_target"
    for s in sorted(now):
        held, bought = book.positions[s], now[s] - book.positions[s]
        if bought <= tiny:
            if broke and s in wanted:
                # Short of its target with no sale to pay for it: said, as before, at 0 won.
                out.append(OrderDecision(Order(s, "buy", wanted[s]), "rejected", 0.0, (no_money,)))
            continue
        order = Order(s, "buy", max(bought + wanted.get(s, 0.0), asked.get(s, 0.0)))
        # Against a book of this symbol and cash only: every limit but the money at hand.
        cut = check_order(order, Book(equity - held, {s: held}), limits)
        reasons = cut.reasons
        if bought < cut.notional - tiny:
            reasons = (*reasons, no_money)
        out.append(OrderDecision(order, "clipped" if reasons else "accepted", bought, reasons))
    return out


def rebalance_plan(
    book: Book, plan: TargetPlan, limits: RiskLimits, band_pt: float
) -> list[OrderDecision]:
    """The orders (sells first) from `book` to where following `plan` stops (`_settle`),
    skipping changes up to `band_pt` percent of the class base. A symbol the user's own target
    of 0% closes is sold in full, and so is a class with a target of 0% outside its allowed
    range. Nothing is borrowed, buys never take cash under its target,
    and without one they are paid from the sells alone. Fees are 0 here; the UI says so.
    Nothing is executed.

    The caps are limits, not targets, so no allowed difference applies above them
    (ISSUE-126). A symbol above its cap whose gap to its target is inside the difference is
    reduced to the cap, no further. Coins as a whole above the crypto cap give up the same
    share of their gaps to their targets, down to that cap; the targets add up to at most the
    cap, so there always is one. Fees being 0, the orders only move money between positions
    and cash: in the book after them, with the sale proceeds counted as cash, no symbol and no
    coin total is above its cap. This is the coach's own rule: `risk.py` is as paper trading
    uses it."""
    band = _num("band_pt", band_pt, lo=0.0)
    return _settle(book, plan, limits, band) if book.equity > 0 else []


def book_after(book: Book, decisions: Sequence[OrderDecision]) -> Book:
    """`book` once every order is followed, fees 0. No order borrows, so cash a hair under 0
    is float noise."""
    for d in decisions:
        book = apply_decision(book, d)
    return Book(max(book.cash, 0.0), book.positions)


def plan_after(plan: TargetPlan, book: Book, decisions: Sequence[OrderDecision]) -> TargetPlan:
    """The plan whose `targets` the orders stopped at (`_settle`), so a row never reads "20%"
    beside an order that ends at 9%. A symbol sold in full has a target of 0."""
    if plan.policy is None or book.equity <= 0:
        return plan
    after = book_after(book, decisions)
    if not after.positions:
        return replace(plan, targets=dict.fromkeys(plan.targets, 0.0), capped=())
    last = _retarget(plan, after.positions, after.equity)
    targets = {s: last.targets.get(s, 0.0) for s in plan.targets}
    # Capped: a cap holds the target where the orders stop down (the symbol's own, or the coins'
    # together), or held it down before them and it ends on that cap.
    on_cap = {s for s in plan.capped if targets[s] >= plan.limits.symbol_cap(s) - EPS}
    capped = tuple(s for s in plan.targets if s in on_cap | set(last.capped) and targets[s] > 0)
    return replace(plan, targets=targets, capped=capped)


def rebalance_order_notes(
    plan: TargetPlan,
    book: Book,
    decisions: Sequence[OrderDecision],
    limits: RiskLimits,
    band_pt: float,
    below_stop_symbols: Iterable[str] = (),
) -> dict[str, str]:
    """One short remark per order row that needs one (symbol → sentence):

    - a sell a cap brought (ISSUE-126): a symbol above its cap that ends on it, or a coin while
      coins above their cap together end on theirs;
    - a symbol sold in full because the user typed 0% for it, or else because its class target
      is 0% (a preset saved with a large cash target by the old split can hold one unmeant);
    - a buy of a symbol under its stop line (`below_stop_symbols`, the rule check's
      `below_stop`), which the before-buy check gives no room for (ISSUE-132 a).

    A sell that pays for buys or for the cash target needs no remark, whatever the allowed
    difference (`band_pt`) it was past."""
    under = set(below_stop_symbols)
    equity = book.equity
    after = book_after(book, decisions)
    tol = PCT_TOL / 100 * equity
    coin_cap = plan.max_crypto_weight * equity
    coins_before = sum(book.positions.get(s, 0.0) for s in plan.crypto)
    coins_after = sum(after.positions.get(s, 0.0) for s in plan.crypto)
    coins_cut = coins_before > coin_cap + tol and coins_after >= coin_cap - tol
    own_zero = {h.symbol for h in plan.holdings if h.target_pct is not None and h.target_pct <= EPS}
    class_zero = {
        "stock": plan.policy is not None and plan.policy.target_stock_pct <= EPS,
        "crypto": plan.policy is not None and plan.policy.target_crypto_pct <= EPS,
    }
    out: dict[str, str] = {}
    for d in decisions:
        s = d.order.symbol
        if d.order.side == "buy":
            if s in under:
                out[s] = REBALANCE_ORDER_NOTES_KO["below_stop"]
            continue
        left, cap = after.positions.get(s, 0.0), limits.symbol_cap(s) * equity
        if left <= 0:
            cls = "crypto" if s in plan.crypto else "stock"
            if s in own_zero:
                out[s] = REBALANCE_ORDER_NOTES_KO["own_zero"]
            elif class_zero[cls]:
                out[s] = REBALANCE_ORDER_NOTES_KO[f"{cls}_zero"]
            continue
        if book.positions.get(s, 0.0) > cap + tol and left >= cap - tol:
            out[s] = REBALANCE_ORDER_NOTES_KO["to_symbol_cap"]
        elif s in plan.crypto and coins_cut:
            out[s] = REBALANCE_ORDER_NOTES_KO["to_crypto_cap"]
    return out


def _class_gaps(policy: Policy, plan: TargetPlan, book: Book, cash_known: bool) -> dict[str, float]:
    """How far each class line of `book` is outside its allowed range, in percent of the class
    base (0 inside); a class without a line is left out. The targets are over the classes held
    in `book`, as the diagnosis will read it."""
    return {c: abs(gap) for c, gap in _class_sides(policy, plan, book, cash_known).items()}


def _class_sides(
    policy: Policy, plan: TargetPlan, book: Book, cash_known: bool
) -> dict[str, float]:
    """`_class_gaps` with a sign: above the range positive, below it negative."""
    crypto = sum(v for s, v in book.positions.items() if s in plan.crypto)
    stock = sum(book.positions.values()) - crypto
    held = {"crypto" if s in plan.crypto else "stock" for s in book.positions}
    basis = class_basis(policy, max(stock, 0.0), crypto, book.cash if cash_known else None, held)
    return {
        c: math.copysign(max(abs(share - target) - policy.rebalance_band_pt, 0.0), share - target)
        for c in CLASSES
        if (target := basis.targets[c]) is not None and (share := basis.shares[c]) is not None
    }


def rebalance_notes(
    holdings: Sequence[HoldingView],
    plan: TargetPlan,
    decisions: Sequence[OrderDecision],
    policy: Policy,
    cash_krw: float | None,
    limits: RiskLimits,
) -> tuple[str, ...]:
    """What the orders alone would leave unsaid.

    At most three lines without a symbol target of the user's own, so that with the plan's line
    about cash and the fees line an ordinary book reads four:
    - a class above its allowed range (or coins over their cap) in which a symbol is increased
      by no more than the others give up: it changes places inside the class
      (`REBALANCE_WITHIN_CLASS_KO`, ISSUE-112, 139 B);
    - what the sells leave uninvested, as the share of everything that is cash then, and with
      cash not written down, in the same line, which weights would go on reading "기준 넘음"
      unless that leftover is written down as cash (ISSUE-126);
    - every class still outside its range once the orders are followed, always, in one sentence
      with the class names and "목표", and why (`_outside_ko`), so an empty order list never
      reads as "inside" and a class the orders push out is never left unsaid;
    - the symbols that stay above a target the user typed (`_own_target_ko`)."""
    asset_class = {h.symbol: h.asset_class for h in holdings}
    amounts = {
        c: sum(h.value_krw for h in holdings if h.asset_class == c) for c in ("stock", "crypto")
    }
    cash = _cash(cash_krw)
    basis = class_basis(
        policy, amounts["stock"], amounts["crypto"], cash, set(asset_class.values())
    )
    before = Book(cash or 0.0, {h.symbol: h.value_krw for h in holdings})
    equity = before.equity
    crypto_cap = policy.max_crypto_weight_pct
    coins_over = equity > 0 and limit_status(amounts["crypto"] / equity * 100, crypto_cap) == "over"
    out: list[str] = []
    for cls in ("stock", "crypto"):
        target, share = plan.class_targets[cls], basis.shares[cls]
        if target is None or share is None:
            continue
        above = share - target > policy.rebalance_band_pt + PCT_TOL
        if not above and not (cls == "crypto" and coins_over):
            continue
        moves = [d for d in decisions if asset_class[d.order.symbol] == cls and d.notional > 0]
        up = [display_symbol(d.order.symbol) for d in moves if d.order.side == "buy"]
        grows = sum(d.notional if d.order.side == "buy" else -d.notional for d in moves)
        if up and grows <= MIN_ORDER_SHARE * equity:
            label = CLASS_LABELS_KO[cls]
            out.append(REBALANCE_WITHIN_CLASS_KO.format(cls=label, symbols="·".join(up)))

    if equity <= 0:
        return tuple(out)
    after = book_after(before, decisions)
    if after.cash - before.cash >= PRETRADE_MIN_BUY_KRW:
        words = REBALANCE_LEFT_OVER_KO if cash is None else REBALANCE_LEFT_OVER_CASH_KO
        # Of the book after the orders: selling a class in full scales the others' targets up.
        left = {asset_class[s] for s in after.positions}
        cash_target = held_class_targets(policy, cash is not None, left)["cash"]
        if cash_target is not None and after.cash <= (cash_target + 0.05) / 100 * after.equity:
            words = REBALANCE_CASH_RAISED_KO
        cash_pct = after.cash / after.equity * 100
        said = [words.format(pct=_fmt_pct(cash_pct))] if cash_pct >= 0.05 else []  # "0.0%"
        names = _still_over(after, plan, limits, crypto_cap) if cash is None else ""
        if names:
            said.append(REBALANCE_WRITE_CASH_KO.format(names=names))
        if said:
            out.append(". ".join(said))
    elif before.cash - after.cash >= PRETRADE_MIN_BUY_KRW:
        cash_pct = after.cash / after.equity * 100
        out.append(REBALANCE_CASH_USED_KO.format(pct=_fmt_pct(cash_pct)))
    sides = {
        c: gap
        for c, gap in _class_sides(policy, plan, after, cash is not None).items()
        if abs(gap) > PCT_TOL
    }
    why = None
    if sides:
        head, why = _outside_ko(sides, policy, plan, before, after, decisions, limits, cash)
        out.append(f"{head}. {REBALANCE_OUTSIDE_WHY_KO[why]}")
    own = _own_target_ko(plan, before, after, decisions, limits, policy.rebalance_band_pt)
    if own is not None:
        head, own_why = own
        same = why is not None and own_why == why.removesuffix("_after")
        out.append(head if same else f"{head}. {REBALANCE_OWN_TARGET_WHY_KO[own_why]}")
    return tuple(out)


def _outside_ko(
    sides: Mapping[str, float],
    policy: Policy,
    plan: TargetPlan,
    before: Book,
    after: Book,
    decisions: Sequence[OrderDecision],
    limits: RiskLimits,
    cash: float | None,
) -> tuple[str, str]:
    """The one sentence for the classes still outside their ranges after every order (`sides`,
    signed gaps), and why, a key of `REBALANCE_OUTSIDE_WHY_KO` (ISSUE-138 a: the reason must be
    true of this book):
    - "max_order": without the per-order maximum one of them would end nearer its target, and
      the next list goes on with it; "max_order_only" when it does not (`_goes_on`);
    - "cap": nothing held in the class that is short has room, every symbol of it being at its
      own cap; "cap_coins" when it is coins together that are at theirs;
    - "cap_rest": some have room, but most of what is missing is what the symbols at their caps
      cannot take, which is not passed on to the others;
    - "no_use": a symbol stays above its target by more than the allowed difference, because no
      one is short by more than it, so there is nothing to spend its money on;
    - "no_money": the other way round, a symbol is short by more than it and no one is above by
      as much, so nothing is sold to pay for it;
    - "small": otherwise each symbol's own gap is inside the allowed difference.
    "no_use_after" beside an increase and "no_money_after" beside a reduction say they are
    about what is left. Shares without cash in them are said to be shares of what is held. A
    class whose every symbol target is 0% is sold in full, so it is never one of `sides`; the
    plan's note is about it, the reason here about the other class."""
    groups: dict[str, list[str]] = {}  # in the order the classes come
    for c in CLASSES:
        if c in sides:
            groups.setdefault("below" if sides[c] < 0 else "above", []).append(CLASS_LABELS_KO[c])
    parts = [
        REBALANCE_OUTSIDE_PART_KO[side].format(classes="·".join(names))
        for side, names in groups.items()
    ]
    head = REBALANCE_OUTSIDE_KO.format(parts=", ".join(parts))
    if plan.class_targets["cash"] is None:
        head = CLASS_OF_INVESTED_KO + head
    why = None
    band = policy.rebalance_band_pt
    unclipped = _without_order_cap(plan, before, decisions, limits, band)
    if unclipped is not None:
        then = _class_gaps(policy, plan, unclipped, cash is not None)
        if any(then.get(c, 0.0) < abs(gap) - PCT_TOL for c, gap in sides.items()):
            why = "max_order"
    if why is None:
        why = _outside_why(sides, policy, plan, after, limits)
    if why == "max_order" and not _goes_on(plan, after, decisions, limits, band):
        why = "max_order_only"
    row = {"no_use": "buy", "no_money": "sell"}.get(why)
    if any(d.order.side == row and d.notional > 0 for d in decisions):
        why = f"{why}_after"
    return head, why


def _outside_why(
    sides: Mapping[str, float], policy: Policy, plan: TargetPlan, after: Book, limits: RiskLimits
) -> str:
    """The reason of `_outside_ko` when no per-order maximum is behind it."""
    equity, now = after.equity, after.positions
    if plan.policy is None or not now:
        return "small"
    goal = {s: w * equity for s, w in _retarget(plan, now, equity).targets.items()}
    # What each would be given without any cap: the difference is what the caps keep out.
    free = replace(
        plan,
        policy=replace(plan.policy, max_crypto_weight_pct=100.0 - PCT_TOL),
        limits=replace(plan.limits, max_position_weight=1.0, max_index_fund_weight=1.0),
    )
    asked = {s: w * equity for s, w in _retarget(free, now, equity).targets.items()}
    tol = PCT_TOL / 100 * equity
    coins_full = sum(now.get(s, 0.0) for s in plan.crypto) >= plan.max_crypto_weight * equity - tol
    members = {
        c: [s for s in now if (s in plan.crypto) == (c == "crypto")] for c in ("stock", "crypto")
    }
    short = [c for c in members if sides.get(c, 0.0) < 0] or [
        c for c, names in members.items() if sum(asked[s] - now[s] for s in names) > tol
    ]
    names = [s for c in short for s in members[c]]
    room = [
        s
        for s in names
        if now[s] < limits.symbol_cap(s) * equity - tol and not (s in plan.crypto and coins_full)
    ]
    if names and not room:
        return "cap_coins" if coins_full and "crypto" in short else "cap"
    kept_out = sum(max(asked[s] - goal[s], 0.0) for s in names)
    if kept_out > tol and kept_out >= sum(max(goal[s] - now[s], 0.0) for s in names):
        return "cap_rest"
    allowed = policy.rebalance_band_pt / 100 * _target_base(plan, after)
    above = any(now[s] - goal[s] > allowed + tol for s in now)
    if any(goal[s] - now[s] > allowed + tol for s in now):
        return "max_order" if above else "no_money"
    return "no_use" if above else "small"


def _cut_by_order_cap(decisions: Sequence[OrderDecision]) -> set[str]:
    """The symbols whose buy the per-order maximum cut."""
    return {d.order.symbol for d in decisions if any(r.startswith("max_order") for r in d.reasons)}


def _without_order_cap(
    plan: TargetPlan,
    before: Book,
    decisions: Sequence[OrderDecision],
    limits: RiskLimits,
    band_pt: float,
) -> Book | None:
    """The book the orders would end in without a per-order maximum; None when it cut none."""
    if not _cut_by_order_cap(decisions):
        return None
    free = replace(limits, max_order_fraction=1.0, max_order_krw=None)
    return book_after(before, rebalance_plan(before, plan, free, band_pt))


def _goes_on(
    plan: TargetPlan,
    after: Book,
    decisions: Sequence[OrderDecision],
    limits: RiskLimits,
    band_pt: float,
) -> bool:
    """Whether the next list, made on the book after these orders, buys a symbol the per-order
    maximum cut ("나머지는 다음에 이어서", ISSUE-139 A). Being short of the target is not enough:
    the money left over is cash the next list may not touch, and there may be nothing above its
    target to pay for it. With cash not written down it must be so whether the user writes the
    leftover down or not."""
    cut = _cut_by_order_cap(decisions)
    held = sum(after.positions.values())
    if not cut or held <= 0:
        return False

    def next_buys(following: TargetPlan, cash: float) -> bool:
        book = Book(cash, after.positions)
        following = _retarget(following, after.positions, book.equity)
        orders = rebalance_plan(book, following, limits, band_pt)
        return any(
            d.order.side == "buy" and d.notional > 0 and d.order.symbol in cut for d in orders
        )

    return next_buys(replace(plan, cash_known=True), after.cash) and (
        plan.cash_known or next_buys(plan, 0.0)
    )


def _target_base(plan: TargetPlan, book: Book) -> float:
    """What the targets are shares of: everything when cash is compared, else what is held."""
    compared = plan.class_targets["cash"] is not None
    return book.equity if compared else sum(book.positions.values())


def _own_target_ko(
    plan: TargetPlan,
    before: Book,
    after: Book,
    decisions: Sequence[OrderDecision],
    limits: RiskLimits,
    band_pt: float,
) -> tuple[str, str] | None:
    """One line naming the symbols that stay above the target the user typed for them by more
    than the allowed difference (ISSUE-138 c), and why, a key of `REBALANCE_OWN_TARGET_WHY_KO`:
    nothing is sold only to sit as cash. A target the class sum scaled up is judged by the
    scaled one, which the plan's own note explains. The per-order maximum is the reason when
    without it one of them would be reduced further."""
    base = _target_base(plan, after)
    if base <= 0:
        return None
    goal = _retarget(plan, after.positions, after.equity).targets
    allowed = (band_pt + PCT_TOL) / 100 * base
    above = [
        h.symbol
        for h in plan.holdings
        if h.target_pct is not None
        and (now := after.positions.get(h.symbol, 0.0)) - h.target_pct / 100 * base > allowed
        and now - goal.get(h.symbol, 0.0) * after.equity > allowed
    ]
    if not above:
        return None
    why = "no_use"
    unclipped = _without_order_cap(plan, before, decisions, limits, band_pt)
    tol = PCT_TOL / 100 * after.equity
    if unclipped is not None and any(
        unclipped.positions.get(s, 0.0) < after.positions[s] - tol for s in above
    ):
        later = _goes_on(plan, after, decisions, limits, band_pt)
        why = "max_order" if later else "max_order_only"
    return REBALANCE_OWN_TARGET_KO.format(names=_names_ko(above)), why


def _still_over(book: Book, plan: TargetPlan, limits: RiskLimits, crypto_cap_pct: float) -> str:
    """The names that read above their caps when `book`'s cash is in no one's whole, the
    heaviest first; "" for none. Coins as a whole are no symbol, so they are named beside a
    count ("AAA 등 5개와 코인 전체"), never in it."""
    shares = holding_shares(book.positions)
    over = [
        s for s, pct in shares.items() if limit_status(pct, limits.symbol_cap(s) * 100) == "over"
    ]
    over.sort(key=lambda s: -round(shares[s], 6))  # several on one cap: in the book's order
    coins = sum(pct for s, pct in shares.items() if s in plan.crypto)
    total = ["코인 전체"] if limit_status(coins, crypto_cap_pct) == "over" else []
    if len(over) > REBALANCE_MAX_NAMES:
        return "와 ".join([f"{display_symbol(over[0])} 등 {len(over)}개", *total])
    return "·".join([*map(display_symbol, over), *total])


# --- policy violations -------------------------------------------------------------------------


def stop_total_left_out_ko(count: int) -> str:
    """The words before a stop-line total that leaves out holdings already under their stop
    lines ("손절선 아래 2종목은 빼고 "), "" when there are none (ISSUE-114)."""
    return STOP_TOTAL_LEFT_OUT_KO.format(n=count) + " " if count > 0 else ""


@dataclass(frozen=True)
class Violation:
    """One policy check that is not met. `subject` is the symbol or asset class concerned."""

    code: str
    severity: Severity
    label_ko: str
    detail: str
    value: float | None
    limit: float | None
    subject: str | None = None


def _violation(
    code: str,
    severity: Severity,
    detail: str,
    value: float | None,
    limit: float | None,
    subject: str | None = None,
) -> Violation:
    return Violation(code, severity, VIOLATION_LABELS_KO[code], detail, value, limit, subject)


def violations(
    policy: Policy,
    weights: Sequence[Weights],
    exposure: Exposure,
    risk3y: RiskWindow | None,
    total_risk_pct: float | None,
    cash: CashRecord | None,
    today: date,
    kill_tripped: bool,
    limits: RiskLimits,
    *,
    below_stop_count: int = 0,
) -> list[Violation]:
    """Everything in the current state that breaks the policy, warnings first.

    `limits` should already be `policy.limits(base)`. `total_risk_pct` is the loss if every
    stop-loss fired, as a share of total assets (from the rule checks); None skips the check.
    `below_stop_count` is how many holdings are under their stop lines: that total leaves
    them out, and the sentence says so (ISSUE-114). `risk3y` is checked only when usable.
    Cash remarks are informational.
    """
    out: list[Violation] = []
    for w in weights:
        cap = limits.symbol_cap(w.symbol) * 100
        if limit_status(w.weight_pct, cap) == "over":
            out.append(
                _violation(
                    "position_over_cap",
                    "warn",
                    f"{display_symbol(w.symbol)} 비중 {_fmt_pct(w.weight_pct)}가 한 종목 최대 비중 "
                    f"{_fmt_pct(cap, 0)}를 넘어요",
                    w.weight_pct,
                    cap,
                    w.symbol,
                )
            )
    if limit_status(exposure.crypto_pct, policy.max_crypto_weight_pct) == "over":
        out.append(
            _violation(
                "crypto_over_cap",
                "warn",
                f"코인 전체 비중 {_fmt_pct(exposure.crypto_pct)}가 코인 전체 최대 비중 "
                f"{_fmt_pct(policy.max_crypto_weight_pct, 0)}를 넘어요",
                exposure.crypto_pct,
                policy.max_crypto_weight_pct,
                "crypto",
            )
        )
    # A class nobody holds has no line, nor has cash without a cash target; the shares and the
    # targets have one base (`class_basis`), as in the before-buy check.
    basis = class_basis(
        policy,
        exposure.stock_pct,
        exposure.crypto_pct,
        None if cash is None else (exposure.cash_pct or 0.0),
        {w.asset_class for w in weights},
    )
    of_base = CLASS_OF_INVESTED_KO if basis.cash_left_out else ""
    for cls in CLASSES:
        target, now = basis.targets[cls], basis.shares[cls]
        if target is None or now is None:
            continue
        drift = now - target
        band = policy.rebalance_band_pt
        if abs(drift) > band + EPS:
            gap_ko = drift_pt_ko(drift, target, band, inside=False)
            out.append(
                _violation(
                    "class_drift",
                    "warn",
                    f"{of_base}{CLASS_LABELS_KO[cls]} 비중이 {gap_ko}. {band_rule_ko(band)}",
                    now,
                    target,
                    cls,
                )
            )
    if (
        risk3y is not None
        and risk3y.usable
        and risk3y.max_drawdown_pct > policy.drawdown_tolerance_pct + EPS
    ):
        out.append(
            _violation(
                "drawdown_over_tolerance",
                "warn",
                f"지금 구성으로 지난 {window_label_ko(risk3y.name)}을 지났다면 고점 대비 하락이 "
                f"가장 클 때 {_fmt_pct(risk3y.max_drawdown_pct)}로, 견딜 수 있는 하락 기준 "
                f"{_fmt_pct(policy.drawdown_tolerance_pct, 0)}보다 커요",
                risk3y.max_drawdown_pct,
                policy.drawdown_tolerance_pct,
                risk3y.name,
            )
        )
    if total_risk_pct is not None:
        risk = _num("total_risk_pct", total_risk_pct)
        if risk > policy.max_total_risk_pct + EPS:
            out.append(
                _violation(
                    "total_risk_over_cap",
                    "warn",
                    f"{stop_total_left_out_ko(below_stop_count)}모든 손절선에 닿으면 "
                    # The stop total is a share of the holdings alone; with cash written down
                    # "전체" elsewhere has that cash in it, so the share names its own (ISSUE-125).
                    f"{'전체' if cash is None else '현금을 뺀 가진 종목'}의 "
                    f"{_fmt_pct(risk)}를 잃어 손절선 손실 한도 "
                    f"{_fmt_pct(policy.max_total_risk_pct, 0)}를 넘어요",
                    risk,
                    policy.max_total_risk_pct,
                )
            )
    if cash is None:
        out.append(
            _violation(
                "cash_missing",
                "info",
                "현금을 적지 않아 비중과 주식·코인 목표를 가진 종목의 지금 가치로 계산했어요",
                None,
                None,
            )
        )
    elif cash.stale(today):
        age = (today - cash.as_of).days if cash.as_of is not None else None
        out.append(
            _violation(
                "cash_stale",
                "info",
                f"현금을 적은 지 {age}일 지났어요. 지금 잔고로 다시 적어 주세요",
                float(age) if age is not None else None,
                30.0,
            )
        )
    for cls in ("stock", "crypto"):
        target = basis.targets[cls]
        explicit = sum(w.target_pct for w in weights if w.asset_class == cls and w.target_pct)
        if target is not None and explicit > target + EPS:
            sum_ko, target_ko = _short_pcts(explicit, target)
            out.append(
                _violation(
                    "targets_exceed_class",
                    "info",
                    f"{CLASS_LABELS_KO[cls]} 종목 목표의 합 {sum_ko}%가 "
                    f"{CLASS_LABELS_KO[cls]} 전체 목표 {target_ko}%를 넘어 비례로 줄여 적용했어요",
                    explicit,
                    target,
                    cls,
                )
            )
    if kill_tripped:
        out.append(
            _violation(
                "kill_switch_tripped",
                "info",
                "킬스위치가 켜져 있어 모의투자의 신호와 주문이 멈춰 있습니다",
                None,
                None,
            )
        )
    return out


# --- before a buy ("사기 전 확인") ---------------------------------------------------------------

RiskBasis = Literal["new_lot", "rule_check", "no_stop_basis"]


@dataclass(frozen=True)
class StopBasis:
    """The held symbol's stop line as the rule check (`rules.evaluate`) built it, so the
    before-buy check can move it with the post-buy average cost (verifier finding V-1).

    Everything is in the position's trade currency (the rule check's pricing currency: USD
    for stocks and dollar coins, KRW for won coins), exactly as `RuleService.check_all`
    reports it for that symbol: `quantity` and `avg_cost` (the check's `quantity` and
    `avg_cost`), `price` (its `price`), `trailing_high` (`levels.trailing_high`) and
    `trailing_drop_pct` (`rule.trailing_drop_pct`). `fx_krw` is KRW per unit of that
    currency today (1.0 for KRW; the service's USD/KRW rate for USD). The stop-loss distance
    is `pretrade_check`'s own `cut_loss_pct`, so the two cannot disagree.
    """

    quantity: float
    avg_cost: float
    price: float
    trailing_high: float
    trailing_drop_pct: float
    fx_krw: float

    def __post_init__(self) -> None:
        for name in ("quantity", "avg_cost", "price", "trailing_high", "fx_krw"):
            x = _num(f"stop_basis.{name}", getattr(self, name))
            if x <= 0:
                raise ValueError(f"stop_basis.{name} must be positive")
            _set(self, name, x)
        _set(
            self,
            "trailing_drop_pct",
            _open_pct("stop_basis.trailing_drop_pct", self.trailing_drop_pct),
        )


def _stop_price(avg_cost: float, high: float, cut_pct: float, trail_pct: float) -> float:
    """The rule check's stop: the higher of the average-cost stop and the trailing stop
    (`rules.evaluate`: `max(cost × (1 − cut), high × (1 − trail))`)."""
    return max(avg_cost * (1 - cut_pct / 100), high * (1 - trail_pct / 100))


def _held_buy_risk(basis: StopBasis, buy_krw: float, cut_pct: float) -> tuple[float, float, float]:
    """(added loss at the stop line in KRW, stop before, stop after) for a buy of `buy_krw`
    into a held position at today's price, on the rule check's own arithmetic.

    The new units cost `p`, so the average becomes `a′ = (a·q + p·Δq) / (q + Δq)` with
    `Δq = buy / (p × fx)`. The trailing high is `max(h, p)` as in `rules.trailing_high`.
    The stop moves to `s′ = max(a′(1 − c), h(1 − t))`; the rule check counts a position's
    loss as `max(p − s, 0) × q` (0 once the price is at or under its stop), so the buy adds
    `max(p − s′, 0)·(q + Δq) − max(p − s, 0)·q`. This is never negative (a higher
    average-cost stop still adds `c·p·Δq` on the new units), and float noise is clipped at 0.
    """
    p, q, a = basis.price, basis.quantity, basis.avg_cost
    high = max(basis.trailing_high, p)
    dq = buy_krw / (p * basis.fx_krw)
    a_after = (a * q + p * dq) / (q + dq)
    stop = _stop_price(a, high, cut_pct, basis.trailing_drop_pct)
    stop_after = _stop_price(a_after, high, cut_pct, basis.trailing_drop_pct)
    old = max(p - stop, 0.0) * q
    new = max(p - stop_after, 0.0) * (q + dq)
    return max(new - old, 0.0) * basis.fx_krw, stop, stop_after


@dataclass(frozen=True)
class PretradeItem:
    """One line of the before-buy check. `status`: "ok" (inside the policy), "warn" (inside
    but in the last tenth before the limit; `class_drift` has no "warn": outside its band
    after the buy is "over" even when the buy brings it nearer, which `effect` says;
    `below_stop` is always "over", ISSUE-097), "over" (outside the policy), "unknown" (an input is
    missing, so nothing is compared). `value` and `limit` share a unit: percent of the
    base for the caps, class weights (limit = the class target) and the stop-line risk;
    KRW for `cash` (value = the buy, limit = the recorded cash); both None for
    `below_stop`. `subject` is the asset class of a `class_drift` line and the symbol of
    `position_cap` and `below_stop`.

    `status` describes the state after the buy; the next two say what the buy itself did.
    `status_before` is the status the same check has on today's book, before the buy
    ("over" for a class outside its band: there is no earlier state to be nearer than;
    "ok" for `cash` when it is recorded; "unknown" where `status` is "unknown").
    `effect` is whether the buy moves the check's figure away from its limit or target:
    - `position_cap`, `crypto_cap`, `total_risk`: the figure after against the figure before;
      higher is "worse", lower "better" (a stock buy with new money dilutes the coin share).
    - `class_drift`: |after − target| against |before − target|, both against the target after
      the buy (a first buy of a class re-shares it, ISSUE-113); larger is "worse". Ending
      outside the range on the other side of the target from where it started is "worse"
      whatever the two distances are (ISSUE-130): `passed_target` then, and the text says so.
    - `cash`: "worse" when the buy is larger than the recorded cash (a shortfall), "same"
      when the cash covers it (how low the cash class ends is the `class_drift` line's job).
    - "same" within `PCT_TOL` percentage points (float noise); "unknown" when either figure
      is unknown, and whenever `status` or `status_before` is "unknown" (a stop-line total
      that leaves symbols out is not compared, eval-097).
    When the line ends outside the policy, `detail_ko` closes by saying in plain words
    whether it was outside before this buy or this buy puts it there."""

    code: str
    status: CheckStatus
    label_ko: str
    detail_ko: str
    value: float | None
    limit: float | None
    subject: str | None = None
    # Last, with defaults, so items built by hand keep working.
    status_before: CheckStatus = "unknown"
    effect: Effect = "unknown"
    # `class_drift` only: the buy took the class past its target and out on the other side.
    passed_target: bool = False


@dataclass(frozen=True)
class ClassAfter:
    """One asset class before and after the buy against its policy target (percent of the
    class base, `class_basis`; `drift_pt = after − target`). Every figure of the cash row is
    None when cash is not compared (not recorded, or no cash target set, ISSUE-109); the
    stock and crypto rows, shares and targets alike, are then of the invested amount."""

    asset_class: str
    label_ko: str
    before_pct: float | None
    after_pct: float | None
    target_pct: float | None
    drift_pt: float | None
    within_band: bool | None
    # The class target today's book is judged against (`held_class_targets` over the classes
    # held before the buy; None for a class the buy adds). `target_pct` is the one after the
    # buy; they differ only on a first buy of a class (D-042 4).
    target_before_pct: float | None = None


@dataclass(frozen=True)
class PretradeCheck:
    """`pretrade_check`'s answer; see its docstring for the equity basis.

    `new_money_krw` is the part of the buy not paid from recorded cash (all of it when cash
    is unknown). `room_krw` is the largest buy of this symbol, from today's state, that takes
    no weight check over (ISSUE-112): it still ends at or below `cap_pct`, coins as a whole
    at or below the crypto cap (a coin buy), and every class inside its allowed range
    (`room_limit` says which comes first) (negative: the position is already that much above the
    cap at today's equity; 0 with no holdings and no cash record, where any buy is 100% of
    the book; None: the cap is 100% and never binds) and `room_after_krw = room_krw −
    buy_krw`. A negative `room_after_krw` is the amount by which this buy exceeds the
    largest buy that stays within the cap. It is not the number of won above the cap after
    the buy: when the buy brings new money the equity grows with it, so less than that
    would have to go. `crypto_room_krw` is the same for coins as a whole
    against the policy's crypto cap, and `crypto_room_after_krw` is set only when the buy
    is a coin. `total_risk_*_pct` are shares of the holdings' value, the base the rule
    check reports them on (None when the current figure is unknown).

    `buy_risk_krw` is what the buy adds to the loss if every stop line were reached, and
    `buy_risk_basis` says how it was found: "new_lot" (a symbol not held: `buy × cut%`, an
    upper bound on what the rule check will show, since a recent high can only lift the
    stop), "rule_check" (a held symbol with its `StopBasis`: the rule check's own stop
    moved with the post-buy average cost, `stop_price_before/after` in the trade currency),
    "no_stop_basis" (a held symbol without a basis: `buy × cut%` is no bound there, it can
    be several times too low when the recent-high stop binds, so nothing is computed:
    `buy_risk_krw` and `total_risk_after_pct` are None and the `total_risk` line is
    "unknown"). `below_stop_before` is True when a held symbol's price is already at or
    under its stop line and under its average cost (only known with a `StopBasis`; the
    rule check's `RuleCheck.below_stop`, ISSUE-073). At or under the stop the rule check
    counts that position's loss as 0, in profit too (only the recent-high stop hit: the
    same arithmetic, `below_stop_before` False, no `below_stop` line, the `total_risk` tail
    says "고점에서 내려옴"). When the buy leaves the price at or under the new stop the added
    loss really is 0, so `buy_risk_krw` is None, and the `total_risk` line keeps the status
    its figures give and says the buy's loss is not counted; when the buy pulls the stop
    line under the price (a lower average cost) the added loss is real and all from this
    buy, so `buy_risk_krw` is that amount and both lines say the stop moved down. Either
    way, in a loss, a separate `below_stop` line (status "over", effect "worse") says the
    position was under its stop.

    Three summaries of `checks`:
    - `status`: the worst status after the buy (over > warn > unknown > ok), whatever its
      cause. A class the buy does not touch but that already sits outside its band makes
      this "over" for any amount.
    - `status_from_buy`: the worst status among the checks this buy makes worse (`effect`
      "worse", or, with the effect unknown, a status worse than `status_before`), same
      precedence. A class line that ends outside only because a first buy re-shared the
      targets, and that the buy brought nearer, is not one of them (ISSUE-113). "ok" when
      the buy worsens nothing that ends "warn" or "over". Checks that are "unknown" are not
      counted: this says what could be compared, the unknown lines stay in `checks`.
    - `already_outside`: how many checks were outside the policy before the buy and still
      are after it, known not to be made worse by the buy (caps, stop-line total: "over" before
      and after; `class_drift`: outside its band before and after, so a line the buy brings
      nearer its target but leaves outside counts too). A line whose `effect` is "unknown" is
      not counted (ISSUE-128): nobody can say the buy does not make it worse, so it belongs
      with what could not be checked.
    No number in the answer is ever NaN or infinite: `pretrade_check` raises ValueError
    instead of returning one.
    """

    symbol: str
    asset_class: AssetClass
    currency: str
    buy_krw: float
    is_new_symbol: bool
    holdings_after: int
    cash_known: bool
    equity_before_krw: float
    equity_after_krw: float
    invested_before_krw: float
    invested_after_krw: float
    new_money_krw: float
    buy_pct_equity: float
    weight_before_pct: float
    weight_after_pct: float
    cap_pct: float
    room_krw: float | None
    room_after_krw: float | None
    crypto_before_pct: float
    crypto_after_pct: float
    crypto_cap_pct: float
    crypto_room_krw: float | None
    crypto_room_after_krw: float | None
    usd_before_pct: float
    usd_after_pct: float
    classes: tuple[ClassAfter, ...]
    band_pt: float
    cut_loss_pct: float
    buy_risk_krw: float | None
    total_risk_before_pct: float | None
    total_risk_after_pct: float | None
    total_risk_cap_pct: float
    cash_before_krw: float | None
    cash_after_krw: float | None
    cash_shortfall_krw: float | None
    checks: tuple[PretradeItem, ...]
    status: CheckStatus
    headline_ko: str
    caveats: tuple[str, ...]
    # Last, with defaults, so a result built by hand keeps working.
    status_from_buy: CheckStatus = "ok"
    already_outside: int = 0
    buy_risk_basis: RiskBasis = "new_lot"
    below_stop_before: bool = False
    stop_price_before: float | None = None
    stop_price_after: float | None = None
    # Why `room_krw` is None although the cap would bind (ISSUE-097): "below_stop",
    # "rebalance_reduce", "class_over", "crypto_over_cap" or "cash_under"; `room_withheld_ko`
    # says it in one sentence. None when the room is given (or the cap is 100%).
    room_withheld: str | None = None
    room_withheld_ko: str | None = None
    # Which check the room runs into first (ISSUE-112): "position_cap", "crypto_cap" or
    # "class_range" (the allowed range around a class target); `room_limit_ko` says it. None
    # when there is no room figure.
    room_limit: str | None = None
    room_limit_ko: str | None = None
    # How many held symbols the stop-line total after the buy leaves out because they are
    # under their stop lines already (ISSUE-114): whoever prints the total says so there.
    total_risk_left_out: int = 0


def rebalance_reduces(
    holdings: Sequence[HoldingView],
    cash_krw: float | None,
    policy: Policy,
    limits: RiskLimits,
) -> frozenset[str]:
    """The symbols the rebalance of this policy and book would reduce ("줄이기" on the screen):
    `construct_targets` → `rebalance_plan` exactly as the rebalance answer builds them (cash
    unknown is a book with no cash). The before-buy check takes these as `reduce_symbols`,
    so it never gives "더 넣을 수 있는 돈" for a symbol the same standard says to reduce."""
    if not holdings:
        return frozenset()
    cash = _cash(cash_krw)
    plan = construct_targets(holdings, policy, limits, cash_known=cash is not None, cash_krw=cash)
    book = Book(cash or 0.0, {h.symbol: h.value_krw for h in holdings})
    decisions = rebalance_plan(book, plan, limits, policy.rebalance_band_pt)
    return frozenset(d.order.symbol for d in decisions if d.order.side == "sell")


def pretrade_new_symbol_trail_ko(days: int, trail: str, asset_class: str) -> str:
    """The first-buy note beside the stop line: the recent high counts the last `days`
    daily closes, in "거래일" for a stock and "일" for a coin (`day_unit_ko`, ISSUE-075).
    `trail` is the trailing drop as the screen writes it (e.g. "20")."""
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError("days must be a positive whole number")
    return PRETRADE_NEW_SYMBOL_TRAIL_UNIT_KO.format(
        days=days, unit=day_unit_ko(asset_class), trail=trail
    )


def pretrade_effect_label_ko(code: str, effect: str, passed_target: bool = False) -> str:
    """The words for one line's `effect`, naming the line's own figure ("이 종목 비중이
    커져요" on a cap line, "목표 비중에서 멀어져요" on a class line, "목표를 지나쳐요" when
    `passed_target`). Falls back to the generic `PRETRADE_EFFECT_LABELS_KO`; an unknown
    effect is a ValueError."""
    if effect not in PRETRADE_EFFECT_LABELS_KO:
        raise ValueError(f"unknown effect {effect!r}")
    if passed_target and effect == "worse":
        return PRETRADE_PASSED_TARGET_LABEL_KO
    return PRETRADE_EFFECT_BY_CODE_KO.get(code, {}).get(effect, PRETRADE_EFFECT_LABELS_KO[effect])


_STATUS_RANK: dict[str, int] = {"ok": 0, "unknown": 1, "warn": 2, "over": 3}


def _won(x: float) -> str:
    """A won amount; the amounts passed here are not signed on purpose, so float noise below
    zero reads "0원" and a real negative the Unicode minus, never "-0원" (ISSUE-085)."""
    text = f"{abs(x):,.0f}"
    return f"−{text}원" if x < 0 and text != "0" else f"{text}원"


def _won_excess(x: float) -> str:
    """An amount that is known to be above zero: under one won it reads "1원 미만", never
    "0원" (which next to an "over" would contradict it)."""
    return PRETRADE_SUB_WON_KO if x < 1.0 else _won(x)


def _effect(before: float | None, after: float | None) -> Effect:
    """How a figure for which larger is further from the policy moved with the buy."""
    if before is None or after is None:
        return "unknown"
    if after > before + PCT_TOL:
        return "worse"
    if after < before - PCT_TOL:
        return "better"
    return "same"


def _origin_note(outside_before: bool, outside_after: bool, effect: Effect, pushed: str) -> str:
    """The tail of a line that ends outside the policy: outside already, or put there by
    this buy (`pushed`). Empty when the line ends inside."""
    if not outside_after:
        return ""
    if not outside_before:
        return f" · {pushed}"
    if effect == "worse":
        return f" · {PRETRADE_ALREADY_OUT_WORSE_KO}"
    if effect == "better":
        return f" · {PRETRADE_ALREADY_OUT_BETTER_KO}"
    return f" · {PRETRADE_ALREADY_OUT_KO}"


def _require_finite(name: str, value: object) -> None:
    """Fail closed if any number inside `value` (a dataclass turned into dicts, lists and
    tuples) is NaN or infinite, naming where it is."""
    if isinstance(value, dict):
        for key, item in value.items():
            _require_finite(f"{name}.{key}", item)
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            _require_finite(f"{name}[{i}]", item)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{name} is not a finite number (the inputs are out of range)")


def _buy_room_krw(value: float, invested: float, cash: float, cap_pct: float) -> float | None:
    """The largest further buy of a bucket worth `value` (a symbol, or all coins) that keeps
    it at or below `cap_pct` of equity, paid from `cash` first (equity unchanged) and beyond
    that with new money (equity grows by the excess). Zero or negative when the bucket is
    already at or above the cap: the amount above it at today's equity. None when the cap is
    100%: no buy can pass it."""
    if cap_pct >= 100.0 - PCT_TOL:
        return None
    cap = cap_pct / 100.0
    gap = cap * (invested + cash) - value
    if gap <= cash:
        return gap
    return (cap * invested - value) / (1.0 - cap)


def _class_range_rooms(
    targets: Mapping[str, float | None],
    band: float,
    amounts: Mapping[str, float],
    cash: float | None,
    asset_class: str,
) -> list[tuple[str, float]]:
    """For a buy into `asset_class`: per class with a target, the largest buy that leaves its
    share inside the allowed range (`target ± band`), as `(class, won)`. The bought class
    runs into its upper edge, every other one into its lower edge (it is diluted; recorded
    cash is spent). `targets` are the ones after the buy, `amounts` today's stock and crypto
    won amounts, `cash` the recorded cash when cash is a compared class, else None (the base
    is then the invested amount, which grows by the whole buy). A class already under its
    lower edge gives no amount: the buy does not newly take it out."""
    invested = amounts["stock"] + amounts["crypto"]
    spend = cash or 0.0
    out: list[tuple[str, float]] = []
    for cls in CLASSES:
        target = targets[cls]
        if target is None:
            continue
        if cls == asset_class:
            upper = _buy_room_krw(amounts[cls], invested, spend, target + band)
            if upper is not None:
                out.append((cls, upper))
            continue
        low = (target - band) / 100
        if low <= 0:
            continue
        if cls == "cash":
            left = spend - low * (invested + spend)  # paid from cash, the base does not move
        else:
            # The share holds while cash pays, then falls as new money grows the base.
            left = amounts[cls] / low - invested
            if left < spend - PCT_TOL / 100 * (invested + spend):
                continue
        if left >= 0:
            out.append((cls, left))
    return out


def _room_limit_name_ko(limit: str, cls: str) -> str:
    return ROOM_LIMIT_NAMES_KO[limit].format(cls=CLASS_LABELS_KO[cls])


def room_withheld_ko(reason: str, asset_class: str) -> str:
    """Why no room is given, in one sentence (`ROOM_WITHHELD_KO`)."""
    return ROOM_WITHHELD_KO[reason].format(cls=CLASS_LABELS_KO[asset_class])


def pretrade_check(
    holdings: Sequence[HoldingView],
    cash_krw: float | None,
    policy: Policy,
    cap_pct_of: Callable[[str], float],
    *,
    symbol: str,
    asset_class: AssetClass,
    currency: str,
    buy_krw: float,
    cut_loss_pct: float,
    total_risk_pct_equity: float | None,
    near: float = PRETRADE_NEAR_LIMIT,
    stop_basis: StopBasis | None = None,
    below_stop_symbols: Iterable[str] = (),
    reduce_symbols: Iterable[str] = (),
) -> PretradeCheck:
    """Where the holdings would stand against the user's own policy right after buying
    `buy_krw` of `symbol` at today's price. Arithmetic on the policy and today's values: no
    forecast, no advice on what to buy, nothing placed.

    Inputs: `cap_pct_of(symbol)` is the symbol's cap in percent as the service gets it from
    `policy.limits(...)` (`limits.symbol_cap(s) * 100`, so the index fund exception D-025
    is in it). `cut_loss_pct` is the symbol's resolved stop distance from the rule settings.
    `total_risk_pct_equity` is the rule check's sum (loss if every stop-loss fired, as a
    share of the holdings' value); None when it could not be computed, except that with no
    holdings it is 0 by definition.

    Equity basis:
    - Cash recorded and enough: the buy moves cash into the position, so equity is
      unchanged (`equity_after = equity_before = holdings + cash`) and cash falls by the buy.
    - Cash not recorded (`cash_krw=None`): the app cannot know where the money comes from,
      so the buy counts as new money: `equity_before = holdings`,
      `equity_after = holdings + buy_krw`. A caveat says so.
    - The class lines have their own base (`class_basis`, as in `violations`): equity when
      cash is recorded and the policy has a cash target, else the invested amount.
    - Cash recorded but smaller than the buy: the cash goes to zero and the shortfall counts
      as new money (`equity_after = equity_before + shortfall`), so the weights still add up
      to 100; the `cash` check is "over" and a caveat names the shortfall.

    Stop-line risk: the total after is
    `(total_risk_pct_equity × holdings + buy_risk_krw) / (holdings + buy_krw)`, on the rule
    check's base (the holdings' value). `buy_risk_krw` depends on the symbol:
    - Not held: `buy_krw × cut_loss_pct%`. The new lot's average cost is today's price, so
      its average-cost stop sits `cut_loss_pct` below; the rule check's stop is the higher
      of that and the trailing stop, so this is an upper bound (`buy_risk_basis="new_lot"`).
    - Held, with `stop_basis` (the rule check's figures for that symbol): the stop the rule
      check would use after the buy, `max(a′(1 − cut), high(1 − trail))` with `a′` the
      post-buy average cost, and the added loss `(p − stop′)·q′ − (p − stop)·q` (each term
      floored at 0, as the rule check counts a position under its stop as 0). Then the total
      after is the figure the rule check would show after the buy at today's price
      (`"rule_check"`). With the average-cost stop binding before and after, this equals
      `buy × cut%`; with the trailing stop binding, each new unit risks `p − high(1 − trail)`,
      which can be more (V-1).
      If the price is already at or under the stop before the buy, the rule check counts
      that position's loss as 0. If the price is still at or under the stop after the
      buy, the added loss is 0 and no won figure is given (`buy_risk_krw` None); the
      `total_risk` line keeps its own status on the rule check's total after the buy and
      says the buy's loss is not counted. If the buy lowers the average cost enough that
      the new stop sits under the price, the rule check counts the position again:
      `buy_risk_krw` is that added loss (all of it from this buy) and both lines say so
      (`PRETRADE_RISK_STOP_MOVED_KO` / `_TAIL_KO`).
      "Under the stop line" is the rule check's own word (`RuleCheck.below_stop`, ISSUE-073):
      price at or under the stop AND under the average cost. Only then is
      `below_stop_before` True and a separate `below_stop` line given ("over" before and
      after, ISSUE-097: a buy under the stop line is outside the standard, not "near" it;
      effect "worse", so it counts in `status_from_buy` and never in `already_outside`)
      with the price and the stop(s) in won. In profit with only the recent-high stop hit
      there is no such line: the `total_risk` tail says "고점에서 내려옴"
      (`PRETRADE_RISK_OFF_HIGH_KO`), with the same arithmetic.
    - Held symbols under their stop lines (`below_stop_symbols`, the rule check's
      `below_stop` symbols, and the bought symbol when `stop_basis` puts it there): their
      loss is already past the line, so the total leaves them out and cannot be compared
      with the limit. The `total_risk` line is then never "ok" (ISSUE-097): "over" when the
      counted total alone is over the limit, else "unknown" (its `value` None), and its
      text names how many were left out (`PRETRADE_RISK_BELOW_STOP_COUNT_KO`).

    The room (`room_krw`) is the smallest of three: up to the symbol cap, up to the crypto
    cap (a coin buy), and up to the edge of the allowed range of any class (the bought one
    from above, the diluted ones from below). Buying exactly that puts no weight line outside
    (ISSUE-112). Not in it: a class line that a first buy of a class puts outside by
    re-sharing the targets, the cash line (more than the recorded cash is new money), and
    the stop-line total. With the shipped numbers a holding bought today already stands at
    its 15% stop against an 8% limit, so that total would give a room of 0 just under the
    limit and, being outside already, none of its own just above it.
    The room (`room_krw`, `room_after_krw`) is withheld (None, `room_withheld` names why,
    and the cap line's text says it instead of a won figure, ISSUE-097) when the bought
    symbol is under its stop line, when `reduce_symbols` (the symbols the rebalance of the
    same policy and book would reduce, `rebalance_reduces`) holds it, when its asset class
    is already above its target outside the band, for a coin when coins as a whole are
    already over the crypto cap, or when cash is a compared class already under its range
    (a buy is paid from it first, ISSUE-132). "더 넣을 수 있는 돈" never sits beside a reason
    the same standard gives to hold back. With a cap of 100% there is no room to withhold:
    `room_withheld` is None whatever the reason. Class targets are over the classes held
    (`class_basis`): a class nobody holds has no line and its target is shared out over
    the others. A class line's state after the buy reads the classes held after it; its state
    before (and so `already_outside`) and "class_over" read the classes held today, as the
    coach diagnosis does. A first buy of a class re-shares the targets; that class's line says
    so (`PRETRADE_RETARGET_KO`) and `ClassAfter.target_before_pct` keeps today's target.
    - Held, without `stop_basis` (`"no_stop_basis"`): `buy × cut%` is no bound here (it
      can be several times too low when the recent-high stop binds), so the line is
      "unknown" with `PRETRADE_RISK_NO_BASIS_KO`, and `buy_risk_krw` and
      `total_risk_after_pct` are None.
    Fees and taxes are not included.

    Checks, in this order: `position_cap`, `crypto_cap`, `class_drift` for stock, crypto and
    (recorded, with a cash target set) cash, `total_risk`, `below_stop` (only when
    `below_stop_before`), `cash`. A symbol not held today only sets
    `is_new_symbol` and a caveat: the policy has no rule about it. Each check carries the
    state after the buy (`status`), the state before it (`status_before`) and what the buy
    did (`effect`); `PretradeCheck` sums them up as `status`, `status_from_buy` and
    `already_outside`, so "this buy takes it outside" and "it was outside already" are
    told apart.

    Boundaries (pinned by tests):
    - A value above its limit by more than `PCT_TOL` (1e-9 percentage points) is "over", so
      a buy of exactly `room_krw` lands on the cap and is not over. "warn" starts strictly
      above `near` (90%) of the limit: exactly 90% is still "ok", exactly on the limit is
      "warn".
    - `class_drift`: a drift of exactly the band is inside ("ok"); outside the band after the
      buy it is "over", nearer the target than before or not ("warn" is "기준 가까움", inside
      the limit). Nearer is `effect` "better" (|after − target| smaller than before by more
      than `PCT_TOL`). Out on the far side of the target is "worse" even when that distance
      is smaller (+10 → −8, ISSUE-130); inside the range on the far side it is not.
    - With no holdings and no cash record `room_krw` is 0: any buy is 100% of the book. A
      cap of 100% gives `room_krw = None`.
    - A negative `room_after_krw` is how much this buy exceeds the largest buy that stays
      within the cap (not the won above the cap after the buy); the text says it that way,
      and an excess under one won reads "1원 미만", never "0원".

    Fails closed with ValueError; the refusals of what the user typed in (the symbol's form,
    `buy_krw`, the cash, `cut_loss_pct`, `total_risk_pct_equity`) are its subclass
    `InputError`, worded in Korean for the screen:
    - `buy_krw` not a finite number of at least one won (`PRETRADE_MIN_BUY_KRW`, V-5); a
      negative or non-finite cash; a cap outside [0, 100]; `near` outside (0, 1].
    - `stop_basis` given for a symbol that is not held, or with a quantity that differs
      from the holding's (relative 1e-9): the basis must be that position's.
    - `cut_loss_pct` outside the open interval (0, 100): 0 and 100 are refused too.
    - `total_risk_pct_equity` negative, non-finite or above `MAX_TOTAL_RISK_PCT` (100): the
      loss at the stop lines cannot be more than what is held.
    - a class or currency that is not allowed (stocks are USD only) or that differs from
      the position already held.
    - a symbol that is not in its resolved form: empty, with surrounding whitespace, or
      differing from a held symbol only by letter case ("aaa" against a held "AAA" would
      otherwise pass as a new symbol with a weight of 0). The service must pass the
      resolved ticker, exactly as the holdings spell it.
    - any figure of the answer that is not a finite number (amounts so large that the
      arithmetic overflows): nothing non-finite is ever returned.
    """
    _check_holdings(holdings)
    # What the user typed in (the symbol, the amount, the cash and rule numbers they wrote
    # down) is refused with `InputError` in Korean; the rest (class, currency, the cap, the
    # stop basis, `near`) is the service's own wiring and stays a plain ValueError.
    if not isinstance(symbol, str) or not symbol.strip():
        raise InputError(INPUT_SYMBOL_EMPTY_KO, "symbol")
    if symbol != symbol.strip():
        raise InputError(INPUT_SYMBOL_SPACES_KO, "symbol")
    for h in holdings:
        if h.symbol != symbol and h.symbol.casefold() == symbol.casefold():
            raise InputError(INPUT_SYMBOL_CASE_KO.format(held=display_symbol(h.symbol)), "symbol")
    if asset_class not in ("stock", "crypto"):
        raise ValueError(f"{symbol}: asset_class must be stock or crypto")
    if currency not in ("USD", "KRW"):
        raise ValueError(f"{symbol}: currency must be USD or KRW")
    if asset_class == "stock" and currency != "USD":
        raise ValueError(f"{symbol}: stocks are recorded in USD only")
    buy = _input_num("buy_krw", buy_krw)
    if buy < PRETRADE_MIN_BUY_KRW:
        raise InputError(INPUT_BUY_MIN_KO, "buy_krw")
    if isinstance(cut_loss_pct, bool) or not (
        _finite(cut_loss_pct) and 0.0 < float(cut_loss_pct) < 100.0
    ):
        raise InputError(INPUT_CUT_LOSS_KO, "cut_loss_pct")
    cut = float(cut_loss_pct)
    near_share = _num("near", near)
    if not 0.0 < near_share <= 1.0:
        raise ValueError("near must be in (0, 1]")
    cash = _cash(cash_krw)
    cap_pct = _num(f"cap_pct_of({symbol})", cap_pct_of(symbol), lo=0.0, hi=100.0)
    held = next((h for h in holdings if h.symbol == symbol), None)
    if held is not None and held.asset_class != asset_class:
        raise ValueError(f"{symbol}: held as {held.asset_class}, not {asset_class}")
    if held is not None and held.currency != currency:
        raise ValueError(f"{symbol}: held in {held.currency}, not {currency}")
    if stop_basis is not None:
        if not isinstance(stop_basis, StopBasis):
            raise ValueError("stop_basis must be a StopBasis")
        if held is None:
            raise ValueError(f"{symbol}: stop_basis given for a symbol that is not held")
        if not math.isclose(stop_basis.quantity, held.quantity, rel_tol=1e-9, abs_tol=0.0):
            raise ValueError(
                f"{symbol}: stop_basis.quantity {stop_basis.quantity:g} differs from the "
                f"held quantity {held.quantity:g}"
            )
    held_symbols = {h.symbol for h in holdings}
    below_others = set(below_stop_symbols)
    reduce = set(reduce_symbols)
    for name, given in (("below_stop_symbols", below_others), ("reduce_symbols", reduce)):
        stray = sorted(given - held_symbols)
        if stray:
            raise ValueError(f"{name}: not held: {', '.join(stray)}")
    risk_before: float | None
    if total_risk_pct_equity is None:
        risk_before = None if holdings else 0.0
    else:
        if isinstance(total_risk_pct_equity, bool) or not (
            _finite(total_risk_pct_equity)
            and 0.0 <= float(total_risk_pct_equity) <= MAX_TOTAL_RISK_PCT
        ):
            raise InputError(INPUT_TOTAL_RISK_KO, "total_risk_pct_equity")
        risk_before = float(total_risk_pct_equity)

    # --- the two states ----------------------------------------------------------------
    before = exposure(holdings, cash)
    invested = before.invested_krw
    equity_before = before.equity_krw
    cash_before = cash or 0.0
    paid_from_cash = min(buy, cash_before)
    new_money = buy - paid_from_cash
    invested_after = invested + buy
    equity_after = equity_before + new_money
    cash_after = cash_before - paid_from_cash

    def share(amount: float, equity: float) -> float:
        return amount / equity * 100 if equity > 0 else 0.0

    value = held.value_krw if held is not None else 0.0
    crypto = sum(h.value_krw for h in holdings if h.asset_class == "crypto")
    stock = invested - crypto
    usd = sum(h.value_krw for h in holdings if h.currency == "USD")
    crypto_after = crypto + (buy if asset_class == "crypto" else 0.0)
    stock_after = stock + (buy if asset_class == "stock" else 0.0)
    usd_after = usd + (buy if currency == "USD" else 0.0)

    weight_before = share(value, equity_before)
    weight_after = share(value + buy, equity_after)
    crypto_before_pct = share(crypto, equity_before)
    crypto_after_pct = share(crypto_after, equity_after)
    crypto_cap = policy.max_crypto_weight_pct
    position_room = _buy_room_krw(value, invested, cash_before, cap_pct)
    crypto_room = _buy_room_krw(crypto, invested, cash_before, crypto_cap)
    crypto_room_after = (
        crypto_room - buy if crypto_room is not None and asset_class == "crypto" else None
    )

    checks: list[PretradeItem] = []
    caveats: list[str] = []
    outside_already = 0

    def add(
        code: str,
        status: CheckStatus,
        status_before: CheckStatus,
        effect: Effect,
        detail: str,
        value: float | None,
        limit: float | None,
        subject: str | None = None,
        *,
        outside: tuple[bool, bool] = (False, False),
        pushed: str = PRETRADE_PUSHED_OVER_KO,
        passed: bool = False,
    ) -> None:
        """Append one check; `outside` is (before, after) the buy and decides the tail of
        the text and whether the line counts as outside already. `passed`: the buy took the
        class past its target and out on the other side (its own tail, ISSUE-130)."""
        nonlocal outside_already
        # As `PretradeItem` says: with either state unknown there is nothing to compare, so
        # the effect is "unknown" too, never a direction read off a partial figure (eval-097).
        if "unknown" in (status, status_before):
            effect = "unknown"
        was_out, is_out = outside
        # "unknown" is not "not worse" (ISSUE-128): that line is one that could not be checked.
        if was_out and is_out and effect not in ("worse", "unknown"):
            outside_already += 1
        tail = (
            f" · {PRETRADE_PASSED_TARGET_KO}"
            if passed
            else _origin_note(was_out, is_out, effect, pushed)
        )
        checks.append(
            PretradeItem(
                code,
                status,
                PRETRADE_LABELS_KO[code],
                detail + tail,
                value,
                limit,
                subject,
                status_before,
                effect,
                passed,
            )
        )

    def cap_line(
        code: str, detail: str, was: float, now: float, limit: float, subject: str
    ) -> None:
        """A check against an upper limit in percent of the base (higher is worse)."""
        status = limit_status(now, limit, near_share)
        status_before = limit_status(was, limit, near_share)
        add(
            code,
            status,
            status_before,
            _effect(was, now),
            detail,
            now,
            limit,
            subject,
            outside=(status_before == "over", status == "over"),
        )

    # --- where the stop line is (used by the cap line's room and the risk lines) ----------
    stop_before: float | None = None
    stop_after: float | None = None
    at_stop = False
    below_stop = False
    risk_basis: RiskBasis
    added_krw: float | None
    if held is None:
        risk_basis = "new_lot"
        added_krw = buy * cut / 100.0
        caveats.append(PRETRADE_RISK_BASIS_KO.format(cut=f"{cut:g}"))
    elif stop_basis is not None:
        risk_basis = "rule_check"
        added_krw, stop_before, stop_after = _held_buy_risk(stop_basis, buy, cut)
        # The rule check counts the position's loss as 0 once the price is at or under the
        # stop (`at_stop`, the arithmetic below), but it calls that "손절선 아래" only in a
        # loss (`RuleCheck.below_stop`: price <= stop and price < average cost, ISSUE-073).
        # In profit with only the recent-high stop hit it is "고점에서 내려옴", no warning.
        # The rule check's own comparison, its slack included (`price <= stop * (1 + EPS)`),
        # so a price on the stop line to the last digit is "under" on both screens.
        at_stop = stop_basis.price <= stop_before * (1 + EPS)
        below_stop = at_stop and stop_basis.price < stop_basis.avg_cost
        caveats.append(
            PRETRADE_RISK_HELD_KO.format(cut=f"{cut:g}", trail=f"{stop_basis.trailing_drop_pct:g}")
        )
    else:
        risk_basis = "no_stop_basis"
        added_krw = None
    # Under the stop before the buy, the buy can still pull the stop line under the price
    # (a lower average cost): the rule check then counts the position again and the whole
    # amount comes from this buy (`stop_moved`). Only when the price stays at or under the
    # new stop is the added loss really 0, and then no figure is handed out (it would read
    # as "no risk"). This arithmetic keys on `at_stop` (in a loss or not); only the warning
    # line and its words key on `below_stop`.
    stop_moved = at_stop and added_krw is not None and added_krw > 0.0
    buy_risk: float | None = None if at_stop and not stop_moved else added_krw
    # The `total_risk` tail when the buy's loss is not counted: "이미 손절선 아래" in a loss,
    # the rule check's grey trend words in profit.
    not_counted = PRETRADE_RISK_NOT_COUNTED_KO if below_stop else PRETRADE_RISK_OFF_HIGH_KO
    # Every held symbol under its stop line, the bought one included (ISSUE-097).
    below_all = below_others | ({symbol} if below_stop else set())

    # --- whether the room may be given (ISSUE-097) ----------------------------------------
    # Class targets over the classes held (D-042 4): today's book is judged against the
    # classes held today (`targets_before`, as the coach diagnosis judges it), the book after
    # the buy against the classes held after it (`targets`; a buy only adds a class). An empty
    # class's target is no reason to call the others "over". "class_over" is a fact about
    # today's book, so it reads `targets_before`, the same as the class line's state before.
    # `class_basis` gives the shares with the targets, so both have one base (ISSUE-109):
    # without a cash target the written-down cash is out of both and has no line.
    held_before = {h.asset_class for h in holdings}
    basis_before = class_basis(policy, stock, crypto, cash, held_before)
    basis_after = class_basis(
        policy,
        stock_after,
        crypto_after,
        None if cash is None else cash_after,
        held_before | {asset_class},
    )
    targets_before, class_before = basis_before.targets, basis_before.shares
    targets, class_after = basis_after.targets, basis_after.shares
    band = policy.rebalance_band_pt
    own_target, own_before = targets_before[asset_class], class_before[asset_class]
    room_withheld: str | None = None
    if below_stop or symbol in below_others:
        room_withheld = "below_stop"
    elif symbol in reduce:
        room_withheld = "rebalance_reduce"
    elif (
        own_target is not None
        and own_before is not None
        and own_before - own_target > band + PCT_TOL
    ):
        # The same verdict as the class line's `status_before` "over", on the high side.
        room_withheld = "class_over"
    elif asset_class == "crypto" and crypto_before_pct > crypto_cap + PCT_TOL:
        room_withheld = "crypto_over_cap"
    elif (
        targets_before["cash"] is not None
        and class_before["cash"] is not None
        and targets_before["cash"] - class_before["cash"] > band + PCT_TOL
    ):
        # Cash is already under its allowed range, and a buy is paid from it first
        # (ISSUE-132 b). Only with a cash target above 0: else cash has no line.
        room_withheld = "cash_under"
    # The room is the smallest of what each weight check still allows (ISSUE-112): buying
    # exactly that takes no cap and no class range over. The stop-line total is not one of
    # them (see the docstring). A cap of 100% gives no room at all, so there is nothing to
    # withhold either, for any cause (being under the stop line has its own line).
    room: float | None = None
    room_limit: str | None = None
    room_limit_class = asset_class
    if position_room is None:
        room_withheld = None
    else:
        room, room_limit = position_room, "position_cap"
        if asset_class == "crypto" and crypto_room is not None and crypto_room < room:
            room, room_limit = crypto_room, "crypto_cap"
        for cls, amount in _class_range_rooms(
            targets,
            band,
            {"stock": stock, "crypto": crypto},
            cash_before if basis_after.cash_compared else None,
            asset_class,
        ):
            if amount < room:
                room, room_limit, room_limit_class = amount, "class_range", cls
    if room_withheld is not None:
        room = room_limit = None
    room_after = None if room is None else room - buy
    room_limit_name = (
        "" if room_limit is None else _room_limit_name_ko(room_limit, room_limit_class)
    )
    room_limit_ko: str | None = None
    if room is not None:
        reached = room < PRETRADE_MIN_BUY_KRW
        words = ROOM_LIMIT_REACHED_KO if reached else ROOM_LIMIT_KO
        room_limit_ko = words.format(limit=room_limit_name)

    # --- symbol cap ----------------------------------------------------------------------
    detail = (
        f"{display_symbol(symbol)} 사면 비중 {_fmt_pct(weight_after)} · 최대 {cap_pct:g}% "
        f"(지금 {_fmt_pct(weight_before)})"
    )
    # A symbol already above its cap keeps that fact: won above the cap at today's equity (not
    # a room), then the reason when the room is withheld.
    if position_room is not None and limit_status(weight_before, cap_pct, near_share) == "over":
        detail += f" · 지금도 최대보다 {_won_excess(max(-position_room, 0.0))} 많음"
        if room_withheld is not None:
            detail += " · " + room_withheld_ko(room_withheld, asset_class)
    elif room_withheld is not None:
        detail += " · " + room_withheld_ko(room_withheld, asset_class)
    elif room is not None and room_after is not None:
        # For the symbol cap keyed on the status, so the words never contradict it over float
        # noise; for the others on the room itself, within the same tolerance.
        fits_in = (
            limit_status(weight_after, cap_pct, near_share) != "over"
            if room_limit == "position_cap"
            else room_after > -PCT_TOL / 100 * equity_after
        )
        if fits_in:
            # "산 뒤": the room after this buy (the screen's head line is the room before it).
            up_to = "최대" if room_limit == "position_cap" else room_limit_name
            detail += f" · 산 뒤 {up_to}까지 {_won(room_after if room_after > 0 else 0.0)} 남음"
        else:
            fits = _won(max(room, 0.0))
            excess = _won_excess(max(-room_after, 0.0))
            within = "최대 비중" if room_limit == "position_cap" else room_limit_name
            detail += f" · {within} 안에서 살 수 있는 금액 {fits}보다 {excess} 많음"
    cap_line("position_cap", detail, weight_before, weight_after, cap_pct, symbol)

    # --- crypto cap ----------------------------------------------------------------------
    cap_line(
        "crypto_cap",
        f"코인 전체 사면 {_fmt_pct(crypto_after_pct)} · 최대 {crypto_cap:g}% "
        f"(지금 {_fmt_pct(crypto_before_pct)})",
        crypto_before_pct,
        crypto_after_pct,
        crypto_cap,
        "crypto",
    )

    # --- class targets (`targets`, `class_before`, `class_after`, `band` from above) ---------
    of_base = CLASS_OF_INVESTED_KO if basis_after.cash_left_out else ""
    # A first buy of a class not held today re-shares the targets (D-042 4): said once, on the
    # line of the class the buy adds, naming the targets the words after the buy read.
    retargeted = targets != targets_before
    retarget_note = ""
    if retargeted:
        shares = "·".join(
            f"{CLASS_LABELS_KO[c]} {_fmt_pct(v)}" for c in CLASSES if (v := targets[c]) is not None
        )
        retarget_note = PRETRADE_RETARGET_KO.format(cls=CLASS_LABELS_KO[asset_class], shares=shares)
    classes: list[ClassAfter] = []
    for cls in CLASSES:
        target, was, now = targets[cls], class_before[cls], class_after[cls]
        target_was = targets_before[cls]
        label = CLASS_LABELS_KO[cls]
        if target is None or was is None or now is None:
            classes.append(ClassAfter(cls, label, was, now, target, None, None, target_was))
            continue
        drift = now - target
        # Today's state against today's targets; a class the buy adds had no line today and
        # counts as inside.
        drift_before = was - target_was if target_was is not None else 0.0
        inside = abs(drift) <= band + PCT_TOL
        inside_before = abs(drift_before) <= band + PCT_TOL
        # What the buy did is measured against one target, the one after it (ISSUE-113): on a
        # first buy of a class the two differ, and distances to two different targets do not
        # compare (100 → 99 against 80 is nearer, not "further out than 0 from 100").
        moved = _effect(abs(was - target), abs(drift))
        # Out on the other side of the target from where it started (0% → 28.6% of 20%): the
        # buy went too far, however the two distances compare (ISSUE-130).
        passed = not inside and (was - target < -PCT_TOL if drift > 0 else was - target > PCT_TOL)
        if passed:
            moved = "worse"
        pushed = PRETRADE_PUSHED_OUT_KO
        if moved != "worse":
            pushed = (
                PRETRADE_RETARGET_OUT_BETTER_KO if moved == "better" else PRETRADE_RETARGET_OUT_KO
            )
        classes.append(ClassAfter(cls, label, was, now, target, drift, inside, target_was))
        # Outside the band after the buy is "over", nearer the target or not: "warn" reads
        # "기준 가까움" (inside, near the limit), which an outside line is not. That the buy
        # brings it nearer is `effect` "better" and the text's tail (`_origin_note`).
        status: CheckStatus = "ok" if inside else "over"
        detail = (
            f"{of_base}{label}은 지금 {_fmt_pct(was)}, 사면 "
            f"{drift_pt_ko(drift, target, band, inside=inside)}. {band_rule_ko(band)}"
        )
        if retarget_note and cls == asset_class:
            detail += f" · {retarget_note}"
        add(
            "class_drift",
            status,
            "ok" if inside_before else "over",
            moved,
            detail,
            now,
            target,
            cls,
            outside=(not inside_before, not inside),
            pushed=pushed,
            passed=passed,
        )

    # --- stop-line risk ------------------------------------------------------------------
    # (`stop_before` … `not_counted` are worked out above, before the cap line, which needs
    # `below_stop` to know whether the room may be given.)
    risk_cap = policy.max_total_risk_pct
    risk_after: float | None = None
    below_note = ""
    if below_stop and stop_basis is not None and stop_before is not None:
        fx_b = stop_basis.fx_krw
        high_b = max(stop_basis.trailing_high, stop_basis.price)
        trailing_stop = high_b * (1 - stop_basis.trailing_drop_pct / 100)
        # As `rules.RuleCheck.stop_basis`: the recent high only when its stop is the higher.
        by_high = trailing_stop > stop_basis.avg_cost * (1 - cut / 100)
        basis_ko = STOP_BASIS_NAMES_KO["trailing" if by_high else "avg_cost"]
        if stop_moved and stop_after is not None and added_krw is not None:
            below_note = PRETRADE_RISK_STOP_MOVED_KO.format(
                price=_won(stop_basis.price * fx_b),
                stop=_won(stop_before * fx_b),
                basis=basis_ko,
                stop_after=_won(stop_after * fx_b),
                added=_won(added_krw),
            )
        else:
            below_note = PRETRADE_RISK_BELOW_STOP_KO.format(
                price=_won(stop_basis.price * fx_b),
                stop=_won(stop_before * fx_b),
                basis=basis_ko,
            )
    now_tail = (
        f" (지금 {_fmt_pct(risk_before)} · 한도 {risk_cap:g}%)" if risk_before is not None else ""
    )
    # Held symbols under their stop lines are left out of the total (their loss is past the
    # line), before the buy and after it; a buy that pulls the bought symbol's stop line
    # under the price (`stop_moved`) brings that one back in after the buy.
    left_out_before = len(below_all)
    left_out_after = len(below_all - ({symbol} if stop_moved else set()))
    left_out_head = (
        f"{PRETRADE_RISK_BELOW_STOP_COUNT_KO.format(n=left_out_after)}. " if left_out_after else ""
    )
    if added_krw is None:
        add(
            "total_risk",
            "unknown",
            "unknown",
            "unknown",
            f"{left_out_head}{PRETRADE_RISK_NO_BASIS_KO}{now_tail}",
            None,
            risk_cap,
        )
    elif risk_before is None:
        if stop_moved:
            tail = f"({PRETRADE_RISK_STOP_MOVED_TAIL_KO.format(added=_won(added_krw))})"
        elif at_stop:
            tail = f" · {not_counted}"
        else:
            tail = f"(이 매수로 늘어나는 손절선 손실 {_won(added_krw)})"
        add(
            "total_risk",
            "unknown",
            "unknown",
            "unknown",
            f"{left_out_head}{PRETRADE_RISK_UNKNOWN_KO}{tail}",
            None,
            risk_cap,
        )
    else:
        # The line keeps the status its own figures give; being under the stop line is a
        # separate fact with its own line ("below_stop" below). With symbols left out of the
        # total it cannot be "ok" nor "warn" (ISSUE-097): only an over-the-limit total of
        # the rest is known for sure, anything else is "unknown" with no figure beside it.
        risk_after = (risk_before / 100.0 * invested + added_krw) / invested_after * 100
        risk_status = limit_status(risk_after, risk_cap, near_share)
        risk_status_before = limit_status(risk_before, risk_cap, near_share)
        if left_out_after and risk_status != "over":
            risk_status = "unknown"
        if left_out_before and risk_status_before != "over":
            risk_status_before = "unknown"
        head = (
            f"모든 손절선에 닿으면 가진 종목 평가액의 {_fmt_pct(risk_after)} · "
            f"한도 {risk_cap:g}% (지금 {_fmt_pct(risk_before)}"
        )
        if left_out_after:
            head = f"{left_out_head}{PRETRADE_RISK_REST_KO}{head}"
        if stop_moved:
            detail = f"{head}, {PRETRADE_RISK_STOP_MOVED_TAIL_KO.format(added=_won(added_krw))})"
        elif at_stop:
            detail = f"{head}) · {not_counted}"
        else:
            detail = f"{head}, 이 매수로 늘어나는 손실 {_won(added_krw)})"
        add(
            "total_risk",
            risk_status,
            risk_status_before,
            # The bought symbol's own loss left out (price at or under its stop): only the base
            # grew, so the share falls without the risk falling, and no direction is said
            # (ISSUE-114).
            "unknown" if at_stop and not stop_moved else _effect(risk_before, risk_after),
            detail,
            None if risk_status == "unknown" else risk_after,
            risk_cap,
            outside=(risk_status_before == "over", risk_status == "over"),
        )

    # --- already under the stop line ------------------------------------------------------
    # Its own line: the price sits at or under the rule check's stop before the buy, and
    # this buy puts more money there. "over" before and after (ISSUE-097: under the stop
    # line is outside the standard, never "기준 가까움"), effect "worse" (more money under
    # the stop line), so it counts in `status_from_buy` and never in `already_outside`.
    if below_note:
        add("below_stop", "over", "over", "worse", below_note, None, None, symbol)

    # --- cash ----------------------------------------------------------------------------
    shortfall: float | None = None
    if cash is None:
        add(
            "cash",
            "unknown",
            "unknown",
            "unknown",
            "현금을 적지 않아 확인할 수 없어요",
            buy,
            None,
        )
        caveats.append(PRETRADE_CASH_UNKNOWN_KO)
        caveats.append(_cash_left_out_note(policy))
    else:
        if basis_after.cash_left_out:
            caveats.append(CASH_NO_TARGET_NOTE_KO)
        shortfall = new_money
        if shortfall > EPS:
            # The sentence already says the buy is larger than the cash: no tail is added.
            add(
                "cash",
                "over",
                "ok",
                "worse",
                f"현금 {_won(cash)}이 매수 금액 {_won(buy)}보다 {_won_excess(shortfall)} 적습니다",
                buy,
                cash,
            )
            caveats.append(
                PRETRADE_CASH_SHORT_SUB_WON_KO
                if shortfall < 1.0
                else PRETRADE_CASH_SHORT_KO.format(short=f"{shortfall:,.0f}")
            )
        else:
            add(
                "cash",
                "ok",
                "ok",
                "same",
                f"현금 {_won(cash)} → 사면 {_won(cash_after)}",
                buy,
                cash,
            )

    holdings_after = len(holdings) + (1 if held is None else 0)
    if held is None:
        caveats.append(PRETRADE_NEW_SYMBOL_KO.format(n=holdings_after))
    caveats.append(DISCLAIMER_KO)

    from_buy = [
        c.status
        for c in checks
        if c.status != "unknown"
        and (
            c.effect == "worse"
            # No direction known (the state before could not be compared): the status decides.
            or (c.effect == "unknown" and _STATUS_RANK[c.status] > _STATUS_RANK[c.status_before])
        )
    ]

    result = PretradeCheck(
        symbol=symbol,
        asset_class=asset_class,
        currency=currency,
        buy_krw=buy,
        is_new_symbol=held is None,
        holdings_after=holdings_after,
        cash_known=cash is not None,
        equity_before_krw=equity_before,
        equity_after_krw=equity_after,
        invested_before_krw=invested,
        invested_after_krw=invested_after,
        new_money_krw=new_money,
        buy_pct_equity=share(buy, equity_after),
        weight_before_pct=weight_before,
        weight_after_pct=weight_after,
        cap_pct=cap_pct,
        room_krw=room,
        room_after_krw=room_after,
        crypto_before_pct=crypto_before_pct,
        crypto_after_pct=crypto_after_pct,
        crypto_cap_pct=crypto_cap,
        crypto_room_krw=crypto_room,
        crypto_room_after_krw=crypto_room_after,
        usd_before_pct=share(usd, equity_before),
        usd_after_pct=share(usd_after, equity_after),
        classes=tuple(classes),
        band_pt=band,
        cut_loss_pct=cut,
        buy_risk_krw=buy_risk,
        total_risk_before_pct=risk_before,
        total_risk_after_pct=risk_after,
        total_risk_cap_pct=risk_cap,
        cash_before_krw=cash,
        cash_after_krw=None if cash is None else cash_after,
        cash_shortfall_krw=shortfall,
        checks=tuple(checks),
        status=max((c.status for c in checks), key=lambda s: _STATUS_RANK[s]),
        headline_ko=PRETRADE_HEADLINE_KO,
        caveats=tuple(caveats),
        status_from_buy=max(from_buy, key=lambda s: _STATUS_RANK[s], default="ok"),
        already_outside=outside_already,
        buy_risk_basis=risk_basis,
        below_stop_before=below_stop,
        stop_price_before=stop_before,
        stop_price_after=stop_after,
        room_withheld=room_withheld,
        room_withheld_ko=(
            None if room_withheld is None else room_withheld_ko(room_withheld, asset_class)
        ),
        room_limit=room_limit,
        room_limit_ko=room_limit_ko,
        total_risk_left_out=left_out_after,
    )
    # The last line of defence: amounts large enough to overflow must not come back as inf
    # or NaN (strict JSON refuses both), whatever path produced them.
    _require_finite("pretrade_check", asdict(result))
    return result


# --- goal arithmetic ------------------------------------------------------------------------------


def _goal_gap(current: float, monthly: float, goal: float, years: float, r: float) -> float:
    growth = (1.0 + r) ** years
    # r → 0: the annuity factor ((1+r)^n − 1)/r tends to n.
    factor = years if abs(r) < 1e-12 else (growth - 1.0) / r
    return current * growth + 12.0 * monthly * factor - goal


def required_annual_return_pct(
    current: float, monthly: float, goal: float, years: float
) -> float | None:
    """The constant annual return at which `current` plus `12 × monthly` a year reaches
    `goal` in `years` (arithmetic, not a forecast). None when the goal is reached at 0%
    already, when `years` is not positive, or when even +100% a year would not reach it.
    Bisection on (−99%, 100%]."""
    c = _num("current", current, lo=0.0)
    m = _num("monthly", monthly, lo=0.0)
    g = _num("goal", goal)
    y = _num("years", years)
    if g <= 0:
        raise ValueError("goal must be positive")
    if y <= 0 or _goal_gap(c, m, g, y, 0.0) >= 0:
        return None
    lo, hi = -0.99, 1.0
    if _goal_gap(c, m, g, y, hi) < 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if _goal_gap(c, m, g, y, mid) < 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return hi * 100


# --- habits in the trade log ---------------------------------------------------------------------


@dataclass(frozen=True)
class Flag:
    """One trade that matches a pattern, with the figure that matched."""

    code: str
    label_ko: str
    trade_id: int
    symbol: str
    date: date
    detail: str
    value: float | None = None


@dataclass(frozen=True)
class LagFlag:
    """A position whose closes have stayed at or below its stop-loss price for `days` bars.

    `since` is the first bar of that run. When every bar passed in was already at or below
    the stop, the run began before the range looked at, so `since` and `days` are only the
    range start and its length: `since_window_start` is True and the UI says "N일 이상".
    """

    symbol: str
    cut_price: float
    days: int
    since: date
    last_close: float
    # Last, with a default, so callers that build a LagFlag by hand keep working.
    since_window_start: bool = False


@dataclass(frozen=True)
class MonthCount:
    """Trades in one calendar month ("YYYY-MM")."""

    month: str
    buys: int
    sells: int
    total: int


def _flag(code: str, t: TradeView, detail: str, value: float | None = None) -> Flag:
    return Flag(code, PATTERN_LABELS_KO[code], t.id, t.symbol, t.date, detail, value)


def _ordered(trades: Iterable[TradeView]) -> list[TradeView]:
    return sorted(trades, key=lambda t: (t.date, t.id))


def _closes_by_symbol(closes: Mapping[str, pd.Series]) -> dict[str, pd.Series]:
    return {s: _as_series(s, c) for s, c in closes.items()}


def chasing_buys(
    trades: Iterable[TradeView],
    closes: Mapping[str, pd.Series],
    lookback: int = CHASING_LOOKBACK,
    threshold_pct: float = CHASING_THRESHOLD_PCT,
) -> tuple[list[Flag], int]:
    """Buys made right after a run-up: the last close before the trade date is more than
    `threshold_pct` above the close `lookback` bars earlier. Returns the flags and how many
    buys were not judged: too few bars (fewer than `lookback + 1` before the trade) or a
    roughly picked date (`date_estimated`; `count_date_estimated` tells how many of those)
    or an imported snapshot (`origin == "import"`; `count_imported`)."""
    if lookback < 1:
        raise ValueError("lookback must be at least 1")
    threshold = _num("threshold_pct", threshold_pct, lo=0.0)
    series = _closes_by_symbol(closes)
    flags: list[Flag] = []
    skipped = 0
    for t in _ordered(trades):
        if t.side != "buy":
            continue
        if _not_judged(t):
            skipped += 1
            continue
        s = series.get(t.symbol)
        if s is None:
            skipped += 1
            continue
        before = s[s.index < pd.Timestamp(t.date)]
        if len(before) < lookback + 1:
            skipped += 1
            continue
        last, ref = float(before.iloc[-1]), float(before.iloc[-1 - lookback])
        if ref <= 0:
            skipped += 1
            continue
        run_up = (last / ref - 1.0) * 100
        if run_up > threshold + EPS:
            flags.append(
                _flag(
                    "chasing_buy",
                    t,
                    f"매수 전 {lookback}{day_unit_ko(t.asset_class)} 동안 "
                    f"{run_up:+.1f}% 오른 뒤 샀습니다",
                    run_up,
                )
            )
    return flags, skipped


def averaging_down_below_cut(
    trades: Iterable[TradeView], cut_pct_of: Callable[[str, str], float]
) -> list[Flag]:
    """Buys into an existing position at or below its stop-loss price (`avg_cost_before ×
    (1 − cut%)`, the cut percent from `cut_pct_of(symbol, asset_class)`). A buy with a
    roughly picked date is not judged: its place in the order of trades, and so the
    average cost before it, is a guess too. Nor is an imported snapshot: no buy was decided
    on that day."""
    flags: list[Flag] = []
    for t in _ordered(trades):
        if t.side != "buy" or t.qty_before <= 0 or t.avg_cost_before is None:
            continue
        if _not_judged(t):
            continue
        cut = _num(f"cut_pct_of({t.symbol})", cut_pct_of(t.symbol, t.asset_class), lo=0.0)
        level = t.avg_cost_before * (1.0 - cut / 100)
        if t.avg_cost_before > 0 and t.price <= level + EPS:
            drop = (t.price / t.avg_cost_before - 1.0) * 100
            flags.append(
                _flag(
                    "averaging_down_below_cut",
                    t,
                    # The fall in words, not a signed number: "-27.4% 아래" read as a
                    # dash and said "below" twice (ISSUE-085).
                    f"평균단가보다 {abs(drop):.1f}% 낮은 가격(손절선 −{cut:g}%)에서 "
                    "추가 매수했습니다",
                    drop,
                )
            )
    return flags


def rule_lag(
    positions: Iterable[tuple[str, float, float]],
    closes: Mapping[str, pd.Series],
    min_days: int = 5,
) -> list[LagFlag]:
    """Positions still held after `min_days` consecutive closes at or below the stop-loss
    price. `positions` are `(symbol, avg_cost, cut_pct)`; symbols without bars are skipped."""
    if min_days < 1:
        raise ValueError("min_days must be at least 1")
    series = _closes_by_symbol(closes)
    out: list[LagFlag] = []
    for symbol, avg_cost, cut_pct in positions:
        cost = _num(f"{symbol}: avg_cost", avg_cost, lo=0.0)
        cut = _num(f"{symbol}: cut_pct", cut_pct, lo=0.0)
        s = series.get(symbol)
        if s is None or s.empty or cost <= 0:
            continue
        level = cost * (1.0 - cut / 100)
        values = s.to_numpy(dtype=float)
        days = 0
        for v in values[::-1]:
            if v <= level + EPS:
                days += 1
            else:
                break
        if days >= min_days:
            out.append(
                LagFlag(
                    symbol=symbol,
                    cut_price=level,
                    days=days,
                    since=_to_date(s.index[len(values) - days]),
                    last_close=float(values[-1]),
                    since_window_start=days == len(values),
                )
            )
    return out


def monthly_trade_counts(trades: Iterable[TradeView]) -> list[MonthCount]:
    """Buys and sells per calendar month from the first to the last trade, months without
    trades included as zeros (so averages count them). Trades with a roughly picked date
    and imported snapshots are left out: holdings brought in on one day would read as a
    busy month."""
    ordered = [t for t in _ordered(trades) if not _not_judged(t)]
    if not ordered:
        return []
    counts: dict[str, list[int]] = {}
    first, last = ordered[0].date, ordered[-1].date
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        counts[f"{year:04d}-{month:02d}"] = [0, 0]
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    for t in ordered:
        key = f"{t.date.year:04d}-{t.date.month:02d}"
        counts[key][0 if t.side == "buy" else 1] += 1
    return [MonthCount(m, b, s, b + s) for m, (b, s) in counts.items()]


def overtrading(
    counts: Sequence[MonthCount], factor: float = 2.0, min_trades: int = 6
) -> list[MonthCount]:
    """Months with more than `factor` times the average of the previous twelve months and
    at least `min_trades` trades. The first month has nothing to compare with."""
    k = _num("factor", factor, lo=0.0)
    out: list[MonthCount] = []
    for i, m in enumerate(counts):
        if i == 0 or m.total < min_trades:
            continue
        window = counts[max(0, i - 12) : i]
        mean = sum(c.total for c in window) / len(window)
        if m.total > k * mean + EPS:
            out.append(m)
    return out


def quick_rebuy_after_loss(trades: Iterable[TradeView], days: int = 10) -> list[Flag]:
    """Buys of a symbol within `days` after it was sold below its average cost. A sell or a
    buy with a roughly picked date is not paired: the gap between them would be a guess.
    An imported snapshot is not a re-buy either (each trade's `avg_cost_before` already
    carries it, so leaving it out does not change any loss)."""
    if days < 0:
        raise ValueError("days must not be negative")
    ordered = [t for t in _ordered(trades) if not _not_judged(t)]
    flags: list[Flag] = []
    flagged: set[int] = set()
    for i, sell in enumerate(ordered):
        if sell.side != "sell" or sell.avg_cost_before is None:
            continue
        if sell.price >= sell.avg_cost_before - EPS:
            continue
        for buy in ordered[i + 1 :]:
            gap = (buy.date - sell.date).days
            if gap > days:
                break
            if buy.symbol == sell.symbol and buy.side == "buy" and buy.id not in flagged:
                flagged.add(buy.id)
                loss = (sell.price / sell.avg_cost_before - 1.0) * 100
                flags.append(
                    _flag(
                        "quick_rebuy_after_loss",
                        buy,
                        # The loss in words, not "-12.3%로" (ASCII dash, ISSUE-085).
                        f"평균단가보다 {abs(loss):.1f}% 낮은 가격에 손실 매도한 {gap}일 뒤 "
                        "같은 종목을 다시 샀습니다",
                        float(gap),
                    )
                )
                break
    return flags


# --- "이 종목을 지금 알기": facts about a symbol's past prices ------------------------------------

# The 52-week / one-year window, in calendar days back from `today`.
PRICE_FACTS_YEAR_DAYS = 365
# A recent change smaller than this (percent, either way) reads "거의 그대로".
PRICE_FACTS_FLAT_PCT = 0.05
PRICE_FACTS_CAVEAT_KO = "지난 종가로 계산한 사실이에요. 과거는 미래를 보장하지 않습니다."
PRICE_FACTS_SHORT_KO = "지난 시세가 {n}일치뿐이라 계산하지 못했어요({need}일치가 있어야 해요)"
PRICE_FACTS_PARTIAL_KO = "1년치 시세가 없어 {first}부터 있는 시세로 계산했어요."
PRICE_FACTS_CHASING_TERM_KO = "급등 뒤 매수"


def won_ko(amount: float) -> str:
    """A KRW amount in the words people say: "8,500원", "5만 5,000원", "55만원",
    "1,234만원", "1억 2,000만원". Below 100만원 to the nearest 1,000원, above it to the
    nearest 만원. Negative or non-finite amounts are a ValueError."""
    v = _num("amount", amount, lo=0.0)
    if v < 10_000:
        return f"{v:,.0f}원"
    if v < 1_000_000:
        man, thousand = divmod(round(v / 1_000), 10)
        return f"{man}만 {thousand},000원" if thousand else f"{man}만원"
    man_total = round(v / 10_000)
    if man_total < 10_000:
        return f"{man_total:,}만원"
    eok, rest = divmod(man_total, 10_000)
    return f"{eok:,}억 {rest:,}만원" if rest else f"{eok:,}억원"


def _check_day_unit(day_unit: str) -> str:
    if day_unit not in DAY_UNIT_KO.values():
        raise ValueError("day_unit must be 거래일 or 일 (day_unit_ko)")
    return day_unit


def change_sentence_ko(
    change_pct: float, lookback: int = CHASING_LOOKBACK, *, day_unit: str = "거래일"
) -> str:
    """The recent change in words: "최근 20거래일 동안 12.3% 올랐어요" / "… 내렸어요" /
    "… 거의 그대로였어요" ("최근 20일 …" for a coin: `day_unit=day_unit_ko("crypto")`).
    The window is the habit check's, so the card and the check never name "급등 뒤 매수"
    for two different spans."""
    x = _num("change_pct", change_pct)
    unit = _check_day_unit(day_unit)
    if abs(x) < PRICE_FACTS_FLAT_PCT:
        return f"최근 {lookback}{unit} 동안 거의 그대로였어요"
    return f"최근 {lookback}{unit} 동안 {abs(x):.1f}% {'올랐어요' if x > 0 else '내렸어요'}"


def high_sentence_ko(below_high_pct: float, period_ko: str = "지난 1년") -> str:
    """Where the last close sits against the highest close of the period."""
    x = _num("below_high_pct", below_high_pct, lo=0.0)
    if x < PRICE_FACTS_FLAT_PCT:
        return f"지금 값이 {period_ko} 중 가장 높아요(종가 기준)"
    return f"{period_ko} 중 가장 높았던 값보다 {x:.1f}% 아래예요(종가 기준)"


def worst_drop_sentence_ko(
    amount_krw: float, worst_value_krw: float, drop_pct: float, period_ko: str = "지난 1년"
) -> str:
    """The amount the user typed, through the period's deepest fall from a high: "지난 1년
    중 가장 크게 내린 구간에서는 100만원이 55만원까지 줄었어요(고점 대비 45.0% 하락)"."""
    drop = _num("drop_pct", drop_pct, lo=0.0, hi=100.0)
    if drop < PRICE_FACTS_FLAT_PCT:
        return f"{period_ko} 동안 고점보다 내려간 적이 없어요(종가 기준)"
    return (
        f"{period_ko} 중 가장 크게 내린 구간에서는 {won_ko(amount_krw)}이 "
        f"{won_ko(worst_value_krw)}까지 줄었어요(고점 대비 {drop:.1f}% 하락)"
    )


def low_point_sentence_ko(
    amount_krw: float, worst_value_krw: float, drop_pct: float, period_ko: str = "지난 1년"
) -> str:
    """The high and the deepest fall as one sentence when they are the same fact: the last
    close is the bottom of the period's deepest fall and both read the same figure. "지금이
    지난 1년 중 가장 크게 내린 때예요: 가장 높았던 값보다 45.0% 아래라, 고점에 넣은 100만원이
    55만원이 된 셈이에요(종가 기준)"."""
    drop = _num("drop_pct", drop_pct, lo=0.0, hi=100.0)
    return (
        f"지금이 {period_ko} 중 가장 크게 내린 때예요: 가장 높았던 값보다 {drop:.1f}% 아래라, "
        f"고점에 넣은 {won_ko(amount_krw)}이 {won_ko(worst_value_krw)}이 된 셈이에요(종가 기준)"
    )


def chasing_sentence_ko(
    threshold_pct: float = CHASING_THRESHOLD_PCT,
    lookback: int = CHASING_LOOKBACK,
    *,
    same_as_habit: bool = True,
    day_unit: str = "거래일",
) -> str:
    """The name of the habit the change sentence matches (a term, not advice). It does not
    repeat the number: the change sentence right above it already says it. "습관 점검도 같은
    기준을 써요" is added only when `same_as_habit` (the change was measured on the habit
    check's own series: trade-currency adjusted closes). `day_unit` as `change_sentence_ko`."""
    x = _num("threshold_pct", threshold_pct, lo=0.0)
    unit = _check_day_unit(day_unit)
    text = (
        f"{lookback}{unit} 동안 {x:g}% 넘게 오른 직후에 사는 것을 "
        f"'{PRICE_FACTS_CHASING_TERM_KO}'라고 불러요"
    )
    return f"{text}. 습관 점검도 같은 기준을 써요" if same_as_habit else text


# When the change and the high are measured on the trade-currency series and the amounts on
# the won one (`price_facts(..., closes_trade=...)`).
PRICE_FACTS_BASIS_KO = (
    "오르내림(%)은 이 종목을 거래하는 통화의 가격으로 계산했어요(습관 점검과 같아요). "
    "원화 금액은 그날 환율로 바꾼 값이에요."
)


@dataclass(frozen=True)
class PriceFacts:
    """Facts about one symbol's past closes for the "이 종목을 지금 알기" card (plan L-4).

    Past facts only, no direction: nothing here says what comes next. Two series can go in
    (`price_basis`): with `closes_trade` (trade-currency adjusted closes, the series the
    habit check reads) the change, the chasing flag and the distance from the high are
    measured on it (`price_basis="trade"`), and the won series gives only won amounts; without
    it every figure is of the won closes (`price_basis="krw"`; right for a KRW-traded coin,
    where the two are the same series). The one-year window is the rows dated within
    `PRICE_FACTS_YEAR_DAYS` (365) calendar days up to `today`; `rows` is how many rows of the
    basis series, `full_year` whether it reached back to the window start (False for a
    symbol listed less than a year ago: the figures then cover `first_date` onward and a
    caveat says so).

    - `change_pct`: the last basis close against the one `change_rows` rows earlier, and
      `chasing`: whether that change is above `chasing_threshold_pct`. One window for both,
      and it is the habit check's (`chasing_buys`: 20 daily closes, above 15%, on
      trade-currency closes), so with `closes_trade` a buy the card names "급등 뒤 매수" is
      the one the habit check would count; only then does the term sentence say so.
    - `below_high_pct`: how far (≥ 0) the last basis close is below the window's highest
      basis close, dated `high_52w_date`; `high_52w_krw` is the won close of that date (None
      when the won series has no row that day) and `last_close_krw` the last won close.
    - `worst_drop_pct`: the deepest fall from a running high to a later close inside the
      window of the won series — what the typed amount would have gone through in won — (≥ 0;
      peak and trough dates None when it is 0), and `worst_value_krw = amount_krw × (1 −
      worst_drop_pct / 100)`.
    `usable` is False (every figure None, `reason_ko` set) when the window has fewer rows
    than `change_rows + 1`. `sentences_ko` are the card's lines in order (change, high,
    drop, then the term "급등 뒤 매수" when `chasing`); when the last close is the bottom of
    the deepest fall and the high and the drop read the same figure, high and drop are one
    sentence (`low_point_sentence_ko`); `caveats_ko` end with
    `PRICE_FACTS_CAVEAT_KO`.
    """

    usable: bool
    reason_ko: str | None
    amount_krw: float
    as_of: date | None
    rows: int
    first_date: date | None
    full_year: bool
    change_rows: int
    last_close_krw: float | None
    change_pct: float | None
    high_52w_krw: float | None
    high_52w_date: date | None
    below_high_pct: float | None
    worst_drop_pct: float | None
    worst_drop_peak_date: date | None
    worst_drop_trough_date: date | None
    worst_value_krw: float | None
    chasing: bool
    chasing_threshold_pct: float
    sentences_ko: tuple[str, ...]
    caveats_ko: tuple[str, ...]
    price_basis: Literal["trade", "krw"] = "krw"


def _price_rows(
    closes: Iterable[tuple[object, object]], today: date, name: str = "closes_krw"
) -> list[tuple[date, float]]:
    rows: list[tuple[date, float]] = []
    seen: set[date] = set()
    for i, pair in enumerate(closes):
        try:
            raw_day, raw_close = pair
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name}[{i}] must be a (date, close) pair") from exc
        day = _to_date(raw_day)
        close = _num(f"{name}[{i}] close", raw_close)
        if close <= 0:
            raise ValueError(f"{name}[{i}] close must be positive")
        if day > today:
            raise ValueError(f"{name}[{i}] is dated {day}, after today {today}")
        if day in seen:
            raise ValueError(f"{name} has {day} twice")
        seen.add(day)
        rows.append((day, close))
    rows.sort(key=lambda r: r[0])
    return rows


def price_facts(
    closes_krw: Sequence[tuple[date, float]],
    amount_krw: float,
    *,
    today: date,
    lookback: int = CHASING_LOOKBACK,
    chasing_threshold_pct: float = CHASING_THRESHOLD_PCT,
    closes_trade: Sequence[tuple[date, float]] | None = None,
    fx_converted: bool | None = None,
    day_unit: str = "거래일",
) -> PriceFacts:
    """Facts about a symbol's past closes for a buy of `amount_krw`: see `PriceFacts`.

    `closes_krw` are final daily closes in KRW (`(date, close)`, any order; a stock's
    adjusted close × that day's rate, a KRW coin's Upbit close). `closes_trade` are the
    trade-currency adjusted closes the habit check (`chasing_buys`) reads; pass them for a
    USD-traded symbol so the change, the "급등 뒤 매수" flag and the distance from the high
    match the habit check (the rate's move is not counted as the price's), and the won
    series then gives only the amounts. For a KRW-traded coin pass the same series for both
    (or omit `closes_trade`; the term sentence then does not claim the habit's basis).
    `fx_converted` says whether the won series is the trade series converted with a rate:
    True for a USD symbol, False for a KRW coin, None to infer it (the two series differ).
    Only when it is True is the result `price_basis="trade"` with `PRICE_FACTS_BASIS_KO`
    ("원화 금액은 그날 환율로 바꾼 값이에요"); a KRW coin stays `price_basis="krw"` without
    that sentence, and still claims the habit's basis since its won closes are that basis.
    `lookback` is how many daily closes back the recent change looks, the same count for
    stocks (sessions) and coins (every calendar day), as in the habit check; `day_unit`
    names that count in the sentences: "거래일" (default) or "일" for a coin, by asset class
    not currency (`day_unit_ko(asset_class)`). Pure arithmetic on the past; no forecast.

    Fails closed with ValueError: `amount_krw` not a finite number of at least one won; a
    close that is not a positive finite number; a date after `today` or twice; a row that is
    not a pair; `lookback` not an integer ≥ 1; a negative threshold; and any result figure
    that is not finite.
    """
    if not isinstance(today, date):
        raise ValueError("today must be a date")
    today = _to_date(today)
    amount = _num("amount_krw", amount_krw)
    if amount < PRETRADE_MIN_BUY_KRW:
        raise ValueError("amount_krw must be positive and at least 1 won")
    if not isinstance(lookback, int) or isinstance(lookback, bool) or lookback < 1:
        raise ValueError("lookback must be an integer >= 1")
    threshold = _num("chasing_threshold_pct", chasing_threshold_pct, lo=0.0)
    unit = _check_day_unit(day_unit)

    if fx_converted is not None and not isinstance(fx_converted, bool):
        raise ValueError("fx_converted must be True, False or None")
    won_rows = _price_rows(closes_krw, today)
    rows = won_rows if closes_trade is None else _price_rows(closes_trade, today, "closes_trade")
    # The habit check's own series was handed in: the term sentence may say so.
    habit_basis = closes_trade is not None
    converted = (rows != won_rows) if fx_converted is None else fx_converted
    basis_kind: Literal["trade", "krw"] = "trade" if habit_basis and converted else "krw"
    start = today - timedelta(days=PRICE_FACTS_YEAR_DAYS)
    window = [r for r in rows if r[0] > start]
    won_window = [r for r in won_rows if r[0] > start]
    full_year = bool(rows) and rows[0][0] <= start
    need = lookback + 1

    def unusable(reason: str) -> PriceFacts:
        return PriceFacts(
            usable=False,
            reason_ko=reason,
            amount_krw=amount,
            as_of=window[-1][0] if window else None,
            rows=len(window),
            first_date=window[0][0] if window else None,
            full_year=full_year,
            change_rows=lookback,
            last_close_krw=None,
            change_pct=None,
            high_52w_krw=None,
            high_52w_date=None,
            below_high_pct=None,
            worst_drop_pct=None,
            worst_drop_peak_date=None,
            worst_drop_trough_date=None,
            worst_value_krw=None,
            chasing=False,
            chasing_threshold_pct=threshold,
            sentences_ko=(),
            caveats_ko=(PRICE_FACTS_CAVEAT_KO,),
            price_basis=basis_kind,
        )

    if len(window) < need:
        return unusable(PRICE_FACTS_SHORT_KO.format(n=len(window), need=need))
    if not won_window:
        return unusable(PRICE_FACTS_SHORT_KO.format(n=0, need=need))

    # The price itself (change, chasing, distance from the high): the basis series.
    days = [d for d, _ in window]
    values = np.array([c for _, c in window], dtype=float)
    last = float(values[-1])
    change = (last / float(values[-1 - lookback]) - 1.0) * 100
    chasing = change > threshold + EPS
    high_i = int(np.argmax(values))
    high = float(values[high_i])
    below_high = max((1.0 - last / high) * 100, 0.0)
    won_by_day = dict(won_window)
    high_won = won_by_day.get(days[high_i])
    # The typed amount through the deepest fall: the won series.
    won_days = [d for d, _ in won_window]
    won_values = np.array([c for _, c in won_window], dtype=float)
    running = np.maximum.accumulate(won_values)
    falls = 1.0 - won_values / running
    trough_i = int(np.argmax(falls))
    worst = max(float(falls[trough_i]) * 100, 0.0)
    peak_date: date | None = None
    trough_date: date | None = None
    if worst > 0:
        peak_i = int(np.argmax(won_values[: trough_i + 1]))
        peak_date, trough_date = won_days[peak_i], won_days[trough_i]
    worst_value = amount * (1.0 - worst / 100)

    period = "지난 1년" if full_year else "시세가 있는 기간"
    # The last close is the bottom of the deepest fall and both figures read the same: one
    # sentence, not the same fall said twice (the screen used to merge them with a pattern).
    same_fall = (
        worst >= PRICE_FACTS_FLAT_PCT
        and trough_i == len(won_values) - 1
        and f"{below_high:.1f}" == f"{worst:.1f}"
    )
    sentences = [change_sentence_ko(change, lookback, day_unit=unit)]
    if same_fall:
        sentences.append(low_point_sentence_ko(amount, worst_value, worst, period))
    else:
        sentences += [
            high_sentence_ko(below_high, period),
            worst_drop_sentence_ko(amount, worst_value, worst, period),
        ]
    if chasing:
        sentences.append(
            chasing_sentence_ko(threshold, lookback, same_as_habit=habit_basis, day_unit=unit)
        )
    caveats = [] if full_year else [PRICE_FACTS_PARTIAL_KO.format(first=days[0].isoformat())]
    if basis_kind == "trade":
        caveats.append(PRICE_FACTS_BASIS_KO)
    caveats.append(PRICE_FACTS_CAVEAT_KO)

    result = PriceFacts(
        usable=True,
        reason_ko=None,
        amount_krw=amount,
        as_of=days[-1],
        rows=len(window),
        first_date=days[0],
        full_year=full_year,
        change_rows=lookback,
        last_close_krw=float(won_values[-1]),
        change_pct=change,
        high_52w_krw=high_won,
        high_52w_date=days[high_i],
        below_high_pct=below_high,
        worst_drop_pct=worst,
        worst_drop_peak_date=peak_date,
        worst_drop_trough_date=trough_date,
        worst_value_krw=worst_value,
        chasing=chasing,
        chasing_threshold_pct=threshold,
        sentences_ko=tuple(sentences),
        caveats_ko=tuple(caveats),
        price_basis=basis_kind,
    )
    _require_finite("price_facts", asdict(result))
    return result


# --- three presets for "내 기준" (plan L-5) ----------------------------------------------------

PresetName = Literal["careful", "normal", "bold"]
PRESET_NAMES: tuple[str, ...] = ("careful", "normal", "bold")
DEFAULT_PRESET: PresetName = "normal"


@dataclass(frozen=True)
class Preset:
    """One of the three "내 기준" choices: the coach policy's limits and the global rule
    settings it sets together. Goal, monthly contribution, the cash target and per-symbol
    rules are the user's own and are never touched by a preset (`preset_policy`,
    `preset_rule_settings`).

    `normal` is the app's defaults: `resolved_preset("normal", settings)` reads them from
    the settings (`Policy.from_config`, `RuleSettings.from_config`), so it stays equal to
    them whatever the `.env` says; the numbers stored here for it are the shipped defaults.
    The symbol cap of any preset is never above the risk layer's own cap (the policy can only
    narrow it, `Policy.limits`), so `resolved_preset` clamps it there.
    """

    name: str
    label_ko: str
    blurb_ko: str
    # Coach policy
    drawdown_tolerance_pct: float
    max_position_weight_pct: float
    max_crypto_weight_pct: float
    max_total_risk_pct: float
    rebalance_band_pt: float
    target_crypto_pct: float  # without a cash target; with one, see `preset_policy`
    # Rule settings: the global layer and the coin layer (None keeps the global value)
    cut_loss_pct: float
    trailing_drop_pct: float
    add_step_pct: float
    add_max_steps: int
    max_risk_pct: float
    crypto_cut_loss_pct: float | None
    crypto_trailing_drop_pct: float | None
    crypto_add_step_pct: float | None


PRESETS: dict[str, Preset] = {
    "careful": Preset(
        name="careful",
        label_ko="조심스럽게",
        blurb_ko="덜 흔들리는 기준이에요. 한 종목과 코인에 덜 넣고, 손절선을 가깝게 둬요",
        drawdown_tolerance_pct=15.0,
        max_position_weight_pct=10.0,
        max_crypto_weight_pct=10.0,
        max_total_risk_pct=5.0,
        rebalance_band_pt=5.0,
        target_crypto_pct=10.0,
        cut_loss_pct=10.0,
        trailing_drop_pct=15.0,
        add_step_pct=5.0,
        add_max_steps=1,
        max_risk_pct=1.5,
        crypto_cut_loss_pct=20.0,
        crypto_trailing_drop_pct=25.0,
        crypto_add_step_pct=8.0,
    ),
    "normal": Preset(
        name="normal",
        label_ko="보통",
        blurb_ko="이 앱의 기본 기준이에요. 처음에는 이 기준으로 점검해요",
        drawdown_tolerance_pct=20.0,
        max_position_weight_pct=20.0,
        max_crypto_weight_pct=30.0,
        max_total_risk_pct=8.0,
        rebalance_band_pt=5.0,
        target_crypto_pct=20.0,
        cut_loss_pct=15.0,
        trailing_drop_pct=20.0,
        add_step_pct=5.0,
        add_max_steps=2,
        max_risk_pct=2.0,
        crypto_cut_loss_pct=25.0,
        crypto_trailing_drop_pct=30.0,
        crypto_add_step_pct=8.0,
    ),
    "bold": Preset(
        name="bold",
        label_ko="과감하게",
        blurb_ko=(
            "코인을 더 두고, 손절선을 멀리 두는 기준이에요. 견딜 수 있는 하락은 이 앱의 안전 "
            "한도인 20%까지만 둬요"
        ),
        # The app's own safety limit (`AM_RISK_MAX_DRAWDOWN`, 20% at most): a choice the app
        # offers never trips the app's own "looser than the limit" note (verifier F6).
        drawdown_tolerance_pct=20.0,
        max_position_weight_pct=20.0,
        max_crypto_weight_pct=40.0,
        max_total_risk_pct=12.0,
        rebalance_band_pt=10.0,
        target_crypto_pct=30.0,
        cut_loss_pct=25.0,
        trailing_drop_pct=30.0,
        add_step_pct=8.0,
        add_max_steps=3,
        max_risk_pct=3.0,
        crypto_cut_loss_pct=35.0,
        crypto_trailing_drop_pct=40.0,
        crypto_add_step_pct=10.0,
    ),
}
# The fields a preset sets on the policy and on the global rule settings; everything else
# (goal, contribution, cash target, look-back days, moving averages, per-symbol rules) stays.
PRESET_POLICY_FIELDS: tuple[str, ...] = (
    "drawdown_tolerance_pct",
    "max_position_weight_pct",
    "max_crypto_weight_pct",
    "max_total_risk_pct",
    "rebalance_band_pt",
)
PRESET_RULE_FIELDS: tuple[str, ...] = (
    "cut_loss_pct",
    "trailing_drop_pct",
    "add_step_pct",
    "add_max_steps",
    "max_risk_pct",
)


def _preset(name: str) -> Preset:
    """The preset the user chose; a name that is not one of the three is `InputError`."""
    if name not in PRESETS:
        raise InputError(INPUT_PRESET_UNKNOWN_KO, "preset")
    return PRESETS[name]


def resolved_preset(name: str, settings: "Settings") -> Preset:
    """The preset `name` as it applies with these settings: "normal" is read from the
    settings' defaults; every preset's symbol cap is at most the risk layer's."""
    from app.strategy.rules import RuleSettings

    preset = _preset(name)
    base_cap = float(settings.risk_max_position_weight) * 100
    if name == "normal":
        policy = Policy.from_config(settings)
        rules = RuleSettings.from_config(settings)
        preset = replace(
            preset,
            drawdown_tolerance_pct=policy.drawdown_tolerance_pct,
            max_position_weight_pct=policy.max_position_weight_pct,
            max_crypto_weight_pct=policy.max_crypto_weight_pct,
            max_total_risk_pct=policy.max_total_risk_pct,
            rebalance_band_pt=policy.rebalance_band_pt,
            target_crypto_pct=policy.target_crypto_pct,
            cut_loss_pct=rules.cut_loss_pct,
            trailing_drop_pct=rules.trailing_drop_pct,
            add_step_pct=rules.add_step_pct,
            add_max_steps=rules.add_max_steps,
            max_risk_pct=rules.max_risk_pct,
            crypto_cut_loss_pct=rules.crypto.cut_loss_pct,
            crypto_trailing_drop_pct=rules.crypto.trailing_drop_pct,
            crypto_add_step_pct=rules.crypto.add_step_pct,
        )
    return replace(preset, max_position_weight_pct=min(preset.max_position_weight_pct, base_cap))


def preset_policy(name: str, settings: "Settings", current: Policy | None = None) -> Policy:
    """The policy after choosing preset `name`: its limits, with the goal, the monthly
    contribution and the cash target kept from `current` (the settings' defaults when there
    is none). Validated like any policy (ValueError).

    What the cash target leaves is shared in the preset's own stock:coin proportion
    (ISSUE-139): "보통" is 80:20, so 72/18/10 with 10% cash. Coins first would give "과감하게"
    5/30/65, and 0% of stocks from 70% cash on, a 0% nobody wrote that the rebalance would read
    as "not wanted". The coin target is rounded to one decimal (not down to 0, nor up to all of
    it), stays within the preset's coin cap, and stocks take the rest."""
    preset = resolved_preset(name, settings)
    default = Policy.from_config(settings)
    cash = (current if current is not None else default).target_cash_pct
    # The preset's own split and the cash it is written for: "normal" is the settings' policy.
    own_crypto = preset.target_crypto_pct
    own_cash = default.target_cash_pct if name == "normal" else 0.0
    rest = 100.0 - cash
    if _same(cash, own_cash):
        crypto = own_crypto
    else:
        share = own_crypto / (100.0 - own_cash) if own_cash < 100.0 else 0.0
        crypto = round(rest * share, 10)
        if 0.0 < round(crypto, 1) < rest:
            crypto = round(crypto, 1)
    crypto = min(crypto, preset.max_crypto_weight_pct)
    base = current if current is not None else default
    return replace(
        base,
        drawdown_tolerance_pct=preset.drawdown_tolerance_pct,
        max_position_weight_pct=preset.max_position_weight_pct,
        max_crypto_weight_pct=preset.max_crypto_weight_pct,
        max_total_risk_pct=preset.max_total_risk_pct,
        rebalance_band_pt=preset.rebalance_band_pt,
        target_stock_pct=round(rest - crypto, 10),  # no float noise in what is stored
        target_crypto_pct=crypto,
        target_cash_pct=cash,
    )


def preset_rule_overrides(name: str, settings: "Settings") -> dict[str, dict[str, object]]:
    """What preset `name` writes into the rule settings: `{"global": {...}, "crypto":
    {...}}` with the field names of `RuleSettings` / `AssetClassRule`. The global
    `target_weight_gap_pt` follows the policy's rebalance band, as `Policy.from_config` reads
    the band from it."""
    preset = resolved_preset(name, settings)
    return {
        "global": {
            **{f: getattr(preset, f) for f in PRESET_RULE_FIELDS},
            "target_weight_gap_pt": preset.rebalance_band_pt,
        },
        "crypto": {
            "cut_loss_pct": preset.crypto_cut_loss_pct,
            "trailing_drop_pct": preset.crypto_trailing_drop_pct,
            "add_step_pct": preset.crypto_add_step_pct,
        },
    }


def preset_rule_settings(
    name: str, settings: "Settings", current: "RuleSettings | None" = None
) -> "RuleSettings":
    """`current` rule settings (the settings' defaults when None) with preset `name`'s
    overrides applied: the per-symbol rules and every other field stay. Validated by
    `RuleSettings` (ValueError)."""
    from app.strategy.rules import AssetClassRule, RuleSettings

    base = current if current is not None else RuleSettings.from_config(settings)
    over = preset_rule_overrides(name, settings)
    return replace(base, **over["global"], crypto=AssetClassRule(**over["crypto"]))


def _same(a: object, b: object) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(float(a), float(b), abs_tol=1e-9)  # type: ignore[arg-type]


def matching_preset(policy: Policy, rules: "RuleSettings", settings: "Settings") -> str | None:
    """The preset whose fields `policy` and `rules` carry, or None when the user has changed
    one of those numbers by hand (the screen then says "직접 정함"). The class targets are not
    among them: they follow the cash target, which is the user's own."""
    for name in PRESET_NAMES:
        p = resolved_preset(name, settings)
        over = preset_rule_overrides(name, settings)
        same_policy = all(_same(getattr(policy, f), getattr(p, f)) for f in PRESET_POLICY_FIELDS)
        same_rules = all(_same(getattr(rules, f), v) for f, v in over["global"].items())
        same_crypto = all(_same(getattr(rules.crypto, f), v) for f, v in over["crypto"].items())
        if same_policy and same_rules and same_crypto:
            return name
    return None


def preset_summary_ko(name: str, settings: "Settings") -> str:
    """One line for the preset's symbol cap and both stop distances, the first in won: "한
    종목은 전체의 최대 20%, 산 값보다 15% 내리거나(100만원어치가 85만원) 최근 고점보다 20%
    내리면 다시 생각해 보기". The stop line is the higher of the two (ISSUE-121)."""
    p = resolved_preset(name, settings)
    left = won_ko(1_000_000 * (1 - p.cut_loss_pct / 100))
    return (
        f"한 종목은 전체의 최대 {p.max_position_weight_pct:g}%, 산 값보다 {p.cut_loss_pct:g}% "
        f"내리거나(100만원어치가 {left}) 최근 고점보다 {p.trailing_drop_pct:g}% 내리면 "
        "다시 생각해 보기"
    )


def preset_crypto_summary_ko(name: str, settings: "Settings") -> str:
    """The coin line of a preset: the coin cap and the two coin stop distances."""
    p = resolved_preset(name, settings)
    cut, trail = preset_crypto_stops(p)
    return (
        f"코인은 합쳐서 전체의 최대 {p.max_crypto_weight_pct:g}%, 산 값보다 {cut:g}% 내리거나 "
        f"최근 고점보다 {trail:g}% 내리면 다시 생각해 보기"
    )


def preset_crypto_stops(p: Preset) -> tuple[float, float]:
    """The two stop distances a coin gets under `p` (from the average cost, from the recent
    high): the coin's own, else the stock's."""
    return (
        p.crypto_cut_loss_pct if p.crypto_cut_loss_pct is not None else p.cut_loss_pct,
        p.crypto_trailing_drop_pct
        if p.crypto_trailing_drop_pct is not None
        else p.trailing_drop_pct,
    )


__all__ = [
    "CASH_UNKNOWN_TARGET_NOTE_KO",
    "CHASING_LOOKBACK",
    "CHASING_THRESHOLD_PCT",
    "CLASSES",
    "DATE_ESTIMATED_NOTE_KO",
    "DEFAULT_PRESET",
    "count_date_estimated",
    "date_estimated_note_ko",
    "IMPORTED_NOTE_KO",
    "INPUT_FIELD_LABELS_KO",
    "InputError",
    "count_imported",
    "imported_note_ko",
    "DAY_UNIT_KO",
    "day_unit_ko",
    "display_symbol",
    "drift_pt_ko",
    "band_rule_ko",
    "held_class_targets",
    "ClassBasis",
    "class_basis",
    "cash_is_compared",
    "CASH_NO_TARGET_NOTE_KO",
    "CASH_KEPT_NOTE_KO",
    "CASH_KEPT_SYMBOL_TARGET_NOTE_KO",
    "CLASS_OF_INVESTED_KO",
    "PRETRADE_RETARGET_OUT_BETTER_KO",
    "PRETRADE_RETARGET_OUT_KO",
    "PRETRADE_PASSED_TARGET_KO",
    "PRETRADE_PASSED_TARGET_LABEL_KO",
    "REBALANCE_LEFT_OVER_CASH_KO",
    "REBALANCE_LEFT_OVER_KO",
    "REBALANCE_CASH_RAISED_KO",
    "REBALANCE_CASH_USED_KO",
    "REBALANCE_OWN_TARGET_KO",
    "REBALANCE_OWN_TARGET_WHY_KO",
    "REBALANCE_CASH_UNKNOWN_KO",
    "REBALANCE_NO_CASH_TARGET_KO",
    "REBALANCE_ORDER_NOTES_KO",
    "REBALANCE_OUTSIDE_KO",
    "REBALANCE_OUTSIDE_PART_KO",
    "REBALANCE_OUTSIDE_WHY_KO",
    "REBALANCE_ROUNDS",
    "REBALANCE_WITHIN_CLASS_KO",
    "REBALANCE_WRITE_CASH_KO",
    "ROOM_LIMIT_KO",
    "ROOM_LIMIT_NAMES_KO",
    "ROOM_LIMIT_REACHED_KO",
    "STOP_TOTAL_LEFT_OUT_KO",
    "book_after",
    "plan_after",
    "rebalance_notes",
    "rebalance_order_notes",
    "room_withheld_ko",
    "stop_total_left_out_ko",
    "rebalance_reduces",
    "ROOM_WITHHELD_KO",
    "PRETRADE_BELOW_STOP_HEAD_KO",
    "PRETRADE_RISK_BELOW_STOP_COUNT_KO",
    "PRETRADE_RISK_REST_KO",
    "PRETRADE_RETARGET_KO",
    "is_imported",
    "PRESETS",
    "PRESET_NAMES",
    "PRESET_POLICY_FIELDS",
    "PRESET_RULE_FIELDS",
    "PRETRADE_EFFECT_BY_CODE_KO",
    "PRETRADE_MIN_BUY_KRW",
    "PRETRADE_NEW_SYMBOL_TRAIL_UNIT_KO",
    "pretrade_new_symbol_trail_ko",
    "PRETRADE_RISK_BELOW_STOP_KO",
    "PRETRADE_RISK_HELD_KO",
    "PRETRADE_RISK_NO_BASIS_KO",
    "PRETRADE_RISK_NOT_COUNTED_KO",
    "PRETRADE_RISK_OFF_HIGH_KO",
    "PRETRADE_RISK_STOP_MOVED_KO",
    "PRETRADE_RISK_STOP_MOVED_TAIL_KO",
    "PRICE_FACTS_BASIS_KO",
    "PRICE_FACTS_CAVEAT_KO",
    "PRICE_FACTS_CHASING_TERM_KO",
    "PRICE_FACTS_FLAT_PCT",
    "PRICE_FACTS_PARTIAL_KO",
    "PRICE_FACTS_SHORT_KO",
    "PRICE_FACTS_YEAR_DAYS",
    "Preset",
    "PresetName",
    "PriceFacts",
    "RiskBasis",
    "StopBasis",
    "chasing_sentence_ko",
    "high_sentence_ko",
    "low_point_sentence_ko",
    "matching_preset",
    "change_sentence_ko",
    "preset_crypto_summary_ko",
    "preset_policy",
    "preset_rule_overrides",
    "preset_rule_settings",
    "preset_summary_ko",
    "pretrade_effect_label_ko",
    "price_facts",
    "resolved_preset",
    "won_ko",
    "worst_drop_sentence_ko",
    "CLASS_LABELS_KO",
    "DISCLAIMER_KO",
    "FLAT_VARIANCE",
    "FLAT_WINDOW_KO",
    "GOAL_INCOMPLETE_NOTE_KO",
    "LOOSER_THAN_PROJECT_KO",
    "DRAWDOWN_TOLERANCE_EXPLAIN_KO",
    "MAX_TOTAL_RISK_PCT",
    "NOT_A_FORECAST_KO",
    "NO_PICK_NOTE_KO",
    "PAST_CAVEAT_KO",
    "PATTERN_LABELS_KO",
    "PCT_TOL",
    "PERIODS_PER_YEAR",
    "PRETRADE_ALREADY_OUT_BETTER_KO",
    "PRETRADE_ALREADY_OUT_KO",
    "PRETRADE_ALREADY_OUT_WORSE_KO",
    "PRETRADE_CASH_SHORT_KO",
    "PRETRADE_CASH_SHORT_SUB_WON_KO",
    "PRETRADE_CASH_UNKNOWN_KO",
    "PRETRADE_EFFECT_LABELS_KO",
    "PRETRADE_HEADLINE_KO",
    "PRETRADE_LABELS_KO",
    "PRETRADE_NEAR_LIMIT",
    "PRETRADE_NEW_SYMBOL_KO",
    "PRETRADE_PUSHED_OUT_KO",
    "PRETRADE_PUSHED_OVER_KO",
    "PRETRADE_RISK_BASIS_KO",
    "PRETRADE_RISK_UNKNOWN_KO",
    "PRETRADE_STATUS_LABELS_KO",
    "PRETRADE_SUB_WON_KO",
    "PROJECT_MAX_DRAWDOWN_PCT",
    "REBALANCE_HEADLINE_KO",
    "REMAINDER_ZERO_NOTE_KO",
    "TRADE_ORIGINS",
    "TWR_NEGATIVE_VALUE_KO",
    "TWR_RETURN_FLOOR_KO",
    "VIOLATION_LABELS_KO",
    "WHAT_IF_ALL_ZERO_KO",
    "WHAT_IF_CASH_NOTE_KO",
    "WHAT_IF_OVER_100_KO",
    "WHAT_IF_SUM_TOL",
    "WHAT_IF_UNKNOWN_SYMBOL_KO",
    "WINDOW_LABELS_KO",
    "Beta",
    "CashRecord",
    "CheckStatus",
    "ClassAfter",
    "Concentration",
    "CorrelationTable",
    "Effect",
    "Excluded",
    "Exposure",
    "Flag",
    "HoldingView",
    "LagFlag",
    "MonthCount",
    "PeriodReview",
    "Policy",
    "PretradeCheck",
    "PretradeItem",
    "RiskContribution",
    "RiskContributions",
    "RiskWindow",
    "TargetPlan",
    "TradeOrigin",
    "TradeView",
    "Violation",
    "Weights",
    "WhatIfWeights",
    "averaging_down_below_cut",
    "beta",
    "cap_class_weights",
    "chasing_buys",
    "choose_grid",
    "concentration",
    "construct_targets",
    "correlation_table",
    "exposure",
    "krw_return_frame",
    "monthly_trade_counts",
    "overtrading",
    "period_review",
    "pretrade_check",
    "quick_rebuy_after_loss",
    "rebalance_plan",
    "required_annual_return_pct",
    "risk_contributions",
    "risk_window",
    "rule_lag",
    "twr_index",
    "violations",
    "weights",
    "what_if_weights",
    "window_label_ko",
]
