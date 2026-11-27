"""Hand-calculated checks of `app.strategy.stress` (evaluation side, plan M-B).

Every expected number below is worked out by hand from step-shaped synthetic closes
(synthetic tickers AAA, BBB, ...), not from the module: the trough value of a holding is
value now x (close at the trough / close at the peak) x (USD/KRW at the trough / at the
peak), a daily-reset fund is the product of (1 + m x daily return), and so on.
"""

from datetime import date, timedelta

import pytest

from app.strategy.stress import (
    BTC_USD,
    KRW_BTC,
    NDX,
    SCENARIOS,
    SP500,
    Scenario,
    StressHolding,
    stress_test,
    tolerance_status,
)

FX_FIRST = date(2003, 12, 1)
BY_ID = {s.id: s for s in SCENARIOS}


def steps(
    first: date,
    last: date,
    start: date,
    end: date,
    before: float,
    during: float,
    after: float,
    *,
    every_day: bool = False,
    hole: tuple[date, date] | None = None,
) -> dict[date, float]:
    """`before` up to and including `start`, `after` from `end` on, `during` in between.
    Weekdays only unless `every_day`; no close inside `hole` (inclusive)."""
    out = {}
    d = first
    while d <= last:
        skip = hole is not None and hole[0] <= d <= hole[1]
        if (every_day or d.weekday() < 5) and not skip:
            out[d] = before if d <= start else after if d >= end else during
        d += timedelta(days=1)
    return out


def usd_stock(symbol: str, value: float, sector: str | None = None) -> StressHolding:
    return StressHolding(symbol, "stock", "USD", value, "stock", sector=sector)


# --- 1. gfc: own closes and an S&P 500 stand-in, with the USD/KRW path ----------------------


def test_gfc_two_usd_holdings_with_the_fx_path_by_hand():
    sc = BY_ID["gfc"]  # 2007-10-09 (Tue) .. 2009-03-09 (Mon)
    a, b = date(2007, 9, 3), date(2009, 6, 30)
    series = {
        "AAA": steps(a, b, sc.start, sc.end, 50.0, 35.0, 20.0),
        SP500: steps(a, b, sc.start, sc.end, 1500.0, 1100.0, 700.0),
    }
    # The KRW=X hole of 2008-08-01..25 sits inside the window: only the two ends count.
    fx = steps(a, b, sc.start, sc.end, 900.0, 1200.0, 1500.0,
               hole=(date(2008, 8, 1), date(2008, 8, 25)))  # fmt: skip
    holdings = [usd_stock("AAA", 10_000_000.0), usd_stock("BBB", 5_000_000.0)]
    r = stress_test(holdings, series, fx, fx_first=FX_FIRST, tolerance_pct=50.0,
                    scenarios=[sc]).scenarios[0]  # fmt: skip
    # By hand: fx ratio 1500 / 900 = 5/3.
    # AAA own: 10,000,000 x 20/50 x 5/3 = 6,666,666.67
    # BBB via ^GSPC: 5,000,000 x 700/1500 x 5/3 = 3,888,888.89
    aaa = 10_000_000 * (20 / 50) * (5 / 3)
    bbb = 5_000_000 * (7 / 15) * (5 / 3)
    assert aaa == pytest.approx(6_666_666.6667) and bbb == pytest.approx(3_888_888.8889)
    assert r.fx_mode == "path" and r.fx_ratio == pytest.approx(5 / 3)
    by = {h.symbol: h for h in r.holdings}
    assert (by["AAA"].path, by["AAA"].source) == ("own", "AAA")
    assert (by["BBB"].path, by["BBB"].source) == ("proxy", SP500)
    assert by["AAA"].fx_applied and by["BBB"].fx_applied
    assert by["AAA"].value_trough_krw == pytest.approx(aaa)
    assert by["BBB"].value_trough_krw == pytest.approx(bbb)
    assert by["AAA"].drop_pct == pytest.approx(100 * (1 - 2 / 3))  # 33.33%
    assert by["BBB"].drop_pct == pytest.approx(100 * (1 - 7 / 9))  # 22.22%
    # Totals: 15,000,000 now, 10,555,555.56 at the trough, drop 4,444,444.44 = 29.63%.
    assert r.value_now_krw == pytest.approx(15_000_000)
    assert r.value_trough_krw == pytest.approx(10_555_555.5556)
    assert r.drop_krw == pytest.approx(4_444_444.4444)
    assert r.drop_pct == pytest.approx(29.6296296, abs=1e-6)
    assert r.coverage_pct == pytest.approx(100.0) and r.biggest_drop == "AAA"
    assert r.status == "inside"  # 29.63 <= 0.9 x 50 = 45
    assert "proxy" in r.caveats and "fx_fixed" not in r.caveats


# --- 2. dotcom: the same holdings, FX held fixed --------------------------------------------


def test_dotcom_fx_fixed_has_no_fx_term_by_hand():
    sc = BY_ID["dotcom"]  # 2000-03-24 .. 2002-10-09, before the first USD/KRW date
    a, b = date(2000, 2, 1), date(2003, 1, 31)
    series = {
        "AAA": steps(a, b, sc.start, sc.end, 80.0, 50.0, 30.0),
        NDX: steps(a, b, sc.start, sc.end, 4000.0, 2000.0, 1000.0),
        SP500: steps(a, b, sc.start, sc.end, 1500.0, 1100.0, 800.0),
    }
    fx = steps(a, b, sc.start, sc.end, 1100.0, 1300.0, 1250.0)  # given but not used
    holdings = [usd_stock("AAA", 10_000_000.0), usd_stock("BBB", 5_000_000.0, "Technology")]
    r = stress_test(holdings, series, fx, fx_first=FX_FIRST, tolerance_pct=50.0,
                    scenarios=[sc]).scenarios[0]  # fmt: skip
    # AAA: 10,000,000 x 30/80 = 3,750,000; BBB (technology -> ^NDX): 5,000,000 x 1/4.
    by = {h.symbol: h for h in r.holdings}
    assert by["AAA"].value_trough_krw == pytest.approx(3_750_000)
    assert (by["BBB"].source, by["BBB"].value_trough_krw) == (NDX, pytest.approx(1_250_000))
    assert not by["AAA"].fx_applied and not by["BBB"].fx_applied
    assert r.fx_mode == "fixed" and r.fx_ratio is None and "fx_fixed" in r.caveats
    # 15,000,000 -> 5,000,000: drop 10,000,000 = 66.67%, over a 50% tolerance.
    assert r.drop_krw == pytest.approx(10_000_000) and r.drop_pct == pytest.approx(200 / 3)
    assert r.status == "over"


# --- 3. leveraged and inverse funds rebuilt day by day -----------------------------------------


def test_daily_reset_funds_by_hand_over_a_short_window():
    sc = Scenario("t", "시험", date(2021, 3, 1), date(2021, 3, 5), "^AAA")
    # Mon..Fri: +10%, -10%, +10%, -10%; window return R = 98.01 / 100 - 1 = -1.99%.
    days = [date(2021, 3, d) for d in (1, 2, 3, 4, 5)]
    idx = dict(zip(days, [100.0, 110.0, 99.0, 108.9, 98.01], strict=True))
    wipe = dict(zip(days[:3], [100.0, 60.0, 90.0], strict=True))  # -40% then +50%
    wipe.update({days[3]: 90.0, days[4]: 90.0})
    fx = dict.fromkeys(days, 1000.0)  # flat: fx ratio 1
    holdings = [
        StressHolding("LLL", "stock", "USD", 1_000_000.0, "leveraged_etf", "^AAA", 3.0),
        StressHolding("III", "stock", "USD", 1_000_000.0, "leveraged_etf", "^AAA", -1.0),
        StressHolding("WWW", "stock", "USD", 1_000_000.0, "leveraged_etf", "^BBB", 3.0),
    ]
    r = stress_test(holdings, {"^AAA": idx, "^BBB": wipe}, fx, fx_first=FX_FIRST,
                    tolerance_pct=None, scenarios=[sc]).scenarios[0]  # fmt: skip
    by = {h.symbol: h for h in r.holdings}
    # 3x: 1.3 x 0.7 x 1.3 x 0.7 = 0.8281, not 1 + 3 x (-0.0199) = 0.9403.
    assert by["LLL"].ratio == pytest.approx(0.8281)
    assert by["LLL"].ratio != pytest.approx(1 + 3 * (98.01 / 100 - 1))
    # -1x: 0.9 x 1.1 x 0.9 x 1.1 = 0.9801, not 1 + 0.0199 = 1.0199.
    assert by["III"].ratio == pytest.approx(0.9801)
    assert by["III"].value_trough_krw == pytest.approx(980_100)
    # 3x on a -40% day: 1 + 3 x (-0.4) = -0.2 <= 0 -> wiped out; the +50% after cannot help.
    assert by["WWW"].ratio == 0.0 and by["WWW"].value_trough_krw == 0.0
    assert by["WWW"].drop_pct == pytest.approx(100.0)
    assert {h.path for h in r.holdings} == {"leveraged"} and "leveraged" in r.caveats
    assert r.value_trough_krw == pytest.approx(828_100 + 980_100 + 0)
    assert r.status == "unknown"  # no tolerance given


# --- 4. a coin in the dot-com window did not exist -----------------------------------------


def test_coin_in_dotcom_is_left_out_of_totals_and_coverage_by_hand():
    sc = BY_ID["dotcom"]
    a, b = date(2000, 2, 1), date(2003, 1, 31)
    # Bitcoin closes exist (from 2014) but cannot cover a 2000 window anyway.
    btc = steps(date(2014, 9, 17), date(2015, 1, 1), sc.start, sc.end, 1.0, 1.0, 1.0)
    series = {"AAA": steps(a, b, sc.start, sc.end, 80.0, 50.0, 60.0), BTC_USD: btc}
    coin = StressHolding("CCC", "crypto", "USD", 2_000_000.0, "coin")
    r = stress_test([usd_stock("AAA", 8_000_000.0), coin], series, {}, fx_first=FX_FIRST,
                    tolerance_pct=30.0, scenarios=[sc]).scenarios[0]  # fmt: skip
    # Included: AAA only, 8,000,000 x 60/80 = 6,000,000; drop 25%; coverage 8/10 = 80%.
    assert [h.symbol for h in r.excluded] == ["CCC"]
    assert r.excluded[0].missing_reason == "not_existed" and r.excluded[0].ratio is None
    assert r.value_now_krw == pytest.approx(8_000_000)
    assert r.excluded_value_krw == pytest.approx(2_000_000)
    assert r.value_trough_krw == pytest.approx(6_000_000) and r.drop_pct == pytest.approx(25.0)
    assert r.coverage_pct == pytest.approx(80.0)
    assert r.status == "inside"  # 25 <= 0.9 x 30 = 27
    assert "not_existed" in r.caveats


def test_coin_share_above_a_quarter_makes_the_status_unknown():
    sc = BY_ID["dotcom"]
    a, b = date(2000, 2, 1), date(2003, 1, 31)
    series = {"AAA": steps(a, b, sc.start, sc.end, 80.0, 50.0, 60.0)}
    coin = StressHolding("CCC", "crypto", "USD", 4_000_000.0, "coin")
    r = stress_test([usd_stock("AAA", 6_000_000.0), coin], series, {}, fx_first=FX_FIRST,
                    tolerance_pct=30.0, scenarios=[sc]).scenarios[0]  # fmt: skip
    # Coverage 6/10 = 60% < 75%: not compared with the tolerance.
    assert r.coverage_pct == pytest.approx(60.0) and r.status == "unknown"
    assert "low_coverage" in r.caveats and r.drop_pct == pytest.approx(25.0)


# --- 5. a KRW coin in covid, with and without Upbit's KRW Bitcoin --------------------------


def test_krw_coin_in_covid_upbit_first_then_usd_bitcoin_times_fx_by_hand():
    sc = BY_ID["covid"]  # 2020-02-19 .. 2020-03-23
    a, b = date(2020, 1, 1), date(2020, 6, 30)
    krw_btc = steps(a, b, sc.start, sc.end, 12_000_000.0, 9_000_000.0, 7_500_000.0, every_day=True)
    btc = steps(a, b, sc.start, sc.end, 10_000.0, 8_000.0, 6_000.0, every_day=True)
    fx = steps(a, b, sc.start, sc.end, 1200.0, 1230.0, 1260.0)
    coin = StressHolding("KKK", "crypto", "KRW", 3_000_000.0, "coin")
    common = dict(fx_first=FX_FIRST, tolerance_pct=None, scenarios=[sc])
    upbit = stress_test([coin], {KRW_BTC: krw_btc, BTC_USD: btc}, fx, **common).scenarios[0]
    # Upbit: 3,000,000 x 7.5M / 12M = 1,875,000; no FX term; kimchi caveat.
    h = upbit.holdings[0]
    assert (h.source, h.fx_applied) == (KRW_BTC, False)
    assert h.value_trough_krw == pytest.approx(1_875_000) and "kimchi" in upbit.caveats
    usd = stress_test([coin], {BTC_USD: btc}, fx, **common).scenarios[0]
    # USD Bitcoin x FX: 3,000,000 x (6,000 / 10,000) x (1260 / 1200) = 3,000,000 x 0.63.
    h = usd.holdings[0]
    assert (h.source, h.fx_applied) == (BTC_USD, True)
    assert h.ratio == pytest.approx(0.63) and h.value_trough_krw == pytest.approx(1_890_000)
    assert "kimchi" not in usd.caveats and usd.fx_ratio == pytest.approx(1.05)


# --- 6. recovery days on a window that starts on a Sunday ---------------------------------


def test_recovery_days_and_friday_closes_on_the_crypto_winter_by_hand():
    sc = BY_ID["crypto2018"]  # Sun 2017-12-17 .. Sat 2018-12-15
    assert sc.start.weekday() == 6 and sc.end.weekday() == 5
    rec_day = date(2020, 11, 30)
    btc = steps(date(2017, 11, 1), date(2021, 1, 31), sc.start, sc.end, 19_000.0, 9_000.0,
                3_200.0, every_day=True)  # fmt: skip
    for d in list(btc):
        if d > sc.end:
            btc[d] = 18_999.0 if d < rec_day else 19_500.0  # first close >= the peak
    # A stock read "as of" a weekend date: the Friday close. Mondays carry decoys.
    fri0, mon0 = date(2017, 12, 15), date(2017, 12, 18)
    fri1, mon1 = date(2018, 12, 14), date(2018, 12, 17)
    aaa = steps(date(2017, 11, 1), date(2019, 1, 31), sc.start, sc.end, 40.0, 35.0, 30.0)
    fx = steps(date(2017, 11, 1), date(2019, 1, 31), sc.start, sc.end, 1100.0, 1120.0, 1155.0)
    aaa[fri1], fx[fri1] = 30.0, 1155.0  # the trough's as-of close is the Friday before
    aaa[mon0] = aaa[mon1] = 999.0
    fx[mon0] = fx[mon1] = 9999.0
    assert aaa[fri0] == 40.0 and aaa[fri1] == 30.0
    r = stress_test([usd_stock("AAA", 1_000_000.0)], {"AAA": aaa, BTC_USD: btc}, fx,
                    fx_first=FX_FIRST, tolerance_pct=None, scenarios=[sc]).scenarios[0]  # fmt: skip
    # 1,000,000 x 30/40 x 1155/1100 = 1,000,000 x 0.75 x 1.05 = 787,500.
    assert r.holdings[0].value_trough_krw == pytest.approx(787_500)
    rec = r.recovery
    # Peak 2017-12-17 -> 2020-11-30: 365 + 365 + 349 = 1079 days; trough 2018-12-15 -> 716.
    assert rec.status == "recovered" and rec.recovery_date == rec_day
    assert (rec.peak_close, rec.trough_close) == (19_000.0, 3_200.0)
    assert (rec.days_from_peak, rec.days_from_trough) == (1079, 716)
    assert (rec_day - sc.start).days == 1079 and (rec_day - sc.end).days == 716


# --- 7. status edges ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("drop", "tol", "status"),
    [
        (18.0, 20.0, "inside"),  # exactly 90% of the tolerance: still inside
        (27.0, 30.0, "inside"),
        (18.0001, 20.0, "near"),
        (20.0, 20.0, "near"),  # exactly at the tolerance: near, not over
        (20.0001, 20.0, "over"),
        (-5.0, 20.0, "inside"),  # a rise
        (10.0, None, "unknown"),
    ],
)
def test_status_edges_by_hand(drop, tol, status):
    assert tolerance_status(drop, tol) == status


def test_status_edges_through_a_scenario():
    sc = Scenario("t", "시험", date(2021, 3, 1), date(2021, 3, 5), "^AAA")
    days = [date(2021, 3, d) for d in (1, 2, 3, 4, 5)]
    closes = dict(zip(days, [100.0, 95.0, 90.0, 85.0, 80.0], strict=True))  # -20%
    fx = dict.fromkeys(days, 1000.0)
    h = [usd_stock("AAA", 1_000_000.0)]

    def status(tol: float) -> str:
        return stress_test(h, {"AAA": closes}, fx, fx_first=FX_FIRST, tolerance_pct=tol,
                           scenarios=[sc]).scenarios[0].status  # fmt: skip

    assert status(20.0) == "near" and status(19.9) == "over"
    assert status(22.3) == "inside"  # 0.9 x 22.3 = 20.07 > 20
    assert status(22.2) == "near"  # 0.9 x 22.2 = 19.98 < 20
