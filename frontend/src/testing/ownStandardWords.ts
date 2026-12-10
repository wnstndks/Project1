/**
 * Words that call a standard the reader's own (D-040, ISSUE-081). Someone who never chose a
 * standard (`GET /api/coach/presets` → `saved: false`, the week's `standard_saved: false`) is
 * checked against the default one, so a drawn screen must not say "내가 정한", "내 정책" or
 * "내 규칙" to them. Used by the page tests that draw a screen in that state.
 *
 * Allowed, with the reason (each is a name of a place, not a claim about whose numbers these are):
 * - "내 기준 고르기": the link that asks the reader to choose one (it does not match the pattern,
 *   listed so the allowance is visible in one place).
 *
 * "내 규칙 점검" is no longer allowed (ISSUE-105): it was the name of the rules screen, which is gone
 * (plan N), so the phrase now only ever claims the rules as the reader's own.
 */
export const OWN_STANDARD_RE = /내가 정한|내 정책|내 규칙/g

export const OWN_STANDARD_ALLOWED: readonly { phrase: string; why: string }[] = [
  { phrase: '내 기준 고르기', why: 'the link asking the reader to choose a standard' },
]

/** Every claim of ownership in `text`, with a little context so a failure says where. */
export function ownStandardClaims(text: string): string[] {
  const out: string[] = []
  for (const m of text.matchAll(OWN_STANDARD_RE)) {
    const at = m.index ?? 0
    out.push(text.slice(Math.max(0, at - 20), at + m[0].length + 20))
  }
  return out
}
