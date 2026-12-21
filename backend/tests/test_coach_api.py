"""The portfolio coach over HTTP (DECISIONS.md D-033): policy store, kill switch reset,
diagnosis, rebalancing, habit patterns and the monthly review.

Demo numbers only. FakeProvider supplies quotes and deterministic bars from 2015; every
coach-side clock is pinned to the provider's `today` so windows, months and staleness do not
depend on the wall clock. The artifacts directory is empty so no forecast model is involved.
"""

import math
import re
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db.models import KillSwitchEvent, PolicySettingsRow
from app.services.coach import BENCHMARK_CAVEAT_KO, FLAGS_OUTSIDE_WINDOW_KO, CoachService
from app.services.rules import RuleService
from app.strategy import coach as coach_engine
from app.strategy.coach import (
    LOOSER_THAN_PROJECT_KO,
    PAST_CAVEAT_KO,
    PRETRADE_EFFECT_LABELS_KO,
    REBALANCE_HEADLINE_KO,
    REBALANCE_NO_CASH_TARGET_KO,
    PretradeItem,
    RiskWindow,
)
from app.strategy.execution import KillSwitch

from .clocks import pin_service_clocks
from .conftest import TODAY
from .test_portfolio_api import buy, krw_trade

NEXT_YEAR = (TODAY + timedelta(days=365)).isoformat()
DAY = TODAY.isoformat()


@pytest.fixture(autouse=True)
def _fixed_clock(client, tmp_path):
    """No forecast model, and every clocked service (coach, rules, portfolio, benchmarks, …) on
    the provider's `today`: one helper, so `/api/rules/check` cannot read another day than the
    coach (the fourth fixed-date leak)."""
    pin_service_clocks(client.app, TODAY, tmp_path)


def policy_body(client, **over):
    """The current policy turned back into a PUT body, numbers as strings the way the screen
    sends them. `cash` is left out (None) unless the test sets it."""
    current = client.get("/api/coach/policy").json()["policy"]
    policy = {k: (str(v) if isinstance(v, int | float) else v) for k, v in current.items()}
    policy.update(over)
    return {"policy": policy, "cash": None}


def put_policy(client, cash=None, **over):
    body = policy_body(client, **over)
    body["cash"] = cash
    res = client.put("/api/coach/policy", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def pct(ratio) -> float:
    return float(Decimal(str(ratio)) * 100)


def seed_mixed(client):
    """Two dollar stocks and one coin held in won, all bought on one day."""
    assert buy(client, "AAPL", 10, 100).status_code == 201
    assert buy(client, "MSFT", 5, 200).status_code == 201
    assert krw_trade(client, "BTC", "0.01", "80000000").status_code == 201


def close_on(provider, symbol, day):
    """The provider's close of `symbol` on `day` (an ISO string), to price a test trade
    relative to it."""
    d = date.fromisoformat(day)
    [bar] = provider.get_history(symbol, d, d)
    return bar.close


# --- policy -----------------------------------------------------------------------------------


def test_get_without_a_row_answers_the_settings_defaults(client):
    s = get_settings()
    body = client.get("/api/coach/policy").json()
    assert body["policy_set"] is False and body["updated_at"] is None
    p = body["policy"]
    assert p["max_position_weight_pct"] == pct(s.risk_max_position_weight)
    assert p["drawdown_tolerance_pct"] == pct(s.risk_max_drawdown)
    assert p["target_stock_pct"] == pct(s.strategy_budget_stock)
    assert p["target_crypto_pct"] == min(
        pct(s.strategy_budget_crypto), float(s.coach_max_crypto_weight_pct)
    )
    assert p["target_cash_pct"] == pytest.approx(
        100 - p["target_stock_pct"] - p["target_crypto_pct"]
    )
    assert p["max_crypto_weight_pct"] == float(s.coach_max_crypto_weight_pct)
    assert p["max_total_risk_pct"] == float(s.coach_max_total_risk_pct)
    assert p["rebalance_band_pt"] == float(s.rules_target_weight_gap_pt)
    assert p["goal_krw"] is None and p["goal_date"] is None
    assert p["monthly_contribution_krw"] == 0
    assert body["defaults"] == p
    assert body["cash"] is None and body["cash_stale"] is False


def test_put_parses_strings_stores_them_exactly_and_marks_the_policy_set(client, db):
    out = put_policy(
        client,
        cash={"krw": "1500000", "usd": "200.5", "as_of": DAY},
        goal_krw="10000000",
        goal_date=NEXT_YEAR,
        monthly_contribution_krw="300000",
        drawdown_tolerance_pct="15",
        max_position_weight_pct="12.5",
        target_stock_pct="60",
        target_crypto_pct="20",
        target_cash_pct="20",
    )
    assert out["policy_set"] is True and out["updated_at"] is not None
    assert out["policy"]["goal_krw"] == 10_000_000 and out["policy"]["goal_date"] == NEXT_YEAR
    assert out["policy"]["drawdown_tolerance_pct"] == 15
    assert out["policy"]["max_position_weight_pct"] == 12.5
    assert out["cash"] == {"krw": 1_500_000, "usd": 200.5, "as_of": DAY}
    assert out["cash_stale"] is False
    # Exact strings in the row, like the ledger; no floats.
    row = db.get(PolicySettingsRow, 1)
    assert row.policy_json["goal_krw"] == "10000000"
    assert row.policy_json["max_position_weight_pct"] == "12.5"
    assert row.cash_json == {"krw": "1500000", "usd": "200.5", "as_of": DAY}
    # Stored, not just echoed; the defaults are untouched by what the user saved.
    again = client.get("/api/coach/policy").json()
    assert again["policy"] == out["policy"] and again["cash"] == out["cash"]
    assert again["defaults"]["target_stock_pct"] == pct(get_settings().strategy_budget_stock)


def test_put_with_null_cash_clears_the_cash_record(client):
    put_policy(client, cash={"krw": "100", "usd": "0", "as_of": DAY})
    assert client.get("/api/coach/policy").json()["cash"] is not None
    put_policy(client)
    assert client.get("/api/coach/policy").json()["cash"] is None


@pytest.mark.parametrize(
    "over",
    [
        # Asset-class targets must add up to 100.
        {"target_stock_pct": "80", "target_crypto_pct": "20", "target_cash_pct": "10"},
        # Crypto target above the crypto cap.
        {
            "target_stock_pct": "60",
            "target_crypto_pct": "40",
            "target_cash_pct": "0",
            "max_crypto_weight_pct": "30",
        },
        # A goal in the past, and a zero goal (the engine wants a positive one).
        {"goal_krw": "1000000", "goal_date": "2000-01-01"},
        {"goal_krw": "0", "goal_date": NEXT_YEAR},
        # Schema and engine ranges.
        {"drawdown_tolerance_pct": "0"},
        {"max_position_weight_pct": "150"},
        {"max_position_weight_pct": "100"},
        {"monthly_contribution_krw": "-1"},
        {"rebalance_band_pt": "abc"},
    ],
)
def test_put_rejects_an_invalid_policy(client, over):
    res = client.put("/api/coach/policy", json=policy_body(client, **over))
    assert res.status_code == 422, res.text
    # Nothing was stored.
    assert client.get("/api/coach/policy").json()["policy_set"] is False


def test_put_names_the_sum_in_korean(client):
    res = client.put(
        "/api/coach/policy",
        json=policy_body(
            client, target_stock_pct="50", target_crypto_pct="20", target_cash_pct="20"
        ),
    )
    assert res.status_code == 422
    assert "합이 100" in res.json()["detail"] and "90%" in res.json()["detail"]
    assert res.json()["code"] == "invalid_policy"


@pytest.mark.parametrize(
    "cash",
    [
        {"krw": "-1", "usd": "0", "as_of": "2026-10-01"},
        {"krw": "0", "usd": "-0.5", "as_of": "2026-10-01"},
        {"krw": "0", "usd": "0"},  # no date
        {"krw": "0", "usd": "0", "as_of": (TODAY + timedelta(days=1)).isoformat()},
    ],
)
def test_put_rejects_an_invalid_cash_record(client, cash):
    body = policy_body(client)
    body["cash"] = cash
    assert client.put("/api/coach/policy", json=body).status_code == 422


def test_presets_start_on_normal_which_is_the_defaults(client):
    body = client.get("/api/coach/presets").json()
    assert body["current"] == "normal" and body["default"] == "normal"
    assert body["policy_set"] is False and body["saved"] is False
    assert body["drawdown_tolerance_explain_ko"] == coach_engine.DRAWDOWN_TOLERANCE_EXPLAIN_KO
    assert [p["name"] for p in body["presets"]] == ["careful", "normal", "bold"]
    by = {p["name"]: p for p in body["presets"]}
    policy = client.get("/api/coach/policy").json()["policy"]
    rules = client.get("/api/rules/settings").json()
    assert by["normal"]["max_position_weight_pct"] == policy["max_position_weight_pct"]
    assert by["normal"]["cut_loss_pct"] == rules["global"]["cut_loss_pct"]
    assert by["normal"]["summary_ko"] == coach_engine.preset_summary_ko("normal", get_settings())
    # The careful preset is narrower than normal on both main numbers.
    assert by["careful"]["max_position_weight_pct"] < by["normal"]["max_position_weight_pct"]
    assert by["careful"]["cut_loss_pct"] < by["normal"]["cut_loss_pct"]


def test_a_preset_whose_symbol_cap_is_held_at_the_risk_cap_says_it_equals_normal(client):
    by = {p["name"]: p for p in client.get("/api/coach/presets").json()["presets"]}
    same = f"한 종목 최대 비중은 보통과 같은 {by['normal']['max_position_weight_pct']:g}%예요"
    assert by["bold"]["max_position_weight_pct"] == by["normal"]["max_position_weight_pct"]
    assert same in by["bold"]["notes_ko"]
    assert same not in by["careful"]["notes_ko"] and same not in by["normal"]["notes_ko"]
    # The engine's own remarks on the bold policy are passed on as well.
    bold = coach_engine.preset_policy("bold", get_settings())
    for note in bold.notes():
        assert note in by["bold"]["notes_ko"]
    # Bold's tolerable drop is at the app's safety limit (20%), not above it: no "bigger than
    # the safety limit" note, on the preset card or after choosing it.
    looser = LOOSER_THAN_PROJECT_KO.split("{pct}")[1]
    assert bold.drawdown_tolerance_pct <= 20
    assert not any(looser in n for n in by["bold"]["notes_ko"])
    assert client.put("/api/coach/preset", json={"name": "bold"}).status_code == 200
    warnings = client.get("/api/coach/policy").json()["warnings"]
    assert not any(looser in w for w in warnings)


def test_choosing_a_preset_sets_the_policy_and_rules_and_keeps_the_rest(client):
    goal = (TODAY + timedelta(days=400)).isoformat()
    cash = {"krw": "500000", "usd": "0", "as_of": TODAY.isoformat()}
    put_policy(
        client,
        cash=cash,
        goal_krw="100000000",
        goal_date=goal,
        target_cash_pct="10",
        target_stock_pct="70",
        target_crypto_pct="20",
    )
    rules = client.get("/api/rules/settings").json()
    body = {
        "global": rules["global"],
        "crypto": rules["crypto"],
        "targets": {"AAA": {"target_weight_pct": "5"}},
    }
    assert client.put("/api/rules/settings", json=body).status_code == 200

    res = client.put("/api/coach/preset", json={"name": "careful"})
    assert res.status_code == 200, res.text
    assert res.json()["current"] == "careful"
    careful = coach_engine.resolved_preset("careful", get_settings())
    after = client.get("/api/coach/policy").json()
    assert after["policy"]["max_position_weight_pct"] == careful.max_position_weight_pct
    assert after["policy"]["max_crypto_weight_pct"] == careful.max_crypto_weight_pct
    assert after["policy"]["drawdown_tolerance_pct"] == careful.drawdown_tolerance_pct
    # The user's own numbers stay: goal, cash target, the cash record.
    assert after["policy"]["goal_krw"] == 100_000_000 and after["policy"]["goal_date"] == goal
    assert after["policy"]["target_cash_pct"] == 10
    assert after["cash"]["krw"] == 500_000
    # What 10% of cash leaves is shared in the preset's own 90:10 (ISSUE-139).
    assert after["policy"]["target_crypto_pct"] == 9 <= careful.max_crypto_weight_pct
    assert after["policy"]["target_stock_pct"] == 81
    rules_after = client.get("/api/rules/settings").json()
    assert rules_after["global"]["cut_loss_pct"] == careful.cut_loss_pct
    assert rules_after["crypto"]["cut_loss_pct"] == careful.crypto_cut_loss_pct
    assert rules_after["targets"]["AAA"]["target_weight_pct"] == 5


def test_changing_a_number_by_hand_leaves_no_preset_and_back_to_normal_restores_it(client):
    assert client.put("/api/coach/preset", json={"name": "bold"}).json()["current"] == "bold"
    put_policy(client, drawdown_tolerance_pct="22")
    assert client.get("/api/coach/presets").json()["current"] is None
    assert client.put("/api/coach/preset", json={"name": "normal"}).json()["current"] == "normal"


def test_an_unknown_preset_is_a_422_and_changes_nothing(client):
    res = client.put("/api/coach/preset", json={"name": "yolo"})
    assert res.status_code == 422
    assert client.get("/api/coach/policy").json()["policy_set"] is False
    assert client.get("/api/coach/presets").json()["current"] == "normal"
    assert client.get("/api/coach/presets").json()["saved"] is False


def test_saved_says_whether_the_user_chose_a_standard_of_their_own(client):
    # Nothing stored: the defaults match "normal" but nothing was chosen.
    body = client.get("/api/coach/presets").json()
    assert body["saved"] is False and body["current"] == "normal"
    # Saving the rule form alone (no policy row) counts as choosing.
    rules = client.get("/api/rules/settings").json()
    put = {"global": rules["global"], "crypto": rules["crypto"], "targets": {}}
    assert client.put("/api/rules/settings", json=put).status_code == 200
    body = client.get("/api/coach/presets").json()
    assert body["saved"] is True and body["policy_set"] is False


def test_choosing_a_preset_marks_the_standard_saved(client):
    body = client.put("/api/coach/preset", json={"name": "normal"}).json()
    assert body["saved"] is True and body["policy_set"] is True and body["current"] == "normal"


def test_cash_older_than_thirty_days_is_stale(client):
    cash = {"krw": "500000", "usd": "0", "as_of": (TODAY - timedelta(days=31)).isoformat()}
    out = put_policy(client, cash=cash)
    assert out["cash_stale"] is True
    assert any("현금 기준일" in w and "31일" in w for w in out["warnings"])

    cash["as_of"] = (TODAY - timedelta(days=30)).isoformat()
    assert put_policy(client, cash=cash)["cash_stale"] is False


def test_warnings_name_a_loose_tolerance_and_a_goal_without_a_date(client):
    out = put_policy(client, drawdown_tolerance_pct="25", goal_krw="5000000", goal_date=None)
    assert LOOSER_THAN_PROJECT_KO.format(pct="25") in out["warnings"]
    assert any("목표일" in w for w in out["warnings"])
    # Stored anyway: the user's number is not blocked.
    assert out["policy"]["drawdown_tolerance_pct"] == 25


def test_warning_when_a_cash_target_has_no_cash_record(client):
    out = put_policy(client, target_stock_pct="70", target_crypto_pct="20", target_cash_pct="10")
    assert any("현금 잔고를 적지 않아" in w for w in out["warnings"])


# --- kill switch reset --------------------------------------------------------------------------


def test_reset_turns_the_switch_off_and_records_the_user_as_actor(client, db):
    KillSwitch(db).trip("manual", "test trip")
    assert KillSwitch(db).state().tripped is True

    # An `actor` in the body is ignored: the server fixes it.
    res = client.post(
        "/api/rules/kill-switch/reset", json={"detail": "확인 후 해제", "actor": "system"}
    )
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["tripped"] is False and out["reason_code"] is None
    assert out["since"] is not None

    events = list(db.scalars(select(KillSwitchEvent).order_by(KillSwitchEvent.id)))
    assert [e.action for e in events] == ["trip", "reset"]
    assert events[-1].actor == "user" and events[-1].detail == "확인 후 해제"
    assert client.get("/api/rules/check").json()["kill_switch"]["tripped"] is False


def test_reset_when_not_tripped_answers_200_without_writing(client, db):
    res = client.post("/api/rules/kill-switch/reset", json={})
    assert res.status_code == 200
    assert res.json() == {"tripped": False, "reason_code": None, "detail": "", "since": None}
    assert db.scalar(select(func.count()).select_from(KillSwitchEvent)) == 0
    # No body at all works too.
    assert client.post("/api/rules/kill-switch/reset").status_code == 200


def test_reset_rejects_an_overlong_detail(client, db):
    KillSwitch(db).trip("manual")
    res = client.post("/api/rules/kill-switch/reset", json={"detail": "x" * 201})
    assert res.status_code == 422
    assert KillSwitch(db).state().tripped is True


# --- diagnosis -----------------------------------------------------------------------------------


def test_diagnosis_without_holdings_is_empty_but_well_formed(client):
    body = client.get("/api/coach/diagnosis").json()
    assert body["empty"] is True and body["policy_set"] is False
    assert body["weights"] == [] and body["violations"] == []
    assert body["risk"] == {"windows": [], "actual": None, "actual_error": None}
    assert body["equity_krw"] == 0 and body["cash_krw"] is None


def test_diagnosis_two_stocks_and_a_won_coin(client):
    seed_mixed(client)
    res = client.get("/api/coach/diagnosis")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["empty"] is False and body["as_of"] == DAY

    weights = {w["symbol"]: w for w in body["weights"]}
    assert set(weights) == {"AAPL", "MSFT", "BTC-USD"}
    assert sum(w["weight_pct"] for w in weights.values()) == pytest.approx(100)
    # No cash record: the equity base is the invested amount, so both weights agree.
    for w in weights.values():
        assert w["weight_pct"] == pytest.approx(w["invested_weight_pct"])
        assert w["cap_pct"] == 20
    assert weights["BTC-USD"]["currency"] == "KRW" and weights["AAPL"]["currency"] == "USD"

    exp = body["exposure"]
    assert exp["cash_pct"] is None
    assert exp["stock_pct"] + exp["crypto_pct"] == pytest.approx(100)
    assert exp["usd_pct"] == pytest.approx(exp["stock_pct"])  # the coin is held in won
    assert body["equity_krw"] == pytest.approx(exp["invested_krw"])
    assert body["concentration"]["count"] == 3 and 1 < body["concentration"]["effective_n"] <= 3

    windows = {w["name"]: w for w in body["risk"]["windows"]}
    assert set(windows) == {"1y", "3y"}
    for w in windows.values():
        assert w["usable"] is True and w["reason"] is None, w
        assert w["grid"] == "stock" and w["periods_per_year"] == 252
        assert sorted(w["included"]) == ["AAPL", "BTC-USD", "MSFT"] and w["excluded"] == []
        assert w["annual_vol_pct"] > 0 and 0 <= w["max_drawdown_pct"] < 100
        assert w["swing_1sigma_krw"] == pytest.approx(
            w["annual_vol_pct"] / 100 * body["equity_krw"]
        )
        assert w["coverage_pct"] == pytest.approx(100)
    assert windows["3y"]["rows"] > windows["1y"]["rows"] >= 200

    corr = body["correlation"]
    assert (
        sorted(corr["symbols"]) == ["AAPL", "BTC-USD", "MSFT"] and corr["method"] == "ledoit_wolf"
    )
    for i, row in enumerate(corr["matrix"]):
        assert row[i] == pytest.approx(1.0) and all(-1 <= x <= 1 for x in row)

    # Beta in the trade currency: stocks against SPY; the won coin's benchmark is itself.
    betas = {b["symbol"]: b for b in body["betas"]}
    assert set(betas) == {"AAPL", "MSFT"}
    for b in betas.values():
        assert b["benchmark"] == "SPY" and b["window"] == "1y"
        assert b["beta"] is not None and b["rows"] >= 60 and b["reason"] is None

    actual = body["risk"]["actual"]
    assert actual["since"] == "2026-10-01" and actual["points"] == 16
    assert 0 <= actual["twr_max_drawdown_pct"] < 100
    assert actual["limit_drawdown_pct"] == 20 and actual["limit_daily_loss_pct"] == 3

    codes = {v["code"]: v for v in body["violations"]}
    assert codes["cash_missing"]["severity"] == "info"
    assert body["total_risk_pct_equity"] is not None
    assert body["required_annual_return_pct"] is None and body["goal_years"] is None
    assert PAST_CAVEAT_KO in body["caveats"]


def test_diagnosis_flags_a_position_over_its_cap(client):
    assert buy(client, "AAPL", 100, 100).status_code == 201
    assert buy(client, "MSFT", 1, 200).status_code == 201
    body = client.get("/api/coach/diagnosis").json()
    over = [v for v in body["violations"] if v["code"] == "position_over_cap"]
    assert len(over) == 1 and over[0]["subject"] == "AAPL" and over[0]["severity"] == "warn"
    assert over[0]["limit"] == 20 and over[0]["value"] > 90
    assert "AAPL" in over[0]["detail"] and "한 종목 최대 비중" in over[0]["detail"]


def test_diagnosis_flags_crypto_over_cap_on_the_all_days_grid(client):
    assert krw_trade(client, "BTC", "0.01", "80000000").status_code == 201
    body = client.get("/api/coach/diagnosis").json()
    codes = {v["code"]: v for v in body["violations"]}
    assert codes["crypto_over_cap"]["value"] == pytest.approx(100)
    assert codes["crypto_over_cap"]["limit"] == 30
    # Only coins: every calendar day counts and the year has 365 periods.
    for w in body["risk"]["windows"]:
        assert w["grid"] == "all" and w["periods_per_year"] == 365 and w["usable"] is True
    # The coin held in won has no beta row (its benchmark would be itself).
    assert body["betas"] == []


def test_actual_curve_fails_closed_on_a_trade_twenty_times_off_its_days_close(client, provider):
    """N-COACH-1: a buy priced like a won total (25x the day's dollar close) would make the
    deposit of that day read as an impossible one-day loss. The curve is not computed; the
    reason names the count and the symbol, and the rest of the diagnosis still stands."""
    seed_mixed(client)
    wrong = round(close_on(provider, "TSLA", "2026-10-01") * 25, 2)
    assert buy(client, "TSLA", 13, wrong).status_code == 201

    body = client.get("/api/coach/diagnosis").json()
    assert body["risk"]["actual"] is None
    err = body["risk"]["actual_error"]
    assert "단가 확인" in err and "1건" in err and "TSLA" in err and "거래 페이지" in err
    # The past-window figures do not depend on the trade prices and are still there.
    assert all(w["usable"] for w in body["risk"]["windows"])
    assert "TSLA" in {w["symbol"] for w in body["weights"]}

    review = client.get("/api/coach/review").json()
    assert review["suspicious_trades"] == 1
    assert "단가 확인" in review["caveats"][0] and "1건" in review["caveats"][0]
    # The ledger facts are still reported (the caveat is the warning, not a blank).
    assert review["contributions_krw"] > 0
    # A month before the wrong trade is clean.
    before = client.get("/api/coach/review?month=2026-09").json()
    assert before["suspicious_trades"] == 0 and "단가 확인" not in before["caveats"][0]


def test_a_sell_twenty_times_below_the_close_is_suspicious_too(client, provider):
    assert buy(client, "AAPL", 10, 100).status_code == 201
    low = round(close_on(provider, "AAPL", "2026-10-02") / 40, 2)
    assert buy(client, "AAPL", 1, low, day="2026-10-02", side="sell").status_code == 201
    body = client.get("/api/coach/diagnosis").json()
    assert body["risk"]["actual"] is None and "AAPL" in body["risk"]["actual_error"]


def test_diagnosis_uses_the_cash_record_and_the_goal(client):
    seed_mixed(client)
    goal_date = (TODAY + timedelta(days=int(10 * 365.25))).isoformat()
    put_policy(
        client,
        cash={"krw": "100000000", "usd": "0", "as_of": DAY},
        goal_krw="1000000000",
        goal_date=goal_date,
        monthly_contribution_krw="500000",
        target_stock_pct="50",
        target_crypto_pct="20",
        target_cash_pct="30",
    )
    body = client.get("/api/coach/diagnosis").json()
    assert body["policy_set"] is True
    assert body["cash_krw"] == 100_000_000 and body["cash_as_of"] == DAY
    assert body["equity_krw"] == pytest.approx(body["invested_krw"] + 100_000_000)
    exp = body["exposure"]
    assert exp["cash_pct"] is not None and exp["cash_pct"] > 0
    assert exp["stock_pct"] + exp["crypto_pct"] + exp["cash_pct"] == pytest.approx(100)
    for w in body["weights"]:
        assert w["weight_pct"] < w["invested_weight_pct"]
    codes = {v["code"] for v in body["violations"]}
    assert "cash_missing" not in codes
    assert body["goal_years"] == pytest.approx(10, abs=0.01)
    assert body["required_annual_return_pct"] is not None and body["required_annual_return_pct"] > 0
    assert any("산수" in c for c in body["caveats"])


# --- rebalancing --------------------------------------------------------------------------------


def test_rebalance_sells_first_and_notes_the_missing_cash(client):
    assert buy(client, "AAPL", 100, 100).status_code == 201
    assert buy(client, "MSFT", 1, 200).status_code == 201
    assert krw_trade(client, "BTC", "0.001", "80000000").status_code == 201
    body = client.get("/api/coach/rebalance").json()
    assert body["empty"] is False and body["cash_known"] is False
    assert body["headline_ko"] == REBALANCE_HEADLINE_KO
    # One line about cash, first; at most four lines in all (ISSUE-136).
    assert body["notes"][0] == REBALANCE_NO_CASH_TARGET_KO
    assert len(body["notes"]) <= 4 and body["notes"][-1].startswith("수수료·세금")
    assert body["class_targets"]["cash"] is None
    assert body["class_targets"]["stock"] + body["class_targets"]["crypto"] == pytest.approx(100)

    targets = {t["symbol"]: t for t in body["targets"]}
    # Without a cash target the row's target is where the orders stop (ISSUE-136): a share of
    # what stays invested, at most the cap, and "capped" only when it is on the cap.
    aapl = targets["AAPL"]
    assert aapl["target_pct"] <= 20 + 1e-9
    assert aapl["capped"] is (aapl["target_pct"] == pytest.approx(20))
    assert targets["AAPL"]["drift_pt"] == pytest.approx(
        targets["AAPL"]["current_pct"] - targets["AAPL"]["target_pct"]
    )

    orders = body["orders"]
    assert orders and orders[0]["side"] == "sell" and orders[0]["symbol"] == "AAPL"
    sell = orders[0]
    assert sell["status"] == "accepted" and sell["allowed_krw"] == pytest.approx(
        sell["requested_krw"]
    )
    # Bought at $100 and worth far more today: the reference realized P&L is positive.
    assert sell["realized_pnl_krw_if_sold"] > 0
    assert sell["approx_qty"] == pytest.approx(sell["allowed_krw"] / sell["price_krw"], abs=0.01)
    sides = [o["side"] for o in orders]
    assert sides == sorted(sides, key=lambda s: s != "sell")  # every sell before any buy
    buys = [o for o in orders if o["side"] == "buy"]
    assert buys
    for o in buys:
        assert o["realized_pnl_krw_if_sold"] is None
        assert len(o["labels"]) == len(o["reasons"])
        if "max_order_fraction" in o["reasons"]:
            assert "한 번에 살 수 있는 최대 금액" in o["labels"]
    # The book after the orders: AAPL is down to its cap, the proceeds not spent stay as cash.
    after = {w["symbol"]: w["weight_pct"] for w in body["after"]["weights"]}
    assert after["AAPL"] == pytest.approx(20, abs=0.5)
    assert body["after"]["cash_pct"] is None and body["after"]["cash_krw"] >= 0


def test_rebalance_within_the_band_proposes_nothing(client, provider):
    # Every holding and the coin total inside their caps: those have no allowed difference.
    shares = {"AAPL": 17, "MSFT": 17, "NVDA": 17, "TSLA": 17, "VOO": 17, "ETH-USD": 15}
    buy_shares(client, provider, shares)
    put_policy(client, rebalance_band_pt="90")
    body = client.get("/api/coach/rebalance").json()
    assert body["band_pt"] == 90 and body["orders"] == []
    assert len(body["targets"]) == 6


def test_rebalance_without_holdings_is_empty(client):
    body = client.get("/api/coach/rebalance").json()
    assert body["empty"] is True and body["orders"] == [] and body["after"] is None


# --- habit patterns -----------------------------------------------------------------------------


def test_patterns_without_trades_is_empty(client):
    body = client.get("/api/coach/patterns").json()
    assert body["empty"] is True and body["patterns"] == [] and body["monthly"] == []


def test_patterns_leave_a_buy_with_an_estimated_date_out_and_say_so(client):
    # The same run-up buy as below, but imported with "대략 언제 샀어요?": its date is a guess,
    # so it is not judged as a chase and the count says why (ISSUE-069).
    res = client.post(
        "/api/imports/commit",
        json={
            "trade_date": "2025-12-04",
            "date_estimated": True,
            "rows": [{"asset_type": "stock", "symbol": "AAPL", "quantity": "1", "price": "250"}],
        },
    )
    assert res.status_code == 200, res.text
    body = client.get("/api/coach/patterns").json()
    assert body["trades_date_estimated"] == 1
    assert {p["code"]: p["count"] for p in body["patterns"]}["chasing_buy"] == 0
    assert any("대략 고른 거래 1건" in c for c in body["caveats"])


def test_patterns_flag_a_buy_after_a_run_up_from_real_synthetic_bars(client):
    # In FakeProvider's AAPL series the close before 2025-12-04 is 17.9% above the close 20
    # bars earlier; MSFT never moves 15% in 20 bars that year.
    assert buy(client, "MSFT", 2, 200).status_code == 201
    assert buy(client, "AAPL", 1, 250, day="2025-12-04").status_code == 201
    body = client.get("/api/coach/patterns").json()
    assert body["empty"] is False
    assert body["window_start"] == (TODAY - timedelta(days=365)).isoformat()
    assert body["window_end"] == DAY
    assert body["trades_considered"] == 2 and body["trades_without_bars"] == 0

    by_code = {p["code"]: p for p in body["patterns"]}
    chasing = by_code["chasing_buy"]
    assert chasing["label_ko"] == "급등 뒤 매수" and chasing["count"] == 1
    [flag] = chasing["trades"]
    assert flag["symbol"] == "AAPL" and flag["date"] == "2025-12-04"
    assert flag["value"] == pytest.approx(17.9, abs=0.2)
    assert by_code["averaging_down_below_cut"]["count"] == 0
    assert by_code["quick_rebuy_after_loss"]["count"] == 0
    assert by_code["overtrading"]["count"] == 0 and by_code["overtrading"]["months"] == []
    # Months from the first trade to the last, zeros included.
    months = [m["month"] for m in body["monthly"]]
    assert months[0] == "2025-12" and months[-1] == "2026-10" and len(months) == 11
    assert sum(m["total"] for m in body["monthly"]) == 2
    assert body["rule_lag"] == []


def test_patterns_flag_averaging_down_below_the_stop_and_a_quick_rebuy(client):
    # Won prices typed by the user: the stop for coins is -25% of the average cost. The
    # rebuy at 65M sits above the 85M average's stop (63.75M), so only the 70M buy is
    # averaging down.
    assert krw_trade(client, "BTC", "0.01", "100000000", day="2026-09-01").status_code == 201
    assert krw_trade(client, "BTC", "0.01", "70000000", day="2026-09-10").status_code == 201
    assert (
        krw_trade(client, "BTC", "0.01", "60000000", day="2026-09-15", side="sell").status_code
        == 201
    )
    assert krw_trade(client, "BTC", "0.01", "65000000", day="2026-09-20").status_code == 201
    body = client.get("/api/coach/patterns").json()
    by_code = {p["code"]: p for p in body["patterns"]}
    down = by_code["averaging_down_below_cut"]
    assert down["count"] == 1 and down["trades"][0]["date"] == "2026-09-10"
    assert "평균단가보다 30.0% 낮은 가격" in down["trades"][0]["detail"]
    rebuy = by_code["quick_rebuy_after_loss"]
    assert rebuy["count"] == 1 and rebuy["trades"][0]["date"] == "2026-09-20"
    assert rebuy["trades"][0]["value"] == 5  # days after the losing sell
    assert body["trades_considered"] == 4


def test_rule_lag_carries_the_window_start_flag(client, provider):
    """A coin bought at three times its day's Upbit close sits far below its −25% stop ever
    since; the flag says how long and whether the loaded bars were below it from the first
    one (`since_window_start`, N-COACH-6). Not the 20x rule: 3x is a bad trade, not a typo."""
    price = round(close_on(provider, "KRW-BTC", "2026-10-01") * 3)
    assert krw_trade(client, "BTC", "0.01", str(price)).status_code == 201
    body = client.get("/api/coach/patterns").json()
    [lag] = body["rule_lag"]
    assert lag["symbol"] == "BTC-USD" and lag["currency"] == "KRW"
    assert lag["cut_price"] == pytest.approx(price * 0.75)
    assert lag["days"] >= 5 and lag["since"] <= "2026-10-11"
    assert isinstance(lag["since_window_start"], bool)
    # The 3x price is not a mis-priced trade: the actual curve is still computed.
    assert client.get("/api/coach/diagnosis").json()["risk"]["actual"] is not None


# --- monthly review -----------------------------------------------------------------------------


def test_review_of_the_buy_month_counts_the_buys_as_contributions(client):
    seed_mixed(client)
    holdings = client.get("/api/portfolio/holdings").json()
    summary = client.get("/api/portfolio/summary").json()
    res = client.get("/api/coach/review")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["empty"] is False and body["month"] == "2026-10"
    assert body["start"] == "2026-09-30" and body["end"] == DAY
    # Nothing was held before the month: the first buys are deposits, not market gains.
    assert body["start_point"] is None and body["start_value_krw"] == 0
    assert body["end_point"] == DAY
    assert body["contributions_krw"] == pytest.approx(
        sum(h["cost_basis_krw"] for h in holdings), rel=1e-6
    )
    assert body["end_value_krw"] == pytest.approx(summary["market_value_krw"], rel=1e-3)
    assert body["change_krw"] == pytest.approx(body["end_value_krw"] - body["start_value_krw"])
    assert body["market_pnl_krw"] == pytest.approx(body["change_krw"] - body["contributions_krw"])
    assert body["realized_pnl_krw"] == 0 and body["dividends_krw"] == 0
    assert body["trades"] == {"buys": 3, "sells": 0}
    assert [b["symbol"] for b in body["benchmarks"]] == ["SPY", "BTC-USD"]
    for b in body["benchmarks"]:
        assert b["name_ko"] and b["start_value_krw"] == 0
        assert b["excess_krw"] == pytest.approx(body["change_krw"] - b["change_krw"])
    assert body["months_available"] == ["2026-10"]
    assert isinstance(body["violations_now"], int)
    # Sane prices: no 20x trade, flags counted (the month is inside the habit window), and the
    # caveats start with the benchmark note.
    assert body["suspicious_trades"] == 0 and body["flags_counted"] is True
    assert body["caveats"][0] == BENCHMARK_CAVEAT_KO


def test_review_of_a_month_before_the_habit_window_does_not_count_flags(client, provider):
    """N-COACH-2: habit flags exist only for the last year of trades, so a month that starts
    before the window says so instead of showing zero flags as a fact."""
    day = "2025-06-16"
    assert (
        buy(client, "AAPL", 1, round(close_on(provider, "AAPL", day), 2), day=day).status_code
        == 201
    )
    old = client.get("/api/coach/review?month=2025-06").json()
    assert old["flags_counted"] is False and old["flagged_trades"] == []
    assert FLAGS_OUTSIDE_WINDOW_KO in old["caveats"]
    # The window starts 2025-10-16: October 2025 begins before it, November inside it.
    assert client.get("/api/coach/review?month=2025-10").json()["flags_counted"] is False
    recent = client.get("/api/coach/review?month=2025-11").json()
    assert recent["flags_counted"] is True
    assert FLAGS_OUTSIDE_WINDOW_KO not in recent["caveats"]


def test_review_of_a_month_before_the_first_trade_is_all_zero(client):
    seed_mixed(client)
    body = client.get("/api/coach/review?month=2026-08").json()
    assert body["empty"] is False and body["month"] == "2026-08"
    assert body["start"] == "2026-07-31" and body["end"] == "2026-08-31"
    assert body["start_value_krw"] == 0 and body["end_value_krw"] == 0
    assert body["contributions_krw"] == 0 and body["trades"] == {"buys": 0, "sells": 0}
    assert body["months_available"] == ["2026-10"]


def test_review_months_run_from_the_first_trade(client):
    assert buy(client, "AAPL", 1, 100, day="2026-03-15").status_code == 201
    assert buy(client, "AAPL", 1, 100, day="2026-05-02").status_code == 201
    body = client.get("/api/coach/review?month=2026-05").json()
    assert body["trades"] == {"buys": 1, "sells": 0}
    assert body["months_available"] == [
        "2026-10",
        "2026-09",
        "2026-08",
        "2026-07",
        "2026-06",
        "2026-05",
        "2026-04",
        "2026-03",
    ]
    # One share bought in March was worth something on 2026-04-30: the May start value.
    assert body["start_point"] == "2026-04-30" and body["start_value_krw"] > 0


@pytest.mark.parametrize("month", ["2026-13", "abc", "2027-01"])
def test_review_rejects_a_bad_or_future_month(client, month):
    seed_mixed(client)
    assert client.get(f"/api/coach/review?month={month}").status_code == 422


def test_review_without_trades_is_empty(client):
    body = client.get("/api/coach/review").json()
    assert body["empty"] is True and body["months_available"] == ["2026-10"]


# --- before a buy: "사기 전 확인" (D-039) ------------------------------------------------------

STATUS_LABELS = {
    "ok": "기준 안",
    "warn": "기준 가까움",
    "over": "기준 넘음",
    "unknown": "확인 못 함",
}
BANNED_WORDS = ("추천", "사세요", "파세요", "오를", "예상 수익")


def pretrade(client, symbol, amount):
    return client.get("/api/coach/pretrade", params={"symbol": symbol, "amount_krw": amount})


def what_if(client, weights):
    return client.get(
        "/api/coach/what-if",
        params={
            "symbols": ",".join(weights),
            "weights_pct": ",".join(str(v) for v in weights.values()),
        },
    )


def strings_in(value) -> list[str]:
    """Every string anywhere inside a JSON body."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings_in(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings_in(v)]
    return []


def numbers_in(value) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in numbers_in(v)]
    if isinstance(value, list):
        return [n for v in value for n in numbers_in(v)]
    return []


def check_of(body, code, subject=None):
    [item] = [
        c
        for c in body["checks"]
        if c["code"] == code and (subject is None or c["subject"] == subject)
    ]
    return item


def count_calls(provider) -> list[str]:
    """Records every quote the provider is asked for from now on."""
    quoted: list[str] = []
    original = provider.get_quote
    provider.get_quote = lambda symbol: (quoted.append(symbol), original(symbol))[1]
    return quoted


def test_pretrade_for_a_held_stock_without_a_cash_record(client):
    seed_mixed(client)
    d = client.get("/api/coach/diagnosis").json()
    held = {w["symbol"]: w for w in d["weights"]}
    res = pretrade(client, " aapl ", 1_000_000)
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["symbol"] == "AAPL" and body["asset_class"] == "stock"
    assert body["currency"] == "USD" and body["as_of"] == DAY
    assert body["is_new_symbol"] is False and body["holdings_after"] == 3
    assert body["buy_krw"] == 1_000_000 and body["policy_set"] is False
    # Dollars at today's rate, and roughly how many shares the amount is.
    assert body["price_krw"] == pytest.approx(body["price"] * body["usd_krw"])
    assert body["approx_qty"] == pytest.approx(1_000_000 / body["price_krw"])

    # No cash record: the buy counts as new money on top of the invested amount.
    assert body["cash_known"] is False and body["cash_as_of"] is None
    assert body["equity_before_krw"] == pytest.approx(d["equity_krw"])
    assert body["equity_after_krw"] == pytest.approx(d["equity_krw"] + 1_000_000)
    assert body["new_money_krw"] == 1_000_000
    assert body["weight_before_pct"] == pytest.approx(held["AAPL"]["weight_pct"])
    assert body["weight_after_pct"] == pytest.approx(
        (held["AAPL"]["value_krw"] + 1_000_000) / (d["equity_krw"] + 1_000_000) * 100
    )
    assert body["cap_pct"] == held["AAPL"]["cap_pct"] == 20

    # Fixed order; class_drift once per class with a target (no cash row without a record).
    assert [(c["code"], c["subject"]) for c in body["checks"]] == [
        ("position_cap", "AAPL"),
        ("crypto_cap", "crypto"),
        ("class_drift", "stock"),
        ("class_drift", "crypto"),
        ("total_risk", None),
        ("cash", None),
    ]
    for c in body["checks"]:
        assert c["status_label_ko"] == STATUS_LABELS[c["status"]] and c["detail_ko"]

    # Unknown stays unknown: the cash line is not a pass, and the figures are empty.
    cash = check_of(body, "cash")
    assert cash["status"] == "unknown" and cash["status_label_ko"] == STATUS_LABELS["unknown"]
    assert body["cash_before_krw"] is None and body["cash_after_krw"] is None
    assert body["cash_shortfall_krw"] is None
    assert body["counts"]["unknown"] == 1 and sum(body["counts"].values()) == len(body["checks"])
    assert body["status"] != "ok" and body["status_label_ko"] == STATUS_LABELS[body["status"]]
    assert any("현금을 적지 않아" in c for c in body["caveats"])
    assert [c["asset_class"] for c in body["classes"]] == ["stock", "crypto", "cash"]
    assert body["classes"][2]["after_pct"] is None and body["classes"][2]["target_pct"] is None

    # The stop-line figures: the symbol's resolved cut, on the rule check's base. A held
    # symbol's stop line is the rule check's own, moved with the post-buy average cost (V-1):
    # stop = max(avg × (1 − cut), high × (1 − trail)), loss = max(price − stop, 0) × qty.
    cut = client.get("/api/rules/settings").json()["global"]["cut_loss_pct"]
    assert body["cut_loss_pct"] == cut
    rc = next(c for c in client.get("/api/rules/check").json()["checks"] if c["symbol"] == "AAPL")
    p, q, a = rc["price"], rc["quantity"], rc["avg_cost"]
    high = max(rc["levels"]["trailing_high"], p)
    trail = rc["rule"]["trailing_drop_pct"]
    dq = 1_000_000 / (p * body["usd_krw"])
    a2 = (a * q + p * dq) / (q + dq)
    stop = max(a * (1 - cut / 100), high * (1 - trail / 100))
    stop2 = max(a2 * (1 - cut / 100), high * (1 - trail / 100))
    added = (max(p - stop2, 0) * (q + dq) - max(p - stop, 0) * q) * body["usd_krw"]
    assert body["buy_risk_basis"] == "rule_check" and body["below_stop_before"] is False
    assert body["stop_price_before"] == pytest.approx(stop)
    assert body["stop_price_after"] == pytest.approx(stop2)
    assert body["buy_risk_krw"] == pytest.approx(added, rel=1e-6)
    assert body["total_risk_before_pct"] == pytest.approx(d["total_risk_pct_equity"])
    assert body["total_risk_after_pct"] == pytest.approx(
        (d["total_risk_pct_equity"] / 100 * d["invested_krw"] + body["buy_risk_krw"])
        / (d["invested_krw"] + 1_000_000)
        * 100
    )
    assert body["total_risk_cap_pct"] == d["policy"]["max_total_risk_pct"]
    assert body["disclaimer_ko"].startswith("투자 조언이 아닙니다")


def test_pretrade_for_a_stock_not_held_yet(client, provider):
    seed_mixed(client)
    body = pretrade(client, "TSLA", 500_000).json()
    assert body["symbol"] == "TSLA" and body["currency"] == "USD"
    assert body["is_new_symbol"] is True and body["holdings_after"] == 4
    assert body["weight_before_pct"] == 0 and body["weight_after_pct"] > 0
    assert body["price"] == pytest.approx(provider.get_quote("TSLA").price)
    assert body["price_krw"] == pytest.approx(body["price"] * body["usd_krw"])
    assert any("지금 갖고 있지 않은 종목" in c and "4종목" in c for c in body["caveats"])
    # A first buy: buy × cut%, and beside the stop line, that its recent high still counts.
    assert body["buy_risk_basis"] == "new_lot"
    assert body["buy_risk_krw"] == pytest.approx(500_000 * body["cut_loss_pct"] / 100)
    rule = client.get("/api/rules/settings").json()["global"]
    note = coach_engine.pretrade_new_symbol_trail_ko(
        rule["trailing_lookback_days"], f"{rule['trailing_drop_pct']:g}", "stock"
    )
    assert body["line_notes_ko"]["total_risk"] == [note]


def test_pretrade_shows_the_past_prices_of_the_symbol_in_won(client, provider):
    seed_mixed(client)
    facts = pretrade(client, "TSLA", 500_000).json()["price_facts"]
    assert facts["usable"] is True and facts["reason_ko"] is None
    assert facts["change_rows"] == coach_engine.CHASING_LOOKBACK
    # By hand: the dollar closes up to the last final one, times that day's USD/KRW (the last
    # rate on or before it), through the same engine function.
    as_of = date.fromisoformat(facts["as_of"])
    start = TODAY - timedelta(days=CoachService.PRICE_FACTS_FETCH_DAYS)
    fx = {b.date: b.close for b in provider.get_history("KRW=X", start - timedelta(days=10), as_of)}
    rows = []
    fx_days = sorted(fx)
    bars = provider.get_history("TSLA", start, as_of)
    for b in bars:
        before = [d for d in fx_days if d <= b.date]
        if before:
            rows.append((b.date, b.close * fx[before[-1]]))
    # The change, the chasing flag and the high: the dollar adjusted closes the habit check
    # reads (`chasing_buys`), so "N% 올랐어요" is the dollar chart's move, not the rate's.
    dollars = [(b.date, b.adj_close) for b in bars]
    expected = coach_engine.price_facts(
        rows, 500_000, today=TODAY, closes_trade=dollars, fx_converted=True
    )
    assert facts["sentences_ko"] == list(expected.sentences_ko)
    assert facts["caveats_ko"] == list(expected.caveats_ko)
    assert facts["chasing"] is expected.chasing
    assert 3 <= len(facts["sentences_ko"]) <= 4
    assert coach_engine.PRICE_FACTS_BASIS_KO in facts["caveats_ko"]
    assert coach_engine.PRICE_FACTS_CAVEAT_KO in facts["caveats_ko"]
    move = (dollars[-1][1] / dollars[-1 - coach_engine.CHASING_LOOKBACK][1] - 1) * 100
    assert facts["sentences_ko"][0] == coach_engine.change_sentence_ko(
        move, coach_engine.CHASING_LOOKBACK
    )
    assert facts["sentences_ko"][0].startswith(f"최근 {coach_engine.CHASING_LOOKBACK}거래일")


def test_pretrade_past_prices_of_a_won_coin_are_upbit_closes(client, provider):
    seed_mixed(client)
    facts = pretrade(client, "BTC-USD", 100_000).json()["price_facts"]
    as_of = date.fromisoformat(facts["as_of"])
    start = TODAY - timedelta(days=CoachService.PRICE_FACTS_FETCH_DAYS)
    rows = [(b.date, b.close) for b in provider.get_history("KRW-BTC", start, as_of)]
    # A won coin is traded in won: the habit check's series and the won series are one.
    expected = coach_engine.price_facts(
        rows, 100_000, today=TODAY, closes_trade=rows, fx_converted=False, day_unit="일"
    )
    assert facts["usable"] is True
    assert facts["sentences_ko"] == list(expected.sentences_ko)
    assert facts["caveats_ko"] == list(expected.caveats_ko)
    # A coin trades every day: "최근 20일", never "거래일".
    n = coach_engine.CHASING_LOOKBACK
    assert facts["sentences_ko"][0].startswith(f"최근 {n}일 동안")
    assert not any("거래일" in s for s in facts["sentences_ko"])
    # No rate went into a won coin's figures, so no sentence says one did.
    assert coach_engine.PRICE_FACTS_BASIS_KO not in facts["caveats_ko"]
    assert not any("환율" in c for c in facts["caveats_ko"])


def test_pretrade_without_past_prices_still_answers_and_says_why(client, monkeypatch):
    seed_mixed(client)
    real = CoachService._bars

    def no_goog(self, qsym, start, *, adjusted=True):
        if qsym == "TSLA":
            return None, "시세를 찾지 못했어요"
        return real(self, qsym, start, adjusted=adjusted)

    monkeypatch.setattr(CoachService, "_bars", no_goog)
    res = pretrade(client, "TSLA", 500_000)
    assert res.status_code == 200
    facts = res.json()["price_facts"]
    assert facts["usable"] is False and facts["sentences_ko"] == []
    assert facts["reason_ko"] == "지난 가격을 불러오지 못했어요: 시세를 찾지 못했어요"
    # Nothing else is computed from another symbol in its place.
    assert res.json()["symbol"] == "TSLA"


def test_pretrade_without_a_stop_line_for_a_held_symbol_shows_no_figure(client, monkeypatch):
    seed_mixed(client)
    # The rule check could not judge AAPL (e.g. a zero average cost): no stop line to move.
    real = RuleService.check_all

    def skip_aapl(self):
        out = real(self)
        out["skipped"] = [*out["skipped"], {"symbol": "AAPL", "reason": "test"}]
        out["checks"] = [c for c in out["checks"] if c["symbol"] != "AAPL"]
        return out

    monkeypatch.setattr(RuleService, "check_all", skip_aapl)
    body = pretrade(client, "AAPL", 1_000_000).json()
    assert body["buy_risk_basis"] == "no_stop_basis"
    assert body["buy_risk_krw"] is None and body["total_risk_after_pct"] is None
    assert check_of(body, "total_risk")["status"] == "unknown"
    assert any("AAPL" in n for n in body["line_notes_ko"]["total_risk"])


def test_pretrade_for_a_coin_not_held_yet_is_priced_on_upbit_in_won(client, provider):
    assert buy(client, "AAPL", 10, 100).status_code == 201
    body = pretrade(client, "eth", 300_000).json()
    assert body["symbol"] == "ETH-USD" and body["asset_class"] == "crypto"
    assert body["currency"] == "KRW" and body["is_new_symbol"] is True
    upbit = provider.get_quote("KRW-ETH").price
    assert body["price"] == pytest.approx(upbit) and body["price_krw"] == pytest.approx(upbit)
    assert body["approx_qty"] == pytest.approx(300_000 / upbit)
    assert body["crypto_before_pct"] == 0 and body["crypto_after_pct"] > 0
    assert body["crypto_room_after_krw"] == pytest.approx(body["crypto_room_krw"] - 300_000)
    # Coins have their own, wider stop in the rule settings.
    rules = client.get("/api/rules/settings").json()
    assert body["cut_loss_pct"] == rules["crypto"]["cut_loss_pct"]
    assert body["cut_loss_pct"] != rules["global"]["cut_loss_pct"]
    assert check_of(body, "crypto_cap")["value"] == pytest.approx(body["crypto_after_pct"])


def test_pretrade_keeps_the_currency_of_a_coin_already_held(client, provider):
    # Held in won on Upbit, typed as the Upbit market name.
    seed_mixed(client)
    won = pretrade(client, "KRW-BTC", 100_000).json()
    assert won["symbol"] == "BTC-USD" and won["currency"] == "KRW"
    assert won["is_new_symbol"] is False
    assert won["price_krw"] == pytest.approx(provider.get_quote("KRW-BTC").price)


def test_pretrade_of_a_coin_held_in_dollars_stays_in_dollars(client, provider):
    assert buy(client, "btc", 0.01, 60000, asset_type="crypto").status_code == 201
    body = pretrade(client, "BTC", 100_000).json()
    assert body["symbol"] == "BTC-USD" and body["currency"] == "USD"
    assert body["price"] == pytest.approx(provider.get_quote("BTC-USD").price)
    assert body["price_krw"] == pytest.approx(body["price"] * body["usd_krw"])


def test_pretrade_with_recorded_cash_pays_from_it_and_leaves_equity_unchanged(client):
    seed_mixed(client)
    put_policy(
        client,
        cash={"krw": "100000000", "usd": "0", "as_of": DAY},
        target_stock_pct="50",
        target_crypto_pct="20",
        target_cash_pct="30",
    )
    body = pretrade(client, "TSLA", 1_000_000).json()
    assert body["cash_known"] is True and body["cash_as_of"] == DAY and body["policy_set"] is True
    assert body["equity_after_krw"] == pytest.approx(body["equity_before_krw"])
    assert body["new_money_krw"] == 0 and body["cash_shortfall_krw"] == 0
    assert body["cash_before_krw"] == 100_000_000 and body["cash_after_krw"] == 99_000_000
    cash = check_of(body, "cash")
    assert cash["status"] == "ok" and cash["value"] == 1_000_000 and cash["limit"] == 100_000_000
    # With a cash record the cash class has a target too.
    assert [c["subject"] for c in body["checks"] if c["code"] == "class_drift"] == [
        "stock",
        "crypto",
        "cash",
    ]
    assert body["counts"]["unknown"] == 0
    # A small buy of a new symbol against a large equity: inside the cap, with room left.
    cap = check_of(body, "position_cap", "TSLA")
    assert cap["status"] == "ok" and cap["value"] == pytest.approx(body["weight_after_pct"])
    assert body["room_after_krw"] == pytest.approx(body["room_krw"] - 1_000_000) and (
        body["room_after_krw"] > 0
    )


def test_pretrade_larger_than_the_cash_is_outside_the_policy_and_names_the_shortfall(client):
    seed_mixed(client)
    put_policy(client, cash={"krw": "500000", "usd": "0", "as_of": DAY})
    body = pretrade(client, "MSFT", 2_000_000).json()
    cash = check_of(body, "cash")
    assert cash["status"] == "over" and cash["status_label_ko"] == STATUS_LABELS["over"]
    assert body["cash_shortfall_krw"] == 1_500_000 and body["new_money_krw"] == 1_500_000
    assert body["cash_after_krw"] == 0
    assert body["equity_after_krw"] == pytest.approx(body["equity_before_krw"] + 1_500_000)
    assert body["status"] == "over" and body["counts"]["over"] >= 1
    assert any("1,500,000원" in c for c in body["caveats"])


def test_pretrade_notes_a_cash_record_older_than_thirty_days(client):
    seed_mixed(client)
    old = (TODAY - timedelta(days=45)).isoformat()
    put_policy(client, cash={"krw": "5000000", "usd": "0", "as_of": old})
    body = pretrade(client, "MSFT", 100_000).json()
    assert body["cash_stale"] is True and body["cash_as_of"] == old
    assert "45일" in body["caveats"][0]
    # Also handed out by the cash line's code, so the screen prints it beside that line.
    assert body["line_notes_ko"] == {"cash": [body["caveats"][0]]}


def test_pretrade_over_the_symbol_cap_is_outside_the_policy(client):
    assert buy(client, "AAPL", 1, 100).status_code == 201
    # Stocks only on the default 80/20: the empty coin share is left out (lead decision
    # 2026-12-04), so the room of a first MSFT buy is given and its class line reads 100%.
    default = pretrade(client, "MSFT", 50_000_000).json()
    assert default["room_withheld"] is None and default["room_krw"] is not None
    assert [c["subject"] for c in default["checks"] if c["code"] == "class_drift"] == ["stock"]
    assert check_of(default, "class_drift", "stock")["limit"] == pytest.approx(100)
    # The same against a stock-only standard.
    put_policy(client, target_stock_pct="100", target_crypto_pct="0", target_cash_pct="0")
    body = pretrade(client, "MSFT", 50_000_000).json()
    assert body["room_withheld"] is None and body["room_withheld_ko"] is None
    cap = check_of(body, "position_cap", "MSFT")
    assert cap["status"] == "over" and cap["limit"] == 20 and cap["value"] > 20
    # The words are about the largest buy that fits, not about won above the cap afterwards.
    assert body["room_after_krw"] < 0 and "최대 비중 안에서 살 수 있는 금액" in cap["detail_ko"]
    assert body["status"] == "over" and body["status_label_ko"] == STATUS_LABELS["over"]
    assert body["counts"]["over"] >= 1


def test_pretrade_with_an_empty_ledger_still_answers(client):
    body = pretrade(client, "AAPL", 1_000_000)
    assert body.status_code == 200, body.text
    body = body.json()
    assert body["is_new_symbol"] is True and body["holdings_after"] == 1
    assert body["equity_before_krw"] == 0 and body["equity_after_krw"] == 1_000_000
    assert body["weight_after_pct"] == pytest.approx(100)
    # Nothing held: no stop-loss to add up, so the figure before is 0, not unknown.
    assert body["total_risk_before_pct"] == 0
    assert body["total_risk_after_pct"] == pytest.approx(body["cut_loss_pct"])


@pytest.mark.parametrize("amount", ["0", "-1", "abc", "nan", "inf", "1e12", ""])
def test_pretrade_rejects_a_bad_amount_before_any_price_is_asked_for(client, provider, amount):
    quoted = count_calls(provider)
    res = pretrade(client, "AAPL", amount)
    assert res.status_code == 422, res.text
    assert quoted == [] and provider.history_calls == []


def test_pretrade_without_an_amount_or_a_symbol_is_a_422(client):
    assert client.get("/api/coach/pretrade", params={"symbol": "AAPL"}).status_code == 422
    assert client.get("/api/coach/pretrade", params={"amount_krw": 1000}).status_code == 422


@pytest.mark.parametrize("symbol", ["!!", "DOGE-USD", "KRW-DOGE", "A B", "KRW=X", "^GSPC"])
def test_pretrade_rejects_a_ticker_it_cannot_take_without_asking_the_provider(
    client, provider, symbol
):
    quoted = count_calls(provider)
    res = pretrade(client, symbol, 100_000)
    assert res.status_code == 422, res.text
    assert res.json()["code"] == "invalid_symbol" and "티커" in res.json()["detail"]
    assert quoted == [] and provider.history_calls == []


def test_pretrade_of_a_ticker_the_provider_does_not_know_is_a_404(client):
    seed_mixed(client)
    res = pretrade(client, "ZZZZ", 100_000)
    assert res.status_code == 404
    assert res.json()["code"] == "unknown_symbol" and "ZZZZ" in res.json()["detail"]


def test_pretrade_stores_nothing(client, db):
    seed_mixed(client)
    before = client.get("/api/transactions").json()
    assert pretrade(client, "TSLA", 1_000_000).status_code == 200
    assert client.get("/api/transactions").json() == before
    assert db.get(PolicySettingsRow, 1) is None
    assert {h["symbol"] for h in client.get("/api/portfolio/holdings").json()} == {
        "AAPL",
        "MSFT",
        "BTC-USD",
    }


# "This buy takes it outside" and "it was outside already" are told apart: the screen leads
# with the first and lists the second quietly.


def test_pretrade_says_what_the_buy_did_on_every_line(client):
    seed_mixed(client)
    body = pretrade(client, "AAPL", 1_000_000).json()
    for c in body["checks"]:
        assert c["status_before"] in STATUS_LABELS
        assert c["effect"] in PRETRADE_EFFECT_LABELS_KO
        # The words name the line's own figure (V-4), from the engine's one function.
        assert c["effect_label_ko"] == coach_engine.pretrade_effect_label_ko(c["code"], c["effect"])
        assert isinstance(c["already_outside"], bool)
    # A line that could not be compared says so in all three fields, and is never "outside".
    cash = check_of(body, "cash")
    assert (cash["status"], cash["status_before"], cash["effect"]) == ("unknown",) * 3
    assert cash["already_outside"] is False
    # More money into a held stock raises its weight.
    assert check_of(body, "position_cap", "AAPL")["effect"] == "worse"
    assert body["status_from_buy"] in STATUS_LABELS
    assert body["status_from_buy_label_ko"] == STATUS_LABELS[body["status_from_buy"]]
    # The flags are the lines the engine counted.
    assert body["already_outside"] == sum(c["already_outside"] for c in body["checks"])


def test_pretrade_keeps_lines_that_were_outside_already_apart_from_what_the_buy_does(client):
    # One stock only: far above its 20% cap before any buy. No coin is held, so the coin
    # target is left out and the stock class reads 100% against 100% (lead decision
    # 2026-12-04): the cap line is the one outside already.
    assert buy(client, "AAPL", 10, 100).status_code == 201
    body = pretrade(client, "AAPL", 1_000).json()
    outside = [c for c in body["checks"] if c["already_outside"]]
    assert {(c["code"], c["subject"]) for c in outside} >= {("position_cap", "AAPL")}
    assert check_of(body, "class_drift", "stock")["status"] == "ok"
    assert not [
        c for c in body["checks"] if c["code"] == "class_drift" and c["subject"] == "crypto"
    ]
    assert body["already_outside"] == len(outside)
    for c in outside:
        assert c["status_before"] == "over" and c["effect"] != "worse"
        assert c["status"] in ("warn", "over")
        assert "사기 전부터 기준 밖" in c["detail_ko"]
    # The overall worst is "outside" for any amount; what this buy itself does is not.
    assert body["status"] == "over"
    cap = check_of(body, "position_cap", "AAPL")
    assert cap["value"] == pytest.approx(100) and cap["effect"] == "same"
    worsened = [
        c for c in body["checks"] if c["effect"] == "worse" and c["status"] in ("warn", "over")
    ]
    if not worsened:
        assert body["status_from_buy"] == "ok"


def test_pretrade_names_the_line_this_buy_puts_outside(client):
    assert buy(client, "AAPL", 1, 100).status_code == 201
    body = pretrade(client, "MSFT", 50_000_000).json()
    cap = check_of(body, "position_cap", "MSFT")
    assert (cap["status_before"], cap["status"], cap["effect"]) == ("ok", "over", "worse")
    assert cap["already_outside"] is False and "이 매수로 기준을 넘어요" in cap["detail_ko"]
    assert (
        body["status_from_buy"] == "over"
        and body["status_from_buy_label_ko"] == STATUS_LABELS["over"]
    )
    assert body["already_outside"] == sum(c["already_outside"] for c in body["checks"])


def item(code, status_before, status, effect) -> PretradeItem:
    return PretradeItem(code, status, "", "", 1.0, 1.0, None, status_before, effect)


@pytest.mark.parametrize(
    ("code", "status_before", "status", "effect", "expected"),
    [
        # A cap or the stop-line total: outside means "over", before and after.
        ("position_cap", "over", "over", "same", True),
        ("position_cap", "over", "over", "better", True),
        ("position_cap", "over", "over", "worse", False),
        ("position_cap", "over", "warn", "better", False),
        ("position_cap", "warn", "over", "worse", False),
        ("total_risk", "over", "over", "same", True),
        ("total_risk", "ok", "ok", "same", False),
        # A class: outside its band after the buy is always "over", nearer the target or not
        # (nearer is `effect` "better").
        ("class_drift", "over", "over", "better", True),
        ("class_drift", "over", "warn", "better", False),
        ("class_drift", "over", "over", "same", True),
        ("class_drift", "over", "over", "worse", False),
        ("class_drift", "over", "ok", "better", False),
        ("class_drift", "ok", "over", "worse", False),
        # Cash is never "outside already": a shortfall is this buy's doing.
        ("cash", "ok", "over", "worse", False),
        ("cash", "unknown", "unknown", "unknown", False),
    ],
)
def test_the_line_flag_follows_the_engines_definition(
    code, status_before, status, effect, expected
):
    assert CoachService._already_outside(item(code, status_before, status, effect)) is expected


def test_pretrade_refuses_to_answer_when_the_flags_and_the_count_disagree(client, monkeypatch):
    from app.services import coach as coach_service

    seed_mixed(client)
    real = coach_service.engine.pretrade_check

    def off_by_one(*args, **kwargs):
        result = real(*args, **kwargs)
        return replace(result, already_outside=result.already_outside + 1)

    monkeypatch.setattr(coach_service.engine, "pretrade_check", off_by_one)
    res = pretrade(client, "AAPL", 1_000_000)
    assert res.status_code == 422 and res.json()["code"] == "invalid_pretrade"
    assert "이미 기준 밖인 항목 수" in res.json()["detail"]


# --- which holding makes the swing (D-039) -----------------------------------------------------


def test_contributions_add_up_to_100_and_agree_with_the_window(client):
    seed_mixed(client)
    d = client.get("/api/coach/diagnosis").json()
    weights = {w["symbol"]: w["weight_pct"] for w in d["weights"]}
    for w in d["risk"]["windows"]:
        c = w["contributions"]
        assert c["usable"] is True and c["reason"] is None and c["excluded"] == []
        # Same rows and the same volatility as the window on screen.
        assert (c["rows"], c["start"], c["end"]) == (w["rows"], w["start"], w["end"])
        assert c["annual_vol_pct"] == pytest.approx(w["annual_vol_pct"])
        assert c["coverage_pct"] == pytest.approx(100)
        items = c["items"]
        assert {i["symbol"] for i in items} == set(w["included"]) == set(weights)
        assert sum(i["contribution_pct"] for i in items) == pytest.approx(100)
        assert sum(i["vol_contribution_pct"] for i in items) == pytest.approx(w["annual_vol_pct"])
        shares = [i["contribution_pct"] for i in items]
        assert shares == sorted(shares, reverse=True)  # largest share first
        for i in items:
            assert i["weight_pct"] == pytest.approx(weights[i["symbol"]])
            # No cash record: the base is the invested amount, so both weights agree.
            assert i["invested_weight_pct"] == pytest.approx(i["weight_pct"])
            assert i["standalone_vol_pct"] > 0


def test_contributions_with_a_cash_record_still_split_the_whole_swing(client):
    seed_mixed(client)
    put_policy(
        client,
        cash={"krw": "100000000", "usd": "0", "as_of": DAY},
        target_stock_pct="50",
        target_crypto_pct="20",
        target_cash_pct="30",
    )
    d = client.get("/api/coach/diagnosis").json()
    for w in d["risk"]["windows"]:
        items = w["contributions"]["items"]
        assert sum(i["contribution_pct"] for i in items) == pytest.approx(100)
        # Weights are of equity (cash included), so they stop short of 100; the weight
        # beside the share is among the holdings and does add up.
        assert sum(i["weight_pct"] for i in items) < 99
        assert sum(i["invested_weight_pct"] for i in items) == pytest.approx(100)
        assert w["contributions"]["annual_vol_pct"] == pytest.approx(w["annual_vol_pct"])


def test_contributions_without_holdings_are_absent(client):
    assert client.get("/api/coach/diagnosis").json()["risk"]["windows"] == []


def _frame(columns: dict[str, list[float]], days: int) -> pd.DataFrame:
    index = pd.bdate_range(end=pd.Timestamp(TODAY), periods=days)
    return pd.DataFrame(columns, index=index)


def test_a_symbol_with_a_short_history_is_excluded_and_gets_no_share():
    days = 250
    rng = np.random.default_rng(7)
    short = [np.nan] * (days - 10) + list(rng.normal(0, 0.01, 10))
    frame = _frame(
        {
            "AAA": list(rng.normal(0, 0.01, days)),
            "BBB": list(rng.normal(0, 0.02, days)),
            "CCC": short,
        },
        days,
    )
    out = CoachService._contributions(frame, "1y", {"AAA": 45, "BBB": 45, "CCC": 10}, 252, "stock")
    assert out["usable"] is True
    assert [e["symbol"] for e in out["excluded"]] == ["CCC"] and out["excluded"][0]["bars"] == 10
    assert {i["symbol"] for i in out["items"]} == {"AAA", "BBB"}
    assert sum(i["contribution_pct"] for i in out["items"]) == pytest.approx(100)
    assert out["coverage_pct"] == pytest.approx(90)
    # The more volatile of two equal weights carries the larger share and comes first.
    assert out["items"][0]["symbol"] == "BBB"


def test_contributions_say_why_when_nothing_can_be_computed():
    none = CoachService._contributions(None, "1y", {"AAA": 100}, 252, "stock")
    assert none["usable"] is False and none["items"] == [] and "과거 수익률" in none["reason"]
    assert none["excluded"] == [{"symbol": "AAA", "bars": 0}]
    # A flat window has no swing to split: not usable, and no NaN anywhere.
    still = _frame({"AAA": [0.0] * 200, "BBB": [0.0] * 200}, 200)
    flat = CoachService._contributions(still, "1y", {"AAA": 50, "BBB": 50}, 252, "stock")
    assert flat["usable"] is False and flat["reason"]
    assert all(math.isfinite(x) for x in numbers_in(flat))


def test_a_window_with_a_figure_that_is_not_a_number_is_not_usable():
    """NaN and infinity never reach JSON: the service turns such a window into "not usable"
    with the reason, whatever the engine returned."""
    window = RiskWindow(
        name="1y",
        grid="stock",
        periods_per_year=252,
        rows=200,
        start=TODAY - timedelta(days=300),
        end=TODAY,
        annual_vol_pct=math.nan,
        swing_1sigma_krw=math.nan,
        max_drawdown_pct=0.0,
        drawdown_peak=None,
        drawdown_trough=None,
        coverage_pct=100.0,
        included=("AAA",),
        excluded=(),
        method="single",
        usable=True,
        reason=None,
    )
    safe = CoachService._finite_window(window)
    assert safe.usable is False and "숫자" in safe.reason
    assert safe.annual_vol_pct == 0 and safe.swing_1sigma_krw == 0
    # A finite window is returned untouched.
    fine = replace(window, annual_vol_pct=12.0, swing_1sigma_krw=1_000.0)
    assert CoachService._finite_window(fine) is fine


def test_constant_bars_never_put_a_nan_in_the_diagnosis(client, provider):
    """Every symbol's history flattened to one price: no swing at all. The response is still
    valid JSON with finite numbers, and the windows say they cannot be used."""
    seed_mixed(client)
    original = provider.get_history

    def flat(symbol, start, end):
        return [replace(b, close=100.0, adj_close=100.0) for b in original(symbol, start, end)]

    provider.get_history = flat
    res = client.get("/api/coach/diagnosis")
    assert res.status_code == 200, res.text
    body = res.json()
    assert all(math.isfinite(x) for x in numbers_in(body))
    for w in body["risk"]["windows"]:
        assert w["contributions"]["usable"] is False and w["contributions"]["reason"]
        assert w["annual_vol_pct"] == 0


# --- what-if weights: "비중을 바꿔 보면" (D-039) -----------------------------------------------

SIDE_KEYS = {
    "annual_vol_pct",
    "swing_1sigma_krw",
    "max_drawdown_pct",
    "drawdown_peak",
    "drawdown_trough",
    "peak_at_window_start",
    "rows",
    "start",
    "end",
    "coverage_pct",
    "excluded",
    "usable",
    "reason",
}


def test_what_if_with_todays_weights_repeats_the_diagnosis(client):
    seed_mixed(client)
    d = client.get("/api/coach/diagnosis").json()
    today = {w["symbol"]: w["weight_pct"] for w in d["weights"]}
    res = what_if(client, today)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["as_of"] == DAY and body["cash_known"] is False
    assert body["equity_krw"] == pytest.approx(d["equity_krw"])
    assert body["invested_pct"] == pytest.approx(100) and body["cash_pct"] == pytest.approx(0)
    assert body["current_cash_pct"] == pytest.approx(0)
    for w in body["weights"]:
        assert w["current_pct"] == pytest.approx(today[w["symbol"]])
        assert w["what_if_pct"] == pytest.approx(w["current_pct"])
    diagnosis = {w["name"]: w for w in d["risk"]["windows"]}
    assert [w["name"] for w in body["windows"]] == ["1y", "3y"]
    for w in body["windows"]:
        # Only how much the mix moved: no return, profit or value figure in either side.
        assert set(w["current"]) == set(w["what_if"]) == SIDE_KEYS
        for side in (w["current"], w["what_if"]):
            assert side["usable"] is True
            for key in ("annual_vol_pct", "swing_1sigma_krw", "max_drawdown_pct"):
                assert side[key] == pytest.approx(diagnosis[w["name"]][key])
            assert side["drawdown_trough"] == diagnosis[w["name"]]["drawdown_trough"]
    assert PAST_CAVEAT_KO in body["caveats"]
    assert any("현금" in c for c in body["caveats"])
    assert body["disclaimer_ko"].startswith("투자 조언이 아닙니다")


def test_what_if_moving_half_of_everything_to_cash_halves_the_swing(client):
    seed_mixed(client)
    d = client.get("/api/coach/diagnosis").json()
    half = {w["symbol"]: w["weight_pct"] / 2 for w in d["weights"]}
    body = what_if(client, half).json()
    assert body["invested_pct"] == pytest.approx(50) and body["cash_pct"] == pytest.approx(50)
    for w in body["windows"]:
        assert w["what_if"]["annual_vol_pct"] == pytest.approx(w["current"]["annual_vol_pct"] / 2)
        assert w["what_if"]["swing_1sigma_krw"] == pytest.approx(
            w["current"]["swing_1sigma_krw"] / 2
        )
        assert w["what_if"]["max_drawdown_pct"] < w["current"]["max_drawdown_pct"]


def test_what_if_counts_a_holding_left_out_as_zero(client):
    seed_mixed(client)
    body = what_if(client, {"aapl": 40}).json()
    weights = {w["symbol"]: w["what_if_pct"] for w in body["weights"]}
    assert weights == {"AAPL": 40, "MSFT": 0, "BTC-USD": 0}
    assert body["invested_pct"] == pytest.approx(40) and body["cash_pct"] == pytest.approx(60)
    assert all(w["what_if"]["usable"] for w in body["windows"])


def test_what_if_uses_the_cash_record_as_the_base(client):
    seed_mixed(client)
    put_policy(
        client,
        cash={"krw": "100000000", "usd": "0", "as_of": DAY},
        target_stock_pct="50",
        target_crypto_pct="20",
        target_cash_pct="30",
    )
    d = client.get("/api/coach/diagnosis").json()
    today = {w["symbol"]: w["weight_pct"] for w in d["weights"]}
    body = what_if(client, today).json()
    assert body["cash_known"] is True and body["equity_krw"] == pytest.approx(d["equity_krw"])
    assert body["current_cash_pct"] == pytest.approx(d["exposure"]["cash_pct"])
    assert body["cash_pct"] == pytest.approx(body["current_cash_pct"])
    diagnosis = {w["name"]: w for w in d["risk"]["windows"]}
    for w in body["windows"]:
        assert w["current"]["swing_1sigma_krw"] == pytest.approx(
            diagnosis[w["name"]]["swing_1sigma_krw"]
        )


def test_what_if_rejects_weights_above_100_before_pricing_anything(client, provider):
    seed_mixed(client)
    quoted = count_calls(provider)
    res = what_if(client, {"AAPL": 70, "MSFT": 40})
    assert res.status_code == 422
    assert "100%를 넘어요" in res.json()["detail"] and "110" in res.json()["detail"]
    assert res.json()["code"] == "invalid_what_if" and quoted == []


def test_what_if_over_100_by_a_hair_prints_the_sum_as_the_engine_does(client):
    # Just past the float tolerance: `:g` would print "100" and read as a contradiction.
    seed_mixed(client)
    res = what_if(client, {"AAPL": 50.000001, "MSFT": 50.000001})
    assert res.status_code == 422
    assert "합 100.000002%" in res.json()["detail"]


def test_what_if_rejects_a_symbol_that_is_not_held(client):
    seed_mixed(client)
    res = what_if(client, {"AAPL": 30, "TSLA": 20})
    assert res.status_code == 422
    assert "보유하지 않은 종목" in res.json()["detail"] and "TSLA" in res.json()["detail"]


@pytest.mark.parametrize(
    ("symbols", "weights"),
    [
        ("AAPL,MSFT", "30"),  # one weight short
        ("AAPL", "30,20"),
        ("AAPL", "abc"),
        ("AAPL", "-5"),
        ("AAPL", "nan"),
        ("AAPL", "inf"),
        ("AAPL,aapl", "10,10"),  # the same symbol twice
        ("AAPL,MSFT", "0,0"),  # nothing invested at all
        ("!!", "10"),
        (",", "10"),
    ],
)
def test_what_if_rejects_malformed_input(client, symbols, weights):
    seed_mixed(client)
    res = client.get("/api/coach/what-if", params={"symbols": symbols, "weights_pct": weights})
    assert res.status_code == 422, res.text


def test_what_if_without_holdings_is_a_422_in_korean(client):
    res = what_if(client, {"AAPL": 50})
    assert res.status_code == 422 and "보유 종목이 없어" in res.json()["detail"]


def test_what_if_needs_both_parameters(client):
    assert client.get("/api/coach/what-if", params={"symbols": "AAPL"}).status_code == 422
    assert client.get("/api/coach/what-if", params={"weights_pct": "10"}).status_code == 422


def test_no_advice_words_in_the_three_new_responses(client):
    """D-039 §5: the before-buy check, the swing shares and the what-if never say what to
    buy or which way a price will go; every Korean string in them is scanned."""
    seed_mixed(client)
    bodies = [
        pretrade(client, "AAPL", 1_000_000).json(),
        pretrade(client, "TSLA", 50_000_000).json(),
        pretrade(client, "eth", 300_000).json(),
        what_if(client, {"AAPL": 30, "MSFT": 20}).json(),
        client.get("/api/coach/diagnosis").json()["risk"]["windows"],
        what_if(client, {"AAPL": 70, "MSFT": 40}).json(),
        what_if(client, {"AAPL": 30, "TSLA": 20}).json(),
        pretrade(client, "ZZZZ", 100_000).json(),
        pretrade(client, "!!", 100_000).json(),
    ]
    put_policy(client, cash={"krw": "500000", "usd": "0", "as_of": DAY})
    bodies += [
        pretrade(client, "MSFT", 2_000_000).json(),
        what_if(client, {"BTC": 10}).json(),
    ]
    texts = [s for body in bodies for s in strings_in(body)]
    assert len(texts) > 60
    for text in texts:
        for word in BANNED_WORDS:
            assert word not in text, text


def test_patterns_say_how_many_imported_holdings_were_left_out(client):
    """ISSUE-076: imported holdings (a picture of one day) are left out of the habit checks,
    and the answer says how many, as the learning page does. The old "업로드일" caveat is gone:
    an import's date is the one picked in "대략 언제 샀어요?"."""
    res = client.post(
        "/api/imports/commit",
        json={
            "trade_date": "2026-09-01",
            "date_estimated": False,
            "rows": [
                {"asset_type": "stock", "symbol": "AAA", "quantity": "2", "price": "100"},
                {"asset_type": "stock", "symbol": "BBB", "quantity": "1", "price": "50"},
            ],
        },
    )
    assert res.status_code == 200, res.text
    assert buy(client, "CCC", 1, 80, day="2026-09-15").status_code == 201
    body = client.get("/api/coach/patterns").json()
    assert body["empty"] is False and body["trades_considered"] == 3
    assert coach_engine.imported_note_ko(2) in body["caveats"]
    assert not any("업로드일" in c for c in body["caveats"])
    # Nothing typed by hand is counted as imported.
    assert coach_engine.imported_note_ko(3) not in body["caveats"]


def test_patterns_without_imports_carry_no_imported_caveat(client):
    assert buy(client, "AAA", 1, 100, day="2026-09-15").status_code == 201
    body = client.get("/api/coach/patterns").json()
    assert not any("가져오기로 넣은 보유" in c for c in body["caveats"])
    assert not any("업로드일" in c for c in body["caveats"])


def test_rule_lag_counts_a_coin_in_days_and_a_stock_in_trading_days(client, provider):
    """ISSUE-075: a coin trades every day, so its time under the stop reads "N일째"; a stock's
    reads "N거래일째". The unit rides on each flag (`day_unit_ko`)."""
    coin_price = round(close_on(provider, "KRW-BTC", "2026-10-01") * 3)
    assert krw_trade(client, "BTC", "0.01", str(coin_price)).status_code == 201
    stock_price = round(close_on(provider, "AAA", "2026-10-01") * 3, 2)
    assert buy(client, "AAA", 1, stock_price).status_code == 201
    body = client.get("/api/coach/patterns").json()
    units = {lag["symbol"]: lag["day_unit_ko"] for lag in body["rule_lag"]}
    assert units == {"BTC-USD": "일", "AAA": "거래일"}


def test_pretrade_first_buy_note_counts_a_coin_in_days(client):
    """ISSUE-075: the first-buy note beside the stop line says the recent high is over the
    last N "일" for a coin (it trades every day) and N "거래일" for a stock."""
    assert buy(client, "AAA", 1, 100).status_code == 201
    days = client.get("/api/rules/settings").json()["global"]["trailing_lookback_days"]
    coin = pretrade(client, "ETH", 300_000).json()
    [coin_note] = coin["line_notes_ko"]["total_risk"]
    assert f"최근 {days}일 고점" in coin_note and "거래일" not in coin_note
    stock = pretrade(client, "BBB", 300_000).json()
    [stock_note] = stock["line_notes_ko"]["total_risk"]
    assert f"최근 {days}거래일 고점" in stock_note


# --- refusals as one plain Korean sentence (ISSUE-090) ----------------------------------------

POLICY_FIELD_NAMES = (
    "goal_krw",
    "goal_date",
    "monthly_contribution_krw",
    "drawdown_tolerance_pct",
    "max_position_weight_pct",
    "max_crypto_weight_pct",
    "max_total_risk_pct",
    "rebalance_band_pt",
    "target_stock_pct",
    "target_crypto_pct",
    "target_cash_pct",
    "weights_pct",
    "amount_krw",
    "as_of",
)


def assert_plain_refusal(res):
    """422 with one Korean sentence: no field name, no English, no typed-in value echoed."""
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert isinstance(detail, str), detail
    assert re.search(r"[가-힣]", detail), detail
    assert not re.search(r"[a-z]+_[a-z]+|Input should|Error|[A-Za-z]{3,}\s+[A-Za-z]{3,}", detail)
    assert not any(name in detail for name in POLICY_FIELD_NAMES), detail
    assert "'" not in detail and "abc" not in detail, detail
    return detail


@pytest.mark.parametrize(
    "over,expected",
    [
        (
            {"target_stock_pct": "50", "target_crypto_pct": "20", "target_cash_pct": "20"},
            "합이 100",
        ),
        ({"goal_krw": "-1"}, "목표 금액"),
        ({"drawdown_tolerance_pct": "150"}, "견딜 수 있는 하락"),
        ({"rebalance_band_pt": "abc"}, "비중 맞추기 허용 차이"),
        ({"goal_date": "not-a-date"}, "목표일"),
        ({"monthly_contribution_krw": "-5"}, "월 적립"),
    ],
)
def test_policy_refusals_are_plain_korean(client, over, expected):
    detail = assert_plain_refusal(client.put("/api/coach/policy", json=policy_body(client, **over)))
    assert expected in detail
    assert client.get("/api/coach/policy").json()["policy_set"] is False


@pytest.mark.parametrize(
    "cash,expected",
    [
        ({"krw": "-1", "usd": "0", "as_of": "2026-10-01"}, "원화 현금"),
        ({"krw": "0", "usd": "abc", "as_of": "2026-10-01"}, "달러 현금"),
        ({"krw": "0", "usd": "0"}, "현금 기준일"),
        ({"krw": "0", "usd": "0", "as_of": "abc"}, "현금 기준일"),
    ],
)
def test_cash_refusals_are_plain_korean(client, cash, expected):
    body = policy_body(client)
    body["cash"] = cash
    assert expected in assert_plain_refusal(client.put("/api/coach/policy", json=body))


@pytest.mark.parametrize("symbol", ["", "   "])
def test_pretrade_without_a_symbol_is_a_plain_refusal(client, symbol):
    assert_plain_refusal(pretrade(client, symbol, 300_000))


def test_pretrade_amount_that_is_not_a_number_is_a_plain_refusal(client):
    assert "넣을 금액" in assert_plain_refusal(pretrade(client, "AAPL", "abc"))


@pytest.mark.parametrize(
    "weights",
    [
        {"AAPL": "abc", "MSFT": 10},
        {"AAPL": -5, "MSFT": 10},
        {"AAPL": 10, "NVDA": 10},  # NVDA is not held
        {"AAPL": 0, "MSFT": 0},
    ],
)
def test_what_if_refusals_are_plain_korean(client, weights):
    seed_mixed(client)
    assert_plain_refusal(what_if(client, weights))


def test_broken_stored_rows_say_how_to_fix_them(client, db):
    """A stored policy or cash row the engine no longer accepts: no raw reason, a way out."""
    from app.services.coach import STORED_CASH_INVALID_KO, STORED_POLICY_INVALID_KO

    put_policy(client)
    row = db.get(PolicySettingsRow, 1)
    row.policy_json = {**row.policy_json, "goal_krw": "-1"}
    db.commit()
    res = client.get("/api/coach/diagnosis")
    assert assert_plain_refusal(res) == STORED_POLICY_INVALID_KO
    # The policy form itself answers with the defaults so the row can be repaired (ISSUE-092).
    assert client.get("/api/coach/policy").json()["stored_invalid"] is True
    row = db.get(PolicySettingsRow, 1)
    row.policy_json = {**row.policy_json, "goal_krw": None}
    row.cash_json = {"krw": "x", "usd": "0", "as_of": "2026-10-01"}
    db.commit()
    assert assert_plain_refusal(client.get("/api/coach/diagnosis")) == STORED_CASH_INVALID_KO


def test_other_routes_keep_fastapis_own_validation_answer(client):
    """Only the coach routes get the Korean sentence; elsewhere the answer is unchanged."""
    res = client.get("/api/portfolio/sparklines", params={"days": "abc"})
    assert res.status_code == 422 and isinstance(res.json()["detail"], list)


# --- a stored row that cannot be read (ISSUE-092) ---------------------------------------------

BROKEN_ROWS = {
    # name: (column, how to break the stored JSON text, given the current object)
    "policy not json": ("policy_json", lambda p: "{{not json"),
    "policy a list": ("policy_json", lambda p: "[1, 2]"),
    "policy a string": ("policy_json", lambda p: '"abc"'),
    "policy a value refused": ("policy_json", lambda p: {**p, "goal_krw": "-1"}),
    "policy targets sum 90": ("policy_json", lambda p: {**p, "target_cash_pct": "-10"}),
    "cash not json": ("cash_json", lambda c: "[[["),
    "cash a number": ("cash_json", lambda c: "5"),
    "cash negative": ("cash_json", lambda c: {"krw": "-5", "usd": "0", "as_of": DAY}),
    "cash date garbage": ("cash_json", lambda c: {"krw": "5", "usd": "0", "as_of": "yesterday"}),
}
BROKEN_PATHS = (
    "/api/coach/policy",
    "/api/coach/presets",
    "/api/coach/diagnosis",
    "/api/coach/rebalance",
    "/api/coach/patterns",
    "/api/coach/review",
    "/api/coach/stress",
    "/api/coach/pretrade?symbol=AAPL&amount_krw=300000",
)


def break_row(db, column, change):
    """Write a broken value straight into the stored row, the way an older app version or a
    hand edit could leave it (the ORM is bypassed so text that is not JSON gets in)."""
    import json

    from sqlalchemy import text

    raw = db.execute(text(f"SELECT {column} FROM policy_settings WHERE id = 1")).scalar_one()
    value = change(json.loads(raw) if raw else {})
    db.execute(
        text(f"UPDATE policy_settings SET {column} = :v WHERE id = 1"),
        {"v": value if isinstance(value, str) else json.dumps(value)},
    )
    db.commit()


@pytest.mark.parametrize("name", list(BROKEN_ROWS))
def test_a_broken_stored_row_never_fails_a_coach_route(client, db, name):
    """ISSUE-092 (a, c): whatever is in the row, no route answers 500. The policy form and the
    presets answer 200 with the defaults and `stored_invalid`; the checks built on the row
    answer one Korean sentence that says where to fix it, never the input sentence."""
    from app.services.coach import (
        STORED_CASH_INVALID_KO,
        STORED_CASH_RESET_KO,
        STORED_POLICY_INVALID_KO,
        STORED_POLICY_RESET_KO,
        STORED_PRESET_RESET_KO,
    )

    seed_mixed(client)
    put_policy(client, cash={"krw": "100000", "usd": "0", "as_of": DAY})
    column, change = BROKEN_ROWS[name]
    break_row(db, column, change)
    policy_broken = column == "policy_json"
    for path in BROKEN_PATHS:
        res = client.get(path)
        assert res.status_code < 500, (path, res.text)
        if path == "/api/coach/policy":
            body = res.json()
            assert res.status_code == 200 and body["stored_invalid"] is True
            assert body["stored_invalid_ko"] == (
                STORED_POLICY_RESET_KO if policy_broken else STORED_CASH_RESET_KO
            )
            if policy_broken:
                assert body["policy"] == body["defaults"]
            else:
                assert body["cash"] is None
        elif path == "/api/coach/presets":
            body = res.json()
            assert res.status_code == 200
            assert body["stored_invalid"] is policy_broken
            if policy_broken:
                assert body["current"] is None
                assert body["stored_invalid_ko"] == STORED_PRESET_RESET_KO
            # Only the cash broken: the first screen of "내 기준" says where it is fixed.
            assert body["stored_cash_invalid"] is not policy_broken
            assert (body["stored_cash_invalid_ko"] is None) is policy_broken
        elif res.status_code == 422:
            expected = STORED_POLICY_INVALID_KO if policy_broken else STORED_CASH_INVALID_KO
            assert assert_plain_refusal(res) == expected, path


def test_choosing_a_preset_repairs_a_broken_policy_row(client, db):
    """ISSUE-092 (b): "내 기준" can repair the row it says to repair."""
    seed_mixed(client)
    put_policy(client)
    break_row(db, "policy_json", lambda p: "{{not json")
    assert client.get("/api/coach/diagnosis").status_code == 422
    res = client.put("/api/coach/preset", json={"name": "careful"})
    assert res.status_code == 200, res.text
    assert res.json()["current"] == "careful" and res.json()["stored_invalid"] is False
    assert client.get("/api/coach/policy").json()["stored_invalid"] is False
    assert client.get("/api/coach/diagnosis").status_code == 200


def test_saving_the_policy_form_repairs_broken_policy_and_cash(client, db):
    """ISSUE-092 (b): the coach form, drawn from the defaults, saves over both columns."""
    seed_mixed(client)
    put_policy(client, cash={"krw": "100000", "usd": "0", "as_of": DAY})
    break_row(db, "policy_json", lambda p: "[1, 2]")
    break_row(db, "cash_json", lambda c: "[[[")
    shown = client.get("/api/coach/policy").json()
    assert shown["stored_invalid"] is True and shown["cash"] is None
    put_policy(client, cash={"krw": "200000", "usd": "0", "as_of": DAY})
    again = client.get("/api/coach/policy").json()
    assert again["stored_invalid"] is False and again["stored_invalid_ko"] is None
    assert again["cash"]["krw"] == 200_000
    assert client.get("/api/coach/diagnosis").status_code == 200


def test_a_preset_keeps_a_broken_cash_record_for_the_coach_form_to_fix(client, db):
    """A preset changes the limits only: an unreadable cash record still points to the coach
    form, which then repairs it."""
    from app.services.coach import STORED_CASH_INVALID_KO

    seed_mixed(client)
    put_policy(client, cash={"krw": "100000", "usd": "0", "as_of": DAY})
    break_row(db, "cash_json", lambda c: {"krw": "-5", "usd": "0", "as_of": DAY})
    assert client.put("/api/coach/preset", json={"name": "bold"}).status_code == 200
    assert assert_plain_refusal(client.get("/api/coach/diagnosis")) == STORED_CASH_INVALID_KO
    put_policy(client)
    assert client.get("/api/coach/diagnosis").status_code == 200


@pytest.mark.parametrize(
    "params,expected",
    [
        ({"symbol": "AAPL", "amount_krw": "1e300"}, "넣을 금액에는 1,000억원 이하로 적어 주세요"),
        ({"symbol": "AAPL", "amount_krw": "nan"}, "넣을 금액에는 숫자를 적어 주세요"),
    ],
)
def test_pretrade_amount_refusals_say_the_ceiling_in_won(client, params, expected):
    """ISSUE-096: no scientific notation, and "nan" is not a number."""
    res = client.get("/api/coach/pretrade", params=params)
    assert assert_plain_refusal(res) == expected
    assert "e+" not in res.json()["detail"]


@pytest.mark.parametrize("month", ["2026-13", "0000-05", "abc"])
def test_review_month_refusals_give_an_example_not_the_input(client, month):
    """ISSUE-096: one Korean sentence with an example; what was typed is not repeated."""
    from app.services.coach import MONTH_FORMAT_KO

    res = client.get("/api/coach/review", params={"month": month})
    assert assert_plain_refusal(res) == MONTH_FORMAT_KO
    assert month not in res.json()["detail"]


@pytest.mark.parametrize("body", ["{not json", "[1, 2]"])
def test_a_body_that_is_not_an_object_reads_naturally(client, body):
    """ISSUE-096: not "입력한 값의 값을 다시 확인해 주세요"."""
    from app.api.validation import GENERIC_UNLABELLED_KO

    res = client.put(
        "/api/coach/policy", content=body, headers={"Content-Type": "application/json"}
    )
    assert assert_plain_refusal(res) == GENERIC_UNLABELLED_KO
    assert "값의 값" not in res.json()["detail"]


def test_a_window_the_engine_refuses_reads_in_korean():
    """ISSUE-094: the engine's English reason is logged, not pasted into the window's
    `reason`; the sentence is chosen from the frame, not from the engine's text."""
    from app.services.coach import WINDOW_FAILED_KO, WINDOW_NO_ROWS_KO

    empty = _frame({"AAA": []}, 0)
    service = CoachService.__new__(CoachService)
    window = service._window(empty, "1y", {"AAA": 100}, 1_000_000, 252, "stock")
    assert window.usable is False and window.reason == WINDOW_NO_ROWS_KO
    shares = CoachService._contributions(empty, "1y", {"AAA": 100}, 252, "stock")
    assert shares["reason"] == WINDOW_NO_ROWS_KO
    # A refusal for another reason (here: periods per year of 0) is the general sentence.
    rows = _frame({"AAA": [0.01, -0.02] * 50}, 100)
    odd = service._window(rows, "1y", {"AAA": 100}, 1_000_000, 0, "stock")
    assert odd.usable is False and odd.reason == WINDOW_FAILED_KO
    for reason in (window.reason, shares["reason"], odd.reason):
        assert re.search(r"[가-힣]", reason) and not re.search(r"[A-Za-z]{3,}", reason)


# --- ISSUE-097: the before-buy check against the rule check and the rebalance -------------


def test_pretrade_reads_the_rule_checks_stop_lines(client, provider):
    """A holding bought at 2.5× its close is under its stop line in the rule check: buying
    more of it is "기준 넘음" with no room, and the stop total of any buy is never "기준 안"."""
    day = "2026-10-01"
    price = round(close_on(provider, "AAPL", day) * 2.5, 2)
    assert buy(client, "AAPL", 10, price, day=day).status_code == 201
    assert (
        buy(client, "MSFT", 5, round(close_on(provider, "MSFT", day), 2), day=day).status_code
        == 201
    )
    rc = {c["symbol"]: c for c in client.get("/api/rules/check").json()["checks"]}
    assert rc["AAPL"]["below_stop"] is True and rc["MSFT"]["below_stop"] is False

    more = pretrade(client, "AAPL", 100_000).json()
    line = check_of(more, "below_stop", "AAPL")
    assert (line["status"], line["status_before"], line["effect"]) == ("over", "over", "worse")
    assert line["status_label_ko"] == STATUS_LABELS["over"]
    assert more["status_from_buy"] == "over"
    assert more["room_krw"] is None and more["room_withheld"] == "below_stop"
    assert more["room_withheld_ko"] in check_of(more, "position_cap", "AAPL")["detail_ko"]
    for body in (more, pretrade(client, "MSFT", 100_000).json()):
        risk = check_of(body, "total_risk")
        assert risk["status"] in ("unknown", "over"), risk
        assert risk["detail_ko"].startswith("손절선 아래 종목 1개는"), risk["detail_ko"]
        if risk["status"] == "unknown":
            assert risk["value"] is None


def test_pretrade_never_offers_room_for_a_symbol_the_rebalance_reduces(client, provider):
    """The same book and standard on both screens: every symbol the rebalance would reduce
    ("줄이기") has no "더 넣을 수 있는 돈" in the before-buy check."""
    day = "2026-10-01"
    assert (
        buy(client, "AAPL", 1, round(close_on(provider, "AAPL", day), 2), day=day).status_code
        == 201
    )
    assert krw_trade(client, "BTC", "0.05", "80000000", day=day).status_code == 201
    rebalance = client.get("/api/coach/rebalance").json()
    sells = {o["symbol"] for o in rebalance["orders"] if o["side"] == "sell"}
    assert sells, rebalance["orders"]  # coins far above their 20% target
    for symbol in ("AAPL", "BTC"):
        body = pretrade(client, symbol, 100_000).json()
        held = body["symbol"]
        if held in sells:
            assert body["room_krw"] is None and body["room_withheld"] is not None, body
        if body["room_krw"] is not None and body["room_krw"] > 0:
            assert held not in sells


# --- ISSUE-092 / 096 / 105: where to fix, in the shape of the other input sentences -----------


def test_presets_say_when_only_the_cash_record_cannot_be_read(client, db):
    """ISSUE-092: a preset keeps the cash column, so `/presets` says the cash is fixed in "세부
    조정" until the cash form is saved; the refusals point to the same place."""
    from app.services.coach import STORED_CASH_INVALID_KO, STORED_CASH_PRESET_KO

    seed_mixed(client)
    put_policy(client, cash={"krw": "100000", "usd": "0", "as_of": DAY})
    assert client.get("/api/coach/presets").json()["stored_cash_invalid"] is False
    break_row(db, "cash_json", lambda c: {"krw": "-5", "usd": "0", "as_of": DAY})
    body = client.get("/api/coach/presets").json()
    assert body["stored_invalid"] is False and body["stored_cash_invalid"] is True
    assert body["stored_cash_invalid_ko"] == STORED_CASH_PRESET_KO
    assert "세부 조정" in STORED_CASH_INVALID_KO and "세부 조정" in STORED_CASH_PRESET_KO
    chosen = client.put("/api/coach/preset", json={"name": "careful"})
    assert chosen.status_code == 200 and chosen.json()["stored_cash_invalid"] is True
    assert assert_plain_refusal(pretrade(client, "AAPL", 100_000)) == STORED_CASH_INVALID_KO
    put_policy(client, cash={"krw": "200000", "usd": "0", "as_of": DAY})
    assert client.get("/api/coach/presets").json()["stored_cash_invalid"] is False


def test_preset_name_and_what_if_weight_refusals_read_like_the_others(client):
    """ISSUE-096: "기준 이름을 다시 골라 주세요" and "VOO 비중에는 0 이상 100 이하의 숫자를 적어
    주세요", not "기준의 값을 다시 확인해 주세요" / "VOO: 비중은 … 숫자여야 합니다"."""
    res = client.put("/api/coach/preset", json={"name": "wild"})
    assert assert_plain_refusal(res) == "기준 이름을 다시 골라 주세요"
    assert buy(client, "VOO", 1, 400).status_code == 201
    for bad in ("1e999", "101", "-1"):
        res = what_if(client, {"VOO": bad})
        assert assert_plain_refusal(res) == "VOO 비중에는 0 이상 100 이하의 숫자를 적어 주세요", bad


def test_pretrade_sentences_name_no_screen_that_is_gone(client):
    """ISSUE-105: the stop-line note names the asset page, not the rules page that is gone,
    and says "내" of nobody's choice."""
    seed_mixed(client)
    for symbol in ("AAPL", "TSLA"):
        body = pretrade(client, symbol, 300_000).json()
        texts = strings_in(body)
        for old in ("내 규칙 점검", "규칙 점검 화면", "규칙 점검과 같은", "코치 화면", "총자산"):
            assert not any(old in t for t in texts), (symbol, old)
    for text in (
        coach_engine.PRETRADE_RISK_BASIS_KO,
        coach_engine.PRETRADE_RISK_HELD_KO,
        coach_engine.PRETRADE_NEW_SYMBOL_TRAIL_UNIT_KO,
        coach_engine.INPUT_CUT_LOSS_KO,
        coach_engine.INPUT_TOTAL_RISK_KO,
    ):
        assert "규칙 점검" not in text, text


# --- ISSUE-111: one "한 종목 최대 비중" on every screen ---------------------------------------


def buy_shares(client, provider, shares: dict[str, float], total_usd: float = 100_000.0):
    """Buy each symbol so that it is about `shares` percent of the book at today's price."""
    for symbol, pct_of_book in shares.items():
        price = provider.get_quote(symbol).price
        qty = round(total_usd * pct_of_book / 100 / price, 6)
        kind = "crypto" if symbol.endswith("-USD") else "stock"
        res = buy(client, symbol.removesuffix("-USD"), qty, round(price, 4), asset_type=kind)
        assert res.status_code == 201, res.text


SIX_SHARES = {"AAPL": 19, "MSFT": 18.5, "NVDA": 17.5, "TSLA": 15, "VOO": 21, "ETH-USD": 9}


def rule_caps(client) -> dict[str, float]:
    """The cap each holding is judged by on the rule check, from its own numbers."""
    res = client.get("/api/rules/check")
    assert res.status_code == 200, res.text
    return {
        c["symbol"]: round(c["weight_pct"] + c["weight_room_pt"] - c["over_cap_pt"], 6)
        for c in res.json()["checks"]
    }


@pytest.mark.parametrize("name", ["careful", "normal", "bold"])
def test_every_screen_uses_the_saved_one_stock_limit(client, provider, name):
    """ "조심스럽게" is 10% in "내 기준" and the coach; the rule check, the buy-more hold-back and
    the learn page's week read the app's 20% until it was narrowed by the saved standard."""
    buy_shares(client, provider, SIX_SHARES)
    chosen = client.put("/api/coach/preset", json={"name": name}).json()
    cap = next(p for p in chosen["presets"] if p["name"] == name)["max_position_weight_pct"]
    assert cap == {"careful": 10, "normal": 20, "bold": 20}[name]

    assert set(rule_caps(client).values()) == {cap}
    diagnosis = client.get("/api/coach/diagnosis").json()
    assert {w["cap_pct"] for w in diagnosis["weights"]} == {cap}
    over = {v["subject"] for v in diagnosis["violations"] if v["code"] == "position_over_cap"}
    for symbol in ("AAPL", "VOO", "TSLA"):
        assert pretrade(client, symbol, 10_000).json()["cap_pct"] == cap
    example = client.get("/api/learn/glossary/max-single-weight/mine").json()["lines_ko"]
    assert any(f"최대 비중은 {cap:g}%예요" in line for line in example), example
    # The weight sentence names that cap and no other.
    checks = {c["symbol"]: c for c in client.get("/api/rules/check").json()["checks"]}
    for c in checks.values():
        assert f"최대 비중은 {cap:g}%" in c["weight_room_ko"] or (
            f"최대 비중 {cap:g}%보다 많아요" in c["weight_room_ko"]
        )
        assert (c["over_cap_pt"] > 0) == (c["symbol"] in over)
    # Over the limit is never "near" it, on the list home draws.
    week = client.get("/api/learn/week").json()["items"]
    near = {i["symbol"] for i in week if i["kind"] == "near_cap"}
    assert near.isdisjoint(over), (near, over)
    for i in week:
        if i["kind"] == "near_cap" and "최대 비중 " in i["title_ko"]:
            assert f"최대 비중 {cap:g}%" in i["title_ko"]
    if name == "careful":
        assert {"AAPL", "MSFT", "NVDA", "TSLA", "VOO"} <= over and near == {"ETH-USD"}
    else:
        assert over == {"VOO"} and {"AAPL", "MSFT"} <= near


def test_buying_more_is_held_back_by_the_saved_limit(client, provider):
    """A holding at 12% (one more order of 5% still fits under 20%): buying more is held back
    by "한 종목 최대 비중" on a 10% standard, not on a 20% one."""
    price = provider.get_quote("AAPL").price
    assert buy(client, "AAPL", 10, round(price, 2)).status_code == 201
    rest = {"MSFT": 17.6, "NVDA": 17.6, "TSLA": 17.6, "VOO": 17.6, "ETH-USD": 17.6}
    buy_shares(client, provider, rest, total_usd=price * 10 / 0.12)

    def blocked() -> list[str]:
        checks = client.get("/api/rules/check").json()["checks"]
        return next(c for c in checks if c["symbol"] == "AAPL")["blocked_by"]

    client.put("/api/coach/preset", json={"name": "normal"})
    assert "max_position_weight" not in blocked()
    client.put("/api/coach/preset", json={"name": "careful"})
    assert "max_position_weight" in blocked()


@pytest.mark.parametrize("name", [n for n in BROKEN_ROWS if n.startswith("policy")])
def test_a_broken_standard_leaves_the_rule_check_on_the_safety_limit(client, db, name):
    """ISSUE-111 with ISSUE-092: the stored standard cannot be read, so the app's own limit
    (20%) is in force and the check still answers."""
    seed_mixed(client)
    client.put("/api/coach/preset", json={"name": "careful"})
    assert set(rule_caps(client).values()) == {10}
    column, change = BROKEN_ROWS[name]
    break_row(db, column, change)
    caps = set(rule_caps(client).values())
    # A row whose goal alone is broken still holds a readable limit, which is the stricter one.
    assert caps == ({10} if name == "policy a value refused" else {20})


def test_a_limit_above_the_safety_one_is_never_the_one_in_force(client, provider):
    """35% typed into "세부 조정" is saved with a note; every screen keeps judging by 20%."""
    buy_shares(client, provider, SIX_SHARES)
    put_policy(client, max_position_weight_pct="35")
    assert set(rule_caps(client).values()) == {20}
    assert pretrade(client, "AAPL", 10_000).json()["cap_pct"] == 20
    example = client.get("/api/learn/glossary/max-single-weight/mine").json()["lines_ko"]
    assert any("최대 비중은 20%예요" in line for line in example), example


def test_paper_trading_keeps_the_app_limits_whatever_the_standard(client, db):
    """D-033: a personal standard narrows what the screens judge, never the paper track."""
    import inspect

    from app.strategy import paper
    from app.strategy.risk import RiskLimits

    client.put("/api/coach/preset", json={"name": "careful"})
    assert RiskLimits.from_settings(get_settings()).max_position_weight == 0.20
    assert "effective_limits" not in inspect.getsource(paper)


# --- ISSUE-109/110/114: cash, classes and the stop total, the same on every screen ------------


def test_writing_down_cash_changes_no_class_verdict_on_the_default_standard(client, provider):
    """The four screens on one seeded book: nothing about a stock-only book is outside its class
    targets, and the cash written down is not put to work."""
    buy_shares(client, provider, {"AAPL": 25, "MSFT": 25, "NVDA": 25, "TSLA": 25})
    client.put("/api/coach/preset", json={"name": "normal"})
    for cash in (None, {"krw": "150000000", "usd": "0", "as_of": DAY}):
        put_policy(client, cash=cash)
        found = client.get("/api/coach/diagnosis").json()["violations"]
        assert [v for v in found if v["code"] == "class_drift"] == []
        body = pretrade(client, "AAPL", 10_000).json()
        drift = [c for c in body["checks"] if c["code"] == "class_drift"]
        assert [(c["subject"], c["status"], c["status_before"]) for c in drift] == [
            ("stock", "ok", "ok")
        ]
        rebalance = client.get("/api/coach/rebalance").json()
        assert rebalance["class_targets"] == {"stock": 100, "crypto": None, "cash": None}
        assert rebalance["cash_kept"] is (cash is not None)
        sold = sum(o["allowed_krw"] for o in rebalance["orders"] if o["side"] == "sell")
        bought = sum(o["allowed_krw"] for o in rebalance["orders"] if o["side"] == "buy")
        assert bought <= sold * (1 + 1e-9)
        skills = client.get("/api/learn/skills").json()["skills"]
        item = next(s for s in skills if s["code"] == "class_drift")
        assert item["level"] == "none"
        assert "코인" not in item["lines"][0]["text_ko"].split("현금은")[0]


def test_the_stop_total_says_what_it_leaves_out_on_every_response(client, provider):
    """ISSUE-114: holdings under their stop lines are 0 in the total, so each response that
    carries it says how many there are."""
    seed_mixed(client)
    price = provider.get_quote("NVDA").price
    assert buy(client, "NVDA", 5, round(price * 1.6, 2)).status_code == 201
    check = client.get("/api/rules/check").json()
    under = sum(c["below_stop"] for c in check["checks"])
    assert under >= 1 and check["total_risk_left_out"] == under
    put_policy(client, max_total_risk_pct="0.1")
    diagnosis = client.get("/api/coach/diagnosis").json()
    assert diagnosis["total_risk_left_out"] == under
    said = next(v for v in diagnosis["violations"] if v["code"] == "total_risk_over_cap")
    assert said["detail"].startswith(f"손절선 아래 {under}종목은 빼고 ")
    assert pretrade(client, "AAPL", 10_000).json()["total_risk_left_out"] == under


def test_server_sentences_use_the_screens_own_names_for_limits(client):
    """No "상한" or "벤치마크" in what the coach sends to the screen: the limits have one name."""
    over = {"target_stock_pct": "60", "target_crypto_pct": "40", "target_cash_pct": "0"}
    res = client.put(
        "/api/coach/policy", json=policy_body(client, max_crypto_weight_pct="30", **over)
    )
    assert res.status_code == 422
    assert res.json()["detail"] == "코인 목표 비중(40%)이 코인 전체 최대 비중(30%)보다 커요"
    seed_mixed(client)
    assert BENCHMARK_CAVEAT_KO.startswith("비교 대상은 ")
    for path in ("review", "rebalance", "diagnosis", "patterns", "policy"):
        res = client.get(f"/api/coach/{path}")
        assert res.status_code == 200, res.text
        assert "상한" not in res.text and "벤치마크" not in res.text, path


# --- ISSUE-123: the one-stock cap over the same whole on every screen --------------------------


@pytest.mark.parametrize("name", ["careful", "normal", "bold"])
def test_every_screen_gives_the_same_cap_verdict_with_and_without_cash(client, provider, name):
    buy_shares(client, provider, SIX_SHARES)
    assert client.put("/api/coach/preset", json={"name": name}).status_code == 200
    seen = set()
    for cash in (None, "0", "20000000", "900000000"):
        record = None if cash is None else {"krw": cash, "usd": "100", "as_of": DAY}
        put_policy(client, cash=record)
        checks = {c["symbol"]: c for c in client.get("/api/rules/check").json()["checks"]}
        verdict = {s: c["cap_status"] for s, c in checks.items()}
        over = {s for s, v in verdict.items() if v == "over"}
        diagnosis = client.get("/api/coach/diagnosis").json()
        for w in diagnosis["weights"]:
            assert checks[w["symbol"]]["weight_pct"] == pytest.approx(w["weight_pct"], abs=1e-9)
        found = {v["subject"] for v in diagnosis["violations"] if v["code"] == "position_over_cap"}
        assert found == over
        for s, c in checks.items():
            before = pretrade(client, s, 10_000).json()
            cap_line = next(x for x in before["checks"] if x["code"] == "position_cap")
            assert cap_line["status_before"] == verdict[s], (cash, s)
            assert s not in over or before["room_krw"] is None or before["room_krw"] <= 0
            assert c["weight_includes_cash"] is (cash is not None)
            assert c["weight_room_ko"].startswith("현금까지 넣은 전체") is (cash is not None)
            assert ("현금 기록이 없어" in " ".join(c["notes"])) is (cash is None)
        week = client.get("/api/learn/week").json()["items"]
        assert {i["symbol"] for i in week if i["kind"] == "near_cap"} == {
            s for s, v in verdict.items() if v == "warn"
        }
        assert {i["symbol"] for i in week if i["title_ko"].endswith("최대 비중 넘음")} == over
        example = client.get("/api/learn/glossary/max-single-weight/mine").json()["lines_ko"]
        assert ("현금까지 넣은 전체의" in example[0]) is (cash is not None)
        seen.add(frozenset(over))
    assert len(seen) > 1  # the cash really moves verdicts


def test_the_rule_check_answers_without_a_readable_cash_record(client, db, provider):
    """A broken cash column: the weights go without cash, never a 500."""
    buy_shares(client, provider, SIX_SHARES)
    for name in [n for n in BROKEN_ROWS if n.startswith("cash")]:
        put_policy(client, cash={"krw": "900000000", "usd": "0", "as_of": DAY})
        with_cash = client.get("/api/rules/check").json()["checks"]
        assert all(c["weight_includes_cash"] for c in with_cash)
        break_row(db, *BROKEN_ROWS[name])
        res = client.get("/api/rules/check")
        assert res.status_code == 200, (name, res.text)
        checks = res.json()["checks"]
        assert not any(c["weight_includes_cash"] for c in checks), name
        assert sum(c["weight_pct"] for c in checks) == pytest.approx(100)


def test_own_target_is_compared_over_the_rebalances_base(client, provider):
    """Cash without a cash target stays out of "목표 비중 미달", as it stays out of the
    rebalance; with a cash target both read the whole."""
    buy_shares(client, provider, {"AAPL": 30, "MSFT": 30, "NVDA": 40})
    body = client.get("/api/rules/settings").json()
    rules = {"global": body["global"], "crypto": body["crypto"]}
    rules["targets"] = {"AAPL": {"target_weight_pct": "32"}}
    assert client.put("/api/rules/settings", json=rules).status_code == 200

    def below() -> bool:
        checks = client.get("/api/rules/check").json()["checks"]
        triggers = next(c for c in checks if c["symbol"] == "AAPL")["triggers"]
        return any(t["code"] == "below_target" for t in triggers)

    cash = {"krw": "900000000", "usd": "0", "as_of": DAY}
    no_target = {"target_stock_pct": "80", "target_crypto_pct": "20", "target_cash_pct": "0"}
    with_target = {"target_stock_pct": "60", "target_crypto_pct": "10", "target_cash_pct": "30"}
    put_policy(client, **no_target)
    assert below() is False
    put_policy(client, cash=cash, **no_target)
    assert below() is False
    put_policy(client, cash=cash, **with_target)
    assert below() is True


def test_presets_give_both_stop_distances(client):
    """ISSUE-121: the stop line is the higher of two, so a preset names both."""
    for p in client.get("/api/coach/presets").json()["presets"]:
        engine = coach_engine.PRESETS[p["name"]]
        assert p["trailing_drop_pct"] == engine.trailing_drop_pct
        assert p["crypto_trailing_drop_pct"] == engine.crypto_trailing_drop_pct
        assert f"최근 고점보다 {p['trailing_drop_pct']:g}% 내리면" in p["summary_ko"]
        assert f"최근 고점보다 {p['crypto_trailing_drop_pct']:g}% 내리면" in p["crypto_summary_ko"]


# --- ISSUE-126, 127, 131, 132: the caps over HTTP -------------------------------------------------


def test_rebalance_brings_a_holding_down_to_its_cap_and_every_screen_agrees(client, provider):
    """VOO 21% against 20%, inside the allowed difference: reduced to the cap, with a note, and
    the holdings inside their caps are held back for their weight by nobody."""
    buy_shares(client, provider, SIX_SHARES)
    put_policy(client)
    body = client.get("/api/coach/rebalance").json()
    row = next(o for o in body["orders"] if o["symbol"] == "VOO")
    assert row["side"] == "sell" and row["note_ko"] == "한 종목 최대 비중을 넘은 만큼만 줄여요"
    after = {w["symbol"]: w["weight_pct"] for w in body["after"]["weights"]}
    assert after["VOO"] == pytest.approx(20)
    # ETH (9% against 20%) takes the money, so nothing is said to stay cash.
    assert body["after"]["cash_krw"] == pytest.approx(0, abs=1)
    assert not any("현금으로 남" in n for n in body["notes"])
    checks = {c["symbol"]: c for c in client.get("/api/rules/check").json()["checks"]}
    for symbol, c in checks.items():
        held_back = "max_position_weight" in c["blocked_by"]
        assert held_back == (c["cap_status"] == "over"), symbol
        assert held_back == (symbol == "VOO")


def test_an_increase_under_the_stop_line_says_so_on_its_row(client, provider):
    price = provider.get_quote("AAPL").price
    buy_shares(client, provider, {"MSFT": 60, "NVDA": 38})
    # AAPL bought at twice today's price: under its stop line, and short of its own target.
    qty = round(2_000 / price, 6)
    assert buy(client, "AAPL", qty, round(price * 2, 4)).status_code == 201
    settings = client.get("/api/rules/settings").json()
    rules = {"global": settings["global"], "crypto": settings["crypto"]}
    rules["targets"] = {"AAPL": {"target_weight_pct": "40"}}
    assert client.put("/api/rules/settings", json=rules).status_code == 200
    checks = {c["symbol"]: c for c in client.get("/api/rules/check").json()["checks"]}
    assert checks["AAPL"]["below_stop"] is True
    orders = {o["symbol"]: o for o in client.get("/api/coach/rebalance").json()["orders"]}
    assert orders["AAPL"]["side"] == "buy"
    assert orders["AAPL"]["note_ko"].startswith("지금 손절선 아래인 종목이에요")
    # MSFT is above its cap and comes down to it, which its row says (ISSUE-136).
    assert orders["MSFT"]["note_ko"] == "한 종목 최대 비중을 넘은 만큼만 줄여요"


def test_an_index_fund_gets_its_own_cap_on_every_screen(client, provider):
    """ISSUE-131: SPY at 48% is inside its 80%, and no screen says 20% for it."""
    buy_shares(client, provider, {"SPY": 48, "AAPL": 18, "MSFT": 18, "ETH-USD": 16})
    assert rule_caps(client)["SPY"] == pytest.approx(80)
    assert pretrade(client, "SPY", 10_000).json()["cap_pct"] == pytest.approx(80)
    weights = client.get("/api/coach/diagnosis").json()["weights"]
    assert next(w for w in weights if w["symbol"] == "SPY")["cap_pct"] == pytest.approx(80)
    example = client.get("/api/learn/glossary/max-single-weight/mine").json()["lines_ko"]
    assert example[0].startswith("가장 큰 종목은 SPY, ")
    assert example[1] == "지금 점검 기준의 지수 ETF 최대 비중은 80%예요."
    skills = {s["code"]: s for s in client.get("/api/learn/skills").json()["skills"]}
    assert "최대 비중 80%" in skills["concentration"]["lines"][0]["text_ko"]


def test_cash_under_its_target_withholds_the_room_over_http(client, provider):
    buy_shares(client, provider, {"AAPL": 15, "MSFT": 15, "NVDA": 15, "TSLA": 15, "ETH-USD": 40})
    cash = {"krw": "1000000", "usd": "0", "as_of": DAY}
    put_policy(
        client,
        cash=cash,
        target_stock_pct="60",
        target_crypto_pct="20",
        target_cash_pct="20",
    )
    body = pretrade(client, "VOO", 10_000).json()
    assert (body["room_krw"], body["room_withheld"]) == (None, "cash_under")
    assert body["room_withheld_ko"].startswith("현금 비중이 이미 목표보다 적어")


def test_coins_over_their_cap_hold_back_every_coin_add_on_the_rule_check(client, provider):
    """ISSUE-136 (4): coins 35% against the 30% coin cap, each coin under its own cap. The
    before-buy check gives a coin no room, so the rule check holds its buy-more back too, with
    the reason named; stocks are not held back by the coins."""
    buy_shares(client, provider, {"AAPL": 22, "MSFT": 22, "NVDA": 21, "ETH-USD": 18, "BTC-USD": 17})
    body = client.get("/api/rules/check").json()
    checks = {c["symbol"]: c for c in body["checks"]}
    coins = [s for s in checks if s in ("ETH", "BTC", "ETH-USD", "BTC-USD")]
    assert len(coins) == 2
    assert sum(checks[s]["weight_pct"] for s in coins) == pytest.approx(35, abs=0.5)
    for s, c in checks.items():
        coin = s in coins
        assert ("max_crypto_weight" in c["blocked_by"]) is coin, s
        assert ("코인 전체 최대 비중" in c["blocked_labels"]) is coin, s
        if coin:
            assert c["status"] != "add" and c["add_cap_krw"] is None
            assert pretrade(client, s, 10_000).json()["room_krw"] is None
    assert body["labels"]["block"]["max_crypto_weight"] == "코인 전체 최대 비중"
    # The learn page's week adds no kind for it.
    kinds = {i["kind"] for i in client.get("/api/learn/week").json()["items"]}
    assert "max_crypto_weight" not in kinds
