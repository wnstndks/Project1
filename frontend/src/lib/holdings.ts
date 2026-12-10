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

// --- average cost against the price now ----------------------------------------------------------

/**
 * The pair a holder looks for first (user request 2026-12-02/03): what I paid on average and what
 * one is worth now, in the display currency, with how far the price is from the average.
 *
 * Every number is the server's, picked by the display currency (`pick`): the won average cost is
 * each trade's won cost at its own day's rate over the quantity (`avg_cost_krw`), the won price is
 * today's. `pct` is the server's unrealized rate in the same currency (`unrealized_pct(_krw)` =
 * market value ÷ cost − 1 = price ÷ average cost − 1), so the percentage always agrees with the two
 * amounts printed beside it; nothing is recomputed here. In won it includes the exchange-rate move
 * since the buy, exactly as the two won amounts do.
 *
 * `pct` is undefined when the average cost looks wrong (`isSuspiciousCost`, checked in the trade
 * currency like everywhere else): a rate of thousands of percent is a misread price, not a fact.
 * Shared by the home row and the asset page's "내 보유" so the two say it the same way (their
 * words are `HOLDINGS_TEXT.avgCost` / `.price` / `.costLead` in `lib/home.ts`).
 */
export type CostVsPrice = { avgCost: number; price: number; pct: number | undefined }

type CostVsPriceHolding = Pick<
  Holding,
  'currency' | 'avg_cost' | 'avg_cost_krw' | 'price' | 'price_krw' | 'unrealized_pct' | 'unrealized_pct_krw'
>

export function costVsPrice(h: CostVsPriceHolding, currency: 'KRW' | 'USD'): CostVsPrice {
  const won = currency === 'KRW'
  const suspicious =
    h.currency === 'KRW' ? isSuspiciousCost(h.avg_cost_krw, h.price_krw) : isSuspiciousCost(h.avg_cost, h.price)
  const pct = won ? h.unrealized_pct_krw : h.unrealized_pct
  return {
    avgCost: won ? h.avg_cost_krw : h.avg_cost,
    price: won ? h.price_krw : h.price,
    pct: suspicious || !Number.isFinite(pct) ? undefined : pct,
  }
}

/**
 * Whether the rate rounds to zero at one decimal: then the screens say `같아요` instead of a
 * rate. Otherwise the rate is written with its sign and arrow only (`▼−18.7%`), never followed by
 * "낮아요/높아요": the sign, the arrow and the word said the same thing three times (ISSUE-100).
 * The sign and the arrow both stay, so colour is never the only cue (the P&L rule).
 */
export function costVsPriceSame(pct: number): boolean {
  return Math.abs(pct) < 0.05
}

// --- home list order -----------------------------------------------------------------------------

export type HoldingSort = 'value' | 'gain' | 'loss'

/**
 * The sort chips above the home list, in this order; the first is the default. Every order is by a
 * figure the row shows (평가금액, 손익 금액), never by one it does not (plan N: the old "변동순"
 * sorted by the day's move, which no row printed).
 */
export const HOLDING_SORT_OPTIONS: { value: HoldingSort; label: string }[] = [
  { value: 'value', label: '평가금액순' },
  { value: 'gain', label: '이익 큰 순' },
  { value: 'loss', label: '손실 큰 순' },
]

type SortableHolding = Pick<
  Holding,
  | 'symbol'
  | 'currency'
  | 'avg_cost'
  | 'avg_cost_krw'
  | 'price'
  | 'price_krw'
  | 'market_value'
  | 'market_value_krw'
  | 'unrealized_pnl'
  | 'unrealized_pnl_krw'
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
 * computed here: every key is a field the backend sent, in the selected currency (the won P&L
 * includes the exchange-rate move, so the order can differ between ₩ and $).
 * - `value`: largest 평가금액 first.
 * - `gain`: largest P&L amount first (the biggest loss last).
 * - `loss`: the biggest loss first (the largest gain last).
 * In both P&L orders a holding whose average cost looks wrong (`isSuspiciousCost`, in its trade
 * currency) goes last: its P&L is not real, and it would otherwise sit on top.
 * Ties fall back to the larger value, then the ticker, so the order never flickers.
 */
export function sortHoldings<T extends SortableHolding>(
  holdings: T[],
  sort: HoldingSort,
  currency: 'KRW' | 'USD' = 'KRW',
): T[] {
  const won = currency === 'KRW'
  const value = (h: T) => (won ? h.market_value_krw : h.market_value)
  const pnl = (h: T) => (won ? h.unrealized_pnl_krw : h.unrealized_pnl)
  const byValue = (a: T, b: T) => descending(value(a), value(b)) || a.symbol.localeCompare(b.symbol)
  const rows = [...holdings]
  if (sort === 'gain' || sort === 'loss') {
    const unreliable = (h: T) =>
      Number(h.currency === 'KRW' ? isSuspiciousCost(h.avg_cost_krw, h.price_krw) : isSuspiciousCost(h.avg_cost, h.price))
    const sign = sort === 'gain' ? 1 : -1
    return rows.sort((a, b) => unreliable(a) - unreliable(b) || descending(sign * pnl(a), sign * pnl(b)) || byValue(a, b))
  }
  return rows.sort(byValue)
}
