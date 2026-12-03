import type { AssetKind, Holding, RuleCheckAll } from '../api/client'
import { isoDate } from '../lib/format'
import { kindsRequest } from '../lib/assetKinds'

/**
 * Synthetic holdings for layout checks (never imported by app code): rows whose numbers are as
 * short and as long as they get, with every kind of rule chip and the "단가 확인" badge. Used by
 * the jsdom test of the holdings list and by the development-only page `/layout-check.html`,
 * which `npm run check:screens` opens in a real browser to compare the rows' heights.
 * Tickers are made up (AAA to FFF) and no figure comes from a real ledger.
 */

/** A past bar (the US close) for stocks; a live quote dated today for coins ("오늘"). */
const STOCK_AS_OF = '2026-10-22T00:00:00'
const coinAsOf = () => `${isoDate(new Date())}T03:15:00`

const base: Holding = {
  symbol: 'AAA',
  name: 'AAA',
  asset_type: 'stock',
  currency: 'USD',
  quantity: 3,
  avg_cost: 10,
  cost_basis: 30,
  price: 12,
  price_as_of: STOCK_AS_OF,
  prev_close: 11.99,
  day_change: 0.01,
  day_change_pct: 0.1,
  day_change_krw: 14,
  market_value: 36,
  unrealized_pnl: 6,
  unrealized_pct: 20,
  realized_pnl: 0,
  dividends: 0,
  avg_cost_krw: 14_000,
  cost_basis_krw: 42_000,
  price_krw: 16_800,
  market_value_krw: 50_400,
  unrealized_pnl_krw: 8_400,
  unrealized_pct_krw: 20,
  realized_pnl_krw: 0,
  weight: 0.1,
}

export function layoutHoldings(): Holding[] {
  return [
    // Short everything.
    base,
    // Nine-digit won amounts in every money figure, a long quantity and the longest chip.
    {
      ...base,
      symbol: 'BBB-USD',
      name: 'Fake Coin',
      asset_type: 'crypto',
      quantity: 12_345.6789,
      avg_cost: 71_234.56,
      cost_basis: 1_234_567.89,
      price: 87_654.32,
      price_as_of: coinAsOf(),
      day_change: -12_345.67,
      day_change_pct: -12.3,
      day_change_krw: -17_283_950,
      market_value: 1_876_543.21,
      unrealized_pnl: 641_975.32,
      unrealized_pct: 52,
      avg_cost_krw: 101_234_567,
      cost_basis_krw: 234_567_890,
      price_krw: 123_456_789,
      market_value_krw: 358_024_679,
      unrealized_pnl_krw: 123_456_789,
      unrealized_pct_krw: 52.6,
      weight: 41.2,
    },
    // A loss with nine digits, and an average cost 20x off the price ("단가 확인").
    {
      ...base,
      symbol: 'CCC',
      name: 'CCC',
      quantity: 1_234.5678,
      avg_cost: 700_000,
      cost_basis: 8_641_974.6,
      price: 9_000,
      day_change: -180,
      day_change_pct: -2,
      day_change_krw: -252_000,
      market_value: 1_111_111.02,
      unrealized_pnl: -7_530_863.58,
      unrealized_pct: -87.1,
      avg_cost_krw: 987_654_321,
      cost_basis_krw: 999_999_999,
      price_krw: 12_345_678,
      market_value_krw: 123_456_789,
      unrealized_pnl_krw: -876_543_210,
      unrealized_pct_krw: -87.7,
      weight: 14.2,
    },
    // A balance too small for four decimals, and no rule check for it (no chip).
    {
      ...base,
      symbol: 'DDD-USD',
      name: 'Other Coin',
      asset_type: 'crypto',
      quantity: 0.00001234,
      price_as_of: coinAsOf(),
      day_change: 0,
      day_change_pct: 0,
      day_change_krw: 0,
      weight: 0.1,
    },
    // The other "단가 확인" shape: a cost read far too low, so a four-digit rate beside a nine-digit gain.
    {
      ...base,
      symbol: 'EEE',
      name: 'EEE',
      quantity: 8,
      avg_cost: 2,
      cost_basis: 16,
      price: 100,
      day_change: 12.3,
      day_change_pct: 12.3,
      day_change_krw: 17_220,
      market_value: 800,
      unrealized_pnl: 784,
      unrealized_pct: 4900,
      avg_cost_krw: 2_469_136,
      cost_basis_krw: 19_753_088,
      price_krw: 123_456_789,
      market_value_krw: 987_654_312,
      unrealized_pnl_krw: 967_901_224,
      unrealized_pct_krw: 4900,
      weight: 39.4,
    },
    // Seven digits, the everyday case.
    {
      ...base,
      symbol: 'FFF',
      name: 'FFF',
      quantity: 13,
      avg_cost: 80,
      cost_basis: 1040,
      price: 100,
      day_change: 1.2,
      day_change_pct: 1.2,
      day_change_krw: 1_700,
      market_value: 1300,
      unrealized_pnl: 260,
      unrealized_pct: 25,
      avg_cost_krw: 112_000,
      cost_basis_krw: 1_456_000,
      price_krw: 140_000,
      market_value_krw: 1_820_000,
      unrealized_pnl_krw: 364_000,
      unrealized_pct_krw: 25,
      weight: 5,
    },
  ]
}

/**
 * The rule checks the list joins by symbol, with only the fields a chip reads. One of each chip:
 * 그대로 두기, 고점에서 내려옴, 손절선 아래, none (DDD), 60일 평균 아래 (the longest), 더 살지 볼 때.
 * The labels are the server's (`strategy/rules.py`).
 */
export const LAYOUT_RULE_CHECKS = {
  checks: [
    { symbol: 'AAA', status: 'hold', chip_ko: '그대로 두기', label_ko: '그대로 두기', below_stop: false, triggers: [] },
    { symbol: 'BBB-USD', status: 'cut', chip_ko: '팔지 다시 볼 때', label_ko: '고점에서 내려옴', below_stop: false, triggers: [{ code: 'trailing_stop' }] },
    { symbol: 'CCC', status: 'cut', chip_ko: '팔지 다시 볼 때', label_ko: '손절선 아래', below_stop: true, triggers: [{ code: 'cut_loss' }] },
    { symbol: 'EEE', status: 'cut', chip_ko: '팔지 다시 볼 때', label_ko: '60일 평균 아래', below_stop: false, triggers: [{ code: 'below_ma' }] },
    { symbol: 'FFF', status: 'add', chip_ko: '더 살지 볼 때', label_ko: '더 살지 볼 때', below_stop: false, triggers: [{ code: 'add_step' }] },
  ],
} as unknown as RuleCheckAll

const kind = (symbol: string, over: Partial<AssetKind>): AssetKind => ({
  symbol,
  kind: 'stock',
  label_ko: '주식',
  one_line_ko: null,
  caution_ko: null,
  name_ko: null,
  short_ko: null,
  sector_ko: null,
  ...over,
})

/**
 * Kinds for the same rows: a 40-character line (the catalog's longest allowed) that must
 * truncate, a leveraged fund's caution under its row, a stock with no line, a coin line.
 */
export const LAYOUT_KINDS: AssetKind[] = [
  kind('AAA', { one_line_ko: '기술 업종 · 소프트웨어·반도체·전자 장비를 만드는 회사들', sector_ko: '기술' }),
  kind('BBB-USD', { kind: 'coin', label_ko: '코인', one_line_ko: '가장 먼저 만들어진 코인, 비트코인' }),
  kind('CCC', {
    kind: 'etf',
    label_ko: 'ETF',
    one_line_ko: '나스닥100 지수 하루 움직임의 3배를 따르도록 만든 레버리지 ETF',
    caution_ko: '매일 배수를 다시 맞춰서, 오래 들면 지수가 제자리여도 손해가 날 수 있어요',
    name_ko: '가상운용 나스닥100 3배',
    short_ko: '나스닥100 3배',
  }),
  kind('DDD-USD', { kind: 'coin', label_ko: '코인' }),
  kind('EEE', {}),
  kind('FFF', { kind: 'etf', label_ko: 'ETF', one_line_ko: 'S&P500 500개 기업을 한 번에 담은 ETF' }),
]

/** The query key the holdings list asks with for `layoutHoldings()`. */
export const layoutKindsKey = () => ['fundamentals', 'kinds', kindsRequest(layoutHoldings().map((h) => h.symbol)).join(',')]
