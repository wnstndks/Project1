import type { ReactNode } from 'react'
import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from 'recharts'

import { COVERAGE_PHRASE } from '../lib/forecast'
import { formatDate, formatKrwCompact, formatPct, isoDate } from '../lib/format'
import type { Extreme } from '../lib/indicators'
import {
  buildRows,
  DAY_MS,
  dayStart,
  isNear,
  labelSide,
  MA_STYLE,
  priceDomain,
  tickLabel,
  todayStart,
  type MaLine,
  type ChartBar,
  type ForecastPoint,
  type Row,
} from '../lib/priceChart'
import { BandSwatch, ChartLegend, LineSwatch, PnL, VolumeSwatch } from './ui'

type Props = {
  /** Visible bars, already in the display currency. */
  bars: ChartBar[]
  /** Close of the bar just before `bars`, so the first visible bar has its day change too. */
  prevClose?: number
  /** Enabled moving averages, values aligned with `bars`. */
  ma: MaLine[]
  horizons?: ForecastPoint[]
  avgCost?: number
  extremes?: Extreme | null
  format: (v: number) => string
  compact: (v: number) => string
}

export const BAND_LEGEND = `예측 범위(${COVERAGE_PHRASE}) · 점선은 예상 중간값`
export const NO_DIRECTION_NOTE =
  '예측 띠는 변동 폭만 참고하세요. 위로 갈지 아래로 갈지는 단순한 통계 기준보다 잘 맞힌다고 확인되지 않았어요.'

/** Share of the x range within which the 52-week-high dot counts as "beside" today's line. */
const NEAR_TODAY = 0.2

/**
 * "오늘" above the plot, centred on today's line, in the chart's top margin. Nothing else is
 * drawn there, so it cannot land on a mark or on another label, whichever side of the line they
 * are on, and at the right edge half of it fits in the right margin.
 */
const TODAY_LABEL = { value: '오늘', position: 'top', fill: 'var(--muted)', fontSize: 11 } as const

/**
 * Where the "52주 최고" label goes. Above its dot by default. "오늘" is written above the plot,
 * centred on today's line (`TODAY_LABEL`), and a high set in the last few bars sits right under
 * the plot's top edge beside that line: a label above the dot would touch "오늘" on a phone (the
 * plot is about 240px wide at 390px). There the high is labelled to the left of its dot, at the
 * dot's own height, which is clear of the top margin where "오늘" is.
 *
 * ISSUE-065: an earlier fix moved only this label and assumed "오늘" was drawn to the right of
 * its line. It was not (`insideTopRight` on a zero-width line puts the text on the left), so the
 * two still met. The test now lays the chart out and compares the drawn boxes.
 */
// oxlint-disable-next-line react/only-export-components -- pure placement rule, exported for its test
export function highLabelPosition(highT: number, todayT: number, first: number, last: number): 'top' | 'left' {
  const span = last - first
  return span > 0 && Math.abs(todayT - highT) <= span * NEAR_TODAY ? 'left' : 'top'
}

export function PriceForecastChart({ bars, prevClose, ma, horizons = [], avgCost, extremes, format, compact }: Props) {
  const rows = buildRows(bars, ma, horizons, prevClose)
  const first = rows[0]?.t ?? 0
  const lastBar = bars.at(-1)
  const lastT = rows.at(-1)?.t ?? 0
  const inWindow = (date: string) =>
    lastBar !== undefined && dayStart(date) >= first && dayStart(date) <= dayStart(lastBar.date)
  const showHigh = extremes !== null && extremes !== undefined && inWindow(extremes.highDate)
  const showLow = extremes !== null && extremes !== undefined && inWindow(extremes.lowDate)

  // Decide the average-cost line on the price data alone, then let the marks that are shown pad the axis.
  const dataDomain = priceDomain(rows)
  const dataSpan = dataDomain[1] - dataDomain[0]
  const showAvg = avgCost !== undefined && isNear(avgCost, dataDomain[0], dataDomain[1], dataSpan)
  const extras = [
    ...(showAvg ? [avgCost] : []),
    ...(showHigh ? [extremes.high] : []),
    ...(showLow ? [extremes.low] : []),
  ]
  const domain = priceDomain(rows, extras)
  const volumeMax = Math.max(0, ...rows.map((r) => r.volume ?? 0))
  const hasForecast = rows.length > bars.length
  // The band is honest about spread only unless every horizon's direction passed the live verdict.
  const noDirection = hasForecast && !horizons.every((h) => h.direction_edge === true)

  const todayT = todayStart()

  // Legend: the series only. Marks with their own label in the plot (내 평균, 52주) are not repeated.
  const legend: { label: string; swatch: ReactNode }[] = [
    { label: '종가', swatch: <LineSwatch color="var(--series-1)" width={2} /> },
    ...ma.map((m) => {
      const s = MA_STYLE[m.n] ?? { cssVar: '--muted', label: `${m.n}일 평균` }
      return { label: s.label, swatch: <LineSwatch color={`var(${s.cssVar})`} dash={s.dash} /> }
    }),
    { label: '거래량 (상승일·하락일)', swatch: <VolumeSwatch /> },
  ]
  if (hasForecast) legend.push({ label: BAND_LEGEND, swatch: <BandSwatch /> })

  return (
    <div>
      {/* One named image for assistive tech; the legend below carries the series in text. */}
      <div className="h-80" role="img" aria-label="가격과 예측 차트">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 20, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={['dataMin', 'dataMax']}
              tickLine={false}
              axisLine={{ stroke: 'var(--axis)' }}
              tick={{ fill: 'var(--muted)', fontSize: 11 }}
              tickFormatter={(t: number) => tickLabel(t, (lastT - first) / DAY_MS)}
              minTickGap={48}
            />
            <YAxis
              width={64}
              tickLine={false}
              axisLine={false}
              tick={{ fill: 'var(--muted)', fontSize: 11 }}
              tickFormatter={compact}
              domain={domain}
              allowDataOverflow
            />
            {/* Volume gets its own hidden scale so the bars form a strip in the bottom fifth of the plot. */}
            <YAxis yAxisId="volume" orientation="right" hide domain={[0, volumeMax * 5 || 1]} />
            <Tooltip
              content={(props) => <PriceTooltip {...props} ma={ma} format={format} />}
              cursor={{ stroke: 'var(--axis)', strokeWidth: 1 }}
            />
            <Bar yAxisId="volume" dataKey="volume" maxBarSize={8} fillOpacity={0.5} isAnimationActive={false}>
              {rows.map((r) => (
                <Cell key={r.t} fill={r.up ? 'var(--gain-mark)' : 'var(--loss-mark)'} />
              ))}
            </Bar>
            <Area
              dataKey="band"
              stroke="none"
              fill="var(--series-2)"
              fillOpacity={0.18}
              connectNulls
              isAnimationActive={false}
              activeDot={false}
            />
            {ma.map((m) => {
              const s = MA_STYLE[m.n] ?? { cssVar: '--muted' }
              return (
                <Line
                  key={m.n}
                  dataKey={`ma${m.n}`}
                  stroke={`var(${s.cssVar})`}
                  strokeWidth={1.25}
                  strokeDasharray={s.dash}
                  dot={false}
                  activeDot={false}
                  isAnimationActive={false}
                />
              )
            })}
            <Line
              dataKey="close"
              stroke="var(--series-1)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
            <Line
              dataKey="mid"
              stroke="var(--series-2)"
              strokeWidth={2}
              strokeDasharray="4 3"
              dot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2, fill: 'var(--series-2)' }}
              activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }}
              connectNulls
              isAnimationActive={false}
            />
            <ReferenceLine
              x={todayT}
              stroke="var(--axis)"
              strokeDasharray="3 3"
              ifOverflow="extendDomain"
              label={TODAY_LABEL}
            />
            {showAvg && (
              <ReferenceLine
                y={avgCost}
                stroke="var(--ink-2)"
                strokeDasharray="3 3"
                label={{ value: '내 평균', position: 'insideBottomRight', fill: 'var(--ink-2)', fontSize: 11 }}
              />
            )}
            {showHigh && (
              <ReferenceDot
                x={dayStart(extremes.highDate)}
                y={extremes.high}
                r={4}
                fill="var(--surface)"
                stroke="var(--ink-2)"
                strokeWidth={2}
                label={{
                  value: '52주 최고',
                  position: highLabelPosition(dayStart(extremes.highDate), todayT, first, lastT),
                  fill: 'var(--ink-2)',
                  fontSize: 11,
                }}
              />
            )}
            {showLow && (
              // Beside the dot, not under it: below is the volume strip.
              <ReferenceDot
                x={dayStart(extremes.lowDate)}
                y={extremes.low}
                r={4}
                fill="var(--surface)"
                stroke="var(--ink-2)"
                strokeWidth={2}
                label={{
                  value: '52주 최저',
                  position: labelSide(dayStart(extremes.lowDate), first, lastT),
                  fill: 'var(--ink-2)',
                  fontSize: 11,
                }}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <ChartLegend items={legend} />
      {noDirection && <p className="mt-2 text-[13px] text-muted">{NO_DIRECTION_NOTE}</p>}
    </div>
  )
}

function PriceTooltip({ active, payload, ma, format }: TooltipContentProps & { ma: MaLine[]; format: (v: number) => string }) {
  if (!active || !payload?.length) return null
  return <PriceTooltipContent row={payload[0].payload as Row} ma={ma} format={format} />
}

/**
 * The tooltip body, apart from recharts so it can be rendered directly in tests. A past day
 * shows the close, its move against the previous close (`PnL`: sign, ▲▼ and gain/loss colour
 * together), the day's high/low/open, the enabled averages and the volume. A forecast day shows
 * the median and band with their percent from the last close, as plain signed numbers: a
 * forecast is not a gain or a loss, so no ▲▼ and no colour (CLAUDE.md).
 */
export function PriceTooltipContent({ row, ma, format }: { row: Row; ma: MaLine[]; format: (v: number) => string }) {
  const date = formatDate(isoDate(new Date(row.t)), 'long')
  const forecast = row.close === undefined
  const pct = (v: number) => formatPct(v, true, 1)
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-[13px] shadow-sm">
      <div className="mb-1 text-muted">{forecast ? `${date} 예측` : date}</div>
      {forecast ? (
        <>
          {row.mid !== undefined && <TipRow label="예상 중간값" value={format(row.mid)} strong />}
          {row.band && (
            <TipRow label={`${COVERAGE_PHRASE} 범위`} value={`${format(row.band[0])}~${format(row.band[1])}`} />
          )}
          {row.midPct !== undefined && row.bandPct && (
            <TipRow label="마지막 종가 대비" value={`${pct(row.midPct)} (${pct(row.bandPct[0])}~${pct(row.bandPct[1])})`} />
          )}
        </>
      ) : (
        <>
          <TipRow label="종가" value={format(row.close!)} strong />
          {row.change !== undefined && (
            <TipRow label="전일 대비" value={<PnL value={row.change} pct={row.changePct} format={format} />} />
          )}
          {row.high !== undefined && <TipRow label="고가" value={format(row.high)} />}
          {row.low !== undefined && <TipRow label="저가" value={format(row.low)} />}
          {row.open !== undefined && <TipRow label="시가" value={format(row.open)} />}
          {ma.map((m) => {
            const v = row[`ma${m.n}`]
            return v === undefined ? null : (
              <TipRow key={m.n} label={MA_STYLE[m.n]?.label ?? `${m.n}일 평균`} value={format(v)} />
            )
          })}
          {row.volume !== undefined && <TipRow label="거래량" value={formatKrwCompact(row.volume)} />}
        </>
      )}
    </div>
  )
}

function TipRow({ label, value, strong = false }: { label: string; value: ReactNode; strong?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <span className="text-ink-2">{label}</span>
      <span className={`num text-ink ${strong ? 'font-semibold' : ''}`}>{value}</span>
    </div>
  )
}
