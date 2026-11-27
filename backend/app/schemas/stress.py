"""Past crashes applied to today's holdings over HTTP: "과거 폭락이 지금 내 돈에 오면" (plan M-B).

Not a forecast and not advice: fixed past windows (an index peak to its trough) applied to the
money held today. Amounts are won, `*_pct` are percent (0-100), a drop is positive when money
was lost; every figure is a past assumption, so the screen shows no gain/loss colour and no
arrows. The Korean texts come from the server (`app/strategy/stress.py`, `services/stress.py`)
so the screen does not keep its own copy. Computed figures are floats, like the other coach
outputs (`Num` is for the ledger's exact decimals).
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel

PathKind = Literal["own", "proxy", "leveraged", "missing"]
MissingReason = Literal["not_existed", "no_data", "no_fx", "no_proxy"]
StatusCode = Literal["inside", "near", "over", "unknown"]


class StressLabelsOut(BaseModel):
    """Every label and caveat text by code, for legends and small print."""

    path_ko: dict[str, str]
    missing_ko: dict[str, str]
    recovery_ko: dict[str, str]
    series_ko: dict[str, str]
    caveats_ko: dict[str, str]


class StressHoldingOut(BaseModel):
    """One holding in one scenario. `ratio`, `value_trough_krw` and `drop_*` are null exactly
    when the holding was left out (`path == "missing"`, with `missing_reason`)."""

    symbol: str
    name_ko: str | None  # the catalog's Korean name of an ETF
    kind: Literal["stock", "index_etf", "leveraged_etf", "coin"]
    value_now_krw: float
    path: PathKind
    path_label_ko: str
    # The series the path came from: the holding itself for "own", else the stand-in index.
    source: str | None
    source_name_ko: str | None
    multiple: float | None
    missing_reason: MissingReason | None
    missing_label_ko: str | None
    fx_applied: bool
    ratio: float | None
    value_trough_krw: float | None
    drop_krw: float | None
    drop_pct: float | None


class StressRecoveryOut(BaseModel):
    """How long the scenario's reference series took to close at its prior peak again."""

    status: Literal["recovered", "not_yet", "unknown"]
    label_ko: str
    reference: str
    peak_close: float | None
    trough_close: float | None
    recovery_date: date | None
    days_from_peak: int | None
    days_from_trough: int | None
    data_end: date | None


class StressCaveatOut(BaseModel):
    code: str
    text_ko: str


class StressScenarioOut(BaseModel):
    id: str
    name_ko: str
    start: date
    end: date
    reference: str
    reference_name_ko: str | None
    # "path": the window's USD/KRW move applied; "fixed": before the first FX bar, held at
    # today's rate; "missing": the FX path was needed but not found; "not_needed": won only.
    fx_mode: Literal["path", "fixed", "missing", "not_needed"]
    fx_ratio: float | None
    # Sums over the holdings included; the money left out is `excluded_value_krw`.
    value_now_krw: float
    value_trough_krw: float
    drop_krw: float
    drop_pct: float | None
    excluded_value_krw: float
    coverage_pct: float | None
    biggest_drop: str | None
    holdings: list[StressHoldingOut]
    excluded: list[StressHoldingOut]
    recovery: StressRecoveryOut
    # Against the tolerable drawdown: 기준 안 / 기준 가까움 / 기준 넘음 / 확인 못 함.
    status: StatusCode
    caveats: list[StressCaveatOut]


class StressSeriesOut(BaseModel):
    key: str
    name_ko: str | None


class StressUnmappedOut(BaseModel):
    """An ETF whose tracked index this app does not keep: not given a stand-in."""

    symbol: str
    name_ko: str | None
    value_krw: float


class StressOut(BaseModel):
    as_of: date
    title_ko: str
    intro_ko: str
    past_ko: str
    not_forecast_ko: str
    cash_excluded_ko: str
    labels: StressLabelsOut
    # The policy's tolerable drawdown in percent. `saved` false: no standard was chosen and
    # this is the default one ("기본 기준(보통)").
    tolerance_pct: float
    policy_set: bool
    saved: bool
    fx_first: date
    empty: bool
    empty_ko: str | None
    total_value_krw: float
    # A series could not be fetched now: holdings that needed it are left out.
    stale: bool
    missing_series: list[StressSeriesOut]
    error_ko: str | None
    unmapped: list[StressUnmappedOut]
    scenarios: list[StressScenarioOut]
