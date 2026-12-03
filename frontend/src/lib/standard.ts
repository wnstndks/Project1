/**
 * Every word of "내 기준" (`/my-standard`, plan L-5): three ready-made sets of my own limits
 * (조심스럽게 · 보통 · 과감하게). Choosing one writes the policy's limits and the rule settings
 * together (`PUT /api/coach/preset`); the numbers, the one-line summaries in won and the notes
 * are the server's and are shown as given.
 *
 * Not a recommendation: none of the three is called better, "보통" is only the app's starting
 * point. Same wording rules as every other text file (`standardPhrases.test.ts`).
 */
import type { CoachPresetName } from '../api/client'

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
  byHand: '숫자를 하나씩 바꾸려면',
  rulesLink: '내 규칙 점검',
  coachLink: '포트폴리오 코치',
  footer: '고른 기준과 견줘 보는 도구이며 투자 조언이 아닙니다.',
} as const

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

/** The figures of one card, each under its own name. */
export const STANDARD_FIGURE_LABELS = {
  max_position_weight_pct: '한 종목 최대 비중',
  cut_loss_pct: '손절선 (평균단가 대비)',
  max_crypto_weight_pct: '코인 전체 최대 비중',
  crypto_cut_loss_pct: '코인 손절선 (평균단가 대비)',
  drawdown_tolerance_pct: '견딜 수 있는 하락',
} as const

export type StandardFigureKey = keyof typeof STANDARD_FIGURE_LABELS

/**
 * `20%`, or `−15%` for a stop line (a distance below the average price). "견딜 수 있는 하락" is a
 * size of fall whose name already says "하락", so it is `20%` with no minus, as on the stress card
 * and in the server's sentences ("견딜 수 있는 하락 30%보다 커요"): one way to write it.
 */
export function standardFigure(key: StandardFigureKey, value: number): string {
  const n = `${Number(value.toFixed(1))}%`
  return key === 'cut_loss_pct' || key === 'crypto_cut_loss_pct' ? `−${n}` : n
}

export const PRESET_ORDER: readonly CoachPresetName[] = ['careful', 'normal', 'bold']
