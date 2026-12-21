import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { GlossaryMine } from '../api/client'
import { GlossaryContext, TERMS, type GlossaryContextValue, type TermCard } from '../lib/terms'
import { Term, TermText } from './Term'

function renderTerm(node: React.ReactNode, ctx?: GlossaryContextValue) {
  const body = (
    <MemoryRouter>
      <p>
        앞 문장 {node} 뒤 문장
      </p>
      <button type="button">다른 곳</button>
    </MemoryRouter>
  )
  return render(ctx ? <GlossaryContext.Provider value={ctx}>{body}</GlossaryContext.Provider> : body)
}

describe('Term', () => {
  afterEach(() => cleanup())

  it('is a button that says it opens a meaning, closed at first', () => {
    renderTerm(<Term id="stop-loss-line" />)
    const button = screen.getByRole('button', { name: '손절선, 뜻 보기' })
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(button).not.toHaveAttribute('aria-controls')
    expect(screen.queryByRole('dialog')).toBeNull()
    // Neutral colours only: no accent, gain/loss or warning colour on the word (the app-wide
    // keyboard focus ring is the only accent).
    const colours = button.className.split(/\s+/).filter((c) => !c.startsWith('focus-visible:'))
    expect(colours.join(' ')).not.toMatch(/accent|gain|loss|warn/)
  })

  it('opens a named card, points the button at it, moves focus in, and links to the lesson', () => {
    renderTerm(<Term id="stop-loss-line" />)
    const button = screen.getByRole('button', { name: '손절선, 뜻 보기' })
    fireEvent.click(button)
    const dialog = screen.getByRole('dialog', { name: '손절선' })
    expect(button).toHaveAttribute('aria-expanded', 'true')
    expect(button).toHaveAttribute('aria-controls', dialog.id)
    expect(document.activeElement).toBe(dialog)
    expect(dialog).toHaveTextContent(TERMS['stop-loss-line'].short)
    expect(screen.getByRole('link', { name: /자세히 배우기/ })).toHaveAttribute('href', '/learn/stop-loss-and-rules')
  })

  it('closes on Esc and on 닫기 with focus back on the word', () => {
    renderTerm(<Term id="weight" />)
    const button = screen.getByRole('button', { name: '비중, 뜻 보기' })
    fireEvent.click(button)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(document.activeElement).toBe(button)

    fireEvent.click(button)
    fireEvent.click(screen.getByRole('button', { name: '닫기' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('closes on a tap elsewhere without taking focus there', () => {
    renderTerm(<Term id="etf" />)
    fireEvent.click(screen.getByRole('button', { name: 'ETF, 뜻 보기' }))
    fireEvent.pointerDown(screen.getByRole('button', { name: '다른 곳' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('stays open on a tap inside the card, and without the server shows "내 돈으로 보면" only when given', () => {
    renderTerm(<Term id="average-cost" mine="AAA 한 주 80달러" />)
    fireEvent.click(screen.getByRole('button', { name: '평균단가, 뜻 보기' }))
    const dialog = screen.getByRole('dialog', { name: '평균단가' })
    fireEvent.pointerDown(dialog)
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(dialog).toHaveTextContent('내 돈으로 보면AAA 한 주 80달러')
    cleanup()
    renderTerm(<Term id="weight" />)
    fireEvent.click(screen.getByRole('button', { name: '비중, 뜻 보기' }))
    expect(screen.getByRole('dialog').textContent).not.toContain('내 돈으로 보면')
  })

  it('draws only spans, so it can sit inside a sentence', () => {
    const { container } = renderTerm(<Term id="sp500" />)
    fireEvent.click(screen.getByRole('button', { name: 'S&P500, 뜻 보기' }))
    const p = container.querySelector('p') as HTMLElement
    expect(p.querySelector('div, p, section, h1, h2, h3')).toBeNull()
  })

  it('draws a word with no card at all as plain text, not a button', () => {
    renderTerm(<Term id="kimchi-premium">김치 프리미엄</Term>)
    expect(screen.queryByRole('button', { name: /뜻 보기/ })).toBeNull()
    expect(document.querySelector('p')).toHaveTextContent('앞 문장 김치 프리미엄 뒤 문장')
  })
})

describe('Term with the server glossary', () => {
  afterEach(() => cleanup())

  const serverCard: TermCard = {
    id: 'weight',
    name: '비중',
    short: '서버가 준 한 줄 뜻이에요.',
    lessonId: 'diversification-basics',
    exampleKind: 'concentration',
  }
  const mine: GlossaryMine = {
    term_id: 'weight',
    example_kind: 'concentration',
    available: true,
    lines_ko: ['가장 큰 종목은 AAA, 내 투자의 30%예요.', '지금 점검 기준의 한 종목 최대 비중은 20%예요.'],
    caveat_ko: null,
    reason_ko: null,
  }

  it('asks for the cards when one opens, shows the server card and its "내 돈으로 보면" lines', async () => {
    const want = vi.fn()
    const loadMine = vi.fn(() => Promise.resolve(mine))
    renderTerm(<Term id="weight" />, { cards: new Map([['weight', serverCard]]), want, loadMine })
    expect(want).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '비중, 뜻 보기' }))
    expect(want).toHaveBeenCalled()
    expect(loadMine).toHaveBeenCalledWith('weight')
    const dialog = screen.getByRole('dialog', { name: '비중' })
    expect(dialog).toHaveTextContent('서버가 준 한 줄 뜻이에요.')
    expect(screen.getByRole('link', { name: /자세히 배우기/ })).toHaveAttribute('href', '/learn/diversification-basics')
    await act(async () => {})
    expect(screen.getByTestId('term-mine')).toHaveTextContent(`내 돈으로 보면${mine.lines_ko.join('')}`)
    // Facts in plain ink: no gain/loss colour, no arrow.
    expect(screen.getByTestId('term-mine').innerHTML).not.toMatch(/text-(gain|loss|warn)/)
    expect(screen.getByTestId('term-mine').textContent).not.toMatch(/[▲▼]/)
  })

  it('says why there is no example, and asks nothing for a word without one', async () => {
    const loadMine = vi.fn(() => Promise.resolve({ ...mine, available: false, lines_ko: [], reason_ko: '아직 넣은 종목이 없어 내 기록으로 볼 예시가 없어요.' }))
    renderTerm(<Term id="weight" />, { cards: new Map([['weight', serverCard]]), loadMine })
    fireEvent.click(screen.getByRole('button', { name: '비중, 뜻 보기' }))
    await act(async () => {})
    expect(screen.getByTestId('term-mine')).toHaveTextContent('아직 넣은 종목이 없어 내 기록으로 볼 예시가 없어요.')
    cleanup()
    loadMine.mockClear()
    renderTerm(<Term id="stop-loss-line" />, { cards: undefined, loadMine })
    fireEvent.click(screen.getByRole('button', { name: '손절선, 뜻 보기' }))
    expect(loadMine).not.toHaveBeenCalled()
  })

  it('keeps the fallback card and shows no example box when the example fails', async () => {
    const loadMine = vi.fn(() => Promise.reject(new Error('네트워크')))
    renderTerm(<Term id="weight" />, { cards: undefined, loadMine })
    fireEvent.click(screen.getByRole('button', { name: '비중, 뜻 보기' }))
    await act(async () => {})
    expect(screen.getByRole('dialog')).toHaveTextContent(TERMS.weight.short)
    expect(screen.queryByTestId('term-mine')).toBeNull()
  })

  it('opens any server word by its id, including ones with no built-in card', () => {
    const kimchi: TermCard = { id: 'kimchi-premium', name: '김치 프리미엄', short: '서버 뜻.', lessonId: 'crypto-specifics', exampleKind: null }
    renderTerm(<Term id="kimchi-premium" />, { cards: new Map([['kimchi-premium', kimchi]]) })
    fireEvent.click(screen.getByRole('button', { name: '김치 프리미엄, 뜻 보기' }))
    expect(screen.getByRole('dialog', { name: '김치 프리미엄' })).toHaveTextContent('서버 뜻.')
  })
})

describe('TermText', () => {
  afterEach(() => cleanup())

  it('draws the text pieces as text and the term pieces as buttons, in order', () => {
    renderTerm(<TermText segments={['한 종목 ', { term: 'weight' }, '과 ', { term: 'stop-loss-line' }]} />)
    expect(screen.getAllByRole('button', { name: /뜻 보기/ }).map((b) => b.textContent)).toEqual(['비중, 뜻 보기', '손절선, 뜻 보기'])
    expect(document.querySelector('p')).toHaveTextContent('앞 문장 한 종목 비중, 뜻 보기과 손절선, 뜻 보기 뒤 문장')
  })
})
