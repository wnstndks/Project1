import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  AuthSession,
  CoachDiagnosis,
  CoachPolicy,
  CoachPolicyInput,
  CoachPreset,
  CoachPresets,
  CoachRebalance,
  Holding,
  RuleCheckAll,
  RuleSettings,
  RuleSettingsInput,
} from '../api/client'
import { ApiError } from '../api/errors'
import { ERROR_TEXT } from '../lib/errorText'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { SessionProvider } from '../lib/session'
import { appliedLine, nowFigures, REBALANCE_TEXT, STANDARD_TEXT, toleranceFigure } from '../lib/standard'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { MyStandard } from './MyStandard'

// The server's presets (synthetic copies of the shipped numbers).
const preset = (over: Partial<CoachPreset>): CoachPreset => ({
  name: 'normal',
  label_ko: '보통',
  blurb_ko: '이 앱의 기본 기준이에요. 처음에는 이 기준으로 점검해요',
  summary_ko: '한 종목은 전체의 최대 20%, 산 값보다 15% 내리거나(100만원어치가 85만원) 최근 고점보다 20% 내리면 다시 생각해 보기',
  crypto_summary_ko: '코인은 합쳐서 전체의 최대 30%, 산 값보다 25% 내리거나 최근 고점보다 30% 내리면 다시 생각해 보기',
  max_position_weight_pct: 20,
  cut_loss_pct: 15,
  max_crypto_weight_pct: 30,
  crypto_cut_loss_pct: 25,
  trailing_drop_pct: 20,
  crypto_trailing_drop_pct: 30,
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
  stored_invalid: false,
  stored_invalid_ko: null,
  stored_cash_invalid: false,
  stored_cash_invalid_ko: null,
})

// The policy defaults mirror the settings the backend derives them from.
const defaults: CoachPolicy['policy'] = {
  goal_krw: null,
  goal_date: null,
  monthly_contribution_krw: 0,
  drawdown_tolerance_pct: 20,
  max_position_weight_pct: 20,
  max_crypto_weight_pct: 30,
  max_total_risk_pct: 8,
  rebalance_band_pt: 5,
  target_stock_pct: 80,
  target_crypto_pct: 20,
  target_cash_pct: 0,
}
const unsetPolicy: CoachPolicy = {
  policy: defaults,
  cash: null,
  defaults,
  warnings: [],
  updated_at: null,
  cash_stale: false,
  policy_set: false,
  stored_invalid: false,
  stored_invalid_ko: null,
}

const globalRule = {
  cut_loss_pct: 15,
  trailing_lookback_days: 60,
  trailing_drop_pct: 20,
  below_ma_days: 5,
  ma_long: 60,
  ma_short: 20,
  add_step_pct: 5,
  add_max_steps: 2,
  add_requires_above_ma_short: true,
  target_weight_gap_pt: 5,
  max_risk_pct: 2,
}
const cryptoRule = { cut_loss_pct: 25, trailing_drop_pct: 30, add_step_pct: 8 }
const ruleSettings = {
  global: globalRule,
  crypto: cryptoRule,
  targets: {},
  defaults: { global: globalRule, crypto: cryptoRule },
  warnings: [],
  updated_at: null,
  live_trading: false,
} as unknown as RuleSettings

const killOff: RuleCheckAll['kill_switch'] = { tripped: false, reason_code: null, detail: '', since: null }
const killOn: RuleCheckAll['kill_switch'] = { tripped: true, reason_code: 'daily_loss', detail: '일일 손실 한도 초과', since: '2026-10-20T03:00:00' }

// Synthetic tickers only (public repo).
const holdings = [
  { symbol: 'AAA', asset_type: 'stock' },
  { symbol: 'BBB-USD', asset_type: 'crypto' },
] as unknown as Holding[]

const window3y = {
  name: '3y', grid: 'stock', periods_per_year: 252, rows: 740, start: '2023-10-16', end: '2026-10-16',
  annual_vol_pct: 27, swing_1sigma_krw: 10_800_000, max_drawdown_pct: 31.4, drawdown_peak: null, drawdown_trough: null,
  coverage_pct: 100, included: ['AAA', 'BBB-USD'], excluded: [], method: 'ledoit_wolf', usable: true, reason: null,
  peak_at_window_start: false, contributions: null,
}
const diagnosis = {
  empty: false,
  policy: defaults,
  weights: [
    { symbol: 'AAA', asset_class: 'stock', currency: 'USD', value_krw: 28_000_000, weight_pct: 70, invested_weight_pct: 70, target_pct: null, cap_pct: 20 },
    { symbol: 'BBB-USD', asset_class: 'crypto', currency: 'KRW', value_krw: 12_000_000, weight_pct: 30, invested_weight_pct: 30, target_pct: null, cap_pct: 20 },
  ],
  risk: { windows: [window3y], actual: null, actual_error: null },
} as unknown as CoachDiagnosis

const rebalance: CoachRebalance = {
  empty: false,
  equity_krw: 40_000_000,
  cash_known: false,
  band_pt: 5,
  class_targets: { stock: 80, crypto: 20, cash: null },
  cash_kept: false,
  unallocated_pct: 0,
  targets: [
    { symbol: 'AAA', asset_class: 'stock', current_pct: 70, target_pct: 20, drift_pt: 50, source: 'remainder', capped: true },
    { symbol: 'BBB-USD', asset_class: 'crypto', current_pct: 30, target_pct: 20, drift_pt: 10, source: 'remainder', capped: false },
  ],
  orders: [
    {
      symbol: 'AAA', side: 'sell', requested_krw: 20_000_000, allowed_krw: 20_000_000, status: 'accepted', reasons: [], labels: [],
      approx_qty: 49.38, price: 300, currency: 'USD', price_krw: 405_000, realized_pnl_krw_if_sold: 3_000_000,
    },
    {
      symbol: 'BBB-USD', side: 'sell', requested_krw: 4_000_000, allowed_krw: 4_000_000, status: 'accepted', reasons: [], labels: [],
      approx_qty: 0.05, price: 80_000_000, currency: 'KRW', price_krw: 80_000_000, realized_pnl_krw_if_sold: -500_000,
    },
  ],
  after: { weights: [{ symbol: 'AAA', weight_pct: 20 }, { symbol: 'BBB-USD', weight_pct: 20 }], cash_krw: 24_000_000, cash_pct: null },
  notes: ['현금 목표를 정하지 않아 가진 종목 안에서만 목표와 견줬고, 살 금액은 판 돈 안에서만 계산했어요'],
  headline_ko: '점검 기준과 지금 비중의 차이예요. 예측이 아니고, 주문은 내지 않습니다.',
  disclaimer_ko: '투자 조언이 아닙니다. 수수료·세금 미포함.',
}

type Q<T> = { data?: T; error?: unknown }
const state: {
  presets: Q<CoachPresets>
  pending: boolean
  policy: Q<CoachPolicy>
  check: Q<Partial<RuleCheckAll>>
  diagnosis: Q<CoachDiagnosis>
  rebalance: Q<CoachRebalance>
  ruleSaveError: unknown
  policySaveError: unknown
} = { presets: {}, pending: false, policy: {}, check: {}, diagnosis: {}, rebalance: {}, ruleSaveError: null, policySaveError: null }
const mutate = vi.fn((_name: string, opts?: { onSuccess?: () => void }) => opts?.onSuccess?.())
const saveRules = vi.fn(async (body: RuleSettingsInput) => body)
const savePolicy = vi.fn(async (body: CoachPolicyInput) => body)
const reset = vi.fn()
const asked = { diagnosis: 0, rebalance: 0 }

vi.mock('../api/hooks', () => ({
  useCoachPresets: () => state.presets,
  useApplyCoachPreset: () => ({ mutate, isPending: state.pending, error: null }),
  useCoachPolicy: () => ({ data: state.policy.data, error: state.policy.error ?? null }),
  useUpdateCoachPolicy: () => ({ mutateAsync: savePolicy, isPending: false, isSuccess: false, data: undefined, error: state.policySaveError }),
  useRuleSettings: () => ({ data: ruleSettings, error: null }),
  useHoldings: () => ({ data: holdings, error: null }),
  useUpdateRuleSettings: () => ({ mutateAsync: saveRules, isPending: false, isSuccess: false, data: undefined, error: state.ruleSaveError }),
  useRuleCheck: () => ({ data: state.check.data }),
  useResetKillSwitch: () => ({ mutate: reset, isPending: false, error: null }),
  useCoachDiagnosis: () => {
    asked.diagnosis += 1
    return state.diagnosis
  },
  useCoachRebalance: () => {
    asked.rebalance += 1
    return state.rebalance
  },
  useWhatIf: () => ({ data: undefined, error: null, isPlaceholderData: false, refetch: vi.fn() }),
}))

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
/** A fold by its summary; jsdom does not toggle <details> on a click, so it is opened here. */
const fold = (name: string) => screen.getByText(name, { selector: 'summary' }).closest('details') as HTMLDetailsElement
function open(name: string) {
  const d = fold(name)
  d.open = true
  fireEvent(d, new Event('toggle'))
  return d
}
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } })

function resetState() {
  mutate.mockClear()
  saveRules.mockClear()
  savePolicy.mockClear()
  reset.mockClear()
  asked.diagnosis = 0
  asked.rebalance = 0
  state.presets = { data: data('normal') }
  state.pending = false
  state.policy = { data: unsetPolicy }
  state.check = { data: { kill_switch: killOff, live_trading: false, checks: [] } }
  state.diagnosis = { data: diagnosis }
  state.rebalance = { data: rebalance }
  state.ruleSaveError = null
  state.policySaveError = null
}

describe('내 기준', () => {
  beforeEach(resetState)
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

  it("shows each card's server sentences and, under its name, only the number they leave out (ISSUE-125)", () => {
    renderPage()
    const c = card('careful')
    expect(c).toHaveTextContent('덜 흔들리는 기준이에요')
    expect(c).toHaveTextContent('산 값보다 15% 내리거나(100만원어치가 85만원) 최근 고점보다 20% 내리면')
    expect(c).toHaveTextContent('코인은 합쳐서 전체의 최대 30%, 산 값보다 25% 내리거나 최근 고점보다 30% 내리면')
    const names = Array.from(c.querySelectorAll('dt'), (dt) => dt.textContent?.replace(', 뜻 보기', ''))
    expect(names).toEqual(['견딜 수 있는 하락'])
    expect(c.querySelector('dd')).toHaveTextContent(toleranceFigure(data('normal').presets[0].drawdown_tolerance_pct))
    // No number of the sentences is written a second time.
    expect(c.textContent).not.toMatch(/−\d/)
    expect(within(card('bold')).getByText('한 종목 최대 비중은 보통과 같은 20%예요')).toBeInTheDocument()
  })

  it('opens the meaning of 손절선 from a card without picking it', () => {
    renderPage()
    const c = card('careful')
    fireEvent.click(within(c).getByRole('button', { name: '손절선, 뜻 보기' }))
    expect(screen.getByRole('dialog', { name: '손절선' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: '조심스럽게' })).not.toBeChecked()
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

  it('keeps every save off in the read-only demo', () => {
    renderPage(demo)
    fireEvent.click(screen.getByRole('radio', { name: '조심스럽게' }))
    expect(button()).toBeDisabled()
    expect(screen.getAllByText('데모에서는 저장·수정할 수 없어요').length).toBeGreaterThan(0)
    for (const save of screen.getAllByRole('button', { name: '저장' })) expect(save).toBeDisabled()
  })

  it('marks no card as better, uses no gain/loss or warning colour, and keeps the wording rules', () => {
    const { container } = renderPage()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/[▲▼]|AM_|봉|%p|권장|무난|추매|총자산/)
    expect(text).toContain('투자 조언이 아닙니다')
    expect(text.match(/투자 조언이 아닙니다/g)).toHaveLength(1)
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="warn"]')).toBeNull()
    // No link to the pages that are gone (plan N).
    for (const a of container.querySelectorAll('a')) expect(a.getAttribute('href')).not.toMatch(/^\/(rules|coach)\b/)
  })
})

describe('standard figures', () => {
  it('writes the tolerated fall as a plain percent, with no minus', () => {
    // "견딜 수 있는 하락" already says it is a fall: `20%`, as on the stress card.
    expect(toleranceFigure(20)).toBe('20%')
    expect(toleranceFigure(12.5)).toBe('12.5%')
  })
})

describe('the page layout (plan N: the one place the limits are changed)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('puts the three folds after the save button, closed, and no past-crash card', () => {
    renderPage()
    const after = (a: Node, b: Node) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
    const folds = [STANDARD_TEXT.fineTune, STANDARD_TEXT.rebalance, STANDARD_TEXT.whatIf].map(fold)
    for (const f of folds) {
      expect(f.open).toBe(false)
      expect(after(button(), f)).toBe(true)
    }
    expect(after(folds[0], folds[1]) && after(folds[1], folds[2])).toBe(true)
    // The past crashes on my money are on "내 돈 자세히 › 흔들림" now.
    expect(screen.queryByText(/과거 폭락/)).toBeNull()
  })

  it('shows the 3-year past fall beside "견딜 수 있는 하락", named, with no gain/loss colour', () => {
    renderPage()
    const fig = document.querySelector('[data-figure="past-drawdown-3y"]') as HTMLElement
    expect(fig).toHaveTextContent('지금 구성이었다면 지난 3년 가장 깊은 하락')
    expect(fig).toHaveTextContent('−31.4%')
    expect(fig).toHaveTextContent('견딜 수 있는 하락 20%보다 깊어요')
    expect(fig).toHaveTextContent('과거는 미래를 보장하지 않아요')
    expect(fig.innerHTML).not.toMatch(/text-(gain|loss)|[▲▼]/)
    const explain = screen.getByTestId('drawdown-explain')
    expect(explain.compareDocumentPosition(fig) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('asks for the rebalance and the past weights only once their fold is opened', () => {
    renderPage()
    expect(asked.rebalance).toBe(0)
    open(STANDARD_TEXT.rebalance)
    expect(asked.rebalance).toBeGreaterThan(0)
    const rows = document.querySelectorAll('[data-rebalance-row]')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('줄이기 2,000만원 · 약 49.38주')
    expect(rows[0]).toHaveTextContent('지금 비중 70.0% → 맞춘 뒤 20.0%')
    // "If sold" is an assumption: the sign only, no colour or arrow.
    expect(rows[0]).toHaveTextContent('줄이면 생기는 실현손익(가정) +3,000,000원')
    expect(rows[1].innerHTML).not.toMatch(/text-(gain|loss)|[▲▼]/)
    expect(screen.getByText('수수료·세금 미포함.')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/%p|정책대로/)
    open(STANDARD_TEXT.whatIf)
    expect(field('AAA 바꾼 비중 (%)')).toHaveValue('70')
    // Only one fold named "비중을 바꿔 보면": the form has no second fold of its own.
    expect(screen.getAllByText(STANDARD_TEXT.whatIf)).toHaveLength(1)
  })
})

describe('세부 조정: the rule form and the policy form, each saved by its own API', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('sends the rules as typed text, with the per-holding rows', async () => {
    renderPage()
    open(STANDARD_TEXT.fineTune)
    expect(field('손절선 (평균단가보다 −%)')).toHaveValue('15')
    type('손절선 (평균단가보다 −%)', '12')
    type('AAA 목표 비중 (%)', '15')
    fireEvent.submit(screen.getByRole('form', { name: '손절선과 추가 매수' }))
    await vi.waitFor(() => expect(saveRules).toHaveBeenCalledTimes(1))
    const body = saveRules.mock.calls[0][0]
    expect(body.global.cut_loss_pct).toBe('12')
    expect(body.targets.AAA.target_weight_pct).toBe('15')
    expect(body.targets['BBB-USD'].target_weight_pct).toBeNull()
    expect(savePolicy).not.toHaveBeenCalled()
  })

  it('shows the server sentence as it is when the rules are refused (ISSUE-089)', () => {
    // The server's sentence (`MA_ORDER_KO`), in the form's own names (ISSUE-099).
    const sentence = '짧은 평균 가격의 날 수(200)는 긴 평균 가격의 날 수(20)보다 작아야 해요.'
    state.ruleSaveError = new ApiError(422, sentence, 'invalid_rule_settings')
    renderPage()
    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toContain(sentence)
    expect(alerts).not.toContain(ERROR_TEXT.upstream)
  })

  it('refuses asset-class targets that do not add up to 100 before calling the API', () => {
    renderPage()
    type('주식 목표 비중 (%)', '90')
    expect(screen.getByText(/합 110%/)).toHaveTextContent('100이어야 해요')
    fireEvent.submit(screen.getByRole('form', { name: '비중·목표·현금' }))
    expect(savePolicy).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent('합이 지금 110%예요. 합이 100이 되게 적어 주세요')
  })

  it('sends every policy number as a string, 만원 amounts as won, and the cash record', async () => {
    renderPage()
    type('목표 금액 (만원)', '1000')
    type('목표일', '2030-01-01')
    type('월 적립 (만원)', '30.5')
    type('견딜 수 있는 하락 (%)', '15')
    type('주식 목표 비중 (%)', '60')
    type('현금 목표 비중 (%)', '20')
    type('원화 현금 (원)', '1500000')
    type('현금 기준일', '2026-10-20')
    fireEvent.submit(screen.getByRole('form', { name: '비중·목표·현금' }))
    await vi.waitFor(() => expect(savePolicy).toHaveBeenCalledTimes(1))
    expect(savePolicy.mock.calls[0][0]).toEqual({
      policy: {
        goal_krw: '10000000',
        goal_date: '2030-01-01',
        monthly_contribution_krw: '305000',
        drawdown_tolerance_pct: '15',
        max_position_weight_pct: '20',
        max_crypto_weight_pct: '30',
        max_total_risk_pct: '8',
        rebalance_band_pt: '5',
        target_stock_pct: '60',
        target_crypto_pct: '20',
        target_cash_pct: '20',
      },
      cash: { krw: '1500000', usd: '0', as_of: '2026-10-20' },
    })
    expect(saveRules).not.toHaveBeenCalled()
  })

  it('fills the defaults on reset without saving, keeping the cash the user typed', () => {
    state.policy = {
      data: {
        ...unsetPolicy,
        policy: { ...defaults, max_position_weight_pct: 12.5, goal_krw: 50_000_000, goal_date: '2030-01-01' },
        cash: { krw: 100, usd: 0, as_of: '2026-08-01' },
        cash_stale: true,
        updated_at: '2026-10-25T01:02:03',
        policy_set: true,
      },
    }
    renderPage()
    expect(field('한 종목 최대 비중 (%)')).toHaveValue('12.5')
    expect(screen.getByText(/현금 기준일이 30일 넘게 지났습니다/)).toBeInTheDocument()
    const policyForm = screen.getByRole('form', { name: '비중·목표·현금' })
    fireEvent.click(within(policyForm).getByRole('button', { name: '기본값으로 되돌리기' }))
    expect(field('한 종목 최대 비중 (%)')).toHaveValue('20')
    expect(field('목표 금액 (만원)')).toHaveValue('')
    expect(field('원화 현금 (원)')).toHaveValue('100')
    expect(savePolicy).not.toHaveBeenCalled()
  })

  it.each([
    ['the engine', '목표 금액에는 0보다 큰 금액을 적어 주세요', 'invalid_policy'],
    ['the schema check', '견딜 수 있는 하락에는 100보다 작은 숫자를 적어 주세요', 'invalid_input'],
  ])('shows the policy refusal from %s as it is (ISSUE-090)', (_, sentence, code) => {
    state.policySaveError = new ApiError(422, sentence, code)
    renderPage()
    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toContain(sentence)
    expect(alerts).not.toContain(ERROR_TEXT.invalidInput)
  })
})

describe('kill switch and real trading (read-only)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('says nothing of the kill switch while it is off, and says real trading is off', () => {
    renderPage()
    expect(screen.queryByTestId('safety-strip')).toBeNull()
    expect(screen.queryByRole('button', { name: '해제' })).toBeNull()
    expect(screen.getByTestId('live-trading')).toHaveTextContent('실제 주문 꺼짐')
    expect(screen.getByTestId('live-trading')).toHaveTextContent('이 앱은 주문을 내지 않아요')
    // A beginner's words (ISSUE-100): no setting name, no "실매매·모의투자".
    expect(screen.getByTestId('live-trading').textContent).not.toMatch(/AM_|실매매|모의투자/)
  })

  it('asks twice inline before resetting a tripped switch, and can be cancelled', () => {
    state.check = { data: { kill_switch: killOn, live_trading: false, checks: [] } }
    renderPage()
    const strip = screen.getByTestId('safety-strip')
    expect(strip).toHaveTextContent('킬스위치 켜짐')
    expect(strip).toHaveTextContent('일일 손실 한도 초과')
    fireEvent.click(screen.getByRole('button', { name: '해제' }))
    const confirm = screen.getByRole('group', { name: '킬스위치 해제 확인' })
    expect(confirm).toHaveTextContent('정말 해제할까요?')
    fireEvent.click(within(confirm).getByRole('button', { name: '취소' }))
    expect(reset).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '해제' }))
    fireEvent.click(screen.getByRole('button', { name: '해제 확인' }))
    expect(reset).toHaveBeenCalledTimes(1)
    // No actor and no detail from the screen: the server fixes the actor.
    expect(reset.mock.calls[0][0]).toBeUndefined()
  })

  it('shows real trading as on in the header when the server says so, without a way to change it', () => {
    state.check = { data: { kill_switch: killOff, live_trading: true, checks: [] } }
    renderPage()
    expect(screen.getByTestId('safety-strip')).toHaveTextContent('실제 주문 켜짐')
    expect(screen.queryByTestId('live-trading')).toBeNull()
    expect(screen.queryByRole('button', { name: /실매매|실제 주문/ })).toBeNull()
  })
})

describe('whose standard the page names (D-040)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('claims nothing as the reader\'s own before a standard was chosen, with every fold open', () => {
    state.presets = { data: data('normal', false) }
    renderPage()
    for (const name of [STANDARD_TEXT.fineTune, STANDARD_TEXT.rebalance, STANDARD_TEXT.whatIf]) open(name)
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
  })
})

describe('a stored standard the server could not read (ISSUE-092)', () => {
  const RESET_KO = '저장된 기준을 읽지 못했어요. 아래에서 하나를 골라 정하면 고쳐져요.'
  const POLICY_RESET_KO = '저장된 기준을 읽지 못해 기본값을 채워 두었어요. 숫자를 확인하고 저장하면 고쳐져요.'
  beforeEach(() => {
    resetState()
    state.presets = { data: { ...data(null), stored_invalid: true, stored_invalid_ko: RESET_KO } }
    state.policy = { data: { ...unsetPolicy, policy_set: true, stored_invalid: true, stored_invalid_ko: POLICY_RESET_KO } }
  })
  afterEach(() => cleanup())

  it('says so once and still draws the three choices, so choosing one repairs it', () => {
    renderPage()
    expect(screen.getByTestId('stored-invalid')).toHaveTextContent(RESET_KO)
    // Not "직접 정함" or the hand-changed note: the stored numbers were not read at all.
    expect(screen.queryByTestId('standard-now')).toBeNull()
    expect(screen.queryByText(STANDARD_TEXT.custom)).toBeNull()
    expect(screen.getAllByRole('radio')).toHaveLength(3)
    fireEvent.click(screen.getByRole('radio', { name: '보통' }))
    expect(button()).toBeEnabled()
    expect(button()).toHaveTextContent('이 기준으로 정하기')
    fireEvent.click(button())
    expect(mutate.mock.calls[0][0]).toBe('normal')
  })

  it('lets the one that matches the defaults be saved again too', () => {
    // Even if the server named a current one, a broken row is never "already in use".
    state.presets = { data: { ...data('normal'), stored_invalid: true, stored_invalid_ko: RESET_KO } }
    renderPage()
    expect(button()).toBeEnabled()
  })

  it('draws the policy form with the defaults and one note, and leaves out the checks built on the row', async () => {
    renderPage()
    expect(screen.getByTestId('policy-stored-invalid')).toHaveTextContent(POLICY_RESET_KO)
    expect(field('견딜 수 있는 하락 (%)').value).toBe('20')
    fireEvent.submit(screen.getByRole('form', { name: '비중·목표·현금' }))
    await vi.waitFor(() => expect(savePolicy).toHaveBeenCalledTimes(1))
    // The rebalance, the past weights and the 3-year fall would repeat the same refusal.
    expect(screen.queryByText(STANDARD_TEXT.rebalance, { selector: 'summary' })).toBeNull()
    expect(screen.queryByText(STANDARD_TEXT.whatIf, { selector: 'summary' })).toBeNull()
    expect(document.querySelector('[data-figure="past-drawdown-3y"]')).toBeNull()
    expect(asked.diagnosis).toBe(0)
    // Not "내가 정한" while the stored row is unreadable.
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
  })

  it('draws no "지금 쓰는 숫자" while the stored numbers cannot be read', () => {
    renderPage()
    expect(screen.queryByTestId('now-figures')).toBeNull()
  })
})

describe('지금 쓰는 숫자 (ISSUE-101)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('shows the four numbers in use outside every fold, named like the fields of 세부 조정', () => {
    renderPage()
    const box = screen.getByTestId('now-figures')
    expect(box.closest('details')).toBeNull()
    const rows = Array.from(box.querySelectorAll('dt'), (dt) => [dt.textContent, dt.nextElementSibling?.textContent])
    expect(rows).toEqual([
      ['한 종목 최대 비중', '20%'],
      ['손절선', '평균단가보다 15% 아래 (코인 25%)최근 고점보다 20% 아래 (코인 30%)'],
      ['코인 전체 최대 비중', '30%'],
      ['견딜 수 있는 하락', '20%'],
    ])
    // The same names as the fields, so the reader finds them again when the fold is opened.
    open(STANDARD_TEXT.fineTune)
    for (const label of ['한 종목 최대 비중 (%)', '코인 전체 최대 비중 (%)', '견딜 수 있는 하락 (%)', '손절선 (평균단가보다 −%)']) {
      expect(field(label)).toBeInTheDocument()
    }
  })

  it('says once, on the first screen, when only the written-down cash could not be read', () => {
    const CASH_KO = '적어 둔 현금을 읽지 못했어요. 세부 조정의 비중·목표·현금에서 다시 저장하면 고쳐져요.'
    renderPage()
    expect(screen.queryByTestId('stored-cash-invalid')).toBeNull()
    cleanup()
    state.presets = { data: { ...data('normal'), stored_cash_invalid: true, stored_cash_invalid_ko: CASH_KO } }
    renderPage()
    const note = screen.getByTestId('stored-cash-invalid')
    expect(note).toHaveTextContent(CASH_KO)
    expect(note.closest('details')).toBeNull()
  })

  it('writes "목표 없음" for a class nothing is held of, never a 0, and shows the server note', () => {
    const NOTE = '코인 목표 20%가 있지만 보유가 없어, 가진 자산의 목표를 합 100%로 다시 맞췄어요. 어떤 종목을 살지는 제안하지 않아요'
    state.rebalance = { data: { ...rebalance, cash_known: true, class_targets: { stock: 100, crypto: null, cash: null }, notes: [NOTE] } }
    renderPage()
    open(STANDARD_TEXT.rebalance)
    const line = screen.getByText(/목표 비중 주식/)
    expect(line).toHaveTextContent('목표 비중 주식 100% · 코인 목표 없음 · 현금 목표 없음')
    expect(line.textContent).not.toMatch(/코인 0%|현금 0%/)
    expect(screen.getByText(NOTE)).toBeInTheDocument()
  })

  it('keeps the numbers in use while only the cash could not be read (ISSUE-118)', () => {
    // `GET /policy` flags both cases alike; the stored standard itself is in `policy`.
    const stored = { ...defaults, max_position_weight_pct: 12 }
    state.policy = { data: { ...unsetPolicy, policy: stored, policy_set: true, stored_invalid: true, stored_invalid_ko: '적어 둔 현금을 읽지 못했어요.' } }
    state.presets = { data: { ...data(null), stored_cash_invalid: true, stored_cash_invalid_ko: '적어 둔 현금을 읽지 못했어요.' } }
    renderPage()
    expect(screen.getByTestId('now-figures')).toHaveTextContent('한 종목 최대 비중12%')
    // These are worked out with the cash, and the server refuses them until it is saved again.
    expect(screen.queryByText(STANDARD_TEXT.rebalance, { selector: 'summary' })).toBeNull()
    expect(screen.queryByText(STANDARD_TEXT.whatIf, { selector: 'summary' })).toBeNull()
    cleanup()
    // Without the presets' cash flag the same answer means the standard is unreadable.
    state.presets = { data: data(null) }
    renderPage()
    expect(screen.queryByTestId('now-figures')).toBeNull()
  })

  it('says what a cash target of 0 means, under its own field (ISSUE-109)', () => {
    renderPage()
    open(STANDARD_TEXT.fineTune)
    expect(field('현금 목표 비중 (%)')).toHaveAccessibleDescription(
      '0이면 현금 목표를 정하지 않은 거예요. 적어 둔 현금은 그대로 두고, 주식·코인은 가진 종목 안에서 맞춰요.',
    )
    expect(field('주식 목표 비중 (%)')).not.toHaveAccessibleDescription()
  })

  it('with the cash kept, puts the server notes before the rows and names the weight as cash included', () => {
    const NOTE = '현금 목표를 정하지 않아, 적어 둔 현금은 그대로 두고 가진 종목 안에서만 맞췄어요. 종목 옆 비중은 적어 둔 현금까지 넣은 전체에서 차지하는 몫이에요'
    state.rebalance = { data: { ...rebalance, cash_kept: true, cash_known: true, unallocated_pct: 12, notes: [NOTE] } }
    renderPage()
    open(STANDARD_TEXT.rebalance)
    const row = document.querySelector('[data-rebalance-row="AAA"]') as HTMLElement
    const note = screen.getByText(NOTE)
    expect(note.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(row).toHaveTextContent('지금 비중(현금 포함) 70.0%')
    expect(screen.getByText(/종목 목표를 모두 0%로 적어 나누지 못한 몫 12%/)).toBeInTheDocument()
  })
})

describe('both bases of the stop line (ISSUE-121)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  it('says in the summary that the higher of the two prices is used, one line per basis', () => {
    renderPage()
    const box = screen.getByTestId('now-figures')
    expect(within(box).getByText('평균단가보다 15% 아래 (코인 25%)')).toBeInTheDocument()
    expect(within(box).getByText('최근 고점보다 20% 아래 (코인 30%)')).toBeInTheDocument()
    expect(box).toHaveTextContent('손절선은 두 가격 중 높은 쪽이에요. 최근 고점은 지난 60거래일(코인은 60일) 중 가장 높았던 가격이에요.')
  })

  it('leaves the coin part out where coins use the same number', () => {
    const rules = { global: globalRule, crypto: { cut_loss_pct: 15, trailing_drop_pct: null } }
    expect(nowFigures(defaults, rules).find((f) => f.key === 'stop')!.lines).toEqual(['평균단가보다 15% 아래', '최근 고점보다 20% 아래'])
  })

  it("says both bases on every card in the server's two sentences, as sent", () => {
    const d = data('normal')
    const sent = d.presets.map((p) => ({
      ...p,
      summary_ko: '한 종목은 전체의 최대 20%, 산 값보다 15% 내리거나(100만원어치가 85만원) 최근 고점보다 18% 내리면 다시 생각해 보기',
      crypto_summary_ko: '코인은 합쳐서 전체의 최대 30%, 산 값보다 25% 내리거나 최근 고점보다 28% 내리면 다시 생각해 보기',
    }))
    state.presets = { data: { ...d, presets: sent } }
    renderPage()
    for (const name of ['careful', 'normal', 'bold']) {
      expect(card(name)).toHaveTextContent('최근 고점보다 18% 내리면')
      expect(card(name)).toHaveTextContent('최근 고점보다 28% 내리면')
      expect(card(name).textContent?.replace(', 뜻 보기', '')).toContain('손절선')
      expect(card(name)).toHaveTextContent(/은 두 가격 중 높은 쪽이에요\./)
    }
  })
})

describe('what the rebalance says beside the amounts (ISSUE-126, 132)', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  const show = (r: Partial<CoachRebalance>) => {
    state.rebalance = { data: { ...rebalance, ...r } }
    renderPage()
    open(STANDARD_TEXT.rebalance)
  }

  it("puts the server's remark on its own row, as sent, and nothing on a row without one", () => {
    const STOP = '지금 손절선 아래인 종목이에요. 늘리기 전에 손절선부터 확인해 보세요'
    const [first, second] = rebalance.orders
    show({ orders: [{ ...first, note_ko: '한 종목 최대 비중을 넘은 만큼만 줄여요' }, { ...second, side: 'buy', note_ko: STOP }] })
    const row = (symbol: string) => document.querySelector(`[data-rebalance-row="${symbol}"]`) as HTMLElement
    const note = within(row('AAA')).getByTestId('rebalance-row-note')
    expect(note).toHaveTextContent('한 종목 최대 비중을 넘은 만큼만 줄여요')
    expect(note).toHaveClass('text-[13px]')
    expect(within(row('BBB-USD')).getByTestId('rebalance-row-note')).toHaveTextContent(STOP)
    cleanup()
    show({})
    expect(screen.queryByTestId('rebalance-row-note')).toBeNull()
  })

  it('never reads as "all inside" when there is nothing to move but a difference is left', () => {
    const LEFT = '가진 종목 안에서 주식 비중은 목표보다 적게 남아요. 종목마다 보면 목표와 벌어진 정도가 그대로 두는 범위 안이라서예요'
    show({ cash_known: true, orders: [], notes: [LEFT] })
    expect(screen.getByTestId('rebalance-nothing')).toHaveTextContent(`${REBALANCE_TEXT.nothing} ${REBALANCE_TEXT.nothingNote}`)
    // The notes come before the rows that all say 그대로.
    const row = document.querySelector('[data-rebalance-row="AAA"]') as HTMLElement
    expect(row).toHaveTextContent('그대로')
    expect(screen.getByText(LEFT).compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    cleanup()
    // With amounts to move that line is not drawn and the notes follow the rows.
    show({ cash_known: true, notes: [LEFT] })
    expect(screen.queryByTestId('rebalance-nothing')).toBeNull()
    const rowAfter = document.querySelector('[data-rebalance-row="AAA"]') as HTMLElement
    expect(rowAfter.compareDocumentPosition(screen.getByText(LEFT)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('keeps only the line on the kept cash above the rows; the others are one list under them', () => {
    const KEPT = '현금 목표를 정하지 않아, 적어 둔 현금은 그대로 두고 가진 종목 안에서만 맞췄어요. 종목 옆 비중은 적어 둔 현금까지 넣은 전체에서 차지하는 몫이에요'
    const rest = ['줄이고 남은 돈이 현금에 더해져, 현금이 전체의 12.0%가 돼요. 남은 돈을 어디에 넣을지는 정하지 않아요', '수수료·세금·환전 비용은 포함하지 않았습니다.']
    show({ cash_kept: true, cash_known: true, notes: [KEPT, ...rest] })
    expect(screen.getByTestId('rebalance-cash-note')).toHaveTextContent(KEPT)
    expect(screen.getAllByText(KEPT)).toHaveLength(1)
    const list = screen.getByTestId('rebalance-notes')
    for (const n of rest) expect(within(list).getByText(n)).toBeInTheDocument()
    // The server's note already speaks of the fees, so the disclaimer does not say it a second time.
    expect(screen.queryByText('수수료·세금 미포함.')).toBeNull()
    expect(list.textContent?.match(/수수료/g)).toHaveLength(1)
  })
})

describe('one pair of weights per row: now, and after the amounts', () => {
  beforeEach(resetState)
  afterEach(() => cleanup())

  const show = (r: Partial<CoachRebalance>) => {
    state.rebalance = { data: { ...rebalance, ...r } }
    renderPage()
    open(STANDARD_TEXT.rebalance)
  }
  // The weight line alone: the row's other lines hold numbers of their own.
  const weights = (symbol: string) =>
    document.querySelector(`[data-rebalance-row="${symbol}"] [data-figure="${REBALANCE_TEXT.now}"]`)?.textContent
  const [stock, coin] = rebalance.targets
  const [stockOrder, coinOrder] = rebalance.orders

  it('shows where the amount ends, not the target, when the two differ', () => {
    show({
      targets: [stock, { ...coin, target_pct: 2.5, capped: true }],
      after: { weights: [{ symbol: 'AAA', weight_pct: 20 }, { symbol: 'BBB-USD', weight_pct: 4.9 }], cash_krw: 24_000_000, cash_pct: null },
    })
    expect(weights('BBB-USD')).toBe('지금 비중 30.0% → 맞춘 뒤 4.9%')
    expect(document.querySelector('[data-rebalance-row="BBB-USD"]')).not.toHaveTextContent('2.5%')
  })

  it('shows 0% for a holding sold in full, which the server leaves out of the weights after', () => {
    show({ after: { weights: [{ symbol: 'AAA', weight_pct: 20 }], cash_krw: 32_000_000, cash_pct: null } })
    expect(weights('BBB-USD')).toBe('지금 비중 30.0% → 맞춘 뒤 0.0%')
  })

  it("shows only today's weight on a kept row, even when the others' amounts move it", () => {
    show({
      orders: [stockOrder],
      after: { weights: [{ symbol: 'AAA', weight_pct: 20 }, { symbol: 'BBB-USD', weight_pct: 37.6 }], cash_krw: 20_000_000, cash_pct: null },
    })
    expect(weights('AAA')).toBe('지금 비중 70.0% → 맞춘 뒤 20.0%')
    expect(weights('BBB-USD')).toBe('지금 비중 30.0%')
    expect(document.querySelector('[data-rebalance-row="BBB-USD"]')).toHaveTextContent('그대로')
    expect(document.body.textContent).not.toContain('37.6%')
  })

  it("shows today's weight alone, and no leftover, when the server sends nothing on what comes after", () => {
    show({ orders: [stockOrder, coinOrder], after: null })
    expect(weights('AAA')).toBe('지금 비중 70.0%')
    expect(screen.queryByTestId('rebalance-leftover')).toBeNull()
  })

  it('says the money left over only without written cash (a server note says the share then) and when something moves', () => {
    show({})
    expect(screen.getByTestId('rebalance-leftover').textContent).toBe('모두 맞추면 남는 돈 2,400만원')
    cleanup()
    show({ cash_kept: true, cash_known: true, after: { ...rebalance.after!, cash_pct: 50.9 } })
    expect(screen.queryByTestId('rebalance-leftover')).toBeNull()
    expect(document.body.textContent).not.toMatch(/모두 맞추면|50\.9%/)
    expect(weights('AAA')).toBe('지금 비중(현금 포함) 70.0% → 맞춘 뒤 20.0%')
    cleanup()
    show({ orders: [] })
    expect(screen.queryByTestId('rebalance-leftover')).toBeNull()
    expect(weights('AAA')).toBe('지금 비중 70.0%')
  })

  it('finishes the half-sentence reasons, beside the named ones, and says a whole block only once', () => {
    const KEEP = '현금은 목표 비중만큼 남겨 두고'
    const buy = { ...coinOrder, side: 'buy', requested_krw: 8_000_000, realized_pnl_krw_if_sold: null }
    const row = () => document.querySelector('[data-rebalance-row="BBB-USD"]') as HTMLElement
    show({ orders: [{ ...buy, status: 'clipped', reasons: ['cash_target'], labels: [KEEP] }] })
    expect(within(row()).getByText(`더 늘리지 않은 이유: ${KEEP} 계산했어요`)).toBeInTheDocument()
    cleanup()
    show({ orders: [{ ...buy, status: 'clipped', reasons: ['max_order_fraction', 'cash_target'], labels: ['한 번에 살 수 있는 최대 금액', KEEP] }] })
    expect(within(row()).getByText(`더 늘리지 않은 이유: 한 번에 살 수 있는 최대 금액, ${KEEP} 계산했어요`)).toBeInTheDocument()
    cleanup()
    show({ orders: [{ ...buy, status: 'rejected', allowed_krw: 0, approx_qty: 0, reasons: ['cash_target'], labels: [KEEP] }] })
    expect(within(row()).getByText(`늘리기 막힘 (${KEEP} 계산했어요)`)).toBeInTheDocument()
    expect(row()).not.toHaveTextContent(REBALANCE_TEXT.shortOf)
  })

  it('opens with the line on the unwritten cash, and never says "현금 목표 없음" then', () => {
    const CASH = '먼저 세부 조정에 현금을 적어 보세요. 적으면 현금 목표까지 넣어 계산해서 줄이거나 늘릴 금액이 달라져요. 지금은 현금을 빼고 가진 종목 안에서만 맞췄고, 늘릴 금액은 줄인 돈 안에서만 계산했어요'
    show({ notes: [CASH, '수수료·세금·환전 비용은 포함하지 않았습니다.'] })
    const note = screen.getByTestId('rebalance-cash-note')
    expect(note).toHaveTextContent(CASH)
    expect(screen.getAllByText(CASH)).toHaveLength(1)
    const row = document.querySelector('[data-rebalance-row="AAA"]') as HTMLElement
    expect(note.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByText(/목표 비중 주식/).textContent).toBe(
      '목표와 5만큼 벌어지기 전까지는 그대로 둬요 (목표 20%면 15~25%는 그대로). 최대 비중을 넘은 만큼은 차이가 작아도 줄여요. 목표 비중 주식 80% · 코인 20%',
    )
    cleanup()
    // Written down, it is compared or has no target: said either way, and no note is put first.
    show({ cash_known: true, class_targets: { stock: 70, crypto: 20, cash: 10 }, notes: ['수수료·세금·환전 비용은 포함하지 않았습니다.'] })
    expect(screen.getByText(/목표 비중 주식/)).toHaveTextContent('주식 70% · 코인 20% · 현금 10%')
    expect(screen.queryByTestId('rebalance-cash-note')).toBeNull()
  })

  it('opens 세부 조정 at its cash field from that line, only while no cash is written down', () => {
    const scrolled = vi.fn()
    const original = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = scrolled
    try {
      show({})
      expect(fold(STANDARD_TEXT.fineTune).open).toBe(false)
      fireEvent.click(screen.getByRole('button', { name: REBALANCE_TEXT.openCash }))
      expect(fold(STANDARD_TEXT.fineTune).open).toBe(true)
      expect(field('원화 현금 (원)')).toHaveFocus()
      expect(scrolled).toHaveBeenCalledTimes(1)
      cleanup()
      // Kept cash has a first line too, but is already written down.
      show({ cash_kept: true, cash_known: true })
      expect(screen.getByTestId('rebalance-cash-note')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: REBALANCE_TEXT.openCash })).toBeNull()
    } finally {
      Element.prototype.scrollIntoView = original
    }
  })
})
