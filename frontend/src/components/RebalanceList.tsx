import { Link } from 'react-router-dom'

import type { CoachRebalance } from '../api/client'
import { useCoachRebalance } from '../api/hooks'
import { EMPTY_NOTE_KO, rebalanceActionPhrase, signedKrw, withoutAdviceLine } from '../lib/coach'
import { displaySymbol, formatKrwShort } from '../lib/format'
import { REBALANCE_TEXT as T } from '../lib/standard'
import { ErrorBox, Skeleton } from './ui'

/**
 * "비중 맞추기" in "내 기준" (plan N; the coach page's rebalance table before): for each holding, its
 * weight now and under the standard, and the server's "줄이기/늘리기 X원". One row per holding with
 * the names beside the numbers, so a phone never scrolls sideways. Nothing is computed here and no
 * order is placed. The "if sold" realized P&L is an assumption: its sign only, no gain/loss colour.
 */
export function RebalanceList() {
  const rebalance = useCoachRebalance()
  const r = rebalance.data
  if (rebalance.error) return <ErrorBox error={rebalance.error} />
  if (!r) return <Skeleton className="h-40" />
  if (r.empty) return <p className="text-[14px] text-ink-2">{EMPTY_NOTE_KO}</p>
  return <RebalanceBody r={r} />
}

const pct = (v: number) => `${v.toFixed(1)}%`
// A class target is null when nothing of that class is held (the server re-spreads the rest to
// 100 and says so in `notes`): "목표 없음", never a 0 that reads as a target of nothing.
const whole = (v: number | null | undefined) => (v === null || v === undefined ? T.noTarget : `${v.toFixed(0)}%`)

function RebalanceBody({ r }: { r: CoachRebalance }) {
  const orders = new Map(r.orders.map((o) => [o.symbol, o]))
  // With `cash_kept` (no cash target, cash written down) the server's notes say how the amounts
  // were worked out: they go first, before the rows they explain, and the rows' weight is named a
  // share of everything, cash included (the targets are of the invested money).
  const lead = r.cash_kept ? r.notes : []
  const notes = [...r.notes.filter((n) => !lead.includes(n)), withoutAdviceLine(r.disclaimer_ko)].filter(Boolean)
  const nowName = r.cash_kept ? T.nowOfAll : T.now
  return (
    <div className="space-y-3">
      <p className="text-[14px] leading-6 text-ink-2">{r.headline_ko}</p>
      {lead.length > 0 && (
        <ul className="space-y-1 rounded-xl bg-fill px-3 py-2 text-[14px] leading-6 text-ink" data-testid="rebalance-cash-kept">
          {lead.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      <p className="num text-[13px] leading-5 text-ink-2">
        {T.band(r.band_pt)} {T.classTargets} 주식 {whole(r.class_targets.stock)} · 코인 {whole(r.class_targets.crypto)} · 현금{' '}
        {whole(r.class_targets.cash)}
        {r.unallocated_pct > 0 && ` · ${T.unallocated(r.unallocated_pct.toFixed(0))}`}
      </p>
      <ul className="divide-y divide-line">
        {r.targets.map((t) => {
          const o = orders.get(t.symbol)
          return (
            <li key={t.symbol} className="py-3" data-rebalance-row={t.symbol}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <Link to={`/assets/${encodeURIComponent(t.symbol)}`} className="text-[15px] font-bold text-ink hover:underline">
                  {displaySymbol(t.symbol)}
                </Link>
                <span className="num text-[15px] font-semibold text-ink">{o ? rebalanceActionPhrase(o) : T.keep}</span>
              </div>
              {/* Today's weight feeds the amounts: repeated on purpose, by its one name (ISSUE-104). */}
              <p className="num mt-1 text-[13px] text-ink-2" data-figure={T.now} data-figure-echo="">
                {nowName} {pct(t.current_pct)} · {T.target} {pct(t.target_pct)}
                {t.capped && ` · ${T.capped}`}
              </p>
              {o && o.labels.length > 0 && (
                <p className="mt-0.5 text-[13px] text-ink-2">
                  {T.blocked}: {o.labels.join(', ')}
                </p>
              )}
              {o && o.realized_pnl_krw_if_sold !== null && (
                // An assumption ("if sold"), so the sign only: no gain/loss colour, no arrow.
                <p className="num mt-0.5 text-[13px] text-ink-2">
                  {T.ifSold} {signedKrw(o.realized_pnl_krw_if_sold)}
                </p>
              )}
            </li>
          )
        })}
      </ul>
      {r.after && (
        <p className="num text-[13px] leading-5 text-ink-2">
          {T.after}: {r.after.weights.map((w) => `${displaySymbol(w.symbol)} ${pct(w.weight_pct)}`).join(' · ')}
          {r.after.cash_pct !== null && r.after.cash_pct !== undefined
            ? ` · 현금 ${pct(r.after.cash_pct)}`
            : ` · ${T.leftover} ${formatKrwShort(r.after.cash_krw)}`}
        </p>
      )}
      {notes.length > 0 && (
        <ul className="space-y-1 text-[13px] leading-5 text-ink-2">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
