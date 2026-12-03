import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ATTENTION_MAX } from '../lib/home'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { AttentionList } from './AttentionList'

type Q = { data?: unknown; error?: unknown }
const state: Record<'actions' | 'holdings' | 'rules' | 'diagnosis' | 'week', Q> = {
  actions: {},
  holdings: {},
  rules: {},
  diagnosis: {},
  week: {},
}
/** Whether a standard was chosen (`GET /api/coach/presets` `saved`). */
const standard = { saved: true as boolean | null }

vi.mock('../api/hooks', () => ({
  useCorporateActions: () => state.actions,
  useHoldings: () => state.holdings,
  useRuleCheck: () => state.rules,
  useCoachDiagnosis: () => state.diagnosis,
  useLearnWeek: () => state.week,
  useStandardState: () => ({ saved: standard.saved, defaultLabel: '보통' }),
}))

// Synthetic values only (AAA/BBB/CCC).
// The labels are the server's (`strategy/rules.py`).
// `below_stop` is the server's "at or under the one stop line, under the average cost".
const stop = (symbol: string, weight_pct: number) => ({ symbol, weight_pct, status: 'cut', label_ko: '손절선 아래', below_stop: true, stop_basis: 'avg_cost', triggers: [{ code: 'cut_loss' }] })
/** Under only the recent-high stop (higher than the average-cost one): still under the stop line. */
const trailingStop = (symbol: string, weight_pct: number) => ({ symbol, weight_pct, status: 'cut', label_ko: '손절선 아래', below_stop: true, stop_basis: 'trailing', triggers: [{ code: 'trailing_stop' }] })
const trend = (symbol: string, weight_pct: number) => ({ symbol, weight_pct, status: 'cut', label_ko: '60일 평균 아래', below_stop: false, triggers: [{ code: 'below_ma' }] })
const hold = (symbol: string) => ({ symbol, weight_pct: 10, status: 'hold', label_ko: '그대로 두기', below_stop: false, triggers: [] })
const overCap = { code: 'position_over_cap', severity: 'warn', label_ko: '한 종목 최대 비중 넘음', detail: 'AAA 비중 27.0%가 한 종목 최대 비중 20%를 넘어요', value: 27, limit: 20, subject: 'AAA' }
const full = () => {
  state.actions = { data: [{ id: 1, symbol: 'AAA', status: 'detected' }, { id: 2, symbol: 'AAA', status: 'confirmed' }] }
  // BBB's cost is 50x under its price.
  state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }, { symbol: 'BBB', avg_cost: 2, price: 100, weight: 5 }] }
  // AAA and CCC are past their stop line (the trigger code the backend sends for that); CCC is bigger.
  state.rules = { data: { checks: [stop('AAA', 3), stop('CCC', 9), hold('BBB')] } }
  state.diagnosis = { data: { empty: false, policy_set: true, violations: [overCap] } }
  state.week = { data: { items: [{ kind: 'earnings', title_ko: 'AAA 실적 발표' }, { kind: 'policy_unset', title_ko: '정책' }] } }
}

const renderList = () =>
  render(
    <MemoryRouter>
      <AttentionList />
    </MemoryRouter>,
  )

const rows = () => screen.getAllByRole('listitem')
/** The first link of each row: the next step a beginner can take. */
const nextHrefs = () => rows().map((li) => within(li).getAllByRole('link')[0].getAttribute('href'))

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

  it('keeps at most three rows, the most pressing first, each naming its biggest item with a next step', () => {
    full()
    renderList()
    expect(screen.getByRole('heading', { level: 2, name: '지금 확인할 것' })).toBeInTheDocument()
    expect(rows()).toHaveLength(ATTENTION_MAX)
    // My stop line (opening the biggest one), then the ledger checks; policy and study wait their turn.
    expect(nextHrefs()).toEqual(['/assets/CCC', '/transactions', '/transactions?check=1'])
    expect(rows()[0]).toHaveTextContent('2종목이 내 손절선, 뜻 보기 아래로 내려왔어요: CCC · AAA')
    expect(within(rows()[0]).getByRole('link', { name: 'CCC 화면에서 보기' })).toBeInTheDocument()
    // The expert page is the small second link.
    expect(within(rows()[0]).getByRole('link', { name: '내 규칙 점검 자세히 보기' })).toHaveAttribute('href', '/rules')
    expect(rows()[1]).toHaveTextContent('배당이나 액면분할 1건이 반영을 기다려요.')
    expect(rows()[2]).toHaveTextContent('평균단가, 뜻 보기가 이상해 보이는 종목이 1개 있어요: BBB.')
  })

  it('marks 손절선 and 한 종목 최대 비중 as terms with their meaning one tap away', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }] }
    renderList()
    expect(within(rows()[0]).getByRole('button', { name: '손절선, 뜻 보기' })).toBeInTheDocument()
    expect(rows()[1]).toHaveTextContent('AAA 비중이 전체의 27%예요. 내 기준은 한 종목 최대 비중, 뜻 보기 20%예요.')
    expect(within(rows()[1]).getByRole('button', { name: '한 종목 최대 비중, 뜻 보기' })).toBeInTheDocument()
    expect(within(rows()[1]).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/assets/AAA', '/coach'])
    expect(within(rows()[1]).queryByRole('link', { name: '내 기준 고르기' })).toBeNull()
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
      expect(within(row).getByRole('link', { name: '내 기준 고르기' })).toHaveAttribute('href', '/my-standard')
    }
  })

  it('shows the policy and the study rows when the more pressing ones are absent', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [{ symbol: 'AAA', avg_cost: 80, price: 100, weight: 27 }] }
    state.rules = { data: { checks: [hold('AAA')] } }
    renderList()
    expect(nextHrefs()).toEqual(['/assets/AAA', '/learn'])
    // Settings reminders (policy_unset) are not counted: one week item, not two.
    expect(rows()[1]).toHaveTextContent('이번 주에 볼 것 1개: AAA 실적 발표.')
  })

  it('counts the week as the learn page draws it: rule items of one kind are one line', () => {
    full()
    state.actions = { data: [] }
    state.holdings = { data: [] }
    state.rules = { data: { checks: [hold('AAA')] } }
    state.diagnosis = {}
    const near = (symbol: string) => ({ kind: 'rule_near_cut', symbol, title_ko: `${symbol} 손절선 5% 이내`, severity: 'soon' })
    state.week = { data: { items: [near('AAA'), near('BBB'), { kind: 'closure', title_ko: '휴장일', date: '2026-11-27', severity: 'setup' }] } }
    renderList()
    // Two lines on the learn page (the closure, then "손절선 가까운 종목 2개: …"), so 2 here.
    expect(screen.getByText(/이번 주에 볼 것/)).toHaveTextContent('이번 주에 볼 것 2개: 휴장일 외 1개.')
  })

  it('keeps the trend reviews a neutral row in the words of their chips, and the study row neutral', () => {
    state.rules = { data: { checks: [trend('AAA', 4), trend('BBB', 8), hold('CCC')] } }
    state.week = { data: { items: [{ kind: 'earnings', title_ko: 'AAA 실적 발표' }] } }
    renderList()
    const [trendRow, study] = rows()
    expect(trendRow).toHaveTextContent('60일 평균 아래 2종목: BBB · AAA. 내가 정한 추세 조건에 걸렸어요.')
    expect(trendRow.querySelector('[data-tone="neutral"]')).not.toBeNull()
    expect(study.querySelector('[data-tone="neutral"]')).not.toBeNull()
    expect(study.querySelector('[class*="warn"]')).toBeNull()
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
    state.diagnosis = { data: { empty: false, policy_set: true, violations: [] } }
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
    state.diagnosis = { data: { empty: false, policy_set: false, violations: [] } }
    state.week = { data: { items: [{ kind: 'policy_unset', title_ko: '정책' }, { kind: 'cash_missing', title_ko: '현금' }, { kind: 'cash_stale', title_ko: '현금' }] } }
    const { container } = renderList()
    expect(container.textContent).not.toMatch(/미설정|정책을 저장|현금을 적/)
  })

  it('never uses an advice word, a grading word, a setting name, a gain/loss colour or an arrow', () => {
    full()
    const { container } = renderList()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).not.toMatch(/[▲▼]|AM_|봉|%p/)
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="danger"]')).toBeNull()
  })
})
