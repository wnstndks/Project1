/**
 * The one status vocabulary of the app's chips (plan L §7): every check that compares a figure
 * with a line the user set — "사기 전 확인", the coach's checklists and its violation list — says
 * its state in exactly these four words, so the same state never has two names on two screens.
 *
 * - `inside`: 기준 안 — inside my own line.
 * - `near`: 기준 가까움 — still inside, within the last tenth of the line.
 * - `over`: 기준 넘음 — past it.
 * - `unknown`: 확인 못 함 — could not be compared. Never shown as a pass.
 *
 * Tone, one colour one meaning (CLAUDE.md): amber `--warn` only for what wants a look (filled for
 * "past it", outlined for "close"); a pass is plain grey; "could not check" is a dashed outline so
 * it differs from a pass by its shape as well as its words. Never a gain/loss colour, never the
 * accent. The rule chips on holdings (손절선 아래 / 고점에서 내려옴 / 60일 평균 아래 / 더 살지 볼 때) are a different thing
 * (what my own rule says about one holding) and keep their own words in `lib/rules.ts`.
 */
import type { PretradeStatus } from '../api/client'

export type StatusCode = 'inside' | 'near' | 'over' | 'unknown'

export const STATUS_WORDS_KO: Record<StatusCode, string> = {
  inside: '기준 안',
  near: '기준 가까움',
  over: '기준 넘음',
  unknown: '확인 못 함',
}

export const STATUS_CHIP_TONE: Record<StatusCode, string> = {
  over: 'bg-warn-soft text-warn',
  near: 'bg-surface text-warn ring-1 ring-inset ring-warn',
  unknown: 'bg-surface text-ink-2 border border-dashed border-muted',
  inside: 'bg-fill text-ink-2',
}

/** Worst first: the order of summary lines and legends. */
export const STATUS_CODE_ORDER: readonly StatusCode[] = ['over', 'near', 'unknown', 'inside']

/** The before-buy check's server codes (`ok`/`warn`/`over`/`unknown`) in this vocabulary. */
export const FROM_PRETRADE: Record<PretradeStatus, StatusCode> = {
  ok: 'inside',
  warn: 'near',
  over: 'over',
  unknown: 'unknown',
}

/** The chip word for a before-buy status code. */
export const pretradeStatusWord = (s: PretradeStatus): string => STATUS_WORDS_KO[FROM_PRETRADE[s]]

/**
 * A figure against an upper limit, in this vocabulary: past the limit is `over`, past nine
 * tenths of it `near` (the same last tenth as the before-buy check), otherwise `inside`. A
 * missing figure or limit is `unknown`. Display only: it compares two numbers the server sent.
 */
export function againstLimit(value: number | null | undefined, limit: number | null | undefined): StatusCode {
  if (value === null || value === undefined || limit === null || limit === undefined) return 'unknown'
  if (!Number.isFinite(value) || !Number.isFinite(limit)) return 'unknown'
  if (value > limit + 1e-9) return 'over'
  if (limit > 0 && value > limit * 0.9 + 1e-9) return 'near'
  return 'inside'
}
