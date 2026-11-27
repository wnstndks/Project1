"""S3-S5 rules on synthetic dates and prices: calendars, boundaries, warm-up, no look-ahead.

No market data and no backtest results: only the registered decision rules are checked.
"""

import numpy as np
import pandas as pd
import pytest

from app.strategy import s3, s4, s5, timing
from app.strategy.backtest import validate_decisions


def bdays(start: str, end: str) -> pd.DatetimeIndex:
    return pd.bdate_range(start, end)


def series(values, start: str = "2000-01-03", freq: str = "B") -> pd.Series:
    idx = pd.date_range(start, periods=len(values), freq=freq)
    return pd.Series(np.asarray(values, dtype=float), index=idx)


# --- S3: Nov-Apr held, May-Oct cash ------------------------------------------------------


@pytest.mark.parametrize(
    ("month", "held"),
    [(1, 1.0), (2, 1.0), (3, 1.0), (4, 1.0), (5, 0.0), (6, 0.0), (7, 0.0), (8, 0.0),
     (9, 0.0), (10, 0.0), (11, 1.0), (12, 1.0)],
)  # fmt: skip
def test_s3_months(month, held):
    assert s3.fraction(pd.Timestamp(2023, month, 15)) == held


def test_s3_switches_on_the_month_boundary():
    f = s3.fractions(bdays("2023-04-26", "2023-05-03"))
    assert f[pd.Timestamp("2023-04-28")] == 1.0  # last April session
    assert f[pd.Timestamp("2023-05-01")] == 0.0  # first May session
    f = s3.fractions(bdays("2023-10-30", "2023-11-02"))
    assert f[pd.Timestamp("2023-10-31")] == 0.0
    assert f[pd.Timestamp("2023-11-01")] == 1.0


def test_s3_old_dates_need_no_exchange_calendar():
    f = s3.fractions(["1929-10-28", "1929-10-29", "1929-11-01"])
    assert f.tolist() == [0.0, 0.0, 1.0]


def test_s3_decision_does_not_depend_on_later_dates():
    days = bdays("2020-01-01", "2022-12-31")
    full = s3.fractions(days)
    head = s3.fractions(days[:300])
    pd.testing.assert_series_equal(full.iloc[:300], head)


def test_s3_rejects_unsorted_or_duplicate_dates():
    with pytest.raises(ValueError):
        s3.fractions(["2023-05-02", "2023-05-01"])
    with pytest.raises(ValueError):
        s3.fractions(["2023-05-01", "2023-05-01"])


# --- S4: half from April through October of midterm years --------------------------------


@pytest.mark.parametrize("year", [1930, 1942, 2006, 2018, 2022, 2026])
def test_s4_midterm_years(year):
    assert s4.is_midterm_year(year)


@pytest.mark.parametrize("year", [1928, 1932, 2019, 2020, 2021, 2023, 2024, 2025])
def test_s4_other_years(year):
    assert not s4.is_midterm_year(year)


@pytest.mark.parametrize(
    ("day", "expected"),
    [("2022-03-31", 1.0), ("2022-04-01", 0.5), ("2022-07-15", 0.5), ("2022-10-31", 0.5),
     ("2022-11-01", 1.0), ("2022-12-30", 1.0), ("2020-06-01", 1.0), ("2023-06-01", 1.0),
     ("2024-06-03", 1.0), ("2026-04-01", 0.5), ("1930-10-15", 0.5)],
)  # fmt: skip
def test_s4_calendar(day, expected):
    assert s4.fraction(pd.Timestamp(day)) == expected


def test_s4_active_years():
    f = s4.fractions(bdays("2017-01-02", "2023-12-29"))
    assert timing.active_years(f) == [2018, 2022]
    assert set(f.unique()) == {0.5, 1.0}


def test_s4_decision_does_not_depend_on_later_dates():
    days = bdays("2021-01-01", "2023-12-31")
    pd.testing.assert_series_equal(s4.fractions(days).iloc[:400], s4.fractions(days[:400]))


# --- S5: boom overheating ----------------------------------------------------------------

CFG = s5.s5()


def test_s5_registered_values():
    assert dict(CFG.two_year_bars) == {"stock": 504, "crypto": 730}
    assert (CFG.ma_bars, CFG.boom_return, CFG.overheat_ratio) == (200, 1.00, 1.30)
    assert (CFG.exit_ratio, CFG.cut_fraction) == (1.00, 0.5)


def test_s5_return_of_exactly_100_percent_does_not_trigger():
    # 504 bars at 50, then 100: R2 = 100 / 50 - 1 = 1.0 exactly; close / MA = 1.99.
    exact = s5.frame(series([50.0] * 504 + [100.0]), "stock")
    last = exact.iloc[-1]
    assert last["growth"] == 2.0 and last["ratio"] > 1.3
    assert last["state"] == s5.FULL and last["fraction"] == 1.0
    above = s5.frame(series([50.0] * 504 + [100.0001]), "stock").iloc[-1]
    assert above["state"] == s5.HALF and above["fraction"] == 0.5


def test_s5_close_of_exactly_130_percent_of_ma_does_not_trigger():
    # 305 bars at 100, 199 at 198.7, then 258.7: MA = (199 x 198.7 + 258.7) / 200 = 199,
    # close / MA = 1.3; R2 = 258.7 / 100 - 1 > 100%.
    exact = s5.frame(series([100.0] * 305 + [198.7] * 199 + [258.7]), "stock").iloc[-1]
    assert exact["ratio"] == pytest.approx(1.3, rel=1e-13)
    assert exact["growth"] > 2.0
    assert exact["state"] == s5.FULL
    above = s5.frame(series([100.0] * 305 + [198.7] * 199 + [258.8]), "stock").iloc[-1]
    assert above["ratio"] > 1.3
    assert above["state"] == s5.HALF


def test_s5_step_boundaries():
    assert s5.step(s5.FULL, 2.0, 2.0, CFG) == s5.FULL  # R2 exactly 100%
    assert s5.step(s5.FULL, 3.0, 1.3, CFG) == s5.FULL  # exactly 1.30 x MA
    assert s5.step(s5.FULL, 2.0 + 1e-15, 1.5, CFG) == s5.FULL  # float noise is equality
    assert s5.step(s5.FULL, 2.000001, 1.300001, CFG) == s5.HALF
    assert s5.step(s5.HALF, 1.0, 1.0, CFG) == s5.HALF  # exactly at MA: stays half
    assert s5.step(s5.HALF, 1.0, 0.999999, CFG) == s5.FULL
    assert s5.step(s5.FULL, float("nan"), 2.0, CFG) == s5.FULL  # no history, no entry
    assert s5.step(s5.HALF, 3.0, float("nan"), CFG) == s5.HALF
    with pytest.raises(ValueError):
        s5.step("quarter", 1.0, 1.0, CFG)


def test_s5_stays_half_between_ma_and_overheat_then_returns_below_ma():
    up = [50.0] * 504 + [100.0001]  # enters half on the last bar
    mid = [80.0] * 30  # MA is near 50 so 80 is above MA but the state must stay half
    down = list(np.linspace(80.0, 30.0, 300))  # falls through the average
    f = s5.frame(series(up + mid + down), "stock")
    entered = f.index[504]
    assert f.loc[entered, "state"] == s5.HALF
    middle = f.iloc[505 : 505 + 30]
    assert (middle["ratio"] > 1.0).all() and (middle["state"] == s5.HALF).all()
    back = f.index[(f["state"] == s5.FULL) & (f.index > entered)][0]
    assert f.loc[back, "ratio"] < 1.0
    assert (f.loc[entered:back].iloc[:-1]["state"] == s5.HALF).all()


def test_s5_two_year_warm_up_stock_and_coin():
    boom = list(100.0 * 1.01 ** np.arange(800))  # doubles in about 70 bars
    stock = s5.frame(series(boom[:504]), "stock")
    assert (stock["state"] == s5.FULL).all() and not stock["evaluable"].any()
    stock = s5.frame(series(boom), "stock")
    assert stock["evaluable"].idxmax() == stock.index[504]  # the 505th bar
    assert stock.iloc[504]["state"] == s5.HALF
    coin_closes = series(boom, start="2015-01-01", freq="D")
    coin = s5.frame(coin_closes, "crypto")
    assert (coin.iloc[:730]["state"] == s5.FULL).all()
    assert s5.first_evaluable(coin_closes, "crypto") == coin.index[730]
    assert coin.iloc[730]["state"] == s5.HALF


def test_s5_200_bar_average_warm_up():
    # A short two-year window shows the 200-bar average blocking entries until it exists.
    cfg = s5.S5Config(two_year_bars={"stock": 5, "crypto": 5})
    f = s5.frame(series(list(100.0 * 1.2 ** np.arange(220))), "stock", cfg)
    assert f["ma"].iloc[:199].isna().all() and f["ma"].notna().iloc[199]
    assert (f["state"].iloc[:199] == s5.FULL).all()
    assert f["state"].iloc[199] == s5.HALF


def _boom_bust(seed: int, n: int = 2400) -> pd.Series:
    rng = np.random.default_rng(seed)
    drift = np.r_[np.full(n // 3, 0.004), np.full(n // 3, -0.003), np.full(n - 2 * (n // 3), 0.002)]
    return series(100.0 * np.exp(np.cumsum(drift + rng.normal(0, 0.015, n))))


def test_s5_synthetic_boom_switches_both_ways():
    f = s5.frame(_boom_bust(1), "stock")
    assert set(f["fraction"].unique()) == {0.5, 1.0}
    assert len(timing.switches(f["fraction"])) >= 2


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_s5_no_look_ahead(seed):
    closes = _boom_bust(seed)
    full = s5.fractions(closes, "stock")
    rng = np.random.default_rng(seed + 100)
    for cut in (520, 900, 1500, 2100):
        head = s5.fractions(closes.iloc[:cut], "stock")
        pd.testing.assert_series_equal(full.iloc[:cut], head)
        altered = closes.copy()
        altered.iloc[cut:] = altered.iloc[cut:] * rng.uniform(0.2, 5.0, len(closes) - cut)
        pd.testing.assert_series_equal(full.iloc[:cut], s5.fractions(altered, "stock").iloc[:cut])


@pytest.mark.parametrize("bad", [float("nan"), 0.0, -1.0, float("inf")])
def test_s5_rejects_bad_closes(bad):
    values = [100.0] * 10
    values[4] = bad
    with pytest.raises(ValueError):
        s5.fractions(series(values), "stock")


def test_s5_rejects_bad_dates_and_class():
    s = series([1.0, 2.0, 3.0])
    with pytest.raises(ValueError):
        s5.fractions(s.iloc[::-1], "stock")
    with pytest.raises(ValueError):
        s5.fractions(pd.concat([s, s.iloc[:1]]), "stock")
    with pytest.raises(ValueError):
        s5.fractions(s, "bond")


# --- shared decisions --------------------------------------------------------------------


def test_decisions_baseline_1_wrapper_for_s3():
    days = bdays("2022-03-01", "2022-12-30")
    f = s3.fractions(days)
    month_ends = pd.date_range("2022-03-01", "2022-12-30", freq="ME")
    d = timing.decisions(
        {"SPY": f}, {"SPY": 0.8, "BTC-USD": 0.2}, "2022-03-01", "2022-12-30",
        rebalance_dates=month_ends,
    )  # fmt: skip
    validate_decisions(d)
    spy = d[d["symbol"] == "SPY"].set_index("date")["weight"]
    btc = d[d["symbol"] == "BTC-USD"].set_index("date")["weight"]
    assert (btc == 0.2).all() and pd.Timestamp("2022-03-01") in btc.index
    assert spy[pd.Timestamp("2022-03-01")] == 0.8
    assert spy[pd.Timestamp("2022-05-02")] == 0.0  # first May session: the switch
    assert spy[pd.Timestamp("2022-11-01")] == pytest.approx(0.8)
    assert spy[pd.Timestamp("2022-04-30")] == pytest.approx(0.8)  # Saturday month end
    assert spy[pd.Timestamp("2022-07-31")] == 0.0
    assert (d.groupby("date")["weight"].sum() <= 1 + 1e-12).all()
    changes = set(timing.switches(f)["date"])
    assert changes <= set(spy.index)


def test_decisions_skip_dates_before_a_series_exists_and_check_inputs():
    f = s4.fractions(bdays("2022-06-01", "2022-12-30"))
    d = timing.decisions({"SPY": f}, {"SPY": 1.0}, "2022-05-01", "2022-12-30",
                         rebalance_dates=["2022-05-31", "2022-06-30"])  # fmt: skip
    # 05-01 and 05-31 come before the first f (06-01) and get no row.
    expected = ("2022-06-01", "2022-06-30", "2022-11-01")
    assert d["date"].tolist() == [pd.Timestamp(x) for x in expected]
    assert d["weight"].tolist() == [0.5, 0.5, 1.0]
    with pytest.raises(ValueError):
        timing.decisions({}, {"SPY": 0.8, "BTC-USD": 0.3}, "2022-01-03", "2022-12-30")
    with pytest.raises(ValueError):
        timing.decisions({"QQQ": f}, {"SPY": 1.0}, "2022-01-03", "2022-12-30")
    with pytest.raises(ValueError):
        timing.check_fractions(pd.Series([1.2], index=pd.to_datetime(["2022-01-03"])))
