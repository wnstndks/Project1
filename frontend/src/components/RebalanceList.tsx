import { Link } from 'react-router-dom'

import type { CoachRebalance } from '../api/client'
import { useCoachRebalance } from '../api/hooks'
import { EMPTY_NOTE_KO, orderReasons, rebalanceActionPhrase, signedKrw, withoutAdviceLine } from '../lib/coach'
import { displaySymbol, formatKrwShort } from '../lib/format'
import { CASH_FIELDS_ID, REBALANCE_TEXT as T } from '../lib/standard'
import { ErrorBox, Skeleton } from './ui'

/**
 * "비중 맞추기" in "내 기준" (plan N; the coach page's rebalance table before): for each holding, its
 * weight now and after the amounts, and the server's "줄이기/늘리기 X원". One row per holding with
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

/** Opens "세부 조정" on the same page at its cash fields, the last group of a long form. */
function openCashFields() {
  const group = document.getElementById(CASH_FIELDS_ID)
  if (!group) return
  const fold = group.closest('details')
  if (fold) fold.open = true
  group.scrollIntoView({ block: 'center' })
  group.querySelector('input')?.focus({ preventScroll: true })
}

function RebalanceBody({ r }: { r: CoachRebalance }) {
  const orders = new Map(r.orders.map((o) => [o.symbol, o]))
  // The server's weights once every amount is followed; a holding sold in full is not in them (0%).
  const after = r.after ? new Map(r.after.weights.map((w) => [w.symbol, w.weight_pct])) : null
  // The server's first note is its one line about cash while cash is kept (`cash_kept`: no cash
  // target, cash written down) or not written down. It goes before the rows: it says what their
  // weights are shares of, or that writing the cash down first changes the amounts. With
  // `cash_kept` the weight is also named a share of everything, cash included. The other notes (up
  // to six) are about what is left after the amounts, so they are a list of their own under the rows.
  const lead = r.cash_kept || !r.cash_known ? r.notes[0] : undefined
  // The disclaimer's "수수료·세금 미포함" is left out when a note already says it: one fact, one line.
  const feesSaid = r.notes.some((n) => n.includes('수수료·세금'))
  const notes = [...r.notes.filter((n) => n !== lead), feesSaid ? '' : withoutAdviceLine(r.disclaimer_ko)].filter(Boolean)
  const nowName = r.cash_kept ? T.nowOfAll : T.now
  // Nothing to move is not "everything is inside": each row then says 그대로, and only the server's
  // notes say what still differs (ISSUE-132). So that is said first and the notes come before the rows.
  const nothingToMove = r.orders.length === 0
  const notesPart = notes.length > 0 && (
    <section aria-label={T.notesTitle} className="rounded-xl bg-fill px-3 py-3" data-testid="rebalance-notes">
      <h3 className="text-[14px] font-semibold text-ink">{T.notesTitle}</h3>
      <ul className="mt-1.5 list-disc space-y-1.5 pl-4 text-[13px] leading-5 text-ink-2 marker:text-muted">
        {notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </section>
  )
  return (
    <div className="space-y-3">
      <p className="text-[14px] leading-6 text-ink-2">{r.headline_ko}</p>
      {lead && (
        <div className="rounded-xl bg-fill px-3 py-2 text-[14px] leading-6 text-ink" data-testid="rebalance-cash-note">
          <p>{lead}</p>
          {!r.cash_known && (
            <button
              type="button"
              onClick={openCashFields}
              className="mt-1 min-h-9 font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {T.openCash}
            </button>
          )}
        </div>
      )}
      {nothingToMove && (
        <p className="text-[15px] leading-6 text-ink" data-testid="rebalance-nothing">
          <span className="font-semibold">{T.nothing}</span> {notes.length > 0 && T.nothingNote}
        </p>
      )}
      {nothingToMove && notesPart}
      {/* Cash not written down: its target is null even when there is one, so no "현금 목표 없음" here. */}
      <p className="num text-[13px] leading-5 text-ink-2">
        {T.band(r.band_pt)} {T.classTargets} 주식 {whole(r.class_targets.stock)} · 코인 {whole(r.class_targets.crypto)}
        {r.cash_known && ` · 현금 ${whole(r.class_targets.cash)}`}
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
              {/* Today's weight feeds the amounts: repeated on purpose, by its one name (ISSUE-104).
                  Only a row with an amount says where it ends; the target can differ from that. */}
              <p className="num mt-1 text-[13px] text-ink-2" data-figure={T.now} data-figure-echo="">
                {nowName} {pct(t.current_pct)}
                {o && after && ` → ${T.then} ${pct(after.get(t.symbol) ?? 0)}`}
              </p>
              {/* The server's remark on this row (why a sell, or a stop line to look at first), as sent. */}
              {o?.note_ko && (
                <p className="num mt-0.5 text-[13px] leading-5 text-ink" data-testid="rebalance-row-note">
                  {o.note_ko}
                </p>
              )}
              {/* A row blocked as a whole already says why in its action phrase above. */}
              {o && o.labels.length > 0 && o.status !== 'rejected' && (
                <p className="mt-0.5 text-[13px] text-ink-2">
                  {T.shortOf}: {orderReasons(o)}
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
      {/* With cash written down (`cash_pct` sent) the server's note says the share and why, so not here too. */}
      {r.after && !nothingToMove && (r.after.cash_pct === null || r.after.cash_pct === undefined) && (
        <p className="num text-[13px] leading-5 text-ink-2" data-testid="rebalance-leftover">
          {T.leftover} {formatKrwShort(r.after.cash_krw)}
        </p>
      )}
      {!nothingToMove && notesPart}
    </div>
  )
}
