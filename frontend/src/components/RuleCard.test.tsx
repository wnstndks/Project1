import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RuleCheck, RuleCheckAll } from '../api/client'
import { RULE_HISTORY_MISSING_KO, RULE_SKIPPED_KO } from '../lib/rules'
import type { StandardState } from '../lib/standard'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { RuleCard } from './RuleCard'

// Demo numbers only: a $100 stock bought at $100 and a won coin, nothing from a real account.
const stock: RuleCheck = {
  symbol: 'AAA',
  asset_type: 'stock',
  currency: 'USD',
  status: 'hold',
  label_ko: '그대로 두기',
  chip_ko: '그대로 두기',
  triggers: [
    { code: 'insufficient_history', label_ko: '이력 부족', detail: '확정 봉이 부족해 건너뜀: 60일 평균 가격', kind: 'info' },
  ],
  levels: {
    cut_price: 85,
    cut_loss_price: 85,
    trailing_high: 100,
    trailing_stop_price: 80,
    add_price: 95,
    next_add_step: 1,
    ma_short: 99,
    ma_long: null,
    target_weight_pct: 30,
    risk_amount: 150,
  },
  rule: {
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
    target_weight_pct: 30,
  },
  price: 100,
  avg_cost: 100,
  quantity: 10,
  weight_pct: 12.5,
  weight_includes_cash: false,
  cap_status: 'ok',
  add_steps_done: 0,
  cut_distance_pct: -15,
  add_distance_pct: -5,
  blocked_by: [],
  blocked_labels: [],
  add_cap_krw: null,
  risk_pct_equity: 1.9,
  weight_room_pt: 7.5,
  over_cap_pt: 0,
  // The server's sentence (`strategy/rules.weight_room_ko`): two weights side by side, no "%포인트".
  weight_room_ko: '지금 비중 12.5%예요. 최대 비중은 20%예요',
  below_stop: false,
  stop_basis: 'avg_cost',
  stop_basis_ko: '평균단가 기준',
  notes: ['현금 기록이 없어 추가로 살 수 있는 금액을 확인하지 못했어요'],
  as_of: '2026-10-22',
  bars: 40,
  history_error: null,
  cut_prob_1m: 0.12,
  cut_prob_1m_label: '1개월 뒤 손절선 아래로 끝날 가능성: 낮은 편(10번 중 1~3번)',
  forecast_status: 'ok',
}

const SELL = '팔지 다시 볼 때'

const coin: RuleCheck = {
  ...stock,
  symbol: 'BBB-USD',
  asset_type: 'crypto',
  currency: 'KRW',
  status: 'cut',
  label_ko: '손절선 아래',
  chip_ko: SELL,
  below_stop: true,
  triggers: [{ code: 'cut_loss', label_ko: '손절선 아래', detail: '평균단가 기준: 평균단가보다 26.0% 아래예요(손절선 −25%)', kind: 'cut' }],
  levels: { ...stock.levels, cut_price: 60_000_000, cut_loss_price: 60_000_000, add_price: null, next_add_step: null, risk_amount: 0 },
  price: 59_200_000,
  avg_cost: 80_000_000,
  cut_distance_pct: 1.35,
  add_distance_pct: null,
  blocked_labels: ['한 종목 최대 비중'],
  blocked_by: ['max_position_weight'],
  risk_pct_equity: 0,
  cut_prob_1m_label: null,
  forecast_status: 'not_trained',
  add_steps_done: 2,
}

// A sell review from the trend conditions only, in loss and in profit: the backend words them apart.
const trend: RuleCheck = {
  ...stock,
  symbol: 'DDD',
  status: 'cut',
  label_ko: '60일 평균 아래',
  chip_ko: SELL,
  // The server's sentence (`strategy/rules.py`).
  triggers: [{ code: 'below_ma', label_ko: '60일 평균 아래', detail: '60일 평균 가격 아래로 7거래일째예요 (5거래일 이어지면 알려요)', kind: 'cut', run_days: 7, need_days: 5 }],
}
// Off its recent high: the stop from the high ($90) is above the stop line ($85), so it is the one in use.
const profit: RuleCheck = {
  ...trend,
  symbol: 'EEE',
  label_ko: '고점에서 내려옴',
  triggers: [{ code: 'trailing_stop', label_ko: '고점에서 내려옴', detail: '최근 고점 기준: 최근 60거래일 중 가장 높았던 값 $112.50보다 21.0% 내려왔어요(손절선 −20%)', kind: 'cut' }],
  levels: { ...stock.levels, cut_price: 90, cut_loss_price: 85, trailing_high: 112.5, trailing_stop_price: 90 },
  stop_basis: 'trailing',
  stop_basis_ko: '최근 고점 기준',
  cut_distance_pct: -10,
}
// In a loss and under the stop from the recent high (higher than the average-cost one): the
// server says below_stop, so the chip is the amber "손절선 아래" though cut_loss did not fire.
const lossUnderHigh: RuleCheck = {
  ...profit,
  symbol: 'GGG',
  label_ko: '손절선 아래',
  below_stop: true,
  avg_cost: 120,
  price: 88,
  triggers: [{ code: 'trailing_stop', label_ko: '손절선 아래', detail: '최근 고점 기준: 최근 60거래일 중 가장 높았던 값 $112.50보다 21.8% 내려왔어요(손절선 −20%)', kind: 'cut' }],
  cut_distance_pct: 2.3,
}
// Over its one-stock cap: the backend clips the room at 0 and says the excess in its own words.
const overCap: RuleCheck = {
  ...stock,
  symbol: 'FFF',
  weight_pct: 23,
  weight_room_pt: 0,
  cap_status: 'over',
  over_cap_pt: 3,
  weight_room_ko: '지금 비중 23.0%예요. 최대 비중 20%보다 많아요',
}
// In profit (bought at 100, now 119) and under the stop from the recent high (150 − 20% = 120):
// the server says not below_stop, so the chip is the grey "고점에서 내려옴" (ISSUE-073).
const profitUnderHigh: RuleCheck = {
  ...profit,
  symbol: 'HHH',
  below_stop: false,
  avg_cost: 100,
  price: 119,
  triggers: [{ code: 'trailing_stop', label_ko: '고점에서 내려옴', detail: '최근 고점 기준: 최근 60거래일 중 가장 높았던 값 $150.00보다 20.7% 내려왔어요(손절선 −20%)', kind: 'cut' }],
  levels: { ...stock.levels, cut_price: 120, cut_loss_price: 85, trailing_high: 150, trailing_stop_price: 120, risk_amount: 0 },
  cut_distance_pct: 0.84,
  risk_pct_equity: 0,
}

const data: RuleCheckAll = {
  checks: [stock, coin, trend, profit, overCap, lossUnderHigh, profitUnderHigh],
  skipped: [{ symbol: 'CCC', reason: 'avg_cost and price must be positive numbers' }],
  total_risk_pct_equity: 1.9,
  total_risk_left_out: 2,
  kill_switch: { tripped: false, reason_code: null, detail: '', since: null },
  live_trading: false,
  labels: {
    status: { cut: SELL, add: '더 살지 볼 때', hold: '그대로 두기' },
    block: {},
    prob_caveat: '기간이 끝나는 날의 종가 기준이에요. 기간 중간에 잠깐 그 아래로 내려갔다가 다시 올라오는 경우는 이보다 더 자주 있어요',
  },
  settings_notes: [],
  checked_at: '2026-10-23T01:00:00',
}

// `GET /api/coach/presets`' `saved` (D-040): a saved standard unless a test says otherwise.
const standard: { state: StandardState } = { state: { saved: true, defaultLabel: '보통' } }

vi.mock('../api/hooks', () => ({
  useRuleCheck: () => ({ data, error: null }),
  useStandardState: () => standard.state,
}))

function renderCard(symbol: string, fx?: number) {
  return render(
    <MemoryRouter>
      <RuleCard symbol={symbol} fx={fx} />
    </MemoryRouter>,
  )
}

describe('RuleCard', () => {
  // No vitest globals, so Testing Library cannot auto-unmount between tests.
  afterEach(() => cleanup())

  it('shows a dollar position in dollars first with the won view small, and distances', () => {
    renderCard('AAA', 1400)
    // The chip says it once; the label beside it would only repeat "관망".
    expect(screen.getAllByText('그대로 두기')).toHaveLength(1)
    expect(screen.getByText('그대로 두기')).toHaveClass('rounded-md', 'bg-fill')
    expect(screen.getByText('$85.00')).toBeInTheDocument()
    expect(screen.getByText('119,000원')).toBeInTheDocument()
    expect(screen.getByText('손절선까지 −15.0%')).toBeInTheDocument()
    expect(screen.getByText('평균단가 기준 · 평균단가보다 15% 아래')).toBeInTheDocument()
    // The stop not in use ($80 from the recent high) is folded, not a second row beside it.
    const fold = screen.getByText('다른 손절선 보기').closest('details') as HTMLElement
    expect(fold).not.toHaveAttribute('open')
    expect(within(fold).getByText('최근 고점 기준 손절선')).toBeInTheDocument()
    expect(within(fold).getByText('$80.00')).toBeInTheDocument()
    expect(screen.getAllByText('$80.00')).toHaveLength(1)
    // Plain words for a beginner: no 추매, 회차, 20일선 or 이동평균, and the glossary cards on the names.
    // (A Term is drawn as plain text until the glossary card arrives, so these look for the words.)
    expect(screen.getByText('다음 추가 매수 가격')).toBeInTheDocument()
    expect(screen.getByText('다음 추가 매수 가격까지 −5.0%')).toBeInTheDocument()
    expect(screen.getByText('$95.00')).toBeInTheDocument()
    expect(screen.getByText('추가 매수 1/2번째 · 평균단가보다 5% 낮을 때 · 20일 평균 가격 위일 때만')).toBeInTheDocument()
    // One figure, one name per row: the two averages are two rows (ISSUE-100, split at 390px).
    expect(screen.getByText('20일 평균 가격', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByText('60일 평균 가격')).toBeInTheDocument()
    expect(screen.queryByText(/20일 평균 가격 · 60일 평균 가격/)).toBeNull()
    const card = document.body.textContent ?? ''
    expect(card).not.toMatch(/일선|이동평균|회차|추매가/)
    expect(screen.getByText('가격 기록 부족')).toBeInTheDocument()
    expect(screen.getByText('지금 비중 12.5%예요. 최대 비중은 20%예요')).toBeInTheDocument()
    // Loss at the stop: $150 × 1400 = 210,000원 → 21만원, and the share of equity.
    expect(screen.getByText(/약 21만원/)).toBeInTheDocument()
    // Home's name for the whole, "총 자산" (ISSUE-106).
    expect(screen.getByText('총 자산의 1.9%')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/총자산/)
  })

  it('uses the backend probability text with its caveat and lists notes and the link', () => {
    renderCard('AAA', 1400)
    // The server's interval sentence and caveat as they are; no number or multiplier added here.
    const prob = screen.getByText(/1개월 뒤 손절선 아래로 끝날 가능성: 낮은 편\(10번 중 1~3번\) \(범위 예측 기준, 참고\)\. 기간이 끝나는 날의 종가 기준이에요/)
    expect(prob.textContent).not.toMatch(/두 배|\d+%/)
    expect(document.body.textContent).not.toContain('두 배')
    expect(screen.getByText('없음')).toBeInTheDocument() // no fired condition
    expect(screen.getByText('이력 부족')).toBeInTheDocument()
    expect(screen.getByText('현금 기록이 없어 추가로 살 수 있는 금액을 확인하지 못했어요')).toBeInTheDocument()
    // Named after where it goes, like every link to "내 기준" (ISSUE-098).
    expect(screen.getByRole('link', { name: '기준 바꾸기 ›' })).toHaveAttribute('href', '/my-standard')
    expect(screen.getByText(/이 카드는 예측이 아니라 내가 정한 규칙의 결과예요/)).toBeInTheDocument()
    // "Not advice" is the page footer's, once per screen: not repeated in the card.
    expect(document.body.textContent).not.toContain('투자 조언')
    // The won figures beside a dollar position are today's-rate conversions, and the card says so.
    expect(screen.getByText(/달러 종목의 원화 금액은 오늘 환율로 환산했습니다/)).toBeInTheDocument()
  })

  it('shows a won coin in won only, the fired condition, the block and the missing forecast', () => {
    renderCard('BBB-USD', 1400)
    // Past the stop line: the chip says so in the warning tone, and no label repeats it beside the
    // chip; the fired condition below uses the very same words (one name per thing).
    const [chip, fired] = screen.getAllByText('손절선 아래')
    expect(chip).toHaveClass('rounded-md', 'text-warn')
    expect(fired.closest('li')).toHaveTextContent('평균단가 기준: 평균단가보다 26.0% 아래예요(손절선 −25%)')
    expect(screen.getAllByText('손절선 아래')).toHaveLength(2)
    expect(screen.queryByText(SELL)).toBeNull()
    expect(screen.getAllByText('60,000,000원').length).toBeGreaterThan(0)
    expect(screen.queryByText(/\$/)).toBeNull()
    expect(screen.getByText('이미 손절선 이하')).toBeInTheDocument()
    // Already under the stop the backend counts no further loss: the row says where the price is, not "약 0원".
    expect(screen.getByText('이미 손절선 아래예요')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/약 0원|약 0\b/)
    expect(screen.getByText('기준에 정한 2번을 다 채웠어요')).toBeInTheDocument()
    expect(screen.getByText('지금까지 2번 더 샀어요')).toBeInTheDocument()
    expect(screen.getByText('추가 매수 보류: 한 종목 최대 비중')).toBeInTheDocument()
    expect(screen.getByText(/예측 모델이 아직 학습되지 않아/)).toBeInTheDocument()
    // A won position has no conversion, so no rate note.
    expect(screen.queryByText(/오늘 환율로 환산/)).toBeNull()
  })

  it("words a trend review by the backend's label on a gray chip, never the same words twice", () => {
    renderCard('DDD', 1400)
    const chip = document.querySelector('span.rounded-md') as HTMLElement
    expect(chip).toHaveTextContent('60일 평균 아래')
    expect(chip).toHaveClass('bg-fill', 'text-ink-2')
    // The label is the chip's words exactly, so nothing is printed beside it; the one-size sell words never show.
    expect(document.querySelector('span.text-\\[15px\\]')).toBeNull()
    expect(screen.queryByText(SELL)).toBeNull()
    cleanup()
    renderCard('EEE', 1400)
    expect(document.querySelector('span.rounded-md')).toHaveTextContent('고점에서 내려옴')
    expect(document.querySelector('span.text-\\[15px\\]')).toBeNull()
  })

  it('shows the stop line the backend uses, the higher one, and folds the other', () => {
    renderCard('EEE', 1400)
    // In use: the stop from the recent high ($90 > $85).
    expect(screen.getByText('최근 고점 기준 · 최근 60거래일 중 가장 높았던 값 $112.50보다 20% 아래')).toBeInTheDocument()
    expect(screen.getByText('손절선까지 −10.0%')).toBeInTheDocument()
    const fold = screen.getByText('다른 손절선 보기').closest('details') as HTMLElement
    expect(within(fold).getByText('평균단가 기준 손절선')).toBeInTheDocument()
    expect(within(fold).getByText('$85.00')).toBeInTheDocument()
    expect(within(fold).getByText(/지금은 쓰지 않아요/)).toBeInTheDocument()
  })

  it('makes the chip amber "손절선 아래" from below_stop alone, under the stop from the recent high', () => {
    renderCard('GGG', 1400)
    const [chip, fired] = screen.getAllByText('손절선 아래')
    expect(chip).toHaveClass('rounded-md', 'bg-warn-soft', 'text-warn')
    // The fired condition says the same words as the chip, never "고점 대비 하락".
    expect(fired.closest('li')).toHaveTextContent(/최근 고점 기준: 최근 60거래일/)
    expect(document.body.textContent).not.toMatch(/고점 대비 하락|손절선 도달/)
    expect(screen.getByText(/^최근 고점 기준 · /)).toBeInTheDocument()
  })

  it("says a holding over the one-stock cap in the server's words, the two weights side by side", () => {
    renderCard('FFF', 1400)
    expect(screen.getByText('지금 비중 23.0%예요. 최대 비중 20%보다 많아요')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/포인트/)
  })

  it('reports a skipped symbol in plain words, never the engine reason (ISSUE-084)', () => {
    renderCard('CCC')
    expect(screen.getByText(RULE_SKIPPED_KO)).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('avg_cost')
    // Held, though its rules could not be checked: the before-buy check is still one tap away.
    expect(screen.getByRole('link', { name: '더 사기 전에 확인 ›' })).toHaveAttribute('href', '/pretrade?symbol=CCC')
  })

  it('links to the before-buy check with the symbol filled in, the short name for a coin', () => {
    renderCard('AAA', 1400)
    const link = screen.getByRole('link', { name: '더 사기 전에 확인 ›' })
    expect(link).toHaveAttribute('href', '/pretrade?symbol=AAA')
    // A way on, not a status: ink, never the accent that is also the loss colour.
    expect(link.className).not.toMatch(/text-(accent|gain|loss|warn)/)
    cleanup()
    renderCard('BBB-USD', 1400)
    expect(screen.getByRole('link', { name: '더 사기 전에 확인 ›' })).toHaveAttribute('href', '/pretrade?symbol=BBB')
  })

  it('drops "더" from the link for a symbol that is not held yet', () => {
    renderCard('ZZZ')
    expect(screen.getByText('이 종목은 기준으로 점검한 결과가 없어요.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '사기 전에 확인 ›' })).toHaveAttribute('href', '/pretrade?symbol=ZZZ')
    expect(screen.queryByRole('link', { name: '더 사기 전에 확인 ›' })).toBeNull()
  })

  it('says "고점에서 내려옴", never "이미 손절선 아래", for a holding in profit under the stop from its high (ISSUE-073)', () => {
    renderCard('HHH', 1400)
    const chip = document.querySelector('span.rounded-md') as HTMLElement
    expect(chip).toHaveTextContent('고점에서 내려옴')
    expect(chip).toHaveClass('bg-fill', 'text-ink-2')
    // The loss row and the stop line's note use the chip's words, in grey.
    const loss = screen.getByText('고점에서 내려옴 · 아직 평균단가보다 위예요')
    expect(loss).toHaveClass('text-ink-2')
    expect(document.body.textContent).not.toMatch(/이미 손절선 (아래|이하)/)
    // A holding the server calls below_stop still says it.
    cleanup()
    renderCard('GGG', 1400)
    expect(screen.getByText('이미 손절선 아래예요')).toBeInTheDocument()
  })

  it('counts the days before the recent high in calendar days for a coin, trading days for a stock (ISSUE-075)', () => {
    renderCard('BBB-USD', 1400)
    const fold = screen.getByText('다른 손절선 보기').closest('details') as HTMLElement
    expect(within(fold).getByText(/최근 60일 중 가장 높았던 값/)).toBeInTheDocument()
    expect(fold.textContent).not.toContain('거래일')
    cleanup()
    renderCard('AAA', 1400)
    const stockFold = screen.getByText('다른 손절선 보기').closest('details') as HTMLElement
    expect(within(stockFold).getByText(/최근 60거래일 중 가장 높았던 값/)).toBeInTheDocument()
  })

  it('names the default standard, never "내가 정한", before one was chosen, and nobody while unknown (D-040)', () => {
    try {
      standard.state = { saved: false, defaultLabel: '보통' }
      renderCard('AAA', 1400)
      expect(screen.getByText(/이 카드는 예측이 아니라 기본 기준\(보통\)으로 점검한 결과예요/)).toBeInTheDocument()
      expect(screen.getByText('그대로 두기')).toHaveAttribute('title', '기본 기준(보통)으로 점검한 결과예요. 예측이 아닙니다.')
      expect(document.body.textContent).not.toContain('내가 정한')
      cleanup()
      standard.state = { saved: null, defaultLabel: '보통' }
      renderCard('AAA', 1400)
      expect(screen.getByText(/이 카드는 예측이 아니라 정해 둔 손절·추가 매수 기준의 결과예요/)).toBeInTheDocument()
      expect(screen.getByText('그대로 두기')).toHaveAttribute('title', '기준으로 점검한 결과예요. 예측이 아닙니다.')
      expect(document.body.textContent).not.toContain('내가 정한')
      cleanup()
      standard.state = { saved: true, defaultLabel: '보통' }
      renderCard('AAA', 1400)
      expect(screen.getByText('그대로 두기')).toHaveAttribute('title', '내가 정한 규칙의 점검 결과예요. 예측이 아닙니다.')
    } finally {
      standard.state = { saved: true, defaultLabel: '보통' }
    }
  })
})

describe('RuleCard problem lines (ISSUE-084)', () => {
  afterEach(() => cleanup())

  it("shows the server's plain history sentence, and a fixed line instead of an old raw one", () => {
    const plain = '지난 시세를 지금 받지 못해 지금 가격으로만 점검했어요. 잠시 뒤 다시 확인해 주세요.'
    data.checks.push({ ...stock, symbol: 'YYY', history_error: plain }, { ...stock, symbol: 'ZZZ', history_error: 'KRW-ZZZ: 시세를 받지 못했습니다 (MarketDataError)' })
    try {
      renderCard('YYY')
      expect(screen.getByText(plain)).toBeInTheDocument()
      cleanup()
      renderCard('ZZZ')
      expect(screen.getByText(RULE_HISTORY_MISSING_KO)).toBeInTheDocument()
      expect(document.body.textContent).not.toMatch(/MarketDataError|KRW-ZZZ/)
    } finally {
      data.checks.splice(-2, 2)
    }
  })

  it('claims no rule as the reader\'s own on the asset page card before a standard was chosen (ISSUE-081)', () => {
    try {
      standard.state = { saved: false, defaultLabel: '보통' }
      for (const symbol of ['AAA', 'BBB-USD', 'DDD', 'CCC']) {
        renderCard(symbol, 1400)
        expect(ownStandardClaims(document.body.textContent ?? ''), symbol).toEqual([])
        cleanup()
      }
    } finally {
      standard.state = { saved: true, defaultLabel: '보통' }
    }
  })
})

describe('RuleCard: what is put forward (ISSUE-097 d, ISSUE-100)', () => {
  afterEach(() => cleanup())
  const rowNames = () => Array.from(document.querySelectorAll('dl > div > dt'), (dt) => dt.textContent ?? '')
  const inFold = (el: Element) => el.closest('details') !== null

  it('under the stop line, keeps the next add-on price out of the first rows and in a fold', () => {
    renderCard('BBB-USD', 1400)
    const addName = screen.getByText('다음 추가 매수 가격', { selector: 'dt *, dt' })
    expect(inFold(addName)).toBe(true)
    expect(screen.getByText('다음 추가 매수 가격 보기')).toBeInTheDocument()
    cleanup()
    // Above the stop line it stays a first row.
    renderCard('AAA', 1400)
    expect(inFold(screen.getByText('다음 추가 매수 가격', { selector: 'dt *, dt' }))).toBe(false)
    expect(screen.queryByText('다음 추가 매수 가격 보기')).toBeNull()
  })

  it('folds the forecast line with "참고만" unless the forecast leads', () => {
    renderCard('AAA', 1400)
    const prob = screen.getByTestId('prob-no-edge')
    expect(inFold(prob)).toBe(true)
    expect(prob).toHaveTextContent('예측은 아직 못 미더워요(우위 없음). 참고로만 보세요.')
    expect(screen.getByText('예측으로 본 손절선 가능성 (참고만)')).toBeInTheDocument()
    cleanup()
    render(
      <MemoryRouter>
        <RuleCard symbol="AAA" fx={1400} forecastTrusted />
      </MemoryRouter>,
    )
    expect(screen.queryByTestId('prob-no-edge')).toBeNull()
    expect(inFold(screen.getByText(/1개월 뒤 손절선 아래로 끝날 가능성/))).toBe(false)
  })

  it('says the 60-day condition in the server’s plain words, as sent: how many days under, and when it is told', () => {
    renderCard('DDD', 1400)
    expect(screen.getByText('60일 평균 가격 아래로 7거래일째예요 (5거래일 이어지면 알려요)')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/\(기준 5/)
  })

  it('gives each average its own row and keeps the one-stock cap name whole above its sentence', () => {
    renderCard('AAA', 1400)
    expect(rowNames()).toContain('20일 평균 가격')
    expect(rowNames().some((n) => n.startsWith('60일 평균 가격'))).toBe(true)
    const cap = screen.getByTestId('cap-room')
    expect(cap.querySelector('dt')).toHaveClass('whitespace-nowrap')
    expect(cap.querySelector('dd')).toHaveTextContent('지금 비중 12.5%예요. 최대 비중은 20%예요')
  })

  it('names the holdings alone for the loss share once cash is written down (ISSUE-125)', () => {
    const sentence = '현금까지 넣은 전체의 12.5%예요. 최대 비중은 20%예요'
    data.checks.push({ ...stock, symbol: 'YYY', weight_includes_cash: true, weight_room_ko: sentence })
    try {
      renderCard('YYY', 1400)
      expect(screen.getByText(sentence)).toBeInTheDocument()
      expect(screen.getByText('현금을 뺀 가진 종목의 1.9%')).toBeInTheDocument()
      expect(document.body.textContent).not.toContain('총 자산의')
    } finally {
      data.checks.pop()
    }
  })

  it('never holds an add-on back by its own look at the weight: only the server reasons do (ISSUE-127)', () => {
    // Close to the cap, and even over it, with no reason sent: nothing is said.
    for (const weight of [19.3, 23]) {
      data.checks.push({ ...stock, symbol: 'ZZZ', weight_pct: weight, weight_room_pt: 0, blocked_by: [], blocked_labels: [] })
      try {
        renderCard('ZZZ', 1400)
        expect(document.body.textContent).not.toContain('추가 매수 보류')
      } finally {
        data.checks.pop()
        cleanup()
      }
    }
  })

  it('says as sent that the coins’ cap together holds a coin back, the chip staying "그대로 두기" (ISSUE-136)', () => {
    // At its next add-on price, under its own cap, but the coins together are at theirs: the
    // server sends `hold` (it was `add`) with this reason.
    data.checks.push({
      ...stock,
      symbol: 'ETH-USD',
      asset_type: 'crypto',
      status: 'hold',
      label_ko: '그대로 두기',
      chip_ko: '그대로 두기',
      triggers: [{ code: 'add_step', label_ko: '추가 매수 1번째 가격에 왔어요', detail: '평균단가 대비 −11.0% (기준 −10%)', kind: 'add' }],
      blocked_by: ['max_crypto_weight'],
      blocked_labels: ['코인 전체 최대 비중'],
    })
    try {
      renderCard('ETH-USD', 1400)
      expect(screen.getByText('추가 매수 보류: 코인 전체 최대 비중')).toBeInTheDocument()
      expect(screen.getByText('그대로 두기')).toBeInTheDocument()
      expect(screen.getByText('추가 매수 1번째 가격에 왔어요')).toBeInTheDocument()
      expect(document.body.textContent).not.toMatch(/더 살지 볼 때|max_crypto_weight/)
    } finally {
      data.checks.pop()
    }
  })
})
