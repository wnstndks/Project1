import type { Holding } from '../api/client'

/**
 * Average cost more than 20x away from the current price is almost never a real holding: the
 * screenshot import read a won amount, a total, or a return as the unit price. The screens
 * flag such rows so the user corrects them; nothing is recomputed here.
 */
export const SUSPICIOUS_COST_RATIO = 20

export function isSuspiciousCost(avgCost: number, price: number): boolean {
  if (!(avgCost > 0) || !(price > 0)) return false
  const ratio = avgCost / price
  return ratio >= SUSPICIOUS_COST_RATIO || ratio <= 1 / SUSPICIOUS_COST_RATIO
}

// --- home list order -----------------------------------------------------------------------------

export type HoldingSort = 'weight' | 'return' | 'change'

/** The sort chips above the home list, in this order; the first is the default. */
export const HOLDING_SORT_OPTIONS: { value: HoldingSort; label: string }[] = [
  { value: 'weight', label: '비중순' },
  { value: 'return', label: '수익률순' },
  { value: 'change', label: '변동순' },
]

type SortableHolding = Pick<
  Holding,
  'symbol' | 'weight' | 'avg_cost' | 'price' | 'unrealized_pct' | 'unrealized_pct_krw' | 'day_change_pct'
>

/** Larger first; a missing or non-finite value sorts after every real one. */
function descending(a: number, b: number): number {
  const fa = Number.isFinite(a)
  const fb = Number.isFinite(b)
  if (fa !== fb) return fa ? -1 : 1
  if (!fa) return 0
  return b - a
}

/**
 * Display order of the home holdings list; a new array, the input is left alone. Nothing is
 * computed here: every key is a field the backend sent.
 * - `weight`: largest share of the portfolio first.
 * - `return`: highest unrealized return first, in the selected currency's rate (the won rate
 *   includes the exchange-rate move, so the order can differ between ₩ and $). A holding whose
 *   average cost looks wrong (`isSuspiciousCost`) goes last: its rate is not a real return, and
 *   it would otherwise sit on top with thousands of percent.
 * - `change`: the latest session's move, biggest rise first and biggest fall last.
 * Ties fall back to the larger weight, then the ticker, so the order never flickers.
 */
export function sortHoldings<T extends SortableHolding>(
  holdings: T[],
  sort: HoldingSort,
  currency: 'KRW' | 'USD' = 'KRW',
): T[] {
  const byWeight = (a: T, b: T) => descending(a.weight, b.weight) || a.symbol.localeCompare(b.symbol)
  const rate = (h: T) => (currency === 'KRW' ? h.unrealized_pct_krw : h.unrealized_pct)
  const rows = [...holdings]
  if (sort === 'return') {
    const unreliable = (h: T) => Number(isSuspiciousCost(h.avg_cost, h.price))
    return rows.sort((a, b) => unreliable(a) - unreliable(b) || descending(rate(a), rate(b)) || byWeight(a, b))
  }
  if (sort === 'change') {
    return rows.sort((a, b) => descending(a.day_change_pct, b.day_change_pct) || byWeight(a, b))
  }
  return rows.sort(byWeight)
}
