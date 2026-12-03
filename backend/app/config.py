from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.policy import DEFAULT_CONTENT_SECURITY_POLICY, deployment_problem

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings, overridable via environment variables prefixed with AM_."""

    # hide_input_in_errors: a validation error at startup names the field but never prints
    # the value, so a mistyped key, password hash or session secret cannot end up in a log.
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="AM_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'asset_manager.db').as_posix()}"
    artifacts_dir: Path = BACKEND_DIR / "artifacts"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:5174"]
    # Host header allow-list: blocks DNS-rebinding pages from reading the local API.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "[::1]"]
    # "fake" serves deterministic synthetic prices without network access.
    market_provider: Literal["yfinance", "fake"] = "yfinance"
    # Screenshot import. Without a key the SDK falls back to ANTHROPIC_API_KEY or an
    # `ant auth login` profile.
    anthropic_api_key: SecretStr | None = None
    import_model: str = "claude-opus-5-5"
    # Who reads screenshots: "ollama" (free local vision model, default), "claude" (paid API),
    # or "fake" (a fixed sample statement for demos and UI work).
    import_extractor: Literal["ollama", "claude", "fake"] = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5vl:7b"
    finnhub_api_key: SecretStr | None = None
    # Well-known investor holdings (services/gurus.py). SEC EDGAR rejects requests without a
    # declared User-Agent of the form "app-name contact@domain"; leave empty to skip 13F
    # investors (ARK needs nothing). The OpenFIGI key is optional and only raises rate limits.
    sec_user_agent: str = ""
    openfigi_api_key: str = ""
    # Comma-separated tickers my cash flows are replayed into (services/benchmarks.py).
    benchmarks: str = "ARKK,BRK-B,SPY,QQQ,BTC-USD"
    # US House trade disclosures (services/congress.py): batches of 60 PDFs one background
    # trigger works through back to back before stopping (a first visit has a year's backlog).
    congress_max_batches: int = Field(10, ge=1, le=100)

    # Real orders. Only the user turns this on; until then strategies leave paper records only.
    live_trading: bool = False
    # Risk limits (DECISIONS.md D-002). The drawdown limit can only be tightened: strategies
    # whose drawdown exceeds 20% are never adopted, and no setting may loosen that rule.
    risk_max_drawdown: Decimal = Field(Decimal("0.20"), gt=0, le=Decimal("0.20"))
    # Loss versus the previous day's equity that trips the kill switch.
    risk_daily_loss_limit: Decimal = Field(Decimal("0.03"), gt=0, lt=1)
    # One buy order as a share of equity, and optionally an absolute cap in KRW (the
    # smaller one applies).
    risk_max_order_fraction: Decimal = Field(Decimal("0.05"), gt=0, le=1)
    risk_max_order_krw: Decimal | None = Field(None, gt=0)
    risk_max_position_weight: Decimal = Field(Decimal("0.20"), gt=0, le=1)
    # Broad index funds (risk.INDEX_FUNDS, SPY) instead of the symbol cap above: a 500-stock
    # fund has no single-issuer risk (D-025). Can only be tightened (0 < x <= 0.80).
    risk_max_index_fund_weight: Decimal = Field(Decimal("0.80"), gt=0, le=Decimal("0.80"))
    # Share of equity each asset class may hold (STRATEGIES.md S1, registered before any
    # backtest). Together at most 1: the rest stays in cash, never borrowed. Changing them
    # changes the strategy, so STRATEGY_CONFIGS_TRIED goes up.
    strategy_budget_stock: Decimal = Field(Decimal("0.80"), ge=0, le=1)
    strategy_budget_crypto: Decimal = Field(Decimal("0.20"), ge=0, le=1)
    # Virtual starting capital of the paper account; unrelated to real holdings.
    paper_initial_capital_krw: Decimal = Field(Decimal("10000000"), gt=0)

    # --- Buy-more / stop-loss rule checks (app/strategy/rules.py, DECISIONS.md D-027) ---
    # The user's own rules, not signals. Percentages are of the average cost (trailing stop:
    # of the recent high); day counts are final bars (calendar days for coins, trading days
    # for stocks). Per-symbol targets are stored by the app, not here.
    rules_cut_loss_pct: Decimal = Field(Decimal("15"), gt=0, lt=100)
    rules_trailing_lookback_days: int = Field(60, ge=1)
    rules_trailing_drop_pct: Decimal = Field(Decimal("20"), gt=0, lt=100)
    rules_below_ma_days: int = Field(5, ge=1)
    rules_ma_long: int = Field(60, ge=2)
    rules_ma_short: int = Field(20, ge=2)
    # Two steps of 5% keep every add price above the 15% stop-loss (D-027 follow-up).
    rules_add_step_pct: Decimal = Field(Decimal("5"), gt=0, lt=100)
    rules_add_max_steps: int = Field(2, ge=0)
    rules_add_requires_above_ma_short: bool = True
    rules_target_weight_gap_pt: Decimal = Field(Decimal("5"), ge=0, lt=100)
    # Asset-class layer for coins, which move several times as much as stocks. Empty in
    # .env means "use the global value".
    rules_crypto_cut_loss_pct: Decimal | None = Field(Decimal("25"), gt=0, lt=100)
    rules_crypto_trailing_drop_pct: Decimal | None = Field(Decimal("30"), gt=0, lt=100)
    rules_crypto_add_step_pct: Decimal | None = Field(Decimal("8"), gt=0, lt=100)
    # Loss at the stop-loss price as a share of total assets above which the check warns.
    rules_max_risk_pct: Decimal = Field(Decimal("2.0"), gt=0, lt=100)

    @field_validator(
        "rules_crypto_cut_loss_pct",
        "rules_crypto_trailing_drop_pct",
        "rules_crypto_add_step_pct",
        mode="before",
    )
    @classmethod
    def _rules_blank_is_global(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @model_validator(mode="after")
    def _moving_averages_in_order(self) -> "Settings":
        # The short average must be the shorter window (ISSUE-089); equal is refused too. The
        # message names the settings only, never their values (hide_input_in_errors). Coins
        # have no moving-average settings of their own, so this is the only ordered pair.
        if self.rules_ma_short >= self.rules_ma_long:
            raise ValueError("AM_RULES_MA_SHORT must be less than AM_RULES_MA_LONG")
        return self

    # --- end of rule check settings ---

    # --- Portfolio coach policy defaults (app/strategy/coach.py, DECISIONS.md D-033) ---
    # Used only until the user saves a policy; not paper-trading limits (those are AM_RISK_*).
    # Coins together as a percent of equity, and the loss if every stop-loss fired at once as
    # a percent of total assets.
    coach_max_crypto_weight_pct: Decimal = Field(Decimal("30"), gt=0, lt=100)
    coach_max_total_risk_pct: Decimal = Field(Decimal("8"), gt=0, lt=100)

    # --- Deployment and access control (app/security/, DECISIONS.md D-035) ---
    # "production" turns on security headers and Secure cookies, turns /docs off, and refuses
    # to start unless the instance is a read-only demo or has a login (validator below).
    env: Literal["development", "production"] = "development"
    # Public demo: every write under /api is refused except the compute-only routes listed in
    # app/security/demo.py, and ticker routes only answer for the demo ledger's symbols.
    demo_mode: bool = False
    # A separate instance lent to one other person so they can enter their own holdings
    # (D-038): writable, with its own empty database. It always needs the login below, and it
    # cannot be a demo or place real orders (app/security/policy.py).
    guest_room: bool = False
    # Single-account login. The hash comes from `python -m app.security.hash_password`
    # (scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>); the secret signs session cookies and must be
    # at least 32 bytes. A hash without the secret refuses to start; without a hash there is
    # no login and /api is open, as in local development.
    auth_password_hash: SecretStr | None = None
    session_secret: SecretStr | None = None
    session_ttl_hours: int = Field(168, ge=1, le=24 * 90)
    # Wrong passwords one address may send inside the window before it gets 429.
    login_max_attempts: int = Field(5, ge=1, le=100)
    login_window_minutes: int = Field(15, ge=1, le=24 * 60)
    # /api requests one address may send per minute (0 = no limit; the demo sets a value).
    rate_limit_per_minute: int = Field(0, ge=0, le=100_000)
    # Header to read the client address from, e.g. CF-Connecting-IP behind Cloudflare Tunnel.
    # Empty: the socket peer. Name one only when every request passes through that proxy.
    client_ip_header: str = Field("", pattern=r"^[A-Za-z0-9-]*$")
    # Built frontend to serve (index.html + assets); unset in development (Vite serves it).
    static_dir: Path | None = None
    # Sent in production only. Adjust when the built frontend needs another source.
    content_security_policy: str = DEFAULT_CONTENT_SECURITY_POLICY

    @field_validator(
        "anthropic_api_key",
        "finnhub_api_key",
        "risk_max_order_krw",
        "auth_password_hash",
        "session_secret",
        "static_dir",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, v: object) -> object:
        # `AM_FINNHUB_API_KEY=` left empty in .env means "not configured". For static_dir this
        # matters twice over: an empty path would otherwise mean the working directory.
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("content_security_policy", mode="before")
    @classmethod
    def _blank_csp_is_default(cls, v: object) -> object:
        # An empty value must not switch the policy off.
        return DEFAULT_CONTENT_SECURITY_POLICY if isinstance(v, str) and not v.strip() else v

    @field_validator("live_trading", mode="before")
    @classmethod
    def _strict_bool(cls, v: object) -> object:
        # pydantic would read "1", "yes", "on" or "t" as true; only the literal word counts,
        # so a typo fails at startup instead of switching real orders on.
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.strip().lower() in ("true", "false"):
            return v.strip().lower() == "true"
        raise ValueError('AM_LIVE_TRADING must be "true" or "false"')

    @model_validator(mode="after")
    def _budgets_without_leverage(self) -> "Settings":
        if self.strategy_budget_stock + self.strategy_budget_crypto > 1:
            raise ValueError("AM_STRATEGY_BUDGET_STOCK + AM_STRATEGY_BUDGET_CRYPTO must be <= 1")
        return self

    @model_validator(mode="after")
    def _deployment_is_closed(self) -> "Settings":
        # Fail closed at startup (D-035): no public instance without the demo lock or a login,
        # and a demo never runs with real orders. The rules live in app/security/policy.py.
        problem = deployment_problem(
            production=self.env == "production",
            demo_mode=self.demo_mode,
            real_orders_enabled=self.live_trading,
            password_hash=_reveal(self.auth_password_hash),
            session_secret=_reveal(self.session_secret),
            guest_room=self.guest_room,
        )
        if problem:
            raise ValueError(problem)
        return self


def _reveal(secret: SecretStr | None) -> str | None:
    return None if secret is None else secret.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()
