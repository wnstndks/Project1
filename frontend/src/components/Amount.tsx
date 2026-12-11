import type { ReactNode } from 'react'

import { AMOUNT_HIDDEN_KO, useHideAmounts } from '../lib/hideAmounts'

/**
 * A figure the reader can hide ("금액 숨기기", `lib/hideAmounts.ts`). While hidden, its children are
 * not rendered at all, so the real figure is nowhere in the page: not in the text, a title or a
 * spoken name, and no gain/loss colour or ▲▼ is left to tell a loss by. In their place six drawn
 * dots, always six so they say nothing about the digits, read out as "금액 숨김". Wrap the figure
 * only; its name stays outside.
 *
 * The zero-width space drawn in front gives the mask the line height and baseline of the text it
 * stands in for, so hiding moves nothing.
 */
export function Amount({ children }: { children: ReactNode }) {
  if (!useHideAmounts()) return <>{children}</>
  return (
    <span className="inline-flex items-center whitespace-nowrap before:content-['\200b']" data-testid="hidden-amount">
      <MaskDots />
      <span className="sr-only">{AMOUNT_HIDDEN_KO}</span>
    </span>
  )
}

const DOTS = [0, 1, 2, 3, 4, 5]

/**
 * Sized by the text around it, within bounds: 5px dots in the small lines, 10px on the total.
 * Overflow visible, or a fraction of a pixel cuts the last dot; a little room after it, so a "·"
 * that follows does not read as a seventh.
 */
function MaskDots() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 28 3"
      fill="currentColor"
      className="mr-1 aspect-[28/3] h-[clamp(5px,0.3em,10px)] shrink-0 overflow-visible text-muted/70"
    >
      {DOTS.map((i) => (
        <circle key={i} cx={1.5 + i * 5} cy={1.5} r={1.5} />
      ))}
    </svg>
  )
}
