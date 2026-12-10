import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useBenchmark, usePortfolioHistory } from '../api/hooks'
import {
  BENCHMARK_ORDER,
  benchmarkLabel,
  benchmarkStyle,
  DEFAULT_BENCHMARKS,
  toggleBenchmark,
} from '../lib/benchmarks'
import { BENCHMARK_EXPLAIN_KO, BENCHMARK_EXPLAIN_TITLE } from '../lib/analysis'
import { MIN_HISTORY_DAYS, historySpanDays } from '../lib/history'
import { RANGE_OPTIONS, rangeStart, type RangeKey } from '../lib/ranges'
import { BenchmarkChart } from './BenchmarkChart'
import { Card, ErrorBox, SegmentedControl, Skeleton } from './ui'

/**
 * "같은 날 같은 돈을 넣었다면": the same won flows into each benchmark, drawn as curves beside my
 * own (`/api/portfolio/benchmark`, the server replays my buys and sells). Its one place is
 * "내 돈 자세히 › 성과" (plan N; it moved here from the investor comparison page). The home hero's
 * S&P500 line is a single figure; this card is the curves over time, so it prints no figure of
 * its own outside the chart. Needs a week of history to say anything.
 */
export function BenchmarkSection() {
  const full = usePortfolioHistory(undefined)
  const days = full.data ? historySpanDays(full.data) : undefined
  const enough = days !== undefined && days >= MIN_HISTORY_DAYS
  const [range, setRange] = useState<RangeKey>('1Y')
  const [selected, setSelected] = useState<string[]>(DEFAULT_BENCHMARKS)
  // All five come in one request (the server caches each symbol); toggling is then instant.
  const benchmark = useBenchmark(BENCHMARK_ORDER, rangeStart(range), enough)

  return (
    <Card
      title="같은 날 같은 돈을 넣었다면"
      actions={enough && <SegmentedControl label="기간" options={RANGE_OPTIONS} value={range} onChange={setRange} />}
    >
      {full.error ? (
        <ErrorBox error={full.error} />
      ) : days === undefined ? (
        <Skeleton className="h-64" />
      ) : !enough ? (
        <p className="py-4 text-[15px] leading-relaxed text-ink-2">
          거래일이 쌓이면 비교할 수 있어요 —{' '}
          <Link to="/transactions" className="text-accent underline">
            가져온 거래의 매수일
          </Link>
          을 실제 날짜로 고치면 바로 보여요.
        </p>
      ) : (
        <>
          <div role="group" aria-label="비교 대상" className="mb-3 flex flex-wrap gap-1.5">
            {BENCHMARK_ORDER.map((symbol) => {
              const on = selected.includes(symbol)
              const style = benchmarkStyle(symbol)
              return (
                <button
                  key={symbol}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setSelected((prev) => toggleBenchmark(prev, symbol))}
                  className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent ${
                    on ? 'bg-accent-soft text-accent' : 'bg-fill text-ink-2 hover:text-ink'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="inline-block w-3 border-t-2"
                    style={{
                      borderColor: on ? `var(${style.cssVar})` : 'var(--axis)',
                      borderStyle: style.dash ? 'dashed' : 'solid',
                    }}
                  />
                  {benchmarkLabel(symbol)}
                </button>
              )
            })}
          </div>
          {benchmark.error ? (
            <ErrorBox error={benchmark.error} />
          ) : benchmark.data ? (
            <div className={benchmark.isPlaceholderData ? 'opacity-50 transition-opacity' : ''}>
              <BenchmarkChart data={benchmark.data} selected={selected} />
            </div>
          ) : (
            <Skeleton className="h-64" />
          )}
          {/* What each one is, in one line (ISSUE-100): a beginner does not know ARKK or QQQ. */}
          <div className="mt-3 rounded-xl bg-fill px-3 py-2" data-testid="benchmark-explain">
            <p className="text-[13px] font-semibold text-ink-2">{BENCHMARK_EXPLAIN_TITLE}</p>
            <dl className="mt-1 space-y-0.5 text-[13px] leading-5">
              {BENCHMARK_ORDER.filter((s) => BENCHMARK_EXPLAIN_KO[s]).map((symbol) => (
                <div key={symbol} className="flex gap-2">
                  <dt className="w-12 shrink-0 font-semibold text-ink">{benchmarkLabel(symbol)}</dt>
                  <dd className="min-w-0 text-ink-2">{BENCHMARK_EXPLAIN_KO[symbol]}</dd>
                </div>
              ))}
            </dl>
          </div>
          <p className="mt-3 text-[13px] text-muted">
            내 매수·매도 날짜와 금액을 그대로 그 종목에 넣었다고 가정한 비교예요. 수수료·세금은 뺐고, 과거는 미래를
            보장하지 않아요.
          </p>
        </>
      )}
    </Card>
  )
}
