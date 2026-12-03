import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { CoachStress, StressHolding, StressScenario } from '../api/client'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { GlossaryContext, type TermCard } from '../lib/terms'
import { StressCard } from './StressCard'

// Synthetic tickers and amounts only (public repo); the texts are copies of the server's.
const holding = (symbol: string, over: Partial<StressHolding> = {}): StressHolding => ({
  symbol,
  name_ko: null,
  kind: 'stock',
  value_now_krw: 5_000_000,
  path: 'own',
  path_label_ko: '실제로 겪은 값',
  source: symbol,
  source_name_ko: null,
  multiple: null,
  missing_reason: null,
  missing_label_ko: null,
  fx_applied: true,
  ratio: 0.6,
  value_trough_krw: 3_000_000,
  drop_krw: 2_000_000,
  drop_pct: 40,
  ...over,
})

const scenario = (id: string, name: string, over: Partial<StressScenario> = {}): StressScenario => ({
  id,
  name_ko: name,
  start: '2007-10-09',
  end: '2009-03-09',
  reference: '^GSPC',
  reference_name_ko: 'S&P500(미국 큰 회사 500곳)',
  fx_mode: 'path',
  fx_ratio: 1.5,
  value_now_krw: 10_000_000,
  value_trough_krw: 7_500_000,
  drop_krw: 2_500_000,
  drop_pct: 25,
  excluded_value_krw: 0,
  coverage_pct: 100,
  biggest_drop: 'AAA',
  holdings: [
    holding('AAA'),
    holding('BBB', {
      path: 'proxy',
      path_label_ko: '비슷한 지수로 대신 계산',
      source: '^GSPC',
      source_name_ko: 'S&P500(미국 큰 회사 500곳)',
      drop_krw: 500_000,
    }),
  ],
  excluded: [],
  recovery: {
    status: 'recovered',
    label_ko: '이전 고점을 되찾음',
    reference: '^GSPC',
    peak_close: 1565,
    trough_close: 676,
    recovery_date: '2013-03-28',
    days_from_peak: 1997,
    days_from_trough: 1480,
    data_end: '2026-10-16',
  },
  status: 'over',
  caveats: [{ code: 'proxy', text_ko: '그때 시세가 없는 종목은 비슷한 지수의 움직임으로 대신했어요.' }],
  ...over,
})

const stress = (over: Partial<CoachStress> = {}): CoachStress => ({
  as_of: '2026-10-16',
  title_ko: '과거 폭락이 지금 내 돈에 오면',
  intro_ko: '언제 올지는 아무도 몰라요. 왔을 때 견딜 수 있는지를 미리 보는 거예요.',
  past_ko: '과거는 미래를 보장하지 않아요.',
  not_forecast_ko: '앞으로 일어날 일을 맞히는 계산이 아니에요.',
  cash_excluded_ko: '현금은 빼고 지금 가진 종목만 계산했어요.',
  labels: { path_ko: {}, missing_ko: {}, recovery_ko: {}, series_ko: {}, caveats_ko: {} },
  tolerance_pct: 20,
  policy_set: false,
  saved: false,
  fx_first: '2003-12-01',
  empty: false,
  empty_ko: null,
  total_value_krw: 13_000_000,
  stale: false,
  missing_series: [],
  error_ko: null,
  unmapped: [],
  scenarios: [
    scenario('dotcom', '닷컴 거품 붕괴', {
      start: '2000-03-24',
      end: '2002-10-09',
      fx_mode: 'fixed',
      coverage_pct: 60,
      status: 'unknown',
      excluded_value_krw: 3_000_000,
      excluded: [
        holding('CCC-USD', {
          kind: 'coin',
          path: 'missing',
          path_label_ko: '합계에서 뺌',
          source: null,
          missing_reason: 'not_existed',
          missing_label_ko: '그때는 없던 자산',
          ratio: null,
          value_trough_krw: null,
          drop_krw: null,
          drop_pct: null,
        }),
        holding('DDD', {
          path: 'missing',
          path_label_ko: '합계에서 뺌',
          source: null,
          missing_reason: 'no_proxy',
          missing_label_ko: '대리 지표를 정하지 못한 자산',
          ratio: null,
          value_trough_krw: null,
          drop_krw: null,
          drop_pct: null,
        }),
      ],
      caveats: [
        { code: 'not_existed', text_ko: '그때는 없던 자산은 합계에서 뺐어요.' },
        { code: 'low_coverage', text_ko: '뺀 돈이 많아서 내 기준과 비교하지 않았어요.' },
      ],
    }),
    scenario('gfc', '금융위기'),
    scenario('covid', '코로나', {
      start: '2020-02-19',
      end: '2020-03-23',
      status: 'near',
      drop_pct: 19,
      drop_krw: 1_900_000,
      value_trough_krw: 8_100_000,
      recovery: { ...scenario('x', 'x').recovery, days_from_peak: 25, recovery_date: '2020-03-15' },
    }),
    scenario('rates2022', '금리 인상', {
      status: 'inside',
      drop_pct: -5,
      drop_krw: -500_000,
      value_trough_krw: 10_500_000,
      biggest_drop: null,
      recovery: { ...scenario('x', 'x').recovery, status: 'not_yet', label_ko: '아직 회복 안 됨', days_from_peak: null, recovery_date: null },
    }),
    scenario('crypto2018', '코인 겨울', { reference: 'BTC-USD', reference_name_ko: '비트코인(달러 가격)' }),
  ],
  ...over,
})

const state: { q: { data?: CoachStress; error?: unknown; isPending?: boolean } } = { q: {} }
vi.mock('../api/hooks', () => ({ useCoachStress: () => state.q }))

const row = (id: string) => document.querySelector(`[data-scenario="${id}"]`) as HTMLElement

describe('StressCard', () => {
  beforeEach(() => {
    state.q = { data: stress() }
  })
  afterEach(() => cleanup())

  it('draws nothing on an error or with nothing held', () => {
    for (const q of [{}, { error: new Error('x') }, { data: stress({ empty: true, scenarios: [] }) }]) {
      state.q = q
      const { container } = render(<StressCard />, { wrapper: MemoryRouter })
      expect(container).toBeEmptyDOMElement()
      cleanup()
    }
  })

  it('holds its place with a placeholder while the first answer is on its way', () => {
    state.q = { isPending: true }
    const { container } = render(<StressCard />, { wrapper: MemoryRouter })
    expect(screen.getByRole('heading', { name: '과거 폭락이 지금 내 돈에 오면' })).toBeInTheDocument()
    expect(container.querySelector('[aria-busy="true"] .animate-pulse')).not.toBeNull()
    expect(container.querySelector('[data-scenario]')).toBeNull()
  })

  it('shows the server title and intro, the tolerance, and five even rows', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(screen.getByRole('heading', { level: 2, name: '과거 폭락이 지금 내 돈에 오면' })).toBeInTheDocument()
    expect(screen.getByText('언제 올지는 아무도 몰라요. 왔을 때 견딜 수 있는지를 미리 보는 거예요.')).toBeInTheDocument()
    expect(screen.getByTestId('stress-tolerance')).toHaveTextContent('견딜 수 있는 하락 20% · 기본 기준(보통)')
    // Rows of one shape share a group: four fully counted, one partly counted (dotcom).
    expect(document.querySelectorAll('[data-even-height="stress-rows"]')).toHaveLength(4)
    expect(document.querySelectorAll('[data-even-height="stress-rows-partial"]')).toHaveLength(1)
    const gfc = row('gfc')
    expect(gfc).toHaveTextContent('금융위기')
    expect(gfc).toHaveTextContent('2007년 10월 ~ 2009년 3월')
    expect(gfc).toHaveTextContent('바닥에서 내 돈7,500,000원')
    expect(gfc).toHaveTextContent('줄어드는 돈−2,500,000원 (25%)')
    expect(gfc).toHaveTextContent('S&P500이 회복하기까지약 5년 6개월')
  })

  it('says "내 기준" once a standard was chosen', () => {
    state.q = { data: stress({ saved: true, policy_set: true, tolerance_pct: 12.5 }) }
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(screen.getByTestId('stress-tolerance')).toHaveTextContent('견딜 수 있는 하락 12.5% · 내 기준')
  })

  it('puts each row in the one status vocabulary', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    const chip = (id: string) => row(id).querySelector('[data-status]') as HTMLElement
    expect(chip('gfc')).toHaveTextContent('기준 넘음')
    expect(chip('covid')).toHaveTextContent('기준 가까움')
    expect(chip('rates2022')).toHaveTextContent('기준 안')
    expect(chip('dotcom')).toHaveTextContent('확인 못 함')
  })

  it('writes short recoveries in days, unrecovered ones in the server words, and a rise with a plus', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(row('covid')).toHaveTextContent('S&P500이 회복하기까지25일')
    expect(row('rates2022')).toHaveTextContent('S&P500이 회복하기까지아직 회복 안 됨')
    expect(row('rates2022')).toHaveTextContent('줄어드는 돈+500,000원')
  })

  it('folds the biggest drop, the paths, the left-out assets and the caveats into each row', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    const gfc = within(row('gfc'))
    expect(gfc.getByText('자세히')).toBeInTheDocument()
    expect(row('gfc')).toHaveTextContent('가장 크게 줄어드는 종목: AAA −2,000,000원')
    expect(gfc.getByText('AAA · 실제로 겪은 값')).toBeInTheDocument()
    // No brackets inside brackets: the series name follows a colon.
    expect(gfc.getByText('BBB · 비슷한 지수로 대신 계산: S&P500(미국 큰 회사 500곳)')).toBeInTheDocument()
    expect(row('gfc')).toHaveTextContent('2007년 10월의 고점을 2013년 3월에 다시 넘었어요.')
    const dot = within(row('dotcom'))
    expect(dot.getByText('CCC · 그때는 없던 자산')).toBeInTheDocument()
    expect(dot.getByText('DDD · 대리 지표를 정하지 못한 자산')).toBeInTheDocument()
    expect(row('dotcom')).toHaveTextContent('합계에서 뺀 돈: 3,000,000원')
    expect(dot.getByText('뺀 돈이 많아서 내 기준과 비교하지 않았어요.')).toBeInTheDocument()
  })

  it('says in one plain line when a past series could not be fetched', () => {
    state.q = {
      data: stress({
        stale: true,
        missing_series: [{ key: '^NDX', name_ko: null }],
        error_ko: '일부 과거 시세를 지금 가져오지 못했어요. 그 시세가 필요한 종목은 합계에서 뺐어요.',
      }),
    }
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(screen.getByTestId('stress-stale')).toHaveTextContent('일부 과거 시세를 지금 가져오지 못했어요.')
    expect(screen.getByTestId('stress-stale').textContent).not.toMatch(/\^NDX|Error/)
  })

  it('ends with the past-is-not-future and cash notes', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(document.body).toHaveTextContent('과거는 미래를 보장하지 않아요.')
    expect(document.body).toHaveTextContent('현금은 빼고 지금 가진 종목만 계산했어요.')
  })

  it('uses no gain/loss colour, no arrows and none of the banned words', () => {
    const { container } = render(<StressCard />, { wrapper: MemoryRouter })
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/[▲▼]|AM_|사고 나|사고 난/)
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="danger"]')).toBeNull()
  })

  it('says on a partly counted row how much was counted and why the rest was left out', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    const dot = row('dotcom')
    const partial = within(dot).getByTestId('stress-partial')
    expect(partial).toHaveTextContent('내 돈 중 60%(1,000만원)만 계산했어요')
    expect(partial).toHaveTextContent('나머지는 뺐어요: 그때는 없던 자산 · 대리 지표를 정하지 못한 자산')
    // Its trough is not all my money, and its name says so.
    expect(dot).toHaveTextContent('계산한 돈의 바닥7,500,000원')
    expect(dot).not.toHaveTextContent('바닥에서 내 돈')
    // A fully counted row has neither.
    expect(within(row('gfc')).queryByTestId('stress-partial')).toBeNull()
    expect(row('gfc')).not.toHaveTextContent('계산한 돈의 바닥')
  })

  it('names the series whose recovery is counted: Bitcoin for the coin winter', () => {
    render(<StressCard />, { wrapper: MemoryRouter })
    expect(row('crypto2018')).toHaveTextContent('비트코인이 회복하기까지약 5년 6개월')
    expect(row('crypto2018')).not.toHaveTextContent('지수가 회복하기까지')
  })

  it('opens the meaning of the recovery line from its name, and links to the lesson on past crashes', () => {
    // The card is the server's (39 glossary terms); a synthetic copy stands in here.
    const card: TermCard = { id: 'recovery-period', name: '회복 기간', short: '서버가 준 한 줄 뜻이에요.', exampleKind: null }
    render(
      <GlossaryContext.Provider value={{ cards: new Map([['recovery-period', card]]) }}>
        <StressCard />
      </GlossaryContext.Provider>,
      { wrapper: MemoryRouter },
    )
    expect(within(row('gfc')).getByRole('button', { name: /S&P500이 회복하기까지/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '과거 폭락을 더 알아보기 ›' })).toHaveAttribute('href', '/learn/past-booms-and-busts')
  })

  it('names an ETF by its Korean name without the issuer, not by its ticker alone', () => {
    const etf = holding('EEE', {
      name_ko: '가짜 미국 대형주 500 (운용사 E)',
      kind: 'index_etf',
      path: 'proxy',
      path_label_ko: '비슷한 지수로 대신 계산',
      source: '^GSPC',
      source_name_ko: 'S&P500(미국 큰 회사 500곳)',
    })
    state.q = { data: stress({ scenarios: [scenario('gfc', '금융위기', { holdings: [etf], biggest_drop: 'EEE' })] }) }
    render(<StressCard />, { wrapper: MemoryRouter })
    const gfc = within(row('gfc'))
    expect(gfc.getByText('EEE 가짜 미국 대형주 500 · 비슷한 지수로 대신 계산: S&P500(미국 큰 회사 500곳)')).toBeInTheDocument()
    expect(row('gfc')).toHaveTextContent('가장 크게 줄어드는 종목: EEE 가짜 미국 대형주 500 −2,000,000원')
    expect(row('gfc').textContent).not.toMatch(/\([^)]*\(/)
  })
})
