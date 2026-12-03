/**
 * Wording for the home page: the hero card, the ledger rows of "지금 확인할 것" and the first-run
 * start card. The rule, coach and study rows have their words in `lib/rules.ts`, `lib/coach.ts`
 * and `lib/learn.ts`; this file holds what belongs to none of them.
 *
 * Same wording rules as the rest of the app (`homePhrases.test.ts` checks them): no advice or
 * promise words, nothing that grades the person, and no promise about returns anywhere on the
 * start card.
 */

import { displaySymbol } from './format'
import { PICK_STANDARD, standardOwner, standardSubject, stopOwner, type StandardState, UNKNOWN_STANDARD } from './standard'
import type { TermSegment } from './terms'

export const ATTENTION_TITLE_KO = '지금 확인할 것'
/** The small second link of a row: `자세히 ›`, named in full for a screen reader. */
export const ATTENTION_MORE_KO = '자세히'
export const attentionMoreLabel = (page: string) => `${page} 자세히 보기`

export const PORTFOLIO_PATH = '/portfolio'

/** The page behind the hero's "자세히": headings in page order, and its empty state. */
export const PORTFOLIO_TEXT = {
  title: '내 자산 자세히',
  breakdown: '손익 구성',
  history: '자산 추이',
  forecast: '앞으로의 예상 자산',
  allocation: '자산군 비중',
  kimchi: '김치 프리미엄',
  empty: '아직 거래 내역이 없습니다.',
  emptyLink: '홈에서 시작하기',
} as const

export const HERO_TEXT = {
  title: '총 자산',
  /** Visible text of the link to `/portfolio`; its accessible name is the page's title. */
  detail: '자세히',
  detailLabel: PORTFOLIO_TEXT.title,
  /** The one P&L line under the total: `지금까지 +120,000원 (+3.2%)`. */
  soFar: '지금까지',
  /** Shown with the rate when realized gains or dividends are in the amount (two bases). */
  unrealizedRate: '평가 수익률',
  /** The money put in, a named cell under the P&L line: `투자원금 1,200,000원`. */
  cost: '투자원금',
  addTrade: '거래 추가',
  importHoldings: '가져오기',
} as const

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
  /** The holding's share of the total, the server's `weight` (percent): `비중 41%`. */
  weight: '비중',
  weightColumn: '비중',
  /**
   * What I paid per share (or coin) on average, beside what one is worth now, so the two can be
   * compared at a glance (user request 2026-12-02). One name each: "평균단가", "현재가".
   */
  avgCost: '평균단가',
  price: '현재가',
  costColumn: '평균단가 · 현재가',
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

/**
 * A row's weight as written: whole percent (`41%`), and `1% 미만` for a sliver above zero so it
 * never reads as "0%" of something held. The number is the server's `weight`; only rounded here.
 */
export function weightText(weightPct: number): string {
  if (weightPct > 0 && weightPct < 0.5) return '1% 미만'
  return `${Math.round(weightPct)}%`
}

// --- "지금 확인할 것" --------------------------------------------------------------------------------

/** At most this many rows: the most pressing ones; the rest wait on their own pages. */
export const ATTENTION_MAX = 3

/**
 * One row of "지금 확인할 것" (lead review): a sentence that names the biggest single item, with
 * the word a beginner may not know as a term; the next step a beginner can take (`next`: the
 * asset page, 사기 전 확인, my standard, the trade log); and, small and second, the page an
 * expert reads (`more`, drawn as "자세히 ›"). `warn` (amber) only for something to check; the
 * study and trend rows are neutral. Every number comes from an existing query: nothing is
 * calculated here beyond sorting and counting what the server sent.
 */
export type AttentionItem = {
  key: string
  tone: 'warn' | 'neutral'
  sentence: readonly TermSegment[]
  next: { to: string; label: string }
  more?: { to: string; label: string }
  /** "내 기준 고르기 ›" on a row measured against the defaults while no standard was chosen. */
  pick?: { to: string; label: string }
}

/** The pick link of a row that names a standard: only while none was chosen. */
const pickFor = (std: StandardState) => (std.saved === false ? { ...PICK_STANDARD } : undefined)

/** A holding as a row names it: the shown symbol, its asset page and its weight (to pick the biggest). */
export type AttentionHolding = { symbol: string; weight: number }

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

const biggest = (items: readonly AttentionHolding[]) => [...items].sort((a, b) => b.weight - a.weight)[0]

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
 * biggest first. "내 손절선" only once the user chose a standard; before that it is the default's.
 * The next step is the biggest one's asset page; the rules page is "자세히".
 */
export function stopAttentionItem(
  stops: readonly AttentionHolding[],
  std: StandardState = UNKNOWN_STANDARD,
): AttentionItem | undefined {
  if (stops.length === 0) return undefined
  const top = biggest(stops)
  return {
    key: 'rules',
    tone: 'warn',
    sentence: [`${stops.length}종목이 ${stopOwner(std)}`, { term: 'stop-loss-line' }, ` 아래로 내려왔어요: ${namesPhrase(stops)}`],
    next: { to: assetPath(top.symbol), label: `${displaySymbol(top.symbol)} 화면에서 보기` },
    more: { to: '/rules', label: '내 규칙 점검' },
    pick: pickFor(std),
  }
}

/** Trend-only reviews, by the words their chips carry (the server's labels): a neutral row. */
export function trendAttentionItem(
  groups: readonly { label: string; items: readonly AttentionHolding[] }[],
  std: StandardState = UNKNOWN_STANDARD,
): AttentionItem | undefined {
  const present = groups.filter((g) => g.items.length > 0)
  if (present.length === 0) return undefined
  const words = present.map((g) => `${g.label} ${g.items.length}종목: ${namesPhrase(g.items)}`).join(' / ')
  return {
    key: 'trend',
    tone: 'neutral',
    sentence: [`${words}. ${standardOwner(std)}추세 조건에 걸렸어요.`],
    next: { to: '/rules', label: '내 규칙 점검 보기' },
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
 * One line past my own policy, the biggest first: a symbol over its cap (the one furthest over),
 * else the server's order. Named with its own figures, the next step a beginner can take, and the
 * coach as "자세히". `이 밖에 N건 더 있어요` when there are more.
 */
export function coachAttentionItem(
  violations: readonly AttentionViolation[],
  std: StandardState = UNKNOWN_STANDARD,
): AttentionItem | undefined {
  const warns = violations.filter((v) => v.severity === 'warn')
  if (warns.length === 0) return undefined
  const caps = warns
    .filter((v) => v.code === 'position_over_cap' && v.value !== null && v.limit !== null)
    .sort((a, b) => b.value! - b.limit! - (a.value! - a.limit!))
  const v = caps[0] ?? warns[0]
  const more = { to: '/coach', label: '포트폴리오 코치' }
  // Before a standard was chosen, the next step is choosing one, not looking at "mine".
  const standard = std.saved === false ? { ...PICK_STANDARD } : { to: PICK_STANDARD.to, label: '내 기준 보기' }
  const pick = pickFor(std)
  const tail = warns.length > 1 ? ` 이 밖에 ${warns.length - 1}건 더 있어요.` : ''
  const known = v.value !== null && v.limit !== null
  const subject = standardSubject(std)
  if (v.code === 'position_over_cap' && known && v.subject) {
    const name = displaySymbol(v.subject)
    return {
      key: 'coach',
      tone: 'warn',
      sentence: [`${name} 비중이 전체의 ${pct0(v.value!)}예요. ${subject}`, { term: 'max-single-weight' }, ` ${pct0(v.limit!)}예요.${tail}`],
      next: { to: assetPath(v.subject), label: `${name} 화면에서 보기` },
      more,
      pick,
    }
  }
  if (v.code === 'crypto_over_cap' && known) {
    return {
      key: 'coach',
      tone: 'warn',
      sentence: [`코인 전체가 전체의 ${pct0(v.value!)}예요. ${subject}코인 전체 최대 ${pct0(v.limit!)}예요.${tail}`],
      next: standard,
      more,
    }
  }
  if (v.code === 'class_drift' && known && v.subject && CLASS_NAMES_KO[v.subject]) {
    const label = CLASS_NAMES_KO[v.subject]
    return {
      key: 'coach',
      tone: 'warn',
      sentence: [`${label}이 전체의 ${pct0(v.value!)}예요. ${standardOwner(std)}${label} 목표는 ${pct0(v.limit!)}예요.${tail}`],
      next: standard,
      more,
    }
  }
  if (v.code === 'total_risk_over_cap' && known) {
    return {
      key: 'coach',
      tone: 'warn',
      sentence: [
        '가진 종목이 모두 ',
        { term: 'stop-loss-line' },
        `까지 내려가면 전체의 ${pct0(v.value!)}를 잃어요. ${subject}최대 ${pct0(v.limit!)}예요.${tail}`,
      ],
      next: { to: '/rules', label: '내 규칙 점검 보기' },
      more,
      pick,
    }
  }
  // Anything else (the past-window fall, a target sum): the server's own sentence.
  return { key: 'coach', tone: 'warn', sentence: [`${v.detail}.${tail}`], next: standard, more }
}

/** The study row: things to look at this week, the first one named, never a warning. */
export function learnAttentionItem(items: readonly { title_ko: string }[]): AttentionItem | undefined {
  if (items.length === 0) return undefined
  const rest = items.length > 1 ? ` 외 ${items.length - 1}개` : ''
  return {
    key: 'learn',
    tone: 'neutral',
    sentence: [`이번 주에 볼 것 ${items.length}개: ${items[0].title_ko}${rest}.`],
    next: { to: '/learn', label: '배우기에서 보기' },
  }
}

/**
 * The rows to draw, most pressing first and at most `ATTENTION_MAX`: amber rows before neutral
 * ones, each in the order given. Undefined entries (nothing to say, or still loading) are skipped.
 */
export function pickAttention(items: readonly (AttentionItem | undefined)[]): AttentionItem[] {
  const present = items.filter((i): i is AttentionItem => i !== undefined)
  return [...present.filter((i) => i.tone === 'warn'), ...present.filter((i) => i.tone !== 'warn')].slice(0, ATTENTION_MAX)
}

/**
 * Week items that are reminders to fill in settings (no policy saved, cash not written down or
 * old). Home does not count them: the defaults already work, and cash is asked for only where it
 * matters (사기 전 확인). They stay on the study page's week list.
 */
export const SETUP_NAG_KINDS: readonly string[] = ['policy_unset', 'cash_missing', 'cash_stale']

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
