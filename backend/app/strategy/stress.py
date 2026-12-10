"""Past crashes applied to today's holdings: "과거 폭락이 지금 내 돈에 오면" (plan M-B).

This is not a forecast and not a signal. It takes a few fixed past windows (an index peak to
its trough) and asks one question: if the same moves happened to the money I hold today, how
much would be left at the trough, in KRW? Nobody knows when the next fall comes; the point is
to see in advance whether I could bear one (`INTRO_KO`).

Per holding and scenario a price path is chosen, in this order, and the choice is reported:

1. `own`: the holding's own closes when they cover the whole window ("실제로 겪은 값").
2. A stand-in by kind when they do not:
   - `index_etf` -> the index the caller names (`proxy_index`, e.g. "^GSPC"), path `proxy`;
   - `leveraged_etf` (also inverse) -> that index rebuilt with a daily reset at `multiple`,
     path `leveraged`: value ratio = prod(1 + multiple * r_d) over the window's daily index
     returns r_d (not multiple * the window return). A day with 1 + multiple * r_d <= 0 wipes
     the fund out (ratio 0). Fees and borrowing costs are not modelled (`CAVEATS_KO`);
   - `stock` -> Nasdaq-100 (`NDX`) for the Technology / Communication Services sectors,
     S&P 500 (`SP500`) otherwise, path `proxy`;
   - `coin` -> Bitcoin, path `proxy`. A KRW (Upbit) coin uses the KRW Bitcoin closes
     (`KRW_BTC`, Upbit, kimchi premium included) when they cover the window, else the USD
     Bitcoin closes (`BTC_USD`) times the window's USD/KRW path. The KRW series comes first
     because it is what a KRW holder actually lived through.
3. `missing`, excluded from the totals and reported on its own, never silently replaced:
   - `not_existed`: a coin in a window that starts before `COIN_DATA_START` (no coin price
     history then: "그때는 없던 자산");
   - `no_data`: the stand-in series was not given or does not cover the window;
   - `no_fx`: a USD holding (or a KRW coin on the USD Bitcoin path) in a window that needs the
     USD/KRW path, when the FX series does not cover it.

FX: USD holdings are valued in KRW. For a window that starts on or after `fx_first` (the first
USD/KRW date the caller has, `assets.FX_USDKRW_FIRST` in the service) the window's USD/KRW path
is applied, so the 2008 won weakness that softened the fall of dollar assets shows. For an
earlier window (the dot-com crash) the rate is held fixed and the scenario says so
(`fx_mode="fixed"`, caveat `fx_fixed`). `fx_first` is a parameter so this module does not
depend on the data layer.

"Covers the window": a close on or before the start and on or before the end, each no more
than `MAX_STALE_DAYS` older than that date, and no gap longer than `MAX_GAP_DAYS` between the
closes in between. Values are read "as of" a date: the last close on or before it. The FX
series needs only the two as-of closes (start and end, each at most `MAX_STALE_DAYS` old):
inner gaps are allowed there because only fx(end) / fx(start) is used.

Recovery: the scenario's reference series (`Scenario.reference`) must close at or above its
close at the start (the prior peak) on some date after the trough; the days are calendar days
from the peak and from the trough. When it has not happened by the last close given the status
is `not_yet` ("아직 회복 안 됨"). Index series are price indexes (dividends excluded).

Status against the user's tolerable drawdown uses the four codes of `src/lib/status.ts`:
`inside`, `near` (past `NEAR_SHARE` of the tolerance), `over`, `unknown` (no tolerance, nothing
included, or less than `MIN_COVERAGE_PCT` of the money included). Korean chip words live in the
frontend; the labels and caveats below are short sentences for the service and the UI.

Pure functions: no database, no network, no pandas. Amounts are KRW floats, `*_pct` are percent
(0-100 scale), a drop is a positive number when money was lost. Invalid input fails closed with
ValueError, and every number in the result is finite.
"""

import bisect
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from datetime import date, datetime
from typing import Literal

from app.strategy.caps import NEAR_LIMIT

# --- Series names (the caller supplies these keys in `series`) ---------------------------------

SP500 = "^GSPC"
NDX = "^NDX"
BTC_USD = "BTC-USD"
KRW_BTC = "KRW-BTC"

# First Yahoo BTC-USD bar. A coin in a window that starts earlier "did not exist then".
COIN_DATA_START = date(2014, 9, 17)

# Yahoo sector names whose stocks stand in with the Nasdaq-100 (compared case-insensitively).
NASDAQ_SECTORS = frozenset({"technology", "communication services"})

# Coverage of a window (see module doc). 10 days lets the 2001-09-11 market closure through.
MAX_STALE_DAYS = 7
MAX_GAP_DAYS = 10

# Display thresholds (`caps.NEAR_LIMIT`, the last tenth as on every screen), not limits.
NEAR_SHARE = NEAR_LIMIT
MIN_COVERAGE_PCT = 75.0
_EPS = 1e-9

# A leveraged / inverse fund multiple outside this is rejected as bad input.
MAX_ABS_MULTIPLE = 5.0

Kind = Literal["stock", "index_etf", "leveraged_etf", "coin"]
AssetClass = Literal["stock", "crypto"]
Currency = Literal["USD", "KRW"]
PathKind = Literal["own", "proxy", "leveraged", "missing"]
MissingReason = Literal["not_existed", "no_data", "no_fx"]
FxMode = Literal["path", "fixed", "missing", "not_needed"]
StatusCode = Literal["inside", "near", "over", "unknown"]
RecoveryStatus = Literal["recovered", "not_yet", "unknown"]

KINDS: tuple[str, ...] = ("stock", "index_etf", "leveraged_etf", "coin")

# --- Korean wording (one short sentence each; no advice words, no gain/loss framing) ----------

INTRO_KO = "언제 올지는 아무도 몰라요. 왔을 때 견딜 수 있는지를 미리 보는 거예요."
PAST_KO = "과거는 미래를 보장하지 않아요."
NOT_FORECAST_KO = "앞으로 일어날 일을 맞히는 계산이 아니에요."
TITLE_KO = "과거 폭락이 지금 내 돈에 오면"

PATH_LABELS_KO: dict[str, str] = {
    "own": "실제로 겪은 값",
    "proxy": "비슷한 지수로 대신 계산",
    "leveraged": "지수를 매일 배수로 다시 맞춰 계산",
    "missing": "합계에서 뺌",
}

MISSING_LABELS_KO: dict[str, str] = {
    "not_existed": "그때는 없던 자산",
    "no_data": "그때 시세를 찾지 못함",
    "no_fx": "그때 환율을 찾지 못함",
}

SERIES_NAMES_KO: dict[str, str] = {
    SP500: "S&P500(미국 큰 회사 500곳)",
    NDX: "나스닥100(미국 기술 회사 중심 100곳)",
    BTC_USD: "비트코인(달러 가격)",
    KRW_BTC: "비트코인(업비트 원화 가격)",
}

RECOVERY_LABELS_KO: dict[str, str] = {
    "recovered": "이전 고점을 되찾음",
    "not_yet": "아직 회복 안 됨",
    "unknown": "확인 못 함",
}

CAVEATS_KO: dict[str, str] = {
    "fx_fixed": "그때는 원·달러 환율 기록이 없어 지금 환율로 고정했어요.",
    "proxy": "그때 시세가 없는 종목은 비슷한 지수의 움직임으로 대신했어요.",
    "leveraged": "레버리지·인버스 상품은 지수를 매일 배수로 다시 맞춰 계산했고 수수료는 뺐어요.",
    "not_existed": "그때는 없던 자산은 합계에서 뺐어요.",
    "no_data": "시세나 환율을 찾지 못한 종목은 합계에서 뺐어요.",
    "low_coverage": "뺀 돈이 많아서 내 기준과 비교하지 않았어요.",
    "kimchi": "원화 코인은 업비트 원화 가격으로 계산해서 김치 프리미엄 변화도 들어 있어요.",
    "price_index": "지수는 배당을 뺀 가격이라 회복 기간이 실제보다 조금 길게 나올 수 있어요.",
}
CAVEAT_CODES: tuple[str, ...] = tuple(CAVEATS_KO)


def _finite(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _check_date(d: object, what: str) -> None:
    if not isinstance(d, date) or isinstance(d, datetime):
        raise ValueError(f"{what} must be a date (not a datetime)")


# --- Scenarios --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Scenario:
    """A fixed past window from a peak (`start`) to the trough (`end`) of `reference`."""

    id: str
    name_ko: str
    start: date
    end: date
    reference: str

    def __post_init__(self) -> None:
        if not self.id or self.id != self.id.strip():
            raise ValueError("scenario id must be a non-empty trimmed string")
        if not self.name_ko.strip():
            raise ValueError(f"scenario {self.id}: name_ko is empty")
        _check_date(self.start, f"scenario {self.id} start")
        _check_date(self.end, f"scenario {self.id} end")
        if not self.start < self.end:
            raise ValueError(f"scenario {self.id}: start must be before end")
        if not self.reference or self.reference != self.reference.strip():
            raise ValueError(f"scenario {self.id}: reference must be a non-empty trimmed string")


# Peak and trough closes of the reference series (S&P 500 for the stock crashes, Bitcoin for
# the coin winter).
SCENARIOS: tuple[Scenario, ...] = (
    Scenario("dotcom", "닷컴 거품 붕괴", date(2000, 3, 24), date(2002, 10, 9), SP500),
    Scenario("gfc", "금융위기", date(2007, 10, 9), date(2009, 3, 9), SP500),
    Scenario("covid", "코로나", date(2020, 2, 19), date(2020, 3, 23), SP500),
    Scenario("rates2022", "금리 인상", date(2022, 1, 3), date(2022, 10, 12), SP500),
    Scenario("crypto2018", "코인 겨울", date(2017, 12, 17), date(2018, 12, 15), BTC_USD),
)


# --- Inputs -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StressHolding:
    """One holding today.

    `value_krw`: what it is worth now in KRW. `kind` picks the stand-in when the holding's own
    closes do not cover a window. `proxy_index` is required for `index_etf` / `leveraged_etf`
    (the index it follows, a key of `series`) and must be None otherwise. `multiple` is
    required for `leveraged_etf` (3.0, -1.0, ...) and must be None otherwise. `sector` is the
    stock's sector name (None means "not technology"). The holding's own closes are read from
    `series[symbol]` and must be in the holding's currency (a KRW coin: its Upbit KRW closes).
    """

    symbol: str
    asset_class: AssetClass
    currency: Currency
    value_krw: float
    kind: Kind
    proxy_index: str | None = None
    multiple: float | None = None
    sector: str | None = None

    def __post_init__(self) -> None:
        s = self.symbol
        if not isinstance(s, str) or not s or s != s.strip():
            raise ValueError("holding symbol must be a non-empty trimmed string")
        if self.kind not in KINDS:
            raise ValueError(f"{s}: unknown kind {self.kind!r}")
        if self.asset_class not in ("stock", "crypto"):
            raise ValueError(f"{s}: unknown asset_class {self.asset_class!r}")
        if (self.kind == "coin") != (self.asset_class == "crypto"):
            raise ValueError(f"{s}: kind {self.kind} does not match asset_class {self.asset_class}")
        if self.currency not in ("USD", "KRW"):
            raise ValueError(f"{s}: unknown currency {self.currency!r}")
        if self.asset_class == "stock" and self.currency != "USD":
            raise ValueError(f"{s}: stocks are held in USD")
        if not _finite(self.value_krw) or self.value_krw < 0:
            raise ValueError(f"{s}: value_krw must be a finite number >= 0")
        needs_index = self.kind in ("index_etf", "leveraged_etf")
        if needs_index:
            p = self.proxy_index
            if not isinstance(p, str) or not p or p != p.strip():
                raise ValueError(f"{s}: {self.kind} needs proxy_index")
        elif self.proxy_index is not None:
            raise ValueError(f"{s}: proxy_index is only for index_etf / leveraged_etf")
        if self.kind == "leveraged_etf":
            m = self.multiple
            if not _finite(m) or m == 0 or abs(m) > MAX_ABS_MULTIPLE:  # type: ignore[arg-type]
                raise ValueError(
                    f"{s}: multiple must be finite, non-zero and within ±{MAX_ABS_MULTIPLE:g}"
                )
        elif self.multiple is not None:
            raise ValueError(f"{s}: multiple is only for leveraged_etf")
        if self.sector is not None and (self.kind != "stock" or not isinstance(self.sector, str)):
            raise ValueError(f"{s}: sector is only for stocks")


# --- Outputs ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class HoldingStress:
    """One holding in one scenario. `source` is the series key the path came from (the symbol
    itself for `own`, "^NDX", "KRW-BTC", ...; None when missing). `ratio` = value at the trough
    / value now in KRW (FX included). `drop_*` are positive when money was lost. All of
    `ratio`/`value_trough_krw`/`drop_*` are None exactly when `path == "missing"`."""

    symbol: str
    kind: Kind
    value_now_krw: float
    path: PathKind
    source: str | None
    multiple: float | None
    missing_reason: MissingReason | None
    fx_applied: bool
    ratio: float | None
    value_trough_krw: float | None
    drop_krw: float | None
    drop_pct: float | None


@dataclass(frozen=True)
class Recovery:
    """How long the reference series took to close at or above its start close again."""

    status: RecoveryStatus
    reference: str
    peak_close: float | None
    trough_close: float | None
    recovery_date: date | None
    days_from_peak: int | None
    days_from_trough: int | None
    data_end: date | None


@dataclass(frozen=True)
class ScenarioResult:
    """One scenario over the included holdings (missing ones are in `excluded`).

    `value_now_krw` / `value_trough_krw` / `drop_krw` sum the included holdings; `drop_pct` is
    over the included money (None when nothing is included). `coverage_pct` = included money /
    all money now (None when all money is 0). `biggest_drop` is the included holding that lost
    the most KRW (None when none lost money)."""

    id: str
    name_ko: str
    start: date
    end: date
    reference: str
    fx_mode: FxMode
    fx_ratio: float | None
    value_now_krw: float
    value_trough_krw: float
    drop_krw: float
    drop_pct: float | None
    excluded_value_krw: float
    coverage_pct: float | None
    biggest_drop: str | None
    holdings: tuple[HoldingStress, ...]
    excluded: tuple[HoldingStress, ...]
    recovery: Recovery
    status: StatusCode
    caveats: tuple[str, ...]


@dataclass(frozen=True)
class StressReport:
    total_value_krw: float
    tolerance_pct: float | None
    scenarios: tuple[ScenarioResult, ...]


# --- Helpers ----------------------------------------------------------------------------------


class _Series:
    """Sorted closes with "as of" lookups."""

    __slots__ = ("dates", "closes")

    def __init__(self, name: str, closes: Mapping[date, float]) -> None:
        if not isinstance(closes, Mapping):
            raise ValueError(f"series {name}: closes must be a mapping date -> close")
        items = sorted(closes.items())
        for d, c in items:
            _check_date(d, f"series {name} key")
            if not _finite(c) or c <= 0:
                raise ValueError(f"series {name}: close on {d} must be a finite number > 0")
        self.dates = [d for d, _ in items]
        self.closes = [float(c) for _, c in items]

    def asof_index(self, d: date) -> int | None:
        """Index of the last close on or before `d` and at most MAX_STALE_DAYS older."""
        i = bisect.bisect_right(self.dates, d) - 1
        if i < 0 or (d - self.dates[i]).days > MAX_STALE_DAYS:
            return None
        return i

    def window(self, start: date, end: date) -> tuple[list[date], list[float]] | None:
        """Closes from "as of start" to "as of end", or None when the window is not covered."""
        i = self.asof_index(start)
        j = self.asof_index(end)
        if i is None or j is None or j <= i:
            return None
        ds = self.dates[i : j + 1]
        if any((b - a).days > MAX_GAP_DAYS for a, b in zip(ds, ds[1:], strict=False)):
            return None
        return ds, self.closes[i : j + 1]


def _ratio(path: tuple[list[date], list[float]]) -> float:
    closes = path[1]
    return closes[-1] / closes[0]


def daily_reset_ratio(closes: Sequence[float], multiple: float) -> float:
    """Value ratio of a fund that resets to `multiple` times the daily return every day:
    prod(1 + multiple * (c_d / c_{d-1} - 1)). A day whose factor is <= 0 wipes it out (0.0)."""
    if not _finite(multiple) or multiple == 0 or abs(multiple) > MAX_ABS_MULTIPLE:
        raise ValueError("multiple must be finite, non-zero and within the allowed range")
    if len(closes) < 2:
        raise ValueError("daily_reset_ratio needs at least two closes")
    value = 1.0
    for prev, cur in zip(closes, closes[1:], strict=False):
        if not _finite(prev) or not _finite(cur) or prev <= 0 or cur <= 0:
            raise ValueError("closes must be finite numbers > 0")
        factor = 1.0 + multiple * (cur / prev - 1.0)
        if factor <= 0:
            return 0.0
        value *= factor
    return value


def tolerance_status(drop_pct: float | None, tolerance_pct: float | None) -> StatusCode:
    """`over` past the tolerance, `near` past NEAR_SHARE of it, else `inside`; `unknown` when
    either is missing. A rise (negative drop) is `inside`."""
    if drop_pct is None or tolerance_pct is None:
        return "unknown"
    if not _finite(drop_pct) or not _finite(tolerance_pct):
        return "unknown"
    if drop_pct > tolerance_pct + _EPS:
        return "over"
    if drop_pct > tolerance_pct * NEAR_SHARE + _EPS:
        return "near"
    return "inside"


def stand_in_index(holding: StressHolding) -> str | None:
    """The index a stock or index fund follows when its own closes do not cover a window
    (None for coins: they use the Bitcoin path)."""
    if holding.kind in ("index_etf", "leveraged_etf"):
        return holding.proxy_index
    if holding.kind == "stock":
        sector = (holding.sector or "").strip().casefold()
        return NDX if sector in NASDAQ_SECTORS else SP500
    return None


def recovery(closes: Mapping[date, float] | None, scenario: Scenario) -> Recovery:
    """Days for `scenario.reference` to close at or above its start close after the trough."""
    if closes is None:
        return Recovery("unknown", scenario.reference, None, None, None, None, None, None)
    return _recovery(_Series(scenario.reference, closes), scenario)


def _recovery(s: "_Series", scenario: Scenario) -> Recovery:
    ref = scenario.reference
    data_end = s.dates[-1] if s.dates else None
    win = s.window(scenario.start, scenario.end)
    if win is None:
        return Recovery("unknown", ref, None, None, None, None, None, data_end)
    peak, trough = win[1][0], win[1][-1]
    j = bisect.bisect_right(s.dates, scenario.end)
    for k in range(j, len(s.dates)):
        if s.closes[k] >= peak - _EPS * peak:
            d = s.dates[k]
            return Recovery(
                "recovered",
                ref,
                peak,
                trough,
                d,
                (d - scenario.start).days,
                (d - scenario.end).days,
                data_end,
            )
    return Recovery("not_yet", ref, peak, trough, None, None, None, data_end)


# --- Path choice ------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Path:
    path: PathKind
    source: str | None
    ratio_local: float | None  # in the source series' currency
    needs_fx: bool  # source is in USD and the holding is valued in KRW
    missing_reason: MissingReason | None = None
    multiple: float | None = None


def _choose_path(h: StressHolding, sc: Scenario, series: Mapping[str, _Series]) -> _Path:
    def window(key: str | None) -> tuple[list[date], list[float]] | None:
        if key is None or key not in series:
            return None
        return series[key].window(sc.start, sc.end)

    usd = h.currency == "USD"
    own = window(h.symbol)
    if own is not None:
        return _Path("own", h.symbol, _ratio(own), needs_fx=usd)

    if h.kind == "coin":
        if sc.start < COIN_DATA_START:
            return _Path("missing", None, None, False, "not_existed")
        if not usd:
            krw = window(KRW_BTC)
            if krw is not None:
                return _Path("proxy", KRW_BTC, _ratio(krw), needs_fx=False)
        btc = window(BTC_USD)
        if btc is None:
            return _Path("missing", None, None, False, "no_data")
        return _Path("proxy", BTC_USD, _ratio(btc), needs_fx=True)

    index = stand_in_index(h)
    base = window(index)
    if base is None:
        return _Path("missing", None, None, False, "no_data")
    if h.kind == "leveraged_etf":
        m = float(h.multiple)  # type: ignore[arg-type]
        return _Path("leveraged", index, daily_reset_ratio(base[1], m), True, multiple=m)
    return _Path("proxy", index, _ratio(base), needs_fx=True)


# --- Main -------------------------------------------------------------------------------------


def stress_test(
    holdings: Sequence[StressHolding],
    series: Mapping[str, Mapping[date, float]],
    fx: Mapping[date, float],
    *,
    fx_first: date,
    tolerance_pct: float | None,
    scenarios: Sequence[Scenario] = SCENARIOS,
) -> StressReport:
    """Apply each scenario's moves to today's holdings (see the module doc).

    `series`: closes by key: each holding's own closes under its symbol (in its currency), the
    stand-in indexes (`SP500`, `NDX`, any `proxy_index`), `BTC_USD`, optionally `KRW_BTC`, and
    each scenario's `reference`. Missing keys are allowed: holdings that need them are reported
    as `missing`/`no_data` and recovery as `unknown`. `fx`: USD/KRW closes (KRW per USD).
    `fx_first`: the first USD/KRW date the data layer has; windows starting earlier hold the
    rate fixed. `tolerance_pct`: the drawdown the user can bear, in percent (0, 100], or None.
    """
    for h in holdings:
        if not isinstance(h, StressHolding):
            raise ValueError("holdings must be StressHolding values")
    seen: set[str] = set()
    for h in holdings:
        key = h.symbol.upper()
        if key in seen:
            raise ValueError(f"duplicate holding {h.symbol} (symbols differing only by case)")
        seen.add(key)
    _check_date(fx_first, "fx_first")
    if tolerance_pct is not None and (
        not _finite(tolerance_pct) or tolerance_pct <= 0 or tolerance_pct > 100
    ):
        raise ValueError("tolerance_pct must be a finite number in (0, 100] or None")
    if not isinstance(series, Mapping):
        raise ValueError("series must be a mapping key -> closes")
    for sc in scenarios:
        if not isinstance(sc, Scenario):
            raise ValueError("scenarios must be Scenario values")
    ids = [sc.id for sc in scenarios]
    if len(set(ids)) != len(ids):
        raise ValueError("scenario ids must be unique")

    prepared = {str(k): _Series(str(k), v) for k, v in series.items()}
    fx_series = _Series("fx", fx)
    total = math.fsum(h.value_krw for h in holdings)

    results = tuple(
        _scenario(sc, holdings, prepared, fx_series, fx_first, tolerance_pct, total)
        for sc in scenarios
    )
    report = StressReport(total, tolerance_pct, results)
    _assert_finite(report)
    return report


def _scenario(
    sc: Scenario,
    holdings: Sequence[StressHolding],
    series: Mapping[str, _Series],
    fx: _Series,
    fx_first: date,
    tolerance_pct: float | None,
    total: float,
) -> ScenarioResult:
    fx_ratio: float | None = None
    if sc.start < fx_first:
        fx_state: FxMode = "fixed"
    else:
        # Only fx(end) / fx(start) is used, so only the two as-of closes must be fresh
        # (MAX_STALE_DAYS); an inner gap does not matter (Yahoo KRW=X has a 26-day hole in
        # 2008-07/08). Price paths keep the inner-gap check (`_Series.window`).
        i, j = fx.asof_index(sc.start), fx.asof_index(sc.end)
        if i is None or j is None or j <= i:
            fx_state = "missing"
        else:
            fx_state = "path"
            fx_ratio = fx.closes[j] / fx.closes[i]

    included: list[HoldingStress] = []
    excluded: list[HoldingStress] = []
    used_fx = False
    for h in holdings:
        p = _choose_path(h, sc, series)
        reason = p.missing_reason
        ratio: float | None = None
        fx_applied = False
        if p.path != "missing":
            assert p.ratio_local is not None
            if p.needs_fx:
                used_fx = True
                if fx_state == "path":
                    ratio = p.ratio_local * fx_ratio  # type: ignore[operator]
                    fx_applied = True
                elif fx_state == "fixed":
                    ratio = p.ratio_local
                else:
                    reason = "no_fx"
            else:
                ratio = p.ratio_local
        if ratio is None:
            excluded.append(
                HoldingStress(
                    symbol=h.symbol,
                    kind=h.kind,
                    value_now_krw=h.value_krw,
                    path="missing",
                    source=None,
                    multiple=None,
                    missing_reason=reason or "no_data",
                    fx_applied=False,
                    ratio=None,
                    value_trough_krw=None,
                    drop_krw=None,
                    drop_pct=None,
                )
            )
            continue
        trough = h.value_krw * ratio
        included.append(
            HoldingStress(
                symbol=h.symbol,
                kind=h.kind,
                value_now_krw=h.value_krw,
                path=p.path,
                source=p.source,
                multiple=p.multiple,
                missing_reason=None,
                fx_applied=fx_applied,
                ratio=ratio,
                value_trough_krw=trough,
                drop_krw=h.value_krw - trough,
                drop_pct=(1.0 - ratio) * 100.0,
            )
        )

    now = math.fsum(x.value_now_krw for x in included)
    trough_sum = math.fsum(x.value_trough_krw or 0.0 for x in included)
    drop_sum = now - trough_sum
    drop_pct = drop_sum / now * 100.0 if now > 0 else None
    excluded_value = math.fsum(x.value_now_krw for x in excluded)
    coverage = now / total * 100.0 if total > 0 else None

    losers = [x for x in included if (x.drop_krw or 0.0) > 0]
    biggest = min(losers, key=lambda x: (-(x.drop_krw or 0.0), x.symbol)).symbol if losers else None

    low_coverage = coverage is not None and coverage < MIN_COVERAGE_PCT - _EPS
    status = "unknown" if low_coverage or now <= 0 else tolerance_status(drop_pct, tolerance_pct)

    caveats: list[str] = []
    if fx_state == "fixed" and used_fx and included:
        caveats.append("fx_fixed")
    if any(x.path == "proxy" for x in included):
        caveats.append("proxy")
    if any(x.path == "leveraged" for x in included):
        caveats.append("leveraged")
    if any(x.missing_reason == "not_existed" for x in excluded):
        caveats.append("not_existed")
    if any(x.missing_reason in ("no_data", "no_fx") for x in excluded):
        caveats.append("no_data")
    if low_coverage:
        caveats.append("low_coverage")
    krw_coins = {h.symbol for h in holdings if h.kind == "coin" and h.currency == "KRW"}
    if any(x.symbol in krw_coins and not x.fx_applied for x in included):
        caveats.append("kimchi")
    if sc.reference.startswith("^"):
        caveats.append("price_index")

    ref = series.get(sc.reference)
    rec = (
        _recovery(ref, sc)
        if ref is not None
        else Recovery("unknown", sc.reference, None, None, None, None, None, None)
    )

    return ScenarioResult(
        id=sc.id,
        name_ko=sc.name_ko,
        start=sc.start,
        end=sc.end,
        reference=sc.reference,
        fx_mode=fx_state if used_fx else "not_needed",
        fx_ratio=fx_ratio,
        value_now_krw=now,
        value_trough_krw=trough_sum,
        drop_krw=drop_sum,
        drop_pct=drop_pct,
        excluded_value_krw=excluded_value,
        coverage_pct=coverage,
        biggest_drop=biggest,
        holdings=tuple(included),
        excluded=tuple(excluded),
        recovery=rec,
        status=status,  # type: ignore[arg-type]
        caveats=tuple(caveats),
    )


def _assert_finite(obj: object) -> None:
    if isinstance(obj, bool) or obj is None or isinstance(obj, (str, date)):
        return
    if isinstance(obj, (int, float)):
        if not math.isfinite(obj):
            raise ValueError("stress result has a non-finite number")
        return
    if isinstance(obj, tuple):
        for x in obj:
            _assert_finite(x)
        return
    for f in fields(obj):  # type: ignore[arg-type]
        _assert_finite(getattr(obj, f.name))
