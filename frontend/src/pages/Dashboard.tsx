import { useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

import type { HistoryPoint, Summary } from '../api/client'
import { useBenchmark, useHeldForecasts, useHoldings, usePortfolioHistory, useSparklines, useSummary } from '../api/hooks'
import { AttentionList } from '../components/AttentionList'
import { HoldingsCard } from '../components/HoldingsList'
import { ImportIcon, PlusIcon } from '../components/homeIcons'
import { Term } from '../components/Term'
import { Card, CARD_PAD, ErrorBox, Muted, PnL, SegmentedControl, Skeleton } from '../components/ui'
import { HistoryEmpty, ValueHistoryChart } from '../components/ValueHistoryChart'
import { sameMoneyIn } from '../lib/benchmarks'
import { useMoney } from '../lib/currency'
import { formatKrwShort } from '../lib/format'
import { HOME_HISTORY_RANGES, historySpanDays, shortestCoveringRange } from '../lib/history'
import {
  HERO_TEXT,
  HISTORY_TEXT,
  HOLDINGS_TEXT,
  IMPORTED_NOTE_STORAGE,
  IMPORTED_NOTE_TEXT,
  IMPORTED_STATE_KEY,
  PORTFOLIO_PATH,
  sameMoneyParts,
  START_LINKS,
  START_TEXT,
} from '../lib/home'
import { rangeStart, type RangeKey } from '../lib/ranges'

const SPY = ['SPY']

/** Won totals from one 억 up get a short reading beside the full number. */
const SHORT_FROM_KRW = 1e8

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
/** The one primary action of a card: ink, not the accent, so blue keeps meaning "link". */
const PRIMARY_BUTTON = `flex h-11 items-center justify-center gap-1.5 rounded-xl bg-ink px-5 text-[15px] font-semibold text-surface hover:opacity-90 ${FOCUS}`

/**
 * Home, kept short (phone first), three blocks (plan N): the total with the P&L so far, the money
 * put in, the value history (its one place in the app) and the S&P500 line; the app's one list of
 * things that want a look now; and the holdings, each with its average cost beside the price now.
 * The P&L breakdown, forecast, asset mix, company figures and investor comparison are one tap away
 * on `/portfolio`. Right after an import a short card above says what the chart was drawn from.
 */
export function Dashboard() {
  const summary = useSummary()
  const holdings = useHoldings()
  const sparklines = useSparklines()

  if (summary.error) return <ErrorBox error={summary.error} />
  if (!summary.data) return <DashboardSkeleton />
  const s = summary.data

  if (s.holdings_count === 0 && s.realized_pnl === 0) return <StartCard />

  return (
    <div className="space-y-4">
      {s.holdings_count > 0 && <ForecastRecord />}

      <ImportedNote />

      <SummaryHeader s={s} />

      {/* Draws nothing, heading included, when no row has anything to say. */}
      <AttentionList />

      {/* One title for every state of the card (lib/home.ts), so the wording test covers them all. */}
      {holdings.error ? (
        <Card title={HOLDINGS_TEXT.title}>
          <ErrorBox error={holdings.error} />
        </Card>
      ) : holdings.data?.length ? (
        <HoldingsCard holdings={holdings.data} sparklines={sparklines.data} />
      ) : (
        <Card title={HOLDINGS_TEXT.title}>
          {holdings.data ? <Muted>{HOLDINGS_TEXT.empty}</Muted> : <HoldingsSkeleton />}
        </Card>
      )}
    </div>
  )
}

/**
 * Draws nothing. Home no longer shows a forecast, but asking for the held symbols' forecasts is
 * what makes the server write them to the forecast record that the forward test ("실전 검증")
 * is scored from; someone who only ever opens home would otherwise stop feeding it. The same
 * request warms the cache the asset pages read. Its result, loading state and errors are
 * deliberately not used: nothing on home depends on it. Mounted only when something is held, so
 * the first-run page asks for nothing.
 */
function ForecastRecord() {
  useHeldForecasts()
  return null
}

/**
 * The short card above home right after an import (plan N): the import lands here with
 * `state.imported`, and the card says what the value history was drawn from. Closing it once keeps
 * it closed on this device (storage read and written in try/catch: a private window or blocked
 * storage only means it may show again after the next import).
 */
function ImportedNote() {
  const location = useLocation()
  const arrived = (location.state as Record<string, unknown> | null)?.[IMPORTED_STATE_KEY] === true
  const [closed, setClosed] = useState(() => {
    try {
      return localStorage.getItem(IMPORTED_NOTE_STORAGE) === '1'
    } catch {
      return false
    }
  })
  if (!arrived || closed) return null
  const close = () => {
    setClosed(true)
    try {
      localStorage.setItem(IMPORTED_NOTE_STORAGE, '1')
    } catch {
      // Not remembered; it only shows again after another import.
    }
  }
  return (
    <section role="status" className={`flex items-start gap-3 rounded-2xl bg-surface ${CARD_PAD}`} data-testid="imported-note">
      <p className="min-w-0 flex-1 text-[15px] leading-6 text-ink">{IMPORTED_NOTE_TEXT.text}</p>
      <button
        type="button"
        onClick={close}
        aria-label={IMPORTED_NOTE_TEXT.closeLabel}
        className={`-my-1 inline-flex min-h-9 shrink-0 items-center rounded-md px-2 text-[14px] font-semibold text-ink-2 hover:bg-hover ${FOCUS}`}
      >
        {IMPORTED_NOTE_TEXT.close}
      </button>
    </section>
  )
}

/**
 * Hero card (plan L §3, plan N): the total (the page's h1), the P&L so far, the money put in, the
 * value history (총 자산 against 투자원금, the only place it is drawn), the same money in the
 * S&P500, and the two things to do next, the photo import first. The breakdown is behind "자세히"
 * on `/portfolio`. Each figure is marked `data-figure` with its name so the screen check can tell
 * when the same named figure shows twice on one screen.
 */
function SummaryHeader({ s }: { s: Summary }) {
  const { currency, pick, format, formatOther } = useMoney()
  const unrealizedPct = pick(s.unrealized_pct, s.unrealized_pct_krw)
  // Realized gains and dividends are in the total amount but not in the (unrealized) return rate.
  const hasOtherPnl = s.realized_pnl !== 0 || s.dividends !== 0
  const krwShort = currency === 'KRW' && s.market_value_krw >= SHORT_FROM_KRW
  return (
    <section className={`rounded-2xl bg-surface ${CARD_PAD}`}>
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-[15px] font-semibold text-ink-2">{HERO_TEXT.title}</h1>
        <Link
          to={PORTFOLIO_PATH}
          aria-label={HERO_TEXT.detailLabel}
          className={`-mr-1 rounded-md px-1 py-0.5 text-[14px] font-semibold text-accent hover:underline ${FOCUS}`}
        >
          {HERO_TEXT.detail} <span aria-hidden="true">›</span>
        </Link>
      </div>
      <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
        <div className="num text-[34px] leading-tight font-bold tracking-tight sm:text-5xl" data-figure={HERO_TEXT.title}>
          {format(pick(s.market_value, s.market_value_krw))}
        </div>
        {krwShort && <div className="num text-lg font-medium text-ink-2">{formatKrwShort(s.market_value_krw)}</div>}
      </div>
      <div className="num mt-1 text-[13px] text-muted">
        {formatOther(s.market_value, s.market_value_krw)} · 원/달러 {s.usd_krw.toFixed(2)}
      </div>

      {/* One line for the P&L so far. Realized gains and dividends are in the amount but not in
          the (unrealized) rate: two bases, so then the rate is named instead of "+X원 (+Y%)". */}
      <p className="num mt-3 flex flex-wrap items-baseline gap-x-2 text-[17px] font-semibold" data-testid="hero-pnl" data-figure="손익">
        {/* The words a beginner meets first on home, each one tap from its meaning (ISSUE-100):
            "지금까지" opens its own card, "지금까지 손익" (`total-pnl`). */}
        <span className="font-medium text-ink-2">
          <Term id="total-pnl">{HERO_TEXT.soFar}</Term>
        </span>
        {hasOtherPnl ? (
          <>
            <PnL value={pick(s.total_pnl, s.total_pnl_krw)} />
            <span className="text-[14px] font-normal text-ink-2">
              {HERO_TEXT.unrealizedRate} <PnL pctOnly value={0} pct={unrealizedPct} />
            </span>
          </>
        ) : (
          <PnL value={pick(s.total_pnl, s.total_pnl_krw)} pct={unrealizedPct} />
        )}
      </p>
      {/* The money put in, by name (persona review): the P&L alone does not say what it is on. */}
      <p className="num mt-1 flex flex-wrap items-baseline gap-x-2 text-[15px]" data-testid="hero-cost">
        <span className="text-ink-2">
          <Term id="principal">{HERO_TEXT.cost}</Term>
        </span>
        <span className="font-semibold text-ink" data-figure={HERO_TEXT.cost}>
          {format(pick(s.cost_basis, s.cost_basis_krw))}
        </span>
      </p>

      <HistoryBlock />

      <SameMoneyLine />

      {/* The photo import is the main button (plan N: the first thing a newcomer does). */}
      <div className="mt-4 flex gap-2">
        <Link to="/import" className={`${PRIMARY_BUTTON} flex-1 sm:flex-none`}>
          <ImportIcon className="size-[18px]" />
          {HERO_TEXT.importHoldings}
        </Link>
        <Link
          to="/transactions"
          className={`flex h-11 items-center justify-center gap-1.5 rounded-xl bg-fill px-4 text-[15px] font-semibold text-ink hover:brightness-95 ${FOCUS}`}
        >
          <PlusIcon className="size-[18px]" />
          {HERO_TEXT.addTrade}
        </Link>
      </div>
    </section>
  )
}

/**
 * The value history inside the hero: the full history first; a single day has nothing to draw a
 * line through and says why instead; anything longer is drawn, however short ("짧으면 짧은 대로").
 * The chart opens on the shortest of 1개월 · 3개월 · 1년 · 전체 that covers every point.
 */
function HistoryBlock() {
  const full = usePortfolioHistory(undefined)
  return (
    <div className="mt-4 border-t border-line pt-3" data-testid="hero-history">
      {full.error ? (
        <>
          <HistoryHeading />
          <ErrorBox error={full.error} />
        </>
      ) : !full.data ? (
        <>
          <HistoryHeading />
          <Skeleton className="h-48" />
        </>
      ) : full.data.length < 2 ? (
        <>
          <HistoryHeading />
          <HistoryEmpty days={historySpanDays(full.data)} />
        </>
      ) : (
        <HistoryChart points={full.data} />
      )}
    </div>
  )
}

function HistoryHeading({ actions }: { actions?: ReactNode }) {
  return (
    <div className="mb-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
      <h2 className="text-[15px] font-semibold text-ink-2">{HISTORY_TEXT.title}</h2>
      {actions}
    </div>
  )
}

function HistoryChart({ points }: { points: HistoryPoint[] }) {
  const [range, setRange] = useState<RangeKey>(() => shortestCoveringRange(points, HOME_HISTORY_RANGES))
  // For 'ALL' this is the same query as the full history, so it is served from cache.
  const history = usePortfolioHistory(rangeStart(range))
  return (
    <>
      <HistoryHeading
        actions={<SegmentedControl label={HISTORY_TEXT.rangeLabel} options={HOME_HISTORY_RANGES} value={range} onChange={setRange} />}
      />
      {history.error ? (
        <ErrorBox error={history.error} />
      ) : history.data ? (
        <div className={history.isPlaceholderData ? 'opacity-50 transition-opacity' : ''}>
          <ValueHistoryChart points={history.data} />
          <p className="mt-1 text-[13px] text-muted">{HISTORY_TEXT.note}</p>
        </div>
      ) : (
        <Skeleton className="h-48" />
      )}
    </>
  )
}

/**
 * "같은 돈을 S&P500에 넣었다면 ○원": the server's replay of my own cash flows into SPY
 * (`/api/portfolio/benchmark`), last value. A past comparison, so no gain/loss colour. Draws
 * nothing while loading, on error, or when every trade is on one day (the value history above says
 * how to give the trades their dates; home stays short). The one place this figure is shown.
 */
function SameMoneyLine() {
  const { pick, format } = useMoney()
  const benchmark = useBenchmark(SPY)
  const same = sameMoneyIn(benchmark.data)
  if (same?.kind !== 'ok') return null
  const parts = sameMoneyParts(format(pick(same.other.usd, same.other.krw)))
  return (
    <p className="num mt-1 text-[15px] text-ink-2" data-testid="hero-sp500" data-figure="S&P500 같은 돈">
      {parts.before}
      <Term id="sp500" />
      {parts.after}
    </p>
  )
}

/**
 * First run (no trade yet): one step instead of an empty dashboard (plan L §1) — a photo of the
 * broker's holdings screen, or typing them in. Rules and policy are not steps: their defaults
 * already work. The title is this state's h1; nothing here promises a result.
 */
function StartCard() {
  return (
    <section className={`rounded-2xl bg-surface ${CARD_PAD}`}>
      <h1 className="text-[22px] font-bold text-ink">{START_TEXT.title}</h1>
      <p className="mt-1 text-[15px] leading-6 text-ink-2">{START_TEXT.intro}</p>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
        <Link to={START_LINKS.primary} className={`${PRIMARY_BUTTON} h-12 text-[16px]`}>
          <ImportIcon className="size-[18px]" />
          {START_TEXT.primary}
        </Link>
        <Link
          to={START_LINKS.secondary}
          className={`flex h-12 items-center justify-center rounded-xl bg-fill px-5 text-[15px] font-semibold text-ink hover:brightness-95 ${FOCUS}`}
        >
          {START_TEXT.secondary}
        </Link>
      </div>
      {/* The not-advice line is the shell's footer, once per screen. */}
      <p className="mt-3 text-[13px] text-ink-2">{START_TEXT.defaults}</p>
    </section>
  )
}

function DashboardSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <p role="status" className="sr-only">
        불러오는 중
      </p>
      <section className={`rounded-2xl bg-surface ${CARD_PAD}`}>
        <Skeleton className="h-4 w-14" />
        <Skeleton className="mt-2 h-11 w-56" />
        <Skeleton className="mt-2 h-4 w-44" />
        <Skeleton className="mt-3 h-6 w-52" />
        <Skeleton className="mt-2 h-5 w-64" />
        <Skeleton className="mt-4 h-11" />
      </section>
      <Card title={HOLDINGS_TEXT.title}>
        <HoldingsSkeleton />
      </Card>
    </div>
  )
}

function HoldingsSkeleton() {
  return (
    <div className="space-y-2">
      {[0, 1, 2].map((i) => (
        <div key={i} className="flex items-center gap-3 py-2">
          <Skeleton className="size-10" />
          <div className="flex-1 space-y-1.5">
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-3 w-32" />
          </div>
          <Skeleton className="hidden h-8 w-24 sm:block" />
          <div className="space-y-1.5">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="ml-auto h-3 w-12" />
          </div>
        </div>
      ))}
    </div>
  )
}
