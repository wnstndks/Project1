import { describe, expect, it } from 'vitest'

import { costVsPrice, costVsPriceSame, HOLDING_SORT_OPTIONS, isSuspiciousCost, sortHoldings } from './holdings'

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
    currency: 'USD' as const,
    avg_cost: 80,
    avg_cost_krw: 104_000,
    price: 100,
    price_krw: 140_000,
    market_value: 1000,
    market_value_krw: 1_400_000,
    unrealized_pnl: 0,
    unrealized_pnl_krw: 0,
    ...over,
  })
  const symbols = (rows: { symbol: string }[]) => rows.map((r) => r.symbol)

  const rows = [
    row('AAA', { market_value: 200, market_value_krw: 280_000, unrealized_pnl: 50, unrealized_pnl_krw: 120_000 }),
    row('BBB', { market_value: 500, market_value_krw: 700_000, unrealized_pnl: -80, unrealized_pnl_krw: -30_000 }),
    row('CCC', { market_value: 300, market_value_krw: 420_000, unrealized_pnl: 90, unrealized_pnl_krw: 40_000 }),
  ]

  it('offers the value (the default), the biggest gain and the biggest loss, in that order', () => {
    expect(HOLDING_SORT_OPTIONS.map((o) => o.value)).toEqual(['value', 'gain', 'loss'])
    expect(HOLDING_SORT_OPTIONS.map((o) => o.label)).toEqual(['평가금액순', '이익 큰 순', '손실 큰 순'])
    // Never by a figure the row does not show (the old "변동순" sorted by the day's move).
    expect(HOLDING_SORT_OPTIONS.map((o) => o.label).join(' ')).not.toMatch(/변동|비중|수익률/)
  })

  it('puts the largest value first and leaves the input alone', () => {
    const before = symbols(rows)
    expect(symbols(sortHoldings(rows, 'value'))).toEqual(['BBB', 'CCC', 'AAA'])
    expect(symbols(rows)).toEqual(before)
  })

  it('sorts by the P&L amount in the selected currency, either way round', () => {
    // The won P&L includes the exchange-rate move, so the two orders differ.
    expect(symbols(sortHoldings(rows, 'gain', 'USD'))).toEqual(['CCC', 'AAA', 'BBB'])
    expect(symbols(sortHoldings(rows, 'gain', 'KRW'))).toEqual(['AAA', 'CCC', 'BBB'])
    expect(symbols(sortHoldings(rows, 'loss', 'USD'))).toEqual(['BBB', 'AAA', 'CCC'])
    expect(symbols(sortHoldings(rows, 'loss', 'KRW'))).toEqual(['BBB', 'CCC', 'AAA'])
    // Won is the app's default currency.
    expect(symbols(sortHoldings(rows, 'gain'))).toEqual(['AAA', 'CCC', 'BBB'])
  })

  it('keeps a holding with a suspicious average cost out of the top of both P&L orders', () => {
    // 50x under the price: the P&L means nothing.
    const bad = row('DDD', { avg_cost: 2, market_value: 100, market_value_krw: 140_000, unrealized_pnl: 4900, unrealized_pnl_krw: -9_000_000 })
    expect(symbols(sortHoldings([bad, ...rows], 'gain', 'USD'))).toEqual(['CCC', 'AAA', 'BBB', 'DDD'])
    expect(symbols(sortHoldings([bad, ...rows], 'loss', 'KRW'))).toEqual(['BBB', 'CCC', 'AAA', 'DDD'])
    // The value order does not depend on the cost, so it sorts like any row there.
    expect(symbols(sortHoldings([bad, ...rows], 'value'))).toEqual(['BBB', 'CCC', 'AAA', 'DDD'])
  })

  it('judges a won coin by its won cost, not its dollar one', () => {
    const coin = row('KRW-AAA', { currency: 'KRW', avg_cost: 2, avg_cost_krw: 100_000, price: 100, price_krw: 140_000, unrealized_pnl: 9, unrealized_pnl_krw: 999_999 })
    expect(symbols(sortHoldings([coin, ...rows], 'gain', 'KRW'))[0]).toBe('KRW-AAA')
  })

  it('breaks ties by the larger value, then the ticker, and sends a missing value last', () => {
    const tied = [row('BBB'), row('AAA'), row('CCC', { market_value_krw: 9_000_000 })]
    expect(symbols(sortHoldings(tied, 'gain'))).toEqual(['CCC', 'AAA', 'BBB'])
    expect(symbols(sortHoldings(tied, 'value'))).toEqual(['CCC', 'AAA', 'BBB'])
    const missing = [row('AAA', { unrealized_pnl_krw: Number.NaN, market_value_krw: 9_000_000 }), row('BBB', { unrealized_pnl_krw: -4 })]
    expect(symbols(sortHoldings(missing, 'gain'))).toEqual(['BBB', 'AAA'])
    expect(symbols(sortHoldings(missing, 'loss'))).toEqual(['BBB', 'AAA'])
  })
})

describe('costVsPrice', () => {
  const h = {
    currency: 'USD' as const,
    avg_cost: 100,
    avg_cost_krw: 130_000,
    price: 120,
    price_krw: 162_500,
    unrealized_pct: 20,
    unrealized_pct_krw: 25,
  }

  it('gives the pair in the display currency with the server rate of the same currency', () => {
    // In won the rate includes the exchange-rate move, as the two won amounts do: 162,500 / 130,000 − 1 = 25%.
    expect(costVsPrice(h, 'KRW')).toEqual({ avgCost: 130_000, price: 162_500, pct: 25 })
    expect(costVsPrice(h, 'USD')).toEqual({ avgCost: 100, price: 120, pct: 20 })
  })

  it('leaves the rate out when the average cost looks misread, judged in the trade currency', () => {
    expect(costVsPrice({ ...h, avg_cost: 2 }, 'KRW').pct).toBeUndefined()
    const coin = { ...h, currency: 'KRW' as const, avg_cost: 2, avg_cost_krw: 100_000, price_krw: 140_000, unrealized_pct_krw: 40 }
    expect(costVsPrice(coin, 'KRW').pct).toBe(40)
    expect(costVsPrice({ ...h, unrealized_pct_krw: Number.NaN }, 'KRW').pct).toBeUndefined()
  })

  it('says "같아요" only when the rate rounds to zero; otherwise the sign and arrow carry it (ISSUE-100)', () => {
    expect(costVsPriceSame(12)).toBe(false)
    expect(costVsPriceSame(-3.2)).toBe(false)
    expect(costVsPriceSame(0.04)).toBe(true)
    expect(costVsPriceSame(-0.04)).toBe(true)
  })
})
