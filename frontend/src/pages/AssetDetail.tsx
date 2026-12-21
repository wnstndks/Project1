import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import type { Holding } from '../api/client'
import { useAssetInfo, useAssetKinds, useConvertCurrency, useForecast, useHistory, useHoldings, useRuleCheck, useUsdKrw } from '../api/hooks'
import { KindBadge, KindCaution } from '../components/AssetKindBadge'
import { CandleChart, type CandleMa } from '../components/CandleChart'
import { CongressMention } from '../components/CongressTrades'
import { ForecastPanel } from '../components/ForecastPanel'
import { FundamentalsCard } from '../components/FundamentalsCard'
import { GuruHolders } from '../components/GuruHolders'
import { NewsCard } from '../components/NewsCard'
import { PriceForecastChart } from '../components/PriceForecastChart'
import { RuleCard } from '../components/RuleCard'
import { Term } from '../components/Term'
import { Card, ErrorBox, InfoRow, Muted, PnL, SegmentedControl, Skeleton } from '../components/ui'
import { AUTH_TEXT, isDemoSymbolRefusal } from '../lib/auth'
import { useMoney } from '../lib/currency'
import { daysAgo, displaySymbol, formatQty, formatUsd } from '../lib/format'
import { costVsPrice, costVsPriceSame, isSuspiciousCost } from '../lib/holdings'
import { HOLDINGS_TEXT } from '../lib/home'
import { BAND_FOLDED_KO, forecastLeads, horizonPhrase } from '../lib/forecast'
import { DEFAULT_MA_PERIODS, dayChange, fiftyTwoWeek, MA_PERIODS, sma } from '../lib/indicators'
import { MA_STYLE, type MaLine } from '../lib/priceChart'
import { changeLabel, quoteTimeLabel } from '../lib/quoteTime'
import { RANGE_OPTIONS, rangeStart, type RangeKey } from '../lib/ranges'
import { HOLDINGS_WITHOUT_CASH_KO } from '../lib/rules'
import { useDemoMode } from '../lib/session'
import { PRICE_CHECK_REASON } from '../lib/transactionChecks'

const CHART_RANGES = RANGE_OPTIONS.filter((o) => o.value === '1M' || o.value === '3M' || o.value === '6M' || o.value === '1Y')
type View = 'line' | 'candle'
const VIEW_OPTIONS: { value: View; label: string }[] = [
  { value: 'line', label: '선' },
  { value: 'candle', label: '캔들' },
]
/** Extra calendar days fetched before the range so the 120-day average exists from the first visible bar. */
const WARMUP_DAYS = 200
/** The 52-week high/low needs a full year of bars whatever range is shown. */
const YEAR_DAYS = 370

export function AssetDetail() {
  const { symbol = '' } = useParams()
  const info = useAssetInfo(symbol)
  const [range, setRange] = useState<RangeKey>('3M')
  const [view, setView] = useState<View>('line')
  const [periods, setPeriods] = useState<number[]>(DEFAULT_MA_PERIODS)
  const holdings = useHoldings()
  const fx = useUsdKrw().data?.price
  const { currency, pick, format, compact } = useMoney()
  const convert = useConvertCurrency()
  const demo = useDemoMode()
  const [confirmConvert, setConfirmConvert] = useState(false)
  // The fan the user asked to see from inside "이 예측, 믿을 만한가요?" while the numbers are folded.
  const [bandAsked, setBandAsked] = useState(false)

  // Coins in the won view show the Upbit KRW market, the price KRW holdings are valued at.
  const base = info.data?.symbol ?? symbol
  const upbit = info.data?.asset_type === 'crypto' && currency === 'KRW'
  const chartSymbol = upbit ? `KRW-${displaySymbol(base)}` : base
  const start = rangeStart(range) ?? daysAgo(365)
  const fetchStart = [daysAgo(WARMUP_DAYS, new Date(`${start}T00:00:00`)), daysAgo(YEAR_DAYS)].sort()[0]
  const history = useHistory(chartSymbol, fetchStart)

  const resolved = info.data?.symbol ?? ''
  const position = holdings.data?.find((h) => h.symbol === resolved)
  // Only held symbols are forecast; the same query feeds the ForecastPanel below.
  const forecast = useForecast(resolved, position !== undefined)
  // The fan is drawn on the chart only where a verdict passed, or when the user opened it on purpose.
  const forecastHorizons = forecast.data?.horizons
  const leads = forecastLeads(forecastHorizons)
  const showBand = forecastHorizons !== undefined && (leads || bandAsked)
  // Stock / ETF / coin and one plain line, the same words the home row shows.
  const kind = useAssetKinds(resolved ? [resolved] : []).data?.find((k) => k.symbol === resolved)

  // Upbit bars are already in KRW; other market prices are USD and use today's rate.
  const krw = currency === 'KRW' && fx !== undefined
  const scale = upbit || !krw ? 1 : fx
  const allBars = history.data
  const chart = useMemo(() => {
    const bars = (allBars ?? []).map((b) => ({
      ...b,
      open: b.open * scale,
      high: b.high * scale,
      low: b.low * scale,
      close: b.close * scale,
    }))
    const found = bars.findIndex((b) => b.date >= start)
    const from = found < 0 ? 0 : found
    const closes = bars.map((b) => b.close)
    const ma: MaLine[] = periods.map((n) => ({ n, values: sma(closes, n).slice(from) }))
    // The bar before the visible window gives the first visible bar its day change.
    const prevClose = from > 0 ? bars[from - 1].close : undefined
    return { all: bars, visible: bars.slice(from), prevClose, ma, extremes: fiftyTwoWeek(bars) }
  }, [allBars, scale, start, periods])

  // The demo only answers for its own ledger: say so in the server's words, with a way back.
  if (isDemoSymbolRefusal(info.error)) {
    return (
      <div className="py-8 text-center">
        <p role="status" className="text-sm text-ink-2">
          {info.error.message}
        </p>
        <Link to="/" className="mt-3 inline-block text-sm font-semibold text-accent hover:underline">
          {AUTH_TEXT.demoSymbolHome}
        </Link>
      </div>
    )
  }
  if (info.error) return <ErrorBox error={info.error} context="symbol" />
  if (!info.data) return <Muted>불러오는 중…</Muted>

  const coin = info.data.asset_type === 'crypto'
  const ticker = displaySymbol(resolved)
  const bars = chart.visible
  const last = chart.all.at(-1)
  const livePrice = position ? pick(position.price, position.price_krw) : last?.close
  // The dollar price shown beside a won headline. For a symbol that is not held it is the last
  // bar before conversion: `last.close` is already in the display currency, and printing it with
  // a "$" showed the won number as dollars. An Upbit bar is won from the start, so it has none.
  const liveUsd = position ? position.price : upbit ? undefined : allBars?.at(-1)?.close
  // Not held, won selected, but the rate has not arrived: the bars are still dollars, so the
  // headline says dollars rather than a dollar number with "원".
  const headlineInDollars = !position && currency === 'KRW' && !upbit && !krw
  const today = position ? { pct: position.day_change_pct } : dayChange(chart.all)
  // When the price is from: the holding's quote time, or for an unheld symbol its last bar's date.
  const asOf = position?.price_as_of ?? last?.date
  const quoteTime = asOf ? quoteTimeLabel(asOf) : undefined
  // Compare in the position's own currency so the verdict does not depend on the display toggle.
  const suspicious =
    position !== undefined &&
    isSuspiciousCost(
      position.currency === 'KRW' ? position.avg_cost_krw : position.avg_cost,
      position.currency === 'KRW' ? position.price_krw : position.price,
    )
  const avgCost = position ? pick(position.avg_cost, position.avg_cost_krw) : undefined
  const qty = position ? (coin ? `${formatQty(position.quantity)} ${ticker}` : `${formatQty(position.quantity)}주`) : ''
  const candleMa: CandleMa[] = chart.ma.map((m) => ({ ...m, ...(MA_STYLE[m.n] ?? { cssVar: '--muted' }) }))

  const togglePeriod = (n: number) =>
    setPeriods((prev) => (prev.includes(n) ? prev.filter((p) => p !== n) : [...prev, n].sort((a, b) => a - b)))

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-2xl font-bold">{ticker}</h1>
          {kind ? (
            <span className="flex flex-wrap items-center gap-x-2 text-sm text-muted">
              {info.data.name !== ticker && <span data-company-name="">{info.data.name}</span>}
              <KindBadge kind={kind} />
            </span>
          ) : (
            <span className="text-sm text-muted">
              <span data-company-name="">{info.data.name}</span>
              {coin ? ' · 코인' : ' · 미국 주식'}
            </span>
          )}
        </div>
        {kind?.one_line_ko && (
          <p className="mt-1 text-[14px] text-ink-2" data-testid="kind-line">
            {kind.one_line_ko}
          </p>
        )}
        <KindCaution kind={kind} className="mt-1" />
        {livePrice !== undefined && (
          <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="num text-3xl font-bold" data-figure="현재가">
              {headlineInDollars ? formatUsd(livePrice) : format(livePrice)}
            </span>
            {krw && !upbit && liveUsd !== undefined && <span className="num text-sm text-ink-2">{formatUsd(liveUsd)}</span>}
            {quoteTime && <span className="text-sm text-muted">{quoteTime}</span>}
            {today && (
              <span className="text-sm">
                <span className="mr-1 text-muted">{changeLabel(asOf, 'short')}</span>
                <PnL pctOnly value={0} pct={today.pct} />
              </span>
            )}
          </div>
        )}
        {/* The holding's own figures (quantity, average cost, P&L) are the "내 보유" block's under the
            chart, once (plan N): the header is the name, the price and today's move only. */}
        {position && <GuruHolders symbol={resolved} />}
        {/* House filings name stock tickers only; coins never match, so skip the request for them. */}
        {position?.asset_type === 'stock' && <CongressMention symbol={resolved} />}
      </div>

      <Card
        title={showBand ? '가격과 예측' : '가격'}
        actions={<SegmentedControl label="기간" options={CHART_RANGES} value={range} onChange={setRange} />}
      >
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <SegmentedControl label="보기" options={VIEW_OPTIONS} value={view} onChange={setView} />
          <div role="group" aria-label="평균 가격 선" className="flex flex-wrap gap-1.5">
            {MA_PERIODS.map((n) => {
              const on = periods.includes(n)
              return (
                <button
                  key={n}
                  type="button"
                  aria-pressed={on}
                  onClick={() => togglePeriod(n)}
                  className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent ${
                    on ? 'bg-accent-soft text-accent' : 'bg-fill text-ink-2 hover:text-ink'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="inline-block h-0.5 w-3 rounded"
                    style={{ background: on ? `var(${MA_STYLE[n].cssVar})` : 'var(--axis)' }}
                  />
                  {n}일
                </button>
              )
            })}
          </div>
        </div>
        {history.error ? (
          <ErrorBox error={history.error} />
        ) : !history.data ? (
          <Skeleton className="h-80" />
        ) : bars.length === 0 ? (
          <Muted>이 기간의 시세가 없습니다.</Muted>
        ) : (
          <div className={history.isPlaceholderData ? 'opacity-50 transition-opacity' : ''}>
            {view === 'line' ? (
              <PriceForecastChart
                bars={bars}
                prevClose={chart.prevClose}
                ma={chart.ma}
                horizons={showBand ? forecastHorizons : undefined}
                avgCost={avgCost}
                extremes={chart.extremes}
                format={format}
                compact={compact}
              />
            ) : (
              <CandleChart bars={bars} ma={candleMa} avgCost={avgCost} prevClose={chart.prevClose} format={format} />
            )}
          </div>
        )}
        {/* The band itself is explained by the chart's legend and footnote; this only says when it is absent.
            The "not advice" line is the app frame's footer, once per screen. */}
        <p className="mt-3 text-[13px] text-muted">
          {view === 'line' && !position
            ? '예측 띠는 보유 종목에만 그려집니다. '
            : view === 'candle'
              ? showBand
                ? '캔들 보기에는 예측 띠가 없습니다. 선 보기로 바꾸면 보입니다. '
                : ''
              : forecastHorizons !== undefined && !showBand
                ? `${BAND_FOLDED_KO} `
                : ''}
          {upbit ? '업비트 원화 시세.' : krw ? '달러 시세를 오늘 환율로 환산했습니다.' : '달러 시세.'}
        </p>
      </Card>

      {/* Right under the chart, the one block of my own figures (plan N), only when held. */}
      {!holdings.data ? (
        <Card title={MY_HOLDING_TITLE}>
          <Skeleton className="h-40" />
        </Card>
      ) : position ? (
        <MyHolding position={position} qty={qty} suspicious={suspicious} />
      ) : null}

      {/* The rule card's range-forecast line is put forward only where the forecast leads. */}
      {position && <RuleCard symbol={resolved} fx={fx} forecastTrusted={leads} />}

      {position?.asset_type === 'crypto' && position.currency === 'USD' && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <p className="text-ink-2">
              이 코인은 달러로 기록되어 있습니다. 업비트·빗썸에서 산 코인이라면 원화로 전환하세요. 각 거래를
              거래일 환율로 원화로 바꿔 다시 기록합니다.
            </p>
            {confirmConvert ? (
              <span className="flex gap-2">
                <button
                  type="button"
                  className="rounded-lg bg-ink px-3 py-1.5 text-[13px] font-medium text-surface disabled:opacity-50"
                  disabled={convert.isPending || demo}
                  title={demo ? AUTH_TEXT.demoReadOnly : undefined}
                  onClick={() =>
                    convert.mutate({ symbol: resolved, currency: 'KRW' }, { onSettled: () => setConfirmConvert(false) })
                  }
                >
                  원화로 전환 확인
                </button>
                <button type="button" className="text-[13px] text-ink-2 hover:underline" onClick={() => setConfirmConvert(false)}>
                  취소
                </button>
              </span>
            ) : (
              <button
                type="button"
                className="rounded-lg border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-hover disabled:opacity-50"
                disabled={demo}
                title={demo ? AUTH_TEXT.demoReadOnly : undefined}
                onClick={() => setConfirmConvert(true)}
              >
                원화(업비트)로 전환
              </button>
            )}
          </div>
          {convert.error && (
            <div className="mt-3">
              <ErrorBox error={convert.error} />
            </div>
          )}
        </Card>
      )}

      {/* Published company figures (D-036): facts about the company, after "my position" and before its news. */}
      <FundamentalsCard symbol={resolved} />

      {/* The card draws itself, or nothing when there is no news to show (not a developer message). */}
      <NewsCard symbol={resolved} />

      {/* Last (plan N): with no edge the panel is one "우위 없음" line and the rest is folded. */}
      <Card title="앞으로 예상">
        {!holdings.data ? (
          <Muted>불러오는 중…</Muted>
        ) : position ? (
          <ForecastPanel
            symbol={resolved}
            fx={fx}
            bandShown={showBand}
            onToggleBand={leads ? undefined : () => setBandAsked((v) => !v)}
          />
        ) : (
          <p className="text-sm text-ink-2">
            {/* A coin trades every day: its first horizon is "내일", not the next session (ISSUE-075). */}
            예측은 보유 종목만 계산합니다. 이 종목을 보유하면 {horizonPhrase('1d', coin)}·1주·1개월 뒤 가격 범위를 보여 줍니다.
          </p>
        )}
      </Card>
    </div>
  )
}

const MY_HOLDING_TITLE = '내 보유'

/**
 * "내 보유" (plan N): the asset page's one block of my own figures. On top, large and side by side,
 * what I paid on average and what one is worth now, with how far apart they are ("현재가가
 * 평균단가보다 ▲12.0% 높아요", the same helper and words as the home row, `costVsPrice`); under them
 * the quantity, the value, the P&L amount, the realized P&L and the share of the total. The rate
 * is said once, in the sentence, so the P&L row is the amount only.
 *
 * Every figure is the server's, picked by the display currency, with the other currency small
 * under the pair. The price is the header's headline repeated on purpose beside the average
 * (`data-figure-echo`: the comparison the user asked for, 2026-12-03); nothing else on the page
 * repeats a figure of this block.
 */
function MyHolding({ position, qty, suspicious }: { position: Holding; qty: string; suspicious: boolean }) {
  const { currency, pick, format, formatOther } = useMoney()
  const pair = costVsPrice(position, currency)
  // The rule card's own query (same cache); it says whether cash is written down.
  const withCash = useRuleCheck().data?.checks.find((c) => c.symbol === position.symbol)?.weight_includes_cash ?? false
  return (
    <Card title={MY_HOLDING_TITLE}>
      <div className="grid grid-cols-2 gap-3">
        <div className="min-w-0 rounded-xl bg-fill px-3 py-3">
          <div className="text-[13px] text-ink-2">
            <Term id="average-cost" />
          </div>
          <div className="num mt-0.5 text-[20px] leading-tight font-bold break-all text-ink sm:text-[24px]" data-figure={HOLDINGS_TEXT.avgCost}>
            {format(pair.avgCost)}
          </div>
          <div className="num mt-0.5 text-[13px] text-muted">{formatOther(position.avg_cost, position.avg_cost_krw)}</div>
        </div>
        <div className="min-w-0 rounded-xl bg-fill px-3 py-3">
          <div className="text-[13px] text-ink-2">{HOLDINGS_TEXT.price}</div>
          <div
            className="num mt-0.5 text-[20px] leading-tight font-bold break-all text-ink sm:text-[24px]"
            data-figure={HOLDINGS_TEXT.price}
            data-figure-echo=""
          >
            {format(pair.price)}
          </div>
          <div className="num mt-0.5 text-[13px] text-muted">{formatOther(position.price, position.price_krw)}</div>
        </div>
      </div>
      {/* `현재가가 평균단가보다 ▼−18.7%`: the sign and arrow say the direction, no word after them
          (ISSUE-100); `현재가가 평균단가와 같아요` when it rounds to zero. */}
      {pair.pct !== undefined && (
        <p className="num mt-3 text-[15px] text-ink" data-testid="cost-vs-price">
          {costVsPriceSame(pair.pct) ? (
            `${HOLDINGS_TEXT.costSameLead} ${HOLDINGS_TEXT.costSame}`
          ) : (
            <>
              {HOLDINGS_TEXT.costLead}{' '}
              <span className="font-semibold">
                <PnL pctOnly value={0} pct={pair.pct} digits={1} />
              </span>
            </>
          )}
        </p>
      )}
      {suspicious && (
        <p className="mt-2 text-[13px]">
          <Link
            to="/transactions?check=1"
            title={`${PRICE_CHECK_REASON}. 스크린샷에서 평균단가를 잘못 읽었을 수 있어요. 거래 페이지에서 수정하세요.`}
            // Amber, as on the home list: a thing to check. Red is for gains and for errors.
            className="rounded-md bg-warn-soft px-1.5 py-0.5 font-semibold text-warn hover:underline"
          >
            {HOLDINGS_TEXT.costCheckLink}
          </Link>
        </p>
      )}
      <dl className="mt-3 divide-y divide-line">
        <InfoRow label="수량" value={qty} />
        <InfoRow
          label={HOLDINGS_TEXT.value}
          value={
            <span data-figure={HOLDINGS_TEXT.value}>
              {format(pick(position.market_value, position.market_value_krw))}
              <span className="ml-1.5 text-[13px] font-normal text-muted">{formatOther(position.market_value, position.market_value_krw)}</span>
            </span>
          }
        />
        <InfoRow
          label={HOLDINGS_TEXT.pnl}
          value={
            <span data-figure={HOLDINGS_TEXT.pnl}>
              <PnL value={pick(position.unrealized_pnl, position.unrealized_pnl_krw)} />
            </span>
          }
        />
        <InfoRow label="실현손익" value={<PnL value={pick(position.realized_pnl, position.realized_pnl_krw)} />} />
        {/* The ledger's weight never counts written-down cash, while the card below then speaks of
            "현금까지 넣은 전체": with cash on record this one names its whole too (ISSUE-125). */}
        <InfoRow
          label={<Term id="weight" />}
          value={
            <>
              {withCash && <span className="mr-1.5 text-[13px] font-normal text-muted">{HOLDINGS_WITHOUT_CASH_KO}의</span>}
              <span data-figure="비중">{`${position.weight.toFixed(1)}%`}</span>
            </>
          }
        />
      </dl>
    </Card>
  )
}
