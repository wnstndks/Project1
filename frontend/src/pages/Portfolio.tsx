import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { HistoryPoint, Holding, Summary } from '../api/client'
import { useHoldings, usePortfolioHistory, useSummary } from '../api/hooks'
import { AllocationBar } from '../components/AllocationBar'
import { CompareCard } from '../components/CompareCard'
import { FundamentalsSummary } from '../components/FundamentalsSummary'
import { KimchiPremium } from '../components/KimchiPremium'
import { PortfolioForecastCard } from '../components/PortfolioForecastCard'
import { StressCard } from '../components/StressCard'
import { Card, ErrorBox, InfoRow, Muted, PnL, SegmentedControl, Skeleton } from '../components/ui'
import { HistoryEmpty, ValueHistoryChart } from '../components/ValueHistoryChart'
import { useMoney } from '../lib/currency'
import { MIN_HISTORY_DAYS, historySpanDays, shortestCoveringRange } from '../lib/history'
import { PORTFOLIO_TEXT } from '../lib/home'
import { RANGE_OPTIONS, rangeStart, type RangeKey } from '../lib/ranges'

/**
 * "내 자산 자세히" (`/portfolio`): what left the home page so home stays short. In reading order:
 * the P&L breakdown (open, with the note on what the figures include), the value history, the
 * one-month portfolio forecast, the past crashes applied to today's money, the asset mix and the kimchi premium (only when they say
 * something: two asset classes, or a coin position), the held stocks' published figures and the
 * investor comparison. The shell draws the "‹ 홈" link above the page.
 */
export function Portfolio() {
  const summary = useSummary()
  const holdings = useHoldings()

  if (summary.error)
    return (
      <Page>
        <ErrorBox error={summary.error} />
      </Page>
    )
  if (!summary.data)
    return (
      <Page busy>
        <Card title={PORTFOLIO_TEXT.breakdown}>
          <Skeleton className="h-48" />
        </Card>
        <Card title={PORTFOLIO_TEXT.history}>
          <Skeleton className="h-56" />
        </Card>
      </Page>
    )
  const s = summary.data

  if (s.holdings_count === 0 && s.realized_pnl === 0) {
    return (
      <Page>
        <Card>
          <Muted>
            {PORTFOLIO_TEXT.empty}{' '}
            <Link to="/" className="font-medium text-accent underline">
              {PORTFOLIO_TEXT.emptyLink}
            </Link>
          </Muted>
        </Card>
      </Page>
    )
  }

  const classes = s.allocation.filter((a) => a.market_value > 0)
  const showAllocation = classes.length >= 2
  const showKimchi = classes.some((a) => a.asset_type === 'crypto')
  const sideCards = Number(showAllocation) + Number(showKimchi)

  return (
    <Page>
      <BreakdownCard s={s} holdings={holdings.data} />

      <HistorySection />

      <Card title={PORTFOLIO_TEXT.forecast}>
        <PortfolioForecastCard usdKrw={s.usd_krw} />
      </Card>

      {/* Past crashes on today's money (plan M-B); nothing while loading or on an error. */}
      <StressCard />

      {sideCards > 0 && (
        <div className={`grid gap-4 ${sideCards === 2 ? 'lg:grid-cols-2' : ''}`}>
          {showAllocation && (
            <Card title={PORTFOLIO_TEXT.allocation}>
              <AllocationBar allocation={s.allocation} />
            </Card>
          )}
          {showKimchi && (
            <Card title={PORTFOLIO_TEXT.kimchi}>
              <KimchiPremium />
            </Card>
          )}
        </div>
      )}

      {/* Folded; renders nothing while loading, on an error or when no stock is held. */}
      <FundamentalsSummary />

      <CompareCard />
    </Page>
  )
}

function Page({ children, busy = false }: { children: ReactNode; busy?: boolean }) {
  return (
    <div className="space-y-4" aria-busy={busy || undefined}>
      <h1 className="text-[22px] font-bold text-ink">{PORTFOLIO_TEXT.title}</h1>
      {busy && (
        <p role="status" className="sr-only">
          불러오는 중
        </p>
      )}
      {children}
    </div>
  )
}

/**
 * Where the total return comes from, always open here: the backend's total, then its parts, then
 * the note on what each figure includes. `holdings` only counts the coins for the last sentence
 * of the note.
 */
function BreakdownCard({ s, holdings }: { s: Summary; holdings?: Holding[] }) {
  const { currency, pick, format } = useMoney()
  const unrealizedPct = pick(s.unrealized_pct, s.unrealized_pct_krw)
  // Realized gains and dividends are in the total amount but not in the (unrealized) return rate.
  const hasOtherPnl = s.realized_pnl !== 0 || s.dividends !== 0
  const hasStock = s.allocation.some((a) => a.asset_type === 'stock' && a.market_value > 0)
  // Display only: the coins' combined weight, to read them as one position (they move together).
  const coinCount = holdings?.filter((h) => h.asset_type === 'crypto').length ?? 0
  const coinWeight = s.allocation.find((a) => a.asset_type === 'crypto')?.weight ?? 0
  return (
    <Card title={PORTFOLIO_TEXT.breakdown}>
      <dl className="divide-y divide-line">
        <InfoRow label="총 수익" value={<PnL value={pick(s.total_pnl, s.total_pnl_krw)} />} />
        <InfoRow
          label="평가손익"
          value={<PnL value={pick(s.unrealized_pnl, s.unrealized_pnl_krw)} pct={unrealizedPct} />}
        />
        <InfoRow label="실현손익" value={<PnL value={pick(s.realized_pnl, s.realized_pnl_krw)} />} />
        <InfoRow label="배당 (세후)" value={format(pick(s.dividends, s.dividends_krw))} />
        {currency === 'KRW' && <InfoRow label="환차손익" value={<PnL value={s.fx_pnl_krw} />} />}
        <InfoRow label="투자원금" value={format(pick(s.cost_basis, s.cost_basis_krw))} />
        <InfoRow label="종목 수" value={`${s.holdings_count}개`} />
      </dl>
      <p className="mt-3 text-[13px] text-muted">
        총 수익은 평가손익 + 실현손익 + 배당입니다.
        {hasOtherPnl && ' 수익률은 지금 보유 중인 종목의 평가손익 기준이라, 실현손익과 배당은 금액에만 들어 있습니다.'}
        {currency === 'KRW' && ' 원화 투자원금은 매수일 환율로 계산해 환차손익이 포함됩니다.'}
        {hasStock &&
          ' 미국 주식은 한국 시간 밤에 거래되어 낮에는 전날 종가가 최신 시세이고, 변동은 그 종가와 그 전 거래일 종가의 차이입니다.'}
        {coinCount >= 2 &&
          ` 코인 ${coinCount}종은 함께 움직이는 편이라 사실상 한 포지션으로 보세요 (비중 합 ${coinWeight.toFixed(1)}%).`}
      </p>
    </Card>
  )
}

/**
 * Loads the full history first: under a week of data it shows a hint instead of a flat line,
 * otherwise the chart opens on the shortest preset range that covers every point.
 */
function HistorySection() {
  const full = usePortfolioHistory(undefined)
  if (full.error)
    return (
      <Card title={PORTFOLIO_TEXT.history}>
        <ErrorBox error={full.error} />
      </Card>
    )
  if (!full.data)
    return (
      <Card title={PORTFOLIO_TEXT.history}>
        <Skeleton className="h-56" />
      </Card>
    )
  const days = historySpanDays(full.data)
  if (days < MIN_HISTORY_DAYS)
    return (
      <Card title={PORTFOLIO_TEXT.history}>
        <HistoryEmpty days={days} />
      </Card>
    )
  return <HistoryChartCard points={full.data} />
}

function HistoryChartCard({ points }: { points: HistoryPoint[] }) {
  const [range, setRange] = useState<RangeKey>(() => shortestCoveringRange(points))
  // For 'ALL' this is the same query as the full history, so it is served from cache.
  const history = usePortfolioHistory(rangeStart(range))
  return (
    <Card
      title={PORTFOLIO_TEXT.history}
      actions={<SegmentedControl label="기간" options={RANGE_OPTIONS} value={range} onChange={setRange} />}
    >
      {history.error ? (
        <ErrorBox error={history.error} />
      ) : history.data ? (
        <div className={history.isPlaceholderData ? 'opacity-50 transition-opacity' : ''}>
          <ValueHistoryChart points={history.data} />
          <p className="mt-2 text-[13px] text-muted">시세 × 보유 수량 기준이며, 받은 배당은 포함하지 않습니다.</p>
        </div>
      ) : (
        <Skeleton className="h-56" />
      )}
    </Card>
  )
}
