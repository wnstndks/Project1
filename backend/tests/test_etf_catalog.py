"""The static ETF catalog, the Korean sector map and the stock/ETF/coin helpers."""

import re

import pytest

from app.data import etf_catalog as cat
from app.data.assets import CRYPTO_ASSETS, UPBIT_MARKETS
from app.learn.model import BANNED_PATTERN, GRADE_PATTERN

# Judgement words a description of what an asset is must not use (on top of the banned and
# grade words shared with the learning coach).
JUDGEMENT = re.compile(r"좋은|좋아요|나쁜|괜찮|안전|추천|유망|인기|저평가|고평가|싸다|비싸다|▲|▼")
YAHOO_SECTORS = {
    "Technology",
    "Communication Services",
    "Consumer Cyclical",
    "Consumer Defensive",
    "Healthcare",
    "Financial Services",
    "Industrials",
    "Energy",
    "Utilities",
    "Real Estate",
    "Basic Materials",
}


def _texts() -> list[str]:
    out: list[str] = []
    for e in cat.ETFS:
        out += [e.name_ko, e.short_ko, e.one_line_ko, e.caution_ko or ""]
    for s in cat.SECTORS.values():
        out += [s.name_ko, s.one_line_ko]
    out += list(cat.COIN_LINES.values())
    return out


def test_symbols_unique_including_former_tickers():
    seen = [s for e in cat.ETFS for s in (e.symbol, *e.former_symbols)]
    assert len(seen) == len(set(seen))
    assert all(s == s.strip().upper() for s in seen)
    assert len(cat.ETFS) >= 35


def test_fields_valid():
    for e in cat.ETFS:
        assert e.kind in cat.ETF_KINDS, e.symbol
        assert e.source_url.startswith("https://"), e.symbol
        assert re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", e.checked), e.symbol
        assert 0 < len(e.one_line_ko) <= cat.ONE_LINE_MAX, e.symbol
        assert e.one_line_ko.endswith("ETF"), e.symbol
        assert e.tracks and e.issuer and e.name_ko, e.symbol


def test_leverage_matches_kind():
    for e in cat.ETFS:
        if e.kind == "leveraged":
            assert e.leverage > 1, e.symbol
        elif e.kind == "inverse":
            assert e.leverage < 0, e.symbol
        else:
            assert e.leverage == 1.0, e.symbol
            assert e.caution_ko is None, e.symbol


def test_leveraged_and_inverse_say_daily_reset():
    geared = [e for e in cat.ETFS if e.kind in ("leveraged", "inverse")]
    assert geared
    for e in geared:
        multiple = f"{abs(e.leverage):g}배"
        assert "하루" in e.one_line_ko and multiple in e.one_line_ko, e.symbol
        assert e.caution_ko is not None, e.symbol
        # The risk in words a beginner cannot read as upside: the daily reset, a long hold,
        # and a loss even when the index ends where it started.
        assert "매일" in e.caution_ko and "오래" in e.caution_ko, e.symbol
        assert "손해" in e.caution_ko and "제자리" in e.caution_ko, e.symbol
        assert len(e.caution_ko) <= cat.CAUTION_MAX, e.symbol
        if e.kind == "inverse":
            assert "반대" in e.one_line_ko and "반대" in e.caution_ko, e.symbol


ISSUER_WORDS = re.compile(
    r"SPDR|뱅가드|아이셰어즈|슈왑|반에크|아크|인베스코|프로셰어즈|디렉시온|JP모건"
)
# Actively managed funds: their names must not read like an index tracker.
ACTIVE = ("JEPI", "JEPQ", "ARKK")


def test_short_names_have_no_issuer():
    for e in cat.ETFS:
        assert e.short_ko and "(" not in e.short_ko, e.symbol
        assert not ISSUER_WORDS.search(e.short_ko), e.symbol
        assert e.name_ko.startswith(e.short_ko), e.symbol
    assert cat.etf_info("SCHD").short_ko == "미국 배당주 ETF"
    assert cat.etf_info("QQQM").short_ko == "나스닥100 ETF"
    assert cat.etf_info("JEPI").short_ko == "미국 대형주 옵션 매도 ETF"


def test_active_funds_do_not_look_like_index_trackers():
    for s in ACTIVE:
        e = cat.etf_info(s)
        assert e.tracks.startswith("Actively managed"), s
        assert not re.search(r"S&P500|나스닥100|지수", e.name_ko), s
        assert "운용역이" in e.one_line_ko, s


def test_no_banned_grade_or_judgement_words():
    for text in _texts():
        assert not BANNED_PATTERN.search(text), text
        assert not GRADE_PATTERN.search(text), text
        assert not JUDGEMENT.search(text), text
        assert "%" not in text, text


def test_sector_map_is_yahoos_eleven():
    assert set(cat.SECTORS) == YAHOO_SECTORS
    for name, s in cat.SECTORS.items():
        assert 0 < len(s.one_line_ko) <= cat.ONE_LINE_MAX, name
        _, _, line = cat.describe("AAA", name)
        assert line is not None and len(line) <= cat.ONE_LINE_MAX, name


@pytest.mark.parametrize("symbol", [*CRYPTO_ASSETS, *UPBIT_MARKETS.values(), "krw-btc"])
def test_coins(symbol):
    assert cat.asset_kind(symbol) == "coin"
    kind, label, line = cat.describe(symbol, None)
    assert (kind, label) == ("coin", "코인")
    assert line is not None


def test_unknown_krw_market_is_a_coin_without_a_line():
    assert cat.describe("KRW-DOGE", None) == ("coin", "코인", None)


def test_etfs_from_catalog_flag_and_former_ticker():
    assert cat.asset_kind("SPY") == "etf"
    assert cat.asset_kind(" voo ") == "etf"
    assert cat.asset_kind("SPY", is_etf=False) == "etf"  # catalog checked against issuer
    assert cat.asset_kind("BBB", is_etf=True) == "etf"
    assert cat.describe("BBB", "Technology", is_etf=True) == ("etf", "ETF", None)
    assert cat.etf_info("SPLG") is cat.etf_info("SPYM")
    assert cat.describe("SPLG", None)[2] == cat.etf_info("SPYM").one_line_ko
    kind, label, line = cat.describe("TQQQ", None)
    assert (kind, label) == ("etf", "ETF") and "3배" in line


def test_stocks():
    assert cat.asset_kind("AAA") == "stock"
    assert cat.asset_kind("AAA", is_etf=False) == "stock"
    assert cat.describe("AAA", "Technology") == (
        "stock",
        "주식",
        "기술 업종 · 반도체·소프트웨어·컴퓨터를 만드는 회사들",
    )
    assert cat.describe("AAA", None) == ("stock", "주식", None)
    assert cat.describe("AAA", "Conglomerates") == ("stock", "주식", None)
