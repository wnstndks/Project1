import { useState } from 'react'

import type { CoachContribution, CoachDiagnosis } from '../api/client'
import { riskWindow, windowLabel } from '../lib/coach'
import { displaySymbol } from '../lib/format'
import {
  excludedPhrase,
  mismatchPhrase,
  PAST_ONLY_KO,
  sharePhrase,
  SWING_BAR_KEY_KO,
  SWING_CLIPPED_KO,
  SWING_NEGATIVE_KO,
  SWING_SHARE_INTRO_KO,
  SWING_SHARE_TITLE_KO,
  SWING_WINDOW_LABEL_KO,
  swingBarWidth,
  swingReason,
  swingRestLabel,
  swingScale,
  swingWindowPhrase,
} from '../lib/pretrade'
import { Disclosure, SegmentedControl } from './ui'

/** Rows shown before the fold; a long ledger keeps the coach page short. */
const TOP_ROWS = 6

/**
 * "어느 종목이 흔들림을 만드나" (D-039): each holding's share of how much the whole mix moved over a
 * past window, beside its weight. The shares come from `/api/coach/diagnosis` as they are (sorted,
 * summing to 100); nothing is computed here. It describes the past window and says nothing about
 * what to do: one neutral series colour, no gain/loss colour, no arrow, and every number is also
 * written as text, so the bar is decoration for the eye and hidden from assistive tech.
 */
export function SwingShare({ d }: { d: Pick<CoachDiagnosis, 'risk'> }) {
  const names = d.risk.windows.map((w) => w.name)
  const [name, setName] = useState(names[0] ?? '1y')
  const c = riskWindow(d, name)?.contributions
  const reason = swingReason(c)
  const items = c?.items ?? []
  // One scale for the bar and the tick of every row, so rows can be compared by eye. It stops at
  // 100%: holdings that offset each other can have shares far outside 0–100 (−170% beside +270%).
  const scale = swingScale(items)
  const mismatch = mismatchPhrase(items)
  const excluded = c ? excludedPhrase(c.excluded) : undefined

  return (
    <section aria-label={SWING_SHARE_TITLE_KO}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h3 className="text-[15px] font-semibold text-ink">{SWING_SHARE_TITLE_KO}</h3>
        {names.length > 1 && (
          <SegmentedControl
            label={SWING_WINDOW_LABEL_KO}
            options={names.map((n) => ({ value: n, label: windowLabel(n) }))}
            value={name}
            onChange={setName}
          />
        )}
      </div>
      <p className="mt-1 text-[13px] leading-5 text-ink-2">{SWING_SHARE_INTRO_KO}</p>

      {reason || !c ? (
        <p className="mt-3 text-sm text-ink-2">{reason}</p>
      ) : (
        <>
          {mismatch && <p className="mt-3 text-[15px] font-semibold text-ink">{mismatch}</p>}
          <ul className="mt-2">
            {items.slice(0, TOP_ROWS).map((i) => (
              <Row key={i.symbol} item={i} scale={scale} />
            ))}
          </ul>
          {items.length > TOP_ROWS && (
            <Disclosure summary={swingRestLabel(items.length - TOP_ROWS)}>
              <ul>
                {items.slice(TOP_ROWS).map((i) => (
                  <Row key={i.symbol} item={i} scale={scale} />
                ))}
              </ul>
            </Disclosure>
          )}
          <p className="num mt-2 text-[13px] leading-5 text-ink-2">
            {SWING_BAR_KEY_KO} {swingWindowPhrase(name, c)}. {PAST_ONLY_KO}
          </p>
        </>
      )}
      {excluded && <p className="num mt-1 text-[13px] leading-5 text-ink-2">{excluded}</p>}
    </section>
  )
}

function Row({ item, scale }: { item: CoachContribution; scale: number }) {
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="text-[15px] font-semibold text-ink">{displaySymbol(item.symbol)}</span>
        {/* The number is the true share, however far outside 0–100 it is. */}
        {/* Today's weight here is an input of the share, so it repeats on purpose (ISSUE-104). */}
        <span className="num text-[13px] whitespace-nowrap text-ink-2" data-figure="지금 비중" data-figure-echo="">
          {sharePhrase(item)}
        </span>
      </div>
      <div aria-hidden="true" className="relative mt-1.5 h-2 rounded-sm bg-fill">
        {/* Square at the baseline, rounded at the data end. The width is cut to the track: no bar
            for a share below zero, a full track for one above the scale. */}
        <div
          className="absolute inset-y-0 left-0 rounded-r"
          style={{ width: `${swingBarWidth(item.contribution_pct, scale)}%`, background: 'var(--series-1)' }}
        />
        {/* The weight, as a tick with a surface ring so it reads on the bar and on the track. */}
        <div
          className="absolute -inset-y-1 w-0.5 -translate-x-1/2 bg-ink ring-2 ring-surface"
          style={{ left: `${swingBarWidth(item.invested_weight_pct, scale)}%` }}
        />
      </div>
      {item.contribution_pct < 0 && <p className="mt-1 text-[13px] text-ink-2">{SWING_NEGATIVE_KO}</p>}
      {item.contribution_pct > 100 && <p className="mt-1 text-[13px] text-ink-2">{SWING_CLIPPED_KO}</p>}
    </li>
  )
}
