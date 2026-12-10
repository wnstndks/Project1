import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AssetKind, CoachDiagnosis, Holding, Summary } from '../api/client'
import { ANALYSIS_TEXT } from '../lib/analysis'
import { CurrencyProvider } from '../lib/currency'
import { Portfolio } from './Portfolio'

type Q = { data?: unknown; error?: unknown; isPending?: boolean; isPlaceholderData?: boolean }
const state: {
  summary: Q
  holdings: Q
  diagnosis: Q
  stress: Q
  kinds: Q
  historyStarts: (string | undefined)[]
} = { summary: {}, holdings: {}, diagnosis: {}, stress: {}, kinds: {}, historyStarts: [] }

vi.mock('../api/hooks', () => ({
  useSummary: () => state.summary,
  useHoldings: () => state.holdings,
  useCoachDiagnosis: () => state.diagnosis,
  useCoachStress: () => state.stress,
  useAssetKinds: () => state.kinds,
  usePortfolioHistory: (start?: string) => {
    state.historyStarts.push(start)
    return {}
  },
}))

// The cards below have their own tests (and their own requests, charts and wording rules); here
// they are stand-ins that keep their titles, so each tab's order and show/hide rules are visible.
vi.mock('../components/PortfolioForecastCard', () => ({
  PortfolioForecastCard: ({ usdKrw }: { usdKrw: number }) => <div data-testid="forecast">{usdKrw}</div>,
}))
vi.mock('../components/BenchmarkSection', () => ({
  BenchmarkSection: () => (
    <section>
      <h2>같은 날 같은 돈을 넣었다면</h2>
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
    <section data-testid="stress-card">
      <h2>과거 폭락이 지금 내 돈에 오면</h2>
    </section>
  ),
}))
vi.mock('../components/SwingShare', () => ({
  SwingShare: () => <section data-testid="swing-share" />,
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

const held = (symbol: string, asset_type: Holding['asset_type'], weight: number) => ({ symbol, asset_type, weight }) as Holding

const diagnosis = (over: { usable?: boolean; cash_pct?: number | null; reason?: string } = {}) =>
  ({
    empty: false,
    exposure: { equity_krw: 1, invested_krw: 1, stock_pct: 68, crypto_pct: 32, cash_pct: over.cash_pct ?? null, usd_pct: 72.5 },
    risk: {
      windows: [
        {
          name: '1y',
          usable: over.usable ?? true,
          reason: over.reason ?? null,
          annual_vol_pct: 20,
          swing_1sigma_krw: 12_340_000,
          max_drawdown_pct: 18,
        },
      ],
    },
  }) as unknown as CoachDiagnosis

const loaded = () => {
  state.summary = { data: summary() }
  state.holdings = { data: [held('BBB-USD', 'crypto', 20), held('AAA', 'stock', 68), held('CCC-USD', 'crypto', 12)] }
  state.diagnosis = { data: diagnosis() }
  state.stress = { data: { empty: false, scenarios: [] } }
  state.kinds = { data: [] }
}

/** Where the router is: the address the tab chosen is kept in. */
function Where() {
  const location = useLocation()
  return <span data-testid="where">{`${location.pathname}${location.search}`}</span>
}

function Back() {
  const navigate = useNavigate()
  return (
    <button type="button" onClick={() => navigate(-1)}>
      뒤로
    </button>
  )
}

function renderPage(path = '/portfolio', currency: 'KRW' | 'USD' = 'KRW') {
  localStorage.setItem('asset-manager.currency', currency)
  return render(
    <CurrencyProvider>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <Back />
        <Portfolio />
      </MemoryRouter>
    </CurrencyProvider>,
  )
}

/** Section titles in page order: card headings and the folded card's summary. */
const titles = (container: HTMLElement) => Array.from(container.querySelectorAll('h2, summary')).map((el) => el.textContent)

const card = (title: string) => screen.getByRole('heading', { level: 2, name: title }).closest('section') as HTMLElement

/** The value beside a label in the breakdown list. */
const row = (label: string) => {
  // The label is the dt's first text (a dt may carry a small second line, e.g. under 환차손익).
  const dt = Array.from(card('손익 구성').querySelectorAll('dt')).find((d) => d.firstChild?.textContent === label)
  if (!dt) throw new Error(`no row ${label}`)
  return dt.parentElement as HTMLElement
}

const tabs = () => screen.getByRole('radiogroup', { name: '볼 내용' })
const pickTab = (name: string) => fireEvent.click(within(tabs()).getByRole('radio', { name }))
const where = () => screen.getByTestId('where').textContent

describe('Portfolio (내 돈 자세히): the tabs', () => {
  beforeEach(() => {
    state.summary = {}
    state.holdings = {}
    state.diagnosis = {}
    state.stress = {}
    state.kinds = {}
    state.historyStarts = []
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('has one h1, four tabs in plain words, and opens on 성과', () => {
    loaded()
    const { container } = renderPage()
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['내 돈 자세히'])
    expect(within(tabs()).getAllByRole('radio').map((r) => r.textContent)).toEqual(['성과', '구성', '흔들림', '앞으로'])
    expect(within(tabs()).getByRole('radio', { name: '성과' })).toHaveAttribute('aria-checked', 'true')
    expect(titles(container)).toEqual(['손익 구성', '같은 날 같은 돈을 넣었다면'])
    // The shell draws the "‹ 홈" link; the page does not repeat it.
    expect(screen.queryByRole('link', { name: /^홈/ })).toBeNull()
  })

  it('keeps the chosen tab in the address, and "back" returns to the tab before', () => {
    loaded()
    renderPage()
    expect(where()).toBe('/portfolio')
    pickTab('흔들림')
    expect(where()).toBe('/portfolio?tab=swing')
    expect(screen.getByRole('heading', { level: 2, name: '1년 흔들림' })).toBeInTheDocument()
    pickTab('구성')
    expect(where()).toBe('/portfolio?tab=composition')
    expect(screen.getByRole('heading', { level: 2, name: '종목 비중' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '뒤로' }))
    expect(where()).toBe('/portfolio?tab=swing')
    expect(within(tabs()).getByRole('radio', { name: '흔들림' })).toHaveAttribute('aria-checked', 'true')
    // The default tab has the bare address.
    pickTab('성과')
    expect(where()).toBe('/portfolio')
  })

  it('opens the tab a link names, and the default one for an unknown name', () => {
    loaded()
    renderPage('/portfolio?tab=future')
    expect(within(tabs()).getByRole('radio', { name: '앞으로' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByRole('heading', { level: 2, name: '앞으로의 예상 자산' })).toBeInTheDocument()
    cleanup()
    renderPage('/portfolio?tab=nonsense')
    expect(within(tabs()).getByRole('radio', { name: '성과' })).toHaveAttribute('aria-checked', 'true')
  })

  it('draws each section in its own tab only, and the past-crash card in 흔들림 alone', () => {
    loaded()
    const seen: Record<string, (string | null)[]> = {}
    for (const tab of ['성과', '구성', '흔들림', '앞으로']) {
      const view = renderPage()
      pickTab(tab)
      seen[tab] = titles(view.container)
      if (tab !== '흔들림') expect(screen.queryByTestId('stress-card'), tab).toBeNull()
      cleanup()
    }
    expect(seen['성과']).toEqual(['손익 구성', '같은 날 같은 돈을 넣었다면'])
    expect(seen['구성']).toEqual(['종목 비중', '자산군 비중', '김치 프리미엄', '보유 주식 재무 한눈에'])
    expect(seen['흔들림']).toEqual(['1년 흔들림', '과거 폭락이 지금 내 돈에 오면'])
    expect(seen['앞으로']).toEqual(['앞으로의 예상 자산', '더 먼 미래'])
    // Each title once across the four tabs: one place for each.
    const all = Object.values(seen).flat()
    expect(new Set(all).size).toBe(all.length)
  })

  it('shows a placeholder while loading, a plain error, and the empty states', () => {
    const { container } = renderPage()
    expect(screen.getByRole('heading', { level: 1, name: '내 돈 자세히' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
    cleanup()
    state.summary = { error: new Error('서버 오류') }
    renderPage()
    expect(screen.getByRole('alert')).toHaveTextContent('서버 오류')
    cleanup()
    // Nothing ever bought: 성과 says so and leads home; the other tabs lead to adding holdings.
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 0, realized_pnl_krw: 0, dividends: 0, dividends_krw: 0 }) }
    renderPage()
    expect(screen.getByText(/아직 거래 내역이 없어요/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '홈에서 시작하기' })).toHaveAttribute('href', '/')
    expect(screen.queryByRole('heading', { level: 2 })).toBeNull()
    for (const tab of ['구성', '흔들림']) {
      pickTab(tab)
      expect(screen.getByText(/지금 가진 종목이 없어서/), tab).toBeInTheDocument()
      expect(screen.getByRole('link', { name: '종목 넣으러 가기' })).toHaveAttribute('href', '/import')
    }
    // 앞으로: no forecast without holdings, but the long-run simulation stays one tap away.
    pickTab('앞으로')
    expect(screen.queryByTestId('forecast')).toBeNull()
    expect(screen.getByRole('link', { name: /장기 시뮬레이션/ })).toHaveAttribute('href', '/projection')
  })
})

describe('Portfolio › 성과', () => {
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('shows the P&L parts from the backend, gains red and losses blue, and none of the hero figures', () => {
    loaded()
    renderPage()
    // Open: a card, not a folded disclosure.
    expect(card('손익 구성').closest('details')).toBeNull()
    expect(row('평가손익')).toHaveTextContent('▲+13,456,789원')
    expect(within(row('평가손익')).getByText(/\+13,456,789원/)).toHaveClass('text-gain')
    expect(row('실현손익')).toHaveTextContent('▼−700,000원')
    expect(within(row('실현손익')).getByText(/−700,000원/)).toHaveClass('text-loss')
    // A dividend is money received, not a move: plain figure.
    expect(row('배당 (세후)')).toHaveTextContent('140,000원')
    expect(row('배당 (세후)').textContent).not.toMatch(/[▲▼]/)
    expect(row('환차손익')).toHaveTextContent('▲+1,000,000원')
    // The total, the money put in and the P&L so far are the home hero's (plan N: one place each).
    const text = card('손익 구성').textContent ?? ''
    for (const figure of ['123,456,789원', '110,000,000원', '12,896,789원']) expect(text, figure).not.toContain(figure)
    for (const label of ['총 수익', '투자원금', '종목 수']) expect(within(card('손익 구성')).queryByText(label, { selector: 'dt' })).toBeNull()
    // Each part is a named figure for the screen check.
    expect(document.querySelectorAll('[data-figure]').length).toBe(4)
  })

  it('says what the parts add up to and what they include, by what is held', () => {
    loaded()
    renderPage()
    // The formula of home's "지금까지" heads the card, in names only (ISSUE-099).
    expect(screen.getByTestId('breakdown-formula')).toHaveTextContent('지금까지 손익 = 평가손익 + 실현손익 + 배당')
    expect(screen.getByTestId('breakdown-formula').textContent).not.toMatch(/\d/)
    // 환차손익 is the part of 평가손익 the rate made, right under it, and says so.
    const dts = Array.from(card('손익 구성').querySelectorAll('dt'), (dt) => dt.firstChild?.textContent)
    expect(dts).toEqual(['평가손익', '환차손익', '실현손익', '배당 (세후)'])
    expect(row('환차손익')).toHaveTextContent('평가손익 안의 환율 몫')
    const note = within(card('손익 구성')).getByText(/실현손익과 배당은 금액에만 들어 있어요/)
    expect(note).toHaveTextContent('환율이 움직인 몫(환차손익)이 평가손익 안에 들어 있어요.')
    expect(note).toHaveTextContent('미국 주식은 한국 시간 밤에 거래되어')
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
    renderPage('/portfolio', 'USD')
    expect(within(card('손익 구성')).queryByText('환차손익')).toBeNull()
    expect(row('평가손익')).toHaveTextContent('▲+$8,000.00')
    // Only the formula is said; no note applies (no realized, no dividend, no stock, dollars).
    expect(screen.getByTestId('breakdown-formula')).toHaveTextContent('지금까지 손익 = 평가손익 + 실현손익 + 배당')
    expect(card('손익 구성').querySelector('p.text-muted')).toBeNull()
  })

  it('asks for no value history itself: its one place is the home hero (plan N)', () => {
    loaded()
    renderPage()
    expect(screen.queryByRole('heading', { name: '자산 추이' })).toBeNull()
    expect(state.historyStarts).toEqual([])
  })
})

describe('Portfolio › 구성', () => {
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('lists each holding by weight, biggest first, and names the biggest in the "한 곳에 몰림" line', () => {
    loaded()
    renderPage('/portfolio?tab=composition')
    const weights = card('종목 비중')
    expect(weights).toHaveTextContent('보유 3종목')
    const rows = within(weights).getAllByRole('listitem')
    expect(rows.map((r) => r.textContent)).toEqual(['AAA68.0%', 'BBB20.0%', 'CCC12.0%'])
    expect(within(rows[0]).getByRole('link', { name: 'AAA' })).toHaveAttribute('href', '/assets/AAA')
    const lump = within(weights).getByRole('region', { name: '한 곳에 몰림' })
    // Named, not counted again: the top bar holds its figure (ISSUE-104: the same weight twice).
    expect(within(lump).getByTestId('top-holding').textContent).toMatch(/^가장 큰 종목은 맨 위의 AAA예요\. 막대 옆 숫자가 비중.*이에요\.$/)
    expect(lump.textContent).not.toContain('68.0%')
    expect(weights.querySelectorAll('[data-figure="비중 1위"]')).toHaveLength(1)
    expect(weights.querySelector('[data-figure="비중 1위"]')).toHaveTextContent('68.0%')
    expect(lump).toHaveTextContent('그 종목 하나가 흔들릴 때 내 돈 전체가 함께 크게 흔들려요')
    expect(within(lump).getByRole('button', { name: /비중/ })).toBeInTheDocument()
  })

  it('folds the weights past the first eight', () => {
    loaded()
    // AAA, BBB, … JJJ: synthetic tickers only.
    state.holdings = { data: Array.from({ length: 10 }, (_, i) => held(String.fromCharCode(65 + i).repeat(3), 'stock', 10)) }
    renderPage('/portfolio?tab=composition')
    const weights = card('종목 비중')
    expect(within(weights).getByText('나머지 2종목 보기')).toBeInTheDocument()
  })

  it('shows the asset mix, that coins move together, and the dollar share with what it is a share of', () => {
    loaded()
    renderPage('/portfolio?tab=composition')
    const mix = card('자산군 비중')
    expect(within(mix).getByRole('img', { name: '자산군 비중' })).toBeInTheDocument()
    expect(mix).toHaveTextContent('코인 2종은 함께 움직이는 편이라')
    // The coins' weight is the bar's figure, not repeated in the sentence.
    expect(within(mix).getByText(/코인 2종은/).textContent).not.toMatch(/\d+(\.\d+)?%/)
    expect(within(mix).getByText('달러 비중', { selector: 'dt' }).parentElement).toHaveTextContent('72.5%')
    expect(mix).toHaveTextContent('가진 종목의 지금 가치 가운데 미국 주식·달러 코인처럼 달러로 산 자산의 몫이에요')
    cleanup()
    state.diagnosis = { data: diagnosis({ cash_pct: 10 }) }
    renderPage('/portfolio?tab=composition')
    expect(card('자산군 비중')).toHaveTextContent('적어 둔 현금까지 넣은 전체 가운데')
    cleanup()
    // Could not be fetched: a plain line, never the reason.
    state.diagnosis = { error: new Error('Internal Server Error') }
    renderPage('/portfolio?tab=composition')
    expect(card('자산군 비중')).toHaveTextContent('달러 비중을 지금 불러오지 못했어요.')
    expect(document.body.textContent).not.toContain('Internal Server Error')
  })

  it('lists my ETFs with what an ETF is, only when one is held, and the kimchi premium only with a coin', () => {
    loaded()
    state.kinds = {
      data: [
        { symbol: 'AAA', kind: 'etf', one_line_ko: '큰 회사 여러 개를 담은 펀드', caution_ko: null } as unknown as AssetKind,
        { symbol: 'BBB-USD', kind: 'crypto', one_line_ko: null, caution_ko: null } as unknown as AssetKind,
      ],
    }
    renderPage('/portfolio?tab=composition')
    const etf = card('내가 가진 ETF')
    expect(within(etf).getAllByRole('listitem')).toHaveLength(1)
    expect(etf).toHaveTextContent('AAA · 큰 회사 여러 개를 담은 펀드')
    expect(etf).toHaveTextContent('여러 종목을 한 바구니에 담아 주식처럼 사고파는 상품이에요')
    expect(within(card('김치 프리미엄')).getByTestId('kimchi')).toBeInTheDocument()
    cleanup()
    state.summary = {
      data: summary({ allocation: [{ asset_type: 'stock', market_value: 88_000, market_value_krw: 123_456_789, weight: 100 }] }),
    }
    state.holdings = { data: [held('AAA', 'stock', 100)] }
    state.kinds = { data: [] }
    const stocks = renderPage('/portfolio?tab=composition')
    expect(titles(stocks.container)).toEqual(['종목 비중', '자산군 비중', '보유 주식 재무 한눈에'])
  })

  it('uses no gain/loss colour or arrow for the mix', () => {
    loaded()
    const { container } = renderPage('/portfolio?tab=composition')
    for (const el of container.querySelectorAll('[class]')) expect(el.getAttribute('class')).not.toMatch(/\btext-(gain|loss)\b/)
    expect(container.textContent).not.toMatch(/[▲▼]/)
  })
})

describe('Portfolio › 흔들림', () => {
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('shows the one-year swing in won with its window and that the past is not the future, without gain/loss marks', () => {
    loaded()
    const { container } = renderPage('/portfolio?tab=swing')
    const swing = card('1년 흔들림')
    expect(swing).toHaveTextContent('1년에 보통 이만큼 오르내렸어요')
    const figure = swing.querySelector('[data-figure="1년 흔들림"]')
    expect(figure?.textContent).toMatch(/^±/)
    expect(swing).toHaveTextContent('지난 1년')
    expect(swing).toHaveTextContent(ANALYSIS_TEXT.pastOnly)
    expect(within(swing).getByTestId('swing-share')).toBeInTheDocument()
    expect(screen.getAllByTestId('stress-card')).toHaveLength(1)
    for (const el of container.querySelectorAll('[class]')) expect(el.getAttribute('class')).not.toMatch(/\btext-(gain|loss)\b/)
    expect(container.textContent).not.toMatch(/[▲▼]/)
  })

  it('says why there is no figure when the window cannot be used', () => {
    loaded()
    state.diagnosis = { data: diagnosis({ usable: false, reason: '겹치는 날이 80일로 120일보다 적습니다' }) }
    renderPage('/portfolio?tab=swing')
    const swing = card('1년 흔들림')
    expect(swing.querySelector('[data-figure]')).toBeNull()
    expect(swing).toHaveTextContent('흔들림을 계산하지 못했어요: 겹치는 날이 80일로 120일보다 적습니다')
  })

  it('says a failed load in plain words, for the swing and for the past crashes', () => {
    loaded()
    state.diagnosis = { error: new Error('Failed to fetch') }
    state.stress = { error: new Error('Internal Server Error') }
    renderPage('/portfolio?tab=swing')
    expect(card('1년 흔들림')).toHaveTextContent('흔들림을 지금 불러오지 못했어요.')
    expect(card('과거 폭락이 지금 내 돈에 오면')).toHaveTextContent('과거 폭락 계산을 지금 불러오지 못했어요.')
    expect(screen.queryByTestId('stress-card')).toBeNull()
    expect(document.body.textContent).not.toMatch(/Failed to fetch|Internal Server Error/)
  })
})

describe('Portfolio › 앞으로', () => {
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('hands the forecast card the exchange rate and links the long-run simulation', () => {
    loaded()
    renderPage('/portfolio?tab=future')
    expect(within(card('앞으로의 예상 자산')).getByTestId('forecast')).toHaveTextContent('1402.5')
    expect(within(card('더 먼 미래')).getByRole('link', { name: /장기 시뮬레이션/ })).toHaveAttribute('href', '/projection')
  })
})
