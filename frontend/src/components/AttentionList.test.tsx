import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ATTENTION_MAX } from '../lib/home'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { AttentionList } from './AttentionList'

type Q = { data?: unknown; error?: unknown }
const state: Record<'actions' | 'holdings' | 'rules' | 'diagnosis' | 'week' | 'lessons', Q> = {
  actions: {},
  holdings: {},
  rules: {},
  diagnosis: {},
  week: {},
  lessons: {},
}
/** Whether a standard was chosen (`GET /api/coach/presets` `saved`). */
const standard = { saved: true as boolean | null }

vi.mock('../api/hooks', () => ({
  useCorporateActions: () => state.actions,
  useHoldings: () => state.holdings,
  useRuleCheck: () => state.rules,
  useCoachDiagnosis: () => state.diagnosis,
  useLearnWeek: () => state.week,
  useLessons: () => state.lessons,
  useStandardState: () => ({ saved: standard.saved, defaultLabel: '보통' }),
}))

// Synthetic values only (AAA/BBB/CCC).
// The labels are the server's (`strategy/rules.py`).
// `below_stop` is the server's "at or under the one stop line, under the average cost".
const levels = { cut_price: 92, trailing_stop_price: 85, ma_long: 95 }
const base = { currency: 'USD', price: 90, levels, rule: { ma_long: 60 } }
const stop = (symbol: string, weight_pct: number) => ({ ...base, symbol, weight_pct, status: 'cut', label_ko: '손절선 아래', below_stop: true, stop_basis: 'avg_cost', triggers: [{ code: 'cut_loss' }] })
/** Under only the recent-high stop (higher than the average-cost one): still under the stop line. */
const trailingStop = (symbol: string, weight_pct: number) => ({ ...base, symbol, weight_pct, status: 'cut', label_ko: '손절선 아래', below_stop: true, stop_basis: 'trailing', triggers: [{ code: 'trailing_stop' }] })
const trend = (symbol: string, weight_pct: number) => ({ ...base, symbol, weight_pct, status: 'cut', label_ko: '60일 평균 아래', below_stop: false, triggers: [{ code: 'below_ma' }] })
const hold = (symbol: string) => ({ ...base, symbol, weight_pct: 10, status: 'hold', label_ko: '그대로 두기', below_stop: false, triggers: [] })
const overCap = { code: 'position_over_cap', severity: 'warn', label_ko: '한 종목 최대 비중 넘음', detail: 'AAA 비중 27.0%가 한 종목 최대 비중 20%를 넘어요', value: 27, limit: 20, subject: 'AAA' }
const full = () => {
  state.actions = { data: [{ id: 1, symbol: 'AAA', status: 'detected' }, { id: 2, symbol: 'AAA', status: 'confirmed' }] }
  // BBB's cost is 50x under its price.
  state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }, { symbol: 'BBB', avg_cost: 2, price: 100, weight: 5 }] }
  // AAA and CCC are past their stop line (the trigger code the backend sends for that); CCC is bigger.
  state.rules = { data: { checks: [stop('AAA', 3), stop('CCC', 9), hold('BBB')] } }
  state.diagnosis = { data: { empty: false, policy_set: true, violations: [overCap], weights: [] } }
  state.week = {
    data: {
      items: [
        { kind: 'earnings', title_ko: 'AAA 실적 발표 예정일', symbol: 'AAA', date: '2026-12-03', lesson_id: 'earnings-week' },
        { kind: 'policy_unset', title_ko: '정책' },
      ],
    },
  }
}

const renderList = () =>
  render(
    <MemoryRouter>
      <AttentionList />
    </MemoryRouter>,
  )

/** The visible rows (the folded rest and the lines inside a row are not rows). */
const rows = () => screen.queryAllByRole('listitem').filter((li) => li.dataset.testid === 'attention-row')
const hrefs = (el: HTMLElement) => within(el).queryAllByRole('link').map((a) => a.getAttribute('href'))

describe('AttentionList', () => {
  beforeEach(() => {
    for (const key of Object.keys(state) as (keyof typeof state)[]) state[key] = {}
    standard.saved = true
  })
  afterEach(cleanup)

  it('draws nothing, heading included, while everything is loading or has nothing to say', () => {
    expect(renderList().container).toBeEmptyDOMElement()
    cleanup()
    // Loaded, but nothing wants a look: no pending action, sane costs, no review, nothing held.
    state.actions = { data: [{ id: 2, symbol: 'AAA', status: 'confirmed' }] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 100 }] }
    state.rules = { data: { checks: [hold('AAA')] } }
    state.diagnosis = { data: { empty: true, policy_set: false, violations: [] } }
    state.week = { error: new Error('네트워크') }
    const { container } = renderList()
    expect(container).toBeEmptyDOMElement()
    expect(screen.queryByRole('heading')).toBeNull()
  })

  it('shows the four most pressing rows and folds the rest', () => {
    full()
    renderList()
    expect(screen.getByRole('heading', { level: 2, name: '지금 확인할 것' })).toBeInTheDocument()
    expect(rows()).toHaveLength(ATTENTION_MAX)
    expect(rows()[0]).toHaveTextContent('2종목이 내 손절선, 뜻 보기 아래로 내려왔어요: CCC · AAA')
    expect(rows()[1]).toHaveTextContent('AAA 비중이 전체의 27%예요.')
    expect(rows()[2]).toHaveTextContent('평균단가, 뜻 보기가 이상해 보이는 종목이 1개 있어요: BBB.')
    expect(hrefs(rows()[2])).toEqual(['/transactions?check=1'])
    expect(rows()[3]).toHaveTextContent('배당이나 액면분할 1건이 반영을 기다려요.')
    expect(hrefs(rows()[3])).toEqual(['/transactions'])
    // The fifth (this week's earnings) is under "더 보기".
    const more = screen.getByRole('button', { name: '더 보기 (1개)' })
    expect(more).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByText(/이번 주 실적 발표/)).not.toBeVisible()
    fireEvent.click(more)
    expect(screen.getByText(/이번 주 실적 발표/)).toBeVisible()
    expect(screen.getByRole('button', { name: '접기' })).toHaveAttribute('aria-expanded', 'true')
    expect(rows()).toHaveLength(5)
    expect(rows()[4]).toHaveTextContent('이번 주 실적 발표가 있어요: AAA')
  })

  it('opens the holdings under the stop line in place, each with its price, its stop line and its page (ISSUE-098)', () => {
    full()
    renderList()
    const row = rows()[0]
    // Folded at first, and no "자세히" to another page.
    expect(row.textContent).not.toMatch(/자세히/)
    const toggle = within(row).getByRole('button', { name: '하나씩 보기 (2개)' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(within(row).getByTestId('attention-entries')).not.toBeVisible()
    fireEvent.click(toggle)
    expect(within(row).getByTestId('attention-entries')).toBeVisible()
    const lines = within(row).getAllByTestId('attention-entry')
    // Biggest first, the figures named.
    expect(lines.map((l) => l.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
      'CCC현재가 $90.00 · 손절선 $92.00종목 보기 ›',
      'AAA현재가 $90.00 · 손절선 $92.00종목 보기 ›',
    ])
    expect(within(lines[0]).getByRole('link', { name: 'CCC 종목 보기' })).toHaveAttribute('href', '/assets/CCC')
    expect(within(row).getByRole('button', { name: '접기' })).toHaveAttribute('aria-expanded', 'true')
    // The second link is named after its page.
    expect(within(row).getByRole('link', { name: /기준 바꾸기/ })).toHaveAttribute('href', '/my-standard')
  })

  it('marks 손절선 and 한 종목 최대 비중 as terms, and names the holding over its cap in place', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }] }
    renderList()
    expect(within(rows()[0]).getByRole('button', { name: '손절선, 뜻 보기' })).toBeInTheDocument()
    expect(rows()[1]).toHaveTextContent('AAA 비중이 전체의 27%예요. 내 기준은 한 종목 최대 비중, 뜻 보기 20%예요.')
    expect(within(rows()[1]).getByRole('button', { name: '한 종목 최대 비중, 뜻 보기' })).toBeInTheDocument()
    // One line: shown in place, without a fold.
    expect(within(rows()[1]).queryByRole('button', { name: /하나씩 보기/ })).toBeNull()
    expect(hrefs(rows()[1])).toEqual(['/assets/AAA', '/my-standard'])
    expect(within(rows()[1]).queryByRole('link', { name: '내 기준 고르기' })).toBeNull()
  })

  it('puts "지금 N% · 최대 M%" on each holding over its cap, and opens "이 밖에 N건" in place', () => {
    full()
    state.diagnosis = {
      data: {
        empty: false,
        policy_set: true,
        weights: [],
        violations: [
          overCap,
          { ...overCap, subject: 'BBB', value: 22, limit: 20 },
          { code: 'crypto_over_cap', severity: 'warn', label_ko: '코인 전체 최대 비중 넘음', detail: '코인', value: 45, limit: 30, subject: 'crypto' },
        ],
      },
    }
    renderList()
    const row = rows()[1]
    expect(row).toHaveTextContent('이 밖에 2건 더 있어요.')
    fireEvent.click(within(row).getByRole('button', { name: '하나씩 보기 (3개)' }))
    const lines = within(row).getAllByTestId('attention-entry')
    expect(lines[0]).toHaveTextContent('AAA지금 27% · 최대 20%')
    expect(lines[1]).toHaveTextContent('BBB지금 22% · 최대 20%')
    expect(lines[2]).toHaveTextContent('코인 전체지금 45% · 최대 30%')
    expect(hrefs(lines[2])).toEqual(['/portfolio?tab=composition'])
  })

  it('names the whole with cash in it once cash is written down (ISSUE-123)', () => {
    full()
    state.diagnosis = {
      data: { empty: false, policy_set: true, weights: [], cash_krw: 1_000_000, violations: [overCap, { ...overCap, subject: 'BBB', value: 22, limit: 20 }] },
    }
    renderList()
    const row = rows()[1]
    expect(row).toHaveTextContent('AAA 비중이 현금까지 넣은 전체의 27%예요.')
    expect(within(row).getAllByTestId('attention-entry', { exact: true })[1]).toHaveTextContent('BBB현금까지 넣은 전체의 22% · 최대 20%')
  })

  it('counts a holding under only the recent-high stop as under the stop line (the server says below_stop)', () => {
    state.rules = { data: { checks: [stop('AAA', 3), trailingStop('BBB', 12), trend('CCC', 5)] } }
    renderList()
    expect(rows()[0]).toHaveTextContent('2종목이 내 손절선, 뜻 보기 아래로 내려왔어요')
    expect(rows()[0]).toHaveTextContent('BBB')
    expect(rows()[0].querySelector('[data-tone="warn"]')).not.toBeNull()
  })

  it('says "기본 기준" and offers "내 기준 고르기" while no standard was chosen', () => {
    full()
    standard.saved = false
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }] }
    renderList()
    expect(rows()[0]).toHaveTextContent('2종목이 기본 기준의 손절선, 뜻 보기 아래로 내려왔어요')
    expect(rows()[1]).toHaveTextContent('기본 기준(보통)은 한 종목 최대 비중, 뜻 보기 20%예요.')
    for (const row of rows().slice(0, 2)) {
      expect(row.textContent).not.toMatch(/내 손절선|내 기준은|내가 정한/)
      expect(within(row).getByRole('link', { name: /내 기준 고르기/ })).toHaveAttribute('href', '/my-standard')
      expect(within(row).queryByRole('link', { name: /기준 바꾸기/ })).toBeNull()
    }
  })

  it('shows the policy row and the week\'s calendar when the more pressing ones are absent', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }] }
    state.rules = { data: { checks: [hold('AAA')] } }
    state.lessons = { data: { lessons: [{ id: 'earnings-week', title_ko: '실적 발표 주간: 숫자보다 흐름' }] } }
    renderList()
    // Settings reminders (policy_unset) are not rows: only the earnings date.
    expect(rows()).toHaveLength(2)
    expect(rows()[1]).toHaveTextContent('이번 주 실적 발표가 있어요: AAA 12월 3일')
    expect(within(rows()[1]).getByRole('link', { name: 'AAA 종목 보기' })).toHaveAttribute('href', '/assets/AAA')
    // The lesson link names the lesson it opens.
    expect(within(rows()[1]).getByRole('link', { name: /실적 발표 주간 강의 보기/ })).toHaveAttribute('href', '/learn/earnings-week')
    expect(screen.queryByRole('button', { name: /더 보기/ })).toBeNull()
  })

  it('takes one row per kind from the week: holdings near the line on one line, the calendar with its days', () => {
    state.actions = { data: [] }
    state.holdings = { data: [] }
    state.rules = { data: { checks: [hold('AAA'), hold('BBB')] } }
    const near = (symbol: string) => ({ kind: 'rule_near_cut', symbol, title_ko: `${symbol} 손절선까지 3.0%`, severity: 'soon' })
    state.week = {
      data: {
        items: [
          near('AAA'),
          near('BBB'),
          { kind: 'market_closure', title_ko: '미국 휴장', date: '2026-12-25', severity: 'setup' },
          // Already rows of home's own queries: not taken twice.
          { kind: 'rule_triggered', title_ko: 'AAA 손절선 아래', symbol: 'AAA', severity: 'now' },
          { kind: 'suspicious_trade', title_ko: '단가 확인 1건', severity: 'now' },
          { kind: 'pending_action', title_ko: '배당 1건', severity: 'now' },
        ],
      },
    }
    renderList()
    expect(rows()).toHaveLength(2)
    expect(rows()[0]).toHaveTextContent('이번 주 미국 시장 일정: 12월 25일')
    expect(rows()[0]).toHaveTextContent('미국 휴장. 코인은 쉬지 않아요.')
    expect(rows()[1]).toHaveTextContent('내 손절선, 뜻 보기에 가까운 종목 2개: AAA · BBB')
    fireEvent.click(within(rows()[1]).getByRole('button', { name: '하나씩 보기 (2개)' }))
    expect(within(rows()[1]).getAllByTestId('attention-entry')[0]).toHaveTextContent('AAA현재가 $90.00 · 손절선 $92.00')
  })

  it('keeps the trend reviews and the calendar neutral rows, the trend holdings with the level they look at', () => {
    state.rules = { data: { checks: [trend('AAA', 4), trend('BBB', 8), hold('CCC')] } }
    state.week = { data: { items: [{ kind: 'earnings', title_ko: 'AAA 실적 발표 예정일', symbol: 'AAA', date: '2026-12-03' }] } }
    renderList()
    const [calendar, trendRow] = rows()
    expect(trendRow).toHaveTextContent('60일 평균 아래 2종목: BBB · AAA. 내가 정한 추세 조건에 걸렸어요.')
    expect(trendRow.querySelector('[data-tone="neutral"]')).not.toBeNull()
    expect(calendar.querySelector('[data-tone="neutral"]')).not.toBeNull()
    expect(calendar.querySelector('[class*="warn"]')).toBeNull()
    fireEvent.click(within(trendRow).getByRole('button', { name: '하나씩 보기 (2개)' }))
    expect(within(trendRow).getAllByTestId('attention-entry')[0]).toHaveTextContent('BBB60일 평균 아래 · 현재가 $90.0060일 평균 가격 $95.00')
  })

  it('shows a holding off its recent high its high figures, and the average too only when both fired (ISSUE-118)', () => {
    const HIGH = '최근 고점 기준: 최근 60거래일 중 가장 높았던 값 $112.50보다 20.0% 내려왔어요(손절선 −15%)'
    const offHigh = (symbol: string, codes: string[]) => ({
      ...trend(symbol, 5),
      label_ko: '고점에서 내려옴',
      triggers: codes.map((code) => ({ code, detail: code === 'trailing_stop' ? HIGH : '60일 평균 가격 아래로 16거래일째예요 (5거래일 이어지면 알려요)' })),
    })
    state.rules = { data: { checks: [offHigh('AAA', ['trailing_stop'])] } }
    renderList()
    const only = within(rows()[0]).getByTestId('attention-entry')
    expect(only).toHaveTextContent(`AAA고점에서 내려옴 · 현재가 $90.00${HIGH}`)
    expect(only).not.toHaveTextContent('60일 평균')
    cleanup()
    state.rules = { data: { checks: [offHigh('AAA', ['trailing_stop', 'below_ma'])] } }
    renderList()
    const both = within(rows()[0]).getByTestId('attention-entry')
    expect(both).toHaveTextContent(HIGH)
    expect(both).toHaveTextContent('60일 평균 가격 $95.00')
  })

  it('marks the rows that need the user in amber', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [] }
    renderList()
    const [stopRow, coach] = rows()
    expect(stopRow.querySelector('[data-tone="warn"] .bg-warn')).not.toBeNull()
    expect(coach.querySelector('[data-tone="warn"]')).not.toBeNull()
  })

  it('never draws a row that counts zero, and drops the card when only such rows are left', () => {
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 100 }] }
    state.rules = { data: { checks: [hold('AAA')] } }
    state.diagnosis = { data: { empty: false, policy_set: true, violations: [], weights: [] } }
    state.week = { data: { items: [{ kind: 'cash_missing', title_ko: '현금' }, { kind: 'policy_unset', title_ko: '정책' }] } }
    const { container } = renderList()
    expect(container).toBeEmptyDOMElement()
    expect(container.textContent).not.toMatch(/0건|0개|0종목/)
    cleanup()
    state.rules = { data: { checks: [stop('AAA', 5)] } }
    renderList()
    expect(rows()).toHaveLength(1)
    expect(screen.queryByText(/비중이 전체의|이번 주에 볼 것/)).toBeNull()
  })

  it('never nags about settings: no unsaved-policy or missing-cash row', () => {
    full()
    state.diagnosis = { data: { empty: false, policy_set: false, violations: [], weights: [] } }
    state.week = { data: { items: [{ kind: 'policy_unset', title_ko: '정책' }, { kind: 'cash_missing', title_ko: '현금' }, { kind: 'cash_stale', title_ko: '현금' }] } }
    const { container } = renderList()
    expect(container.textContent).not.toMatch(/미설정|정책을 저장|현금을 적/)
  })

  it('never uses an advice word, a grading word, a setting name, a gain/loss colour, an arrow or a bare "자세히"', () => {
    full()
    const { container } = renderList()
    for (const b of screen.getAllByRole('button', { name: /하나씩 보기|더 보기/ })) fireEvent.click(b)
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/[▲▼]|AM_|봉|%p|자세히/)
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="danger"]')).toBeNull()
  })

  it('keeps every coin in its own row when the coins are at their cap together (ISSUE-136)', () => {
    const blocked = { blocked_by: ['max_crypto_weight'], blocked_labels: ['코인 전체 최대 비중'] }
    const overCoins = { code: 'crypto_over_cap', severity: 'warn', label_ko: '코인 전체 최대 비중 넘음', detail: '코인', value: 45, limit: 30, subject: 'crypto' }
    // ETH was at its add-on price: the server sends `hold` now. The other two are sell reviews.
    const held = { ...hold('ETH-USD'), ...blocked, triggers: [{ code: 'add_step' }] }
    state.rules = { data: { checks: [{ ...stop('BTC-USD', 20), ...blocked }, { ...trend('SOL-USD', 5), ...blocked }, held] } }
    state.diagnosis = { data: { empty: false, policy_set: true, violations: [overCoins], weights: [] } }
    renderList()
    expect(rows()).toHaveLength(3)
    expect(rows()[0]).toHaveTextContent(/1종목이 내 손절선.*: BTC/)
    expect(rows()[1]).toHaveTextContent('코인 전체가 전체의 45%예요.')
    expect(rows()[2]).toHaveTextContent('60일 평균 아래 1종목: SOL')
    // The held coin wants nothing by itself, as a buy-more review never did: the coins' row says why.
    expect(document.body.textContent).not.toMatch(/ETH|max_crypto_weight/)
  })
})
