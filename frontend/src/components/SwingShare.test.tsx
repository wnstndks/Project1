import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { CoachContribution, CoachContributions, CoachDiagnosis, CoachRiskWindow } from '../api/client'
import { SwingShare } from './SwingShare'

// Synthetic values only (public repo). Shares add up to 100, as the server sends them.
const item = (symbol: string, weight: number, share: number): CoachContribution => ({
  symbol,
  weight_pct: weight,
  invested_weight_pct: weight,
  standalone_vol_pct: 30,
  contribution_pct: share,
  vol_contribution_pct: share / 4,
})

const contributions = (over: Partial<CoachContributions> = {}): CoachContributions => ({
  usable: true,
  reason: null,
  rows: 250,
  start: '2025-10-16',
  end: '2026-10-16',
  annual_vol_pct: 25,
  coverage_pct: 100,
  items: [item('AAA', 10, 25), item('BBB-USD', 40, 45), item('CCC', 50, 30)].sort((a, b) => b.contribution_pct - a.contribution_pct),
  excluded: [],
  ...over,
})

const riskWindow = (name: string, c: CoachContributions): CoachRiskWindow => ({
  name,
  grid: 'stock',
  periods_per_year: 252,
  rows: c.rows,
  start: c.start,
  end: c.end,
  annual_vol_pct: 25,
  swing_1sigma_krw: 10_000_000,
  max_drawdown_pct: 12.5,
  drawdown_peak: null,
  drawdown_trough: null,
  coverage_pct: 100,
  included: c.items.map((i) => i.symbol),
  excluded: c.excluded,
  method: 'ledoit_wolf',
  usable: true,
  reason: null,
  peak_at_window_start: false,
  contributions: c,
})

const diagnosis = (...windows: CoachRiskWindow[]): Pick<CoachDiagnosis, 'risk'> => ({
  risk: { windows, actual: null, actual_error: null },
})

const BANNED = /추천|사세요|파세요|오를|예상 수익/
const block = () => screen.getByRole('region', { name: '어느 종목이 흔들림을 만드나' })
const rows = () => within(block()).getAllByRole('listitem')

afterEach(cleanup)

describe('어느 종목이 흔들림을 만드나', () => {
  it('lists each holding with its weight and its share of the swing, in the order the server sent', () => {
    render(<SwingShare d={diagnosis(riskWindow('1y', contributions()))} />)
    expect(rows().map((r) => r.textContent)).toEqual([
      // "지금 비중": the one name a weight has where it feeds a calculation (ISSUE-104).
      'BBB지금 비중 40.0% · 흔들림 몫 45.0%',
      'CCC지금 비중 50.0% · 흔들림 몫 30.0%',
      'AAA지금 비중 10.0% · 흔들림 몫 25.0%',
    ])
    expect(within(block()).getByText(/몫은 모두 더하면 100%이고, 비중은 현금을 뺀 지금 가치 기준이에요/)).toBeInTheDocument()
  })

  it('says the widest mismatch in one sentence: small weight, large share', () => {
    render(<SwingShare d={diagnosis(riskWindow('1y', contributions()))} />)
    expect(within(block()).getByText('AAA는 지금 비중은 10%인데 흔들림의 25%를 만들어요.')).toBeInTheDocument()
  })

  it('says the shares follow the weights when no holding stands out', () => {
    const even = contributions({ items: [item('AAA', 50, 52), item('CCC', 50, 48)] })
    render(<SwingShare d={diagnosis(riskWindow('1y', even))} />)
    expect(within(block()).getByText('종목마다 흔들림 몫이 지금 비중과 비슷해요.')).toBeInTheDocument()
  })

  it('names the window and says it is the past, with what the bar and the tick are', () => {
    render(<SwingShare d={diagnosis(riskWindow('1y', contributions()))} />)
    const note = within(block()).getByText(/지난 1년 \(250일\) 기준/)
    expect(note).toHaveTextContent('막대는 흔들림 몫, 세로선은 지금 비중이에요.')
    expect(note).toHaveTextContent('과거는 미래를 보장하지 않습니다.')
  })

  it('switches between the windows, and has no toggle when there is only one', () => {
    const three = contributions({ rows: 740, items: [item('CCC', 50, 70), item('AAA', 10, 5), item('BBB-USD', 40, 25)] })
    const { unmount } = render(<SwingShare d={diagnosis(riskWindow('1y', contributions()), riskWindow('3y', three))} />)
    const toggle = screen.getByRole('radiogroup', { name: '흔들림 몫을 계산한 기간' })
    expect(within(toggle).getByRole('radio', { name: '1년' })).toBeChecked()
    fireEvent.click(within(toggle).getByRole('radio', { name: '3년' }))
    expect(rows()[0]).toHaveTextContent('CCC지금 비중 50.0% · 흔들림 몫 70.0%')
    expect(within(block()).getByText(/지난 3년 \(740일\) 기준/)).toBeInTheDocument()
    expect(within(block()).getByText('CCC는 지금 비중은 50%인데 흔들림의 70%를 만들어요.')).toBeInTheDocument()
    unmount()
    render(<SwingShare d={diagnosis(riskWindow('1y', contributions()))} />)
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument()
  })

  it('writes a negative share with a real minus and says it steadied the rest', () => {
    const hedge = contributions({ items: [item('AAA', 60, 108), item('BBB-USD', 40, -8)] })
    render(<SwingShare d={diagnosis(riskWindow('1y', hedge))} />)
    const last = rows()[1]
    expect(last).toHaveTextContent('비중 40.0% · 흔들림 몫 −8.0%')
    expect(last).toHaveTextContent('다른 종목과 반대로 움직여 전체 흔들림을 줄였어요')
    expect(rows()[0]).not.toHaveTextContent('반대로 움직여')
    // No bar is drawn for a share below zero; the sentence carries it.
    expect(last.querySelector<HTMLElement>('[aria-hidden] > div')!.style.width).toBe('0%')
  })

  it('keeps a mirror pair (+270% beside −170%) inside the card: true numbers, clamped bars, and says why', () => {
    // Two holdings that move against each other: the shares still add up to 100.
    const pair = contributions({ items: [item('BBB-USD', 50, 270), item('AAA', 50, -170)] })
    render(<SwingShare d={diagnosis(riskWindow('1y', pair))} />)
    const [big, negative] = rows()
    // The numbers are the true shares, not the drawn widths.
    expect(big).toHaveTextContent('비중 50.0% · 흔들림 몫 270.0%')
    expect(negative).toHaveTextContent('비중 50.0% · 흔들림 몫 −170.0%')
    const mark = (row: HTMLElement) => row.querySelector<HTMLElement>('[aria-hidden="true"]')!
    const bar = (row: HTMLElement) => mark(row).children[0] as HTMLElement
    const tick = (row: HTMLElement) => mark(row).children[1] as HTMLElement
    // The bar stops at the end of its track; a share below zero draws no bar at all.
    expect(bar(big).style.width).toBe('100%')
    expect(bar(negative).style.width).toBe('0%')
    for (const row of [big, negative]) {
      const width = Number.parseFloat(bar(row).style.width)
      expect(width).toBeGreaterThanOrEqual(0)
      expect(width).toBeLessThanOrEqual(100)
      // The weight tick stays on the 0–100% scale: 50% is the middle of the track.
      expect(tick(row).style.left).toBe('50%')
      expect(bar(row).style.left).toBe('')
      expect(bar(row).className).toContain('left-0')
    }
    expect(negative).toHaveTextContent('다른 종목과 반대로 움직여 전체 흔들림을 줄였어요')
    expect(big).not.toHaveTextContent('반대로 움직여')
    expect(big).toHaveTextContent('몫이 100%를 넘어 막대는 끝까지만 그렸어요. 숫자가 실제 값이에요.')
    expect(negative).not.toHaveTextContent('막대는 끝까지만')
    // The headline explains the odd numbers instead of "비중은 50%인데 흔들림의 270%".
    expect(within(block()).getByText(/서로 반대로 움직인 종목이 있어, 한쪽 몫은 100%를 넘고 다른 쪽은 0%보다 작아요/)).toBeInTheDocument()
    expect(block().textContent).not.toMatch(/흔들림의 270%를 만들어요/)
  })

  it('lists a holding left out for a short history, and never gives it a share', () => {
    const short = contributions({
      coverage_pct: 80,
      items: [item('AAA', 60, 55), item('CCC', 40, 45)],
      excluded: [{ symbol: 'BBB-USD', bars: 35 }],
    })
    render(<SwingShare d={diagnosis(riskWindow('1y', short))} />)
    expect(rows()).toHaveLength(2)
    expect(within(block()).getByText(/이력이 짧아 몫을 계산하지 않은 종목: BBB \(이력 35일\)/)).toBeInTheDocument()
  })

  it('gives the server reason instead of rows when the window cannot be computed', () => {
    const none = contributions({ usable: false, reason: '겹치는 날이 80일로 120일보다 적습니다', rows: 0, items: [] })
    render(<SwingShare d={diagnosis(riskWindow('1y', none))} />)
    expect(within(block()).getByText('계산하지 못했어요: 겹치는 날이 80일로 120일보다 적습니다')).toBeInTheDocument()
    expect(within(block()).queryAllByRole('listitem')).toHaveLength(0)
    expect(block().textContent).not.toMatch(/0\.0%/)
  })

  it('says so when there is no window at all', () => {
    render(<SwingShare d={diagnosis()} />)
    expect(within(block()).getByText('과거 변동 자료가 없어요.')).toBeInTheDocument()
  })

  it('folds a long ledger: the six largest shares first, the rest one tap away', () => {
    const many = contributions({
      items: Array.from({ length: 9 }, (_, i) => item(`S${String.fromCharCode(65 + i)}`, 100 / 9, 20 - i * 2)),
    })
    render(<SwingShare d={diagnosis(riskWindow('1y', many))} />)
    expect(within(block()).getByText('나머지 3종목 보기')).toBeInTheDocument()
    const folded = within(block()).getByText('나머지 3종목 보기').closest('details')!
    expect(within(folded).getAllByRole('listitem')).toHaveLength(3)
    expect(rows()).toHaveLength(9)
  })

  it('draws every bar and tick on one scale, hidden from assistive tech, in the neutral series colour', () => {
    render(<SwingShare d={diagnosis(riskWindow('1y', contributions()))} />)
    const marks = rows().map((r) => r.querySelector<HTMLElement>('[aria-hidden="true"]')!)
    const widths = marks.map((m) => (m.children[0] as HTMLElement).style.width)
    const ticks = marks.map((m) => (m.children[1] as HTMLElement).style.left)
    // Scale = the largest of all shares and weights (CCC's weight, 50).
    expect(widths).toEqual(['90%', '60%', '50%'])
    expect(ticks).toEqual(['80%', '100%', '20%'])
    expect((marks[0].children[0] as HTMLElement).style.background).toBe('var(--series-1)')
  })

  it('uses no gain/loss colour, no arrow and none of the banned words', () => {
    const hedge = contributions({ items: [item('AAA', 60, 108), item('BBB-USD', 40, -8)], excluded: [{ symbol: 'CCC', bars: 20 }] })
    const { container } = render(<SwingShare d={diagnosis(riskWindow('1y', hedge))} />)
    expect(container.innerHTML).not.toMatch(/(text|bg)-(gain|loss|accent|danger)/)
    expect(container.textContent).not.toMatch(/[▲▼]/)
    expect(container.textContent).not.toMatch(BANNED)
  })
})
