"""Plain-Korean descriptions of what a holding is: a stock (with its sector), an ETF, a coin.

Static and offline. The ETF catalog lists US ETFs that young Korean investors commonly hold;
every entry was checked against the issuer's own fund page (`source_url`, month `checked`)
for the tracked index or asset and the daily leverage. Funds that could not be checked there
are left out rather than described from memory. A holding that is not listed gets no line
(`one_line_ko=None`): the screen shows the badge only and does not guess.

The sector map keys are the exact `sector` strings Yahoo returns in `Ticker.info` (read by
`yfinance_provider` into `Fundamentals.sector`), checked against live responses in 2026-11.

Wording rules (CLAUDE.md, the learning coach): facts only, no judgement words, no banned
words; leveraged and inverse funds always say that the multiple is reset every day.
"""

import re
from dataclasses import dataclass
from typing import Literal, get_args

from app.data.assets import CRYPTO_ASSETS, UPBIT_MARKETS

EtfKind = Literal[
    "broad_index",
    "dividend",
    "sector",
    "theme",
    "bond",
    "commodity",
    "crypto",
    "leveraged",
    "inverse",
]
AssetKind = Literal["stock", "etf", "coin"]

ETF_KINDS: tuple[str, ...] = get_args(EtfKind)
ONE_LINE_MAX = 40
CAUTION_MAX = 60

# Leveraged and inverse funds: the same caution everywhere. It names the loss, not "a
# different return" (read as "could earn more" in the persona review): with a daily reset,
# an index that swings and comes back to where it started leaves the fund below its start.
_DAILY_RESET = "매일 {m}배수를 다시 맞춰서, 오래 들면 지수가 제자리여도 손해가 날 수 있어요"


@dataclass(frozen=True)
class EtfInfo:
    symbol: str
    name_ko: str  # short Korean name for a holdings row
    one_line_ko: str  # <= ONE_LINE_MAX characters, a plain sentence
    kind: EtfKind
    tracks: str  # the index or asset, as the issuer names it
    leverage: float  # daily multiple: 1.0 plain, 3.0 = 3x daily, -1.0 = inverse daily
    issuer: str
    source_url: str  # the issuer page the entry was checked against
    checked: str  # YYYY-MM
    caution_ko: str | None = None  # required for leveraged/inverse: the daily reset
    former_symbols: tuple[str, ...] = ()  # old tickers of the same fund (renamed listings)

    @property
    def short_ko(self) -> str:
        """`name_ko` without the trailing "(issuer)" that tells same-index funds apart:
        "미국 배당주 ETF (슈왑)" -> "미국 배당주 ETF". For narrow screens."""
        return re.sub(r"\s*\([^)]*\)$", "", self.name_ko)


def _reset(multiple: float) -> str:
    return _DAILY_RESET.format(m="" if multiple > 0 else "반대 방향 ")


_C = "2026-11"
_SSGA = "State Street (SPDR)"
_ISH = "BlackRock (iShares)"
_VG = "Vanguard"
_PRO = "ProShares"
_DX = "Direxion"
_JPM = "J.P. Morgan Asset Management"


def _vg(fund_id: str) -> str:
    return f"https://workplace.vanguard.com/investments/product-details/fund/{fund_id}"


def _ps(ticker: str) -> str:
    return f"https://www.proshares.com/our-etfs/leveraged-and-inverse/{ticker}"


_DX_SEMI = "https://www.direxion.com/product/daily-semiconductor-bull-bear-3x-etfs"

ETFS: tuple[EtfInfo, ...] = (
    # Broad index
    EtfInfo(
        "SPY",
        "S&P500 ETF (SPDR)",
        "미국 대형주 500개를 한 번에 담은 ETF",
        "broad_index",
        "S&P 500 Index",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/spdr-sp-500-etf-trust-spy",
        _C,
    ),
    EtfInfo(
        "VOO",
        "S&P500 ETF (뱅가드)",
        "미국 대형주 500개를 한 번에 담은 ETF",
        "broad_index",
        "S&P 500 Index",
        1.0,
        _VG,
        _vg("0968"),
        _C,
    ),
    EtfInfo(
        "IVV",
        "S&P500 ETF (아이셰어즈)",
        "미국 대형주 500개를 한 번에 담은 ETF",
        "broad_index",
        "S&P 500 Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf",
        _C,
    ),
    EtfInfo(
        "SPYM",
        "S&P500 ETF (SPDR 포트폴리오)",
        "미국 대형주 500개를 한 번에 담은 ETF",
        "broad_index",
        "S&P 500 Index",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/spdr-portfolio-sp-500-etf-splg",
        _C,
        former_symbols=("SPLG",),
    ),
    EtfInfo(
        "VTI",
        "미국 전체 주식 ETF",
        "미국 주식시장 거의 전부를 한 번에 담은 ETF",
        "broad_index",
        "Morningstar US Total Market Index",
        1.0,
        _VG,
        _vg("0970"),
        _C,
    ),
    EtfInfo(
        "VT",
        "전 세계 주식 ETF",
        "미국을 포함한 전 세계 주식을 한 번에 담은 ETF",
        "broad_index",
        "FTSE Global All Cap Index",
        1.0,
        _VG,
        _vg("3141"),
        _C,
    ),
    EtfInfo(
        "VXUS",
        "미국 밖 세계 주식 ETF",
        "미국을 뺀 전 세계 주식을 한 번에 담은 ETF",
        "broad_index",
        "FTSE Global All Cap ex US Index",
        1.0,
        _VG,
        _vg("3369"),
        _C,
    ),
    EtfInfo(
        "QQQ",
        "나스닥100 ETF",
        "나스닥에 상장된 큰 회사 100개를 담은 ETF",
        "broad_index",
        "Nasdaq-100 Index",
        1.0,
        "Invesco",
        "https://www.invesco.com/qqq-etf/en/home.html",
        _C,
    ),
    EtfInfo(
        "QQQM",
        "나스닥100 ETF (QQQM)",
        "나스닥에 상장된 큰 회사 100개를 담은 ETF",
        "broad_index",
        "Nasdaq-100 Index",
        1.0,
        "Invesco",
        "https://www.invesco.com/us-rest/contentdetail?contentId=5b4d8e58e0737710VgnVCM1000006e36b50aRCRD&dnsName=us",
        _C,
    ),
    EtfInfo(
        "DIA",
        "다우존스 ETF",
        "미국 대표 회사 30개로 만든 다우 지수를 담은 ETF",
        "broad_index",
        "Dow Jones Industrial Average",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/spdr-dow-jones-industrial-average-etf-trust-dia",
        _C,
    ),
    EtfInfo(
        "IWM",
        "러셀2000 ETF",
        "미국 중소형주 약 2000개를 담은 ETF",
        "broad_index",
        "Russell 2000 Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239710/ishares-russell-2000-etf",
        _C,
    ),
    # Dividend
    EtfInfo(
        "SCHD",
        "미국 배당주 ETF (슈왑)",
        "배당을 꾸준히 준 미국 회사 100개를 담은 ETF",
        "dividend",
        "Dow Jones U.S. Dividend 100 Index",
        1.0,
        "Charles Schwab",
        "https://www.schwab.wallst.com/Prospect/Research/etfs/summary.asp?symbol=SCHD",
        _C,
    ),
    EtfInfo(
        "JEPI",
        "미국 대형주 옵션 매도 ETF (JP모건)",
        "운용역이 고른 미국 대형주에 옵션을 팔아 매달 분배금을 주는 ETF",
        "dividend",
        "Actively managed; S&P 500 call options for monthly income",
        1.0,
        _JPM,
        "https://am.jpmorgan.com/us/en/asset-management/adv/products/jpmorgan-equity-premium-income-etf-etf-shares-46641q332",
        _C,
    ),
    EtfInfo(
        "JEPQ",
        "나스닥 대형주 옵션 매도 ETF (JP모건)",
        "운용역이 고른 나스닥 대형주에 옵션을 팔아 매달 분배금을 주는 ETF",
        "dividend",
        "Actively managed; Nasdaq-100 call options for monthly income",
        1.0,
        _JPM,
        "https://am.jpmorgan.com/us/en/asset-management/adv/products/jpmorgan-nasdaq-equity-premium-income-etf-etf-shares-46654q203",
        _C,
    ),
    EtfInfo(
        "VIG",
        "배당 성장 ETF (뱅가드)",
        "배당을 해마다 늘려 온 미국 회사들을 담은 ETF",
        "dividend",
        "S&P U.S. Dividend Growers Index",
        1.0,
        _VG,
        _vg("0920"),
        _C,
    ),
    EtfInfo(
        "DGRO",
        "배당 성장 ETF (아이셰어즈)",
        "배당을 늘려 온 미국 회사들을 담은 ETF",
        "dividend",
        "Morningstar US Dividend Growth Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/264623/ishares-core-dividend-growth-etf",
        _C,
    ),
    # Sector and theme
    EtfInfo(
        "SOXX",
        "반도체 ETF (아이셰어즈)",
        "미국에 상장된 반도체 회사들을 담은 ETF",
        "sector",
        "NYSE Semiconductor Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239705/ishares-phlx-semiconductor-etf",
        _C,
    ),
    EtfInfo(
        "SMH",
        "반도체 ETF (반에크)",
        "미국에 상장된 반도체 회사 25개를 담은 ETF",
        "sector",
        "MVIS US Listed Semiconductor 25 Index",
        1.0,
        "VanEck",
        "https://www.vaneck.com/us/en/investments/semiconductor-etf-smh/",
        _C,
    ),
    EtfInfo(
        "XLK",
        "미국 기술주 ETF",
        "S&P500 안의 기술 업종 회사들을 담은 ETF",
        "sector",
        "Technology Select Sector Index",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/technology-select-sector-spdr-fund-xlk",
        _C,
    ),
    EtfInfo(
        "XLF",
        "미국 금융주 ETF",
        "S&P500 안의 은행·보험 같은 금융 회사들을 담은 ETF",
        "sector",
        "Financial Select Sector Index",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/financial-select-sector-spdr-fund-xlf",
        _C,
    ),
    EtfInfo(
        "XLE",
        "미국 에너지주 ETF",
        "S&P500 안의 석유·가스 회사들을 담은 ETF",
        "sector",
        "Energy Select Sector Index",
        1.0,
        _SSGA,
        "https://www.ssga.com/us/en/intermediary/etfs/energy-select-sector-spdr-fund-xle",
        _C,
    ),
    EtfInfo(
        "VNQ",
        "미국 부동산 리츠 ETF",
        "건물·창고 등을 빌려주는 미국 부동산 회사들을 담은 ETF",
        "sector",
        "Real Estate Spliced Index",
        1.0,
        _VG,
        _vg("0986"),
        _C,
    ),
    EtfInfo(
        "ARKK",
        "혁신 기술주 ETF (아크)",
        "운용역이 혁신 기술 회사를 직접 골라 담는 ETF",
        "theme",
        "Actively managed (no index): disruptive innovation equities",
        1.0,
        "ARK Invest",
        "https://www.ark-funds.com/funds/arkk",
        _C,
    ),
    # Bonds
    EtfInfo(
        "TLT",
        "미국 장기 국채 ETF",
        "만기 20년 넘는 미국 국채를 담은 ETF",
        "bond",
        "ICE US Treasury 20+ Year Bond Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239454/ishares-20-year-treasury-bond-etf",
        _C,
    ),
    EtfInfo(
        "SHY",
        "미국 단기 국채 ETF",
        "만기 1~3년인 미국 국채를 담은 ETF",
        "bond",
        "ICE U.S. Treasury 1-3 Year Bond Index",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239452/ishares-13-year-treasury-bond-etf",
        _C,
    ),
    EtfInfo(
        "BND",
        "미국 채권 전체 ETF",
        "미국 국채·회사채 등 채권 전체를 담은 ETF",
        "bond",
        "Bloomberg U.S. Aggregate Float Adjusted Index",
        1.0,
        _VG,
        _vg("0928"),
        _C,
    ),
    # Commodities
    EtfInfo(
        "GLD",
        "금 ETF (SPDR)",
        "금값을 따라가도록 실제 금을 보관하는 ETF",
        "commodity",
        "Gold bullion (LBMA Gold Price PM)",
        1.0,
        _SSGA,
        "https://www.spdrgoldshares.com/usa/gld/",
        _C,
    ),
    EtfInfo(
        "IAU",
        "금 ETF (아이셰어즈)",
        "금값을 따라가도록 실제 금을 보관하는 ETF",
        "commodity",
        "Gold bullion (LBMA Gold Price)",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/239561/ishares-gold-trust-fund",
        _C,
    ),
    # Crypto spot
    EtfInfo(
        "IBIT",
        "비트코인 현물 ETF",
        "비트코인 가격을 따라가는 ETF",
        "crypto",
        "Bitcoin (CME CF Bitcoin Reference Rate - New York Variant)",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/333011/ishares-bitcoin-trust-etf",
        _C,
    ),
    EtfInfo(
        "ETHA",
        "이더리움 현물 ETF",
        "이더리움 가격을 따라가는 ETF",
        "crypto",
        "Ether (CME CF Ether Dollar Reference Rate - New York Variant)",
        1.0,
        _ISH,
        "https://www.ishares.com/us/products/337614/ishares-ethereum-trust-etf",
        _C,
    ),
    # Leveraged and inverse (daily multiples)
    EtfInfo(
        "TQQQ",
        "나스닥100 3배 ETF",
        "나스닥100의 하루 움직임을 3배로 따라가는 ETF",
        "leveraged",
        "Nasdaq-100 Index",
        3.0,
        _PRO,
        _ps("tqqq"),
        _C,
        caution_ko=_reset(3.0),
    ),
    EtfInfo(
        "SQQQ",
        "나스닥100 반대 3배 ETF",
        "나스닥100의 하루 움직임을 반대로 3배 따라가는 ETF",
        "inverse",
        "Nasdaq-100 Index",
        -3.0,
        _PRO,
        _ps("sqqq"),
        _C,
        caution_ko=_reset(-3.0),
    ),
    EtfInfo(
        "QLD",
        "나스닥100 2배 ETF",
        "나스닥100의 하루 움직임을 2배로 따라가는 ETF",
        "leveraged",
        "Nasdaq-100 Index",
        2.0,
        _PRO,
        _ps("qld"),
        _C,
        caution_ko=_reset(2.0),
    ),
    EtfInfo(
        "UPRO",
        "S&P500 3배 ETF",
        "S&P500의 하루 움직임을 3배로 따라가는 ETF",
        "leveraged",
        "S&P 500 Index",
        3.0,
        _PRO,
        _ps("upro"),
        _C,
        caution_ko=_reset(3.0),
    ),
    EtfInfo(
        "SSO",
        "S&P500 2배 ETF",
        "S&P500의 하루 움직임을 2배로 따라가는 ETF",
        "leveraged",
        "S&P 500 Index",
        2.0,
        _PRO,
        _ps("sso"),
        _C,
        caution_ko=_reset(2.0),
    ),
    EtfInfo(
        "SOXL",
        "반도체 3배 ETF",
        "반도체 지수의 하루 움직임을 3배로 따라가는 ETF",
        "leveraged",
        "NYSE Semiconductor Index",
        3.0,
        _DX,
        _DX_SEMI,
        _C,
        caution_ko=_reset(3.0),
    ),
    EtfInfo(
        "SOXS",
        "반도체 반대 3배 ETF",
        "반도체 지수의 하루 움직임을 반대로 3배 따라가는 ETF",
        "inverse",
        "NYSE Semiconductor Index",
        -3.0,
        _DX,
        _DX_SEMI,
        _C,
        caution_ko=_reset(-3.0),
    ),
)

_BY_SYMBOL: dict[str, EtfInfo] = {}
for _etf in ETFS:
    for _s in (_etf.symbol, *_etf.former_symbols):
        _BY_SYMBOL[_s] = _etf


def etf_info(symbol: str) -> EtfInfo | None:
    """The catalog entry of an ETF ticker (or a former ticker of the same fund)."""
    return _BY_SYMBOL.get(symbol.strip().upper())


# --- Stock sectors -------------------------------------------------------------------------


@dataclass(frozen=True)
class SectorInfo:
    name_ko: str
    one_line_ko: str  # <= ONE_LINE_MAX characters


# Keys: Yahoo `info["sector"]` exactly (11 values, checked against live responses 2026-11).
SECTORS: dict[str, SectorInfo] = {
    "Technology": SectorInfo("기술", "반도체·소프트웨어·컴퓨터를 만드는 회사들"),
    "Communication Services": SectorInfo("통신·미디어", "인터넷 검색·SNS·게임·통신 회사들"),
    "Consumer Cyclical": SectorInfo("경기소비재", "자동차·쇼핑·여행 등 경기를 타는 소비 분야"),
    "Consumer Defensive": SectorInfo(
        "필수소비재", "음식·생활용품처럼 늘 사는 물건을 만드는 회사들"
    ),
    "Healthcare": SectorInfo("헬스케어", "약·의료기기·병원 관련 회사들"),
    "Financial Services": SectorInfo("금융", "은행·보험·카드·증권 회사들"),
    "Industrials": SectorInfo("산업재", "기계·항공·운송·건설 회사들"),
    "Energy": SectorInfo("에너지", "석유·가스를 찾고 만들고 파는 회사들"),
    "Utilities": SectorInfo("유틸리티", "전기·가스·수도를 공급하는 회사들"),
    "Real Estate": SectorInfo("부동산", "건물·창고·데이터센터를 빌려주는 회사들"),
    "Basic Materials": SectorInfo("소재", "화학·철강·금속 같은 원자재를 만드는 회사들"),
}


def sector_info(sector: str | None) -> SectorInfo | None:
    return SECTORS.get(sector.strip()) if sector else None


# --- Coins ---------------------------------------------------------------------------------

COIN_LINES: dict[str, str] = {
    "BTC-USD": "가장 먼저 만들어진 코인, 비트코인",
    "ETH-USD": "이더리움 네트워크에서 쓰는 코인",
    "XRP-USD": "XRP 레저 네트워크에서 쓰는 코인",
    "SOL-USD": "솔라나 네트워크에서 쓰는 코인",
}

KIND_LABELS_KO: dict[str, str] = {"stock": "주식", "etf": "ETF", "coin": "코인"}

_UPBIT_TO_BASE = {market: base for base, market in UPBIT_MARKETS.items()}


def asset_kind(symbol: str, *, is_etf: bool | None = None) -> AssetKind:
    """Stock, ETF or coin. Coins: the allow-list (`BTC-USD`) and Upbit markets (`KRW-*`).
    ETF: listed in the catalog, or `is_etf=True` from the provider (Yahoo quoteType). The
    catalog wins over `is_etf=False` since its entries were checked against the issuer."""
    s = symbol.strip().upper()
    if s in CRYPTO_ASSETS or s in _UPBIT_TO_BASE or s.startswith("KRW-"):
        return "coin"
    if s in _BY_SYMBOL or is_etf:
        return "etf"
    return "stock"


def describe(
    symbol: str, sector: str | None, *, is_etf: bool | None = None
) -> tuple[AssetKind, str, str | None]:
    """(kind, badge label, one plain line or None) for a holdings row.

    None means "nothing checked to say": an ETF outside the catalog, a stock whose sector is
    unknown or not one of Yahoo's eleven, a coin outside the allow-list."""
    s = symbol.strip().upper()
    kind = asset_kind(s, is_etf=is_etf)
    label = KIND_LABELS_KO[kind]
    if kind == "coin":
        return kind, label, COIN_LINES.get(_UPBIT_TO_BASE.get(s, s))
    if kind == "etf":
        info = _BY_SYMBOL.get(s)
        return kind, label, info.one_line_ko if info else None
    sec = sector_info(sector)
    return kind, label, f"{sec.name_ko} 업종 · {sec.one_line_ko}" if sec else None
