import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { AssetKind, Holding, RuleCheck, Sparkline as SparklineData } from '../api/client'
import { useAssetKinds, useRuleCheck } from '../api/hooks'
import { kindsBySymbol, kindsRequest, shortKindLine } from '../lib/assetKinds'
import { useMoney } from '../lib/currency'
import { displaySymbol } from '../lib/format'
import { HOLDING_SORT_OPTIONS, isSuspiciousCost, sortHoldings, type HoldingSort } from '../lib/holdings'
import { HOLDINGS_TEXT as T, weightText } from '../lib/home'
import { ruleChip } from '../lib/rules'
import { KindBadge, KindCaution } from './AssetKindBadge'
import { RuleStatusChip } from './RuleStatusChip'
import { Sparkline } from './Sparkline'
import { Card, PnL, SegmentedControl } from './ui'

/** Where the "단가 확인" link sends the user: the check list on the transactions page. */
const CHECK_LINK = '/transactions?check=1'

const SPARK_COL = 'hidden w-24 shrink-0 lg:block'
const WEIGHT_COL = 'w-12 shrink-0 text-right'
const VALUE_COL = 'shrink-0 text-right sm:min-w-[10.25rem]'
const CHEVRON_COL = 'hidden size-4 shrink-0 lg:block'

// The phone row is three lines of fixed height that never wrap, so every row has the same shape.
const PHONE_LINE = 'flex items-center justify-between gap-x-3 whitespace-nowrap'

/**
 * The home card "보유 종목": the list with a small sort control on the title's line. The order is
 * a display choice only (`sortHoldings`), by weight until the user picks another.
 */
export function HoldingsCard({ holdings, sparklines }: { holdings: Holding[]; sparklines?: SparklineData[] }) {
  const [sort, setSort] = useState<HoldingSort>('weight')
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
 * One row per holding in the chosen order, kept to what a beginner reads first (plan L §3): the
 * name, what it is worth now (평가금액), the P&L (amount with its rate) and its share of the
 * total ("비중 41%", the server's `weight`, persona review). The price, my average cost and the
 * money put in are on the asset page the row opens. Under the name: the kind badge
 * (주식/ETF/코인) and the server's one plain line about the asset.
 *
 * All figures are the backend's, picked by the display currency; nothing is recomputed, so the
 * won P&L keeps each trade date's exchange rate. On a phone every row is the same three lines
 * (name and value · weight and P&L · kind); from `sm` up it is a table row under column names,
 * with the 30-day sparkline from `lg`.
 * Rule checks and kinds are one request each for the whole list, joined by symbol. Of the rule
 * chips only the stop line ("손절선 아래") is shown here (lead review): the trend-only reviews stay on the asset and
 * rules pages, so the home list carries one amber thing, not three shades of maybe.
 */
export function HoldingsList({ holdings, sparklines, sort = 'weight' }: {
  holdings: Holding[]
  sparklines?: SparklineData[]
  sort?: HoldingSort
}) {
  const { currency } = useMoney()
  const closes = new Map(sparklines?.map((s) => [s.symbol, s.closes]))
  const rules = useRuleCheck()
  const checks = new Map(rules.data?.checks.filter((c) => ruleChip(c).kind === 'stop').map((c) => [c.symbol, c]))
  const kinds = kindsBySymbol(useAssetKinds(kindsRequest(holdings.map((h) => h.symbol))).data)
  const rows = sortHoldings(holdings, sort, currency)
  return (
    <>
      {/* Visual column names. Each cell repeats its name for screen readers, so this is hidden from them. */}
      <div aria-hidden="true" className="hidden items-center gap-x-3 pb-1 text-[13px] text-muted sm:flex">
        <span className="min-w-0 flex-1">{T.nameColumn}</span>
        <span className={WEIGHT_COL}>{T.weightColumn}</span>
        <span className={SPARK_COL}>{T.sparkColumn}</span>
        <span className={VALUE_COL}>{T.valueColumn}</span>
        <span className={CHEVRON_COL} />
      </div>
      <ul aria-label={T.title}>
        {rows.map((h) => (
          <li key={h.symbol}>
            <HoldingRow holding={h} closes={closes.get(h.symbol) ?? []} check={checks.get(h.symbol)} kind={kinds.get(h.symbol)} />
          </li>
        ))}
      </ul>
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
      {line && <span className={short ? 'min-w-0 truncate' : 'min-w-0 break-keep line-clamp-2'}>{line}</span>}
    </>
  )
}

function HoldingRow({ holding: h, closes, check, kind }: { holding: Holding; closes: number[]; check?: RuleCheck; kind?: AssetKind }) {
  const { pick, format } = useMoney()
  const ticker = displaySymbol(h.symbol)
  const suspicious = isSuspiciousCost(h.avg_cost, h.price)

  // The backend's figures in the display currency. Won values are never USD x today's rate.
  const value = format(pick(h.market_value, h.market_value_krw))
  // Named on the phone line itself: `비중 41%`.
  const weight = `${T.weight} ${weightText(h.weight)}`
  const pnl = (
    <PnL
      digits={1}
      value={pick(h.unrealized_pnl, h.unrealized_pnl_krw)}
      pct={pick(h.unrealized_pct, h.unrealized_pct_krw)}
    />
  )

  // Chips never shrink or get clipped: in a narrow column they wrap under the ticker.
  const title = (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[15px] font-semibold text-ink">
      <span className="min-w-0 truncate">{ticker}</span>
      {check && <RuleStatusChip check={check} className="shrink-0" />}
    </div>
  )

  return (
    <>
      <Link
        to={`/assets/${encodeURIComponent(h.symbol)}`}
        className="-mx-3 block rounded-xl px-3 py-3 hover:bg-hover focus-visible:outline-2 focus-visible:outline-accent"
      >
        {/* Phone: three lines, the same three in every row. */}
        <div data-layout="phone" data-even-height="holdings-phone" className="num sm:hidden">
          <div className={`${PHONE_LINE} h-6`}>
            <span className="flex min-w-0 items-center gap-x-1.5 text-[15px] font-semibold text-ink">
              <span>{ticker}</span>
              {check && <RuleStatusChip check={check} />}
            </span>
            <span className="text-[15px] font-semibold text-ink">
              <span className="sr-only">{T.value} </span>
              {value}
            </span>
          </div>
          <div className={`${PHONE_LINE} h-5 text-[13px] text-muted`}>
            <span data-slot="weight">{weight}</span>
            <span className="font-semibold">
              <span className="sr-only">{T.pnl} </span>
              {pnl}
            </span>
          </div>
          <div className={`${PHONE_LINE} h-5 text-[13px] text-muted`}>
            <span className="flex min-w-0 items-center gap-x-1.5" data-slot="kind">
              <KindSlot holding={h} kind={kind} short />
            </span>
          </div>
        </div>

        {/* `sm` and up: one table row under the column names. */}
        <div data-layout="wide" className="num hidden items-center gap-x-3 sm:flex">
          {/* Neutral on purpose: colour is left to gains, losses and warnings. */}
          <span
            aria-hidden="true"
            className="flex size-10 shrink-0 items-center justify-center rounded-full bg-fill text-[15px] font-bold text-ink"
          >
            {ticker.charAt(0)}
          </span>
          <div className="min-w-0 flex-1">
            {title}
            <div className="mt-0.5 flex min-w-0 items-start gap-x-1.5 text-[13px] leading-5 text-muted" data-slot="kind">
              <KindSlot holding={h} kind={kind} />
            </div>
          </div>
          <span className={`${WEIGHT_COL} text-[14px] text-ink-2`} data-slot="weight">
            <span className="sr-only">{T.weight} </span>
            {weightText(h.weight)}
          </span>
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
      <KindCaution kind={kind} className="-mt-1 pb-2 sm:pl-[52px]" />
      {suspicious && (
        // Outside the row link (a link inside a link is invalid). Amber: a thing to check, not a loss.
        <p className="-mt-1 pb-2 text-[13px] sm:pl-[52px]">
          <Link to={CHECK_LINK} className="font-medium text-warn hover:underline">
            {T.costCheckLink}
          </Link>
        </p>
      )}
    </>
  )
}
