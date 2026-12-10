import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { CoachReview } from '../api/client'
import { ApiError } from '../api/errors'
import { CurrencyProvider } from '../lib/currency'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { Review } from './Review'

// Synthetic values only (public repo).
const review: CoachReview = {
  empty: false,
  month: '2026-10',
  start: '2026-09-30',
  end: '2026-10-16',
  start_point: '2026-09-30',
  end_point: '2026-10-16',
  start_value_krw: 38_000_000,
  end_value_krw: 40_000_000,
  change_krw: 2_000_000,
  contributions_krw: 1_000_000,
  market_pnl_krw: 1_000_000,
  realized_pnl_krw: -200_000,
  dividends_krw: 0,
  benchmarks: [
    { symbol: 'SPY', name_ko: 'S&P 500 ETF', start_value_krw: 38_000_000, end_value_krw: 39_500_000, change_krw: 1_500_000, excess_krw: 500_000 },
    { symbol: 'BTC-USD', name_ko: '비트코인', start_value_krw: 38_000_000, end_value_krw: 41_000_000, change_krw: 3_000_000, excess_krw: -1_000_000 },
  ],
  trades: { buys: 2, sells: 1 },
  flagged_trades: [],
  flags_counted: true,
  suspicious_trades: 0,
  violations_now: 1,
  months_available: ['2026-10', '2026-09'],
  caveats: ['비교 대상은 같은 날 같은 돈을 넣었을 때의 값이며, 배당은 양쪽 모두 빠져 있습니다.'],
}

const state: { review: { data?: CoachReview; error?: unknown; isFetching?: boolean }; month?: string } = { review: {} }

vi.mock('../api/hooks', () => ({
  useCoachReview: (month?: string) => {
    state.month = month
    return state.review
  },
}))

const renderPage = () =>
  render(
    <CurrencyProvider>
      <MemoryRouter>
        <Review />
      </MemoryRouter>
    </CurrencyProvider>,
  )

/** The rendered element has no gain/loss class and no arrow next to it. */
function expectUncoloured(el: HTMLElement) {
  expect(el.className).not.toMatch(/text-(gain|loss)/)
  expect(el.textContent).not.toMatch(/[▲▼]/)
}

describe('이번 달 돌아보기', () => {
  beforeEach(() => {
    state.review = { data: review }
    state.month = undefined
  })
  afterEach(() => cleanup())

  it('is a page of its own with a month picker, and colours only the realized figures', () => {
    renderPage()
    expect(screen.getByRole('heading', { level: 1, name: '이번 달 돌아보기' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: '2026년 10월' })).toBeInTheDocument()
    // The headline count says which checks it comes from (weights and exposure only).
    expect(screen.getByText(/지금 비중·자산군 위반 1건/)).toBeInTheDocument()
    expect(screen.getByText('= 넣은 돈 (매수 − 매도)')).toBeInTheDocument()
    const market = screen.getByText('+1,000,000원') // market P&L, red with ▲ beside it
    expect(market.className).toContain('text-gain')
    expect(market.textContent).toMatch(/▲/)
    expect(screen.getByText('−200,000원')).toBeInTheDocument()
    expect(screen.getByText('S&P 500 ETF 대비')).toBeInTheDocument()
    expect(screen.getByText('습관 점검에 걸린 거래 0건')).toBeInTheDocument()
    expect(screen.getByText('이 달에는 없어요.')).toBeInTheDocument()
    const picker = screen.getByRole('combobox', { name: '달 선택' })
    expect(picker).toHaveValue('2026-10')
    fireEvent.change(picker, { target: { value: '2026-09' } })
    expect(state.month).toBe('2026-09')
    // "Not advice" is the frame footer's (ISSUE-077); the page keeps its fee note.
    expect(screen.getByText('금액은 수수료·세금을 빼고 계산했어요.')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('투자 조언')
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
  })

  it('drops the gain/loss colour from the deposit split while a mis-priced trade is inside the month', () => {
    const caveat = '넣은 돈·시장 손익에 단가 확인이 필요한 거래 1건이 들어 있어 값이 왜곡될 수 있습니다.'
    state.review = { data: { ...review, suspicious_trades: 1, caveats: [caveat, ...review.caveats] } }
    renderPage()
    expect(screen.getByText(caveat)).toBeInTheDocument()
    // Market result and the benchmark excess: sign only. Realized P&L is ledger fact and stays coloured.
    expectUncoloured(screen.getByText('+1,000,000원'))
    expectUncoloured(screen.getByText('+500,000원'))
    expectUncoloured(screen.getByText('−1,000,000원'))
    expect(screen.getByText('−200,000원').className).toContain('text-loss')
  })

  it('says the habit flags were not counted for a month before the one-year window', () => {
    const caveat = '습관 점검은 최근 1년 거래만 보므로 이 달의 플래그는 세지 않았습니다.'
    state.review = { data: { ...review, month: '2025-06', flags_counted: false, caveats: [caveat, ...review.caveats] } }
    renderPage()
    expect(screen.getByText('습관 점검에 걸린 거래 집계 안 함')).toBeInTheDocument()
    expect(screen.queryByText(/습관 점검에 걸린 거래 0건/)).not.toBeInTheDocument()
  })

  it('writes a fall with a real minus, never an ASCII hyphen', () => {
    state.review = { data: { ...review, change_krw: -4_749_897, benchmarks: [{ ...review.benchmarks[0], change_krw: -1_500_000 }] } }
    renderPage()
    const text = document.body.textContent ?? ''
    expect(text).toContain('−4,749,897원')
    expect(text).toContain('−1,500,000원')
    expect(text).not.toMatch(/(?<![A-Za-z0-9])-\d/)
  })

  it('says there is no month to look back on without a trade, and shows a refusal as the server words it', () => {
    state.review = { data: { ...review, empty: true, months_available: [] } }
    renderPage()
    expect(screen.getByText('거래 기록이 없어 돌아볼 달이 없어요.')).toBeInTheDocument()
    cleanup()
    const refused = '저장된 기준을 읽지 못했어요. 내 기준 화면에서 다시 골라 주세요.'
    state.review = { error: new ApiError(422, refused, 'invalid_policy_settings') }
    renderPage()
    expect(screen.getByRole('alert')).toHaveTextContent(refused)
  })
})
