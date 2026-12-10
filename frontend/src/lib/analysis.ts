/**
 * Every word of "내 돈 자세히" (`/portfolio`, plan N step 3): the one place the app takes my money
 * apart, in four small tabs (성과 · 구성 · 흔들림 · 앞으로). Single source: `analysisPhrases.test.ts`
 * scans all of it with the app's banned and grading words.
 *
 * "숫자 하나는 한 곳에" (plan N): the total, the money put in and the P&L so far are the home hero's;
 * this page names them only in words ("홈의 '지금까지 손익'"). Past figures (the one-year swing,
 * the swing shares, the past crashes) say they are past and get no gain/loss colour or arrow.
 * Written for someone starting out: no 봉, %p, 창 or 상한; the words that need explaining are terms.
 */
import { formatKrwShort } from './format'
import type { CoachRiskWindow } from '../api/client'

export const ANALYSIS_TABS = ['performance', 'composition', 'swing', 'future'] as const
export type AnalysisTab = (typeof ANALYSIS_TABS)[number]

/** The query parameter that keeps the chosen tab in the address (`/portfolio?tab=swing`). */
export const ANALYSIS_TAB_PARAM = 'tab'
/** The tab of a bare `/portfolio`: the address of the default tab has no parameter. */
export const DEFAULT_ANALYSIS_TAB: AnalysisTab = 'performance'

/** The four tabs in order, in plain words. Mutable because `SegmentedControl` takes that. */
export const ANALYSIS_TAB_OPTIONS: { value: AnalysisTab; label: string }[] = [
  { value: 'performance', label: '성과' },
  { value: 'composition', label: '구성' },
  { value: 'swing', label: '흔들림' },
  { value: 'future', label: '앞으로' },
]

/** The tab an address names; anything unknown (or nothing) is the default tab. */
export function analysisTabOf(value: string | null | undefined): AnalysisTab {
  return (ANALYSIS_TABS as readonly string[]).includes(value ?? '') ? (value as AnalysisTab) : DEFAULT_ANALYSIS_TAB
}

/** The address of a tab: `/portfolio` for the default one, `/portfolio?tab=…` for the others. */
export function analysisPath(tab: AnalysisTab): string {
  return tab === DEFAULT_ANALYSIS_TAB ? '/portfolio' : `/portfolio?${ANALYSIS_TAB_PARAM}=${tab}`
}

export const ANALYSIS_TEXT = {
  title: '내 돈 자세히',
  intro: '홈에서 본 내 돈을 성과·구성·흔들림·앞으로로 나눠 자세히 봐요.',
  tabsLabel: '볼 내용',
  loading: '불러오는 중',
  // 성과
  breakdown: '손익 구성',
  /**
   * The card's first line (ISSUE-099): how home's "지금까지" is made, as a formula of names only
   * (no figure repeated). The server's `total_pnl(_krw)` is exactly unrealized + realized +
   * dividends (`services/portfolio.summary`).
   */
  formula: '지금까지 손익 = 평가손익 + 실현손익 + 배당',
  unrealized: '평가손익',
  realized: '실현손익',
  dividends: '배당 (세후)',
  fx: '환차손익',
  /**
   * Under "환차손익": it is a part of 평가손익, not a fourth part (`fx_pnl_krw` = the won unrealized
   * P&L of the dollar holdings − their dollar unrealized P&L × today's rate, `_fx_pnl_krw`).
   */
  fxWithin: '평가손익 안의 환율 몫',
  // 구성
  weights: '종목 비중',
  concentrationTitle: '한 곳에 몰림',
  allocation: '자산군 비중',
  usd: '달러 비중',
  usdLoading: '달러 비중을 계산하는 중이에요.',
  usdFailed: '달러 비중을 지금 불러오지 못했어요.',
  etf: '내가 가진 ETF',
  kimchi: '김치 프리미엄',
  // 흔들림
  swing: '1년 흔들림',
  swingTerm: '흔들림',
  swingLabel: '1년에 보통 이만큼 오르내렸어요',
  swingFailed: '흔들림을 지금 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.',
  stressFailed: '과거 폭락 계산을 지금 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.',
  pastOnly: '과거는 미래를 보장하지 않아요.',
  // 앞으로
  forecast: '앞으로의 예상 자산',
  projectionTitle: '더 먼 미래',
  projectionLead: '몇 년 뒤의 내 돈을 가정을 넣어 그려 보려면',
  projectionLink: '장기 시뮬레이션',
  // empty states
  empty: '아직 거래 내역이 없어요.',
  emptyLink: '홈에서 시작하기',
  noHoldings: '지금 가진 종목이 없어서 이 탭에 보여 줄 것이 없어요.',
  noHoldingsLink: '종목 넣으러 가기',
} as const

// --- 성과 -----------------------------------------------------------------------------------------

/**
 * The note under the P&L breakdown, by what applies. The total P&L is the home hero's figure, so it
 * is named in the card's formula line (`ANALYSIS_TEXT.formula`) in words only, never repeated as a
 * number. Empty when nothing applies.
 */
export function breakdownNote(opts: { otherPnl: boolean; krw: boolean; stock: boolean }): string {
  const parts: string[] = []
  if (opts.otherPnl) parts.push('수익률은 지금 가진 종목의 평가손익 기준이라, 실현손익과 배당은 금액에만 들어 있어요.')
  if (opts.krw) {
    parts.push('원화로 볼 때 투자원금은 산 날의 환율로 계산해서, 그 뒤 환율이 움직인 몫(환차손익)이 평가손익 안에 들어 있어요.')
  }
  if (opts.stock) parts.push('미국 주식은 한국 시간 밤에 거래되어, 낮에는 전날 종가가 가장 최근 시세예요.')
  return parts.join(' ')
}

/**
 * What each line of "같은 날 같은 돈을 넣었다면" is (ISSUE-100: ARKK, BRK-B, QQQ had no word for a
 * beginner). The ETF lines are the catalog's own (`backend/app/data/etf_catalog.py` `one_line_ko`),
 * the other two the server's names (`services/benchmarks.BENCHMARK_NAMES`) in a sentence.
 */
export const BENCHMARK_EXPLAIN_TITLE = '비교하는 것들'
export const BENCHMARK_EXPLAIN_KO: Record<string, string> = {
  ARKK: '운용역이 혁신 기술 회사를 직접 골라 담는 ETF (캐시 우드)',
  'BRK-B': '워런 버핏이 이끄는 회사, 버크셔 해서웨이의 주식',
  SPY: '미국 대형주 500개를 한 번에 담은 ETF (S&P500)',
  QQQ: '나스닥에 상장된 큰 회사 100개를 담은 ETF',
  'BTC-USD': '가장 큰 코인, 비트코인',
}

// --- 구성 -----------------------------------------------------------------------------------------

/** `보유 3종목 · 가진 종목의 지금 가치에서 각 종목이 차지하는 몫이에요` over the weight bars. */
export const weightsIntro = (count: number) => `보유 ${count}종목 · 가진 종목의 지금 가치에서 각 종목이 차지하는 몫이에요.`

/**
 * Before and after the term "비중", naming the biggest holding without its figure: the figure is
 * the top bar's, right above (plan N: one number, one place; ISSUE-104 counted it twice here).
 * `가장 큰 종목은 맨 위의 AAA예요. 막대 옆 숫자가 비중이에요.`
 */
export const topLine = (name: string) => ({ before: `가장 큰 종목은 맨 위의 ${name}예요. 막대 옆 숫자가 `, after: '이에요.' })

/** The name a weight is marked with for the screen check: its rank, never the ticker (`비중 1위`). */
export const weightFigure = (rank: number) => `비중 ${rank}위`

/** What a big share means, then the word "분산" as a term (`before` · 분산 · `after`). */
export const CONCENTRATION_TEXT = {
  before:
    '한 종목이 차지하는 몫이 크면, 그 종목 하나가 흔들릴 때 내 돈 전체가 함께 크게 흔들려요. 서로 다르게 움직이는 여러 곳에 나눠 담는 것을 ',
  term: '분산',
  after: '이라고 해요.',
} as const

/** The fold under the first weight rows. */
export const weightsRest = (n: number) => `나머지 ${n}종목 보기`

/** Coins tend to move together: said beside the asset mix, without repeating its figure. */
export const coinsTogether = (n: number) => `코인 ${n}종은 함께 움직이는 편이라 사실상 한 덩어리로 보는 게 좋아요.`

/**
 * What the dollar share is a share of: what the holdings are worth now (not the money put in), or, once a cash balance was written
 * down, everything including that cash (the server's `exposure.usd_pct`, not recomputed here).
 */
export function usdNote(cashKnown: boolean): string {
  const base = cashKnown ? '적어 둔 현금까지 넣은 전체' : '가진 종목의 지금 가치'
  return `${base} 가운데 미국 주식·달러 코인처럼 달러로 산 자산의 몫이에요. 환율이 오르내리면 원화로 본 금액도 함께 움직여요.`
}

/** What an ETF is, after the word itself drawn as a term (ETF · `after`). */
export const ETF_TEXT = {
  after: '는 여러 종목을 한 바구니에 담아 주식처럼 사고파는 상품이에요. 하나를 사면 그 안의 여러 종목을 조금씩 함께 갖게 돼요.',
} as const

// --- 흔들림 ---------------------------------------------------------------------------------------

/**
 * The one-year swing of today's mix in won (`swing_1sigma_krw` of the server's one-year window):
 * the figure, and the line under it with the window and that the past says nothing of the future.
 * Without a usable window, why (the server's reason) and no figure.
 */
export function swingFigure(w: CoachRiskWindow | undefined): { usable: true; value: string; sub: string } | { usable: false; sub: string } {
  if (!w) return { usable: false, sub: '지난 1년 자료가 없어 흔들림을 계산하지 못했어요.' }
  if (!w.usable) return { usable: false, sub: `흔들림을 계산하지 못했어요${w.reason ? `: ${w.reason}` : '.'}` }
  return {
    usable: true,
    value: `±${formatKrwShort(w.swing_1sigma_krw)}`,
    sub: `지금 구성으로 지난 1년을 지났다면, 10번 중 7번은 이 폭 안에서 오르내렸어요. ${ANALYSIS_TEXT.pastOnly}`,
  }
}
