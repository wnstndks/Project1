import { useState } from 'react'

import type { Transaction } from '../api/client'
import { useDeleteAllTransactions } from '../api/hooks'
import { AUTH_TEXT } from '../lib/auth'
import { IMPORT_NOTES } from '../lib/importDates'
import { useDemoMode } from '../lib/session'
import { ErrorBox } from './ui'


type Scope = 'all' | 'imports'

/** Clear the ledger, or only what a screenshot import added, after an explicit confirmation. */
export function BulkDelete({ transactions }: { transactions: Transaction[] }) {
  const [pending, setPending] = useState<Scope | null>(null)
  const remove = useDeleteAllTransactions()
  const demo = useDemoMode()
  // The notes the backend puts on screenshot imports, the "매수일 추정" one included.
  const imported = transactions.filter((t) => t.note !== null && IMPORT_NOTES.includes(t.note)).length
  const count = pending === 'imports' ? imported : transactions.length

  const button = 'rounded-lg border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-hover disabled:opacity-50'
  return (
    <div className="mb-4 space-y-2">
      {pending ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line px-4 py-3 text-sm">
          <span>
            {pending === 'imports' ? '스크린샷으로 가져온' : '모든'} 거래 {count}건을 삭제할까요? 되돌릴 수 없습니다.
          </span>
          <button
            type="button"
            // Ink, not the loss blue: a delete is not a loss (ISSUE-078).
            className={`${button} font-semibold text-ink`}
            disabled={remove.isPending}
            onClick={() => remove.mutate(pending, { onSuccess: () => setPending(null) })}
          >
            {remove.isPending ? '삭제 중…' : `${count}건 삭제`}
          </button>
          <button type="button" className={button} onClick={() => setPending(null)}>
            취소
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap justify-end gap-2">
          {imported > 0 && (
            <button type="button" className={button} disabled={demo} title={demo ? AUTH_TEXT.demoReadOnly : undefined} onClick={() => setPending('imports')}>
              가져온 거래만 삭제 ({imported})
            </button>
          )}
          <button type="button" className={button} disabled={demo} title={demo ? AUTH_TEXT.demoReadOnly : undefined} onClick={() => setPending('all')}>
            전체 삭제
          </button>
        </div>
      )}
      {remove.error && <ErrorBox error={remove.error} />}
    </div>
  )
}
