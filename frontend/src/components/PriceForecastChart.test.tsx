import { cleanup, render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { daysAgo } from '../lib/format'
import { buildRows } from '../lib/priceChart'
import { highLabelPosition, NO_DIRECTION_NOTE, PriceForecastChart, PriceTooltipContent } from './PriceForecastChart'

// jsdom has no layout, so the real ResponsiveContainer measures 0 x 0 and the chart draws nothing.
// Handing the chart the box it gets on a 390px phone (318px inside the card) makes recharts lay
// its marks and labels out for real, and the tests below read where each label was put.
const CHART_WIDTH = 318
const CHART_HEIGHT = 320
vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>()
  const { cloneElement } = await import('react')
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: ReactElement<{ width?: number; height?: number }> }) =>
      cloneElement(children, { width: CHART_WIDTH, height: CHART_HEIGHT }),
  }
})

const bar = (
  date: string,
  close: number,
  volume = 1000,
  open = close,
  high = Math.max(open, close),
  low = Math.min(open, close),
) => ({ date, open, high, low, close, volume })
const bars = [bar('2026-10-19', 100), bar('2026-10-20', 102), bar('2026-10-21', 101)]
const horizon = { target_date: '2026-10-28', base_price: 100, p10: 95, p50: 101, p90: 107 }

describe('PriceForecastChart', () => {
  afterEach(cleanup)

  beforeAll(() => {
    // jsdom has no ResizeObserver; recharts' ResponsiveContainer needs one to mount.
    if (!('ResizeObserver' in globalThis)) {
      class RO {
        observe() {}
        unobserve() {}
        disconnect() {}
      }
      Object.assign(globalThis, { ResizeObserver: RO })
    }
  })

  it('exposes the plot as one named image', () => {
    render(
      <PriceForecastChart
        bars={bars}
        ma={[]}
        horizons={[horizon]}
        format={(v) => `$${v}`}
        compact={(v) => `${v}`}
      />,
    )
    expect(screen.getByRole('img', { name: '가격과 예측 차트' })).toBeInTheDocument()
  })

  it('lists the drawn series in the legend and leaves in-plot marks to their own labels', () => {
    render(
      <PriceForecastChart
        bars={bars}
        ma={[{ n: 20, values: [100, 101, 101] }]}
        horizons={[{ ...horizon, direction_edge: false }]}
        avgCost={100}
        extremes={{ high: 102, highDate: '2026-10-20', low: 90, lowDate: '2025-12-01' }}
        format={(v) => `$${v}`}
        compact={(v) => `${v}`}
      />,
    )
    const legend = screen.getByRole('list', { name: '범례' })
    expect(legend).toHaveTextContent('종가')
    expect(legend).toHaveTextContent('20일 평균')
    expect(legend).not.toHaveTextContent('60일 평균')
    expect(legend).toHaveTextContent('예측 범위(10번 중 8번) · 점선은 예상 중간값')
    // 내 평균 and the 52-week marks are labelled inside the plot, so they are not repeated here.
    expect(legend).not.toHaveTextContent('52주')
    expect(legend).not.toHaveTextContent('내 평균')
  })

  it('says the band is about spread only while the direction has no edge', () => {
    render(
      <PriceForecastChart
        bars={bars}
        ma={[]}
        horizons={[{ ...horizon, direction_edge: false }]}
        format={(v) => `$${v}`}
        compact={(v) => `${v}`}
      />,
    )
    expect(screen.getByText(NO_DIRECTION_NOTE)).toBeInTheDocument()
  })

  it('drops the spread-only note once every horizon has a direction edge', () => {
    render(
      <PriceForecastChart
        bars={bars}
        ma={[]}
        horizons={[{ ...horizon, direction_edge: true }]}
        format={(v) => `$${v}`}
        compact={(v) => `${v}`}
      />,
    )
    expect(screen.queryByText(NO_DIRECTION_NOTE)).toBeNull()
  })

  it('shows no forecast entries or note for a plain price history', () => {
    render(
      <PriceForecastChart
        bars={[bar('2026-10-19', 100), bar('2026-10-20', 102)]}
        ma={[]}
        format={(v) => `$${v}`}
        compact={(v) => `${v}`}
      />,
    )
    const legend = screen.getByRole('list', { name: '범례' })
    expect(legend).toHaveTextContent('종가')
    expect(legend).toHaveTextContent('거래량')
    expect(legend).not.toHaveTextContent('예측 범위')
    expect(screen.queryByText(NO_DIRECTION_NOTE)).toBeNull()
  })
})

describe('labels drawn in the plot (laid out at a phone width)', () => {
  afterEach(cleanup)

  beforeAll(() => {
    if (!('ResizeObserver' in globalThis)) {
      class RO {
        observe() {}
        unobserve() {}
        disconnect() {}
      }
      Object.assign(globalThis, { ResizeObserver: RO })
    }
  })

  type Box = { left: number; right: number; top: number; bottom: number }
  /** Rough advance widths: a Hangul syllable is about one em, a digit about 0.6, a space 0.3. */
  const textWidth = (text: string, size: number) =>
    Array.from(text).reduce((w, ch) => w + (/[가-힣]/.test(ch) ? 1 : ch === ' ' ? 0.3 : 0.6), 0) * size
  /** The box a drawn label covers, from the attributes recharts gave its <text>. */
  function drawn(container: HTMLElement, text: string): Box {
    const el = Array.from(container.querySelectorAll('svg text')).find((t) => t.textContent === text)
    if (!el) throw new Error(`label not drawn: ${text}`)
    const size = Number(el.getAttribute('font-size'))
    const x = Number(el.getAttribute('x'))
    const y = Number(el.getAttribute('y'))
    expect([size, x, y].every(Number.isFinite), `${text}: x/y/size are numbers`).toBe(true)
    const width = textWidth(text, size)
    const anchor = el.getAttribute('text-anchor')
    const left = anchor === 'middle' ? x - width / 2 : anchor === 'end' ? x - width : x
    // The first <tspan> shifts the baseline by `dy` (in em) for the vertical anchor.
    const baseline = y + parseFloat(el.querySelector('tspan')?.getAttribute('dy') ?? '0') * size
    return { left, right: left + width, top: baseline - size * 0.85, bottom: baseline + size * 0.25 }
  }
  const overlap = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom

  // Sixty daily bars ending today, rising: the last bar is the 52-week high. This is the case a
  // phone showed with the two labels on top of each other.
  const rising = Array.from({ length: 60 }, (_, i) => bar(daysAgo(59 - i), 100 + i))
  const fmt = (v: number) => `$${v}`
  const compact = (v: number) => `${Math.round(v)}`
  const renderChart = (highIndex: number, horizons?: Parameters<typeof PriceForecastChart>[0]['horizons']) =>
    render(
      <PriceForecastChart
        bars={rising}
        ma={[]}
        horizons={horizons}
        extremes={{ high: rising[highIndex].close, highDate: rising[highIndex].date, low: 60, lowDate: daysAgo(300) }}
        format={fmt}
        compact={compact}
      />,
    )

  it('writes "오늘" above the plot, in the top margin, where no mark or label is drawn', () => {
    const { container } = renderChart(59)
    const today = drawn(container, '오늘')
    // The chart's top margin is 20px: the label ends above the plot area and starts inside the chart.
    expect(today.bottom).toBeLessThanOrEqual(20)
    expect(today.top).toBeGreaterThanOrEqual(0)
    // Centred on today's line, and not cut off at the right edge when today is the last bar.
    expect(today.right).toBeLessThanOrEqual(CHART_WIDTH)
    expect(today.left).toBeGreaterThan(CHART_WIDTH / 2)
  })

  it.each([
    ['today itself', 59],
    ['yesterday', 58],
    ['three bars ago', 56],
    ['a week ago', 52],
  ])('keeps "52주 최고" and "오늘" apart when the high was set %s', (_, highIndex) => {
    const { container } = renderChart(highIndex)
    const today = drawn(container, '오늘')
    const high = drawn(container, '52주 최고')
    expect(overlap(today, high), JSON.stringify({ today, high })).toBe(false)
    // Not merely apart by a hair: a few pixels of air between them.
    const pad = 3
    expect(overlap({ ...today, top: today.top - pad, bottom: today.bottom + pad }, high)).toBe(false)
    // The high's label stays inside the chart.
    expect(high.left).toBeGreaterThanOrEqual(0)
    expect(high.right).toBeLessThanOrEqual(CHART_WIDTH)
  })

  it('keeps them apart with a forecast after today too (a held symbol)', () => {
    const horizons = [{ target_date: daysAgo(-30), base_price: rising[59].close, p10: 150, p50: 160, p90: 172 }]
    const { container } = renderChart(59, horizons)
    const today = drawn(container, '오늘')
    const high = drawn(container, '52주 최고')
    expect(overlap(today, high), JSON.stringify({ today, high })).toBe(false)
    // With a month of forecast to its right, today's line is no longer at the edge.
    expect(today.right).toBeLessThan(CHART_WIDTH - 20)
  })

  it('labels a high from long ago above its dot, far from today', () => {
    const { container } = renderChart(10)
    const today = drawn(container, '오늘')
    const high = drawn(container, '52주 최고')
    expect(overlap(today, high)).toBe(false)
    expect(high.right).toBeLessThan(today.left)
  })
})

describe('highLabelPosition', () => {
  const DAY = 86_400_000
  // A three-month window (90 days of bars) followed by a one-month forecast: today is day 90 of 120.
  const first = 0
  const today = 90 * DAY
  const last = 120 * DAY

  it('labels a 52-week high above its dot when it is well before today', () => {
    expect(highLabelPosition(30 * DAY, today, first, last)).toBe('top')
    expect(highLabelPosition(60 * DAY, today, first, last)).toBe('top')
  })

  it("moves the label to the dot's left when the high sits beside today's line, where 오늘 is drawn", () => {
    // Set today, or within the last few bars: "52주 최고" above the dot would land on "오늘".
    expect(highLabelPosition(today, today, first, last)).toBe('left')
    expect(highLabelPosition(87 * DAY, today, first, last)).toBe('left')
    // The boundary is a fifth of the window (24 of 120 days here).
    expect(highLabelPosition(67 * DAY, today, first, last)).toBe('left')
    expect(highLabelPosition(65 * DAY, today, first, last)).toBe('top')
  })

  it('scales with the window rather than a number of days, and survives an empty window', () => {
    // One month of bars, no forecast: 6 of 30 days.
    expect(highLabelPosition(25 * DAY, 30 * DAY, 0, 30 * DAY)).toBe('left')
    expect(highLabelPosition(20 * DAY, 30 * DAY, 0, 30 * DAY)).toBe('top')
    expect(highLabelPosition(5, 5, 5, 5)).toBe('top')
  })
})

describe('PriceTooltipContent', () => {
  afterEach(cleanup)

  const fmt = (v: number) => `${v.toLocaleString('en-US')}원`
  const ma = [{ n: 20, values: [100, 101, 101] }]
  // Window opens on 10.19 with the bar before it closing at 104; one horizon a week out.
  const rows = buildRows(
    [bar('2026-10-19', 100, 1000, 99, 104, 98), bar('2026-10-20', 102), bar('2026-10-21', 101)],
    ma,
    [horizon],
    104,
  )
  const valueOf = (label: string) => screen.getByText(label).nextSibling

  it('shows a past day: close, day change with sign/arrow/colour, high, low, open, averages, volume', () => {
    render(<PriceTooltipContent row={rows[0]} ma={ma} format={fmt} />)
    expect(valueOf('종가')).toHaveTextContent('100원')
    const change = screen.getByText(/−4원/)
    expect(change).toHaveClass('text-loss')
    expect(change).toHaveTextContent('▼−4원(−3.85%)')
    expect(valueOf('고가')).toHaveTextContent('104원')
    expect(valueOf('저가')).toHaveTextContent('98원')
    expect(valueOf('시가')).toHaveTextContent('99원')
    expect(valueOf('20일 평균')).toHaveTextContent('100원')
    expect(valueOf('거래량')).toHaveTextContent('1,000')
  })

  it('marks an up day red with ▲ and a plus sign', () => {
    render(<PriceTooltipContent row={rows[1]} ma={[]} format={fmt} />)
    const change = screen.getByText(/\+2원/)
    expect(change).toHaveClass('text-gain')
    expect(change).toHaveTextContent('▲+2원(+2.00%)')
  })

  it('hides the day-change line when no previous close exists', () => {
    const [first] = buildRows([bar('2026-10-19', 100)], [])
    render(<PriceTooltipContent row={first} ma={[]} format={fmt} />)
    expect(screen.getByText('종가')).toBeInTheDocument()
    expect(screen.queryByText('전일 대비')).toBeNull()
  })

  it('shows a forecast day as plain signed percents from the last close: no ▲▼, no gain/loss colour', () => {
    const { container } = render(<PriceTooltipContent row={rows[3]} ma={ma} format={fmt} />)
    expect(screen.getByText(/예측$/)).toBeInTheDocument()
    expect(valueOf('예상 중간값')).toHaveTextContent('102.01원')
    expect(valueOf('10번 중 8번 범위')).toHaveTextContent('95.95원~108.07원')
    expect(valueOf('마지막 종가 대비')).toHaveTextContent('+1.0% (−5.0%~+7.0%)')
    expect(container.textContent).not.toMatch(/[▲▼]/)
    expect(container.querySelector('.text-gain, .text-loss')).toBeNull()
    // Nothing from a trading day leaks into a forecast day.
    expect(screen.queryByText('고가')).toBeNull()
    expect(screen.queryByText('전일 대비')).toBeNull()
  })
})
