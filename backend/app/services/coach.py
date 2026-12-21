"""The portfolio coach: the user's investment policy and the checks built on it
(DECISIONS.md D-033).

The coach is not a strategy, not a forecast and not advice. It stores the targets and limits
the user chose and compares the holdings with them: weights and exposure, how much today's
mix moved over past windows, the orders a rebalance to the targets would mean (sizes and what
blocks them, never placed), habits in the trade log and a monthly review. Nothing here places
an order and `AM_LIVE_TRADING` is never changed. The arithmetic lives in the pure module
`app/strategy/coach.py`; this service feeds it from the ledger, the price cache and the rule
checks, and never replaces missing data with a proxy (symbols without bars are reported).

Amounts and percentages of the policy are stored as strings and round-trip as exact decimals,
like the ledger. Validation goes through the engine's `Policy` / `CashRecord` dataclasses;
their ValueError becomes a 422.
"""

import logging
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

import pandas as pd
from sqlalchemy import Text, insert, select, type_coerce, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.data.assets import (
    FX_USDKRW,
    UnsupportedSymbolError,
    asset_type_of,
    base_symbol,
    resolve_symbol,
)
from app.data.provider import MarketDataError
from app.db.models import (
    AssetType,
    CorporateAction,
    Currency,
    PolicySettingsRow,
    RuleSettingsRow,
    Side,
    Transaction,
)
from app.forecast.panel import AssetClass
from app.services.benchmarks import BenchmarkService, cash_flows
from app.services.corporate_actions import confirmed_events, split_events
from app.services.errors import DomainError, NotFoundError
from app.services.ledger import ZERO, Position, build_positions, ordered, timeline, trade_fx
from app.services.limits import decode_json_object, parse_cash
from app.services.market_data import MarketDataService, SymbolNotFoundError
from app.services.portfolio import Holding, PortfolioService, quote_symbol
from app.services.rules import RuleService, _global_dict
from app.services.transactions import IMPORT_NOTE_ESTIMATED, IMPORT_NOTES
from app.strategy import coach as engine
from app.strategy.coach import CashRecord, HoldingView, Policy, RiskWindow, TradeView
from app.strategy.execution import KillSwitch
from app.strategy.risk import Book, RiskLimits, kill_switch_triggers, max_drawdown
from app.strategy.rules import BLOCK_LABELS, RuleSettings

# A hand-entered cash balance older than this is flagged (D-033 §5).
log = logging.getLogger(__name__)

CASH_STALE_DAYS = 30
SUM_TOLERANCE = Decimal("0.000001")
HUNDRED = Decimal("100")

POLICY_DECIMAL_KEYS = (
    "monthly_contribution_krw",
    "drawdown_tolerance_pct",
    "max_position_weight_pct",
    "max_crypto_weight_pct",
    "max_total_risk_pct",
    "rebalance_band_pt",
    "target_stock_pct",
    "target_crypto_pct",
    "target_cash_pct",
)
POLICY_KEYS = ("goal_krw", "goal_date", *POLICY_DECIMAL_KEYS)
CASH_KEYS = ("krw", "usd", "as_of")

# Past windows the risk figures are computed over, and the margin of bars loaded before them
# so the first return of the window exists.
WINDOWS: tuple[tuple[str, int], ...] = (("1y", 365), ("3y", 3 * 365))
HISTORY_MARGIN = timedelta(days=30)
# Beta against a benchmark in the symbol's own trade currency, so the rate stays out (D-033).
BETA_WINDOW_DAYS = 365
BETA_BENCHMARKS: dict[tuple[str, str], str] = {
    ("stock", "USD"): "SPY",
    ("crypto", "USD"): "BTC-USD",
    ("crypto", "KRW"): "KRW-BTC",
}
# Habit checks look at the last year of trades; bars start earlier so the first trade in the
# window has its 20 bars of run-up.
PATTERN_WINDOW_DAYS = 365
PATTERN_BARS_MARGIN = timedelta(days=45)
REVIEW_BENCHMARKS = ("SPY", "BTC-USD")
MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
# The review's month refusals; `api/validation.py` says the first one for a month the route's
# own pattern refuses, so both shapes read the same (ISSUE-096).
MONTH_FORMAT_KO = "달은 2026-01처럼 연도-월로 골라 주세요"
MONTH_NOT_YET_KO = "아직 오지 않은 달이에요. 이번 달이나 지난달을 골라 주세요"
# A trade whose unit price is this many times away from the close of its day was almost
# certainly imported wrong (a won amount, a total or a return read as the price). Same 20x rule
# as `statement_import.SUSPICIOUS_RATIO` and `frontend/src/lib/holdings.ts` (`단가 확인`); it is
# not imported from there because that module pulls in the screenshot extractor.
SUSPICIOUS_PRICE_RATIO = 20.0
# How far before the first trade bars are loaded so that day has a close to compare with.
SUSPICIOUS_LOOKBACK = timedelta(days=10)

IMPORTED_DATES_CAVEAT_KO = (
    "스크린샷으로 가져온 거래는 날짜가 실제 매수일과 다를 수 있어 실제 추이의 낙폭과 "
    "입금·시장 손익 구분이 왜곡될 수 있습니다."
)
ACTUAL_CURVE_NOTE_KO = (
    "실제 추이의 낙폭은 입금을 뺀 시간가중 지수로 계산한 정보이며, 킬스위치를 발동시키지 않습니다."
)
REQUIRED_RETURN_NOTE_KO = "목표 달성에 필요한 수익률은 산수이지 예측이 아닙니다."
FEES_CAVEAT_KO = "수수료·세금·환전 비용은 포함하지 않았습니다."
BENCHMARK_CAVEAT_KO = (
    "비교 대상은 같은 날 같은 돈을 넣었을 때의 값이며, 배당은 양쪽 모두 빠져 있습니다."
)
# N-COACH-1: a mis-priced trade turns the deposit of its day into a 10,000% "loss", so the
# time-weighted curve is not computed at all while one exists (fail closed, never a proxy).
SUSPICIOUS_ACTUAL_KO = (
    "단가 확인이 필요한 거래 {n}건({symbols})이 있어 실제 추이의 낙폭을 계산하지 않았습니다. "
    "거래 페이지에서 단가를 고치면 계산됩니다."
)
# The review's split of the change into deposits and market result is ledger fact, so it is
# shown, with this caveat first.
SUSPICIOUS_REVIEW_KO = (
    "넣은 돈·시장 손익에 단가 확인이 필요한 거래 {n}건이 들어 있어 값이 왜곡될 수 있습니다."
)
# N-COACH-2: habit flags exist only for the last PATTERN_WINDOW_DAYS of trades.
FLAGS_OUTSIDE_WINDOW_KO = "습관 점검은 최근 1년 거래만 보므로 이 달의 플래그는 세지 않았습니다."
PATTERN_DETAILS_KO: dict[str, str] = {
    "chasing_buy": "매수 전 20거래일(코인은 20일) 동안 15% 넘게 오른 뒤 산 거래",
    "averaging_down_below_cut": "평균단가 기준 손절선 아래에서 추가로 산 거래",
    "quick_rebuy_after_loss": "손실로 판 뒤 10일 안에 같은 종목을 다시 산 거래",
    "overtrading": "직전 12개월 평균의 2배를 넘고 6건 이상 거래한 달",
    "rule_lag": "손절선 아래 종가가 5거래일(코인은 5일) 이상 이어졌는데 아직 보유 중인 종목",
}

# --- "사기 전 확인" and the what-if weights (D-039) ---------------------------------------------
# The largest buy the before-buy check accepts (1,000억원): far above any real order, low
# enough that a typo with extra zeros is refused before anything is priced.
PRETRADE_MAX_KRW = 100_000_000_000.0
PRETRADE_AMOUNT_KO = "매수 금액은 0보다 크고 1,000억원 이하인 숫자여야 합니다"
PRESET_UNKNOWN_KO = "기준은 다음 중 하나여야 합니다: {names}"
# A preset whose symbol cap was held at the risk layer's cap, so it equals "보통"'s.
PRESET_SAME_CAP_KO = "한 종목 최대 비중은 보통과 같은 {pct}%예요"
PRETRADE_BAD_SYMBOL_KO = "'{symbol}'는 올바른 티커가 아닙니다 (미국 주식 티커 또는 BTC·ETH·XRP·SOL)"
PRETRADE_UNKNOWN_SYMBOL_KO = "{symbol} 시세를 찾을 수 없습니다. 티커를 확인하세요"
PRETRADE_NO_PRICE_KO = "{symbol} 현재가가 0 이하이거나 숫자가 아니라 계산할 수 없습니다"
PRETRADE_SKIPPED_KO = (
    "손절선을 계산하지 못한 종목({symbols})이 있어 지금의 손절선 손실이 실제보다 작게 잡혔을 수 "
    "있어요"
)
PRETRADE_CASH_STALE_KO = "현금을 적은 지 {days}일 지났어요. 지금 잔고와 다를 수 있어요"
# The policy's symbol cap above the app's own safety cap (`AM_RISK_MAX_POSITION_WEIGHT`): said
# in the words of `LOOSER_THAN_PROJECT_KO`, with no paper-trading jargon (the policy form and
# "내 기준" are read by beginners). The paper orders still keep to the app's cap.
CAP_ABOVE_SAFETY_KO = (
    "한 종목 최대 비중 {pct}%는 이 앱의 기본 안전 한도({cap}%)보다 커요. "
    "앱 안의 연습 매매는 계속 {cap}% 안에서만 해요."
)
# A what-if is over the holdings, so this many symbols is already far more than a ledger has.
WHAT_IF_MAX_SYMBOLS = 200
WHAT_IF_COUNT_KO = "종목과 비중의 개수가 같아야 합니다 (종목 {symbols}개, 비중 {weights}개)"
WHAT_IF_TOO_MANY_KO = "종목은 {n}개까지 넣을 수 있습니다"
WHAT_IF_DUPLICATE_KO = "{symbol}: 같은 종목이 두 번 들어왔습니다"
# The same shape as the other input sentences (ISSUE-096).
WHAT_IF_RANGE_KO = "{symbol} 비중에는 0 이상 100 이하의 숫자를 적어 주세요"
WHAT_IF_EMPTY_KO = "보유 종목이 없어 바꿔 볼 비중이 없습니다"
WHAT_IF_INVALID_KO = "바꿔 볼 비중을 계산하지 못했습니다. 넣은 비중을 다시 확인해 주세요"
# Refusals in place of an exception's own text (ISSUE-090): the user's input is refused with the
# engine's `InputError.message_ko`; anything else is logged and answered with one of these.
FIELD_FALLBACK_KO = "입력한 값"
POLICY_MISSING_KO = "{label} 칸을 채워 주세요"
STORED_POLICY_INVALID_KO = "저장된 기준을 읽지 못했어요. 내 기준 화면에서 다시 골라 주세요."
# Choosing a preset keeps the cash column (ISSUE-092): the one path that rewrites it is the
# "비중·목표·현금" form under "세부 조정" of "내 기준", so the sentence names that path.
STORED_CASH_INVALID_KO = (
    "저장된 현금 기록을 읽지 못했어요. 내 기준 화면의 세부 조정에서 현금을 다시 적고 저장해 주세요."
)
# `GET /api/coach/presets` when only the cash record cannot be read: the first screen of "내
# 기준" says where to fix it (choosing a preset does not).
STORED_CASH_PRESET_KO = (
    "저장된 현금 기록을 읽지 못했어요. 기준을 다시 골라도 현금은 그대로라, 아래 세부 조정에서 "
    "현금을 다시 적고 저장해 주세요."
)
# The policy form and "내 기준" while the stored row cannot be read (ISSUE-092): they answer
# with the defaults so the screen can draw the form, and saving replaces the row.
STORED_POLICY_RESET_KO = (
    "저장된 기준을 읽지 못해 기본값을 채워 두었어요. 숫자를 확인하고 저장하면 고쳐져요."
)
STORED_CASH_RESET_KO = (
    "저장된 현금 기록을 읽지 못해 비워 두었어요. 현금을 다시 적고 저장하면 고쳐져요."
)
STORED_BOTH_RESET_KO = (
    "저장된 기준과 현금 기록을 읽지 못해 기본값을 채워 두었어요. 확인하고 저장하면 고쳐져요."
)
STORED_PRESET_RESET_KO = "저장된 기준을 읽지 못했어요. 아래에서 하나를 골라 정하면 고쳐져요."
PRESET_INVALID_KO = "이 기준을 지금 설정에 맞추지 못했어요. 잠시 뒤 다시 골라 주세요."
POLICY_INVALID_KO = "넣은 값 가운데 맞지 않는 것이 있어요. 칸마다 값을 다시 확인해 주세요."
CASH_INVALID_KO = "현금 기록의 값을 다시 확인해 주세요."
PRETRADE_FAILED_KO = "사기 전 확인을 지금 계산하지 못했어요. 잠시 뒤 다시 시도해 주세요."
RETURNS_FAILED_KO = "과거 수익률을 만들지 못해 흔들림은 계산하지 않았어요."
WHAT_IF_ONLY_SWING_KO = (
    "같은 과거 구간을 두 비중으로 지나 본 흔들림과 가장 깊은 하락만 비교합니다. "
    "수익은 계산하지 않습니다"
)
NO_RETURNS_KO = "과거 수익률이 없어 계산하지 못했습니다"
# A window the engine refuses (`_check_returns` and friends), said by kind; the engine's own
# English reason goes to the log only (ISSUE-094).
WINDOW_NO_ROWS_KO = "이 기간 안에 과거 수익률이 없어 흔들림을 계산하지 못했어요"
WINDOW_FAILED_KO = "이 기간의 과거 수익률로 흔들림을 계산하지 못했어요"
# A figure that is NaN or infinite never reaches the response: the window is reported as not
# usable instead (e.g. every column constant, where the correlation is 0/0).
NON_FINITE_KO = "창 안의 수익률로 흔들림을 계산할 수 없습니다(값이 숫자로 나오지 않음)"


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _field_label(name: str) -> str:
    """The on-screen label of a policy or cash field (ISSUE-090): never the field's own name."""
    return engine.INPUT_FIELD_LABELS_KO.get(name, FIELD_FALLBACK_KO)


def _dec(v: object, name: str) -> Decimal:
    """Exact decimal from a Decimal, int or numeric string; floats go through str(). A refusal
    names the field by its label and never repeats what was typed."""
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise DomainError(
            engine.INPUT_NOT_NUMBER_KO.format(label=_field_label(name)), code="invalid_policy"
        ) from exc
    if not d.is_finite():
        raise DomainError(
            engine.INPUT_NOT_NUMBER_KO.format(label=_field_label(name)), code="invalid_policy"
        )
    return d


def _date(v: object, name: str) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError as exc:
        raise DomainError(
            engine.INPUT_NOT_DATE_KO.format(label=_field_label(name)), code="invalid_policy"
        ) from exc


def _pct(ratio: Decimal) -> Decimal:
    return Decimal(str(ratio)) * HUNDRED


def _text(d: Decimal) -> str:
    """`20.00` -> `20`, `12.50` -> `12.5`, for Korean messages."""
    return format(d.normalize(), "f")


def _store(v: object) -> object:
    """JSON value for the row: decimals and dates as strings, None as null."""
    if v is None:
        return None
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def _asset_class(asset_type: AssetType) -> AssetClass:
    return "crypto" if asset_type == AssetType.CRYPTO else "stock"


def _stop_basis(check: dict, symbol: str, fx_usd_krw: float) -> engine.StopBasis | None:
    """The held symbol's stop line as the rule check built it (`RuleService.check_all`), for
    the before-buy check to move with the post-buy average cost (V-1). None when the rule
    check has no entry for it (a skipped symbol), no recent high, or values the engine
    cannot use: the engine then says the added loss could not be computed."""
    entry = next((c for c in check["checks"] if c["symbol"] == symbol), None)
    if entry is None:
        return None
    high = (entry.get("levels") or {}).get("trailing_high")
    trail = (entry.get("rule") or {}).get("trailing_drop_pct")
    if high is None or trail is None:
        return None
    fx = 1.0 if entry["currency"] == Currency.KRW else float(fx_usd_krw)
    try:
        return engine.StopBasis(
            quantity=float(entry["quantity"]),
            avg_cost=float(entry["avg_cost"]),
            price=float(entry["price"]),
            trailing_high=float(high),
            trailing_drop_pct=float(trail),
            fx_krw=fx,
        )
    except (TypeError, ValueError):
        return None


def _series(values: Iterable[float], dates: Iterable[date]) -> pd.Series:
    return pd.Series(list(values), index=pd.to_datetime(list(dates)), dtype=float)


def _month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _price_suspicious(price: float, close: float) -> bool:
    """The 20x rule: a unit price `SUSPICIOUS_PRICE_RATIO` or more times above or below the
    close of its day, both in the trade currency. Non-positive inputs cannot be judged."""
    if not (price > 0 and close > 0):
        return False
    ratio = price / close
    return ratio >= SUSPICIOUS_PRICE_RATIO or ratio <= 1 / SUSPICIOUS_PRICE_RATIO


def _non_finite(value: object, path: str = "") -> str | None:
    """Where a NaN or infinite float sits inside a response (dicts, lists and tuples), or
    None when every number is finite. JSON has no NaN: such a value would be a 500."""
    if isinstance(value, float):
        return None if math.isfinite(value) else path or "value"
    if isinstance(value, Mapping):
        for key, item in value.items():
            found = _non_finite(item, f"{path}.{key}" if path else str(key))
            if found is not None:
                return found
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            found = _non_finite(item, f"{path}[{i}]")
            if found is not None:
                return found
    return None


def _window_problem_ko(cut: pd.DataFrame, exc: ValueError, name: str) -> str:
    """The plain sentence for a window the engine refused, chosen by looking at the frame
    itself (never by reading the engine's English text, which goes to the log only)."""
    log.warning("Coach: the %s window could not be computed: %s", name, exc)
    try:
        frame = cut.astype(float)
    except (TypeError, ValueError):
        return WINDOW_FAILED_KO
    if frame.empty or frame.dropna(how="all").empty:
        return WINDOW_NO_ROWS_KO
    if bool((frame.abs() == float("inf")).to_numpy().any()):
        return NON_FINITE_KO
    return WINDOW_FAILED_KO


@dataclass(frozen=True)
class StoredPolicyRow:
    """The `policy_settings` row read without the ORM's JSON decoding, so a row that is not
    JSON cannot fail the request (ISSUE-092). `policy` / `cash` are None when that column is not
    a JSON object."""

    policy: dict | None
    cash: dict | None
    updated_at: datetime | None


def _origin(note: str | None) -> str:
    """Where a trade record came from, judged from the note the writer left: the screenshot
    import's fixed note, the demo seed's, or the user's own entry (D-034). The pure modules
    never see these strings."""
    if note in IMPORT_NOTES:
        return "import"
    if note == "demo":
        return "demo"
    return "manual"


@dataclass(frozen=True)
class Habits:
    """Everything `patterns()` computes from one load of the last year's bars, so the learn
    service (`LearnService.skills`, D-034) reports the same counts as the coach page.

    `trades` is the whole ledger as engine views, `recent` the ones inside the window;
    `closes` are the trade-currency closes of the symbols traded recently or still held,
    `missing` the symbols without bars. Everything is empty when the ledger is empty.
    `fx_missing` counts USD trades whose rate could not be looked up (`fx_krw=None`).
    """

    window_start: date
    trades: list[TradeView]
    recent: list[TradeView]
    closes: dict[str, pd.Series]
    missing: list[str]
    chasing: list[engine.Flag]
    skipped: int
    averaging: list[engine.Flag]
    rebuys: list[engine.Flag]
    counts: list[engine.MonthCount]
    busy: list[engine.MonthCount]
    lag: list[engine.LagFlag]
    holdings: list[Holding]
    views: list[HoldingView]
    rules: RuleSettings
    fx_missing: int = 0


class CoachService:
    def __init__(
        self,
        db: Session,
        market: MarketDataService,
        portfolio: PortfolioService,
        rules: RuleService,
        benchmarks: BenchmarkService,
        settings: Settings | None = None,
        today: Callable[[], date] = date.today,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.db = db
        self.market = market
        self.portfolio = portfolio
        self.rules = rules
        self.benchmarks = benchmarks
        self.settings = settings or get_settings()
        self.today = today
        self.now = now

    # --- policy ------------------------------------------------------------------------------

    def defaults(self) -> dict:
        """The policy implied by the AM_RISK_* / AM_RULES_* / AM_COACH_* settings
        (`Policy.from_config`), as exact decimals."""
        policy = Policy.from_config(self.settings)
        out: dict = {"goal_krw": None, "goal_date": None}
        for key in POLICY_DECIMAL_KEYS:
            out[key] = Decimal(str(getattr(policy, key)))
        return out

    def _stored(self) -> StoredPolicyRow | None:
        """The stored row, or None while nothing is stored. The JSON columns are read as text
        and decoded here (`decode_json_object`), never by the ORM: a row that is not JSON
        would otherwise fail every coach and learn request with a 500 (ISSUE-092)."""
        table = PolicySettingsRow.__table__
        row = self.db.execute(
            select(
                type_coerce(table.c.policy_json, Text),
                type_coerce(table.c.cash_json, Text),
                table.c.updated_at,
            ).where(table.c.id == 1)
        ).first()
        if row is None:
            return None
        return StoredPolicyRow(
            policy=decode_json_object(row[0]),
            cash=decode_json_object(row[1]),
            updated_at=row[2],
        )

    def policy_set(self) -> bool:
        """A policy row is stored (readable or not)."""
        table = PolicySettingsRow.__table__
        return self.db.execute(select(table.c.id).where(table.c.id == 1)).first() is not None

    def _save_row(self, policy_json: dict, cash_json: dict | None = None) -> None:
        """Write the row with plain column updates, so a stored row that cannot be read is
        replaced rather than loaded first (ISSUE-092). `cash_json=None` keeps the stored cash
        column as it is (a preset changes the limits only)."""
        table = PolicySettingsRow.__table__
        values: dict = {"policy_json": policy_json, "updated_at": self.now()}
        if cash_json is not None:
            values["cash_json"] = cash_json
        if self.policy_set():
            self.db.execute(update(table).where(table.c.id == 1).values(**values))
        else:
            values.setdefault("cash_json", {})
            self.db.execute(insert(table).values(id=1, **values))
        self.db.commit()

    def standard_saved(self) -> bool:
        """The user saved a standard of their own (a preset, the policy form or the rule form).
        False means every number on screen is the app's default ("기본 기준"), so a screen must
        not call it "내가 정한 기준" (D-040, ISSUE-081). `presets()["saved"]` and the learn
        page's week list both read this. Only the ids are read, so a stored row that cannot be
        decoded does not fail it."""
        if self.policy_set():
            return True
        rules = RuleSettingsRow.__table__
        return self.db.execute(select(rules.c.id).where(rules.c.id == 1)).first() is not None

    def _read_policy(self, stored: StoredPolicyRow | None) -> tuple[dict, bool]:
        """The stored policy (the defaults while nothing is stored) and whether the stored row
        could be read. Keys missing from an older row take their default. An unreadable row
        gives the defaults and False; the reason is logged, never shown."""
        values = self.defaults()
        if stored is None:
            return values, True
        if stored.policy is None:
            log.warning("Stored policy is not a JSON object")
            return self.defaults(), False
        raw = stored.policy
        try:
            for key in POLICY_DECIMAL_KEYS:
                if raw.get(key) is not None:
                    values[key] = _dec(raw[key], key)
            if raw.get("goal_krw") is not None:
                values["goal_krw"] = _dec(raw["goal_krw"], "goal_krw")
            if raw.get("goal_date"):
                values["goal_date"] = _date(raw["goal_date"], "goal_date")
            # A goal date that has since passed is a warning, not a reason to refuse the read.
            self._validate_policy(values, today=None)
        except (DomainError, ValueError, TypeError) as exc:
            log.warning("Stored policy rejected: %s", exc)
            return self.defaults(), False
        return values, True

    def _read_cash(self, stored: StoredPolicyRow | None) -> tuple[dict | None, bool]:
        """The stored cash record (None while none was entered) and whether it could be read.
        Values the engine refuses (a negative amount) count as unreadable: the reader never
        typed them, so the input sentence would mislead (ISSUE-092 c)."""
        if stored is None:
            return None, True
        if stored.cash is None:
            log.warning("Stored cash record is not a JSON object")
            return None, False
        try:
            return parse_cash(stored.cash), True
        except (ValueError, TypeError) as exc:
            log.warning("Stored cash record rejected: %s", exc)
            return None, False

    def get_policy(self) -> dict:
        """The stored policy, or the defaults while nothing is stored. A stored row the current
        engine cannot read is reported (422 naming where to fix it), not silently replaced."""
        values, readable = self._read_policy(self._stored())
        if not readable:
            raise DomainError(STORED_POLICY_INVALID_KO, code="invalid_policy_settings")
        return values

    def get_cash(self) -> dict | None:
        """`{"krw", "usd", "as_of"}` as Decimal/date, or None while no cash was entered."""
        cash, readable = self._read_cash(self._stored())
        if not readable:
            raise DomainError(STORED_CASH_INVALID_KO, code="invalid_policy_settings")
        return cash

    def cash_stale(self, cash: Mapping[str, object] | None) -> bool:
        if cash is None:
            return False
        return (self.today() - _date(cash["as_of"], "as_of")).days > CASH_STALE_DAYS

    def policy_payload(self, *, recover: bool = False) -> dict:
        """The policy form's data. Strict by default (an unreadable stored row is a 422, as for
        every check built on it). With `recover` (the policy route) an unreadable row answers
        with the defaults, `stored_invalid` and one plain sentence, so the form can be drawn
        and saving it replaces the row (ISSUE-092)."""
        stored = self._stored()
        if recover:
            policy, policy_ok = self._read_policy(stored)
            cash, cash_ok = self._read_cash(stored)
        else:
            policy, cash = self.get_policy(), self.get_cash()
            policy_ok = cash_ok = True
        if not policy_ok and not cash_ok:
            invalid_ko: str | None = STORED_BOTH_RESET_KO
        elif not policy_ok:
            invalid_ko = STORED_POLICY_RESET_KO
        elif not cash_ok:
            invalid_ko = STORED_CASH_RESET_KO
        else:
            invalid_ko = None
        return {
            "policy": policy,
            "cash": cash,
            "defaults": self.defaults(),
            "warnings": self._notes(self._policy_obj(policy), self._cash_record(cash)),
            "updated_at": stored.updated_at if stored is not None else None,
            "cash_stale": self.cash_stale(cash),
            "policy_set": stored is not None,
            "stored_invalid": invalid_ko is not None,
            "stored_invalid_ko": invalid_ko,
        }

    def update_policy(
        self, policy_values: Mapping[str, object], cash_values: Mapping[str, object] | None
    ) -> dict:
        """Validate and store. `cash_values=None` clears the cash record. Rule violations
        are `DomainError` (422) naming the field."""
        today = self.today()
        values: dict = {}
        for key in POLICY_DECIMAL_KEYS:
            if policy_values.get(key) is None:
                raise DomainError(
                    POLICY_MISSING_KO.format(label=_field_label(key)), code="invalid_policy"
                )
            values[key] = _dec(policy_values[key], key)
        goal_krw = policy_values.get("goal_krw")
        values["goal_krw"] = None if goal_krw is None else _dec(goal_krw, "goal_krw")
        goal_date = policy_values.get("goal_date")
        values["goal_date"] = None if goal_date in (None, "") else _date(goal_date, "goal_date")
        self._validate_policy(values, today=today)

        cash: dict | None = None
        if cash_values is not None:
            cash = {
                "krw": _dec(cash_values.get("krw", 0), "krw"),
                "usd": _dec(cash_values.get("usd", 0), "usd"),
                "as_of": _date(cash_values.get("as_of"), "as_of"),
            }
            self._validate_cash(cash, today=today)

        # Both columns are written, so an unreadable stored row is replaced (ISSUE-092).
        self._save_row(
            {k: _store(values[k]) for k in POLICY_KEYS},
            {} if cash is None else {k: _store(cash[k]) for k in CASH_KEYS},
        )
        return self.policy_payload()

    # --- "내 기준": three presets (plan L-5) ----------------------------------------------------

    def _preset_notes(self, name: str) -> list[str]:
        """What a beginner should know about a preset before choosing it: the engine's own
        remarks on its policy (`Policy.notes`), and when its symbol cap was held at the risk
        layer's cap so it equals "보통"'s, that it does."""
        p = engine.resolved_preset(name, self.settings)
        notes = list(engine.preset_policy(name, self.settings).notes())
        normal = engine.resolved_preset("normal", self.settings)
        if name != "normal" and math.isclose(
            p.max_position_weight_pct, normal.max_position_weight_pct
        ):
            notes.append(PRESET_SAME_CAP_KO.format(pct=f"{p.max_position_weight_pct:g}"))
        return notes

    def presets(self) -> dict:
        """The three "내 기준" choices with their numbers in won, and which one the stored
        policy and rules match (None: a number was changed by hand, "직접 정함"). A stored
        policy that cannot be read is not a refusal here: the choices are drawn with
        `current=None` and `stored_invalid`, so choosing one replaces the row (ISSUE-092)."""
        stored = self._stored()
        values, readable = self._read_policy(stored)
        _, cash_readable = self._read_cash(stored)
        policy = self._policy_obj(values)
        rules = self.rules.get_settings()
        items = []
        for name in engine.PRESET_NAMES:
            p = engine.resolved_preset(name, self.settings)
            crypto_cut, crypto_trail = engine.preset_crypto_stops(p)
            items.append(
                {
                    "name": name,
                    "label_ko": p.label_ko,
                    "blurb_ko": p.blurb_ko,
                    "summary_ko": engine.preset_summary_ko(name, self.settings),
                    "crypto_summary_ko": engine.preset_crypto_summary_ko(name, self.settings),
                    "max_position_weight_pct": p.max_position_weight_pct,
                    "cut_loss_pct": p.cut_loss_pct,
                    "trailing_drop_pct": p.trailing_drop_pct,
                    "max_crypto_weight_pct": p.max_crypto_weight_pct,
                    "crypto_cut_loss_pct": crypto_cut,
                    "crypto_trailing_drop_pct": crypto_trail,
                    "drawdown_tolerance_pct": p.drawdown_tolerance_pct,
                    "notes_ko": self._preset_notes(name),
                }
            )
        return {
            "current": engine.matching_preset(policy, rules, self.settings) if readable else None,
            "default": engine.DEFAULT_PRESET,
            "policy_set": stored is not None,
            # See `standard_saved`: False means every number on screen is the default.
            "saved": self.standard_saved(),
            "presets": items,
            "drawdown_tolerance_explain_ko": engine.DRAWDOWN_TOLERANCE_EXPLAIN_KO,
            "stored_invalid": not readable,
            "stored_invalid_ko": None if readable else STORED_PRESET_RESET_KO,
            # Only the cash record unreadable (ISSUE-092): a preset does not repair it, the
            # "세부 조정" cash form does; the screen shows the sentence above the choices.
            "stored_cash_invalid": not cash_readable,
            "stored_cash_invalid_ko": None if cash_readable else STORED_CASH_PRESET_KO,
        }

    def apply_preset(self, name: str) -> dict:
        """Choose preset `name`: its limits go into the policy and the global and coin rule
        settings together. The goal, the monthly contribution, the cash target, the cash
        record and every per-symbol rule stay as they are. Both are validated before either
        is written, so a bad combination changes nothing."""
        if name not in engine.PRESET_NAMES:
            raise DomainError(
                PRESET_UNKNOWN_KO.format(names=", ".join(engine.PRESET_NAMES)),
                code="invalid_preset",
            )
        # An unreadable stored policy starts from the defaults: choosing a preset is the way
        # the "내 기준" screen repairs it (ISSUE-092). The cash column is left as it is.
        stored, _ = self._read_policy(self._stored())
        try:
            policy = engine.preset_policy(name, self.settings, self._policy_obj(stored))
            rules = engine.preset_rule_settings(name, self.settings, self.rules.get_settings())
        except engine.InputError as exc:
            raise DomainError(exc.message_ko, code="invalid_preset") from exc
        except ValueError as exc:
            log.warning("Preset %s refused by the engine: %s", name, exc)
            raise DomainError(PRESET_INVALID_KO, code="invalid_preset") from exc
        values = dict(stored)
        for key in POLICY_DECIMAL_KEYS:
            values[key] = Decimal(str(getattr(policy, key)))
        # A goal date that has passed is the user's to fix; it does not block a preset.
        self._validate_policy(values, today=None)

        self.rules.update_settings(
            _global_dict(rules),
            asdict(rules.crypto),
            {s: asdict(r) for s, r in rules.targets.items()},
        )
        self._save_row({k: _store(values[k]) for k in POLICY_KEYS})
        return self.presets()

    # --- validation through the engine's dataclasses ---------------------------------------

    @staticmethod
    def _policy_obj(values: Mapping[str, object]) -> Policy:
        """`Policy` from stored/API values (exact decimals become the engine's floats);
        ValueError propagates."""
        kwargs: dict = {}
        for key in POLICY_KEYS:
            v = values.get(key)
            kwargs[key] = v if v is None or isinstance(v, date) else float(v)  # type: ignore[arg-type]
        return Policy(**kwargs)

    @classmethod
    def _validate_policy(cls, values: Mapping[str, object], *, today: date | None) -> Policy:
        """`Policy.__post_init__` does the range and cross-field checks; the two most common
        ones are repeated first with a Korean message. `today=None` skips the goal-date rule
        (reading a stored row must not fail because time passed)."""
        total = values["target_stock_pct"] + values["target_crypto_pct"] + values["target_cash_pct"]
        if abs(total - HUNDRED) > SUM_TOLERANCE:
            raise DomainError(
                f"자산군 목표 비중(주식·코인·현금)의 합이 100이어야 합니다 (지금 {_text(total)}%)",
                code="invalid_policy",
            )
        crypto, cap = values["target_crypto_pct"], values["max_crypto_weight_pct"]
        if crypto > cap:
            raise DomainError(
                f"코인 목표 비중({_text(crypto)}%)이 코인 전체 최대 비중({_text(cap)}%)보다 커요",
                code="invalid_policy",
            )
        try:
            policy = cls._policy_obj(values)
        except engine.InputError as exc:
            raise DomainError(exc.message_ko, code="invalid_policy") from exc
        except ValueError as exc:
            log.warning("Policy refused by the engine: %s", exc)
            raise DomainError(POLICY_INVALID_KO, code="invalid_policy") from exc
        if today is not None and policy.goal_date is not None and policy.goal_date <= today:
            raise DomainError(
                f"목표일은 오늘({today.isoformat()}) 이후여야 합니다", code="invalid_policy"
            )
        return policy

    @staticmethod
    def _cash_record(cash: Mapping[str, object] | None) -> CashRecord | None:
        if cash is None:
            return None
        try:
            return CashRecord(float(cash["krw"]), float(cash["usd"]), _date(cash["as_of"], "as_of"))  # type: ignore[arg-type]
        except engine.InputError as exc:
            raise DomainError(exc.message_ko, code="invalid_policy") from exc
        except ValueError as exc:
            log.warning("Cash record refused by the engine: %s", exc)
            raise DomainError(CASH_INVALID_KO, code="invalid_policy") from exc

    def _validate_cash(self, cash: Mapping[str, object], *, today: date) -> CashRecord:
        record = self._cash_record(cash)
        assert record is not None
        if record.as_of is not None and record.as_of > today:
            raise DomainError(
                f"현금 기준일은 오늘({today.isoformat()}) 이후일 수 없습니다",
                code="invalid_policy",
            )
        return record

    def _notes(self, policy: Policy, cash: CashRecord | None) -> list[str]:
        """Legal but noteworthy choices: the engine's own remarks (`Policy.notes`) plus what
        only the service knows (risk limits, today, the cash record)."""
        notes = list(policy.notes())
        risk_cap = float(self.settings.risk_max_position_weight) * 100
        if policy.max_position_weight_pct > risk_cap + 1e-9:
            notes.append(
                CAP_ABOVE_SAFETY_KO.format(
                    pct=f"{policy.max_position_weight_pct:g}", cap=f"{risk_cap:g}"
                )
            )
        today = self.today()
        if policy.goal_date is not None and policy.goal_date <= today:
            notes.append("목표일이 지났습니다. 새 목표일을 적어 주세요.")
        if cash is None:
            if policy.target_cash_pct > 0:
                notes.append(
                    "현금 목표 비중이 있지만 현금 잔고를 적지 않아 현금 비중은 확인할 수 없습니다."
                )
        elif cash.stale(today, CASH_STALE_DAYS) and cash.as_of is not None:
            days = (today - cash.as_of).days
            notes.append(f"현금 기준일이 {days}일 지났습니다. 잔고를 다시 적어 주세요.")
        return notes

    # --- shared inputs ---------------------------------------------------------------------

    def _transactions(self) -> list[Transaction]:
        return ordered(self.db.scalars(select(Transaction)))

    def _fx_now(self) -> float:
        return float(self.market.usd_krw().price)

    def _holding_views(self) -> tuple[list[Holding], list[HoldingView]]:
        """Open positions as the engine's views: the price in the trade currency (Upbit won
        for KRW coins), the won figures at today's rate, and the user's per-symbol target
        from the rule settings (never stored twice)."""
        holdings = [h for h in self.portfolio.holdings() if h.quantity > ZERO]
        targets = self.rules.get_settings().targets
        views: list[HoldingView] = []
        for h in holdings:
            krw = h.currency == Currency.KRW
            rule = targets.get(h.symbol)
            target = None if rule is None else rule.target_weight_pct
            views.append(
                HoldingView(
                    symbol=h.symbol,
                    asset_class=_asset_class(h.asset_type),
                    currency=h.currency.value,
                    quantity=float(h.quantity),
                    price=float(h.price_krw if krw else h.price),
                    price_krw=float(h.price_krw),
                    value_krw=float(h.market_value_krw),
                    cost_basis_krw=float(h.cost_basis_krw),
                    target_pct=None if target is None else float(target),
                )
            )
        return holdings, views

    def _bars(
        self, qsym: str, start: date, *, adjusted: bool = True
    ) -> tuple[pd.Series | None, str | None]:
        """Final daily closes of a pricing symbol (adjusted for yfinance symbols, as traded
        for Upbit won markets and the FX rate), or None with the reason. No proxy.
        `adjusted=False` takes the plain close of yfinance symbols too (to compare with a
        price actually paid)."""
        try:
            rows = self.market.get_history(qsym, start, final_only=True)
        # A short plain fragment ("X: {reason}. …", "지난 가격을 불러오지 못했어요: {reason}"):
        # it reaches the screen, so no exception name (ISSUE-084); the raw one is logged.
        except SymbolNotFoundError:
            return None, "시세를 찾지 못했어요"
        except MarketDataError as exc:
            log.warning("Coach: price history for %s failed: %s", qsym, exc)
            return None, "시세를 지금 받지 못했어요"
        if not rows:
            return None, "마감된 일별 시세가 아직 없어요"
        raw = not adjusted or qsym.startswith("KRW-") or qsym == FX_USDKRW
        return _series(
            (r.close if raw else r.adj_close for r in rows), (r.date for r in rows)
        ), None

    def _suspicious_trades(self, txs: Sequence[Transaction]) -> list[Transaction]:
        """Trades whose unit price fails the 20x rule against the close of their day (the
        last final close on or before it), in the trade currency: Upbit won closes for KRW
        coins, USD closes for stocks and USD coins. Yahoo closes are split-adjusted back in
        time, so the ratio of every later split is put back first (as `portfolio.history`
        does). A trade with no close to compare against is not judged."""
        if not txs:
            return []
        start = min(t.trade_date for t in txs) - SUSPICIOUS_LOOKBACK
        splits: dict[str, list[tuple[date, Decimal]]] = {}
        for e in split_events(self.db, sorted({t.symbol for t in txs})):
            splits.setdefault(e.symbol, []).append((e.ex_date, e.value))
        closes: dict[str, pd.Series | None] = {}
        out: list[Transaction] = []
        for tx in txs:
            qsym = quote_symbol(tx.symbol, tx.currency or Currency.USD)
            if qsym not in closes:
                closes[qsym], _ = self._bars(qsym, start, adjusted=False)
            s = closes[qsym]
            if s is None:
                continue
            before = s[s.index <= pd.Timestamp(tx.trade_date)]
            if before.empty:
                continue
            close = float(before.iloc[-1])
            if qsym == tx.symbol:
                for ex_date, ratio in splits.get(tx.symbol, ()):
                    if ex_date > tx.trade_date:
                        close *= float(ratio)
            if _price_suspicious(float(tx.price), close):
                out.append(tx)
        return out

    def _native_closes(
        self, views: Sequence[HoldingView], start: date
    ) -> tuple[dict[str, pd.Series], dict[str, str]]:
        """Closes in each holding's trade currency; a symbol without bars gets an empty
        series and its reason, so the engine reports it as excluded."""
        closes: dict[str, pd.Series] = {}
        errors: dict[str, str] = {}
        for h in views:
            s, err = self._bars(quote_symbol(h.symbol, Currency(h.currency)), start)
            if s is None:
                closes[h.symbol] = pd.Series(dtype=float)
                errors[h.symbol] = err or "시세 없음"
            else:
                closes[h.symbol] = s
        return closes, errors

    # --- diagnosis -------------------------------------------------------------------------

    def diagnosis(self) -> dict:
        """Where the holdings stand against the policy: weights, concentration, exposure,
        the risk of today's mix over the last 1 and 3 years, correlation, beta per symbol,
        the real curve's drawdown, policy violations and the goal arithmetic."""
        today = self.today()
        policy_values = self.get_policy()
        policy = self._policy_obj(policy_values)
        policy_set = self.policy_set()
        cash_values = self.get_cash()
        cash = self._cash_record(cash_values)
        fx_now = self._fx_now()
        cash_krw = cash.total_krw(fx_now) if cash is not None else None
        _, views = self._holding_views()
        base = {
            "as_of": today,
            "policy_set": policy_set,
            "policy": policy_values,
            "cash_krw": cash_krw,
            "cash_as_of": cash.as_of if cash is not None else None,
            "cash_stale": cash.stale(today, CASH_STALE_DAYS) if cash is not None else False,
            "usd_krw": fx_now,
            "checked_at": self.now(),
        }
        if not views:
            return base | {
                "empty": True,
                "equity_krw": cash_krw or 0.0,
                "invested_krw": 0.0,
                "weights": [],
                "concentration": None,
                "exposure": None,
                "risk": {"windows": [], "actual": None, "actual_error": None},
                "correlation": None,
                "betas": [],
                "total_risk_pct_equity": None,
                "total_risk_left_out": 0,
                "violations": [],
                "required_annual_return_pct": None,
                "goal_years": None,
                "caveats": ["보유 종목이 없어 점검할 것이 없습니다."],
            }

        limits = policy.limits(RiskLimits.from_settings(self.settings))
        w = engine.weights(views, cash_krw)
        exp = engine.exposure(views, cash_krw)
        conc = engine.concentration(w)
        weights_pct = {x.symbol: x.weight_pct for x in w}

        returns, grid, ppy, data_caveats = self._past_returns(views, today)
        caveats: list[str] = [engine.PAST_CAVEAT_KO, *data_caveats]
        # One cut of the frame per window: the window figures and each holding's share of
        # them stand on the same rows and the same weights (D-039).
        windows: list[RiskWindow] = []
        window_dicts: list[dict] = []
        for name, days in WINDOWS:
            cut = self._cut(returns, days, today)
            window = self._window(cut, name, weights_pct, exp.equity_krw, ppy, grid)
            windows.append(window)
            window_dicts.append(
                self._window_dict(window)
                | {"contributions": self._contributions(cut, name, weights_pct, ppy, grid)}
            )
        risk3y = windows[-1]
        correlation = self._correlation(returns, list(weights_pct), today)
        betas = self._betas(views, today)
        actual, actual_error = self._actual(today)
        if actual is not None:
            caveats += [ACTUAL_CURVE_NOTE_KO, IMPORTED_DATES_CAVEAT_KO]

        check = self.rules.check_all()
        total_risk = check["total_risk_pct_equity"]
        left_out = check["total_risk_left_out"]
        kill_tripped = bool(check["kill_switch"]["tripped"])
        viols = engine.violations(
            policy,
            w,
            exp,
            risk3y,
            total_risk,
            cash,
            today,
            kill_tripped,
            limits,
            below_stop_count=left_out,
        )

        required, years = None, None
        if policy.goal_krw is not None and policy.goal_date is not None:
            years = (policy.goal_date - today).days / 365.25
            if years > 0:
                required = engine.required_annual_return_pct(
                    exp.equity_krw, policy.monthly_contribution_krw, policy.goal_krw, years
                )
                caveats.append(REQUIRED_RETURN_NOTE_KO)

        return base | {
            "empty": False,
            "equity_krw": exp.equity_krw,
            "invested_krw": exp.invested_krw,
            "weights": [asdict(x) | {"cap_pct": limits.symbol_cap(x.symbol) * 100} for x in w],
            "concentration": asdict(conc),
            "exposure": asdict(exp),
            "risk": {
                "windows": window_dicts,
                "actual": actual,
                "actual_error": actual_error,
            },
            "correlation": correlation,
            "betas": betas,
            "total_risk_pct_equity": total_risk,
            "total_risk_left_out": left_out,
            "violations": [asdict(v) for v in viols],
            "required_annual_return_pct": required,
            "goal_years": years,
            "caveats": caveats,
        }

    def _past_returns(
        self, views: Sequence[HoldingView], today: date
    ) -> tuple[pd.DataFrame | None, str, int, list[str]]:
        """Daily won returns of the holdings over the longest window, the grid they sit on,
        its periods per year, and what could not be loaded (as sentences for the screen).
        The frame is None when it cannot be built at all. The diagnosis and the what-if
        both read this, so their "지금" figures are the same numbers."""
        asset_class = {h.symbol: h.asset_class for h in views}
        currency = {h.symbol: h.currency for h in views}
        grid, ppy = engine.choose_grid(asset_class)
        caveats: list[str] = []
        start = today - timedelta(days=WINDOWS[-1][1]) - HISTORY_MARGIN
        closes, errors = self._native_closes(views, start)
        for symbol, reason in errors.items():
            caveats.append(f"{symbol}: {reason}. 과거 변동성 계산에서 제외했습니다.")
        fx_series, fx_error = self._bars(FX_USDKRW, start)
        if fx_series is None:
            fx_series = pd.Series(dtype=float)
            caveats.append(f"USD/KRW: {fx_error}. 달러 종목의 원화 수익률을 계산하지 못했습니다.")
        try:
            returns = engine.krw_return_frame(
                closes, fx_series, currency, grid, asset_class=asset_class
            )
        except ValueError as exc:
            log.warning("Past returns could not be built: %s", exc)
            caveats.append(RETURNS_FAILED_KO)
            return None, grid, ppy, caveats
        return returns, grid, ppy, caveats

    @staticmethod
    def _cut(returns: pd.DataFrame | None, days: int, today: date) -> pd.DataFrame | None:
        """The rows of the last `days`; None without a frame."""
        if returns is None:
            return None
        return returns[returns.index >= pd.Timestamp(today - timedelta(days=days))]

    def _window(
        self,
        cut: pd.DataFrame | None,
        name: str,
        weights_pct: Mapping[str, float],
        equity_krw: float,
        ppy: int,
        grid: str,
    ) -> RiskWindow:
        """`risk_window` over the returns already cut to the window, or an unusable window
        naming why (no returns at all, or none inside the window). A figure that is not a
        finite number makes the window unusable too: NaN never reaches the response."""
        if cut is not None:
            try:
                return self._finite_window(
                    engine.risk_window(
                        cut, weights_pct, equity_krw, name=name, periods_per_year=ppy, grid=grid
                    )
                )
            except ValueError as exc:
                reason = _window_problem_ko(cut, exc, name)
        else:
            reason = NO_RETURNS_KO
        return RiskWindow(
            name=name,
            grid=grid,
            periods_per_year=ppy,
            rows=0,
            start=None,
            end=None,
            annual_vol_pct=0.0,
            swing_1sigma_krw=0.0,
            max_drawdown_pct=0.0,
            drawdown_peak=None,
            drawdown_trough=None,
            coverage_pct=0.0,
            included=(),
            excluded=tuple(engine.Excluded(s, 0) for s in weights_pct),
            method="none",
            usable=False,
            reason=reason,
        )

    @staticmethod
    def _finite_window(w: RiskWindow) -> RiskWindow:
        """`w` as it is when every figure is a finite number; otherwise the same window
        marked not usable with the figures zeroed and the reason spelled out."""
        figures = (w.annual_vol_pct, w.swing_1sigma_krw, w.max_drawdown_pct, w.coverage_pct)
        if all(math.isfinite(x) for x in figures):
            return w
        return replace(
            w,
            annual_vol_pct=0.0,
            swing_1sigma_krw=0.0,
            max_drawdown_pct=0.0,
            drawdown_peak=None,
            drawdown_trough=None,
            peak_at_window_start=False,
            coverage_pct=w.coverage_pct if math.isfinite(w.coverage_pct) else 0.0,
            usable=False,
            reason=NON_FINITE_KO,
        )

    @staticmethod
    def _window_dict(w: RiskWindow) -> dict:
        d = asdict(w)
        d["included"] = list(w.included)
        d["excluded"] = [asdict(e) for e in w.excluded]
        return d

    @staticmethod
    def _contributions(
        cut: pd.DataFrame | None,
        name: str,
        weights_pct: Mapping[str, float],
        ppy: int,
        grid: str,
    ) -> dict:
        """Each holding's share of the window's swing (`engine.risk_contributions`, called
        with the frame and the weights `_window` got), largest share first. Symbols left out
        of the window are listed as `excluded` and get no share. Not usable, with the
        reason, when the engine says so, when there is nothing to compute from, or when a
        figure is not a finite number."""

        def unusable(reason: str, excluded: Iterable[engine.Excluded], coverage: float) -> dict:
            return {
                "usable": False,
                "reason": reason,
                "rows": 0,
                "start": None,
                "end": None,
                "annual_vol_pct": 0.0,
                "coverage_pct": coverage if math.isfinite(coverage) else 0.0,
                "items": [],
                "excluded": [asdict(e) for e in excluded],
            }

        everyone = [engine.Excluded(s, 0) for s in weights_pct]
        if cut is None:
            return unusable(NO_RETURNS_KO, everyone, 0.0)
        try:
            c = engine.risk_contributions(
                cut, weights_pct, name=name, periods_per_year=ppy, grid=grid
            )
        except ValueError as exc:
            return unusable(_window_problem_ko(cut, exc, name), everyone, 0.0)
        figures = [c.annual_vol_pct, c.coverage_pct]
        for i in c.items:
            figures += [
                i.weight_pct,
                i.standalone_vol_pct,
                i.contribution_pct,
                i.vol_contribution_pct,
            ]
        if not all(math.isfinite(x) for x in figures):
            return unusable(NON_FINITE_KO, c.excluded, c.coverage_pct)
        # Shares add up to 100 over the included holdings, so the weight shown beside them
        # is the weight among those holdings too (cash left out of both).
        total = sum(i.weight_pct for i in c.items)
        items = [
            asdict(i) | {"invested_weight_pct": i.weight_pct / total * 100 if total > 0 else 0.0}
            for i in sorted(c.items, key=lambda i: i.contribution_pct, reverse=True)
        ]
        return {
            "usable": c.usable,
            "reason": c.reason,
            "rows": c.rows,
            "start": c.start,
            "end": c.end,
            "annual_vol_pct": c.annual_vol_pct,
            "coverage_pct": c.coverage_pct,
            "items": items,
            "excluded": [asdict(e) for e in c.excluded],
        }

    @staticmethod
    def _correlation(returns: pd.DataFrame | None, symbols: list[str], today: date) -> dict:
        """Pairwise correlation over the 3-year window for the heatmap."""
        if returns is not None:
            cut = returns[returns.index >= pd.Timestamp(today - timedelta(days=WINDOWS[-1][1]))]
            try:
                t = engine.correlation_table(cut)
                return {
                    "symbols": list(t.symbols),
                    "matrix": [list(row) for row in t.matrix],
                    "method": t.method,
                    "rows": t.rows,
                    "excluded": list(t.excluded),
                }
            except ValueError:
                pass
        return {"symbols": [], "matrix": [], "method": "none", "rows": 0, "excluded": symbols}

    def _betas(self, views: Sequence[HoldingView], today: date) -> list[dict]:
        """Each symbol's beta to the benchmark of its asset class and trade currency over the
        last year, both sides in that currency. A symbol that is its own benchmark is left
        out; missing bars are reported, not replaced."""
        start = today - timedelta(days=BETA_WINDOW_DAYS + 10)
        cache: dict[str, tuple[pd.Series | None, str | None]] = {}

        def bars(qsym: str) -> tuple[pd.Series | None, str | None]:
            if qsym not in cache:
                cache[qsym] = self._bars(qsym, start)
            return cache[qsym]

        out: list[dict] = []
        for h in views:
            bench = BETA_BENCHMARKS.get((h.asset_class, h.currency))
            qsym = quote_symbol(h.symbol, Currency(h.currency))
            if bench is None or qsym == bench or h.symbol == bench:
                continue
            item = {
                "symbol": h.symbol,
                "benchmark": bench,
                "window": "1y",
                "beta": None,
                "r2": None,
                "rows": 0,
                "reason": None,
            }
            y, y_err = bars(qsym)
            x, x_err = bars(bench)
            if y is None or x is None:
                item["reason"] = f"{qsym if y is None else bench}: {y_err or x_err}"
                out.append(item)
                continue
            b = engine.beta(y.pct_change().dropna(), x.pct_change().dropna())
            if b is None:
                item["reason"] = "겹치는 날이 60일보다 적어 계산하지 않았습니다"
            else:
                item.update({"beta": b.beta, "r2": b.r2, "rows": b.rows})
            out.append(item)
        return out

    def _flows(self, txs: Sequence[Transaction]) -> pd.Series:
        """Net won that entered the portfolio per day (buys positive, sells negative), at the
        rate the ledger itself used for each trade."""
        fx_on = self.market.usd_krw_lookup(txs[0].trade_date - timedelta(days=10))
        flows = cash_flows(txs, fx_on)
        return _series((float(f.amount_krw) for f in flows), (f.date for f in flows))

    def _actual(self, today: date) -> tuple[dict | None, str | None]:
        """Drawdown and kill-switch triggers of the real value curve with deposits taken out
        (`twr_index`), for information: it never trips the switch (D-027).

        Fails closed (None plus the reason) while a trade fails the 20x price rule, since its
        deposit would read as an impossible one-day loss, and when the engine refuses the
        curve (a day with `1 + r <= 0`); the reason is shown as it is."""
        txs = self._transactions()
        if not txs:
            return None, None
        suspicious = self._suspicious_trades(txs)
        if suspicious:
            symbols = ", ".join(sorted({t.symbol for t in suspicious}))
            return None, SUSPICIOUS_ACTUAL_KO.format(n=len(suspicious), symbols=symbols)
        points = self.portfolio.history()
        if len(points) < 2:
            return None, "자산 추이가 2일 미만이라 계산하지 않았습니다"
        values = _series((p.market_value_krw for p in points), (p.date for p in points))
        try:
            index = engine.twr_index(values, self._flows(txs))
        except ValueError as exc:
            return None, str(exc)
        limits = RiskLimits.from_settings(self.settings)
        peak = float(index.cummax().iloc[-1])
        current = 1.0 - float(index.iloc[-1]) / peak if peak > 0 else 0.0
        triggers = kill_switch_triggers(index, limits)
        since = today - timedelta(days=365)
        return {
            "since": points[0].date,
            "points": len(points),
            "twr_max_drawdown_pct": max_drawdown(index.to_numpy()) * 100,
            "current_drawdown_pct": max(current, 0.0) * 100,
            "daily_loss_breaches_1y": sum(
                1 for t in triggers if t.reason_code == "daily_loss" and t.date >= since
            ),
            "drawdown_breaches_1y": sum(
                1 for t in triggers if t.reason_code == "max_drawdown" and t.date >= since
            ),
            "limit_drawdown_pct": limits.max_drawdown * 100,
            "limit_daily_loss_pct": limits.daily_loss_limit * 100,
        }, None

    # --- before a buy and what-if weights (D-039) -----------------------------------------

    @staticmethod
    def _resolve(raw: str) -> str:
        """The ledger's symbol for what the user typed ("btc" and "KRW-BTC" → "BTC-USD",
        " aapl " → "AAPL"). No network. A malformed ticker, a coin outside the four, or a
        won market the app does not support is a 422. An empty box asks for a symbol."""
        if not raw.strip():
            raise DomainError(engine.INPUT_SYMBOL_EMPTY_KO, code="invalid_symbol")
        try:
            symbol = base_symbol(resolve_symbol(raw))
        except UnsupportedSymbolError as exc:
            raise DomainError(
                PRETRADE_BAD_SYMBOL_KO.format(symbol=raw.strip()), code="invalid_symbol"
            ) from exc
        if symbol.startswith("KRW-"):
            # An Upbit market other than the four would be priced in won and read as dollars.
            raise DomainError(
                PRETRADE_BAD_SYMBOL_KO.format(symbol=raw.strip()), code="invalid_symbol"
            )
        return symbol

    def pretrade(self, symbol: str, amount_krw: float) -> dict:
        """The before-buy check ("사기 전 확인"): where the holdings would stand against the
        user's own policy right after putting `amount_krw` into `symbol` at today's price
        (`engine.pretrade_check`), plus the price and roughly how many units that buys.
        Arithmetic only: no forecast, no advice, nothing placed and nothing stored.

        The amount and the ticker's shape are checked before anything reaches a provider. A
        symbol already held keeps its trade currency; a coin not held is priced on Upbit in
        won (that is where new coin buys are recorded) and a stock in dollars. A ticker the
        provider does not know is a 404, never a silent pass."""
        try:
            amount = float(amount_krw)
        except (TypeError, ValueError) as exc:
            raise DomainError(PRETRADE_AMOUNT_KO, code="invalid_amount") from exc
        if not (math.isfinite(amount) and 0 < amount <= PRETRADE_MAX_KRW):
            raise DomainError(PRETRADE_AMOUNT_KO, code="invalid_amount")
        resolved = self._resolve(symbol)
        asset_class = _asset_class(asset_type_of(resolved))

        today = self.today()
        policy = self._policy_obj(self.get_policy())
        cash = self._cash_record(self.get_cash())
        fx_now = self._fx_now()
        cash_krw = cash.total_krw(fx_now) if cash is not None else None
        _, views = self._holding_views()
        held = next((h for h in views if h.symbol == resolved), None)
        if held is not None:
            currency, price, price_krw = held.currency, held.price, held.price_krw
        else:
            currency = "KRW" if asset_class == "crypto" else "USD"
            try:
                price = float(
                    self.market.get_quote(quote_symbol(resolved, Currency(currency))).price
                )
            except SymbolNotFoundError as exc:
                raise NotFoundError(
                    PRETRADE_UNKNOWN_SYMBOL_KO.format(symbol=resolved), code="unknown_symbol"
                ) from exc
            price_krw = price if currency == "KRW" else price * fx_now
        if not (math.isfinite(price_krw) and price_krw > 0):
            raise DomainError(PRETRADE_NO_PRICE_KO.format(symbol=resolved), code="no_price")

        limits = policy.limits(RiskLimits.from_settings(self.settings))
        rule = self.rules.get_settings().resolve(resolved, asset_class)
        cut_loss_pct = float(rule.cut_loss_pct)
        # With nothing held the rule check has nothing to add up (the engine takes 0).
        check = self.rules.check_all() if views else None
        total_risk = check["total_risk_pct_equity"] if check is not None else None
        stop_basis = (
            _stop_basis(check, resolved, fx_now) if held is not None and check is not None else None
        )
        # Held symbols the rule check puts under their stop lines (the home count's field),
        # and the symbols the rebalance of this same standard reduces (ISSUE-097).
        held_symbols = {h.symbol for h in views}
        below_stop_symbols = (
            [
                c["symbol"]
                for c in check["checks"]
                if c.get("below_stop") and c["symbol"] in held_symbols
            ]
            if check is not None
            else []
        )
        try:
            reduce_symbols = engine.rebalance_reduces(views, cash_krw, policy, limits)
            result = engine.pretrade_check(
                views,
                cash_krw,
                policy,
                lambda s: limits.symbol_cap(s) * 100,
                symbol=resolved,
                asset_class=asset_class,
                currency=currency,
                buy_krw=amount,
                cut_loss_pct=cut_loss_pct,
                total_risk_pct_equity=total_risk,
                stop_basis=stop_basis,
                below_stop_symbols=below_stop_symbols,
                reduce_symbols=reduce_symbols,
            )
        except engine.InputError as exc:
            raise DomainError(exc.message_ko, code="invalid_pretrade") from exc
        except ValueError as exc:
            log.warning("Before-buy check refused by the engine: %s", exc)
            raise DomainError(PRETRADE_FAILED_KO, code="invalid_pretrade") from exc

        caveats = list(result.caveats)
        # A caveat that is about one line of the check is also handed out by that line's code,
        # so the screen can print it beside the line (V-3) instead of only in the small print.
        line_notes: dict[str, list[str]] = {}
        if check is not None and check["skipped"]:
            skipped = ", ".join(s["symbol"] for s in check["skipped"])
            note = PRETRADE_SKIPPED_KO.format(symbols=skipped)
            caveats.insert(0, note)
            line_notes.setdefault("total_risk", []).append(note)
        cash_stale = cash.stale(today, CASH_STALE_DAYS) if cash is not None else False
        if cash is not None and cash_stale and cash.as_of is not None:
            note = PRETRADE_CASH_STALE_KO.format(days=(today - cash.as_of).days)
            caveats.insert(0, note)
            line_notes.setdefault("cash", []).append(note)
        if held is None:
            # A first buy's stop line still comes from the recent high before the buy, so a
            # buy far below it can show "고점에서 내려옴" on day one. Said beside the stop line,
            # in "거래일" for a stock and "일" for a coin (ISSUE-075).
            line_notes.setdefault("total_risk", []).append(
                engine.pretrade_new_symbol_trail_ko(
                    int(rule.trailing_lookback_days),
                    f"{float(rule.trailing_drop_pct):g}",
                    asset_class,
                )
            )

        labels = engine.PRETRADE_STATUS_LABELS_KO
        outside = [self._already_outside(c) for c in result.checks]
        if sum(outside) != result.already_outside:
            # The per-line flag and the engine's own count must tell the same story, or the
            # screen would list other lines than the number it prints above them.
            raise DomainError(
                "사기 전 확인을 계산할 수 없습니다: 이미 기준 밖인 항목 수가 맞지 않습니다 "
                f"(항목 {sum(outside)}개, 합계 {result.already_outside}개)",
                code="invalid_pretrade",
            )
        out = asdict(result) | {
            "as_of": today,
            "price": price,
            "price_krw": price_krw,
            "approx_qty": amount / price_krw,
            "usd_krw": fx_now,
            "policy_set": self.policy_set(),
            "cash_as_of": cash.as_of if cash is not None else None,
            "cash_stale": cash_stale,
            "checks": [
                asdict(c)
                | {
                    "status_label_ko": labels[c.status],
                    # Names the line's own figure ("이 매수로 비중이 커져요"), V-4.
                    "effect_label_ko": engine.pretrade_effect_label_ko(
                        c.code, c.effect, c.passed_target
                    ),
                    "already_outside": flag,
                }
                for c, flag in zip(result.checks, outside, strict=True)
            ],
            "classes": [asdict(c) for c in result.classes],
            "status_label_ko": labels[result.status],
            "status_from_buy_label_ko": labels[result.status_from_buy],
            "counts": {
                s: sum(1 for c in result.checks if c.status == s)
                for s in ("over", "warn", "unknown", "ok")
            },
            "caveats": caveats,
            "line_notes_ko": line_notes,
            "price_facts": self._price_facts(resolved, currency, amount, today),
            "disclaimer_ko": engine.DISCLAIMER_KO,
            "checked_at": self.now(),
        }
        bad = _non_finite(out)
        if bad is not None:
            raise DomainError(
                f"사기 전 확인의 계산 결과가 숫자로 나오지 않았습니다 ({bad})",
                code="invalid_pretrade",
            )
        return out

    # Days of closes asked for: the year `price_facts` reads, plus room for the recent change
    # at the start of it and for holidays.
    PRICE_FACTS_FETCH_DAYS = engine.PRICE_FACTS_YEAR_DAYS + 45

    def price_facts_for(
        self, symbol: str, currency: str, amount: float, today: date
    ) -> tuple[engine.PriceFacts | None, str | None]:
        """`engine.price_facts` on the symbol's final daily closes in its trade currency's
        market. The won amounts come from the won closes (Upbit won closes for a won coin;
        otherwise the close times that day's USD/KRW, the last rate on or before it). The
        change, the "급등 뒤 매수" flag and the distance from the high come from the closes
        the habit check (`_habits` → `chasing_buys`) reads: the trade-currency adjusted
        closes, so "N% 올랐어요" for a dollar stock is the dollar chart's move, not the rate's,
        and a buy the card names is the one the habit check would count. A won coin's two
        series are the same Upbit closes. Yahoo closes are split-adjusted, so a split does not
        show as a fall. `(None, reason)` when the closes cannot be had or the engine refuses
        them; never a proxy symbol."""
        start = today - timedelta(days=self.PRICE_FACTS_FETCH_DAYS)
        qsym = quote_symbol(symbol, Currency(currency))
        closes, err = self._bars(qsym, start, adjusted=False)
        if closes is None:
            return None, err or "시세 없음"
        trade_rows: list[tuple[date, float]]
        if qsym.startswith("KRW-"):
            trade_rows = [(ts.date(), float(v)) for ts, v in closes.items()]
            rows = trade_rows
        else:
            trade, trade_err = self._bars(qsym, start)
            if trade is None:
                return None, trade_err or "시세 없음"
            trade_rows = [(ts.date(), float(v)) for ts, v in trade.items()]
            fx, fx_err = self._bars(FX_USDKRW, start - timedelta(days=10))
            if fx is None:
                return None, f"환율 {fx_err}"
            rate = fx.reindex(fx.index.union(closes.index)).sort_index().ffill()
            won = (closes * rate.reindex(closes.index)).dropna()
            rows = [(ts.date(), float(v)) for ts, v in won.items()]
        try:
            return engine.price_facts(
                rows,
                amount,
                today=today,
                closes_trade=trade_rows,
                # Only a dollar-traded symbol's won figures went through a rate; a won coin's two
                # series are one Upbit series, with no rate sentence.
                fx_converted=not qsym.startswith("KRW-"),
                # "20거래일" for a stock, "20일" for a coin (it trades every day), by asset
                # class: a coin bought in dollars is still a coin.
                day_unit=engine.day_unit_ko(_asset_class(asset_type_of(symbol))),
            ), None
        except ValueError as exc:
            log.warning("Coach: price facts for %s refused: %s", symbol, exc)
            return None, "가격 기록이 맞지 않아 계산하지 못했어요"

    def _price_facts(self, symbol: str, currency: str, amount: float, today: date) -> dict:
        """The "이 종목의 지난 가격" part of the before-buy check (`price_facts_for`).
        Facts about the past only. When the closes cannot be had the answer is
        `usable=false` with the reason, never an error for the whole check."""
        facts, err = self.price_facts_for(symbol, currency, amount, today)
        if facts is None:
            return {
                "usable": False,
                "reason_ko": f"지난 가격을 불러오지 못했어요: {err}",
                "as_of": None,
                "change_rows": engine.CHASING_LOOKBACK,
                "chasing": False,
                "sentences_ko": [],
                "caveats_ko": [engine.PRICE_FACTS_CAVEAT_KO],
            }
        return {
            "usable": facts.usable,
            "reason_ko": facts.reason_ko,
            "as_of": facts.as_of,
            "change_rows": facts.change_rows,
            "chasing": facts.chasing,
            "sentences_ko": list(facts.sentences_ko),
            "caveats_ko": list(facts.caveats_ko),
        }

    @staticmethod
    def _already_outside(c: engine.PretradeItem) -> bool:
        """Whether a line is one of those `PretradeCheck.already_outside` counts: outside
        the policy before the buy and after it, and known not to be made worse by it (an
        "unknown" effect is not that, ISSUE-128). The engine keeps
        only the count, so the line is read back from its own fields the way the engine
        defines them: every line, a class band included, is outside when its status is
        "over" (a class outside its band after the buy is "over" even when the buy brings it
        nearer the target; that is its `effect` "better"), and `status_before` is "over"
        exactly when it was outside before. `pretrade` refuses to answer if these flags do
        not add up to the engine's count."""
        if c.status_before != "over" or c.effect in ("worse", "unknown"):
            return False
        return c.status == "over"

    def what_if(self, symbols: Sequence[str], weights_pct: Sequence[float]) -> dict:
        """The what-if ("비중을 바꿔 보면"): today's weights and the ones typed in, each run
        through the diagnosis windows (`engine.risk_window` on the same frame, the same
        equity). Only how much the mix moved and its deepest fall: no return figure, so no
        weight choice can read as the one that "would have earned more" (D-039 §4).

        Held symbols only (a symbol not held is a 422, never added); a held symbol left out
        counts as 0 and whatever the weights leave under 100 is cash at zero return."""
        if not symbols or len(symbols) != len(weights_pct):
            raise DomainError(
                WHAT_IF_COUNT_KO.format(symbols=len(symbols), weights=len(weights_pct)),
                code="invalid_what_if",
            )
        if len(symbols) > WHAT_IF_MAX_SYMBOLS:
            raise DomainError(
                WHAT_IF_TOO_MANY_KO.format(n=WHAT_IF_MAX_SYMBOLS), code="invalid_what_if"
            )
        chosen: dict[str, float] = {}
        for raw, weight in zip(symbols, weights_pct, strict=True):
            symbol = self._resolve(raw)
            if symbol in chosen:
                raise DomainError(
                    WHAT_IF_DUPLICATE_KO.format(symbol=symbol), code="invalid_what_if"
                )
            try:
                value = float(weight)
            except (TypeError, ValueError):
                value = math.nan
            if not (math.isfinite(value) and 0.0 <= value <= 100.0):
                raise DomainError(
                    WHAT_IF_RANGE_KO.format(symbol=engine.display_symbol(symbol)),
                    code="invalid_what_if",
                )
            chosen[symbol] = value
        total = sum(chosen.values())
        if total > 100.0 + engine.WHAT_IF_SUM_TOL:
            # The engine's own check and message (same `.10g` format as the engine, so a sum
            # such as 100.0000004 is not printed as "100"), run before the ledger is priced.
            raise DomainError(
                engine.WHAT_IF_OVER_100_KO.format(total=f"{total:.10g}"), code="invalid_what_if"
            )

        today = self.today()
        cash = self._cash_record(self.get_cash())
        cash_krw = cash.total_krw(self._fx_now()) if cash is not None else None
        _, views = self._holding_views()
        if not views:
            raise DomainError(WHAT_IF_EMPTY_KO, code="invalid_what_if")
        held = [h.symbol for h in views]
        # The engine's own refusals, asked here first so the sentence comes from its Korean
        # constants and never from an exception's text (ISSUE-086).
        unknown = [s for s in chosen if s not in held]
        if unknown:
            names = ", ".join(engine.display_symbol(s) for s in unknown)
            raise DomainError(
                engine.WHAT_IF_UNKNOWN_SYMBOL_KO.format(symbols=names), code="invalid_what_if"
            )
        if not any(v > 0 for v in chosen.values()):
            raise DomainError(engine.WHAT_IF_ALL_ZERO_KO, code="invalid_what_if")
        try:
            chosen_weights = engine.what_if_weights(chosen, held)
        except engine.InputError as exc:
            raise DomainError(exc.message_ko, code="invalid_what_if") from exc
        except ValueError as exc:
            log.warning("what-if weights refused by the engine: %s", exc)
            raise DomainError(WHAT_IF_INVALID_KO, code="invalid_what_if") from exc

        exp = engine.exposure(views, cash_krw)
        current = {x.symbol: x.weight_pct for x in engine.weights(views, cash_krw)}
        current_invested = sum(current.values())
        returns, grid, ppy, data_caveats = self._past_returns(views, today)
        windows = []
        for name, days in WINDOWS:
            cut = self._cut(returns, days, today)
            windows.append(
                {
                    "name": name,
                    "current": self._side(
                        self._window(cut, name, current, exp.equity_krw, ppy, grid)
                    ),
                    "what_if": self._side(
                        self._window(
                            cut, name, chosen_weights.weights_pct, exp.equity_krw, ppy, grid
                        )
                    ),
                }
            )
        return {
            "as_of": today,
            "equity_krw": exp.equity_krw,
            "cash_known": cash is not None,
            "weights": [
                {
                    "symbol": s,
                    "current_pct": current.get(s, 0.0),
                    "what_if_pct": chosen_weights.weights_pct[s],
                }
                for s in chosen_weights.weights_pct
            ],
            "invested_pct": chosen_weights.invested_pct,
            "cash_pct": chosen_weights.cash_pct,
            "current_invested_pct": current_invested,
            "current_cash_pct": max(100.0 - current_invested, 0.0),
            "windows": windows,
            "caveats": [
                WHAT_IF_ONLY_SWING_KO,
                engine.PAST_CAVEAT_KO,
                engine.WHAT_IF_CASH_NOTE_KO,
                *data_caveats,
            ],
            "disclaimer_ko": engine.DISCLAIMER_KO,
        }

    @staticmethod
    def _side(w: RiskWindow) -> dict:
        """The what-if view of a window: how much the mix moved and its deepest fall, with
        what the figures rest on."""
        return {
            "annual_vol_pct": w.annual_vol_pct,
            "swing_1sigma_krw": w.swing_1sigma_krw,
            "max_drawdown_pct": w.max_drawdown_pct,
            "drawdown_peak": w.drawdown_peak,
            "drawdown_trough": w.drawdown_trough,
            "peak_at_window_start": w.peak_at_window_start,
            "rows": w.rows,
            "start": w.start,
            "end": w.end,
            "coverage_pct": w.coverage_pct,
            "excluded": [asdict(e) for e in w.excluded],
            "usable": w.usable,
            "reason": w.reason,
        }

    # --- rebalancing -----------------------------------------------------------------------

    def rebalance(self) -> dict:
        """The orders a move to the policy's targets would mean, over the current holdings
        only, checked against the limits the way paper trading checks them, and down to the
        caps whatever the allowed difference (ISSUE-126). An increase of a symbol the rule
        check puts under its stop line says so on its row (`note_ko`, ISSUE-132). Nothing is
        placed; fees are 0 and the UI says so."""
        policy = self._policy_obj(self.get_policy())
        cash = self._cash_record(self.get_cash())
        fx_now = self._fx_now()
        cash_krw = cash.total_krw(fx_now) if cash is not None else None
        _, views = self._holding_views()
        headline = {
            "headline_ko": engine.REBALANCE_HEADLINE_KO,
            "disclaimer_ko": engine.DISCLAIMER_KO,
            "band_pt": policy.rebalance_band_pt,
            "cash_known": cash is not None,
        }
        if not views:
            return headline | {
                "empty": True,
                "equity_krw": cash_krw or 0.0,
                "class_targets": {},
                "unallocated_pct": 0.0,
                "cash_kept": False,
                "targets": [],
                "orders": [],
                "after": None,
                "notes": ["보유 종목이 없어 비교할 비중이 없습니다."],
            }

        limits = policy.limits(RiskLimits.from_settings(self.settings))
        plan = engine.construct_targets(
            views, policy, limits, cash_known=cash is not None, cash_krw=cash_krw
        )
        book = Book(cash_krw or 0.0, {h.symbol: h.value_krw for h in views})
        decisions = engine.rebalance_plan(book, plan, limits, policy.rebalance_band_pt)
        # The rule check is asked only when there is an increase to remark on.
        under = (
            [c["symbol"] for c in self.rules.check_all()["checks"] if c["below_stop"]]
            if any(d.order.side == "buy" for d in decisions)
            else []
        )
        row_notes = engine.rebalance_order_notes(
            plan, book, decisions, limits, policy.rebalance_band_pt, under
        )
        w = {x.symbol: x for x in engine.weights(views, cash_krw)}
        by_symbol = {h.symbol: h for h in views}
        # Without a cash target each target is a share of what stays invested, so the row shows
        # where the orders stop, not a share of the book before them.
        ends = engine.plan_after(plan, book, decisions)

        targets = []
        for h in views:
            target = ends.targets.get(h.symbol, 0.0) * 100
            current = w[h.symbol].weight_pct
            targets.append(
                {
                    "symbol": h.symbol,
                    "asset_class": h.asset_class,
                    "current_pct": current,
                    "target_pct": target,
                    "drift_pt": current - target,
                    "source": plan.source.get(h.symbol, "remainder"),
                    "capped": h.symbol in ends.capped,
                }
            )

        orders = []
        for d in decisions:
            h = by_symbol[d.order.symbol]
            allowed = d.notional
            qty = None
            if h.price_krw > 0:
                qty = round(allowed / h.price_krw, 4 if h.asset_class == "crypto" else 2)
            realized = None
            if d.order.side == "sell" and h.value_krw > 0:
                realized = allowed * (1.0 - h.cost_basis_krw / h.value_krw)
            orders.append(
                {
                    "symbol": h.symbol,
                    "side": d.order.side,
                    "requested_krw": d.order.notional,
                    "allowed_krw": allowed,
                    "status": d.status,
                    "reasons": list(d.reasons),
                    "labels": [BLOCK_LABELS.get(r, r) for r in d.reasons],
                    "note_ko": row_notes.get(h.symbol),
                    "approx_qty": qty,
                    "price": h.price,
                    "currency": h.currency,
                    "price_krw": h.price_krw,
                    "realized_pnl_krw_if_sold": realized,
                }
            )

        after = engine.book_after(book, decisions)
        equity_after = after.equity
        # The plan's first note is the one line about cash (where the buys' money comes from).
        notes = list(plan.notes)
        notes += engine.rebalance_notes(views, plan, decisions, policy, cash_krw, limits)
        notes.append(FEES_CAVEAT_KO)
        return headline | {
            "empty": False,
            "equity_krw": book.equity,
            "class_targets": dict(plan.class_targets),
            "unallocated_pct": plan.unallocated_pct,
            "cash_kept": plan.cash_kept,
            "targets": targets,
            "orders": orders,
            "after": {
                "weights": [
                    {"symbol": s, "weight_pct": v / equity_after * 100 if equity_after > 0 else 0.0}
                    for s, v in after.positions.items()
                ],
                "cash_krw": after.cash,
                "cash_pct": after.cash / equity_after * 100
                if cash is not None and equity_after > 0
                else None,
            },
            "notes": notes,
        }

    # --- habits in the trade log -----------------------------------------------------------

    def _fx_lookup(self, txs: Sequence[Transaction]) -> Callable[[date], Decimal] | None:
        """One USD/KRW lookup for the whole ledger (from 10 days before the first trade), or
        None when the rate history cannot be read; the caller then leaves `fx_krw` empty and
        counts those trades instead of guessing a rate."""
        if not any((t.currency or Currency.USD) == Currency.USD for t in txs):
            return None
        try:
            return self.market.usd_krw_lookup(txs[0].trade_date - SUSPICIOUS_LOOKBACK)
        except (MarketDataError, SymbolNotFoundError):
            return None

    def _trade_views(
        self, txs: Sequence[Transaction], events: Iterable[CorporateAction]
    ) -> tuple[list[TradeView], int]:
        """Every trade with the position state just before it, from one replay of the ledger
        (`ledger.timeline`, confirmed splits included). Average costs are in the trade's own
        currency: the ledger's dollar cost for USD trades, its exact won cost for KRW ones.

        Also fills the learn-coach fields (D-034): the fee in the trade currency, the won
        rate the ledger used for the trade (`trade_fx`: the recorded rate, else that day's
        market rate; 1.0 for KRW trades), the record's origin and the note. Returns the views
        and how many USD trades got no rate (`fx_krw=None`)."""
        fx_on = self._fx_lookup(txs)
        positions: dict[str, Position] = {}
        views: list[TradeView] = []
        fx_missing = 0
        for item in timeline(txs, events):
            if isinstance(item, CorporateAction):
                pos = positions.get(item.symbol)
                if pos is not None:
                    pos.apply_action(item)
                continue
            pos = positions.setdefault(item.symbol, Position(item.symbol, item.asset_type))
            currency = item.currency or Currency.USD
            qty_before = float(pos.quantity)
            avg_before: float | None = None
            if pos.quantity > ZERO:
                avg_before = float(pos.avg_cost_krw if currency == Currency.KRW else pos.avg_cost)
            pos.apply(item)
            fx_krw: float | None
            if currency == Currency.KRW:
                fx_krw = 1.0
            elif fx_on is not None:
                fx_krw = float(trade_fx(item, fx_on))
            else:
                fx_krw = None
                fx_missing += 1
            views.append(
                TradeView(
                    id=item.id,
                    symbol=item.symbol,
                    asset_class=_asset_class(item.asset_type),
                    side=item.side.value,
                    date=item.trade_date,
                    quantity=float(item.quantity),
                    price=float(item.price),
                    currency=currency.value,
                    avg_cost_before=avg_before,
                    qty_before=qty_before,
                    fee=float(item.fee or 0),
                    fx_krw=fx_krw,
                    origin=_origin(item.note),
                    note=item.note,
                    # The import wrote "매수일 추정": the date is a rough pick (ISSUE-069).
                    date_estimated=item.note == IMPORT_NOTE_ESTIMATED,
                )
            )
        return views, fx_missing

    def trade_views(self) -> list[TradeView]:
        """The whole ledger as engine views (see `_trade_views`), for the learn service."""
        views, _ = self._trade_views(self._transactions(), confirmed_events(self.db))
        return views

    def suspicious_ids(self) -> frozenset[int]:
        """Ids of the trades that fail the 20x price rule (`_suspicious_trades`)."""
        return frozenset(t.id for t in self._suspicious_trades(self._transactions()))

    def _habits(self, today: date) -> Habits:
        """One pass over the ledger and the last year's bars: the engine's habit flags, the
        monthly counts and the positions below their stop. `patterns()` and the learn
        service's evidence both read this, so their counts agree (D-034)."""
        window_start = today - timedelta(days=PATTERN_WINDOW_DAYS)
        txs = self._transactions()
        holdings, views = self._holding_views()
        rules = self.rules.get_settings()
        if not txs:
            return Habits(
                window_start=window_start,
                trades=[],
                recent=[],
                closes={},
                missing=[],
                chasing=[],
                skipped=0,
                averaging=[],
                rebuys=[],
                counts=[],
                busy=[],
                lag=[],
                holdings=holdings,
                views=views,
                rules=rules,
            )

        trades, fx_missing = self._trade_views(txs, confirmed_events(self.db))
        recent = [t for t in trades if t.date >= window_start]

        # Closes in each trade's currency for the symbols traded recently or still held.
        symbols: dict[str, str] = {t.symbol: t.currency for t in recent}
        for h in views:
            symbols.setdefault(h.symbol, h.currency)
        closes: dict[str, pd.Series] = {}
        missing: list[str] = []
        for symbol, cur in symbols.items():
            s, _ = self._bars(
                quote_symbol(symbol, Currency(cur)), window_start - PATTERN_BARS_MARGIN
            )
            if s is None:
                missing.append(symbol)
            else:
                closes[symbol] = s

        def cut_pct_of(symbol: str, asset_class: str) -> float:
            return float(rules.resolve(symbol, asset_class).cut_loss_pct)  # type: ignore[arg-type]

        chasing, skipped = engine.chasing_buys(recent, closes)
        averaging = engine.averaging_down_below_cut(recent, cut_pct_of)
        rebuys = engine.quick_rebuy_after_loss(recent)
        counts = engine.monthly_trade_counts(trades)
        busy = engine.overtrading(counts)
        positions = [
            (
                h.symbol,
                float(h.avg_cost_krw if h.currency == Currency.KRW else h.avg_cost),
                cut_pct_of(h.symbol, _asset_class(h.asset_type)),
            )
            for h in holdings
        ]
        lag = engine.rule_lag(positions, closes)
        return Habits(
            window_start=window_start,
            trades=trades,
            recent=recent,
            closes=closes,
            missing=missing,
            chasing=chasing,
            skipped=skipped,
            averaging=averaging,
            rebuys=rebuys,
            counts=counts,
            busy=busy,
            lag=lag,
            holdings=holdings,
            views=views,
            rules=rules,
            fx_missing=fx_missing,
        )

    def patterns(self) -> dict:
        """Habits in the last year of trades, each as a count with the trades behind it, plus
        held positions sitting below their stop-loss. Not a signal; the user's own rules
        (`rule_settings`) supply the stop-loss percentages."""
        today = self.today()
        h = self._habits(today)
        base = {"window_start": h.window_start, "window_end": today}
        if not h.trades:
            return base | {
                "empty": True,
                "trades_considered": 0,
                "trades_without_bars": 0,
                "trades_date_estimated": 0,
                "patterns": [],
                "monthly": [],
                "rule_lag": [],
                "caveats": ["거래 기록이 없습니다."],
            }

        currency_of = {x.symbol: x.currency.value for x in h.holdings}
        class_of = {x.symbol: _asset_class(x.asset_type) for x in h.holdings}

        def pattern(code: str, flags: Sequence[engine.Flag], months: Sequence[str] = ()) -> dict:
            return {
                "code": code,
                "label_ko": engine.PATTERN_LABELS_KO[code],
                "count": len(flags) if flags else len(months),
                "detail": PATTERN_DETAILS_KO[code],
                "trades": [asdict(f) for f in flags],
                "months": list(months),
            }

        # No "업로드일" caveat any more: an import's date is the one picked in "대략 언제
        # 샀어요?", and imported holdings are left out of the checks below and counted (ISSUE-076).
        caveats = ["거래 기록에서 집계한 패턴이며, 예측이나 신호가 아닙니다."]
        if h.missing:
            skipped = ", ".join(sorted(map(engine.display_symbol, h.missing)))
            caveats.append(f"시세를 받지 못해 건너뛴 종목: {skipped}")
        # Buys with a roughly picked date are among `trades_without_bars` (the engine leaves
        # them out of date-based checks); they are also counted apart so the screen can say so.
        estimated = engine.count_date_estimated(h.recent)
        note = engine.date_estimated_note_ko(estimated)
        if note is not None:
            caveats.append(note)
        # Imported holdings (a picture of one day, not a decision made then) are left out of
        # every habit here; say how many, as the learning page does.
        imported = engine.imported_note_ko(engine.count_imported(h.recent))
        if imported is not None:
            caveats.append(imported)
        return base | {
            "empty": False,
            "trades_considered": len(h.recent),
            "trades_without_bars": h.skipped,
            "trades_date_estimated": estimated,
            "patterns": [
                pattern("chasing_buy", h.chasing),
                pattern("averaging_down_below_cut", h.averaging),
                pattern("quick_rebuy_after_loss", h.rebuys),
                pattern("overtrading", [], [m.month for m in h.busy]),
            ],
            "monthly": [asdict(m) for m in h.counts],
            "rule_lag": [
                asdict(f)
                | {
                    "currency": currency_of.get(f.symbol, "USD"),
                    # "N거래일째" for a stock, "N일째" for a coin (ISSUE-075).
                    "day_unit_ko": engine.day_unit_ko(class_of.get(f.symbol, "stock")),
                }
                for f in h.lag
            ],
            "caveats": caveats,
        }

    # --- monthly review --------------------------------------------------------------------

    @staticmethod
    def _parse_month(month: str | None, today: date) -> tuple[int, int]:
        if month is None:
            return today.year, today.month
        m = MONTH_RE.match(month)
        # What was typed is not repeated back, and the format is said by example (ISSUE-096).
        if m is None or int(m.group(1)) < 1 or not 1 <= int(m.group(2)) <= 12:
            raise DomainError(MONTH_FORMAT_KO, code="invalid_month")
        return int(m.group(1)), int(m.group(2))

    @staticmethod
    def _months(first: date, today: date) -> list[str]:
        """Calendar months from `first`'s to `today`'s, newest first."""
        out: list[str] = []
        year, month = today.year, today.month
        while (year, month) >= (first.year, first.month):
            out.append(f"{year:04d}-{month:02d}")
            year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        return out

    def review(self, month: str | None = None) -> dict:
        """One calendar month: the value change split into cash put in and market result,
        realized P&L and dividends from the ledger, the same money in SPY and BTC, the
        trades made and the ones a habit check flagged."""
        today = self.today()
        year, m = self._parse_month(month, today)
        first_day = date(year, m, 1)
        if first_day > today:
            raise DomainError(MONTH_NOT_YET_KO, code="invalid_month")
        next_month = date(year + (m == 12), m % 12 + 1, 1)
        start = first_day - timedelta(days=1)
        end = min(next_month - timedelta(days=1), today)
        key = _month_key(first_day)

        txs = self._transactions()
        base = {"month": key, "start": start, "end": end}
        if not txs:
            return base | {
                "empty": True,
                "start_point": None,
                "end_point": None,
                "start_value_krw": 0.0,
                "end_value_krw": 0.0,
                "change_krw": 0.0,
                "contributions_krw": 0.0,
                "market_pnl_krw": 0.0,
                "realized_pnl_krw": 0.0,
                "dividends_krw": 0.0,
                "benchmarks": [],
                "trades": {"buys": 0, "sells": 0},
                "flagged_trades": [],
                "flags_counted": True,
                "suspicious_trades": 0,
                "violations_now": 0,
                "months_available": [key],
                "caveats": ["거래 기록이 없습니다."],
            }

        # My curve and the benchmarks on one grid; `compare` runs history() once for both.
        comparison = self.benchmarks.compare(list(REVIEW_BENCHMARKS), start)
        flows = self._flows(txs)
        review: engine.PeriodReview | None = None
        if comparison.mine:
            history = _series(
                (p.market_value_krw for p in comparison.mine), (p.date for p in comparison.mine)
            )
            try:
                review = engine.period_review(history, flows, start, end)
            except ValueError:
                review = None
        change = review.change_krw if review is not None else 0.0

        fx_on = self.market.usd_krw_lookup(txs[0].trade_date - timedelta(days=10))
        events = confirmed_events(self.db)
        at_end = build_positions(txs, as_of=end, fx_on=fx_on, events=events)
        at_start = build_positions(txs, as_of=start, fx_on=fx_on, events=events)

        def total(positions: Mapping[str, Position], attr: str) -> float:
            return float(sum((getattr(p, attr) for p in positions.values()), ZERO))

        benchmarks = []
        for s in comparison.benchmarks:
            before = [p for p in s.points if p.date <= start]
            until = [p for p in s.points if p.date <= end]
            start_value = before[-1].value_krw if before else 0.0
            end_value = until[-1].value_krw if until else 0.0
            benchmarks.append(
                {
                    "symbol": s.symbol,
                    "name_ko": s.name_ko,
                    "start_value_krw": start_value,
                    "end_value_krw": end_value,
                    "change_krw": end_value - start_value,
                    "excess_krw": change - (end_value - start_value),
                }
            )

        in_month = [t for t in txs if first_day <= t.trade_date <= end]
        # Habit flags exist only inside the pattern window (today − 1 year); a month that
        # starts before it is not counted at all rather than counted in part (N-COACH-2).
        flags_counted = first_day >= today - timedelta(days=PATTERN_WINDOW_DAYS)
        flagged = (
            [
                f
                for p in self.patterns()["patterns"]
                for f in p["trades"]
                if first_day <= f["date"] <= end
            ]
            if flags_counted
            else []
        )
        # Mis-priced trades up to the end of the month distort the start/end values and the
        # deposits; the ledger facts stay, the caveat comes first (N-COACH-1).
        suspicious = [t for t in self._suspicious_trades(txs) if t.trade_date <= end]
        caveats: list[str] = []
        if suspicious:
            caveats.append(SUSPICIOUS_REVIEW_KO.format(n=len(suspicious)))
        if not flags_counted:
            caveats.append(FLAGS_OUTSIDE_WINDOW_KO)
        caveats += [BENCHMARK_CAVEAT_KO, FEES_CAVEAT_KO, IMPORTED_DATES_CAVEAT_KO]
        return base | {
            "empty": False,
            "start_point": review.start_point if review is not None else None,
            "end_point": review.end_point if review is not None else None,
            "start_value_krw": review.start_value_krw if review is not None else 0.0,
            "end_value_krw": review.end_value_krw if review is not None else 0.0,
            "change_krw": change,
            "contributions_krw": review.contributions_krw if review is not None else 0.0,
            "market_pnl_krw": review.market_pnl_krw if review is not None else 0.0,
            "realized_pnl_krw": total(at_end, "realized_pnl_krw")
            - total(at_start, "realized_pnl_krw"),
            "dividends_krw": total(at_end, "dividends_krw") - total(at_start, "dividends_krw"),
            "benchmarks": benchmarks,
            "trades": {
                "buys": sum(1 for t in in_month if t.side == Side.BUY),
                "sells": sum(1 for t in in_month if t.side == Side.SELL),
            },
            "flagged_trades": flagged,
            "flags_counted": flags_counted,
            "suspicious_trades": len(suspicious),
            "violations_now": self._violations_now(today),
            "months_available": self._months(txs[0].trade_date, today),
            "caveats": caveats,
        }

    def _violations_now(self, today: date) -> int:
        """Warnings from the weight- and exposure-based checks alone (no bars), for the
        review's headline count."""
        policy = self._policy_obj(self.get_policy())
        cash = self._cash_record(self.get_cash())
        _, views = self._holding_views()
        if not views:
            return 0
        cash_krw = cash.total_krw(self._fx_now()) if cash is not None else None
        limits = policy.limits(RiskLimits.from_settings(self.settings))
        found = engine.violations(
            policy,
            engine.weights(views, cash_krw),
            engine.exposure(views, cash_krw),
            None,
            None,
            cash,
            today,
            KillSwitch(self.db).state().tripped,
            limits,
        )
        return sum(1 for v in found if v.severity == "warn")
