"""The portfolio coach over HTTP (DECISIONS.md D-033): the user's investment policy and the
checks built on it.

The coach checks the portfolio against the policy the user wrote down. It is not a forecast,
not a stock pick and not investment advice, and nothing here places an order. Past-data
figures (volatility, drawdown, correlation, beta) carry their window; the UI adds "past
results do not guarantee the future". Numbers may arrive as strings and are parsed as exact
decimals. Range constraints live here; the cross-field rules (asset-class targets sum to 100,
crypto target within its cap, goal date in the future) live in `services/coach.py`, which
answers 422 naming the problem.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import Num

# --- policy ---------------------------------------------------------------------------------


class PolicyFieldsIn(BaseModel):
    # The goal is optional; the required annual return needs both amount and date.
    goal_krw: Decimal | None = Field(None, ge=0)
    goal_date: date | None = None
    monthly_contribution_krw: Decimal = Field(ge=0)
    # The deepest loss the user says they can sit through, in percent of equity.
    drawdown_tolerance_pct: Decimal = Field(gt=0, lt=100)
    max_position_weight_pct: Decimal = Field(gt=0, le=100)
    # All coins together, in percent of equity.
    max_crypto_weight_pct: Decimal = Field(ge=0, le=100)
    # Loss if every stop-loss were hit at once, as a share of equity in percent.
    max_total_risk_pct: Decimal = Field(gt=0, lt=100)
    # Drift from a target weight the rebalancing plan leaves alone, in percentage points.
    rebalance_band_pt: Decimal = Field(ge=0, lt=100)
    # Asset-class targets; together exactly 100.
    target_stock_pct: Decimal = Field(ge=0, le=100)
    target_crypto_pct: Decimal = Field(ge=0, le=100)
    target_cash_pct: Decimal = Field(ge=0, le=100)


class CashIn(BaseModel):
    """Cash the app cannot see, typed in by the user with the date it was true."""

    krw: Decimal = Field(ge=0)
    usd: Decimal = Field(ge=0)
    as_of: date


class PolicyIn(BaseModel):
    policy: PolicyFieldsIn
    # None clears the stored cash record: the form sends exactly what it shows.
    cash: CashIn | None = None


class PolicyFieldsOut(BaseModel):
    goal_krw: Num | None
    goal_date: date | None
    monthly_contribution_krw: Num
    drawdown_tolerance_pct: Num
    max_position_weight_pct: Num
    max_crypto_weight_pct: Num
    max_total_risk_pct: Num
    rebalance_band_pt: Num
    target_stock_pct: Num
    target_crypto_pct: Num
    target_cash_pct: Num


class CashOut(BaseModel):
    krw: Num
    usd: Num
    as_of: date


class PolicyOut(BaseModel):
    policy: PolicyFieldsOut
    # None while the user has not entered cash.
    cash: CashOut | None
    # Derived from the AM_RISK_* / AM_RULES_* settings, for the reset button.
    defaults: PolicyFieldsOut
    # Legal but noteworthy choices (a tolerance looser than the project limit, a goal
    # without a date, a cash target without a cash record), as text for the screen.
    warnings: list[str]
    # None while no row is stored (the defaults apply).
    updated_at: datetime | None
    # The cash record's date is more than CASH_STALE_DAYS old.
    cash_stale: bool
    # False while no row is stored: the screen shows the defaults and says so.
    policy_set: bool
    # The stored row could not be read (not JSON, not an object, or values the engine refuses):
    # `policy` holds the defaults (and `cash` is None for an unreadable cash record) so the form
    # can be drawn and saving it replaces the row (ISSUE-092). `stored_invalid_ko` says so in
    # one plain sentence; None while the row is readable.
    stored_invalid: bool = False
    stored_invalid_ko: str | None = None


# --- diagnosis ---------------------------------------------------------------------------------


class WeightOut(BaseModel):
    symbol: str
    asset_class: str
    currency: str
    value_krw: float
    # Share of equity (cash included when a cash record exists) and of the invested amount.
    weight_pct: float
    invested_weight_pct: float
    # The user's per-symbol target from the rule settings, when set.
    target_pct: float | None
    # The symbol's cap under the policy (index funds keep their own cap, D-025).
    cap_pct: float


class ConcentrationOut(BaseModel):
    """Invested-basis concentration; `effective_n` = 1/HHI, how many equal holdings this is."""

    count: int
    top1_symbol: str | None
    top1_pct: float
    top3_pct: float
    hhi: float
    effective_n: float


class ExposureOut(BaseModel):
    equity_krw: float
    invested_krw: float
    stock_pct: float
    crypto_pct: float
    # None without a cash record; then every share is of the invested amount.
    cash_pct: float | None
    # USD-denominated holdings: currency risk sits inside the KRW figures, so it is shown.
    usd_pct: float


class ExcludedOut(BaseModel):
    symbol: str
    bars: int


class RiskContributionOut(BaseModel):
    """One holding's part in the swing of the mix over a past window (D-039)."""

    symbol: str
    # The weight the calculation used, in percent of the diagnosis base (equity with cash
    # when cash is recorded).
    weight_pct: float
    # The same weight among the included holdings only (sums to 100), so it can be read
    # beside `contribution_pct`, which is a share of the swing and also sums to 100.
    invested_weight_pct: float
    # The symbol's own annualised volatility over the window's common rows.
    standalone_vol_pct: float
    # Share of the portfolio variance. The shares add up to 100; one can be negative (a
    # holding that moved against the rest).
    contribution_pct: float
    # The same split in volatility points, adding up to the window's `annual_vol_pct`.
    vol_contribution_pct: float


class RiskContributionsOut(BaseModel):
    """Which holdings made the swing of one window. Same rows, weights and covariance as the
    window itself, so `annual_vol_pct` equals the window's. `items` are sorted by
    `contribution_pct`, largest first; an excluded symbol has no item."""

    usable: bool
    reason: str | None
    rows: int
    start: date | None
    end: date | None
    annual_vol_pct: float
    coverage_pct: float
    items: list[RiskContributionOut]
    excluded: list[ExcludedOut]


class RiskWindowOut(BaseModel):
    """Volatility and fixed-weight drawdown of today's mix over one past window. Not a
    forecast: the window and `usable` say what the number rests on."""

    name: str
    grid: str
    periods_per_year: int
    rows: int
    start: date | None
    end: date | None
    annual_vol_pct: float
    # One standard deviation of a year's move in won, on the same base as the weights.
    swing_1sigma_krw: float
    max_drawdown_pct: float
    drawdown_peak: date | None
    drawdown_trough: date | None
    coverage_pct: float
    included: list[str]
    excluded: list[ExcludedOut]
    method: str
    usable: bool
    reason: str | None
    # True when the window's first bar was the peak the drawdown fell from (then
    # `drawdown_peak` is None and the UI says "from the start of the window").
    peak_at_window_start: bool
    # Each holding's share of this window's swing (D-039).
    contributions: RiskContributionsOut


class ActualRiskOut(BaseModel):
    """The real value curve with deposits taken out (time-weighted index). Information only;
    it never trips the kill switch (D-027)."""

    since: date
    points: int
    twr_max_drawdown_pct: float
    current_drawdown_pct: float
    daily_loss_breaches_1y: int
    drawdown_breaches_1y: int
    limit_drawdown_pct: float
    limit_daily_loss_pct: float


class RiskOut(BaseModel):
    windows: list[RiskWindowOut]
    actual: ActualRiskOut | None
    actual_error: str | None


class CorrelationOut(BaseModel):
    symbols: list[str]
    matrix: list[list[float]]
    method: str
    rows: int
    excluded: list[str]


class BetaOut(BaseModel):
    """Slope of the symbol's returns on its benchmark's, both in the trade currency."""

    symbol: str
    benchmark: str
    window: str
    beta: float | None
    r2: float | None
    rows: int
    reason: str | None


class ViolationOut(BaseModel):
    code: str
    severity: str  # warn | info
    label_ko: str
    detail: str
    value: float | None
    limit: float | None
    subject: str | None


class DiagnosisOut(BaseModel):
    as_of: date
    # True with no open position: nothing to check.
    empty: bool
    policy_set: bool
    policy: PolicyFieldsOut
    equity_krw: float
    invested_krw: float
    cash_krw: float | None
    cash_as_of: date | None
    cash_stale: bool
    usd_krw: float
    weights: list[WeightOut]
    concentration: ConcentrationOut | None
    exposure: ExposureOut | None
    risk: RiskOut
    correlation: CorrelationOut | None
    betas: list[BetaOut]
    # Loss if every stop-loss were hit, as a share of equity (from the rule checks).
    total_risk_pct_equity: float | None
    # Holdings that total leaves out, already under their stop lines (ISSUE-114).
    total_risk_left_out: int = 0
    violations: list[ViolationOut]
    # Arithmetic, not a forecast: the constant return that reaches the goal in time.
    required_annual_return_pct: float | None
    goal_years: float | None
    caveats: list[str]
    checked_at: datetime


# --- rebalancing --------------------------------------------------------------------------------


class TargetOut(BaseModel):
    symbol: str
    asset_class: str
    current_pct: float
    target_pct: float
    drift_pt: float
    # symbol | remainder | scaled | class_zero (strategy/coach.TargetPlan)
    source: str
    capped: bool


class RebalanceOrderOut(BaseModel):
    """One change the policy implies, checked against the limits. Never placed."""

    symbol: str
    side: str  # buy | sell
    requested_krw: float
    allowed_krw: float
    status: str  # accepted | clipped | rejected
    reasons: list[str]
    labels: list[str]
    # One short sentence to print under the row, or None: the sell only brings the symbol (or
    # coins as a whole) down to the cap (ISSUE-126), or sells it in full for a target of 0% (its
    # own, or its class's), or the increase is of a symbol under its stop line (ISSUE-132).
    note_ko: str | None = None
    approx_qty: float | None
    price: float
    currency: str
    price_krw: float
    # Reference only, sells: allowed × (1 − cost_basis / value). Fees and taxes left out.
    realized_pnl_krw_if_sold: float | None


class AfterWeightOut(BaseModel):
    symbol: str
    weight_pct: float


class AfterOut(BaseModel):
    weights: list[AfterWeightOut]
    cash_krw: float
    cash_pct: float | None


class RebalanceOut(BaseModel):
    empty: bool
    equity_krw: float
    cash_known: bool
    band_pt: float
    # Over the classes held (D-042 4): a stock or crypto class nobody holds is null and its
    # target is shared out over the held ones. Cash is null when it is not recorded or the
    # policy's cash target is 0 ("no cash target set", ISSUE-109); the others are then
    # percent of the invested money, else of invested + cash.
    class_targets: dict[str, float | None]
    # Recorded cash is left where it is (no cash target set): buys are paid from sells alone
    # (reason code "cash_kept") and `notes` says so. `targets[].current_pct`/`target_pct` are
    # still percent of everything, cash included (the base of the caps).
    cash_kept: bool = False
    # What a held class cannot place (all its holdings carry an explicit target of 0); stays
    # cash. No longer the target of a class nobody holds (that one is shared out instead).
    unallocated_pct: float
    targets: list[TargetOut]
    orders: list[RebalanceOrderOut]
    after: AfterOut | None
    notes: list[str]
    headline_ko: str
    disclaimer_ko: str


# --- habits in the trade log ---------------------------------------------------------------------


class FlagOut(BaseModel):
    code: str
    label_ko: str
    trade_id: int
    symbol: str
    date: date
    detail: str
    value: float | None


class PatternOut(BaseModel):
    code: str
    label_ko: str
    count: int
    detail: str
    trades: list[FlagOut]
    # For `overtrading`: the months flagged ("YYYY-MM").
    months: list[str]


class MonthCountOut(BaseModel):
    month: str
    buys: int
    sells: int
    total: int


class LagFlagOut(BaseModel):
    symbol: str
    # In the trade currency (USD, or Upbit won for KRW coins).
    currency: str
    cut_price: float
    days: int
    since: date
    last_close: float
    # True when every loaded bar was already at or below the stop: `since` is then the first
    # bar loaded, not the day the price crossed, and `days` is a lower bound (N-COACH-6).
    since_window_start: bool = False
    # The unit `days` counts in: "거래일" for a stock, "일" for a coin (it trades every day),
    # by asset class (`strategy/coach.day_unit_ko`, ISSUE-075).
    day_unit_ko: str = "거래일"


class PatternsOut(BaseModel):
    empty: bool
    window_start: date
    window_end: date
    trades_considered: int
    trades_without_bars: int
    # Of the trades in the window, how many carry a roughly picked date ("매수일 추정");
    # those are left out of date-based checks and are part of `trades_without_bars`.
    trades_date_estimated: int
    patterns: list[PatternOut]
    monthly: list[MonthCountOut]
    rule_lag: list[LagFlagOut]
    caveats: list[str]


# --- monthly review ------------------------------------------------------------------------------


class ReviewBenchmarkOut(BaseModel):
    """The same cash flows replayed into a benchmark over the month; `excess_krw` is my
    change minus its change (both include the same deposits, so they cancel)."""

    symbol: str
    name_ko: str
    start_value_krw: float
    end_value_krw: float
    change_krw: float
    excess_krw: float


class TradeCountOut(BaseModel):
    buys: int
    sells: int


class ReviewOut(BaseModel):
    empty: bool
    month: str
    start: date
    end: date
    start_point: date | None
    end_point: date | None
    start_value_krw: float
    end_value_krw: float
    change_krw: float
    # Net cash put in over the month (buys − sells, in won); change − contributions is the
    # market result.
    contributions_krw: float
    market_pnl_krw: float
    realized_pnl_krw: float
    dividends_krw: float
    benchmarks: list[ReviewBenchmarkOut]
    trades: TradeCountOut
    flagged_trades: list[FlagOut]
    # False when the month starts before the habit window (today − 1 year): the flags were not
    # counted and `flagged_trades` is empty, with a caveat saying so (N-COACH-2).
    flags_counted: bool
    # Trades up to the month's end whose unit price fails the 20x rule against the close of
    # their day; above 0 the deposit/market split is distorted and the first caveat says so.
    suspicious_trades: int
    # Warnings from the weight- and exposure-based checks alone (no bars), so it can differ
    # from the diagnosis count; the UI labels it as such (N-COACH-5).
    violations_now: int
    months_available: list[str]
    caveats: list[str]


# --- before a buy ("사기 전 확인", D-039) -------------------------------------------------

# ok = inside the policy, warn = inside but close to the limit, over = outside the policy,
# unknown = an input is missing so nothing was compared (never folded into ok).
CheckStatus = Literal["ok", "warn", "over", "unknown"]
CheckEffect = Literal["worse", "same", "better", "unknown"]


class PretradeItemOut(BaseModel):
    """One line of the check. `value` and `limit` share a unit: percent for the caps, class
    weights and the stop-line risk; won for `cash` (value = the buy, limit = the cash)."""

    code: str  # position_cap | crypto_cap | class_drift | total_risk | below_stop | cash
    # `below_stop` appears only when the held symbol is already under its stop line before the
    # buy: status "over" before and after (ISSUE-097), value and limit null, `detail_ko` the
    # whole sentence (with won prices). `total_risk` is never "ok" while a held symbol is under
    # its stop line: "unknown" (value null) unless the rest alone is over the limit.
    # The symbol of `position_cap` and `below_stop`, the asset class of `class_drift`; rows
    # are keyed by code + subject because `class_drift` appears once per class.
    subject: str | None
    status: CheckStatus
    status_label_ko: str
    label_ko: str
    detail_ko: str
    value: float | None
    limit: float | None
    # `status` is the state after the buy. These say what the buy itself did: the state of
    # the same check before it, and whether the buy moved the figure away from its limit or
    # target ("worse"), towards it ("better") or not at all.
    status_before: CheckStatus
    effect: CheckEffect
    effect_label_ko: str
    # Outside the policy before the buy and still after it, and known not to be made worse by
    # the buy: one of the lines `PretradeOut.already_outside` counts. False when `effect` is
    # "unknown" (ISSUE-128): such a line belongs with what could not be checked.
    already_outside: bool


class ClassAfterOut(BaseModel):
    """One asset class before and after the buy against its target. The cash row is all
    None while cash is not compared: not recorded, or the policy's cash target is 0 ("no cash
    target set", ISSUE-109). The stock and crypto rows are then percent of the invested
    money, else of invested + cash."""

    asset_class: str
    label_ko: str
    before_pct: float | None
    after_pct: float | None
    target_pct: float | None
    drift_pt: float | None
    within_band: bool | None
    # The target today's book is judged against (the classes held before the buy; null for a
    # class the buy adds). `target_pct` is the one after the buy (D-042 4).
    target_before_pct: float | None = None


class PretradeCountsOut(BaseModel):
    over: int
    warn: int
    unknown: int
    ok: int


class PresetOut(BaseModel):
    """One "내 기준" choice: its name, a plain blurb, its two main numbers in won (and the
    coin line), the numbers themselves, and what to know before choosing it."""

    name: Literal["careful", "normal", "bold"]
    label_ko: str
    blurb_ko: str
    summary_ko: str
    crypto_summary_ko: str
    max_position_weight_pct: float
    # The stop line is the higher of two: this far under the average cost, or this far under
    # the recent high (ISSUE-121). The coin pair falls back to the stock's.
    cut_loss_pct: float
    trailing_drop_pct: float
    max_crypto_weight_pct: float
    crypto_cut_loss_pct: float
    crypto_trailing_drop_pct: float
    drawdown_tolerance_pct: float
    notes_ko: list[str]


class PresetsOut(BaseModel):
    # The preset the stored policy and rules match; None when a number was changed by hand.
    current: Literal["careful", "normal", "bold"] | None
    default: Literal["careful", "normal", "bold"]
    policy_set: bool
    # A policy or rule settings row exists: the user chose a standard. False: the numbers are
    # the app's defaults ("기본 기준(보통)"), never "내가 정한 기준".
    saved: bool
    presets: list[PresetOut]
    # What "견딜 수 있는 하락" means, one plain sentence (`DRAWDOWN_TOLERANCE_EXPLAIN_KO`), so
    # the "내 기준" screen and the policy form say the same thing.
    drawdown_tolerance_explain_ko: str
    # The stored policy could not be read: `current` is None and the three choices are drawn so
    # choosing one replaces the row (ISSUE-092). The sentence is None while the row is readable.
    stored_invalid: bool = False
    stored_invalid_ko: str | None = None
    # The stored cash record could not be read (ISSUE-092). Choosing a preset keeps the cash
    # column, so this stays true until the "세부 조정" cash form is saved; the sentence says so.
    stored_cash_invalid: bool = False
    stored_cash_invalid_ko: str | None = None


class PresetIn(BaseModel):
    name: Literal["careful", "normal", "bold"]


class PriceFactsOut(BaseModel):
    """The before-buy "이 종목의 지난 가격": facts about the symbol's past closes in won
    for this amount (the recent change, how far below its 1-year high, the deepest fall
    in the year and what this amount would have become at it). The sentences are the
    engine's and are shown as given. `usable=false` with `reason_ko` when there are too
    few closes or none could be loaded."""

    usable: bool
    reason_ko: str | None
    as_of: date | None
    # How many daily closes back the recent change looks (the same count as the habit check).
    change_rows: int
    # The recent change is past the run-up line ("급등 뒤 매수" in the habit check).
    chasing: bool
    sentences_ko: list[str]
    caveats_ko: list[str]


class PretradeOut(BaseModel):
    """What changes against the user's own policy if this amount goes into this symbol at
    today's price. Arithmetic on the policy and today's values: not a forecast, not advice,
    nothing is placed or stored."""

    as_of: date
    symbol: str
    asset_class: str
    currency: str
    buy_krw: float
    # Today's price in the trade currency (USD, or Upbit won for coins bought in won) and
    # in won; `approx_qty` = buy ÷ won price, fees left out.
    price: float
    price_krw: float
    approx_qty: float
    usd_krw: float
    is_new_symbol: bool
    holdings_after: int
    policy_set: bool
    cash_known: bool
    cash_as_of: date | None
    cash_stale: bool
    equity_before_krw: float
    equity_after_krw: float
    invested_before_krw: float
    invested_after_krw: float
    # The part of the buy not paid from recorded cash (all of it when cash is unknown).
    new_money_krw: float
    buy_pct_equity: float
    weight_before_pct: float
    weight_after_pct: float
    cap_pct: float
    # Largest buy, from today's state, that takes no weight check over (ISSUE-112): the symbol
    # cap, the crypto cap (a coin) and every class's allowed range, whichever comes first
    # (`room_limit`); and what is left of it after this buy. A negative `room_after_krw` is
    # how much this buy exceeds that largest buy; it is NOT the won above the cap after the
    # buy (new money grows the equity too). The `position_cap` line's `detail_ko` says it in
    # words. None: the cap is 100% and never binds, or the room is withheld (`room_withheld`).
    room_krw: float | None
    room_after_krw: float | None
    # Why the room is not given although the cap would bind (ISSUE-097): "below_stop" (the
    # symbol is already under its stop line), "rebalance_reduce" (the rebalance of the same
    # standard reduces it), "class_over" (its asset class is above its target, outside the
    # band), "crypto_over_cap" (a coin, with coins as a whole over their cap), "cash_under"
    # (a cash target is set and cash is already under its range). The screen shows
    # `room_withheld_ko` (one sentence) where it would show the room. None otherwise.
    room_withheld: (
        Literal["below_stop", "rebalance_reduce", "class_over", "crypto_over_cap", "cash_under"]
        | None
    )
    room_withheld_ko: str | None
    # Which check the room runs into first, and the sentence to print beside the room
    # ("코인 전체 최대 비중에 먼저 닿는 금액이에요"). None when no room is given.
    room_limit: Literal["position_cap", "crypto_cap", "class_range"] | None = None
    room_limit_ko: str | None = None
    # Held symbols the stop-line total after the buy leaves out, already under their stop
    # lines (ISSUE-114): say so beside that total.
    total_risk_left_out: int = 0
    crypto_before_pct: float
    crypto_after_pct: float
    crypto_cap_pct: float
    crypto_room_krw: float | None
    crypto_room_after_krw: float | None
    usd_before_pct: float
    usd_after_pct: float
    classes: list[ClassAfterOut]
    band_pt: float
    # The symbol's resolved stop distance from the rule settings, and what this buy adds to
    # the loss if every stop line were reached. None when it cannot be shown as a number: a
    # held symbol without its stop line from the rule check, or one already under its stop.
    cut_loss_pct: float
    buy_risk_krw: float | None
    # How `buy_risk_krw` was found: "new_lot" (a symbol not held: buy × cut%, an upper
    # bound), "rule_check" (a held symbol: its stop line moved with the post-buy average
    # cost), "no_stop_basis" (held, but the rule check gave no stop line for it).
    buy_risk_basis: Literal["new_lot", "rule_check", "no_stop_basis"]
    # A held symbol whose price is already at or under its stop line before the buy.
    below_stop_before: bool
    # The held symbol's stop line before and after the buy, in its trade currency.
    stop_price_before: float | None
    stop_price_after: float | None
    # Loss if every stop-loss fired, as a share of the holdings' value (the rule check's
    # base); None when the current figure could not be computed.
    total_risk_before_pct: float | None
    total_risk_after_pct: float | None
    total_risk_cap_pct: float
    cash_before_krw: float | None
    cash_after_krw: float | None
    cash_shortfall_krw: float | None
    checks: list[PretradeItemOut]
    # The worst of `checks` (over > warn > unknown > ok) and how many lines have each. A
    # line the buy does not touch but that is already outside makes this "over" for any
    # amount, so the screen leads with the next two instead.
    status: CheckStatus
    status_label_ko: str
    counts: PretradeCountsOut
    # The worst status among the lines this buy makes worse ("ok" when it worsens nothing
    # that ends near or outside the policy), and how many lines were outside before the buy
    # and still are without the buy making them worse.
    status_from_buy: CheckStatus
    status_from_buy_label_ko: str
    already_outside: int
    headline_ko: str
    caveats: list[str]
    # The caveats that belong to one line, keyed by that line's `code` ("cash": the cash
    # record is old; "total_risk": the rule check skipped symbols). Each is also in
    # `caveats`; the screen prints it beside its line and not again in the small print.
    line_notes_ko: dict[str, list[str]]
    price_facts: PriceFactsOut
    disclaimer_ko: str
    checked_at: datetime


# --- what-if weights ("비중을 바꿔 보면", D-039) ------------------------------------------


class WhatIfSideOut(BaseModel):
    """One mix through one past window: how much it moved, never what it earned."""

    annual_vol_pct: float
    swing_1sigma_krw: float
    max_drawdown_pct: float
    drawdown_peak: date | None
    drawdown_trough: date | None
    peak_at_window_start: bool
    rows: int
    start: date | None
    end: date | None
    coverage_pct: float
    excluded: list[ExcludedOut]
    usable: bool
    reason: str | None


class WhatIfWindowOut(BaseModel):
    name: str
    current: WhatIfSideOut
    what_if: WhatIfSideOut


class WhatIfWeightOut(BaseModel):
    symbol: str
    current_pct: float
    what_if_pct: float


class WhatIfOut(BaseModel):
    """Today's weights and the weights the user typed in, side by side over the diagnosis
    windows. Only volatility and the fixed-weight drawdown: no return figure anywhere
    (D-039 §4). Held symbols only; whatever the weights leave under 100 is cash."""

    as_of: date
    # The base of both sides: equity with cash when cash is recorded, else the invested
    # amount (the same base as the diagnosis).
    equity_krw: float
    cash_known: bool
    weights: list[WhatIfWeightOut]
    invested_pct: float
    cash_pct: float
    current_invested_pct: float
    current_cash_pct: float
    windows: list[WhatIfWindowOut]
    caveats: list[str]
    disclaimer_ko: str
