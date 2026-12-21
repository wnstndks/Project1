/**
 * Wording for the home page: the hero card, the ledger rows of "지금 확인할 것" and the first-run
 * start card. The rule, coach and study rows have their words in `lib/rules.ts`, `lib/coach.ts`
 * and `lib/learn.ts`; this file holds what belongs to none of them.
 *
 * Same wording rules as the rest of the app (`homePhrases.test.ts` checks them): no advice or
 * promise words, nothing that grades the person, and no promise about returns anywhere on the
 * start card.
 */

import { ANALYSIS_TEXT, analysisPath } from './analysis'
import { displaySymbol, formatDate, formatKrw, formatUsd } from './format'
import { stopTotalSubject } from './pretrade'
import { classShareBasis, HOLDINGS_WITHOUT_CASH_KO, WHOLE_WITH_CASH_KO, WITHIN_HOLDINGS_KO } from './rules'
import { PICK_STANDARD, standardOwner, standardSubject, stopOwner, type StandardState, UNKNOWN_STANDARD } from './standard'
import type { TermSegment } from './terms'

export const ATTENTION_TITLE_KO = '지금 확인할 것'
/**
 * Every link of a row is named after where it goes (ISSUE-098): `종목 보기`, `기준 바꾸기`,
 * `○○ 강의 보기`. No "자세히" that goes somewhere different on each row.
 */
export const ENTRY_LINK_KO = '종목 보기'
/** The second link of a row about a limit, once a standard was chosen: "내 기준", by its job. */
export const CHANGE_STANDARD = { to: '/my-standard', label: '기준 바꾸기' } as const
/** The fold that opens a row's holdings (or lines) in place: `하나씩 보기 (3개)` / `접기`. */
export const entriesToggle = (n: number, open: boolean) => (open ? '접기' : `하나씩 보기 (${n}개)`)

/**
 * "같은 돈을 S&P500에 넣었다면 지금 ○원" on the hero card (the one place this figure is shown,
 * plan N), in pieces: `before` · the term "S&P500" as a button · `after` · `now` and the amount,
 * which the page draws as a figure that can be hidden.
 */
export const SAME_MONEY_TEXT = { before: '같은 돈을 ', after: '에 넣었다면', now: '지금' } as const

/** The page behind the hero's "자세히": "내 돈 자세히", its words in `lib/analysis.ts`. */
export const PORTFOLIO_PATH = '/portfolio'

export const HERO_TEXT = {
  title: '총 자산',
  /** Visible text of the link to `/portfolio`; its accessible name is the page's title. */
  detail: '자세히',
  detailLabel: ANALYSIS_TEXT.title,
  /**
   * The glasses button beside the title: what pressing it does (`lib/hideAmounts.ts`). The spoken name,
   * and the short label seen on the button, which the name contains.
   */
  hideAmounts: '금액 숨기기',
  hideAmountsShort: '숨기기',
  showAmounts: '금액 보기',
  showAmountsShort: '보기',
  /** The one P&L line under the total: `지금까지 +120,000원 (+3.2%)`. */
  soFar: '지금까지',
  /** Shown with the rate when realized gains or dividends are in the amount (two bases). */
  unrealizedRate: '평가 수익률',
  /** The money put in, a named cell under the P&L line: `투자원금 1,200,000원`. */
  cost: '투자원금',
  addTrade: '거래 추가',
  /** The photo import, the hero's main button (plan N: "사진으로 가져오기", easy to find). */
  importHoldings: '사진으로 가져오기',
} as const

/**
 * The value history on the home hero (plan N: its one place in the app). The line is named
 * "총 자산", the hero's own figure, so the chart and the number above it are one thing.
 */
export const HISTORY_TEXT = {
  title: '자산 추이',
  valueSeries: '총 자산',
  costSeries: '투자원금',
  rangeLabel: '기간',
  note: '시세 × 보유 수량 기준이며, 받은 배당은 포함하지 않아요.',
} as const

/**
 * The short card above home right after an import (plan N), shown until it is closed once. The
 * history it points at is drawn from the buy dates the import asked for, which may be rough.
 */
export const IMPORTED_NOTE_TEXT = {
  text: '가져온 종목으로 그린 내 자산 추이예요. 매수일을 대략으로 골랐다면 선도 대략이에요.',
  close: '닫기',
  closeLabel: '안내 닫기',
} as const

/** What `Import` passes in the router state when it lands on home after recording. */
export const IMPORTED_STATE_KEY = 'imported'
/** Device storage key: the after-import card was closed once and stays closed. */
export const IMPORTED_NOTE_STORAGE = 'asset-manager.imported-note-closed'

/**
 * Every word of the home card "보유 종목": the card title (the same in its loaded, loading, error
 * and empty states), the column names, the in-row names and the average-cost check. They live
 * here rather than in the components so the wording test reads all of them, tooltip included.
 */
export const HOLDINGS_TEXT = {
  title: '보유 종목',
  empty: '보유 중인 종목이 없습니다.',
  sortLabel: '정렬',
  /** Column names over the list from `sm` up; the phone row names its figures itself. */
  nameColumn: '종목',
  sparkColumn: '30일',
  valueColumn: '평가금액 · 손익',
  /** Names written (or spoken) right before a figure in a row. */
  value: '평가금액',
  pnl: '손익',
  /**
   * What I paid per share (or coin) on average, beside what one is worth now, so the two can be
   * compared at a glance (user request 2026-12-02/03). One name each: "평균단가", "현재가".
   */
  avgCost: '평균단가',
  price: '현재가',
  costColumn: '평균단가 → 현재가',
  /**
   * Before the rate, which carries its sign and arrow and no "높아요/낮아요" (ISSUE-100): the asset
   * page and a screen reader hear `현재가가 평균단가보다 ▼−18.7%`, the phone row shows
   * `평균단가보다 ▼−18.7%` under 현재가. When it rounds to zero: `…평균단가와 같아요`.
   */
  costLead: '현재가가 평균단가보다',
  costLeadShort: '평균단가보다',
  costSameLead: '현재가가 평균단가와',
  costSameShort: '평균단가와',
  costSame: '같아요',
  /** Average cost 20x off the price (`isSuspiciousCost`): the link under the row. */
  costCheck: '단가 확인',
  costCheckLink: '단가 확인 필요 · 거래에서 수정',
} as const

/**
 * The one line under the holdings list that opens the "평균단가" card: the word is a button, so
 * it cannot sit inside a row (each row is a link) or in the column names (hidden from screen
 * readers), and one line for the list keeps the rows from repeating it.
 */
export const HOLDINGS_COST_NOTE: readonly TermSegment[] = [
  { term: 'average-cost' },
  '는 내가 산 값의 평균이에요. 현재가가 이보다 높으면 이익, 낮으면 손실이에요.',
]

// --- "지금 확인할 것" --------------------------------------------------------------------------------

/**
 * Rows shown before "더 보기": the most pressing ones. The rest open under it, on home: this is the
 * one "지금 확인할 것" list of the app (plan N; the study page's week list moved here).
 */
export const ATTENTION_MAX = 4

/** The fold under the first rows: `더 보기 (3개)` / `접기`. */
export const attentionMoreToggle = (hidden: number, open: boolean) => (open ? '접기' : `더 보기 (${hidden}개)`)

/**
 * One line inside a row (ISSUE-098): home is the one "지금 확인할 것" list, so a row that counts
 * several holdings opens them in place, one line each: the name, its own figures with their names
 * (`현재가 $90.00 · 손절선 $92.00`, the server's values) and a link named after where it goes.
 */
export type AttentionEntry = {
  key: string
  name: string
  detail?: string
  /** More figures under `detail`, one line each (a trend condition's own). */
  lines?: readonly string[]
  to: string
  linkLabel: string
}

/**
 * One row of "지금 확인할 것" (lead review): a sentence that names the biggest single item, with
 * the word a beginner may not know as a term; the holdings (or lines) it counts, opened in place
 * (`entries`, ISSUE-098); a next step that is not one of them (`next`: the trade log, 사기 전 확인,
 * a lesson); and a second link (`more`, e.g. "기준 바꾸기"). Every link is drawn with its own
 * label, the name of where it goes. `warn` (amber) only for something to check; the calendar,
 * near-the-line and trend rows are neutral. Every number comes from an existing query: nothing is
 * calculated here beyond sorting and counting what the server sent. A row with nothing to open
 * (a failed calendar update) has neither `next` nor `entries`.
 */
export type AttentionItem = {
  key: string
  tone: 'warn' | 'neutral'
  sentence: readonly TermSegment[]
  entries?: readonly AttentionEntry[]
  next?: { to: string; label: string }
  more?: { to: string; label: string }
  /** "내 기준 고르기 ›" on a row measured against the defaults while no standard was chosen. */
  pick?: { to: string; label: string }
}

/** The pick link of a row that names a standard: only while none was chosen. */
const pickFor = (std: StandardState) => (std.saved === false ? { ...PICK_STANDARD } : undefined)

/**
 * "기준 바꾸기 ›" to "내 기준", the one place the limits are changed (plan N). Not drawn while no
 * standard was chosen: the pick link already goes there.
 */
const moreStandard = (std: StandardState) => (std.saved === false ? undefined : { ...CHANGE_STANDARD })

/**
 * A holding as a row names it: the shown symbol, its asset page, its weight (to pick the biggest)
 * and, for the line inside the row, its own figures with their names (`detail`, then `lines`).
 */
export type AttentionHolding = { symbol: string; weight: number; detail?: string; lines?: readonly string[] }

/** An amount in the holding's own currency: dollars for stocks, won for coins held on Upbit. */
const inCurrency = (v: number, currency: string) => (currency === 'KRW' ? formatKrw(v) : formatUsd(v))

/** The fields of a rule check a home line reads (`GET /api/rules/check`), as the server sent them. */
export type AttentionCheck = {
  currency?: string
  price?: number
  levels?: { cut_price?: number; trailing_high?: number; ma_long?: number | null }
  rule?: { ma_long?: number }
  triggers?: readonly { code: string; detail?: string }[]
}

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

/**
 * `현재가 $90.00 · 손절선 $92.00`: the price now and the stop line in use, each named. Undefined
 * when the check lacks either figure (the line then keeps its name and link only).
 */
export function stopEntryDetail(c: AttentionCheck): string | undefined {
  if (!isNum(c.price) || !isNum(c.levels?.cut_price) || !c.currency) return undefined
  return `현재가 ${inCurrency(c.price, c.currency)} · 손절선 ${inCurrency(c.levels.cut_price, c.currency)}`
}

/** A trend-only holding's first figure: `현재가 $90.00`. What each condition looks at is below it. */
export function trendEntryDetail(c: AttentionCheck): string | undefined {
  if (!isNum(c.price) || !c.currency) return undefined
  return `현재가 ${inCurrency(c.price, c.currency)}`
}

/**
 * One line for each trend condition that fired, in the server's order, each with its own figures
 * (ISSUE-118: a holding "고점에서 내려옴" was shown its 60-day average). Off the recent high: the
 * server's sentence as sent, which has the high and how far below it the price is (`최근 고점 기준:
 * 최근 60거래일 중 가장 높았던 값 $559.15보다 18.1% 내려왔어요(손절선 −15%)`), or the high alone
 * without one. Under the average: `60일 평균 가격 $95.00`. Both when both fired.
 */
export function trendEntryLines(c: AttentionCheck): string[] {
  const { currency, levels, rule } = c
  if (!currency) return []
  return (c.triggers ?? []).flatMap((t) => {
    if (t.code.startsWith('trailing')) {
      if (t.detail) return [t.detail]
      return isNum(levels?.trailing_high) ? [`최근 고점 ${inCurrency(levels.trailing_high, currency)}`] : []
    }
    if (t.code === 'below_ma' && isNum(levels?.ma_long) && rule?.ma_long) {
      return [`${rule.ma_long}일 평균 가격 ${inCurrency(levels.ma_long, currency)}`]
    }
    return []
  })
}

/**
 * `지금 27% · 최대 20%`: a weight beside its cap, both the server's. With cash written down the
 * weight is a share of everything, that cash included, so the whole is named (`현금까지 넣은
 * 전체의 16% · 최대 20%`, the server's own words, ISSUE-123): "비중" elsewhere is of the holdings.
 */
export const capDetail = (weight: number, cap: number, withCash = false) =>
  `${withCash ? `${WHOLE_WITH_CASH_KO}의` : '지금'} ${pct0(weight)} · 최대 ${pct0(cap)}`

/** The holdings of a row as lines, biggest first, each opening its asset page. */
function holdingEntries(items: readonly AttentionHolding[], prefix?: (h: AttentionHolding) => string): AttentionEntry[] {
  return [...items]
    .sort((a, b) => b.weight - a.weight)
    .map((h) => ({
      key: h.symbol,
      name: displaySymbol(h.symbol),
      detail: prefix ? [prefix(h), h.detail].filter(Boolean).join(' · ') : h.detail,
      ...(h.lines && h.lines.length > 0 ? { lines: h.lines } : {}),
      to: assetPath(h.symbol),
      linkLabel: ENTRY_LINK_KO,
    }))
}

/** Up to this many symbols are named in a row; the rest are counted (`외 2종목`). */
export const ATTENTION_NAMES_MAX = 4

const assetPath = (symbol: string) => `/assets/${encodeURIComponent(symbol)}`

/** `AAA · BBB · CCC · DDD 외 2종목`, biggest first. */
export function namesPhrase(items: readonly AttentionHolding[]): string {
  const sorted = [...items].sort((a, b) => b.weight - a.weight)
  const shown = sorted.slice(0, ATTENTION_NAMES_MAX).map((h) => displaySymbol(h.symbol))
  const rest = sorted.length - shown.length
  return rest > 0 ? `${shown.join(' · ')} 외 ${rest}종목` : shown.join(' · ')
}

/** Detected dividends and splits waiting for "반영 / 무시" on the transactions page. */
export function pendingActionsAttention(count: number): AttentionItem | undefined {
  if (!(count > 0)) return undefined
  return {
    key: 'actions',
    tone: 'warn',
    sentence: [`배당이나 액면분할 ${count}건이 반영을 기다려요. 반영 전에는 수량·손익이 실제와 다를 수 있어요.`],
    next: { to: '/transactions', label: '거래 내역에서 반영하기' },
  }
}

/** Holdings whose average cost is 20x off the price (`isSuspiciousCost`), named. */
export function suspiciousCostAttention(items: readonly AttentionHolding[]): AttentionItem | undefined {
  if (items.length === 0) return undefined
  return {
    key: 'cost',
    tone: 'warn',
    sentence: [
      { term: 'average-cost' },
      `가 이상해 보이는 종목이 ${items.length}개 있어요: ${namesPhrase(items)}. 사진에서 값을 잘못 읽었을 수 있어요.`,
    ],
    next: { to: '/transactions?check=1', label: '단가 고치기' },
  }
}

/**
 * Holdings past the stop line (the `stop` chips, counted the same way as the chips): named,
 * biggest first, and opened in place, one line each with the price now and the stop line
 * (ISSUE-098). "내 손절선" only once the user chose a standard; before that it is the default's.
 */
export function stopAttentionItem(
  stops: readonly AttentionHolding[],
  std: StandardState = UNKNOWN_STANDARD,
): AttentionItem | undefined {
  if (stops.length === 0) return undefined
  return {
    key: 'rules',
    tone: 'warn',
    sentence: [`${stops.length}종목이 ${stopOwner(std)}`, { term: 'stop-loss-line' }, ` 아래로 내려왔어요: ${namesPhrase(stops)}`],
    entries: holdingEntries(stops),
    more: moreStandard(std),
    pick: pickFor(std),
  }
}

/**
 * Trend-only reviews, by the words their chips carry (the server's labels): a neutral row whose
 * holdings open in place, each line with its chip's words and the level it looks at.
 */
export function trendAttentionItem(
  groups: readonly { label: string; items: readonly AttentionHolding[] }[],
  std: StandardState = UNKNOWN_STANDARD,
): AttentionItem | undefined {
  const present = groups.filter((g) => g.items.length > 0)
  if (present.length === 0) return undefined
  const words = present.map((g) => `${g.label} ${g.items.length}종목: ${namesPhrase(g.items)}`).join(' / ')
  const labelOf = new Map(present.flatMap((g) => g.items.map((h) => [h.symbol, g.label] as const)))
  return {
    key: 'trend',
    tone: 'neutral',
    sentence: [`${words}. ${standardOwner(std)}추세 조건에 걸렸어요.`],
    entries: holdingEntries(present.flatMap((g) => g.items), (h) => labelOf.get(h.symbol) ?? ''),
    pick: pickFor(std),
  }
}

/** The coach's `warn` violation as the server sent it. */
export type AttentionViolation = {
  code: string
  severity: string
  label_ko: string
  detail: string
  value: number | null
  limit: number | null
  subject: string | null
}

const CLASS_NAMES_KO: Record<string, string> = { stock: '주식', crypto: '코인', cash: '현금' }
const pct0 = (v: number) => `${Math.round(v * 10) / 10}%`

/**
 * What the figures of the diagnosis count. `leftOut` (`total_risk_left_out`): holdings under their
 * stop lines left out of the stop-line total. `withCash`: cash is written down, so a weight and the
 * coin total are shares of the holdings plus that cash, and the stop-line total is a share of the
 * holdings alone. `cashTarget`: the policy has a cash target, so the class weights count that cash
 * too; without one they are shares of the holdings alone (the server's `class_basis`, ISSUE-125).
 */
export type CoachContext = { leftOut?: number; withCash?: boolean; cashTarget?: boolean }

/**
 * One line inside the row for each line past the policy (ISSUE-098): a symbol over its cap opens
 * its asset page with `지금 27% · 최대 20%`; the other lines name themselves with the server's
 * figures and open where that figure is shown (the mix or the swing of "내 돈 자세히").
 */
function violationEntry(v: AttentionViolation, i: number, { leftOut = 0, withCash = false, cashTarget = false }: CoachContext): AttentionEntry {
  const known = v.value !== null && v.limit !== null
  const figures = known ? capDetail(v.value!, v.limit!, withCash) : undefined
  if (v.code === 'position_over_cap' && v.subject) {
    return { key: `cap-${v.subject}`, name: displaySymbol(v.subject), detail: figures, to: assetPath(v.subject), linkLabel: ENTRY_LINK_KO }
  }
  const mix = { to: analysisPath('composition'), linkLabel: '구성 보기' }
  if (v.code === 'crypto_over_cap') return { key: 'crypto', name: '코인 전체', detail: figures, ...mix }
  if (v.code === 'class_drift' && v.subject && CLASS_NAMES_KO[v.subject]) {
    const share = { whole: '지금', with_cash: `${WHOLE_WITH_CASH_KO}의`, holdings: WITHIN_HOLDINGS_KO }[classShareBasis(withCash, cashTarget)]
    const detail = known ? `${share} ${pct0(v.value!)} · 목표 ${pct0(v.limit!)}` : undefined
    return { key: `class-${v.subject}`, name: `${CLASS_NAMES_KO[v.subject]} 비중`, detail, ...mix }
  }
  if (v.code === 'total_risk_over_cap') {
    const share = withCash ? `${HOLDINGS_WITHOUT_CASH_KO}의` : '잃는 몫'
    const figures = known ? `${share} ${pct0(v.value!)} · 최대 ${pct0(v.limit!)}` : undefined
    // Holdings already under their stop lines are not in the total (ISSUE-114).
    const detail = leftOut > 0 ? [`손절선 아래 ${leftOut}종목은 빼고`, figures].filter(Boolean).join(' · ') : figures
    return { key: 'total-risk', name: '모두 손절선까지 내려가면', detail, to: CHANGE_STANDARD.to, linkLabel: CHANGE_STANDARD.label }
  }
  if (v.code.startsWith('drawdown')) {
    return { key: `fall-${i}`, name: v.label_ko, detail: v.detail, to: analysisPath('swing'), linkLabel: '흔들림 보기' }
  }
  return { key: `other-${i}`, name: v.label_ko, detail: v.detail, to: CHANGE_STANDARD.to, linkLabel: CHANGE_STANDARD.label }
}

/**
 * One line past my own policy, the biggest first: a symbol over its cap (the one furthest over),
 * else the server's order. Named with its own figures; every line (`이 밖에 N건 더 있어요` included)
 * opens in place, one each, with a link named after where it goes; "기준 바꾸기" as the second link.
 */
export function coachAttentionItem(
  violations: readonly AttentionViolation[],
  std: StandardState = UNKNOWN_STANDARD,
  ctx: CoachContext = {},
): AttentionItem | undefined {
  const whole = ctx.withCash ? WHOLE_WITH_CASH_KO : '전체'
  const warns = violations.filter((v) => v.severity === 'warn')
  if (warns.length === 0) return undefined
  const over = (v: AttentionViolation) => v.value! - v.limit!
  const caps = warns
    .filter((v) => v.code === 'position_over_cap' && v.value !== null && v.limit !== null)
    .sort((a, b) => over(b) - over(a))
  const v = caps[0] ?? warns[0]
  // The symbols over their cap first (furthest over first), then the rest in the server's order.
  const all = [...caps, ...warns.filter((w) => !caps.includes(w))].map((w, i) => violationEntry(w, i, ctx))
  // One line only: its figures are the sentence's own, so the line keeps just its name and link.
  const entries = all.length === 1 ? [{ ...all[0], detail: undefined }] : all
  // A line that already opens "내 기준" leaves the row no second link to the same page.
  const more = entries.some((e) => e.to === CHANGE_STANDARD.to) ? undefined : moreStandard(std)
  const base = { key: 'coach', tone: 'warn' as const, entries, more, pick: pickFor(std) }
  const tail = warns.length > 1 ? ` 이 밖에 ${warns.length - 1}건 더 있어요.` : ''
  const known = v.value !== null && v.limit !== null
  const subject = standardSubject(std)
  if (v.code === 'position_over_cap' && known && v.subject) {
    const name = displaySymbol(v.subject)
    return {
      ...base,
      sentence: [`${name} 비중이 ${whole}의 ${pct0(v.value!)}예요. ${subject}`, { term: 'max-single-weight' }, ` ${pct0(v.limit!)}예요.${tail}`],
    }
  }
  if (v.code === 'crypto_over_cap' && known) {
    return { ...base, sentence: [`코인 전체가 ${whole}의 ${pct0(v.value!)}예요. ${subject}코인 전체 최대 ${pct0(v.limit!)}예요.${tail}`] }
  }
  if (v.code === 'class_drift' && known && v.subject && CLASS_NAMES_KO[v.subject]) {
    const label = CLASS_NAMES_KO[v.subject]
    const basis = classShareBasis(ctx.withCash, ctx.cashTarget)
    // "가진 종목 안에서" first: "주식이 가진 종목 안에서" would read as the stocks owning them.
    const now = basis === 'holdings' ? `${WITHIN_HOLDINGS_KO} ${label}이` : `${label}이 ${whole}의`
    return {
      ...base,
      sentence: [`${now} ${pct0(v.value!)}예요. ${standardOwner(std)}${label} 목표는 ${pct0(v.limit!)}예요.${tail}`],
    }
  }
  if (v.code === 'total_risk_over_cap' && known) {
    return {
      ...base,
      sentence: [
        `${stopTotalSubject(ctx.leftOut)} `,
        { term: 'stop-loss-line' },
        `까지 내려가면 ${ctx.withCash ? HOLDINGS_WITHOUT_CASH_KO : '전체'}의 ${pct0(v.value!)}를 잃어요. ${subject}최대 ${pct0(v.limit!)}예요.${tail}`,
      ],
    }
  }
  // Anything else (the past-window fall, a target sum): the server's own sentence.
  return { ...base, sentence: [`${v.detail}.${tail}`] }
}

// --- the week's calendar and near-the-line items (`GET /api/learn/week`) -------------------------

/**
 * One item of the server's week list (`/api/learn/week`), as home reads it. The study page no
 * longer draws this list (plan N): its dated events and the near-the-line items are rows here,
 * one per kind. The kinds that repeat a row home already has from its own query (a triggered
 * rule = the stop and trend rows, a suspicious trade = the cost row, a pending dividend or split
 * = the actions row) and the settings reminders are not taken.
 */
export type WeekItem = {
  kind: string
  title_ko: string
  detail_ko?: string
  date?: string | null
  symbol?: string | null
  lesson_id?: string | null
}

/** The week kinds home draws, each as one row (`weekAttentionItems`). */
export const WEEK_ATTENTION_KINDS: readonly string[] = [
  'kill_switch',
  'earnings',
  'ex_dividend',
  'market_closure',
  'rule_near_cut',
  'near_cap',
  'events_stale',
]

/**
 * What home knows besides the week list, for the lines inside a week row: each holding's figures
 * (`현재가 · 손절선` from the rule check, `지금 · 최대` from the coach diagnosis) and the lessons'
 * titles, so a lesson link says which lesson it opens. All optional: a line without them keeps
 * its name and link.
 */
export type WeekContext = {
  stopDetail?: ReadonlyMap<string, string>
  capDetail?: ReadonlyMap<string, string>
  lessonTitle?: (id: string) => string | undefined
}

/** `실적 발표 주간 강의 보기`, or `관련 강의 보기` while the title is unknown. */
export const lessonLinkLabel = (title: string | undefined) => (title ? `${title} 강의 보기` : '관련 강의 보기')

const ofKind = (items: readonly WeekItem[], kind: string) => items.filter((i) => i.kind === kind)
const weekNames = (items: readonly WeekItem[]) =>
  namesPhrase(items.filter((i) => i.symbol).map((i) => ({ symbol: i.symbol!, weight: 0 })))
const byDate = (a: WeekItem, b: WeekItem) => (a.date! < b.date! ? -1 : a.date! > b.date! ? 1 : 0)
/** `AAA 12월 4일 (목)` per dated item, in date order. */
const datedNames = (items: readonly WeekItem[], today: Date) =>
  [...items]
    .filter((i) => i.symbol && i.date)
    .sort(byDate)
    .slice(0, ATTENTION_NAMES_MAX)
    .map((i) => `${displaySymbol(i.symbol!)} ${formatDate(i.date!, 'long', today)}`)
    .join(' · ')
const restCount = (n: number) => (n > ATTENTION_NAMES_MAX ? ` 외 ${n - ATTENTION_NAMES_MAX}종목` : '')

/** One line per holding of a week row, in the order given, with the figures home knows for it. */
function weekEntries(items: readonly WeekItem[], detail: (i: WeekItem) => string | undefined): AttentionEntry[] {
  const seen = new Set<string>()
  return items
    .filter((i) => i.symbol && !seen.has(i.symbol) && seen.add(i.symbol))
    .map((i) => ({ key: i.symbol!, name: displaySymbol(i.symbol!), detail: detail(i), to: assetPath(i.symbol!), linkLabel: ENTRY_LINK_KO }))
}

/**
 * The week's rows, one per kind, in this order: the kill switch (amber: orders are stopped), then
 * the calendar (earnings, ex-dividend dates, US closures), then the holdings near the stop line or
 * near the one-holding cap, then a calendar that could not be updated (neutral). Names and dates
 * are the server's; "내" only once a standard was chosen. The holdings of a row open in place.
 */
export function weekAttentionItems(
  items: readonly WeekItem[],
  std: StandardState = UNKNOWN_STANDARD,
  today = new Date(),
  ctx: WeekContext = {},
): AttentionItem[] {
  const lessonLink = (id: string | null | undefined) =>
    id ? { to: `/learn/${encodeURIComponent(id)}`, label: lessonLinkLabel(ctx.lessonTitle?.(id)) } : undefined
  const dateOf = (i: WeekItem) => (i.date ? formatDate(i.date, 'long', today) : undefined)
  const out: AttentionItem[] = []
  const kill = ofKind(items, 'kill_switch')[0]
  if (kill) {
    out.push({
      key: 'kill',
      tone: 'warn',
      sentence: [`${kill.title_ko}. ${kill.detail_ko ?? ''}`.trim()],
      // The switch's state and its reset are in the header of "내 기준" (plan N).
      next: { to: PICK_STANDARD.to, label: '내 기준에서 보기' },
    })
  }
  const earnings = ofKind(items, 'earnings').filter((i) => i.symbol && i.date)
  if (earnings.length > 0) {
    const sorted = [...earnings].sort(byDate)
    out.push({
      key: 'earnings',
      tone: 'neutral',
      sentence: [`이번 주 실적 발표가 있어요: ${datedNames(earnings, today)}${restCount(earnings.length)}.`],
      entries: weekEntries(sorted, dateOf),
      next: lessonLink(sorted[0].lesson_id),
    })
  }
  const exDiv = ofKind(items, 'ex_dividend').filter((i) => i.symbol && i.date)
  if (exDiv.length > 0) {
    const sorted = [...exDiv].sort(byDate)
    out.push({
      key: 'ex_dividend',
      tone: 'neutral',
      sentence: [
        `이번 주 배당락일이 있어요: ${datedNames(exDiv, today)}${restCount(exDiv.length)}. 그 전날까지 가진 수량에 배당이 붙어요.`,
      ],
      entries: weekEntries(sorted, dateOf),
      next: lessonLink(sorted[0].lesson_id),
    })
  }
  const closures = ofKind(items, 'market_closure').filter((i) => i.date)
  if (closures.length > 0) {
    const days = [...closures]
      .sort(byDate)
      .map((i) => `${formatDate(i.date!, 'long', today)} ${i.title_ko}`)
      .join(' · ')
    const lesson = lessonLink(closures[0].lesson_id)
    out.push({ key: 'closure', tone: 'neutral', sentence: [`이번 주 미국 시장 일정: ${days}. 코인은 쉬지 않아요.`], next: lesson })
  }
  const nearCut = ofKind(items, 'rule_near_cut').filter((i) => i.symbol)
  if (nearCut.length > 0) {
    out.push({
      key: 'near_cut',
      tone: 'neutral',
      sentence: [`${stopOwner(std)}`, { term: 'stop-loss-line' }, `에 가까운 종목 ${nearCut.length}개: ${weekNames(nearCut)}`],
      entries: weekEntries(nearCut, (i) => ctx.stopDetail?.get(i.symbol!)),
      pick: pickFor(std),
    })
  }
  const nearCap = ofKind(items, 'near_cap').filter((i) => i.symbol)
  if (nearCap.length > 0) {
    out.push({
      key: 'near_cap',
      tone: 'neutral',
      sentence: [
        { term: 'max-single-weight' },
        `에 가까운 종목 ${nearCap.length}개: ${weekNames(nearCap)}. 더 사면 넘을 수 있어요.`,
      ],
      entries: weekEntries(nearCap, (i) => ctx.capDetail?.get(i.symbol!)),
      next: { to: '/pretrade', label: '사기 전 확인으로 가기' },
      pick: pickFor(std),
    })
  }
  const stale = ofKind(items, 'events_stale')[0]
  if (stale) {
    out.push({ key: 'events_stale', tone: 'neutral', sentence: [`${stale.title_ko}. 저장된 일정이 있으면 그대로 보여 드려요.`] })
  }
  return out
}

/**
 * The rows to draw, most pressing first: amber rows before neutral ones, each in the order given.
 * Undefined entries (nothing to say, or still loading) are skipped. The card shows the first
 * `ATTENTION_MAX` and folds the rest under "더 보기".
 */
export function pickAttention(items: readonly (AttentionItem | undefined)[]): AttentionItem[] {
  const present = items.filter((i): i is AttentionItem => i !== undefined)
  return [...present.filter((i) => i.tone === 'warn'), ...present.filter((i) => i.tone !== 'warn')]
}

// --- first run -----------------------------------------------------------------------------------

export const START_TEXT = {
  title: '사진 한 장으로 시작해요',
  intro: '증권사·거래소 앱의 보유 종목 화면을 캡처해 올리면, 총 자산과 손익을 한 화면에 정리해 드려요.',
  primary: '사진 올리기',
  secondary: '직접 입력',
  /** Said once, so nobody wonders whether rules must be set up first. */
  defaults: '손절선이나 비중 같은 기준은 처음엔 보통 수준으로 이미 맞춰져 있어요.',
} as const

/** The start card's two ways in: the photo (primary) and typing it in (both on the import page). */
export const START_LINKS = { primary: '/import', secondary: '/import#manual' } as const
