/**
 * Wording and form helpers for the portfolio coach (DECISIONS.md D-033).
 *
 * The coach checks the portfolio against the policy the user wrote down. It is not a forecast,
 * not a stock pick and not advice, and the words here never say "추천", "사세요", "파세요",
 * "오를" or "예상 수익". Nothing here computes a diagnosis: every figure comes from `/api/coach/*`
 * as it is, and this module only turns it into sentences, the policy form into the request body
 * and the API's policy into form text. Every number is sent as the string the user typed so the
 * backend parses exact decimals; the backend's 422 is the authority on ranges.
 */
import type {
  CoachDiagnosis,
  CoachOrder,
  CoachPolicy,
  CoachPolicyFields,
  CoachPolicyInput,
  CoachRiskWindow,
} from '../api/client'
import { formatKrw, formatKrwShort, formatQty, signed } from './format'
import { HOLDINGS_WITHOUT_CASH_KO } from './rules'

/**
 * The small print of "이번 달 돌아보기" (the coach page's before; plan N). "투자 조언이 아닙니다" is
 * the app frame's footer, once per screen (`NAV_TEXT.footer`), so it is not repeated (ISSUE-077).
 */
export const COACH_FOOTER_KO = '금액은 수수료·세금을 빼고 계산했어요.'

/**
 * A server disclaimer ("투자 조언이 아닙니다. 수수료·세금 미포함.") without its "not advice"
 * sentence, which the frame footer already says once per screen (ISSUE-077). The rest (fees and
 * taxes left out, past ≠ future) stays; empty when nothing else is left.
 */
export function withoutAdviceLine(text: string | null | undefined): string {
  return (text ?? '')
    .replace(/(이 화면은\s*)?투자 조언이 아닙니다\.?/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

export const CASH_NOTE_KO = '현금은 이 앱이 알 수 없어 직접 적습니다. 비우면 현금 없이 점검합니다.'

export const DEFAULTS_NOTE_KO = '아직 기준을 고르지 않아 기본 기준(보통)의 값을 보여 드려요. 저장하면 이 값이 내 기준이 돼요.'

/** Days after which a hand-entered cash balance counts as old (the backend's CASH_STALE_DAYS). */
export const CASH_STALE_DAYS = 30

export const CASH_STALE_NOTE_KO = `현금 기준일이 ${CASH_STALE_DAYS}일 넘게 지났습니다. 잔고를 다시 적어 주세요.`

export const EMPTY_NOTE_KO = '보유 종목이 없어 점검할 것이 없어요.'

// --- form ----------------------------------------------------------------------------------------

/** Won amounts are typed in 만원 (10,000 won) units; everything else as the backend's percent. */
export const POLICY_MANWON_KEYS = ['goal_manwon', 'monthly_manwon'] as const
export const POLICY_PCT_KEYS = [
  'drawdown_tolerance_pct',
  'max_position_weight_pct',
  'max_crypto_weight_pct',
  'max_total_risk_pct',
  'rebalance_band_pt',
] as const
export const TARGET_KEYS = ['target_stock_pct', 'target_crypto_pct', 'target_cash_pct'] as const

export type PolicyManwonKey = (typeof POLICY_MANWON_KEYS)[number]
export type PolicyPctKey = (typeof POLICY_PCT_KEYS)[number]
export type TargetKey = (typeof TARGET_KEYS)[number]
export type PolicyFormKey = PolicyManwonKey | PolicyPctKey | TargetKey | 'goal_date'

/** Every value is a string while editing, so what the user typed is sent as typed. */
export type PolicyForm = Record<PolicyFormKey, string>
export type CashForm = { krw: string; usd: string; as_of: string }
export type CoachForm = { policy: PolicyForm; cash: CashForm }

export const POLICY_LABELS_KO: Record<PolicyFormKey, string> = {
  goal_manwon: '목표 금액 (만원)',
  goal_date: '목표일',
  monthly_manwon: '월 적립 (만원)',
  drawdown_tolerance_pct: '견딜 수 있는 하락 (%)',
  max_position_weight_pct: '한 종목 최대 비중 (%)',
  max_crypto_weight_pct: '코인 전체 최대 비중 (%)',
  // The server's name for this limit everywhere (before-buy check, habits): one name, one meaning.
  // Its share is of the holdings alone, never of the written-down cash (ISSUE-125).
  max_total_risk_pct: `손절선 손실 한도 (${HOLDINGS_WITHOUT_CASH_KO}의 %)`,
  // A gap between two weights, worded without "%포인트" (ISSUE-100): 목표 20%면 15~25%는 그대로.
  rebalance_band_pt: '목표와 벌어져도 그대로 둘 정도 (5면 목표 20%일 때 15~25%)',
  target_stock_pct: '주식 목표 비중 (%)',
  target_crypto_pct: '코인 목표 비중 (%)',
  target_cash_pct: '현금 목표 비중 (%)',
}

/**
 * Under the cash target field (ISSUE-109): 0 is "no cash target", not "hold no cash". The written-
 * down cash stays as it is and stocks and coins are matched inside the invested money.
 */
export const CASH_TARGET_HINT_KO =
  '0이면 현금 목표를 정하지 않은 거예요. 적어 둔 현금은 그대로 두고, 주식·코인은 가진 종목 안에서 맞춰요.'

export const CASH_LABELS_KO: Record<keyof CashForm, string> = {
  krw: '원화 현금 (원)',
  usd: '달러 현금 ($)',
  as_of: '현금 기준일',
}

const str = (v: number | null | undefined) => (v === null || v === undefined ? '' : String(v))

/**
 * A field label without its unit, for sentences: `목표 금액 (만원)` → `목표 금액`. The form's own
 * refusals then read like the server's (`목표 금액에는 0 이상의 숫자를 적어 주세요`, ISSUE-096).
 */
export const plainLabel = (label: string) => label.replace(/\s*\([^)]*\)\s*$/, '')

/** The form's refusals, in the server's shape (`api/validation.py`, the engine's `INPUT_*_KO`). */
export const FORM_MISSING_KO = (label: string) => `${plainLabel(label)} 칸을 채워 주세요`
export const FORM_NOT_NUMBER_KO = (label: string) => `${plainLabel(label)}에는 숫자를 적어 주세요`
export const FORM_AT_LEAST_ZERO_KO = (label: string) => `${plainLabel(label)}에는 0 이상의 숫자를 적어 주세요`
export const FORM_MANWON_DIGITS_KO = (label: string) =>
  `${plainLabel(label)}에는 소수점 아래 넷째 자리(1원 단위)까지만 적어 주세요`
export const FORM_CLASS_SUM_KO = (total: string) =>
  `주식·코인·현금 목표 비중의 합이 지금 ${total}%예요. 합이 100이 되게 적어 주세요`

/** Won → 만원 as form text (`12_345_000` → `1234.5`). */
export function krwToManwon(v: number | null | undefined): string {
  if (v === null || v === undefined) return ''
  return String(v / 10_000)
}

/**
 * 만원 text → won as an exact decimal string, by moving the point four places (`1234.5` →
 * `12345000`). No floating point: the backend gets the digits the user typed.
 */
export function manwonToKrw(label: string, text: string): string {
  const t = text.trim().replace(/,/g, '')
  const m = /^(\d+)(?:\.(\d+))?$/.exec(t)
  if (!m) throw new Error(FORM_AT_LEAST_ZERO_KO(label))
  const frac = m[2] ?? ''
  if (frac.length > 4) throw new Error(FORM_MANWON_DIGITS_KO(label))
  const digits = (m[1] + frac.padEnd(4, '0')).replace(/^0+(?=\d)/, '')
  return digits
}

function fieldsToForm(p: CoachPolicyFields): PolicyForm {
  return {
    goal_manwon: krwToManwon(p.goal_krw),
    goal_date: p.goal_date ?? '',
    monthly_manwon: krwToManwon(p.monthly_contribution_krw),
    drawdown_tolerance_pct: str(p.drawdown_tolerance_pct),
    max_position_weight_pct: str(p.max_position_weight_pct),
    max_crypto_weight_pct: str(p.max_crypto_weight_pct),
    max_total_risk_pct: str(p.max_total_risk_pct),
    rebalance_band_pt: str(p.rebalance_band_pt),
    target_stock_pct: str(p.target_stock_pct),
    target_crypto_pct: str(p.target_crypto_pct),
    target_cash_pct: str(p.target_cash_pct),
  }
}

function cashToForm(c: CoachPolicy['cash']): CashForm {
  if (!c) return { krw: '', usd: '', as_of: '' }
  return { krw: str(c.krw), usd: str(c.usd), as_of: c.as_of }
}

/** The stored policy (or the defaults while none is stored) and cash record as form text. */
export function policyToForm(p: CoachPolicy): CoachForm {
  return { policy: fieldsToForm(p.policy), cash: cashToForm(p.cash) }
}

/** The settings defaults as form text; the cash record is the user's data and stays. */
export function defaultsToForm(p: CoachPolicy): CoachForm {
  return { policy: fieldsToForm(p.defaults), cash: cashToForm(p.cash) }
}

const NUMBER = /^-?\d+(\.\d+)?$/

function requiredNumber(label: string, v: string): string {
  const t = v.trim().replace(/,/g, '')
  if (!t) throw new Error(FORM_MISSING_KO(label))
  if (!NUMBER.test(t)) throw new Error(FORM_NOT_NUMBER_KO(label))
  return t
}

/** Sum of the three asset-class targets, or null while one of them is not a number. */
export function targetSum(p: PolicyForm): number | null {
  let sum = 0
  for (const key of TARGET_KEYS) {
    const t = p[key].trim()
    if (!NUMBER.test(t)) return null
    sum += Number(t)
  }
  return sum
}

const pctText = (v: number) => String(Math.round(v * 1e6) / 1e6)

/**
 * The request body. Amounts in 만원 become exact won strings, percentages stay the typed text.
 * Checked here with a Korean message: emptiness, number shape and the asset-class sum (the
 * backend repeats the sum check and owns the ranges). Cash is sent only when something was
 * typed; blank amounts count as 0 and the date is required with them. All blank sends null,
 * which clears the stored record.
 */
export function formToPolicyPayload(f: CoachForm): CoachPolicyInput {
  const p = f.policy
  const goal = p.goal_manwon.trim()
  const goalDate = p.goal_date.trim()
  const policy: CoachPolicyInput['policy'] = {
    goal_krw: goal ? manwonToKrw(POLICY_LABELS_KO.goal_manwon, goal) : null,
    goal_date: goalDate || null,
    monthly_contribution_krw: manwonToKrw(
      POLICY_LABELS_KO.monthly_manwon,
      requiredNumber(POLICY_LABELS_KO.monthly_manwon, p.monthly_manwon || '0'),
    ),
    drawdown_tolerance_pct: requiredNumber(POLICY_LABELS_KO.drawdown_tolerance_pct, p.drawdown_tolerance_pct),
    max_position_weight_pct: requiredNumber(POLICY_LABELS_KO.max_position_weight_pct, p.max_position_weight_pct),
    max_crypto_weight_pct: requiredNumber(POLICY_LABELS_KO.max_crypto_weight_pct, p.max_crypto_weight_pct),
    max_total_risk_pct: requiredNumber(POLICY_LABELS_KO.max_total_risk_pct, p.max_total_risk_pct),
    rebalance_band_pt: requiredNumber(POLICY_LABELS_KO.rebalance_band_pt, p.rebalance_band_pt),
    target_stock_pct: requiredNumber(POLICY_LABELS_KO.target_stock_pct, p.target_stock_pct),
    target_crypto_pct: requiredNumber(POLICY_LABELS_KO.target_crypto_pct, p.target_crypto_pct),
    target_cash_pct: requiredNumber(POLICY_LABELS_KO.target_cash_pct, p.target_cash_pct),
  }
  const sum = targetSum(p)
  if (sum === null || Math.abs(sum - 100) > 1e-6) {
    throw new Error(FORM_CLASS_SUM_KO(pctText(sum ?? 0)))
  }
  return { policy, cash: cashPayload(f.cash) }
}

function cashPayload(c: CashForm): CoachPolicyInput['cash'] {
  const krw = c.krw.trim()
  const usd = c.usd.trim()
  const asOf = c.as_of.trim()
  if (!krw && !usd && !asOf) return null
  if (!asOf) throw new Error(FORM_MISSING_KO(CASH_LABELS_KO.as_of))
  return {
    krw: krw ? requiredNumber(CASH_LABELS_KO.krw, krw) : '0',
    usd: usd ? requiredNumber(CASH_LABELS_KO.usd, usd) : '0',
    as_of: asOf,
  }
}

// --- status chips ------------------------------------------------------------------------------------

/** Kill switch chip. Text always carries the state; the tone only underlines it. */
export function killSwitchChip(tripped: boolean): { label: string; className: string } {
  return tripped
    ? { label: '킬스위치 켜짐', className: 'bg-warn-soft text-warn' }
    : { label: '킬스위치 꺼짐', className: 'bg-fill text-ink-2' }
}

/**
 * Real-trading chip, in a beginner's words (ISSUE-100: no "실매매·모의투자"). Read-only everywhere:
 * only the server's setting changes it, and no screen turns it on.
 */
export function liveTradingChip(on: boolean): { label: string; description: string; className: string } {
  return on
    ? {
        label: '실제 주문 켜짐',
        description: '이 PC의 설정으로 주문이 실제로 나갈 수 있는 상태예요. 여기서는 바꿀 수 없어요.',
        className: 'bg-warn-soft text-warn',
      }
    : {
        label: '실제 주문 꺼짐',
        description: '이 앱은 주문을 내지 않아요. 여기서는 켤 수 없어요.',
        className: 'bg-fill text-ink-2',
      }
}

export const KILL_SWITCH_RESET_CONFIRM_KO = "해제하면 모의투자 신호와 '더 살지 볼 때' 표시가 다시 나옵니다. 정말 해제할까요?"

// --- diagnosis wording ------------------------------------------------------------------------------
// Past-window figures (volatility, drawdown, correlation, beta) never get a gain/loss colour or
// an arrow: they describe what the current mix did, not what it will do.

export function windowLabel(name: string): string {
  if (name === '1y') return '1년'
  if (name === '3y') return '3년'
  return name
}

export function riskWindow(d: Pick<CoachDiagnosis, 'risk'>, name: string): CoachRiskWindow | undefined {
  return d.risk.windows.find((w) => w.name === name)
}

// The diagnosis tiles, the checklists and the violation list of the coach page are gone (plan N):
// the swing is on "내 돈 자세히 › 흔들림" (`lib/analysis.ts`), what to check is on home, and the
// 3-year fall sits beside "견딜 수 있는 하락" on "내 기준" (`lib/standard.ts`).

// --- rebalancing and the month review ----------------------------------------------------------------

const qtyUnit = (symbol: string) => (symbol.endsWith('-USD') ? '개' : '주')

/** Reasons whose label is half a sentence ("현금은 목표 비중만큼 남겨 두고"); the others are names. */
const CLAUSE_REASONS = new Set(['cash_kept', 'cash_target'])

/** Why an amount is cut or blocked: the server's labels, the half sentences finished. */
export function orderReasons(o: Pick<CoachOrder, 'reasons' | 'labels'>): string {
  return o.labels.map((label, i) => (CLAUSE_REASONS.has(o.reasons[i]) ? `${label} 계산했어요` : label)).join(', ')
}

/** `줄이기 120만원 · 약 3주`, `늘리기 …`, or why it is blocked. Never "사세요/파세요". */
export function rebalanceActionPhrase(o: CoachOrder): string {
  const verb = o.side === 'sell' ? '줄이기' : '늘리기'
  if (o.status === 'rejected') return `${verb} 막힘 (${orderReasons(o) || o.reasons.join(', ') || '사유 없음'})`
  const qty = o.approx_qty === null ? '' : ` · 약 ${formatQty(o.approx_qty)}${qtyUnit(o.symbol)}`
  const clipped = o.status === 'clipped' ? ` (목표까지 ${formatKrwShort(o.requested_krw)} 중)` : ''
  return `${verb} ${formatKrwShort(o.allowed_krw)}${qty}${clipped}`
}

/**
 * A hypothetical amount with its sign only: `+3,000,000원`, `−500,000원`, `0원`. Used for the
 * "if sold" realized P&L of the rebalance table, which is an assumption and so gets neither the
 * gain/loss colour nor an arrow (N-COACH-3); only money actually realized is coloured.
 */
export function signedKrw(v: number): string {
  return signed(v, formatKrw)
}

/** `2026-10-27` → `2026년 10월 27일`, always with the year (unlike `formatDate`, which drops this year's). */
export function fullDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? `${m[1]}년 ${Number(m[2])}월 ${Number(m[3])}일` : iso
}

/** `2025년 10월 27일부터 2026년 10월 27일까지`: both ends in one format, so the years never mix. */
export function windowSpanPhrase(start: string, end: string): string {
  return `${fullDate(start)}부터 ${fullDate(end)}까지`
}

/**
 * The review headline's count comes from the weight- and exposure-based checks alone (no
 * bars), so it can be lower than the diagnosis count; the label says which checks (N-COACH-5).
 */
export function reviewViolationsLabel(n: number): string {
  return `지금 비중·자산군 위반 ${n}건`
}

/** "이번 달 돌아보기" (`/review`, plan N): the monthly review as a page of its own. */
export const REVIEW_TEXT = {
  title: '이번 달 돌아보기',
  intro: '한 달 동안 내 돈이 얼마나 바뀌었는지, 넣은 돈과 시장 때문에 바뀐 몫을 나눠 봐요. 예측이 아니라 지난 기록이에요.',
  monthCard: '이번 달',
  pick: '달 선택',
  empty: '거래 기록이 없어 돌아볼 달이 없어요.',
  sameMoney: '같은 날 같은 돈을 넣었다면',
  theirChange: '그쪽 변화',
  flagged: (n: number) => `습관 점검에 걸린 거래 ${n}건`,
  noFlags: '이 달에는 없어요.',
  notCounted: '습관 점검에 걸린 거래 집계 안 함',
} as const

/** Shown in the review when the month starts before the habit window (today − 1 year). */
export const FLAGS_NOT_COUNTED_KO = '습관 점검은 최근 1년 거래만 보기 때문에 이 달은 세지 않았어요.'

/**
 * This month's end in the review is today's total, which home shows (plan N: one place, ISSUE-104):
 * the row names it and links there instead of printing the figure again.
 */
export const REVIEW_END_NOW = { label: '끝 자산 (지금)', link: '홈의 총 자산' } as const

/** Whether `YYYY-MM` is the calendar month of `today` (local time). */
export function isCurrentMonth(month: string, today = new Date()): boolean {
  return month === `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}`
}

/** `2026-10` → `2026년 10월`. */
export function monthLabel(key: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(key)
  return m ? `${m[1]}년 ${Number(m[2])}월` : key
}
