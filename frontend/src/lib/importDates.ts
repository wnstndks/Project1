/**
 * "대략 언제 샀어요?" on the import review table (plan L §1): a screenshot has no buy date, and a
 * beginner rarely remembers one. A rough pick gives the S&P500 comparison and the value history
 * a start, instead of every holding bought "today".
 *
 * Only the day count lives here (checked against live prices by the data engineer: −15 can fall
 * in the previous month, hence "최근 한 달쯤"). The server moves a stock to the last US trading
 * day on or before the picked date and marks the trades "매수일 추정" (`date_estimated`), so an
 * estimate is never mistaken for a ledger fact.
 */
import { isoDate } from './format'

export type DateEstimate = 'month' | 'quarter' | 'half' | 'year' | 'unknown'

export const DATE_ESTIMATES: readonly { value: DateEstimate; label: string; daysAgo: number }[] = [
  { value: 'month', label: '최근 한 달쯤', daysAgo: 15 },
  { value: 'quarter', label: '3개월쯤', daysAgo: 91 },
  { value: 'half', label: '6개월쯤', daysAgo: 182 },
  { value: 'year', label: '1년 넘게', daysAgo: 365 },
  { value: 'unknown', label: '모름(오늘)', daysAgo: 0 },
]

/** The date a pick stands for, `daysAgo` local days before `today`, as YYYY-MM-DD. */
export function estimatedDate(estimate: DateEstimate, today: Date = new Date()): string {
  const days = DATE_ESTIMATES.find((e) => e.value === estimate)?.daysAgo ?? 0
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - days)
  return isoDate(d)
}

/** True when the pick is a guess to be marked as one (anything but "모름(오늘)"). */
export const isEstimate = (estimate: DateEstimate | null): boolean => estimate !== null && estimate !== 'unknown'

/** The notes the import writes on its trades (`services/transactions.py`), the estimated one included. */
export const IMPORT_NOTES: readonly string[] = ['스크린샷 가져오기', '스크린샷 가져오기 · 매수일 추정']

export const IMPORT_DATE_TEXT = {
  question: '대략 언제 샀어요?',
  hint: '고른 때를 매수일로 기록하고 "매수일 추정"이라고 적어 둬요. 미국 주식은 그날이 휴장일이면 바로 앞 거래일로 기록돼요.',
  exact: '정확한 날짜를 알면',
  exactHint: '날짜를 직접 고르면 추정 표시 없이 그 날짜로 기록해요.',
} as const

/** The two groups a batch is asked about: a stock and a coin are rarely bought on the same day. */
export type DateGroup = 'stock' | 'crypto'
export const DATE_GROUP_ORDER: readonly DateGroup[] = ['stock', 'crypto']
const GROUP_NAME: Record<DateGroup, string> = { stock: '주식', crypto: '코인' }

/** The question for a group: one batch kind asks plainly, a mixed batch names each group. */
export function dateQuestion(group: DateGroup, mixed: boolean): string {
  return mixed ? `${GROUP_NAME[group]}은 ${IMPORT_DATE_TEXT.question}` : IMPORT_DATE_TEXT.question
}

/**
 * Why "기록하기" is off while a group has no date (there is no default: "모름(오늘)" is a choice
 * like the others). Undefined once every group has one.
 */
export function datePickReason(missing: readonly DateGroup[], mixed: boolean): string | undefined {
  if (missing.length === 0) return undefined
  if (!mixed) return '언제 샀는지 고르면 기록할 수 있어요. 모르면 "모름(오늘)"을 고르세요.'
  const who = missing.length > 1 ? `${missing.map((g) => GROUP_NAME[g]).join('과 ')} 각각` : `${GROUP_NAME[missing[0]]}은`
  return `${who} 언제 샀는지 고르면 기록할 수 있어요. 모르면 "모름(오늘)"을 고르세요.`
}
