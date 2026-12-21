"""Learning coach evidence: what the user's own trade log shows, with sample sizes (D-034).

This is not a signal (D-027), not a rule check and not a policy check (D-033). It is a
third thing: evidence taken from the user's own records, each line resting on a stated
number of trades over a stated window, paired with the study material that explains the
concept. The ``level`` of each item is the strength of the evidence (``strong`` 뚜렷함 /
``some`` 조금 보임 / ``none`` 걸린 것 없음 / ``insufficient`` 기록 부족), never a grade of the
person: no score, no rank, no personality label. Nothing here says which way a price will
go, nothing places or blocks an order, and the live-trading flag is never read.

Pure functions over the coach's dataclasses: no database, no network, no HTTP, no pandas.
Invalid input fails closed with ValueError (a USD trade without its KRW rate, a sell before
any buy in the series, a trade dated after today) instead of being patched silently.

Wording rule, enforced by ``tests/test_skills.py`` on every ``*_KO`` constant and on every
generated line: none of 추천·사세요·파세요·오를·예상 수익·수익 보장·반드시·확실히·무조건·틀림없이
(``LEARN_DISCLAIMER_KO`` says 보장하지 않습니다, which the rule allows), and none of the grading
words 실력·점수·등급·레벨. Lines carry numbers only; the UI adds no gain/loss colour to them.
Thresholds live in ``SkillThresholds`` (no ``AM_LEARN_*`` settings); tests pass another instance.
"""

import statistics
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.strategy.caps import limit_status
from app.strategy.coach import (
    CLASS_LABELS_KO,
    CLASSES,
    EPS,
    Exposure,
    Flag,
    HoldingView,
    LagFlag,
    MonthCount,
    Policy,
    TradeView,
    _num,
    class_basis,
    concentration,
    date_estimated_note_ko,
    day_unit_ko,
    display_symbol,
    exposure,
    imported_note_ko,
    is_imported,
    stop_total_left_out_ko,
    weights,
)

Level = Literal["strong", "some", "none", "insufficient"]
Outcome = Literal["gain", "loss", "flat"]
TopicsSource = Literal["ranking", "default"]

# Stronger evidence sorts first.
LEVEL_ORDER: dict[str, int] = {"strong": 0, "some": 1, "none": 2, "insufficient": 3}

# --- Korean labels (single source for the service and src/lib/learn.ts) ----------------

LEVEL_LABELS_KO: dict[str, str] = {
    "strong": "뚜렷함",
    "some": "조금 보임",
    "none": "걸린 것 없음",
    "insufficient": "기록 부족",
}
SKILL_LABELS_KO: dict[str, str] = {
    "concentration": "한 곳에 몰림",
    "oversizing": "한 번에 크게 걸기",
    # Holds whether or not a standard was ever chosen (D-040: before that the checks run on
    # "기본 기준(보통)", which the user did not "set").
    "rule_breaking": "점검 기준 어기기",
    "chasing": "급등 뒤 매수",
    "loss_holding": "손실은 오래, 이익은 빨리",
    "cost_blindness": "비용 무시",
    "no_journal": "메모 없는 거래",
    "short_holding": "짧은 보유·잦은 회전",
    "class_drift": "목표 비중에서 벗어남",
}
SKILL_LESSONS: dict[str, tuple[str, ...]] = {
    "concentration": ("diversification-basics",),
    "oversizing": ("position-sizing",),
    "rule_breaking": ("stop-loss-and-rules",),
    "chasing": ("chasing-buys",),
    "loss_holding": ("handling-losses",),
    "cost_blindness": ("costs-fees-fx-tax", "holding-period-turnover"),
    "no_journal": ("trade-journal",),
    "short_holding": ("holding-period-turnover",),
    "class_drift": ("rebalancing-bands",),
}
LEARN_DISCLAIMER_KO = "공부는 판단의 질을 높이지만 수익을 보장하지 않습니다. 투자 조언이 아닙니다."
SAMPLE_KO = "표본 {n}건"

# Caveats attached to an evidence item.
COST_BASIS_PROXY_KO = "매수 당시 평가액이 아니라 투자원금 기준으로 계산했습니다."
NO_FEES_RECORDED_KO = "수수료가 적힌 거래가 절반이 안 돼 비용은 거래가 많았던 달로만 봤어요."
# Neither a standard nor rules saved: the checks ran on the defaults (D-040). Same words as
# the pre-trade note (`src/lib/pretrade.ts` "아직 기준을 고르지 않아 기본 기준(보통)과 견줬어요.").
NO_RULES_KO = "아직 기준을 고르지 않아 기본 기준(보통)으로 봤어요."
NO_POLICY_KO = "아직 기준을 고르지 않아 기본 기준(보통)을 썼어요."
# Class drift without a saved policy: there is no target to drift from.
NO_TARGET_CHOSEN_KO = "아직 목표 비중을 고르지 않았어요"
# Kept for callers that still name it; no evidence line uses it since imports are left out
# of the memo share (an imported holding is not a trade the user could have noted).
IMPORTED_NO_NOTE_KO = "가져온 거래 {n}건은 메모 없이 들어옵니다."
# Every trade the habit would look at came from an import (`coach.imported_note_ko` names
# the count when some trades are the user's own).
IMPORTED_ONLY_KO = (
    "가져오기로 넣은 보유는 그날 가진 것을 옮겨 적은 기록이라 거래 습관을 따질 때 쓰지 "
    "않아요. 앞으로 직접 기록한 거래가 쌓이면 볼 수 있어요"
)
FX_MISSING_SKIPPED_KO = "환율이 없어 비용 계산에서 뺀 거래 {n}건"
CASH_NOT_COMPARED_KO = "현금은 적지 않아 비교에서 뺐어요(주식·코인은 가진 종목 안에서의 비중)"
# A cash target of 0 is "no cash target set" (`coach.cash_is_compared`, ISSUE-109).
CASH_NO_TARGET_KO = "현금은 목표를 정하지 않아 비교에서 뺐어요(주식·코인은 가진 종목 안에서의 비중)"

# Evidence line templates. Numbers only; the UI appends "표본 N건" from `EvidenceLine.n`.
TOP1_LINE_KO = "가장 큰 종목 {sym} 비중 {pct}% (한 종목 최대 비중 {cap}%)"
# The effective number of holdings (1 / Σw²) in words; the line's `value` keeps the exact
# figure. At most `EFFECTIVE_N_WHOLE_TOL` above a whole number it is that number
# (`EFFECTIVE_N_LINE_KO`, 2.04 → "2종목"); otherwise it is "fewer than" the next whole
# number up (`EFFECTIVE_N_UNDER_LINE_KO`, 1.85 and 1.96 → "2종목도 안 되게"), so the words
# never read more spread out than the level judges (rounding 1.96 to "2종목" would).
EFFECTIVE_N_WHOLE_TOL = 0.05
EFFECTIVE_N_LINE_KO = "가진 종목 {count}개 · 비중으로 보면 사실상 {n}종목에 나눠 넣은 것과 같아요"
EFFECTIVE_N_UNDER_LINE_KO = (
    "가진 종목 {count}개 · 비중으로 보면 사실상 {n}종목도 안 되게 나눠 넣은 것과 같아요"
)


def effective_n_line_ko(effective_n: float, count: int) -> str:
    """The concentration line for an effective number of holdings `effective_n` (≥ 0) out of
    `count` holdings: see `EFFECTIVE_N_LINE_KO` / `EFFECTIVE_N_UNDER_LINE_KO`."""
    x = _num("effective_n", effective_n, lo=0.0)
    # One-sided: only a little *above* a whole number reads as that number. Just below it
    # (1.96) is judged "below 2" by the levels, so it must read "2종목도 안 되게".
    whole = int(x)  # floor for x ≥ 0, without importing math
    if x - whole <= EFFECTIVE_N_WHOLE_TOL:
        return EFFECTIVE_N_LINE_KO.format(count=count, n=max(1, whole))
    return EFFECTIVE_N_UNDER_LINE_KO.format(count=count, n=max(1, whole + 1))


CRYPTO_SHARE_LINE_KO = "코인 전체 비중 {pct}% (코인 전체 최대 비중 {cap}%)"
OVERSIZED_LINE_KO = "{n}번 중 {k}번은 매수 뒤 그 종목이 투자원금의 {cap}%를 넘었어요"
# The same when a buy of a symbol with its own cap (a broad index fund) is among them.
OVERSIZED_INDEX_LINE_KO = (
    "{n}번 중 {k}번은 매수 뒤 그 종목이 투자원금의 {cap}%(지수 ETF는 {index_cap}%)를 넘었어요"
)
LARGEST_BUY_LINE_KO = "가장 큰 한 번 매수가 이 기간 매수 총액의 {pct}%"
TOTAL_RISK_LINE_KO = "모든 손절선에 닿으면 잃는 돈 {x}% (손절선 손실 한도 {y}%)"
# With written-down cash the share names its own whole: the holdings, no cash (ISSUE-125).
TOTAL_RISK_CASH_LINE_KO = (
    "모든 손절선에 닿으면 잃는 돈은 현금을 뺀 가진 종목의 {x}% (손절선 손실 한도 {y}%)"
)
AVG_DOWN_LINE_KO = "추가 매수 {n}번 중 손절선 아래 물타기 {k}번"
# Not the home screen's "손절선 아래 N종목" (today's price against the one stop line): this one
# counts the run of daily closes under the average-cost stop line, so its name says "며칠째"
# (ISSUE-099: one name, one meaning).
LAG_LINE_KO = "손절선 아래로 내려간 뒤 며칠째 계속 들고 있는 종목 {k}개 ({detail})"
# `sym` is the name the reader sees (`coach.display_symbol`: "CCC-USD" → "CCC") and `unit`
# the daily-close unit (`coach.day_unit_ko`: "거래일" for a stock, "일" for a coin).
LAG_DETAIL_KO = "{sym} {days}{unit}{more}"
# `rule_lag` counts bars from the start of the range it was given; when every bar was below
# the stop, the run began earlier than that, so the count is a floor (same words as the coach).
LAG_SINCE_START_KO = " 이상(조회 범위 처음부터)"
SUSPICIOUS_EXCLUDED_LINE_KO = "단가 확인이 필요한 거래 {n}건은 비용 계산에서 뺐어요"
# `unit`: "거래일", or "일" when every judged buy was a coin (`chasing_evidence(day_unit=)`).
CHASE_LINE_KO = "{n}번 매수 중 {k}번이 매수 전 {lookback}{unit} 동안 {pct}% 넘게 오른 뒤였어요"
SELL_COUNT_LINE_KO = "손실 매도 {a}건 · 이익 매도 {b}건"
FLAT_SUFFIX_KO = " · 본전 {c}건"
REBUY_LINE_KO = "손실 매도 {n}건 중 {k}건은 {days}일 안에 다시 샀어요"
# The rebuy flags come from the coach's one-year window, so the denominator is the loss sells
# of that same window and the line says so (the span in days, not an assumed "1년").
REBUY_WINDOW_LINE_KO = "최근 {span}일 손실 매도 {n}건 중 {k}건은 {days}일 안에 다시 샀어요"
HOLD_MEDIAN_LINE_KO = "이익 매도까지 중간 보유 {d1}일 vs 손실 매도까지 {d2}일"
FEE_LINE_KO = "거래 비용 합 {fee}원 = 거래 금액의 {pct}%"
FEE_RECORDED_LINE_KO = "수수료가 적힌 거래 {k}건 / {n}건"
BUSY_MONTHS_LINE_KO = "평소보다 2배 넘게 거래한 달 {k}개 ({months})"
NOTE_LINE_KO = "{n}건 중 메모가 있는 거래 {k}건"
TRIP_MEDIAN_LINE_KO = "닫힌 포지션 {n}개의 중간 보유 기간 {d}일"
SHORT_TRIPS_LINE_KO = "{k}개는 {days}일 안에 정리"
OPEN_POSITIONS_LINE_KO = "지금 들고 있는 {detail}"
OPEN_POSITION_DETAIL_KO = "{sym} {days}일째"
# One class against its target; the line joins the classes compared with " · " (a class nobody
# holds, or cash without a target, is not in it).
CLASS_PART_KO = "{cls} {a}% (목표 {b}%)"
CLASS_CURRENT_LINE_KO = "지금 주식 {a}% · 코인 {c}%"


# --- dataclasses ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EvidenceLine:
    """One sentence of evidence with the number behind it and the trades it points to."""

    text_ko: str
    value: float | None = None
    n: int | None = None
    trade_ids: tuple[int, ...] = ()
    symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkillEvidence:
    """Evidence for one habit code. `level` is the strength of the evidence; `sample_n`
    below `min_sample` makes it `insufficient`. `window_start` None means "today's state".
    `severity` orders items within a level and is never shown."""

    code: str
    label_ko: str
    level: Level
    level_ko: str
    sample_n: int
    min_sample: int
    window_start: date | None
    window_end: date
    lines: tuple[EvidenceLine, ...]
    lesson_ids: tuple[str, ...]
    caveat_ko: str | None = None
    excluded_suspicious: int = 0
    severity: float = 0.0


@dataclass(frozen=True)
class SkillThresholds:
    """Boundaries of the evidence levels. Tuples are (some, strong) and inclusive (≥), except
    `note_share`, where a memo share *below* the value is the finding."""

    min_sample: int = 5
    min_sells: int = 4
    min_round_trips: int = 3
    chase_share: tuple[float, float] = (0.15, 0.30)
    oversized_share: tuple[float, float] = (0.10, 0.30)
    avg_down_share_strong: float = 0.20
    rebuy_share_strong: float = 0.50
    hold_ratio: tuple[float, float] = (1.5, 2.0)
    fee_bps: tuple[float, float] = (25.0, 50.0)
    fee_recorded_min_share: float = 0.5
    note_share: tuple[float, float] = (0.60, 0.20)
    short_trip_days: int = 30
    short_trip_share: tuple[float, float] = (0.25, 0.50)
    effective_n: tuple[float, float] = (3.0, 2.0)
    min_holdings_for_effective_n: int = 3
    drift_pt_factor: float = 1.0


DEFAULT_THRESHOLDS = SkillThresholds()


@dataclass(frozen=True)
class RoundTrip:
    """One position from its first buy to the sell that emptied it (`closed` None while it
    is still held). KRW amounts use the rate of each trade."""

    symbol: str
    currency: str
    opened: date
    closed: date | None
    buys: int
    sells: int
    invested_krw: float
    realized_krw: float
    trade_ids: tuple[int, ...]
    suspicious: bool
    # Some trade of the trip has a roughly picked date, so `opened`/`closed` are guesses.
    date_estimated: bool = False
    # Some buy of the trip came from an import (`TradeView.origin == "import"`): `opened` is
    # the day the holding was brought in, not the day it was bought.
    imported: bool = False


@dataclass(frozen=True)
class SellOutcome:
    """One sell judged in its trade currency against the ledger's average cost.
    `date_estimated`: the sell's own date was picked roughly; `days_held_estimated`: some
    trade of its trip so far was, so `days_held` is a guess (the outcome is not)."""

    trade_id: int
    symbol: str
    date: date
    outcome: Outcome
    pnl_pct: float
    days_held: int
    excluded: bool
    date_estimated: bool = False
    days_held_estimated: bool = False
    # Its trip so far holds an imported buy, so `days_held` counts from the import day
    # (the outcome against the average cost is still the user's own sell).
    held_since_import: bool = False


@dataclass(frozen=True)
class BuySizing:
    """One buy with the cost-basis share of the symbol right after it: the symbol's
    fee-inclusive KRW cost over everything invested (fee-inclusive) once this buy is in.
    None for the first money in, when nothing was invested before. `notional_krw` is the
    buy's quantity × price × rate without the fee."""

    trade_id: int
    symbol: str
    date: date
    notional_krw: float
    invested_before_krw: float
    symbol_share_after_pct: float | None
    excluded: bool
    # The buy came from an import: a snapshot of a holding, not a sizing decision.
    imported: bool = False


@dataclass(frozen=True)
class Replay:
    round_trips: tuple[RoundTrip, ...]
    sells: tuple[SellOutcome, ...]
    buys: tuple[BuySizing, ...]
    open_since: dict[str, date]
    # Trades replayed with a roughly picked date (`TradeView.date_estimated`), in order.
    date_estimated_ids: tuple[int, ...] = ()
    # Trades replayed that came from an import (`TradeView.origin == "import"`), in order.
    imported_ids: tuple[int, ...] = ()


# --- helpers ---------------------------------------------------------------------------------


def _check_today(today: object) -> date:
    if not isinstance(today, date):
        raise ValueError("today must be a date")
    return today


def _check_window(window_start: object, today: date) -> date | None:
    if window_start is None:
        return None
    if not isinstance(window_start, date):
        raise ValueError("window_start must be a date or None")
    if window_start > today:
        raise ValueError("window_start must not be after today")
    return window_start


def _count(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _ratio(k: int, n: int) -> float:
    return k / n if n > 0 else 0.0


def _pct(x: float, digits: int = 1) -> str:
    """A share for a sentence. The figures passed here are not signed on purpose: float
    noise below zero reads "0.0", never "-0.0", and a real negative gets the Unicode minus,
    never an ASCII dash before a number (ISSUE-085)."""
    text = f"{abs(x):.{digits}f}"
    return f"−{text}" if x < 0 and float(text) != 0.0 else text


def _g(x: float) -> str:
    """A setting for a sentence ("20", "2.5"); a negative gets the Unicode minus."""
    text = f"{abs(x):g}"
    return f"−{text}" if x < 0 and float(text) != 0.0 else text


def _level_for(sample_n: int, min_sample: int, *, strong: bool, some: bool) -> Level:
    if sample_n < min_sample:
        return "insufficient"
    if strong:
        return "strong"
    if some:
        return "some"
    return "none"


def _join(*caveats: str | None) -> str | None:
    """The caveats that are set, as one text (None when none is)."""
    parts = [c for c in caveats if c]
    return " ".join(parts) if parts else None


def _looks_like_coin(symbol: str) -> bool:
    """The app's coin tickers ("BTC-USD", or "KRW-BTC" for a won quote); no stock ticker
    takes either form. Only a fallback when the asset class is not given."""
    return symbol.endswith("-USD") or symbol.startswith("KRW-")


def _asset_class_of(symbol: str, known: Mapping[str, str]) -> str:
    if symbol in known:
        return known[symbol]
    return "crypto" if _looks_like_coin(symbol) else "stock"


def _imported_caveat(judged: int, imported: int) -> str | None:
    """The caveat for `imported` records left out of a habit that judged `judged` items:
    `IMPORTED_ONLY_KO` when nothing else was there to judge, else the count."""
    if imported <= 0:
        return None
    return IMPORTED_ONLY_KO if judged == 0 else imported_note_ko(imported)


def _at_least(level: Level, floor: Level) -> Level:
    return level if LEVEL_ORDER[level] <= LEVEL_ORDER[floor] else floor


def _evidence(
    code: str,
    level: Level,
    *,
    sample_n: int,
    min_sample: int,
    window_start: date | None,
    window_end: date,
    lines: Sequence[EvidenceLine],
    caveat_ko: str | None = None,
    excluded_suspicious: int = 0,
    severity: float = 0.0,
) -> SkillEvidence:
    return SkillEvidence(
        code=code,
        label_ko=SKILL_LABELS_KO[code],
        level=level,
        level_ko=LEVEL_LABELS_KO[level],
        sample_n=sample_n,
        min_sample=min_sample,
        window_start=window_start,
        window_end=window_end,
        lines=tuple(lines),
        lesson_ids=SKILL_LESSONS[code],
        caveat_ko=caveat_ko,
        excluded_suspicious=excluded_suspicious,
        severity=float(severity),
    )


def sample_ko(n: int) -> str:
    """ "표본 N건" as the UI appends it to every line."""
    return SAMPLE_KO.format(n=_count("n", n))


# --- position replay -------------------------------------------------------------------------


@dataclass
class _Position:
    currency: str
    opened: date
    cost_krw: float = 0.0
    buys: int = 0
    sells: int = 0
    invested_krw: float = 0.0
    realized_krw: float = 0.0
    trade_ids: list[int] = field(default_factory=list)
    suspicious: bool = False
    last_date: date | None = None
    date_estimated: bool = False
    imported: bool = False


def _fx_of(t: TradeView) -> float:
    if t.currency == "KRW":
        return 1.0
    if t.fx_krw is None:
        raise ValueError(f"trade {t.id}: fx_krw is required for a {t.currency} trade")
    return t.fx_krw


def _trip(symbol: str, p: _Position, closed: date | None) -> RoundTrip:
    return RoundTrip(
        symbol=symbol,
        currency=p.currency,
        opened=p.opened,
        closed=closed,
        buys=p.buys,
        sells=p.sells,
        invested_krw=p.invested_krw,
        realized_krw=p.realized_krw,
        trade_ids=tuple(p.trade_ids),
        suspicious=p.suspicious,
        date_estimated=p.date_estimated,
        imported=p.imported,
    )


def replay_trades(
    trades: Iterable[TradeView], today: date, suspicious_ids: frozenset[int] = frozenset()
) -> Replay:
    """Replay the trades in (date, id) order, accumulating KRW cost on top of the ledger's
    `qty_before` (already split-adjusted), without re-running the ledger.

    A buy with `qty_before ≤ EPS` opens a round trip (re-entry after a liquidation is a new
    trip). Each buy adds `(qty·price + fee)·fx` (fee-inclusive, as the ledger's cost basis)
    to the symbol's cost and reports its share of everything invested right after it,
    `cost_after / (invested_before + this buy's fee-inclusive cost)` (None for the first
    money in).
    Each sell releases a pro-rata share of the cost, adds `proceeds − released` to the
    realised KRW, and is judged in its trade currency: `qty·price − fee` against
    `avg_cost_before·qty` (the ledger's average cost includes buy fees), flat within
    `EPS·basis`. A sell of the whole quantity closes the trip.

    Trades in `suspicious_ids` (the coach's 20× price check) are replayed as they are, mark
    their trip `suspicious`, and that trade plus every later buy and sell of the same trip
    is `excluded` from the size and outcome evidence (their cost basis is contaminated).

    Trades with a roughly picked date (`date_estimated`) are replayed like any other, so
    quantities and cost stay right; their trip is marked `date_estimated`, a sell in it
    `days_held_estimated`, and their ids are listed in `Replay.date_estimated_ids` for the
    holding-time and rebuy evidence to leave out.

    Imported trades (`origin == "import"`, a snapshot of holdings) are replayed like any
    other too, so later trades see the right quantity and cost; the buy is marked
    `imported`, its trip `imported`, a later sell of that trip `held_since_import`, and the
    ids are listed in `Replay.imported_ids`. No habit judges them.

    ValueError: a non-KRW trade without `fx_krw`, a sell with nothing held or without an
    average cost, a sell or an add-on buy of a symbol the series never bought, a duplicate
    id, or a trade dated after `today`.
    """
    day = _check_today(today)
    ordered = sorted(trades, key=lambda t: (t.date, t.id))
    seen: set[int] = set()
    positions: dict[str, _Position] = {}
    trips: list[RoundTrip] = []
    sells: list[SellOutcome] = []
    buys: list[BuySizing] = []
    estimated: list[int] = []
    imported: list[int] = []

    for t in ordered:
        if t.id in seen:
            raise ValueError(f"trade {t.id} appears twice")
        seen.add(t.id)
        if t.date > day:
            raise ValueError(f"trade {t.id}: dated {t.date}, after today {day}")
        fx = _fx_of(t)
        gross = t.quantity * t.price
        pos = positions.get(t.symbol)
        if t.date_estimated:
            estimated.append(t.id)
        from_import = is_imported(t)
        if from_import:
            imported.append(t.id)

        if t.side == "buy":
            if t.qty_before <= EPS:
                if pos is not None:
                    # The ledger says nothing is held, so the earlier trip ended on its last
                    # trade; start a fresh one.
                    trips.append(_trip(t.symbol, pos, pos.last_date))
                pos = _Position(currency=t.currency, opened=t.date)
                positions[t.symbol] = pos
            elif pos is None:
                raise ValueError(
                    f"trade {t.id}: {t.symbol} is held before its first buy in the series"
                )
            if t.date_estimated:
                pos.date_estimated = True
            if from_import:
                pos.imported = True
            invested_before = sum(p.cost_krw for p in positions.values())
            notional = gross * fx
            if t.id in suspicious_ids:
                pos.suspicious = True
            # Cost is fee-inclusive, like the ledger's cost basis; the share below puts the
            # same fee-inclusive cost in numerator and denominator (a single-symbol record
            # reads exactly 100%). `notional` (fees out) only sizes the "largest buy" line.
            cost = (gross + t.fee) * fx
            pos.cost_krw += cost
            pos.invested_krw += cost
            pos.buys += 1
            pos.trade_ids.append(t.id)
            pos.last_date = t.date
            base = invested_before + cost
            share = pos.cost_krw / base * 100 if invested_before > EPS and base > 0 else None
            buys.append(
                BuySizing(
                    trade_id=t.id,
                    symbol=t.symbol,
                    date=t.date,
                    notional_krw=notional,
                    invested_before_krw=invested_before,
                    symbol_share_after_pct=share,
                    excluded=pos.suspicious,
                    imported=from_import,
                )
            )
            continue

        # sell
        if t.qty_before <= EPS or t.avg_cost_before is None:
            raise ValueError(f"trade {t.id}: sell of {t.symbol} with nothing held")
        if pos is None:
            raise ValueError(f"trade {t.id}: sell of {t.symbol} before any buy in the series")
        if t.id in suspicious_ids:
            pos.suspicious = True
        if t.date_estimated:
            pos.date_estimated = True
        if from_import:
            # Imports are buys; a sell marked as one still only marks its trip.
            pos.imported = True
        basis = t.avg_cost_before * t.quantity
        if basis <= 0:
            raise ValueError(f"trade {t.id}: avg_cost_before must be positive to judge a sell")
        share = min(t.quantity / t.qty_before, 1.0)
        released = pos.cost_krw * share
        proceeds = (gross - t.fee) * fx
        pos.realized_krw += proceeds - released
        pos.cost_krw -= released
        net = gross - t.fee
        diff = net - basis
        outcome: Outcome = "flat" if abs(diff) <= EPS * basis else ("gain" if diff > 0 else "loss")
        pos.sells += 1
        pos.trade_ids.append(t.id)
        pos.last_date = t.date
        sells.append(
            SellOutcome(
                trade_id=t.id,
                symbol=t.symbol,
                date=t.date,
                outcome=outcome,
                pnl_pct=(net / basis - 1.0) * 100,
                days_held=(t.date - pos.opened).days,
                excluded=pos.suspicious,
                date_estimated=t.date_estimated,
                days_held_estimated=pos.date_estimated,
                held_since_import=pos.imported,
            )
        )
        if t.quantity >= t.qty_before - 1e-8:
            pos.cost_krw = 0.0
            trips.append(_trip(t.symbol, pos, t.date))
            del positions[t.symbol]

    open_since: dict[str, date] = {}
    for symbol in sorted(positions):
        trips.append(_trip(symbol, positions[symbol], None))
        open_since[symbol] = positions[symbol].opened
    return Replay(
        tuple(trips), tuple(sells), tuple(buys), open_since, tuple(estimated), tuple(imported)
    )


# --- evidence: today's state ---------------------------------------------------------------------


def concentration_evidence(
    holdings: Sequence[HoldingView],
    cash_krw: float | None,
    policy: Policy,
    cap_pct_of: Callable[[str], float],
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
) -> SkillEvidence:
    """How much sits in one place today: largest weight against its cap (`cap_pct_of`, the
    service's `policy.limits(...)` symbol cap in percent, index-fund exception included),
    effective number of holdings (1/HHI), crypto share against the policy cap. n = holdings."""
    day = _check_today(today)
    code = "concentration"
    n = len(holdings)
    if n == 0:
        return _evidence(
            code,
            "insufficient",
            sample_n=0,
            min_sample=1,
            window_start=None,
            window_end=day,
            lines=[],
        )
    ws = weights(holdings, cash_krw)
    conc = concentration(ws)
    exp = exposure(holdings, cash_krw)
    top = max(ws, key=lambda w: w.weight_pct)
    cap = _num(f"cap_pct_of({top.symbol})", cap_pct_of(top.symbol), lo=0.0)
    lines = [
        EvidenceLine(
            TOP1_LINE_KO.format(
                sym=display_symbol(top.symbol), pct=_pct(top.weight_pct), cap=_g(cap)
            ),
            value=top.weight_pct,
            n=n,
            symbols=(top.symbol,),
        ),
        EvidenceLine(
            effective_n_line_ko(conc.effective_n, n),
            value=conc.effective_n,
            n=n,
        ),
    ]
    if exp.crypto_pct > EPS:
        lines.append(
            EvidenceLine(
                CRYPTO_SHARE_LINE_KO.format(
                    pct=_pct(exp.crypto_pct), cap=_g(policy.max_crypto_weight_pct)
                ),
                value=exp.crypto_pct,
                n=n,
                symbols=tuple(h.symbol for h in holdings if h.asset_class == "crypto"),
            )
        )
    enough = n >= th.min_holdings_for_effective_n
    strong = top.weight_pct > cap + 10.0 + EPS or (enough and conc.effective_n < th.effective_n[1])
    some = (
        limit_status(top.weight_pct, cap) == "over"
        or (enough and conc.effective_n < th.effective_n[0])
        or limit_status(exp.crypto_pct, policy.max_crypto_weight_pct) == "over"
    )
    severity = max(
        top.weight_pct / cap if cap > 0 else 0.0,
        exp.crypto_pct / policy.max_crypto_weight_pct,
        (th.effective_n[0] / conc.effective_n) if enough and conc.effective_n > 0 else 0.0,
    )
    return _evidence(
        code,
        _level_for(n, 1, strong=strong, some=some),
        sample_n=n,
        min_sample=1,
        window_start=None,
        window_end=day,
        lines=lines,
        severity=severity,
    )


def class_drift_evidence(
    exposure: Exposure | None,
    policy: Policy,
    policy_set: bool,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    holdings_count: int | None = None,
    held_classes: Collection[str] | None = None,
) -> SkillEvidence:
    """Today's asset-class shares against the policy targets. Without a saved policy the
    item is `insufficient` with `NO_TARGET_CHOSEN_KO` (the defaults are not a target the
    user picked); without exposure (nothing held) it is `insufficient` with no caveat but
    that one. `policy_set` must mean a saved policy row, not the defaults.

    Shares and targets come from `coach.class_basis`, the same as the coach's own
    `class_drift` violation, the before-buy check and the rebalance (ISSUE-110): a class
    nobody holds is not in the line, and without a cash record or a cash target the shares
    are of the invested amount and cash is left out, which the line says. `held_classes` are
    the classes held; without it, the ones with a share above 0. Drift beyond
    `rebalance_band_pt × drift_pt_factor` is `some`, beyond twice that `strong`.

    The sample of a today's-state item is the number of holdings: pass `holdings_count` and
    it becomes `sample_n` and the `n` of every line (nothing held → `insufficient`). Without
    it (`Exposure` carries no count) `sample_n` is the number of classes compared and the
    lines carry no `n`, so the UI shows no "표본 0건"."""
    day = _check_today(today)
    code = "class_drift"
    count = None if holdings_count is None else _count("holdings_count", holdings_count)
    basis = (
        None
        if exposure is None
        else class_basis(
            policy, exposure.stock_pct, exposure.crypto_pct, exposure.cash_pct, held_classes
        )
    )
    compared = (
        []
        if basis is None
        else [
            (cls, share, target)
            for cls in CLASSES
            if (share := basis.shares[cls]) is not None
            and (target := basis.targets[cls]) is not None
        ]
    )
    if not policy_set or basis is None or not compared:
        lines: list[EvidenceLine] = []
        if basis is not None and not policy_set:
            lines.append(
                EvidenceLine(
                    CLASS_CURRENT_LINE_KO.format(
                        a=_pct(basis.shares["stock"] or 0.0), c=_pct(basis.shares["crypto"] or 0.0)
                    ),
                    n=count,
                )
            )
        return _evidence(
            code,
            "insufficient",
            sample_n=count or 0,
            min_sample=1,
            window_start=None,
            window_end=day,
            lines=lines,
            caveat_ko=None if policy_set else NO_TARGET_CHOSEN_KO,
        )
    drifts = [abs(share - target) for _, share, target in compared]
    parts = [
        CLASS_PART_KO.format(cls=CLASS_LABELS_KO[cls], a=_pct(share), b=_pct(target))
        for cls, share, target in compared
    ]
    if not basis.cash_compared:
        parts.append(CASH_NOT_COMPARED_KO if policy.target_cash_pct > EPS else CASH_NO_TARGET_KO)
    text = " · ".join(parts)
    n = len(drifts) if count is None else count
    worst = max(drifts)
    band = policy.rebalance_band_pt * _num("drift_pt_factor", th.drift_pt_factor, lo=0.0)
    return _evidence(
        code,
        _level_for(n, 1, strong=worst > 2 * band + EPS, some=worst > band + EPS),
        sample_n=n,
        min_sample=1,
        window_start=None,
        window_end=day,
        lines=[EvidenceLine(text, value=worst, n=count)],
        severity=worst / band if band > 0 else worst,
    )


# --- evidence: the past year of trades ----------------------------------------------------------


def oversizing_evidence(
    replay: Replay,
    policy: Policy,
    total_risk_pct: float | None,
    window_start: date,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    total_risk_left_out: int = 0,
    cap_pct_of: Callable[[str], float] | None = None,
    cash_recorded: bool = False,
) -> SkillEvidence:
    """Buys in the window after which the symbol's cost-basis share exceeded its position cap:
    `cap_pct_of(symbol)` (percent, the caps the other screens use: a broad index fund has its
    own, ISSUE-131), or the policy's one cap when it is not given. `cash_recorded`: cash is
    written down, so the stop-line total names its whole (the holdings without cash).
    n = buys with a share (not the first money in) that are not excluded. A
    `total_risk_pct` above the policy cap always adds a line and, once the sample reaches
    `min_sample`, makes the item at least `some` (a thin record stays `insufficient`); the
    line names the `total_risk_left_out` holdings that total leaves out (ISSUE-114).
    Imported buys (`BuySizing.imported`) are in neither n nor the largest-buy line — a
    snapshot is not a sizing decision — and the caveat counts them; later buys still see
    the imported cost in the amount invested before them."""
    day = _check_today(today)
    start = _check_window(window_start, day)
    code = "oversizing"
    in_window = [b for b in replay.buys if start is None or b.date >= start]
    imported = sum(1 for b in in_window if b.imported)
    excluded = sum(1 for b in in_window if b.excluded and not b.imported)
    clean = [b for b in in_window if not b.excluded and not b.imported]
    sized = [b for b in clean if b.symbol_share_after_pct is not None]
    n = len(sized)
    cap = policy.max_position_weight_pct
    caps = {b.symbol: cap_pct_of(b.symbol) if cap_pct_of else cap for b in sized}
    over = [b for b in sized if (b.symbol_share_after_pct or 0.0) > caps[b.symbol] + EPS]
    share = _ratio(len(over), n)
    lines: list[EvidenceLine] = []
    if n > 0:
        # The line names one cap, so another one is named beside it (only a broad index fund
        # has its own, `RiskLimits.symbol_cap`).
        own = [c for c in caps.values() if abs(c - cap) > EPS]
        words = OVERSIZED_INDEX_LINE_KO if own else OVERSIZED_LINE_KO
        lines.append(
            EvidenceLine(
                words.format(n=n, k=len(over), cap=_g(cap), index_cap=_g(own[0] if own else cap)),
                value=share * 100,
                n=n,
                trade_ids=tuple(b.trade_id for b in over),
                symbols=tuple(dict.fromkeys(b.symbol for b in over)),
            )
        )
    total = sum(b.notional_krw for b in clean)
    if len(clean) >= 2 and total > 0:
        largest = max(clean, key=lambda b: b.notional_krw)
        lines.append(
            EvidenceLine(
                LARGEST_BUY_LINE_KO.format(pct=_pct(largest.notional_krw / total * 100)),
                value=largest.notional_krw / total * 100,
                n=len(clean),
                trade_ids=(largest.trade_id,),
                symbols=(largest.symbol,),
            )
        )
    level = _level_for(
        n, th.min_sample, strong=share >= th.oversized_share[1], some=share >= th.oversized_share[0]
    )
    severity = share
    if total_risk_pct is not None:
        risk = _num("total_risk_pct", total_risk_pct)
        if risk > policy.max_total_risk_pct + EPS:
            lines.append(
                EvidenceLine(
                    stop_total_left_out_ko(total_risk_left_out)
                    + (TOTAL_RISK_CASH_LINE_KO if cash_recorded else TOTAL_RISK_LINE_KO).format(
                        x=_pct(risk), y=_g(policy.max_total_risk_pct)
                    ),
                    value=risk,
                    n=n,
                )
            )
            if n >= th.min_sample:
                level = _at_least(level, "some")
            severity = max(severity, risk / policy.max_total_risk_pct - 1.0)
    return _evidence(
        code,
        level,
        sample_n=n,
        min_sample=th.min_sample,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(
            COST_BASIS_PROXY_KO,
            _imported_caveat(n or (0 if imported == len(in_window) else 1), imported),
        ),
        excluded_suspicious=excluded,
        severity=severity,
    )


def rule_breaking_evidence(
    recent: Sequence[TradeView],
    averaging: Sequence[Flag],
    lag: Sequence[LagFlag],
    positions_checked: int,
    policy_set: bool,
    rules_set: bool,
    window_start: date,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    asset_classes: Mapping[str, str] | None = None,
) -> SkillEvidence:
    """Add-on buys below the stop line (`averaging`, from the coach) and positions still
    held below it (`lag`). n = add-on buys in the window + positions the lag check looked
    at. With neither a policy nor rules saved the item carries `NO_RULES_KO` and, once the
    sample reaches `min_sample`, is at least `some` (the checks then ran against the default
    rules); an empty record stays `insufficient`. Add-on buys with a roughly picked date
    or from an import are not in n (the coach does not judge them either) and are named in
    the caveat.

    The lag line names each symbol as the reader sees it ("CCC-USD" → "CCC") and counts a
    coin's closes in "일", a stock's in "거래일". The class of a lag symbol comes from
    `asset_classes` (symbol → "stock"/"crypto", e.g. from the holdings), else from its
    trades in `recent`, else from the ticker form (`_looks_like_coin`)."""
    day = _check_today(today)
    start = _check_window(window_start, day)
    code = "rule_breaking"
    checked = _count("positions_checked", positions_checked)
    all_adds = [
        t
        for t in recent
        if t.side == "buy" and t.qty_before > EPS and (start is None or t.date >= start)
    ]
    imported = sum(1 for t in all_adds if is_imported(t))
    guessed = sum(1 for t in all_adds if t.date_estimated and not is_imported(t))
    adds = [t for t in all_adds if not t.date_estimated and not is_imported(t)]
    n = len(adds) + checked
    avg_share = _ratio(len(averaging), len(adds))
    lines: list[EvidenceLine] = []
    if adds:
        lines.append(
            EvidenceLine(
                AVG_DOWN_LINE_KO.format(n=len(adds), k=len(averaging)),
                value=avg_share * 100,
                n=len(adds),
                trade_ids=tuple(f.trade_id for f in averaging),
                symbols=tuple(dict.fromkeys(f.symbol for f in averaging)),
            )
        )
    if lag:
        known = {t.symbol: t.asset_class for t in recent}
        known.update(asset_classes or {})
        detail = " · ".join(
            LAG_DETAIL_KO.format(
                sym=display_symbol(f.symbol),
                days=f.days,
                unit=day_unit_ko(_asset_class_of(f.symbol, known)),
                more=LAG_SINCE_START_KO if f.since_window_start else "",
            )
            for f in lag
        )
        lines.append(
            EvidenceLine(
                LAG_LINE_KO.format(k=len(lag), detail=detail),
                value=float(max(f.days for f in lag)),
                n=checked,
                symbols=tuple(f.symbol for f in lag),
            )
        )
    strong = len(lag) >= 1 and avg_share >= th.avg_down_share_strong
    some = len(lag) >= 1 or len(averaging) >= 1
    level = _level_for(n, th.min_sample, strong=strong, some=some)
    caveat = None
    if not policy_set and not rules_set:
        # The caveat always; the `some` floor only once there is a sample to speak of, so an
        # empty record stays "기록 부족" rather than "조금 보임 · 표본 0건".
        caveat = NO_RULES_KO
        if n >= th.min_sample:
            level = _at_least(level, "some")
    return _evidence(
        code,
        level,
        sample_n=n,
        min_sample=th.min_sample,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(caveat, date_estimated_note_ko(guessed), _imported_caveat(n, imported)),
        severity=max(avg_share, _ratio(len(lag), checked)),
    )


def chasing_evidence(
    flags: Sequence[Flag],
    buys_with_bars: int,
    window_start: date,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    lookback: int = 20,
    threshold_pct: float = 15.0,
    date_estimated: int = 0,
    imported: int = 0,
    day_unit: str = "거래일",
) -> SkillEvidence:
    """Share of buys (among those with enough bars) made right after a run-up, from the
    coach's `chasing_buys` flags. `lookback`/`threshold_pct` only word the line and must
    match what produced the flags (the coach defaults). `date_estimated` is how many buys
    in the window had a roughly picked date and `imported` how many came from an import
    (a buy that is both counts in `imported` only); `chasing_buys` counts both in its
    `skipped`, so they are already outside `buys_with_bars`, and the caveat names them.
    `day_unit` words the lookback: "거래일" (the default, and for a mix of stocks and
    coins) or "일" when every judged buy was a coin (`coach.day_unit_ko("crypto")`)."""
    if day_unit not in ("거래일", "일"):
        raise ValueError("day_unit must be 거래일 or 일")
    day = _check_today(today)
    start = _check_window(window_start, day)
    code = "chasing"
    n = _count("buys_with_bars", buys_with_bars)
    guessed = _count("date_estimated", date_estimated)
    from_import = _count("imported", imported)
    k = len(flags)
    if k > n:
        raise ValueError("more chasing flags than buys with bars")
    share = _ratio(k, n)
    lines: list[EvidenceLine] = []
    if n > 0:
        lines.append(
            EvidenceLine(
                CHASE_LINE_KO.format(
                    n=n, k=k, lookback=lookback, unit=day_unit, pct=_g(threshold_pct)
                ),
                value=share * 100,
                n=n,
                trade_ids=tuple(f.trade_id for f in flags),
                symbols=tuple(dict.fromkeys(f.symbol for f in flags)),
            )
        )
    return _evidence(
        code,
        _level_for(
            n, th.min_sample, strong=share >= th.chase_share[1], some=share >= th.chase_share[0]
        ),
        sample_n=n,
        min_sample=th.min_sample,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(date_estimated_note_ko(guessed), _imported_caveat(n, from_import)),
        severity=share,
    )


def cost_blindness_evidence(
    trades: Sequence[TradeView],
    busy_months: Sequence[MonthCount],
    window_start: date,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    suspicious_ids: frozenset[int] = frozenset(),
) -> SkillEvidence:
    """Fees as basis points of traded value over the window, and months of unusually many
    trades (the coach's `overtrading`). Trades in `suspicious_ids` (the 20× price check) are
    left out of n, both sums and the recorded share — one wrong price would swamp the
    denominator — and reported in `excluded_suspicious` and a line. Trades without a KRW
    rate are left out of both sums and counted in a line. When fewer than
    `fee_recorded_min_share` of the priced trades carry a fee (imports carry none), the
    basis-point reading is given up — caveat
    `NO_FEES_RECORDED_KO`, no bps term in `severity` — and the level comes from the busy
    months alone (`strong` at two or more, `some` at one, else `insufficient`). Imported
    trades are left out of everything (no fee was paid on the import day) and the caveat
    counts them; the coach's `monthly_trade_counts` leaves them out of the busy months."""
    day = _check_today(today)
    start = _check_window(window_start, day)
    code = "cost_blindness"
    dated = [t for t in trades if start is None or t.date >= start]
    imported = sum(1 for t in dated if is_imported(t))
    in_window = [t for t in dated if not is_imported(t)]
    suspicious = [t for t in in_window if t.id in suspicious_ids]
    usable = [t for t in in_window if t.id not in suspicious_ids]
    n = len(usable)
    fee_sum = 0.0
    notional_sum = 0.0
    skipped = 0
    recorded = 0
    priced = 0
    for t in usable:
        fx = 1.0 if t.currency == "KRW" else t.fx_krw
        if fx is None:
            skipped += 1
            continue
        priced += 1
        fee_sum += t.fee * fx
        notional_sum += t.quantity * t.price * fx
        if t.fee > 0:
            recorded += 1
    bps = fee_sum / notional_sum * 1e4 if notional_sum > 0 else 0.0
    recorded_share = _ratio(recorded, priced)
    lines: list[EvidenceLine] = []
    if priced > 0:
        lines.append(
            EvidenceLine(
                FEE_LINE_KO.format(fee=f"{fee_sum:,.0f}", pct=_pct(bps / 100, 2)),
                value=bps,
                n=priced,
            )
        )
        if recorded < priced:
            lines.append(
                EvidenceLine(
                    FEE_RECORDED_LINE_KO.format(k=recorded, n=priced),
                    value=recorded_share * 100,
                    n=priced,
                )
            )
    if skipped:
        lines.append(EvidenceLine(FX_MISSING_SKIPPED_KO.format(n=skipped), n=skipped))
    if suspicious:
        lines.append(
            EvidenceLine(
                SUSPICIOUS_EXCLUDED_LINE_KO.format(n=len(suspicious)),
                n=len(suspicious),
                trade_ids=tuple(t.id for t in suspicious),
                symbols=tuple(dict.fromkeys(t.symbol for t in suspicious)),
            )
        )
    busy = len(busy_months)
    if busy:
        lines.append(
            EvidenceLine(
                BUSY_MONTHS_LINE_KO.format(k=busy, months=", ".join(m.month for m in busy_months)),
                value=float(busy),
                n=busy,
            )
        )
    caveat = None
    fees_usable = recorded_share >= th.fee_recorded_min_share
    if n >= th.min_sample and not fees_usable:
        # Too few fees recorded (imports carry none): give up the basis-point reading, keep
        # judging by the busy months alone.
        caveat = NO_FEES_RECORDED_KO
        level = _level_for(n, th.min_sample, strong=busy >= 2, some=busy >= 1)
        if level == "none":
            level = "insufficient"
    else:
        level = _level_for(
            n,
            th.min_sample,
            strong=bps >= th.fee_bps[1] or busy >= 2,
            some=bps >= th.fee_bps[0] or busy >= 1,
        )
    bps_term = bps / th.fee_bps[1] if fees_usable and th.fee_bps[1] > 0 else 0.0
    return _evidence(
        code,
        level,
        sample_n=n,
        min_sample=th.min_sample,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(caveat, _imported_caveat(n, imported)),
        excluded_suspicious=len(suspicious),
        severity=max(bps_term, busy / 2.0),
    )


def no_journal_evidence(
    trades: Sequence[TradeView],
    window_start: date,
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
) -> SkillEvidence:
    """Share of trades in the window that carry the user's own memo (`origin == "manual"`
    and a non-blank `note`). A share *below* `note_share[1]` is `strong`, below
    `note_share[0]` `some` (the boundary itself is not below). Imported trades are not in
    n — a holding brought in is not a trade the user could have noted — and the caveat
    counts them (`IMPORTED_ONLY_KO` when every trade is imported)."""
    day = _check_today(today)
    start = _check_window(window_start, day)
    code = "no_journal"
    dated = [t for t in trades if start is None or t.date >= start]
    imported = sum(1 for t in dated if is_imported(t))
    in_window = [t for t in dated if not is_imported(t)]
    n = len(in_window)
    noted = [t for t in in_window if t.origin == "manual" and t.note and t.note.strip()]
    share = _ratio(len(noted), n)
    lines: list[EvidenceLine] = []
    if n > 0:
        lines.append(
            EvidenceLine(
                NOTE_LINE_KO.format(n=n, k=len(noted)),
                value=share * 100,
                n=n,
                trade_ids=tuple(t.id for t in in_window if t not in noted),
            )
        )
    return _evidence(
        code,
        _level_for(
            n, th.min_sample, strong=share < th.note_share[1], some=share < th.note_share[0]
        ),
        sample_n=n,
        min_sample=th.min_sample,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_imported_caveat(n, imported),
        severity=1.0 - share,
    )


# --- evidence: the whole record -----------------------------------------------------------------


def _first_opened(replay: Replay) -> date | None:
    return min((r.opened for r in replay.round_trips), default=None)


def loss_holding_evidence(
    replay: Replay,
    rebuys: Sequence[Flag],
    today: date,
    th: SkillThresholds = DEFAULT_THRESHOLDS,
    *,
    rebuy_days: int = 10,
    rebuy_window_start: date | None = None,
) -> SkillEvidence:
    """Over the whole record: sells that ended in a loss vs a gain, how often a loss sell
    was followed by a rebuy within `rebuy_days` (the coach's `quick_rebuy_after_loss`
    flags), and the median holding time before gain sells vs loss sells (each when at
    least three). n = sells not excluded; `min_sells` of them are needed.

    The rebuy flags are produced over the coach's pattern window, so `rebuy_window_start`
    (the same date) makes the rebuy share's denominator the loss sells dated on or after it
    — otherwise a long record would dilute a recent habit — and the line names the span.
    None keeps the whole record as the denominator. A flag names only the rebuy (symbol and
    date), so it is paired here with the most recent loss sell of that symbol dated within
    `rebuy_days` before it, and counted only when that sell is in the denominator; a flag
    without such a sell, or whose sell lies before the window, is left out of the share and
    of the line's `trade_ids`. The share counts distinct paired sells, so it never exceeds
    100%. The sell counts and the median holding times always use the whole record
    (samples are scarce there).

    Roughly picked dates (`TradeView.date_estimated`): a sell whose own date is a guess is
    left out of the rebuy share, and a sell whose holding time rests on one
    (`days_held_estimated`) out of the median holding times; both still count as a gain or
    a loss (the outcome does not depend on the date). The caveat names how many guessed
    trades were behind the sells left out.

    Imports (`origin == "import"`): a sell is always the user's own, so it keeps its gain or
    loss, but one whose trip holds an imported buy (`held_since_import`) counts its days
    from the import day and is left out of the median holding times; the caveat counts the
    imported trades behind them (`IMPORTED_ONLY_KO` when there is no sell and every trade
    is imported)."""
    day = _check_today(today)
    code = "loss_holding"
    start = _first_opened(replay)
    rebuy_start = _check_window(rebuy_window_start, day)
    if rebuy_days < 0:
        raise ValueError("rebuy_days must not be negative")
    usable = [s for s in replay.sells if not s.excluded]
    excluded = len(replay.sells) - len(usable)
    n = len(usable)
    losses = [s for s in usable if s.outcome == "loss"]
    gains = [s for s in usable if s.outcome == "gain"]
    flats = n - len(losses) - len(gains)
    dated_losses = [s for s in losses if not s.date_estimated]
    recent_losses = [s for s in dated_losses if rebuy_start is None or s.date >= rebuy_start]
    denominator = {s.trade_id for s in recent_losses}
    matched: list[Flag] = []
    paired_sells: set[int] = set()
    for f in rebuys:
        earliest = f.date - timedelta(days=rebuy_days)
        candidates = [
            s for s in dated_losses if s.symbol == f.symbol and earliest <= s.date < f.date
        ]
        if not candidates:
            continue
        sell = max(candidates, key=lambda s: (s.date, s.trade_id))
        if sell.trade_id in denominator:
            matched.append(f)
            paired_sells.add(sell.trade_id)
    rebuy_share = _ratio(len(paired_sells), len(recent_losses))
    lines: list[EvidenceLine] = []
    if n > 0:
        text = SELL_COUNT_LINE_KO.format(a=len(losses), b=len(gains))
        if flats:
            text += FLAT_SUFFIX_KO.format(c=flats)
        lines.append(
            EvidenceLine(
                text,
                value=_ratio(len(losses), n) * 100,
                n=n,
                trade_ids=tuple(s.trade_id for s in losses),
                symbols=tuple(dict.fromkeys(s.symbol for s in losses)),
            )
        )
    if recent_losses:
        k = len(paired_sells)
        if rebuy_start is None:
            text = REBUY_LINE_KO.format(n=len(recent_losses), k=k, days=rebuy_days)
        else:
            text = REBUY_WINDOW_LINE_KO.format(
                span=(day - rebuy_start).days, n=len(recent_losses), k=k, days=rebuy_days
            )
        lines.append(
            EvidenceLine(
                text,
                value=rebuy_share * 100,
                n=len(recent_losses),
                trade_ids=tuple(f.trade_id for f in matched),
                symbols=tuple(dict.fromkeys(f.symbol for f in matched)),
            )
        )
    hold_multiple = 0.0
    timed_gains = [s for s in gains if not s.days_held_estimated and not s.held_since_import]
    timed_losses = [s for s in losses if not s.days_held_estimated and not s.held_since_import]
    if len(timed_gains) >= 3 and len(timed_losses) >= 3:
        d_gain = float(statistics.median(s.days_held for s in timed_gains))
        d_loss = float(statistics.median(s.days_held for s in timed_losses))
        hold_multiple = d_loss / d_gain if d_gain > 0 else (float("inf") if d_loss > 0 else 1.0)
        lines.append(
            EvidenceLine(
                HOLD_MEDIAN_LINE_KO.format(d1=_g(d_gain), d2=_g(d_loss)),
                value=hold_multiple if hold_multiple != float("inf") else None,
                n=len(timed_gains) + len(timed_losses),
            )
        )
    strong = rebuy_share >= th.rebuy_share_strong or hold_multiple >= th.hold_ratio[1]
    some = len(paired_sells) >= 1 or hold_multiple >= th.hold_ratio[0]
    severity = max(rebuy_share, hold_multiple if hold_multiple != float("inf") else 10.0)
    guessed_sells = {s.trade_id for s in usable if s.date_estimated or s.days_held_estimated}
    import_sells = {s.trade_id for s in usable if s.held_since_import}
    imported = _imported_behind(replay, import_sells) if n else _only_imported(replay)
    # A guessed-date trade that is also an import is counted once, as an import.
    guessed = _guessed_behind(replay, guessed_sells, skip=set(replay.imported_ids))
    return _evidence(
        code,
        _level_for(n, th.min_sells, strong=strong, some=some),
        sample_n=n,
        min_sample=th.min_sells,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(date_estimated_note_ko(guessed), _imported_caveat(n, imported)),
        excluded_suspicious=excluded,
        severity=severity,
    )


def _behind(replay: Replay, trade_ids: set[int], marked: set[int]) -> int:
    """How many of the `marked` trades sit in the round trips holding any of `trade_ids`."""
    if not trade_ids or not marked:
        return 0
    return len(
        {
            i
            for r in replay.round_trips
            if trade_ids & set(r.trade_ids)
            for i in r.trade_ids
            if i in marked
        }
    )


def _guessed_behind(replay: Replay, trade_ids: set[int], *, skip: Collection[int] = ()) -> int:
    """How many roughly dated trades (not in `skip`) sit in the round trips holding any of
    `trade_ids`."""
    return _behind(replay, trade_ids, set(replay.date_estimated_ids) - set(skip))


def _imported_behind(replay: Replay, trade_ids: set[int]) -> int:
    """How many imported trades sit in the round trips holding any of `trade_ids`."""
    return _behind(replay, trade_ids, set(replay.imported_ids))


def _only_imported(replay: Replay) -> int:
    """The number of imported trades when every replayed trade came from an import, else 0
    (an empty record or one with the user's own trades gets no import caveat for that)."""
    every = {i for r in replay.round_trips for i in r.trade_ids}
    return len(every) if every and every <= set(replay.imported_ids) else 0


def short_holding_evidence(
    replay: Replay, today: date, th: SkillThresholds = DEFAULT_THRESHOLDS
) -> SkillEvidence:
    """Over the whole record: median holding time of closed round trips and the share
    closed within `short_trip_days`. n = closed, non-suspicious trips; `min_round_trips`
    needed. Open positions are listed with their age even when the item is `insufficient`.
    A trip with a roughly picked date (`RoundTrip.date_estimated`) is left out of n, and an
    open one out of the ages ("N일째" would be a guess); the caveat counts the guessed
    trades behind them. A trip holding an imported buy (`RoundTrip.imported`) is left out
    the same way — its days would count from the import day, not the day it was bought —
    and the caveat counts the imported trades (`IMPORTED_ONLY_KO` when every trade is)."""
    day = _check_today(today)
    code = "short_holding"
    start = _first_opened(replay)
    closed = [r for r in replay.round_trips if r.closed is not None]
    usable = [r for r in closed if not r.suspicious and not r.date_estimated and not r.imported]
    guessed_trips = [r for r in replay.round_trips if r.date_estimated]
    imported_trips = [r for r in replay.round_trips if r.imported]
    open_guessed = {r.symbol for r in guessed_trips + imported_trips if r.closed is None}
    n = len(usable)
    days = {r.trade_ids: (r.closed - r.opened).days for r in usable if r.closed is not None}
    short = [r for r in usable if days[r.trade_ids] < th.short_trip_days]
    share = _ratio(len(short), n)
    lines: list[EvidenceLine] = []
    if n > 0:
        median_days = float(statistics.median(days.values()))
        lines.append(
            EvidenceLine(TRIP_MEDIAN_LINE_KO.format(n=n, d=_g(median_days)), value=median_days, n=n)
        )
        lines.append(
            EvidenceLine(
                SHORT_TRIPS_LINE_KO.format(k=len(short), days=th.short_trip_days),
                value=share * 100,
                n=n,
                trade_ids=tuple(i for r in short for i in r.trade_ids),
                symbols=tuple(dict.fromkeys(r.symbol for r in short)),
            )
        )
    open_dated = {s: d for s, d in replay.open_since.items() if s not in open_guessed}
    if open_dated:
        ages = sorted(
            ((sym, (day - since).days) for sym, since in open_dated.items()),
            key=lambda x: (-x[1], x[0]),
        )
        detail = " · ".join(
            OPEN_POSITION_DETAIL_KO.format(sym=display_symbol(s), days=d) for s, d in ages
        )
        lines.append(
            EvidenceLine(
                OPEN_POSITIONS_LINE_KO.format(detail=detail),
                value=float(ages[0][1]),
                n=len(ages),
                symbols=tuple(s for s, _ in ages),
            )
        )
    return _evidence(
        code,
        _level_for(
            n,
            th.min_round_trips,
            strong=share >= th.short_trip_share[1],
            some=share >= th.short_trip_share[0],
        ),
        sample_n=n,
        min_sample=th.min_round_trips,
        window_start=start,
        window_end=day,
        lines=lines,
        caveat_ko=_join(
            date_estimated_note_ko(
                _guessed_behind(
                    replay,
                    {i for r in guessed_trips for i in r.trade_ids},
                    skip=set(replay.imported_ids),
                )
            ),
            _imported_caveat(
                # "Nothing else to judge" only when every trade is an import; a record with
                # open trips of the user's own gets the count instead.
                n or (0 if _only_imported(replay) else 1),
                _imported_behind(replay, {i for r in imported_trips for i in r.trade_ids}),
            ),
        ),
        excluded_suspicious=sum(1 for r in closed if r.suspicious),
        severity=share,
    )


# --- ordering and first topics -------------------------------------------------------------------


def rank_skills(evidences: Iterable[SkillEvidence]) -> list[SkillEvidence]:
    """strong → some → none → insufficient; within a level by `severity` descending, then
    by code. This is the order the page shows; it is not a ranking of the person."""
    return sorted(evidences, key=lambda e: (LEVEL_ORDER[e.level], -e.severity, e.code))


def first_topics(
    ranked: Sequence[SkillEvidence], default: Sequence[str], catalog_ids: Collection[str]
) -> tuple[tuple[str, ...], TopicsSource]:
    """Up to three lesson ids to read first: those of the `strong`/`some` items in ranked
    order, deduplicated and limited to `catalog_ids` ("ranking"); when none, the first
    three of `default` ("default")."""
    picked: list[str] = []
    for e in ranked:
        if e.level not in ("strong", "some"):
            continue
        for lesson in e.lesson_ids:
            if lesson in catalog_ids and lesson not in picked:
                picked.append(lesson)
    if picked:
        return tuple(picked[:3]), "ranking"
    fallback = [d for d in dict.fromkeys(default) if d in catalog_ids]
    return tuple(fallback[:3]), "default"


__all__ = [
    "AVG_DOWN_LINE_KO",
    "BUSY_MONTHS_LINE_KO",
    "CASH_NOT_COMPARED_KO",
    "CASH_NO_TARGET_KO",
    "CHASE_LINE_KO",
    "CLASS_CURRENT_LINE_KO",
    "CLASS_PART_KO",
    "COST_BASIS_PROXY_KO",
    "CRYPTO_SHARE_LINE_KO",
    "DEFAULT_THRESHOLDS",
    "EFFECTIVE_N_LINE_KO",
    "EFFECTIVE_N_UNDER_LINE_KO",
    "EFFECTIVE_N_WHOLE_TOL",
    "effective_n_line_ko",
    "FEE_LINE_KO",
    "FEE_RECORDED_LINE_KO",
    "FLAT_SUFFIX_KO",
    "FX_MISSING_SKIPPED_KO",
    "HOLD_MEDIAN_LINE_KO",
    "IMPORTED_NO_NOTE_KO",
    "IMPORTED_ONLY_KO",
    "LAG_DETAIL_KO",
    "LAG_LINE_KO",
    "LAG_SINCE_START_KO",
    "LARGEST_BUY_LINE_KO",
    "LEARN_DISCLAIMER_KO",
    "LEVEL_LABELS_KO",
    "LEVEL_ORDER",
    "NOTE_LINE_KO",
    "NO_FEES_RECORDED_KO",
    "NO_POLICY_KO",
    "NO_RULES_KO",
    "NO_TARGET_CHOSEN_KO",
    "OPEN_POSITIONS_LINE_KO",
    "OPEN_POSITION_DETAIL_KO",
    "OVERSIZED_INDEX_LINE_KO",
    "OVERSIZED_LINE_KO",
    "REBUY_LINE_KO",
    "REBUY_WINDOW_LINE_KO",
    "SAMPLE_KO",
    "SELL_COUNT_LINE_KO",
    "SHORT_TRIPS_LINE_KO",
    "SKILL_LABELS_KO",
    "SKILL_LESSONS",
    "SUSPICIOUS_EXCLUDED_LINE_KO",
    "TOP1_LINE_KO",
    "TOTAL_RISK_CASH_LINE_KO",
    "TOTAL_RISK_LINE_KO",
    "TRIP_MEDIAN_LINE_KO",
    "BuySizing",
    "EvidenceLine",
    "Level",
    "Outcome",
    "Replay",
    "RoundTrip",
    "SellOutcome",
    "SkillEvidence",
    "SkillThresholds",
    "TopicsSource",
    "chasing_evidence",
    "class_drift_evidence",
    "concentration_evidence",
    "cost_blindness_evidence",
    "first_topics",
    "loss_holding_evidence",
    "no_journal_evidence",
    "oversizing_evidence",
    "rank_skills",
    "replay_trades",
    "rule_breaking_evidence",
    "sample_ko",
    "short_holding_evidence",
]
