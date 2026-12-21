"""Buy-more / stop-loss checks of the user's own rules (plan G, DECISIONS.md D-027).

This is not a trading signal. The forecaster has no verified directional edge (CLAUDE.md:
without `edge` a symbol shows '우위 없음'), so nothing here says *when* a price will move.
Instead the user's rules are evaluated against one position and its final daily bars, and
the result is the price at which each rule fires, how far away it is, and whether a buy
would even be allowed by the risk limits. The forecaster's calibrated range enters only
through `prob_below` / `prob_below_label`, a reference the UI labels as such.

Pure functions: no database, no network, no HTTP. `avg_cost`, `price`, `bars.close` and
`equity` must be in one currency (KRW coins: Upbit bars with a KRW average cost). Invalid
input fails closed with ValueError, as in `risk.py`.

Settings come in three layers, global → asset class (`crypto`) → symbol (`targets`), because
a coin moves three to four times as much as a stock and the same −15% stop would be noise.

Counting days: every rule that says "N days" counts final bars. A coin has one bar per
calendar day, so for coins this is calendar days; for a stock it is trading days, which is
what an N-candle chart shows. Bars also keep the module free of the market calendar.

Precedence: any stop-loss condition wins (`cut`); buy-more conditions are then not listed,
because a position under review for cutting is never also a buy candidate. A buy-more
condition that is met but blocked by a limit stays `hold`, with the condition listed and
the reason in `blocked_by`, so the UI can say "조건은 맞지만 한도로 보류".

Labels: `RuleCheck.label_ko` names the review by the fact that fired, in plain words. The
screen names one stop line (`Levels.cut_price`, the higher of the average-cost and the
recent-high stop), so: "손절선 아래" when the price is at or under that line while under
the average cost (`RuleCheck.below_stop`, whichever basis set the line; `stop_basis` says
which, and the trigger detail starts with "평균단가 기준:" or "최근 고점 기준:"), "고점에서
내려옴" (the trailing stop hit while in profit), "60일 평균 아래" (only the moving-average
condition). Trigger labels follow the same words. `chip_ko` is "팔지 다시 볼 때" for every
sell review: a moment to look again, never "sell". `STATUS_LABELS` stays for compatibility
only.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from app.forecast.panel import AssetClass
from app.strategy.caps import PCT_TOL, LimitStatus, limit_status
from app.strategy.risk import (
    EPS,
    INDEX_FUNDS,
    MIN_ORDER_SHARE,
    Book,
    Order,
    RiskLimits,
    check_order,
)

if TYPE_CHECKING:
    from app.config import Settings

Status = Literal["cut", "add", "hold"]
TriggerKind = Literal["cut", "add", "info"]

# Compatibility only: the home chip uses `RuleCheck.chip_ko`, the detail `label_ko`, which
# distinguish a stop-loss from a trailing stop on a position in profit.
# "hold": nothing in the user's rules fired, so the plain wording is to leave it as it is.
HOLD_LABEL_KO = "그대로 두기"
# "add": a buy-more rule fired; the pair of "팔지 다시 볼 때", never "추매" or "사세요".
ADD_LABEL_KO = "더 살지 볼 때"
STATUS_LABELS: dict[Status, str] = {
    "cut": "팔지 다시 볼 때",
    "add": ADD_LABEL_KO,
    "hold": HOLD_LABEL_KO,
}
# The words of a sell review (`RuleCheck.chip_ko` / `label_ko`), by the fact that fired.
SELL_CHIP_KO = "팔지 다시 볼 때"
CUT_LOSS_LABEL_KO = "손절선 아래"
TRAILING_LABEL_KO = "고점에서 내려옴"
BELOW_MA_LABEL_KO = "{ma}일 평균 아래"
# The `below_ma` detail in plain words, numbers named (no "(기준 N거래일)"): how many daily
# closes in a row so far and how many the rule waits for. `unit` is "거래일" for a stock and
# "일" for a coin (`day_unit_ko`).
BELOW_MA_DETAIL_KO = "{ma}일 평균 가격 아래로 {run}{unit}째예요 ({need}{unit} 이어지면 알려요)"
# Which of the two stop lines is the one stop line (`Levels.cut_price`, the higher one):
# `RuleCheck.stop_basis` and the prefix of the stop triggers' detail. The same names as the
# before-buy check's `coach.STOP_BASIS_NAMES_KO` (ISSUE-125).
StopBasisName = Literal["avg_cost", "trailing"]
STOP_BASIS_LABELS_KO: dict[str, str] = {"avg_cost": "평균단가 기준", "trailing": "최근 고점 기준"}
# A count of daily closes: "거래일" for a stock, "일" for a coin (it trades every day). The
# same words as `coach.DAY_UNIT_KO`; kept here so the rule check does not import the coach.
DAY_UNIT_KO: dict[str, str] = {"stock": "거래일", "crypto": "일"}


def display_symbol(symbol: str) -> str:
    """The name a reader sees in a sentence: "BTC-USD" and "KRW-BTC" are both "BTC" (as
    `coach.display_symbol`)."""
    return symbol.removesuffix("-USD").removeprefix("KRW-")


# Why a buy would not be allowed right now; codes come from `check_order` plus the kill switch.
BLOCK_LABELS: dict[str, str] = {
    "kill_switch": "킬스위치 발동 중",
    "max_position_weight": "한 종목 최대 비중",
    "max_index_fund_weight": "지수 ETF 최대 비중",
    # The coins together (the standard's crypto cap, ISSUE-137).
    "max_crypto_weight": "코인 전체 최대 비중",
    # The per-order cap applies to buys only (`risk.check_order`).
    "max_order_fraction": "한 번에 살 수 있는 최대 금액",
    "max_order_krw": "한 번에 살 수 있는 최대 금액(원화로 정한 값)",
    "cash": "현금 부족",
    # The coach's rebalance without a cash target (ISSUE-109): the written-down cash stays.
    "cash_kept": "적어 둔 현금은 그대로 두고 판 돈 안에서만",
    # And with one (ISSUE-138 d): no buy takes cash under its target.
    "cash_target": "현금은 목표 비중만큼 남겨 두고",
    "invalid_book": "계좌 상태를 읽을 수 없음",
    "invalid_notional": "주문 금액을 계산할 수 없음",
}
# Clip for `prob_below`: three quantiles say nothing reliable about the far tails.
PROB_FLOOR, PROB_CEIL = 0.01, 0.99
# Shown next to every `prob_below_label`: the forecast is for the close at the horizon, and a
# level is touched on the way more often than it is still breached at the end. No number
# here: "about twice" next to a high bucket read as more than 100%.
PROB_CAVEAT_KO = (
    "기간이 끝나는 날의 종가 기준이에요. 기간 중간에 잠깐 그 아래로 내려갔다가 다시 "
    "올라오는 경우는 이보다 더 자주 있어요"
)
# `prob_below_label` buckets: (upper bound of the probability, words). Inside the forecast
# range the probability is between 0.1 and 0.9; outside it nothing is shown as a number.
PROB_BUCKETS_KO: tuple[tuple[float, str], ...] = (
    (0.3, "낮은 편(10번 중 1~3번)"),
    (0.6, "중간(10번 중 3~6번)"),
    (1.0, "높은 편(10번 중 6~9번)"),
)
PROB_BELOW_RANGE_KO = "아주 낮은 편(10번 중 1번 미만)"
PROB_ABOVE_RANGE_KO = "아주 높은 편(10번 중 9번 넘게)"
PROB_SENTENCE_KO = "{horizon} {level} 아래로 끝날 가능성: {bucket}"
# The symbol's weight against its cap (`weight_room_ko`): the two values side by side, never a
# gap in "%포인트" (ISSUE-100).
WEIGHT_ROOM_KO = "지금 비중 {weight}%예요. 최대 비중은 {cap}%예요"
WEIGHT_OVER_KO = "지금 비중 {weight}%예요. 최대 비중 {cap}%보다 많아요"
WEIGHT_AT_CAP_KO = "최대 비중에 딱 닿아 있어요"
# The same with written-down cash in the whole (ISSUE-123): the sentence names the whole,
# because "비중" elsewhere on the screen is the share of the holdings alone.
WEIGHT_ROOM_CASH_KO = "현금까지 넣은 전체의 {weight}%예요. 최대 비중은 {cap}%예요"
WEIGHT_OVER_CASH_KO = "현금까지 넣은 전체의 {weight}%예요. 최대 비중 {cap}%보다 많아요"
WEIGHT_AT_CAP_CASH_KO = "현금까지 넣은 전체로 보면 최대 비중에 딱 닿아 있어요"
# Over the cap by less than three decimals show: no two figures would read apart.
WEIGHT_OVER_BIT_KO = "최대 비중 {cap}%를 아주 조금 넘어요"
# Without the weight itself (an older row): the same verdicts in words only.
WEIGHT_ROOM_BARE_KO = "최대 비중보다 적어요"
WEIGHT_OVER_BARE_KO = "최대 비중보다 많아요"
NO_CASH_NOTE_KO = "현금 기록이 없어 추가로 살 수 있는 금액을 확인하지 못했어요"
# Cash is written down, but this check still adds up no amount to buy: say where that is.
CASH_ELSEWHERE_NOTE_KO = "적어 둔 현금으로 얼마나 더 살 수 있는지는 '사기 전 확인'에서 볼 수 있어요"


# --- settings -------------------------------------------------------------------------


@dataclass(frozen=True)
class SymbolRule:
    """Per-symbol overrides; None keeps the asset-class or global value. `target_weight_pct`
    has no global default: without it the target-weight rule is off for that symbol."""

    target_weight_pct: float | None = None
    cut_loss_pct: float | None = None
    trailing_drop_pct: float | None = None
    add_step_pct: float | None = None
    add_max_steps: int | None = None


@dataclass(frozen=True)
class AssetClassRule:
    """Asset-class overrides of the global values; None keeps the global one."""

    cut_loss_pct: float | None = None
    trailing_drop_pct: float | None = None
    add_step_pct: float | None = None


# Coins move several times as much as stocks (AM_RULES_CRYPTO_*).
CRYPTO_DEFAULTS = AssetClassRule(cut_loss_pct=25.0, trailing_drop_pct=30.0, add_step_pct=8.0)


def _check_pct(name: str, value: float, *, allow_zero: bool = False) -> None:
    lo_ok = value >= 0 if allow_zero else value > 0
    if not (math.isfinite(value) and lo_ok and value < 100):
        raise ValueError(f"{name} must be a percentage in {'[' if allow_zero else '('}0, 100)")


def _check_count(name: str, value: int, minimum: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _or(override: float | None, base: float) -> float:
    return override if override is not None else base


MovingAverageScope = Literal["global", "crypto", "symbol"]
MA_SCOPE_LABELS_KO: dict[str, str] = {"global": "전역", "crypto": "코인"}


class MovingAverageOrderError(ValueError):
    """The short moving average is not shorter than the long one for the values in use at
    some layer (ISSUE-089). `scope` is "global" / "crypto" / "symbol", `symbol` the ticker
    for a symbol layer (else None), `short`/`long` the two resolved day counts, `scope_ko`
    the layer as the message names it ("전역", "코인", "BTC")."""

    def __init__(self, scope: MovingAverageScope, short: int, long: int, symbol: str | None):
        self.scope = scope
        self.symbol = symbol
        self.short = short
        self.long = long
        self.scope_ko = (
            display_symbol(symbol) if scope == "symbol" and symbol else MA_SCOPE_LABELS_KO[scope]
        )
        super().__init__(
            f"{self.scope_ko} 규칙의 짧은 평균 기간({short}일)이 긴 평균 기간({long}일)보다 "
            "짧아야 해요"
        )


def check_moving_average_order(
    rule: "ResolvedRule", scope: MovingAverageScope = "global", symbol: str | None = None
) -> None:
    """MovingAverageOrderError unless `rule.ma_short < rule.ma_long` (equal is refused too:
    "above the 20-day average" and "below the 60-day average" are two different windows)."""
    if not rule.ma_short < rule.ma_long:
        raise MovingAverageOrderError(scope, rule.ma_short, rule.ma_long, symbol)


@dataclass(frozen=True)
class RuleSettings:
    """The user's rules. Percentages are of the average cost (or of the recent high), day
    counts are final bars (see module docstring). Defaults mirror `AM_RULES_*`."""

    # Stop-loss review
    cut_loss_pct: float = 15.0
    trailing_lookback_days: int = 60
    trailing_drop_pct: float = 20.0
    below_ma_days: int = 5
    ma_long: int = 60
    ma_short: int = 20
    # Buy-more review. Two steps of −5% keep every add price above the −15% stop-loss.
    add_step_pct: float = 5.0
    add_max_steps: int = 2
    add_requires_above_ma_short: bool = True
    target_weight_gap_pt: float = 5.0
    targets: Mapping[str, SymbolRule] = field(default_factory=dict)
    # Asset-class layer between the global values and `targets`.
    crypto: AssetClassRule = CRYPTO_DEFAULTS
    # Loss at the stop-loss price as a share of equity above which the check warns.
    max_risk_pct: float = 2.0

    def __post_init__(self) -> None:
        _check_pct("cut_loss_pct", self.cut_loss_pct)
        _check_pct("trailing_drop_pct", self.trailing_drop_pct)
        _check_pct("add_step_pct", self.add_step_pct)
        _check_pct("target_weight_gap_pt", self.target_weight_gap_pt, allow_zero=True)
        _check_pct("max_risk_pct", self.max_risk_pct)
        _check_count("trailing_lookback_days", self.trailing_lookback_days, 1)
        _check_count("below_ma_days", self.below_ma_days, 1)
        _check_count("ma_long", self.ma_long, 2)
        _check_count("ma_short", self.ma_short, 2)
        _check_count("add_max_steps", self.add_max_steps, 0)
        for name in ("cut_loss_pct", "trailing_drop_pct", "add_step_pct"):
            value = getattr(self.crypto, name)
            if value is not None:
                _check_pct(f"crypto.{name}", value)
        for symbol, rule in self.targets.items():
            for name in ("target_weight_pct", "cut_loss_pct", "trailing_drop_pct", "add_step_pct"):
                value = getattr(rule, name)
                if value is not None:
                    _check_pct(f"targets[{symbol}].{name}", value)
            if rule.add_max_steps is not None:
                _check_count(f"targets[{symbol}].add_max_steps", rule.add_max_steps, 0)
        # The two averages in the order their names say, for the values in use after each
        # override layer (global → coin → symbol). Only the global pair exists today; the
        # layers are checked so a layer that gains its own pair cannot reverse it silently.
        check_moving_average_order(self.resolve(""), "global")
        check_moving_average_order(self.resolve("", "crypto"), "crypto")
        for symbol in sorted(self.targets):
            for cls in (None, "crypto"):
                check_moving_average_order(self.resolve(symbol, cls), "symbol", symbol)

    @classmethod
    def from_config(
        cls, settings: "Settings", targets: Mapping[str, SymbolRule] | None = None
    ) -> "RuleSettings":
        """Global and asset-class values from `AM_RULES_*`; per-symbol rules are stored by
        the app and passed in, because `config.py` only holds defaults."""

        def opt(v: object) -> float | None:
            return float(v) if v is not None else None  # type: ignore[arg-type]

        return cls(
            cut_loss_pct=float(settings.rules_cut_loss_pct),
            trailing_lookback_days=int(settings.rules_trailing_lookback_days),
            trailing_drop_pct=float(settings.rules_trailing_drop_pct),
            below_ma_days=int(settings.rules_below_ma_days),
            ma_long=int(settings.rules_ma_long),
            ma_short=int(settings.rules_ma_short),
            add_step_pct=float(settings.rules_add_step_pct),
            add_max_steps=int(settings.rules_add_max_steps),
            add_requires_above_ma_short=bool(settings.rules_add_requires_above_ma_short),
            target_weight_gap_pt=float(settings.rules_target_weight_gap_pt),
            targets=dict(targets or {}),
            crypto=AssetClassRule(
                cut_loss_pct=opt(settings.rules_crypto_cut_loss_pct),
                trailing_drop_pct=opt(settings.rules_crypto_trailing_drop_pct),
                add_step_pct=opt(settings.rules_crypto_add_step_pct),
            ),
            max_risk_pct=float(settings.rules_max_risk_pct),
        )

    def resolve(self, symbol: str, asset_class: AssetClass | None = None) -> "ResolvedRule":
        """The values that apply to `symbol`: global → asset class (`crypto` when
        `asset_class == "crypto"`) → the symbol's own overrides. Without `asset_class` the
        asset-class layer is skipped (the original behaviour)."""
        c = self.crypto if asset_class == "crypto" else AssetClassRule()
        o = self.targets.get(symbol, SymbolRule())
        return ResolvedRule(
            cut_loss_pct=_or(o.cut_loss_pct, _or(c.cut_loss_pct, self.cut_loss_pct)),
            trailing_lookback_days=self.trailing_lookback_days,
            trailing_drop_pct=_or(
                o.trailing_drop_pct, _or(c.trailing_drop_pct, self.trailing_drop_pct)
            ),
            below_ma_days=self.below_ma_days,
            ma_long=self.ma_long,
            ma_short=self.ma_short,
            add_step_pct=_or(o.add_step_pct, _or(c.add_step_pct, self.add_step_pct)),
            add_max_steps=o.add_max_steps if o.add_max_steps is not None else self.add_max_steps,
            add_requires_above_ma_short=self.add_requires_above_ma_short,
            target_weight_gap_pt=self.target_weight_gap_pt,
            target_weight_pct=o.target_weight_pct,
        )

    def validate_notes(self) -> tuple[str, ...]:
        """Rule combinations that are legal but self-defeating, as notes for the settings
        screen, never exceptions: a last buy-more step below the stop-loss means the cut
        comes first. Checked for the global values, the crypto layer when it differs, and
        each symbol that overrides one of the three values involved."""
        notes: list[str] = []

        def check(scope: str, r: "ResolvedRule") -> None:
            last = r.add_step_pct * r.add_max_steps
            if r.add_max_steps > 0 and last > r.cut_loss_pct + EPS:
                notes.append(
                    f"{scope}: 마지막 추가 매수(−{last:g}%)가 손절선(−{r.cut_loss_pct:g}%) "
                    "아래라 손절선에 먼저 닿아요"
                )

        check("전역", self.resolve(""))
        if self.crypto != AssetClassRule():
            check("코인", self.resolve("", "crypto"))
        for symbol in sorted(self.targets):
            o = self.targets[symbol]
            if (o.cut_loss_pct, o.add_step_pct, o.add_max_steps) != (None, None, None):
                check(display_symbol(symbol), self.resolve(symbol))
        return tuple(notes)

    @property
    def warnings(self) -> tuple[str, ...]:
        return self.validate_notes()


@dataclass(frozen=True)
class ResolvedRule:
    cut_loss_pct: float
    trailing_lookback_days: int
    trailing_drop_pct: float
    below_ma_days: int
    ma_long: int
    ma_short: int
    add_step_pct: float
    add_max_steps: int
    add_requires_above_ma_short: bool
    target_weight_gap_pt: float
    target_weight_pct: float | None


# --- inputs ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PositionView:
    """One held position as the caller (the service, from the ledger) sees it.

    `weight_pct` is the position's share of the whole its cap is judged on, in percent: the
    holdings plus the written-down cash (`caps.holding_shares`, as in the coach; ISSUE-123).
    `includes_cash` says cash is in it, so the sentence names the whole. `target_share_pct`
    is the share the symbol's own target weight is compared with when that is another one:
    the holdings alone, for recorded cash without a cash target (the rebalance reads the
    same target over the same base); None: `weight_pct`. `add_steps_done` is how
    many buys were added since the current position started (the ledger knows; this module
    does not), so the next step's price is `avg_cost × (1 − step% × (done + 1))`.
    """

    symbol: str
    asset_class: AssetClass
    quantity: float
    avg_cost: float
    price: float
    weight_pct: float
    add_steps_done: int = 0
    # The trade currency ("USD" | "KRW"), so the detail text names prices as the stop line is
    # shown ("$359.98", "52,000,000원"). None keeps a bare number (older callers).
    currency: str | None = None
    includes_cash: bool = False
    target_share_pct: float | None = None


@dataclass(frozen=True)
class LimitState:
    """What the risk layer knows at check time.

    `book` (cash and position values in KRW, the paper account or any account with a cash
    record) lets `risk.check_order` run the very pre-trade check paper trading applies.
    Without it (real holdings have no cash record) only the symbol weight cap and the kill
    switch are checked, and the result carries a note saying so (`cash_recorded`: the user
    did write cash down, so the note points to the before-buy check). A tripped kill switch
    blocks buy-more reviews; stop-loss reviews are still reported because they reduce risk
    and this module never places orders.
    """

    limits: RiskLimits = RiskLimits()
    kill_switch_tripped: bool = False
    kill_switch_reason: str | None = None
    book: Book | None = None
    cash_recorded: bool = False
    # All coins together, percent of the same whole as `PositionView.weight_pct`, and the
    # standard's "코인 전체 최대 비중" (the coach's crypto cap, not a `RiskLimits` field, so paper
    # trading is untouched). None: not known, no coin reason is given.
    crypto_weight_pct: float | None = None
    max_crypto_weight_pct: float | None = None


# --- outputs --------------------------------------------------------------------------


@dataclass(frozen=True)
class RuleTrigger:
    code: str
    label_ko: str
    detail: str
    kind: TriggerKind
    # `below_ma` only: the run of daily closes under the long average so far and the run the
    # rule waits for (both in the symbol's daily-close unit, `day_unit_ko`); None elsewhere.
    run_days: int | None = None
    need_days: int | None = None


@dataclass(frozen=True)
class Levels:
    """Prices at which the rules fire, in the position's currency."""

    cut_price: float  # max(cut_loss_price, trailing_stop_price)
    cut_loss_price: float
    trailing_high: float  # highest high of the lookback window, or the current price if higher
    trailing_stop_price: float
    add_price: float | None  # None once all steps are used
    next_add_step: int | None
    ma_short: float | None  # None when there are fewer bars than the window
    ma_long: float | None
    target_weight_pct: float | None
    # Loss if the stop-loss price is hit from here: (price − cut_price) × quantity, 0 when
    # the stop is already above the price (a review is then already open).
    risk_amount: float = 0.0


@dataclass(frozen=True)
class RuleCheck:
    symbol: str
    status: Status
    triggers: tuple[RuleTrigger, ...]
    levels: Levels
    # Move from the current price to the level, in percent (negative = below the price).
    cut_distance_pct: float
    add_distance_pct: float | None
    # Why a buy would not be allowed now (BLOCK_LABELS keys); checked whatever the status.
    blocked_by: tuple[str, ...]
    # Largest single buy the limits allow, when `LimitState.book` is given.
    add_cap_krw: float | None
    # Date of the last final bar the bar-based conditions were evaluated on.
    as_of: date
    # What the review is, by the fact that fired: 손절선 아래 / 고점에서 내려옴 / 60일 평균
    # 아래 / 더 살지 볼 때 / 그대로 두기. `chip_ko` is the short form for the holdings list
    # (팔지 다시 볼 때 for every sell review).
    label_ko: str = ""
    chip_ko: str = ""
    # `levels.risk_amount` as a share of `equity`, when the caller gave one.
    risk_pct_equity: float | None = None
    # Weight the symbol may still add before its cap, in percentage points (0 when over).
    weight_room_pt: float | None = None
    # Plain-language caveats about what could not be checked.
    notes: tuple[str, ...] = ()
    # How far the weight is above its cap, in percentage points (0 when at or under it), so
    # the screen can tell "over the cap" from "at it" where `weight_room_pt` is clipped at 0.
    # `weight_room_ko` words both, as the weight beside the cap.
    over_cap_pt: float = 0.0
    # The weight against its cap, the verdict of every screen (`caps.limit_status`): "over",
    # "warn" ("가까움", above 90% of the cap) or "ok". Read this, not the two gaps.
    cap_status: LimitStatus = "ok"
    # The one field the chip and the home count read: the price is at or under the one stop
    # line (`levels.cut_price`, whichever basis set it) AND under the average cost (a loss).
    # Then `label_ko` is "손절선 아래". A trailing stop hit while in profit is False
    # ("고점에서 내려옴"), and so is a review by the moving average alone.
    below_stop: bool = False
    # Which basis set `levels.cut_price`: "trailing" when the recent-high stop is higher,
    # else "avg_cost" (a tie too). `STOP_BASIS_LABELS_KO` names it.
    stop_basis: StopBasisName = "avg_cost"


# --- helpers --------------------------------------------------------------------------


def _finite(x: object) -> bool:
    try:
        return math.isfinite(float(x))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def _positive(x: object) -> bool:
    return _finite(x) and float(x) > 0  # type: ignore[arg-type]


def _check_position(p: PositionView) -> None:
    if not _positive(p.quantity):
        raise ValueError(f"{p.symbol}: quantity must be positive (no position to check)")
    if not _positive(p.avg_cost) or not _positive(p.price):
        raise ValueError(f"{p.symbol}: avg_cost and price must be positive numbers")
    if not _finite(p.weight_pct) or p.weight_pct < 0:
        raise ValueError(f"{p.symbol}: weight_pct must be a non-negative number")
    share = p.target_share_pct
    if share is not None and (not _finite(share) or share < 0):
        raise ValueError(f"{p.symbol}: target_share_pct must be a non-negative number")
    if not isinstance(p.add_steps_done, int) or p.add_steps_done < 0:
        raise ValueError(f"{p.symbol}: add_steps_done must be a non-negative integer")


def _prepare_bars(bars: pd.DataFrame | None) -> pd.DataFrame:
    """Final bars sorted by date with a finite close; `high` kept when present."""
    if bars is None or bars.empty:
        return pd.DataFrame({"date": pd.Series(dtype="object"), "close": pd.Series(dtype=float)})
    missing = {"date", "close"} - set(bars.columns)
    if missing:
        raise ValueError(f"bars is missing columns: {sorted(missing)}")
    cols = [c for c in ("date", "close", "high") if c in bars.columns]
    df = bars.loc[:, cols].copy()
    df["close"] = pd.to_numeric(df["close"], errors="coerce").astype(float)
    df = df[np.isfinite(df["close"])]
    if "high" in df.columns:
        df["high"] = pd.to_numeric(df["high"], errors="coerce").astype(float)
    return df.sort_values("date", kind="stable").reset_index(drop=True)


def _to_date(d: object) -> date:
    if isinstance(d, pd.Timestamp | datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return pd.Timestamp(d).date()  # type: ignore[arg-type]


def sma(closes: np.ndarray, window: int) -> float | None:
    """Simple moving average of the last `window` closes; None with fewer bars."""
    if window < 1 or len(closes) < window:
        return None
    return float(np.mean(closes[-window:]))


def bars_below_ma(closes: np.ndarray, window: int) -> int | None:
    """How many of the latest bars, counting back from the last, closed below their own
    `window`-bar SMA until one did not. None when no SMA can be computed."""
    if window < 1 or len(closes) < window:
        return None
    ma = pd.Series(closes).rolling(window).mean().to_numpy()
    count = 0
    for i in range(len(closes) - 1, window - 2, -1):
        if closes[i] < ma[i]:
            count += 1
        else:
            break
    return count


def trailing_high(bars: pd.DataFrame, lookback: int, price: float) -> float:
    """Highest high (close where no high is recorded) of the last `lookback` bars, or the
    current price when that is higher, so the stop rises with a new high."""
    window = bars.tail(lookback)
    if window.empty:
        return price
    highs = window["close"].to_numpy()
    if "high" in window.columns:
        h = window["high"].to_numpy()
        highs = np.where(np.isfinite(h), np.maximum(h, highs), highs)
    return max(float(np.max(highs)), price)


def _pct(num: float, den: float) -> float:
    return (num / den - 1.0) * 100.0


def signed_ko(x: float, digits: int = 1) -> str:
    """A signed number for a sentence, with the minus sign the app writes everywhere ("−",
    U+2212, never the ASCII hyphen): "+3.2", "−12.3", and "0.0" when it rounds to zero (no
    "−0.0")."""
    text = f"{abs(x):.{digits}f}"
    if float(text) == 0.0:
        return text
    return f"+{text}" if x > 0 else f"−{text}"


def _fmt(x: float) -> str:
    """A price for detail text: no currency, no thousands separator, two decimals at most."""
    if x >= 100:
        return f"{x:,.0f}"
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def money_ko(x: float, currency: str | None) -> str:
    """A price in the position's currency, as the stop line is shown: "$359.98" for USD,
    "52,000,000원" for KRW, and the bare `_fmt` number when the currency is not known."""
    if currency == "USD":
        return f"${x:,.2f}"
    if currency == "KRW":
        return f"{x:,.0f}원"
    if currency is None:
        return _fmt(x)
    raise ValueError(f"currency must be USD, KRW or None, not {currency!r}")


# --- the check ------------------------------------------------------------------------


def blocked_reasons(
    position: PositionView, limits: LimitState
) -> tuple[tuple[str, ...], float | None]:
    """Why one buy of `position.symbol` would not pass the limits now, and the largest buy
    allowed (KRW) when a book is known.

    The weight is a reason only when there is no room left under the cap (at it or over it,
    the verdict of `cap_status`), as in the before-buy check (ISSUE-127): a position at 19.3%
    of 20% is inside, so a smaller buy is allowed. With less room than one order of the
    per-order cap, the buy is cut to the room. With a book, `risk.check_order` runs with the
    per-order cap as the requested size and does that cut; its notional is the amount. Without
    a book no amount is given at all (`weight_room_pt` is the room as a share).
    """
    risk = limits.limits
    out: list[str] = []
    if limits.kill_switch_tripped:
        out.append("kill_switch")
    cap_code = "max_index_fund_weight" if position.symbol in INDEX_FUNDS else "max_position_weight"
    cap = risk.symbol_cap(position.symbol)
    if weight_room_pt(position, limits) <= PCT_TOL:
        out.append(cap_code)
    coin_room = crypto_room_pt(limits) if position.asset_class == "crypto" else None
    if coin_room is not None and coin_room <= PCT_TOL:
        # Coins together at or over their cap, the same verdict as the symbol cap's: the
        # before-buy check gives no room either.
        out.append("max_crypto_weight")
        return tuple(out), None
    add_cap: float | None = None
    if limits.book is not None:
        equity = limits.book.equity
        notional = risk.max_order_fraction * equity
        if risk.max_order_krw is not None:
            notional = min(notional, risk.max_order_krw)
        decision = check_order(Order(position.symbol, "buy", notional), limits.book, risk)
        if decision.status == "rejected":
            # `check_order` also lists the limits that only cut the order before another one
            # (no cash) refused it: the weight is a reason only when the book has no room.
            held = limits.book.positions.get(position.symbol, 0.0)
            cut_only = cap * equity - held > MIN_ORDER_SHARE * equity
            out.extend(
                r for r in decision.reasons if r not in out and not (r == cap_code and cut_only)
            )
        else:
            add_cap = decision.notional
            if coin_room is not None:
                # The smaller of the symbol's room and the coins', as the before-buy check.
                add_cap = min(add_cap, coin_room / 100 * equity)
    return tuple(out), add_cap


def crypto_room_pt(limits: LimitState) -> float | None:
    """Percentage points all coins together may still add before the coins' cap (negative
    when over); None when the coins' weight or cap is not known."""
    if limits.crypto_weight_pct is None or limits.max_crypto_weight_pct is None:
        return None
    return limits.max_crypto_weight_pct - limits.crypto_weight_pct


def weight_room_pt(position: PositionView, limits: LimitState) -> float:
    """Percentage points the symbol may still add before its weight cap; 0 when over."""
    cap = limits.limits.symbol_cap(position.symbol) * 100.0
    return max(cap - position.weight_pct, 0.0)


def over_cap_pt(position: PositionView, limits: LimitState) -> float:
    """Percentage points the symbol's weight is above its cap; 0 unless `cap_status` is
    "over" (float noise on the cap is not over it)."""
    if cap_status(position, limits) != "over":
        return 0.0
    return position.weight_pct - limits.limits.symbol_cap(position.symbol) * 100.0


def cap_status(position: PositionView, limits: LimitState) -> LimitStatus:
    """The symbol's weight against its cap: the same verdict as the coach's diagnosis, the
    before-buy check and the learn page (ISSUE-123)."""
    return limit_status(position.weight_pct, limits.limits.symbol_cap(position.symbol) * 100.0)


def weight_cap_texts(weight_pct: float, cap_pct: float, *, over: bool) -> tuple[str, str]:
    """The weight and its cap as the sentences print them (no "%"), so the two read the way
    the verdict says: `over` → the weight reads above the cap, else below it. The weight gets
    one decimal, or two (then three) when one would read level with the cap; the cap is
    printed as set ("20", "12.5")."""
    cap_text = f"{cap_pct:.10g}"
    cap_value = float(cap_text)
    for digits in (1, 2, 3):
        text = f"{weight_pct:.{digits}f}"
        if (float(text) > cap_value) if over else (float(text) < cap_value):
            return text, cap_text
    return f"{weight_pct:.1f}", cap_text


def weight_room_ko(
    weight_room: float | None,
    over_cap: float,
    weight_pct: float | None = None,
    *,
    includes_cash: bool = False,
) -> str | None:
    """The symbol's weight against its cap, two values side by side (ISSUE-100): "지금 비중
    12.5%예요. 최대 비중은 20%예요", "지금 비중 23.0%예요. 최대 비중 20%보다 많아요", or "최대
    비중에 딱 닿아 있어요" (nothing over, and room under 0.05). With cash in the whole
    (`includes_cash`) the sentence names it: "현금까지 넣은 전체의 16.7%예요. 최대 비중은
    20%예요" (ISSUE-123). Any excess is "많아요", as the verdict says. The cap is `weight_pct +
    weight_room − over_cap`. Without `weight_pct` the verdict in words only. None when the
    room is unknown."""
    if weight_room is None:
        return None
    over = over_cap > PCT_TOL
    if not over and weight_room < 0.05:
        return WEIGHT_AT_CAP_CASH_KO if includes_cash else WEIGHT_AT_CAP_KO
    if weight_pct is None:
        return WEIGHT_OVER_BARE_KO if over else WEIGHT_ROOM_BARE_KO
    cap = weight_pct + weight_room - over_cap
    weight, cap_text = weight_cap_texts(weight_pct, cap, over=over)
    if over and not float(weight) > float(cap_text):
        return WEIGHT_OVER_BIT_KO.format(cap=cap_text)
    if includes_cash:
        words = WEIGHT_OVER_CASH_KO if over else WEIGHT_ROOM_CASH_KO
    else:
        words = WEIGHT_OVER_KO if over else WEIGHT_ROOM_KO
    return words.format(weight=weight, cap=cap_text)


def evaluate(
    position: PositionView,
    bars: pd.DataFrame | None,
    settings: RuleSettings,
    limits: LimitState,
    *,
    as_of: date | None = None,
    equity: float | None = None,
) -> RuleCheck:
    """Check one position against the user's rules.

    `bars` are final daily bars (`date`, `close`, optionally `high`), any order; the current
    `position.price` is compared with levels, while "closes below the moving average" uses
    bars only (a live quote is not a close). `as_of` defaults to the last bar's date and is
    required when there are no bars. `equity` (total assets, in the position's currency)
    turns the loss at the stop-loss price into a share of equity and warns past
    `settings.max_risk_pct`.

    Stop-loss (any one → `cut`): price ≤ avg_cost × (1 − cut_loss%); price ≤ trailing high ×
    (1 − trailing_drop%); the last `below_ma_days` bars all closed below their `ma_long` SMA.
    Buy-more (any one, not blocked → `add`): price ≤ avg_cost × (1 − add_step% × (done + 1))
    while steps remain and, if required, price > `ma_short` SMA; or weight ≤ target weight −
    gap (the target rule is a rebalance and ignores the moving average). Otherwise `hold`.
    """
    _check_position(position)
    if equity is not None and not _positive(equity):
        raise ValueError(f"{position.symbol}: equity must be a positive number")
    rule = settings.resolve(position.symbol, position.asset_class)
    frame = _prepare_bars(bars)
    if frame.empty:
        if as_of is None:
            raise ValueError(f"{position.symbol}: no bars and no as_of date")
        when = as_of
    else:
        when = as_of if as_of is not None else _to_date(frame["date"].iloc[-1])
    closes = frame["close"].to_numpy(dtype=float)
    price, cost = float(position.price), float(position.avg_cost)

    # Levels
    ma_short = sma(closes, rule.ma_short)
    ma_long = sma(closes, rule.ma_long)
    high = trailing_high(frame, rule.trailing_lookback_days, price)
    cut_loss_price = cost * (1 - rule.cut_loss_pct / 100)
    trailing_stop_price = high * (1 - rule.trailing_drop_pct / 100)
    cut_price = max(cut_loss_price, trailing_stop_price)
    risk_amount = max(price - cut_price, 0.0) * float(position.quantity)
    next_step: int | None = None
    add_price: float | None = None
    if position.add_steps_done < rule.add_max_steps:
        next_step = position.add_steps_done + 1
        add_price = cost * (1 - rule.add_step_pct / 100 * next_step)
        if add_price <= 0:
            next_step, add_price = None, None

    cut: list[RuleTrigger] = []
    add: list[RuleTrigger] = []
    info: list[RuleTrigger] = []

    # Stop-loss conditions. The screen names one stop line, `cut_price`, so the review
    # follows it: at or under it while in a loss is "손절선 아래" whichever basis set it; the
    # trailing stop hit while in profit is "고점에서 내려옴".
    stop_basis: StopBasisName = "trailing" if trailing_stop_price > cut_loss_price else "avg_cost"
    in_loss = price < cost
    # Prices in the position's currency; daily closes counted in 거래일 (stock) or 일 (coin).
    cur = position.currency
    unit = DAY_UNIT_KO.get(position.asset_class, "거래일")
    below_stop = in_loss and price <= cut_price * (1 + EPS)
    if price <= cut_loss_price * (1 + EPS):
        cut.append(
            RuleTrigger(
                "cut_loss",
                CUT_LOSS_LABEL_KO,
                f"{STOP_BASIS_LABELS_KO['avg_cost']}: 평균단가보다 "
                f"{-_pct(price, cost):.1f}% 아래예요(손절선 −{rule.cut_loss_pct:g}%)",
                "cut",
            )
        )
    if price <= trailing_stop_price * (1 + EPS):
        cut.append(
            RuleTrigger(
                "trailing_stop",
                CUT_LOSS_LABEL_KO if in_loss else TRAILING_LABEL_KO,
                f"{STOP_BASIS_LABELS_KO['trailing']}: 최근 {rule.trailing_lookback_days}{unit} "
                f"중 가장 높았던 값 {money_ko(high, cur)}보다 {-_pct(price, high):.1f}% 내려왔어요"
                f"(손절선 −{rule.trailing_drop_pct:g}%)",
                "cut",
            )
        )
    skipped: list[str] = []
    need = rule.ma_long + rule.below_ma_days - 1
    if len(closes) < need:
        skipped.append(
            f"{rule.ma_long}일 평균 가격 아래 {rule.below_ma_days}{unit} 연속 조건"
            f"({need}일치 시세가 필요한데 {len(closes)}일치만 있음)"
        )
    else:
        below = bars_below_ma(closes, rule.ma_long) or 0
        if below >= rule.below_ma_days:
            cut.append(
                RuleTrigger(
                    "below_ma",
                    BELOW_MA_LABEL_KO.format(ma=rule.ma_long),
                    BELOW_MA_DETAIL_KO.format(
                        ma=rule.ma_long, run=below, need=rule.below_ma_days, unit=unit
                    ),
                    "cut",
                    run_days=below,
                    need_days=rule.below_ma_days,
                )
            )

    # Buy-more conditions (listed only when nothing says cut)
    if not cut:
        if add_price is not None and next_step is not None and price <= add_price * (1 + EPS):
            if not rule.add_requires_above_ma_short:
                add.append(_add_step_trigger(next_step, rule, price, cost, None, cur))
            elif ma_short is None:
                skipped.append(
                    f"{rule.ma_short}일 평균 가격 위 조건"
                    f"(추가 매수 {next_step}번째 가격에는 왔어요)"
                )
            elif price > ma_short:
                add.append(_add_step_trigger(next_step, rule, price, cost, ma_short, cur))
            else:
                info.append(
                    RuleTrigger(
                        "add_below_ma_short",
                        f"추가 매수 가격에 왔지만 {rule.ma_short}일 평균 가격 아래라 기다림",
                        f"추가 매수 {next_step}번째 가격 {money_ko(add_price, cur)} 이하이지만 "
                        f"현재가가 {rule.ma_short}일 평균 가격 {money_ko(ma_short, cur)} 아래예요",
                        "info",
                    )
                )
        target = rule.target_weight_pct
        share, of_whole = position.weight_pct, ""
        if position.target_share_pct is not None:
            share, of_whole = position.target_share_pct, "가진 종목 안에서 "
        elif position.includes_cash:
            of_whole = "현금까지 넣은 전체에서 "
        if target is not None and share <= target - rule.target_weight_gap_pt + EPS:
            add.append(
                RuleTrigger(
                    "below_target",
                    "목표 비중 미달",
                    f"{of_whole}지금 비중 {share:.1f}% · 목표 {target:g}%보다 "
                    f"{rule.target_weight_gap_pt:g}% 이상 적어요",
                    "add",
                )
            )
        # The user's rules can contradict each other (a step below the stop-loss, see
        # `RuleSettings.validate_notes`); the cut would come first. Say so.
        if add_price is not None and add_price <= cut_price * (1 + EPS):
            info.append(
                RuleTrigger(
                    "add_below_cut",
                    "다음 추가 매수 가격이 손절선 아래",
                    f"추가 매수 {next_step}번째 가격 {money_ko(add_price, cur)}이 손절선 "
                    f"{money_ko(cut_price, cur)} 아래라 지금 규칙으로는 손절선에 먼저 닿아요",
                    "info",
                )
            )
    if ma_long is None:
        skipped.insert(
            0,
            f"{rule.ma_long}일 평균 가격({rule.ma_long}일치 시세가 필요한데 "
            f"{len(closes)}일치만 있음)",
        )
    if skipped:
        info.append(
            RuleTrigger(
                "insufficient_history",
                "이력 부족",
                "마감된 일별 시세가 부족해 건너뜀: " + "; ".join(skipped),
                "info",
            )
        )

    # Risk at the stop as a share of equity
    risk_pct: float | None = None
    if equity is not None:
        risk_pct = risk_amount / float(equity) * 100.0
        if risk_pct > settings.max_risk_pct + EPS:
            info.append(
                RuleTrigger(
                    "risk_over_limit",
                    "손절선 손실이 한도 넘음",
                    # A share of the holdings alone: with written-down cash "전체" elsewhere
                    # on this card has that cash in it (ISSUE-125).
                    "손절선에 닿으면 잃는 돈이 "
                    f"{'현금을 뺀 가진 종목' if position.includes_cash else '전체'}의 "
                    f"{risk_pct:.1f}%로 한도 {settings.max_risk_pct:g}%를 넘어요",
                    "info",
                )
            )

    blocked, add_cap = blocked_reasons(position, limits)
    notes: list[str] = []
    if limits.book is None:
        notes.append(CASH_ELSEWHERE_NOTE_KO if limits.cash_recorded else NO_CASH_NOTE_KO)

    if cut:
        status: Status = "cut"
        chip = SELL_CHIP_KO
        fired = {t.code for t in cut}
        if below_stop:
            label = CUT_LOSS_LABEL_KO
        elif "trailing_stop" in fired:
            label = TRAILING_LABEL_KO
        else:
            label = BELOW_MA_LABEL_KO.format(ma=rule.ma_long)
    elif add and not blocked:
        status, label, chip = "add", ADD_LABEL_KO, ADD_LABEL_KO
    else:
        status, label, chip = "hold", HOLD_LABEL_KO, HOLD_LABEL_KO

    return RuleCheck(
        symbol=position.symbol,
        status=status,
        triggers=tuple(cut + add + info),
        levels=Levels(
            cut_price=cut_price,
            cut_loss_price=cut_loss_price,
            trailing_high=high,
            trailing_stop_price=trailing_stop_price,
            add_price=add_price,
            next_add_step=next_step,
            ma_short=ma_short,
            ma_long=ma_long,
            target_weight_pct=rule.target_weight_pct,
            risk_amount=risk_amount,
        ),
        cut_distance_pct=_pct(cut_price, price),
        add_distance_pct=_pct(add_price, price) if add_price is not None else None,
        blocked_by=blocked,
        add_cap_krw=add_cap,
        as_of=when,
        label_ko=label,
        chip_ko=chip,
        risk_pct_equity=risk_pct,
        weight_room_pt=weight_room_pt(position, limits),
        notes=tuple(notes),
        over_cap_pt=over_cap_pt(position, limits),
        cap_status=cap_status(position, limits),
        below_stop=below_stop,
        stop_basis=stop_basis,
    )


def _add_step_trigger(
    step: int,
    rule: ResolvedRule,
    price: float,
    cost: float,
    ma_short: float | None,
    currency: str | None = None,
) -> RuleTrigger:
    detail = f"평균단가 대비 {signed_ko(_pct(price, cost))}% (기준 −{rule.add_step_pct * step:g}%)"
    if ma_short is not None:
        detail += f", {rule.ma_short}일 평균 가격 {money_ko(ma_short, currency)} 위"
    return RuleTrigger("add_step", f"추가 매수 {step}번째 가격에 왔어요", detail, "add")


# --- forecast range as a reference ---------------------------------------------------


def prob_below(level: float, base_price: float, p10: float, p50: float, p90: float) -> float | None:
    """Approximate probability that the horizon's close ends below `level`, from the three
    forecast quantiles as prices (`services/forecasts.py` reports p10/p50/p90 this way).

    The quantiles become log returns against `base_price` and the CDF is interpolated
    linearly between them at 0.1, 0.5 and 0.9. Beyond q10 or q90 the neighbouring segment's
    slope is extended, and the result is clipped to [PROB_FLOOR, PROB_CEIL]. This is an
    approximation of a distribution known at three points only. The forecaster's range is
    calibrated but its direction has no verified edge (D-018, D-026), so the number is a
    reference for the UI, never a signal, and it is about the close at the end of the
    horizon: the level is touched on the way more often (PROB_CAVEAT_KO). Use
    `prob_below_label` for display; it shows intervals in words, never a number. None
    if an input is not a positive finite number or the quantiles are out of order.
    """
    values = (level, base_price, p10, p50, p90)
    if not all(_positive(v) for v in values):
        return None
    level, base_price, p10, p50, p90 = (float(v) for v in values)
    if not p10 <= p50 <= p90:
        return None
    x = math.log(level / base_price)
    q10, q50, q90 = (math.log(p / base_price) for p in (p10, p50, p90))
    if x <= q50:
        lo, hi, p_lo, p_hi = q10, q50, 0.1, 0.5
    else:
        lo, hi, p_lo, p_hi = q50, q90, 0.5, 0.9
    if hi - lo <= 0:  # two equal quantiles: a step at the shared value
        return _clip_prob(p_lo if x < hi else p_hi)
    return _clip_prob(p_lo + (p_hi - p_lo) * (x - lo) / (hi - lo))


def _clip_prob(p: float) -> float:
    return min(max(p, PROB_FLOOR), PROB_CEIL)


def prob_bucket_ko(
    level: float, base_price: float, p10: float, p50: float, p90: float
) -> str | None:
    """`prob_below` as an interval in everyday words, never a bare number (CLAUDE.md: the
    stop probability is shown as a range with `PROB_CAVEAT_KO`). Inside the forecast range
    (p10 ≤ level ≤ p90): "낮은 편(10번 중 1~3번)" below 0.3, "중간(10번 중 3~6번)" below
    0.6, "높은 편(10번 중 6~9번)" from 0.6. Outside it, where the value is an extrapolation:
    "아주 낮은 편(10번 중 1번 미만)" / "아주 높은 편(10번 중 9번 넘게)". None when
    `prob_below` is None."""
    p = prob_below(level, base_price, p10, p50, p90)
    if p is None:
        return None
    if level < p10:
        return PROB_BELOW_RANGE_KO
    if level > p90:
        return PROB_ABOVE_RANGE_KO
    for upper, words in PROB_BUCKETS_KO[:-1]:
        if p < upper:
            return words
    return PROB_BUCKETS_KO[-1][1]


def prob_below_label(
    level: float,
    base_price: float,
    p10: float,
    p50: float,
    p90: float,
    *,
    horizon_ko: str = "1개월 뒤",
    level_ko: str = "손절선",
) -> str | None:
    """The visible sentence for `prob_below`: "1개월 뒤 손절선 아래로 끝날 가능성: 높은
    편(10번 중 6~9번)" (`prob_bucket_ko`). Show PROB_CAVEAT_KO next to it. The default
    horizon is the service's reference horizon (1m). None when `prob_below` is None."""
    bucket = prob_bucket_ko(level, base_price, p10, p50, p90)
    if bucket is None:
        return None
    return PROB_SENTENCE_KO.format(horizon=horizon_ko, level=level_ko, bucket=bucket)
