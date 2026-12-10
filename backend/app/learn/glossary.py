"""Glossary for first-time investors (plan L-2): one plain card per word the app uses.

Single source of the terms the screens underline ("모르는 말은 눌러서"). Pure data, no DB,
no network. Each `Term` validates itself at construction with the same honesty rules the
lessons use (`model.check_wording`, `model.check_footnotes`): no advice or grading words, a
tax/fee `%` figure only in a sentence that cites a dated `[n]` reference, plus glossary rules:

- `short_ko`: one sentence of at most 90 characters, no `%`, no footnote;
- `body_ko`: 200-500 characters, every `[n]` resolves and every reference is cited;
- plain words: no `%p`, 봉, 창, 베타, 자산군 jargon, at most two parentheses, none nested; no
  valuation verdicts (저평가·비싸다·거품 …; only the `bubble` card of `HISTORY_TERM_IDS` may
  say 거품, as the name of a past event) and never "시장 평균" (the forecast baseline is not a
  market);
- `example_kind`: which "내 돈으로 보면" example the service can compute, or None;
- `lesson_ids`: existing lesson ids (checked by the loader against `PLANNED_LESSON_IDS`).

Terms are written as plain kwargs in `_TERM_SPECS` (references by key into `_REFS`) and built
one at a time by `_load`, so a term that fails is left out of `GLOSSARY` and recorded in
`GLOSSARY_LOAD_ERRORS` (id → first line of the error) and the log instead of failing the
app's import — the ISSUE-050 pattern of `catalog.LESSON_LOAD_ERRORS`. The content tests assert
the dict is empty. `GLOSSARY` keeps the beginner reading order of `_TERM_SPECS`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.learn.catalog import PLANNED_LESSON_IDS
from app.learn.model import (
    FOOTNOTE_PATTERN,
    ID_PATTERN,
    Reference,
    check_footnotes,
    check_wording,
    sentences,
)

log = logging.getLogger(__name__)

ExampleKind = Literal["sp500", "concentration", "drawdown", "fx", "etf"]
EXAMPLE_KINDS: tuple[str, ...] = ("sp500", "concentration", "drawdown", "fx", "etf")

SHORT_MAX_CHARS = 90
BODY_CHARS_MIN = 200
BODY_CHARS_MAX = 500
NAME_MAX_CHARS = 20
MAX_PARENTHESES = 2

# App-internal jargon the beginner screens replaced (plan L principles 6-7): "%p" (write
# "%포인트"), "20봉" (write "20거래일"), "1년 창", "베타", "자산군" (write "주식·코인·현금" or
# "목표 비중"). "창" only as a standalone word ("창에서"), not inside 창업 and the like.
JARGON_PATTERN = re.compile(r"%p|베타|봉|자산군|(?<![가-힣])창(?:에서|의|을| )")
# Valuation verdicts (the fundamentals card rule, D-036) and the market-average name the
# forecast baseline must never get (CLAUDE.md).
JUDGEMENT_PATTERN = re.compile(r"저평가|고평가|싸다|비싸다|싸게|비싸게|싼 |비싼|헐값|거품")
MARKET_AVERAGE_PHRASE = "시장 평균"
# "거품" as a verdict on a price today stays banned everywhere. The one exception is the card
# that names the past event (plan M-B, lesson `past-booms-and-busts`): it may say the word,
# because its job is to say that a bubble is only confirmed after it bursts. Every other
# verdict word stays banned on that card too.
HISTORY_TERM_IDS: frozenset[str] = frozenset({"bubble"})
JUDGEMENT_PATTERN_HISTORY = re.compile(r"저평가|고평가|싸다|비싸다|싸게|비싸게|싼 |비싼|헐값")


def _norm_label(text: str) -> str:
    """Lookup key for a name or alias: case-folded, spaces removed."""
    return re.sub(r"\s+", "", text).casefold()


def _check_plain(name: str, text: str, *, history: bool = False) -> None:
    hit = JARGON_PATTERN.search(text)
    if hit:
        raise ValueError(f"{name} uses app jargon {hit.group(0)!r}: {text!r}")
    hit = (JUDGEMENT_PATTERN_HISTORY if history else JUDGEMENT_PATTERN).search(text)
    if hit:
        raise ValueError(f"{name} uses a valuation verdict {hit.group(0)!r}: {text!r}")
    if MARKET_AVERAGE_PHRASE in text:
        raise ValueError(f"{name} must not say {MARKET_AVERAGE_PHRASE!r}: {text!r}")


def _check_parentheses(name: str, text: str) -> None:
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            if depth > 1:
                raise ValueError(f"{name} has nested parentheses: {text!r}")
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"{name} has an unbalanced ')': {text!r}")
    if depth:
        raise ValueError(f"{name} has an unclosed '(': {text!r}")
    if text.count("(") > MAX_PARENTHESES:
        raise ValueError(f"{name} has more than {MAX_PARENTHESES} parentheses: {text!r}")


@dataclass(frozen=True)
class Term:
    id: str  # kebab-case ascii, stable (the API and the Term component key on it)
    name_ko: str  # the one name the app uses for this idea
    short_ko: str  # one sentence, <= 90 chars: what the popover shows first
    body_ko: str  # 200-500 chars, plain sentences, facts cite [n]
    example_kind: ExampleKind | None  # which "내 돈으로 보면" line the service can build
    lesson_ids: tuple[str, ...]  # related lessons, most relevant first
    aliases: tuple[str, ...]  # other words a reader may type or see for the same idea
    references: tuple[Reference, ...]  # >= 1, cited as [1], [2] … in body_ko

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not ID_PATTERN.match(self.id):
            raise ValueError(f"id must be kebab-case ascii, got {self.id!r}")

        if not isinstance(self.name_ko, str) or not self.name_ko.strip():
            raise ValueError("name_ko must be a non-empty string")
        if len(self.name_ko) > NAME_MAX_CHARS or "(" in self.name_ko:
            raise ValueError(
                f"name_ko must be at most {NAME_MAX_CHARS} chars without parentheses "
                f"(put other names in aliases): {self.name_ko!r}"
            )

        if not isinstance(self.short_ko, str) or not self.short_ko.strip():
            raise ValueError("short_ko must be a non-empty string")
        if len(self.short_ko) > SHORT_MAX_CHARS:
            raise ValueError(
                f"short_ko is {len(self.short_ko)} chars (max {SHORT_MAX_CHARS}) ({self.id})"
            )
        if len(sentences(self.short_ko)) != 1:
            raise ValueError(f"short_ko must be exactly one sentence ({self.id})")
        if "%" in self.short_ko:
            raise ValueError(f"short_ko must not contain '%' ({self.id})")
        if FOOTNOTE_PATTERN.search(self.short_ko):
            raise ValueError(f"short_ko must not carry a footnote ({self.id})")

        if not isinstance(self.body_ko, str) or not self.body_ko.strip():
            raise ValueError("body_ko must be a non-empty string")
        if not BODY_CHARS_MIN <= len(self.body_ko) <= BODY_CHARS_MAX:
            raise ValueError(
                f"body_ko is {len(self.body_ko)} chars; must be "
                f"{BODY_CHARS_MIN}-{BODY_CHARS_MAX} ({self.id})"
            )

        if self.example_kind is not None and self.example_kind not in EXAMPLE_KINDS:
            raise ValueError(
                f"example_kind must be one of {EXAMPLE_KINDS} or None, got {self.example_kind!r}"
            )

        if not isinstance(self.lesson_ids, tuple):
            raise ValueError("lesson_ids must be a tuple")
        for lesson_id in self.lesson_ids:
            if not isinstance(lesson_id, str) or not ID_PATTERN.match(lesson_id):
                raise ValueError(f"lesson_ids has a malformed id {lesson_id!r}")
        if len(set(self.lesson_ids)) != len(self.lesson_ids):
            raise ValueError(f"lesson_ids has duplicates: {self.lesson_ids}")

        if not isinstance(self.aliases, tuple):
            raise ValueError("aliases must be a tuple of strings")
        labels = [self.name_ko]
        for alias in self.aliases:
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("aliases must be non-empty strings")
            labels.append(alias)
        keys = [_norm_label(x) for x in labels]
        if len(set(keys)) != len(keys):
            raise ValueError(f"name_ko and aliases must differ (ignoring case/spaces): {labels}")

        if (
            not isinstance(self.references, tuple)
            or not self.references
            or not all(isinstance(r, Reference) for r in self.references)
        ):
            raise ValueError("references must be a non-empty tuple of Reference")

        cited = {int(n) for n in FOOTNOTE_PATTERN.findall(self.body_ko)}
        expected = set(range(1, len(self.references) + 1))
        if cited != expected:
            raise ValueError(
                f"body_ko must cite each reference exactly by [1]..[{len(self.references)}], "
                f"cited {sorted(cited)} ({self.id})"
            )
        check_footnotes((self.short_ko, self.body_ko), self.references)

        for field_name, text in (
            ("name_ko", self.name_ko),
            ("short_ko", self.short_ko),
            ("body_ko", self.body_ko),
        ):
            _check_plain(f"{field_name} of {self.id!r}", text, history=self.id in HISTORY_TERM_IDS)
        _check_parentheses(f"short_ko of {self.id!r}", self.short_ko)
        _check_parentheses(f"body_ko of {self.id!r}", self.body_ko)
        check_wording(f"term {self.id!r}", self)

    def labels(self) -> tuple[str, ...]:
        """The name first, then the aliases."""
        return (self.name_ko, *self.aliases)


def to_dict(term: Term) -> dict[str, Any]:
    """JSON shape for the API. Keys: id, name_ko, short_ko, body_ko, example_kind,
    lesson_ids[], aliases[], references[] (each: title, url, publisher, lang, note_ko,
    accessed). Keep the key names stable."""
    return {
        "id": term.id,
        "name_ko": term.name_ko,
        "short_ko": term.short_ko,
        "body_ko": term.body_ko,
        "example_kind": term.example_kind,
        "lesson_ids": list(term.lesson_ids),
        "aliases": list(term.aliases),
        "references": [
            {
                "title": r.title,
                "url": r.url,
                "publisher": r.publisher,
                "lang": r.lang,
                "note_ko": r.note_ko,
                "accessed": r.accessed,
            }
            for r in term.references
        ],
    }


# --- references (built per term inside `_load`, so one bad entry drops only its terms) ---------

_INVESTOR_GOV = "https://www.investor.gov/introduction-investing"
_GLOSSARY_URL = _INVESTOR_GOV + "/investing-basics/glossary/"
_KCIE_MOBILE = "https://www.kcie.or.kr/mobile/guide/"

_REFS: dict[str, dict[str, str]] = {
    "sec_stocks": dict(
        title="Stocks",
        url=_INVESTOR_GOV + "/investing-basics/investment-products/stocks",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "주식은 회사의 소유권 일부를 주는 증권이고, 주가는 회사 안의 일과 정치·시장 "
            "같은 바깥 사건에 함께 움직인다고 설명하는 안내 페이지입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_risk": dict(
        title="What is Risk?",
        url=_INVESTOR_GOV + "/investing-basics/what-risk",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "회사가 망하면 보통주 주주가 가장 나중에 남은 것을 나누고, 망할 걱정이 없는 "
            "회사라도 주가는 오르내리며 대형주 전체도 평균 3년에 한 번꼴로 손실이 난 해가 "
            "있었다고 적는 안내 페이지입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_etf": dict(
        title="Exchange-Traded Funds (ETFs)",
        url=(
            _INVESTOR_GOV
            + "/investing-basics/investment-products/mutual-funds-and-exchange-traded-2"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "ETF가 여러 투자자의 돈을 모아 주식·채권 등에 넣고 거래소에서 시장 가격으로 "
            "사고판다는 설명, 종목이 적거나 한 종목만 따르는 ETF도 있다는 점, 작은 비용 "
            "차이가 오랜 기간 큰 수익 차이가 된다는 점을 적은 안내 페이지입니다. 영어 "
            "자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_index_fund": dict(
        title="Index Fund",
        url=_GLOSSARY_URL + "index-fund",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "지수 펀드는 비용을 떼기 전 기준으로 특정 지수와 거의 같은 수익을 내도록 만든 "
            "펀드이고 ETF도 그 형태가 될 수 있다는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_market_indices": dict(
        title="Market Indices",
        url=_GLOSSARY_URL + "market-indices",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "지수는 한 시장이나 업종을 대표하는 주식 묶음의 성과를 따라가는 것이라고 정의하고 "
            "다우존스·S&P500·윌셔5000을 예로 드는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_etf": dict(
        title="#6. 7가지 투자매력을 가진 ETF [대체, 어떻게 투자하죠?]",
        url="https://www.kcie.or.kr/guide/3/18/web_view?content_idx=870",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "2020년 6월 글. ETF를 '상장된 인덱스 펀드'로 풀어 쓰고, 1주만 사도 여러 종목에 "
            "분산한 효과가 난다고 설명합니다. 시장 규모 숫자는 작성 시점 기준이라 인용하지 "
            "않습니다."
        ),
        accessed="2026-11",
    ),
    "ssga_spy": dict(
        title="State Street SPDR S&P 500 ETF Trust (SPY)",
        url="https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy",
        publisher="State Street Global Advisors (SPY 운용사)",
        lang="en",
        note_ko=(
            "2026년 11월 확인. S&P500을 미국 주식시장 대형주 부분의 성과를 재도록 만든 "
            "지수로, 유통 주식 기준 시가총액 가중이며 11개 업종에 걸친 회사를 담는다고 "
            "설명하고, 2026년 11월 24일 기준 지수 구성 종목 수를 503개로(한 회사가 여러 종류의 "
            "주식으로 들어가 회사 수는 그보다 조금 적음), SPY가 1993년 1월에 상장했다고 적는 "
            "운용사 페이지입니다. 지수 설명 "
            "범위에서만 인용합니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "nasdaq_ndx": dict(
        title="NASDAQ-100 Index (NDX) Overview",
        url="https://indexes.nasdaqomx.com/Index/Overview/NDX",
        publisher="Nasdaq Global Indexes",
        lang="en",
        note_ko=(
            "나스닥100은 나스닥 거래소에 상장된 미국·외국 회사 가운데 금융회사를 뺀 시가총액 "
            "상위 100곳을 담는다고 적는 지수 제공사 페이지입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "invesco_qqq": dict(
        title="Invesco QQQ ETF",
        url="https://www.invesco.com/qqq-etf/en/home.html",
        publisher="Invesco (QQQ 운용사)",
        lang="en",
        note_ko=(
            "2026년 11월 확인. QQQ가 나스닥100 지수를 따르고 1999년 3월에 상장했으며, "
            "나스닥100에 세계적인 기술 회사가 많이 들어 있다고 적는 운용사 페이지입니다. "
            "운용사의 성과 홍보 문구는 인용하지 않습니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_leveraged": dict(
        title=(
            "Leveraged and Inverse ETFs: Specialized Products with Extra Risks for "
            "Buy-and-Hold Investors"
        ),
        url=_INVESTOR_GOV + "/general-resources/news-alerts/alerts-bulletins/investor-alerts/sec",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "2023년 8월 갱신된 경고문. 레버리지·인버스 ETF는 대부분 하루 단위로 목표를 다시 "
            "맞추므로 몇 주·몇 달 동안은 목표 배수와 결과가 달라질 수 있다고 설명하고, "
            "지수가 1,000에서 900을 거쳐 990이 되는 이틀 동안 2배 상품은 1,000에서 800을 "
            "거쳐 960이 되는 계산 예를 보여 줍니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "fsc_leveraged": dict(
        title="[보도자료] 단일종목 레버리지 상품(ETF·ETN) 투자시 유의사항 안내",
        url="https://www.fsc.go.kr/no010101/86973",
        publisher="금융위원회·금융감독원",
        lang="ko",
        note_ko=(
            "2026년 5월 보도자료. 오르고 내리기를 되풀이하면 가치가 줄어드는 '음의 "
            "복리효과'를 설명하고, 30% 상승 뒤 30% 하락에서 1배 상품은 9%, 2배 상품은 36% "
            "손실이 나는 계산 예를 보여 줍니다."
        ),
        accessed="2026-11",
    ),
    "sec_beginners_alloc": dict(
        title="Beginners' Guide to Asset Allocation, Diversification, and Rebalancing",
        url=(
            "https://www.investor.gov/additional-resources/general-resources"
            "/publications-research/info-sheets/beginners-guide-asset"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "자산 배분·분산·리밸런싱 입문 안내서. 자산 종류 사이와 주식 안에서 두 겹으로 "
            "나누고, 개별 종목 몇 개로는 부족하며, 처음 정한 나눔에서 벗어나면 되돌리는 것을 "
            "리밸런싱이라 설명합니다. 자산 배분은 기간과 위험 감내도에 달린 개인적인 결정이라고 "
            "적습니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_diversify": dict(
        title="계란을 나눠 담은 바구니가 문제라면? 올바른 분산투자방법",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=1198",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "같은 유형의 펀드 여럿에 나눠 넣은 사례로, 서로 같이 움직이지 않는 자산끼리 섞어야 "
            "분산 효과가 난다고 설명하는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_concentrate": dict(
        title="집중투자를 하면서도 분산투자를 하는 방법",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=1074",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "집중투자는 한 종목만이 아니라 한 업종·한 주제에 몰린 것도 포함한다고 짚는 투자자 "
            "교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_averaging_down": dict(
        title="주식투자 물불을 잘 가려야 한다, 물타기 vs 불타기(피라미딩)",
        url=_KCIE_MOBILE + "2/13/web_view?series_idx=&content_idx=1083",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "하락 중 추가 매수(물타기)가 평균단가를 낮추지만 하락 추세에서는 손실을 빠르게 "
            "키울 수 있다고 짚는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_benchmark": dict(
        title="나에게 맞는 펀드, 수익률만으로 판단하지 말자!",
        url=_KCIE_MOBILE + "3/17/web_view?content_idx=498",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "절대 수익률만이 아니라 비교 기준 대비 성과와 위험을 함께 봐야 한다고 설명하는 "
            "투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_plan": dict(
        title="줏대(원칙) 있는 투자를 위해 나만의 일기를 쓰세요!",
        url=_KCIE_MOBILE + "24/31/web_view?content_idx=780",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "매수 전 계획에 매수 이유·투자 비중·손절매 계획을 적어 두라고 설명하는 투자자 "
            "교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "sec_stop_orders": dict(
        title="Stop, Stop-Limit, and Trailing Stop Orders – Investor Bulletin",
        url=(
            _INVESTOR_GOV + "/general-resources/news-alerts/alerts-bulletins/investor-bulletins-15"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "2017년 발행, 2026년 8월 갱신. 스톱 주문은 발동 가격에 닿으면 시장가 주문이 되어 "
            "체결 가격이 정해져 있지 않다고 설명합니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "bok_fx": dict(
        title="환율이란 무엇인가요?",
        url="https://www.bok.or.kr/portal/bbs/B0000216/view.do?nttId=10061684&menuNo=200647&pageIndex=",
        publisher="한국은행 경제교육",
        lang="ko",
        note_ko=(
            "2020년 12월 글. 환율을 1달러당 원화 금액으로 정의하고, 환율 상승이 원화 가치 "
            "하락을 뜻한다고 설명합니다."
        ),
        accessed="2026-11",
    ),
    "sec_international": dict(
        title="International Investing",
        url=_INVESTOR_GOV + "/investing-basics/investment-products/international-investing",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "해외 투자의 위험을 설명하면서 환율 변동이 수익을 늘릴 수도 줄일 수도 있다고 적는 "
            "안내 페이지입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "bok_fx_lecture": dict(
        title="[제986회] 우리나라 해외투자와 환율",
        url="https://www.bok.or.kr/portal/bbs/B0000217/view.do?menuNo=200144&nttId=10089699",
        publisher="한국은행 금요강좌",
        lang="ko",
        note_ko=(
            "2025년 2월 강의 자료. 주가와 환율의 방향이 같으면 원화 기준 변동이 커지고 반대면 "
            "줄어든다고 설명합니다."
        ),
        accessed="2026-11",
    ),
    "sec_dividend": dict(
        title="Dividend",
        url=_GLOSSARY_URL + "dividend",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "배당은 회사 이익 가운데 주주에게 주는 몫이고, 보통 정해진 일정에 주지만 언제든 "
            "따로 줄 수도 있다고 적는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "nts_overseas": dict(
        title="2025년 신고안내 해외주식과 세금 (개인투자자용)",
        url="https://taxlaw.nts.go.kr/downloadPDFFile.do?fleId=300000000001047678&fleSn=923559",
        publisher="국세청",
        lang="ko",
        note_ko=(
            "2025년 5월 안내(PDF). 해외주식 양도소득은 같은 해의 국내·해외주식 손익을 합쳐 "
            "다음 해 5월에 확정신고하고, 기본공제는 국내·국외주식 통산 연 250만원, 주식 "
            "양도소득세율은 20%라고 적습니다. 해외 배당은 금융소득 합산과 외국납부세액공제 "
            "대상이라고 안내합니다. 세율·공제 숫자는 귀속 연도에 따라 다를 수 있습니다."
        ),
        accessed="2026-11",
    ),
    "korea_stock_tax": dict(
        title="주식에도 세금이 있다? 증권거래세부터 배당소득세까지",
        url="https://www.korea.kr/news/policyNewsView.do?newsId=148972647",
        publisher="대한민국 정책브리핑 (국세청)",
        lang="ko",
        note_ko=(
            "2026년 9월 27일 국세청 글. 해외주식은 1년간의 양도차익에서 250만원까지 기본공제하고, "
            "넘는 금액에는 양도소득세와 지방소득세를 합쳐 22%가 붙는다고 적습니다. 세율·공제는 "
            "바뀔 수 있습니다."
        ),
        accessed="2026-11",
    ),
    "sec_ex_dividend": dict(
        title="Ex-Dividend Dates: When Are You Entitled to Stock and Cash Dividends",
        url=_GLOSSARY_URL + "ex-dividend-dates-when-are-you-entitled-stock-and",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "배당락일 당일 또는 그 뒤에 산 사람은 그 배당을 받지 못하고 판 사람이 받으며, "
            "배당이 클 때는 배당락일에 가격이 배당금만큼 내릴 수 있다고 설명하는 용어 "
            "안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_dividend": dict(
        title='[미국 배당주투자 #06] "띵동! 배당이 입금되었습니다"',
        url=_KCIE_MOBILE + "2/13/web_view?content_idx=500",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "2019년 3월 기준 글. 미국 배당주는 배당락일 전날까지 사 두어야 배당을 받는다는 "
            "점만 인용합니다."
        ),
        accessed="2026-11",
    ),
    "sec_split": dict(
        title="Stock Split",
        url=_GLOSSARY_URL + "stock-split",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "분할은 주주의 몫을 바꾸지 않고 주식 수만 늘리며, 100달러짜리 100주가 2대1 "
            "분할 뒤 50달러짜리 200주가 되고 1주당 배당도 같은 비율로 준다고 설명하는 용어 "
            "안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_crypto_investments": dict(
        title="Crypto Asset-Related Investments",
        url=(
            _INVESTOR_GOV + "/investing-basics/investment-products/crypto-asset-related-investments"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "암호자산 관련 투자는 가격 변동이 크고 돈을 잃을 수 있다고 적는 안내 페이지입니다. "
            "영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_sizing": dict(
        title="여유자금 투자, 없는 여유를 어떻게 만들죠?",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=1214",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "여유자금의 뜻과 함께, 투자 전에 견딜 수 있는 최대 손실 범위를 미리 정해 두는 계산 "
            "예를 보여 주는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "sec_past_performance": dict(
        title="Mutual Funds, Past Performance",
        url=_GLOSSARY_URL + "mutual-funds-past-performance",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "펀드가 과거 성과를 광고할 때 '과거 성과가 미래 결과를 꼭 예측하지는 않는다'는 "
            "문구를 함께 적도록 한다는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_performance_claims": dict(
        title="Investor Bulletin: Performance Claims",
        url=_INVESTOR_GOV + "/general-resources/news-alerts/alerts-bulletins/investor-bulletins-47",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "2022년 9월 안내. 뒤돌아보며 만든 성과는 가상의 결과이고, 유리한 구간만 고른 "
            "숫자와 비교 기준·비용을 따져 보라고 적습니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_revenue": dict(
        title="Revenue",
        url=_GLOSSARY_URL + "revenue",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "매출을 회사가 물건과 서비스를 팔아 만든 돈 전체로 정의하는 용어 안내입니다. 영어 "
            "자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_net_income": dict(
        title="Net Income",
        url=_GLOSSARY_URL + "net-income",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "순이익을 매출에서 모든 비용과 세금을 뺀 뒤 남은 이익으로 정의하는 용어 "
            "안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_market_cap": dict(
        title="Market Capitalization",
        url=_GLOSSARY_URL + "market-capitalization",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "시가총액을 1주 가격에 발행 주식 수를 곱한 회사의 값으로 정의하는 용어 "
            "안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_pe": dict(
        title="Price-earnings (P/E) Ratio",
        url=_GLOSSARY_URL + "price-earnings-pe-ratio",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "PER은 주가를 1주당 순이익으로 나눈 값이고 1주당 순이익은 최근 12개월 이익을 "
            "보통주 수로 나눈 값이며, 같은 회사의 과거나 다른 회사와 견줄 때 쓴다고 설명하는 "
            "용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_10q": dict(
        title="Form 10-Q",
        url=_GLOSSARY_URL + "form-10-q",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "미국 상장사가 연간 보고서와 함께 회계연도의 첫 세 분기마다 분기 보고서를 내야 "
            "한다고 설명하는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_earnings": dict(
        title="어닝쇼크 싫어, 어닝 서프라이즈 원해!!!",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=536",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "실적 발표 때 가격이 숫자 자체보다 시장의 예상과의 차이에 반응한다는 점을 "
            "설명하는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "sec_crypto_alert": dict(
        title="Exercise Caution with Crypto Asset Securities: Investor Alert",
        url=(
            _INVESTOR_GOV + "/general-resources/news-alerts/alerts-bulletins/investor-alerts"
            "/crypto-asset-securities"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "암호자산의 큰 가격 변동, 거래 플랫폼 파산 시 자산 손실 가능성, 증권 계좌와 같은 "
            "보호 장치의 부재를 경고하는 안내문입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "fsc_crypto_law": dict(
        title="[보도자료] 내일(7.19일)부터 「가상자산이용자보호법」이 시행됩니다",
        url="https://www.fsc.go.kr/no010101/82682",
        publisher="금융위원회",
        lang="ko",
        note_ko=(
            "2024년 7월 보도자료. 이용자 예치금의 은행 보관 같은 거래소 의무를 설명하면서 이 "
            "법이 가상자산 자체의 안전성을 보장하는 것은 아니라고 적습니다."
        ),
        accessed="2026-11",
    ),
    "fsc_unregistered": dict(
        title="불법 가상자산 취급업자(특금법상 미신고 가상자산사업자) 이용 및 거래 주의",
        url="https://www.fsc.go.kr/no010101/87177",
        publisher="금융위원회",
        lang="ko",
        note_ko=(
            "2026년 6월 자료. 금융정보분석원에 신고한 사업자 밖에서 내국인을 상대로 영업하면 "
            "해외 사업자라도 불법이고, 그런 곳과의 거래 피해는 구제되기 어렵다고 "
            "안내합니다."
        ),
        accessed="2026-11",
    ),
    "sec_rebalancing": dict(
        title="Rebalancing",
        url=_GLOSSARY_URL + "rebalancing",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "시간이 지나며 어떤 투자가 더 빨리 자라 처음 정한 배분에서 벗어나면, 그것을 원래 "
            "배분으로 되돌리는 것이 리밸런싱이라는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_rebalancing": dict(
        title="[3040 자산관리 팁 #04] 투자 타이밍과 종목 선택보다 중요한 것",
        url="https://www.kcie.or.kr/mobile/guide/1/9/web_view?series_idx=&content_idx=787",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "벗어난 비중을 되돌리는 리밸런싱 예와 함께 너무 잦은 리밸런싱은 비용을 늘린다고 "
            "짚는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "sec_dca": dict(
        title="Dollar Cost Averaging",
        url=_GLOSSARY_URL + "dollar-cost-averaging",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "시장의 오르내림과 상관없이 정해진 간격으로 같은 금액을 넣으면 가격이 낮을 때 더 "
            "많이, 높을 때 더 적게 사게 된다고 설명하는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_fees": dict(
        title="증권거래수수료, 과연 중요할까요?",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=1080",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "국내·해외 주식 거래에 붙는 수수료·세금·환전 비용의 종류와, 잦은 거래일수록 "
            "비용이 커진다는 점을 설명하는 투자자 교육 글입니다. 글의 비용 수치는 작성 시점 "
            "기준이라 인용하지 않습니다."
        ),
        accessed="2026-11",
    ),
    "kcie_fomo": dict(
        title="주식과 결혼하기 전, 연애부터 시작하자",
        url=_KCIE_MOBILE + "24/31/web_view?series_idx=&content_idx=1223",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "개인 투자자가 빠지기 쉬운 포모(놓칠까 봐 쫓아가는 마음)와 확증 편향을 다룬 "
            "투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "sec_hot_stock": dict(
        title=(
            "Investor Alert: Thinking About Investing in the Latest Hot Stock? Understand the "
            "Significant Risks of Short-Term Trading Based on Social Media"
        ),
        url=(
            _INVESTOR_GOV + "/general-resources/news-alerts/alerts-bulletins/investor-alerts"
            "/investor-alert-thinking-about-investing-latest-hot-stock-understand-significant"
            "-risks-short-term"
        ),
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "소셜 미디어에서 화제가 된 종목을 상승이 이어진다는 가정만으로 단기 매매할 때의 "
            "손실 가능성을 짚는 경고문입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_chart": dict(
        title="차트를 알면 주식시장의 흐름을 읽을 수 있을까?",
        url=_KCIE_MOBILE + "2/13/web_view?series_idx=&content_idx=1317",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "이동평균선은 일정 기간의 주가를 평균한 값을 차례로 이은 선이고, 가격이 그 아래면 "
            "그 기간에 산 사람들의 평균 가격보다 아래라는 뜻이며, 기술적 지표 대부분은 과거 "
            "데이터라 한계가 있다고 설명하는 투자자 교육 글입니다."
        ),
        accessed="2026-11",
    ),
    "kcie_dividend_yield": dict(
        title="[배당주 투자 #2] 배당주 투자 성공포인트",
        url=_KCIE_MOBILE + "2/13/web_view?series_idx=&content_idx=319",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "배당수익률을 '배당금을 주가로 나눈 값'으로 설명하는 투자자 교육 글입니다. 글에 "
            "나오는 펀드 이름과 성과는 인용하지 않습니다."
        ),
        accessed="2026-11",
    ),
    "kcie_dividend_total": dict(
        title="그래 결심했어 배당주! 그런데 언제 사지?",
        url=_KCIE_MOBILE + "2/13/web_view?content_idx=628",
        publisher="전국투자자교육협의회",
        lang="ko",
        note_ko=(
            "배당금이 그대로일 때 배당수익률은 주가가 오르면 내려가고 내리면 올라가며, 배당이 "
            "좋아도 주가가 더 많이 내리면 전체 수익은 손실일 수 있다고 짚는 투자자 교육 "
            "글입니다. 사는 시점에 관한 의견은 인용하지 않습니다."
        ),
        accessed="2026-11",
    ),
    "sec_expense_ratio": dict(
        title="Expense Ratio",
        url=_GLOSSARY_URL + "expense-ratio",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "운용 보수(총보수 비율)는 펀드 평균 순자산 가운데 해마다 운용 비용을 치르는 데 쓰는 "
            "비율이고 투자설명서의 비용 표에 나온다는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_fund_fees": dict(
        title="Mutual Fund Fees and Expenses",
        url=_GLOSSARY_URL + "mutual-fund-fees-and-expenses",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "비용이 높은 펀드는 같은 수익을 내려면 비용이 낮은 펀드보다 더 잘해야 하고, 작은 "
            "비용 차이도 오래 쌓이면 큰 수익 차이가 된다고 적는 용어 안내입니다. 영어 "
            "자료입니다."
        ),
        accessed="2026-11",
    ),
    "sec_risk_tolerance": dict(
        title="Risk Tolerance",
        url=_GLOSSARY_URL + "risk-tolerance",
        publisher="U.S. SEC Investor.gov",
        lang="en",
        note_ko=(
            "위험 감내도를 더 큰 수익을 바라고 넣은 돈의 일부나 전부를 잃는 것을 받아들일 수 "
            "있는 능력과 마음가짐으로 정의하는 용어 안내입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    # Past crashes (plan M-B, lesson `past-booms-and-busts`). The S&P500 figures were
    # recomputed from the closes the app caches from this Yahoo page (stress.py SCENARIOS).
    "greenspan_bubble": dict(
        title="Remarks by Chairman Alan Greenspan: Economic volatility (2002-08-30)",
        url="https://www.federalreserve.gov/BoardDocs/Speeches/2002/20020830/default.htm",
        publisher="미국 연방준비제도 이사회",
        lang="en",
        note_ko=(
            "2002년 8월 연설. 거품을 자산 가격이 오래 버틸 수 없는 수준까지 치솟는 것으로 "
            "설명하고, 터져서 존재가 확인되기 전에는 거품을 분명히 가려내기가 매우 "
            "어려웠다고 말합니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "yahoo_gspc": dict(
        title="S&P 500 (^GSPC) Historical Data",
        url="https://finance.yahoo.com/quote/%5EGSPC/history/",
        publisher="Yahoo Finance",
        lang="en",
        note_ko=(
            "2026년 11월 확인. S&P500 지수의 일별 종가 기록이고, 숫자는 이 앱이 받아 둔 "
            "종가로 다시 계산했습니다. 2000년 3월 24일 1,527.46에서 2002년 10월 9일 "
            "776.76(약 49% 하락), 2007년 5월 30일 회복. 2007년 10월 9일 1,565.15에서 2009년 "
            "3월 9일 676.53, 2013년 3월 28일 회복. 배당을 뺀 가격 지수입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
    "fed_great_recession": dict(
        title="The Great Recession",
        url="https://www.federalreservehistory.org/essays/great-recession-of-200709",
        publisher="Federal Reserve History (미국 연방준비제도)",
        lang="en",
        note_ko=(
            "2026년 11월 확인. S&P500이 2007년 10월 고점에서 2009년 3월 바닥까지 57% "
            "내렸다고 적는 글입니다. 영어 자료입니다."
        ),
        accessed="2026-11",
    ),
}


# --- terms, in beginner reading order -----------------------------------------------------------

_TERM_SPECS: tuple[dict[str, Any], ...] = (
    dict(
        id="stock",
        name_ko="주식",
        short_ko="회사를 아주 잘게 나눈 조각으로, 한 주를 사면 그 회사의 작은 주인이 됩니다.",
        body_ko=(
            "주식은 회사의 소유권을 잘게 나눈 증권입니다. 주식을 가진 사람은 회사의 작은 몫을 "
            "가진 주인이 됩니다[1]. 회사가 앞으로 돈을 잘 벌 것이라고 보는 사람이 많아지면 "
            "주가가 올라가고, 반대면 내려갑니다. 주가는 회사 안의 일뿐 아니라 정치나 시장 "
            "전체의 사건에도 움직입니다[1]. 회사가 망하면 빚을 먼저 갚고 남은 것을 주주가 "
            "나누므로, 남는 것이 없을 수도 있습니다[2]. 그래서 한 종목에 돈을 많이 넣을수록 "
            "그 회사 하나의 사고가 내 돈 전체로 크게 번집니다."
        ),
        example_kind=None,
        lesson_ids=("diversification-basics", "etf-and-index"),
        aliases=("주", "보통주", "stock"),
        references=("sec_stocks", "sec_risk"),
    ),
    dict(
        id="etf",
        name_ko="ETF",
        short_ko="여러 회사의 주식을 한 바구니에 담아, 그 바구니를 주식처럼 사고파는 상품입니다.",
        body_ko=(
            "ETF는 여러 사람의 돈을 모아 주식이나 채권 묶음에 넣고, 그 몫을 거래소에서 "
            "주식처럼 사고파는 펀드입니다[1]. 많은 ETF가 S&P500 같은 지수를 따라가도록 "
            "만들어져, 1주만 사도 여러 회사에 나눠 넣은 효과가 납니다[2]. 한 종목만 따라가는 "
            "ETF도 있고, 운용 비용은 펀드 자산에서 조금씩 빠져나가 오래 쌓이면 결과가 "
            "달라집니다[1]. 이름보다 안에 무엇이 들었는지를 먼저 봅니다."
        ),
        example_kind="etf",
        lesson_ids=("etf-and-index", "diversification-basics"),
        aliases=("상장지수펀드", "이티에프", "Exchange-Traded Fund"),
        references=("sec_etf", "kcie_etf"),
    ),
    dict(
        id="index",
        name_ko="지수",
        short_ko=(
            "정해진 규칙으로 고른 주식 묶음이 얼마나 오르내렸는지를 숫자 하나로 보여 주는 값입니다."
        ),
        body_ko=(
            "지수는 한 시장이나 업종을 대표하도록 고른 주식 묶음의 움직임을 따라가는 "
            "숫자입니다. 미국에는 대형 회사 30곳으로 만든 다우존스 지수, S&P500, 미국 상장 "
            "주식 대부분을 담은 윌셔5000 같은 지수가 있습니다[1]. 지수는 숫자일 뿐이라 직접 "
            "살 수 없습니다. 대신 비용을 떼기 전 기준으로 지수와 거의 같은 수익을 내도록 만든 "
            "지수 펀드나 ETF를 삽니다[2]. 뉴스에서 '미국 증시가 내렸다'고 할 때는 보통 이런 "
            "지수 하나의 하루 변화를 말합니다."
        ),
        example_kind=None,
        lesson_ids=("etf-and-index", "sp500-first"),
        aliases=("인덱스", "주가지수"),
        references=("sec_market_indices", "sec_index_fund"),
    ),
    dict(
        id="sp500",
        name_ko="S&P500",
        short_ko="미국 대형 회사 약 500곳의 주가를 회사 크기만큼 무게를 주어 묶은 지수입니다.",
        body_ko=(
            "S&P500은 미국 주식시장의 대형주를 재는 지수로, 11개 업종의 회사를 회사 크기인 "
            "시가총액만큼 무게를 주어 담습니다. 구성 종목은 503개(회사는 약 500곳, "
            "2026-11-24)입니다[1]. 아주 큰 회사 몇 곳이 크게 움직이면 지수도 크게 "
            "움직입니다. 지수는 직접 살 수 없어 1993년에 상장한 SPY 같은 ETF로 삽니다[1]. "
            "이 지수도 내리는 해가 있고, 대형주 전체가 평균 3년에 한 번꼴로 손실이 난 해가 "
            "있었습니다[2]."
        ),
        example_kind="sp500",
        lesson_ids=("sp500-first", "etf-and-index"),
        aliases=("에스앤피500", "SPY", "미국 대형주 지수"),
        references=("ssga_spy", "sec_risk"),
    ),
    dict(
        id="nasdaq100",
        name_ko="나스닥100",
        short_ko=(
            "미국 나스닥 거래소에 상장된 회사 가운데 금융회사를 뺀 큰 회사 100곳을 묶은 지수입니다."
        ),
        body_ko=(
            "나스닥100은 나스닥 거래소에 상장된 회사 가운데 금융회사를 뺀 큰 회사 100곳을 "
            "시가총액 기준으로 고른 지수입니다. 미국 회사뿐 아니라 나스닥에 상장한 외국 "
            "회사도 들어갑니다[1]. 세계적인 기술 회사가 많이 들어 있어[2], 업종이 넓게 퍼진 "
            "S&P500보다 기술 업종의 소식에 더 크게 움직이기 쉽습니다. 이 지수를 따라가는 "
            "대표적인 ETF가 1999년에 상장한 QQQ입니다[2]. S&P500은 미국 주식시장 전체의 "
            "대형주를 재는 지수라서[3], 나스닥에 상장된 큰 미국 회사는 두 지수에 함께 들 수 "
            "있습니다. 둘을 함께 사면 같은 회사를 두 번 담게 될 수 있습니다."
        ),
        example_kind=None,
        lesson_ids=("etf-and-index", "diversification-basics"),
        aliases=("나스닥100 지수", "QQQ"),
        references=("nasdaq_ndx", "invesco_qqq", "ssga_spy"),
    ),
    dict(
        id="leveraged-inverse-etf",
        name_ko="레버리지·인버스 ETF",
        short_ko=(
            "하루 움직임을 2·3배로 키운 ETF라, 내릴 때도 2·3배로 내리고 오르내리기만 해도 "
            "손실이 쌓일 수 있습니다."
        ),
        body_ko=(
            "기초자산이 30% 오른 뒤 30% 내리면 1배 상품은 9% 손실이지만 2배 상품은 36% "
            "손실입니다[1]. 레버리지 ETF는 지수의 하루 움직임을 2·3배로, 인버스 ETF는 "
            "거꾸로 따라가도록 날마다 배수를 다시 맞춥니다. 그래서 며칠 넘게 들고 있으면 결과가 "
            "지수 수익의 정확한 배수가 되지 않습니다[2]. 오르내림이 되풀이될수록 가치가 "
            "깎입니다[1]. "
            "이름에 2X·3X·울트라·인버스가 있으면 이런 상품인지 먼저 확인합니다."
        ),
        example_kind=None,
        lesson_ids=("etf-and-index", "diversification-basics"),
        aliases=(
            "레버리지 ETF",
            "인버스 ETF",
            "곱버스",
            "2배 ETF",
            "3배 ETF",
            "TQQQ",
            "SOXL",
            "SQQQ",
        ),
        references=("fsc_leveraged", "sec_leveraged"),
    ),
    dict(
        id="expense-ratio",
        name_ko="운용 보수",
        short_ko=(
            "ETF나 펀드를 굴리는 데 드는 비용으로, 해마다 펀드 자산에서 조금씩 빠지는 몫입니다."
        ),
        body_ko=(
            "운용 보수는 펀드가 운용·관리 비용을 치르려고 해마다 펀드 자산에서 떼는 몫으로, "
            "펀드 자산에 대한 비율로 적고 투자설명서의 비용 표에서 볼 수 있습니다[1]. 같은 "
            "지수를 따르는 ETF라도 비용이 높으면 같은 수익을 내려고 더 잘해야 하고, 작은 "
            "차이도 오래 쌓이면 수익 차이가 커집니다[2]. 사고팔 때 증권사에 내는 수수료와는 "
            "따로이므로, 같은 지수를 따르는 ETF끼리는 이 비율을 나란히 놓고 봅니다."
        ),
        example_kind=None,
        lesson_ids=("etf-and-index", "costs-fees-fx-tax"),
        aliases=("ETF 비용", "총보수", "보수", "총보수 비율", "expense ratio"),
        references=("sec_expense_ratio", "sec_fund_fees"),
    ),
    dict(
        id="diversification",
        name_ko="분산",
        short_ko=(
            "서로 다르게 움직이는 여러 곳에 돈을 나눠, 한 곳의 사고가 전체로 번지지 않게 "
            "하는 일입니다."
        ),
        body_ko=(
            "분산은 종목 수를 늘리는 것만이 아닙니다. 같은 이유로 함께 오르내리는 종목 열 "
            "개는 한 바구니에 가깝습니다. 핵심은 서로 같이 움직이지 않는 자산을 섞는 "
            "것입니다[2]. 미국 증권거래위원회 안내서는 주식·채권·현금처럼 자산 종류 사이에서 "
            "나누고, 주식 안에서도 업종과 회사를 나누라고 설명합니다. 넓은 지수를 따르는 "
            "펀드 하나에도 수많은 회사가 들어 있습니다[1]. 분산은 손실을 없애 주지 않습니다. "
            "시장 전체가 내리면 함께 내립니다. 한 번의 잘못된 판단이 전체를 좌우하지 않게 "
            "하는 장치입니다."
        ),
        example_kind="concentration",
        lesson_ids=("diversification-basics", "etf-and-index"),
        aliases=("분산투자", "나눠 담기"),
        references=("sec_beginners_alloc", "kcie_diversify"),
    ),
    dict(
        id="principal",
        name_ko="투자원금",
        short_ko="지금 들고 있는 종목을 사는 데 실제로 들인 내 돈입니다.",
        body_ko=(
            "투자원금은 지금 들고 있는 종목을 사는 데 들인 돈의 합입니다. 살 때 낸 수수료도 "
            "들인 돈에 넣습니다. 일부를 팔았다면 판 만큼의 원금은 빠집니다. 평가금액은 지금 "
            "가격으로 쳤을 때의 값이고, 평가금액에서 투자원금을 뺀 것이 아직 팔지 않은 "
            "손익입니다. 이 앱은 미국 주식의 원화 투자원금을 산 날의 환율로 고정해 둡니다. "
            "그래서 오늘 환율이 바뀌어도 원금은 그대로이고, 환율 때문에 생긴 차이는 "
            "환차손익으로 따로 보입니다. 환율 변동은 해외 투자 수익을 늘릴 수도 줄일 수도 "
            "있습니다[1]."
        ),
        example_kind=None,
        lesson_ids=("costs-fees-fx-tax", "fx-and-dollar-assets"),
        # "투자금" is not an alias: it was used for both the money put in and today's value
        # (ISSUE-106, one name one meaning), so it is no longer a word the app teaches.
        aliases=("원금", "매입금액"),
        references=("sec_international",),
    ),
    dict(
        id="average-cost",
        name_ko="평균단가",
        short_ko="같은 종목을 여러 번 나눠 샀을 때, 1주를 평균 얼마에 샀는지 나타낸 값입니다.",
        body_ko=(
            "평균단가는 산 금액의 합계를 산 주식 수로 나눈 값입니다. 10만원에 1주, 8만원에 "
            "1주를 샀다면 9만원입니다. 값이 내렸을 때 더 사면 평균단가가 내려가 본전이 가까워 "
            "보이지만, 하락이 이어지면 같은 종목에 돈이 더 몰려 손실도 빨리 커질 수 "
            "있습니다[1]. 일부를 팔아도 남은 주식의 평균단가는 그대로입니다. 이 앱의 수익률과 "
            "손절선은 이 값을 기준으로 셉니다."
        ),
        example_kind=None,
        lesson_ids=("stop-loss-and-rules", "handling-losses"),
        aliases=("평단", "평단가", "평균 매입가", "매입 단가"),
        references=("kcie_averaging_down",),
    ),
    dict(
        id="return-rate",
        name_ko="수익률",
        short_ko="넣은 돈에 비해 얼마나 늘거나 줄었는지를 백분율로 나타낸 값입니다.",
        body_ko=(
            "수익률은 '늘거나 준 돈 ÷ 넣은 돈'입니다. 100만원을 넣어 110만원이 되면 10% "
            "이익입니다. 같은 10%라도 기간이 다르면 뜻이 다릅니다. 한 달 만의 10%와 3년 "
            "동안의 10%는 다른 결과입니다. 손실 뒤에는 회복이 더 어렵습니다. 50% 내리면 "
            "원래대로 돌아가는 데 100%가 올라야 합니다. 비용은 그만큼 수익률을 깎고, 작은 "
            "차이도 오래 쌓이면 커집니다[1]. 수익률 하나만으로는 잘했는지 알기 어려워, 같은 "
            "기간의 비교 기준과 함께 봅니다[2]."
        ),
        example_kind=None,
        lesson_ids=("sp500-first", "costs-fees-fx-tax"),
        aliases=("손익률", "수익 비율"),
        references=("sec_etf", "kcie_benchmark"),
    ),
    # Home's "지금까지" figure: `services/portfolio.summary` total_pnl(_krw) = unrealized +
    # realized + dividends (after withholding). The FX part (`_fx_pnl_krw`) sits inside the
    # unrealized part and is not a fourth term.
    dict(
        id="total-pnl",
        name_ko="지금까지 손익",
        short_ko=(
            "산 뒤 지금까지 번 돈과 잃은 돈을 모두 더한 값으로, 아직 안 판 손익과 판 손익, "
            "받은 배당을 합칩니다."
        ),
        body_ko=(
            "지금까지 손익은 '평가손익 + 실현손익 + 배당'입니다. 평가손익은 아직 들고 있는 "
            "종목의 지금 가치에서 투자원금을 뺀 것이고, 실현손익은 이미 판 종목에서 확정된 "
            "손익이며, 배당은 원천징수를 뺀 뒤 받은 돈입니다. 다 팔고 없는 종목의 손익도 여기 "
            "남습니다. 배당을 받았어도 가격이 더 많이 내렸다면 전체로는 손실일 수 있어서 셋을 "
            "함께 봅니다[1]. 달러로 산 종목은 환율이 바뀐 몫이 평가손익 안에 이미 들어 있고, "
            "그 몫을 환차손익으로 따로 보여 줄 뿐 네 번째로 더하지는 않습니다. 환율은 수익을 "
            "늘릴 수도 줄일 수도 있습니다[2]. 수수료는 들어가 있지만 양도세는 빠져 있습니다."
        ),
        example_kind=None,
        # The lesson that explains what the figure leaves in and out (fees in, tax out, dividends
        # after withholding, the FX part); no lesson teaches realized vs unrealized on its own.
        lesson_ids=("costs-fees-fx-tax", "fx-and-dollar-assets"),
        aliases=("지금까지", "총 수익"),
        references=("kcie_dividend_total", "sec_international"),
    ),
    dict(
        id="stop-loss-line",
        name_ko="손절선",
        short_ko="산 값보다 얼마나 내려가면 팔지 다시 생각해 볼지, 미리 정해 둔 가격입니다.",
        body_ko=(
            "손절선은 손실이 더 커지기 전에 멈춰서 다시 생각할 가격을 미리 적어 둔 것입니다. "
            "한국 투자자 교육 자료는 사기 전에 매수 이유와 함께 손절 계획을 적어 두라고 "
            "설명합니다[1]. 증권사의 스톱 주문은 그 가격에 닿으면 시장가 주문이 되어, 급하게 "
            "움직일 때는 손절선보다 낮게 팔릴 수 있습니다[2]. 이 앱은 주문을 내지 않고, 정한 "
            "만큼 내려가면 점검 결과로 알려 줄 뿐입니다."
        ),
        example_kind=None,
        lesson_ids=("stop-loss-and-rules", "handling-losses"),
        aliases=("손절가", "손절 기준", "손절 라인", "스톱로스"),
        references=("kcie_plan", "sec_stop_orders"),
    ),
    dict(
        id="below-60-day-average",
        name_ko="60일 평균 아래",
        short_ko="가격이 최근 60거래일 종가의 평균보다 낮은 채로 며칠째 머무는 것입니다.",
        body_ko=(
            "이동평균은 일정 기간의 가격을 평균한 값을 날마다 이어 그린 선이고, 60일 평균은 "
            "최근 60거래일 종가의 평균입니다. 가격이 그 아래에 있으면 그동안 산 사람들의 평균 "
            "가격보다 낮다는 뜻입니다[1]. 이 앱은 종가가 60일 평균보다 낮은 날이 "
            "기본 5거래일 이어지면 '60일 평균 아래'로 알려 줍니다. 지난 가격으로 만든 값이라 "
            "앞으로의 방향을 알려 주지는 않습니다[1]."
        ),
        example_kind=None,
        lesson_ids=("stop-loss-and-rules", "handling-losses"),
        aliases=("60일선", "이동평균", "이동평균선", "60일 이동평균"),
        references=("kcie_chart",),
    ),
    dict(
        id="add-on-buy",
        name_ko="추가 매수",
        short_ko="이미 가진 종목을 더 사는 것으로, 이 앱에서는 줄여서 추매라고 적습니다.",
        body_ko=(
            "값이 내려갈 때 더 사는 것을 흔히 물타기, 올라갈 때 더 사는 것을 불타기라고 "
            "부릅니다. "
            "물타기는 평균단가를 낮추지만, 하락이 이어지면 손실을 빠르게 키울 수 있다고 교육 "
            "자료는 짚습니다[1]. 그래서 얼마나 내릴 때마다 몇 번까지 살지, 마지막 추매 가격이 "
            "손절선보다 위인지를 미리 정해 둡니다. 이 앱은 그 조건에 닿으면 '더 살지 "
            "볼 때'를, 한 종목 최대 비중에 막히면 '그대로 두기'와 이유를 보여 줄 뿐 주문은 내지 "
            "않습니다."
        ),
        example_kind=None,
        lesson_ids=("stop-loss-and-rules", "position-sizing"),
        aliases=("추매", "물타기", "불타기"),
        references=("kcie_averaging_down",),
    ),
    dict(
        id="weight",
        name_ko="비중",
        short_ko=(
            "총 자산(가진 종목의 지금 가치) 가운데 한 종목이나 한 종류의 자산이 차지하는 몫입니다."
        ),
        body_ko=(
            "비중은 '그 종목의 평가금액 ÷ 전체 평가금액'입니다. 1,000만원 가운데 한 종목이 "
            "600만원이면 비중은 60%이고, 그 종목의 하루 움직임이 내 돈 전체를 크게 흔듭니다. "
            "많이 오른 종목은 더 사지 않아도 비중이 저절로 커지고, 처음 정한 나눔으로 "
            "되돌리는 일을 리밸런싱이라고 합니다[1]. 현금을 전체에 넣느냐 빼느냐에 따라서도 "
            "비중 숫자가 달라집니다. 이 앱은 현금 목표가 0이면 현금 목표를 정하지 않은 것으로 "
            "보고, 주식·코인 비중을 가진 종목의 지금 가치 안에서 견줍니다."
        ),
        example_kind="concentration",
        lesson_ids=("diversification-basics", "position-sizing"),
        aliases=("투자 비중", "포트폴리오 비중", "편입 비중"),
        references=("sec_beginners_alloc",),
    ),
    dict(
        id="max-single-weight",
        name_ko="한 종목 최대 비중",
        short_ko="한 종목이 총 자산에서 넘지 않게 미리 정해 두는 몫의 한계입니다.",
        body_ko=(
            "한 종목 최대 비중은 '어느 한 종목도 전체의 이만큼은 넘기지 않는다'는 "
            "기준으로, 그 종목에 나쁜 일이 생겼을 때의 충격 크기를 미리 정하는 셈입니다. "
            "개별 종목 몇 개로는 나눠 담았다고 보기 어렵고[1], 업종이 같은 종목 여럿은 묶어서 "
            "보기도 합니다[2]. 이 앱은 기준을 넘는 종목을 보여 주고, 더 사기 전에 그 금액으로 "
            "기준을 넘는지 확인해 줄 뿐 대신 사고팔지 않습니다."
        ),
        example_kind="concentration",
        lesson_ids=("diversification-basics", "position-sizing"),
        aliases=("종목 상한", "종목 비중 상한", "최대 비중"),
        references=("sec_beginners_alloc", "kcie_concentrate"),
    ),
    dict(
        id="fx-gain-loss",
        name_ko="환율과 환차손익",
        short_ko="달러로 산 자산을 원화로 셀 때, 환율이 바뀌어 생기는 손익입니다.",
        body_ko=(
            "환율은 1달러를 사는 데 필요한 원화 금액입니다. 환율이 오르면 원화 가치가 내려간 "
            "것입니다[1]. 미국 주식은 달러로 사고팔기 때문에, 주가가 그대로여도 환율이 오르면 "
            "원화로 센 내 돈은 늘고, 환율이 내리면 줄어듭니다. 이 차이를 환차손익이라고 "
            "합니다. 환율 변동은 해외 투자 수익을 늘릴 수도 줄일 수도 있습니다[2]. 주가와 "
            "환율이 같은 방향으로 움직이면 원화 기준 변동이 더 커지고, 반대로 움직이면 "
            "줄어듭니다[3]."
        ),
        example_kind="fx",
        lesson_ids=("fx-and-dollar-assets", "costs-fees-fx-tax"),
        aliases=("환율", "환차익", "환차손", "환손익", "원달러 환율"),
        references=("bok_fx", "sec_international", "bok_fx_lecture"),
    ),
    dict(
        id="dividend",
        name_ko="배당",
        short_ko="회사가 번 이익의 일부를 주주에게 나눠 주는 돈입니다.",
        body_ko=(
            "배당은 회사 이익의 일부를 주식을 가진 사람에게 나눠 주는 것입니다. 배당을 주는 "
            "회사는 보통 정해진 일정에 맞춰 주지만, 따로 줄 수도 있습니다[1]. 모든 회사가 "
            "배당을 주지는 않고, 이익을 회사 안에서 다시 쓰는 회사도 많습니다. 미국 주식의 "
            "배당은 미국에서 세금을 먼저 떼고 들어오며, 국내 세금 계산에 다시 더해질 수 "
            "있습니다[2]. 배당을 받으려면 정해진 날까지 주식을 들고 있어야 합니다. 그 날짜는 "
            "'배당락' 항목에서 봅니다."
        ),
        example_kind=None,
        lesson_ids=("ex-dividend-date", "costs-fees-fx-tax"),
        aliases=("배당금", "분배금"),
        references=("sec_dividend", "nts_overseas"),
    ),
    dict(
        id="ex-dividend",
        name_ko="배당락",
        short_ko="그날부터 주식을 사면 이번 배당을 받지 못하는 날입니다.",
        body_ko=(
            "배당락일 당일이나 그 뒤에 주식을 산 사람은 이번 배당을 받지 못하고, 판 사람이 "
            "받습니다[1]. 그래서 배당을 받으려면 배당락일 전날 장이 끝날 때까지 들고 있어야 "
            "합니다[2]. 배당이 큰 경우 배당락일에는 주가가 배당금만큼 내려서 시작하기도 "
            "합니다[1]. 배당락 직전에 사서 배당만 받고 파는 것은 공짜가 아닙니다. 배당에서 "
            "세금을 떼고, 가격도 그만큼 내려 있을 수 있으며, 사고팔 때 수수료가 붙습니다."
        ),
        example_kind=None,
        lesson_ids=("ex-dividend-date",),
        aliases=("배당락일", "ex-dividend"),
        references=("sec_ex_dividend", "kcie_dividend"),
    ),
    dict(
        id="dividend-yield",
        name_ko="배당수익률",
        short_ko="1년 동안 받는 배당금이 지금 주가에 비해 얼마나 되는지를 나타낸 값입니다.",
        body_ko=(
            "배당수익률은 1주당 배당금을 주가로 나눈 값입니다[1]. 주가가 1만원이고 1년에 "
            "500원을 주면 5%입니다. 배당금이 그대로여도 주가가 내리면 배당수익률은 올라가고, "
            "주가가 오르면 내려갑니다. 그래서 숫자가 커진 까닭이 주가 하락일 수도 있고, 배당을 "
            "받아도 주가가 더 많이 내리면 전체로는 손실입니다[2]. 이 앱의 기업 재무 카드는 이 "
            "값을 기준일과 함께 보여 줄 뿐입니다."
        ),
        example_kind=None,
        lesson_ids=("reading-company-numbers", "ex-dividend-date"),
        aliases=("시가배당률", "dividend yield"),
        references=("kcie_dividend_yield", "kcie_dividend_total"),
    ),
    dict(
        id="stock-split",
        name_ko="액면분할",
        short_ko="주식 1주를 여러 주로 쪼개, 주식 수는 늘고 1주 가격은 그만큼 낮아지는 일입니다.",
        body_ko=(
            "액면분할은 회사가 주식 1주를 여러 주로 나누는 것입니다. 회사의 가치와 내 몫은 "
            "그대로이고, 주식 수와 1주 가격만 바뀝니다. 100달러짜리 주식 100주를 가진 사람이 "
            "1주를 2주로 나누는 분할을 겪으면 50달러짜리 200주를 갖게 됩니다. 1주당 배당도 "
            "같은 비율로 줄어듭니다[1]. 거꾸로 여러 주를 1주로 합치는 것은 병합이라고 합니다. "
            "가격 차트는 보통 분할을 반영해 과거 가격을 고쳐서 보여 주므로, 갑자기 가격이 "
            "반으로 떨어진 것처럼 보이면 분할이 있었는지 먼저 확인합니다."
        ),
        example_kind=None,
        lesson_ids=("ex-dividend-date",),
        aliases=("주식 분할", "분할", "병합", "역분할", "스플릿"),
        references=("sec_split",),
    ),
    dict(
        id="volatility",
        name_ko="흔들림",
        short_ko="가격이 평소에 얼마나 크게 오르내리는지를 나타낸 정도입니다.",
        body_ko=(
            "흔들림은 가격이 오르내리는 폭이 얼마나 큰지를 말합니다. 통계로는 변동성이라고 "
            "부릅니다. 망할 걱정이 없는 회사라도 주가는 오르내리고, 미국 대형주 전체도 평균 "
            "3년에 한 번꼴로 손실이 난 해가 있었습니다[1]. 코인은 가격 변동이 크고 돈을 잃을 "
            "수 있는 자산으로 안내됩니다[2]. 같은 100만원이라도 흔들림이 큰 자산에 넣으면 1년 "
            "사이 내 돈이 오갈 수 있는 폭이 커집니다. 이 앱은 흔들림을 '1년에 보통 이만큼 "
            "오르내렸다'는 원화 금액으로 바꿔 보여 줍니다. 과거의 흔들림이 앞으로도 같다는 "
            "보장은 없습니다."
        ),
        example_kind=None,
        lesson_ids=("position-sizing", "crypto-specifics"),
        aliases=("변동성", "변동폭", "출렁임"),
        references=("sec_risk", "sec_crypto_investments"),
    ),
    dict(
        id="drawdown",
        name_ko="고점 대비 하락",
        short_ko="가장 높았던 때와 비교해 지금이나 가장 나빴던 때 얼마나 내려왔는지입니다.",
        body_ko=(
            "고점 대비 하락은 지금까지 가장 높았던 값에서 얼마나 내려왔는지를 셉니다. "
            "1,000만원까지 올랐던 돈이 600만원이 되면 고점 대비 40% 하락입니다. 내린 뒤 "
            "원래대로 돌아가려면 내린 비율보다 더 많이 올라야 합니다. 600만원이 다시 "
            "1,000만원이 되려면 약 67% 올라야 합니다. 그래서 투자 전에 '이 정도까지 내려가도 "
            "버틸 수 있나'를 금액으로 정해 두라고 교육 자료는 설명합니다[1]. 과거에 가장 "
            "깊었던 하락이 앞으로의 한계는 아닙니다. 과거 숫자는 미래를 알려 주지 "
            "않습니다[2]."
        ),
        example_kind="drawdown",
        lesson_ids=("position-sizing", "handling-losses"),
        aliases=("최대 낙폭", "낙폭", "MDD", "하락폭"),
        references=("kcie_sizing", "sec_past_performance"),
    ),
    dict(
        id="drawdown-tolerance",
        name_ko="견딜 수 있는 하락",
        short_ko=(
            "내 돈이 가장 많았던 때보다 얼마까지 줄어도 계획대로 버틸지, 미리 적어 두는 한계입니다."
        ),
        body_ko=(
            "더 큰 수익을 바라고 넣은 돈의 일부나 전부를 잃는 것을 받아들일 수 있는 능력과 "
            "마음가짐을 위험 감내도라고 합니다[1]. 견딜 수 있는 하락은 그것을 숫자 하나로 적은 "
            "것입니다. 20%라고 적으면 1,000만원이 800만원이 되어도 팔지 않고 버티겠다는 "
            "뜻입니다. 이 앱의 '내 기준' 화면은 지금 비중으로 지난 3년을 지냈다면 고점 대비 얼마나 "
            "내려갔을지를 이 값과 견줘 보여 줍니다. 과거 하락이 앞으로의 한계는 아닙니다."
        ),
        example_kind=None,
        lesson_ids=("diversification-basics", "rebalancing-bands"),
        aliases=("허용 낙폭", "허용 하락", "위험 감내도"),
        references=("sec_risk_tolerance",),
    ),
    dict(
        id="bubble",
        name_ko="거품",
        short_ko=(
            "자산 가격이 오래 버틸 수 없는 수준까지 치솟은 것으로, 대개 꺼진 뒤에야 확인됩니다."
        ),
        body_ko=(
            "거품은 자산 가격이 오래 버틸 수 없는 수준까지 치솟는 것을 말합니다. 2002년 미국 "
            "연방준비제도 의장은 거품이 터져 존재가 드러나기 전에는 거품이라고 분명히 "
            "가려내기가 매우 어려웠다고 말했습니다[1]. 그래서 이 말은 지난 일을 부르는 "
            "이름으로 씁니다. 1990년대 말 기술 회사 주가가 크게 오른 뒤 꺼진 일을 닷컴 "
            "거품이라고 부르고, 그때 S&P500은 2000년 3월 고점에서 2002년 10월 바닥까지 약 "
            "49% 내렸습니다[2]. 지금 가격을 두고 거품이라고 하는 말은 판정이지 확인된 사실이 "
            "아닙니다. 이 앱은 어떤 종목에도 거품이라는 판정을 붙이지 않습니다."
        ),
        example_kind=None,
        lesson_ids=("past-booms-and-busts",),
        aliases=("버블", "거품(버블)", "닷컴 거품"),
        references=("greenspan_bubble", "yahoo_gspc"),
    ),
    dict(
        id="recovery-period",
        name_ko="회복 기간",
        short_ko="크게 내린 가격이 이전 고점을 다시 넘기까지 걸린 시간입니다.",
        body_ko=(
            "회복 기간은 고점에서 내린 가격이 바닥을 지나 이전 고점 이상으로 다시 마감하기까지 "
            "걸린 시간입니다. 이 앱은 고점 날부터 달력의 날수로 셉니다. S&P500은 2000년 3월 "
            "고점을 2007년 5월에 다시 넘어 약 7년 2개월이 걸렸고, 2007년 10월 고점은 2013년 "
            "3월에 다시 넘어 약 5년 6개월이 걸렸습니다[1]. 2008년 하락은 고점에서 바닥까지 "
            "57%였습니다[2]. 절반으로 줄면 두 배가 되어야 원래대로 돌아오듯, 깊이 내릴수록 "
            "되돌아오려면 더 크게 올라야 합니다. 지수 숫자는 배당을 뺀 가격입니다. 과거의 "
            "회복 기간이 다음 회복 기간을 알려 주지는 않습니다[3]."
        ),
        example_kind=None,
        lesson_ids=("past-booms-and-busts", "handling-losses"),
        aliases=("지수가 회복하기까지", "고점 회복", "회복"),
        references=("yahoo_gspc", "fed_great_recession", "sec_past_performance"),
    ),
    dict(
        id="default-standard",
        name_ko="기본 기준",
        short_ko="'내 기준'의 세 묶음 가운데, 따로 고르지 않으면 이 앱이 쓰는 '보통'입니다.",
        body_ko=(
            "'내 기준' 화면에는 조심스럽게·보통·과감하게 세 묶음이 있고, 하나를 고르면 한 종목 "
            "최대 비중, 손절선, 코인 전체 최대 비중, 견딜 수 있는 하락이 함께 바뀝니다. 따로 "
            "고르지 않으면 '보통'으로 점검합니다. 처음 숫자는 한 종목 20%, 손절선 평균단가 "
            "대비 −15%(코인 −25%), 코인 전체 30%, 견딜 수 있는 하락 20%입니다. 보통이 나에게 "
            "맞는다는 뜻은 아닙니다. 위험을 얼마나 질지는 사람마다 다른 결정입니다[1]."
        ),
        example_kind=None,
        lesson_ids=("stop-loss-and-rules", "position-sizing"),
        aliases=("보통", "기본값", "처음 기준", "내 기준"),
        references=("sec_beginners_alloc",),
    ),
    dict(
        id="revenue-and-profit",
        name_ko="매출과 이익",
        short_ko="매출은 판 돈 전체이고, 이익은 거기서 비용을 빼고 남은 돈입니다.",
        body_ko=(
            "매출은 회사가 물건과 서비스를 팔아 들어온 돈 전체입니다[1]. 영업이익은 매출에서 "
            "만들고 파는 비용과 직원 월급 같은 본업 비용을 뺀 돈입니다. 순이익은 이자와 "
            "세금까지 모두 빼고 마지막에 남은 돈입니다[2]. 매출이 늘어도 비용이 더 늘면 "
            "이익은 줄 수 있고, 적자일 수도 있습니다. 회사의 숫자는 분기마다 나오므로, 같은 "
            "이름의 숫자라도 최근 분기인지 최근 12개월인지 기간을 먼저 확인합니다. 계절을 "
            "타는 회사가 많아 1년 전 같은 분기와 견주어 보는 일이 흔합니다."
        ),
        example_kind=None,
        lesson_ids=("reading-company-numbers", "earnings-week"),
        aliases=("매출", "영업이익", "순이익", "이익", "실적"),
        references=("sec_revenue", "sec_net_income"),
    ),
    dict(
        id="market-cap",
        name_ko="시가총액",
        short_ko="주가에 주식 수를 곱한 값으로, 시장이 지금 매긴 회사 전체의 값입니다.",
        body_ko=(
            "시가총액은 1주 가격에 발행된 주식 수를 곱한 값입니다[1]. 주가가 1만원이고 "
            "주식이 1억 주면 시가총액은 1조원입니다. 1주 가격이 높다고 큰 회사인 것은 "
            "아닙니다. 1주 가격이 낮아도 주식 수가 많으면 시가총액이 클 수 있습니다. S&P500 "
            "같은 지수는 이 시가총액만큼 회사에 무게를 주므로, 시가총액이 큰 회사의 움직임이 "
            "지수에 크게 반영됩니다[2]. 시가총액은 주가와 함께 매일 바뀝니다."
        ),
        example_kind=None,
        lesson_ids=("reading-company-numbers", "sp500-first"),
        aliases=("시총", "시장 가치", "market cap"),
        references=("sec_market_cap", "ssga_spy"),
    ),
    dict(
        id="per",
        name_ko="PER",
        short_ko="주가가 1주당 1년 순이익의 몇 배인지를 나타낸 숫자입니다.",
        body_ko=(
            "PER은 주가를 1주당 순이익으로 나눈 값입니다. 1주당 순이익은 최근 12개월 이익을 "
            "주식 수로 나눠 구합니다[1]. 주가가 5만원이고 1주당 순이익이 2,500원이면 PER은 "
            "20배입니다. 시가총액이 1년 순이익의 몇 배인지와 같은 뜻입니다. 이 숫자는 같은 "
            "회사의 과거나 다른 회사와 견줄 때 씁니다[1]. 다만 업종마다 흔한 범위가 다르고, "
            "이익이 잠깐 늘거나 줄기만 해도 크게 바뀝니다. 순이익이 적자면 PER은 뜻 있는 "
            "숫자로 나오지 않아 이 앱은 비워 둡니다. PER 하나로 회사를 판단하지 않습니다."
        ),
        example_kind=None,
        lesson_ids=("reading-company-numbers",),
        aliases=("주가수익비율", "P/E", "PE", "피이알"),
        references=("sec_pe",),
    ),
    dict(
        id="earnings-release",
        name_ko="실적 발표",
        short_ko="회사가 지난 분기에 얼마를 팔고 얼마를 벌었는지 공개하는 일입니다.",
        body_ko=(
            "미국 상장 회사는 회계연도의 첫 세 분기마다 분기 보고서를, 한 해가 끝나면 연간 "
            "보고서를 미국 증권거래위원회에 냅니다[1]. 이 무렵 회사가 숫자를 발표하는 때를 "
            "흔히 실적 발표라고 부릅니다. 발표 날에는 주가가 평소보다 크게 움직이는 일이 "
            "많습니다. 가격은 숫자 자체보다 시장이 미리 예상했던 숫자와의 차이에 반응한다고 "
            "한국 투자자 교육 자료는 설명합니다[2]. 그래서 이익이 늘었는데도 주가가 내리는 "
            "날이 있습니다. 이 앱은 내 종목의 발표 예정일을 홈의 '지금 확인할 것'에 미리 "
            "올립니다."
        ),
        example_kind=None,
        lesson_ids=("earnings-week", "reading-company-numbers"),
        aliases=("어닝", "실적 시즌", "어닝 시즌", "분기 실적"),
        references=("sec_10q", "kcie_earnings"),
    ),
    dict(
        id="coin",
        name_ko="코인",
        short_ko=(
            "거래소에서 사고파는 디지털 자산으로, 이 앱은 비트코인·이더리움·리플·솔라나만 다룹니다."
        ),
        body_ko=(
            "코인은 거래소가 닫히지 않아 주말과 밤에도 가격이 움직입니다. 미국 "
            "증권거래위원회는 암호자산이 가격 변동이 매우 크고, 거래 플랫폼이 파산하면 "
            "자산을 잃을 수 있으며, 증권 계좌 같은 보호 장치가 없을 수 있다고 경고합니다[1]. "
            "한국에서는 2024년 7월부터 가상자산이용자보호법이 시행되어 거래소가 예치금을 "
            "은행에 맡기는 등의 의무가 생겼습니다. 하지만 금융위원회는 이 법이 코인 자체의 "
            "안전성을 보장하지 않는다고 밝혔습니다[2]. 코인은 회사가 아니므로 매출이나 이익 "
            "같은 재무제표도 없습니다."
        ),
        example_kind=None,
        lesson_ids=("crypto-specifics",),
        aliases=("가상자산", "암호화폐", "암호자산", "가상화폐"),
        references=("sec_crypto_alert", "fsc_crypto_law"),
    ),
    dict(
        id="kimchi-premium",
        name_ko="김치 프리미엄",
        short_ko=(
            "이 앱에서는 업비트 원화 가격이 해외 달러 가격에 환율을 곱한 값보다 얼마나 높거나 "
            "낮은지를 말합니다."
        ),
        body_ko=(
            "이 앱의 '김치 프리미엄' 카드는 같은 코인의 업비트 원화 가격을, 해외 시세의 달러 "
            "가격에 오늘 환율을 곱한 값과 견줘 몇 퍼센트 차이인지 보여 줍니다. 환율은 1달러당 "
            "원화 금액입니다[1]. 업비트가 더 높으면 플러스, 더 낮으면 마이너스로 적고, 마이너스일 "
            "때를 흔히 역프리미엄이라고 부릅니다. 주말·휴일에는 환율이 갱신되지 않아 그 표시가 "
            "붙습니다. 같은 코인이라도 어느 시장에서 사고팔았는지에 따라 원화 손익이 "
            "달라집니다. 차이를 노려 해외 거래소를 오가는 일에는 전송 비용과 시간이 들고, "
            "신고하지 않은 사업자와 거래하면 피해를 구제받기 어렵습니다[2]. 이 앱은 원화로 산 "
            "코인을 업비트 원화 가격으로 평가합니다."
        ),
        example_kind=None,
        lesson_ids=("crypto-specifics", "fx-and-dollar-assets"),
        aliases=("김프", "역프리미엄", "역프"),
        references=("bok_fx", "fsc_unregistered"),
    ),
    dict(
        id="rebalancing",
        name_ko="리밸런싱",
        short_ko="가격 변화로 처음 정한 비중에서 벗어났을 때, 다시 그 비중으로 되돌리는 일입니다.",
        body_ko=(
            "시간이 지나면 어떤 자산은 더 빨리 자라고 어떤 자산은 줄어, 처음 정한 나눔에서 "
            "벗어납니다. 리밸런싱은 그것을 처음 정한 비중으로 되돌리는 일입니다[1]. 많이 오른 "
            "쪽을 조금 줄이고 덜 오른 쪽을 채우는 방식이 흔합니다. 너무 자주 하면 거래 비용이 "
            "늘어나므로, 날짜를 정해 두거나 정해 둔 범위를 벗어났을 때만 하는 방법을 "
            "씁니다[2]. 이 앱의 '내 기준' 화면은 정해 둔 목표 비중과 지금 비중의 차이를 금액으로 "
            "보여 줄 뿐, 주문은 내지 않습니다. 목표를 고르지 않았으면 기본 기준인 '보통'으로 "
            "봅니다."
        ),
        example_kind=None,
        lesson_ids=("rebalancing-bands", "diversification-basics"),
        aliases=("재조정", "비중 조절", "리밸런스"),
        references=("sec_rebalancing", "kcie_rebalancing"),
    ),
    dict(
        id="regular-investing",
        name_ko="적립식",
        short_ko="매달처럼 정한 때마다 같은 금액을 꾸준히 나눠 넣는 방식입니다.",
        body_ko=(
            "적립식은 시장이 오르든 내리든 정해진 간격으로 같은 금액을 넣는 방식입니다. 같은 "
            "금액으로 사므로 가격이 낮을 때는 더 많이, 높을 때는 더 적게 사게 됩니다[1]. 한 번에 "
            "큰돈을 넣을 때보다 '언제 사야 하나'를 덜 고민하게 해 주고, 사는 시점을 고르게 "
            "펴 줍니다. 그렇다고 손실이 나지 않는 것은 아닙니다. 사는 대상이 계속 내리면 "
            "적립식도 손실이 납니다. 매달 넣는 돈은 생활비와 비상금을 뺀 여유 돈 안에서 "
            "정하라고 교육 자료는 설명합니다[2]."
        ),
        example_kind=None,
        lesson_ids=("position-sizing", "holding-period-turnover"),
        aliases=("적립식 투자", "정액 분할 매수", "분할 매수", "DCA"),
        references=("sec_dca", "kcie_sizing"),
    ),
    dict(
        id="fees-and-taxes",
        name_ko="수수료와 세금",
        short_ko="사고팔 때 붙는 수수료·환전 비용과, 이익이 났을 때 내는 세금입니다.",
        body_ko=(
            "미국 주식은 살 때와 팔 때 증권사 수수료가 붙고, 원화를 달러로 바꿀 때 환전 "
            "비용이 듭니다[1]. 이 비용은 결과와 상관없이 거래할 때마다 붙어, 자주 사고팔수록 "
            "쌓입니다. 해외 주식을 팔아 남긴 이익은 한 해 동안의 이익과 손실을 합쳐 다음 해 "
            "5월에 신고합니다[2]. 국내외 주식을 합쳐 1년에 250만원까지 공제하고 남은 이익에 "
            "양도소득세 20%가 붙습니다[2]. 지방소득세까지 합치면 22%입니다[3]. 세율과 공제는 "
            "바뀔 수 있으니 국세청 최신 안내를 확인합니다."
        ),
        example_kind=None,
        lesson_ids=("costs-fees-fx-tax", "holding-period-turnover"),
        aliases=("수수료", "세금", "양도소득세", "양도세", "환전 수수료", "거래 비용"),
        references=("kcie_fees", "nts_overseas", "korea_stock_tax"),
    ),
    dict(
        id="chasing-buy",
        name_ko="급등 뒤 매수",
        short_ko="짧은 기간에 크게 오른 뒤, 놓칠까 봐 뒤따라 사는 것입니다.",
        body_ko=(
            "가격이 며칠 사이 크게 오르면 '나만 빼고 다 버는 것 같은' 마음이 생깁니다. 한국 "
            "투자자 교육 자료는 이렇게 놓칠까 봐 쫓아가는 마음을 포모라고 부르며, 개인 "
            "투자자가 빠지기 쉬운 함정으로 꼽습니다[1]. 미국 증권거래위원회는 소셜 미디어에서 "
            "화제가 된 종목을 상승이 이어진다는 생각만으로 짧게 사고팔면 큰 손실이 날 수 "
            "있다고 경고합니다[2]. 크게 오른 뒤에는 그만큼 크게 내릴 여지도 있습니다. 사기 "
            "전에 이 종목이 최근 얼마나 올랐는지와 넣으려는 금액이 정해 둔 기준 안인지를 먼저 "
            "봅니다."
        ),
        example_kind=None,
        lesson_ids=("chasing-buys",),
        aliases=("추격 매수", "포모", "FOMO", "따라 사기"),
        references=("kcie_fomo", "sec_hot_stock"),
    ),
    dict(
        id="past-and-future",
        name_ko="과거와 미래",
        short_ko="과거에 오른 기록이 앞으로도 오른다는 뜻은 아니라는 원칙입니다.",
        body_ko=(
            "펀드가 과거 성과를 광고할 때는 과거 성과가 미래 결과를 알려 주지 않는다는 "
            "문구를 함께 적어야 합니다[1]. 지난 1년에 두 배가 된 종목도 다음 1년은 전혀 다를 "
            "수 있습니다. 과거 숫자를 보여 주는 자료는 유리한 구간만 고르기 쉽고, 뒤돌아보며 "
            "만든 성과는 그때 실제로 그렇게 투자한 결과가 아닙니다[2]. 과거의 흔들림과 하락 "
            "폭은 '이런 일이 있었다'는 참고일 뿐, 앞으로의 한계가 아닙니다. 이 앱이 과거 숫자 "
            "옆에 '과거는 미래를 보장하지 않음'을 적는 이유입니다."
        ),
        example_kind=None,
        lesson_ids=("reading-forecasts", "sp500-first"),
        aliases=("과거 수익률", "과거 성과", "백테스트"),
        references=("sec_past_performance", "sec_performance_claims"),
    ),
    dict(
        id="no-edge",
        name_ko="우위 없음",
        short_ko="이 앱의 예측이 단순한 통계 기준선보다 낫다고 아직 확인되지 않았다는 표시입니다.",
        body_ko=(
            "이 앱은 예측을 보여 주기 전에, 모델이 보지 않은 과거 구간에서 단순한 통계 "
            "기준선보다 나았는지 통계 검정으로 확인합니다. 기준선은 '그 종목이 과거에 오른 날의 "
            "비율'처럼 계산이 쉬운 값이고, S&P500 같은 지수가 아닙니다. 낫다고 확인되지 않으면 "
            "'우위 없음'으로 적고 상승 확률을 앞세우지 않습니다. 반반이라는 뜻이 아니라, 모델이 "
            "있어도 없는 것과 같다는 뜻입니다. 성과는 비교 기준과 함께 봐야 합니다[1]."
        ),
        example_kind=None,
        lesson_ids=("reading-forecasts", "sp500-first"),
        aliases=("검증 미통과", "통계 기준선"),
        references=("kcie_benchmark",),
    ),
)


# --- loading -------------------------------------------------------------------------------------


def _first_line(exc: BaseException) -> str:
    lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()]
    return f"{type(exc).__name__}: {lines[0]}" if lines else type(exc).__name__


def _build(spec: dict[str, Any], refs: dict[str, dict[str, str]]) -> Term:
    kwargs = dict(spec)
    keys = kwargs.get("references", ())
    if not isinstance(keys, tuple):
        raise TypeError("references must be a tuple of reference keys")
    unknown = [k for k in keys if k not in refs]
    if unknown:
        raise KeyError(f"unknown reference keys {unknown}")
    kwargs["references"] = tuple(Reference(**refs[k]) for k in keys)
    return Term(**kwargs)


def _load(
    specs: tuple[dict[str, Any], ...] = _TERM_SPECS,
    refs: dict[str, dict[str, str]] | None = None,
    lesson_ids: tuple[str, ...] = PLANNED_LESSON_IDS,
) -> tuple[dict[str, Term], dict[str, str]]:
    """Build each term on its own.

    Returns `(terms, errors)`: the terms that validated, in spec order, and for each spec that
    did not (bad field, unknown reference key, a lesson id that is not in the catalog, an id
    already used, a name or alias another term already uses) its id → first line of the error.
    """
    refs = _REFS if refs is None else refs
    known_lessons = set(lesson_ids)
    terms: dict[str, Term] = {}
    errors: dict[str, str] = {}
    owner_of_label: dict[str, str] = {}
    for i, spec in enumerate(specs):
        raw_id = spec.get("id") if isinstance(spec, dict) else None
        key = raw_id if isinstance(raw_id, str) and raw_id else f"#{i}"
        if key in terms or key in errors:
            key = f"{key}#{i}"
        try:
            if not isinstance(spec, dict):
                raise TypeError(f"term spec must be a dict, got {type(spec).__name__}")
            term = _build(spec, refs)
            if term.id in terms:
                raise ValueError(f"duplicate term id {term.id!r}")
            missing = [x for x in term.lesson_ids if x not in known_lessons]
            if missing:
                raise ValueError(f"lesson_ids not in the catalog: {missing}")
            for label in term.labels():
                owner = owner_of_label.get(_norm_label(label))
                if owner is not None:
                    raise ValueError(f"name or alias {label!r} is already used by {owner!r}")
        except Exception as exc:
            # One bad term must not stop the others; it is reported, not served.
            errors[key] = _first_line(exc)
            log.error("glossary term %s failed to load and is not served: %s", key, errors[key])
            continue
        terms[term.id] = term
        for label in term.labels():
            owner_of_label[_norm_label(label)] = term.id
    return terms, errors


GLOSSARY: dict[str, Term]
GLOSSARY_LOAD_ERRORS: dict[str, str]
GLOSSARY, GLOSSARY_LOAD_ERRORS = _load()

_BY_LABEL: dict[str, str] = {
    _norm_label(label): term.id for term in GLOSSARY.values() for label in term.labels()
}


def get_term(term_id: str) -> Term | None:
    return GLOSSARY.get(term_id)


def find_term(label: str) -> Term | None:
    """The term whose name or alias matches `label`, ignoring case and spaces."""
    term_id = _BY_LABEL.get(_norm_label(label))
    return GLOSSARY.get(term_id) if term_id is not None else None


__all__ = [
    "EXAMPLE_KINDS",
    "GLOSSARY",
    "GLOSSARY_LOAD_ERRORS",
    "ExampleKind",
    "Term",
    "find_term",
    "get_term",
    "to_dict",
]
