import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError, type News } from './client'
import { NEWS_ASK_AGAIN_MAX, NEWS_ASK_AGAIN_MS, useNews } from './hooks'

// Synthetic answers only.
const answer = (refreshing: boolean, n = 0): News =>
  ({
    symbol: 'AAA',
    articles: Array.from({ length: n }, (_, i) => ({ url: `https://example.com/${i}`, headline: `AAA headline ${i}` })),
    days: [],
    finnhub_enabled: false,
    sentiment_enabled: false,
    warnings: refreshing ? ['still fetching'] : [],
    refreshing,
  }) as unknown as News

describe('useNews while the server is still fetching', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  const run = () => {
    const client = new QueryClient()
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
    return renderHook(() => useNews('AAA'), { wrapper })
  }
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

  it('asks again every few seconds only while refreshing, and stops when it is over', async () => {
    const news = vi.spyOn(api, 'news').mockResolvedValueOnce(answer(true)).mockResolvedValueOnce(answer(true, 1)).mockResolvedValue(answer(false, 2))
    const { result } = run()
    await pass(10)
    expect(news).toHaveBeenCalledTimes(1)
    expect(result.current.askingAgain).toBe(true)
    await pass(NEWS_ASK_AGAIN_MS + 10)
    expect(news).toHaveBeenCalledTimes(2)
    expect(result.current.data?.articles).toHaveLength(1)
    await pass(NEWS_ASK_AGAIN_MS + 10)
    expect(result.current.data?.articles).toHaveLength(2)
    expect(result.current.askingAgain).toBe(false)
    await pass(NEWS_ASK_AGAIN_MS * 10)
    expect(news).toHaveBeenCalledTimes(3)
  })

  it('gives up after the last re-ask even when every answer is the same', async () => {
    const news = vi.spyOn(api, 'news').mockResolvedValue(answer(true, 1))
    const { result } = run()
    await pass(NEWS_ASK_AGAIN_MS * 30)
    expect(news).toHaveBeenCalledTimes(1 + NEWS_ASK_AGAIN_MAX)
    expect(result.current.askingAgain).toBe(false)
    expect(result.current.data?.refreshing).toBe(true)
  })

  it('keeps the articles through a failed re-ask, and failures count towards the limit', async () => {
    const news = vi.spyOn(api, 'news').mockResolvedValueOnce(answer(true, 1)).mockRejectedValue(new ApiError(503, 'timeout'))
    const { result } = run()
    await pass(NEWS_ASK_AGAIN_MS * 30)
    expect(result.current.data?.articles).toHaveLength(1)
    expect(news).toHaveBeenCalledTimes(1 + NEWS_ASK_AGAIN_MAX)
    expect(result.current.askingAgain).toBe(false)
  })

  it('never asks again by itself after a first failure or a finished answer', async () => {
    const news = vi.spyOn(api, 'news').mockRejectedValue(new ApiError(503, 'timeout'))
    run()
    await pass(NEWS_ASK_AGAIN_MS * 10)
    expect(news).toHaveBeenCalledTimes(1)
  })
})
