import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Holding, Summary } from '../api/client'
import { CurrencyProvider } from '../lib/currency'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { Welcome } from './Welcome'

type Q = { data?: unknown; error?: unknown; isPending?: boolean }
const state: Record<'summary' | 'holdings' | 'benchmark' | 'kinds' | 'trades', Q> = {
  summary: {},
  holdings: {},
  benchmark: {},
  kinds: {},
  trades: {},
}

vi.mock('../api/hooks', () => ({
  useSummary: () => state.summary,
  useHoldings: () => state.holdings,
  useBenchmark: () => state.benchmark,
  useAssetKinds: () => state.kinds,
  useTransactions: () => state.trades,
}))

// As the server sends them (synthetic): one plain stock, one plain fund, one 3x fund.
const kind = (symbol: string, over: Record<string, unknown>) => ({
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
const KINDS = [
  kind('AAA', {}),
  kind('BBB', { kind: 'etf', label_ko: 'ETF', one_line_ko: '미국 큰 회사 500곳을 한 번에 담은 ETF' }),
  kind('CCC', {
    kind: 'etf',
    label_ko: 'ETF',
    one_line_ko: '나스닥100 하루 움직임의 3배를 따르는 ETF',
    caution_ko: '매일 배수를 다시 맞춰서, 오래 들면 지수가 제자리여도 손해가 날 수 있어요',
  }),
]

// Synthetic figures and tickers only.
const summary = (over: Partial<Summary> = {}): Summary => ({
  market_value: 10_000,
  market_value_krw: 14_000_000,
  day_change: 0,
  day_change_krw: 0,
  day_change_pct: 0,
  cost_basis: 9_000,
  unrealized_pnl: 1_000,
  unrealized_pct: 11.1,
  realized_pnl: 0,
  dividends: 0,
  dividends_krw: 0,
  total_pnl: 1_000,
  cost_basis_krw: 12_600_000,
  unrealized_pnl_krw: 1_400_000,
  unrealized_pct_krw: 11.1,
  realized_pnl_krw: 0,
  total_pnl_krw: 1_400_000,
  fx_pnl_krw: 0,
  usd_krw: 1400,
  allocation: [],
  holdings_count: 2,
  ...over,
})

const holding = (symbol: string, weight: number): Holding =>
  ({ symbol, name: symbol, asset_type: 'stock', currency: 'USD', weight }) as Holding

const benchmark = {
  mine: [
    { date: '2026-06-01', market_value: 9_000, market_value_krw: 12_600_000 },
    { date: '2026-11-25', market_value: 10_000, market_value_krw: 14_000_000 },
  ],
  benchmarks: [{ symbol: 'SPY', points: [{ date: '2026-11-25', value: 9_500, value_krw: 13_300_000 }] }],
}

function renderWelcome() {
  localStorage.setItem('asset-manager.currency', 'KRW')
  return render(
    <CurrencyProvider>
      <MemoryRouter>
        <Welcome />
      </MemoryRouter>
    </CurrencyProvider>,
  )
}

describe('Welcome', () => {
  beforeEach(() => {
    state.summary = { data: summary() }
    state.holdings = { data: [holding('AAA', 42), holding('BBB', 58)] }
    state.benchmark = { data: benchmark }
    state.kinds = {}
    state.trades = {}
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('shows a placeholder while loading and the error when the summary fails', () => {
    state.summary = {}
    renderWelcome()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    cleanup()
    state.summary = { error: new Error('서버 오류') }
    renderWelcome()
    expect(screen.getByRole('alert')).toHaveTextContent('서버 오류')
  })

  it('has the title and one card each for the total, the largest holding and the S&P500', () => {
    renderWelcome()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('내 투자 한눈에')
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
      '내 투자 총액',
      '가장 큰 종목',
      'S&P500과 견줘 보기',
    ])
  })

  it('shows the total, the count and the P&L as a fact with sign, arrow and colour', () => {
    renderWelcome()
    const total = screen.getByRole('region', { name: '내 투자 총액' })
    expect(total).toHaveTextContent('14,000,000원')
    expect(total).toHaveTextContent('2종목')
    const pnl = within(total).getByText(/\+1,400,000원/)
    expect(pnl).toHaveClass('text-gain')
    expect(pnl).toHaveTextContent('▲')
  })

  it('names the largest holding by the server weight, with 비중 as a term', () => {
    renderWelcome()
    const top = screen.getByRole('region', { name: '가장 큰 종목' })
    expect(top).toHaveTextContent('BBB의 비중, 뜻 보기이 전체의 58%예요.')
    expect(within(top).getByRole('button', { name: '비중, 뜻 보기' })).toBeInTheDocument()
    expect(top).toHaveTextContent('한 곳에 몰림')
  })

  it('puts the same money in the S&P500 beside mine, without a gain colour, and says how it was computed', () => {
    renderWelcome()
    const sp = screen.getByRole('region', { name: 'S&P500과 견줘 보기' })
    expect(sp).toHaveTextContent('같은 돈을 S&P500, 뜻 보기에 넣었다면 지금 13,300,000원')
    // My total is said once, on the total card: no second "내 투자" figure from another source.
    expect(sp).not.toHaveTextContent('14,000,000원')
    expect(screen.getAllByText(/14,000,000원/)).toHaveLength(1)
    expect(sp).toHaveTextContent('종가 기준 · 내 투자 총액은 위 카드의 금액이에요')
    expect(sp).toHaveTextContent('과거는 미래를 보장하지 않습니다')
    expect(screen.queryByTestId('sp-estimated')).toBeNull()
    expect(within(sp).getByRole('button', { name: 'ETF, 뜻 보기' })).toBeInTheDocument()
    expect(sp.querySelector('[class*="text-gain"], [class*="text-loss"]')).toBeNull()
    expect(sp.textContent).not.toMatch(/[▲▼]/)
  })

  it('says when the comparison starts from a roughly picked buy date', () => {
    state.trades = {
      data: [
        { id: 1, symbol: 'AAA', trade_date: '2026-06-01', note: '스크린샷 가져오기 · 매수일 추정' },
        { id: 2, symbol: 'BBB', trade_date: '2026-06-01', note: '스크린샷 가져오기 · 매수일 추정' },
        { id: 3, symbol: 'CCC', trade_date: '2026-07-01', note: null },
      ],
    }
    renderWelcome()
    const note = screen.getByTestId('sp-estimated')
    expect(note.textContent).toMatch(/^고른 날짜\(대략 \d+개월 전, .+\)에 같은 돈을 넣었다고 가정했어요\.$/)
    expect(note.className).not.toMatch(/gain|loss|warn/)
  })

  it('asks for a date when every trade is on one day', () => {
    state.benchmark = { data: { ...benchmark, mine: [benchmark.mine[1]] } }
    renderWelcome()
    const sp = screen.getByRole('region', { name: 'S&P500과 견줘 보기' })
    expect(sp).toHaveTextContent('언제 샀는지 고르면 비교돼요')
    expect(within(sp).getByRole('link', { name: /가져오기로 가기/ })).toHaveAttribute('href', '/import')
  })

  it('leaves the S&P500 card out when the comparison fails', () => {
    state.benchmark = { error: new Error('비교 오류') }
    renderWelcome()
    expect(screen.queryByRole('region', { name: 'S&P500과 견줘 보기' })).toBeNull()
    expect(screen.queryByText('비교 오류')).toBeNull()
  })

  it('lists my ETFs with their plain line and caution, and what an ETF is as a term', () => {
    state.kinds = { data: KINDS }
    renderWelcome()
    const card = screen.getByRole('region', { name: '내가 가진 ETF' })
    const funds = within(card).getAllByRole('listitem')
    expect(funds.map((li) => li.querySelector('.font-semibold')?.textContent)).toEqual(['BBB', 'CCC'])
    expect(funds[0]).toHaveTextContent('BBB · 미국 큰 회사 500곳을 한 번에 담은 ETF')
    expect(within(funds[0]).queryByTestId('kind-caution')).toBeNull()
    expect(within(funds[1]).getByTestId('kind-caution')).toHaveTextContent('매일 배수를 다시 맞춰서')
    expect(within(card).getByRole('button', { name: 'ETF, 뜻 보기' })).toBeInTheDocument()
    expect(card).toHaveTextContent('여러 종목을 한 바구니에 담아')
    expect(card.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="warn"]')).toBeNull()
  })

  it('draws no ETF card with no ETF held, or while the kinds load or fail', () => {
    for (const kinds of [{ data: [KINDS[0]] }, {}, { error: new Error('오류') }]) {
      state.kinds = kinds
      renderWelcome()
      expect(screen.queryByRole('region', { name: '내가 가진 ETF' })).toBeNull()
      cleanup()
    }
  })

  it('says so and links to the import when nothing is held', () => {
    state.summary = { data: summary({ holdings_count: 0 }) }
    state.holdings = { data: [] }
    renderWelcome()
    expect(screen.getByText(/아직 넣은 종목이 없어요/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '종목 넣으러 가기' })).toHaveAttribute('href', '/import')
    expect(screen.queryByRole('region', { name: '내 투자 총액' })).toBeNull()
  })

  it('has one way home and the not-advice footer, and keeps the wording rules', () => {
    const { container } = renderWelcome()
    expect(screen.getByRole('link', { name: '홈으로' })).toHaveAttribute('href', '/')
    const text = container.textContent ?? ''
    expect(text).toContain('투자 조언이 아닙니다')
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/AM_|봉|%p|창 시작|실질 종목 수/)
  })
})
