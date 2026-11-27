"""One place that pins every service clock the API tests reach (ISSUE-051/054/062 and the
fourth one, a pretrade test that read `/api/rules/check` through an unpinned rule service).

A test module with a fixed-date fixture (`TODAY`) calls `pin_service_clocks(app, TODAY, tmp)`
from its autouse fixture instead of overriding services one by one. Every dependency that
builds a service with a `today` clock is overridden here, so a route added later through one of
them cannot fall back to the wall clock. `tests/test_clocks.py` checks that every `today`-taking
service built in `app/deps.py` is covered, so a new one fails until it is added here.
"""

from collections.abc import Callable
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data.provider import MarketDataProvider
from app.db.session import get_db
from app.deps import (
    get_artifacts_dir,
    get_benchmark_service,
    get_coach_service,
    get_corporate_action_service,
    get_forecast_service,
    get_learn_service,
    get_market_service,
    get_portfolio_service,
    get_prediction_service,
    get_projection_service,
    get_provider,
    get_rule_service,
    get_stress_service,
    get_transaction_service,
)
from app.services.benchmarks import BenchmarkService
from app.services.coach import CoachService
from app.services.corporate_actions import CorporateActionService
from app.services.events import EventService
from app.services.forecasts import ForecastService
from app.services.learn import LearnService
from app.services.market_data import MarketDataService
from app.services.portfolio import PortfolioService
from app.services.predictions import PredictionService
from app.services.projection import ProjectionService
from app.services.rules import RuleService
from app.services.stress import StressService
from app.services.transactions import TransactionService

# The `deps` builders whose service takes a `today` clock, overridden below. Kept as names so
# `tests/test_clocks.py` can compare them with what `app/deps.py` builds.
PINNED = (
    "get_transaction_service",
    "get_portfolio_service",
    "get_prediction_service",
    "get_forecast_service",
    "get_projection_service",
    "get_corporate_action_service",
    "get_benchmark_service",
    "get_rule_service",
    "get_coach_service",
    "get_learn_service",
    "get_stress_service",
)


def pin_service_clocks(
    app: FastAPI, today: date, artifacts_dir: Path | None = None
) -> Callable[[], date]:
    """Override every clocked service of `app` to run on `today`; returns the clock.

    `artifacts_dir` (usually `tmp_path`) keeps any forecast model out of the test. The coach
    and learn services get no forecaster, as in `app/deps.py`.
    """
    clock = lambda: today  # noqa: E731
    o = app.dependency_overrides
    if artifacts_dir is not None:
        o[get_artifacts_dir] = lambda: artifacts_dir

    def transactions(
        db: Session = Depends(get_db), market: MarketDataService = Depends(get_market_service)
    ) -> TransactionService:
        return TransactionService(db, market, today=clock)

    def portfolio(
        db: Session = Depends(get_db), market: MarketDataService = Depends(get_market_service)
    ) -> PortfolioService:
        return PortfolioService(db, market, today=clock)

    def predictions(
        market: MarketDataService = Depends(get_market_service),
        artifacts: Path = Depends(get_artifacts_dir),
    ) -> PredictionService:
        return PredictionService(market, artifacts, today=clock)

    def forecasts(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
        artifacts: Path = Depends(get_artifacts_dir),
    ) -> ForecastService:
        return ForecastService(db, market, p, artifacts, today=clock)

    def projection(
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
    ) -> ProjectionService:
        return ProjectionService(market, p, today=clock)

    def corporate_actions(
        db: Session = Depends(get_db), provider: MarketDataProvider = Depends(get_provider)
    ) -> CorporateActionService:
        return CorporateActionService(db, provider, today=clock)

    def benchmarks(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
    ) -> BenchmarkService:
        return BenchmarkService(db, market, p, today=clock)

    def rules(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
        f: ForecastService = Depends(get_forecast_service),
    ) -> RuleService:
        return RuleService(db, market, p, get_settings(), f, today=clock)

    def coach(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
        b: BenchmarkService = Depends(get_benchmark_service),
    ) -> CoachService:
        settings = get_settings()
        r = RuleService(db, market, p, settings, forecasts=None, today=clock)
        return CoachService(db, market, p, r, b, settings, today=clock)

    def learn(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        p: PortfolioService = Depends(get_portfolio_service),
        b: BenchmarkService = Depends(get_benchmark_service),
        provider: MarketDataProvider = Depends(get_provider),
    ) -> LearnService:
        settings = get_settings()
        r = RuleService(db, market, p, settings, forecasts=None, today=clock)
        c = CoachService(db, market, p, r, b, settings, today=clock)
        events = EventService(db, provider, today=clock, source="fake")
        return LearnService(db, c, r, events=events, settings=settings, today=clock)

    def stress(
        db: Session = Depends(get_db),
        market: MarketDataService = Depends(get_market_service),
        c: CoachService = Depends(get_coach_service),
    ) -> StressService:
        return StressService(db, market, c, today=clock)

    o[get_transaction_service] = transactions
    o[get_portfolio_service] = portfolio
    o[get_prediction_service] = predictions
    o[get_forecast_service] = forecasts
    o[get_projection_service] = projection
    o[get_corporate_action_service] = corporate_actions
    o[get_benchmark_service] = benchmarks
    o[get_rule_service] = rules
    o[get_coach_service] = coach
    o[get_learn_service] = learn
    o[get_stress_service] = stress
    return clock
