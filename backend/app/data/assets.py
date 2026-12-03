"""Supported assets and symbol normalization.

Only four coins are supported by design. Stocks are any US ticker.
"""

import re
from datetime import date

from app.db.models import AssetType

CRYPTO_ASSETS: dict[str, str] = {
    "BTC-USD": "Bitcoin",
    "ETH-USD": "Ethereum",
    "XRP-USD": "XRP",
    "SOL-USD": "Solana",
}

# Upbit KRW market for each supported coin (prices include the "kimchi premium").
UPBIT_MARKETS: dict[str, str] = {
    "BTC-USD": "KRW-BTC",
    "ETH-USD": "KRW-ETH",
    "XRP-USD": "KRW-XRP",
    "SOL-USD": "KRW-SOL",
}

# yfinance symbol for the USD/KRW exchange rate (KRW per 1 USD).
FX_USDKRW = "KRW=X"
# First daily bar Yahoo has for KRW=X (checked 2026-11 with a full-history fetch). Anything
# converted to won before this date has no rate in `price_bars`: era checks on the long
# index histories stay in USD before it instead of inventing a rate. The series also has a
# 26-day hole (no bars 2008-08-01..2008-08-25), so the strict FX loader refuses any window
# that spans August 2008.
FX_USDKRW_FIRST = date(2003, 12, 1)

# Long index histories for internal research only (strategy checks across eras, stress
# scenarios; plan M). Fetched through `MarketDataService.get_history` into `price_bars` like
# any series, but never accepted from users: `normalize_symbol` rejects "^", so no API path
# can name them. An index is a reference series, not something an account can buy
# (`is_reference_index`, used by `strategy.backtest.instrument`). Value: name, first Yahoo
# bar (checked 2026-11).
INTERNAL_INDEXES: dict[str, tuple[str, date]] = {
    "^GSPC": ("S&P 500", date(1927, 12, 30)),
    "^IXIC": ("Nasdaq Composite", date(1971, 2, 5)),
    "^NDX": ("Nasdaq-100", date(1985, 10, 1)),
}

_STOCK_SYMBOL = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


class UnsupportedSymbolError(ValueError):
    pass


def normalize_symbol(asset_type: AssetType, symbol: str) -> str:
    """Return the canonical provider symbol, e.g. "btc" -> "BTC-USD", " aapl " -> "AAPL"."""
    s = symbol.strip().upper()
    if asset_type == AssetType.CRYPTO:
        if not s.endswith("-USD"):
            s = f"{s}-USD"
        if s not in CRYPTO_ASSETS:
            supported = ", ".join(k.removesuffix("-USD") for k in CRYPTO_ASSETS)
            raise UnsupportedSymbolError(f"Unsupported coin '{symbol}'. Supported: {supported}")
        return s

    if s.endswith("-USD") or not _STOCK_SYMBOL.match(s):
        raise UnsupportedSymbolError(f"Invalid stock symbol '{symbol}'")
    return s


def resolve_symbol(raw: str) -> str:
    """Guess the asset type from user input ("AAPL", "btc", "SOL-USD") and normalize it."""
    s = raw.strip().upper()
    if s in UPBIT_MARKETS.values():
        return s  # an Upbit KRW market, e.g. "KRW-BTC"
    is_crypto = s.endswith("-USD") or f"{s}-USD" in CRYPTO_ASSETS
    return normalize_symbol(AssetType.CRYPTO if is_crypto else AssetType.STOCK, s)


def asset_type_of(symbol: str) -> AssetType:
    is_coin = symbol in CRYPTO_ASSETS or symbol in UPBIT_MARKETS.values()
    return AssetType.CRYPTO if is_coin else AssetType.STOCK


def base_symbol(symbol: str) -> str:
    """The canonical symbol for an Upbit market: "KRW-BTC" -> "BTC-USD"."""
    for base, market in UPBIT_MARKETS.items():
        if market == symbol:
            return base
    return symbol


def trades_every_day(symbol: str) -> bool:
    """Coins trade 24/7, so their daily bars include weekends; stocks do not.

    Any yfinance "-USD" pair counts: the forecaster trains on more coins than the four
    users can hold.
    """
    return symbol.endswith("-USD") or symbol in UPBIT_MARKETS.values()


def is_reference_index(symbol: str) -> bool:
    """A Yahoo index (`^GSPC`, any "^" symbol): a price series to compare with, which no
    account can buy or sell. Backtests must not fill orders in it as if it were a stock."""
    return symbol.startswith("^")


def is_built_in_symbol(symbol: str) -> bool:
    """A series the app itself relies on and that is known to exist: the USD/KRW rate, the
    four coins, their Upbit won markets and the internal indexes. When the provider answers
    nothing for one of these, the provider failed; the symbol is not unknown (ISSUE-084)."""
    return (
        symbol == FX_USDKRW
        or symbol in CRYPTO_ASSETS
        or symbol in UPBIT_MARKETS.values()
        or symbol in INTERNAL_INDEXES
    )


def has_fundamentals(symbol: str) -> bool:
    """Whether the asset can have financial statements (DECISIONS.md D-036).

    False for coins (`BTC-USD`), Upbit markets (`KRW-BTC`), FX pairs (`KRW=X`) and indices
    (`^GSPC`): providers answer None for these without a network request. True does not
    promise data (an ETF has a price but no income statement).
    """
    return not (trades_every_day(symbol) or symbol.startswith(("KRW-", "^")) or "=" in symbol)
