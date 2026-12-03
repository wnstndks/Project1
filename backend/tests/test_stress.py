"""Risk-level tests of `app.strategy.stress` ("과거 폭락이 지금 내 돈에 오면", plan M-B).

Synthetic tickers only (AAA/BBB/CCC). Hand-calculated cases belong to the evaluation tests.
"""

import math
import subprocess
import sys
from dataclasses import fields
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.learn.model import BANNED_PATTERN, GRADE_PATTERN
from app.strategy import stress
from app.strategy.stress import (
    BTC_USD,
    KRW_BTC,
    NDX,
    SCENARIOS,
    SP500,
    Scenario,
    StressHolding,
    daily_reset_ratio,
    recovery,
    stand_in_index,
    stress_test,
    tolerance_status,
)

FX_FIRST = date(2003, 12, 1)
BY_ID = {s.id: s for s in SCENARIOS}
DOTCOM, GFC, COVID, RATES, CRYPTO = (
    BY_ID[k] for k in ("dotcom", "gfc", "covid", "rates2022", "crypto2018")
)


def vshape(
    start: date,
    end: date,
    *,
    peak: float = 100.0,
    trough: float = 60.0,
    top: float = 120.0,
    before: int = 30,
    after: int = 400,
    every_day: bool = False,
    first: date | None = None,
) -> dict[date, float]:
    """Closes rising into `start` (peak), falling linearly to `end` (trough), then rising to
    `top` over `after` days. Weekdays only unless `every_day`."""
    out: dict[date, float] = {}
    d = first or start - timedelta(days=before)
    last = end + timedelta(days=after)
    span = (end - start).days
    while d <= last:
        if every_day or d.weekday() < 5:
            if d <= start:
                v = peak * (0.9 + 0.1 * (1 - (start - d).days / max(before, 1)))
            elif d <= end:
                v = peak + (trough - peak) * (d - start).days / span
            else:
                v = trough + (top - trough) * (d - end).days / after
            out[d] = v
        d += timedelta(days=1)
    return out


def fx_line(start: date, end: date, v0: float, v1: float, pad: int = 30) -> dict[date, float]:
    """USD/KRW moving linearly from v0 at `start` to v1 at `end` (flat outside)."""
    out: dict[date, float] = {}
    d = start - timedelta(days=pad)
    span = (end - start).days
    while d <= end + timedelta(days=pad):
        t = min(max((d - start).days / span, 0.0), 1.0)
        out[d] = v0 + (v1 - v0) * t
        d += timedelta(days=1)
    return out


def stock(symbol: str, value: float = 1_000_000.0, **kw) -> StressHolding:
    return StressHolding(symbol, "stock", "USD", value, "stock", **kw)


def coin(symbol: str, value: float = 1_000_000.0, currency: str = "USD") -> StressHolding:
    return StressHolding(symbol, "crypto", currency, value, "coin")  # type: ignore[arg-type]


def run(holdings, series, fx=None, *, scenarios=SCENARIOS, tolerance=20.0):
    return stress_test(
        holdings,
        series,
        fx if fx is not None else {},
        fx_first=FX_FIRST,
        tolerance_pct=tolerance,
        scenarios=scenarios,
    )


def one(report, sid: str):
    return next(s for s in report.scenarios if s.id == sid)


def by_symbol(result, symbol: str):
    return next(h for h in result.holdings + result.excluded if h.symbol == symbol)


# --- scenario table -------------------------------------------------------------------------------


def test_scenarios_are_the_fixed_windows():
    assert [(s.id, s.start, s.end, s.reference) for s in SCENARIOS] == [
        ("dotcom", date(2000, 3, 24), date(2002, 10, 9), SP500),
        ("gfc", date(2007, 10, 9), date(2009, 3, 9), SP500),
        ("covid", date(2020, 2, 19), date(2020, 3, 23), SP500),
        ("rates2022", date(2022, 1, 3), date(2022, 10, 12), SP500),
        ("crypto2018", date(2017, 12, 17), date(2018, 12, 15), BTC_USD),
    ]
    assert [s.name_ko for s in SCENARIOS] == [
        "닷컴 거품 붕괴",
        "금융위기",
        "코로나",
        "금리 인상",
        "코인 겨울",
    ]


# --- validation -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(symbol=""),
        dict(symbol=" AAA"),
        dict(kind="bond"),
        dict(asset_class="crypto"),  # a stock kind with the crypto class
        dict(currency="KRW"),  # stocks are held in USD
        dict(currency="EUR"),
        dict(value_krw=-1.0),
        dict(value_krw=float("nan")),
        dict(value_krw=float("inf")),
        dict(value_krw=True),
        dict(proxy_index=SP500),  # only for index / leveraged funds
        dict(multiple=3.0),  # only for leveraged funds
        dict(kind="index_etf"),  # needs proxy_index
        dict(kind="leveraged_etf", proxy_index=NDX),  # needs multiple
        dict(kind="leveraged_etf", proxy_index=NDX, multiple=0.0),
        dict(kind="leveraged_etf", proxy_index=NDX, multiple=10.0),
        dict(kind="leveraged_etf", proxy_index=NDX, multiple=float("nan")),
        dict(kind="index_etf", proxy_index=" ^GSPC"),
        dict(kind="index_etf", proxy_index=SP500, sector="Technology"),
    ],
)
def test_bad_holding_is_rejected(kwargs):
    base = dict(symbol="AAA", asset_class="stock", currency="USD", value_krw=1.0, kind="stock")
    base.update(kwargs)
    with pytest.raises(ValueError):
        StressHolding(**base)  # type: ignore[arg-type]


def test_bad_coin_is_rejected():
    with pytest.raises(ValueError):
        StressHolding("AAA", "stock", "KRW", 1.0, "coin")  # coin with the stock class
    with pytest.raises(ValueError):
        StressHolding("AAA", "crypto", "USD", 1.0, "coin", sector="Technology")


def test_bad_scenario_is_rejected():
    with pytest.raises(ValueError):
        Scenario("x", "시험", date(2020, 2, 1), date(2020, 2, 1), SP500)
    with pytest.raises(ValueError):
        Scenario("x", "시험", date(2020, 3, 1), date(2020, 2, 1), SP500)
    with pytest.raises(ValueError):
        Scenario("x", "시험", datetime(2020, 1, 1), date(2020, 2, 1), SP500)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Scenario("", "시험", date(2020, 1, 1), date(2020, 2, 1), SP500)
    with pytest.raises(ValueError):
        Scenario("x", " ", date(2020, 1, 1), date(2020, 2, 1), SP500)
    with pytest.raises(ValueError):
        Scenario("x", "시험", date(2020, 1, 1), date(2020, 2, 1), "")


@pytest.mark.parametrize("tolerance", [0.0, -5.0, 150.0, float("nan"), float("inf")])
def test_bad_tolerance_is_rejected(tolerance):
    with pytest.raises(ValueError):
        run([stock("AAA")], {}, tolerance=tolerance)


def test_duplicate_or_case_only_symbols_are_rejected():
    with pytest.raises(ValueError):
        run([stock("AAA"), stock("aaa")], {})
    with pytest.raises(ValueError):
        run([stock("AAA"), stock("AAA")], {})


@pytest.mark.parametrize(
    "series",
    [
        {SP500: {date(2020, 1, 2): 0.0}},
        {SP500: {date(2020, 1, 2): -1.0}},
        {SP500: {date(2020, 1, 2): float("nan")}},
        {SP500: {datetime(2020, 1, 2): 100.0}},
        {SP500: [(date(2020, 1, 2), 100.0)]},
    ],
)
def test_bad_series_is_rejected(series):
    with pytest.raises(ValueError):
        run([stock("AAA")], series)


def test_other_bad_arguments_are_rejected():
    with pytest.raises(ValueError):
        run([stock("AAA")], {}, fx={date(2020, 1, 2): float("inf")})
    with pytest.raises(ValueError):
        stress_test(
            [stock("AAA")],
            {},
            {},
            fx_first=datetime(2003, 12, 1),  # type: ignore[arg-type]
            tolerance_pct=20.0,
        )
    with pytest.raises(ValueError):
        run([stock("AAA")], {}, scenarios=[COVID, COVID])
    with pytest.raises(ValueError):
        run(["AAA"], {})  # type: ignore[list-item]
    with pytest.raises(ValueError):
        daily_reset_ratio([100.0], 3.0)
    with pytest.raises(ValueError):
        daily_reset_ratio([100.0, 0.0], 3.0)


# --- path choice ----------------------------------------------------------------------------------


def covid_series(**extra):
    s = {SP500: vshape(COVID.start, COVID.end, trough=70.0), NDX: vshape(COVID.start, COVID.end)}
    s.update(extra)
    return s


def covid_fx():
    return fx_line(COVID.start, COVID.end, 1000.0, 1000.0)


def test_own_closes_are_used_when_they_cover_the_window():
    own = vshape(COVID.start, COVID.end, trough=50.0)
    res = one(run([stock("AAA")], covid_series(AAA=own), covid_fx(), scenarios=[COVID]), "covid")
    h = by_symbol(res, "AAA")
    assert (h.path, h.source, h.missing_reason) == ("own", "AAA", None)
    assert h.ratio == pytest.approx(0.5)
    assert h.value_trough_krw == pytest.approx(500_000.0)
    assert h.drop_krw == pytest.approx(500_000.0)
    assert h.drop_pct == pytest.approx(50.0)


def test_stand_in_by_kind_when_own_closes_do_not_cover():
    late = vshape(COVID.start, COVID.end, first=COVID.start + timedelta(days=5))  # listed later
    holdings = [
        stock("AAA"),  # no own closes: S&P 500
        stock("BBB", sector="Technology"),  # tech: Nasdaq-100
        stock("CCC", sector="communication services"),  # case-insensitive
        stock("DDD"),  # own closes start inside the window
        StressHolding("EEE", "stock", "USD", 1.0, "index_etf", proxy_index=NDX),
    ]
    res = one(run(holdings, covid_series(DDD=late), covid_fx(), scenarios=[COVID]), "covid")
    sources = {h.symbol: (h.path, h.source) for h in res.holdings}
    assert sources == {
        "AAA": ("proxy", SP500),
        "BBB": ("proxy", NDX),
        "CCC": ("proxy", NDX),
        "DDD": ("proxy", SP500),
        "EEE": ("proxy", NDX),
    }
    assert by_symbol(res, "AAA").ratio == pytest.approx(0.7)
    assert by_symbol(res, "BBB").ratio == pytest.approx(0.6)
    assert "proxy" in res.caveats
    assert stand_in_index(stock("AAA", sector="Energy")) == SP500
    assert stand_in_index(coin("AAA")) is None


def test_own_closes_with_a_long_gap_do_not_count_as_covering():
    own = vshape(COVID.start, COVID.end, trough=50.0)
    for d in list(own):
        if COVID.start < d < COVID.start + timedelta(days=15):
            del own[d]
    res = one(run([stock("AAA")], covid_series(AAA=own), covid_fx(), scenarios=[COVID]), "covid")
    assert (by_symbol(res, "AAA").path, by_symbol(res, "AAA").source) == ("proxy", SP500)


def test_missing_stand_in_is_reported_not_replaced():
    only_sp = {SP500: vshape(COVID.start, COVID.end)}
    res = one(run([stock("AAA")], only_sp, covid_fx(), scenarios=[COVID]), "covid")
    assert by_symbol(res, "AAA").path == "proxy"
    # Nasdaq-100 not given: the tech stock is missing, not moved onto the S&P 500.
    tech = stock("BBB", sector="Technology")
    res = one(run([tech], only_sp, covid_fx(), scenarios=[COVID]), "covid")
    h = by_symbol(res, "BBB")
    assert (h.path, h.missing_reason, h.ratio) == ("missing", "no_data", None)
    assert res.holdings == () and res.drop_pct is None and res.status == "unknown"
    assert "no_data" in res.caveats


# --- leveraged / inverse --------------------------------------------------------------------------


def test_daily_reset_differs_from_multiple_of_window_return():
    closes = [100.0, 110.0, 99.0]  # +10%, -10%: the index ends 1% lower
    assert daily_reset_ratio(closes, 3.0) == pytest.approx(1.3 * 0.7)  # 0.91
    assert 1 + 3 * (closes[-1] / closes[0] - 1) == pytest.approx(0.97)
    assert daily_reset_ratio(closes, -1.0) == pytest.approx(0.9 * 1.1)
    assert daily_reset_ratio([100.0, 60.0, 80.0], 3.0) == 0.0  # one -40% day wipes 3x out


def test_leveraged_fund_is_rebuilt_from_its_index_daily():
    ndx = vshape(COVID.start, COVID.end)
    lev = StressHolding("CCC", "stock", "USD", 2_000_000.0, "leveraged_etf", NDX, 3.0)
    inv = StressHolding("BBB", "stock", "USD", 1_000_000.0, "leveraged_etf", NDX, -1.0)
    res = one(run([lev, inv], covid_series(), covid_fx(), scenarios=[COVID]), "covid")
    window = [c for d, c in sorted(ndx.items()) if COVID.start <= d <= COVID.end]
    h = by_symbol(res, "CCC")
    assert (h.path, h.source, h.multiple) == ("leveraged", NDX, 3.0)
    assert h.ratio == pytest.approx(daily_reset_ratio(window, 3.0))
    assert h.ratio != pytest.approx(1 + 3 * (window[-1] / window[0] - 1))
    assert h.value_trough_krw == pytest.approx(2_000_000.0 * h.ratio)
    assert by_symbol(res, "BBB").ratio > 1.0  # the inverse fund rose in the fall
    assert "leveraged" in res.caveats
    # With own closes covering the window the fund's own path is used.
    own = vshape(COVID.start, COVID.end, trough=20.0)
    res = one(run([lev], covid_series(CCC=own), covid_fx(), scenarios=[COVID]), "covid")
    assert (by_symbol(res, "CCC").path, by_symbol(res, "CCC").ratio) == ("own", pytest.approx(0.2))


def test_wiped_out_fund_stays_finite():
    sc = Scenario("t", "시험", date(2021, 1, 4), date(2021, 1, 6), SP500)
    ndx = {date(2021, 1, 4): 100.0, date(2021, 1, 5): 60.0, date(2021, 1, 6): 70.0}
    lev = StressHolding("CCC", "stock", "USD", 1_000_000.0, "leveraged_etf", NDX, 3.0)
    res = one(run([lev], {NDX: ndx}, fx_line(sc.start, sc.end, 1000, 1000), scenarios=[sc]), "t")
    h = by_symbol(res, "CCC")
    assert h.ratio == 0.0 and h.value_trough_krw == 0.0 and h.drop_pct == pytest.approx(100.0)


# --- coins ----------------------------------------------------------------------------------------


def dotcom_series(**extra):
    s = {SP500: vshape(DOTCOM.start, DOTCOM.end, trough=50.0, after=2000)}
    s.update(extra)
    return s


def test_coin_in_the_dotcom_crash_did_not_exist_and_is_left_out():
    holdings = [stock("AAA", 1_000_000.0), coin("BBB", 3_000_000.0)]
    # Even with a (synthetic) Bitcoin series reaching back, the window predates coin data.
    btc = vshape(DOTCOM.start, DOTCOM.end, every_day=True)
    res = one(run(holdings, dotcom_series(**{BTC_USD: btc}), scenarios=[DOTCOM]), "dotcom")
    h = by_symbol(res, "BBB")
    assert (h.path, h.missing_reason, h.drop_krw) == ("missing", "not_existed", None)
    assert [x.symbol for x in res.excluded] == ["BBB"]
    assert [x.symbol for x in res.holdings] == ["AAA"]
    assert res.value_now_krw == pytest.approx(1_000_000.0)
    assert res.excluded_value_krw == pytest.approx(3_000_000.0)
    assert res.coverage_pct == pytest.approx(25.0)
    assert res.drop_pct == pytest.approx(50.0)  # over the included money only
    assert "not_existed" in res.caveats
    # Most of the money was left out: no comparison with the tolerance.
    assert res.status == "unknown" and "low_coverage" in res.caveats
    gfc = one(run(holdings, dotcom_series(), scenarios=[GFC]), "gfc")
    assert by_symbol(gfc, "BBB").missing_reason == "not_existed"


def test_coin_after_coin_data_uses_bitcoin():
    btc = vshape(COVID.start, COVID.end, trough=50.0, every_day=True)
    fx = fx_line(COVID.start, COVID.end, 1200.0, 1260.0)
    res = one(run([coin("AAA")], covid_series(**{BTC_USD: btc}), fx, scenarios=[COVID]), "covid")
    h = by_symbol(res, "AAA")
    assert (h.path, h.source, h.fx_applied) == ("proxy", BTC_USD, True)
    assert h.ratio == pytest.approx(0.5 * 1.05)
    # No Bitcoin series: missing, not replaced by a stock index.
    res = one(run([coin("AAA")], covid_series(), fx, scenarios=[COVID]), "covid")
    assert by_symbol(res, "AAA").missing_reason == "no_data"


def test_krw_coin_prefers_the_krw_bitcoin_path():
    btc = vshape(COVID.start, COVID.end, trough=50.0, every_day=True)
    krw_btc = vshape(COVID.start, COVID.end, trough=40.0, every_day=True)
    fx = fx_line(COVID.start, COVID.end, 1200.0, 1260.0)
    series = covid_series(**{BTC_USD: btc, KRW_BTC: krw_btc})
    res = one(run([coin("AAA", currency="KRW")], series, fx, scenarios=[COVID]), "covid")
    h = by_symbol(res, "AAA")
    assert (h.path, h.source, h.fx_applied) == ("proxy", KRW_BTC, False)
    assert h.ratio == pytest.approx(0.4)
    assert "kimchi" in res.caveats
    # Without the KRW series: USD Bitcoin times the window's USD/KRW path.
    del series[KRW_BTC]
    res = one(run([coin("AAA", currency="KRW")], series, fx, scenarios=[COVID]), "covid")
    h = by_symbol(res, "AAA")
    assert (h.source, h.fx_applied, h.ratio) == (BTC_USD, True, pytest.approx(0.5 * 1.05))
    assert "kimchi" not in res.caveats


# --- FX -------------------------------------------------------------------------------------------


def test_fx_path_is_applied_after_fx_first_and_fixed_for_dotcom():
    own = {
        **vshape(DOTCOM.start, DOTCOM.end, trough=60.0, after=30),
        **vshape(GFC.start, GFC.end, trough=60.0),
    }
    fx = {
        **fx_line(DOTCOM.start, DOTCOM.end, 1100.0, 1300.0),
        **fx_line(GFC.start, GFC.end, 1000.0, 1500.0),
    }
    rep = run([stock("AAA")], {"AAA": own}, fx, scenarios=[DOTCOM, GFC])
    gfc, dot = one(rep, "gfc"), one(rep, "dotcom")
    assert (gfc.fx_mode, gfc.fx_ratio) == ("path", pytest.approx(1.5))
    assert by_symbol(gfc, "AAA").fx_applied is True
    assert by_symbol(gfc, "AAA").ratio == pytest.approx(0.6 * 1.5)  # won weakness softens it
    assert gfc.drop_pct == pytest.approx(10.0)
    assert "fx_fixed" not in gfc.caveats
    # The dot-com window starts before fx_first: the rate is held fixed even though a series
    # was given, and the scenario says so.
    assert (dot.fx_mode, dot.fx_ratio) == ("fixed", None)
    assert by_symbol(dot, "AAA").fx_applied is False
    assert by_symbol(dot, "AAA").ratio == pytest.approx(0.6)
    assert "fx_fixed" in dot.caveats


def test_missing_fx_path_leaves_usd_holdings_out():
    own = vshape(GFC.start, GFC.end)
    krw_coin_series = {"BBB": vshape(GFC.start, GFC.end, every_day=True)}
    holdings = [stock("AAA"), coin("BBB", currency="KRW")]
    res = one(run(holdings, {"AAA": own, **krw_coin_series}, {}, scenarios=[GFC]), "gfc")
    # (A KRW coin with its own KRW closes would need no FX; in the GFC window it did not exist.)
    assert res.fx_mode == "missing"
    assert by_symbol(res, "AAA").missing_reason == "no_fx"
    assert "no_data" in res.caveats
    assert res.status == "unknown"


def test_fx_not_needed_for_krw_only_holdings():
    own = vshape(COVID.start, COVID.end, trough=50.0, every_day=True)
    res = one(run([coin("BBB", currency="KRW")], {"BBB": own}, {}, scenarios=[COVID]), "covid")
    assert res.fx_mode == "not_needed"
    h = by_symbol(res, "BBB")
    assert (h.path, h.fx_applied, h.ratio) == ("own", False, pytest.approx(0.5))


# --- recovery -------------------------------------------------------------------------------------

SHORT = Scenario("t", "시험", date(2021, 1, 4), date(2021, 1, 14), SP500)


def test_recovery_days_from_peak_and_trough():
    closes = {
        date(2021, 1, 4): 100.0,
        date(2021, 1, 8): 80.0,
        date(2021, 1, 14): 60.0,
        date(2021, 1, 20): 90.0,
        date(2021, 1, 29): 100.0,  # back at the prior peak
        date(2021, 2, 5): 105.0,
    }
    r = recovery(closes, SHORT)
    assert (r.status, r.recovery_date) == ("recovered", date(2021, 1, 29))
    assert (r.days_from_peak, r.days_from_trough) == (25, 15)
    assert (r.peak_close, r.trough_close, r.data_end) == (100.0, 60.0, date(2021, 2, 5))


def test_recovery_is_none_when_not_recovered_by_data_end():
    closes = {date(2021, 1, 4): 100.0, date(2021, 1, 14): 60.0, date(2021, 1, 20): 99.0}
    r = recovery(closes, SHORT)
    assert r.status == "not_yet"
    assert (r.recovery_date, r.days_from_peak, r.days_from_trough) == (None, None, None)
    assert r.data_end == date(2021, 1, 20)
    assert stress.RECOVERY_LABELS_KO["not_yet"] == "아직 회복 안 됨"


def test_recovery_unknown_without_the_reference_series():
    assert recovery(None, SHORT).status == "unknown"
    assert recovery({date(2021, 1, 14): 60.0}, SHORT).status == "unknown"  # no peak close
    res = one(run([stock("AAA")], {}, scenarios=[COVID]), "covid")
    assert res.recovery.status == "unknown" and res.recovery.reference == SP500


def test_scenario_recovery_uses_its_reference():
    rep = run([stock("AAA")], covid_series(), covid_fx(), scenarios=[COVID])
    r = one(rep, "covid").recovery
    assert r.status == "recovered" and r.reference == SP500
    assert r.days_from_peak == r.days_from_trough + (COVID.end - COVID.start).days


# --- status, totals, biggest drop -----------------------------------------------------------------


def test_tolerance_status_thresholds():
    assert tolerance_status(17.9, 20.0) == "inside"
    assert tolerance_status(18.0, 20.0) == "inside"  # exactly 90% is still inside
    assert tolerance_status(18.01, 20.0) == "near"
    assert tolerance_status(20.0, 20.0) == "near"  # at the line, not past it
    assert tolerance_status(20.01, 20.0) == "over"
    assert tolerance_status(-5.0, 20.0) == "inside"  # money grew
    assert tolerance_status(None, 20.0) == "unknown"
    assert tolerance_status(10.0, None) == "unknown"


@pytest.mark.parametrize(
    ("trough", "tolerance", "status"),
    [(85.0, 20.0, "inside"), (81.0, 20.0, "near"), (75.0, 20.0, "over"), (75.0, None, "unknown")],
)
def test_scenario_status_against_tolerance(trough, tolerance, status):
    own = vshape(COVID.start, COVID.end, trough=trough)
    series = covid_series(AAA=own)
    rep = run([stock("AAA")], series, covid_fx(), scenarios=[COVID], tolerance=tolerance)
    assert one(rep, "covid").status == status


def test_totals_and_biggest_drop():
    series = covid_series(
        AAA=vshape(COVID.start, COVID.end, trough=90.0),  # -10% of 3,000,000 = -300,000
        BBB=vshape(COVID.start, COVID.end, trough=50.0),  # -50% of 400,000 = -200,000
        CCC=vshape(COVID.start, COVID.end, trough=110.0),  # rose
    )
    holdings = [stock("AAA", 3_000_000.0), stock("BBB", 400_000.0), stock("CCC", 600_000.0)]
    res = one(run(holdings, series, covid_fx(), scenarios=[COVID]), "covid")
    assert res.value_now_krw == pytest.approx(4_000_000.0)
    assert res.value_trough_krw == pytest.approx(2_700_000 + 200_000 + 660_000)
    assert res.drop_krw == pytest.approx(440_000.0)
    assert res.drop_pct == pytest.approx(11.0)
    assert res.coverage_pct == pytest.approx(100.0)
    assert res.biggest_drop == "AAA"  # the most KRW lost, not the largest percent
    assert res.status == "inside"


def test_no_biggest_drop_when_nothing_fell_and_empty_portfolio():
    own = vshape(COVID.start, COVID.end, trough=110.0)
    res = one(run([stock("AAA")], covid_series(AAA=own), covid_fx(), scenarios=[COVID]), "covid")
    assert res.biggest_drop is None and res.drop_krw < 0 and res.status == "inside"
    rep = run([], covid_series(), covid_fx())
    assert rep.total_value_krw == 0.0
    for r in rep.scenarios:
        assert (r.status, r.drop_pct, r.coverage_pct, r.biggest_drop) == (
            "unknown",
            None,
            None,
            None,
        )


def test_full_report_over_all_scenarios_is_finite():
    s = {}
    fx = {}
    for sc in SCENARIOS:
        for key in (SP500, NDX):
            s.setdefault(key, {}).update(vshape(sc.start, sc.end, after=200))
        s.setdefault(BTC_USD, {}).update(vshape(sc.start, sc.end, every_day=True, after=200))
        fx.update(fx_line(sc.start, sc.end, 1100.0, 1200.0))
    holdings = [
        stock("AAA", 5_000_000.0, sector="Technology"),
        StressHolding("BBB", "stock", "USD", 2_000_000.0, "leveraged_etf", NDX, 3.0),
        coin("CCC", 1_000_000.0, currency="KRW"),
    ]
    rep = run(holdings, s, fx)
    assert [r.id for r in rep.scenarios] == [sc.id for sc in SCENARIOS]

    def walk(obj):
        if isinstance(obj, float):
            assert math.isfinite(obj)
        elif isinstance(obj, tuple):
            for x in obj:
                walk(x)
        elif hasattr(obj, "__dataclass_fields__"):
            for f in fields(obj):
                walk(getattr(obj, f.name))

    walk(rep)
    for r in rep.scenarios:
        assert set(r.caveats) <= set(stress.CAVEAT_CODES)
        assert r.status in ("inside", "near", "over", "unknown")
    assert one(rep, "dotcom").excluded[0].missing_reason == "not_existed"
    assert one(rep, "crypto2018").recovery.reference == BTC_USD


# --- wording and purity ---------------------------------------------------------------------------


def _all_korean_text() -> list[str]:
    out: list[str] = []
    for name in dir(stress):
        value = getattr(stress, name)
        if name.endswith("_KO") and isinstance(value, str):
            out.append(value)
        elif name.endswith("_KO") and isinstance(value, dict):
            out.extend(value.values())
    out.extend(s.name_ko for s in SCENARIOS)
    return out


def test_wording_has_no_advice_grade_or_gain_loss_words():
    texts = _all_korean_text()
    intro = "언제 올지는 아무도 몰라요. 왔을 때 견딜 수 있는지를 미리 보는 거예요."
    assert intro == stress.INTRO_KO
    assert stress.PAST_KO == "과거는 미래를 보장하지 않아요."
    assert len(texts) > 20
    for t in texts:
        assert not BANNED_PATTERN.search(t), t
        assert not GRADE_PATTERN.search(t), t
        for word in ("사고 나", "사고 난", "▲", "▼", "AM_"):
            assert word not in t, t
    assert set(stress.CAVEATS_KO) == set(stress.CAVEAT_CODES)
    assert set(stress.PATH_LABELS_KO) == {"own", "proxy", "leveraged", "missing"}
    assert set(stress.MISSING_LABELS_KO) == {"not_existed", "no_data", "no_fx"}


def test_module_imports_no_database_or_http():
    source = Path(stress.__file__).read_text(encoding="utf-8")
    banned = ("sqlalchemy", "httpx", "requests", "fastapi", "app.db", "app.services", "app.data")
    for forbidden in (*banned, "pandas"):
        assert f"import {forbidden}" not in source and f"from {forbidden}" not in source
    code = (
        "import sys, app.strategy.stress\n"
        "bad = [m for m in ('sqlalchemy', 'httpx', 'fastapi', 'pandas') if m in sys.modules]\n"
        "print(','.join(bad))"
    )
    backend = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == ""


# --- FX endpoints only (real KRW=X has a 26-day hole 2008-07-31 -> 2008-08-26) ---------------


def test_fx_inner_gap_still_gives_the_fx_path():
    fx = fx_line(GFC.start, GFC.end, 1000.0, 1500.0)
    for d in list(fx):
        if date(2008, 7, 31) < d < date(2008, 8, 26):
            del fx[d]
    own = vshape(GFC.start, GFC.end, trough=60.0)
    res = one(run([stock("AAA")], {"AAA": own}, fx, scenarios=[GFC]), "gfc")
    assert res.fx_mode == "path"
    assert res.fx_ratio == pytest.approx(fx[GFC.end] / fx[GFC.start])
    h = by_symbol(res, "AAA")
    assert (h.path, h.fx_applied) == ("own", True)
    assert h.ratio == pytest.approx(0.6 * 1.5)
    # Price paths keep the inner-gap check: the same hole in a stock's own closes means the
    # window is not covered and the stand-in index is used instead.
    holey = {d: c for d, c in own.items() if not date(2008, 7, 31) < d < date(2008, 8, 26)}
    series = {"AAA": holey, SP500: vshape(GFC.start, GFC.end, trough=50.0)}
    res = one(run([stock("AAA")], series, fx, scenarios=[GFC]), "gfc")
    assert (by_symbol(res, "AAA").path, by_symbol(res, "AAA").source) == ("proxy", SP500)


@pytest.mark.parametrize("stale_end", [True, False])
def test_fx_stale_endpoint_is_still_no_fx(stale_end):
    fx = fx_line(GFC.start, GFC.end, 1000.0, 1500.0)
    edge = GFC.end if stale_end else GFC.start
    for d in list(fx):
        if edge - timedelta(days=8) <= d <= edge:  # newest as-of close is > 7 days old
            del fx[d]
    own = vshape(GFC.start, GFC.end, trough=60.0)
    res = one(run([stock("AAA")], {"AAA": own}, fx, scenarios=[GFC]), "gfc")
    assert res.fx_mode == "missing" and res.fx_ratio is None
    assert by_symbol(res, "AAA").missing_reason == "no_fx"
    assert res.status == "unknown"


def test_shown_words_have_no_ascii_dash_before_a_number():
    """ISSUE-085: the module's `*_KO` words and the strings of a report never print "-12.3"
    (the app writes "−" or words), and a two-sentence constant ends the first with a period."""
    import dataclasses
    import re

    hyphen_number = re.compile(r"(?<![A-Za-z0-9])-\d")
    run_on = re.compile(
        r"(?:어요|아요|에요|예요|해요|돼요|워요|니다|세요|져요|봐요|줘요)\s+[가-힣]"
    )

    def strings(value):
        if isinstance(value, str):
            yield value
        elif dataclasses.is_dataclass(value) and not isinstance(value, type):
            for f in dataclasses.fields(value):
                yield from strings(getattr(value, f.name))
        elif isinstance(value, dict):
            for v in value.values():
                yield from strings(v)
        elif isinstance(value, list | tuple):
            for v in value:
                yield from strings(v)

    constants = [
        s for name in dir(stress) if name.endswith("_KO") for s in strings(getattr(stress, name))
    ]
    assert len(constants) > 10
    for s in constants:
        assert hyphen_number.search(s) is None, s
        assert run_on.search(s) is None, s
    own = vshape(COVID.start, COVID.end, trough=50.0)
    report = run([stock("AAA")], covid_series(AAA=own), covid_fx(), scenarios=[COVID])
    shown = list(strings(report))
    assert shown
    for s in shown:
        assert hyphen_number.search(s) is None, s
