import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { GlossaryTerm } from '../api/client'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from '../lib/learn'
import { cardFromGlossary, FALLBACK_TERMS, GlossaryContext } from '../lib/terms'
import { Glossary } from './Glossary'

type Q = { data?: unknown; error?: unknown }
const state: { glossary: Q } = { glossary: {} }

vi.mock('../api/hooks', () => ({
  useGlossary: () => state.glossary,
}))

const term = (id: string, name_ko: string, short_ko: string, aliases: string[] = []): GlossaryTerm => ({
  id,
  name_ko,
  aliases,
  short_ko,
  body_ko: '',
  example_kind: null,
  lesson_ids: ['stop-loss-and-rules'],
  references: [],
})
const TERMS = [
  term('stop-loss-line', '손절선', '다시 생각해 보겠다고 정해 둔 가격이에요.', ['손절 기준']),
  term('etf', 'ETF', '여러 종목을 한 바구니에 담은 상품이에요.', ['상장지수펀드']),
  term('drawdown', '가장 깊은 하락', '고점에서 가장 많이 내려간 정도예요.'),
]

function renderPage() {
  const terms = (state.glossary.data as { terms?: GlossaryTerm[] } | undefined)?.terms
  const cards = terms ? new Map(terms.map((t) => [t.id, cardFromGlossary(t)])) : undefined
  return render(
    <MemoryRouter>
      <GlossaryContext.Provider value={{ cards }}>
        <Glossary />
      </GlossaryContext.Provider>
    </MemoryRouter>,
  )
}

const list = () => screen.getByTestId('glossary-list')
const names = () => within(list()).getAllByRole('listitem').map((li) => li.querySelector('p')?.textContent?.replace(', 뜻 보기', ''))

describe('Glossary', () => {
  beforeEach(() => {
    state.glossary = { data: { terms: TERMS, load_errors: [] } }
  })
  afterEach(cleanup)

  it('lists every word in the server order, each one opening its card', () => {
    renderPage()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('용어 사전')
    expect(names()).toEqual(['손절선', 'ETF', '가장 깊은 하락'])
    expect(screen.getByText('3개')).toBeInTheDocument()
    const word = within(list()).getByRole('button', { name: '가장 깊은 하락, 뜻 보기' })
    fireEvent.click(word)
    const card = screen.getByRole('dialog', { name: '가장 깊은 하락' })
    expect(card).toHaveTextContent('고점에서 가장 많이 내려간 정도예요.')
  })

  it('searches the names, other names and meanings, and says when nothing matches', () => {
    renderPage()
    const box = screen.getByRole('searchbox', { name: '용어 찾기' })
    fireEvent.change(box, { target: { value: '상장 지수' } })
    expect(names()).toEqual(['ETF'])
    fireEvent.change(box, { target: { value: '바구니' } })
    expect(names()).toEqual(['ETF'])
    fireEvent.change(box, { target: { value: '없는말' } })
    expect(screen.queryByTestId('glossary-list')).toBeNull()
    expect(screen.getByText("'없는말'에 맞는 말이 없어요.")).toBeInTheDocument()
    expect(screen.getByText('0개')).toBeInTheDocument()
  })

  it('shows a placeholder while loading', () => {
    state.glossary = {}
    renderPage()
    expect(screen.getByRole('status')).toHaveTextContent('불러오는 중')
    expect(screen.queryByTestId('glossary-list')).toBeNull()
  })

  it('falls back to the built-in cards with a note when the glossary fails', () => {
    state.glossary = { error: new Error('서버 오류') }
    renderPage()
    expect(screen.getByRole('status')).toHaveTextContent('용어 사전을 불러오지 못했어요')
    expect(names()).toEqual(Object.values(FALLBACK_TERMS).map((c) => c.name))
    expect(screen.queryByText('서버 오류')).toBeNull()
  })

  it('counts the words left out for failing their content check', () => {
    state.glossary = { data: { terms: TERMS, load_errors: [{ id: 'per', error: '본문이 짧음' }] } }
    renderPage()
    expect(screen.getByText('용어 1개는 내용 점검을 통과하지 못해 목록에서 뺐어요.')).toBeInTheDocument()
  })

  it('keeps the wording rules, no gain/loss colour, and leaves "not advice" to the frame footer', () => {
    const { container } = renderPage()
    const text = container.textContent ?? ''
    expect(text).not.toMatch(BANNED_WORDS_RE)
    expect(text).not.toMatch(GRADE_WORDS_RE)
    expect(text).toContain('공부 자료는 일반 원칙이며')
    // App.test checks the frame footer's "투자 조언이 아닙니다" on /learn/terms; the page says it no second time.
    expect(text).not.toContain('투자 조언')
    expect(container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="warn"]')).toBeNull()
  })
})
