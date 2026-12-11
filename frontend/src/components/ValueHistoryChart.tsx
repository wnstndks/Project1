import { Link } from 'react-router-dom'
import {
  Area,
  ComposedChart,
  Line,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from 'recharts'

import type { HistoryPoint } from '../api/client'
import { useMoney } from '../lib/currency'
import { formatDate } from '../lib/format'
import { HISTORY_TEXT } from '../lib/home'
import { Amount } from './Amount'
import { Swatch } from './ui'

// The line is named after the hero figure it ends at ("총 자산"), the only place it is drawn.
const SERIES = [
  { key: 'value', label: HISTORY_TEXT.valueSeries, color: 'var(--series-1)', dashed: false },
  { key: 'cost', label: HISTORY_TEXT.costSeries, color: 'var(--series-2)', dashed: true },
] as const

type Row = { date: string; value: number; cost: number }

/**
 * Total value vs. the money put in, in the selected currency, on the home hero. No grid or Y axis:
 * the tooltip gives values. The latest value is not written again at the end of the line: it is
 * the hero's own "총 자산" right above (one number, one place); a dot marks where the line ends.
 * While amounts are hidden the lines stay (a shape without figures) and the tooltip masks them.
 */
export function ValueHistoryChart({ points }: { points: HistoryPoint[] }) {
  const { pick } = useMoney()
  const rows: Row[] = points.map((p) => ({
    date: p.date,
    value: pick(p.market_value, p.market_value_krw),
    cost: pick(p.cost_basis, p.cost_basis_krw),
  }))
  const last = rows.at(-1)

  return (
    <div>
      <ul className="mb-2 flex gap-4 text-[13px] text-ink-2" aria-label="범례">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <Swatch color={s.color} dashed={s.dashed} />
            {s.label}
          </li>
        ))}
      </ul>
      <div className="h-48 sm:h-56" role="img" aria-label={`${HISTORY_TEXT.title} 차트`}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 8, right: 4, bottom: 0, left: 4 }}>
            <XAxis
              dataKey="date"
              tickLine={false}
              axisLine={false}
              tick={{ fill: 'var(--muted)', fontSize: 11 }}
              tickFormatter={(d: string) => formatDate(d, 'short')}
              minTickGap={40}
            />
            {/* Hidden, but keeps the auto domain so the lines are not squashed against zero. */}
            <YAxis hide domain={['auto', 'auto']} />
            <Tooltip
              content={(props) => <HistoryTooltip {...props} />}
              cursor={{ stroke: 'var(--axis)', strokeWidth: 1 }}
            />
            <Area
              dataKey="value"
              type="monotone"
              stroke="var(--series-1)"
              strokeWidth={2}
              fill="var(--series-1)"
              fillOpacity={0.12}
              activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
            <Line
              dataKey="cost"
              type="stepAfter"
              stroke="var(--series-2)"
              strokeWidth={1.5}
              strokeDasharray="4 4"
              dot={false}
              activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
            {last && (
              <ReferenceDot x={last.date} y={last.value} r={3.5} fill="var(--series-1)" stroke="var(--surface)" strokeWidth={2} />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

/**
 * Shown instead of the chart while the history has a single day (nothing to draw a line through).
 * An import whose buy date was answered "모름(오늘)" is dated today, so the usual fix is to correct
 * the trade dates.
 */
export function HistoryEmpty({ days }: { days: number }) {
  return (
    <p className="py-4 text-[15px] leading-relaxed text-ink-2">
      거래 기록이 <span className="num font-semibold text-ink">{days}일</span>뿐이라 아직 선을 그릴 수 없어요. 매수일을
      &quot;모름(오늘)&quot;으로 고른 거래는 오늘 산 것으로 기록돼요.{' '}
      <Link to="/transactions" className="text-accent underline">
        거래 내역
      </Link>
      에서 실제 매수일로 고치면 지난 추이가 보여요.
    </p>
  )
}

function HistoryTooltip({ active, payload }: TooltipContentProps) {
  if (!active || !payload?.length) return null
  return <HistoryTooltipContent row={payload[0].payload as Row} />
}

/**
 * The tooltip body, apart from recharts so it can be rendered directly in tests. The date and the
 * two names always; the amounts only while they are not hidden ("금액 숨기기").
 */
export function HistoryTooltipContent({ row }: { row: Row }) {
  const { format } = useMoney()
  return (
    <div className="rounded-xl border border-line bg-surface px-3 py-2 text-[13px] shadow-lg">
      <div className="mb-1 text-muted">{formatDate(row.date, 'long')}</div>
      {SERIES.map((s) => (
        <div key={s.key} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-ink-2">
            <Swatch color={s.color} dashed={s.dashed} />
            {s.label}
          </span>
          <span className="num font-semibold text-ink">
            <Amount>{format(row[s.key])}</Amount>
          </span>
        </div>
      ))}
    </div>
  )
}
