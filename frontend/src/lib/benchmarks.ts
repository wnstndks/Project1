/**
 * Pure data shaping for the "same money on the same days" comparison (BenchmarkChart,
 * BenchmarkSection). The backend (`/api/portfolio/benchmark`) already replays my cash flows into each
 * benchmark and returns USD and KRW values; nothing here converts currencies, it only picks one
 * of the two amounts and arranges rows for the chart.
 */
import type { BenchmarkSeries, HistoryPoint } from '../api/client'

export type Pick = (usd: number, krw: number) => number

/**
 * Fixed per-symbol styling so toggling one benchmark never recolors another. The project palette
 * has two validated series hues (`--series-1` is mine, `--series-2` ARK); the rest are text tones
 * told apart by dash pattern as well, and every line also carries its ticker at its end.
 * `--accent` sits close to `--series-1`, so it goes to the one line that is off by default (QQQ)
 * and stays a sparse dotted line, while mine is a filled area.
 */
export const BENCHMARK_STYLE: Record<string, { cssVar: string; dash?: string }> = {
  ARKK: { cssVar: '--series-2' },
  SPY: { cssVar: '--ink', dash: '6 3' },
  'BTC-USD': { cssVar: '--muted', dash: '2 3' },
  'BRK-B': { cssVar: '--ink-2', dash: '8 3 2 3' },
  QQQ: { cssVar: '--accent', dash: '1 4' },
}

export const MINE_STYLE = { cssVar: '--series-1' }

/** My line's name on the comparison chart: home's name for the same figure (plan N principle 2). */
export const MINE_LABEL = '총 자산'

/** Toggle order on the page (the backend's AM_BENCHMARKS default order). */
export const BENCHMARK_ORDER = ['ARKK', 'BRK-B', 'SPY', 'QQQ', 'BTC-USD']

/** On by default: the three the user asked about first. */
export const DEFAULT_BENCHMARKS = ['ARKK', 'SPY', 'BTC-USD']

export function benchmarkStyle(symbol: string): { cssVar: string; dash?: string } {
  return BENCHMARK_STYLE[symbol] ?? { cssVar: '--ink-2', dash: '4 4' }
}

/** Legend/tooltip label: ticker without the -USD suffix. */
export const benchmarkLabel = (symbol: string) => symbol.replace(/-USD$/, '')

/**
 * Add or remove a symbol, keeping `order`'s sequence so the chips and legend never reorder.
 * Symbols outside `order` go last in insertion order.
 */
export function toggleBenchmark(selected: string[], symbol: string, order = BENCHMARK_ORDER): string[] {
  const next = selected.includes(symbol) ? selected.filter((s) => s !== symbol) : [...selected, symbol]
  const rank = (s: string) => {
    const i = order.indexOf(s)
    return i < 0 ? order.length + next.indexOf(s) : i
  }
  return [...next].sort((a, b) => rank(a) - rank(b))
}

/** A value in both currencies, as the server sent it. */
export type Both = { usd: number; krw: number }

/**
 * "같은 돈을 S&P500에 넣었다면 지금 ○원": the server's replay of my cash flows into `symbol`
 * (`/api/portfolio/benchmark`), read at its last date beside my own value on that date. Nothing
 * is recomputed; this only picks the two last points.
 * - `ok`: both values, and the date they are for.
 * - `no_dates`: every trade is on a single day (an import left at "모름(오늘)"), so there is no
 *   past to compare with yet; the screen asks for a rough buy date instead.
 * - undefined: no answer yet, or the series is missing or empty.
 */
export type SameMoney = { kind: 'ok'; date: string; mine: Both; other: Both } | { kind: 'no_dates' }

export function sameMoneyIn(
  b: { mine: HistoryPoint[]; benchmarks: BenchmarkSeries[] } | undefined,
  symbol = 'SPY',
): SameMoney | undefined {
  if (!b) return undefined
  const dates = new Set(b.mine.map((p) => p.date))
  if (b.mine.length > 0 && dates.size < 2) return { kind: 'no_dates' }
  const series = b.benchmarks.find((s) => s.symbol === symbol)
  const last = series?.points.at(-1)
  if (!last) return undefined
  const mine = [...b.mine].reverse().find((p) => p.date <= last.date)
  if (!mine) return undefined
  return {
    kind: 'ok',
    date: last.date,
    mine: { usd: mine.market_value, krw: mine.market_value_krw },
    other: { usd: last.value, krw: last.value_krw },
  }
}

export type BenchmarkRow ={ date: string; mine?: number } & Record<string, number | string | undefined>

/**
 * One row per date (union of every series, oldest first). `mine` is my portfolio value and each
 * benchmark sits under its own symbol, all in the selected currency via `pick`. A series without
 * a value on some date leaves that cell undefined so the line simply skips it.
 */
export function buildBenchmarkRows(mine: HistoryPoint[], benchmarks: BenchmarkSeries[], pick: Pick): BenchmarkRow[] {
  const rows = new Map<string, BenchmarkRow>()
  const row = (date: string) => {
    let r = rows.get(date)
    if (!r) {
      r = { date }
      rows.set(date, r)
    }
    return r
  }
  for (const p of mine) row(p.date).mine = pick(p.market_value, p.market_value_krw)
  for (const s of benchmarks) for (const p of s.points) row(p.date)[s.symbol] = pick(p.value, p.value_krw)
  return [...rows.values()].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0))
}

export type LastValue = { key: string; date: string; value: number }

/** The last defined value of each key (the number drawn at the end of its line). */
export function lastValues(rows: BenchmarkRow[], keys: string[]): LastValue[] {
  const out: LastValue[] = []
  for (const key of keys) {
    for (let i = rows.length - 1; i >= 0; i--) {
      const v = rows[i][key]
      if (typeof v === 'number' && Number.isFinite(v)) {
        out.push({ key, date: rows[i].date, value: v })
        break
      }
    }
  }
  return out
}

/**
 * Nudge label centers apart so none overlap: at least `minGap` pixels between neighbours, all
 * inside [top, bottom]. Order is preserved (a label never jumps past another), and when the stack
 * is taller than the space it is centered on the available range.
 */
export function spreadLabels<T extends { y: number }>(items: T[], minGap: number, top: number, bottom: number): T[] {
  if (items.length === 0) return []
  const sorted = [...items].sort((a, b) => a.y - b.y)
  const ys = sorted.map((it) => it.y)
  // Push down from the top, then pull the stack back up if it ran past the bottom.
  for (let i = 1; i < ys.length; i++) ys[i] = Math.max(ys[i], ys[i - 1] + minGap)
  const overflow = ys[ys.length - 1] - bottom
  if (overflow > 0) for (let i = 0; i < ys.length; i++) ys[i] -= overflow
  for (let i = ys.length - 2; i >= 0; i--) ys[i] = Math.min(ys[i], ys[i + 1] - minGap)
  const underflow = top - ys[0]
  if (underflow > 0) for (let i = 0; i < ys.length; i++) ys[i] += underflow
  return sorted.map((it, i) => ({ ...it, y: ys[i] }))
}

/** Spans up to this many days are labelled by day (`11.3`), longer ones by month (`26.11`). */
export const DAY_TICK_SPAN = 120

/**
 * The date axis of the comparison chart (ISSUE-100: "26.11" written three times under a one-month
 * chart). Short spans are labelled by day (`11.3`), longer ones by month (`26.11`); the ticks are
 * the first date of each distinct label, thinned evenly to at most `max`, so no label repeats.
 * `dates` are ISO dates in order.
 */
export function dateTicks(dates: readonly string[], max = 4): { ticks: string[]; label: (d: string) => string } {
  const first = dates[0]
  const last = dates.at(-1)
  const span = first && last ? (Date.parse(`${last}T00:00:00Z`) - Date.parse(`${first}T00:00:00Z`)) / 86_400_000 : 0
  const byDay = span <= DAY_TICK_SPAN
  const label = (d: string) => (byDay ? `${Number(d.slice(5, 7))}.${Number(d.slice(8, 10))}` : `${d.slice(2, 4)}.${d.slice(5, 7)}`)
  const firsts: string[] = []
  let prev = ''
  for (const d of dates) {
    const l = label(d)
    if (l !== prev) firsts.push(d)
    prev = l
  }
  if (firsts.length <= max) return { ticks: firsts, label }
  const step = (firsts.length - 1) / (max - 1)
  const ticks = Array.from({ length: max }, (_, i) => firsts[Math.round(i * step)])
  return { ticks: [...new Set(ticks)], label }
}
