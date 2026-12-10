"""No sentence in `backend/app` uses the name of a screen or figure that is gone (ISSUE-115).

The list and the scan are in `tests/old_words.py`; the front end checks the same list in
`frontend/src/lib/sourceWords.test.ts`. If this fails, use the name after the arrow. If a file
teaches the word itself, add it to `EXEMPT` with the reason.
"""

import pytest

from tests.old_words import APP, EXEMPT, OLD_WORDS, app_sources, offenders, stale_exemptions

SOURCES = app_sources()

# Where the same slip got through before: a lesson, a term card, the rule engine's and the
# coach's sentences, a service's line. Each injection goes into the real file's own source.
PLACES = {
    "lesson": "learn/content/stop_loss_and_rules.py",
    "term card": "learn/glossary.py",
    "strategy/rules": "strategy/rules.py",
    "strategy/coach": "strategy/coach.py",
    "services": "services/learn.py",
}
SHAPES = {
    "constant": 'INJECTED_KO = "이 앱의 {old}에서 봐요"',
    "f-string": 'def injected(n):\n    return f"{{n}}개는 {old}에서 봐요"',
    "implicit join": 'INJECTED_KO = (\n    "첫 줄이고 "\n    "{old}에서 봐요"\n)',
    "sum": 'INJECTED_KO = "자세한 것은 " + "{old}에서 봐요"',
    "argument": 'print(dict(detail_ko="{old}에서 봐요"))',
    "inside an f-string value": "def injected(x):\n    return f\"{{'{old}' if x else ''}}에서\"",
}


def test_no_server_sentence_uses_an_old_name():
    assert offenders(SOURCES) == []


def test_exemptions_are_explained_and_still_needed():
    assert stale_exemptions(SOURCES) == []
    for (rel, old), why in EXEMPT.items():
        assert old in OLD_WORDS and why.strip(), (rel, old)
        # Only a lesson may teach a word the screens do not use.
        assert rel.startswith("learn/content/"), rel


def test_a_stale_exemption_is_reported():
    emptied = {**SOURCES, **{rel: "" for rel, _ in EXEMPT}}
    assert len(stale_exemptions(emptied)) == len(EXEMPT) > 0


def test_every_python_file_under_app_is_read():
    assert APP.is_dir() and len(SOURCES) > 100
    assert set(PLACES.values()) <= set(SOURCES)


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("place", PLACES)
def test_every_old_name_is_caught_wherever_it_is_put(place, shape):
    rel = PLACES[place]
    for old in OLD_WORDS:
        injected = SOURCES[rel] + "\n\n" + SHAPES[shape].format(old=old) + "\n"
        hits = offenders({rel: injected})
        assert [h.split("  ")[1].split(" → ")[0] for h in hits] == [old], (place, shape, old)


def test_the_reported_line_is_the_one_with_the_word():
    source = 'A = 1\nB_KO = (\n    "첫 줄 "\n    "코치 화면에서 봐요"\n)\n'
    assert offenders({"services/x.py": source}) == [
        f"services/x.py:4  코치 화면 → {OLD_WORDS['코치 화면']}"
    ]


def test_a_line_break_inside_the_name_does_not_hide_it():
    assert len(offenders({"x.py": 'A = """코치\n  화면에서 봐요"""\n'})) == 1


def test_comments_and_docstrings_are_not_read():
    source = (
        '"""코치 화면 설명."""\n# 총자산\n\n\nclass A:\n    """투자금."""\n\n    x = 1\n'
        '    """내 규칙 점검."""\n\n    def f(self):\n        """%포인트."""\n'
    )
    assert offenders({"x.py": source}) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "규칙 점검은 예측이 아니에요",  # the concept (D-027), not a screen
        "허용 오차를 벗어나면 다시 맞춰요",
        "총 자산",
        "투자원금",
        "지금까지 손익",
        "홈의 '지금 확인할 것'",
        "종목 화면의 '기준으로 보면' 카드",
        "손절 시 손실",
        "이번 주 실적 발표가 있어요",
        "목표 20%, 지금 15%",
    ],
)
def test_current_names_and_concepts_pass(sentence):
    for rel in PLACES.values():
        assert offenders({rel: f'A_KO = "{sentence}"\n'}) == []


def test_an_exemption_covers_its_own_file_and_word_only():
    (rel, old), *_ = EXEMPT
    assert offenders({rel: f'A_KO = "차이 3{old}"\n'}) == []
    assert len(offenders({PLACES["lesson"]: f'A_KO = "차이 3{old}"\n'})) == 1
    assert len(offenders({rel: 'A_KO = "코치 화면"\n'})) == 1
