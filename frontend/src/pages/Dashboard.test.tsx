import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ContextType } from 'react'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { HistoryPoint, Holding, Summary } from '../api/client'
import { ApiError } from '../api/errors'
import { CurrencyProvider } from '../lib/currency'
import { ERROR_TEXT } from '../lib/errorText'
import { daysAgo, isoDate } from '../lib/format'
import { AMOUNT_HIDDEN_KO, HIDE_AMOUNTS_STORAGE, setHideAmounts } from '../lib/hideAmounts'
import { HOLDINGS_TEXT, IMPORTED_NOTE_STORAGE, IMPORTED_NOTE_TEXT, IMPORTED_STATE_KEY } from '../lib/home'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { GlossaryContext, type TermCard } from '../lib/terms'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { Dashboard } from './Dashboard'

type Q = { data?: unknown; error?: unknown }
const state: Record<'summary' | 'holdings' | 'sparklines' | 'actions' | 'rules' | 'diagnosis' | 'week' | 'benchmark' | 'history', Q> = {
  summary: {},
  holdings: {},
  sparklines: {},
  actions: {},
  rules: {},
  diagnosis: {},
  week: {},
  benchmark: {},
  history: {},
}
/** The starts the hero's value history asked for (undefined = the full history). */
const historyStarts: (string | undefined)[] = []

/** How often the page asked for the held symbols' forecasts, and what that request answers. */
const heldForecasts: { calls: number; result: Q } = { calls: 0, result: {} }
/** The symbols the hero asked the benchmark replay for. */
const benchmarkCalls: string[][] = []
/** `GET /api/coach/presets`' `saved` (D-040): saved unless a test says otherwise. */
const standardState: { value: { saved: boolean | null; defaultLabel: string } } = { value: { saved: true, defaultLabel: '보통' } }

// Only the hooks the short home may use. A hook that is not here (the portfolio forecast, kimchi,
// gurus, held fundamentals, the study hooks) would throw if the page still asked for it. The kinds
// (one request for the holdings' badges) answer nothing here. The value history is on home since
// plan N (its one place in the app).
vi.mock('../api/hooks', () => ({
  usePortfolioHistory: (start?: string) => {
    historyStarts.push(start)
    return state.history
  },
  useHeldForecasts: () => {
    heldForecasts.calls += 1
    return heldForecasts.result
  },
  useSummary: () => state.summary,
  useHoldings: () => state.holdings,
  useSparklines: () => state.sparklines,
  useCorporateActions: () => state.actions,
  useRuleCheck: () => state.rules,
  useCoachDiagnosis: () => state.diagnosis,
  useLearnWeek: () => state.week,
  // The lesson titles name the lesson links of "지금 확인할 것" (ISSUE-098); none here.
  useLessons: () => ({}),
  useAssetKinds: () => ({}),
  useStandardState: () => standardState.value,
  useBenchmark: (symbols: string[]) => {
    benchmarkCalls.push(symbols)
    return state.benchmark
  },
}))

// The chart itself (recharts) has nothing to measure in jsdom: a stand-in that shows how many points it got.
vi.mock('../components/ValueHistoryChart', () => ({
  ValueHistoryChart: ({ points }: { points: HistoryPoint[] }) => <div data-testid="history-chart">{points.length}</div>,
  HistoryEmpty: ({ days }: { days: number }) => <p data-testid="history-empty">{days}</p>,
}))

const point = (date: string): HistoryPoint => ({
  date,
  market_value: 1000,
  market_value_krw: 1_400_000,
  cost_basis: 900,
  cost_basis_krw: 1_260_000,
})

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
  realized_pnl: 0,
  dividends: 0,
  dividends_krw: 0,
  total_pnl: 8_000,
  cost_basis_krw: 110_000_000,
  unrealized_pnl_krw: 13_456_789,
  unrealized_pct_krw: 12.23,
  realized_pnl_krw: 0,
  total_pnl_krw: 13_456_789,
  fx_pnl_krw: 1_000_000,
  usd_krw: 1402.5,
  allocation: [
    { asset_type: 'stock', market_value: 60_000, market_value_krw: 84_000_000, weight: 68 },
    { asset_type: 'crypto', market_value: 28_000, market_value_krw: 39_456_789, weight: 32 },
  ],
  holdings_count: 2,
  ...over,
})

const holding = (over: Partial<Holding>): Holding => ({
  symbol: 'AAA',
  name: 'AAA',
  asset_type: 'stock',
  currency: 'USD',
  quantity: 10,
  avg_cost: 80,
  cost_basis: 800,
  price: 100,
  price_as_of: `${isoDate(new Date())}T03:15:00`,
  prev_close: 99,
  day_change: 1,
  day_change_pct: 1.01,
  day_change_krw: 1400,
  market_value: 1000,
  unrealized_pnl: 200,
  unrealized_pct: 25,
  realized_pnl: 0,
  dividends: 0,
  avg_cost_krw: 112_000,
  cost_basis_krw: 1_120_000,
  price_krw: 140_000,
  market_value_krw: 1_400_000,
  unrealized_pnl_krw: 280_000,
  unrealized_pct_krw: 25,
  realized_pnl_krw: 0,
  weight: 60,
  ...over,
})

/** My cash flows replayed into SPY: two trade dates, the last value is what the hero shows. */
const benchmark = {
  mine: [
    { date: '2026-03-02', market_value: 50_000, market_value_krw: 70_000_000 },
    { date: '2026-11-25', market_value: 88_000, market_value_krw: 123_456_789 },
  ],
  benchmarks: [
    {
      symbol: 'SPY',
      points: [
        { date: '2026-03-02', value: 50_000, value_krw: 70_000_000 },
        { date: '2026-11-25', value: 80_000, value_krw: 112_000_000 },
      ],
    },
  ],
}

const loaded = () => {
  state.summary = { data: summary() }
  state.holdings = { data: [holding({}), holding({ symbol: 'BBB-USD', name: 'Fake Coin', asset_type: 'crypto', weight: 40 })] }
  state.sparklines = { data: [] }
  // One dividend waiting: the attention card has a row to show.
  state.actions = { data: [{ id: 1, status: 'detected' }] }
  state.rules = { data: { checks: [], total_risk_pct_equity: 0 } }
  state.diagnosis = { data: { empty: true } }
  state.week = { data: { items: [] } }
  state.benchmark = { data: benchmark }
  // 20 days of value history.
  state.history = { data: [point(daysAgo(20)), point(daysAgo(1))] }
}

function renderHome(currency: 'KRW' | 'USD' = 'KRW', entry: string | { pathname: string; state: unknown } = '/') {
  localStorage.setItem('asset-manager.currency', currency)
  return render(
    <CurrencyProvider>
      <MemoryRouter initialEntries={[entry]}>
        <Dashboard />
      </MemoryRouter>
    </CurrencyProvider>,
  )
}

const hero = () => screen.getByRole('heading', { level: 1 }).closest('section') as HTMLElement

describe('Dashboard (home)', () => {
  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    heldForecasts.calls = 0
    heldForecasts.result = {}
    benchmarkCalls.length = 0
    historyStarts.length = 0
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('shows a placeholder while the summary loads and the error when it fails', () => {
    const { container } = renderHome()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
    cleanup()
    state.summary = { error: new Error('서버 오류') }
    renderHome()
    expect(screen.getByRole('alert')).toHaveTextContent('서버 오류')
  })

  it('is short: the total with its value history, what to check now and the holdings, and nothing else', () => {
    loaded()
    renderHome()
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['총 자산'])
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['자산 추이', '지금 확인할 것', '보유 종목'])
    // The value history is inside the hero card.
    expect(within(hero()).getByRole('heading', { level: 2, name: '자산 추이' })).toBeInTheDocument()
    for (const gone of ['앞으로의 예상 자산', '자산군 비중', '김치 프리미엄', '유명 투자자와 비교', '손익 구성 자세히']) {
      expect(screen.queryByText(gone)).toBeNull()
    }
    expect(document.querySelector('details')).toBeNull()
  })

  it('charts the value history on the shortest of 1개월 · 3개월 · 1년 · 전체 that covers it', () => {
    loaded()
    renderHome()
    expect(within(hero()).getByTestId('history-chart')).toHaveTextContent('2')
    const ranges = within(hero()).getByRole('radiogroup', { name: '기간' })
    expect(within(ranges).getAllByRole('radio').map((r) => r.textContent)).toEqual(['1개월', '3개월', '1년', '전체'])
    // 20 days of history: the one-month range covers it.
    expect(within(ranges).getByRole('radio', { name: '1개월' })).toBeChecked()
    expect(historyStarts).toContain(undefined)
    expect(historyStarts).toContain(daysAgo(30))
    expect(within(hero()).getByText('시세 × 보유 수량 기준이며, 받은 배당은 포함하지 않아요.')).toBeInTheDocument()
    // Three months of history opens on three months.
    cleanup()
    state.history = { data: [point(daysAgo(80)), point(daysAgo(1))] }
    renderHome()
    expect(within(hero()).getByRole('radio', { name: '3개월' })).toBeChecked()
  })

  it('draws a short history as it is, says why there is no line with one day, and shows a failure', () => {
    loaded()
    // Two days: drawn (short as it is).
    state.history = { data: [point(daysAgo(1)), point(isoDate(new Date()))] }
    renderHome()
    expect(within(hero()).getByTestId('history-chart')).toHaveTextContent('2')
    cleanup()
    // One day (an import answered "모름(오늘)"): nothing to draw a line through.
    state.history = { data: [point(isoDate(new Date()))] }
    renderHome()
    expect(within(hero()).getByTestId('history-empty')).toHaveTextContent('1')
    expect(screen.queryByTestId('history-chart')).toBeNull()
    cleanup()
    state.history = { error: new Error('추이 오류') }
    renderHome()
    expect(within(hero()).getByRole('alert')).toHaveTextContent('추이 오류')
  })

  it('marks each named figure of the hero once, for the screen check', () => {
    loaded()
    renderHome()
    for (const name of ['총 자산', '손익', '투자원금']) {
      expect(document.querySelectorAll(`[data-figure="${name}"]`), name).toHaveLength(1)
    }
  })

  it('puts the total on a card with one P&L line, coloured with an arrow', () => {
    loaded()
    renderHome()
    expect(hero()).toHaveClass('bg-surface')
    expect(within(hero()).getByText('123,456,789원')).toBeInTheDocument()
    expect(within(hero()).getByText('1.23억원')).toBeInTheDocument()
    expect(within(hero()).getByText('$88,000.00 · 원/달러 1402.50')).toBeInTheDocument()
    const pnl = screen.getByTestId('hero-pnl')
    expect(pnl).toHaveTextContent('지금까지')
    // One arrow for the pair: `▲+13,456,789원(+12.23%)`.
    expect(pnl).toHaveTextContent('지금까지▲+13,456,789원(+12.23%)')
    expect(within(pnl).getByText(/\+13,456,789원/)).toHaveClass('text-gain')
    // With nothing realized the rate shares the amount's basis and goes unnamed.
    expect(within(pnl).queryByText('평가 수익률')).toBeNull()
    // The money put in, by name, from the server's won figure (fixed at each buy's rate).
    expect(screen.getByTestId('hero-cost')).toHaveTextContent('투자원금110,000,000원')
    expect(screen.getByTestId('hero-cost').querySelector('[class*="text-gain"], [class*="text-loss"]')).toBeNull()
  })

  it('names the rate "평가 수익률" when realized gains or dividends are in the amount', () => {
    loaded()
    state.summary = { data: summary({ realized_pnl: 500, realized_pnl_krw: 700_000, total_pnl_krw: 14_156_789 }) }
    renderHome()
    const pnl = screen.getByTestId('hero-pnl')
    expect(pnl).toHaveTextContent('▲+14,156,789원')
    expect(within(pnl).getByText('평가 수익률')).toBeInTheDocument()
    expect(pnl.textContent).not.toContain('(')
  })

  it('shows a loss in blue with a down arrow', () => {
    loaded()
    state.summary = { data: summary({ total_pnl_krw: -2_000_000, unrealized_pct_krw: -1.8 }) }
    renderHome()
    const move = within(screen.getByTestId('hero-pnl')).getByText(/−2,000,000원/)
    expect(move).toHaveClass('text-loss')
    expect(move).toHaveTextContent('▼−2,000,000원')
  })

  it('says what the same money in the S&P500 would be now, without a gain colour, and explains the term', () => {
    loaded()
    renderHome()
    expect(benchmarkCalls.at(-1)).toEqual(['SPY'])
    const line = screen.getByTestId('hero-sp500')
    // The term button carries an sr-only ", 뜻 보기" after its visible word.
    expect(line).toHaveTextContent('같은 돈을 S&P500, 뜻 보기에 넣었다면 지금 112,000,000원')
    expect(line.querySelector('[class*="text-gain"], [class*="text-loss"]')).toBeNull()
    expect(line.textContent).not.toMatch(/[▲▼]/)
    const term = within(line).getByRole('button', { name: /S&P500, 뜻 보기/ })
    fireEvent.click(term)
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('leaves the S&P500 line out while it loads, on error, and when every trade is on one day', () => {
    loaded()
    state.benchmark = {}
    renderHome()
    expect(screen.queryByTestId('hero-sp500')).toBeNull()
    cleanup()
    state.benchmark = { error: new Error('비교 오류') }
    renderHome()
    expect(screen.queryByTestId('hero-sp500')).toBeNull()
    expect(screen.queryByText('비교 오류')).toBeNull()
    cleanup()
    state.benchmark = { data: { ...benchmark, mine: [benchmark.mine[1]] } }
    renderHome()
    expect(screen.queryByTestId('hero-sp500')).toBeNull()
  })

  it('offers the photo import as the primary action, adding a trade as the quieter one, and the way to the details', () => {
    loaded()
    renderHome()
    const bring = screen.getByRole('link', { name: '사진으로 가져오기' })
    expect(bring).toHaveAttribute('href', '/import')
    expect(bring).toHaveClass('bg-ink', 'text-surface')
    const add = screen.getByRole('link', { name: '거래 추가' })
    expect(add).toHaveAttribute('href', '/transactions')
    expect(add).toHaveClass('bg-fill', 'text-ink')
    expect(screen.queryByRole('button', { name: /거래 추가|가져오기/ })).toBeNull()
    const detail = screen.getByRole('link', { name: '내 돈 자세히' })
    expect(detail).toHaveAttribute('href', '/portfolio')
    expect(detail).toHaveTextContent('자세히')
  })

  it('switches the hero to dollars', () => {
    loaded()
    renderHome('USD')
    expect(within(hero()).getByText('$88,000.00')).toBeInTheDocument()
    expect(within(hero()).getByText('123,456,789원 · 원/달러 1402.50')).toBeInTheDocument()
    expect(screen.getByTestId('hero-pnl')).toHaveTextContent('▲+$8,000.00(+10.00%)')
    expect(screen.getByTestId('hero-sp500')).toHaveTextContent('$80,000.00')
  })

  it('drops the "지금 확인할 것" heading when no row has anything to say', () => {
    loaded()
    state.actions = { data: [] }
    renderHome()
    expect(screen.queryByText('지금 확인할 것')).toBeNull()
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['자산 추이', '보유 종목'])
  })

  it('lists the holdings with a sort, and says so when the list fails or is empty', () => {
    loaded()
    renderHome()
    expect(screen.getByRole('radiogroup', { name: '정렬' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: '보유 종목' }).querySelectorAll('li')).toHaveLength(2)
    cleanup()
    state.holdings = { error: new Error('목록 오류') }
    renderHome()
    expect(screen.getByRole('alert')).toHaveTextContent('목록 오류')
    expect(screen.queryByRole('radiogroup', { name: '정렬' })).toBeNull()
    cleanup()
    state.holdings = { data: [] }
    renderHome()
    expect(screen.getByText('보유 중인 종목이 없습니다.')).toBeInTheDocument()
  })

  it('quietly asks for the held forecasts so the forecast record keeps being written, and draws nothing from it', () => {
    loaded()
    const quiet = renderHome()
    expect(heldForecasts.calls).toBeGreaterThan(0)
    const html = quiet.container.innerHTML
    cleanup()
    heldForecasts.result = { error: new Error('예측 오류') }
    const failed = renderHome()
    expect(failed.container.innerHTML).toBe(html)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(failed.container.textContent).not.toMatch(/예측 오류|변동 범위|10번 중 8번/)
  })

  it('does not ask for forecasts while the summary loads or when nothing is held', () => {
    renderHome()
    expect(heldForecasts.calls).toBe(0)
    cleanup()
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 120, realized_pnl_krw: 168_000 }) }
    state.holdings = { data: [] }
    renderHome()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('총 자산')
    expect(heldForecasts.calls).toBe(0)
  })

  it('keeps the wording rules: no advice or grading word, forecast, signal or jargon on the home page', () => {
    loaded()
    const { container } = renderHome()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/신호|변동 범위|10번 중 8번/)
    expect(text).not.toMatch(/AM_|봉|%p|실질 종목 수/)
  })

  it('keeps the same card title and the wording rules in every state of the holdings card', () => {
    const states: [string, () => void][] = [
      ['loaded', () => {}],
      ['loading', () => (state.holdings = {})],
      ['failed', () => (state.holdings = { error: new Error('목록 오류') })],
      ['empty', () => (state.holdings = { data: [] })],
    ]
    for (const [name, apply] of states) {
      loaded()
      apply()
      const { container } = renderHome()
      const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
      expect(titles.at(-1), name).toBe(HOLDINGS_TEXT.title)
      expect(titles.at(-1), name).toBe('보유 종목')
      const shown = [container.textContent ?? '', ...Array.from(container.querySelectorAll('[title]'), (el) => el.getAttribute('title') ?? '')]
      for (const text of shown) {
        expect(text, `${name}: ${text}`).not.toMatch(BANNED_WORDS_RE)
        expect(text, `${name}: ${text}`).not.toMatch(GRADE_WORDS_RE)
        expect(text, `${name}: ${text}`).not.toMatch(/신호|변동 범위|10번 중 8번|AM_/)
      }
      cleanup()
    }
  })
})

describe('Dashboard (first run)', () => {
  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    heldForecasts.calls = 0
    heldForecasts.result = {}
    benchmarkCalls.length = 0
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 0, market_value: 0, market_value_krw: 0 }) }
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('replaces the empty dashboard with one step: a photo, or typing it in', () => {
    renderHome()
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['사진 한 장으로 시작해요'])
    expect(screen.queryByText('총 자산')).toBeNull()
    const photo = screen.getByRole('link', { name: '사진 올리기' })
    expect(photo).toHaveAttribute('href', '/import')
    expect(photo).toHaveClass('bg-ink')
    expect(screen.getByRole('link', { name: '직접 입력' })).toHaveAttribute('href', '/import#manual')
    // One primary action; rules and policy are not steps, their defaults already work.
    expect(document.querySelectorAll('a.bg-ink')).toHaveLength(1)
    expect(screen.queryByRole('link', { name: /규칙|정책/ })).toBeNull()
    expect(screen.getByText(/처음엔 보통 수준으로 이미 맞춰져 있어요/)).toBeInTheDocument()
  })

  it('asks for no forecast and no comparison: with no trade there is nothing to record', () => {
    renderHome()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('사진 한 장으로 시작해요')
    expect(heldForecasts.calls).toBe(0)
    expect(benchmarkCalls).toHaveLength(0)
  })

  it('promises nothing about returns, and leaves the not-advice line to the shell footer (once)', () => {
    const { container } = renderHome()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/수익률|수익을|벌 수|[▲▼]|AM_/)
    expect(text).not.toContain('투자 조언')
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"]')).toBeNull()
  })

  it('still shows the dashboard for an account that sold everything (realized P&L left)', () => {
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 120, realized_pnl_krw: 168_000 }) }
    state.holdings = { data: [] }
    renderHome()
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['총 자산'])
    expect(screen.queryByText('사진 한 장으로 시작해요')).toBeNull()
  })
})

describe('Dashboard: before a standard was chosen, and when the provider is down (ISSUE-081, ISSUE-084)', () => {
  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    standardState.value = { saved: false, defaultLabel: '보통' }
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
    standardState.value = { saved: true, defaultLabel: '보통' }
  })

  it('claims no rule or policy as the reader\'s own on home, attention rows included', () => {
    loaded()
    state.rules = {
      data: {
        checks: [{ symbol: 'AAA', weight_pct: 60, status: 'cut', label_ko: '손절선 아래', below_stop: true, stop_basis: 'avg_cost', triggers: [{ code: 'cut_loss' }] }],
        total_risk_pct_equity: 1,
      },
    }
    state.diagnosis = { data: { empty: false, policy_set: false, violations: [{ code: 'position_over_cap', label_ko: '한 종목 최대 비중 넘음', symbol: 'AAA', detail: 'AAA 60%' }] } }
    renderHome()
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
  })

  it('never sends the reader to search for a ticker when the price provider is down', () => {
    state.summary = { error: new ApiError(502, 'KRW=X 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요') }
    renderHome()
    expect(screen.getByRole('alert')).toHaveTextContent(ERROR_TEXT.upstream)
    cleanup()
    // An older server still answering 404 "Unknown symbol" for the exchange rate: not a ticker the reader typed.
    state.summary = { error: new ApiError(404, "Unknown symbol 'KRW=X'") }
    renderHome()
    expect(screen.getByRole('alert')).not.toHaveTextContent('티커')
  })
})

describe('Dashboard: the note after an import (plan N, "/welcome" folded into home)', () => {
  const fromImport = { pathname: '/', state: { [IMPORTED_STATE_KEY]: true } }

  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    loaded()
  })
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('shows above the hero only when the import sent the reader here', () => {
    renderHome('KRW', fromImport)
    const note = screen.getByTestId('imported-note')
    expect(note).toHaveTextContent(IMPORTED_NOTE_TEXT.text)
    // Above the total card.
    expect(note.compareDocumentPosition(hero()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    cleanup()
    renderHome()
    expect(screen.queryByTestId('imported-note')).toBeNull()
  })

  it('stays closed once closed, even after the next import', () => {
    renderHome('KRW', fromImport)
    fireEvent.click(screen.getByRole('button', { name: IMPORTED_NOTE_TEXT.closeLabel }))
    expect(screen.queryByTestId('imported-note')).toBeNull()
    expect(localStorage.getItem(IMPORTED_NOTE_STORAGE)).toBe('1')
    cleanup()
    // `renderHome` keeps the stored flag (only the currency is set).
    renderHome('KRW', fromImport)
    expect(screen.queryByTestId('imported-note')).toBeNull()
  })

  it('still shows, and closes for this visit, when the device storage refuses', () => {
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    try {
      render(
        <MemoryRouter initialEntries={[fromImport]}>
          <CurrencyProvider>
            <Dashboard />
          </CurrencyProvider>
        </MemoryRouter>,
      )
      fireEvent.click(screen.getByRole('button', { name: IMPORTED_NOTE_TEXT.closeLabel }))
      expect(screen.queryByTestId('imported-note')).toBeNull()
    } finally {
      get.mockRestore()
      set.mockRestore()
    }
  })
})

describe('Dashboard: the hero words open their own cards (ISSUE-100)', () => {
  afterEach(cleanup)

  it('opens "지금까지 손익" from 지금까지 and "투자원금" from 투자원금', () => {
    loaded()
    // Synthetic copies of the server cards (`app/learn/glossary.py`).
    const card = (id: string, name: string): TermCard => ({ id, name, short: '서버가 준 한 줄 뜻이에요.', exampleKind: null })
    const cards = new Map([
      ['total-pnl', card('total-pnl', '지금까지 손익')],
      ['principal', card('principal', '투자원금')],
    ])
    localStorage.setItem('asset-manager.currency', 'KRW')
    render(
      <GlossaryContext.Provider value={{ cards }}>
        <CurrencyProvider>
          <MemoryRouter>
            <Dashboard />
          </MemoryRouter>
        </CurrencyProvider>
      </GlossaryContext.Provider>,
    )
    fireEvent.click(within(screen.getByTestId('hero-pnl')).getByRole('button', { name: /지금까지/ }))
    expect(screen.getByRole('dialog', { name: '지금까지 손익' })).toBeInTheDocument()
    cleanup()
    render(
      <GlossaryContext.Provider value={{ cards }}>
        <CurrencyProvider>
          <MemoryRouter>
            <Dashboard />
          </MemoryRouter>
        </CurrencyProvider>
      </GlossaryContext.Provider>,
    )
    fireEvent.click(within(screen.getByTestId('hero-cost')).getByRole('button', { name: /투자원금/ }))
    expect(screen.getByRole('dialog', { name: '투자원금' })).toBeInTheDocument()
  })
})

describe('Dashboard: 금액 숨기기 (user request 2026-12-10)', () => {
  const HIDE = { name: '금액 숨기기' }
  const SHOW = { name: '금액 보기' }
  /** The text left in a figure's place; what is seen there are drawn dots. */
  const masked = () => AMOUNT_HIDDEN_KO
  /** Every way a figure of the hero is written, in both currencies, and as a raw number. */
  const FIGURES = /123,456,789|123456789|1\.23억|88,000|88000|13,456,789|13456789|14,156,789|8,000\.00|12\.23|10\.00|110,000,000|110000000|112,000,000|112000000/

  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    loaded()
  })
  afterEach(() => {
    cleanup()
    act(() => setHideAmounts(false))
    localStorage.clear()
  })

  it('takes every amount of the card out of the page, names kept, and brings them back', () => {
    renderHome()
    const before = hero().innerHTML
    expect(before).toMatch(FIGURES)
    fireEvent.click(screen.getByRole('button', HIDE))
    const html = hero().outerHTML
    expect(html).not.toMatch(FIGURES)
    // No colour, arrow or sign is left to tell a loss by.
    expect(html).not.toMatch(/text-(gain|loss)|[▲▼]|[+−]/)
    expect(hero().querySelector('[data-figure="총 자산"]')).toHaveTextContent(masked())
    expect(screen.getByTestId('hero-pnl')).toHaveTextContent(new RegExp(`^지금까지.*${masked()}$`))
    expect(screen.getByTestId('hero-cost')).toHaveTextContent(`투자원금${masked()}`)
    expect(screen.getByTestId('hero-sp500')).toHaveTextContent(`에 넣었다면 지금 ${masked()}`)
    // Seen as six drawn dots each, muted, kept from assistive tech, which hears the words instead.
    const masks = within(hero()).getAllByTestId('hidden-amount')
    expect(masks).toHaveLength(5)
    for (const mask of masks) {
      const dots = mask.querySelector('svg')
      expect(dots).toHaveAttribute('aria-hidden', 'true')
      expect(dots).toHaveClass('text-muted/70')
      expect(dots?.querySelectorAll('circle')).toHaveLength(6)
    }
    // The exchange rate is not my money, and the chart keeps its lines.
    expect(hero()).toHaveTextContent('원/달러 1402.50')
    expect(within(hero()).getByTestId('history-chart')).toBeInTheDocument()
    for (const name of ['총 자산', '손익', '투자원금']) expect(document.querySelectorAll(`[data-figure="${name}"]`), name).toHaveLength(1)
    const back = screen.getByRole('button', SHOW)
    // The name says what pressing does; "금액 보기, 눌림" would say the opposite.
    expect(back).not.toHaveAttribute('aria-pressed')
    fireEvent.click(back)
    expect(hero().innerHTML).toBe(before)
  })

  it('masks with one fixed length, whatever the amount, in dollars and for a loss with realized gains too', () => {
    setHideAmounts(true)
    renderHome('USD')
    expect(hero().outerHTML).not.toMatch(FIGURES)
    cleanup()
    // A small loss and a very large total leave the same card, but for the named rate's line.
    const texts = [
      summary({ market_value_krw: 5_000, market_value: 4, total_pnl_krw: -3, cost_basis_krw: 5_003 }),
      summary({ market_value_krw: 98_765_432_109, total_pnl_krw: 87_654_321_000 }),
    ].map((s) => {
      state.summary = { data: s }
      renderHome()
      const html = hero().outerHTML
      cleanup()
      return html
    })
    expect(texts[0].replace(/:r\w+:|«\w+»|_r_\w+_/g, '')).toBe(texts[1].replace(/:r\w+:|«\w+»|_r_\w+_/g, ''))
    state.summary = { data: summary({ realized_pnl: 500, realized_pnl_krw: 700_000, total_pnl_krw: -2_000_000, unrealized_pct_krw: -1.8 }) }
    renderHome()
    expect(screen.getByTestId('hero-pnl').outerHTML).not.toMatch(/2,000,000|1\.80|text-(gain|loss)|[▲▼]/)
    expect(screen.getByTestId('hero-pnl')).toHaveTextContent(`평가 수익률 ${masked()}`)
  })

  it('remembers the choice and draws it hidden from the first render', () => {
    renderHome()
    expect(screen.getByRole('button', HIDE)).not.toHaveAttribute('aria-pressed')
    fireEvent.click(screen.getByRole('button', HIDE))
    expect(localStorage.getItem(HIDE_AMOUNTS_STORAGE)).toBe('1')
    cleanup()
    // Rendered to a string: the very first output, with no effect run after it.
    const first = renderToString(
      <CurrencyProvider>
        <MemoryRouter>
          <Dashboard />
        </MemoryRouter>
      </CurrencyProvider>,
    )
    expect(first.slice(0, first.indexOf(HOLDINGS_TEXT.title))).not.toMatch(FIGURES)
    renderHome()
    expect(screen.getByRole('button', SHOW)).toBeInTheDocument()
  })

  it('follows another tab that changes it', () => {
    renderHome()
    localStorage.setItem(HIDE_AMOUNTS_STORAGE, '1')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: HIDE_AMOUNTS_STORAGE, newValue: '1' }))
    })
    expect(hero().outerHTML).not.toMatch(FIGURES)
  })

  it('still hides and shows for this visit when the device storage refuses', () => {
    const refuse = () => {
      throw new Error('blocked')
    }
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
    const draw = () =>
      render(
        <CurrencyProvider>
          <MemoryRouter>
            <Dashboard />
          </MemoryRouter>
        </CurrencyProvider>,
      )
    try {
      draw()
      fireEvent.click(screen.getByRole('button', HIDE))
      expect(hero().outerHTML).not.toMatch(FIGURES)
      cleanup()
      draw()
      fireEvent.click(screen.getByRole('button', SHOW))
      expect(hero().outerHTML).toMatch(FIGURES)
    } finally {
      get.mockRestore()
      set.mockRestore()
    }
  })

  it('shows no "내 돈으로 보면" example of this card while hidden, not even one fetched before', async () => {
    const card = (id: string, name: string): TermCard => ({ id, name, short: '서버가 준 한 줄 뜻이에요.', exampleKind: 'sp500' })
    const cards = new Map([card('total-pnl', '지금까지 손익'), card('principal', '투자원금'), card('sp500', 'S&P500')].map((c) => [c.id, c]))
    const loadMine = vi.fn((id: string) =>
      Promise.resolve({ term_id: id, example_kind: 'sp500', available: true, lines_ko: ['내 투자는 지금 123,456,789원이에요.'], caveat_ko: null, reason_ko: null }),
    )
    render(
      <GlossaryContext.Provider value={{ cards, loadMine } as ContextType<typeof GlossaryContext>}>
        <CurrencyProvider>
          <MemoryRouter>
            <Dashboard />
          </MemoryRouter>
        </CurrencyProvider>
      </GlossaryContext.Provider>,
    )
    const words = [/^지금까지/, /^투자원금/, /^S&P500/]
    fireEvent.click(within(hero()).getByRole('button', { name: words[0] }))
    await act(async () => {})
    expect(screen.getByTestId('term-mine')).toHaveTextContent('123,456,789원')
    // Hidden while that card is open: the example goes at once.
    fireEvent.click(screen.getByRole('button', HIDE))
    expect(hero().outerHTML).not.toMatch(FIGURES)
    expect(screen.queryByTestId('term-mine')).toBeNull()
    fireEvent.click(within(hero()).getByRole('button', { name: words[0] }))
    loadMine.mockClear()
    for (const name of words) {
      fireEvent.click(within(hero()).getByRole('button', { name }))
      await act(async () => {})
      expect(screen.getByRole('dialog')).toHaveTextContent('서버가 준 한 줄 뜻이에요.')
      expect(screen.queryByTestId('term-mine')).toBeNull()
      fireEvent.keyDown(document, { key: 'Escape' })
    }
    expect(loadMine).not.toHaveBeenCalled()
  })

  it('is a button 44px high around a small labelled pill, reached by the keyboard', () => {
    renderHome()
    const button = screen.getByRole('button', HIDE)
    expect(button.tagName).toBe('BUTTON')
    expect(button).toHaveClass('h-11')
    const pill = button.firstElementChild
    expect(pill).toHaveClass('h-7', 'bg-fill', 'text-accent', 'text-[13px]', 'group-focus-visible:outline-2')
    expect(button.outerHTML).not.toMatch(/gain|loss|warn/)
    button.focus()
    expect(button).toHaveFocus()
    // The label says what pressing does, and the spoken name contains it in both states. The
    // logo's glasses keep their size: two lenses with a pupil each, then two lenses, eyes closed.
    const glasses = (of: HTMLElement) => of.querySelector('svg[aria-hidden="true"]')
    expect(button).toHaveTextContent(/^숨기기$/)
    expect(glasses(button)?.querySelectorAll('circle')).toHaveLength(4)
    const size = glasses(button)?.getAttribute('class')
    fireEvent.click(button)
    const back = screen.getByRole('button', SHOW)
    expect(back).toHaveTextContent(/^보기$/)
    expect(glasses(back)?.querySelectorAll('circle')).toHaveLength(2)
    expect(glasses(back)?.getAttribute('class')).toBe(size)
    // Not inside the title: the page is still called "총 자산".
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/^총 자산$/)
  })

  it('has no button while loading, on an error, or with no trade yet', () => {
    const none = () => {
      renderHome()
      expect(screen.queryByRole('button', { name: /금액/ })).toBeNull()
      cleanup()
    }
    state.summary = {}
    none()
    state.summary = { error: new Error('서버 오류') }
    none()
    state.summary = { data: summary({ holdings_count: 0, realized_pnl: 0 }) }
    none()
  })

  it('leaves the holdings list as it is (its amounts are not part of this)', () => {
    renderHome()
    const list = () => screen.getByRole('list', { name: '보유 종목' }).innerHTML
    const before = list()
    fireEvent.click(screen.getByRole('button', HIDE))
    expect(list()).toBe(before)
  })
})
