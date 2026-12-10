import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import type { CoachDiagnosis, Holding, Summary } from '../api/client'
import { useAssetKinds, useCoachDiagnosis, useCoachStress, useHoldings, useSummary } from '../api/hooks'
import { AllocationBar } from '../components/AllocationBar'
import { KindCaution } from '../components/AssetKindBadge'
import { BenchmarkSection } from '../components/BenchmarkSection'
import { FundamentalsSummary } from '../components/FundamentalsSummary'
import { KimchiPremium } from '../components/KimchiPremium'
import { PortfolioForecastCard } from '../components/PortfolioForecastCard'
import { StressCard } from '../components/StressCard'
import { SwingShare } from '../components/SwingShare'
import { Term } from '../components/Term'
import { Card, Disclosure, ErrorBox, InfoRow, PnL, SegmentedControl, Skeleton } from '../components/ui'
import {
  ANALYSIS_TAB_OPTIONS,
  ANALYSIS_TAB_PARAM,
  ANALYSIS_TEXT as T,
  analysisTabOf,
  breakdownNote,
  coinsTogether,
  CONCENTRATION_TEXT,
  DEFAULT_ANALYSIS_TAB,
  ETF_TEXT,
  swingFigure,
  topLine,
  usdNote,
  weightFigure,
  weightsIntro,
  weightsRest,
  type AnalysisTab,
} from '../lib/analysis'
import { kindsRequest } from '../lib/assetKinds'
import { useMoney } from '../lib/currency'
import { displaySymbol } from '../lib/format'
import { STRESS_TEXT } from '../lib/stress'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
/** Weight rows shown before the fold: a long ledger keeps the tab short. */
const TOP_WEIGHTS = 8

/**
 * "내 돈 자세히" (`/portfolio`, plan N step 3): the app's one analysis page, in four small tabs.
 * The chosen tab is in the address (`?tab=composition|swing|future`; the default 성과 has none), so
 * a link opens it and the back button returns to the tab before. Only the open tab is drawn, so
 * the heavier queries (the coach's past windows, the past crashes) run only when asked for.
 *
 * - 성과: where the P&L comes from (평가·실현·배당·환차; the total, the money put in and the P&L so
 *   far are the home hero's and are named here in words only) and the "same day, same money"
 *   curves.
 * - 구성: each holding's weight, one place too much (한 곳에 몰림), the asset mix and the dollar
 *   share, my ETFs, the kimchi premium (with a coin) and the held stocks' published figures.
 * - 흔들림: the one-year swing in won, each holding's share of it, and past crashes on today's
 *   money (the past-crash card's one place). Past figures: no gain/loss colour, no arrow.
 * - 앞으로: the one-month forecast of the whole and the way to the long-run simulation.
 *
 * Every figure is the server's, picked by the display currency; nothing is recomputed here. The
 * shell draws the "‹ 홈" link above the page and the one not-advice line under it.
 */
export function Portfolio() {
  const [params, setParams] = useSearchParams()
  const tab = analysisTabOf(params.get(ANALYSIS_TAB_PARAM))
  const summary = useSummary()
  // A new history entry per tab, so "back" returns to the tab before; other parameters are kept.
  const choose = (next: AnalysisTab) =>
    setParams((prev) => {
      const out = new URLSearchParams(prev)
      if (next === DEFAULT_ANALYSIS_TAB) out.delete(ANALYSIS_TAB_PARAM)
      else out.set(ANALYSIS_TAB_PARAM, next)
      return out
    })
  const busy = !summary.data && !summary.error

  return (
    <div className="space-y-4" aria-busy={busy || undefined}>
      <header>
        <h1 className="text-[22px] font-bold text-ink">{T.title}</h1>
        <p className="mt-1 text-[15px] text-ink-2">{T.intro}</p>
      </header>
      <SegmentedControl fullWidth label={T.tabsLabel} options={ANALYSIS_TAB_OPTIONS} value={tab} onChange={choose} />
      {summary.error ? (
        <ErrorBox error={summary.error} />
      ) : !summary.data ? (
        <>
          <p role="status" className="sr-only">
            {T.loading}
          </p>
          <Card>
            <Skeleton className="h-48" />
          </Card>
        </>
      ) : (
        <div className="space-y-4" data-tab={tab}>
          {tab === 'performance' && <PerformanceTab s={summary.data} />}
          {tab === 'composition' && <CompositionTab s={summary.data} />}
          {tab === 'swing' && <SwingTab s={summary.data} />}
          {tab === 'future' && <FutureTab s={summary.data} />}
        </div>
      )}
    </div>
  )
}

/** A tab with nothing to show: one plain sentence and the way to fix it. */
function EmptyCard({ text, to, link }: { text: string; to: string; link: string }) {
  return (
    <Card>
      <p className="py-4 text-center text-[15px] text-ink-2">
        {text}{' '}
        <Link to={to} className={`font-semibold text-accent underline ${FOCUS}`}>
          {link}
        </Link>
      </p>
    </Card>
  )
}

const NoHoldings = () => <EmptyCard text={T.noHoldings} to="/import" link={T.noHoldingsLink} />

// --- 성과 -----------------------------------------------------------------------------------------

function PerformanceTab({ s }: { s: Summary }) {
  // Nothing ever bought or received: nothing to take apart.
  if (s.holdings_count === 0 && s.realized_pnl === 0 && s.dividends === 0) {
    return <EmptyCard text={T.empty} to="/" link={T.emptyLink} />
  }
  return (
    <>
      <BreakdownCard s={s} />
      <BenchmarkSection />
    </>
  )
}

/**
 * Where the P&L comes from: its parts only. The total P&L, the total and the money put in are the
 * home hero's figures (plan N, one place each), named in the note in words. Each part is marked
 * `data-figure` with its name for the screen check.
 */
function BreakdownCard({ s }: { s: Summary }) {
  const { currency, pick, format } = useMoney()
  const note = breakdownNote({
    otherPnl: s.realized_pnl !== 0 || s.dividends !== 0,
    krw: currency === 'KRW',
    stock: s.allocation.some((a) => a.asset_type === 'stock' && a.market_value > 0),
  })
  return (
    <Card title={T.breakdown}>
      {/* How home's "지금까지" is made, in names only (ISSUE-099): no figure of the hero repeated. */}
      <p className="text-[14px] font-semibold text-ink-2" data-testid="breakdown-formula">
        {T.formula}
      </p>
      <dl className="mt-1 divide-y divide-line">
        <InfoRow
          label={T.unrealized}
          value={
            <span data-figure={T.unrealized}>
              <PnL value={pick(s.unrealized_pnl, s.unrealized_pnl_krw)} />
            </span>
          }
        />
        {/* Right under 평가손익, as the part of it it is, not a fourth part of the sum. */}
        {currency === 'KRW' && (
          <InfoRow
            label={
              <>
                {T.fx}
                <span className="block text-[13px] text-muted">{T.fxWithin}</span>
              </>
            }
            value={
              <span data-figure={T.fx}>
                <PnL value={s.fx_pnl_krw} />
              </span>
            }
          />
        )}
        <InfoRow
          label={T.realized}
          value={
            <span data-figure={T.realized}>
              <PnL value={pick(s.realized_pnl, s.realized_pnl_krw)} />
            </span>
          }
        />
        {/* A dividend is money received, not a move: a plain figure. */}
        <InfoRow label={T.dividends} value={<span data-figure={T.dividends}>{format(pick(s.dividends, s.dividends_krw))}</span>} />
      </dl>
      {note && <p className="mt-3 text-[13px] leading-5 text-muted">{note}</p>}
    </Card>
  )
}

// --- 구성 -----------------------------------------------------------------------------------------

function CompositionTab({ s }: { s: Summary }) {
  const holdings = useHoldings()
  if (s.holdings_count === 0) return <NoHoldings />
  const showKimchi = s.allocation.some((a) => a.asset_type === 'crypto' && a.market_value > 0)
  return (
    <>
      <WeightsCard q={holdings} />
      <AllocationCard s={s} holdings={holdings.data} />
      {holdings.data && <EtfCard holdings={holdings.data} />}
      {showKimchi && (
        <Card title={T.kimchi}>
          <KimchiPremium />
        </Card>
      )}
      {/* Folded; renders nothing while loading, on an error or when no stock is held. */}
      <FundamentalsSummary />
    </>
  )
}

/**
 * Each holding's weight (the server's `weight`, % of the invested value) as a bar, biggest first,
 * and under the list what a big one means (한 곳에 몰림). The rows are a list and are not marked as
 * figures; the line naming the biggest one is.
 */
function WeightsCard({ q }: { q: UseQueryResult<Holding[]> }) {
  if (q.error)
    return (
      <Card title={T.weights}>
        <ErrorBox error={q.error} />
      </Card>
    )
  if (!q.data)
    return (
      <Card title={T.weights}>
        <Skeleton className="h-40" />
      </Card>
    )
  const rows = [...q.data].sort((a, b) => b.weight - a.weight)
  const top = rows[0]
  if (!top) return null
  const line = topLine(displaySymbol(top.symbol))
  return (
    <Card title={T.weights}>
      <p className="text-[13px] leading-5 text-ink-2">{weightsIntro(rows.length)}</p>
      <ul className="mt-2">
        {rows.slice(0, TOP_WEIGHTS).map((h, i) => (
          <WeightRow key={h.symbol} h={h} rank={i + 1} />
        ))}
      </ul>
      {rows.length > TOP_WEIGHTS && (
        <Disclosure summary={weightsRest(rows.length - TOP_WEIGHTS)}>
          <ul>
            {rows.slice(TOP_WEIGHTS).map((h, i) => (
              <WeightRow key={h.symbol} h={h} rank={TOP_WEIGHTS + i + 1} />
            ))}
          </ul>
        </Disclosure>
      )}
      {/* Names the biggest holding without its figure: the top bar has it (ISSUE-104). */}
      <section aria-label={T.concentrationTitle} className="mt-4 border-t border-line pt-3">
        <h3 className="text-[15px] font-semibold text-ink">{T.concentrationTitle}</h3>
        <p className="num mt-1 text-[15px] font-semibold text-ink" data-testid="top-holding">
          {line.before}
          <Term id="weight" />
          {line.after}
        </p>
        <p className="mt-1 text-[14px] leading-6 text-ink-2">
          {CONCENTRATION_TEXT.before}
          <Term id="diversification">{CONCENTRATION_TEXT.term}</Term>
          {CONCENTRATION_TEXT.after}
        </p>
      </section>
    </Card>
  )
}

function WeightRow({ h, rank }: { h: Holding; rank: number }) {
  const width = Math.min(100, Math.max(0, h.weight))
  return (
    <li className="py-2" data-even-height="weight-rows">
      <div className="flex items-baseline justify-between gap-3">
        <Link
          to={`/assets/${encodeURIComponent(h.symbol)}`}
          className={`min-w-0 truncate text-[15px] font-semibold text-ink hover:underline ${FOCUS}`}
        >
          {displaySymbol(h.symbol)}
        </Link>
        {/* Marked by rank (never the ticker) so the screen check catches this weight said twice. */}
        <span className="num shrink-0 text-[14px] font-semibold text-ink" data-figure={weightFigure(rank)}>
          {h.weight.toFixed(1)}%
        </span>
      </div>
      {/* Decoration for the eye: the figure is written beside the name. One neutral colour. */}
      <div aria-hidden="true" className="mt-1.5 h-2 rounded-sm bg-fill">
        <div className="h-full rounded-r" style={{ width: `${width}%`, background: 'var(--series-1)' }} />
      </div>
    </li>
  )
}

/** Stocks against coins (the summary's mix), that coins move together, and the dollar share. */
function AllocationCard({ s, holdings }: { s: Summary; holdings?: Holding[] }) {
  const diagnosis = useCoachDiagnosis()
  const coins = holdings?.filter((h) => h.asset_type === 'crypto').length ?? 0
  return (
    <Card title={T.allocation}>
      <AllocationBar allocation={s.allocation} />
      {coins >= 2 && <p className="mt-3 text-[13px] leading-5 text-ink-2">{coinsTogether(coins)}</p>}
      <div className="mt-4 border-t border-line pt-3">
        <UsdShare q={diagnosis} />
      </div>
    </Card>
  )
}

/** The share held in dollar assets: the coach's `exposure.usd_pct`, with what it is a share of. */
function UsdShare({ q }: { q: UseQueryResult<CoachDiagnosis> }) {
  if (q.error) return <p className="text-[14px] text-ink-2">{T.usdFailed}</p>
  if (!q.data)
    return (
      <p role="status" className="text-[14px] text-ink-2">
        {T.usdLoading}
      </p>
    )
  const exposure = q.data.exposure
  if (q.data.empty || !exposure) return null
  return (
    <>
      <dl>
        <InfoRow label={T.usd} value={<span data-figure={T.usd}>{`${exposure.usd_pct.toFixed(1)}%`}</span>} />
      </dl>
      <p className="text-[13px] leading-5 text-ink-2">{usdNote(exposure.cash_pct !== null)}</p>
    </>
  )
}

/**
 * My ETFs and what an ETF is, only when the server's kinds (`/api/fundamentals/kinds`) say a
 * holding is one. While they load or if they fail, nothing is drawn rather than a guess. Each fund
 * keeps the server's plain line and, for a leveraged or inverse one, its caution.
 */
function EtfCard({ holdings }: { holdings: Holding[] }) {
  const kinds = useAssetKinds(kindsRequest(holdings.map((h) => h.symbol)))
  const etfs = (kinds.data ?? []).filter((k) => k.kind === 'etf')
  if (etfs.length === 0) return null
  return (
    <Card title={T.etf}>
      <ul className="space-y-2">
        {etfs.map((k) => (
          <li key={k.symbol}>
            <p className="text-[15px] text-ink">
              <span className="font-semibold">{displaySymbol(k.symbol)}</span>
              {k.one_line_ko && <span className="text-ink-2"> · {k.one_line_ko}</span>}
            </p>
            <KindCaution kind={k} className="mt-0.5" />
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[14px] leading-6 text-ink-2">
        <Term id="etf" />
        {ETF_TEXT.after}
      </p>
    </Card>
  )
}

// --- 흔들림 ---------------------------------------------------------------------------------------

function SwingTab({ s }: { s: Summary }) {
  if (s.holdings_count === 0) return <NoHoldings />
  return (
    <>
      <SwingCard />
      <StressSlot />
    </>
  )
}

/**
 * The one-year swing of today's mix in won, then which holdings make it (`SwingShare`). From the
 * coach's diagnosis (`/api/coach/diagnosis`), as sent. A past figure: plain ink, no arrow.
 */
function SwingCard() {
  const q = useCoachDiagnosis()
  let body: ReactNode
  if (q.error) body = <p className="text-[15px] text-ink-2">{T.swingFailed}</p>
  else if (!q.data) body = <Skeleton className="h-24" />
  else if (q.data.empty) body = <p className="text-[15px] text-ink-2">{T.noHoldings}</p>
  else {
    const d = q.data
    const f = swingFigure(d.risk.windows.find((w) => w.name === '1y'))
    body = (
      <>
        <p className="text-[14px] text-ink-2">
          <Term id="volatility">{T.swingTerm}</Term> · {T.swingLabel}
        </p>
        {f.usable && (
          <p className="num mt-1 text-[28px] leading-tight font-bold text-ink" data-figure={T.swing}>
            {f.value}
          </p>
        )}
        <p className="num mt-1 text-[14px] leading-6 text-ink-2">{f.sub}</p>
        <div className="mt-5 border-t border-line pt-4">
          <SwingShare d={d} />
        </div>
      </>
    )
  }
  return <Card title={T.swing}>{body}</Card>
}

/**
 * The past-crash card, here and nowhere else on this page. The card draws nothing on an error;
 * this tab says so in plain words instead of leaving a gap.
 */
function StressSlot() {
  const q = useCoachStress()
  if (q.error)
    return (
      <Card title={STRESS_TEXT.loadingTitle}>
        <p className="text-[15px] text-ink-2">{T.stressFailed}</p>
      </Card>
    )
  return <StressCard />
}

// --- 앞으로 ---------------------------------------------------------------------------------------

function FutureTab({ s }: { s: Summary }) {
  return (
    <>
      {s.holdings_count === 0 ? (
        <NoHoldings />
      ) : (
        <Card title={T.forecast}>
          <PortfolioForecastCard usdKrw={s.usd_krw} />
        </Card>
      )}
      <Card title={T.projectionTitle}>
        <p className="text-[15px] leading-6 text-ink-2">
          {T.projectionLead}{' '}
          <Link to="/projection" className={`font-semibold whitespace-nowrap text-accent hover:underline ${FOCUS}`}>
            {T.projectionLink} <span aria-hidden="true">›</span>
          </Link>
        </p>
      </Card>
    </>
  )
}
