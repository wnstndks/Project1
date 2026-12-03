import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession, CoachPreset, CoachPresets } from '../api/client'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { SessionProvider } from '../lib/session'
import { appliedLine, STANDARD_FIGURE_LABELS, STANDARD_TEXT, standardFigure } from '../lib/standard'
import { MyStandard } from './MyStandard'

// The server's presets (synthetic copies of the shipped numbers).
const preset = (over: Partial<CoachPreset>): CoachPreset => ({
  name: 'normal',
  label_ko: '보통',
  blurb_ko: '이 앱의 기본 기준이에요. 처음에는 이 기준으로 점검해요',
  summary_ko: '한 종목은 전체의 최대 20%, 산 값(평균단가)보다 15% 내리면 다시 생각해 보기(100만원어치가 85만원이 될 때)',
  crypto_summary_ko: '코인은 합쳐서 전체의 최대 30%, 산 값보다 25% 내리면 다시 생각해 보기',
  max_position_weight_pct: 20,
  cut_loss_pct: 15,
  max_crypto_weight_pct: 30,
  crypto_cut_loss_pct: 25,
  drawdown_tolerance_pct: 20,
  notes_ko: [],
  ...over,
})

const data = (current: CoachPresets['current'], saved = true): CoachPresets => ({
  current,
  default: 'normal',
  policy_set: saved,
  saved,
  presets: [
    preset({ name: 'careful', label_ko: '조심스럽게', blurb_ko: '덜 흔들리는 기준이에요', max_position_weight_pct: 10, cut_loss_pct: 10 }),
    preset({}),
    preset({
      name: 'bold',
      label_ko: '과감하게',
      blurb_ko: '코인을 더 두고, 손절선을 멀리 두는 기준이에요. 견딜 수 있는 하락은 이 앱의 안전 한도인 20%까지만 둬요',
      cut_loss_pct: 25,
      notes_ko: ['한 종목 최대 비중은 보통과 같은 20%예요'],
    }),
  ],
  drawdown_tolerance_explain_ko: '내 돈 전체가 가장 높았을 때보다 이만큼 줄어도 버틸 수 있다는 뜻이에요',
})

const state: { presets: { data?: CoachPresets; error?: unknown }; pending: boolean } = { presets: {}, pending: false }
const mutate = vi.fn((_name: string, opts?: { onSuccess?: () => void }) => opts?.onSuccess?.())

vi.mock('../api/hooks', () => ({
  useCoachPresets: () => state.presets,
  useApplyCoachPreset: () => ({ mutate, isPending: state.pending, error: null }),
}))
// The past-crash card has its own test (StressCard.test.tsx); here it only marks its place.
vi.mock('../components/StressCard', () => ({ StressCard: () => <section data-testid="stress-card" /> }))

const demo: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }

function renderPage(session: AuthSession | null = null) {
  return render(
    <SessionProvider value={session}>
      <MemoryRouter>
        <MyStandard />
      </MemoryRouter>
    </SessionProvider>,
  )
}

const card = (name: string) => document.querySelector(`[data-preset="${name}"]`) as HTMLElement
const button = () => screen.getByRole('button', { name: /기준으로 정하기|지금 쓰는 기준이에요|정하는 중/ })

describe('내 기준', () => {
  beforeEach(() => {
    mutate.mockClear()
    state.presets = { data: data('normal') }
    state.pending = false
  })
  afterEach(() => cleanup())

  it('shows a placeholder while loading and the error when it fails', () => {
    state.presets = {}
    renderPage()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    cleanup()
    state.presets = { error: new Error('서버 오류') }
    renderPage()
    expect(screen.getByRole('alert')).toHaveTextContent('서버 오류')
  })

  it('lists the three in order with the one in use picked and marked', () => {
    renderPage()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('내 기준')
    expect(screen.getAllByRole('radio').map((r) => (r as HTMLInputElement).value)).toEqual(['careful', 'normal', 'bold'])
    expect(screen.getByRole('radio', { name: '보통' })).toBeChecked()
    expect(within(card('normal')).getByText(STANDARD_TEXT.current)).toBeInTheDocument()
    expect(within(card('careful')).queryByText(STANDARD_TEXT.current)).toBeNull()
    // Nothing to do while the one in use is picked.
    expect(button()).toBeDisabled()
    expect(button()).toHaveTextContent('지금 쓰는 기준이에요')
  })

  it("shows each card's server summary and its numbers under their names", () => {
    renderPage()
    const c = card('careful')
    expect(c).toHaveTextContent('덜 흔들리는 기준이에요')
    expect(c).toHaveTextContent('100만원어치가 85만원이 될 때')
    const names = Array.from(c.querySelectorAll('dt'), (dt) => dt.textContent?.replace(', 뜻 보기', ''))
    expect(names).toEqual(Object.values(STANDARD_FIGURE_LABELS))
    const row = (name: string) => Array.from(c.querySelectorAll('dt')).find((dt) => dt.textContent?.startsWith(name))!.parentElement!
    expect(row('한 종목 최대 비중')).toHaveTextContent('10%')
    expect(row('손절선')).toHaveTextContent('−10%')
    expect(within(card('bold')).getByText('한 종목 최대 비중은 보통과 같은 20%예요')).toBeInTheDocument()
  })

  it('opens the meaning of 한 종목 최대 비중 and 손절선 from the figure names without picking the card', () => {
    renderPage()
    const c = card('careful')
    fireEvent.click(within(c).getByRole('button', { name: '손절선, 뜻 보기' }))
    expect(screen.getByRole('dialog', { name: '손절선' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: '조심스럽게' })).not.toBeChecked()
    expect(within(c).getByRole('button', { name: '한 종목 최대 비중, 뜻 보기' })).toBeInTheDocument()
    // What 견딜 수 있는 하락 means: the server's one sentence, under its name.
    expect(screen.getByTestId('drawdown-explain')).toHaveTextContent(
      '견딜 수 있는 하락: 내 돈 전체가 가장 높았을 때보다 이만큼 줄어도 버틸 수 있다는 뜻이에요',
    )
    expect(card('bold')).toHaveTextContent('견딜 수 있는 하락은 이 앱의 안전 한도인 20%까지만 둬요')
  })

  it('says the default is in use while nothing was chosen, and lets it be saved', () => {
    state.presets = { data: data('normal', false) }
    renderPage()
    expect(screen.getByTestId('standard-now')).toHaveTextContent('지금: 보통(기본값)')
    expect(screen.getByText(STANDARD_TEXT.notChosen)).toBeInTheDocument()
    expect(within(card('normal')).getByText(STANDARD_TEXT.currentDefault)).toBeInTheDocument()
    // Choosing "보통" explicitly saves it.
    expect(button()).toBeEnabled()
    expect(button()).toHaveTextContent('이 기준으로 정하기')
    fireEvent.click(button())
    expect(mutate.mock.calls[0][0]).toBe('normal')
  })

  it('names the standard in use once one was chosen', () => {
    state.presets = { data: data('careful') }
    renderPage()
    expect(screen.getByTestId('standard-now')).toHaveTextContent('지금: 조심스럽게')
    expect(screen.queryByText(STANDARD_TEXT.notChosen)).toBeNull()
    state.presets = { data: data(null) }
    cleanup()
    renderPage()
    expect(screen.getByTestId('standard-now')).toHaveTextContent('지금: 직접 정함')
  })

  it('applies a picked preset with one button and says so', () => {
    renderPage()
    fireEvent.click(screen.getByRole('radio', { name: '조심스럽게' }))
    expect(button()).toBeEnabled()
    fireEvent.click(button())
    expect(mutate).toHaveBeenCalledTimes(1)
    expect(mutate.mock.calls[0][0]).toBe('careful')
    expect(screen.getByRole('status')).toHaveTextContent(appliedLine('조심스럽게'))
  })

  it('a click on the card picks it too', () => {
    renderPage()
    fireEvent.click(within(card('bold')).getByText(/코인을 더 두고, 손절선을 멀리 두는 기준이에요/))
    expect(screen.getByRole('radio', { name: '과감하게' })).toBeChecked()
  })

  it('says when the numbers were changed by hand, with nothing picked', () => {
    state.presets = { data: data(null) }
    renderPage()
    expect(screen.getByText(STANDARD_TEXT.custom)).toBeInTheDocument()
    expect(screen.getAllByRole('radio').some((r) => (r as HTMLInputElement).checked)).toBe(false)
    expect(button()).toBeDisabled()
  })

  it('keeps the button off in the read-only demo', () => {
    renderPage(demo)
    fireEvent.click(screen.getByRole('radio', { name: '조심스럽게' }))
    expect(button()).toBeDisabled()
    expect(screen.getAllByText('데모에서는 저장·수정할 수 없어요').length).toBeGreaterThan(0)
  })

  it('marks no card as better, uses no gain/loss or warning colour, and keeps the wording rules', () => {
    const { container } = renderPage()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/[▲▼]|AM_|봉|%p|권장|무난/)
    expect(text).toContain('투자 조언이 아닙니다')
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="warn"]')).toBeNull()
    expect(screen.getByRole('link', { name: '내 규칙 점검' })).toHaveAttribute('href', '/rules')
    expect(screen.getByRole('link', { name: '포트폴리오 코치' })).toHaveAttribute('href', '/coach')
  })
})

describe('standard figures', () => {
  it('writes caps and the tolerated fall as plain percents and stop lines with a minus', () => {
    expect(standardFigure('max_position_weight_pct', 20)).toBe('20%')
    expect(standardFigure('max_crypto_weight_pct', 30)).toBe('30%')
    expect(standardFigure('cut_loss_pct', 15)).toBe('−15%')
    expect(standardFigure('crypto_cut_loss_pct', 25)).toBe('−25%')
    // "견딜 수 있는 하락" already says it is a fall: `20%`, as on the stress card.
    expect(standardFigure('drawdown_tolerance_pct', 12.5)).toBe('12.5%')
  })
})

describe('past crashes on my money (plan M-B)', () => {
  beforeEach(() => {
    state.presets = { data: data('normal') }
  })
  afterEach(() => cleanup())

  it('comes after the whole choose-and-save form, right before the page footer', () => {
    renderPage()
    const stressCard = screen.getByTestId('stress-card')
    const after = (a: Node, b: Node) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
    // Not between the presets and the save button.
    expect(after(button(), stressCard)).toBe(true)
    expect(after(screen.getByRole('link', { name: '포트폴리오 코치' }), stressCard)).toBe(true)
    expect(stressCard.nextElementSibling).toHaveTextContent('투자 조언이 아닙니다')
  })
})
