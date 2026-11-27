import type { ReactNode } from 'react'

import { STATUS_CHIP_TONE, STATUS_WORDS_KO, type StatusCode } from '../lib/status'

/**
 * A status written out on a chip, in the app's one vocabulary (`lib/status.ts`): 기준 안 ·
 * 기준 가까움 · 기준 넘음 · 확인 못 함. `children` may follow the word (` · 종목 비중`), so a
 * chip can also name the line it is about.
 */
export function StatusChip({ status, children, className = '' }: {
  status: StatusCode
  children?: ReactNode
  className?: string
}) {
  return (
    <span
      data-status={status}
      className={`inline-block shrink-0 rounded-md px-2 py-0.5 text-[13px] font-semibold whitespace-nowrap ${STATUS_CHIP_TONE[status]} ${className}`}
    >
      {STATUS_WORDS_KO[status]}
      {children}
    </span>
  )
}
