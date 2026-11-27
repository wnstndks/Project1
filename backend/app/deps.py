from functools import lru_cache
from pathlib import Path

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data.congress_provider import CongressProvider, build_congress_provider
from app.data.fake_provider import FakeProvider
from app.data.guru_provider import (
    CusipResolver,
    GuruProvider,
    build_cusip_resolver,
    build_guru_provider,
)
from app.data.news_sources import FinnhubClient, GdeltClient
from app.data.provider import MarketDataProvider
from app.data.upbit_provider import RoutingProvider, UpbitProvider
from app.db.session import SessionLocal, get_db
from app.ml.sentiment import FinBertScorer, SentimentScorer
from app.services.benchmarks import BenchmarkService
from app.services.coach import CoachService
from app.services.congress import CongressService
from app.services.corporate_actions import CorporateActionService
from app.services.events import EventService
from app.services.forecasts import ForecastService, ForecastTraining
from app.services.fundamentals import FundamentalsService
from app.services.glossary import GlossaryService
from app.services.guru_compare import GuruCompareService
from app.services.gurus import GuruService
from app.services.learn import LearnService
from app.services.market_data import MarketDataService, QuoteCache
from app.services.news import NewsService, finbert_installed
from app.services.portfolio import PortfolioService
from app.services.predictions import PredictionService, TrainingJobs
from app.services.projection import ProjectionService
from app.services.rules import RuleService
from app.services.screenshot_extractor import (
    ClaudeExtractor,
    FakeExtractor,
    HoldingsExtractor,
    OllamaExtractor,
)
from app.services.statement_import import StatementImportService
from app.services.stress import StressService
from app.services.transactions import TransactionService


@lru_cache
def get_provider() -> MarketDataProvider:
    if get_settings().market_provider == "fake":
        return FakeProvider()
    from app.data.yfinance_provider import YFinanceProvider

    # Upbit KRW markets ("KRW-BTC") come from Upbit, everything else from yfinance.
    return RoutingProvider(YFinanceProvider(), UpbitProvider())


@lru_cache
def get_quote_cache() -> QuoteCache:
    return QuoteCache()


def get_market_service(
    db: Session = Depends(get_db),
    provider: MarketDataProvider = Depends(get_provider),
    quote_cache: QuoteCache = Depends(get_quote_cache),
) -> MarketDataService:
    return MarketDataService(db, provider, quote_cache)


def get_transaction_service(
    db: Session = Depends(get_db), market: MarketDataService = Depends(get_market_service)
) -> TransactionService:
    return TransactionService(db, market)


def get_portfolio_service(
    db: Session = Depends(get_db), market: MarketDataService = Depends(get_market_service)
) -> PortfolioService:
    return PortfolioService(db, market)


def get_artifacts_dir() -> Path:
    return get_settings().artifacts_dir


@lru_cache
def get_training_jobs() -> TrainingJobs:
    return TrainingJobs()


def get_prediction_service(
    market: MarketDataService = Depends(get_market_service),
    artifacts_dir: Path = Depends(get_artifacts_dir),
) -> PredictionService:
    return PredictionService(market, artifacts_dir)


def get_session_factory():
    """Sessions for background jobs, which outlive the request's session."""
    return SessionLocal


@lru_cache
def get_forecast_training() -> ForecastTraining:
    return ForecastTraining()


def get_forecast_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    artifacts_dir: Path = Depends(get_artifacts_dir),
) -> ForecastService:
    return ForecastService(db, market, portfolio, artifacts_dir)


def get_projection_service(
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
) -> ProjectionService:
    return ProjectionService(market, portfolio)


@lru_cache
def get_extractor() -> HoldingsExtractor:
    settings = get_settings()
    if settings.import_extractor == "fake":
        return FakeExtractor()
    if settings.import_extractor == "ollama":
        return OllamaExtractor(settings.ollama_model, settings.ollama_url)
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    return ClaudeExtractor(settings.import_model, api_key=key)


def get_corporate_action_service(
    db: Session = Depends(get_db), provider: MarketDataProvider = Depends(get_provider)
) -> CorporateActionService:
    return CorporateActionService(db, provider)


def get_import_service(
    extractor: HoldingsExtractor = Depends(get_extractor),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    transactions: TransactionService = Depends(get_transaction_service),
) -> StatementImportService:
    return StatementImportService(extractor, market, portfolio, transactions)


@lru_cache
def get_gdelt() -> GdeltClient:
    return GdeltClient()


@lru_cache
def get_finnhub() -> FinnhubClient | None:
    key = get_settings().finnhub_api_key
    return FinnhubClient(key.get_secret_value()) if key else None


@lru_cache
def get_scorer() -> SentimentScorer | None:
    """FinBERT, or None where its libraries are not installed (the deployment image leaves
    out torch and transformers, D-035). The news service then skips headline scoring and
    reports `sentiment_enabled=False`; no stand-in scorer is used."""
    return FinBertScorer() if finbert_installed() else None


def get_news_service(
    db: Session = Depends(get_db),
    provider: MarketDataProvider = Depends(get_provider),
    gdelt: GdeltClient = Depends(get_gdelt),
    finnhub: FinnhubClient | None = Depends(get_finnhub),
    scorer: SentimentScorer | None = Depends(get_scorer),
) -> NewsService:
    return NewsService(db, provider, gdelt, finnhub, scorer)


# --- Well-known investors (services/gurus.py) and "same money" benchmarks ---------------------


@lru_cache
def get_guru_provider() -> GuruProvider:
    return build_guru_provider(get_settings().sec_user_agent)


@lru_cache
def get_cusip_resolver() -> CusipResolver | None:
    return build_cusip_resolver(get_settings().openfigi_api_key)


def get_sec_configured() -> bool:
    """13F filers are only fetched when EDGAR's required User-Agent is set."""
    return bool(get_settings().sec_user_agent.strip())


def get_guru_service(
    db: Session = Depends(get_db),
    provider: GuruProvider = Depends(get_guru_provider),
    resolver: CusipResolver | None = Depends(get_cusip_resolver),
    sec_configured: bool = Depends(get_sec_configured),
) -> GuruService:
    return GuruService(db, provider, resolver, sec_configured=sec_configured)


def get_guru_compare_service(
    gurus: GuruService = Depends(get_guru_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
) -> GuruCompareService:
    return GuruCompareService(gurus, portfolio)


# --- US House members' trade disclosures (services/congress.py) -------------------------------


@lru_cache
def get_congress_provider() -> CongressProvider:
    return build_congress_provider()


def get_congress_max_batches() -> int:
    return get_settings().congress_max_batches


def get_congress_service(
    db: Session = Depends(get_db),
    provider: CongressProvider = Depends(get_congress_provider),
    max_batches: int = Depends(get_congress_max_batches),
) -> CongressService:
    return CongressService(db, provider, max_batches=max_batches)


def get_benchmark_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
) -> BenchmarkService:
    return BenchmarkService(db, market, portfolio)


def get_rule_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    forecasts: ForecastService = Depends(get_forecast_service),
) -> RuleService:
    return RuleService(db, market, portfolio, get_settings(), forecasts)


def get_coach_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    benchmarks: BenchmarkService = Depends(get_benchmark_service),
) -> CoachService:
    settings = get_settings()
    # No forecaster: the coach reads rule results without running inference (D-033).
    rules = RuleService(db, market, portfolio, settings, forecasts=None)
    return CoachService(db, market, portfolio, rules, benchmarks, settings)


def get_stress_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    coach: CoachService = Depends(get_coach_service),
) -> StressService:
    """Past crashes applied to today's holdings (plan M-B), on the coach's holding values
    and policy."""
    return StressService(db, market, coach)


def get_learn_service(
    db: Session = Depends(get_db),
    market: MarketDataService = Depends(get_market_service),
    portfolio: PortfolioService = Depends(get_portfolio_service),
    benchmarks: BenchmarkService = Depends(get_benchmark_service),
    provider: MarketDataProvider = Depends(get_provider),
) -> LearnService:
    """The learn coach (D-034) on top of the same coach and rule services as `/coach`
    (no forecast inference), plus the earnings / ex-dividend calendar of the held stocks,
    which the same market provider supplies (fake when `AM_MARKET_PROVIDER=fake`)."""
    settings = get_settings()
    rules = RuleService(db, market, portfolio, settings, forecasts=None)
    coach = CoachService(db, market, portfolio, rules, benchmarks, settings)
    source = "fake" if settings.market_provider == "fake" else "yfinance"
    events = EventService(db, provider, source=source)
    return LearnService(db, coach, rules, events=events, settings=settings)


def get_glossary_service(
    portfolio: PortfolioService = Depends(get_portfolio_service),
    benchmarks: BenchmarkService = Depends(get_benchmark_service),
    coach: CoachService = Depends(get_coach_service),
    stress: StressService = Depends(get_stress_service),
) -> GlossaryService:
    """The glossary cards and their "내 돈으로 보면" lines (plan L-2), built from the same
    portfolio, benchmark, coach and stress services as their own pages."""
    return GlossaryService(portfolio, benchmarks, coach, stress)


def get_fundamentals_service(
    db: Session = Depends(get_db), provider: MarketDataProvider = Depends(get_provider)
) -> FundamentalsService:
    """Published company figures per stock (D-036), cached in the `fundamentals` table. The
    same market provider supplies them (synthetic ones when `AM_MARKET_PROVIDER=fake`)."""
    return FundamentalsService(db, provider)
