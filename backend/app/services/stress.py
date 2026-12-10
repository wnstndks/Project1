"""Past crashes applied to today's holdings: "과거 폭락이 지금 내 돈에 오면" (plan M-B).

Not a forecast, not a signal and not advice: a few fixed past windows (an index peak to its
trough) applied to the money held today, in won. The arithmetic is the pure module
`app/strategy/stress.py`; this service feeds it and labels what it could not include.

Inputs, all read the way the other coach pages read them:
- Holdings: the coach's own holding views (`CoachService._holding_views`), so each value is
  the same won figure the diagnosis sums into `invested_krw`. Cash is left out and said so.
- Kind per holding: a coin; an ETF from `data/etf_catalog.py` whose tracked index this app
  keeps as a series (S&P 500, Nasdaq-100, Bitcoin, Ether), with its daily multiple for the
  leveraged and inverse funds; any other ETF (a bond, sector or dividend fund, or a fund the
  fundamentals cache says has no statements) is not given a stand-in: it keeps its own closes
  where they cover a window and is otherwise left out as "대리 지표를 정하지 못한 자산"
  (lead decision, plan M-B). A stock uses its Yahoo sector from the fundamentals cache when
  one is cached (no request is made for it here); without one the module uses the S&P 500.
- Series: adjusted final closes through `MarketDataService.get_history(final_only=True)`
  (cached in `price_bars`), from before the first window that can use them to today, so the
  recovery after each trough is in them. Upbit won closes for coins held in won, under their
  Upbit market name (`KRW-BTC`) so they never share a key with the dollar Bitcoin series.
  USD/KRW from its first bar (`assets.FX_USDKRW_FIRST`).
- Tolerance: the policy's "견딜 수 있는 하락" (saved, or the defaults), with `saved` so the
  screen can say the default standard is in use.

Fail soft: a series that cannot be fetched is listed in `missing_series` (`stale=True`) and
the holdings that needed it come back as left out (`no_data`). Nothing is replaced with
synthetic data or another index.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.assets import FX_USDKRW, FX_USDKRW_FIRST
from app.data.etf_catalog import etf_info
from app.data.provider import MarketDataError
from app.db.models import Currency, FundamentalsRow
from app.services.coach import CoachService
from app.services.fundamentals import from_payload
from app.services.market_data import MarketDataService, SymbolNotFoundError
from app.services.portfolio import quote_symbol
from app.strategy import stress as engine
from app.strategy.coach import HoldingView
from app.strategy.stress import (
    BTC_USD,
    COIN_DATA_START,
    KRW_BTC,
    NDX,
    SCENARIOS,
    SP500,
    HoldingStress,
    ScenarioResult,
    StressHolding,
)

ETH_USD = "ETH-USD"

# Closes are loaded from this long before a window's start, so the "as of start" close exists.
HISTORY_MARGIN = timedelta(days=30)
# The windows end in the past; a cache refreshed within this is read as it is.
HISTORY_MAX_AGE = timedelta(hours=12)

# The catalog's `tracks` text of the funds whose index or asset has a series here. Anything
# else is not guessed (no S&P 500 stand-in for a bond or sector fund).
TRACKED_SERIES: tuple[tuple[str, str], ...] = (
    ("S&P 500 Index", SP500),
    ("Nasdaq-100 Index", NDX),
    ("Bitcoin (", BTC_USD),
    ("Ether (", ETH_USD),
)
COIN_SERIES = frozenset({BTC_USD, ETH_USD, KRW_BTC})
# The `proxy_index` given to an ETF whose index is not known: never a key of `series`, so
# the module uses the fund's own closes when they cover a window and otherwise leaves it out.
_UNMAPPED = "unmapped:"

# --- Korean wording added by the service (the module's own texts are passed through) --------

NO_PROXY_LABEL_KO = "대리 지표를 정하지 못한 자산"
CASH_EXCLUDED_KO = "현금은 빼고 지금 가진 종목만 계산했어요."
FETCH_ERROR_KO = "일부 과거 시세를 지금 가져오지 못했어요. 그 시세가 필요한 종목은 합계에서 뺐어요."
EMPTY_KO = "보유 종목이 없어서 계산할 것이 없어요."
SERVICE_CAVEATS_KO: dict[str, str] = {
    "no_proxy": (
        "어떤 지수를 따라가는지 정하지 못한 ETF는 그때 자기 시세가 없으면 합계에서 뺐어요."
    ),
}
SERVICE_SERIES_NAMES_KO: dict[str, str] = {ETH_USD: "이더리움(달러 가격)"}

MISSING_LABELS_KO: dict[str, str] = {**engine.MISSING_LABELS_KO, "no_proxy": NO_PROXY_LABEL_KO}
CAVEATS_KO: dict[str, str] = {**engine.CAVEATS_KO, **SERVICE_CAVEATS_KO}
SERIES_NAMES_KO: dict[str, str] = {**engine.SERIES_NAMES_KO, **SERVICE_SERIES_NAMES_KO}


@dataclass(frozen=True)
class _Planned:
    holding: StressHolding
    symbol: str  # as the ledger names it ("BTC-USD" also for a coin held in won)
    name_ko: str | None  # the catalog's Korean name of an ETF


def _sector_and_etf(db: Session, symbols: Sequence[str]) -> dict[str, tuple[str | None, bool]]:
    """(sector, is a fund without statements) per symbol, from the fundamentals cache only."""
    if not symbols:
        return {}
    out: dict[str, tuple[str | None, bool]] = {}
    for row in db.scalars(select(FundamentalsRow).where(FundamentalsRow.symbol.in_(symbols))):
        data = from_payload(row.payload) if row.payload is not None else None
        no_statements = row.payload is None and row.fetched_at is not None
        out[row.symbol] = (data.sector if data is not None else None, no_statements)
    return out


def tracked_series(tracks: str) -> str | None:
    """The series key for a catalog fund's tracked index, or None when this app has none."""
    for prefix, key in TRACKED_SERIES:
        if tracks == prefix or (prefix.endswith("(") and tracks.startswith(prefix)):
            return key
    return None


def plan_holdings(
    views: Sequence[HoldingView], cached: Mapping[str, tuple[str | None, bool]]
) -> list[_Planned]:
    """The module's holdings: kind, stand-in index and multiple per ledger holding."""
    out: list[_Planned] = []
    for v in views:
        if v.asset_class == "crypto":
            key = quote_symbol(v.symbol, Currency(v.currency))
            h = StressHolding(key, "crypto", v.currency, v.value_krw, "coin")  # type: ignore[arg-type]
            out.append(_Planned(h, v.symbol, None))
            continue
        info = etf_info(v.symbol)
        sector, no_statements = cached.get(v.symbol, (None, False))
        if info is None and not no_statements:
            h = StressHolding(v.symbol, "stock", "USD", v.value_krw, "stock", sector=sector)
            out.append(_Planned(h, v.symbol, None))
            continue
        index = tracked_series(info.tracks) if info is not None else None
        name = info.name_ko if info is not None else None
        if index is None:
            h = StressHolding(
                v.symbol, "stock", "USD", v.value_krw, "index_etf", _UNMAPPED + v.symbol
            )
        elif info is not None and info.leverage != 1.0:
            h = StressHolding(
                v.symbol, "stock", "USD", v.value_krw, "leveraged_etf", index, info.leverage
            )
        else:
            h = StressHolding(v.symbol, "stock", "USD", v.value_krw, "index_etf", index)
        out.append(_Planned(h, v.symbol, name))
    return out


def _needed_series(planned: Sequence[_Planned]) -> dict[str, date]:
    """Every series key the holdings and the scenarios can use, with the date to load from."""
    stock_start = min(s.start for s in SCENARIOS) - HISTORY_MARGIN
    coin_windows = [s.start for s in SCENARIOS if s.start >= COIN_DATA_START]
    coin_start = min(coin_windows) - HISTORY_MARGIN if coin_windows else COIN_DATA_START
    need: dict[str, date] = {SP500: stock_start, BTC_USD: coin_start}
    for p in planned:
        h = p.holding
        need[h.symbol] = coin_start if h.kind == "coin" else stock_start
        if h.kind == "coin" and h.currency == "KRW":
            need[KRW_BTC] = coin_start
        index = engine.stand_in_index(h)
        if index is not None and not index.startswith(_UNMAPPED):
            need[index] = coin_start if index in COIN_SERIES else stock_start
    return need


class StressService:
    def __init__(
        self,
        db: Session,
        market: MarketDataService,
        coach: CoachService,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.db = db
        self.market = market
        self.coach = coach
        self.today = today

    def _closes(self, key: str, start: date) -> dict[date, float] | None:
        """Final closes of one series (adjusted for Yahoo symbols, as traded for Upbit won
        markets and the FX rate), or None when they cannot be fetched now."""
        try:
            rows = self.market.get_history(key, start, final_only=True, max_age=HISTORY_MAX_AGE)
        except (SymbolNotFoundError, MarketDataError):
            return None
        raw = key.startswith("KRW-") or key == FX_USDKRW
        out = {r.date: float(r.close if raw else r.adj_close) for r in rows}
        # The module refuses a close that is not a finite number > 0; such a bar is dropped
        # here rather than failing the whole page.
        return {d: c for d, c in out.items() if math.isfinite(c) and c > 0}

    def _tolerance(self) -> tuple[float, bool, bool]:
        policy = self.coach.get_policy()
        # Ids only: a stored row whose JSON cannot be decoded must not fail the page (ISSUE-092).
        policy_set = self.coach.policy_set()
        saved = self.coach.standard_saved()
        return float(policy["drawdown_tolerance_pct"]), policy_set, saved

    def report(self) -> dict:
        today = self.today()
        tolerance, policy_set, saved = self._tolerance()
        _, views = self.coach._holding_views()
        base = {
            "as_of": today,
            "title_ko": engine.TITLE_KO,
            "intro_ko": engine.INTRO_KO,
            "past_ko": engine.PAST_KO,
            "not_forecast_ko": engine.NOT_FORECAST_KO,
            "cash_excluded_ko": CASH_EXCLUDED_KO,
            "labels": {
                "path_ko": engine.PATH_LABELS_KO,
                "missing_ko": MISSING_LABELS_KO,
                "recovery_ko": engine.RECOVERY_LABELS_KO,
                "series_ko": SERIES_NAMES_KO,
                "caveats_ko": CAVEATS_KO,
            },
            "tolerance_pct": tolerance,
            "policy_set": policy_set,
            "saved": saved,
            "fx_first": FX_USDKRW_FIRST,
        }
        if not views:
            return base | {
                "empty": True,
                "empty_ko": EMPTY_KO,
                "total_value_krw": 0.0,
                "stale": False,
                "missing_series": [],
                "error_ko": None,
                "unmapped": [],
                "scenarios": [],
            }

        cached = _sector_and_etf(self.db, [v.symbol for v in views if v.asset_class == "stock"])
        planned = plan_holdings(views, cached)
        series: dict[str, dict[date, float]] = {}
        missing: list[str] = []
        # Every request (network inside `get_history`) is made before the module runs; each
        # series writes its own bars once its request is back.
        for key, start in _needed_series(planned).items():
            closes = self._closes(key, start)
            if closes is None:
                missing.append(key)
            else:
                series[key] = closes
        fx = self._closes(FX_USDKRW, FX_USDKRW_FIRST)
        if fx is None:
            missing.append(FX_USDKRW)
            fx = {}

        result = engine.stress_test(
            [p.holding for p in planned],
            series,
            fx,
            fx_first=FX_USDKRW_FIRST,
            tolerance_pct=tolerance,
        )
        by_key = {p.holding.symbol: p for p in planned}
        unmapped = [p for p in planned if (p.holding.proxy_index or "").startswith(_UNMAPPED)]
        return base | {
            "empty": False,
            "empty_ko": None,
            "total_value_krw": result.total_value_krw,
            "stale": bool(missing),
            "missing_series": [{"key": k, "name_ko": SERIES_NAMES_KO.get(k)} for k in missing],
            "error_ko": FETCH_ERROR_KO if missing else None,
            "unmapped": [
                {"symbol": p.symbol, "name_ko": p.name_ko, "value_krw": p.holding.value_krw}
                for p in unmapped
            ],
            "scenarios": [self._scenario(r, by_key) for r in result.scenarios],
        }

    @staticmethod
    def _holding(h: HoldingStress, reason: str | None, by_key: Mapping[str, _Planned]) -> dict:
        p = by_key[h.symbol]
        own = h.path == "own"
        return {
            "symbol": p.symbol,
            "name_ko": p.name_ko,
            "kind": h.kind,
            "value_now_krw": h.value_now_krw,
            "path": h.path,
            "path_label_ko": engine.PATH_LABELS_KO[h.path],
            # The series the path came from: the holding itself for "own" (its ledger name),
            # else the stand-in index.
            "source": p.symbol if own else h.source,
            "source_name_ko": None if own or h.source is None else SERIES_NAMES_KO.get(h.source),
            "multiple": h.multiple,
            "missing_reason": reason,
            "missing_label_ko": MISSING_LABELS_KO[reason] if reason is not None else None,
            "fx_applied": h.fx_applied,
            "ratio": h.ratio,
            "value_trough_krw": h.value_trough_krw,
            "drop_krw": h.drop_krw,
            "drop_pct": h.drop_pct,
        }

    def _scenario(self, r: ScenarioResult, by_key: Mapping[str, _Planned]) -> dict:
        """One scenario with the service's labels: a fund without a known index is "no_proxy"
        rather than "no_data", and a coin fund in a window before coin prices existed is
        "not_existed", as a coin is."""
        excluded: list[tuple[HoldingStress, str]] = []
        for h in r.excluded:
            reason = h.missing_reason or "no_data"
            planned = by_key[h.symbol].holding
            index = planned.proxy_index or ""
            if reason == "no_data" and index.startswith(_UNMAPPED):
                reason = "no_proxy"
            elif reason == "no_data" and index in COIN_SERIES and r.start < COIN_DATA_START:
                reason = "not_existed"
            excluded.append((h, reason))
        reasons = {reason for _, reason in excluded}
        caveats = [c for c in r.caveats if c not in ("no_data", "not_existed")]
        if "not_existed" in reasons:
            caveats.append("not_existed")
        if reasons & {"no_data", "no_fx"}:
            caveats.append("no_data")
        if "no_proxy" in reasons:
            caveats.append("no_proxy")
        caveats = [c for c in CAVEATS_KO if c in caveats]  # one fixed order
        rec = r.recovery
        biggest = by_key[r.biggest_drop].symbol if r.biggest_drop is not None else None
        return {
            "id": r.id,
            "name_ko": r.name_ko,
            "start": r.start,
            "end": r.end,
            "reference": r.reference,
            "reference_name_ko": SERIES_NAMES_KO.get(r.reference),
            "fx_mode": r.fx_mode,
            "fx_ratio": r.fx_ratio,
            "value_now_krw": r.value_now_krw,
            "value_trough_krw": r.value_trough_krw,
            "drop_krw": r.drop_krw,
            "drop_pct": r.drop_pct,
            "excluded_value_krw": r.excluded_value_krw,
            "coverage_pct": r.coverage_pct,
            "biggest_drop": biggest,
            "holdings": [self._holding(h, None, by_key) for h in r.holdings],
            "excluded": [self._holding(h, reason, by_key) for h, reason in excluded],
            "recovery": {
                "status": rec.status,
                "label_ko": engine.RECOVERY_LABELS_KO[rec.status],
                "reference": rec.reference,
                "peak_close": rec.peak_close,
                "trough_close": rec.trough_close,
                "recovery_date": rec.recovery_date,
                "days_from_peak": rec.days_from_peak,
                "days_from_trough": rec.days_from_trough,
                "data_end": rec.data_end,
            },
            "status": r.status,
            "caveats": [{"code": c, "text_ko": CAVEATS_KO[c]} for c in caveats],
        }
