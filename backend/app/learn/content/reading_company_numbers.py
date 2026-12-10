"""Lesson `reading-company-numbers`: revenue, profit, market cap and PER (plan L-2).

Describes the numbers only; no valuation verdicts (the fundamentals card rule, D-036).
"""

from app.learn.model import Lesson, Question, Reference, Section

LESSON = Lesson(
    id="reading-company-numbers",
    title_ko="회사 숫자 읽기: 매출·이익·시가총액·PER",
    level="basic",
    skill_codes=(),
    watch_kinds=(),
    summary_ko=(
        "매출·영업이익·순이익은 회사가 한 기간에 번 돈의 세 단계이고, 시가총액과 PER은 "
        "시장이 그 회사에 매긴 값을 이익과 견준 숫자입니다."
    ),
    sections=(
        Section(
            heading_ko="회사 성적표의 세 줄",
            kind="fact",
            paragraphs=(
                "미국 상장 회사는 1년에 세 번 분기 보고서를, 한 번 연간 보고서를 미국 "
                "증권거래위원회에 냅니다[1]. 그 안의 손익계산서에서 가장 먼저 보는 줄이 "
                "세 개입니다.",
                "매출은 물건과 서비스를 팔아 들어온 돈 전체입니다[2]. 영업이익은 매출에서 "
                "물건을 만들고 파는 비용과 직원 월급 같은 본업 비용을 뺀 돈입니다. "
                "순이익은 여기에 이자와 세금까지 모두 빼고 마지막에 남은 돈입니다[3]. "
                "매출이 커도 비용이 더 크면 이익은 적자일 수 있습니다.",
            ),
        ),
        Section(
            heading_ko="시가총액과 PER",
            kind="fact",
            paragraphs=(
                "시가총액은 주가에 발행 주식 수를 곱한 값으로, 시장에서 매겨진 회사 "
                "전체의 값입니다[4]. PER은 주가를 1주당 순이익으로 나눈 값이고, 1주당 "
                "순이익은 최근 12개월 이익을 주식 수로 나눠 구합니다[5]. 그래서 PER은 "
                "시가총액이 1년 순이익의 몇 배인지와 같은 뜻입니다. 미국 증권거래위원회 "
                "안내는 PER을 같은 회사의 과거나 다른 회사와 견줄 때 쓰는 숫자로 "
                "설명합니다[5].",
                "순이익이 적자면 PER은 뜻 있는 숫자로 나오지 않습니다. 한국 투자자 교육 "
                "자료는 실적 발표 때 주가가 숫자 자체보다 시장이 예상했던 숫자와의 차이에 "
                "반응한다고 설명합니다[6].",
            ),
            callout_ko=(
                "PER 20배는 '지금 값이 1년 순이익의 20배'라는 사실일 뿐, 그 자체로 어떤 "
                "판정도 아닙니다."
            ),
        ),
        Section(
            heading_ko="숫자를 읽을 때",
            kind="principle",
            paragraphs=(
                "재무 숫자를 읽는 일반 원칙은 숫자 하나로 결론을 내리지 않고, 기간과 비교 "
                "대상을 함께 보는 것입니다.",
            ),
            bullets=(
                "기간을 확인합니다. 최근 분기 숫자인지 최근 12개월 숫자인지에 따라 같은 "
                "이름의 숫자도 달라집니다.",
                "PER은 업종마다 흔한 범위가 다릅니다. 다른 업종의 회사끼리 PER만 견주면 "
                "엉뚱한 결론이 나기 쉽습니다.",
                "이익이 잠깐 크게 늘거나 줄어도 PER이 크게 바뀝니다. 그래서 PER의 높고 "
                "낮음만으로 회사를 판단하지 않습니다.",
                "매출과 이익이 1년 전 같은 분기보다 어떻게 변했는지 함께 봅니다. 한 "
                "분기만 보면 계절 영향을 놓칠 수 있습니다.",
            ),
        ),
        Section(
            heading_ko="이 앱에서는",
            kind="app",
            route="/portfolio?tab=composition",
            paragraphs=(
                "종목 화면의 '기업 재무' 카드와 '내 돈 자세히' 구성 탭의 '보유 주식 재무 "
                "한눈에'는 회사가 낸 손익계산서로 숫자를 다시 계산해 보여 줍니다. PER은 "
                "주가를 최근 4개 분기 1주당 순이익의 합으로 나눈 값이고, 그 합이 0 이하면 "
                "숫자를 비우고 '적자라 PER을 계산할 수 없어요'라고 적습니다. 영업이익률은 "
                "최근 분기 영업이익을 매출로 나눈 값입니다.",
                "숫자마다 뜻과 기준 기간, 기준일, 출처를 함께 적습니다. 이 카드는 숫자를 "
                "보여 줄 뿐 그 숫자가 어떤 뜻인지 판정하지 않습니다. 코인과 ETF는 "
                "재무제표가 없는 자산이라 숫자 대신 그 한 줄만 나옵니다.",
            ),
        ),
    ),
    general_example_ko=(
        "회사 AAA의 주가가 5만원이고 주식이 1억 주면 시가총액은 5조원입니다. 최근 12개월 "
        "순이익이 2,500억원이면 1주당 순이익은 2,500원이고, 주가가 1주당 순이익의 20배입니다. "
        "같은 기간 순이익이 적자였다면 이 배수는 계산하지 않습니다."
    ),
    references=(
        Reference(
            title="Form 10-Q",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/form-10-q",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "미국 상장사가 연간 보고서(10-K)와 함께 회계연도의 첫 세 분기마다 분기 "
                "보고서(10-Q)를 내야 하고, 분기 보고서의 재무제표는 감사 전 숫자라고 "
                "설명하는 용어 안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Revenue",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/revenue",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "매출을 회사가 물건과 서비스를 팔아 만든 돈 전체로 정의하는 용어 "
                "안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Net Income",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/net-income",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "순이익을 매출에서 모든 비용과 세금을 뺀 뒤 남은 이익으로 정의하는 용어 "
                "안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Market Capitalization",
            url=(
                "https://www.investor.gov/introduction-investing/investing-basics/glossary"
                "/market-capitalization"
            ),
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "시가총액을 1주 가격에 발행 주식 수를 곱한 회사의 값으로 정의하는 용어 "
                "안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Price-earnings (P/E) Ratio",
            url=(
                "https://www.investor.gov/introduction-investing/investing-basics/glossary"
                "/price-earnings-pe-ratio"
            ),
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "PER은 주가를 1주당 순이익으로 나눈 값이고, 1주당 순이익은 최근 12개월 "
                "이익을 보통주 수로 나눈 값이라고 설명하는 용어 안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="어닝쇼크 싫어, 어닝 서프라이즈 원해!!!",
            url="https://www.kcie.or.kr/mobile/guide/24/31/web_view?series_idx=&content_idx=536",
            publisher="전국투자자교육협의회",
            lang="ko",
            note_ko=(
                "어닝 시즌·컨센서스·어닝 서프라이즈·어닝 쇼크의 뜻과, 가격이 숫자 자체보다 "
                "예상과의 차이에 반응한다는 점을 설명하는 투자자 교육 글입니다."
            ),
            accessed="2026-11",
        ),
    ),
    quiz=(
        Question(
            prompt_ko="PER은 무엇을 무엇으로 나눈 값인가?",
            choices=(
                "주가를 1주당 순이익으로 나눈 값",
                "매출을 순이익으로 나눈 값",
                "시가총액을 매출로 나눈 값",
            ),
            answer=0,
            why_ko=(
                "PER은 주가 ÷ 1주당 순이익입니다. 시가총액을 매출로 나눈 값은 PSR이라는 "
                "다른 숫자입니다."
            ),
        ),
        Question(
            prompt_ko="PER 숫자 하나만 보면 그 회사에 대해 결론을 낼 수 있다?",
            choices=(
                "그렇다. PER이 낮을수록 늘 유리하다",
                "아니다. 업종과 기간, 이익의 변화를 함께 봐야 한다",
                "그렇다. PER이 높을수록 늘 유리하다",
            ),
            answer=1,
            why_ko=(
                "이익이 잠깐 줄거나 늘기만 해도 PER은 크게 바뀌고, 업종마다 흔한 범위도 "
                "다릅니다. PER은 비교의 출발점일 뿐입니다."
            ),
        ),
        Question(
            prompt_ko="이 앱의 '기업 재무' 카드에서 최근 12개월 순이익이 적자인 회사의 PER은?",
            choices=(
                "0배로 표시된다",
                "숫자를 비우고 계산하지 않은 이유를 적는다",
                "예상 PER로 대신 채운다",
            ),
            answer=1,
            why_ko=(
                "적자 회사의 PER은 뜻 있는 숫자가 아니라서 비워 두고 '적자라 PER을 계산할 "
                "수 없어요'라고 적습니다."
            ),
        ),
    ),
    takeaway_ko="재무 숫자는 기간과 비교 대상을 확인한 뒤에 읽는다.",
)
