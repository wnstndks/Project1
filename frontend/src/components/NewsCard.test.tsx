import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../api/client'
import { NEWS_STALE_KO, NEWS_UNAVAILABLE_KO, NewsCard } from './NewsCard'

// Synthetic headlines only.
const article = (n: number, positive: number, negative: number) => ({
  url: `https://example.com/${n}`,
  headline: `AAA headline ${n}`,
  source: 'Example Wire',
  published_at: '2026-11-25T03:00:00',
  positive,
  negative,
  neutral: 1 - positive - negative,
})

const state: { data?: unknown; error: unknown } = { error: null }
vi.mock('../api/hooks', () => ({ useNews: () => ({ data: state.data, error: state.error }) }))

/** Developer words a beginner should never see: setting names, files, sources, models. */
const DEV_WORDS = /AM_|\.env|GDELT|FinBERT|Finnhub|finnhub|rate limit|429|backend/

const base = { symbol: 'AAA', articles: [], days: [], finnhub_enabled: true, sentiment_enabled: true, warnings: [] as string[] }

afterEach(() => {
  cleanup()
  state.data = undefined
  state.error = null
})

describe('NewsCard', () => {
  it('turns a failed request into one plain line, never the raw error', () => {
    state.error = new ApiError(503, 'GDELT rate limit (429) - set AM_FINNHUB_API_KEY in backend/.env')
    const { container } = render(<NewsCard symbol="AAA" />)
    expect(screen.getByText(NEWS_UNAVAILABLE_KO)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(container.textContent).not.toMatch(DEV_WORDS)
  })

  it('says one plain line when there is no key, no model and a rate-limited source', () => {
    state.data = {
      ...base,
      finnhub_enabled: false,
      sentiment_enabled: false,
      warnings: ['gdelt: GDELT rate limit (HTTP 429)'],
    }
    const { container } = render(<NewsCard symbol="AAA" />)
    expect(screen.getByText(NEWS_UNAVAILABLE_KO)).toBeInTheDocument()
    expect(container.textContent).not.toMatch(DEV_WORDS)
  })

  it('keeps saved articles with a quiet stale line, and their mood in words without gain/loss colours', () => {
    state.data = {
      ...base,
      articles: [article(1, 0.8, 0.1), article(2, 0.1, 0.8), article(3, 0.1, 0.1)],
      days: [{ date: '2026-11-24', tone: 0.5 }],
      warnings: ['finnhub: HTTPError 429'],
    }
    const { container } = render(<NewsCard symbol="AAA" />)
    expect(screen.getByText(NEWS_STALE_KO)).toBeInTheDocument()
    expect(screen.getByText('AAA headline 1')).toBeInTheDocument()
    expect(screen.getByText('긍정')).toBeInTheDocument()
    expect(screen.getByText('부정')).toBeInTheDocument()
    expect(container.textContent).not.toMatch(DEV_WORDS)
    expect(container.textContent).not.toMatch(/[▲▼]/)
    expect(container.innerHTML).not.toMatch(/text-gain|text-loss/)
  })
})
