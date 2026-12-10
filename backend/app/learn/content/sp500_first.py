"""Lesson `sp500-first`: what the S&P500 is and why people compare against it (plan L-2).

The app's forecast baseline is a statistical baseline built from the asset's own history; this
lesson says so and never calls it by the market-index name (CLAUDE.md wording rule).
"""

from app.learn.model import Lesson, Question, Reference, Section

LESSON = Lesson(
    id="sp500-first",
    title_ko="S&P500: 다들 왜 이것과 비교하나",
    level="basic",
    skill_codes=(),
    watch_kinds=(),
    summary_ko=(
        "S&P500은 미국 대형 회사 약 500곳을 묶은 지수입니다. 내 종목이 '미국 대형주를 "
        "골고루 산 경우'보다 나았는지 볼 때 흔히 쓰는 비교 기준입니다."
    ),
    sections=(
        Section(
            heading_ko="S&P500은 무엇인가",
            kind="fact",
            paragraphs=(
                "S&P500은 미국 대형 회사 약 500곳의 주가를 묶어 숫자 하나로 나타낸 "
                "지수입니다. 이 지수를 따르는 ETF 운용사의 설명에 따르면 S&P500은 미국 "
                "주식시장의 대형주 부분을 재도록 만든 지수이고, 11개 업종에 걸친 회사를 "
                "담으며, 회사 크기만큼 무게를 줍니다[1]. 회사 크기는 주가에 주식 수를 곱한 "
                "시가총액으로 잽니다. 그래서 아주 큰 회사 몇 곳이 지수의 움직임을 크게 "
                "좌우할 수 있습니다.",
                "미국 증권거래위원회의 용어 안내도 S&P500을 미국의 대표적인 지수로 "
                "듭니다[2]. 지수는 숫자라서 직접 살 수 없고, 이 지수를 따르는 ETF를 사는 "
                "방식으로 담습니다. 그런 ETF 가운데 하나가 1993년에 상장한 SPY입니다[1].",
            ),
            callout_ko=(
                "S&P500은 '미국 대형주를 골고루 산 경우'를 보여 주는 숫자입니다. 오르기만 "
                "하는 숫자는 아닙니다."
            ),
        ),
        Section(
            heading_ko="왜 다들 이것과 비교하나",
            kind="fact",
            paragraphs=(
                "내 종목의 수익률만 보면 잘한 것인지 알기 어렵습니다. 한국 투자자 교육 "
                "자료는 수익률 숫자 하나가 아니라 비교 기준과 함께 성과와 위험을 보라고 "
                "설명합니다[5]. 미국 주식을 산 사람에게 가장 흔한 비교 기준이 S&P500입니다. "
                "한국은행 블로그는 개인 투자자의 해외 주식이 미국 일부 종목과 레버리지 "
                "상품에 쏠려 있어, 미국 증시가 부진했던 2022년에 지수보다 큰 손실을 본 "
                "것으로 추정했습니다[4].",
                "넓게 담았다고 내리지 않는 것은 아닙니다. 미국 증권거래위원회는 대형주 "
                "전체도 평균적으로 3년에 한 번꼴로 손실이 난 해가 있었다고 적습니다[3]. "
                "과거 성과가 미래 결과를 알려 주지 않는다는 점도 같습니다[6].",
            ),
        ),
        Section(
            heading_ko="비교할 때 맞추는 것",
            kind="principle",
            paragraphs=(
                "S&P500과 비교할 때의 일반 원칙은 '같은 날, 같은 돈, 같은 기간'으로 "
                "맞추는 것입니다.",
            ),
            bullets=(
                "같은 날 같은 금액을 넣었다고 놓고 비교합니다. 돈을 넣은 날짜가 다르면 "
                "결과도 달라집니다.",
                "기간이 짧으면 운이 크게 작용합니다. 몇 주의 차이로 잘했다고 결론 내리지 않습니다.",
                "내 종목이 S&P500에 이미 들어 있는 회사인지도 봅니다. 그렇다면 비교는 "
                "'그 회사에 더 몰았을 때'를 보는 셈입니다.",
                "결과가 뒤처졌다면 다음에 무엇을 다르게 할지 생각할 재료로 씁니다.",
            ),
        ),
        Section(
            heading_ko="이 앱에서는",
            kind="app",
            route="/portfolio",
            paragraphs=(
                "'내 돈 자세히'의 성과 탭에 있는 '같은 날 같은 돈을 넣었다면' 카드는 "
                "내 거래의 원화 "
                "금액을 같은 날 S&P500 ETF에 그대로 넣었다고 놓고 그린 곡선입니다. "
                "수수료와 세금은 빼고 계산하며, 나스닥100 ETF나 비트코인 같은 다른 비교 "
                "곡선도 고를 수 있습니다. '이번 달 돌아보기'도 같은 방식으로 "
                "S&P500 ETF와 비교합니다.",
                "종목 화면 예측의 '통계 기준선'은 S&P500이 아닙니다. 그 종목 자신의 과거 "
                "움직임으로 만든 비교용 숫자라서, 예측이 그 기준선보다 나은지를 따질 때만 "
                "씁니다. 두 비교를 섞어 읽지 않습니다.",
            ),
            callout_ko=(
                "가져올 때 '대략 언제 샀어요?'를 '모름'으로 두면 매수일이 오늘이 되어 "
                "비교할 기간이 없고 곡선이 나오지 않습니다. 대략이라도 고르거나 거래 "
                "내역에서 실제 매수일로 고치면 보입니다."
            ),
        ),
    ),
    general_example_ko=(
        "1월에 AAA를 100만원, 3월에 50만원어치 샀다면, 비교 곡선은 같은 날 같은 금액을 "
        "S&P500을 따르는 상장지수펀드에 넣은 경우입니다. 지금 AAA 쪽이 160만원이고 비교 "
        "쪽이 170만원이면, 그 기간에는 고른 종목이 넓게 담은 쪽보다 10만원 덜 남은 "
        "것입니다."
    ),
    references=(
        Reference(
            title="State Street SPDR S&P 500 ETF Trust (SPY)",
            url="https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy",
            publisher="State Street Global Advisors (SPY 운용사)",
            lang="en",
            note_ko=(
                "2026년 11월 확인. S&P500을 미국 주식시장 대형주 부분의 성과를 재도록 만든 "
                "지수로, 유통 주식 기준 시가총액 가중이며 11개 업종 전체에 걸친 회사를 "
                "담는다고 설명하고, SPY가 1993년 1월에 상장했다고 적는 운용사 "
                "페이지입니다. 담긴 종목 수는 확인 시점에 500개를 조금 넘었습니다. 이 "
                "강의는 지수 설명 범위에서만 인용합니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Market Indices",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/market-indices",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "지수의 뜻과 함께 다우존스·S&P500·윌셔5000을 미국 지수의 예로 드는 용어 "
                "안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="What is Risk?",
            url="https://www.investor.gov/introduction-investing/investing-basics/what-risk",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "투자 위험의 종류를 설명하면서, 망할 걱정이 없는 회사라도 주가는 "
                "오르내리고 대형주 전체도 평균 3년에 한 번꼴로 손실이 난 해가 있었다고 "
                "적는 안내 페이지입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="서학개미, 이제는 분산투자가 필요할 때",
            url=(
                "https://www.bok.or.kr/portal/bbs/B0000347/view.do?nttId=10090510&searchCnd=1"
                "&searchKwd=&depth2=201106&depth=201106&pageUnit=10&pageIndex=1"
                "&programType=newsData&menuNo=201106&oldMenuNo=201106"
            ),
            publisher="한국은행 블로그",
            lang="ko",
            note_ko=(
                "2025년 한국은행 블로그 글. 개인 투자자의 해외 주식이 미국 일부 종목과 "
                "레버리지 ETF에 쏠려 있고 2022년에는 지수보다 큰 손실을 본 것으로 "
                "추정된다고 적습니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="나에게 맞는 펀드, 수익률만으로 판단하지 말자!",
            url="https://www.kcie.or.kr/mobile/guide/3/17/web_view?content_idx=498",
            publisher="전국투자자교육협의회",
            lang="ko",
            note_ko=(
                "절대 수익률만이 아니라 비교 기준(벤치마크) 대비 성과와 위험을 함께 봐야 "
                "한다고 설명하는 투자자 교육 글입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Mutual Funds, Past Performance",
            url=(
                "https://www.investor.gov/introduction-investing/investing-basics/glossary"
                "/mutual-funds-past-performance"
            ),
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "펀드가 과거 성과를 광고할 때 '과거 성과가 미래 결과를 꼭 예측하지는 "
                "않는다'는 문구를 함께 적도록 한다는 용어 안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
    ),
    quiz=(
        Question(
            prompt_ko="S&P500에서 큰 회사일수록 지수에 주는 영향이 큰 이유는?",
            choices=(
                "회사 크기(시가총액)만큼 무게를 주어 계산하기 때문",
                "500개 회사를 모두 같은 무게로 계산하기 때문",
                "매일 가장 많이 오른 회사를 골라 넣기 때문",
            ),
            answer=0,
            why_ko=(
                "S&P500은 시가총액으로 무게를 줍니다. 그래서 아주 큰 회사 몇 곳이 크게 "
                "움직이면 지수 전체도 크게 움직입니다."
            ),
        ),
        Question(
            prompt_ko="S&P500은 넓게 나눠 담았으니 손실이 나는 해가 없다?",
            choices=(
                "그렇다. 500개를 담아서 내리지 않는다",
                "아니다. 대형주 전체도 평균 3년에 한 번꼴로 손실이 난 해가 있었다",
                "1년 넘게 들고 있으면 손실이 없다",
            ),
            answer=1,
            why_ko=(
                "넓게 담으면 회사 하나의 사고는 덜 아프지만, 시장 전체가 내리는 해에는 "
                "함께 내립니다. 과거 숫자도 미래를 알려 주지 않습니다."
            ),
        ),
        Question(
            prompt_ko="이 앱의 종목 화면 예측에 나오는 '통계 기준선'은?",
            choices=(
                "S&P500 지수",
                "그 종목 자신의 과거 움직임으로 만든 비교용 숫자",
                "유명 투자자의 수익률",
            ),
            answer=1,
            why_ko=(
                "S&P500과의 비교는 '내 돈 자세히'와 '이번 달 돌아보기'에서 봅니다. 예측 "
                "화면의 기준선은 예측이 나은지를 따지는 통계용 숫자입니다."
            ),
        ),
    ),
    takeaway_ko="내 결과는 같은 날 같은 돈을 S&P500에 넣은 경우와 나란히 본다.",
)
