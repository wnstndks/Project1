"""Lesson `etf-and-index`: what an index and an ETF are, for a first-time investor (plan L-2)."""

from app.learn.model import Lesson, Question, Reference, Section

LESSON = Lesson(
    id="etf-and-index",
    title_ko="ETF와 지수: 여러 회사를 한 번에 담기",
    level="basic",
    skill_codes=(),
    watch_kinds=(),
    summary_ko=(
        "지수는 정해진 규칙으로 고른 주식 묶음의 움직임을 숫자 하나로 보여 주고, ETF는 "
        "그런 묶음을 주식처럼 사고파는 펀드입니다."
    ),
    sections=(
        Section(
            heading_ko="지수와 ETF는 무엇인가",
            kind="fact",
            paragraphs=(
                "지수는 정해진 규칙으로 고른 주식 묶음이 얼마나 오르내렸는지를 숫자 "
                "하나로 보여 줍니다. 미국 증권거래위원회의 용어 안내는 미국 대형 회사 "
                "30곳으로 만든 다우존스 지수, S&P500, 미국 상장 주식 대부분을 담은 "
                "윌셔5000을 예로 듭니다[1]. 지수는 숫자일 뿐이라 직접 살 수는 없습니다.",
                "ETF는 여러 사람의 돈을 모아 주식이나 채권 묶음에 넣고, 그 몫을 "
                "거래소에서 주식처럼 사고파는 펀드입니다. ETF 한 주는 그 묶음 전체의 "
                "작은 몫입니다[2]. 지수를 그대로 따라가도록 만든 펀드를 지수 펀드라 "
                "하고, 비용을 떼기 전 기준으로 그 지수와 거의 같은 수익을 내는 것이 "
                "목표입니다[3]. 한국 투자자 교육 자료는 ETF를 '상장된 인덱스 펀드'라고 "
                "부르며, 1주만 사도 여러 종목에 나눠 넣은 효과가 난다고 설명합니다[4].",
            ),
            callout_ko=(
                "주식 한 주는 회사 하나의 몫이고, 넓은 지수를 따르는 ETF 한 주는 수백 개 "
                "회사의 몫을 조금씩 담은 것입니다."
            ),
        ),
        Section(
            heading_ko="모든 ETF가 넓게 나눠 담지는 않는다",
            kind="fact",
            paragraphs=(
                "같은 안내서는 ETF 가운데 담은 종목이 적거나 한 종목만 따라가는 것도 "
                "있다고 적습니다. 운용 비용은 펀드 자산에서 떼어 가므로, 작은 비용 "
                "차이도 오래 쌓이면 결과 차이가 커집니다[2].",
                "이름에 2배·3배·인버스가 붙은 ETF는 지수의 하루 움직임을 몇 배로 "
                "키우거나 반대로 따라가도록 만든 상품입니다. 미국 증권거래위원회 "
                "경고문은 이런 상품이 하루 단위로 목표를 맞추기 때문에, 몇 주나 몇 달을 "
                "들고 있으면 결과가 지수의 몇 배와 크게 달라질 수 있다고 설명합니다[5]. "
                "금융위원회 자료의 예에서는 기초자산이 30% 오른 뒤 30% 내리면 1배 "
                "상품은 9% 손실이지만 2배 상품은 36% 손실입니다[6].",
            ),
        ),
        Section(
            heading_ko="ETF를 볼 때 묻는 것",
            kind="principle",
            paragraphs=(
                "ETF를 볼 때의 일반 원칙은 이름보다 '안에 무엇이 들었고 무엇을 "
                "따라가는가'를 먼저 확인하는 것입니다.",
            ),
            bullets=(
                "무엇을 따라가는지 봅니다. 미국 대형주 전체를 따르는 ETF와 한 업종이나 "
                "한 종목만 따르는 ETF는 흔들림이 다릅니다.",
                "몇 배 상품인지 봅니다. 2배·3배·인버스 상품은 하루 단위 상품이라, 오래 "
                "들고 있을수록 지수와 결과가 벌어질 수 있습니다.",
                "이미 가진 종목과 겹치는지 봅니다. 큰 회사 주식을 따로 가진 채 그 회사가 "
                "든 지수 ETF를 사면 같은 회사를 두 번 담게 됩니다.",
                "운용 비용을 봅니다. 같은 지수를 따르는 ETF끼리는 비용이 낮을수록 같은 "
                "성과에서 내 몫이 더 남습니다.",
            ),
        ),
        Section(
            heading_ko="이 앱에서는",
            kind="app",
            route="/portfolio?tab=composition",
            paragraphs=(
                "종목 화면의 '기업 재무' 카드는 회사 하나의 재무제표를 보여 주므로, "
                "ETF에서는 '재무제표가 없는 자산'이라고만 적습니다. ETF는 회사가 아니라 "
                "여러 회사의 묶음이기 때문입니다. '내 돈 자세히' 구성 탭의 '보유 주식 재무 "
                "한눈에'에서도 ETF는 같은 이유로 따로 적힙니다.",
                "'내 기준'의 비중 점검에서 넓은 지수를 따르는 ETF는 개별 종목과 "
                "다른 상한을 씁니다. 수백 개 회사가 든 상품 하나에 몰린 것과 회사 하나에 "
                "몰린 것은 위험의 성격이 다르기 때문입니다. 지금은 SPY 하나만 이렇게 "
                "다룹니다. 같은 S&P500을 따르는 VOO·IVV·SPYM은 아직 한 종목 최대 비중을 "
                "그대로 적용받는 한 종목으로 셉니다.",
            ),
            callout_ko=(
                "앱은 어떤 ETF를 사라고 고르지 않습니다. 이미 가진 ETF가 무엇을 따라가는지 "
                "확인하는 데 씁니다."
            ),
        ),
    ),
    general_example_ko=(
        "AAA 지수를 따르는 상장지수펀드 1주를 10만원에 샀다면, 그 10만원은 지수에 든 "
        "수백 개 회사에 크기대로 나뉘어 들어간 셈입니다. 같은 10만원으로 회사 BBB의 "
        "주식만 샀다면 BBB 한 곳의 소식에 10만원 전부가 움직입니다."
    ),
    references=(
        Reference(
            title="Market Indices",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/market-indices",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "지수는 한 시장이나 업종을 대표하는 주식 묶음의 성과를 따라가는 것이라고 "
                "정의하고, 다우존스(대형 회사 30곳)·S&P500·윌셔5000을 예로 드는 용어 "
                "안내입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Exchange-Traded Funds (ETFs)",
            url=(
                "https://www.investor.gov/introduction-investing/investing-basics"
                "/investment-products/mutual-funds-and-exchange-traded-2"
            ),
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "ETF가 여러 투자자의 돈을 모아 주식·채권 등에 넣고 거래소에서 시장 가격으로 "
                "사고판다는 설명, 종목이 적거나 한 종목만 따르는 ETF도 있다는 점, 작은 "
                "비용 차이가 오랜 기간 큰 수익 차이가 된다는 점을 적은 안내 페이지입니다. "
                "영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Index Fund",
            url="https://www.investor.gov/introduction-investing/investing-basics/glossary/index-fund",
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "지수 펀드는 비용을 떼기 전 기준으로 특정 지수와 거의 같은 수익을 내도록 "
                "만든 펀드이고 ETF도 그 형태가 될 수 있다는 용어 안내입니다. 영어 "
                "자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="#6. 7가지 투자매력을 가진 ETF [대체, 어떻게 투자하죠?]",
            url="https://www.kcie.or.kr/guide/3/18/web_view?content_idx=870",
            publisher="전국투자자교육협의회",
            lang="ko",
            note_ko=(
                "2020년 6월 글. ETF를 '상장된 인덱스 펀드'로 풀어 쓰고, 1주만 사도 여러 "
                "종목에 분산한 효과가 난다는 점과 인버스 ETF를 설명합니다. 글의 시장 "
                "규모 숫자는 작성 시점 기준이라 인용하지 않습니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title=(
                "Leveraged and Inverse ETFs: Specialized Products with Extra Risks for "
                "Buy-and-Hold Investors"
            ),
            url=(
                "https://www.investor.gov/introduction-investing/general-resources/news-alerts"
                "/alerts-bulletins/investor-alerts/sec"
            ),
            publisher="U.S. SEC Investor.gov",
            lang="en",
            note_ko=(
                "2023년 8월 갱신된 경고문. 레버리지·인버스 ETF는 대부분 하루 단위로 목표를 "
                "다시 맞추므로 몇 주·몇 달·몇 년 동안은 목표 배수와 결과가 달라질 수 있다고 "
                "설명하고, 이틀 동안의 계산 예를 보여 줍니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="[보도자료] 단일종목 레버리지 상품(ETF·ETN) 투자시 유의사항 안내",
            url="https://www.fsc.go.kr/no010101/86973",
            publisher="금융위원회·금융감독원",
            lang="ko",
            note_ko=(
                "2026년 5월 보도자료. 오르고 내리기를 되풀이하면 가치가 줄어드는 '음의 "
                "복리효과'를 설명하고, 30% 상승 뒤 30% 하락에서 1배 상품은 9%, 2배 상품은 "
                "36% 손실이 나는 계산 예를 보여 줍니다."
            ),
            accessed="2026-11",
        ),
    ),
    quiz=(
        Question(
            prompt_ko="ETF 한 주를 산다는 것은?",
            choices=(
                "회사 하나의 주식을 사는 것",
                "ETF가 담은 여러 종목 묶음의 작은 몫을 사는 것",
                "지수라는 숫자를 직접 사는 것",
            ),
            answer=1,
            why_ko=(
                "ETF 한 주는 그 펀드가 담은 묶음 전체의 몫입니다. 지수는 숫자라서 직접 "
                "살 수 없고, 지수를 따르는 ETF를 사는 방식으로 담습니다."
            ),
        ),
        Question(
            prompt_ko=(
                "이름에 '2배'가 붙은 ETF를 1년 들고 있으면 지수 1년 수익의 정확히 2배가 된다?"
            ),
            choices=(
                "그렇다. 이름 그대로 2배다",
                "아니다. 하루 단위로 2배라 오래 들수록 달라질 수 있다",
                "지수가 오른 해에만 정확히 2배다",
            ),
            answer=1,
            why_ko=(
                "하루마다 2배를 다시 맞추기 때문에 오르내림이 되풀이되면 결과가 벌어집니다. "
                "금융위원회 예처럼 30% 오른 뒤 30% 내리면 1배는 9% 손실, 2배는 36% "
                "손실입니다."
            ),
        ),
        Question(
            prompt_ko=(
                "이 앱의 종목 화면에서 ETF의 '기업 재무' 카드에 '재무제표가 없는 자산'이라고 "
                "나오는 이유는?"
            ),
            choices=(
                "ETF는 회사가 아니라 여러 회사의 묶음이라서",
                "ETF 정보를 받지 못해서",
                "ETF는 손실이 나지 않아서",
            ),
            answer=0,
            why_ko=(
                "재무제표는 회사 하나가 내는 것입니다. ETF는 여러 회사를 담은 펀드라 회사 "
                "하나의 매출·이익 표가 없습니다."
            ),
        ),
    ),
    takeaway_ko="ETF는 이름보다 안에 든 것과 몇 배 상품인지를 먼저 본다.",
)
