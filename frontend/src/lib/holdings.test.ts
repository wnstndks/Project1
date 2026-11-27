import { describe, expect, it } from 'vitest'

import { HOLDING_SORT_OPTIONS, isSuspiciousCost, sortHoldings } from './holdings'

describe('isSuspiciousCost', () => {
  it('accepts ordinary winners and losers', () => {
    expect(isSuspiciousCost(100, 150)).toBe(false)
    expect(isSuspiciousCost(100, 10)).toBe(false) // -90%, still plausible
    expect(isSuspiciousCost(10, 150)).toBe(false) // 15x gain
  })
  it('flags costs 20x away from the price either way', () => {
    expect(isSuspiciousCost(7.89, 250)).toBe(true) // return % read as the price
    expect(isSuspiciousCost(6000, 250)).toBe(true) // won amount read as the price
  })
  it('ignores zero or missing values', () => {
    expect(isSuspiciousCost(0, 100)).toBe(false)
    expect(isSuspiciousCost(100, 0)).toBe(false)
  })
})

describe('sortHoldings', () => {
  // Synthetic tickers only. Costs are ordinary (price 100) unless a row says otherwise.
  const row = (symbol: string, over: Partial<Parameters<typeof sortHoldings>[0][number]> = {}) => ({
    symbol,
    weight: 10,
    avg_cost: 80,
    price: 100,
    unrealized_pct: 0,
    unrealized_pct_krw: 0,
    day_change_pct: 0,
    ...over,
  })
  const symbols = (rows: { symbol: string }[]) => rows.map((r) => r.symbol)

  const rows = [
    row('AAA', { weight: 20, unrealized_pct: 5, unrealized_pct_krw: 12, day_change_pct: -1.5 }),
    row('BBB', { weight: 50, unrealized_pct: -8, unrealized_pct_krw: -3, day_change_pct: 2.5 }),
    row('CCC', { weight: 30, unrealized_pct: 9, unrealized_pct_krw: 4, day_change_pct: 0 }),
  ]

  it('offers weight (the default), return and latest move, in that order', () => {
    expect(HOLDING_SORT_OPTIONS.map((o) => o.value)).toEqual(['weight', 'return', 'change'])
    expect(HOLDING_SORT_OPTIONS.map((o) => o.label)).toEqual(['비중순', '수익률순', '변동순'])
  })

  it('puts the largest weight first and leaves the input alone', () => {
    const before = symbols(rows)
    expect(symbols(sortHoldings(rows, 'weight'))).toEqual(['BBB', 'CCC', 'AAA'])
    expect(symbols(rows)).toEqual(before)
  })

  it('sorts by the return in the selected currency, highest first', () => {
    // The won rate includes the exchange-rate move, so the two orders differ.
    expect(symbols(sortHoldings(rows, 'return', 'USD'))).toEqual(['CCC', 'AAA', 'BBB'])
    expect(symbols(sortHoldings(rows, 'return', 'KRW'))).toEqual(['AAA', 'CCC', 'BBB'])
    // Won is the app's default currency.
    expect(symbols(sortHoldings(rows, 'return'))).toEqual(['AAA', 'CCC', 'BBB'])
  })

  it('keeps a holding with a suspicious average cost out of the top of the return order', () => {
    // 50x under the price: the "return" is thousands of percent and means nothing.
    const bad = row('DDD', { weight: 5, avg_cost: 2, unrealized_pct: 4900, unrealized_pct_krw: 4900 })
    expect(symbols(sortHoldings([bad, ...rows], 'return', 'USD'))).toEqual(['CCC', 'AAA', 'BBB', 'DDD'])
    // The other orders do not depend on the cost, so it sorts like any row there.
    expect(symbols(sortHoldings([bad, ...rows], 'weight'))).toEqual(['BBB', 'CCC', 'AAA', 'DDD'])
  })

  it('sorts by the latest move, biggest rise first and biggest fall last', () => {
    expect(symbols(sortHoldings(rows, 'change'))).toEqual(['BBB', 'CCC', 'AAA'])
  })

  it('breaks ties by the larger weight, then the ticker, and sends a missing value last', () => {
    const tied = [row('BBB', { weight: 10 }), row('AAA', { weight: 10 }), row('CCC', { weight: 40 })]
    expect(symbols(sortHoldings(tied, 'change'))).toEqual(['CCC', 'AAA', 'BBB'])
    expect(symbols(sortHoldings(tied, 'weight'))).toEqual(['CCC', 'AAA', 'BBB'])
    const missing = [row('AAA', { day_change_pct: Number.NaN, weight: 90 }), row('BBB', { day_change_pct: -4 })]
    expect(symbols(sortHoldings(missing, 'change'))).toEqual(['BBB', 'AAA'])
  })
})
