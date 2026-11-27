import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { HistoryPoint, Holding, Summary } from '../api/client'
import { CurrencyProvider } from '../lib/currency'
import { daysAgo } from '../lib/format'
import { Portfolio } from './Portfolio'

type Q = { data?: unknown; error?: unknown; isPlaceholderData?: boolean }
const state: { summary: Q; holdings: Q; history: Q; historyStarts: (string | undefined)[] } = {
  summary: {},
  holdings: {},
  history: {},
  historyStarts: [],
}

vi.mock('../api/hooks', () => ({
  useSummary: () => state.summary,
  useHoldings: () => state.holdings,
  usePortfolioHistory: (start?: string) => {
    state.historyStarts.push(start)
    return state.history
  },
}))

// The cards below have their own tests (and their own requests, charts and wording rules); here
// they are stand-ins that keep their titles, so the page's order and show/hide rules are visible.
vi.mock('../components/PortfolioForecastCard', () => ({
  PortfolioForecastCard: ({ usdKrw }: { usdKrw: number }) => <div data-testid="forecast">{usdKrw}</div>,
}))
vi.mock('../components/CompareCard', () => ({
  CompareCard: () => (
    <section>
      <h2>유명 투자자와 비교</h2>
    </section>
  ),
}))
vi.mock('../components/FundamentalsSummary', () => ({
  FundamentalsSummary: () => (
    <details>
      <summary>보유 주식 재무 한눈에</summary>
    </details>
  ),
}))
vi.mock('../components/KimchiPremium', () => ({ KimchiPremium: () => <div data-testid="kimchi" /> }))
vi.mock('../components/StressCard', () => ({
  StressCard: () => (
    <section>
      <h2>과거 폭락이 지금 내 돈에 오면</h2>
    </section>
  ),
}))
vi.mock('../components/ValueHistoryChart', () => ({
  ValueHistoryChart: ({ points }: { points: HistoryPoint[] }) => <div data-testid="history-chart">{points.length}</div>,
  HistoryEmpty: ({ days }: { days: number }) => <p data-testid="history-empty">{days}</p>,
}))

// Synthetic figures and tickers only.
const summary = (over: Partial<Summary> = {}): Summary => ({
  market_value: 88_000,
  market_value_krw: 123_456_789,
  day_change: 400,
  day_change_krw: 560_000,
  day_change_pct: 0.46,
  cost_basis: 80_000,
  unrealized_pnl: 8_000,
  unrealized_pct: 10,
  realized_pnl: 500,
  dividends: 100,
  dividends_krw: 140_000,
  total_pnl: 8_600,
  cost_basis_krw: 110_000_000,
  unrealized_pnl_krw: 13_456_789,
  unrealized_pct_krw: 12.23,
  realized_pnl_krw: -700_000,
  total_pnl_krw: 12_896_789,
  fx_pnl_krw: 1_000_000,
  usd_krw: 1402.5,
  allocation: [
    { asset_type: 'stock', market_value: 60_000, market_value_krw: 84_000_000, weight: 68 },
    { asset_type: 'crypto', market_value: 28_000, market_value_krw: 39_456_789, weight: 32 },
  ],
  holdings_count: 3,
  ...over,
})

const held = (symbol: string, asset_type: Holding['asset_type']) => ({ symbol, asset_type }) as Holding

const point = (date: string): HistoryPoint => ({
  date,
  market_value: 1000,
  market_value_krw: 1_400_000,
  cost_basis: 900,
  cost_basis_krw: 1_260_000,
})

const loaded = () => {
  state.summary = { data: summary() }
  state.holdings = { data: [held('AAA', 'stock'), held('BBB-USD', 'crypto'), held('CCC-USD', 'crypto')] }
  state.history = { data: [point(daysAgo(20)), point(daysAgo(1))] }
}

function renderPage(currency: 'KRW' | 'USD' = 'KRW') {
  localStorage.setItem('asset-manager.currency', currency)
  return render(
    <CurrencyProvider>
      <MemoryRouter>
        <Portfolio />
      </MemoryRouter>
    </CurrencyProvider>,
  )
}

/** Section titles in page order: card headings and the folded card's summary. */
const titles = (container: HTMLElement) =>
  Array.from(container.querySelectorAll('h2, summary')).map((el) => el.textContent)

const card = (title: string) => screen.getByRole('heading', { level: 2, name: title }).closest('section') as HTMLElement

/** The value beside a label in the breakdown list. */
const row = (label: string) => within(card('손익 구성')).getByText(label, { selector: 'dt' }).parentElement as HTMLElement

describe('Portfolio (내 자산 자세히)', () => {
  beforeEach(() => {
    state.summary = {}
    state.holdings = {}
    state.history = {}
    state.historyStarts = []
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('has one h1 and the sections in the agreed order', () => {
    loaded()
    const { container } = renderPage()
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['내 자산 자세히'])
    expect(titles(container)).toEqual([
      '손익 구성',
      '자산 추이',
      '앞으로의 예상 자산',
      '과거 폭락이 지금 내 돈에 오면',
      '자산군 비중',
      '김치 프리미엄',
      '보유 주식 재무 한눈에',
      '유명 투자자와 비교',
    ])
    // The shell draws the "‹ 홈" link; the page does not repeat it.
    expect(screen.queryByRole('link', { name: /홈/ })).toBeNull()
  })

  it('shows the P&L breakdown open, from the backend figures, with gains red and losses blue', () => {
    loaded()
    renderPage()
    // Open: a card, not a folded disclosure.
    expect(card('손익 구성').closest('details')).toBeNull()
    expect(row('총 수익')).toHaveTextContent('▲+12,896,789원')
    expect(row('평가손익')).toHaveTextContent('▲+13,456,789원(+12.23%)')
    expect(within(row('평가손익')).getByText(/\+13,456,789원/)).toHaveClass('text-gain')
    expect(row('실현손익')).toHaveTextContent('▼−700,000원')
    expect(within(row('실현손익')).getByText(/−700,000원/)).toHaveClass('text-loss')
    // A dividend is money received, not a move: plain figure.
    expect(row('배당 (세후)')).toHaveTextContent('140,000원')
    expect(row('배당 (세후)').textContent).not.toMatch(/[▲▼]/)
    expect(row('환차손익')).toHaveTextContent('▲+1,000,000원')
    expect(row('투자원금')).toHaveTextContent('110,000,000원')
    expect(row('종목 수')).toHaveTextContent('3개')
  })

  it('explains what the figures include, by what is held', () => {
    loaded()
    renderPage()
    const note = within(card('손익 구성')).getByText(/총 수익은 평가손익 \+ 실현손익 \+ 배당입니다/)
    expect(note).toHaveTextContent('수익률은 지금 보유 중인 종목의 평가손익 기준이라, 실현손익과 배당은 금액에만 들어 있습니다.')
    expect(note).toHaveTextContent('원화 투자원금은 매수일 환율로 계산해 환차손익이 포함됩니다.')
    expect(note).toHaveTextContent('미국 주식은 한국 시간 밤에 거래되어')
    expect(note).toHaveTextContent('코인 2종은 함께 움직이는 편이라 사실상 한 포지션으로 보세요 (비중 합 32.0%).')
    // Informative text, so 13px rather than a 12px footer.
    expect(note).toHaveClass('text-[13px]')
  })

  it('drops the won-only parts in dollars and the sentences that do not apply', () => {
    state.summary = {
      data: summary({
        realized_pnl: 0,
        realized_pnl_krw: 0,
        dividends: 0,
        dividends_krw: 0,
        allocation: [{ asset_type: 'crypto', market_value: 28_000, market_value_krw: 39_456_789, weight: 100 }],
      }),
    }
    state.holdings = { data: [held('BBB-USD', 'crypto')] }
    state.history = { data: [point(daysAgo(20))] }
    renderPage('USD')
    expect(within(card('손익 구성')).queryByText('환차손익')).toBeNull()
    expect(row('총 수익')).toHaveTextContent('▲+$8,600.00')
    const note = within(card('손익 구성')).getByText(/총 수익은 평가손익/)
    expect(note.textContent).toBe('총 수익은 평가손익 + 실현손익 + 배당입니다.')
  })

  it('shows the asset mix only with two classes and the kimchi premium only with a coin', () => {
    loaded()
    renderPage()
    expect(within(card('자산군 비중')).getByRole('img', { name: '자산군 비중' })).toBeInTheDocument()
    expect(within(card('김치 프리미엄')).getByTestId('kimchi')).toBeInTheDocument()
    cleanup()
    // Stocks only: neither card.
    state.summary = {
      data: summary({ allocation: [{ asset_type: 'stock', market_value: 88_000, market_value_krw: 123_456_789, weight: 100 }] }),
    }
    const stocks = renderPage()
    expect(titles(stocks.container)).toEqual([
      '손익 구성',
      '자산 추이',
      '앞으로의 예상 자산',
      '과거 폭락이 지금 내 돈에 오면',
      '보유 주식 재무 한눈에',
      '유명 투자자와 비교',
    ])
    cleanup()
    // Coins only: the premium without the mix. A class with no value does not count.
    state.summary = {
      data: summary({
        allocation: [
          { asset_type: 'stock', market_value: 0, market_value_krw: 0, weight: 0 },
          { asset_type: 'crypto', market_value: 88_000, market_value_krw: 123_456_789, weight: 100 },
        ],
      }),
    }
    const coins = renderPage()
    expect(titles(coins.container)).toContain('김치 프리미엄')
    expect(titles(coins.container)).not.toContain('자산군 비중')
  })

  it('charts the value history on the shortest range that covers it, with the period chips', () => {
    loaded()
    renderPage()
    const history = card('자산 추이')
    expect(within(history).getByTestId('history-chart')).toHaveTextContent('2')
    // 20 days of history: the one-month range covers it.
    expect(within(history).getByRole('radio', { name: '1개월' })).toBeChecked()
    expect(state.historyStarts).toContain(undefined)
    expect(state.historyStarts).toContain(daysAgo(30))
    expect(within(history).getByText('시세 × 보유 수량 기준이며, 받은 배당은 포함하지 않습니다.')).toBeInTheDocument()
  })

  it('says the history is too short instead of drawing a flat line, and shows a failure', () => {
    loaded()
    state.history = { data: [point(daysAgo(1))] }
    renderPage()
    expect(within(card('자산 추이')).getByTestId('history-empty')).toHaveTextContent('2')
    expect(screen.queryByTestId('history-chart')).toBeNull()
    cleanup()
    state.history = { error: new Error('추이 오류') }
    renderPage()
    expect(within(card('자산 추이')).getByRole('alert')).toHaveTextContent('추이 오류')
  })

  it('hands the forecast card the exchange rate', () => {
    loaded()
    renderPage()
    expect(within(card('앞으로의 예상 자산')).getByTestId('forecast')).toHaveTextContent('1402.5')
  })

  it('shows a placeholder while loading, the error when the summary fails, and the way home with no trades', () => {
    const { container } = renderPage()
    expect(screen.getByRole('heading', { level: 1, name: '내 자산 자세히' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
    cleanup()
    state.summary = { error: new Error('서버 오류') }
    renderPage()
    expect(screen.getByRole('alert')).toHaveTextContent('서버 오류')
    expect(screen.getByRole('heading', { level: 1, name: '내 자산 자세히' })).toBeInTheDocument()
    cleanup()
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 0 }) }
    renderPage()
    expect(screen.getByText(/아직 거래 내역이 없습니다/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '홈에서 시작하기' })).toHaveAttribute('href', '/')
    expect(screen.queryByRole('heading', { level: 2 })).toBeNull()
  })
})
