import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Holding } from '../api/client'
import { CurrencyProvider } from '../lib/currency'
import { HOLDINGS_TEXT } from '../lib/home'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { LAYOUT_RULE_CHECKS, layoutHoldings } from '../testing/holdingRows'
import { HoldingsCard, HoldingsList } from './HoldingsList'

// As the backend sends them: one `chip_ko` for every sell review; the label and the trigger
// codes tell the stop line (AAA) from the trend conditions (CCC).
const RULE_CHECKS = {
  checks: [
    { symbol: 'AAA', status: 'cut', chip_ko: '팔지 다시 볼 때', label_ko: '손절선 아래', triggers: [{ code: 'cut_loss' }] },
    { symbol: 'BBB-USD', status: 'hold', chip_ko: '그대로 두기', label_ko: '그대로 두기', triggers: [] },
    { symbol: 'CCC', status: 'cut', chip_ko: '팔지 다시 볼 때', label_ko: '60일 평균 아래', triggers: [{ code: 'below_ma' }] },
  ],
}
/** What the rule-check hook answers; one test swaps in the layout fixture's checks. */
const rules = vi.hoisted(() => ({ data: undefined as unknown }))
/** What the kinds hook answers, and the symbols each call asked for. */
const kinds = vi.hoisted(() => ({ data: undefined as unknown, asked: [] as string[][] }))
/** `GET /api/coach/presets`' `saved` (D-040): not chosen yet unless a test says otherwise. */
const standard = vi.hoisted(() => ({ saved: false as boolean | null }))

// As the server sends them (synthetic): a stock with its sector line, a coin the server has no
// line for (its name stands in), and a 3x fund with the daily-reset caution.
const CAUTION = '매일 배수를 다시 맞춰서, 오래 들면 지수가 제자리여도 손해가 날 수 있어요'
const KINDS = [
  { symbol: 'AAA', kind: 'stock', label_ko: '주식', one_line_ko: '기술 업종 · 소프트웨어·반도체를 만드는 회사들', caution_ko: null, name_ko: null, short_ko: null, sector_ko: '기술' },
  { symbol: 'BBB-USD', kind: 'coin', label_ko: '코인', one_line_ko: null, caution_ko: null, name_ko: null, short_ko: null, sector_ko: null },
  { symbol: 'CCC', kind: 'etf', label_ko: 'ETF', one_line_ko: '나스닥100 하루 움직임의 3배를 따르는 ETF', caution_ko: CAUTION, name_ko: '가상운용 나스닥100 3배', short_ko: '나스닥100 3배', sector_ko: null },
]

// One request each for the whole list, joined by symbol. The list asks for nothing else: a hook
// it does not use is not in the mock, so calling one (the forecast, say) would throw here.
vi.mock('../api/hooks', () => ({
  useRuleCheck: () => ({ data: rules.data, error: null }),
  useAssetKinds: (symbols: string[]) => {
    kinds.asked.push([...symbols])
    return { data: kinds.data, error: null }
  },
  // Whose rules the chip's hover text names.
  useStandardState: () => ({ saved: standard.saved, defaultLabel: '보통' }),
}))

function holding(over: Partial<Holding>): Holding {
  return {
    symbol: 'AAA',
    // The backend names only coins; a stock's name is its ticker.
    name: 'AAA',
    asset_type: 'stock',
    currency: 'USD',
    quantity: 13,
    avg_cost: 80,
    cost_basis: 1040,
    price: 100,
    price_as_of: '2026-10-22T00:00:00',
    prev_close: 98.8,
    day_change: 1.2,
    day_change_pct: 1.21,
    day_change_krw: 1700,
    market_value: 1300,
    unrealized_pnl: 260,
    unrealized_pct: 25,
    realized_pnl: 0,
    dividends: 0,
    // Won figures as the backend sends them (cost at each trade date's rate): deliberately not
    // the dollar figure times one rate, so a test that recomputed them would fail.
    avg_cost_krw: 112_000,
    cost_basis_krw: 1_456_000,
    price_krw: 140_000,
    market_value_krw: 1_820_000,
    unrealized_pnl_krw: 364_000,
    unrealized_pct_krw: 25,
    realized_pnl_krw: 0,
    weight: 50,
    ...over,
  }
}

// Synthetic tickers only (AAA, BBB, CCC).
const rows = [
  holding({}),
  holding({
    symbol: 'BBB-USD',
    name: 'Fake Coin',
    asset_type: 'crypto',
    quantity: 0.5,
    avg_cost: 2, // 50x below the price: the import read something else as the unit price
    cost_basis: 1,
    price: 100,
    day_change: -3,
    day_change_pct: -2.5,
    day_change_krw: -4200,
    market_value: 50,
    unrealized_pnl: 49,
    unrealized_pct: 4900,
    unrealized_pct_krw: 4900,
    weight: 30,
  }),
  holding({
    symbol: 'CCC',
    name: 'CCC',
    quantity: 4,
    avg_cost: 110,
    cost_basis: 440,
    day_change: 6,
    day_change_pct: 3.4,
    day_change_krw: 8400,
    market_value: 400,
    unrealized_pnl: -40,
    unrealized_pct: -9.1,
    unrealized_pnl_krw: -30_000,
    unrealized_pct_krw: -6.5,
    weight: 20,
  }),
]

const sparklines = [
  { symbol: 'AAA', closes: [90, 95, 100] },
  { symbol: 'BBB-USD', closes: [] },
]

function renderIn(currency: 'KRW' | 'USD', ui: React.ReactElement) {
  localStorage.setItem('asset-manager.currency', currency)
  return render(
    <CurrencyProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </CurrencyProvider>,
  )
}

const renderList = (currency: 'KRW' | 'USD' = 'USD') =>
  renderIn(currency, <HoldingsList holdings={rows} sparklines={sparklines} />)
const renderCard = (currency: 'KRW' | 'USD' = 'USD') =>
  renderIn(currency, <HoldingsCard holdings={rows} sparklines={sparklines} />)

const items = () => screen.getAllByRole('listitem')
const order = () => items().map((li) => within(li).getAllByRole('link')[0].getAttribute('href'))
/** The row's two layouts: two lines on a phone, a table row from `sm` up (one is hidden by CSS). */
const phone = (li: HTMLElement) => li.querySelector('[data-layout="phone"]') as HTMLElement
const wide = (li: HTMLElement) => li.querySelector('[data-layout="wide"]') as HTMLElement
/** A figure with its (screen-reader) name right before it. */
const named = (scope: HTMLElement, name: string) => within(scope).getByText(name).parentElement as HTMLElement

beforeEach(() => {
  rules.data = RULE_CHECKS
  kinds.data = KINDS
  kinds.asked = []
  standard.saved = false
})

afterEach(() => {
  // No vitest globals, so Testing Library cannot auto-unmount between tests.
  cleanup()
  localStorage.clear()
})

describe('HoldingsList', () => {
  it('renders one linked row per holding, largest weight first, with a neutral avatar', () => {
    renderList()
    expect(items()).toHaveLength(3)
    expect(order()).toEqual(['/assets/AAA', '/assets/BBB-USD', '/assets/CCC'])
    expect(within(items()[0]).getAllByRole('link')).toHaveLength(1)
    expect(phone(items()[0])).toHaveClass('sm:hidden')
    expect(wide(items()[0])).toHaveClass('hidden', 'sm:flex')
    // The letter avatar is neutral: colour is left to gains, losses and warnings.
    const avatar = within(wide(items()[0])).getByText('A')
    expect(avatar).toHaveClass('bg-fill', 'text-ink')
    expect(avatar).toHaveAttribute('aria-hidden', 'true')
  })

  it('shows only what a beginner reads first: the name, what it is worth now, the P&L, the weight and my average cost', () => {
    renderList()
    for (const scope of [phone(items()[0]), wide(items()[0])]) {
      expect(named(scope, '평가금액')).toHaveTextContent('평가금액 $1,300.00')
      expect(named(scope, '손익')).toHaveTextContent('손익 ▲+$260.00(+25.0%)')
      expect(within(named(scope, '손익')).getByText(/\+\$260\.00/)).toHaveClass('text-gain')
      // The weight, named, from the server's `weight` (percent), in neutral grey.
      const weight = scope.querySelector('[data-slot="weight"]') as HTMLElement
      expect(weight.textContent?.replace(/\s+/g, ' ').trim()).toBe('비중 50%')
      expect(weight.className).not.toMatch(/gain|loss|warn|accent/)
      // The money put in and the quantity are on the asset page; the cost is named "평균단가" only.
      expect(scope.textContent).not.toMatch(/내 단가|평단|평균 단가|매입금액|수량|전일 대비/)
    }
    expect(phone(items()[2]).querySelector('[data-slot="weight"]')).toHaveTextContent('비중 20%')
  })

  it('shows a loss as an amount and a rate too, in blue with a down arrow', () => {
    renderList()
    for (const scope of [phone(items()[2]), wide(items()[2])]) {
      expect(named(scope, '손익')).toHaveTextContent('손익 ▼−$40.00(−9.1%)')
      expect(within(named(scope, '손익')).getByText(/−\$40\.00/)).toHaveClass('text-loss')
    }
  })

  it("takes the won figures from the backend as they are, never the dollar figure times today's rate", () => {
    renderList('KRW')
    for (const scope of [phone(items()[0]), wide(items()[0])]) {
      expect(named(scope, '평가금액').textContent).toBe('평가금액 1,820,000원')
      expect(named(scope, '손익')).toHaveTextContent('손익 ▲+364,000원(+25.0%)')
      expect(scope.textContent).not.toContain('$')
    }
  })

  it('puts the kind badge and the server line under the name, in neutral grey', () => {
    renderList()
    const slot = (li: HTMLElement, layout: (li: HTMLElement) => HTMLElement) =>
      layout(li).querySelector('[data-slot="kind"]') as HTMLElement
    // Wide: the full line. Phone: the short form, so no figure in it is cut by the ellipsis.
    expect(slot(items()[0], wide)).toHaveTextContent('종류 주식기술 업종 · 소프트웨어·반도체를 만드는 회사들')
    expect(slot(items()[2], wide)).toHaveTextContent('종류 ETF나스닥100 하루 움직임의 3배를 따르는 ETF')
    expect(slot(items()[0], phone).textContent).toBe('종류 주식기술 업종')
    // The phone row names the fund without its issuer.
    expect(slot(items()[2], phone).textContent).toBe('종류 ETF나스닥100 3배')
    for (const layout of [phone, wide]) {
      // No line from the server: the coin's name the backend gives stands in.
      expect(slot(items()[1], layout)).toHaveTextContent('종류 코인Fake Coin')
      const badge = within(slot(items()[2], layout)).getByText('ETF', { exact: true })
      expect(badge).toHaveClass('bg-fill', 'text-ink-2')
      expect(badge.className).not.toMatch(/gain|loss|warn|accent/)
    }
    // One request for the list, in a fixed order the sort control does not change.
    expect(kinds.asked.at(-1)).toEqual(['AAA', 'BBB-USD', 'CCC'])
  })

  it("falls back to a coin's name while the kinds load, and repeats nothing for a stock", () => {
    kinds.data = undefined
    renderList()
    expect(within(phone(items()[1]).querySelector('[data-slot="kind"]') as HTMLElement).getByText('Fake Coin')).toBeInTheDocument()
    // A stock's name is its ticker: nothing is repeated under it.
    expect(phone(items()[0]).querySelector('[data-slot="kind"]')?.textContent).toBe('')
    expect(screen.queryByTestId('kind-caution')).toBeNull()
  })

  it("puts a leveraged fund's caution in grey under its row, outside the row link", () => {
    renderList()
    const caution = within(items()[2]).getByTestId('kind-caution')
    expect(caution).toHaveTextContent(`알아 둘 점 · ${CAUTION}`)
    expect(caution).toHaveClass('text-ink-2')
    expect(caution.className).not.toMatch(/warn|gain|loss/)
    expect(caution.closest('a')).toBeNull()
    expect(within(items()[0]).queryByTestId('kind-caution')).toBeNull()
  })

  it('gives every phone row the same four lines, whatever the lengths of its numbers', () => {
    rules.data = LAYOUT_RULE_CHECKS
    renderIn('KRW', <HoldingsList holdings={layoutHoldings()} />)
    const blocks = items().map(phone)
    expect(blocks.length).toBeGreaterThanOrEqual(5)
    const shape = (block: HTMLElement) => Array.from(block.children, (line) => ({ classes: line.className, cells: line.children.length }))
    const first = shape(blocks[0])
    expect(first).toHaveLength(4)
    for (const block of blocks) {
      expect(shape(block)).toEqual(first)
      // What the screen check measures in a real browser: these rows must all be one height.
      expect(block).toHaveAttribute('data-even-height', 'holdings-phone')
      for (const line of block.children) {
        expect(line).toHaveClass('flex', 'items-center', 'justify-between', 'whitespace-nowrap')
        expect(line.className).toMatch(/(^| )h-[56]( |$)/)
      }
    }
  })

  it('names the column over the list in the same words the rows say', () => {
    const { container } = renderList()
    const header = within(container.querySelector('[aria-hidden="true"].hidden') as HTMLElement)
    expect(header.getByText(HOLDINGS_TEXT.valueColumn)).toBeInTheDocument()
    expect(header.getByText(HOLDINGS_TEXT.nameColumn)).toBeInTheDocument()
    expect(header.getByText(HOLDINGS_TEXT.weightColumn)).toBeInTheDocument()
    expect(header.getByText(HOLDINGS_TEXT.costColumn)).toBeInTheDocument()
    expect(header.getByText(HOLDINGS_TEXT.sparkColumn)).toHaveClass('hidden', 'lg:block')
    expect(items()[0].querySelector('polyline')).not.toBeNull()
    expect(items()[1].querySelector('polyline')).toBeNull()
  })

  it('links a suspicious average cost to the check list, in amber, outside the row link', () => {
    renderList()
    const flagged = items()[1]
    const fix = within(flagged).getByRole('link', { name: HOLDINGS_TEXT.costCheckLink })
    expect(fix).toHaveAttribute('href', '/transactions?check=1')
    expect(fix).toHaveClass('text-warn')
    expect(fix.className).not.toMatch(/gain|loss|danger/)
    expect(within(items()[0]).queryByText(/단가 확인/)).toBeNull()
    expect(flagged.querySelector('a a')).toBeNull()
  })

  it('shows only the stop-line chip: trend reviews and 관망 stay on the asset and rules pages', () => {
    const { container } = renderList()
    for (const scope of [phone, wide]) {
      expect(within(scope(items()[0])).getByText('손절선 아래')).toHaveClass('bg-warn-soft', 'text-warn')
    }
    expect(container.textContent).not.toMatch(/관망|그대로 두기|60일 평균 아래|고점에서 내려옴|더 살지 볼 때|추매 검토|팔지 다시 볼 때/)
    cleanup()
    rules.data = LAYOUT_RULE_CHECKS
    const layout = renderIn('KRW', <HoldingsList holdings={layoutHoldings()} />).container
    expect(within(layout).getAllByText('손절선 아래')).toHaveLength(2) // CCC, phone and wide
    expect(layout.textContent).not.toMatch(/관망|그대로 두기|60일 평균 아래|고점에서 내려옴|더 살지 볼 때|추매 검토/)
  })

  it('keeps the wording rules in everything it writes, tooltips included', () => {
    const { container } = renderList()
    const tooltips = Array.from(container.querySelectorAll('[title]'), (el) => el.getAttribute('title') ?? '')
    for (const text of [container.textContent ?? '', ...tooltips]) {
      expect(text, text).not.toMatch(BANNED_WORDS_RE)
      expect(text, text).not.toMatch(GRADE_WORDS_RE)
      expect(text, text).not.toMatch(/신호|저평가|고평가|AM_|봉|%p/)
    }
    expect(screen.getByRole('list', { name: HOLDINGS_TEXT.title })).toBeInTheDocument()
  })

  it('shows no forecast line: the range lives on the asset page and on /portfolio', () => {
    const { container } = renderList()
    expect(container.textContent).not.toMatch(/변동 범위|10번 중 8번|참고용|오를 확률/)
  })

  it('keeps every piece of text at 13px or more', () => {
    const { container } = renderList()
    const sizes = Array.from(container.querySelectorAll('*')).flatMap((el) =>
      Array.from((el.getAttribute('class') ?? '').matchAll(/text-\[(\d+)px\]/g), (m) => Number(m[1])),
    )
    expect(sizes.length).toBeGreaterThan(5)
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(13)
    expect(container.querySelector('.text-xs')).toBeNull()
  })
})

describe('HoldingsCard', () => {
  it('titles the card and offers a labelled sort on the title line, by weight until changed', () => {
    renderCard()
    expect(screen.getByRole('heading', { level: 2, name: '보유 종목' })).toBeInTheDocument()
    const sort = screen.getByRole('radiogroup', { name: '정렬' })
    expect(within(sort).getAllByRole('radio').map((r) => r.textContent)).toEqual(['비중순', '수익률순', '변동순'])
    expect(within(sort).getByRole('radio', { name: '비중순' })).toBeChecked()
    expect(order()).toEqual(['/assets/AAA', '/assets/BBB-USD', '/assets/CCC'])
  })

  it('re-orders by return, with the suspicious-cost holding last instead of on top', () => {
    renderCard()
    fireEvent.click(screen.getByRole('radio', { name: '수익률순' }))
    expect(order()).toEqual(['/assets/AAA', '/assets/CCC', '/assets/BBB-USD'])
  })

  it('orders by the return in the currency on screen: the won order is not the dollar order', () => {
    const pair = [
      holding({ symbol: 'AAA', name: 'AAA', unrealized_pct: 9, unrealized_pct_krw: 4, weight: 60 }),
      holding({ symbol: 'CCC', name: 'CCC', unrealized_pct: 5, unrealized_pct_krw: 12, weight: 40 }),
    ]
    renderIn('USD', <HoldingsCard holdings={pair} />)
    fireEvent.click(screen.getByRole('radio', { name: '수익률순' }))
    expect(order()).toEqual(['/assets/AAA', '/assets/CCC'])
    cleanup()
    renderIn('KRW', <HoldingsCard holdings={pair} />)
    fireEvent.click(screen.getByRole('radio', { name: '수익률순' }))
    expect(order()).toEqual(['/assets/CCC', '/assets/AAA'])
  })

  it('re-orders by the latest move, biggest rise first', () => {
    renderCard()
    fireEvent.click(screen.getByRole('radio', { name: '변동순' }))
    expect(order()).toEqual(['/assets/CCC', '/assets/AAA', '/assets/BBB-USD'])
  })
})

describe('HoldingsList rule chip hover text (D-040)', () => {
  const titles = () => Array.from(document.querySelectorAll('[title]'), (el) => el.getAttribute('title'))

  it('names the default standard before one was chosen, never "내가 정한"', () => {
    renderList()
    // The stop-line chip on AAA, in the phone and the wide row.
    expect(titles()).toEqual(['기본 기준(보통)으로 점검한 결과예요. 예측이 아닙니다.', '기본 기준(보통)으로 점검한 결과예요. 예측이 아닙니다.'])
  })

  it('says "내가 정한" once a standard was saved, and names nobody while it is unknown', () => {
    standard.saved = true
    renderList()
    expect(new Set(titles())).toEqual(new Set(['내가 정한 규칙의 점검 결과예요. 예측이 아닙니다.']))
    cleanup()
    standard.saved = null
    renderList()
    expect(new Set(titles())).toEqual(new Set(['규칙 점검 결과예요. 예측이 아닙니다.']))
  })
})

describe('HoldingsList average cost (user request 2026-12-02)', () => {
  const slotText = (scope: HTMLElement, slot: string) =>
    (scope.querySelector(`[data-slot="${slot}"]`) as HTMLElement).textContent?.replace(/\s+/g, ' ').trim()

  it('shows my average cost beside the price now, named on the phone and under a column name from sm up', () => {
    renderList()
    expect(slotText(phone(items()[0]), 'avg-cost')).toBe('평균단가 $80.00')
    expect(slotText(phone(items()[0]), 'price')).toBe('현재가 $100.00')
    // The wide row says the same names to a screen reader; the eye reads them in the column name.
    expect(slotText(wide(items()[0]), 'avg-cost')).toBe('평균단가 $80.00')
    expect(slotText(wide(items()[0]), 'price')).toBe('현재가 $100.00')
    expect(HOLDINGS_TEXT.costColumn).toBe(`${HOLDINGS_TEXT.avgCost} · ${HOLDINGS_TEXT.price}`)
  })

  it("takes the won average cost from the backend (each trade date's rate), never dollars times today's rate", () => {
    renderList('KRW')
    for (const scope of [phone(items()[0]), wide(items()[0])]) {
      // Here 80 x today's 1,400 happens to equal the server's value too; CCC below tells them apart.
      expect(slotText(scope, 'avg-cost')).toBe('평균단가 112,000원')
      expect(slotText(scope, 'price')).toBe('현재가 140,000원')
    }
    const ccc = items()[2]
    // CCC's dollar cost is 110 at a 1,400 rate (154,000 won); the server's won cost is 112,000.
    expect(slotText(phone(ccc), 'avg-cost')).toBe('평균단가 112,000원')
  })

  it('draws the average cost and the price in neutral grey: no gain or loss colour, no arrow', () => {
    renderList()
    for (const li of items()) {
      for (const scope of [phone(li), wide(li)]) {
        for (const slot of ['avg-cost', 'price']) {
          const el = scope.querySelector(`[data-slot="${slot}"]`) as HTMLElement
          expect(el.outerHTML).not.toMatch(/gain|loss|warn|accent/)
          expect(el.textContent).not.toMatch(/[▲▼+]/)
        }
      }
    }
  })

  it('keeps the cost check under the suspicious row as it was', () => {
    renderList()
    expect(slotText(phone(items()[1]), 'avg-cost')).toBe('평균단가 $2.00')
    expect(within(items()[1]).getByRole('link', { name: HOLDINGS_TEXT.costCheckLink })).toHaveClass('text-warn')
  })

  it('explains the word once under the list, as a term card outside every row link', () => {
    renderList()
    const note = screen.getByTestId('cost-note')
    expect(note.closest('a')).toBeNull()
    expect(note.closest('li')).toBeNull()
    const term = within(note).getByRole('button', { name: /평균단가/ })
    expect(term).toHaveAttribute('aria-expanded', 'false')
    expect(note.textContent).toContain('내가 산 값의 평균')
    // One card for the list, not one per row.
    expect(screen.getAllByTestId('cost-note')).toHaveLength(1)
  })
})
