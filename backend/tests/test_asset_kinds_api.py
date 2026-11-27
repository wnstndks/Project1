"""`GET /api/fundamentals/kinds` (plan L, part B): stock / ETF / coin and one plain line.

Demo and synthetic tickers only (AAPL, SPY, TQQQ, BTC; ETFX stands for a fund outside the
catalog). The only live input is a stock's sector through the fundamentals cache.
"""

import json

from app.data.etf_catalog import COIN_LINES, describe, etf_info, sector_info
from app.learn.model import BANNED_PATTERN, GRADE_PATTERN


def kinds(client, symbols: str) -> list[dict]:
    res = client.get("/api/fundamentals/kinds", params={"symbols": symbols})
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    text = json.dumps(items, ensure_ascii=False)
    assert not BANNED_PATTERN.search(text) and not GRADE_PATTERN.search(text)
    return items


def test_each_symbol_gets_its_badge_and_line_in_the_order_given(client, provider):
    items = kinds(client, "spy, aapl ,btc,TQQQ,spy")
    assert [i["symbol"] for i in items] == ["SPY", "AAPL", "BTC-USD", "TQQQ"]
    spy, aapl, btc, tqqq = items
    assert spy == {
        "symbol": "SPY",
        "kind": "etf",
        "label_ko": "ETF",
        "one_line_ko": etf_info("SPY").one_line_ko,
        "caution_ko": None,
        "name_ko": etf_info("SPY").name_ko,
        "short_ko": etf_info("SPY").short_ko,
        "sector_ko": None,
    }
    assert aapl["short_ko"] is None and btc["short_ko"] is None
    sector = provider.get_fundamentals("AAPL").sector
    assert aapl["kind"] == "stock" and aapl["label_ko"] == "주식"
    assert aapl["sector_ko"] == sector_info(sector).name_ko
    assert aapl["one_line_ko"] == describe("AAPL", sector)[2]
    assert btc["kind"] == "coin" and btc["one_line_ko"] == COIN_LINES["BTC-USD"]
    # A leveraged fund always comes with its daily-reset caution.
    assert tqqq["kind"] == "etf" and tqqq["caution_ko"] == etf_info("TQQQ").caution_ko
    assert "매일" in tqqq["caution_ko"]


def test_coins_and_catalog_etfs_need_no_lookup(client, provider):
    provider.fundamentals_calls.clear()
    kinds(client, "BTC,ETH,SPY,TQQQ")
    assert provider.fundamentals_calls == []


def test_a_fund_outside_the_catalog_is_an_etf_without_a_line(client, provider):
    provider.fundamentals["ETFX"] = None  # the provider: a price but no statements
    [item] = kinds(client, "ETFX")
    assert item["kind"] == "etf" and item["label_ko"] == "ETF"
    assert item["one_line_ko"] is None and item["caution_ko"] is None


def test_a_failed_sector_lookup_leaves_the_line_out_and_never_guesses(client, provider):
    provider.unknown.add("AAAA")
    [item] = kinds(client, "AAAA")
    assert item["kind"] == "stock" and item["one_line_ko"] is None and item["sector_ko"] is None


def test_empty_bad_and_too_many_symbols(client):
    assert kinds(client, "") == []
    assert client.get("/api/fundamentals/kinds", params={"symbols": "DOGE-USD"}).status_code == 422
    many = ",".join(f"A{i:03d}" for i in range(61))
    res = client.get("/api/fundamentals/kinds", params={"symbols": many})
    assert res.status_code == 422 and res.json()["code"] == "too_many_symbols"
