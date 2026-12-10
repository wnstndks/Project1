"""Rule settings and rule checks over HTTP (plan G, DECISIONS.md D-027).

FakeProvider supplies quotes and bars; the artifacts directory is empty, so the forecast
reference is reported as `not_trained` rather than invented. Amounts are demo numbers.
"""

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.deps import (
    get_artifacts_dir,
    get_forecast_service,
    get_market_service,
    get_portfolio_service,
    get_rule_service,
)
from app.services.forecasts import ForecastService
from app.services.market_data import MarketDataService
from app.services.portfolio import PortfolioService
from app.services.rules import RuleService
from app.strategy.rules import (
    NO_CASH_NOTE_KO,
    PROB_CAVEAT_KO,
    SELL_CHIP_KO,
    STATUS_LABELS,
    weight_room_ko,
)
from tests.conftest import TODAY

from .test_portfolio_api import buy, krw_trade


def _rules_as_of_today(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    forecasts: ForecastService = Depends(get_forecast_service),
) -> RuleService:
    """`get_rule_service` with its clock on the fixtures' TODAY. The fake provider's bars end
    there, and the check reads the bars of the 400 days before "today": on the real clock the
    window slides past them and every check would run on zero bars (ISSUE-051)."""
    return RuleService(db, market, portfolio, get_settings(), forecasts, today=lambda: TODAY)


@pytest.fixture(autouse=True)
def _no_model(client, tmp_path):
    client.app.dependency_overrides[get_artifacts_dir] = lambda: tmp_path
    client.app.dependency_overrides[get_rule_service] = _rules_as_of_today


def settings_body(client, **over):
    """The current settings turned back into a PUT body, with numbers as strings the way
    the screen sends them."""
    current = client.get("/api/rules/settings").json()
    g = {k: str(v) if isinstance(v, float) else v for k, v in current["global"].items()}
    g.update(over)
    return {"global": g, "crypto": current["crypto"], "targets": current["targets"]}


# --- settings -------------------------------------------------------------------------------


def test_settings_default_to_config_with_the_crypto_layer(client):
    body = client.get("/api/rules/settings").json()
    assert body["global"]["cut_loss_pct"] == 15 and body["global"]["add_max_steps"] == 2
    assert body["crypto"] == {"cut_loss_pct": 25, "trailing_drop_pct": 30, "add_step_pct": 8}
    assert body["defaults"]["crypto"] == body["crypto"]
    assert body["targets"] == {} and body["warnings"] == []
    assert body["updated_at"] is None
    assert body["live_trading"] is False


def test_put_parses_strings_normalizes_symbols_and_drops_empty_overrides(client):
    body = settings_body(client, cut_loss_pct="12.5", add_max_steps=3)
    body["crypto"] = {"cut_loss_pct": "30", "trailing_drop_pct": None, "add_step_pct": None}
    body["targets"] = {
        "krw-btc": {"target_weight_pct": "10", "cut_loss_pct": None},
        "aapl": {"target_weight_pct": None},  # all empty: "use the global value"
    }
    res = client.put("/api/rules/settings", json=body)
    assert res.status_code == 200
    out = res.json()
    assert out["global"]["cut_loss_pct"] == 12.5 and out["global"]["add_max_steps"] == 3
    assert out["crypto"] == {"cut_loss_pct": 30, "trailing_drop_pct": None, "add_step_pct": None}
    assert list(out["targets"]) == ["BTC-USD"]
    assert out["targets"]["BTC-USD"]["target_weight_pct"] == 10
    assert out["updated_at"] is not None
    # Stored, not just echoed.
    again = client.get("/api/rules/settings").json()
    assert again["global"]["cut_loss_pct"] == 12.5 and "BTC-USD" in again["targets"]
    # The defaults are untouched by what the user saved.
    assert again["defaults"]["global"]["cut_loss_pct"] == 15


def test_put_warns_when_the_last_add_step_is_below_the_stop_loss(client):
    # 10% x 3 steps = -30%, below the -15% stop: legal, but the cut comes first.
    res = client.put(
        "/api/rules/settings", json=settings_body(client, add_step_pct="10", add_max_steps=3)
    )
    assert res.status_code == 200
    warnings = res.json()["warnings"]
    assert len(warnings) == 1 and warnings[0].startswith("전역") and "손절" in warnings[0]
    # The check response carries the same notes.
    assert client.get("/api/rules/check").json()["settings_notes"] == warnings


@pytest.mark.parametrize(
    "over",
    [
        {"cut_loss_pct": "0"},
        {"cut_loss_pct": "100"},
        {"below_ma_days": 0},
        {"add_max_steps": -1},
        {"max_risk_pct": "abc"},
    ],
)
def test_put_rejects_values_the_engine_rejects(client, over):
    res = client.put("/api/rules/settings", json=settings_body(client, **over))
    assert res.status_code == 422


def test_put_rejects_a_bad_symbol_override(client):
    body = settings_body(client)
    body["targets"] = {"AAPL": {"target_weight_pct": "150"}}
    res = client.put("/api/rules/settings", json=body)
    assert res.status_code == 422
    assert "AAPL" in res.json()["detail"]


# --- checks ---------------------------------------------------------------------------------


def test_check_without_holdings_is_empty_but_well_formed(client):
    body = client.get("/api/rules/check").json()
    assert body["checks"] == [] and body["skipped"] == []
    assert body["total_risk_pct_equity"] is None
    assert body["live_trading"] is False
    assert body["kill_switch"]["tripped"] is False
    # The engine's own words: a sell review is "a time to look again", never "sell".
    assert body["labels"]["status"] == dict(STATUS_LABELS)
    assert body["labels"]["status"]["cut"] == SELL_CHIP_KO
    # The caveat is words only: no multiplier that could read as more than 100%.
    assert body["labels"]["prob_caveat"] == PROB_CAVEAT_KO
    assert "두 배" not in body["labels"]["prob_caveat"]


def test_check_reports_each_holding_in_its_own_currency(client):
    assert buy(client, "AAPL", 10, 100).status_code == 201
    assert krw_trade(client, "BTC", "0.01", "80000000").status_code == 201
    body = client.get("/api/rules/check").json()
    by_symbol = {c["symbol"]: c for c in body["checks"]}
    assert set(by_symbol) == {"AAPL", "BTC-USD"}

    stock, coin = by_symbol["AAPL"], by_symbol["BTC-USD"]
    assert stock["currency"] == "USD" and coin["currency"] == "KRW"
    # Levels follow the position's currency: the coin's stop is a won price.
    assert coin["avg_cost"] == 80_000_000
    assert coin["levels"]["cut_loss_price"] == pytest.approx(80_000_000 * 0.75)
    assert stock["levels"]["cut_loss_price"] == pytest.approx(85)
    # The asset-class layer applied to the coin, the global values to the stock.
    assert coin["rule"]["cut_loss_pct"] == 25 and stock["rule"]["cut_loss_pct"] == 15

    for c in (stock, coin):
        assert c["status"] in ("cut", "add", "hold")
        assert c["label_ko"] and c["chip_ko"]
        assert c["weight_room_pt"] is not None and c["weight_room_pt"] >= 0
        assert c["over_cap_pt"] >= 0
        # One sentence for the room under the cap, the engine's, matching the two numbers.
        assert c["weight_room_ko"] == weight_room_ko(
            c["weight_room_pt"], c["over_cap_pt"], c["weight_pct"]
        )
        assert c["weight_room_ko"] and "포인트" not in c["weight_room_ko"]
        assert c["risk_pct_equity"] is not None
        assert c["notes"] == [NO_CASH_NOTE_KO]
        assert c["bars"] > 0 and c["history_error"] is None
        # No trained model: the reference probability is absent and says why.
        assert c["cut_prob_1m"] is None and c["cut_prob_1m_label"] is None
        assert c["forecast_status"] == "not_trained"
    # Loss at the stop as a share of equity, in each position's own currency, adds up.
    assert body["total_risk_pct_equity"] == pytest.approx(
        stock["risk_pct_equity"] + coin["risk_pct_equity"]
    )


def test_check_risk_share_uses_total_equity_in_the_position_currency(client):
    assert buy(client, "AAPL", 10, 100).status_code == 201
    body = client.get("/api/rules/check").json()
    [c] = body["checks"]
    equity = c["price"] * c["quantity"]  # the only holding
    expected = max(c["price"] - c["levels"]["cut_price"], 0) * c["quantity"] / equity * 100
    assert c["risk_pct_equity"] == pytest.approx(expected)
    assert body["total_risk_pct_equity"] == pytest.approx(expected)


def test_check_uses_the_saved_symbol_override(client):
    assert buy(client, "AAPL", 10, 100).status_code == 201
    body = settings_body(client)
    body["targets"] = {"AAPL": {"cut_loss_pct": "5", "target_weight_pct": "50"}}
    assert client.put("/api/rules/settings", json=body).status_code == 200
    [c] = client.get("/api/rules/check").json()["checks"]
    assert c["rule"]["cut_loss_pct"] == 5 and c["rule"]["target_weight_pct"] == 50
    assert c["levels"]["cut_loss_price"] == pytest.approx(95)


# --- moving-average order (ISSUE-089) --------------------------------------------------------


@pytest.mark.parametrize("short,long", [(200, 20), (60, 60)])
def test_put_refuses_a_short_average_not_shorter_than_the_long_one(client, short, long):
    """One plain sentence with both periods, the user's to fix; nothing is stored."""
    res = client.put(
        "/api/rules/settings", json=settings_body(client, ma_short=short, ma_long=long)
    )
    assert res.status_code == 422
    body = res.json()
    assert body["code"] == "invalid_rule_settings"
    # Named as the form's fields are, no "이동평균".
    assert body["detail"] == (
        f"짧은 평균 가격의 날 수({short})는 긴 평균 가격의 날 수({long})보다 작아야 해요."
    )
    stored = client.get("/api/rules/settings").json()["global"]
    assert (stored["ma_short"], stored["ma_long"]) == (20, 60)


def test_moving_average_refusal_names_whose_rule_it_is():
    """An override layer (coin or one symbol) is named, the symbol as a reader knows it."""
    from app.services.rules import _ma_order_ko
    from app.strategy.rules import MovingAverageOrderError

    assert _ma_order_ko(MovingAverageOrderError("symbol", 30, 20, "BTC-USD")) == (
        "BTC 종목 규칙의 짧은 평균 가격의 날 수(30)는 긴 평균 가격의 날 수(20)보다 작아야 해요."
    )
    assert _ma_order_ko(MovingAverageOrderError("crypto", 60, 60, None)).startswith(
        "코인 규칙의 짧은 평균 가격의 날 수(60)"
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/rules/settings",
        "/api/rules/check",
        "/api/coach/diagnosis",
        "/api/coach/rebalance",
        "/api/coach/patterns",
        "/api/learn/skills",
        "/api/learn/week",
    ],
)
def test_clashing_default_periods_are_a_plain_refusal_not_a_crash(client, monkeypatch, path):
    """The server's default periods clash and no rules are stored: every screen that reads the
    rules answers (or refuses in one plain sentence) instead of a 500 with the engine's text."""
    assert buy(client, "AAPL", 10, 100).status_code == 201
    settings = get_settings()
    monkeypatch.setattr(settings, "rules_ma_short", 200)
    monkeypatch.setattr(settings, "rules_ma_long", 20)
    res = client.get(path)
    assert res.status_code != 500, res.text
    if res.status_code == 422:
        assert res.json()["detail"] == (
            "짧은 평균 가격의 날 수(200)는 긴 평균 가격의 날 수(20)보다 작아야 해요."
        )
