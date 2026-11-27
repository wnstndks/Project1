import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { Holding, Summary } from '../api/client'
import { useAssetKinds, useBenchmark, useHoldings, useSummary, useTransactions } from '../api/hooks'
import { KindCaution } from '../components/AssetKindBadge'
import { Term, TermText } from '../components/Term'
import { CARD_PAD, ErrorBox, PnL, Skeleton } from '../components/ui'
import { kindsRequest } from '../lib/assetKinds'
import { sameMoneyIn } from '../lib/benchmarks'
import { useMoney } from '../lib/currency'
import { displaySymbol, formatDate } from '../lib/format'
import { asOfLine, estimatedDateNote, sameMoneyParts, WELCOME_TEXT as T } from '../lib/welcome'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
const PRIMARY_BUTTON = `flex h-12 w-full items-center justify-center rounded-xl bg-ink px-5 text-[16px] font-semibold text-surface hover:opacity-90 sm:w-auto ${FOCUS}`
const SPY = ['SPY']

/**
 * "내 투자 한눈에" (`/welcome`, plan L §1): where an import lands, and reachable again from 전체.
 * Four cards for someone who just put their holdings in: ① what it all is worth, how many
 * holdings and the P&L so far; ② how much of it is the largest holding, with what "한 곳에 몰림"
 * means; ③ the same money in the S&P500 (the server's replay of my own cash flows into SPY);
 * ④ my ETFs and what an ETF is, when one is held. Then one button home.
 *
 * Every figure is the server's (`/api/portfolio/summary`, `/holdings`, `/benchmark`), picked by
 * the display currency; nothing is recomputed. The P&L is a fact and keeps the gain/loss colour
 * with its sign and arrow (`PnL`); the S&P500 line is a past comparison and has neither.
 */
export function Welcome() {
  const summary = useSummary()
  const holdings = useHoldings()

  if (summary.error) return <ErrorBox error={summary.error} />
  if (!summary.data || !holdings.data) return <WelcomeSkeleton />
  const s = summary.data

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-[22px] font-bold text-ink">{T.title}</h1>
        <p className="mt-1 text-[15px] text-ink-2">{T.intro}</p>
      </header>

      {s.holdings_count === 0 ? (
        <Box>
          <p className="text-[15px] text-ink-2">{T.empty}</p>
          <Link to="/import" className={`mt-4 ${PRIMARY_BUTTON}`}>
            {T.emptyLink}
          </Link>
        </Box>
      ) : (
        <>
          <TotalCard s={s} />
          <TopHoldingCard holdings={holdings.data} />
          <SameMoneyCard />
          <EtfSlot holdings={holdings.data} />
        </>
      )}

      <Link to="/" className={PRIMARY_BUTTON}>
        {T.home}
      </Link>
      <p className="text-[13px] text-muted">{T.footer}</p>
    </div>
  )
}

function Box({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className={`rounded-2xl bg-surface ${CARD_PAD}`}>
      {title && <h2 className="text-[15px] font-semibold text-ink-2">{title}</h2>}
      {children}
    </section>
  )
}

/** ① What it is worth, how many holdings, and the P&L so far (realized and dividends included). */
function TotalCard({ s }: { s: Summary }) {
  const { pick, format } = useMoney()
  return (
    <Box title={T.totalTitle}>
      <div className="mt-1 flex flex-wrap items-baseline gap-x-2">
        <span className="num text-[30px] leading-tight font-bold text-ink">{format(pick(s.market_value, s.market_value_krw))}</span>
        <span className="text-[15px] text-ink-2">{T.holdingsCount(s.holdings_count)}</span>
      </div>
      <p className="num mt-2 flex flex-wrap items-baseline gap-x-2 text-[15px]">
        <span className="text-ink-2">{T.totalPnl}</span>
        <span className="font-semibold">
          <PnL value={pick(s.total_pnl, s.total_pnl_krw)} />
        </span>
      </p>
    </Box>
  )
}

/** ② The largest holding's weight (the server's `weight`, % of the invested value), and what a big one means. */
function TopHoldingCard({ holdings }: { holdings: Holding[] }) {
  const top = [...holdings].sort((a, b) => b.weight - a.weight)[0]
  if (!top) return null
  const line = T.topLine(displaySymbol(top.symbol), `${top.weight.toFixed(0)}%`)
  return (
    <Box title={T.topTitle}>
      <p className="num mt-1 text-[17px] font-semibold text-ink">
        {line.before}
        <Term id="weight" />
        {line.after}
      </p>
      <p className="mt-2 text-[14px] leading-6 text-ink-2">{T.concentration}</p>
    </Box>
  )
}

/**
 * ③ The same money in the S&P500: the server replays each of my buys and sells, on its own day and
 * in won, into SPY and values it at the last close. With every trade on one day there is nothing
 * to compare yet, and the card says how to give it a date. My own total is the total card's (one
 * source); this card says when the start is a roughly picked date.
 */
function SameMoneyCard() {
  const { pick, format } = useMoney()
  const benchmark = useBenchmark(SPY)
  const trades = useTransactions()
  const same = sameMoneyIn(benchmark.data)
  const estimated = estimatedDateNote(trades.data, (iso) => formatDate(iso, 'long'))
  if (benchmark.error || (!benchmark.data && !benchmark.isPending)) return null
  if (!benchmark.data) {
    return (
      <Box title={T.spTitle}>
        <Skeleton className="mt-2 h-6 w-56" />
      </Box>
    )
  }
  if (!same) return null
  if (same.kind === 'no_dates') {
    return (
      <Box title={T.spTitle}>
        <p className="mt-1 text-[15px] text-ink-2">{T.noDates}</p>
        <Link to="/import" className={`mt-2 inline-flex min-h-11 items-center text-[15px] font-semibold text-accent hover:underline ${FOCUS}`}>
          {T.noDatesLink} <span aria-hidden="true">&nbsp;›</span>
        </Link>
      </Box>
    )
  }
  const parts = sameMoneyParts(format(pick(same.other.usd, same.other.krw)))
  return (
    <Box title={T.spTitle}>
      <p className="num mt-1 text-[17px] font-semibold text-ink">
        {parts.before}
        <Term id="sp500" />
        {parts.after}
      </p>
      {estimated && (
        <p className="num mt-1 text-[14px] leading-6 text-ink-2" data-testid="sp-estimated">
          {estimated}
        </p>
      )}
      <p className="mt-2 text-[13px] text-muted">
        {asOfLine(formatDate(same.date, 'long'))} · <TermText segments={T.spNote} />
      </p>
    </Box>
  )
}

/**
 * ④ My ETFs and what an ETF is, only when the server's kinds (`/api/fundamentals/kinds`) say a
 * holding is one. While they load or if they fail, nothing is drawn rather than a guess. Each fund
 * keeps the server's plain line and, for a leveraged or inverse one, its caution.
 */
function EtfSlot({ holdings }: { holdings: Holding[] }) {
  const kinds = useAssetKinds(kindsRequest(holdings.map((h) => h.symbol)))
  const etfs = (kinds.data ?? []).filter((k) => k.kind === 'etf')
  if (etfs.length === 0) return null
  return (
    <Box title={T.etfTitle}>
      <ul className="mt-2 space-y-2">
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
        <TermText segments={T.etfWhat} />
      </p>
    </Box>
  )
}

function WelcomeSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <p role="status" className="sr-only">
        불러오는 중
      </p>
      <Skeleton className="h-8 w-40" />
      <Skeleton className="h-32" />
      <Skeleton className="h-28" />
      <Skeleton className="h-28" />
    </div>
  )
}
