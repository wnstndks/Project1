import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { StressScenario } from '../api/client'
import { useCoachStress } from '../api/hooks'
import {
  biggestLine,
  dropValue,
  excludedLine,
  includedLine,
  partialLines,
  periodKo,
  recoveryDetail,
  recoveryLabel,
  recoveryValue,
  STRESS_LESSON_PATH,
  STRESS_TEXT as T,
  statusOf,
  toleranceRest,
  troughLabel,
  troughValue,
} from '../lib/stress'
import { formatKrw } from '../lib/format'
import { StatusChip } from './StatusChip'
import { Term } from './Term'
import { CARD_BLEED, CARD_PX, Card, Disclosure, Skeleton } from './ui'

// The keyboard focus ring of the footer link, as on the other pages' text links.
const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/**
 * "과거 폭락이 지금 내 돈에 오면" (plan M-B): five fixed past crashes applied to the money held
 * today, each against "견딜 수 있는 하락". Not a forecast and not advice: the figures are past
 * assumptions, so they are in plain ink with no gain/loss colour or arrow, and the server's own
 * sentences say so. A placeholder holds its place while the first answer comes (it can take a
 * while); nothing is drawn on an error or with nothing held.
 *
 * Each row has the same five lines (name and chip, period, money at the trough, the fall, the
 * reference series' recovery) so the rows line up (`data-even-height`). A row that could count
 * only part of the money says so on the row itself, with two more lines (how much and why the
 * rest was left out), and names its trough "계산한 돈의 바닥"; the detail of what was included,
 * stood in for or left out sits in the row's fold.
 */
export function StressCard() {
  const q = useCoachStress()
  const d = q.data
  // The first answer takes a while (long index histories): hold the card's place meanwhile.
  if (q.isPending) {
    return (
      <Card title={T.loadingTitle}>
        <div aria-busy="true" aria-label={T.loading}>
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="mt-3 h-24" />
          <Skeleton className="mt-3 h-24" />
        </div>
      </Card>
    )
  }
  if (q.error || !d || d.empty || d.scenarios.length === 0) return null
  return (
    <Card title={d.title_ko}>
      <p className="text-[15px] leading-6 text-ink-2">{d.intro_ko}</p>
      <p className="num mt-2 text-[14px] leading-6 text-ink" data-testid="stress-tolerance">
        <Term id="drawdown-tolerance">{T.tolerance}</Term> {toleranceRest(d)}
      </p>
      {d.stale && (
        <p role="status" className="mt-2 text-[14px] leading-6 text-ink-2" data-testid="stress-stale">
          {d.error_ko ?? T.fetchError}
        </p>
      )}
      <ul className={`mt-3 divide-y divide-line ${CARD_BLEED}`}>
        {d.scenarios.map((s) => (
          <ScenarioRow key={s.id} s={s} />
        ))}
      </ul>
      <p className="mt-3 text-[13px] leading-5 text-muted">
        {d.past_ko} {d.not_forecast_ko} {d.cash_excluded_ko}
      </p>
      <p className="mt-2 text-[14px]">
        <Link to={STRESS_LESSON_PATH} className={`font-semibold text-accent hover:underline ${FOCUS}`}>
          {T.learnMore}
        </Link>
      </p>
    </Card>
  )
}

function Figure({ label, value }: { label: ReactNode; value: string }) {
  return (
    // A fixed line height with centred items: baseline alignment let rows whose values mix
    // digits, a minus sign and Korean words differ by a pixel or two.
    <div className="flex h-6 items-center justify-between gap-3">
      <dt className="min-w-0 truncate text-ink-2">{label}</dt>
      <dd className="num shrink-0 font-semibold whitespace-nowrap text-ink">{value}</dd>
    </div>
  )
}

function ScenarioRow({ s }: { s: StressScenario }) {
  const biggest = biggestLine(s)
  const partial = partialLines(s)
  return (
    <li className={`${CARD_PX} py-3`} data-scenario={s.id}>
      {/* Rows of one shape line up: a partly counted row has two more lines (how much was
          counted and why the rest was left out), so it is its own group. */}
      <div data-even-height={partial ? 'stress-rows-partial' : 'stress-rows'}>
        <div className="flex h-7 items-center justify-between gap-3">
          <span className="min-w-0 truncate text-[16px] leading-6 font-bold text-ink">{s.name_ko}</span>
          <StatusChip status={statusOf(s)} />
        </div>
        <p className="num h-5 truncate text-[13px] leading-5 text-ink-2">{periodKo(s)}</p>
        {partial && (
          <div className="num mt-1 text-[13px] leading-5 text-ink" data-testid="stress-partial">
            <p className="h-5 truncate font-semibold">{partial[0]}</p>
            <p className="h-5 truncate text-ink-2">{partial[1]}</p>
          </div>
        )}
        <dl className="mt-1 space-y-0.5 text-[14px] leading-6">
          <Figure label={troughLabel(s)} value={troughValue(s)} />
          <Figure label={T.drop} value={dropValue(s)} />
          <Figure label={<Term id="recovery-period">{recoveryLabel(s)}</Term>} value={recoveryValue(s)} />
        </dl>
      </div>
      <Disclosure summary={T.details}>
        <div className="space-y-2 text-[14px] leading-6 text-ink-2">
          {biggest && (
            <p>
              {T.biggest}: <span className="num font-semibold text-ink">{biggest}</span>
            </p>
          )}
          {s.holdings.length > 0 && (
            <Section title={T.included} items={s.holdings.map(includedLine)} />
          )}
          {s.excluded.length > 0 && (
            <>
              <Section title={T.excluded} items={s.excluded.map(excludedLine)} />
              <p className="num">
                {T.leftOut}: {formatKrw(s.excluded_value_krw)}
              </p>
            </>
          )}
          <p>{recoveryDetail(s)}</p>
          {s.caveats.length > 0 && <Section title={T.caveats} items={s.caveats.map((c) => c.text_ko)} />}
        </div>
      </Disclosure>
    </li>
  )
}

function Section({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <p className="font-semibold text-ink">{title}</p>
      <ul className="mt-0.5 space-y-0.5">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  )
}
