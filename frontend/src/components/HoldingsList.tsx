import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { AssetKind, Holding, Sparkline as SparklineData } from '../api/client'
import { useAssetKinds } from '../api/hooks'
import { kindsBySymbol, kindsRequest, shortKindLine } from '../lib/assetKinds'
import { useMoney } from '../lib/currency'
import { displaySymbol } from '../lib/format'
import { costVsPrice, costVsPriceSame, HOLDING_SORT_OPTIONS, isSuspiciousCost, sortHoldings, type HoldingSort } from '../lib/holdings'
import { HOLDINGS_COST_NOTE, HOLDINGS_TEXT as T } from '../lib/home'
import { KindBadge, KindCaution } from './AssetKindBadge'
import { Sparkline } from './Sparkline'
import { TermText } from './Term'
import { Card, PnL, SegmentedControl } from './ui'

/** Where the "단가 확인" link sends the user: the check list on the transactions page. */
const CHECK_LINK = '/transactions?check=1'

const SPARK_COL = 'hidden w-24 shrink-0 lg:block'
const COST_COL = 'shrink-0 text-right sm:min-w-[11rem]'
const VALUE_COL = 'shrink-0 text-right sm:min-w-[9.5rem]'
const CHEVRON_COL = 'hidden size-4 shrink-0 lg:block'

// The phone row is four lines of fixed height that never wrap, so every row has the same shape.
const PHONE_LINE = 'flex items-center justify-between gap-x-3 whitespace-nowrap'

/**
 * The home card "보유 종목": the list with a small sort control on the title's line. The order is
 * a display choice only (`sortHoldings`), by 평가금액 until the user picks another.
 */
export function HoldingsCard({ holdings, sparklines }: { holdings: Holding[]; sparklines?: SparklineData[] }) {
  const [sort, setSort] = useState<HoldingSort>('value')
  return (
    <Card
      title={T.title}
      actionsInline
      actions={<SegmentedControl label={T.sortLabel} options={HOLDING_SORT_OPTIONS} value={sort} onChange={setSort} />}
    >
      <HoldingsList holdings={holdings} sparklines={sparklines} sort={sort} />
    </Card>
  )
}

/**
 * One row per holding in the chosen order, kept to what a holder looks for first (plan N): the
 * name with its kind and one plain line, what it is worth now (평가금액), the P&L amount, and what
 * I paid on average (평균단가) beside the price now (현재가) with how far apart they are
 * ("▲25.0% 높아요", the server's rate in the display currency, `costVsPrice`). The quantity, the
 * share of the total and the stop line are on the asset page the row opens (one place each).
 *
 * All figures are the backend's, picked by the display currency; nothing is recomputed, so the
 * won P&L and the won average cost keep each trade date's exchange rate (the same pair the asset
 * page's "내 보유" shows). The average cost and the price are facts with no colour; the rate
 * between them carries the gain/loss colour with its sign and arrow, like any P&L rate.
 * On a phone every row is the same four lines (name and value · kind line on its own, so it is
 * never cut · the two prices · the P&L amount, with the rate between the prices under 현재가);
 * from `sm` up it is a table row under column names, with the 30-day sparkline from `lg`.
 */
export function HoldingsList({ holdings, sparklines, sort = 'value' }: {
  holdings: Holding[]
  sparklines?: SparklineData[]
  sort?: HoldingSort
}) {
  const { currency } = useMoney()
  const closes = new Map(sparklines?.map((s) => [s.symbol, s.closes]))
  const kinds = kindsBySymbol(useAssetKinds(kindsRequest(holdings.map((h) => h.symbol))).data)
  const rows = sortHoldings(holdings, sort, currency)
  return (
    <>
      {/* Visual column names. Each cell repeats its name for screen readers, so this is hidden from them. */}
      <div aria-hidden="true" className="hidden items-center gap-x-3 pb-1 text-[13px] text-muted sm:flex">
        <span className="min-w-0 flex-1">{T.nameColumn}</span>
        <span className={COST_COL}>{T.costColumn}</span>
        <span className={SPARK_COL}>{T.sparkColumn}</span>
        <span className={VALUE_COL}>{T.valueColumn}</span>
        <span className={CHEVRON_COL} />
      </div>
      <ul aria-label={T.title}>
        {rows.map((h) => (
          <li key={h.symbol}>
            <HoldingRow holding={h} closes={closes.get(h.symbol) ?? []} kind={kinds.get(h.symbol)} />
          </li>
        ))}
      </ul>
      {/* The word's card, once for the list: a button cannot sit inside a row link. */}
      <p className="pt-2 text-[13px] leading-5 text-muted" data-testid="cost-note">
        <TermText segments={HOLDINGS_COST_NOTE} />
      </p>
    </>
  )
}

/**
 * The line under the name: the kind badge and the server's one plain line (from the ETF catalog
 * or the stock's sector); the phone row takes the short form (`shortKindLine`). While the kinds load, or when the server has no line, the coin's name the
 * backend gives ("Bitcoin") stands in; a stock with neither shows nothing. For a beginner that line
 * is the explanation of the holding, so the wide row lets it wrap onto a second line (word by word)
 * instead of ending in "…"; the phone row keeps its one fixed-height line with the short form.
 */
function KindSlot({ holding: h, kind, short = false }: { holding: Holding; kind?: AssetKind; short?: boolean }): ReactNode {
  const ticker = displaySymbol(h.symbol)
  const name = h.name && h.name !== h.symbol && h.name !== ticker ? h.name : undefined
  const line = (short ? shortKindLine(kind) : kind?.one_line_ko) ?? name
  return (
    <>
      {kind && <KindBadge kind={kind} />}
      {/* Between `sm` and `md` the name column is narrowest (the price column beside it), so the
          longest catalog lines may take a third line there rather than end in "…". */}
      {line && (
        <span
          className={short ? 'min-w-0 truncate' : 'min-w-0 break-keep line-clamp-3 md:line-clamp-2'}
          // The provider's name standing in for the line is a company name, not our words (ISSUE-102).
          data-company-name={line === name ? '' : undefined}
        >
          {line}
        </span>
      )}
    </>
  )
}

/**
 * `▼−18.7%`: the rate between the two prices with its colour, sign and arrow, and no word after it
 * (ISSUE-100); `같아요` when it rounds to zero. On the phone row the lead is visible
 * (`평균단가보다 ▼−18.7%`, under 현재가); in the wide row the column name says it and a screen reader
 * hears the lead. Empty (but present, so every phone row keeps the same cells) when the average
 * cost looks misread.
 */
function CostRate({ pct, lead }: { pct: number | undefined; lead: 'visible' | 'hidden' }) {
  if (pct === undefined) return <span className="whitespace-nowrap" data-slot="cost-rate" />
  const same = costVsPriceSame(pct)
  const leadText = lead === 'visible' ? (same ? T.costSameShort : T.costLeadShort) : same ? T.costSameLead : T.costLead
  return (
    <span className="whitespace-nowrap" data-slot="cost-rate">
      <span className={lead === 'visible' ? 'text-muted' : 'sr-only'}>{leadText} </span>
      {same ? <span className="text-ink-2">{T.costSame}</span> : <PnL pctOnly value={0} pct={pct} digits={1} />}
    </span>
  )
}

function HoldingRow({ holding: h, closes, kind }: { holding: Holding; closes: number[]; kind?: AssetKind }) {
  const { currency, pick, format } = useMoney()
  const ticker = displaySymbol(h.symbol)
  const suspicious = isSuspiciousCost(h.avg_cost, h.price)

  // The backend's figures in the display currency. Won values are never USD x today's rate.
  const value = format(pick(h.market_value, h.market_value_krw))
  // The same pair as the asset page's "내 보유" (`costVsPrice`): the won average cost is the won
  // cost at each trade date's rate divided by the quantity, not dollars x today.
  const pair = costVsPrice(h, currency)
  const avgCost = format(pair.avgCost)
  const price = format(pair.price)
  const pnl = <PnL value={pick(h.unrealized_pnl, h.unrealized_pnl_krw)} />

  return (
    <>
      <Link
        to={`/assets/${encodeURIComponent(h.symbol)}`}
        className="-mx-3 block rounded-xl px-3 py-3 hover:bg-hover focus-visible:outline-2 focus-visible:outline-accent"
      >
        {/* Phone: four lines, the same four in every row (24 + 20 + 20 + 20 = 84px). */}
        <div data-layout="phone" data-even-height="holdings-phone" className="num sm:hidden">
          <div className={`${PHONE_LINE} h-6`}>
            <span className="min-w-0 text-[15px] font-semibold text-ink">{ticker}</span>
            <span className="text-[15px] font-semibold text-ink">
              <span className="sr-only">{T.value} </span>
              {value}
            </span>
          </div>
          {/* The kind line has the whole width, so its short form is never cut. */}
          <div className={`${PHONE_LINE} h-5 text-[13px] text-muted`}>
            <span className="flex min-w-0 items-center gap-x-1.5" data-slot="kind">
              <KindSlot holding={h} kind={kind} short />
            </span>
          </div>
          {/* What I paid on average and the price now, each named. */}
          <div className={`${PHONE_LINE} h-5 text-[13px] text-muted`}>
            <span data-slot="avg-cost">
              {T.avgCost} <span className="text-ink-2">{avgCost}</span>
            </span>
            <span data-slot="price">
              {T.price} <span className="text-ink-2">{price}</span>
            </span>
          </div>
          {/* The P&L amount, and under the price how far it is from the average ("평균단가보다 ▼−18.7%"). */}
          <div className={`${PHONE_LINE} h-5 text-[13px] text-muted`}>
            <span>
              <span>{T.pnl}</span> <span className="font-semibold">{pnl}</span>
            </span>
            <CostRate pct={pair.pct} lead="visible" />
          </div>
        </div>

        {/* `sm` and up: one table row under the column names. */}
        <div data-layout="wide" className="num hidden items-center gap-x-3 sm:flex">
          {/* Neutral on purpose: colour is left to gains, losses and warnings. From `lg` only: below
              that its 52px go to the name column, so the line under the name keeps to two lines
              beside the 평균단가 column instead of ending in "…". */}
          <span
            aria-hidden="true"
            className="hidden size-10 shrink-0 items-center justify-center rounded-full bg-fill text-[15px] font-bold text-ink lg:flex"
          >
            {ticker.charAt(0)}
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[15px] font-semibold text-ink">
              <span className="min-w-0 truncate">{ticker}</span>
            </div>
            <div className="mt-0.5 flex min-w-0 items-start gap-x-1.5 text-[13px] leading-5 text-muted" data-slot="kind">
              <KindSlot holding={h} kind={kind} />
            </div>
          </div>
          <div className={COST_COL}>
            {/* The eye reads the names in the column name ("평균단가 → 현재가"); a screen reader hears them here. */}
            <div className="text-[14px] text-ink-2">
              <span data-slot="avg-cost">
                <span className="sr-only">{T.avgCost} </span>
                {avgCost}
              </span>
              <span aria-hidden="true" className="mx-1 text-muted">
                →
              </span>
              <span data-slot="price">
                <span className="sr-only">{T.price} </span>
                {price}
              </span>
            </div>
            {pair.pct !== undefined && (
              <div className="mt-0.5 text-[13px]">
                <CostRate pct={pair.pct} lead="hidden" />
              </div>
            )}
          </div>
          <span className={SPARK_COL}>
            <Sparkline closes={closes} />
          </span>
          <div className={VALUE_COL}>
            <div className="text-[15px] font-semibold text-ink">
              <span className="sr-only">{T.value} </span>
              {value}
            </div>
            <div className="mt-0.5 text-[13px] font-semibold">
              <span className="sr-only">{T.pnl} </span>
              {pnl}
            </div>
          </div>
          <svg aria-hidden="true" viewBox="0 0 20 20" className={`text-muted ${CHEVRON_COL}`}>
            <path d="M7.5 5l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
      </Link>
      {/* Outside the row link, like the cost check, so the phone rows keep one height. */}
      <KindCaution kind={kind} className="-mt-1 pb-2 lg:pl-[52px]" />
      {suspicious && (
        // Outside the row link (a link inside a link is invalid). Amber: a thing to check, not a loss.
        <p className="-mt-1 pb-2 text-[13px] lg:pl-[52px]">
          <Link to={CHECK_LINK} className="font-medium text-warn hover:underline">
            {T.costCheckLink}
          </Link>
        </p>
      )}
    </>
  )
}
