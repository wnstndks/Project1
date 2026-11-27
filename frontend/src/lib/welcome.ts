/**
 * Every word of "내 투자 한눈에" (`/welcome`), the page an import lands on (plan L §1), and of the
 * "S&P500 비교" line it shares with the home hero. Single source: `welcomePhrases.test.ts` scans
 * all of it with the app's banned and grading words.
 *
 * Written for someone who bought US stocks or coins in an app without knowing what an ETF or the
 * S&P500 is: plain sentences, every figure with its name, the words that need explaining marked
 * as terms (`components/Term.tsx`). Past figures say they are past; nothing says what to do.
 */
import { IMPORT_NOTES } from './importDates'
import type { TermSegment } from './terms'

export const WELCOME_PATH = '/welcome'

export const WELCOME_TEXT = {
  title: '내 투자 한눈에',
  // No count: the ETF card shows only when one is held.
  intro: '넣은 종목으로 지금 내 투자를 한눈에 정리했어요.',
  // ① the total
  totalTitle: '내 투자 총액',
  holdingsCount: (n: number) => `${n}종목`,
  totalPnl: '지금까지 손익',
  // ② the largest holding
  topTitle: '가장 큰 종목',
  /** Before and after the term "비중", around the figure: `AAA의 비중이 전체의 42%예요`. */
  topLine: (name: string, pct: string) => ({ before: `${name}의 `, after: `이 전체의 ${pct}예요.` }),
  concentration:
    '한 곳에 몰림: 한 종목이 차지하는 몫이 크면, 그 종목 하나가 흔들릴 때 내 돈 전체가 함께 크게 흔들려요.',
  // ③ the same money in the S&P500
  spTitle: 'S&P500과 견줘 보기',
  noDates: '언제 샀는지 고르면 비교돼요. 가져오기에서 "대략 언제 샀어요?"를 골라 보세요.',
  noDatesLink: '가져오기로 가기',
  /** How the line is computed, with "ETF" as a term: `S&P500을 따라가는 ETF인 SPY를 …`. */
  spNote: [
    'S&P500을 따라가는 ',
    { term: 'etf' },
    '인 SPY를 내가 산 날에 같은 금액만큼 샀다고 계산했어요. 수수료·세금은 빼고, 과거는 미래를 보장하지 않습니다.',
  ] as readonly TermSegment[],
  // ④ my ETFs, only when one is held (the server's kinds)
  etfTitle: '내가 가진 ETF',
  /** What an ETF is, with the word as a term. */
  etfWhat: [
    { term: 'etf' },
    '는 여러 종목을 한 바구니에 담아 주식처럼 사고파는 상품이에요. 하나를 사면 그 안의 여러 종목을 조금씩 함께 갖게 돼요.',
  ] as readonly TermSegment[],
  // empty and footer
  empty: '아직 넣은 종목이 없어요. 사진 한 장이나 직접 입력으로 시작할 수 있어요.',
  emptyLink: '종목 넣으러 가기',
  home: '홈으로',
  footer: '기록을 정리해 보여 주는 화면이며 투자 조언이 아닙니다.',
} as const

/**
 * "같은 돈을 S&P500에 넣었다면 지금 ○원", in three pieces so the middle one can be the term
 * button: `before` · the term "S&P500" · `after` with the amount already formatted.
 */
export function sameMoneyParts(amount: string): { before: string; after: string } {
  return { before: '같은 돈을 ', after: `에 넣었다면 지금 ${amount}` }
}

/**
 * `11월 26일 종가 기준 · 내 투자 총액은 위 카드의 금액이에요`: the S&P500 figure's date. My own
 * total is said once, on the total card (one source, `/api/portfolio/summary`); the S&P card does
 * not print a second "내 투자" figure that differs from it by the day's move (persona review).
 */
export const asOfLine = (date: string) => `${date} 종가 기준 · 내 투자 총액은 위 카드의 금액이에요`

/** "N개월 전" from a day count, in the words of the import's chips. */
function agoWords(days: number): string {
  if (days < 45) return '대략 한 달 전'
  if (days < 330) return `대략 ${Math.round(days / 30.4)}개월 전`
  return `대략 ${Math.max(1, Math.round(days / 365))}년 전`
}

/**
 * When the comparison starts from a buy date the user only picked roughly (the import's
 * "대략 언제 샀어요?", trades noted `매수일 추정`), the S&P500 card says so:
 * `고른 날짜(대략 3개월 전, 8월 27일)에 같은 돈을 넣었다고 가정했어요.` Up to two distinct dates
 * (a stock group and a coin group). Undefined when no trade's date is an estimate.
 */
export function estimatedDateNote(
  trades: readonly { trade_date: string; note?: string | null }[] | undefined,
  formatDay: (iso: string) => string,
  today: Date = new Date(),
): string | undefined {
  const dates = [...new Set((trades ?? []).filter((t) => t.note === ESTIMATED_NOTE).map((t) => t.trade_date))].sort()
  if (dates.length === 0) return undefined
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  const parts = dates.slice(0, 2).map((iso) => {
    const [y, m, d] = iso.split('-').map(Number)
    const days = Math.round((start.getTime() - new Date(y, m - 1, d).getTime()) / 86_400_000)
    return `${agoWords(days)}, ${formatDay(iso)}`
  })
  return `고른 날짜(${parts.join(' · ')})에 같은 돈을 넣었다고 가정했어요.`
}

/** The note the import writes on a trade whose date was picked roughly (`IMPORT_NOTES[1]`). */
const ESTIMATED_NOTE = IMPORT_NOTES[1]
