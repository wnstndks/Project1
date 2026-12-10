"""Content contract for the beginner glossary (`app/learn/glossary.py`, plan L-2).

`Term` already refuses a card that breaks the rules; these tests state every rule against the
real glossary (parametrised over `GLOSSARY`) and against small synthetic terms for the
boundaries. Like the lesson catalog (ISSUE-050), the glossary serves the terms that load and
reports the broken ones in `GLOSSARY_LOAD_ERRORS`, so CI is where a broken term must fail.
"""

from __future__ import annotations

import inspect
import json
import re
from dataclasses import replace

import pytest

import app.learn.glossary as glossary_module
from app.learn.catalog import LESSONS, PLANNED_LESSON_IDS
from app.learn.glossary import (
    EXAMPLE_KINDS,
    GLOSSARY,
    GLOSSARY_LOAD_ERRORS,
    HISTORY_TERM_IDS,
    JARGON_PATTERN,
    JUDGEMENT_PATTERN,
    JUDGEMENT_PATTERN_HISTORY,
    Term,
    find_term,
    get_term,
    to_dict,
)
from app.learn.model import (
    ACCESSED_PATTERN,
    BANNED_PATTERN,
    COST_WORD_PATTERN,
    FOOTNOTE_PATTERN,
    GRADE_PATTERN,
    PERCENT_PATTERN,
    YEAR_PATTERN,
    Reference,
    banned_words_in,
    iter_strings,
    sentences,
)

ID_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
# Front-end copy tests also refuse these (plan L principle 4); the glossary feeds those screens.
FRONT_BANNED_RE = re.compile(r"좋아요|괜찮")
ALL_TERMS = list(GLOSSARY.values())
each_term = pytest.mark.parametrize("term", ALL_TERMS, ids=[t.id for t in ALL_TERMS])

# The beginner words the plan lists (L-2), by the one name each must carry (principle 6).
REQUIRED_NAMES = (
    "주식",
    "ETF",
    "지수",
    "S&P500",
    "나스닥100",
    "레버리지·인버스 ETF",
    "분산",
    "평균단가",
    "수익률",
    "손절선",
    "비중",
    "한 종목 최대 비중",
    "환율과 환차손익",
    "배당",
    "배당락",
    "액면분할",
    "흔들림",
    "고점 대비 하락",
    "PER",
    "시가총액",
    "매출과 이익",
    "실적 발표",
    "코인",
    "김치 프리미엄",
    "리밸런싱",
    "적립식",
    "수수료와 세금",
    "급등 뒤 매수",
    "과거와 미래",
    # Words the persona review (2026-11) hit on screens and could not look up.
    "60일 평균 아래",
    "추가 매수",
    "우위 없음",
    "배당수익률",
    "운용 보수",
    "견딜 수 있는 하락",
    "기본 기준",
)
# Short enough to read on a phone in one go (persona review, 2026-11): the most-opened cards.
SHORT_BODY_TERMS = (
    "etf",
    "sp500",
    "leveraged-inverse-etf",
    "average-cost",
    "stop-loss-line",
    "weight",
    "max-single-weight",
    "below-60-day-average",
    "add-on-buy",
    "no-edge",
    "dividend-yield",
    "expense-ratio",
    "drawdown-tolerance",
    "default-standard",
)
SHORT_BODY_MAX = 300
# Which term carries which "내 돈으로 보면" example (plan L-2, services/glossary.py).
EXPECTED_EXAMPLES = {
    "sp500": "sp500",
    "etf": "etf",
    "diversification": "concentration",
    "weight": "concentration",
    "max-single-weight": "concentration",
    "drawdown": "drawdown",
    "fx-gain-loss": "fx",
}
EXPECTED_DICT_KEYS = {
    "id",
    "name_ko",
    "short_ko",
    "body_ko",
    "example_kind",
    "lesson_ids",
    "aliases",
    "references",
}

REF = Reference(
    title="예시 자료",
    url="https://example.org/ko",
    publisher="예시 기관",
    lang="ko",
    note_ko="2026년 기준으로 확인한 예시 자료입니다.",
    accessed="2026-11",
)
REF_NO_YEAR = replace(REF, url="https://example.org/ko2", note_ko="연도가 없는 예시 자료입니다.")
BODY = "가" * 240 + " 사실 하나를 적습니다[1]."


def make_term(**over) -> Term:
    kwargs = dict(
        id="sample-term",
        name_ko="예시 용어",
        short_ko="예시 용어를 한 문장으로 설명합니다.",
        body_ko=BODY,
        example_kind=None,
        lesson_ids=("etf-and-index",),
        aliases=("예시",),
        references=(REF,),
    )
    kwargs.update(over)
    return Term(**kwargs)


def spec(**over) -> dict:
    """A raw spec as `_TERM_SPECS` holds it (references by key)."""
    base = dict(
        id="sample-term",
        name_ko="예시 용어",
        short_ko="예시 용어를 한 문장으로 설명합니다.",
        body_ko=BODY,
        example_kind=None,
        lesson_ids=("etf-and-index",),
        aliases=("예시",),
        references=("ref",),
    )
    base.update(over)
    return base


SPEC_REFS = {
    "ref": dict(
        title="예시 자료",
        url="https://example.org/ko",
        publisher="예시 기관",
        lang="ko",
        note_ko="2026년 기준으로 확인한 예시 자료입니다.",
        accessed="2026-11",
    )
}


# --- the glossary as a whole --------------------------------------------------------------------


def test_no_term_failed_to_load():
    """The glossary leaves a broken term out instead of failing the app's import; CI is where
    that must still fail (ISSUE-050 pattern)."""
    assert GLOSSARY_LOAD_ERRORS == {}


def test_forty_terms_with_unique_kebab_ids():
    ids = [t.id for t in ALL_TERMS]
    assert len(ids) == 40
    assert len(set(ids)) == len(ids)
    assert all(ID_RE.match(i) for i in ids)
    assert list(GLOSSARY) == ids


def test_every_required_beginner_word_is_a_term_name():
    names = {t.name_ko for t in ALL_TERMS}
    missing = [n for n in REQUIRED_NAMES if n not in names]
    assert missing == []


def test_beginner_order_starts_with_what_is_in_the_account():
    assert list(GLOSSARY)[:6] == [
        "stock",
        "etf",
        "index",
        "sp500",
        "nasdaq100",
        "leveraged-inverse-etf",
    ]


def test_example_kinds_are_in_the_allowed_set_and_each_is_used():
    used = {t.example_kind for t in ALL_TERMS if t.example_kind is not None}
    assert used <= set(EXAMPLE_KINDS)
    assert used == set(EXAMPLE_KINDS)
    for term in ALL_TERMS:
        assert term.example_kind == EXPECTED_EXAMPLES.get(term.id), term.id


def test_every_lesson_id_exists_in_the_catalog():
    for term in ALL_TERMS:
        assert term.lesson_ids, term.id
        for lesson_id in term.lesson_ids:
            assert lesson_id in PLANNED_LESSON_IDS, (term.id, lesson_id)
            assert lesson_id in LESSONS, (term.id, lesson_id)


def test_the_new_beginner_lessons_are_linked_from_the_glossary():
    linked = {lid for t in ALL_TERMS for lid in t.lesson_ids}
    assert {"etf-and-index", "sp500-first", "reading-company-numbers"} <= linked


def test_names_and_aliases_are_unique_across_terms():
    seen: dict[str, str] = {}
    for term in ALL_TERMS:
        for label in term.labels():
            key = re.sub(r"\s+", "", label).casefold()
            assert key not in seen, (label, term.id, seen.get(key))
            seen[key] = term.id


def test_find_term_matches_names_and_aliases_ignoring_case_and_spaces():
    assert find_term("S&P 500") is GLOSSARY["sp500"]
    assert find_term("spy") is GLOSSARY["sp500"]
    assert find_term("나스닥 100") is GLOSSARY["nasdaq100"]
    assert find_term("tqqq") is GLOSSARY["leveraged-inverse-etf"]
    assert find_term("변동성") is GLOSSARY["volatility"]
    assert find_term("추격 매수") is GLOSSARY["chasing-buy"]
    assert find_term("추매") is GLOSSARY["add-on-buy"]
    assert find_term("60일선") is GLOSSARY["below-60-day-average"]
    assert find_term("60일 평균 아래") is GLOSSARY["below-60-day-average"]
    assert find_term("추세 이탈") is None  # old label, removed (ISSUE-074)
    assert find_term("ETF 비용") is GLOSSARY["expense-ratio"]
    assert find_term("보통") is GLOSSARY["default-standard"]
    assert find_term("없는 말") is None


def test_most_opened_cards_stay_short():
    for term_id in SHORT_BODY_TERMS:
        assert len(GLOSSARY[term_id].body_ko) <= SHORT_BODY_MAX, (
            term_id,
            len(GLOSSARY[term_id].body_ko),
        )


def test_leveraged_card_leads_with_the_loss():
    term = GLOSSARY["leveraged-inverse-etf"]
    assert "손실" in term.short_ko and "내릴 때도" in term.short_ko
    first = sentences(term.body_ko)[0]
    assert "36%" in first and "손실" in first


def test_no_edge_card_names_a_statistical_baseline_not_an_index_average():
    body = GLOSSARY["no-edge"].body_ko
    assert "통계 기준선" in body
    assert "시장 평균" not in body


def test_get_term():
    assert get_term("no-such-term") is None
    for term_id, term in GLOSSARY.items():
        assert get_term(term_id) is term


def test_glossary_module_stays_pure():
    src = inspect.getsource(glossary_module)
    for heavy in ("pandas", "sqlalchemy", "fastapi", "httpx", "yfinance"):
        assert heavy not in src, f"glossary must not import {heavy}"


# --- every term ---------------------------------------------------------------------------------


@each_term
def test_lengths(term: Term):
    assert term.name_ko.strip() and len(term.name_ko) <= 20 and "(" not in term.name_ko
    assert 0 < len(term.short_ko) <= 90
    assert len(sentences(term.short_ko)) == 1
    assert 200 <= len(term.body_ko) <= 500


@each_term
def test_short_line_has_no_percent_or_footnote(term: Term):
    assert "%" not in term.short_ko
    assert not FOOTNOTE_PATTERN.search(term.short_ko)


@each_term
def test_no_banned_or_grading_words_anywhere(term: Term):
    assert banned_words_in(term) == []
    for text in iter_strings(term):
        assert not BANNED_PATTERN.search(text), text
        assert not GRADE_PATTERN.search(text), text
        assert not FRONT_BANNED_RE.search(text), text


@each_term
def test_plain_words_no_verdicts_no_market_average(term: Term):
    # Only the card naming the past event may say 거품 (plan M-B); see the bubble tests below.
    verdicts = JUDGEMENT_PATTERN_HISTORY if term.id in HISTORY_TERM_IDS else JUDGEMENT_PATTERN
    for text in (term.name_ko, term.short_ko, term.body_ko):
        assert not JARGON_PATTERN.search(text), text
        assert not verdicts.search(text), text
        assert "시장 평균" not in text, text
        assert "▲" not in text and "▼" not in text, text


@each_term
def test_parentheses_are_few_and_flat(term: Term):
    for text in (term.short_ko, term.body_ko):
        assert text.count("(") <= 2, text
        assert "((" not in text and not re.search(r"\([^)]*\(", text), text


@each_term
def test_references(term: Term):
    assert len(term.references) >= 1
    for r in term.references:
        assert r.url.startswith("https://")
        assert r.title.strip() and r.publisher.strip() and r.note_ko.strip()
        assert r.lang in ("ko", "en")
        assert ACCESSED_PATTERN.match(r.accessed)


@each_term
def test_footnotes_resolve_and_every_reference_is_cited(term: Term):
    cited = {int(n) for n in FOOTNOTE_PATTERN.findall(term.body_ko)}
    assert cited == set(range(1, len(term.references) + 1)), term.id


@each_term
def test_tax_or_fee_figures_cite_a_dated_reference(term: Term):
    for sentence in sentences(term.body_ko):
        if COST_WORD_PATTERN.search(sentence) and PERCENT_PATTERN.search(sentence):
            marks = [int(n) for n in FOOTNOTE_PATTERN.findall(sentence)]
            assert marks, sentence
            notes = [term.references[n - 1].note_ko for n in marks]
            assert any(YEAR_PATTERN.search(note) for note in notes), sentence


def test_capital_gains_tax_figure_cites_the_dated_tax_office_guide():
    """The one tax figure in the glossary (20%, 250만원) sits next to the dated NTS guide."""
    term = GLOSSARY["fees-and-taxes"]
    sentence = next(s for s in sentences(term.body_ko) if "20%" in s)
    marks = [int(n) for n in FOOTNOTE_PATTERN.findall(sentence)]
    assert marks
    assert any(
        term.references[n - 1].publisher == "국세청"
        and YEAR_PATTERN.search(term.references[n - 1].note_ko)
        for n in marks
    )


@each_term
def test_to_dict_is_json_serialisable_with_stable_keys(term: Term):
    d = to_dict(term)
    assert set(d) == EXPECTED_DICT_KEYS
    assert isinstance(d["lesson_ids"], list) and isinstance(d["aliases"], list)
    assert set(d["references"][0]) == {"title", "url", "publisher", "lang", "note_ko", "accessed"}
    assert json.loads(json.dumps(d, ensure_ascii=False)) == d


# --- synthetic boundaries -----------------------------------------------------------------------


def test_a_valid_synthetic_term():
    term = make_term()
    assert term.labels() == ("예시 용어", "예시")


@pytest.mark.parametrize("n", [199, 501])
def test_body_length_out_of_range_is_rejected(n: int):
    body = "가" * (n - 4) + "[1]."
    assert len(body) == n
    with pytest.raises(ValueError):
        make_term(body_ko=body)


@pytest.mark.parametrize("n", [200, 500])
def test_body_length_edges_are_accepted(n: int):
    body = "가" * (n - 4) + "[1]."
    assert len(make_term(body_ko=body).body_ko) == n


def test_short_line_rules():
    assert make_term(short_ko="가" * 89 + ".")
    with pytest.raises(ValueError):
        make_term(short_ko="가" * 90 + ".")
    with pytest.raises(ValueError):
        make_term(short_ko="첫 문장입니다. 둘째 문장입니다.")
    with pytest.raises(ValueError):
        make_term(short_ko="수익률 10%입니다.")
    with pytest.raises(ValueError):
        make_term(short_ko="각주가 붙은 문장입니다[1].")


def test_id_name_and_alias_rules():
    with pytest.raises(ValueError):
        make_term(id="Sample_Term")
    with pytest.raises(ValueError):
        make_term(name_ko="흔들림(변동성)")
    with pytest.raises(ValueError):
        make_term(aliases=("예시 용어",))  # same as the name
    with pytest.raises(ValueError):
        make_term(aliases=("예시", "예 시"))  # same once spaces are ignored
    with pytest.raises(ValueError):
        make_term(aliases=("",))


def test_example_kind_must_be_allowed():
    for kind in EXAMPLE_KINDS:
        assert make_term(example_kind=kind).example_kind == kind
    with pytest.raises(ValueError):
        make_term(example_kind="moon_phase")


def test_references_must_exist_and_all_be_cited():
    with pytest.raises(ValueError):
        make_term(references=())
    with pytest.raises(ValueError):  # [2] points nowhere
        make_term(body_ko=BODY + " 둘째 사실[2].")
    with pytest.raises(ValueError):  # second reference never cited
        make_term(references=(REF, replace(REF, url="https://example.org/2")))
    with pytest.raises(ValueError):  # body cites nothing
        make_term(body_ko="가" * 250)


def test_tax_figure_needs_a_dated_footnote():
    with pytest.raises(ValueError):  # no footnote in that sentence
        make_term(body_ko=BODY + " 양도세는 20%입니다.")
    with pytest.raises(ValueError):  # footnote present but its note_ko has no year
        make_term(
            body_ko=BODY.replace("[1]", "") + " 양도세는 20%입니다[1].",
            references=(REF_NO_YEAR,),
        )
    ok = make_term(body_ko=BODY + " 양도세는 20%입니다[1].")
    assert "20%" in ok.body_ko


def test_wording_rules_are_enforced():
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 이 종목을 추천합니다.")
    with pytest.raises(ValueError):
        make_term(short_ko="내 실력을 보여 주는 숫자입니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 지금은 저평가입니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 이것이 시장 평균입니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 차이는 3%p입니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 20봉 동안 봅니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 1년 창에서 셉니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 베타를 봅니다.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 자산군 비중을 봅니다.")
    assert make_term(body_ko=BODY + " 차이는 3%포인트입니다.")
    assert make_term(body_ko=BODY + " 공부는 수익을 보장하지 않습니다.")


def test_parentheses_rules():
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 바깥(안쪽(더 안쪽)) 괄호.")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 하나(1) 둘(2) 셋(3).")
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 닫히지 않은 (괄호.")
    assert make_term(body_ko=BODY + " 하나(1) 둘(2).")


def test_lesson_ids_shape():
    with pytest.raises(ValueError):
        make_term(lesson_ids=["etf-and-index"])  # not a tuple
    with pytest.raises(ValueError):
        make_term(lesson_ids=("etf-and-index", "etf-and-index"))
    with pytest.raises(ValueError):
        make_term(lesson_ids=("Not An Id",))


# --- loader -------------------------------------------------------------------------------------


def test_load_keeps_the_other_terms_when_one_is_broken(caplog):
    specs = (
        spec(id="good-one", name_ko="좋은 첫째", aliases=()),
        spec(id="too-short", name_ko="짧은 본문", aliases=(), body_ko="짧다[1]."),
        spec(id="bad-lesson", name_ko="없는 강의", aliases=(), lesson_ids=("no-such-lesson",)),
        spec(id="bad-ref", name_ko="없는 자료", aliases=(), references=("missing",)),
        spec(id="alias-clash", name_ko="겹침", aliases=("좋은 첫째",)),
        spec(id="good-one", name_ko="같은 아이디", aliases=()),
        spec(id="good-two", name_ko="좋은 둘째", aliases=()),
    )
    with caplog.at_level("ERROR", logger="app.learn.glossary"):
        terms, errors = glossary_module._load(specs, SPEC_REFS, PLANNED_LESSON_IDS)

    assert list(terms) == ["good-one", "good-two"]
    assert set(errors) == {"too-short", "bad-lesson", "bad-ref", "alias-clash", "good-one#5"}
    assert errors["too-short"].startswith("ValueError: body_ko is")
    assert "no-such-lesson" in errors["bad-lesson"]
    assert errors["bad-ref"].startswith("KeyError")
    assert "good-one" in errors["alias-clash"]
    assert "duplicate term id" in errors["good-one#5"]
    logged = [r.getMessage() for r in caplog.records]
    assert any("too-short" in m for m in logged)


def test_load_names_a_spec_without_an_id_by_its_position():
    terms, errors = glossary_module._load(
        ({"name_ko": "아이디 없음"},), SPEC_REFS, PLANNED_LESSON_IDS
    )
    assert terms == {} and list(errors) == ["#0"]


# Rule-check labels the app no longer shows (ISSUE-074): the chips are now "팔지 다시 볼 때",
# "더 살지 볼 때", "그대로 두기", and the conditions "손절선 아래", "고점에서 내려옴",
# "60일 평균 아래". Aliases are searched too, so an old name cannot come back as a search word.
OLD_RULE_LABELS_RE = re.compile(r"손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토|관망")


@each_term
def test_terms_do_not_use_old_rule_labels(term: Term):
    for text in (*iter_strings(term), *term.aliases):
        assert not OLD_RULE_LABELS_RE.search(text), text


def test_add_on_buy_card_names_the_current_label():
    body = get_term("add-on-buy").body_ko
    assert "'더 살지 볼 때'" in body
    assert "'그대로 두기'" in body


# --- past crashes (plan M-B, lesson `past-booms-and-busts`) -------------------------------------


def test_past_crash_terms_exist_and_link_the_lesson():
    assert find_term("거품") is GLOSSARY["bubble"]
    assert find_term("버블") is GLOSSARY["bubble"]
    assert find_term("거품(버블)") is GLOSSARY["bubble"]
    assert find_term("회복 기간") is GLOSSARY["recovery-period"]
    # The card "과거 폭락이 지금 내 돈에 오면" names this figure "지수가 회복하기까지".
    assert find_term("지수가 회복하기까지") is GLOSSARY["recovery-period"]
    for term_id in ("bubble", "recovery-period"):
        assert GLOSSARY[term_id].lesson_ids[0] == "past-booms-and-busts"


def test_only_the_bubble_card_may_say_geopum():
    """거품 stays a banned verdict on every other card; the exception is one id wide."""
    assert sorted(HISTORY_TERM_IDS) == ["bubble"]
    assert JUDGEMENT_PATTERN.search("거품")
    assert not JUDGEMENT_PATTERN_HISTORY.search("거품")
    for term in ALL_TERMS:
        if term.id in HISTORY_TERM_IDS:
            continue
        for text in (term.name_ko, term.short_ko, term.body_ko):
            assert "거품" not in text, (term.id, text)
    with pytest.raises(ValueError):
        make_term(body_ko=BODY + " 지금은 거품입니다.")
    with pytest.raises(ValueError):  # the other verdicts stay banned on the bubble card
        make_term(id="bubble", body_ko=BODY + " 지금은 비싸다고 봅니다.")
    assert make_term(id="bubble", body_ko=BODY + " 지난 일을 거품이라고 부릅니다.")


def test_bubble_card_says_it_is_known_only_afterwards_and_judges_nothing():
    term = GLOSSARY["bubble"]
    assert "뒤에야" in term.short_ko
    assert "드러나기 전에는" in term.body_ko
    assert "판정을 붙이지 않습니다" in term.body_ko


def test_recovery_card_counts_from_the_peak_like_the_stress_card():
    """Same rule and same S&P500 figures as `strategy/stress.py` and the lesson."""
    term = GLOSSARY["recovery-period"]
    assert "고점 날부터" in term.body_ko
    assert "약 7년 2개월" in term.body_ko and "약 5년 6개월" in term.body_ko
    assert "배당을 뺀 가격" in term.body_ko


# --- screens that were renamed or removed (plan N, ISSUE-105/106) ---------------------------------
# Same list as the lessons (`test_learn_content.OLD_SCREEN_NAMES`): a card must not send the reader
# to a screen that is gone, and "총자산"/"투자금" (two meanings) are not names or search words.


@each_term
def test_terms_do_not_name_old_screens(term: Term):
    from tests.test_learn_content import old_screen_names_in

    for text in (*iter_strings(term), *term.aliases):
        assert old_screen_names_in(text) == [], text


def test_two_meaning_money_words_are_not_search_words():
    """The word "투자금" meant both the money put in and today's value (ISSUE-106): no card."""
    assert find_term("투자금") is None
    assert find_term("총자산") is None
    assert find_term("원금") is GLOSSARY["principal"]


# --- home's "지금까지" (total P&L) ----------------------------------------------------------------
# `services/portfolio.summary`: total_pnl(_krw) = unrealized + realized + dividends (after
# withholding); the FX part (`_fx_pnl_krw`) is inside the unrealized part, not a fourth term.


def test_total_pnl_card_is_found_by_the_home_figure_name():
    term = GLOSSARY["total-pnl"]
    assert term.name_ko == "지금까지 손익"
    assert find_term("지금까지") is term
    assert find_term("총 수익") is term
    assert find_term("총수익") is term
    assert term.example_kind is None


def test_total_pnl_card_states_the_three_parts_and_fx_inside_unrealized():
    body = GLOSSARY["total-pnl"].body_ko
    assert "'평가손익 + 실현손익 + 배당'" in body
    assert "평가손익 안에" in body and "네 번째로 더하지는 않습니다" in body
    assert "원천징수를 뺀" in body
    assert "양도세는 빠져" in body
