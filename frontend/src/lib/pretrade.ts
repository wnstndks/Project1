/**
 * Wording and form helpers for "사기 전 확인" (the before-buy check), "어느 종목이 흔들림을 만드나"
 * and "비중을 바꿔 보면" (DECISIONS.md D-039).
 *
 * All three are arithmetic on the policy the user wrote down and on past windows. They are not a
 * forecast, not a pick and not advice, and the words here never say "추천", "사세요", "파세요",
 * "오를" or "예상 수익" (`pretradePhrases.test.ts` scans every sentence this module can produce).
 * Nothing here computes a check: every figure comes from `/api/coach/*` as it is. This module only
 * turns it into sentences, and the form text into the request. Past-window figures carry their
 * window and never a gain/loss colour or an arrow; a status is always written out on its chip.
 */
import type {
  CoachContribution,
  CoachContributions,
  Pretrade,
  PretradeItem,
  PretradeStatus,
  WhatIf,
  WhatIfInput,
  WhatIfSide,
} from '../api/client'
import { windowLabel } from './coach'
import { displaySymbol, formatDate, formatKrw, formatKrwShort, formatQty, formatUsd } from './format'
import { classShareBasis, HOLDINGS_WITHOUT_CASH_KO, WHOLE_WITH_CASH_KO, WITHIN_HOLDINGS_KO } from './rules'
import { standardOwner, stopOwner, type StandardState, UNKNOWN_STANDARD } from './standard'
import { pretradeStatusWord } from './status'
import type { TermSegment } from './terms'

// --- the page -------------------------------------------------------------------------------------

export const PRETRADE_TITLE_KO = '사기 전 확인'

/**
 * The intro with its words as terms (plan L §2, lead review: one short line on the first screen):
 * `넣을 금액이 기준(비중·손절선·평균단가) 안에 있는지 계산해요.` "기준", not "내 기준": until the user
 * picks one it is the default. The not-advice line is said once, at the bottom (`PRETRADE_FOOTER_KO`).
 */
export const PRETRADE_WHAT_SEGMENTS: readonly TermSegment[] = [
  '넣을 금액이 기준(',
  { term: 'weight' },
  '·',
  { term: 'stop-loss-line' },
  '·',
  { term: 'average-cost' },
  ') 안에 있는지 계산해요.',
]

export const PRETRADE_NOTHING_SAVED_KO ='계산만 하고 아무것도 저장하거나 주문하지 않아요.'

export const PRETRADE_EMPTY_KO = '종목과 금액을 넣고 확인을 누르면 여기에 결과가 나와요.'

/** The page's one not-advice line, at the bottom. */
export const PRETRADE_FOOTER_KO = '계산만 하는 도구이며 투자 조언이 아닙니다. 수수료·세금은 빼고 계산해요.'

export const PRETRADE_RECORD_LINK_KO = '실제로 샀다면 거래에 기록'
/** After the reasons, never beside the status: looking at the standard, not loosening it. */
export const PRETRADE_POLICY_LINK_KO = '내 기준 보기'
/**
 * The room before this buy, under the symbol's cap: `지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈:
 * 1,200,000원`. Named "사기 전" because the cap line's own sentence ("산 뒤 최대까지 N원 남음") is the
 * room after the buy, smaller by the buy amount; without the name the two read as one number that
 * disagrees. "비중 기준으로": the stop-line total is not in this amount (D-042 7).
 */
export const PRETRADE_ROOM_LABEL_KO = '지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈'
/**
 * The room as a line, from the server's `room_krw` (no sentence is built from it). When the server
 * withholds the room (`room_withheld`: the symbol is under its stop line, the standard would reduce
 * it, its class or the coin total is already over), only its one sentence (`room_withheld_ko`) is
 * shown, never an amount (ISSUE-097: "더 넣을 수 있는 돈 88만원" beside "줄이기 100만원"). After the
 * amount, which limit it runs into first, in the server's words (`room_limit_ko`: `한 종목 최대
 * 비중에 먼저 닿는 금액이에요`, or `이미 …에 닿아 있어요` beside "없음"), so the amount is never read as
 * the room under the symbol's cap when the coin total or a class range is nearer.
 */
export function pretradeRoomLine(
  p: Pick<Pretrade, 'room_krw'> & Partial<Pick<Pretrade, 'room_withheld' | 'room_withheld_ko' | 'room_limit_ko'>>,
): string | undefined {
  if (p.room_withheld) return p.room_withheld_ko?.trim() || undefined
  if (p.room_krw === null || p.room_krw === undefined) return undefined
  const line = `${PRETRADE_ROOM_LABEL_KO}: ${p.room_krw > 0 ? formatKrw(p.room_krw) : '없음'}`
  const limit = p.room_limit_ko?.trim()
  return limit ? `${line} · ${limit}` : line
}
/**
 * Which standard the reasons compare with, while none was chosen (`아직 기준을 고르지 않아 기본
 * 기준(보통)과 견줬어요.`), in pieces so the page draws "기본 기준" as a term (`default-standard`).
 */
export function pretradeDefaultNoteParts(std: StandardState): { before: string; term: string; after: string } | undefined {
  if (std.saved !== false) return undefined
  return { before: '아직 기준을 고르지 않아 ', term: '기본 기준', after: `(${std.defaultLabel})과 견줬어요.` }
}
/** Cash is written in "내 기준 › 세부 조정" (plan N; the coach page before). */
export const PRETRADE_CASH_LINK_KO = '내 기준에서 현금 적기'
/** The link on the asset page that opens this check with the symbol filled in. */
export const PRETRADE_ENTRY_LINK_KO = '더 사기 전에 확인'

/** The server's bound (`PRETRADE_MAX_KRW`); the form refuses a larger amount before asking. */
export const PRETRADE_MAX_KRW = 100_000_000_000

/** Quick chips that ADD to the amount already typed. */
export const AMOUNT_CHIPS: readonly { label: string; add: number }[] = [
  { label: '+10만', add: 100_000 },
  { label: '+50만', add: 500_000 },
  { label: '+100만', add: 1_000_000 },
]

/** The page's address for a filled-in check; `amount` is just the number of won. */
export function pretradePath(symbol?: string, amountKrw?: number): string {
  const params = new URLSearchParams()
  if (symbol) params.set('symbol', symbol)
  if (amountKrw !== undefined) params.set('amount', String(amountKrw))
  const query = params.toString()
  return query ? `/pretrade?${query}` : '/pretrade'
}

// --- amount input -----------------------------------------------------------------------------------

/** Whole won from what was typed (`1,500,000` → 1500000); null for anything but digits and commas. */
export function parseAmount(text: string): number | null {
  const t = text.trim().replace(/,/g, '')
  if (!/^\d+$/.test(t)) return null
  const n = Number(t)
  return Number.isSafeInteger(n) ? n : null
}

/** What was typed with thousands separators; anything that is not a digit is dropped. */
export function formatAmountInput(text: string): string {
  const digits = text.replace(/[^\d]/g, '').replace(/^0+(?=\d)/, '')
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/**
 * The typed amount read out the way people say it, under the amount box: `990억원`,
 * `1억 2,345만 6,789원`, `150만원`, `8,500원`. Exact (no rounding to 2.10억원, no `.00`, ISSUE-096),
 * in the app's `1,234원` spelling, the same as the server's `won_ko`.
 */
export function amountReadKo(amount: number): string {
  const n = Math.round(Math.abs(amount))
  if (n < 10_000) return `${n.toLocaleString('ko-KR')}원`
  const eok = Math.floor(n / 100_000_000)
  const man = Math.floor((n % 100_000_000) / 10_000)
  const rest = n % 10_000
  const parts = [
    eok > 0 ? `${eok.toLocaleString('ko-KR')}억` : '',
    man > 0 ? `${man.toLocaleString('ko-KR')}만` : '',
    rest > 0 ? rest.toLocaleString('ko-KR') : '',
  ].filter(Boolean)
  return `${parts.join(' ')}원`
}

/** The amount after pressing a chip: what is there (blank counts as 0) plus the chip. */
export function addAmount(text: string, add: number): string {
  return formatAmountInput(String((parseAmount(text) ?? 0) + add))
}

export type PretradeInput = { symbol: string; amount: number }

/** The request for the form's text, or the Korean reason it cannot be sent. Thrown, like `formToPolicyPayload`. */
export function pretradeInput(symbolText: string, amountText: string): PretradeInput {
  const symbol = symbolText.trim().toUpperCase()
  if (!symbol) throw new Error('종목을 입력하세요 (예: 미국 주식 티커, BTC)')
  if (!/^[A-Z][A-Z0-9.-]{0,19}$/.test(symbol)) throw new Error('종목은 영문 티커로 입력하세요')
  const amount = parseAmount(amountText)
  if (amount === null) throw new Error('금액을 원 단위 숫자로 입력하세요')
  if (amount <= 0) throw new Error('금액은 0보다 커야 합니다')
  if (amount > PRETRADE_MAX_KRW) throw new Error('금액은 1,000억원 이하여야 합니다')
  return { symbol, amount }
}

/** The check a page address asks for (`?symbol=&amount=`), or undefined when it does not name a valid one. */
export function pretradeInputFromSearch(params: URLSearchParams): PretradeInput | undefined {
  const symbol = params.get('symbol')
  const amount = params.get('amount')
  if (!symbol || !amount) return undefined
  try {
    return pretradeInput(symbol, amount)
  } catch {
    return undefined
  }
}

// --- status ---------------------------------------------------------------------------------------

/** Worst first: the order of the summary line and of the chip legend. */
export const STATUS_ORDER: readonly PretradeStatus[] = ['over', 'warn', 'unknown', 'ok']

/**
 * The chip word per server code, in the app's one status vocabulary (`lib/status.ts`): the chips
 * read these, not the server's `status_label_ko`, so this page says a state with the same four
 * words as the coach. Tone comes from the same file (`STATUS_CHIP_TONE` via `FROM_PRETRADE`).
 */
export const STATUS_LABELS_KO: Record<PretradeStatus, string> = {
  over: pretradeStatusWord('over'),
  warn: pretradeStatusWord('warn'),
  unknown: pretradeStatusWord('unknown'),
  ok: pretradeStatusWord('ok'),
}

// --- what this buy does, apart from what was there already ------------------------------------------

/**
 * The lines of a check in the groups the screen draws, each in the server's order. Which group a
 * line belongs to is read from the server's fields (`already_outside`, `status`, `effect`); nothing
 * is compared here.
 * - `moved`: the buy moves the figure (towards or away from its limit) and the line was not
 *   outside already. Worst status first: this is what the page leads with.
 * - `outside`: outside the policy before the buy and not made worse by it (`already_outside`).
 * - `unknown`: could not be checked. Never folded into another group, never shown as a pass.
 * - `retargeted`: a line inside its range today that ends outside it although the buy brings it
 *   nearer or leaves it (`over`, effect `better`/`same`, not outside already). Only a first buy of
 *   a class re-sharing the targets does that; the server does not count it as made worse by the
 *   buy (`status_from_buy`), so it is not "이 매수로 달라지는 것" either. Its sentence is the
 *   server's ("목표가 다시 맞춰져 아직 허용 범위 밖…", ISSUE-113).
 * - `unchanged`: the buy leaves the figure where it was.
 */
export type PretradeGroups = Record<'moved' | 'retargeted' | 'outside' | 'unknown' | 'unchanged', PretradeItem[]>

export function groupChecks(checks: readonly PretradeItem[]): PretradeGroups {
  const groups: PretradeGroups = { moved: [], retargeted: [], outside: [], unknown: [], unchanged: [] }
  for (const item of checks) {
    if (item.already_outside) groups.outside.push(item)
    else if (item.status === 'unknown' || item.effect === 'unknown') groups.unknown.push(item)
    else if (item.status === 'over' && item.status_before === 'ok' && item.effect !== 'worse') groups.retargeted.push(item)
    else if (item.effect === 'worse' || item.effect === 'better') groups.moved.push(item)
    else groups.unchanged.push(item)
  }
  const rank = (item: PretradeItem) => STATUS_ORDER.indexOf(item.status)
  groups.moved.sort((a, b) => rank(a) - rank(b))
  return groups
}

export const PRETRADE_MOVED_TITLE_KO = '이 매수로 달라지는 것'
/**
 * The first heading inside 자세히 보기: `이 매수로 달라지는 것 3개`, or `… 2개 더` when the first
 * screen already shows some of them.
 */
export const pretradeMovedListTitle = (n: number, more = false) => `${PRETRADE_MOVED_TITLE_KO} ${n}개${more ? ' 더' : ''}`
export const PRETRADE_FIGURES_TITLE_KO = '숫자로 보면'
export const PRETRADE_NOTHING_MOVED_KO = '이 매수로 달라지는 항목이 없어요.'
export const pretradeOutsideTitle = (n: number) => `이미 기준 밖이던 것 ${n}개`
/**
 * The count is the server's and covers only the lines of this check (the bought symbol, the coin
 * total, the asset classes, the stop-line total). Other symbols above their own caps are not in
 * it, so the note says "of the lines checked here", never "everything outside my policy".
 */
export const PRETRADE_OUTSIDE_NOTE_KO =
  '여기서 확인한 항목 가운데, 이 매수 전부터 기준 밖이었고 이 매수로 더 멀어지지는 않는 것이에요. 다른 종목의 최대 비중은 여기서 보지 않아요.'
export const pretradeRetargetedTitle = (n: number) => `목표가 다시 맞춰지는 것 ${n}개`
export const PRETRADE_RETARGETED_NOTE_KO =
  '주식이나 코인을 처음 사면 목표 비중이 다시 맞춰져요. 이 매수가 기준에서 멀어지게 한 것이 아니라, 바뀐 목표와 견주면 아직 차이가 있는 거예요.'
export const pretradeUnknownTitle = (n: number) => `확인하지 못한 것 ${n}개`
export const PRETRADE_UNKNOWN_NOTE_KO = '자료가 없어 비교하지 못했어요. 기준 안이라는 뜻이 아니에요.'
export const pretradeUnchangedTitle = (n: number) => `이 매수로 달라지지 않는 것 ${n}개`

/**
 * The sentence at the top, about this buy alone (`status_from_buy`, not the overall worst): what
 * the buy itself does to the lines that could be compared. It says nothing on what to do.
 */
export function pretradeBuyVerdict(status: PretradeStatus, n?: number): string {
  // With the count of the lines drawn right under it, so the sentence and the screen agree (ISSUE-097 c).
  const count = n !== undefined && n > 0 ? ` ${n}개` : ''
  if (status === 'over') return `이 매수로 기준을 벗어나거나 기준에서 더 멀어지는 항목이${count} 있어요.`
  if (status === 'warn') return `이 매수로 한도에 가까워지는 항목이${count} 있어요.`
  if (status === 'unknown') return '이 매수가 바꾸는 것을 확인하지 못했어요.'
  return '이 매수 때문에 기준을 벗어나거나 한도에 가까워지는 항목은 없어요.'
}

export const PRETRADE_MORE_TITLE_KO = '자세히 보기'

/**
 * The summary of the one fold that holds everything but the first screen, named by what is in it
 * (ISSUE-097 c: "확인하지 못한 것 1개" over a fold holding four "기준 넘음"): `자세히 보기 · 기준 넘는 것
 * 2개 더 · 확인하지 못한 것 1개`. Counted from the very groups the fold draws (`foldGroups`), so the
 * label and the contents cannot disagree; "더" only when the first screen already shows some.
 */
export function pretradeMoreSummary(fold: PretradeGroups, shownOnFirstScreen: number): string {
  const inFold = [...fold.moved, ...fold.outside, ...fold.unchanged]
  const over = inFold.filter((i) => i.status === 'over').length
  const parts = [
    PRETRADE_MORE_TITLE_KO,
    over > 0 ? `기준 넘는 것 ${over}개${shownOnFirstScreen > 0 ? ' 더' : ''}` : '',
    fold.retargeted.length > 0 ? pretradeRetargetedTitle(fold.retargeted.length) : '',
    fold.unknown.length > 0 ? pretradeUnknownTitle(fold.unknown.length) : '',
  ].filter(Boolean)
  return parts.join(' · ')
}

const STATUS_RANK: Record<PretradeStatus, number> = { ok: 0, unknown: 1, warn: 2, over: 3 }

/**
 * The lines the first screen shows, outside every fold (ISSUE-097): every line this buy makes
 * worse at the level of `status_from_buy` (all of them, not one), and the "already under the stop
 * line" line whenever there is one. Server order; read from the server's fields only. Empty when the
 * buy makes nothing worse (then the first screen says where the symbol ends up instead).
 */
export function pretradeBuyLines(p: Pick<Pretrade, 'checks' | 'status_from_buy'>): PretradeItem[] {
  // The server's own rule for `status_from_buy`: effect "worse", or with no direction known a
  // status raised by the buy. A line the buy brings nearer is never one (ISSUE-113: a class line
  // that ends outside only because the targets were re-shared).
  const fromBuy = p.checks.filter(
    (c) =>
      c.status !== 'unknown' &&
      (c.effect === 'worse' || (c.effect === 'unknown' && STATUS_RANK[c.status] > STATUS_RANK[c.status_before])),
  )
  const atLevel =
    p.status_from_buy === 'over' || p.status_from_buy === 'warn' ? fromBuy.filter((c) => c.status === p.status_from_buy) : []
  const stop = p.checks.find((c) => c.code === 'below_stop')
  return stop && !atLevel.includes(stop) ? [stop, ...atLevel] : atLevel
}

/** The fold's groups: everything but the lines already on the first screen. */
export function foldGroups(groups: PretradeGroups, shown: readonly PretradeItem[]): PretradeGroups {
  const keep = (items: PretradeItem[]) => items.filter((i) => !shown.includes(i))
  return {
    moved: keep(groups.moved),
    retargeted: keep(groups.retargeted),
    outside: keep(groups.outside),
    unknown: keep(groups.unknown),
    unchanged: keep(groups.unchanged),
  }
}

/**
 * The line the first screen explains: among the lines this buy makes worse (the server's own rule
 * for `status_from_buy`: effect "worse" or a status raised by the buy), the first whose status is
 * `status_from_buy`. When the buy makes nothing worse, the symbol's own weight line, so the reader
 * still sees where the symbol ends up. Read from the server's fields; nothing is compared here
 * beyond picking.
 */
export function pretradeReasonLine(p: Pick<Pretrade, 'checks' | 'status_from_buy'>): PretradeItem | undefined {
  return pretradeBuyLines(p)[0] ?? p.checks.find((c) => c.code === 'position_cap')
}

/**
 * That line in one plain sentence with its own name for each number, e.g. `사면 AAA 비중이
 * 전체의 30.5%가 돼요. 내가 정한 한 종목 최대 비중은 20%예요.` The numbers are the server's
 * (`value`, `limit`); a line without them (cash, below the stop line, anything unexpected) is the
 * server's sentence as given. No "%포인트" here: the allowed band is in 자세히 보기.
 */
export function pretradeReason(
  p: Pick<Pretrade, 'checks' | 'status_from_buy' | 'classes'> & Partial<Pick<Pretrade, 'total_risk_left_out' | 'cash_before_krw'>>,
  std: StandardState = UNKNOWN_STANDARD,
): string | undefined {
  const item = pretradeReasonLine(p)
  return item ? pretradeItemSentence(item, p, std) : undefined
}

/**
 * One line of the check in one plain sentence, each number with its own name (see `pretradeReason`).
 * With cash written down (`cash_before_krw`) each share names its whole (ISSUE-125): the symbol and
 * coin weights count that cash, the class weights only when the answer has a cash row to compare,
 * the stop-line total never.
 */
export function pretradeItemSentence(
  item: PretradeItem,
  p: Pick<Pretrade, 'classes'> & Partial<Pick<Pretrade, 'total_risk_left_out' | 'cash_before_krw'>>,
  std: StandardState = UNKNOWN_STANDARD,
): string {
  const { value, limit } = item
  if (value === null || limit === null) return item.detail_ko
  const withCash = (p.cash_before_krw ?? 0) > 0
  const whole = withCash ? WHOLE_WITH_CASH_KO : '전체'
  // "내가 정한" only once the user chose a standard; before that it is the default's.
  const owner = standardOwner(std)
  if (item.code === 'position_cap') {
    const symbol = displaySymbol(item.subject ?? '')
    return `사면 ${symbol} 비중이 ${whole}의 ${pct1(value)}가 돼요. ${owner}한 종목 최대 비중은 ${pctG(limit)}예요.`
  }
  if (item.code === 'crypto_cap') {
    return `사면 코인 전체가 ${whole}의 ${pct1(value)}가 돼요. ${owner}코인 전체 최대 비중은 ${pctG(limit)}예요.`
  }
  if (item.code === 'class_drift') {
    const label = p.classes.find((c) => c.asset_class === item.subject)?.label_ko
    if (!label) return item.detail_ko
    const cashCompared = p.classes.some((c) => c.asset_class === 'cash' && c.after_pct !== null)
    const basis = classShareBasis(withCash, cashCompared)
    const now = basis === 'holdings' ? `사면 ${WITHIN_HOLDINGS_KO} ${label}이` : `사면 ${label}이 ${whole}의`
    return `${now} ${pct1(value)}가 돼요. ${owner}${label} 목표 비중은 ${pctG(limit)}예요.`
  }
  if (item.code === 'total_risk') {
    // Holdings already under their stop lines are not in the total (ISSUE-114); the server's
    // own sentence on the row starts the same way.
    const who = stopTotalSubject(p.total_risk_left_out)
    return `${who} 손절선까지 내려가면 ${withCash ? HOLDINGS_WITHOUT_CASH_KO : '평가액'}의 ${pct1(value)}를 잃게 돼요. ${owner}한도는 ${pctG(limit)}예요.`
  }
  return item.detail_ko
}

/**
 * Who the stop-line total counts: `가진 종목이 모두`, or with holdings already under their stop
 * lines left out (`total_risk_left_out`, ISSUE-114) `손절선 아래 2종목은 빼고, 나머지가 모두`. Shared
 * with the home's line on the same total.
 */
export function stopTotalSubject(leftOut: number | undefined): string {
  return leftOut && leftOut > 0 ? `손절선 아래 ${leftOut}종목은 빼고, 나머지가 모두` : '가진 종목이 모두'
}

/** What the fold of unchanged lines holds, so a line near its limit is not hidden behind a bare count. */
export function pretradeUnchangedNote(items: readonly PretradeItem[]): string {
  const parts = STATUS_ORDER.filter((s) => s !== 'ok')
    .map((s) => [s, items.filter((i) => i.status === s).length] as const)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => `${STATUS_LABELS_KO[s]} ${n}개`)
  return parts.length === 0 ? `모두 ${STATUS_LABELS_KO.ok}` : `${parts.join(' · ')} 포함`
}

// --- one row per check ------------------------------------------------------------------------------

const pct1 = (v: number) => `${v.toFixed(1)}%`
const pctG = (v: number) => `${Math.round(v * 100) / 100}%`

/** The row's key: `class_drift` appears once per asset class, so the code alone is not unique. */
export const checkKey = (item: Pick<PretradeItem, 'code' | 'subject'>) => `${item.code}:${item.subject ?? ''}`

/** `한 종목 최대 비중 · AAA`, `주식·코인·현금 목표 비중 · 주식`: the server's label, with whose line it is. */
export function checkName(item: PretradeItem, p: Pick<Pretrade, 'classes'>): string {
  if ((item.code === 'position_cap' || item.code === 'below_stop') && item.subject) {
    return `${item.label_ko} · ${displaySymbol(item.subject)}`
  }
  if (item.code === 'class_drift') {
    const cls = p.classes.find((c) => c.asset_class === item.subject)
    return cls ? `${item.label_ko} · ${cls.label_ko}` : item.label_ko
  }
  return item.label_ko
}

/**
 * The row's figure and what it is measured against, e.g. `{ value: '23.4%', against: '최대 20%' }`.
 * Percent for the caps, the class targets and the stop-line total; won for cash (the buy against
 * the cash on record). A missing figure is a dash, never a zero.
 */
export function checkFigure(item: PretradeItem): { value: string; against: string } | undefined {
  // Being under the stop line has no figure: the server's sentence (with the won prices) is it.
  if (item.code === 'below_stop') return undefined
  if (item.code === 'cash') {
    return {
      value: item.value === null ? '—' : formatKrwShort(item.value),
      against: item.limit === null ? '현금 기록 없음' : `현금 ${formatKrwShort(item.limit)}`,
    }
  }
  // "최대", the word the server's sentence on the same row uses (ISSUE-118), never "상한".
  const word = item.code === 'class_drift' ? '목표' : '최대'
  return {
    value: item.value === null ? '—' : pct1(item.value),
    against: item.limit === null ? `${word} 없음` : `${word} ${pctG(item.limit)}`,
  }
}

/** The same figure before the buy, from the answer's own fields; undefined where there is none (cash). */
function checkBefore(item: PretradeItem, p: Pretrade): number | null | undefined {
  if (item.code === 'position_cap') return p.weight_before_pct
  if (item.code === 'crypto_cap') return p.crypto_before_pct
  if (item.code === 'class_drift') return p.classes.find((c) => c.asset_class === item.subject)?.before_pct
  if (item.code === 'total_risk') return p.total_risk_before_pct
  return undefined
}

/**
 * The figure of a line the buy moves, as `15.0% → 23.4%` (today → after the buy) beside its limit.
 * Both ends are the server's numbers; a line without a "before" keeps the plain figure.
 */
export function checkChange(item: PretradeItem, p: Pretrade): { value: string; against: string } | undefined {
  const figure = checkFigure(item)
  const before = checkBefore(item, p)
  if (!figure || before === null || before === undefined || item.value === null) return figure
  return { value: `${pct1(before)} → ${figure.value}`, against: figure.against }
}

// --- named figures ----------------------------------------------------------------------------------

export type PretradeFigure = {
  key: string
  label: string
  value: string
  /** Small print under the value: the limit, the basis, the price used. */
  note?: string
}

export const PRETRADE_BASIS_TITLE_KO = '계산 기준'

/**
 * The small print under "계산 기준" inside 자세히 보기: the server's headline first ("점검 기준과 사고
 * 난 뒤 모습의 차이예요. 예측이 아니고, 주문은 내지 않습니다." — said nowhere else on the page), then
 * the server's caveats, each printed once. The not-advice line is left out: the page says it once,
 * at the bottom (`PRETRADE_FOOTER_KO`).
 */
export function pretradeNotes(p: Pick<Pretrade, 'headline_ko' | 'disclaimer_ko' | 'caveats' | 'line_notes_ko'>): {
  visible: string[]
  more: string[]
} {
  // A caveat about one line (an old cash record, symbols the rule check skipped) is printed
  // beside that line (`lineNotes`), so it is not repeated in the small print.
  const beside = new Set(Object.values(p.line_notes_ko ?? {}).flat())
  const notes = [p.headline_ko, ...p.caveats].filter((c) => c && c !== p.disclaimer_ko && !beside.has(c))
  return { visible: [], more: [...new Set(notes)] }
}

/**
 * The server's caveats about one line of the check, keyed by its code: `cash` (the cash record
 * is older than 30 days) and `total_risk` (the rule check skipped symbols, so the stop-line total
 * may be low). Shown under that line wherever it is drawn; never reworded.
 */
export function lineNotes(p: Pick<Pretrade, 'line_notes_ko'>, code: string): string[] {
  return p.line_notes_ko?.[code] ?? []
}

const qtyUnit = (p: Pick<Pretrade, 'asset_class'>) => (p.asset_class === 'crypto' ? '개' : '주')

function priceText(p: Pick<Pretrade, 'currency' | 'price' | 'price_krw'>): string {
  return p.currency === 'KRW' ? formatKrw(p.price_krw) : `${formatUsd(p.price)} (${formatKrw(p.price_krw)})`
}

/** A quantity short enough to read: 4 significant decimals for coins, 2 for shares. */
function approxQty(p: Pick<Pretrade, 'asset_class' | 'approx_qty'>): string {
  const digits = p.asset_class === 'crypto' ? 6 : 2
  return formatQty(Number(p.approx_qty.toFixed(digits)))
}

/**
 * The numbers the check rows do not already say, each with its name and each said once: how much
 * more of this symbol fits under its cap as things stand today, what this buy loses at its stop
 * line, roughly how many units, and whether the symbol is new. The weights, the stop-line total
 * and cash are on their own rows above and are not repeated here.
 *
 * The room is the one from before the buy (`room_krw`). How this buy compares with it is the
 * server's sentence on the `position_cap` row; it is not reworded here, because what is left after
 * the buy is not "won above the cap" (new money grows the total too).
 */
/**
 * "이 종목의 지난 가격" (plan L, part B): what this symbol's past closes say about this amount,
 * in the server's sentences (`price_facts.sentences_ko`, shown as given; the server also writes
 * the period and the caveats). Past facts, so plain ink: no gain/loss colour, no arrow.
 */
export const PRICE_FACTS_TITLE_KO = '이 종목의 지난 가격'
/** `11월 25일 종가까지`. */
export const priceFactsAsOf = (date: string) => `${date} 종가까지`

export const BUY_RISK_LABEL_KO = '손절선까지 내려가면 잃는 금액'
export const BELOW_STOP_VALUE_KO = '지금 이미 손절선 아래'

/**
 * What this buy adds to the loss at the stop line, as the server found it (`buy_risk_basis`):
 * for a symbol not held, the buy × my stop line; for a held one, the stop line moved with the
 * average cost after the buy. A held symbol already under its stop line gets the server's
 * sentence itself (the `below_stop` line, else the stop-line row) instead of a number ("0원"
 * would read as "no risk"); it never points at another line, which may be folded away. With no
 * figure at all (no stop line for that symbol) the row is left out.
 */
function buyRiskFigure(p: Pretrade, std: StandardState): PretradeFigure[] {
  if (p.below_stop_before) {
    // The "already under the stop line" sentence is on the first screen (`pretradeBuyLines`): it is
    // not said a second time here (ISSUE-097 e). Without that line, the stop-line total's sentence.
    const below = p.checks.some((c) => c.code === 'below_stop')
    const note = below ? undefined : p.checks.find((c) => c.code === 'total_risk')?.detail_ko
    return [{ key: 'buy_risk', label: BUY_RISK_LABEL_KO, value: BELOW_STOP_VALUE_KO, note }]
  }
  if (p.buy_risk_krw === null || p.buy_risk_krw === undefined) return []
  const stop = `${stopOwner(std)}손절선`
  const note =
    p.buy_risk_basis === 'rule_check'
      ? // Not "… 손절선 기준": with the default's owner that read "기본 기준의 손절선 기준" (ISSUE-085).
        `산 뒤 평균단가로 다시 잡은 ${stop}으로 계산`
      : `이 매수분 × ${stop} −${pctG(p.cut_loss_pct)}`
  return [{ key: 'buy_risk', label: BUY_RISK_LABEL_KO, value: formatKrw(p.buy_risk_krw), note }]
}

/**
 * The named figures inside 자세히 보기. The room before the buy is on the first screen
 * (`pretradeRoomLine`), so it is not repeated here.
 */
export function pretradeFigures(p: Pretrade, std: StandardState = UNKNOWN_STANDARD): PretradeFigure[] {
  const figures: PretradeFigure[] = [
    ...buyRiskFigure(p, std),
    {
      key: 'qty',
      label: '이 금액으로 사는 수량',
      value: `약 ${approxQty(p)}${qtyUnit(p)}`,
      note: `현재가 ${priceText(p)} · 수수료 미포함`,
    },
    {
      key: 'new',
      label: '처음 사는 종목인가요',
      value: p.is_new_symbol ? '네, 처음이에요' : '아니요, 보유 중이에요',
      note: `사면 보유 ${p.holdings_after}종목`,
    },
  ]
  return figures
}

// --- which holding makes the swing ---------------------------------------------------------------------

export const SWING_SHARE_TITLE_KO = '어느 종목이 흔들림을 만드나'

export const SWING_SHARE_INTRO_KO =
  '내 자산이 오르내린 폭을 종목별로 나눈 몫이에요. 몫은 모두 더하면 100%이고, 비중은 현금을 뺀 지금 가치 기준이에요.'

export const SWING_NEGATIVE_KO = '다른 종목과 반대로 움직여 전체 흔들림을 줄였어요'

/** Under a row whose share is above 100%: the bar stops at the end of its track, the number does not. */
export const SWING_CLIPPED_KO = '몫이 100%를 넘어 막대는 끝까지만 그렸어요. 숫자가 실제 값이에요.'

/**
 * Said instead of the mismatch sentence when holdings offset each other (a share above 100% always
 * comes with one below 0%): the numbers look odd unless that is said first.
 */
export const SWING_OFFSET_KO =
  '서로 반대로 움직인 종목이 있어, 한쪽 몫은 100%를 넘고 다른 쪽은 0%보다 작아요. 모두 더하면 100%예요.'

/** The bar's drawn width in percent of its track: the true share, cut to 0–100 so it never leaves the card. */
export function swingBarWidth(sharePct: number, scale: number): number {
  if (!Number.isFinite(sharePct) || !Number.isFinite(scale) || scale <= 0) return 0
  return (Math.min(Math.max(sharePct, 0), scale) * 100) / scale
}

/** One scale for every row's bar and tick: the largest share or weight, never past 100%. */
export function swingScale(items: readonly Pick<CoachContribution, 'contribution_pct' | 'invested_weight_pct'>[]): number {
  return Math.min(100, Math.max(1, ...items.map((i) => Math.max(i.contribution_pct, i.invested_weight_pct))))
}

export const PAST_ONLY_KO = '과거 구간으로 계산한 값이며, 과거는 미래를 보장하지 않습니다.'

/** What the row's two marks are: the bar and the tick are never left to be guessed. */
export const SWING_BAR_KEY_KO = '막대는 흔들림 몫, 세로선은 지금 비중이에요.'

export const SWING_WINDOW_LABEL_KO = '흔들림 몫을 계산한 기간'

/** Why a window has no shares, as the server said it. */
export function swingReason(c: Pick<CoachContributions, 'usable' | 'reason'> | undefined): string | undefined {
  if (!c) return '과거 변동 자료가 없어요.'
  return c.usable ? undefined : `계산하지 못했어요: ${c.reason ?? '자료 부족'}`
}

/** `나머지 4종목 보기`: the fold under the largest shares. */
export const swingRestLabel = (n: number) => `나머지 ${n}종목 보기`

/** The link on the asset page of a symbol that is not held yet. */
export const PRETRADE_ENTRY_NEW_LINK_KO = '사기 전에 확인'

/** `지난 1년 (250일) 기준`. */
export function swingWindowPhrase(name: string, c: Pick<CoachContributions, 'rows'>): string {
  return `지난 ${windowLabel(name)} (${c.rows}일) 기준`
}

/**
 * `지금 비중 10.0% · 흔들림 몫 25.0%`: both of the invested part, so the two can be read side by
 * side. "지금 비중" is the one name a weight has where it is an input of a calculation (ISSUE-104):
 * here, in "비중 맞추기" and in "비중을 바꿔 보면".
 */
export function sharePhrase(i: Pick<CoachContribution, 'invested_weight_pct' | 'contribution_pct'>): string {
  return `${NOW_WEIGHT_KO} ${pct1(i.invested_weight_pct)} · 흔들림 몫 ${signedPct(i.contribution_pct)}`
}

/** The name of today's weight where it is an input of a calculation (swing share, rebalance, what-if). */
export const NOW_WEIGHT_KO = '지금 비중'

const signedPct = (v: number) => `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}%`

/**
 * The widest gap between weight and share, in plain words: `AAA는 비중은 10%인데 흔들림의 25%를
 * 만들어요.` Only said when a holding's share is at least 5 points above its weight; otherwise the
 * shares follow the weights and the sentence says so. A description of the past window, with no
 * word on what to do about it.
 */
export function mismatchPhrase(items: readonly CoachContribution[]): string | undefined {
  if (items.length === 0) return undefined
  if (items.length === 1) return `${displaySymbol(items[0].symbol)} 하나뿐이라 흔들림이 모두 이 종목에서 나와요.`
  if (items.some((i) => i.contribution_pct > 100)) return SWING_OFFSET_KO
  const top = [...items].sort(
    (a, b) => b.contribution_pct - b.invested_weight_pct - (a.contribution_pct - a.invested_weight_pct),
  )[0]
  const gap = top.contribution_pct - top.invested_weight_pct
  if (gap < 5) return '종목마다 흔들림 몫이 지금 비중과 비슷해요.'
  return `${displaySymbol(top.symbol)}는 지금 비중은 ${Math.round(top.invested_weight_pct)}%인데 흔들림의 ${Math.round(top.contribution_pct)}%를 만들어요.`
}

/** `AAA (이력 35일)`: a holding left out of the window for a short history. Never given a share. */
export function excludedPhrase(excluded: CoachContributions['excluded']): string | undefined {
  if (excluded.length === 0) return undefined
  const names = excluded.map((e) => `${displaySymbol(e.symbol)} (이력 ${e.bars}일)`).join(', ')
  return `이력이 짧아 몫을 계산하지 않은 종목: ${names}. 남은 종목이 가진 종목 전체를 대신한 것으로 계산했어요.`
}

// --- what-if weights ------------------------------------------------------------------------------------

export const WHAT_IF_TITLE_KO = '비중을 바꿔 보면'

export const WHAT_IF_FIXED_KO =
  '과거 구간을 그 비중으로 다시 지나 본 값이에요. 수익이 아니라 흔들림만 비교합니다. 어떤 비중이 좋은지는 말하지 않아요.'

export const WHAT_IF_RECALC_KO = '다시 계산'

/** Form text per symbol; every value is what the user typed. */
export type WhatIfForm = Record<string, string>

const WEIGHT = /^\d+(\.\d+)?$/

/** A typed weight as a number, or null while it is not one (blank counts as 0). */
export function parseWeight(text: string): number | null {
  const t = text.trim()
  if (t === '') return 0
  if (!WEIGHT.test(t)) return null
  return Number(t)
}

/** Sum of the typed weights, or null while one of them is not a number. */
export function whatIfSum(form: WhatIfForm): number | null {
  let sum = 0
  for (const text of Object.values(form)) {
    const w = parseWeight(text)
    if (w === null) return null
    sum += w
  }
  return sum
}

const round2 = (v: number) => Math.round(v * 100) / 100

/** `합계 80% · 나머지 20%는 현금으로 계산`, or what is wrong with the sum. */
export function whatIfSumPhrase(sum: number | null): { text: string; ok: boolean } {
  if (sum === null) return { text: '비중은 0 이상의 숫자로 적어 주세요', ok: false }
  if (sum > 100 + 1e-6) return { text: `합계 ${round2(sum)}% · 100%를 넘을 수 없어요`, ok: false }
  if (sum <= 0) return { text: '합계 0% · 비중이 0보다 큰 종목이 하나는 있어야 해요', ok: false }
  return { text: `합계 ${round2(sum)}% · 나머지 ${round2(Math.max(100 - sum, 0))}%는 현금으로 계산`, ok: true }
}

/**
 * Today's weights as form text, two decimals at most, adding up to today's total. Each weight is
 * cut, not rounded (twenty weights rounded up could add to 100.03 and the untouched form would be
 * refused as "over 100"), and the hundredths lost by cutting go to the largest weight. Without
 * that the untouched form read "합계 99.97% · 나머지 0.03%는 현금" for a book with no cash, and
 * pressing 다시 계산 on it showed figures a shade off today's.
 */
export function weightsToForm(weights: readonly { symbol: string; weight_pct: number }[]): WhatIfForm {
  const cut = weights.map((w) => Math.floor(w.weight_pct * 100 + 1e-9))
  const total = Math.min(10_000, Math.round(weights.reduce((sum, w) => sum + w.weight_pct, 0) * 100))
  const lost = total - cut.reduce((sum, c) => sum + c, 0)
  if (lost > 0 && cut.length > 0) cut[cut.indexOf(Math.max(...cut))] += lost
  return Object.fromEntries(weights.map((w, i) => [w.symbol, String(cut[i] / 100)]))
}

/** True while the typed weights are not the ones the figures on screen were computed with. */
export function whatIfDirty(symbols: readonly string[], form: WhatIfForm, computed: WhatIfInput | undefined): boolean {
  if (!computed) return false
  if (symbols.length !== computed.symbols.length) return true
  return symbols.some((s, i) => computed.symbols[i] !== s || parseWeight(form[s] ?? '') !== computed.weights[i])
}

/** The request for the typed weights, in the order of `symbols`; throws the Korean reason when it cannot be sent. */
export function whatIfInput(symbols: readonly string[], form: WhatIfForm): WhatIfInput {
  const sum = whatIfSumPhrase(whatIfSum(Object.fromEntries(symbols.map((s) => [s, form[s] ?? '']))))
  if (!sum.ok) throw new Error(sum.text)
  return { symbols: [...symbols], weights: symbols.map((s) => parseWeight(form[s] ?? '') ?? 0) }
}

/** A figure of one mix with its small print. A missing figure is a dash with the reason, never a 0. */
export type WhatIfFigure = { value: string; sub?: string }

/** Why a side has no figure, as the server said it. */
export function whatIfReason(side: WhatIfSide): string | undefined {
  return side.usable ? undefined : `계산하지 못했어요: ${side.reason ?? '자료 부족'}`
}

/** `±1,234만원` with `연 ±24.5%` under it: how far that mix usually moved in a year. */
export function whatIfSwing(side: WhatIfSide): WhatIfFigure {
  if (!side.usable) return { value: '—', sub: whatIfReason(side) }
  return { value: `±${formatKrwShort(side.swing_1sigma_krw)}`, sub: `연 ±${pct1(side.annual_vol_pct)}` }
}

/** `−18.2%` with its dates: the deepest fall of that mix over the window. No colour, no arrow. */
export function whatIfDrawdown(side: WhatIfSide): WhatIfFigure {
  if (!side.usable) return { value: '—', sub: whatIfReason(side) }
  const span =
    side.drawdown_trough === null
      ? undefined
      : side.peak_at_window_start || side.drawdown_peak === null
        ? `기간 시작부터 ${formatDate(side.drawdown_trough)}까지`
        : `${formatDate(side.drawdown_peak)} → ${formatDate(side.drawdown_trough)}`
  return { value: `−${pct1(side.max_drawdown_pct)}`, sub: span }
}

export const WHAT_IF_ROW_LABELS_KO = {
  swing: '1년에 보통 이만큼 오르내렸어요',
  drawdown: '가장 깊은 하락',
  current: '지금 비중',
  whatIf: '바꾼 비중',
} as const

/** `지난 1년` as a table heading. */
export const whatIfWindowTitle = (name: string) => `지난 ${windowLabel(name)}`

/** `지금은 투자 80% · 현금 20%, 바꾼 비중은 투자 60% · 현금 40%로 계산했어요.` */
export function whatIfMixPhrase(
  r: Pick<WhatIf, 'invested_pct' | 'cash_pct' | 'current_invested_pct' | 'current_cash_pct'>,
): string {
  const mix = (invested: number, cash: number) => `투자 ${round2(invested)}% · 현금 ${round2(cash)}%`
  return `지금은 ${mix(r.current_invested_pct, r.current_cash_pct)}, 바꾼 비중은 ${mix(r.invested_pct, r.cash_pct)}로 계산했어요.`
}

export const WHAT_IF_DIRTY_KO = '비중을 고쳤어요. 다시 계산을 누르면 아래 숫자에 반영돼요.'
export const WHAT_IF_RESET_KO = '지금 비중으로 되돌리기'
export const WHAT_IF_START_KO = '비중을 고친 뒤 다시 계산을 누르면 지금 비중과 나란히 보여 드려요.'
