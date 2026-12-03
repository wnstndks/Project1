/**
 * Wording and form helpers for the buy-more / stop-loss rule checks (plan G, D-027).
 *
 * A rule check is the result of the user's own rules, not a forecast and not a trading signal.
 * Nothing here computes a level or a probability: levels, distances and probability text come
 * from `/api/rules/check` as they are. This module only turns them into sentences and turns the
 * settings form into the request body.
 */
import type { RuleCheck, RuleCheckAll, RuleSettings, RuleSettingsInput } from '../api/client'
import { isReadableKorean } from './errorText'
import { formatKrw, formatPct, formatUsd } from './format'
import { defaultStandardName, type StandardState, UNKNOWN_STANDARD } from './standard'

export type RuleStatus = 'cut' | 'add' | 'hold'

/**
 * The trigger the backend raises when the price is at or under the average-cost stop line
 * (평균단가 −X%). Only a fallback now: `below_stop` decides the amber chip. Which triggers fired
 * is the backend's verdict; nothing here re-checks a price.
 */
export const STOP_LINE_CODE = 'cut_loss'

/**
 * What a rule check amounts to on a chip:
 * - `stop`: the server's `below_stop` — the price is at or under the one stop line shown
 *   (`levels.cut_price`, whichever basis set it) and below the average cost: the one that is a
 *   warning;
 * - `trend`: any other sell review (off its recent high while in profit, under the 60-day
 *   average);
 * - `add`: a buy-more review; `hold`: nothing fired.
 */
export type RuleChipKind = 'stop' | 'trend' | 'add' | 'hold'

/** The fields of a check a chip reads. Only `status` is certain; the rest may be absent in old fixtures. */
export type RuleChipInput = {
  status: string
  chip_ko?: string
  label_ko?: string
  triggers?: { code: string }[]
  below_stop?: boolean
}

/**
 * `below_stop` is the server's verdict and the only thing that makes a chip (and every count of
 * them: home, coach checklist, /learn) "손절선 아래". A check without the field (a fixture from
 * before it existed) falls back to the stop-line trigger, which implies it.
 */
export function ruleChipKind(check: Pick<RuleChipInput, 'status' | 'triggers' | 'below_stop'>): RuleChipKind {
  const belowStop =
    check.below_stop ?? (check.status === 'cut' && (check.triggers ?? []).some((t) => t.code === STOP_LINE_CODE))
  if (belowStop) return 'stop'
  if (check.status === 'cut') return 'trend'
  return check.status === 'add' ? 'add' : 'hold'
}

/**
 * Only the stop line is amber. A trend review is a quiet gray like hold: nine identical amber
 * chips said nothing, and the words tell the two grays apart. A buy-more review is the accent
 * (a 10% tint rather than `accent-soft`, which misses 4.5:1 in the dark theme). Red and blue are
 * left to gains and losses, which a rule check is not.
 */
const CHIP_TONE: Record<RuleChipKind, string> = {
  stop: 'bg-warn-soft text-warn',
  trend: 'bg-fill text-ink-2',
  add: 'bg-accent/10 text-accent',
  hold: 'bg-fill text-ink-2',
}

/**
 * Chip words when a check carries none of its own. The backend's `label_ko` names the fact that
 * fired (`strategy/rules.py`: 손절선 아래 / 고점에서 내려옴 / 60일 평균 아래); without it a trend
 * review falls back to the backend's one-size sell words (`SELL_CHIP_KO`), which are true for both.
 */
const CHIP_FALLBACK: Record<RuleChipKind, string> = {
  stop: '손절선 아래',
  trend: '팔지 다시 볼 때',
  add: '더 살지 볼 때',
  hold: '그대로 두기',
}

/** `A · B` → `A`: the backend's own words, cut at the first separator (older labels had one). */
function shortLabel(label: string | undefined): string | undefined {
  return label?.split(' · ')[0].trim() || undefined
}

/**
 * The chip for one check, the same in the holdings list, the asset page and the rules page.
 * A sell review is worded by the backend's `label_ko` (손절선 아래 / 고점에서 내려옴 / 60일 평균
 * 아래), not by its one-size `chip_ko` (팔지 다시 볼 때); buy-more and hold keep `chip_ko`. The text
 * carries the meaning, so colour is never the only cue. Only the stop line is amber (D-037).
 */
export function ruleChip(check: RuleChipInput): { kind: RuleChipKind; label: string; className: string } {
  const kind = ruleChipKind(check)
  const words = kind === 'stop' || kind === 'trend' ? shortLabel(check.label_ko) : check.chip_ko?.trim() || undefined
  return { kind, label: words ?? CHIP_FALLBACK[kind], className: CHIP_TONE[kind] }
}

/** Holdings under one kind of review, named by the words their chips carry. */
export type ReviewGroup = { kind: Exclude<RuleChipKind, 'hold'>; label: string; count: number }

/**
 * The holdings under review, counted by the words on their chips, most pressing first: past
 * the stop line (손절선 아래), then the trend-only reviews as the chips word them (고점에서
 * 내려옴, 60일 평균 아래), then buy-more (더 살지 볼 때). Holdings nothing fired for are
 * left out. This is the one place a screen counts reviews from: the home row and the coach
 * checklist both read it, so "손절선 아래 N종목" is the same number wherever it is written and a
 * count always carries the same words as the chips it adds up (ISSUE-064).
 * Within the trend reviews the larger group comes first, then by name, so the order is stable.
 */
export function reviewGroups(checks: RuleChipInput[]): ReviewGroup[] {
  const kinds: ReviewGroup['kind'][] = ['stop', 'trend', 'add']
  return kinds.flatMap((kind) => {
    const groups: ReviewGroup[] = []
    for (const check of checks) {
      const chip = ruleChip(check)
      if (chip.kind !== kind) continue
      const group = groups.find((g) => g.label === chip.label)
      if (group) group.count += 1
      else groups.push({ kind, label: chip.label, count: 1 })
    }
    return groups.sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, 'ko'))
  })
}

/** `손절선 아래 3종목`: one group as the screens write it. */
export function reviewGroupPhrase(group: Pick<ReviewGroup, 'label' | 'count'>): string {
  return `${group.label} ${group.count}종목`
}

/**
 * `total_risk_pct_equity` as a sentence. The backend takes, for each holding,
 * max(price − stop price, 0) × quantity (`risk_amount`, strategy/rules.py) and adds up the
 * shares of equity (services/rules.py): what would still be lost between today's price and each
 * stop. A holding already at or under its stop adds nothing, so this is the further loss from
 * here, not the loss since purchase; the sentence says "더" so it is not read as a total.
 */
export function stopDistancePhrase(pct: number): string {
  return `손절선까지 다 내리면 총자산의 ${pct.toFixed(1)}%를 더 잃어요`
}

/** The long form of what `stopDistancePhrase` counts, for where there is room (the rules page). */
export const STOP_DISTANCE_NOTE_KO =
  '지금 가격에서 각 종목의 손절선까지 내려갈 때의 손실만 더한 값이에요. 이미 손절선 아래인 종목은 0으로 셉니다.'

/** The names of the two stop levels on a holding: the stop line, and the one from the recent high. */
export const STOP_LINE_KO = '손절선'
/** Named after the chip's "고점에서 내려옴" so the card has one name for it. */
export const TRAILING_STOP_LINE_KO = '고점 기준 손절선'
/** `20일 평균 가격`: a moving average in everyday words. */
export const maPriceKo = (days: number) => `${days}일 평균 가격`
/** "추매" spelled out for the beginner's asset page. */
export const NEXT_ADD_PRICE_KO = '다음 추가 매수 가격'
/** `추가 매수 1/2번째 · 평균단가보다 5% 낮을 때 · 20일 평균 가격 위일 때만`, or the count when all are used. */
export function addStepPhrase(
  check: Pick<RuleCheck, 'levels' | 'rule' | 'add_steps_done'>,
): string {
  const { levels, rule } = check
  const head =
    levels.next_add_step !== null
      ? `추가 매수 ${levels.next_add_step}/${rule.add_max_steps}번째 · 평균단가보다 ${Number((rule.add_step_pct * levels.next_add_step).toFixed(2))}% 낮을 때`
      : `추가 매수 ${check.add_steps_done}번 했어요`
  return rule.add_requires_above_ma_short ? `${head} · ${maPriceKo(rule.ma_short)} 위일 때만` : head
}

/** Amount in the position's own currency: dollars for stocks, won for coins held on Upbit. */
export function formatInCurrency(v: number, currency: string): string {
  return currency === 'KRW' ? formatKrw(v) : formatUsd(v)
}

/**
 * `손절선까지 −8.2%`. The backend's distance is `(level / price − 1) × 100`, so a value
 * at or above zero means the price is already at or under the level.
 */
export function distancePhrase(target: string, pct: number | null | undefined): string | undefined {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return undefined
  if (pct >= 0) return `이미 ${target} 이하`
  return `${target}까지 ${formatPct(pct, true, 1)}`
}

/** Why a step-add price is missing: no steps configured, or all of them used. */
export function addPricePhrase(check: Pick<RuleCheck, 'levels' | 'rule' | 'add_steps_done'>): string | undefined {
  if (check.levels.add_price !== null) return undefined
  if (check.rule.add_max_steps === 0) return '추가 매수 규칙 없음'
  return `추가 매수 ${check.rule.add_max_steps}번 모두 했어요`
}

const FORECAST_UNAVAILABLE: Record<string, string> = {
  not_trained: '예측 모델이 아직 학습되지 않아 계산하지 않았습니다',
  insufficient_history: '시세 이력이 짧아 계산하지 않았습니다',
  unavailable: '예측을 쓸 수 없어 계산하지 않았습니다',
  no_1m_horizon: '1개월 예측이 없어 계산하지 않았습니다',
  invalid_quantiles: '예측 범위가 올바르지 않아 계산하지 않았습니다',
}

/** Ends a server sentence with exactly one full stop. */
const sentence = (s: string) => (/[.!?。]$/.test(s.trim()) ? s.trim() : `${s.trim()}.`)

/**
 * The reference probability as a sentence: the backend's own interval sentence verbatim
 * ("1개월 뒤 손절선 아래로 끝날 가능성: 낮은 편(10번 중 1~3번)", `strategy/rules.prob_below_label`,
 * never a bare number) and the backend's caveat, or the reason there is none. Nothing is added
 * here: no multiplier ("대략 두 배") and no number of the client's own.
 */
export function probPhrase(
  check: Pick<RuleCheck, 'cut_prob_1m_label' | 'forecast_status'>,
  caveat: string,
): { text: string; available: boolean } {
  if (check.cut_prob_1m_label) {
    const parts = [sentence(`${check.cut_prob_1m_label} (범위 예측 기준, 참고)`)]
    if (caveat.trim()) parts.push(sentence(caveat))
    return { text: parts.join(' '), available: true }
  }
  const reason =
    FORECAST_UNAVAILABLE[check.forecast_status] ??
    (check.forecast_status.startsWith('error:') ? '예측 계산에 실패해 계산하지 않았습니다' : FORECAST_UNAVAILABLE.unavailable)
  return { text: `1개월 뒤 손절선 아래로 끝날 가능성: ${reason}`, available: false }
}

/**
 * The room under the one-stock cap in words: the backend's own sentence (`weight_room_ko`,
 * `strategy/rules.weight_room_ko`), which says how far over the cap a holding is
 * ("최대 비중보다 3.0%포인트 많아요") rather than "0.0%포인트". Nothing is worded here from the
 * numbers; undefined when the backend has none.
 */
export function weightRoomPhrase(check: { weight_room_ko?: string | null }): string | undefined {
  return check.weight_room_ko?.trim() || undefined
}

/** The loss row when the price is already at or under the stop: the backend's `risk_amount` is 0 there. */
export const ALREADY_BELOW_STOP_KO = '이미 손절선 아래예요'

/**
 * The loss row and the stop line's note for a holding in profit that is at or under the stop
 * from its recent high: the chip calls that "고점에서 내려옴" (grey), so the card does too, never
 * "손절선 아래" (ISSUE-073).
 */
export const OFF_HIGH_IN_PROFIT_KO = '고점에서 내려옴 · 아직 평균단가보다 위예요'
/** The stop line's note in that case: the chip's own words. */
export const OFF_HIGH_KO = '고점에서 내려옴'

/**
 * Whether the card may say "이미 손절선 아래": only the server's `below_stop` (price at or under
 * the stop line in use and below the average cost, `strategy/rules.py`) decides it, the same
 * field as the amber chip. Nothing is recomputed from the distance here.
 */
export function alreadyBelowStop(check: Pick<RuleCheck, 'below_stop'>): boolean {
  return check.below_stop === true
}

/**
 * At or under the stop from the recent high while still in profit: the backend's distance says
 * the price is at or under the line in use (`cut_distance_pct` ≥ 0) but `below_stop` is false.
 * The chip for it is the grey "고점에서 내려옴".
 */
export function offHighInProfit(check: Pick<RuleCheck, 'below_stop' | 'cut_distance_pct'>): boolean {
  return check.below_stop !== true && Number.isFinite(check.cut_distance_pct) && check.cut_distance_pct >= 0
}

/**
 * Which of the two stop levels the backend uses: `levels.cut_price` is the higher of the stop
 * line (평균단가 기준) and the one from the recent high (`strategy/rules.py`), so the one equal to it
 * is in use. A tie is the stop line. Nothing is recomputed: it only names the server's choice.
 */
export function stopInUse(levels: Pick<RuleCheck['levels'], 'cut_price' | 'cut_loss_price' | 'trailing_stop_price'>): 'cost' | 'high' {
  return levels.trailing_stop_price > levels.cut_loss_price && levels.cut_price === levels.trailing_stop_price ? 'high' : 'cost'
}

/** `추가 매수 보류: 종목 비중 상한, 킬스위치 발동 중` or nothing. */
export function blockedPhrase(labels: string[]): string | undefined {
  return labels.length ? `추가 매수 보류: ${labels.join(', ')}` : undefined
}

/**
 * Always shown with the count: a rule check is a check of set rules, not a signal (D-027). Whose
 * rules follows `GET /api/coach/presets`' `saved` (D-040): "내가 정한" only once the user saved a
 * standard, the default's name before that, no owner while unknown.
 */
export function rulesRowCaption(std: StandardState): string {
  if (std.saved === true) return '내가 정한 규칙의 점검 결과예요'
  if (std.saved === false) return `${defaultStandardName(std)}으로 점검한 결과예요`
  return '규칙 점검 결과예요'
}

/** The chip's hover text, by the same rule: what it is, whose rules, and that it is not a forecast. */
export function ruleChipTitle(std: StandardState): string {
  return `${rulesRowCaption(std)}. 예측이 아닙니다.`
}

export type RulesAttention = {
  name: string
  count: number
  unit: string
  caption: string
  note?: string
  /** True only when a holding is past the stop line: the row is amber then, neutral otherwise. */
  warn: boolean
}

/**
 * The parts of the home row "지금 확인할 것 › 규칙", from `reviewGroups`. It leads with the most
 * pressing group: `손절선 아래` · `3종목` (past the stop line, amber), else the largest trend group
 * (`60일 평균 아래` · `5종목`, neutral), else `더 살지 볼 때` · `1종목` (neutral). Every other group is
 * named in the caption line, in the chips' own words, before the fixed caption
 * (`60일 평균 아래 5종목 · 고점에서 내려옴 1종목 · 내가 정한 규칙의 점검 결과예요`), and the backend's
 * `total_risk_pct_equity` follows as a sentence. Undefined while loading and when nothing is
 * under review, so the row is not drawn.
 */
export function rulesAttention(
  data: { checks: RuleChipInput[]; total_risk_pct_equity?: RuleCheckAll['total_risk_pct_equity'] } | undefined,
  std: StandardState = UNKNOWN_STANDARD,
): RulesAttention | undefined {
  if (!data) return undefined
  const [lead, ...others] = reviewGroups(data.checks)
  if (!lead) return undefined
  const total = data.total_risk_pct_equity
  return {
    name: lead.label,
    count: lead.count,
    unit: '종목',
    warn: lead.kind === 'stop',
    caption: [...others.map(reviewGroupPhrase), rulesRowCaption(std)].join(' · '),
    note: typeof total === 'number' ? stopDistancePhrase(total) : undefined,
  }
}

const RULES_FOOTNOTE_REST_KO =
  "예측 모델의 매매 신호는 지금 '우위 없음'이에요. " +
  "손절선은 '다시 볼 때'를 알려 주는 기준이지 그 가격에 팔린다는 뜻이 아니에요. 장이 열릴 때 가격이 크게 움직이거나 환율이 바뀌면 실제로 팔리는 가격은 달라질 수 있어요. " +
  '손절선과 추가 매수 가격은 지금 가격, 평균 가격 조건은 마감된 종가 기준이에요.'

/**
 * Under the asset page's rule card and on the rules page. The "not advice" line is the app
 * frame's footer, once per screen, so it is not repeated here. The first sentence says it is not
 * a forecast (D-027) and whose rules they are, by `saved` (D-040).
 */
export function rulesFootnote(std: StandardState): string {
  const whose =
    std.saved === true
      ? '내가 정한 규칙의 결과예요.'
      : std.saved === false
        ? `${defaultStandardName(std)}으로 점검한 결과예요.`
        : '정해 둔 손절·추매 규칙의 결과예요.'
  return `규칙 점검은 예측이 아니라 ${whose} ${RULES_FOOTNOTE_REST_KO}`
}

export const PRICE_BASIS_KO = '손절·추매가는 현재가, 이동평균 조건은 확정 종가 기준입니다.'

// --- settings form -----------------------------------------------------------------------------

export const GLOBAL_PCT_KEYS = ['cut_loss_pct', 'trailing_drop_pct', 'add_step_pct', 'target_weight_gap_pt', 'max_risk_pct'] as const
export const GLOBAL_INT_KEYS = ['trailing_lookback_days', 'below_ma_days', 'ma_long', 'ma_short', 'add_max_steps'] as const
export const CRYPTO_KEYS = ['cut_loss_pct', 'trailing_drop_pct', 'add_step_pct'] as const
export const SYMBOL_PCT_KEYS = ['target_weight_pct', 'cut_loss_pct', 'trailing_drop_pct', 'add_step_pct'] as const

export type GlobalPctKey = (typeof GLOBAL_PCT_KEYS)[number]
export type GlobalIntKey = (typeof GLOBAL_INT_KEYS)[number]
export type CryptoKey = (typeof CRYPTO_KEYS)[number]
export type SymbolPctKey = (typeof SYMBOL_PCT_KEYS)[number]

/** Every number is a string while editing, so what the user typed is sent as typed. */
export type GlobalForm = Record<GlobalPctKey | GlobalIntKey, string> & { add_requires_above_ma_short: boolean }
export type CryptoForm = Record<CryptoKey, string>
export type SymbolForm = Record<SymbolPctKey, string> & { add_max_steps: string }
export type RuleForm = { global: GlobalForm; crypto: CryptoForm; targets: Record<string, SymbolForm> }

export const GLOBAL_LABELS: Record<GlobalPctKey | GlobalIntKey | 'add_requires_above_ma_short', string> = {
  cut_loss_pct: '손절선 (평균단가 대비 −%)',
  // The day counts apply to coins too, which trade every day: "거래일" alone would be wrong for them.
  trailing_lookback_days: '고점을 찾는 기간 (주식은 거래일, 코인은 일)',
  trailing_drop_pct: '고점 대비 하락 손절선 (고점 대비 −%)',
  below_ma_days: '장기선 아래 연속 날 수 (주식은 거래일, 코인은 일)',
  ma_long: '장기 이동평균 (주식은 거래일, 코인은 일)',
  ma_short: '단기 이동평균 (주식은 거래일, 코인은 일)',
  add_step_pct: '추매 단계 (평균단가 대비 −%마다)',
  add_max_steps: '추매 최대 횟수',
  add_requires_above_ma_short: '추매는 단기선 위에서만',
  target_weight_gap_pt: '목표 비중 미달 (−%p 이하)',
  max_risk_pct: '포지션 리스크 한도 (손절 시 손실, 총자산 %)',
}

export const CRYPTO_LABELS: Record<CryptoKey, string> = {
  cut_loss_pct: '손절선 −%',
  trailing_drop_pct: '고점 대비 하락 −%',
  add_step_pct: '추매 단계 −%',
}

export const SYMBOL_LABELS: Record<SymbolPctKey | 'add_max_steps', string> = {
  target_weight_pct: '목표 비중 %',
  cut_loss_pct: '손절선 −%',
  trailing_drop_pct: '고점 대비 하락 −%',
  add_step_pct: '추매 단계 −%',
  add_max_steps: '최대 횟수',
}

const str = (v: number | null | undefined) => (v === null || v === undefined ? '' : String(v))

const emptySymbol = (): SymbolForm => ({
  target_weight_pct: '',
  cut_loss_pct: '',
  trailing_drop_pct: '',
  add_step_pct: '',
  add_max_steps: '',
})

function globalToForm(g: RuleSettings['global']): GlobalForm {
  return {
    cut_loss_pct: str(g.cut_loss_pct),
    trailing_lookback_days: str(g.trailing_lookback_days),
    trailing_drop_pct: str(g.trailing_drop_pct),
    below_ma_days: str(g.below_ma_days),
    ma_long: str(g.ma_long),
    ma_short: str(g.ma_short),
    add_step_pct: str(g.add_step_pct),
    add_max_steps: str(g.add_max_steps),
    add_requires_above_ma_short: g.add_requires_above_ma_short,
    target_weight_gap_pt: str(g.target_weight_gap_pt),
    max_risk_pct: str(g.max_risk_pct),
  }
}

function cryptoToForm(c: RuleSettings['crypto']): CryptoForm {
  return { cut_loss_pct: str(c.cut_loss_pct), trailing_drop_pct: str(c.trailing_drop_pct), add_step_pct: str(c.add_step_pct) }
}

/**
 * The saved settings as form text. `symbols` are the held symbols: each gets a row even without
 * an override, and a stored override for a symbol no longer held keeps its row so it is not lost
 * on the next save.
 */
export function settingsToForm(s: RuleSettings, symbols: string[]): RuleForm {
  const targets: Record<string, SymbolForm> = {}
  for (const symbol of [...symbols, ...Object.keys(s.targets)]) {
    if (symbol in targets) continue
    const t = s.targets[symbol]
    targets[symbol] = t
      ? {
          target_weight_pct: str(t.target_weight_pct),
          cut_loss_pct: str(t.cut_loss_pct),
          trailing_drop_pct: str(t.trailing_drop_pct),
          add_step_pct: str(t.add_step_pct),
          add_max_steps: str(t.add_max_steps),
        }
      : emptySymbol()
  }
  return { global: globalToForm(s.global), crypto: cryptoToForm(s.crypto), targets }
}

/** The `AM_RULES_*` defaults as form text; symbol overrides are cleared (rows stay, empty). */
export function defaultsToForm(s: RuleSettings, symbols: string[]): RuleForm {
  const targets: Record<string, SymbolForm> = {}
  for (const symbol of [...symbols, ...Object.keys(s.targets)]) targets[symbol] = emptySymbol()
  return { global: globalToForm(s.defaults.global), crypto: cryptoToForm(s.defaults.crypto), targets }
}

function requiredText(label: string, v: string): string {
  const t = v.trim()
  if (!t) throw new Error(`${label}: 값을 입력하세요`)
  return t
}

function intField(label: string, v: string): number {
  const t = requiredText(label, v)
  if (!/^-?\d+$/.test(t)) throw new Error(`${label}: 정수를 입력하세요`)
  return Number(t)
}

function optionalText(v: string): string | null {
  const t = v.trim()
  return t ? t : null
}

function optionalInt(label: string, v: string): number | null {
  const t = v.trim()
  if (!t) return null
  if (!/^-?\d+$/.test(t)) throw new Error(`${label}: 정수를 입력하세요`)
  return Number(t)
}

/**
 * The request body. Percentages stay strings for the backend's exact-decimal parsing and its
 * range checks (it answers 422 naming the field); only emptiness and integer shape are checked
 * here, with a Korean message. A crypto field left blank means "use the global value"; a symbol
 * row with every field blank is sent empty and dropped by the backend.
 */
export function formToPayload(f: RuleForm): RuleSettingsInput {
  const g = f.global
  const global: RuleSettingsInput['global'] = {
    cut_loss_pct: requiredText(GLOBAL_LABELS.cut_loss_pct, g.cut_loss_pct),
    trailing_lookback_days: intField(GLOBAL_LABELS.trailing_lookback_days, g.trailing_lookback_days),
    trailing_drop_pct: requiredText(GLOBAL_LABELS.trailing_drop_pct, g.trailing_drop_pct),
    below_ma_days: intField(GLOBAL_LABELS.below_ma_days, g.below_ma_days),
    ma_long: intField(GLOBAL_LABELS.ma_long, g.ma_long),
    ma_short: intField(GLOBAL_LABELS.ma_short, g.ma_short),
    add_step_pct: requiredText(GLOBAL_LABELS.add_step_pct, g.add_step_pct),
    add_max_steps: intField(GLOBAL_LABELS.add_max_steps, g.add_max_steps),
    add_requires_above_ma_short: g.add_requires_above_ma_short,
    target_weight_gap_pt: requiredText(GLOBAL_LABELS.target_weight_gap_pt, g.target_weight_gap_pt),
    max_risk_pct: requiredText(GLOBAL_LABELS.max_risk_pct, g.max_risk_pct),
  }
  const crypto = {
    cut_loss_pct: optionalText(f.crypto.cut_loss_pct),
    trailing_drop_pct: optionalText(f.crypto.trailing_drop_pct),
    add_step_pct: optionalText(f.crypto.add_step_pct),
  }
  const targets: RuleSettingsInput['targets'] = {}
  for (const [symbol, t] of Object.entries(f.targets)) {
    targets[symbol] = {
      target_weight_pct: optionalText(t.target_weight_pct),
      cut_loss_pct: optionalText(t.cut_loss_pct),
      trailing_drop_pct: optionalText(t.trailing_drop_pct),
      add_step_pct: optionalText(t.add_step_pct),
      add_max_steps: optionalInt(`${symbol} ${SYMBOL_LABELS.add_max_steps}`, t.add_max_steps),
    }
  }
  return { global, crypto, targets }
}

/** Said when a symbol's rules could not be checked and the server's reason is not plain Korean. */
export const RULE_SKIPPED_KO =
  '가격이나 평균단가를 확인할 수 없어 이 종목은 점검하지 못했어요. 거래 내역에서 단가를 확인해 주세요.'
/** Said when the past prices behind a check are missing and the server's reason is not plain Korean. */
export const RULE_HISTORY_MISSING_KO = '지난 시세를 받지 못해 지금 가격으로만 점검했어요.'

/**
 * The line for a skipped symbol or missing price history (ISSUE-084). The server sends one plain
 * sentence; an older server or an engine message (`avg_cost and price must be …`,
 * `KRW-BTC: … (MarketDataError)`) is never drawn, only the fixed line.
 */
export function ruleProblemLine(reason: string, kind: 'skipped' | 'history'): string {
  if (isReadableKorean(reason)) return reason
  return kind === 'skipped' ? RULE_SKIPPED_KO : RULE_HISTORY_MISSING_KO
}
