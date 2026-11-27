import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { RuleStatusChip } from './RuleStatusChip'

// Checks as the backend sends them (strategy/rules.py): one `chip_ko` for every sell review
// ("팔지 다시 볼 때"); `label_ko` and the trigger codes say which kind it is.
const SELL = '팔지 다시 볼 때'
const stop = { status: 'cut', chip_ko: SELL, label_ko: '손절선 아래', triggers: [{ code: 'cut_loss' }] }
const trend = { status: 'cut', chip_ko: SELL, label_ko: '60일 평균 아래', triggers: [{ code: 'below_ma' }] }
const offHigh = { status: 'cut', chip_ko: SELL, label_ko: '고점에서 내려옴', triggers: [{ code: 'trailing_stop' }] }
const add = { status: 'add', chip_ko: '더 살지 볼 때', label_ko: '더 살지 볼 때', triggers: [{ code: 'add_step' }] }
const hold = { status: 'hold', chip_ko: '그대로 두기', label_ko: '그대로 두기', triggers: [] }

describe('RuleStatusChip', () => {
  // No vitest globals, so Testing Library cannot auto-unmount between tests.
  afterEach(() => cleanup())

  it('says "손절선 아래" in the warning tone for a holding past the stop line', () => {
    render(<RuleStatusChip check={stop} />)
    const chip = screen.getByText('손절선 아래')
    expect(chip).toHaveClass('bg-warn-soft', 'text-warn')
    expect(chip).toHaveAttribute('title', expect.stringContaining('예측이 아닙니다'))
  })

  it('says "60일 평균 아래" in a quiet gray for a sell review from the trend conditions only', () => {
    render(<RuleStatusChip check={trend} />)
    const chip = screen.getByText('60일 평균 아래')
    expect(chip).toHaveClass('bg-fill', 'text-ink-2')
    expect(chip.className).not.toMatch(/warn/)
    // The one-size sell words never reach the chip: they made every sell review look the same.
    expect(screen.queryByText(SELL)).toBeNull()
  })

  it("keeps the backend's own words for a review off the recent high", () => {
    render(<RuleStatusChip check={offHigh} />)
    expect(screen.getByText('고점에서 내려옴')).toHaveClass('bg-fill', 'text-ink-2')
  })

  it('shows a buy-more review in the accent and hold in gray, always with text', () => {
    render(
      <>
        <RuleStatusChip check={add} />
        <RuleStatusChip check={hold} />
      </>,
    )
    expect(screen.getByText('더 살지 볼 때')).toHaveClass('text-accent')
    expect(screen.getByText('그대로 두기')).toHaveClass('bg-fill', 'text-ink-2')
  })

  it('never borrows the gain/loss colours: a rule check is not a profit or a loss', () => {
    const { container } = render(
      <>
        {[stop, trend, offHigh, add, hold].map((check) => (
          <RuleStatusChip key={check.label_ko} check={check} />
        ))}
      </>,
    )
    expect(container.querySelector('[class*="gain"], [class*="loss"], [class*="danger"]')).toBeNull()
    // Amber on exactly one of the five: the stop line (D-037).
    expect(container.querySelectorAll('.text-warn')).toHaveLength(1)
  })

  it('is readable (13px) and keeps a class the caller passes', () => {
    render(<RuleStatusChip check={stop} className="shrink-0" />)
    expect(screen.getByText('손절선 아래')).toHaveClass('text-[13px]', 'shrink-0', 'whitespace-nowrap')
  })

  it('carries no price or probability', () => {
    const { container } = render(<RuleStatusChip check={stop} />)
    expect(container.textContent).toBe('손절선 아래')
  })
})
