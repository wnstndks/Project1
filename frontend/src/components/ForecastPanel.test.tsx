import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, type AuthSession } from '../api/client'
import { AUTH_TEXT } from '../lib/auth'
import { SessionProvider } from '../lib/session'
import { ForecastPanel, TrainButton } from './ForecastPanel'

const start = vi.fn()
const state: { running: boolean; forecastError: unknown; forecast?: unknown } = { running: false, forecastError: null }

// The training control, the forecast, and the hooks of the validation record under the fold.
vi.mock('../api/hooks', () => ({
  useForecastTraining: () => ({
    running: state.running,
    start: { mutate: start, error: null },
    status: { data: undefined },
  }),
  useForecast: () => ({ data: state.forecast, error: state.forecastError }),
  useForecastStatus: () => ({ data: undefined }),
  useForecastBacktest: () => ({ data: [], error: null }),
  useTrackRecord: () => ({ data: undefined }),
}))

// Synthetic: a $100 stock, three horizons, no edge on direction; range passed walk-forward only.
const horizon = (h: string, target: string, reasons: { direction_reason: string; range_reason: string }) => ({
  horizon: h,
  as_of: '2026-11-25',
  target_date: target,
  base_price: 100,
  p10: 92,
  p50: 101.3,
  p90: 109,
  p_up: 0.53,
  baseline_p10: 91,
  baseline_p50: 100,
  baseline_p90: 110,
  baseline_p_up: 0.54,
  direction_edge: reasons.direction_reason === 'edge',
  range_edge: reasons.range_reason === 'edge',
  ...reasons,
})
const noEdge = { direction_reason: 'not_significant', range_reason: 'forward_test_pending' }
const forecastWith = (reasons: { direction_reason: string; range_reason: string }) => ({
  symbol: 'AAA',
  trained_at: '2026-11-20T03:00:00',
  krw_rate: null,
  horizons: [
    horizon('1d', '2099-01-02', reasons),
    horizon('1w', '2099-01-08', reasons),
    horizon('1m', '2099-02-01', reasons),
  ],
})

/** Jargon a beginner should not meet outside the fold. */
const JARGON = /EWMA|Student|t분포|conformal|Brier|LightGBM|분위수|walk-forward|Diebold/

// Session payloads as the server sends them. A guest room is writable, except for training.
const mine: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: false }
const room: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: true }
const demo: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }

const renderIn = (session: AuthSession | null, ui: ReactElement) =>
  render(session ? <SessionProvider value={session}>{ui}</SessionProvider> : ui)

const GUEST_LINE = '체험방에서는 예측 모델 학습을 시작할 수 없어요. 이 방을 연 사람이 학습해 두면 여기에 보여요.'

describe('TrainButton', () => {
  beforeEach(() => {
    start.mockClear()
    state.running = false
    state.forecastError = null
  })
  afterEach(cleanup)

  it('starts training on my own instance, and on a page without a session', () => {
    for (const session of [mine, null]) {
      renderIn(session, <TrainButton notTrained />)
      const button = screen.getByRole('button', { name: '예측 모델 학습하기' })
      expect(button).toBeEnabled()
      fireEvent.click(button)
      cleanup()
    }
    expect(start).toHaveBeenCalledTimes(2)
    renderIn(mine, <TrainButton notTrained={false} />)
    expect(screen.getByRole('button', { name: '다시 학습' })).toBeEnabled()
    expect(screen.queryByText(GUEST_LINE)).not.toBeInTheDocument()
  })

  it('is not drawn in a guest room: where no model exists one quiet line says who can start it', () => {
    const { container } = renderIn(room, <TrainButton notTrained />)
    // No control at all, rather than one that would be answered 403 `guest_room_not_allowed`.
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    const line = screen.getByText(GUEST_LINE)
    expect(line).toHaveTextContent(AUTH_TEXT.guestNoTraining)
    // Quiet: muted gray at a readable size; not a warning (amber), a link (blue) or an error (red).
    expect(line).toHaveClass('text-[13px]', 'text-muted')
    expect(line.className).not.toMatch(/warn|accent|danger|gain|loss/)
    expect(container.textContent).not.toMatch(/학습하기|다시 학습|내 PC|터미널/)
    expect(start).not.toHaveBeenCalled()
  })

  it('leaves nothing in place of "다시 학습" in a guest room, even while a job is running', () => {
    expect(renderIn(room, <TrainButton notTrained={false} />).container).toBeEmptyDOMElement()
    cleanup()
    state.running = true
    expect(renderIn(room, <TrainButton notTrained={false} />).container).toBeEmptyDOMElement()
  })

  it('still shows the button on the read-only demo, switched off with the reason (unchanged)', () => {
    renderIn(demo, <TrainButton notTrained />)
    const button = screen.getByRole('button', { name: '예측 모델 학습하기' })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('title', AUTH_TEXT.demoReadOnly)
    expect(screen.queryByText(GUEST_LINE)).not.toBeInTheDocument()
  })
})

describe('ForecastPanel without a verified edge', () => {
  beforeEach(() => {
    state.forecastError = null
    state.forecast = forecastWith(noEdge)
  })
  afterEach(() => {
    cleanup()
    state.forecast = undefined
  })

  const renderPanel = (props: { onToggleBand?: () => void; bandShown?: boolean } = {}) =>
    render(
      <MemoryRouter>
        <ForecastPanel symbol="AAA" {...props} />
      </MemoryRouter>,
    )

  it('shows one plain line and folds the median, the band and the jargon behind the disclosure', () => {
    const { container } = renderPanel()
    const line = screen.getByTestId('no-edge-line')
    expect(line).toHaveTextContent('우위 없음')
    expect(line).toHaveTextContent('단순한 통계 기준')
    expect(line.textContent).not.toMatch(/시장 평균|오를|추천|사세요|파세요|예상 수익|반드시|확실히/)
    // The numbers are inside the closed <details>, not before it.
    const fold = screen.getByText('이 예측, 믿을 만한가요?').closest('details') as HTMLElement
    expect(fold).not.toHaveAttribute('open')
    expect(fold).toContainElement(screen.getByTestId('forecast-numbers'))
    // Everything outside the fold is free of the median and of statistics jargon.
    const outside = Array.from(container.firstElementChild!.children)
      .filter((el) => el !== fold)
      .map((el) => el.textContent)
      .join(' ')
    expect(outside).not.toMatch(/안팎|대체로|\d+%/)
    expect(outside).not.toMatch(JARGON)
    // "Not advice" is the page footer's, not repeated in the card.
    expect(container.textContent).not.toContain('투자 조언')
  })

  it('offers to draw the folded band on the price chart, and says which way the switch goes', () => {
    const toggle = vi.fn()
    renderPanel({ onToggleBand: toggle })
    const button = screen.getByRole('button', { name: '가격 차트에 예측 범위 그려 보기' })
    expect(button).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(button)
    expect(toggle).toHaveBeenCalledTimes(1)
    cleanup()
    renderPanel({ onToggleBand: toggle, bandShown: true })
    expect(screen.getByRole('button', { name: '가격 차트에서 예측 범위 지우기' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('lets the numbers lead, with their chips, once a verdict passed on every horizon', () => {
    state.forecast = forecastWith({ direction_reason: 'not_significant', range_reason: 'edge' })
    const { container } = renderPanel({ onToggleBand: vi.fn() })
    expect(screen.queryByTestId('no-edge-line')).toBeNull()
    const fold = screen.getByText('이 예측, 믿을 만한가요?').closest('details') as HTMLElement
    expect(fold).not.toContainElement(screen.getByTestId('forecast-numbers'))
    // No switch: the band is already on the chart.
    expect(screen.queryByRole('button', { name: /예측 범위/ })).toBeNull()
    const outside = Array.from(container.firstElementChild!.children)
      .filter((el) => el !== fold)
      .map((el) => el.textContent)
      .join(' ')
    expect(outside).not.toMatch(JARGON)
  })
})

describe('ForecastPanel with no model yet', () => {
  beforeEach(() => {
    start.mockClear()
    state.running = false
    state.forecastError = new ApiError(409, '아직 학습된 모델이 없습니다', 'not_trained')
  })
  afterEach(cleanup)

  it('offers the training button to the owner', () => {
    renderIn(mine, <ForecastPanel symbol="AAA" />)
    expect(screen.getByText(/아직 학습된 모델이 없습니다/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '예측 모델 학습하기' })).toBeEnabled()
  })

  it('tells a guest who can start it instead of offering a button they may not press', () => {
    renderIn(room, <ForecastPanel symbol="AAA" />)
    expect(screen.getByText(/아직 학습된 모델이 없습니다/)).toBeInTheDocument()
    expect(screen.getByText(GUEST_LINE)).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
