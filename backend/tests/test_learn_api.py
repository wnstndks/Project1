"""The learn coach over HTTP (DECISIONS.md D-034): habit evidence, the week list, lessons
and progress.

Demo numbers only (AAPL/MSFT/BTC come from the coach tests' `seed_mixed`; the synthetic
AAA/BBB tickers feed the pure `build_watch`). Every clock is pinned to the provider's `today`;
no forecast model; the calendar comes from `FakeProvider`.
"""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from app.data.calendar import Closure
from app.data.fake_provider import FakeProvider
from app.data.provider import UpcomingEvent
from app.db.models import LessonProgress
from app.deps import get_provider
from app.learn.catalog import DEFAULT_FIRST_TOPICS, LESSON_LOAD_ERRORS, LESSONS
from app.learn.model import BANNED_PATTERN, GRADE_PATTERN, SKILL_CODES, WATCH_KINDS
from app.services.learn import (
    NO_TRADES_KO,
    SEVERITY_ORDER,
    WatchItem,
    build_watch,
    lessons_for_kinds,
)
from app.strategy.caps import limit_status
from app.strategy.rules import CUT_LOSS_LABEL_KO, STATUS_LABELS, TRAILING_LABEL_KO
from app.strategy.skills import LEARN_DISCLAIMER_KO, NO_TARGET_CHOSEN_KO

from .clocks import pin_service_clocks
from .conftest import TODAY
from .test_coach_api import close_on, put_policy, seed_mixed
from .test_portfolio_api import buy

FIRST_ID = next(iter(LESSONS))
TRADE_CODES = (
    "oversizing",
    "rule_breaking",
    "chasing",
    "cost_blindness",
    "no_journal",
    "loss_holding",
    "short_holding",
)


@pytest.fixture(autouse=True)
def _fixed_clock(client, tmp_path):
    """No forecast model; learn, coach, rules, events and every other clocked service on the
    provider's `today` (events from the fake calendar), from the one shared helper."""
    pin_service_clocks(client.app, TODAY, tmp_path)


def assert_honest(body: object) -> None:
    """No advice words and no grading words anywhere in a response."""
    text = json.dumps(body, ensure_ascii=False)
    assert not BANNED_PATTERN.search(text), BANNED_PATTERN.search(text)
    assert not GRADE_PATTERN.search(text), GRADE_PATTERN.search(text)


# --- lessons ----------------------------------------------------------------------------------


def test_lessons_lists_the_catalog_in_order_with_no_progress(client):
    res = client.get("/api/learn/lessons")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == len(LESSONS) and body["read_count"] == 0
    assert [x["id"] for x in body["lessons"]] == list(LESSONS)
    for x in body["lessons"]:
        assert x["progress"] is None and x["minutes"] >= 2
        assert x["level"] in ("basic", "intermediate")
        assert x["title_ko"] and x["summary_ko"]
    # The basics-first order, limited to lessons that exist.
    assert body["default_first_topics"] == [t for t in DEFAULT_FIRST_TOPICS if t in LESSONS]
    assert body["load_errors"] == [] and body["caveats"] == []
    assert_honest(body)


def test_a_lesson_that_failed_to_load_is_reported_not_hidden(client, monkeypatch):
    # The catalog leaves a broken lesson out of `LESSONS` and records why (ISSUE-050); the
    # list says so instead of silently showing fewer lessons.
    # A made-up id: the real catalog is complete, so no real lesson is missing here.
    monkeypatch.setitem(LESSON_LOAD_ERRORS, "zz-broken-lesson", "ValueError: body too long")
    body = client.get("/api/learn/lessons").json()
    assert body["load_errors"] == [
        {"lesson_id": "zz-broken-lesson", "error": "ValueError: body too long"}
    ]
    assert body["caveats"] == [
        "강의 1편을 불러오지 못했어요. 목록에서 빠져 있습니다(개발 중 오류)."
    ]
    assert "zz-broken-lesson" not in [x["id"] for x in body["lessons"]]
    assert body["total"] == len(LESSONS)
    assert client.get("/api/learn/lessons/zz-broken-lesson").status_code == 404
    assert_honest(body)


def test_lesson_detail_carries_sections_references_quiz_and_minutes(client):
    res = client.get(f"/api/learn/lessons/{FIRST_ID}")
    assert res.status_code == 200, res.text
    body = res.json()
    lesson = LESSONS[FIRST_ID]
    assert body["id"] == FIRST_ID and body["progress"] is None
    assert body["minutes"] == max(2, -(-body["body_chars"] // 400))
    assert len(body["sections"]) == len(lesson.sections)
    assert any(s["kind"] == "app" and s["route"] for s in body["sections"])
    assert len(body["references"]) >= 2
    for r in body["references"]:
        assert r["url"].startswith("https://") and r["publisher"] and r["accessed"]
    assert len(body["quiz"]) == 3
    for q in body["quiz"]:
        assert 0 <= q["answer"] < len(q["choices"]) and q["why_ko"]
    assert body["takeaway_ko"] and body["general_example_ko"]
    # Synthetic tickers only; a particle may follow ("AAA를"), so no `\b`.
    assert re.search(r"(?<![A-Za-z])(AAA|BBB)(?![A-Za-z])", body["general_example_ko"])
    assert_honest(body)


def test_unknown_lesson_is_404(client):
    res = client.get("/api/learn/lessons/no-such-lesson")
    assert res.status_code == 404
    assert res.json()["code"] == "lesson_not_found"


# --- progress ---------------------------------------------------------------------------------


def test_marking_read_shows_in_the_list_and_counts(client, db):
    res = client.put(f"/api/learn/progress/{FIRST_ID}", json={"read": True})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["lesson_id"] == FIRST_ID and out["read_at"] is not None
    assert out["quiz_score"] is None and out["quiz_total"] is None and out["quiz_at"] is None

    body = client.get("/api/learn/lessons").json()
    assert body["read_count"] == 1
    mine = next(x for x in body["lessons"] if x["id"] == FIRST_ID)
    assert mine["progress"]["read_at"] == out["read_at"]
    detail = client.get(f"/api/learn/lessons/{FIRST_ID}").json()
    assert detail["progress"]["read_at"] == out["read_at"]

    # Unmarking clears the time but keeps the row.
    again = client.put(f"/api/learn/progress/{FIRST_ID}", json={"read": False}).json()
    assert again["read_at"] is None
    assert client.get("/api/learn/lessons").json()["read_count"] == 0
    assert db.get(LessonProgress, FIRST_ID) is not None


def test_answers_are_scored_on_the_server_and_only_the_score_is_stored(client, db):
    lesson = LESSONS[FIRST_ID]
    right = [q.answer for q in lesson.quiz]
    res = client.put(f"/api/learn/progress/{FIRST_ID}", json={"answers": right})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["quiz_score"] == 3 and out["quiz_total"] == 3 and out["quiz_at"] is not None
    assert out["read_at"] is None  # answering is not reading

    # One wrong answer (a choice index that is not the answer) scores 2.
    wrong = list(right)
    wrong[0] = (right[0] + 1) % len(lesson.quiz[0].choices)
    out = client.put(f"/api/learn/progress/{FIRST_ID}", json={"answers": wrong}).json()
    assert out["quiz_score"] == 2 and out["quiz_total"] == 3

    row = db.get(LessonProgress, FIRST_ID)
    assert row.quiz_score == 2 and row.quiz_total == 3
    assert not any(hasattr(row, name) for name in ("answers", "answers_json"))

    # Read and answers in one call.
    out = client.put(
        f"/api/learn/progress/{FIRST_ID}", json={"read": True, "answers": right}
    ).json()
    assert out["read_at"] is not None and out["quiz_score"] == 3
    assert_honest(out)


@pytest.mark.parametrize("answers", [[0, 1], [0, 1, 2, 0], []])
def test_answers_of_the_wrong_length_are_422(client, answers):
    res = client.put(f"/api/learn/progress/{FIRST_ID}", json={"answers": answers})
    assert res.status_code == 422, res.text
    assert res.json()["code"] == "answers_length"


def test_progress_without_anything_to_save_is_422(client):
    res = client.put(f"/api/learn/progress/{FIRST_ID}", json={})
    assert res.status_code == 422
    assert res.json()["code"] == "empty_progress"


def test_progress_for_an_unknown_lesson_is_404(client):
    res = client.put("/api/learn/progress/no-such-lesson", json={"read": True})
    assert res.status_code == 404


def test_every_lesson_detail_is_honest(client):
    for lesson_id in LESSONS:
        res = client.get(f"/api/learn/lessons/{lesson_id}")
        assert res.status_code == 200, res.text
        assert_honest(res.json())


# --- habits in my records (skills) ------------------------------------------------------------


def by_code(body: dict) -> dict[str, dict]:
    return {s["code"]: s for s in body["skills"]}


def test_skills_with_no_trades_is_insufficient_everywhere_and_still_200(client):
    res = client.get("/api/learn/skills")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["empty"] is True
    assert body["trades_total"] == 0 and body["trades_in_window"] == 0
    assert body["suspicious_excluded"] == 0
    assert body["as_of"] == TODAY.isoformat() and body["window_end"] == TODAY.isoformat()
    assert body["window_start"] == (TODAY - timedelta(days=365)).isoformat()
    skills = by_code(body)
    assert sorted(skills) == sorted(SKILL_CODES)
    for s in body["skills"]:
        assert s["level"] == "insufficient" and s["level_ko"] == "기록 부족"
        assert s["sample_n"] == 0 and s["lines"] == []
        assert s["window_end"] == TODAY.isoformat()
    for code in TRADE_CODES:
        assert skills[code]["caveat_ko"] == NO_TRADES_KO
    # Nothing held, no policy: today's-state habits are insufficient too, with their reasons.
    assert skills["concentration"]["caveat_ko"] is None
    assert skills["class_drift"]["caveat_ko"]
    # Whole-record habits report no window start; the others the year window.
    assert skills["loss_holding"]["window_start"] is None
    assert skills["oversizing"]["window_start"] == body["window_start"]
    # Basics first, limited to the lessons that exist.
    assert body["first_topics_source"] == "default"
    assert body["first_topics"] == [t for t in DEFAULT_FIRST_TOPICS if t in LESSONS][:3]
    assert body["disclaimer_ko"] == LEARN_DISCLAIMER_KO
    assert_honest(body)


def test_skills_after_three_trades_counts_them_and_names_the_window(client):
    seed_mixed(client)
    res = client.get("/api/learn/skills")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["empty"] is False
    assert body["trades_total"] == 3 and body["trades_in_window"] == 3
    skills = by_code(body)
    assert sorted(skills) == sorted(SKILL_CODES)

    journal = skills["no_journal"]
    assert journal["sample_n"] == 3 and journal["level"] == "insufficient"
    assert journal["lines"][0]["text_ko"] == "3건 중 메모가 있는 거래 0건"
    assert journal["lines"][0]["n"] == 3 and len(journal["lines"][0]["trade_ids"]) == 3
    assert journal["window_start"] == body["window_start"]

    conc = skills["concentration"]
    assert conc["sample_n"] == 3 and conc["window_start"] is None
    assert conc["level"] in ("strong", "some", "none")
    assert any(line["text_ko"].startswith("가장 큰 종목 ") for line in conc["lines"])
    assert any(line["text_ko"].startswith("코인 전체 비중 ") for line in conc["lines"])
    for line in conc["lines"]:
        assert line["n"] == 3

    # Three open positions, nothing closed: the holding-period habit lists their ages only.
    short = skills["short_holding"]
    assert short["sample_n"] == 0 and short["level"] == "insufficient"
    assert short["lines"] and short["lines"][0]["text_ko"].startswith("지금 들고 있는 ")
    assert sorted(short["lines"][0]["symbols"]) == ["AAPL", "BTC-USD", "MSFT"]
    # Two sized buys (the first money in has no share) and no stop-loss breaches.
    assert skills["oversizing"]["sample_n"] == 2
    assert skills["loss_holding"]["sample_n"] == 0

    # Server order: stronger evidence first, `insufficient` last.
    levels = [s["level"] for s in body["skills"]]
    order = {"strong": 0, "some": 1, "none": 2, "insufficient": 3}
    assert levels == sorted(levels, key=order.__getitem__)
    # Every item names at least one lesson id and every line carries its sample.
    for s in body["skills"]:
        assert s["lesson_ids"]
        for line in s["lines"]:
            assert line["n"] is None or line["n"] >= 0
    assert body["caveats"] == []
    assert_honest(body)


def test_skills_class_drift_sample_is_the_holdings_count_even_without_a_policy(client):
    # N-LEARN-4: a today's-state item samples the holdings, so the screen never says
    # "표본 0건" next to a line about three positions.
    seed_mixed(client)
    body = client.get("/api/learn/skills").json()
    drift = by_code(body)["class_drift"]
    # Without a saved policy there is no target to drift from (the engine's own words).
    assert drift["level"] == "insufficient" and NO_TARGET_CHOSEN_KO in drift["caveat_ko"]
    assert drift["sample_n"] == 3 and drift["window_start"] is None
    assert len(drift["lines"]) == 1 and drift["lines"][0]["n"] == 3
    assert drift["lines"][0]["text_ko"].startswith("지금 주식 ")


def test_skills_leaves_a_suspicious_trade_out_of_the_cost_figures(client, provider):
    # A sell at 1/40 of the close fails the 20x price check: it stays in the record but is
    # excluded from the size, outcome and cost evidence, and every response says so.
    assert buy(client, "AAPL", 10, 100).status_code == 201
    low = round(close_on(provider, "AAPL", "2026-10-02") / 40, 2)
    assert buy(client, "AAPL", 1, low, day="2026-10-02", side="sell").status_code == 201
    body = client.get("/api/learn/skills").json()
    assert body["suspicious_excluded"] == 1
    assert any(c.startswith("단가 확인이 필요한 거래 1건") for c in body["caveats"])
    cost = by_code(body)["cost_blindness"]
    assert cost["excluded_suspicious"] >= 1
    assert cost["sample_n"] == 1  # the suspicious sell is not in n either
    excluded_line = [line for line in cost["lines"] if "비용 계산에서 뺐어요" in line["text_ko"]]
    assert len(excluded_line) == 1 and excluded_line[0]["n"] == 1
    assert excluded_line[0]["text_ko"].startswith("단가 확인이 필요한 거래 1건")
    assert by_code(body)["loss_holding"]["excluded_suspicious"] == 1
    assert_honest(body)


def test_skills_counts_loss_sells_for_rebuys_over_the_pattern_window(client, provider):
    # One honest loss sell (10% under the buy, well inside the 20x check): the rebuy line
    # names the coach's one-year window so its denominator matches the flags' window.
    close = round(close_on(provider, "AAPL", "2026-10-01"), 2)
    assert buy(client, "AAPL", 10, close).status_code == 201
    assert (
        buy(client, "AAPL", 5, round(close * 0.9, 2), day="2026-10-02", side="sell").status_code
        == 201
    )
    body = client.get("/api/learn/skills").json()
    assert body["suspicious_excluded"] == 0
    loss = by_code(body)["loss_holding"]
    assert loss["sample_n"] == 1 and loss["level"] == "insufficient"
    assert loss["lines"][0]["text_ko"] == "손실 매도 1건 · 이익 매도 0건"
    rebuy = loss["lines"][1]
    assert rebuy["text_ko"] == "최근 365일 손실 매도 1건 중 0건은 10일 안에 다시 샀어요"
    assert rebuy["n"] == 1 and rebuy["trade_ids"] == []
    assert_honest(body)


def test_skills_sees_the_saved_policy_and_rules(client):
    seed_mixed(client)
    put_policy(client, cash={"krw": "1000000", "usd": "0", "as_of": TODAY.isoformat()})
    body = client.get("/api/learn/skills").json()
    skills = by_code(body)
    # With a policy saved the class-drift item compares against the targets (cash included).
    drift = skills["class_drift"]
    assert drift["level"] in ("strong", "some", "none")
    assert drift["sample_n"] == 3 and drift["caveat_ko"] is None
    assert drift["lines"][0]["text_ko"].startswith("주식 ")
    assert "현금" in drift["lines"][0]["text_ko"]
    assert_honest(body)


# --- this week ----------------------------------------------------------------------------------


def kinds(body: dict) -> list[str]:
    return [i["kind"] for i in body["items"]]


def test_week_without_trades_lists_the_setup_items_only(client):
    res = client.get("/api/learn/week")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["start"] == TODAY.isoformat()
    assert body["end"] == (TODAY + timedelta(days=7)).isoformat()
    got = kinds(body)
    # No "save a policy / enter cash" reminders (plan L): with nothing held there is nothing
    # to check this week but the market calendar.
    assert not {"policy_unset", "cash_missing", "cash_stale"} & set(got)
    assert set(got) <= {"market_closure"}
    # Nothing held: no rule items, no calendar items, no stale symbols.
    assert not {"rule_triggered", "rule_near_cut", "rule_near_add", "near_cap"} & set(got)
    assert not {"earnings", "ex_dividend", "events_stale"} & set(got)
    assert body["stale_symbols"] == [] and body["errors"] == []
    for item in body["items"]:
        assert item["kind"] in WATCH_KINDS
        assert item["severity"] in SEVERITY_ORDER
        assert item["title_ko"]
        assert item["date"] is None or item["date"] >= TODAY.isoformat()
    assert body["disclaimer_ko"] == LEARN_DISCLAIMER_KO
    assert body["caveats"]
    assert_honest(body)


def test_week_lists_a_fake_earnings_date_with_its_estimate_flag(client):
    # Pin the calendar: AAPL reports in three days (a range, so estimated), MSFT has nothing.
    provider = FakeProvider(
        today=TODAY,
        unknown={"ZZZZ"},
        upcoming={
            "AAPL": [UpcomingEvent("AAPL", "earnings", TODAY + timedelta(days=3), True)],
            "MSFT": [UpcomingEvent("MSFT", "ex_dividend", TODAY + timedelta(days=9))],
        },
    )
    client.app.dependency_overrides[get_provider] = lambda: provider
    seed_mixed(client)
    res = client.get("/api/learn/week")
    assert res.status_code == 200, res.text
    body = res.json()
    earnings = [i for i in body["items"] if i["kind"] == "earnings"]
    assert len(earnings) == 1
    item = earnings[0]
    assert item["symbol"] == "AAPL" and item["estimated"] is True
    assert item["date"] == (TODAY + timedelta(days=3)).isoformat()
    assert item["severity"] == "soon" and item["title_ko"] == "AAPL 실적 발표 예정일"
    assert item["detail_ko"] == "그 전에 내 손절선을 확인해 두기"
    assert item["lesson_id"] == lessons_for_kinds().get("earnings")
    # The MSFT ex-dividend date is past the window; the coin was never asked.
    assert not [i for i in body["items"] if i["kind"] == "ex_dividend"]
    assert sorted(provider.event_calls) == ["AAPL", "MSFT"]
    assert body["stale_symbols"] == [] and "events_stale" not in kinds(body)
    # Items are sorted by severity, then date, then symbol.
    keys = [
        (SEVERITY_ORDER[i["severity"]], i["date"] or TODAY.isoformat(), i["symbol"] or "")
        for i in body["items"]
    ]
    assert keys == sorted(keys)
    assert_honest(body)

    # The calendar is fetched once per TTL: a second request asks the provider nothing new.
    client.get("/api/learn/week")
    assert sorted(provider.event_calls) == ["AAPL", "MSFT"]


# --- build_watch (pure) ---------------------------------------------------------------------------


def check(symbol: str, status: str = "hold", **over) -> dict:
    row = {
        "symbol": symbol,
        "status": status,
        "label_ko": {"cut": TRAILING_LABEL_KO, "add": STATUS_LABELS["add"], "hold": "그대로 두기"}[
            status
        ],
        "cut_distance_pct": -20.0,
        "add_distance_pct": None,
        "weight_room_pt": 10.0,
        "weight_pct": 10.0,
    }
    row.update(over)
    if "cap_status" not in row:
        # As the rule check gives it: the weight against `weight + room − over`.
        cap = row["weight_pct"] + row["weight_room_pt"] - row.get("over_cap_pt", 0.0)
        row["cap_status"] = limit_status(row["weight_pct"], cap)
    return row


def test_build_watch_orders_by_severity_date_symbol_and_applies_the_boundaries():
    d = TODAY
    items = build_watch(
        today=d,
        days=7,
        events=[
            UpcomingEvent("AAA", "earnings", d + timedelta(days=2), True),
            UpcomingEvent("BBB", "ex_dividend", d + timedelta(days=8)),  # past the window
        ],
        checks=[
            # The stop on the boundary: in. 10.0 of an 11% cap is above its 90% (9.9): near.
            check("AAA", cut_distance_pct=-5.0, weight_room_pt=1.0),
            check("BBB", cut_distance_pct=-5.1, add_distance_pct=-2.0),  # just out; add near
        ],
        closures=[
            Closure(d + timedelta(days=5), "holiday", None),
            Closure(d + timedelta(days=9), "holiday", None),  # past the window
        ],
        pending_actions=2,
        suspicious_count=0,
        kill_tripped=True,
        cash_missing=False,
        cash_stale=False,
        stale_symbols=[],
        lesson_for={"earnings": "earnings-week"},
    )
    assert [i.kind for i in items] == [
        "kill_switch",
        "pending_action",
        "rule_near_cut",
        "rule_near_add",
        "earnings",
        "near_cap",
        "market_closure",
    ]
    assert all(isinstance(i, WatchItem) for i in items)
    near_cut = items[2]
    assert near_cut.symbol == "AAA" and near_cut.title_ko == "AAA 손절선까지 5.0%"
    # The rules page is gone (plan N): a holding's item opens its asset page.
    assert near_cut.severity == "soon" and near_cut.route == "/assets/AAA"
    assert items[4].route == "/assets/AAA"
    assert items[3].title_ko == "BBB 추가 매수 가격까지 2.0%"
    earnings = items[4]
    assert earnings.date == d + timedelta(days=2) and earnings.estimated is True
    assert earnings.lesson_id == "earnings-week" and earnings.symbol == "AAA"
    # The weight beside the cap (default weight 10.0 + room 1.0), never "%포인트" (ISSUE-100).
    assert items[5].title_ko == "AAA 비중 10.0% · 한 종목 최대 비중 11%"
    assert items[5].severity == "setup"
    assert items[6].date == d + timedelta(days=5) and items[6].route is None
    assert items[1].title_ko == "확인이 필요한 배당·액면분할 2건"


def test_build_watch_names_stop_by_below_stop_and_coins_by_their_short_name():
    """`below_stop` alone makes "손절선 아래" (the field home and the chips count), and a coin is
    written `BBB`, not `BBB-USD`, in the words; the item's `symbol` keeps the full ticker."""
    items = build_watch(
        today=TODAY,
        days=7,
        events=[],
        checks=[
            # In a loss under the recent-high stop: below_stop, whatever the label says.
            check("AAA", "cut", below_stop=True, label_ko=CUT_LOSS_LABEL_KO),
            # The recent-high stop hit while in a profit: not below the stop.
            check("CCC", "cut", below_stop=False),
            check("BBB-USD", cut_distance_pct=-2.0, weight_room_pt=0.0, over_cap_pt=3.0),
        ],
        closures=[],
        pending_actions=0,
        suspicious_count=0,
        kill_tripped=False,
        cash_missing=False,
        cash_stale=False,
        stale_symbols=["DDD-USD", "KRW-EEE"],
    )
    titles = {(i.kind, i.symbol): i.title_ko for i in items}
    assert titles[("rule_triggered", "AAA")] == f"AAA {CUT_LOSS_LABEL_KO}"
    assert titles[("rule_triggered", "CCC")] == f"CCC {TRAILING_LABEL_KO}"
    assert titles[("rule_near_cut", "BBB-USD")] == "BBB 손절선까지 2.0%"
    assert titles[("rule_triggered", "BBB-USD")] == "BBB 한 종목 최대 비중 넘음"
    stale = next(i for i in items if i.kind == "events_stale")
    # The won quote form ("KRW-EEE") reads the same short name as the dollar one.
    assert stale.detail_ko.startswith("DDD, EEE ·")
    for i in items:
        assert "-USD" not in i.title_ko + i.detail_ko and "KRW-" not in i.title_ko + i.detail_ko
    # The link keeps the full ticker: the asset page of that holding (plan N).
    routes = {(i.kind, i.symbol): i.route for i in items}
    assert routes[("rule_near_cut", "BBB-USD")] == "/assets/BBB-USD"
    assert routes[("rule_triggered", "AAA")] == "/assets/AAA"


def test_build_watch_reuses_the_rule_label_and_skips_near_items_for_a_fired_rule():
    items = build_watch(
        today=TODAY,
        days=7,
        events=[],
        checks=[
            check("AAA", "cut", cut_distance_pct=3.0),
            check("BBB", "add", cut_distance_pct=-1.0, add_distance_pct=0.5),
        ],
        closures=[],
        pending_actions=0,
        suspicious_count=3,
        kill_tripped=False,
        cash_missing=True,
        cash_stale=True,
        stale_symbols=["BBB", "AAA", "BBB"],
    )
    got = [(i.kind, i.symbol) for i in items]
    # Within a severity, undated items sort as today and an empty symbol first. No reminder
    # to save a policy or enter cash (plan L).
    assert got == [
        ("suspicious_trade", None),
        ("rule_triggered", "AAA"),
        ("rule_triggered", "BBB"),
        ("events_stale", None),
    ]
    assert items[1].title_ko == f"AAA {TRAILING_LABEL_KO}"
    assert items[2].title_ko == f"BBB {STATUS_LABELS['add']}"
    assert items[0].title_ko == "단가 확인이 필요한 거래 3건"
    assert items[0].route == "/transactions?check=1"
    stale = items[3]
    assert stale.title_ko == "2종목 일정을 최신으로 못 받았어요"
    assert stale.detail_ko.startswith("AAA, BBB")
    # `cash_stale` needs a cash record the user entered: none here.
    assert "cash_stale" not in {i.kind for i in items}
    stale_cash = empty_watch(cash_stale=True)
    assert [i.kind for i in stale_cash] == ["cash_stale"]
    # Cash is written in "내 기준" (plan N; the coach page is gone).
    assert stale_cash[0].severity == "setup" and stale_cash[0].route == "/my-standard"
    assert "자산군" not in stale_cash[0].title_ko + stale_cash[0].detail_ko


def test_build_watch_never_calls_a_weight_over_its_cap_near():
    """Over the cap is a fact ("넘음"), not "근접": a `rule_triggered` item with the excess,
    linked to the lesson that explains `near_cap`. At the cap (room 0, nothing over) stays
    `near_cap` and says "닿았어요" instead of "0.0%포인트"."""
    items = build_watch(
        today=TODAY,
        days=7,
        events=[],
        checks=[
            check("AAA", weight_room_pt=0.0, over_cap_pt=3.04, weight_pct=23.04),
            check("BBB", weight_room_pt=0.0, over_cap_pt=0.0),
            check("CCC", weight_room_pt=0.0),  # an older row without `over_cap_pt`
            check("DDD", weight_room_pt=1.2, over_cap_pt=0.0, weight_pct=18.8),
            check("EEE", weight_room_pt=1.2, weight_pct=None, cap_status="warn"),  # no weight
        ],
        closures=[],
        pending_actions=0,
        suspicious_count=0,
        kill_tripped=False,
        cash_missing=False,
        cash_stale=False,
        stale_symbols=[],
        lesson_for={"near_cap": "position-sizing", "rule_triggered": "stop-loss"},
    )
    by_symbol = {i.symbol: i for i in items}
    over = by_symbol["AAA"]
    assert over.kind == "rule_triggered" and over.severity == "soon"
    assert over.title_ko == "AAA 한 종목 최대 비중 넘음"
    # The weight beside the cap, never a gap in "%포인트" (ISSUE-100).
    assert over.detail_ko.startswith("지금 비중 23.0%예요. 최대 비중 20%보다 많아요. ")
    assert "포인트" not in over.title_ko + over.detail_ko
    assert over.route == "/my-standard" and over.lesson_id == "position-sizing"
    assert by_symbol["DDD"].route == "/assets/DDD"
    assert "근접" not in over.title_ko + over.detail_ko and "까지" not in over.title_ko
    for sym in ("BBB", "CCC"):
        at = by_symbol[sym]
        assert at.kind == "near_cap" and at.title_ko == f"{sym} 한 종목 최대 비중에 닿았어요"
        assert "0.0" not in at.title_ko
    assert by_symbol["DDD"].title_ko == "DDD 비중 18.8% · 한 종목 최대 비중 20%"
    assert by_symbol["EEE"].title_ko == "EEE 한 종목 최대 비중에 가까워요"
    assert len(items) == 5
    with pytest.raises(ValueError):
        empty_watch(checks=[check("AAA", over_cap_pt="3", cap_status="over")])


def test_build_watch_reads_the_rule_checks_cap_verdict():
    """ISSUE-123: near and over are `cap_status`, never a gap of its own: 1.5 points under a
    10% cap is "ok" (8.5 of 10), 1.5 under a 20% cap is near. Any excess is over. With cash
    in the whole the title says so."""
    rows = [
        check("AAA", weight_pct=8.5, weight_room_pt=1.5),
        check("BBB", weight_pct=18.5, weight_room_pt=1.5),
        check("CCC", weight_pct=20.02, weight_room_pt=0.0, over_cap_pt=0.02),
        check("DDD", weight_pct=18.5, weight_room_pt=1.5, weight_includes_cash=True),
        check("EEE", weight_pct=25.0, weight_room_pt=0, over_cap_pt=5.0, weight_includes_cash=True),
    ]
    by = {i.symbol: i for i in empty_watch(checks=rows)}
    assert set(by) == {"BBB", "CCC", "DDD", "EEE"}
    assert by["BBB"].title_ko == "BBB 비중 18.5% · 한 종목 최대 비중 20%"
    assert by["CCC"].kind == "rule_triggered"
    assert by["CCC"].detail_ko.startswith("지금 비중 20.02%예요. 최대 비중 20%보다 많아요. ")
    assert by["DDD"].title_ko == "DDD 현금까지 넣은 전체의 18.5% · 한 종목 최대 비중 20%"
    assert by["EEE"].detail_ko.startswith("현금까지 넣은 전체의 25.0%예요. 최대 비중 20%보다 ")


def empty_watch(**over) -> list[WatchItem]:
    args: dict = dict(
        today=TODAY,
        days=7,
        events=[],
        checks=[],
        closures=[],
        pending_actions=0,
        suspicious_count=0,
        kill_tripped=False,
        cash_missing=False,
        cash_stale=False,
        stale_symbols=[],
    )
    args.update(over)
    return build_watch(**args)


def test_build_watch_rejects_bad_input_and_every_item_is_honest():
    with pytest.raises(ValueError):
        empty_watch(days=-1)
    with pytest.raises(ValueError):
        empty_watch(near_pct=-1.0)
    assert empty_watch() == []
    close = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    items = build_watch(
        today=TODAY,
        days=60,
        events=[
            UpcomingEvent("AAA", "earnings", TODAY + timedelta(days=1)),
            UpcomingEvent("BBB", "ex_dividend", TODAY + timedelta(days=2), True),
        ],
        checks=[
            check("AAA", "cut"),
            check("BBB", cut_distance_pct=-4.0, add_distance_pct=-4.0, weight_room_pt=0.0),
        ],
        closures=[
            Closure(TODAY + timedelta(days=10), "holiday", None),
            Closure(TODAY + timedelta(days=42), "early_close", close),
        ],
        pending_actions=1,
        suspicious_count=1,
        kill_tripped=True,
        cash_missing=False,
        cash_stale=True,
        stale_symbols=["AAA"],
    )
    assert {i.kind for i in items} == set(WATCH_KINDS)
    early = next(i for i in items if i.title_ko.startswith("미국 조기 폐장"))
    assert early.title_ko == "미국 조기 폐장 (한국 시각 03:00)"
    text = json.dumps([i.__dict__ for i in items], ensure_ascii=False, default=str)
    assert not BANNED_PATTERN.search(text), BANNED_PATTERN.search(text)
    assert not GRADE_PATTERN.search(text), GRADE_PATTERN.search(text)
    # Every item of a kind a lesson explains links to that lesson (catalog order, first wins).
    for i in items:
        assert i.lesson_id is None  # no `lesson_for` given
    linked = empty_watch(
        kill_tripped=True, cash_stale=True, suspicious_count=1, lesson_for=lessons_for_kinds()
    )
    assert [i.kind for i in linked] == ["kill_switch", "suspicious_trade", "cash_stale"]
    for i in linked:
        assert i.lesson_id == lessons_for_kinds().get(i.kind)


# --- whose standard the rule items name (ISSUE-081) ---------------------------------------------


def test_build_watch_names_the_default_standard_until_one_is_saved():
    checks = [
        check("AAA", "cut"),
        check("BBB", cut_distance_pct=-4.0, add_distance_pct=-4.0),
    ]
    default = empty_watch(checks=checks, standard_saved=False)
    details = {i.kind: i.detail_ko for i in default}
    assert details["rule_triggered"].startswith("기본 기준(보통)의 조건에 들어왔어요")
    assert details["rule_near_cut"].startswith("기본 기준(보통)의 손절선에 가까워요")
    assert details["rule_near_add"].startswith("기본 기준(보통)의 추가 매수 가격에 가까워요")
    text = json.dumps([i.__dict__ for i in default], ensure_ascii=False, default=str)
    assert "내가 정한" not in text
    # Once a standard is saved the same items say it is the user's own.
    saved = {i.kind: i.detail_ko for i in empty_watch(checks=checks, standard_saved=True)}
    assert saved["rule_triggered"].startswith("내가 정한 규칙의 조건에 들어왔어요")
    assert saved["rule_near_cut"].startswith("내가 정한 손절선에 가까워요")


def test_week_says_whether_a_standard_was_saved(client):
    body = client.get("/api/learn/week").json()
    assert body["standard_saved"] is False
    assert client.get("/api/coach/presets").json()["saved"] is False
    put_policy(client)
    body = client.get("/api/learn/week").json()
    assert body["standard_saved"] is True
    assert client.get("/api/coach/presets").json()["saved"] is True


@pytest.mark.parametrize(
    "name", ["policy not json", "policy a list", "cash not json", "cash negative"]
)
def test_a_broken_stored_policy_row_never_fails_the_learn_page(client, db, name):
    """ISSUE-092: a stored policy or cash row that cannot be read is a Korean 422 that says
    where to fix it (or a 200), never a 500, and saving the policy form repairs it."""
    from app.services.coach import STORED_CASH_INVALID_KO, STORED_POLICY_INVALID_KO

    from .test_coach_api import BROKEN_ROWS, assert_plain_refusal, break_row

    seed_mixed(client)
    put_policy(client, cash={"krw": "100000", "usd": "0", "as_of": TODAY.isoformat()})
    column, change = BROKEN_ROWS[name]
    break_row(db, column, change)
    expected = STORED_POLICY_INVALID_KO if column == "policy_json" else STORED_CASH_INVALID_KO
    for path in ("/api/learn/skills", "/api/learn/week"):
        res = client.get(path)
        assert res.status_code < 500, (path, res.text)
        if res.status_code != 200:
            assert assert_plain_refusal(res) == expected, path
    put_policy(client)
    for path in ("/api/learn/skills", "/api/learn/week"):
        assert client.get(path).status_code == 200, path
