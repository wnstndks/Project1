import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../api/client'
import type { Holding } from '../api/client'
import { CurrencyProvider } from '../lib/currency'
import { daysAgo } from '../lib/format'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { AssetDetail } from './AssetDetail'

type Bar = { date: string; open: number; high: number; low: number; close: number; volume: number }
const state: {
  info?: { symbol: string; name: string; asset_type: 'stock' | 'crypto' }
  infoError: unknown
  holdings: Partial<Holding>[]
  fx?: { price: number }
  history?: Bar[]
  historySymbols: string[]
  kinds?: unknown[]
  forecast?: { horizons: { direction_reason: string; range_reason: string }[] }
  chartHorizons: unknown[]
  rules?: { checks: { symbol: string; weight_includes_cash: boolean }[] }
} = { infoError: null, holdings: [], historySymbols: [], chartHorizons: [] }

vi.mock('../api/hooks', () => ({
  useAssetInfo: () => ({ data: state.info, error: state.infoError }),
  useHoldings: () => ({ data: state.holdings }),
  useUsdKrw: () => ({ data: state.fx }),
  useConvertCurrency: () => ({ mutate: vi.fn(), isPending: false, error: null }),
  useHistory: (symbol: string) => {
    state.historySymbols.push(symbol)
    return { data: state.history }
  },
  useForecast: () => ({ data: state.forecast }),
  useAssetKinds: () => ({ data: state.kinds }),
  useRuleCheck: () => ({ data: state.rules }),
}))

// The cards under the header have their own tests and requests; here they are left out so the
// header (price, its currency, the quote date) can be read on its own.
vi.mock('../components/PriceForecastChart', () => ({
  PriceForecastChart: ({ horizons }: { horizons?: unknown }) => {
    state.chartHorizons.push(horizons)
    return <div data-testid="price-chart" />
  },
}))
vi.mock('../components/CandleChart', () => ({ CandleChart: () => null }))
vi.mock('../components/ForecastPanel', () => ({ ForecastPanel: () => null }))
vi.mock('../components/FundamentalsCard', () => ({ FundamentalsCard: () => null }))
vi.mock('../components/NewsCard', () => ({ NewsCard: () => null }))
vi.mock('../components/RuleCard', () => ({ RuleCard: () => null }))
vi.mock('../components/GuruHolders', () => ({ GuruHolders: () => null }))
vi.mock('../components/CongressTrades', () => ({ CongressMention: () => null }))

function renderAt(symbol: string, currency: 'KRW' | 'USD' = 'KRW') {
  localStorage.setItem('asset-manager.currency', currency)
  return render(
    <CurrencyProvider>
      <MemoryRouter initialEntries={[`/assets/${symbol}`]}>
        <Routes>
          <Route path="/assets/:symbol" element={<AssetDetail />} />
        </Routes>
      </MemoryRouter>
    </CurrencyProvider>,
  )
}

beforeEach(() => {
  state.info = undefined
  state.infoError = null
  state.holdings = []
  state.fx = undefined
  state.history = undefined
  state.historySymbols = []
  state.kinds = undefined
  state.forecast = undefined
  state.chartHorizons = []
  state.rules = undefined
})
afterEach(() => {
  cleanup()
  localStorage.clear()
})

describe('AssetDetail: a symbol the server will not show', () => {
  it("on the demo, explains in the server's words and offers the way back home", () => {
    const detail = '데모에서는 데모 장부에 있는 종목만 볼 수 있어요'
    state.infoError = new ApiError(403, detail, 'demo_symbol_not_allowed')
    renderAt('ZZZ')
    expect(screen.getByRole('status')).toHaveTextContent(detail)
    expect(screen.getByRole('link', { name: '홈에서 데모 종목 보기 →' })).toHaveAttribute('href', '/')
    // Guidance, not a failure: no alert box.
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('keeps the error box for every other failure', () => {
    state.infoError = new ApiError(404, "Unknown symbol 'ZZZ'")
    renderAt('ZZZ')
    // One plain line with the ticker hint, never the server's English (ISSUE-079).
    expect(screen.getByRole('alert')).toHaveTextContent('이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요')
    expect(screen.getByRole('alert')).not.toHaveTextContent('Unknown symbol')
    expect(screen.queryByRole('link', { name: '홈에서 데모 종목 보기 →' })).not.toBeInTheDocument()
  })
})

describe('AssetDetail: the forecast fan on the price chart', () => {
  const bars = [1, 2, 3].map((d) => ({ date: daysAgo(4 - d), open: 100, high: 100, low: 100, close: 100, volume: 1 }))
  const held = { symbol: 'AAA', name: 'AAA', asset_type: 'stock' as const, currency: 'USD' as const, quantity: 1, avg_cost: 100, avg_cost_krw: 140_000, price: 100, price_krw: 140_000, price_as_of: `${daysAgo(1)}T00:00:00`, day_change_pct: 0, market_value: 100, market_value_krw: 140_000, unrealized_pnl: 0, unrealized_pnl_krw: 0, unrealized_pct: 0, unrealized_pct_krw: 0, realized_pnl: 0, realized_pnl_krw: 0, weight: 100 }
  const reasons = (direction_reason: string, range_reason: string) => ({ horizons: [{ direction_reason, range_reason }, { direction_reason, range_reason }] })

  it('leaves the fan off the chart, and says where it went, while no verdict passed', () => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.history = bars
    state.holdings = [held]
    state.forecast = reasons('not_significant', 'forward_test_pending')
    renderAt('AAA', 'USD')
    expect(state.chartHorizons.at(-1)).toBeUndefined()
    expect(screen.getByRole('heading', { name: '가격' })).toBeInTheDocument()
    expect(screen.getByText(/예측 범위는 아래 '이 예측, 믿을 만한가요\?' 안에 접어 두었어요/)).toBeInTheDocument()
    // "Not advice" is the app frame's footer: the chart card no longer repeats it.
    expect(document.body.textContent).not.toContain('투자 조언')
  })

  it('draws the fan where a verdict passed on every horizon', () => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.history = bars
    state.holdings = [held]
    state.forecast = reasons('not_significant', 'edge')
    renderAt('AAA', 'USD')
    expect(state.chartHorizons.at(-1)).toEqual(state.forecast.horizons)
    expect(screen.getByRole('heading', { name: '가격과 예측' })).toBeInTheDocument()
  })
})

describe('AssetDetail header: what the asset is', () => {
  // Synthetic: a 3x fund with the catalog's daily-reset caution.
  const fund = {
    symbol: 'AAA',
    kind: 'etf',
    label_ko: 'ETF',
    one_line_ko: '나스닥100 하루 움직임의 3배를 따르는 ETF',
    caution_ko: '매일 배수를 다시 맞춰서, 오래 들면 지수가 제자리여도 손해가 날 수 있어요',
    name_ko: '가상운용 나스닥100 3배',
    short_ko: '나스닥100 3배',
    sector_ko: null,
  }

  it("puts the server's badge, plain line and caution under the ticker, all in grey", () => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.kinds = [fund]
    renderAt('AAA')
    const badge = screen.getByText('ETF', { exact: true })
    expect(badge).toHaveClass('bg-fill', 'text-ink-2')
    expect(screen.getByText('Triple A')).toBeInTheDocument()
    expect(screen.getByTestId('kind-line')).toHaveTextContent('나스닥100 하루 움직임의 3배를 따르는 ETF')
    const caution = screen.getByTestId('kind-caution')
    expect(caution).toHaveTextContent('매일 배수를 다시 맞춰서')
    for (const el of [badge, screen.getByTestId('kind-line'), caution]) expect(el.className).not.toMatch(/warn|gain|loss/)
    expect(screen.queryByText(/미국 주식/)).toBeNull()
  })

  it('keeps the plain name and kind words while the kinds have not come', () => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    renderAt('AAA')
    expect(screen.getByText((_, el) => el?.tagName === 'SPAN' && el.textContent === 'Triple A · 미국 주식')).toBeInTheDocument()
    // The provider's name is marked so the screen check does not read it as our words (ISSUE-102).
    expect(screen.getByText('Triple A')).toHaveAttribute('data-company-name', '')
    expect(screen.queryByTestId('kind-line')).toBeNull()
    expect(screen.queryByTestId('kind-caution')).toBeNull()
  })
})

describe('AssetDetail header: the price and its currency', () => {
  // Synthetic tickers and prices only. Dollar bars for a stock: the last close is $337.13.
  const bar = (days: number, close: number): Bar => ({ date: daysAgo(days), open: close, high: close, low: close, close, volume: 1000 })
  const dollarBars = [bar(3, 330), bar(2, 335.5), bar(1, 337.13)]
  const stock = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' as const }
  /** The headline price: the big figure under the ticker. */
  const headline = () => document.querySelector('span.text-3xl') as HTMLElement
  /** Everything on the headline's line: price, the other currency, the quote date, the move. */
  const priceLine = () => headline().parentElement as HTMLElement

  it('shows a symbol that is not held in won with its real dollar price, never the won number with a "$"', () => {
    state.info = stock
    state.fx = { price: 1400 }
    state.history = dollarBars
    renderAt('AAA')
    // 337.13 dollars at today's rate.
    expect(headline()).toHaveTextContent('471,982원')
    expect(priceLine()).toHaveTextContent('$337.13')
    // The bug: the converted close printed again as dollars ("471,982원 $471,982.00").
    expect(priceLine().textContent).not.toMatch(/\$471/)
    expect(priceLine().textContent?.match(/\$/g)).toHaveLength(1)
    expect(screen.getByText(/달러 시세를 오늘 환율로 환산했습니다/)).toBeInTheDocument()
  })

  it('shows only dollars in the dollar view', () => {
    state.info = stock
    state.fx = { price: 1400 }
    state.history = dollarBars
    renderAt('AAA', 'USD')
    expect(headline()).toHaveTextContent('$337.13')
    expect(priceLine().textContent).not.toContain('원')
    expect(priceLine().textContent?.match(/\$/g)).toHaveLength(1)
  })

  it('says dollars while the rate is not known, rather than a dollar number with "원"', () => {
    state.info = stock
    state.history = dollarBars
    renderAt('AAA')
    expect(headline()).toHaveTextContent('$337.13')
    expect(priceLine().textContent).not.toMatch(/337원|\$337\.13.*\$/)
  })

  it('shows an unheld coin in won from the Upbit market, with no dollar figure at all', () => {
    state.info = { symbol: 'BBB-USD', name: 'Fake Coin', asset_type: 'crypto' }
    state.fx = { price: 1400 }
    // Upbit bars are won already; nothing is converted and nothing is known in dollars.
    state.history = [bar(2, 1_480_000), bar(1, 1_500_000)]
    renderAt('BBB-USD')
    expect(state.historySymbols).toContain('KRW-BBB')
    expect(headline()).toHaveTextContent('1,500,000원')
    expect(priceLine().textContent).not.toContain('$')
    expect(screen.getByText(/업비트 원화 시세/)).toBeInTheDocument()
  })

  it("uses the backend's won and dollar prices for a held symbol, not one times the rate", () => {
    state.info = stock
    state.fx = { price: 1400 }
    state.history = dollarBars
    state.holdings = [
      {
        symbol: 'AAA',
        name: 'AAA',
        asset_type: 'stock',
        currency: 'USD',
        quantity: 3,
        avg_cost: 90,
        avg_cost_krw: 120_000,
        price: 100,
        // Deliberately not 100 x 1400: the page must take this figure as it is.
        price_krw: 141_000,
        price_as_of: `${daysAgo(1)}T00:00:00`,
        day_change_pct: 1.5,
        market_value: 300,
        market_value_krw: 423_000,
        unrealized_pnl: 30,
        unrealized_pnl_krw: 63_000,
        unrealized_pct: 11.1,
        unrealized_pct_krw: 17.5,
        realized_pnl: 0,
        realized_pnl_krw: 0,
        weight: 100,
      },
    ]
    renderAt('AAA')
    expect(headline()).toHaveTextContent('141,000원')
    expect(priceLine()).toHaveTextContent('$100.00')
    expect(priceLine().textContent?.match(/\$/g)).toHaveLength(1)
    // An ordinary cost: nothing to check.
    expect(screen.queryByRole('link', { name: '단가 확인' })).toBeNull()
  })

  it('flags an average cost 20x off the price in amber, the colour the home list uses for it', () => {
    state.info = stock
    state.fx = { price: 1400 }
    state.history = dollarBars
    state.holdings = [
      {
        symbol: 'AAA',
        name: 'AAA',
        asset_type: 'stock',
        currency: 'USD',
        quantity: 3,
        // 50x under the price: the import read something else as the unit price.
        avg_cost: 2,
        avg_cost_krw: 2_800,
        price: 100,
        price_krw: 141_000,
        price_as_of: `${daysAgo(1)}T00:00:00`,
        day_change_pct: 1.5,
        market_value: 300,
        market_value_krw: 423_000,
        unrealized_pnl: 294,
        unrealized_pnl_krw: 414_600,
        unrealized_pct: 4900,
        unrealized_pct_krw: 4900,
        realized_pnl: 0,
        realized_pnl_krw: 0,
        weight: 100,
      },
    ]
    renderAt('AAA')
    // In "내 보유" now (plan N), with the home row's words.
    const badge = screen.getByRole('link', { name: '단가 확인 필요 · 거래에서 수정' })
    expect(badge).toHaveAttribute('href', '/transactions?check=1')
    expect(badge.closest('section')).toHaveTextContent('내 보유')
    // One colour, one meaning: amber is "check this"; red stays with gains and errors.
    expect(badge).toHaveClass('bg-warn-soft', 'text-warn')
    expect(badge.className).not.toMatch(/danger|gain|loss/)
    // A misread average cost gives no "N% 높아요": thousands of percent are not a fact.
    expect(screen.queryByTestId('cost-vs-price')).toBeNull()
  })
})

describe('AssetDetail: the first forecast horizon of a symbol not held', () => {
  const bar = (days: number, close: number): Bar => ({ date: daysAgo(days), open: close, high: close, low: close, close, volume: 1 })

  it('says "내일" for a coin, which trades every day, and "다음 거래일" for a stock (ISSUE-075)', () => {
    state.info = { symbol: 'BBB-USD', name: 'Fake Coin', asset_type: 'crypto' }
    state.history = [bar(2, 1_480_000), bar(1, 1_500_000)]
    renderAt('BBB-USD')
    expect(screen.getByText(/이 종목을 보유하면 내일·1주·1개월 뒤/)).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('거래일')
    cleanup()
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.history = [bar(2, 100), bar(1, 101)]
    renderAt('AAA', 'USD')
    expect(screen.getByText(/이 종목을 보유하면 다음 거래일·1주·1개월 뒤/)).toBeInTheDocument()
  })
})

describe('AssetDetail: a provider outage, and words about whose rules (ISSUE-084, ISSUE-081)', () => {
  it('says the price could not be fetched, never "search for another ticker", when the provider is down', () => {
    state.infoError = new ApiError(502, 'AAA 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요')
    renderAt('AAA')
    expect(screen.getByRole('alert')).toHaveTextContent('지금 정보를 가져오지 못했어요')
    expect(screen.getByRole('alert')).not.toHaveTextContent('티커')
  })

  it('claims no rule as the reader\'s own on the page (the rule card checks its own words)', () => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.fx = { price: 1400 }
    renderAt('AAA')
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
  })
})

describe('AssetDetail: "내 보유", the one block of my own figures (plan N)', () => {
  const bars = [1, 2, 3].map((d) => ({ date: daysAgo(4 - d), open: 120, high: 120, low: 120, close: 120, volume: 1 }))
  // Synthetic: bought at $100 (130,000원 at the trade dates' rates), $120 now (162,500원 today).
  const held: Partial<Holding> = {
    symbol: 'AAA', name: 'AAA', asset_type: 'stock', currency: 'USD', quantity: 3,
    avg_cost: 100, avg_cost_krw: 130_000, price: 120, price_krw: 162_500, price_as_of: `${daysAgo(1)}T00:00:00`,
    day_change_pct: 1.5, market_value: 360, market_value_krw: 487_500, unrealized_pnl: 60, unrealized_pnl_krw: 97_500,
    unrealized_pct: 20, unrealized_pct_krw: 25, realized_pnl: 0, realized_pnl_krw: 0, weight: 41.2,
  }
  const headings = () => screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
  const block = () => screen.getByRole('heading', { level: 2, name: '내 보유' }).closest('section') as HTMLElement

  beforeEach(() => {
    state.info = { symbol: 'AAA', name: 'Triple A', asset_type: 'stock' }
    state.fx = { price: 1400 }
    state.history = bars
    state.holdings = [held]
  })

  it('sits right under the chart, with the forecast last', () => {
    renderAt('AAA')
    expect(headings()).toEqual(['가격', '내 보유', '앞으로 예상'])
  })

  it('puts the average cost and the price side by side, and says how far apart in the display currency', () => {
    renderAt('AAA')
    expect(block()).toHaveTextContent('평균단가')
    expect(block()).toHaveTextContent('130,000원')
    expect(block()).toHaveTextContent('162,500원')
    // The server's won rate (the exchange-rate move included), agreeing with the two won amounts.
    const line = screen.getByTestId('cost-vs-price')
    // The sign and the arrow say the direction; no "높아요" after them (ISSUE-100).
    expect(line.textContent?.replace(/\s+/g, ' ').trim()).toBe('현재가가 평균단가보다 ▲+25.0%')
    expect(line.querySelector('.text-gain')).not.toBeNull()
    cleanup()
    renderAt('AAA', 'USD')
    expect(screen.getByTestId('cost-vs-price').textContent?.replace(/\s+/g, ' ').trim()).toBe('현재가가 평균단가보다 ▲+20.0%')
  })

  it('keeps the quantity, the average and the P&L out of the header: they are said once, here', () => {
    renderAt('AAA')
    const header = screen.getByRole('heading', { level: 1 }).parentElement!.parentElement as HTMLElement
    expect(header.textContent).not.toMatch(/평균|수량|3주|수익/)
    expect(block()).toHaveTextContent('3주')
    // Each named figure once on the page (the price is the header's headline, repeated beside the average on purpose).
    for (const name of ['평균단가', '평가금액', '손익']) {
      expect(document.querySelectorAll(`[data-figure="${name}"]`), name).toHaveLength(1)
    }
    expect(document.querySelectorAll('[data-figure="현재가"]:not([data-figure-echo])')).toHaveLength(1)
  })

  it('is not drawn for a symbol that is not held', () => {
    state.holdings = []
    renderAt('AAA')
    expect(screen.queryByRole('heading', { name: '내 보유' })).toBeNull()
  })

  it('says what its weight is a share of only when cash is written down (the card below counts that cash)', () => {
    renderAt('AAA')
    expect(block()).not.toHaveTextContent('현금을 뺀')
    cleanup()
    state.rules = { checks: [{ symbol: 'AAA', weight_includes_cash: true }] }
    renderAt('AAA')
    const weight = document.querySelector('[data-figure="비중"]') as HTMLElement
    expect(weight.parentElement?.textContent).toMatch(/^현금을 뺀 가진 종목의[\d.]+%$/)
  })
})
