"""Serve the buy-more / stop-loss rule checks (app/strategy/rules.py, DECISIONS.md D-027).

The engine is pure; this service feeds it. Each holding becomes a `PositionView` in its own
pricing currency (USD, or Upbit won for coins held in KRW), its final daily bars are loaded
from the market cache, `rules.evaluate` runs, and the forecaster's 1-month range is attached
as a reference probability. The user's rule settings live in one `rule_settings` row.

This is not a signal and places no orders; `AM_LIVE_TRADING` is read for display only.
"""

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.data.assets import base_symbol, resolve_symbol
from app.data.provider import MarketDataError
from app.db.models import (
    ActionKind,
    AssetType,
    CorporateAction,
    Currency,
    RuleSettingsRow,
    Side,
    Transaction,
)
from app.forecast.panel import AssetClass
from app.services.corporate_actions import confirmed_events
from app.services.errors import DomainError
from app.services.forecasts import ForecastService
from app.services.ledger import ZERO, split_quantity, timeline
from app.services.limits import (
    cash_has_target,
    crypto_cap_pct,
    effective_limits,
    recorded_cash_krw,
)
from app.services.market_data import MarketDataService, SymbolNotFoundError
from app.services.portfolio import Holding, PortfolioService, quote_symbol
from app.strategy.caps import holding_shares
from app.strategy.execution import KillState, KillSwitch
from app.strategy.rules import (
    BLOCK_LABELS,
    PROB_CAVEAT_KO,
    STATUS_LABELS,
    STOP_BASIS_LABELS_KO,
    AssetClassRule,
    LimitState,
    MovingAverageOrderError,
    PositionView,
    RuleSettings,
    SymbolRule,
    evaluate,
    prob_below,
    prob_below_label,
    weight_room_ko,
)

log = logging.getLogger(__name__)

# Bars loaded per holding: enough for a 60-bar average plus a 5-bar streak with margin, and
# the same window the forecaster's price panel uses.
BARS_LOOKBACK = timedelta(days=400)
# The forecast horizon the reference probability is read from.
REFERENCE_HORIZON = "1m"

# What the screen says, in place of the engine's or the provider's own words (ISSUE-084): one
# plain sentence each, with no symbol code, exception name or field name. The raw reason is
# logged for the next engineer.
HISTORY_NOT_FOUND_KO = "이 종목의 지난 시세를 찾지 못해 지금 가격으로만 점검했어요."
HISTORY_UNAVAILABLE_KO = (
    "지난 시세를 지금 받지 못해 지금 가격으로만 점검했어요. 잠시 뒤 다시 확인해 주세요."
)
HISTORY_EMPTY_KO = "아직 마감된 일별 시세가 없어 지금 가격으로만 점검했어요."
SKIPPED_REASON_KO = (
    "가격이나 평균단가를 확인할 수 없어 이 종목은 점검하지 못했어요. "
    "거래 내역에서 단가를 확인해 주세요."
)
STORED_SETTINGS_INVALID_KO = (
    "저장된 규칙 설정을 지금 기준으로 읽을 수 없어요. "
    "내 기준 화면의 세부 조정에서 값을 확인하고 다시 저장해 주세요."
)
SETTINGS_INVALID_KO = (
    "{where}맞지 않는 값이 있어요. 퍼센트 칸은 0보다 크고 100보다 작게, "
    "날 수·횟수 칸은 정수로 적어 주세요."
)
# Short average not shorter than the long one (ISSUE-089); `{where}` names the coin rule or a
# symbol's rule when the clash comes from an override.
# Named as the form's fields are ("짧은/긴 평균 가격의 날 수", `lib/rules.ts`), no "이동평균".
MA_ORDER_KO = (
    "{where}짧은 평균 가격의 날 수({short})는 긴 평균 가격의 날 수({long})보다 작아야 해요."
)

GLOBAL_FIELDS = tuple(f.name for f in fields(RuleSettings) if f.name not in ("targets", "crypto"))
CRYPTO_FIELDS = tuple(f.name for f in fields(AssetClassRule))
SYMBOL_FIELDS = tuple(f.name for f in fields(SymbolRule))


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _num(v: object) -> object:
    """Decimals from the API become the floats the engine works in; ints and bools stay."""
    return float(v) if isinstance(v, Decimal) else v


def add_steps_done(items: Iterable[Transaction | CorporateAction]) -> int:
    """Buys added since the current position started, from one symbol's replay order
    (`ledger.timeline`). The first buy of a position is not a step. A sell that empties the
    position ends it, so the next buy starts counting afresh; confirmed splits scale the
    quantity so a post-split sell closes the position exactly as the ledger sees it."""
    qty, buys = ZERO, 0
    for item in items:
        if isinstance(item, CorporateAction):
            if item.kind == ActionKind.SPLIT and qty > ZERO:
                qty = split_quantity(qty, item.value)
            continue
        if item.side == Side.BUY:
            if qty == ZERO:
                buys = 0
            buys += 1
            qty += item.quantity
        else:
            qty = max(qty - item.quantity, ZERO)
            if qty == ZERO:
                buys = 0
    return max(buys - 1, 0)


@dataclass(frozen=True)
class WeightView:
    """One holding's `PositionView` weight fields (`weight_pct`, `includes_cash`,
    `target_share_pct`)."""

    pct: float
    includes_cash: bool
    target_share_pct: float | None


class RuleService:
    def __init__(
        self,
        db: Session,
        market: MarketDataService,
        portfolio: PortfolioService,
        settings: Settings | None = None,
        forecasts: ForecastService | None = None,
        today: Callable[[], date] = date.today,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.db = db
        self.market = market
        self.portfolio = portfolio
        self.settings = settings or get_settings()
        self.forecasts = forecasts
        self.today = today
        self.now = now

    # --- settings --------------------------------------------------------------------------

    def defaults(self) -> RuleSettings:
        try:
            return RuleSettings.from_config(self.settings)
        except MovingAverageOrderError as exc:
            # The server's own default periods clash (ISSUE-089): one plain 422 sentence with
            # both periods, never a 500 with the engine's text. The setting is checked at
            # startup too; this is the guard for every caller (rules, coach, learn).
            log.warning("Default rule settings rejected by the engine: %s", exc)
            raise DomainError(_ma_order_ko(exc), code="invalid_rule_settings") from exc

    def _row(self) -> RuleSettingsRow | None:
        return self.db.get(RuleSettingsRow, 1)

    def get_settings(self) -> RuleSettings:
        """The stored rules, or the `AM_RULES_*` defaults while nothing is stored."""
        row = self._row()
        return self.defaults() if row is None else self._from_row(row)

    def _from_row(self, row: RuleSettingsRow) -> RuleSettings:
        defaults = self.defaults()
        stored = dict(row.global_json or {})
        kwargs = {k: getattr(defaults, k) for k in GLOBAL_FIELDS}
        kwargs.update({k: v for k, v in stored.items() if k in GLOBAL_FIELDS})
        crypto_stored = stored.get("crypto")
        crypto = (
            defaults.crypto
            if crypto_stored is None
            else AssetClassRule(**{k: v for k, v in crypto_stored.items() if k in CRYPTO_FIELDS})
        )
        targets = {
            s: SymbolRule(**{k: v for k, v in (t or {}).items() if k in SYMBOL_FIELDS})
            for s, t in (row.targets_json or {}).items()
        }
        try:
            return RuleSettings(**kwargs, crypto=crypto, targets=targets)
        except (TypeError, ValueError) as exc:
            # A stored value the current engine rejects (its constraints changed, or the row
            # was edited by hand): say so instead of quietly falling back to the defaults.
            log.warning("Stored rule settings rejected by the engine: %s", exc)
            raise DomainError(STORED_SETTINGS_INVALID_KO, code="invalid_rule_settings") from exc

    def settings_payload(self) -> dict:
        row = self._row()
        current = self.get_settings()
        defaults = self.defaults()
        return {
            "global": _global_dict(current),
            "crypto": asdict(current.crypto),
            "targets": {s: asdict(r) for s, r in current.targets.items()},
            "defaults": {"global": _global_dict(defaults), "crypto": asdict(defaults.crypto)},
            "warnings": list(current.validate_notes()),
            "updated_at": row.updated_at if row is not None else None,
            "live_trading": self.settings.live_trading,
        }

    def update_settings(
        self,
        global_values: Mapping[str, object],
        crypto_values: Mapping[str, object] | None,
        targets: Mapping[str, Mapping[str, object]],
    ) -> dict:
        """Validate through the engine (`RuleSettings.__post_init__`) and store. Symbols are
        normalized to their dollar form (`KRW-BTC` → `BTC-USD`); an override whose fields are
        all empty is dropped, which means "use the global value"."""
        try:
            kwargs = {k: _num(global_values[k]) for k in GLOBAL_FIELDS}
            crypto = (
                self.defaults().crypto
                if crypto_values is None
                else AssetClassRule(**{k: _num(crypto_values.get(k)) for k in CRYPTO_FIELDS})
            )
            parsed: dict[str, SymbolRule] = {}
            for raw, over in targets.items():
                try:
                    symbol = base_symbol(resolve_symbol(raw))
                except ValueError as exc:
                    raise DomainError(
                        f"'{raw.strip()}'은 종목 티커 모양이 아니에요. "
                        "영어 티커(예: AAPL)로 적어 주세요.",
                        code="invalid_rule_settings",
                    ) from exc
                values = {
                    k: _num(v) for k, v in over.items() if k in SYMBOL_FIELDS and v is not None
                }
                if not values:
                    continue
                if symbol in parsed:
                    raise DomainError(
                        f"{_display(symbol)} 규칙이 두 번 들어왔어요. 하나만 남겨 주세요.",
                        code="invalid_rule_settings",
                    )
                parsed[symbol] = SymbolRule(**values)
            rules = RuleSettings(**kwargs, crypto=crypto, targets=parsed)
        except MovingAverageOrderError as exc:
            log.info("Rule settings rejected by the engine: %s", exc)
            raise DomainError(_ma_order_ko(exc), code="invalid_rule_settings") from exc
        except (TypeError, ValueError, KeyError) as exc:
            log.info("Rule settings rejected by the engine: %s", exc)
            raise DomainError(_settings_problem_ko(exc), code="invalid_rule_settings") from exc

        row = self._row()
        if row is None:
            row = RuleSettingsRow(id=1, global_json={}, targets_json={})
            self.db.add(row)
        row.global_json = _global_dict(rules) | {"crypto": asdict(rules.crypto)}
        row.targets_json = {
            s: {k: v for k, v in asdict(r).items() if v is not None}
            for s, r in rules.targets.items()
        }
        row.updated_at = self.now()
        self.db.commit()
        return self.settings_payload()

    # --- kill switch -----------------------------------------------------------------------

    def reset_kill_switch(self, detail: str = "") -> KillState:
        """Resume paper trading after a trip. The actor is always the user (D-033 §7): the
        system trips, only the user resets. Already off: nothing is written, the state is
        returned as is, so a double click does not add a second reset event."""
        switch = KillSwitch(self.db, clock=self.now)
        if switch.state().tripped:
            switch.reset(actor="user", detail=detail)
        return switch.state()

    # --- checks ----------------------------------------------------------------------------

    def check_all(self) -> dict:
        rules = self.get_settings()
        kill = KillSwitch(self.db).state()
        cash_krw = recorded_cash_krw(self.db, self.market)
        limits = LimitState(
            # The saved standard's own cap, read now: a preset chosen a moment ago counts
            # (ISSUE-111), and it is the number the coach and the before-buy check use.
            limits=effective_limits(self.db, self.settings),
            kill_switch_tripped=kill.tripped,
            kill_switch_reason=kill.reason_code,
            cash_recorded=cash_krw is not None,
        )
        holdings = [h for h in self.portfolio.holdings() if h.quantity > ZERO]
        # What the one-holding cap is a share of: the holdings plus the written-down cash, the
        # coach's own arithmetic in won (ISSUE-123).
        values = {h.symbol: float(h.market_value_krw) for h in holdings}
        shares_of_whole = holding_shares(values, cash_krw)
        # The coins together over the same whole, against the standard's coin cap: a coin's
        # buy-more review is held back once they are at it (ISSUE-137), as the before-buy
        # check gives no room.
        limits = replace(
            limits,
            crypto_weight_pct=sum(
                shares_of_whole[h.symbol] for h in holdings if h.asset_type == AssetType.CRYPTO
            ),
            max_crypto_weight_pct=crypto_cap_pct(self.db, self.settings),
        )
        with_cash = cash_krw is not None and cash_krw > 0
        # The symbol's own target is a share of the holdings alone unless cash has a target
        # too (`coach.construct_targets` reads it over the same base).
        target_shares = (
            holding_shares(values)
            if with_cash and not cash_has_target(self.db, self.settings)
            else {}
        )
        # Total equity in each pricing currency, for the loss-at-stop share: the holdings'
        # value, without cash (the coach's stop-line total has the same base).
        equity_usd = float(sum((h.market_value for h in holdings), ZERO))
        equity_krw = float(sum((h.market_value_krw for h in holdings), ZERO))
        txs = list(self.db.scalars(select(Transaction)))
        splits = [e for e in confirmed_events(self.db) if e.kind == ActionKind.SPLIT]
        today = self.today()

        checks: list[dict] = []
        skipped: list[dict] = []
        for h in holdings:
            steps = add_steps_done(
                timeline(
                    [t for t in txs if t.symbol == h.symbol],
                    [e for e in splits if e.symbol == h.symbol],
                )
            )
            krw = h.currency == Currency.KRW
            weight = WeightView(shares_of_whole[h.symbol], with_cash, target_shares.get(h.symbol))
            try:
                checks.append(
                    self._check(
                        h, steps, rules, limits, today, equity_krw if krw else equity_usd, weight
                    )
                )
            except ValueError as exc:
                # The engine fails closed on input it cannot judge (e.g. a zero average cost
                # from a trade without an FX rate). Report it rather than invent a status.
                log.warning("Rule check skipped %s: %s", h.symbol, exc)
                skipped.append({"symbol": h.symbol, "reason": SKIPPED_REASON_KO})
        # Loss if every stop-loss were hit, as a share of total equity. Each check's share is
        # already against the equity in its own pricing currency, and the won and dollar
        # totals are the same holdings at today's rate, so the shares simply add up.
        shares = [c["risk_pct_equity"] for c in checks if c["risk_pct_equity"] is not None]
        return {
            "checks": checks,
            "skipped": skipped,
            "total_risk_pct_equity": sum(shares) if shares else None,
            # Holdings already under their stop lines count as 0 in that sum (the loss is past
            # the line), so whoever prints it says how many are left out (ISSUE-114).
            "total_risk_left_out": sum(1 for c in checks if c["below_stop"]),
            "kill_switch": kill_switch_payload(kill),
            "live_trading": self.settings.live_trading,
            "labels": {
                "status": dict(STATUS_LABELS),
                "block": dict(BLOCK_LABELS),
                "prob_caveat": PROB_CAVEAT_KO,
            },
            "settings_notes": list(rules.validate_notes()),
            "checked_at": self.now(),
        }

    def _check(
        self,
        h: Holding,
        steps: int,
        rules: RuleSettings,
        limits: LimitState,
        today: date,
        equity: float,
        weight: WeightView,
    ) -> dict:
        # Everything in the position's pricing currency: Upbit won for KRW coins (their
        # average cost is exact in won), dollars otherwise.
        krw = h.currency == Currency.KRW
        price = float(h.price_krw if krw else h.price)
        avg_cost = float(h.avg_cost_krw if krw else h.avg_cost)
        asset_class: AssetClass = "crypto" if h.asset_type == AssetType.CRYPTO else "stock"
        bars, history_error = self._bars(quote_symbol(h.symbol, h.currency), today)
        position = PositionView(
            symbol=h.symbol,
            asset_class=asset_class,
            quantity=float(h.quantity),
            avg_cost=avg_cost,
            price=price,
            weight_pct=weight.pct,
            includes_cash=weight.includes_cash,
            target_share_pct=weight.target_share_pct,
            add_steps_done=steps,
            # So the trigger details name prices as the stop line is shown ("$359.98", "N원").
            currency="KRW" if krw else "USD",
        )
        has_bars = bars is not None and not bars.empty
        check = evaluate(
            position,
            bars,
            rules,
            limits,
            as_of=None if has_bars else today,
            equity=equity if equity > 0 else None,
        )
        prob, prob_label, forecast_status = self._cut_prob(h, check.levels.cut_price, krw)
        return {
            "symbol": h.symbol,
            "asset_type": h.asset_type,
            "currency": h.currency,
            "status": check.status,
            "label_ko": check.label_ko,
            "chip_ko": check.chip_ko,
            "triggers": [asdict(t) for t in check.triggers],
            "levels": asdict(check.levels),
            "rule": asdict(rules.resolve(h.symbol, asset_class)),
            "price": price,
            "avg_cost": avg_cost,
            "quantity": float(h.quantity),
            "weight_pct": weight.pct,
            "weight_includes_cash": weight.includes_cash,
            "add_steps_done": steps,
            "cut_distance_pct": check.cut_distance_pct,
            "add_distance_pct": check.add_distance_pct,
            "blocked_by": list(check.blocked_by),
            "blocked_labels": [BLOCK_LABELS.get(c, c) for c in check.blocked_by],
            "add_cap_krw": check.add_cap_krw,
            "risk_pct_equity": check.risk_pct_equity,
            "weight_room_pt": check.weight_room_pt,
            # Over the cap is said as such (the weight beside the cap), never "0.0 left".
            "over_cap_pt": check.over_cap_pt,
            "cap_status": check.cap_status,
            "weight_room_ko": weight_room_ko(
                check.weight_room_pt,
                check.over_cap_pt,
                weight.pct,
                includes_cash=weight.includes_cash,
            ),
            # The one stop line (`levels.cut_price`) is reached and the position is in a loss:
            # the amber "손절선 아래" chip and every count of it read only this.
            "below_stop": check.below_stop,
            # Which basis set `levels.cut_price`: "avg_cost" or "trailing" (strictly higher).
            "stop_basis": check.stop_basis,
            "stop_basis_ko": STOP_BASIS_LABELS_KO[check.stop_basis],
            "notes": list(check.notes),
            "as_of": check.as_of,
            "bars": int(len(bars)) if has_bars else 0,
            "history_error": history_error,
            "cut_prob_1m": prob,
            "cut_prob_1m_label": prob_label,
            "forecast_status": forecast_status,
        }

    def _bars(self, qsym: str, today: date) -> tuple[pd.DataFrame | None, str | None]:
        """Final daily bars of the pricing symbol, or None with the reason they are missing.
        No synthetic fallback: the check then runs on the price alone and says so."""
        try:
            rows = self.market.get_history(qsym, today - BARS_LOOKBACK, final_only=True)
        except SymbolNotFoundError:
            log.warning("Rule check: no price history for %s", qsym)
            return None, HISTORY_NOT_FOUND_KO
        except MarketDataError as exc:
            log.warning("Rule check: price history for %s failed: %s", qsym, exc)
            return None, HISTORY_UNAVAILABLE_KO
        if not rows:
            return None, HISTORY_EMPTY_KO
        frame = pd.DataFrame(
            {
                "date": [r.date for r in rows],
                "close": [r.close for r in rows],
                "high": [r.high for r in rows],
            }
        )
        return frame, None

    def _cut_prob(
        self, h: Holding, cut_price: float, krw: bool
    ) -> tuple[float | None, str | None, str]:
        """Reference only: how likely the 1-month forecast range puts the close below the
        stop-loss price. The forecast is in dollars; a won level is converted with the
        forecast's premium-included rate (`krw_rate`) or, failing that, today's USD/KRW."""
        if self.forecasts is None:
            return None, None, "unavailable"
        try:
            fc = self.forecasts.forecast(h.symbol)
        except DomainError as exc:
            # not_trained / insufficient_history / not a held symbol: shown as the reason.
            return None, None, exc.code or "unavailable"
        except Exception as exc:  # inference touches the market cache and model files
            log.warning("Forecast reference for %s failed: %s", h.symbol, type(exc).__name__)
            return None, None, f"error:{type(exc).__name__}"
        horizon = next((x for x in fc["horizons"] if x["horizon"] == REFERENCE_HORIZON), None)
        if horizon is None:
            return None, None, "no_1m_horizon"
        level = cut_price
        if krw:
            rate = fc.get("krw_rate")
            if rate is None:
                rate = float(self.market.usd_krw().price)
            level = cut_price / rate
        args = (level, horizon["base_price"], horizon["p10"], horizon["p50"], horizon["p90"])
        p = prob_below(*args)
        if p is None:
            return None, None, "invalid_quantiles"
        return p, prob_below_label(*args), "ok"


def _display(symbol: str) -> str:
    """The name a reader knows: "BTC-USD" → "BTC"."""
    return symbol.removesuffix("-USD")


def _settings_problem_ko(exc: Exception) -> str:
    """The engine's refusal (`targets[AAPL].target_weight_pct must be …`) as one sentence that
    says where to look: which symbol's rule or the coin rule, never the field name."""
    text = str(exc)
    target = re.search(r"targets\[([^\]]+)\]", text)
    if target:
        where = f"{_display(target.group(1))} 종목 규칙에 "
    elif text.startswith("crypto."):
        where = "코인 규칙에 "
    else:
        where = "규칙 설정에 "
    return SETTINGS_INVALID_KO.format(where=where)


def _ma_order_ko(exc: MovingAverageOrderError) -> str:
    """The engine's moving-average order refusal as one sentence with both periods; a coin or
    symbol override says whose rule it is (`display_symbol`, "BTC" not "BTC-USD")."""
    if exc.scope == "symbol" and exc.symbol:
        where = f"{_display(exc.symbol)} 종목 규칙의 "
    elif exc.scope == "crypto":
        where = "코인 규칙의 "
    else:
        where = ""
    return MA_ORDER_KO.format(where=where, short=exc.short, long=exc.long)


def _global_dict(rules: RuleSettings) -> dict:
    return {k: getattr(rules, k) for k in GLOBAL_FIELDS}


def kill_switch_payload(state: KillState) -> dict:
    """`KillSwitchOut` fields from the engine's state."""
    return {
        "tripped": state.tripped,
        "reason_code": state.reason_code,
        "detail": state.detail,
        "since": state.since,
    }
