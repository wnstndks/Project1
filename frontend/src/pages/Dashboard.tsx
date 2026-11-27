import { Link } from 'react-router-dom'

import type { Summary } from '../api/client'
import { useBenchmark, useHeldForecasts, useHoldings, useSparklines, useSummary } from '../api/hooks'
import { AttentionList } from '../components/AttentionList'
import { HoldingsCard } from '../components/HoldingsList'
import { ImportIcon, PlusIcon } from '../components/homeIcons'
import { Term } from '../components/Term'
import { Card, CARD_PAD, ErrorBox, Muted, PnL, Skeleton } from '../components/ui'
import { sameMoneyIn } from '../lib/benchmarks'
import { useMoney } from '../lib/currency'
import { formatKrwShort } from '../lib/format'
import { HERO_TEXT, HOLDINGS_TEXT, PORTFOLIO_PATH, START_LINKS, START_TEXT } from '../lib/home'
import { sameMoneyParts } from '../lib/welcome'

const SPY = ['SPY']

/** Won totals from one 억 up get a short reading beside the full number. */
const SHORT_FROM_KRW = 1e8

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
/** The one primary action of a card: ink, not the accent, so blue keeps meaning "link". */
const PRIMARY_BUTTON = `flex h-11 items-center justify-center gap-1.5 rounded-xl bg-ink px-5 text-[15px] font-semibold text-surface hover:opacity-90 ${FOCUS}`

/**
 * Home, kept short (phone first): the total with the P&L so far and the S&P500 line, at most
 * three things that want a look now, and the holdings. Everything else (the latest move, the
 * money put in, P&L breakdown, value history, forecast, asset mix, company figures, investor
 * comparison) is one tap away on `/portfolio`.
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
 * Hero card (plan L §3): the total (the page's h1), one line with the P&L so far, one line with
 * the same money in the S&P500, and the two things to do next. Everything else (the latest move,
 * the money put in, the breakdown) is behind "자세히" on `/portfolio`.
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
        <div className="num text-[34px] leading-tight font-bold tracking-tight sm:text-5xl">
          {format(pick(s.market_value, s.market_value_krw))}
        </div>
        {krwShort && <div className="num text-lg font-medium text-ink-2">{formatKrwShort(s.market_value_krw)}</div>}
      </div>
      <div className="num mt-1 text-[13px] text-muted">
        {formatOther(s.market_value, s.market_value_krw)} · 원/달러 {s.usd_krw.toFixed(2)}
      </div>

      {/* One line for the P&L so far. Realized gains and dividends are in the amount but not in
          the (unrealized) rate: two bases, so then the rate is named instead of "+X원 (+Y%)". */}
      <p className="num mt-3 flex flex-wrap items-baseline gap-x-2 text-[17px] font-semibold" data-testid="hero-pnl">
        <span className="font-medium text-ink-2">{HERO_TEXT.soFar}</span>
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
        <span className="text-ink-2">{HERO_TEXT.cost}</span>
        <span className="font-semibold text-ink">{format(pick(s.cost_basis, s.cost_basis_krw))}</span>
      </p>
      <SameMoneyLine />

      <div className="mt-4 flex gap-2">
        <Link to="/transactions" className={`${PRIMARY_BUTTON} flex-1 sm:flex-none`}>
          <PlusIcon className="size-[18px]" />
          {HERO_TEXT.addTrade}
        </Link>
        <Link
          to="/import"
          className={`flex h-11 items-center justify-center gap-1.5 rounded-xl bg-fill px-4 text-[15px] font-semibold text-ink hover:brightness-95 ${FOCUS}`}
        >
          <ImportIcon className="size-[18px]" />
          {HERO_TEXT.importHoldings}
        </Link>
      </div>
    </section>
  )
}

/**
 * "같은 돈을 S&P500에 넣었다면 ○원": the server's replay of my own cash flows into SPY
 * (`/api/portfolio/benchmark`), last value. A past comparison, so no gain/loss colour. Draws
 * nothing while loading, on error, or when every trade is on one day (the welcome page and the
 * import's date question explain that case; home stays short).
 */
function SameMoneyLine() {
  const { pick, format } = useMoney()
  const benchmark = useBenchmark(SPY)
  const same = sameMoneyIn(benchmark.data)
  if (same?.kind !== 'ok') return null
  const parts = sameMoneyParts(format(pick(same.other.usd, same.other.krw)))
  return (
    <p className="num mt-1 text-[15px] text-ink-2" data-testid="hero-sp500">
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
