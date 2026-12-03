/**
 * The words of "과거 폭락이 지금 내 돈에 오면" (plan M-B, `components/StressCard.tsx`) that are
 * not the server's. The title, the intro, the scenario names, every label and every caveat come
 * from `GET /api/coach/stress` and are shown as given; this file only names the figures and turns
 * dates and day counts into plain words.
 *
 * Not a forecast and not advice: each figure is what a fixed past window would do to the money
 * held today. They are past assumptions, so no gain/loss colour and no arrows (CLAUDE.md), and
 * the same banned-word rule as every text file (`stressPhrases.test.ts`).
 */
import type { CoachStress, StressHolding, StressScenario } from '../api/client'
import { displaySymbol, formatKrw, formatKrwShort, signed } from './format'
import type { StatusCode } from './status'

export const STRESS_TEXT = {
  /** The name before the tolerance number; the term card explains it. */
  tolerance: '견딜 수 있는 하락',
  toleranceDefault: '기본 기준(보통)',
  toleranceMine: '내 기준',
  trough: '바닥에서 내 돈',
  /** The same figure when only part of the money could be counted: it is not all my money. */
  troughPartial: '계산한 돈의 바닥',
  drop: '줄어드는 돈',
  /** Used when the server names no reference series. */
  recovery: '지수가 회복하기까지',
  /** Second line of a partly counted row, before the server's reason labels. */
  leftOutReason: '나머지는 뺐어요',
  details: '자세히',
  biggest: '가장 크게 줄어드는 종목',
  included: '계산에 넣은 종목',
  excluded: '합계에서 뺀 종목',
  leftOut: '합계에서 뺀 돈',
  caveats: '알아 둘 점',
  noFigure: '확인 못 함',
  /** Shown when the server says a series could not be fetched and sends no sentence. */
  fetchError: '일부 과거 시세를 지금 가져오지 못했어요',
  /** The footer link to the lesson on past booms and busts. */
  learnMore: '과거 폭락을 더 알아보기 ›',
  /** The card's title while the first answer is on its way (the server sends the real one). */
  loadingTitle: '과거 폭락이 지금 내 돈에 오면',
  loading: '과거 폭락 계산을 불러오는 중',
} as const

/** The lesson the card's footer links to (backend `app/learn/content/past_booms_and_busts.py`). */
export const STRESS_LESSON_PATH = '/learn/past-booms-and-busts'

/** `2000년 3월` from an ISO date. */
export function monthKo(iso: string): string {
  const [y, m] = iso.split('-')
  return `${Number(y)}년 ${Number(m)}월`
}

/** `2000년 3월 ~ 2002년 10월`: the window from the peak to the trough. */
export const periodKo = (s: Pick<StressScenario, 'start' | 'end'>) => `${monthKo(s.start)} ~ ${monthKo(s.end)}`

/** A count of calendar days in the words people say: `33일`, `약 5개월`, `약 7년 2개월`. */
export function durationKo(days: number): string {
  if (days < 31) return `${Math.max(days, 0)}일`
  const months = Math.round(days / 30.44)
  if (months < 12) return `약 ${months}개월`
  const years = Math.floor(months / 12)
  const rest = months % 12
  return rest ? `약 ${years}년 ${rest}개월` : `약 ${years}년`
}

/** `견딜 수 있는 하락 20% · 기본 기준(보통)`, or `· 내 기준` once one was chosen. */
export const toleranceLine = (d: Pick<CoachStress, 'tolerance_pct' | 'saved'>) =>
  `${STRESS_TEXT.tolerance} ${toleranceRest(d)}`

/** What follows the name (which the card draws as a term button): `20% · 기본 기준(보통)`. */
export function toleranceRest(d: Pick<CoachStress, 'tolerance_pct' | 'saved'>): string {
  const whose = d.saved ? STRESS_TEXT.toleranceMine : STRESS_TEXT.toleranceDefault
  return `${formatPctPlain(d.tolerance_pct)} · ${whose}`
}

const formatPctPlain = (v: number) => `${Number.isInteger(v) ? v : v.toFixed(1)}%`

/** The money left at the trough, or "확인 못 함" when nothing could be included. */
export function troughValue(s: StressScenario): string {
  return s.drop_pct === null ? STRESS_TEXT.noFigure : formatKrw(Math.max(s.value_trough_krw, 0))
}

/** `−1,234,567원 (25%)` in plain ink; a window in which the money grew reads `+N원`. */
export function dropValue(s: StressScenario): string {
  if (s.drop_pct === null) return STRESS_TEXT.noFigure
  const amount = signed(-s.drop_krw, formatKrw)
  return s.drop_krw > 0 ? `${amount} (${Math.round(s.drop_pct)}%)` : amount
}

/** How long the reference index took to close at its peak again, counted from the peak. */
export function recoveryValue(s: StressScenario): string {
  const r = s.recovery
  if (r.status === 'recovered' && r.days_from_peak !== null) return durationKo(r.days_from_peak)
  return r.label_ko
}

/** The sentence under the figures that says which index and which dates the recovery is about. */
export function recoveryDetail(s: StressScenario): string {
  const r = s.recovery
  const index = s.reference_name_ko ?? r.reference
  if (r.status === 'recovered' && r.recovery_date)
    return `${index}: ${monthKo(s.start)}의 고점을 ${monthKo(r.recovery_date)}에 다시 넘었어요.`
  return `${index}: ${r.label_ko}`
}

/**
 * A holding by ticker and, for an ETF the catalog knows, its Korean name without the trailing
 * "(운용사)": `VOO 미국 대형주 500`. A beginner does not know what an ETF ticker holds.
 */
export function holdingName(h: Pick<StressHolding, 'symbol' | 'name_ko'>): string {
  const ticker = displaySymbol(h.symbol)
  const name = h.name_ko ? shortSeriesName(h.name_ko) : ''
  return name ? `${ticker} ${name}` : ticker
}

/**
 * One included holding: `AAA · 실제로 겪은 값` or `BBB · 비슷한 지수로 대신 계산: S&P500(미국 큰 회사
 * 500곳)`. The series name carries its own explanation in brackets, so it follows a colon rather
 * than sitting in a second pair of brackets.
 */
export function includedLine(h: StressHolding): string {
  const source = h.path !== 'own' && h.source_name_ko ? `: ${h.source_name_ko}` : ''
  return `${holdingName(h)} · ${h.path_label_ko}${source}`
}

/** One holding left out: `AAA · 그때는 없던 자산`. */
export const excludedLine = (h: StressHolding) => `${holdingName(h)} · ${h.missing_label_ko ?? h.path_label_ko}`

/** `AAA −1,234원`: the included holding that loses the most won in the window. */
export function biggestLine(s: StressScenario): string | null {
  if (!s.biggest_drop) return null
  const h = s.holdings.find((x) => x.symbol === s.biggest_drop)
  if (!h || h.drop_krw === null) return null
  return `${holdingName(h)} ${signed(-h.drop_krw, formatKrw)}`
}

export const statusOf = (s: StressScenario): StatusCode => s.status

/** True when some of the money held could not be counted in this window. */
export const isPartial = (s: Pick<StressScenario, 'coverage_pct' | 'excluded'>) =>
  s.excluded.length > 0 || (s.coverage_pct !== null && s.coverage_pct < 100)

/** The name of the trough figure: "바닥에서 내 돈", or "계산한 돈의 바닥" when part was left out. */
export const troughLabel = (s: StressScenario) => (isPartial(s) ? STRESS_TEXT.troughPartial : STRESS_TEXT.trough)

/**
 * The two lines a partly counted row shows on the row itself (not only in its fold):
 * `내 돈 중 66%(1,174만원)만 계산했어요` and `나머지는 뺐어요: 그때는 없던 자산`, the reasons being
 * the server's labels. Null when all of the money was counted.
 */
export function partialLines(s: StressScenario): [string, string] | null {
  if (!isPartial(s)) return null
  const pct = s.coverage_pct === null ? 0 : Math.floor(s.coverage_pct)
  const counted = `내 돈 중 ${pct}%(${formatKrwShort(Math.max(s.value_now_krw, 0))})만 계산했어요`
  const reasons = [...new Set(s.excluded.map((h) => h.missing_label_ko ?? h.path_label_ko))]
  return [counted, `${STRESS_TEXT.leftOutReason}: ${reasons.join(' · ')}`]
}

/** The series name without its explanation in brackets: `S&P500(미국 큰 회사 500곳)` → `S&P500`. */
export const shortSeriesName = (name: string) => name.replace(/\s*\(.*\)\s*$/, '').trim()

// How the last digit of a name is read, for the subject particle: 0 공/영, 1 일, 3 삼, 6 육,
// 7 칠, 8 팔 end in a consonant; 2 이, 4 사, 5 오, 9 구 do not.
const DIGIT_HAS_FINAL = [true, true, false, true, false, false, true, true, true, false]

/** `이` after a final consonant, `가` otherwise (Hangul and digits; anything else gets `이`). */
export function subjectParticle(word: string): '이' | '가' {
  const last = word.trim().slice(-1)
  if (/\d/.test(last)) return DIGIT_HAS_FINAL[Number(last)] ? '이' : '가'
  const code = last.charCodeAt(0) - 0xac00
  if (code >= 0 && code < 11172) return code % 28 === 0 ? '가' : '이'
  return '이'
}

/** `S&P500이 회복하기까지`, `비트코인이 회복하기까지`: the series whose recovery is counted. */
export function recoveryLabel(s: Pick<StressScenario, 'reference_name_ko'>): string {
  if (!s.reference_name_ko) return STRESS_TEXT.recovery
  const name = shortSeriesName(s.reference_name_ko)
  return name ? `${name}${subjectParticle(name)} 회복하기까지` : STRESS_TEXT.recovery
}
