/**
 * Every word of "내 기준" (`/my-standard`, plan L-5): three ready-made sets of my own limits
 * (조심스럽게 · 보통 · 과감하게). Choosing one writes the policy's limits and the rule settings
 * together (`PUT /api/coach/preset`); the numbers, the one-line summaries in won and the notes
 * are the server's and are shown as given.
 *
 * Not a recommendation: none of the three is called better, "보통" is only the app's starting
 * point. Same wording rules as every other text file (`standardPhrases.test.ts`).
 */
import type { CoachRiskWindow } from '../api/client'

export const STANDARD_PATH = '/my-standard'

export const STANDARD_TEXT = {
  title: '내 기준',
  intro:
    '사기 전 확인과 점검은 여기서 고른 기준과 견줘요. 셋 중 하나를 고르면 한 종목 최대 비중, 손절선, 코인 전체 비중이 함께 바뀌어요. 언제든 다시 고를 수 있어요.',
  groupLabel: '기준 고르기',
  current: '지금 쓰는 기준',
  /** The chip on the default card while nothing was chosen. */
  currentDefault: '지금 쓰는 기준 · 기본값',
  starting: '처음 기준',
  /** The line under the title: which standard the screens compare with now. */
  nowLabel: '지금',
  /** Nothing chosen yet: the defaults are in use. */
  notChosen: '아직 고르지 않아서 기본값을 쓰고 있어요. 그대로 써도 되고, 하나를 골라 정해도 돼요.',
  /** The name before the server's one plain sentence on what it means (`drawdown_tolerance_explain_ko`). */
  drawdownName: '견딜 수 있는 하락',
  /** The stored numbers match none of the three: a number was changed by hand. */
  custom: '지금은 숫자를 직접 바꿔 쓰고 있어요. 하나를 고르면 그 기준의 숫자로 바뀌어요.',
  apply: '이 기준으로 정하기',
  applying: '정하는 중…',
  alreadyCurrent: '지금 쓰는 기준이에요',
  /** What stays when a preset is chosen. */
  keeps: '목표 금액, 월 적립, 현금 목표 비중, 적어 둔 현금, 종목별로 정한 규칙은 그대로예요.',
  /** The three folds under the presets (plan N: the one place the limits are changed). */
  fineTune: '세부 조정',
  rebalance: '비중 맞추기',
  whatIf: '비중을 바꿔 보면',
  footer: '고른 기준과 견줘 보는 도구이며 투자 조언이 아닙니다.',
} as const

/**
 * The words of "세부 조정" (`components/StandardFineTune.tsx`): the rule and policy fields of the old
 * rules and coach pages, in one fold of "내 기준". Field names are in `lib/rules.ts` (`GLOBAL_LABELS`
 * …) and `lib/coach.ts` (`POLICY_LABELS_KO`), which also word the form's own refusals.
 */
export const FINE_TUNE_TEXT = {
  intro:
    '숫자를 하나씩 바꾸고 싶을 때만 열어요. 두 묶음은 따로 저장해요. 여기서 바꿔 저장하면 위의 셋 대신 바꾼 숫자로 점검해요.',
  rulesTitle: '손절선과 추가 매수',
  stopGroup: '손절선',
  stopNote:
    "둘 중 하나라도 닿으면 '팔지 다시 볼 때'로 알려 줘요. 손절선은 다시 볼 때를 알려 주는 기준이지 그 가격에 팔린다는 뜻이 아니에요.",
  trendGroup: '평균 가격 아래',
  trendNote: "긴 평균 가격 아래에서 이만큼 이어지면 '60일 평균 아래'처럼 알려 줘요. 날 수는 마감된 날로 세요.",
  addGroup: '추가 매수',
  addNote: "평균단가보다 정한 만큼 내릴 때마다, 또는 목표 비중보다 모자랄 때 '더 살지 볼 때'로 알려 줘요. 한 종목 최대 비중을 넘으면 알리지 않아요.",
  riskGroup: '한 종목 손실 한도',
  riskNote: '한 종목이 손절선까지 내려갈 때 잃는 돈이 이보다 크면 추가 매수를 알리지 않아요.',
  cryptoGroup: '코인만 따로',
  cryptoNote: '코인은 주식보다 많이 오르내려서 따로 정할 수 있어요. 비우면 위의 값을 써요.',
  blankUses: '비우면',
  symbolGroup: '종목마다 따로',
  symbolNote: '비우면 위의 값을 써요. 목표 비중은 종목마다만 정하고, 비우면 그 종목에는 목표 비중을 보지 않아요.',
  noHoldings: '가진 종목이 없어요. 종목을 넣으면 여기서 종목마다 따로 정할 수 있어요.',
  notHeld: '지금 없음',
  none: '없음',
  rulesQuiet: '서로 어긋나는 규칙은 없어요.',
  policyTitle: '비중·목표·현금',
  limitGroup: '한도',
  limitNote:
    '손절선 손실 한도는 지금 가격에서 모든 종목이 손절선까지 내려갔을 때 더 잃는 돈의 한도예요(이미 손절선 아래인 종목은 빼고 계산해요).',
  targetGroup: '주식·코인·현금 목표 비중',
  sum: '합',
  sumMust: '(100이어야 해요)',
  // What a cash target of 0 means is said under that field (`CASH_TARGET_HINT_KO`), once.
  targetNote: '종목마다의 목표 비중은 위의 "종목마다 따로"에서 정해요.',
  goalGroup: '목표',
  goalNote: '목표는 닿는 데 필요한 연 수익률을 산수로 계산하는 데만 써요. 그 숫자는 예측이 아니에요.',
  goalBlank: '비우면 목표 없음',
  manwonHint: '1000 = 1,000만원',
  cashGroup: '현금',
  policyQuiet: '눈여겨볼 점은 없어요.',
  save: '저장',
  saving: '저장 중…',
  reset: '기본값으로 되돌리기',
  resetHint: '기본값을 채웠어요. 저장을 눌러야 바뀌어요.',
  lastSaved: '마지막 저장',
  saved: '저장했어요.',
} as const

/** The cash fields of "세부 조정", which "비중 맞추기" opens while no cash is written down. */
export const CASH_FIELDS_ID = 'cash-fields'

/** "비중 맞추기" (`components/RebalanceList.tsx`): no "%p", no "정책대로라면", no order words. */
export const REBALANCE_TEXT = {
  openCash: '현금 적는 칸 열기',
  /** The allowed gap as two weights side by side, never "%포인트" (ISSUE-100). A maximum has no such
   * gap: without saying so, a 22% row reduced to its 20% maximum contradicts "15~25%는 그대로". */
  band: (pt: number) =>
    `목표와 ${pt}만큼 벌어지기 전까지는 그대로 둬요 (목표 20%면 ${Math.max(0, 20 - pt)}~${20 + pt}%는 그대로). 최대 비중을 넘은 만큼은 차이가 작아도 줄여요.`,
  classTargets: '목표 비중',
  unknown: '확인 못 함',
  /** A class nothing is held of: no target for it in this plan (the server's `class_targets` null). */
  noTarget: '목표 없음',
  /** The server's `unallocated_pct`: every held symbol of the classes has a 0% symbol target. */
  unallocated: (pct: string) => `종목 목표를 모두 0%로 적어 나누지 못한 몫 ${pct}%`,
  /** With `cash_kept`: today's weight is a share of everything, the written-down cash included. */
  nowOfAll: '지금 비중(현금 포함)',
  keep: '그대로',
  /** Today's weight, by the one name it has where it feeds a calculation (ISSUE-104). */
  now: '지금 비중',
  /** Where the row's amount takes it: the server's `after` weight, not its target (the two differ). */
  then: '맞춘 뒤',
  /** On an increase that stops short of its target: the amount stands, so it is not "막힌". */
  shortOf: '더 늘리지 않은 이유',
  ifSold: '줄이면 생기는 실현손익(가정)',
  /** The money left once every row is followed, while cash is not written down (else a server note says it). */
  leftover: '모두 맞추면 남는 돈',
  /** Over the server's notes: what the amounts above leave unsaid. */
  notesTitle: '함께 볼 점',
  /** No order at all. Never "모두 기준 안": a class can still be off its target (ISSUE-132). */
  nothing: '지금 옮길 금액은 없어요.',
  nothingNote: "모든 비중이 기준 안이라는 뜻은 아니니, 아래 '함께 볼 점'도 봐 주세요.",
} as const

/** The kill switch and real-trading lines of "내 기준" (read-only; the switch can be turned off). */
export const SAFETY_TEXT = {
  since: '부터',
  reset: '해제',
  resetting: '해제 중…',
  confirm: '해제 확인',
  cancel: '취소',
  confirmGroup: '킬스위치 해제 확인',
} as const

/** The 3-year past fall beside "견딜 수 있는 하락" on "내 기준" (from the coach diagnosis). */
export const PAST_DRAWDOWN_TEXT = {
  name: '지금 구성이었다면 지난 3년 가장 깊은 하락',
  unusable: '계산하지 못했어요',
  past: '과거는 미래를 보장하지 않아요.',
} as const

/** `2023-10-16` → `2023년 10월`. */
const yearMonth = (iso: string | null | undefined) => {
  const m = /^(\d{4})-(\d{2})/.exec(iso ?? '')
  return m ? `${m[1]}년 ${Number(m[2])}월` : ''
}

/**
 * The figure and its note: `−31.4%` and `2023년 10월~2026년 10월 시세로 본 값이에요. 견딜 수 있는
 * 하락 20%보다 깊어요. 과거는 미래를 보장하지 않아요.` A past figure: no colour, no arrow; the
 * tolerance is written without a minus, as everywhere (`toleranceFigure`).
 */
export function pastDrawdownLine(
  w: Pick<CoachRiskWindow, 'usable' | 'max_drawdown_pct' | 'start' | 'end'>,
  tolerancePct: number,
): { value: string; note: string } {
  if (!w.usable) return { value: '—', note: `${PAST_DRAWDOWN_TEXT.unusable}. 시세가 짧은 종목이 많으면 계산하지 않아요.` }
  const dd = Number(w.max_drawdown_pct.toFixed(1))
  const span = w.start && w.end ? `${yearMonth(w.start)}~${yearMonth(w.end)} 시세로 본 값이에요. ` : ''
  const against = dd > tolerancePct + 1e-9 ? '보다 깊어요' : ' 안이에요'
  return {
    value: `−${dd}%`,
    note: `${span}${STANDARD_TEXT.drawdownName} ${Number(tolerancePct.toFixed(1))}%${against}. ${PAST_DRAWDOWN_TEXT.past}`,
  }
}

/**
 * "지금 쓰는 숫자" under the title of "내 기준" (ISSUE-101): the four numbers every screen checks
 * against now, from the stored policy and rule settings (their defaults while nothing was saved),
 * named exactly as the fields of "세부 조정" are (`POLICY_LABELS_KO`, `GLOBAL_LABELS` without their
 * units). Nothing is computed: the server's values, written as percentages.
 */
export const NOW_FIGURES_TEXT = {
  title: '지금 쓰는 숫자',
  maxPosition: '한 종목 최대 비중',
  stop: '손절선',
  maxCrypto: '코인 전체 최대 비중',
  drawdown: '견딜 수 있는 하락',
} as const

/** `lines`: the figure, one short line each (the stop line has two). `note`: small print under it. */
export type NowFigure = { key: 'maxPosition' | 'stop' | 'maxCrypto' | 'drawdown'; name: string; lines: string[]; note?: string }

const pctText = (v: number) => `${Number(v.toFixed(1))}%`

/**
 * Why the stop line has two figures (the server's `StopBasis`): the higher of the two prices. On a
 * preset card its first word is the term, so the sentence is kept in two parts.
 */
export const STOP_HIGHER_PARTS_KO = { term: '손절선', rest: '은 두 가격 중 높은 쪽이에요.' } as const
export const STOP_HIGHER_OF_TWO_KO = `${STOP_HIGHER_PARTS_KO.term}${STOP_HIGHER_PARTS_KO.rest}`

export function nowFigures(
  policy: { max_position_weight_pct: number; max_crypto_weight_pct: number; drawdown_tolerance_pct: number },
  rules: {
    global: { cut_loss_pct: number; trailing_drop_pct: number; trailing_lookback_days: number }
    crypto?: { cut_loss_pct?: number | null; trailing_drop_pct?: number | null }
  },
): NowFigure[] {
  // Coins have their own stop line when set; said beside the other one, never as a second row.
  const below = (from: string, stock: number, coin: number | null | undefined) =>
    `${from}보다 ${pctText(stock)} 아래${typeof coin === 'number' && coin !== stock ? ` (코인 ${pctText(coin)})` : ''}`
  const { global: g, crypto: c } = rules
  return [
    { key: 'maxPosition', name: NOW_FIGURES_TEXT.maxPosition, lines: [pctText(policy.max_position_weight_pct)] },
    {
      // Both bases (ISSUE-121): a price well above "평균단가보다 35% 아래" can be under the stop
      // line from the recent high. The second one cannot be turned off (the rule needs 0 < % < 100).
      key: 'stop',
      name: NOW_FIGURES_TEXT.stop,
      lines: [below('평균단가', g.cut_loss_pct, c?.cut_loss_pct), below('최근 고점', g.trailing_drop_pct, c?.trailing_drop_pct)],
      note: `${STOP_HIGHER_OF_TWO_KO} 최근 고점은 지난 ${g.trailing_lookback_days}거래일(코인은 ${g.trailing_lookback_days}일) 중 가장 높았던 가격이에요.`,
    },
    { key: 'maxCrypto', name: NOW_FIGURES_TEXT.maxCrypto, lines: [pctText(policy.max_crypto_weight_pct)] },
    { key: 'drawdown', name: NOW_FIGURES_TEXT.drawdown, lines: [pctText(policy.drawdown_tolerance_pct)] },
  ]
}

/** `'조심스럽게' 기준으로 정했어요.` */
export const appliedLine = (label: string) => `'${label}' 기준으로 정했어요.`

/** `지금: 보통(기본값)`, `지금: 조심스럽게`, or `지금: 직접 정함`. */
export function nowStandardLine(saved: boolean, label: string | null): string {
  if (label === null) return `${STANDARD_TEXT.nowLabel}: 직접 정함`
  return saved ? `${STANDARD_TEXT.nowLabel}: ${label}` : `${STANDARD_TEXT.nowLabel}: ${label}(기본값)`
}

// --- whose standard a sentence names ------------------------------------------------------------

/**
 * Which standard the other screens compare with, from `GET /api/coach/presets`: `saved` (the user
 * chose one: a preset, the policy form or the rule form) and the default preset's label ("보통").
 * `saved: null` while it is unknown (loading or failed). A screen must not say "내가 정한" or
 * "내 손절선" unless `saved` is true: before that the numbers are the app's defaults.
 */
export type StandardState = { saved: boolean | null; defaultLabel: string }

export const UNKNOWN_STANDARD: StandardState = { saved: null, defaultLabel: '보통' }

/** `기본 기준(보통)`. */
export const defaultStandardName = (s: StandardState) => `기본 기준(${s.defaultLabel})`

/** Subject of "…은 X%예요": `내 기준은 ` / `기본 기준(보통)은 ` / `기준은 `. */
export function standardSubject(s: StandardState): string {
  if (s.saved === true) return '내 기준은 '
  if (s.saved === false) return `${defaultStandardName(s)}은 `
  return '기준은 '
}

/** Before a limit's name: `내가 정한 ` / `기본 기준(보통)의 ` / nothing. */
export function standardOwner(s: StandardState): string {
  if (s.saved === true) return '내가 정한 '
  if (s.saved === false) return `${defaultStandardName(s)}의 `
  return ''
}

/** Before "손절선": `내 ` / `기본 기준의 ` / nothing. */
export function stopOwner(s: StandardState): string {
  if (s.saved === true) return '내 '
  if (s.saved === false) return '기본 기준의 '
  return ''
}

/** The link to pick a standard, shown while none was chosen. */
export const PICK_STANDARD = { to: STANDARD_PATH, label: '내 기준 고르기' } as const

/**
 * The one number of a preset card that its two sentences (`summary_ko`, `crypto_summary_ko`) do not
 * say (ISSUE-125 c: the card wrote the other six twice). "견딜 수 있는 하락" is a size of fall whose
 * name already says "하락", so it is `20%` with no minus, as on the stress card and in the server's
 * sentences ("견딜 수 있는 하락 30%보다 커요"): one way to write it.
 */
export const toleranceFigure = (pct: number) => pctText(pct)
