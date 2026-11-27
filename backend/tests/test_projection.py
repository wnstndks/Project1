import numpy as np
import pytest
from fastapi import Depends

from app.deps import get_market_service, get_portfolio_service, get_projection_service
from app.services.market_data import MarketDataService
from app.services.portfolio import PortfolioService
from app.services.projection import ProjectionParams, ProjectionService, simulate
from tests.conftest import TODAY


def projection_as_of_today(
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
) -> ProjectionService:
    """`get_projection_service` with its clock on the fixtures' TODAY. The fake prices end
    there and the volatility estimate reads the five years before "today": on the real clock
    that window slides past them in 2031 (found with tests/shifted_clock.py at +2000 days).
    Also used by tests/test_demo_mode.py."""
    return ProjectionService(market, portfolio, today=lambda: TODAY)


def run(**kwargs):
    defaults = dict(
        start_values=np.array([10_000_000.0, 5_000_000.0]),
        annual_return=np.array([0.07, 0.10]),
        annual_vol=np.array([0.18, 0.70]),
        correlation=0.3,
        contribution_weights=np.array([0.7, 0.3]),
    )
    params = kwargs.pop("params", ProjectionParams(years=10, simulations=2000))
    return simulate(params=params, **(defaults | kwargs))


def test_zero_volatility_matches_compound_interest():
    params = ProjectionParams(years=5, monthly_contribution_krw=1_000_000, inflation_pct=0)
    result = run(
        params=params,
        start_values=np.array([10_000_000.0, 0.0]),
        annual_return=np.array([0.06, 0.0]),
        annual_vol=np.array([0.0, 0.0]),
        contribution_weights=np.array([1.0, 0.0]),
    )
    g = 1.06 ** (1 / 12)
    months = 60
    expected = 10_000_000 * g**months + 1_000_000 * (g**months - 1) / (g - 1)
    final = result.years[-1]
    assert final.p10 == final.p50 == final.p90 == pytest.approx(expected, rel=1e-6)
    assert final.contributed_krw == 10_000_000 + 60 * 1_000_000


def test_same_seed_is_reproducible_and_different_seed_is_not():
    a = run(params=ProjectionParams(years=5, simulations=1000, seed=1))
    b = run(params=ProjectionParams(years=5, simulations=1000, seed=1))
    c = run(params=ProjectionParams(years=5, simulations=1000, seed=2))
    assert a.years == b.years
    assert a.years[-1].p50 != c.years[-1].p50


def test_percentiles_are_ordered_and_inflation_lowers_real_values():
    result = run(params=ProjectionParams(years=10, simulations=2000, inflation_pct=3))
    for p in result.years[1:]:
        assert p.p10 <= p.p50 <= p.p90
        assert p.p50_real < p.p50
    assert len(result.years) == 11  # year 0 .. 10


def test_expected_growth_matches_the_annual_return_on_average():
    params = ProjectionParams(years=1, simulations=20000, seed=7)
    result = run(
        params=params,
        start_values=np.array([1_000_000.0, 0.0]),
        annual_return=np.array([0.10, 0.0]),
        annual_vol=np.array([0.30, 0.0]),
    )
    assert result.final_mean == pytest.approx(1_100_000, rel=0.01)


def test_target_probability():
    params = ProjectionParams(years=1, simulations=2000, target_krw=1.0)
    assert run(params=params).prob_target == 100.0


def test_projection_falls_back_to_proxy_for_short_history(client, provider):
    import math
    from datetime import timedelta

    client.app.dependency_overrides[get_projection_service] = projection_as_of_today
    # NEWCO only has two months of bars: too few monthly returns for a volatility estimate.
    original = provider.get_history

    def short_history(symbol, start, end):
        bars = original(symbol, start, end)
        return (
            [b for b in bars if b.date >= TODAY - timedelta(days=60)] if symbol == "NEWCO" else bars
        )

    provider.get_history = short_history
    client.post(
        "/api/transactions",
        json={
            "asset_type": "stock",
            "symbol": "NEWCO",
            "side": "buy",
            "trade_date": str(TODAY - timedelta(days=3)),
            "quantity": 1,
            "price": 100,
        },
    )
    a = client.get("/api/projection/assumptions")
    assert a.status_code == 200
    stock = a.json()["classes"]["stock"]
    assert stock["proxy"] == "SPY"
    assert math.isfinite(stock["vol_pct"]) and stock["vol_pct"] > 0
    assert client.post("/api/projection/simulate", json={"years": 1}).status_code == 200


def test_projection_rejects_negative_seed(client):
    assert client.post("/api/projection/simulate", json={"years": 1, "seed": -1}).status_code == 422


def test_projection_api(client, provider):
    client.app.dependency_overrides[get_projection_service] = projection_as_of_today
    client.post(
        "/api/transactions",
        json={
            "asset_type": "stock",
            "symbol": "AAPL",
            "side": "buy",
            "trade_date": "2026-01-05",
            "quantity": 10,
            "price": 100,
        },
    )
    a = client.get("/api/projection/assumptions").json()
    assert a["classes"]["stock"]["weight_pct"] == pytest.approx(100)
    assert a["classes"]["crypto"]["proxy"] == "BTC-USD"
    assert a["classes"]["stock"]["vol_pct"] > 0

    res = client.post(
        "/api/projection/simulate",
        json={
            "years": 3,
            "monthly_contribution_krw": 500000,
            "simulations": 500,
            "target_krw": 1e8,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert [y["year"] for y in body["years"]] == [0, 1, 2, 3]
    assert body["used_return_pct"]["stock"] == 7.0
    assert 0 <= body["prob_target"] <= 100

    assert client.post("/api/projection/simulate", json={"years": 0}).status_code == 422
