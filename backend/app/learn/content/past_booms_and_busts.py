"""Lesson `past-booms-and-busts`: past bubbles and crashes, how deep and how long (plan M-B).

The windows are the ones the card "과거 폭락이 지금 내 돈에 오면" uses (`strategy/stress.py`
`SCENARIOS`: an index's peak close to its trough close), so the lesson and the card show the
same dates. Every figure was recomputed from the daily closes the app caches from Yahoo Finance
(`price_bars`, read only) and is cited to that history page and, where one exists, to a public
institution that states the same figure. Recovery is the first close at or above the peak close
after the trough, counted in calendar days from the peak and written the way the card writes it
(`frontend/src/lib/stress.ts` `durationKo`). Index figures are price indexes, dividends left out.

The lesson says that this app tested timing rules on past data (season, election cycle, boom
overheating: S3-S5, scored 2026-11-27 and all rejected in docs/dev/STRATEGIES.md) and that none
beat simply holding, with no rule names or return figures, so it says nothing about when to trade.
"""

from app.learn.model import Lesson, Question, Reference, Section

LESSON = Lesson(
    id="past-booms-and-busts",
    title_ko="과거의 거품과 폭락: 얼마나 빠지고 얼마나 걸렸나",
    level="basic",
    skill_codes=(),
    watch_kinds=(),
    summary_ko=(
        "닷컴 거품, 2008년 금융위기, 코인 겨울 때 지수가 얼마나 내렸고 다시 고점을 되찾기까지 "
        "몇 년이 걸렸는지 봅니다. 그 시점을 왜 아무도 미리 맞히지 못하는지도 정리합니다."
    ),
    sections=(
        Section(
            heading_ko="거품은 무엇이고, 왜 그때는 모르나",
            kind="fact",
            paragraphs=(
                "거품(버블)은 자산 가격이 오래 버틸 수 없는 수준까지 치솟는 것을 말합니다. "
                "2002년 미국 연방준비제도 의장은 거품을 이렇게 설명하면서, 거품이 터져 "
                "존재가 드러나기 전에는 거품이라고 분명히 가려내기가 매우 어려웠다고 "
                "말했습니다[5].",
                "1995년 초부터 2000년 3월 고점까지 기술 회사가 많은 나스닥 종합지수는 약 "
                "6.8배, S&P500은 약 3.3배가 되었습니다[1][2][6]. 그 뒤 하락이 시작되었고, "
                "2001년 5월에는 S&P500이 이미 고점보다 15% 내려 있었습니다[6]. 그러나 바닥은 "
                "그 뒤로도 1년 반쯤 더 지난 2002년 10월이었습니다[1].",
            ),
        ),
        Section(
            heading_ko="세 번의 큰 하락과 회복까지 걸린 시간",
            kind="fact",
            paragraphs=(
                "아래 숫자는 각 지수의 고점 날 종가와 바닥 날 종가를 비교한 것입니다. 회복은 "
                "바닥 뒤 처음으로 고점 종가 이상으로 마감한 날이고, 기간은 고점부터 셉니다.",
            ),
            bullets=(
                "닷컴 거품 붕괴: S&P500은 2000년 3월 24일부터 2002년 10월 9일까지 약 49% "
                "내렸고, 고점을 되찾은 것은 2007년 5월로 약 7년 2개월이 걸렸습니다[1]. 같은 "
                "기간 나스닥 종합지수는 약 78% 내렸고, 2000년 3월 수준을 되찾은 것은 "
                "2015년이었습니다[2].",
                "2008년 금융위기: S&P500은 2007년 10월 9일부터 2009년 3월 9일까지 약 57% "
                "내렸고[1][4], 고점을 되찾은 것은 2013년 3월로 약 5년 6개월이 걸렸습니다[1].",
                "코인 겨울: 비트코인 달러 가격은 2017년 12월 17일부터 2018년 12월 15일까지 약 "
                "83% 내렸고, 고점을 되찾은 것은 2020년 11월로 약 2년 11개월이 걸렸습니다[3].",
            ),
            callout_ko=(
                "지수 숫자는 배당을 뺀 가격입니다. 배당까지 넣으면 회복은 이보다 조금 짧았을 "
                "수 있습니다."
            ),
        ),
        Section(
            heading_ko="왜 아무도 시점을 맞히지 못하나",
            kind="principle",
            paragraphs=(
                "과거 폭락을 아는 것과 다음 폭락의 날짜를 아는 것은 다른 일이라는 것이 일반 "
                "원칙입니다.",
            ),
            bullets=(
                "거품은 터진 뒤에야 거품이었다고 확인됩니다. 오르는 중에는 어디가 꼭대기인지 "
                "보이지 않습니다[5].",
                "바닥도 지나고 나서야 보입니다. 닷컴 때처럼 이미 많이 내린 뒤에도 한참 더 "
                "내릴 수 있습니다.",
                "하락의 깊이와 회복 기간은 매번 달랐습니다. 3년이 안 걸린 때도, 7년이 넘게 "
                "걸린 때도 있었습니다. 과거 숫자는 미래를 알려 주지 않습니다[7].",
                "이 앱도 과거 자료로 계절, 선거 주기, 붐 과열에 맞춰 '언제 줄이고 언제 다시 "
                "채울지' 정하는 시점 규칙을 시험했습니다. 세 규칙 모두 그냥 계속 들고 있는 "
                "것보다 낫다는 기준을 넘지 못했습니다. 그래서 이 강의는 언제 줄이고 언제 "
                "늘릴지를 말하지 않습니다.",
            ),
            callout_ko=(
                "시점을 맞히려 하기보다, 그런 하락이 왔을 때 견딜 수 있을 만큼만 담는 쪽을 "
                "먼저 정합니다."
            ),
        ),
        Section(
            heading_ko="이 앱에서는",
            kind="app",
            route="/portfolio?tab=swing",
            paragraphs=(
                "'내 돈 자세히'의 흔들림 탭에 있는 '과거 폭락이 지금 내 돈에 오면' 카드는 "
                "닷컴 거품 붕괴, "
                "금융위기, 코로나, 금리 인상, 코인 겨울의 다섯 구간을 지금 내가 가진 돈에 "
                "그대로 적용해 봅니다. 구간마다 바닥에서 내 돈과 줄어드는 돈을 원화로, 지수가 "
                "회복하기까지 걸린 시간을 함께 보여 주고, 견딜 수 있는 하락과 견줘 기준 "
                "안·기준 가까움·기준 넘음·확인 못 함으로 표시합니다. 기준을 따로 고르지 "
                "않았으면 기본 기준(보통)의 값과 견줍니다.",
                "그 구간에 시세가 없는 종목은 비슷한 지수의 움직임으로 대신 계산하고, 그때 "
                "없던 자산은 합계에서 뺍니다. 닷컴 때는 원·달러 환율 기록이 없어 지금 환율로 "
                "고정합니다. 어느 것으로 계산했는지는 카드의 '자세히'와 '알아 둘 점'에 "
                "적힙니다.",
            ),
            callout_ko=(
                "이 카드는 다음 폭락을 맞히는 계산이 아닙니다. 언제 올지는 아무도 모르니, "
                "왔을 때 견딜 수 있는지를 미리 보는 것입니다."
            ),
        ),
    ),
    general_example_ko=(
        "지금 AAA 600만원, BBB 400만원으로 모두 1,000만원이 있고 견딜 수 있는 하락을 20%로 "
        "정했다고 합시다. 어느 과거 구간에서 AAA가 절반으로, BBB가 30% 줄었다면 바닥에서 내 "
        "돈은 300만원과 280만원을 더한 580만원이고, 줄어드는 돈은 420만원(42%)이라 기준을 "
        "넘습니다. 그 구간이 다시 온다는 뜻이 아니라, 왔을 때 버틸 수 있는지를 보는 "
        "숫자입니다."
    ),
    references=(
        Reference(
            title="S&P 500 (^GSPC) Historical Data",
            url="https://finance.yahoo.com/quote/%5EGSPC/history/",
            publisher="Yahoo Finance",
            lang="en",
            note_ko=(
                "2026년 11월 확인. S&P500 지수의 일별 종가 기록입니다. 이 강의의 S&P500 "
                "숫자는 이 앱이 이 출처에서 받아 둔 종가로 다시 계산했습니다. 2000년 3월 "
                "24일 1,527.46에서 2002년 10월 9일 776.76(약 49% 하락), 2007년 5월 30일 "
                "1,530.23으로 회복. 2007년 10월 9일 1,565.15에서 2009년 3월 9일 676.53(약 "
                "57% 하락), 2013년 3월 28일 1,569.19로 회복. 1995년 1월 3일 459.11에서 2000년 "
                "3월 24일까지 약 3.3배. 배당을 뺀 가격 지수입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="NASDAQ Composite (^IXIC) Historical Data",
            url="https://finance.yahoo.com/quote/%5EIXIC/history/",
            publisher="Yahoo Finance",
            lang="en",
            note_ko=(
                "2026년 11월 확인. 나스닥 종합지수의 일별 종가 기록이고, 숫자는 이 앱이 받아 "
                "둔 종가로 다시 계산했습니다. 1995년 1월 3일 743.58에서 2000년 3월 10일 고점 "
                "5,048.62까지 약 6.8배. 2000년 3월 24일 4,963.03에서 2002년 10월 9일 "
                "1,114.11(약 78% 하락). 3월 24일 종가는 2015년 2월 24일에, 3월 10일 고점은 "
                "2015년 4월 23일에 다시 넘었습니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="Bitcoin USD (BTC-USD) Historical Data",
            url="https://finance.yahoo.com/quote/BTC-USD/history/",
            publisher="Yahoo Finance",
            lang="en",
            note_ko=(
                "2026년 11월 확인. 비트코인 달러 가격의 일별 종가 기록이고, 숫자는 이 앱이 "
                "받아 둔 종가로 다시 계산했습니다. 2017년 12월 17일 19,140.80달러에서 2018년 "
                "12월 15일 3,236.76달러(약 83% 하락), 2020년 11월 30일 19,625.84달러로 "
                "회복. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
            title="The Great Recession",
            url="https://www.federalreservehistory.org/essays/great-recession-of-200709",
            publisher="Federal Reserve History (미국 연방준비제도)",
            lang="en",
            note_ko=(
                "2026년 11월 확인. 경기 침체가 2007년 12월부터 2009년 6월까지 이어졌고, "
                "S&P500이 2007년 10월 고점에서 2009년 3월 바닥까지 57% 내렸다고 적는 "
                "글입니다. 영어 자료입니다."
            ),
            accessed="2026-11",
        ),
        Reference(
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
        Reference(
            title="The Stock Market: What a Difference a Year Makes (Economic Letter 2001-17)",
            url=(
                "https://www.frbsf.org/research-and-insights/publications/economic-letter"
                "/2001/06/the-stock-market-what-a-difference-a-year-makes/"
            ),
            publisher="샌프란시스코 연방준비은행",
            lang="en",
            note_ko=(
                "2001년 6월 글. 고점 때 나스닥 종합지수와 S&P500이 1995년 초보다 각각 579%, "
                "233% 올랐고, 2001년 5월 셋째 주 기준으로 고점보다 나스닥은 50% 넘게, "
                "S&P500은 15% 내려 있었다고 적습니다. 영어 자료입니다."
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
            prompt_ko="닷컴 거품이 꺼진 뒤 S&P500이 2000년 3월 고점을 다시 넘기까지 걸린 시간은?",
            choices=(
                "약 3개월",
                "약 1년",
                "약 7년",
            ),
            answer=2,
            why_ko=(
                "S&P500은 2002년 10월에 바닥을 찍고, 2007년 5월에야 2000년 3월 고점 종가를 "
                "다시 넘었습니다[1]. 기술 회사가 많은 나스닥 종합지수는 2015년까지 "
                "걸렸습니다[2]."
            ),
        ),
        Question(
            prompt_ko="과거 폭락 기간을 알면 다음 폭락 시점을 맞힐 수 있다?",
            choices=(
                "그렇다. 폭락은 일정한 간격으로 찾아온다",
                "아니다. 거품과 바닥은 지나고 나서야 확인되고, 깊이와 회복 기간도 매번 달랐다",
                "그렇다. 회복 기간이 늘 같아서 거꾸로 계산할 수 있다",
            ),
            answer=1,
            why_ko=(
                "거품은 터진 뒤에야 거품으로 확인된다고 당시 연방준비제도 의장도 말했습니다[5]. "
                "세 번의 하락도 회복까지 약 3년에서 7년 넘게까지 제각각이었습니다."
            ),
        ),
        Question(
            prompt_ko="이 앱의 '과거 폭락이 지금 내 돈에 오면' 카드가 보여 주는 것은?",
            choices=(
                "다음 폭락이 올 날짜",
                "과거 하락 구간을 지금 내 돈에 그대로 적용했을 때 바닥에서 남는 돈",
                "지금 정리해야 할 종목 목록",
            ),
            answer=1,
            why_ko=(
                "카드는 다섯 과거 구간을 지금 가진 돈에 적용해 원화로 보여 주고 견딜 수 있는 "
                "하락과 견줍니다. 앞으로를 맞히는 계산은 아닙니다."
            ),
        ),
    ),
    takeaway_ko="폭락 시점은 못 맞혀도, 왔을 때 견딜 만큼만 담을 수는 있다.",
)
