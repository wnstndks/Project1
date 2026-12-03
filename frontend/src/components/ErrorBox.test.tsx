import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { ApiError } from '../api/errors'
import { ErrorBox } from './ui'

describe('ErrorBox (ISSUE-079)', () => {
  afterEach(cleanup)

  it("draws one plain line, never the server's raw message", () => {
    render(<ErrorBox error={new ApiError(404, "Unknown symbol 'AAA'")} context="symbol" />)
    const box = screen.getByRole('alert')
    expect(box).toHaveTextContent('이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요')
    expect(box).not.toHaveTextContent('Unknown symbol')
    expect(box).not.toHaveTextContent("'AAA'")
  })

  it('gives no ticker hint without the symbol context (ISSUE-084)', () => {
    render(<ErrorBox error={new ApiError(404, "Unknown symbol 'KRW=X'")} />)
    const box = screen.getByRole('alert')
    expect(box).not.toHaveTextContent('티커')
    expect(box).not.toHaveTextContent('KRW=X')
  })

  it('hides provider, network and validation text', () => {
    for (const error of [
      new ApiError(502, 'Upbit request failed: 503'),
      new TypeError('Failed to fetch'),
      new ApiError(500, 'Internal Server Error'),
      new ApiError(422, 'quantity: Input should be greater than 0'),
    ]) {
      const { container } = render(<ErrorBox error={error} />)
      expect(container.textContent).not.toMatch(/Upbit|request failed|Failed to fetch|Internal Server Error|Input should be/)
      cleanup()
    }
  })

  it("keeps the server's Korean guidance", () => {
    render(<ErrorBox error={new ApiError(422, '자산군 목표 비중의 합이 100이어야 합니다')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('자산군 목표 비중의 합이 100이어야 합니다')
  })

  it('is amber, never red', () => {
    render(<ErrorBox error="금액을 원 단위 숫자로 입력하세요" />)
    expect(screen.getByRole('alert').className).toMatch(/warn/)
    expect(screen.getByRole('alert').className).not.toMatch(/gain|danger/)
  })
})
