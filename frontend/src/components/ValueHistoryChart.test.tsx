import { act, cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { CurrencyProvider } from '../lib/currency'
import { AMOUNT_HIDDEN_KO, setHideAmounts } from '../lib/hideAmounts'
import { HistoryTooltipContent } from './ValueHistoryChart'

// Synthetic figures only.
const row = { date: '2026-11-25', value: 123_456_789, cost: 110_000_000 }
const draw = () =>
  render(
    <CurrencyProvider>
      <HistoryTooltipContent row={row} />
    </CurrencyProvider>,
  )

describe('the value history tooltip while amounts are hidden', () => {
  afterEach(() => {
    cleanup()
    act(() => setHideAmounts(false))
    localStorage.clear()
  })

  it('gives both amounts of the day, and masks them with the date and names kept', () => {
    const { container } = draw()
    expect(container).toHaveTextContent('123,456,789원')
    expect(container).toHaveTextContent('110,000,000원')
    act(() => setHideAmounts(true))
    expect(container.innerHTML).not.toMatch(/123,456,789|110,000,000|123456789|110000000/)
    expect(container).toHaveTextContent('11월 25일')
    expect(container).toHaveTextContent(`총 자산${AMOUNT_HIDDEN_KO}`)
    expect(container).toHaveTextContent(`투자원금${AMOUNT_HIDDEN_KO}`)
  })
})
