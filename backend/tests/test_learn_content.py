"""Content contract for the study-page lessons (D-034, `app/learn/`).

The dataclasses already refuse a lesson that breaks the contract; these tests state every rule
explicitly against the real catalog (parametrised over `LESSONS`) and against small synthetic
lessons for the boundaries. Catalog completeness (14 planned ids, one lesson per skill, every
watch kind explained) is asserted, and so is `LESSON_LOAD_ERRORS == {}`: the catalog serves
the lessons that load and reports the broken ones instead of failing the app's import
(ISSUE-050), so CI must be the place where a broken lesson fails.
"""

from __future__ import annotations

import inspect
import json
import logging
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.learn.catalog as catalog_module
import app.learn.model as model_module
from app.learn.catalog import (
    DEFAULT_FIRST_TOPICS,
    LESSON_LOAD_ERRORS,
    LESSONS,
    PLANNED_LESSON_IDS,
    get_lesson,
)
from app.learn.model import (
    ACCESSED_PATTERN,
    BANNED_PATTERN,
    COST_WORD_PATTERN,
    FOOTNOTE_PATTERN,
    GRADE_PATTERN,
    LESSON_LEVELS,
    PERCENT_PATTERN,
    SECTION_KINDS,
    SKILL_CODES,
    TICKER_TOKEN_PATTERN,
    WATCH_KINDS,
    YEAR_PATTERN,
    Lesson,
    Question,
    Reference,
    Section,
    banned_words_in,
    body_chars,
    iter_strings,
    lesson_minutes,
    sentences,
    to_dict,
)

ID_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
ALL_LESSONS = list(LESSONS.values())
each_lesson = pytest.mark.parametrize("lesson", ALL_LESSONS, ids=[x.id for x in ALL_LESSONS])

EXPECTED_DICT_KEYS = {
    "id",
    "title_ko",
    "level",
    "skill_codes",
    "watch_kinds",
    "summary_ko",
    "sections",
    "general_example_ko",
    "references",
    "quiz",
    "takeaway_ko",
    "minutes",
    "body_chars",
}


# --- synthetic lesson builder -------------------------------------------------------------------

REFS = (
    Reference(
        title="예시 한국어 자료",
        url="https://example.org/ko",
        publisher="예시 기관",
        lang="ko",
        note_ko="2026년 기준으로 확인한 예시 자료입니다.",
        accessed="2026-11",
    ),
    Reference(
        title="Example English source",
        url="https://example.org/en",
        publisher="Example",
        lang="en",
        note_ko="영어 자료입니다.",
        accessed="2026-11",
    ),
)
QUIZ = (
    Question("개념 문항입니다?", ("하나", "둘", "셋"), 0, "첫 번째가 답인 이유입니다."),
    Question(
        "분산하면 손실이 사라진다?",
        ("그렇다", "아니다, 줄어들 뿐이다", "모른다"),
        1,
        "분산은 손실의 폭을 줄일 뿐 없애지 않습니다.",
    ),
    Question(
        "이 앱의 배우기가 보여 주는 것은?",
        ("습관", "주문", "뉴스", "환율"),
        0,
        "앱 설명입니다.",
    ),
)


def make_sections(pad: int) -> tuple[Section, ...]:
    """Three minimal sections; `pad` extra body characters go into a second fact paragraph."""
    paragraphs = ("첫 단락입니다.",) + (("가" * pad,) if pad > 0 else ())
    fact = Section("사실", "fact", paragraphs)
    principle = Section("원칙", "principle", ("둘째 단락입니다.",))
    app = Section("앱", "app", ("셋째 단락입니다.",), route="/learn")
    return (fact, principle, app)


def make_lesson(body: int = 900, **over) -> Lesson:
    """A valid lesson whose body is exactly `body` characters unless `sections` is overridden."""
    base = sum(len(t) for s in make_sections(0) for t in s.texts())
    assert body > base
    kwargs = dict(
        id="sample-lesson",
        title_ko="예시 강의",
        level="basic",
        skill_codes=("chasing",),
        watch_kinds=(),
        summary_ko="예시 요약입니다.",
        sections=make_sections(body - base),
        general_example_ko="AAA를 100만원어치 사고 BBB를 50만원어치 샀습니다.",
        references=REFS,
        quiz=QUIZ,
        takeaway_ko="핵심 한 줄입니다.",
    )
    kwargs.update(over)
    return Lesson(**kwargs)


# --- catalog ------------------------------------------------------------------------------------


BEGINNER_LESSON_IDS = ("etf-and-index", "sp500-first", "reading-company-numbers")
# Valuation verdicts the company-numbers lesson and the glossary must not use (D-036 card rule).
JUDGEMENT_RE = re.compile(r"저평가|고평가|싸다|비싸다|싸게|비싸게|싼 |비싼|헐값|거품")


def test_planned_ids_are_eighteen_unique_kebab_ids():
    """The D-034 table of 14, the three beginner lessons of plan L-2 and the past-crashes
    lesson of plan M-B."""
    assert len(PLANNED_LESSON_IDS) == 18
    assert len(set(PLANNED_LESSON_IDS)) == 18
    assert all(ID_RE.match(i) for i in PLANNED_LESSON_IDS)
    assert set(BEGINNER_LESSON_IDS) <= set(PLANNED_LESSON_IDS)


def test_catalog_reads_beginner_lessons_first():
    """A first-time investor meets ETF, index and S&P500 before sizing and stop rules, and
    every basic lesson comes before every intermediate one."""
    assert PLANNED_LESSON_IDS[:3] == ("etf-and-index", "sp500-first", "diversification-basics")
    levels = [LESSONS[i].level for i in PLANNED_LESSON_IDS if i in LESSONS]
    assert levels == sorted(levels, key=LESSON_LEVELS.index)


def test_default_first_topics_are_the_beginner_basics():
    assert DEFAULT_FIRST_TOPICS == ("etf-and-index", "sp500-first", "diversification-basics")
    assert all(LESSONS[i].level == "basic" for i in DEFAULT_FIRST_TOPICS)


def test_beginner_lessons_are_basic_and_unlinked_to_skills():
    """The three beginner lessons explain concepts; no habit evidence points at them."""
    for lesson_id in BEGINNER_LESSON_IDS:
        lesson = LESSONS[lesson_id]
        assert lesson.level == "basic"
        assert lesson.skill_codes == () and lesson.watch_kinds == ()


def test_sp500_lesson_does_not_call_anything_the_market_average():
    """CLAUDE.md: the forecast baseline is a statistical baseline, never "시장 평균"."""
    lesson = LESSONS["sp500-first"]
    for text in iter_strings(lesson):
        assert "시장 평균" not in text, text
    assert any("통계 기준선" in t for t in lesson.prose())


def test_company_numbers_lesson_has_no_valuation_verdicts():
    lesson = LESSONS["reading-company-numbers"]
    for text in iter_strings(lesson):
        assert not JUDGEMENT_RE.search(text), text


def test_catalog_follows_planned_order_and_keys_match_ids():
    assert list(LESSONS) == [i for i in PLANNED_LESSON_IDS if i in LESSONS]
    for lesson_id, lesson in LESSONS.items():
        assert lesson.id == lesson_id


def test_default_first_topics_are_planned_lessons():
    assert len(DEFAULT_FIRST_TOPICS) == 3
    assert set(DEFAULT_FIRST_TOPICS) <= set(PLANNED_LESSON_IDS)


def test_get_lesson():
    assert get_lesson("no-such-lesson") is None
    for lesson_id, lesson in LESSONS.items():
        assert get_lesson(lesson_id) is lesson


def test_all_planned_lessons_exist():
    assert set(LESSONS) == set(PLANNED_LESSON_IDS)


def test_no_lesson_failed_to_load():
    """The catalog leaves a broken lesson out instead of failing the app's import; CI is
    where that must still fail (ISSUE-050)."""
    assert LESSON_LOAD_ERRORS == {}


def test_every_skill_code_has_a_lesson():
    covered = {c for x in ALL_LESSONS for c in x.skill_codes}
    assert covered == set(SKILL_CODES)


def test_every_watch_kind_is_explained_by_a_lesson():
    covered = {k for x in ALL_LESSONS for k in x.watch_kinds}
    assert covered == set(WATCH_KINDS)


def test_load_keeps_the_other_lessons_when_one_module_is_broken(monkeypatch, caplog):
    """A module that raises (here: the model's validation error) or exports the wrong object
    is recorded under its planned id with the error's first line, logged at ERROR, and left
    out; every other lesson still loads in planned order. A missing module stays a skip."""
    broken, wrong_type = PLANNED_LESSON_IDS[0], PLANNED_LESSON_IDS[1]
    real_import = catalog_module.import_module

    def fake_import(name: str):
        if name == catalog_module._module_name(broken):
            raise ValueError("body is 9 chars; must be 700-1800 (x)\n  second line is dropped")
        if name == catalog_module._module_name(wrong_type):
            return SimpleNamespace(LESSON=object())
        return real_import(name)

    monkeypatch.setattr(catalog_module, "import_module", fake_import)
    with caplog.at_level(logging.ERROR, logger="app.learn.catalog"):
        lessons, errors = catalog_module._load((*PLANNED_LESSON_IDS, "not-written-yet"))

    assert list(lessons) == [i for i in PLANNED_LESSON_IDS if i not in (broken, wrong_type)]
    assert errors == {
        broken: "ValueError: body is 9 chars; must be 700-1800 (x)",
        wrong_type: f"TypeError: {catalog_module._module_name(wrong_type)}.LESSON must be a "
        "Lesson, got object",
    }
    logged = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any(broken in m for m in logged) and any(wrong_type in m for m in logged)


# --- cross-checks with the evidence module (`app/strategy/skills.py`, risk-engineer) and the
# --- week list (`app/services/learn.py`, app-engineer) -----------------------------------------


def test_watch_kinds_match_the_kinds_the_learn_service_emits():
    """`services/learn.py` builds week items with `add("<kind>", ...)` and rejects unknown
    kinds at runtime; this keeps `model.WATCH_KINDS` and that set identical in both directions
    without importing the service (the learn modules stay pure)."""
    source = Path(__file__).resolve().parents[1] / "app" / "services" / "learn.py"
    emitted = set(re.findall(r'\badd\(\s*"([a-z_]+)"', source.read_text(encoding="utf-8")))
    assert emitted == set(WATCH_KINDS)


def test_skill_codes_match_strategy_skill_labels_in_order():
    from app.strategy.skills import SKILL_LABELS_KO

    assert tuple(SKILL_LABELS_KO) == SKILL_CODES


def test_strategy_skill_lessons_point_at_planned_ids():
    from app.strategy.skills import SKILL_LESSONS

    assert set(SKILL_LESSONS) == set(SKILL_CODES)
    for code, lesson_ids in SKILL_LESSONS.items():
        assert lesson_ids, code
        assert set(lesson_ids) <= set(PLANNED_LESSON_IDS), code


def test_written_lessons_are_listed_under_their_skill_codes():
    from app.strategy.skills import SKILL_LESSONS

    for lesson in ALL_LESSONS:
        for code in lesson.skill_codes:
            assert lesson.id in SKILL_LESSONS[code], (lesson.id, code)


def test_learn_modules_stay_pure():
    for module in (model_module, catalog_module):
        src = inspect.getsource(module)
        for heavy in ("pandas", "sqlalchemy", "fastapi", "httpx", "yfinance"):
            assert heavy not in src, f"{module.__name__} must not import {heavy}"


# --- every lesson in the catalog ----------------------------------------------------------------


@each_lesson
def test_id_and_level_and_codes(lesson: Lesson):
    assert ID_RE.match(lesson.id)
    assert lesson.id in PLANNED_LESSON_IDS
    assert lesson.level in LESSON_LEVELS
    assert set(lesson.skill_codes) <= set(SKILL_CODES)
    assert set(lesson.watch_kinds) <= set(WATCH_KINDS)
    assert len(set(lesson.skill_codes)) == len(lesson.skill_codes)
    assert len(set(lesson.watch_kinds)) == len(lesson.watch_kinds)


@each_lesson
def test_sections_shape(lesson: Lesson):
    assert 3 <= len(lesson.sections) <= 5
    kinds = [s.kind for s in lesson.sections]
    assert set(kinds) <= set(SECTION_KINDS)
    assert "fact" in kinds and "principle" in kinds and "app" in kinds
    for s in lesson.sections:
        assert s.heading_ko.strip()
        assert s.paragraphs and all(p.strip() for p in s.paragraphs)
        if s.kind == "app":
            assert s.route is not None and s.route.startswith("/")


@each_lesson
def test_length_limits(lesson: Lesson):
    assert 700 <= body_chars(lesson) <= 1800
    assert len(lesson.summary_ko) <= 120
    assert len(sentences(lesson.summary_ko)) <= 2
    assert len(lesson.takeaway_ko) <= 60
    assert lesson_minutes(lesson) >= 2


@each_lesson
def test_principle_sections_have_no_percent_figures(lesson: Lesson):
    for s in lesson.sections:
        if s.kind == "principle":
            assert all("%" not in t for t in s.texts()), s.heading_ko


@each_lesson
def test_tax_or_fee_figures_cite_a_dated_reference(lesson: Lesson):
    for text in lesson.prose():
        for sentence in sentences(text):
            if COST_WORD_PATTERN.search(sentence) and PERCENT_PATTERN.search(sentence):
                marks = [int(n) for n in FOOTNOTE_PATTERN.findall(sentence)]
                assert marks, sentence
                notes = [lesson.references[n - 1].note_ko for n in marks]
                assert any(YEAR_PATTERN.search(note) for note in notes), sentence


@each_lesson
def test_footnotes_resolve_and_every_reference_is_cited(lesson: Lesson):
    cited: set[int] = set()
    for text in lesson.prose():
        for n in FOOTNOTE_PATTERN.findall(text):
            assert 1 <= int(n) <= len(lesson.references), text
            cited.add(int(n))
    assert cited == set(range(1, len(lesson.references) + 1)), lesson.id


@each_lesson
def test_references(lesson: Lesson):
    assert len(lesson.references) >= 2
    for r in lesson.references:
        assert r.url.startswith("https://")
        assert r.title.strip() and r.publisher.strip() and r.note_ko.strip()
        assert r.lang in ("ko", "en")
        assert ACCESSED_PATTERN.match(r.accessed)
    has_ko = any(r.lang == "ko" for r in lesson.references)
    assert has_ko or any("영어" in r.note_ko for r in lesson.references)


@each_lesson
def test_quiz(lesson: Lesson):
    assert len(lesson.quiz) == 3
    for q in lesson.quiz:
        assert q.prompt_ko.strip() and q.why_ko.strip()
        assert 3 <= len(q.choices) <= 4
        assert len({c.strip() for c in q.choices}) == len(q.choices)
        assert 0 <= q.answer < len(q.choices)
    # One question must be about the app's own screen (the `app` section).
    assert any(any(k in q.prompt_ko for k in ("이 앱", "페이지", "화면")) for q in lesson.quiz)


@each_lesson
def test_no_banned_or_grading_words_anywhere(lesson: Lesson):
    assert banned_words_in(lesson) == []
    for text in iter_strings(lesson):
        assert not BANNED_PATTERN.search(text), text
        assert not GRADE_PATTERN.search(text), text


@each_lesson
def test_trading_day_windows_are_written_as_trading_days(lesson: Lesson):
    """The app writes price windows as "N거래일" (plan L principle 6), never the chart word 봉."""
    for text in iter_strings(lesson):
        assert "봉" not in text, text


@each_lesson
def test_plain_words_for_classes_and_points(lesson: Lesson):
    """Beginner wording (plan L-7): "주식·코인·현금" or "목표 비중" instead of 자산군, and
    "%포인트" instead of "%p"."""
    for text in iter_strings(lesson):
        assert "자산군" not in text, text
        assert "%p" not in text, text


# Names the glossary and the app screens replaced (plan L: one name per idea). A lesson that
# still says one of these teaches a word the reader will not find on any screen.
OLD_NAMES = {
    "종목 상한": "한 종목 최대 비중",
    "비중 상한": "한 종목 최대 비중",
    "코인 상한": "코인 전체 최대 비중",
    "합산 상한": "코인 전체 최대 비중",
    "손절가": "손절선",
    "손절 기준": "손절선",
    "낙폭": "고점 대비 하락",
}


@each_lesson
def test_lessons_use_the_glossary_names(lesson: Lesson):
    for text in iter_strings(lesson):
        for old, new in OLD_NAMES.items():
            assert old not in text, f"{old!r} -> {new!r}: {text}"
        # 변동성 only as the gloss of 흔들림 on first mention: "흔들림(변동성)".
        assert text.count("변동성") == text.count("흔들림(변동성)"), text


# "사고 난 뒤" (after buying) also reads as "after an accident" (사고). Write "산 뒤" instead.
AMBIGUOUS_PHRASES = ("사고 나", "사고 난")


@each_lesson
def test_lessons_avoid_phrases_that_read_two_ways(lesson: Lesson):
    for text in iter_strings(lesson):
        for phrase in AMBIGUOUS_PHRASES:
            assert phrase not in text, f"{phrase!r}: {text}"


def test_rebalancing_lesson_quotes_the_current_habit_label():
    from app.strategy.skills import SKILL_LABELS_KO

    lesson = LESSONS["rebalancing-bands"]
    label = SKILL_LABELS_KO["class_drift"]
    assert any(f"'{label}'" in t for t in lesson.prose()), label


@each_lesson
def test_general_example_uses_only_synthetic_tickers(lesson: Lesson):
    tokens = set(TICKER_TOKEN_PATTERN.findall(lesson.general_example_ko))
    assert tokens <= {"AAA", "BBB"}, tokens
    assert tokens, "the general example should name AAA or BBB"


@each_lesson
def test_to_dict_is_json_serialisable_with_stable_keys(lesson: Lesson):
    d = to_dict(lesson)
    assert set(d) == EXPECTED_DICT_KEYS
    assert d["minutes"] == lesson_minutes(lesson)
    assert d["body_chars"] == body_chars(lesson)
    assert isinstance(d["sections"], list) and isinstance(d["skill_codes"], list)
    assert set(d["sections"][0]) == {
        "heading_ko",
        "kind",
        "paragraphs",
        "bullets",
        "callout_ko",
        "route",
    }
    assert set(d["references"][0]) == {"title", "url", "publisher", "lang", "note_ko", "accessed"}
    assert set(d["quiz"][0]) == {"prompt_ko", "choices", "answer", "why_ko"}
    dumped = json.dumps(d, ensure_ascii=False)
    assert json.loads(dumped) == d


# --- synthetic boundaries -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "minutes"), [(799, 2), (800, 2), (801, 3), (1200, 3), (1201, 4), (1500, 4), (1800, 5)]
)
def test_lesson_minutes_boundaries(body: int, minutes: int):
    lesson = make_lesson(body=body)
    assert body_chars(lesson) == body
    assert lesson_minutes(lesson) == minutes


@pytest.mark.parametrize("body", [699, 1801])
def test_body_length_out_of_range_is_rejected(body: int):
    with pytest.raises(ValueError):
        make_lesson(body=body)


def test_body_length_edges_are_accepted():
    assert body_chars(make_lesson(body=700)) == 700
    assert body_chars(make_lesson(body=1800)) == 1800


def test_question_answer_out_of_range():
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘", "셋"), 3, "설명")
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘", "셋"), -1, "설명")
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘", "셋"), True, "설명")


def test_question_choices_distinct_and_counted():
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "하나", "셋"), 0, "설명")
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘"), 0, "설명")
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘", "셋", "넷", "다섯"), 0, "설명")
    with pytest.raises(ValueError):
        Question("문항?", ("하나", "둘", "셋"), 0, "   ")


def test_principle_section_rejects_percent():
    with pytest.raises(ValueError):
        Section("원칙", "principle", ("비용은 1%입니다.",))
    with pytest.raises(ValueError):
        Section("원칙", "principle", ("비용 이야기.",), bullets=("수수료 0.1%",))


def test_app_section_requires_route():
    with pytest.raises(ValueError):
        Section("앱", "app", ("이 앱에서는.",))
    with pytest.raises(ValueError):
        Section("앱", "app", ("이 앱에서는.",), route="learn")
    assert Section("앱", "app", ("이 앱에서는.",), route="/learn").route == "/learn"


def test_tax_figure_needs_footnote_with_dated_note():
    def with_fact(text: str) -> tuple[Section, ...]:
        fact, principle, app = make_sections(880)
        return (replace(fact, paragraphs=fact.paragraphs + (text,)), principle, app)

    with pytest.raises(ValueError):  # no footnote in that sentence
        make_lesson(sections=with_fact("배당 원천징수는 15%입니다."))
    with pytest.raises(ValueError):  # footnote present but its note_ko has no year
        make_lesson(sections=with_fact("배당 원천징수는 15%입니다[2]."))
    ok = make_lesson(sections=with_fact("배당 원천징수는 15%입니다[1]."))
    assert "15%" in ok.sections[0].paragraphs[-1]


def test_footnote_must_point_at_an_existing_reference():
    with pytest.raises(ValueError):
        make_lesson(takeaway_ko="핵심 한 줄입니다[3].")
    with pytest.raises(ValueError):
        make_lesson(takeaway_ko="핵심 한 줄입니다[0].")


def test_banned_words_are_rejected_in_any_field():
    with pytest.raises(ValueError):
        make_lesson(takeaway_ko="이 종목을 추천합니다.")
    with pytest.raises(ValueError):
        make_lesson(summary_ko="가격이 오를 때 삽니다.")
    with pytest.raises(ValueError):
        Reference("제목", "https://example.org", "기관", "ko", "레벨 1 자료", "2026-11")
    with pytest.raises(ValueError):
        Question("내 실력은?", ("하나", "둘", "셋"), 0, "설명")
    with pytest.raises(ValueError):
        make_lesson(takeaway_ko="수익을 보장합니다.")


def test_negated_guarantee_is_allowed():
    lesson = make_lesson(takeaway_ko="공부는 수익을 보장하지 않습니다.")
    assert banned_words_in(lesson) == []


def test_general_example_rejects_other_tickers():
    with pytest.raises(ValueError):
        make_lesson(general_example_ko="SPY를 100만원어치 샀습니다.")
    with pytest.raises(ValueError):
        make_lesson(general_example_ko="AAA를 USD로 샀습니다.")


def test_summary_and_takeaway_limits():
    with pytest.raises(ValueError):
        make_lesson(summary_ko="가" * 121)
    with pytest.raises(ValueError):
        make_lesson(summary_ko="첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다.")
    with pytest.raises(ValueError):
        make_lesson(takeaway_ko="가" * 61)


def test_lesson_structure_limits():
    fact, principle, app = make_sections(880)
    with pytest.raises(ValueError):  # no app section
        make_lesson(sections=(fact, principle, replace(app, kind="fact", route=None)))
    with pytest.raises(ValueError):  # too few sections
        make_lesson(sections=(fact, app))
    with pytest.raises(ValueError):  # unknown codes
        make_lesson(skill_codes=("gambling",))
    with pytest.raises(ValueError):
        make_lesson(watch_kinds=("moon_phase",))
    with pytest.raises(ValueError):  # bad id
        make_lesson(id="Chasing_Buys")
    with pytest.raises(ValueError):  # quiz count
        make_lesson(quiz=QUIZ[:2])
    with pytest.raises(ValueError):  # references count
        make_lesson(references=REFS[:1])
    with pytest.raises(ValueError):  # English only without a stated reason
        en_a = replace(REFS[1], note_ko="자료입니다.")
        en_b = replace(REFS[1], url="https://example.org/en2", note_ko="둘째 자료입니다.")
        make_lesson(references=(en_a, en_b))
    assert make_lesson(references=(replace(REFS[1], note_ko="자료입니다."), REFS[1]))
    with pytest.raises(ValueError):  # http reference
        make_lesson(references=(replace(REFS[0], url="http://example.org"), REFS[1]))


# Rule-check labels the app no longer shows (ISSUE-074). The rule chips now read
# "팔지 다시 볼 때" / "더 살지 볼 때" / "그대로 두기", and the conditions "손절선 아래",
# "고점에서 내려옴", "60일 평균 아래"; a lesson naming an old label sends the reader looking
# for a word no screen has.
OLD_RULE_LABELS_RE = re.compile(r"손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토|관망")


@each_lesson
def test_lessons_do_not_use_old_rule_labels(lesson: Lesson):
    for text in iter_strings(lesson):
        assert not OLD_RULE_LABELS_RE.search(text), text


def test_old_rule_labels_pattern_catches_each_old_label():
    for old in ("손절 검토", "추세 이탈", "이익 보전 검토", "추매 검토", "매도 검토", "관망"):
        assert OLD_RULE_LABELS_RE.search(f"규칙 점검은 '{old}'를 보여 줍니다."), old
    for current in ("팔지 다시 볼 때", "더 살지 볼 때", "그대로 두기", "손절선 아래"):
        assert not OLD_RULE_LABELS_RE.search(current), current


# --- past crashes (plan M-B) ----------------------------------------------------------------------


def _date_ko(d) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일"


def test_past_crashes_lesson_is_a_basic_lesson_before_sizing():
    lesson = LESSONS["past-booms-and-busts"]
    assert lesson.level == "basic"
    assert lesson.skill_codes == () and lesson.watch_kinds == ()
    order = list(PLANNED_LESSON_IDS)
    assert order.index("past-booms-and-busts") < order.index("position-sizing")
    assert "past-booms-and-busts" not in DEFAULT_FIRST_TOPICS


def test_past_crashes_lesson_uses_the_stress_card_windows():
    """The lesson and the card "과거 폭락이 지금 내 돈에 오면" show the same peak and trough
    dates (`strategy/stress.py` SCENARIOS) and the same recovery wording (from the peak)."""
    from app.strategy.stress import SCENARIOS

    text = " ".join(LESSONS["past-booms-and-busts"].prose())
    by_id = {s.id: s for s in SCENARIOS}
    for scenario_id in ("dotcom", "gfc", "crypto2018"):
        s = by_id[scenario_id]
        assert _date_ko(s.start) in text, scenario_id
        assert _date_ko(s.end) in text, scenario_id
    # Calendar days from the peak, as `durationKo` writes them on the card.
    for words in ("약 7년 2개월", "약 5년 6개월", "약 2년 11개월"):
        assert words in text, words
    for scenario in SCENARIOS:
        assert scenario.name_ko in text, scenario.name_ko


def test_past_crashes_app_section_points_at_the_card():
    from app.strategy.stress import TITLE_KO

    lesson = LESSONS["past-booms-and-busts"]
    app_sections = [s for s in lesson.sections if s.kind == "app"]
    # The card moved from "내 기준" to "내 돈 자세히 › 흔들림" (plan N).
    assert [s.route for s in app_sections] == ["/portfolio?tab=swing"]
    assert any(f"'{TITLE_KO}'" in t for t in app_sections[0].texts())
    assert any(TITLE_KO in q.prompt_ko for q in lesson.quiz)


def test_past_crashes_lesson_states_timing_rules_failed():
    """S3-S5 were scored 2026-11-27 and all rejected; the lesson says so and names no timing."""
    lesson = LESSONS["past-booms-and-busts"]
    principle = " ".join(t for s in lesson.sections if s.kind == "principle" for t in s.texts())
    assert "시험했습니다" in principle and "넘지 못했습니다" in principle
    assert "아직 결과가 나오지 않았" not in principle and "시험하고" not in principle
    assert "말하지 않습니다" in principle


def test_past_crashes_quiz_asks_the_limit_and_the_answer_is_no():
    lesson = LESSONS["past-booms-and-busts"]
    limit = next(q for q in lesson.quiz if "다음 폭락 시점을 맞힐 수 있다" in q.prompt_ko)
    assert limit.choices[limit.answer].startswith("아니다")
    assert all(c.startswith("그렇다") for i, c in enumerate(limit.choices) if i != limit.answer)


def test_past_crashes_figures_are_cited_to_dated_sources():
    """Each figure sentence cites a reference, and every reference states when it was checked
    or what year it is from."""
    lesson = LESSONS["past-booms-and-busts"]
    for text in lesson.prose():
        for sentence in sentences(text):
            if PERCENT_PATTERN.search(sentence) and "AAA" not in sentence:
                assert FOOTNOTE_PATTERN.search(sentence), sentence
    for r in lesson.references:
        assert YEAR_PATTERN.search(r.note_ko) or r.title == "Mutual Funds, Past Performance", r


# Habit labels that were renamed in `strategy/skills.SKILL_LABELS_KO`; a lesson must not quote them.
OLD_HABIT_LABELS = {
    "정한 규칙 어기기": "rule_breaking",
}
# Lessons quote a habit as "배우기의 '<label>' 항목" (the tab's name; "공부 페이지" is gone).
HABIT_QUOTE_PATTERN = re.compile(r"배우기의 '([^']+)' 항목")


@each_lesson
def test_lessons_quote_habits_by_their_current_label(lesson: Lesson):
    from app.strategy.skills import SKILL_LABELS_KO

    labels = set(SKILL_LABELS_KO.values())
    for text in iter_strings(lesson):
        for quoted in HABIT_QUOTE_PATTERN.findall(text):
            assert quoted in labels, f"{quoted!r} is not a current habit label: {text}"
        for old, code in OLD_HABIT_LABELS.items():
            assert old not in text, f"{old!r} -> {SKILL_LABELS_KO[code]!r}: {text}"


def test_old_habit_labels_are_really_gone_from_skills():
    from app.strategy.skills import SKILL_LABELS_KO

    for old, code in OLD_HABIT_LABELS.items():
        assert SKILL_LABELS_KO[code] != old


def test_stop_loss_lesson_quotes_the_current_rule_breaking_label():
    from app.strategy.skills import SKILL_LABELS_KO

    lesson = LESSONS["stop-loss-and-rules"]
    label = SKILL_LABELS_KO["rule_breaking"]
    assert any(f"'{label}'" in t for t in lesson.prose()), label


# --- readers who never chose a standard (D-040, ISSUE-081) ----------------------------------------
# Someone who never saved a standard (`GET /api/coach/presets` → `saved=false`) reads the same
# lessons and term cards; the app checks them against the default standard ("보통"). Static
# content cannot tell the two readers apart, so it never says the reader set anything: "내가
# 정한", "내가 저장한", "내 정책", "내 규칙". The menu title "내 규칙 점검" was the one exception;
# that screen is gone (plan N, ISSUE-105), so the exception is gone too.
OWNED_STANDARD_RE = re.compile(r"내가 정한|내가 저장한|내 정책|내 규칙")


@each_lesson
def test_lessons_do_not_assume_the_reader_set_a_standard(lesson: Lesson):
    for text in iter_strings(lesson):
        assert not OWNED_STANDARD_RE.search(text), text


def test_glossary_does_not_assume_the_reader_set_a_standard():
    from app.learn.glossary import GLOSSARY, GLOSSARY_LOAD_ERRORS

    assert GLOSSARY_LOAD_ERRORS == {}
    assert GLOSSARY
    for term in GLOSSARY.values():
        for text in iter_strings(term):
            assert not OWNED_STANDARD_RE.search(text), (term.id, text)


def test_owned_standard_pattern_catches_each_phrase():
    for owned in (
        "내가 정한 규칙의 점검 결과",
        "내가 저장한 규칙을 점검합니다",
        "리밸런싱 표는 내 정책과 지금의 차이",
        "내 규칙을 저장하면",
        "내 규칙.",
        "전체 화면의 '내 규칙 점검'에서 봅니다.",
    ):
        assert OWNED_STANDARD_RE.search(owned), owned
    for neutral in (
        "정해 둔 규칙(고르지 않았으면 기본 기준)의 점검 결과",
        "미리 정해 둔 손절선",
    ):
        assert not OWNED_STANDARD_RE.search(neutral), neutral


# --- screens that were renamed or removed (plan N, ISSUE-105/106) ---------------------------------
# A lesson or term card naming one of these sends the reader looking for a screen, a list or a
# field that no longer exists, or uses a word with two meanings. Now: "내 돈 자세히" (탭: 성과·구성·
# 흔들림·앞으로), home's "지금 확인할 것" (the one list of things to check), "배우기" (the tab),
# "내 기준" (세부 조정·비중 맞추기), the asset page's "기준으로 보면" card and its "손절 시 손실"
# row. "총 자산" (with a space) is home's name for today's value of what I hold and "투자원금" the
# money put in; "총자산" (the coach's old name, cash included) and "투자금" (used for both) are
# gone (the front end refuses them too, `frontend/src/lib/sourceWords.test.ts`).
OLD_SCREEN_NAMES = (
    "내 자산 자세히",
    "이번 주 목록",
    "이번 주 볼 것",
    "공부 페이지",
    "공부 화면",
    "배우기 화면",
    "코치 화면",
    "코치 페이지",
    "규칙 화면",
    "규칙 페이지",
    "내 규칙 점검",
    "손절 시 손실액",
    "총자산",
    "투자금",
    # Home's "지금까지" is the term card "지금까지 손익" (`total-pnl`); "총손익" names no screen.
    "총손익",
    "총 손익",
)


def old_screen_names_in(text: str) -> list[str]:
    return [old for old in OLD_SCREEN_NAMES if old in text]


@each_lesson
def test_lessons_do_not_name_old_screens(lesson: Lesson):
    for text in iter_strings(lesson):
        assert old_screen_names_in(text) == [], text


def test_old_screen_names_are_caught_and_current_names_are_not():
    for old in OLD_SCREEN_NAMES:
        assert old_screen_names_in(f"이 앱의 {old}에서 봅니다.") == [old], old
    for current in (
        "'내 돈 자세히' 구성 탭의 '김치 프리미엄' 카드",
        "홈의 '지금 확인할 것'",
        "배우기의 '한 곳에 몰림' 항목",
        "종목 화면 '기준으로 보면' 카드의 '손절 시 손실'",
        "총 자산(가진 종목의 지금 가치)",
        "투자원금",
        "이번 주 실적 발표가 있어요",
    ):
        assert old_screen_names_in(current) == [], current
