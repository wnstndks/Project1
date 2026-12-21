import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession, Pretrade as PretradeResult } from '../api/client'
import { ApiError } from '../api/errors'
import { ERROR_TEXT } from '../lib/errorText'
import { SessionProvider } from '../lib/session'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { Pretrade } from './Pretrade'

// Synthetic values only (public repo): AAA is a stock already held, BBB a coin, and the buy is
// 1,000,000 won. No cash is on record, so the cash line cannot be checked. Both asset classes were
// outside their band before the buy and end nearer their target; the buy itself takes AAA over its
// cap and the stop-line total close to its cap.
const moved = { already_outside: false } as const
const result: PretradeResult = {
  as_of: '2026-10-16',
  symbol: 'AAA',
  asset_class: 'stock',
  currency: 'USD',
  buy_krw: 1_000_000,
  price: 100,
  price_krw: 135_000,
  approx_qty: 7.4074,
  usd_krw: 1350,
  is_new_symbol: false,
  holdings_after: 2,
  policy_set: true,
  cash_known: false,
  cash_as_of: null,
  cash_stale: false,
  equity_before_krw: 9_000_000,
  equity_after_krw: 10_000_000,
  invested_before_krw: 9_000_000,
  invested_after_krw: 10_000_000,
  new_money_krw: 1_000_000,
  buy_pct_equity: 10,
  weight_before_pct: 15,
  weight_after_pct: 23.4,
  cap_pct: 20,
  room_krw: 500_000,
  room_after_krw: -500_000,
  room_withheld: null,
  room_withheld_ko: null,
  crypto_before_pct: 30,
  crypto_after_pct: 27,
  crypto_cap_pct: 30,
  crypto_room_krw: 0,
  crypto_room_after_krw: 300_000,
  usd_before_pct: 70,
  usd_after_pct: 73,
  classes: [
    { asset_class: 'stock', label_ko: '주식', before_pct: 70, after_pct: 73, target_pct: 80, drift_pt: -7, within_band: false },
    { asset_class: 'crypto', label_ko: '코인', before_pct: 30, after_pct: 27, target_pct: 20, drift_pt: 7, within_band: false },
  ],
  band_pt: 5,
  cut_loss_pct: 10,
  buy_risk_krw: 100_000,
  buy_risk_basis: 'rule_check',
  below_stop_before: false,
  stop_price_before: 90,
  stop_price_after: 90,
  total_risk_before_pct: 6.5,
  total_risk_after_pct: 7.6,
  total_risk_cap_pct: 8,
  total_risk_left_out: 0,
  cash_before_krw: null,
  cash_after_krw: null,
  cash_shortfall_krw: null,
  checks: [
    { ...moved, code: 'position_cap', subject: 'AAA', status: 'over', status_label_ko: '기준 넘음', status_before: 'ok', effect: 'worse', effect_label_ko: '이 매수로 비중이 커져요', label_ko: '한 종목 최대 비중', detail_ko: 'AAA 사면 비중 23.4% · 최대 20% (지금 15.0%) · 최대 비중 안에서 살 수 있는 금액 500,000원보다 500,000원 많음 · 이 매수로 기준을 넘어요', value: 23.4, limit: 20 },
    { ...moved, code: 'crypto_cap', subject: 'crypto', status: 'ok', status_label_ko: '기준 안', status_before: 'warn', effect: 'better', effect_label_ko: '이 매수로 코인 전체 비중이 작아져요', label_ko: '코인 전체 최대 비중', detail_ko: '코인 전체 사면 27.0% · 최대 30% (지금 30.0%)', value: 27, limit: 30 },
    // The engine's shape: outside the band after the buy is always "over"; nearer the target is
    // `effect: 'better'` and the sentence's tail.
    { code: 'class_drift', subject: 'stock', status: 'over', status_label_ko: '기준 넘음', status_before: 'over', effect: 'better', effect_label_ko: '이 매수로 목표 비중에 가까워져요', already_outside: true, label_ko: '주식·코인·현금 목표 비중', detail_ko: '주식 사면 73.0%로 목표 80.0%보다 적어요 (지금 70.0%) · 사기 전부터 기준 밖이지만, 이 매수로 기준에 가까워져요', value: 73, limit: 80 },
    { code: 'class_drift', subject: 'crypto', status: 'over', status_label_ko: '기준 넘음', status_before: 'over', effect: 'better', effect_label_ko: '이 매수로 목표 비중에 가까워져요', already_outside: true, label_ko: '주식·코인·현금 목표 비중', detail_ko: '코인 사면 27.0%로 목표 20.0%보다 많아요 (지금 30.0%) · 사기 전부터 기준 밖이지만, 이 매수로 기준에 가까워져요', value: 27, limit: 20 },
    { ...moved, code: 'total_risk', subject: null, status: 'warn', status_label_ko: '기준 가까움', status_before: 'ok', effect: 'worse', effect_label_ko: '이 매수로 기준에서 멀어짐', label_ko: '손절선 손실 한도', detail_ko: '모든 손절선이 닿으면 보유 평가액의 7.6% · 한도 8% (지금 6.5%, 이 매수분이 손절선까지 내리면 100,000원)', value: 7.6, limit: 8 },
    { ...moved, code: 'cash', subject: null, status: 'unknown', status_label_ko: '확인 못 함', status_before: 'unknown', effect: 'unknown', effect_label_ko: '확인 못 함', label_ko: '현금', detail_ko: '현금을 적지 않아 확인할 수 없어요', value: 1_000_000, limit: null },
  ],
  status: 'over',
  status_label_ko: '기준 넘음',
  counts: { over: 3, warn: 1, unknown: 1, ok: 1 },
  status_from_buy: 'over',
  status_from_buy_label_ko: '기준 넘음',
  already_outside: 2,
  headline_ko: '점검 기준과 산 뒤 모습의 차이예요. 예측이 아니고, 주문은 내지 않습니다.',
  caveats: [
    '손절선 손실은 종목 화면의 손절선과 같은 기준(가진 종목 평가액 대비)이에요. 처음 사는 종목이라 이 매수분은 매수 금액 × 손절선 10%로 계산했고, 최근 고점 때문에 손절선이 더 높으면 실제 손실은 이보다 작아요',
    '현금을 적지 않아 매수 금액을 새로 넣는 돈으로 보고 계산했어요(산 뒤 전체 = 가진 종목의 지금 가치 + 매수 금액)',
    '투자 조언이 아닙니다. 수수료·세금 미포함.',
  ],
  line_notes_ko: {},
  // The server's sentences, synthetic: shown as given.
  price_facts: {
    usable: true,
    reason_ko: null,
    as_of: '2026-10-15',
    change_rows: 20,
    chasing: true,
    sentences_ko: [
      '최근 20거래일 동안 18.0% 올랐어요.',
      '지금 가격은 지난 1년 중 가장 높았던 때보다 3.0% 아래예요.',
      '지난 1년 중 가장 크게 떨어졌을 때(−32.0%)였다면 1,000,000원이 680,000원이 됐을 거예요.',
      '최근 20거래일 동안 15%보다 많이 오른 뒤에 사는 것은 습관 점검의 "급등 뒤 매수"에 해당해요.',
    ],
    caveats_ko: ['지난 종가로 계산한 사실이에요. 과거는 미래를 보장하지 않습니다.'],
  },
  disclaimer_ko: '투자 조언이 아닙니다. 수수료·세금 미포함.',
  checked_at: '2026-10-16T01:00:00',
}

/** The same check with cash on record and a buy too small to move the coin total. */
const withCash: PretradeResult = {
  ...result,
  cash_known: true,
  cash_as_of: '2026-10-10',
  cash_before_krw: 3_000_000,
  cash_after_krw: 2_000_000,
  cash_shortfall_krw: 0,
  checks: result.checks.map((c) =>
    c.code === 'cash'
      ? { ...c, status: 'ok', status_label_ko: '기준 안', status_before: 'ok', effect: 'same', effect_label_ko: '이 매수로 달라지지 않음', detail_ko: '현금 3,000,000원 → 사면 2,000,000원', limit: 3_000_000 }
      : c.code === 'crypto_cap'
        ? { ...c, status: 'warn', status_label_ko: '기준 가까움', status_before: 'warn', effect: 'same', effect_label_ko: '이 매수로 달라지지 않음', detail_ko: '코인 전체 사면 28.0% · 최대 30% (지금 28.0%)', value: 28 }
        : c,
  ),
  counts: { over: 3, warn: 2, unknown: 0, ok: 1 },
}

/**
 * A held AAA already under its stop line, in the server's shape since ISSUE-097: the `below_stop`
 * line is "기준 넘음" and made worse by the buy (so it is `status_from_buy`), the stop-line total is
 * "확인 못 함" (that holding's loss is past its line), and the room is withheld with one sentence.
 * "이미 손절선 아래" has no figure, only the server's sentence with the won prices.
 */
const BELOW_STOP_SENTENCE =
  '이미 손절선 아래예요(현재가 120,000원 · 손절선 121,500원, 평균단가 기준). 손절선 아래에서 더 사면, 가격이 더 내려갈 때 잃는 돈도 커져요. 이미 손절선을 지나 이 매수로 늘어나는 손실은 숫자로 셀 수 없어요'
const ROOM_WITHHELD_SENTENCE = '이미 손절선 아래라 더 넣을 수 있는 돈을 계산하지 않아요'
const belowStop: PretradeResult = {
  ...withCash,
  below_stop_before: true,
  total_risk_left_out: 1,
  buy_risk_krw: null,
  room_krw: null,
  room_after_krw: null,
  room_withheld: 'below_stop',
  room_withheld_ko: ROOM_WITHHELD_SENTENCE,
  status: 'over',
  status_label_ko: '기준 넘음',
  status_from_buy: 'over',
  status_from_buy_label_ko: '기준 넘음',
  checks: [
    { ...moved, code: 'position_cap', subject: 'AAA', status: 'ok', status_label_ko: '기준 안', status_before: 'ok', effect: 'worse', effect_label_ko: '이 매수로 이 종목 비중이 커져요', label_ko: '한 종목 최대 비중', detail_ko: 'AAA 사면 비중 12.0% · 최대 20% (지금 5.0%) · 이미 손절선 아래라 더 넣을 수 있는 돈을 계산하지 않아요', value: 12, limit: 20 },
    { ...moved, code: 'total_risk', subject: null, status: 'unknown', status_label_ko: '확인 못 함', status_before: 'unknown', effect: 'unknown', effect_label_ko: '확인 못 함', label_ko: '손절선 손실 한도', detail_ko: '손절선 아래 종목 1개는 이미 손절선을 지나 이 합계에 넣지 못했어요. 나머지 종목만 세어, 가진 종목 평가액의 2.0% · 한도 8%', value: null, limit: 8 },
    { ...moved, code: 'below_stop', subject: 'AAA', status: 'over', status_label_ko: '기준 넘음', status_before: 'over', effect: 'worse', effect_label_ko: '이 매수로 손절선 아래에 있는 돈이 늘어나요', label_ko: '이미 손절선 아래', detail_ko: BELOW_STOP_SENTENCE, value: null, limit: null },
    { ...moved, code: 'cash', subject: null, status: 'ok', status_label_ko: '기준 안', status_before: 'ok', effect: 'same', effect_label_ko: '이 매수로 달라지지 않음', label_ko: '현금', detail_ko: '현금 3,000,000원 → 사면 2,000,000원', value: 1_000_000, limit: 3_000_000 },
  ],
  counts: { over: 1, warn: 0, unknown: 1, ok: 2 },
  already_outside: 0,
}

type Query = { data?: PretradeResult; error?: unknown; isPlaceholderData?: boolean }
const refetch = vi.fn()
const state: {
  holdings: { symbol: string }[] | undefined
  query: Query
  asked: [string | undefined, number | undefined][]
  /** Whether the user chose a standard of their own (`GET /api/coach/presets` → `saved`). */
  saved: boolean | null
} = { holdings: undefined, query: {}, asked: [], saved: true }

vi.mock('../api/hooks', () => ({
  useHoldings: () => ({ data: state.holdings }),
  useStandardState: () => ({ saved: state.saved, defaultLabel: '보통' }),
  usePretrade: (symbol: string | undefined, amountKrw: number | undefined) => {
    state.asked.push([symbol, amountKrw])
    // Like the real hook: nothing comes back until both inputs are there.
    const on = symbol !== undefined && amountKrw !== undefined
    return { data: undefined, error: null, isPlaceholderData: false, ...(on ? state.query : {}), refetch }
  },
}))

const demoSession: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }

function renderPage(path = '/pretrade', session: AuthSession | null = null) {
  return render(
    <SessionProvider value={session}>
      <MemoryRouter initialEntries={[path]}>
        <Pretrade />
      </MemoryRouter>
    </SessionProvider>,
  )
}

const symbolInput = () => screen.getByLabelText('종목') as HTMLInputElement
const amountInput = () => screen.getByLabelText('넣을 금액 (원)') as HTMLInputElement
const confirm = () => screen.getByRole('button', { name: '확인' })
const lastAsked = () => state.asked[state.asked.length - 1]
const MOVED = '이 매수로 달라지는 것'
/** The first screen of the result: the chip, the sentence about this buy and its one reason. */
const movedBlock = () => screen.getByRole('region', { name: MOVED })
/** Inside 자세히 보기: every line the buy moves. */
const movedList = () => screen.getByRole('region', { name: /^이 매수로 달라지는 것 \d+개( 더)?$/ })
/** The one fold that holds everything but the first screen. */
const moreFold = () => screen.getByText(/^자세히 보기/).closest('details') as HTMLDetailsElement
const group = (name: string) => screen.getByRole('region', { name })
const rowsOf = (el: HTMLElement) => within(el).getAllByRole('listitem')
const BANNED = /추천|사세요|파세요|오를|예상 수익/

beforeEach(() => {
  refetch.mockClear()
  state.holdings = [{ symbol: 'AAA' }, { symbol: 'BBB-USD' }]
  state.query = { data: result }
  state.asked = []
  state.saved = true
})
afterEach(cleanup)

describe('사기 전 확인: the form', () => {
  it('opens empty: says what it is in one line, asks nothing, and offers the held symbols', () => {
    renderPage()
    expect(screen.getByRole('heading', { name: '사기 전 확인' })).toBeInTheDocument()
    const intro = screen.getByRole('heading', { name: '사기 전 확인' }).nextElementSibling!
    expect(intro.textContent?.replace(/, 뜻 보기/g, '')).toBe('넣을 금액이 기준(비중·손절선·평균단가) 안에 있는지 계산해요.')
    // The not-advice line is said once, at the foot of the page.
    expect(screen.getAllByText(/투자 조언/)).toHaveLength(1)
    expect(screen.getByText('계산만 하는 도구이며 투자 조언이 아닙니다. 수수료·세금은 빼고 계산해요.')).toBeInTheDocument()
    expect(screen.getByText('계산만 하고 아무것도 저장하거나 주문하지 않아요.')).toBeInTheDocument()
    expect(screen.getByText('종목과 금액을 넣고 확인을 누르면 여기에 결과가 나와요.')).toBeInTheDocument()
    expect(lastAsked()).toEqual([undefined, undefined])
    const chips = screen.getByRole('group', { name: '보유 종목에서 고르기' })
    // Coins are shown the short way, as everywhere else in the app.
    expect(within(chips).getAllByRole('button').map((b) => b.textContent)).toEqual(['AAA', 'BBB'])
    expect(screen.queryByRole('region', { name: MOVED })).not.toBeInTheDocument()
  })

  it('has no chip row while nothing is held, and still takes a typed symbol', () => {
    state.holdings = []
    renderPage()
    expect(screen.queryByRole('group', { name: '보유 종목에서 고르기' })).not.toBeInTheDocument()
    expect(symbolInput()).toBeInTheDocument()
  })

  it('fills the symbol from a held chip and upper-cases what is typed', () => {
    renderPage()
    fireEvent.click(screen.getByRole('button', { name: 'BBB' }))
    expect(symbolInput()).toHaveValue('BBB')
    expect(screen.getByRole('button', { name: 'BBB' })).toHaveAttribute('aria-pressed', 'true')
    fireEvent.change(symbolInput(), { target: { value: 'aaa' } })
    expect(symbolInput()).toHaveValue('AAA')
  })

  it('writes the amount with thousands separators, and the chips ADD to what is there', () => {
    renderPage()
    fireEvent.change(amountInput(), { target: { value: '1500000' } })
    expect(amountInput()).toHaveValue('1,500,000')
    fireEvent.click(screen.getByRole('button', { name: '+50만' }))
    expect(amountInput()).toHaveValue('2,000,000')
    fireEvent.click(screen.getByRole('button', { name: '+10만' }))
    fireEvent.click(screen.getByRole('button', { name: '+100만' }))
    expect(amountInput()).toHaveValue('3,100,000')
    // The amount is also read back in short form, so a slip of a zero is seen.
    expect(screen.getByText('310만원')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '지우기' }))
    expect(amountInput()).toHaveValue('')
    // A chip on an empty field starts from 0.
    fireEvent.click(screen.getByRole('button', { name: '+10만' }))
    expect(amountInput()).toHaveValue('100,000')
    expect(lastAsked()).toEqual([undefined, undefined])
  })

  it('asks only when 확인 is pressed, with the symbol and the amount in won', () => {
    renderPage()
    fireEvent.change(symbolInput(), { target: { value: 'aaa' } })
    fireEvent.change(amountInput(), { target: { value: '1000000' } })
    expect(lastAsked()).toEqual([undefined, undefined])
    fireEvent.click(confirm())
    expect(lastAsked()).toEqual(['AAA', 1_000_000])
    expect(movedBlock()).toBeInTheDocument()
  })

  it('says what is wrong with the inputs without asking the server', () => {
    renderPage()
    fireEvent.click(confirm())
    expect(screen.getByRole('alert')).toHaveTextContent('종목을 입력하세요')
    fireEvent.change(symbolInput(), { target: { value: 'AAA' } })
    fireEvent.click(confirm())
    expect(screen.getByRole('alert')).toHaveTextContent('금액을 원 단위 숫자로 입력하세요')
    fireEvent.change(amountInput(), { target: { value: '0' } })
    fireEvent.click(confirm())
    expect(screen.getByRole('alert')).toHaveTextContent('금액은 0보다 커야 합니다')
    fireEvent.change(symbolInput(), { target: { value: '삼성' } })
    fireEvent.change(amountInput(), { target: { value: '1000' } })
    fireEvent.click(confirm())
    expect(screen.getByRole('alert')).toHaveTextContent('종목은 영문 티커로 입력하세요')
    expect(state.asked.every(([symbol]) => symbol === undefined)).toBe(true)
  })

  it('runs the check an address names, with the form filled in (the link from the asset page)', () => {
    renderPage('/pretrade?symbol=aaa&amount=1000000')
    expect(symbolInput()).toHaveValue('AAA')
    expect(amountInput()).toHaveValue('1,000,000')
    expect(lastAsked()).toEqual(['AAA', 1_000_000])
    expect(movedBlock()).toBeInTheDocument()
  })

  it('only fills the symbol when the address has no amount, and asks nothing yet', () => {
    renderPage('/pretrade?symbol=AAA')
    expect(symbolInput()).toHaveValue('AAA')
    expect(amountInput()).toHaveValue('')
    expect(lastAsked()).toEqual([undefined, undefined])
  })

  it('asks again, not from the cache, when the same check is confirmed twice', () => {
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    fireEvent.click(confirm())
    expect(refetch).toHaveBeenCalledTimes(1)
  })

  it('stays usable on the read-only demo: the check is a read', () => {
    renderPage('/pretrade', demoSession)
    expect(confirm()).toBeEnabled()
    fireEvent.change(symbolInput(), { target: { value: 'AAA' } })
    fireEvent.change(amountInput(), { target: { value: '1000000' } })
    fireEvent.click(confirm())
    expect(lastAsked()).toEqual(['AAA', 1_000_000])
  })
})

describe('사기 전 확인: the first screen of the result', () => {
  const open = () => renderPage('/pretrade?symbol=AAA&amount=1000000')

  it('is three things: the buy with every line it pushes past the standard, the past prices; the rest is in one closed fold', () => {
    open()
    const lead = movedBlock()
    expect(lead).toHaveTextContent('AAA에 1,000,000원을 넣으면')
    // The sentence counts the lines drawn right under it (ISSUE-097 c).
    const verdict = within(lead).getByText('이 매수로 기준을 벗어나거나 기준에서 더 멀어지는 항목이 1개 있어요.')
    expect(verdict.textContent).toMatch(/^이 매수/)
    expect(within(lead).getAllByTestId('pretrade-buy-line')).toHaveLength(1)
    // The verdict's chip and the line's own chip.
    expect(within(lead).getAllByText(/^(기준 넘음|기준 가까움|확인 못 함|기준 안)$/)).toHaveLength(2)
    expect(within(lead).getByTestId('pretrade-reason')).toHaveTextContent(
      '사면 AAA 비중이 전체의 23.4%가 돼요. 내가 정한 한 종목 최대 비중은 20%예요.',
    )
    // How much more fits under the cap, from the server's figure before the buy.
    expect(within(lead).getByTestId('pretrade-room')).toHaveTextContent('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 500,000원')
    // The price facts come right after the reason, before the fold.
    const facts = screen.getByRole('heading', { name: '이 종목의 지난 가격' }).closest('section')!
    expect(lead.compareDocumentPosition(facts) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const fold = moreFold()
    expect(fold.open).toBe(false)
    expect(facts.compareDocumentPosition(fold) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // Every other check line, the named figures and the basis are inside the fold.
    for (const name of [/^이 매수로 달라지는 것 \d+개 더$/, /^이미 기준 밖이던 것/, /^확인하지 못한 것/, '숫자로 보면', '계산 기준']) {
      expect(fold.contains(screen.getByRole('region', { name }))).toBe(true)
    }
    // A line on the first screen is not listed again in the fold.
    expect(rowsOf(movedList()).some((r) => r.textContent?.includes('한 종목 최대 비중 · AAA'))).toBe(false)
    // The fold is named by what is in it, counted from the very rows it holds (ISSUE-097 c).
    expect(fold.querySelector('summary')).toHaveTextContent('자세히 보기 · 기준 넘는 것 2개 더 · 확인하지 못한 것 1개')
    expect(document.body.textContent).not.toMatch(/아래에 따로 적었어요|줄에 적었어요/)
  })

  it('keeps the band in %포인트 and the old overall tally off the first screen', () => {
    open()
    expect(movedBlock().textContent).not.toMatch(/%포인트|허용 ±/)
    expect(screen.getByRole('heading', { name: '이 종목의 지난 가격' }).closest('section')!.textContent).not.toMatch(/%포인트/)
    expect(document.body.textContent).not.toMatch(/(정책 밖|기준 넘음) \d+개 · (주의|기준 가까움) \d+개/)
  })

  it('takes the chip from status_from_buy: a buy that worsens nothing says so and names where the symbol ends up', () => {
    state.query = {
      data: {
        ...result,
        status: 'over',
        status_from_buy: 'ok',
        status_from_buy_label_ko: '기준 안',
        already_outside: 3,
        checks: result.checks.map((c) =>
          c.code === 'position_cap'
            ? { ...c, status_before: 'over', effect: 'same', effect_label_ko: '이 매수로 달라지지 않음', already_outside: true, detail_ko: 'AAA 사면 비중 23.4% · 최대 20% (지금 23.4%) · 이 매수 전부터 기준 밖이에요' }
            : c.code === 'total_risk'
              ? { ...c, status: 'ok', status_label_ko: '기준 안', value: 6.6 }
              : c,
        ),
      },
    }
    open()
    const lead = movedBlock()
    const headline = within(lead).getByText('이 매수 때문에 기준을 벗어나거나 한도에 가까워지는 항목은 없어요.')
    expect(within(headline.parentElement!).getByText('기준 안').className).toContain('bg-fill')
    expect(within(lead).queryByText('기준 넘음')).not.toBeInTheDocument()
    expect(within(lead).getByTestId('pretrade-reason')).toHaveTextContent('사면 AAA 비중이 전체의 23.4%가 돼요.')
    expect(rowsOf(group('이미 기준 밖이던 것 3개'))).toHaveLength(3)
  })

  it('names a coin total, a class target or the stop-line total in plain words when that is what the buy worsens most', () => {
    const only = (code: string, patch: Partial<PretradeResult['checks'][number]>) => ({
      ...result,
      status_from_buy: 'over' as const,
      checks: result.checks.map((c) =>
        c.code === code && (code !== 'class_drift' || c.subject === 'stock')
          ? { ...c, status: 'over' as const, status_before: 'ok' as const, effect: 'worse' as const, already_outside: false, ...patch }
          : { ...c, status: c.status === 'over' ? ('ok' as const) : c.status, effect: c.effect === 'worse' ? ('same' as const) : c.effect },
      ),
    })
    state.query = { data: only('crypto_cap', { value: 33, limit: 30 }) }
    open()
    expect(screen.getByTestId('pretrade-reason')).toHaveTextContent('사면 코인 전체가 전체의 33.0%가 돼요. 내가 정한 코인 전체 최대 비중은 30%예요.')
    cleanup()
    state.query = { data: only('class_drift', { value: 90, limit: 80 }) }
    open()
    expect(screen.getByTestId('pretrade-reason')).toHaveTextContent('사면 주식이 전체의 90.0%가 돼요. 내가 정한 주식 목표 비중은 80%예요.')
    cleanup()
    state.query = { data: only('total_risk', { value: 9.25, limit: 8 }) }
    open()
    expect(screen.getByTestId('pretrade-reason')).toHaveTextContent('가진 종목이 모두 손절선까지 내려가면 평가액의 9.3%를 잃게 돼요. 내가 정한 한도는 8%예요.')
  })

  it('already under the stop line: the reason is the server sentence itself, with no figure, and nothing points at a hidden line', () => {
    state.query = { data: belowStop }
    open()
    const lead = movedBlock()
    // On the first screen, never folded, never "기준 가까움" (ISSUE-097 a).
    expect(within(lead).getAllByText('기준 넘음').length).toBeGreaterThanOrEqual(1)
    expect(within(lead).queryByText('기준 가까움')).toBeNull()
    expect(within(lead).getByText('이 매수로 기준을 벗어나거나 기준에서 더 멀어지는 항목이 1개 있어요.')).toBeInTheDocument()
    expect(within(lead).getByTestId('pretrade-reason')).toHaveTextContent(BELOW_STOP_SENTENCE)
    const row = within(lead).getByTestId('pretrade-buy-line')
    expect(row).toHaveTextContent('이미 손절선 아래 · AAA')
    expect(row.textContent).not.toMatch(/—|상한/)
    // No "더 넣을 수 있는 돈" amount beside it: the server's one sentence instead (ISSUE-097 d).
    expect(within(lead).getByTestId('pretrade-room')).toHaveTextContent(ROOM_WITHHELD_SENTENCE)
    expect(within(lead).getByTestId('pretrade-room').textContent).not.toMatch(/\d+원/)
    // Not again in the fold, and the named figure does not repeat the sentence (ISSUE-097 e).
    expect(moreFold().textContent).not.toContain(BELOW_STOP_SENTENCE)
    const figure = screen.getByText('손절선까지 내려가면 잃는 금액').parentElement!
    expect(figure).toHaveTextContent('지금 이미 손절선 아래')
    // The stop-line total could not be compared: its own group, never "기준 안".
    expect(moreFold().querySelector('summary')).toHaveTextContent('확인하지 못한 것 1개')
    expect(document.body.textContent).not.toMatch(/줄에 적었어요/)
  })

  it('shows a caveat about the line it explains right under the reason', () => {
    const skipped = '손절선을 계산하지 못한 종목(BBB)이 있어 손절선 손실이 실제보다 적을 수 있어요.'
    state.query = {
      data: {
        ...result,
        status_from_buy: 'warn',
        checks: result.checks.map((c) => (c.code === 'position_cap' ? { ...c, status: 'ok' as const, effect: 'same' as const } : c)),
        caveats: [...result.caveats, skipped],
        line_notes_ko: { total_risk: [skipped] },
      },
    }
    open()
    expect(within(movedBlock()).getByTestId('pretrade-reason')).toHaveTextContent('평가액의 7.6%를 잃게 돼요')
    expect(within(movedBlock()).getByText(skipped).closest('ul')!.className).toContain('text-warn')
  })

  it('shows the past prices of the symbol in the server sentences, as given and without gain/loss colour', () => {
    open()
    const card = screen.getByRole('heading', { name: '이 종목의 지난 가격' }).closest('section') as HTMLElement
    expect(within(card).getAllByRole('listitem').map((li) => li.textContent)).toEqual(result.price_facts.sentences_ko)
    expect(card).toHaveTextContent('10월 15일 (목) 종가까지')
    expect(card).toHaveTextContent('과거는 미래를 보장하지 않습니다')
    expect(card.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="text-warn"]')).toBeNull()
    expect(card.textContent).not.toMatch(/[▲▼]/)
  })

  it('shows the server’s two lines as sent when today is the bottom of the year’s deepest fall (ISSUE-097 e)', () => {
    const lines = [
      '최근 20거래일 동안 12.3% 내렸어요',
      '지금이 지난 1년 중 가장 크게 내린 때예요: 가장 높았던 값보다 45.0% 아래라, 고점에 넣은 100만원이 55만원이 된 셈이에요(종가 기준)',
    ]
    state.query = { data: { ...result, price_facts: { ...result.price_facts, chasing: false, sentences_ko: lines } } }
    open()
    const card = screen.getByRole('heading', { name: '이 종목의 지난 가격' }).closest('section') as HTMLElement
    expect(within(card).getAllByRole('listitem').map((li) => li.textContent)).toEqual(lines)
    // The fall is said once.
    expect(card.textContent?.match(/45\.0%/g)).toHaveLength(1)
  })

  it('says why when the past prices could not be had, and still shows the rest', () => {
    state.query = {
      data: {
        ...result,
        price_facts: { ...result.price_facts, usable: false, reason_ko: '지난 가격을 불러오지 못했어요: 시세를 지금 받지 못했어요', sentences_ko: [], as_of: null },
      },
    }
    open()
    const card = screen.getByRole('heading', { name: '이 종목의 지난 가격' }).closest('section') as HTMLElement
    expect(card).toHaveTextContent('지난 가격을 불러오지 못했어요: 시세를 지금 받지 못했어요')
    expect(within(card).queryByRole('listitem')).toBeNull()
    expect(screen.getByRole('region', { name: '숫자로 보면' })).toBeInTheDocument()
  })

  it('leads on to the trade log, and to a look at my standard after the reasons, and never places anything itself', () => {
    open()
    const next = screen.getByRole('navigation', { name: '다음에 할 일' })
    expect(within(next).getByRole('link', { name: '실제로 샀다면 거래에 기록 ›' })).toHaveAttribute('href', '/transactions')
    // "보기", not "바꾸기": a bad result does not invite loosening the standard. It sits after
    // the reason and the room, not beside the status chip.
    expect(within(next).queryByRole('link', { name: /내 기준/ })).toBeNull()
    expect(screen.queryByText(/내 기준 바꾸기/)).toBeNull()
    const link = within(movedBlock()).getByRole('link', { name: '내 기준 보기' })
    expect(link).toHaveAttribute('href', '/my-standard')
    expect(screen.getByTestId('pretrade-room').compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(link.closest('p')).toBeNull()
    expect(screen.queryByRole('button', { name: /주문|매수|사기$/ })).not.toBeInTheDocument()
  })

  it('names the default standard while none was chosen, and offers to choose one', () => {
    state.saved = false
    open()
    const lead = movedBlock()
    expect(within(lead).getByTestId('pretrade-reason')).toHaveTextContent(
      '사면 AAA 비중이 전체의 23.4%가 돼요. 기본 기준(보통)의 한 종목 최대 비중은 20%예요.',
    )
    expect(lead).toHaveTextContent('아직 기준을 고르지 않아 기본 기준(보통)과 견줬어요.')
    expect(within(lead).getByRole('link', { name: '내 기준 고르기' })).toHaveAttribute('href', '/my-standard')
    expect(document.body.textContent).not.toMatch(/내가 정한|내 손절선/)
  })

  it('keeps the last answer on screen, dimmed, while the next one loads', () => {
    state.query = { data: result, isPlaceholderData: true }
    open()
    const busy = movedBlock().closest('[aria-busy]')!
    expect(busy).toHaveAttribute('aria-busy', 'true')
    expect(busy.className).toContain('opacity-50')
  })

  it('shows the server message when the check fails (an unknown ticker), and no stale rows', () => {
    state.query = { error: new Error('ZZZZ: 시세를 찾지 못한 종목입니다') }
    renderPage('/pretrade?symbol=ZZZZ&amount=1000000')
    expect(screen.getByRole('alert')).toHaveTextContent('ZZZZ: 시세를 찾지 못한 종목입니다')
    expect(screen.queryByRole('region', { name: MOVED })).not.toBeInTheDocument()
  })
})

describe('사기 전 확인: inside 자세히 보기', () => {
  const open = () => renderPage('/pretrade?symbol=AAA&amount=1000000')

  it('draws the lines the buy moves, worst first: status chip, whose line, today → after against the limit, the server sentence', () => {
    open()
    const rows = rowsOf(movedList())
    // The line over its cap is on the first screen; the fold lists the other moved lines only.
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining('기준 가까움손절선 손실 한도6.5% → 7.6%최대 8%'),
      expect.stringContaining('기준 안코인 전체 최대 비중30.0% → 27.0%최대 30%'),
    ])
    const byCode = (code: string) => result.checks.find((c) => c.code === code)!
    expect(rows[0]).toHaveTextContent(byCode('total_risk').detail_ko)
    expect(rows[1]).toHaveTextContent(byCode('crypto_cap').detail_ko)
  })

  it('builds no "won above the cap" of its own, and says nothing twice', () => {
    open()
    expect(screen.queryAllByText(/최대 비중 안에서 살 수 있는 금액 500,000원보다 500,000원 많음/).length).toBeLessThanOrEqual(1)
    expect(document.body.textContent).not.toMatch(/(상한|최대 비중)보다 [\d,]+원 많음/)
    // The line on the first screen is not drawn again in the fold.
    expect(screen.getAllByText('한 종목 최대 비중 · AAA')).toHaveLength(1)
  })

  it('keeps what was outside already apart and quieter, counted by the server, with the server sentence', () => {
    open()
    const outside = group('이미 기준 밖이던 것 2개')
    // Only the lines of this check are counted: the note does not claim to be the whole policy.
    expect(
      within(outside).getByText(
        '여기서 확인한 항목 가운데, 이 매수 전부터 기준 밖이었고 이 매수로 더 멀어지지는 않는 것이에요. 다른 종목의 최대 비중은 여기서 보지 않아요.',
      ),
    ).toBeInTheDocument()
    const rows = rowsOf(outside)
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining('기준 넘음주식·코인·현금 목표 비중 · 주식'),
      expect.stringContaining('기준 넘음주식·코인·현금 목표 비중 · 코인'),
    ])
    for (const row of rows) expect(row).toHaveTextContent('사기 전부터 기준 밖이지만, 이 매수로 기준에 가까워져요')
    // It comes after the buy's own lines, and its names are not drawn in the bold of the lead rows.
    expect(movedList().compareDocumentPosition(outside) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(rows[0]).getByText('주식·코인·현금 목표 비중 · 주식').className).not.toContain('font-semibold')
    // None of them is repeated among the lines the buy moves.
    expect(within(movedList()).queryByText(/목표 비중/)).not.toBeInTheDocument()
  })

  it('has no "outside already" group when nothing was', () => {
    state.query = {
      data: { ...result, already_outside: 0, checks: result.checks.filter((c) => c.code !== 'class_drift') },
    }
    open()
    expect(screen.queryByRole('region', { name: /이미 기준 밖이던 것/ })).not.toBeInTheDocument()
    expect(moreFold().querySelector('summary')).toHaveTextContent(/^자세히 보기 · 확인하지 못한 것 1개$/)
  })

  it('never shows an unchecked cash line as a pass: its own group, 확인 못 함 on a dashed chip, and where cash is written', () => {
    open()
    const unknown = group('확인하지 못한 것 1개')
    expect(within(unknown).getByText('자료가 없어 비교하지 못했어요. 기준 안이라는 뜻이 아니에요.')).toBeInTheDocument()
    const [cashRow] = rowsOf(unknown)
    const chip = within(cashRow).getByText('확인 못 함')
    // Told apart from a pass by its shape as well as its words: a dashed outline, not the grey fill.
    expect(chip.className).toContain('border-dashed')
    expect(chip.className).not.toContain('bg-fill')
    expect(within(cashRow).queryByText('기준 안')).not.toBeInTheDocument()
    expect(cashRow).toHaveTextContent('현금을 적지 않아 확인할 수 없어요')
    expect(cashRow.textContent).not.toMatch(/0원/)
    expect(within(cashRow).getByRole('link', { name: '내 기준에서 현금 적기 ›' })).toHaveAttribute('href', '/my-standard')
    // Not among the buy's lines and not among the unchanged lines.
    expect(within(movedList()).queryByText('확인 못 함')).not.toBeInTheDocument()
    expect(screen.queryByText(/이 매수로 달라지지 않는 것/)).not.toBeInTheDocument()
  })

  it('lists the lines the buy leaves where they were, and says when one of them is near its limit', () => {
    state.query = { data: withCash }
    open()
    const unchanged = group('이 매수로 달라지지 않는 것 2개')
    expect(within(unchanged).getByText('기준 가까움 1개 포함')).toBeInTheDocument()
    expect(rowsOf(unchanged).map((r) => r.textContent)).toEqual([
      expect.stringContaining('기준 가까움코인 전체 최대 비중'),
      expect.stringContaining('기준 안현금'),
    ])
    expect(unchanged).toHaveTextContent('현금 3,000,000원 → 사면 2,000,000원')
    expect(within(unchanged).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: /확인하지 못한 것/ })).not.toBeInTheDocument()
    // The two class lines outside already are "기준 넘음", in the fold: named so (ISSUE-097 c).
    expect(moreFold().querySelector('summary')).toHaveTextContent(/^자세히 보기 · 기준 넘는 것 2개 더$/)
  })

  it('says so when the buy moves nothing', () => {
    state.query = {
      data: {
        ...withCash,
        status_from_buy: 'ok',
        status_from_buy_label_ko: '기준 안',
        checks: withCash.checks.filter((c) => c.effect !== 'worse'),
      },
    }
    open()
    expect(within(movedList()).getByText('이 매수로 달라지는 항목이 없어요.')).toBeInTheDocument()
    expect(within(movedList()).queryAllByRole('listitem')).toHaveLength(0)
  })

  it('names every figure once: loss at the stop line, quantity, new or held (the room is on the first screen)', () => {
    open()
    const dl = screen.getByText('손절선까지 내려가면 잃는 금액').closest('dl')!
    const named = Array.from(dl.querySelectorAll('dt'), (dt) => [dt.textContent, dt.nextElementSibling?.textContent])
    expect(named).toEqual([
      ['손절선까지 내려가면 잃는 금액', '100,000원산 뒤 평균단가로 다시 잡은 내 손절선으로 계산'],
      ['이 금액으로 사는 수량', '약 7.41주현재가 $100.00 (135,000원) · 수수료 미포함'],
      ['처음 사는 종목인가요', '아니요, 보유 중이에요사면 보유 2종목'],
    ])
    // What the rows already say is not said again here.
    expect(dl.textContent).not.toMatch(/23\.4%|7\.6%|73\.0%|현금|더 넣을 수 있는/)
  })

  it('reads 없음, with no second "how much over" number, when the symbol is already above its cap', () => {
    state.query = { data: { ...result, room_krw: -1_200_000, room_after_krw: -2_200_000 } }
    open()
    const room = screen.getByTestId('pretrade-room')
    expect(room).toHaveTextContent('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 없음')
    expect(room.textContent).not.toMatch(/\d원/)
    expect(document.body.textContent).not.toMatch(/2,200,000|1,200,000/)
  })

  it('has no room line where the symbol has no cap', () => {
    state.query = { data: { ...result, room_krw: null, room_after_krw: null } }
    open()
    expect(screen.queryByTestId('pretrade-room')).toBeNull()
  })

  it('says a first buy is one, and counts coins in 개', () => {
    state.query = {
      data: { ...result, symbol: 'CCC-USD', asset_class: 'crypto', currency: 'KRW', price: 50_000, price_krw: 50_000, approx_qty: 20, is_new_symbol: true, holdings_after: 3 },
    }
    renderPage('/pretrade?symbol=CCC&amount=1000000')
    expect(screen.getByText('네, 처음이에요')).toBeInTheDocument()
    expect(screen.getByText('사면 보유 3종목')).toBeInTheDocument()
    expect(screen.getByText('약 20개')).toBeInTheDocument()
    expect(screen.getByText('현재가 50,000원 · 수수료 미포함')).toBeInTheDocument()
  })

  it('prints the small print once each under 계산 기준, and the not-advice line once, at the foot of the page', () => {
    open()
    const basis = group('계산 기준')
    // The server's headline (not a forecast, no order placed) leads the small print; the
    // not-advice line is the page's footer, once.
    expect(rowsOf(basis).map((r) => r.textContent)).toEqual([result.headline_ko, ...result.caveats.slice(0, 2)])
    expect(moreFold().contains(basis)).toBe(true)
    for (const caveat of [result.headline_ko, ...result.caveats.slice(0, 2)]) expect(screen.getAllByText(caveat)).toHaveLength(1)
    expect(screen.queryByText(result.disclaimer_ko)).toBeNull()
    expect(screen.getAllByText(/투자 조언/)).toHaveLength(1)
  })

  it('shows a caveat about the cash or stop-line figure right under that line, not again in the small print', () => {
    const stale = '현금 기준일이 30일 넘게 지났어요. 잔고를 다시 적으면 더 정확해요.'
    const skipped = '손절선을 계산하지 못한 종목(BBB)이 있어 손절선 손실이 실제보다 적을 수 있어요.'
    state.query = {
      data: { ...withCash, cash_stale: true, caveats: [...withCash.caveats, stale, skipped], line_notes_ko: { cash: [stale], total_risk: [skipped] } },
    }
    open()
    const riskRow = rowsOf(movedList()).find((r) => r.textContent?.includes('손절선 손실 한도'))!
    expect(within(riskRow).getByText(skipped)).toBeInTheDocument()
    const cashRow = rowsOf(group('이 매수로 달라지지 않는 것 2개')).find((r) => r.textContent?.includes('현금'))!
    expect(within(cashRow).getByText(stale)).toBeInTheDocument()
    expect(within(group('계산 기준')).queryByText(stale)).not.toBeInTheDocument()
    expect(within(group('계산 기준')).queryByText(skipped)).not.toBeInTheDocument()
  })

  it('uses no gain/loss colour, no arrow and no accent chip: amber for outside or near the policy, grey for inside', () => {
    const { container } = open()
    expect(container.innerHTML).not.toMatch(/text-(gain|loss)|bg-(gain|loss)/)
    expect(container.textContent).not.toMatch(/[▲▼]/)
    const first = screen.getAllByTestId('pretrade-buy-line')
    const lead = rowsOf(movedList())
    const chipOf = (row: HTMLElement, label: string) => within(row).getByText(label).className
    expect(chipOf(first[0], '기준 넘음')).toContain('bg-warn-soft')
    expect(chipOf(lead[0], '기준 가까움')).toContain('ring-warn')
    expect(chipOf(lead[1], '기준 안')).toContain('bg-fill')
    // Every line once: the first screen's, then the fold's groups.
    const rows = [...first, ...lead, ...rowsOf(group('이미 기준 밖이던 것 2개')), ...rowsOf(group('확인하지 못한 것 1개'))]
    expect(rows).toHaveLength(result.checks.length)
    for (const row of rows) {
      const chip = row.querySelector('span')!
      expect(chip.className).not.toMatch(/accent|gain|loss|danger/)
      // The status is always a word on the chip, never colour alone.
      expect(chip.textContent).toMatch(/^(기준 넘음|기준 가까움|확인 못 함|기준 안)$/)
    }
  })
})

describe('사기 전 확인: words', () => {
  const open = () => renderPage('/pretrade?symbol=AAA&amount=1000000')

  it('never uses the banned words anywhere on the rendered page', () => {
    open()
    expect(document.body.textContent).not.toMatch(BANNED)
    cleanup()
    renderPage()
    expect(document.body.textContent).not.toMatch(BANNED)
  })

  it('marks 비중, 손절선 and 평균단가 in the one-line intro as terms with their meaning one tap away', () => {
    renderPage()
    for (const word of ['비중', '손절선', '평균단가']) {
      const button = screen.getByRole('button', { name: `${word}, 뜻 보기` })
      expect(button).toHaveAttribute('aria-expanded', 'false')
    }
    fireEvent.click(screen.getByRole('button', { name: '손절선, 뜻 보기' }))
    const card = screen.getByRole('dialog', { name: '손절선' })
    expect(within(card).getByRole('link', { name: /자세히 배우기/ })).toHaveAttribute('href', '/learn/stop-loss-and-rules')
  })

  it('shows no setting names or jargon on the first screen or the result', () => {
    open()
    expect(document.body.textContent).not.toMatch(/AM_|봉|%p|창 시작|실질 종목 수|상한은/)
    cleanup()
    renderPage()
    expect(document.body.textContent).not.toMatch(/AM_|봉|%p|창 시작|실질 종목 수/)
  })
})

describe('사기 전 확인: before a standard was chosen, and errors (ISSUE-081, ISSUE-084)', () => {
  it('claims no rule or policy as the reader\'s own anywhere in the result, folds included', () => {
    state.saved = false
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
    // The re-anchored stop line never reads "기본 기준의 손절선 기준" (ISSUE-085).
    expect(document.body.textContent).not.toMatch(/손절선 기준/)
  })

  it('says a provider outage is an outage, and keeps the ticker hint for a ticker nobody knows', () => {
    state.query = { error: new ApiError(502, 'AAA 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요') }
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    expect(screen.getByRole('alert')).toHaveTextContent(ERROR_TEXT.upstream)
    cleanup()
    state.query = { error: new ApiError(404, "Unknown symbol 'ZZZZ'") }
    renderPage('/pretrade?symbol=ZZZZ&amount=1000000')
    expect(screen.getByRole('alert')).toHaveTextContent(ERROR_TEXT.unknownSymbol)
  })
})

describe('사기 전 확인: a first coin re-shares the targets (ISSUE-113), and what the room runs into (ISSUE-112)', () => {
  const RETARGETED = '주식은 지금 100.0%, 사면 99.0%로 목표 80.0%보다 많아요. 목표와 5%까지 차이는 기준 안이에요 · 목표가 다시 맞춰져 아직 허용 범위 밖이지만, 이 매수로 그 목표에 가까워져요'
  const firstCoin: PretradeResult = {
    ...result,
    already_outside: 0,
    room_limit: 'class_range',
    room_limit_ko: '코인 목표 비중의 허용 범위에 먼저 닿는 금액이에요',
    checks: result.checks
      .filter((c) => c.subject !== 'crypto')
      .map((c) =>
        c.code === 'class_drift' ? { ...c, status_before: 'ok' as const, already_outside: false, detail_ko: RETARGETED, value: 99, limit: 80 } : c,
      ),
  }

  it('shows that line in its own named group of the fold, in the server sentence, and counts it nowhere else', () => {
    state.query = { data: firstCoin }
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    expect(movedBlock()).toHaveTextContent('항목이 1개 있어요.')
    expect(screen.getAllByTestId('pretrade-buy-line')).toHaveLength(1)
    expect(movedBlock().textContent).not.toContain(RETARGETED)
    const own = group('목표가 다시 맞춰지는 것 1개')
    expect(rowsOf(own)).toHaveLength(1)
    expect(own).toHaveTextContent(RETARGETED)
    expect(moreFold().contains(own)).toBe(true)
    expect(moreFold().querySelector('summary')).toHaveTextContent('자세히 보기 · 목표가 다시 맞춰지는 것 1개 · 확인하지 못한 것 1개')
    expect(within(movedList()).queryByText(/목표 비중/)).toBeNull()
  })

  it('says beside the room which limit comes first', () => {
    state.query = { data: firstCoin }
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    expect(screen.getByTestId('pretrade-room')).toHaveTextContent('500,000원 · 코인 목표 비중의 허용 범위에 먼저 닿는 금액이에요')
  })
})

describe('사기 전 확인: the named groups hold what their headings count (ISSUE-128, 130)', () => {
  const headings = () => [...moreFold().querySelectorAll('section')].filter((s) => /^(이미 기준 밖이던 것|확인하지 못한 것) \d+개$/.test(s.getAttribute('aria-label') ?? ''))

  it('counts as many lines already outside as it draws, and as the server counted', () => {
    const UNCLEAR = '손절선 아래 종목 1개는 이미 손절선을 지나 이 합계에 넣지 못했어요'
    const unclear: PretradeResult = {
      ...result,
      // Over before and after with an unknown effect: the server leaves it out of `already_outside`.
      checks: result.checks.map((c) =>
        c.code === 'total_risk'
          ? { ...c, status: 'over', status_before: 'over', effect: 'unknown', effect_label_ko: '확인 못 함', already_outside: false, detail_ko: UNCLEAR }
          : c,
      ),
    }
    for (const data of [result, unclear]) {
      state.query = { data }
      renderPage('/pretrade?symbol=AAA&amount=1000000')
      const outside = group(`이미 기준 밖이던 것 ${data.already_outside}개`)
      expect(rowsOf(outside)).toHaveLength(data.already_outside)
      for (const section of headings()) {
        expect(rowsOf(section as HTMLElement)).toHaveLength(Number(/(\d+)개$/.exec(section.getAttribute('aria-label')!)![1]))
      }
      if (data === unclear) {
        expect(outside.textContent).not.toContain(UNCLEAR)
        expect(group('확인하지 못한 것 2개')).toHaveTextContent(UNCLEAR)
      }
      cleanup()
    }
  })

  it("shows the server's sentence when cash is already under its target and the buy goes past a target", () => {
    const WHY = '현금이 이미 목표보다 적어 더 넣을 수 있는 돈을 계산하지 않아요'
    const PAST = '코인은 지금 0.0%, 사면 28.6%로 목표 20.0%보다 많아요 · 이 매수로 목표를 지나쳐 허용 범위를 벗어나요'
    state.query = {
      data: {
        ...result,
        room_krw: null,
        room_after_krw: null,
        room_withheld: 'cash_under',
        room_withheld_ko: WHY,
        already_outside: 1,
        checks: result.checks.map((c) =>
          c.subject === 'crypto' && c.code === 'class_drift'
            ? { ...c, status_before: 'ok' as const, effect: 'worse' as const, effect_label_ko: '이 매수로 목표를 지나쳐요', already_outside: false, detail_ko: PAST, value: null, limit: null }
            : c,
        ),
      },
    }
    renderPage('/pretrade?symbol=AAA&amount=1000000')
    expect(screen.getByTestId('pretrade-room')).toHaveTextContent(WHY)
    expect(movedBlock()).toHaveTextContent(PAST)
  })
})
