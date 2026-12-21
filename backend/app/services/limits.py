"""The standard every screen judges my holdings by (ISSUE-111, ISSUE-123).

One "한 종목 최대 비중" for the whole app: the app's safety limits (`AM_RISK_*`) narrowed by the
standard the user saved (`Policy.limits`), and one whole it is a share of: the holdings plus
the cash the user wrote down. The coach has the policy object and the cash record and reads
them strictly; `effective_limits`, `cash_has_target` and `recorded_cash_krw` are for a service
that has only the database (the rule check, which the coach itself depends on), so both end at
the same numbers. The stored cash is parsed here for the coach too (`parse_cash`).

Not for paper trading, the backtest or the strategy scoring: those keep
`RiskLimits.from_settings` alone (D-033), so a personal standard never changes a track record.
"""

import json
import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import Text, select, type_coerce
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import PolicySettingsRow
from app.services.market_data import MarketDataService
from app.strategy.coach import CashRecord, Policy, cash_is_compared
from app.strategy.risk import RiskLimits

log = logging.getLogger(__name__)

# The goal fields have no limit in them; a broken goal must not decide the weight cap.
_NUMBER_FIELDS = (
    "drawdown_tolerance_pct",
    "max_position_weight_pct",
    "max_crypto_weight_pct",
    "max_total_risk_pct",
    "rebalance_band_pt",
    "target_stock_pct",
    "target_crypto_pct",
    "target_cash_pct",
)


def decode_json_object(raw: object) -> dict | None:
    """A stored JSON column as a dict: `{}` for null, None when the text is not JSON or not an
    object (ISSUE-092). The caller logs and reports it; nothing raw reaches the screen."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, bytes | bytearray):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str):
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    if value is None:
        return {}
    return value if isinstance(value, dict) else None


def _stored(db: Session, column: str) -> object:
    """One JSON column of the single policy row as text (None: no row, or null). Read without
    the ORM: a column that is not JSON would fail there, outside any handler (ISSUE-092)."""
    table = PolicySettingsRow.__table__
    return db.execute(
        select(type_coerce(table.c[column], Text)).where(table.c.id == 1)
    ).scalar_one_or_none()


def _policy(db: Session, settings: Settings) -> Policy | None:
    """The stored policy without its goal, the defaults while none is stored, None when the
    row cannot be read (not JSON, a value the engine refuses); the reason is logged."""
    try:
        policy = Policy.from_config(settings)
        stored = decode_json_object(_stored(db, "policy_json"))
        if stored is None:
            raise ValueError("the stored policy is not a JSON object")
        return replace(
            policy,
            **{k: float(stored[k]) for k in _NUMBER_FIELDS if stored.get(k) is not None},
        )
    except (TypeError, ValueError) as exc:
        log.warning("Stored policy not usable for the limits: %s", exc)
        return None


def effective_limits(db: Session, settings: Settings) -> RiskLimits:
    """`Policy.limits(RiskLimits.from_settings(settings))` with the stored policy, or with the
    defaults while none is stored. A stored policy that cannot be read leaves the app's own
    safety limits in force, never an error: the rule check must answer whatever is in the row
    (ISSUE-092)."""
    base = RiskLimits.from_settings(settings)
    policy = _policy(db, settings)
    return base if policy is None else policy.limits(base)


def crypto_cap_pct(db: Session, settings: Settings) -> float:
    """The "코인 전체 최대 비중" (percent) of the stored policy, the coach's own crypto cap; the
    defaults' while none is stored or the row cannot be read. Not a `RiskLimits` field: paper
    trading has no crypto cap (D-033)."""
    policy = _policy(db, settings)
    return (policy or Policy.from_config(settings)).max_crypto_weight_pct


def cash_has_target(db: Session, settings: Settings) -> bool:
    """Whether written-down cash is one of the compared classes (`coach.cash_is_compared`):
    the symbol targets are then shares of the holdings plus cash, else of the holdings."""
    policy = _policy(db, settings)
    return policy is not None and cash_is_compared(policy, True)


def _amount(value: object) -> Decimal:
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("a stored cash amount is not a number") from exc
    if not amount.is_finite():
        raise ValueError("a stored cash amount is not a finite number")
    return amount


def parse_cash(stored: Mapping[str, object]) -> dict | None:
    """The stored cash column as `{"krw", "usd", "as_of"}` (Decimal, Decimal, date), None
    while nothing is written down. ValueError when it cannot be used (not numbers, no date, an
    amount the engine refuses). One parser for the coach and the rule check."""
    if not stored:
        return None
    day = stored.get("as_of")
    if isinstance(day, datetime):
        day = day.date()
    cash = {
        "krw": _amount(stored.get("krw", 0)),
        "usd": _amount(stored.get("usd", 0)),
        "as_of": day if isinstance(day, date) else date.fromisoformat(str(day)),
    }
    CashRecord(float(cash["krw"]), float(cash["usd"]), cash["as_of"])
    return cash


def recorded_cash_krw(db: Session, market: MarketDataService) -> float | None:
    """The written-down cash in won at today's rate, the coach's own figure; None while none
    is written down. A record that cannot be read counts as none (logged): the rule check
    then judges the holdings alone instead of failing (ISSUE-123)."""
    stored = decode_json_object(_stored(db, "cash_json"))
    try:
        if stored is None:
            raise ValueError("the stored cash record is not a JSON object")
        cash = parse_cash(stored)
    except (TypeError, ValueError) as exc:
        log.warning("Stored cash record not usable, weights without cash: %s", exc)
        return None
    if cash is None:
        return None
    record = CashRecord(float(cash["krw"]), float(cash["usd"]), cash["as_of"])
    return record.total_krw(float(market.usd_krw().price))
