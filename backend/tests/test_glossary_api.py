"""The glossary over HTTP (plan L-2): the word cards and their "내 돈으로 보면" lines.

Demo tickers only (AAPL/MSFT/BTC from the coach tests' `seed_mixed`, SPY/TQQQ from the ETF
catalog). Every clock is pinned to the provider's `today`.
"""

import json
from datetime import date

import pytest

from app.data.etf_catalog import etf_info
from app.deps import get_stress_service
from app.learn import glossary
from app.learn.model import BANNED_PATTERN, GRADE_PATTERN
from app.services import glossary as gs
from app.services.stress import CASH_EXCLUDED_KO
from app.strategy import stress as stress_engine

from .clocks import pin_service_clocks
from .conftest import TODAY
from .test_coach_api import seed_mixed
from .test_portfolio_api import buy


@pytest.fixture(autouse=True)
def _fixed_clock(client, tmp_path):
    # The glossary service is built from the portfolio, benchmark and coach builders, so
    # pinning those (one shared helper) puts it on the provider's `today` too.
    pin_service_clocks(client.app, TODAY, tmp_path)


def assert_honest(body: object) -> None:
    """No advice or grading words, and no gain/loss arrow, anywhere in a response."""
    text = json.dumps(body, ensure_ascii=False)
    assert not BANNED_PATTERN.search(text), BANNED_PATTERN.search(text)
    assert not GRADE_PATTERN.search(text), GRADE_PATTERN.search(text)
    assert "▲" not in text and "▼" not in text


def mine(client, term_id: str) -> dict:
    res = client.get(f"/api/learn/glossary/{term_id}/mine")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["term_id"] == term_id
    assert_honest(body)
    return body


def term_with(kind: str) -> str:
    return next(t.id for t in glossary.GLOSSARY.values() if t.example_kind == kind)


# --- the list -----------------------------------------------------------------------------


def test_lists_every_card_in_reading_order_with_its_fields(client):
    res = client.get("/api/learn/glossary")
    assert res.status_code == 200
    body = res.json()
    assert [t["id"] for t in body["terms"]] == list(glossary.GLOSSARY)
    # Every card the catalog holds (the count follows the catalog, not a number kept here).
    assert len(body["terms"]) == len(glossary.GLOSSARY) > 0
    assert body["load_errors"] == []
    first = body["terms"][0]
    assert set(first) == {
        "id",
        "name_ko",
        "short_ko",
        "body_ko",
        "example_kind",
        "lesson_ids",
        "aliases",
        "references",
    }
    assert first["references"] and set(first["references"][0]) == {
        "title",
        "url",
        "publisher",
        "lang",
        "note_ko",
        "accessed",
    }
    assert_honest(body)


def test_a_card_that_failed_to_load_is_reported_not_hidden(client, monkeypatch):
    monkeypatch.setattr(glossary, "GLOSSARY_LOAD_ERRORS", {"zzz-term": "short_ko too long"})
    body = client.get("/api/learn/glossary").json()
    assert body["load_errors"] == [{"id": "zzz-term", "error": "short_ko too long"}]


# --- "내 돈으로 보면" ----------------------------------------------------------------------


def test_unknown_term_is_404(client):
    res = client.get("/api/learn/glossary/no-such-word/mine")
    assert res.status_code == 404
    assert res.json()["code"] == "unknown_term"


def test_a_word_without_an_example_says_so(client):
    term = next(t.id for t in glossary.GLOSSARY.values() if t.example_kind is None)
    body = mine(client, term)
    assert body == {
        "term_id": term,
        "example_kind": None,
        "available": False,
        "lines_ko": [],
        "caveat_ko": None,
        "reason_ko": gs.NO_EXAMPLE_KO,
    }


def test_nothing_held_has_no_example_but_fx_says_there_is_no_dollar_holding(client):
    for kind in ("sp500", "concentration", "drawdown", "etf"):
        body = mine(client, term_with(kind))
        assert body["available"] is False and body["reason_ko"] == gs.NO_HOLDINGS_KO, kind
    body = mine(client, term_with("fx"))
    assert body["available"] is True and body["lines_ko"] == [gs.FX_NONE_KO]


def test_sp500_compares_the_same_money_on_my_trade_days_with_the_past_caveat(client):
    seed_mixed(client)
    body = mine(client, "sp500")
    assert body["available"] is True
    assert body["lines_ko"][0].startswith("내가 산 날마다 같은 돈을")
    assert body["lines_ko"][0].endswith("이에요.") and "원" in body["lines_ko"][0]
    assert body["lines_ko"][1].startswith("내 투자는 지금 ")
    assert body["lines_ko"][2] == gs.SP500_NOTE_KO
    assert body["caveat_ko"] == gs.PAST_CAVEAT_KO


def test_sp500_asks_for_dates_when_every_trade_is_today(client):
    assert buy(client, "AAPL", 1, 100, day=TODAY.isoformat()).status_code == 201
    body = mine(client, "sp500")
    assert body["available"] is False and body["reason_ko"] == gs.NO_DATES_KO


def test_concentration_names_the_largest_holding_beside_my_own_limit(client):
    seed_mixed(client)
    holdings = client.get("/api/portfolio/holdings").json()
    top = max(holdings, key=lambda h: h["weight"])
    cap = client.get("/api/coach/policy").json()["policy"]["max_position_weight_pct"]
    for term_id in ("weight", "max-single-weight", "diversification"):
        body = mine(client, term_id)
        assert body["available"] is True
        assert body["lines_ko"] == [
            gs.TOP_WEIGHT_KO.format(
                symbol=top["symbol"].removesuffix("-USD"), pct=f"{top['weight']:.0f}"
            ),
            gs.CAP_KO.format(cap=f"{cap:g}"),
        ]
        assert body["caveat_ko"] is None


def test_drawdown_walks_the_largest_holding_through_its_worst_fall_of_the_year(client):
    # Without a usable past-crash result (see the stress tests at the end) the example falls
    # back to the largest holding's worst fall of the year.
    client.app.dependency_overrides[get_stress_service] = lambda: NoStress()
    seed_mixed(client)
    holdings = client.get("/api/portfolio/holdings").json()
    top = max(holdings, key=lambda h: h["weight"])
    body = mine(client, "drawdown")
    assert body["available"] is True, body
    name = top["symbol"].removesuffix("-USD")
    # No particle right after the ticker, whatever it is (ISSUE-125).
    assert body["lines_ko"][0].startswith(f"{name} 지금 가진 만큼(")
    assert "원" in body["lines_ko"][0]
    assert body["caveat_ko"] == gs.PAST_CAVEAT_KO


def test_fx_reads_the_currency_part_of_my_pnl_from_the_ledger(client):
    seed_mixed(client)
    summary = client.get("/api/portfolio/summary").json()
    body = mine(client, "fx-gain-loss")
    assert body["available"] is True and len(body["lines_ko"]) == 1
    if abs(summary["fx_pnl_krw"]) < 1000:
        assert body["lines_ko"] == [gs.FX_ZERO_KO]
    else:
        sign = "+" if summary["fx_pnl_krw"] > 0 else "−"
        assert body["lines_ko"][0].startswith(
            f"달러로 산 종목에서 환율이 움직여 생긴 손익이 지금 {sign}"
        )


def test_etf_lists_my_etfs_with_the_daily_reset_caution_of_a_leveraged_one(client):
    seed_mixed(client)
    assert mine(client, "etf")["lines_ko"] == [gs.ETF_NONE_KO]
    assert buy(client, "SPY", 1, 500).status_code == 201
    assert buy(client, "TQQQ", 1, 50).status_code == 201
    body = mine(client, "etf")
    spy, tqqq = etf_info("SPY"), etf_info("TQQQ")
    assert tqqq is not None and tqqq.caution_ko and spy is not None
    lines = body["lines_ko"]
    # In the holdings order; the caution comes right after its own fund.
    assert sorted(lines) == sorted(
        [f"SPY: {spy.one_line_ko}", f"TQQQ: {tqqq.one_line_ko}", tqqq.caution_ko]
    )
    assert lines[lines.index(f"TQQQ: {tqqq.one_line_ko}") + 1] == tqqq.caution_ko


# --- drawdown from "과거 폭락이 지금 내 돈에 오면" (plan M-B) ---------------------------------


class NoStress:
    """A stress service whose report has nothing usable (all money left out)."""

    def report(self) -> dict:
        return {"scenarios": []}


class FixedStress:
    def __init__(self, scenarios: list[dict]) -> None:
        self.scenarios = scenarios

    def report(self) -> dict:
        return {"scenarios": self.scenarios}


def scenario(sid: str, name: str, drop_pct, coverage_pct, now=10_000_000.0, excluded=0.0):
    trough = now * (1 - drop_pct / 100) if drop_pct is not None else now
    return {
        "id": sid,
        "name_ko": name,
        "start": date(2007, 10, 9),
        "end": date(2009, 3, 9),
        "drop_pct": drop_pct,
        "drop_krw": now - trough,
        "coverage_pct": coverage_pct,
        "value_now_krw": now,
        "value_trough_krw": trough,
        "excluded_value_krw": excluded,
    }


def test_drawdown_uses_the_deepest_past_crash_that_covers_most_of_my_money(client):
    seed_mixed(client)
    stub = FixedStress(
        [
            scenario("a", "금융위기", 40.0, 90.0, excluded=1_000_000.0),
            scenario("b", "닷컴 거품 붕괴", 60.0, 50.0),  # deeper, but most money left out
            scenario("c", "코로나", 20.0, 100.0),
        ]
    )
    client.app.dependency_overrides[get_stress_service] = lambda: stub
    body = mine(client, "drawdown")
    assert body["available"] is True and body["caveat_ko"] == gs.PAST_CAVEAT_KO
    assert body["lines_ko"] == [
        "금융위기(2007년 10월~2009년 3월) 때처럼 내려가면, 지금 내 돈 1,000만원이 가장 낮을 때 "
        "600만원이 돼요.",
        "그때 고점 대비 40% 하락이에요.",
        "그때 시세가 없는 100만원은 빼고 계산했어요.",
        CASH_EXCLUDED_KO,
    ]


def test_drawdown_falls_back_when_no_crash_covers_enough_of_my_money(client):
    seed_mixed(client)
    stub = FixedStress(
        [scenario("a", "닷컴 거품 붕괴", 50.0, 40.0), scenario("b", "x", None, None)]
    )
    client.app.dependency_overrides[get_stress_service] = lambda: stub
    body = mine(client, "drawdown")
    assert body["available"] is True
    assert " 지금 가진 만큼(" in body["lines_ko"][0]


def test_drawdown_with_the_real_stress_service_names_a_scenario(client):
    seed_mixed(client)  # synthetic closes from 2015: the later crashes cover all of it
    body = mine(client, "drawdown")
    assert body["available"] is True
    names = [s.name_ko for s in stress_engine.SCENARIOS]
    first = body["lines_ko"][0]
    if any(first.startswith(n) for n in names):
        assert body["lines_ko"][-1] == CASH_EXCLUDED_KO
    else:  # every covered window happened to rise for these random walks
        assert " 지금 가진 만큼(" in first
