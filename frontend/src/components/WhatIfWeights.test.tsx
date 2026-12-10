import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession, CoachDiagnosis, WhatIf, WhatIfInput, WhatIfSide } from '../api/client'
import { formatDate } from '../lib/format'
import { SessionProvider } from '../lib/session'
import { WhatIfWeights } from './WhatIfWeights'

// Synthetic values only (public repo): two holdings, no cash on record.
const weight = (symbol: string, pct: number): CoachDiagnosis['weights'][number] => ({
  symbol,
  asset_class: symbol.endsWith('-USD') ? 'crypto' : 'stock',
  currency: 'USD',
  value_krw: pct * 400_000,
  weight_pct: pct,
  invested_weight_pct: pct,
  target_pct: null,
  cap_pct: 20,
})
const weights = [weight('AAA', 70), weight('BBB-USD', 30)]

const side = (over: Partial<WhatIfSide> = {}): WhatIfSide => ({
  annual_vol_pct: 25,
  swing_1sigma_krw: 10_000_000,
  max_drawdown_pct: 18.2,
  drawdown_peak: '2026-02-01',
  drawdown_trough: '2026-04-01',
  peak_at_window_start: false,
  rows: 250,
  start: '2025-10-16',
  end: '2026-10-16',
  coverage_pct: 100,
  excluded: [],
  usable: true,
  reason: null,
  ...over,
})

const answer: WhatIf = {
  as_of: '2026-10-16',
  equity_krw: 40_000_000,
  cash_known: false,
  weights: [
    { symbol: 'AAA', current_pct: 70, what_if_pct: 40 },
    { symbol: 'BBB-USD', current_pct: 30, what_if_pct: 30 },
  ],
  invested_pct: 70,
  cash_pct: 30,
  current_invested_pct: 100,
  current_cash_pct: 0,
  windows: [
    { name: '1y', current: side(), what_if: side({ annual_vol_pct: 17.5, swing_1sigma_krw: 7_000_000, max_drawdown_pct: 12.1, peak_at_window_start: true, drawdown_peak: null }) },
    {
      name: '3y',
      current: side({ annual_vol_pct: 27, swing_1sigma_krw: 10_800_000, max_drawdown_pct: 31.4 }),
      what_if: side({ usable: false, reason: '겹치는 날이 80일로 120일보다 적습니다', annual_vol_pct: 0, swing_1sigma_krw: 0, max_drawdown_pct: 0, drawdown_peak: null, drawdown_trough: null }),
    },
  ],
  caveats: [
    '같은 과거 구간을 두 비중으로 지나 본 흔들림과 가장 깊은 하락만 비교합니다. 수익은 계산하지 않습니다',
    '과거 데이터로 추정한 값이며, 과거는 미래를 보장하지 않습니다.',
    '비중의 합이 100%보다 작으면 나머지는 수익률 0인 현금으로 계산합니다',
  ],
  disclaimer_ko: '투자 조언이 아닙니다. 수수료·세금 미포함.',
}

type Query = { data?: WhatIf; error?: unknown; isPlaceholderData?: boolean }
const refetch = vi.fn()
const state: { asked: (WhatIfInput | undefined)[]; query: Query } = { asked: [], query: {} }

vi.mock('../api/hooks', () => ({
  useWhatIf: (input: WhatIfInput | undefined) => {
    state.asked.push(input)
    // Like the real hook: nothing comes back until "다시 계산" has set the weights.
    return { data: undefined, error: null, isPlaceholderData: false, ...(input ? state.query : {}), refetch }
  },
}))

const renderBlock = (session: AuthSession | null = null, w = weights) =>
  render(
    <SessionProvider value={session}>
      <WhatIfWeights weights={w} />
    </SessionProvider>,
  )

const input = (symbol: string) => screen.getByLabelText(`${symbol} 바꾼 비중 (%)`) as HTMLInputElement
const type = (symbol: string, value: string) => fireEvent.change(input(symbol), { target: { value } })
const recalc = () => screen.getByRole('button', { name: '다시 계산' })
const lastAsked = () => state.asked[state.asked.length - 1]
const windowOf = (name: string) => screen.getByRole('region', { name })
const BANNED = /추천|사세요|파세요|오를|예상 수익/

beforeEach(() => {
  refetch.mockClear()
  state.asked = []
  state.query = { data: answer }
})
afterEach(cleanup)

describe('비중을 바꿔 보면: the form', () => {
  it('starts from today’s weights, says what it compares, and asks nothing', () => {
    renderBlock()
    expect(screen.getByText('비중을 바꿔 보면')).toBeInTheDocument()
    expect(
      screen.getByText('과거 구간을 그 비중으로 다시 지나 본 값이에요. 수익이 아니라 흔들림만 비교합니다. 어떤 비중이 좋은지는 말하지 않아요.'),
    ).toBeInTheDocument()
    expect(input('AAA')).toHaveValue('70')
    expect(input('BBB')).toHaveValue('30')
    // "지금 비중": the one name of a weight that feeds a calculation (ISSUE-104).
    expect(screen.getByText('지금 비중 70.0%')).toBeInTheDocument()
    expect(screen.getByText('합계 100% · 나머지 0%는 현금으로 계산')).toBeInTheDocument()
    expect(screen.getByText('비중을 고친 뒤 다시 계산을 누르면 지금 비중과 나란히 보여 드려요.')).toBeInTheDocument()
    expect(lastAsked()).toBeUndefined()
  })

  it('keeps a running total while typing, without a request per keystroke', () => {
    renderBlock()
    type('AAA', '4')
    type('AAA', '40')
    expect(screen.getByText('합계 70% · 나머지 30%는 현금으로 계산')).toBeInTheDocument()
    type('BBB', '12.5')
    expect(screen.getByText('합계 52.5% · 나머지 47.5%는 현금으로 계산')).toBeInTheDocument()
    expect(state.asked.every((a) => a === undefined)).toBe(true)
  })

  it('sends the typed weights in the holdings’ order when 다시 계산 is pressed; a blank is 0', () => {
    renderBlock()
    type('AAA', '40')
    type('BBB', '')
    fireEvent.click(recalc())
    expect(lastAsked()).toEqual({ symbols: ['AAA', 'BBB-USD'], weights: [40, 0] })
  })

  it('refuses a total above 100, a non-number and an all-zero mix before asking, and says why', () => {
    renderBlock()
    type('AAA', '80')
    const over = screen.getByText('합계 110% · 100%를 넘을 수 없어요')
    // Amber "needs a look", never red: red is a gain in this app.
    expect(over.className).toContain('text-warn')
    expect(over.className).not.toMatch(/danger|gain/)
    expect(recalc()).toBeDisabled()
    type('AAA', '-5')
    expect(screen.getByText('비중은 0 이상의 숫자로 적어 주세요')).toBeInTheDocument()
    expect(recalc()).toBeDisabled()
    type('AAA', '0')
    type('BBB', '0')
    expect(screen.getByText('합계 0% · 비중이 0보다 큰 종목이 하나는 있어야 해요')).toBeInTheDocument()
    expect(recalc()).toBeDisabled()
    fireEvent.submit(recalc().closest('form')!)
    expect(state.asked.every((a) => a === undefined)).toBe(true)
    type('AAA', '50')
    expect(recalc()).toBeEnabled()
  })

  it('starts at today’s total, never above 100 from rounding and with no phantom cash', () => {
    renderBlock(null, [weight('AAA', 33.336), weight('BBB-USD', 33.336), weight('CCC', 33.328)])
    // Cut to two decimals; the 0.02 lost by cutting goes to the largest weight.
    expect(input('AAA')).toHaveValue('33.35')
    expect(input('BBB')).toHaveValue('33.33')
    expect(input('CCC')).toHaveValue('33.32')
    expect(screen.getByText('합계 100% · 나머지 0%는 현금으로 계산')).toBeInTheDocument()
    expect(recalc()).toBeEnabled()
  })

  it('puts today’s weights back on request', () => {
    renderBlock()
    type('AAA', '10')
    fireEvent.click(screen.getByRole('button', { name: '지금 비중으로 되돌리기' }))
    expect(input('AAA')).toHaveValue('70')
  })

  it('stays usable on the read-only demo: it is a read and stores nothing', () => {
    renderBlock({ auth_required: false, authenticated: false, demo_mode: true, guest_room: false })
    expect(recalc()).toBeEnabled()
    fireEvent.click(recalc())
    expect(lastAsked()).toEqual({ symbols: ['AAA', 'BBB-USD'], weights: [70, 30] })
  })
})

describe('비중을 바꿔 보면: the comparison', () => {
  const compute = () => {
    renderBlock()
    type('AAA', '40')
    fireEvent.click(recalc())
  }

  it('shows 지금 and 바꾼 비중 side by side for each window, each figure under its name', () => {
    compute()
    const year = windowOf('지난 1년')
    expect(within(year).getByRole('heading', { name: '지난 1년' })).toBeInTheDocument()
    const cells = Array.from(year.querySelectorAll('dt'), (dt) => [dt.textContent, dt.nextElementSibling?.textContent])
    // "지금 비중" beside "바꾼 비중": one name each (ISSUE-104).
    expect(cells).toEqual([
      ['지금 비중', '±1,000만원연 ±25.0%'],
      ['바꾼 비중', '±700만원연 ±17.5%'],
      ['지금 비중', `−18.2%${formatDate('2026-02-01')} → ${formatDate('2026-04-01')}`],
      ['바꾼 비중', `−12.1%기간 시작부터 ${formatDate('2026-04-01')}까지`],
    ])
    expect(screen.getByText('지금은 투자 100% · 현금 0%, 바꾼 비중은 투자 70% · 현금 30%로 계산했어요.')).toBeInTheDocument()
  })

  it('compares the swing and the deepest fall only: there is no return figure', () => {
    compute()
    for (const name of ['지난 1년', '지난 3년']) {
      const labels = Array.from(windowOf(name).querySelectorAll(':scope > div > p'), (p) => p.textContent)
      expect(labels).toEqual(['1년에 보통 이만큼 오르내렸어요', '가장 깊은 하락'])
    }
    // Every figure is a ± swing or a fall written with a minus: nothing that could read as a gain.
    const values = Array.from(document.querySelectorAll('dd > div:first-child'), (d) => d.textContent ?? '')
    expect(values).toHaveLength(8)
    for (const v of values) expect(v).toMatch(/^(±|−|—)/)
    expect(document.body.textContent).not.toMatch(/벌었|더 벌|수익률 [+−]?\d+(\.\d+)?%/)
  })

  it('gives a dash and the server reason for a mix that could not be run through a window, never a 0', () => {
    compute()
    const three = windowOf('지난 3년')
    const cells = Array.from(three.querySelectorAll('dt'), (dt) => [dt.textContent, dt.nextElementSibling?.textContent])
    expect(cells[0]).toEqual(['지금 비중', '±1,080만원연 ±27.0%'])
    expect(cells[1]).toEqual(['바꾼 비중', '—계산하지 못했어요: 겹치는 날이 80일로 120일보다 적습니다'])
    expect(cells[3]).toEqual(['바꾼 비중', '—계산하지 못했어요: 겹치는 날이 80일로 120일보다 적습니다'])
    expect(three.textContent).not.toMatch(/±0원|−0\.0%/)
  })

  it('prints the server caveats and the disclaimer once each, without the "not advice" sentence', () => {
    compute()
    for (const caveat of answer.caveats) expect(screen.getAllByText(caveat)).toHaveLength(1)
    // "투자 조언이 아닙니다" is the frame footer's (ISSUE-077); the fee note stays.
    expect(screen.getAllByText('수수료·세금 미포함.')).toHaveLength(1)
    expect(document.body.textContent).not.toContain('투자 조언')
  })

  it('says the figures are for the earlier weights once the form is edited, until 다시 계산', () => {
    compute()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    type('AAA', '20')
    expect(screen.getByRole('status')).toHaveTextContent('비중을 고쳤어요. 다시 계산을 누르면 아래 숫자에 반영돼요.')
    expect(windowOf('지난 1년').closest('[aria-busy]')!.className).toContain('opacity-50')
    fireEvent.click(recalc())
    expect(lastAsked()).toEqual({ symbols: ['AAA', 'BBB-USD'], weights: [20, 30] })
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('asks again, not from the cache, when the same weights are recalculated', () => {
    compute()
    fireEvent.click(recalc())
    expect(refetch).toHaveBeenCalledTimes(1)
  })

  it('shows the server message when the request fails', () => {
    state.query = { error: new Error('보유하지 않은 종목은 넣을 수 없습니다: ZZZ') }
    compute()
    expect(screen.getByRole('alert')).toHaveTextContent('보유하지 않은 종목은 넣을 수 없습니다: ZZZ')
    expect(screen.queryByRole('region', { name: '지난 1년' })).not.toBeInTheDocument()
  })

  it('uses no gain/loss colour, no arrow and none of the banned words', () => {
    compute()
    expect(document.body.innerHTML).not.toMatch(/(text|bg)-(gain|loss)/)
    expect(document.body.textContent).not.toMatch(/[▲▼]/)
    expect(document.body.textContent).not.toMatch(BANNED)
  })
})
