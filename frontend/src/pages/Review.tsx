import { useState } from 'react'
import { Link } from 'react-router-dom'

import type { CoachFlag, CoachReview } from '../api/client'
import { useCoachReview } from '../api/hooks'
import { Card, ErrorBox, InfoRow, PnL, Skeleton } from '../components/ui'
import {
  COACH_FOOTER_KO,
  FLAGS_NOT_COUNTED_KO,
  isCurrentMonth,
  monthLabel,
  REVIEW_END_NOW,
  REVIEW_TEXT as T,
  reviewViolationsLabel,
  signedKrw,
} from '../lib/coach'
import { displaySymbol, formatDate, formatKrw } from '../lib/format'

/**
 * "이번 달 돌아보기" (`/review`, plan N; the coach page's monthly review before): one calendar month
 * of the ledger, as the server counts it: the change split into money put in and the market's
 * part, realized P&L and dividends, and the same money on the same days in S&P 500 and bitcoin.
 *
 * Colour rules as on the coach before (D-033): realized P&L and dividends are ledger facts and get
 * the gain/loss colour with ▲▼; the market result and the benchmark excess too, unless a trade with
 * a mis-read price sits inside the month (then the sign only). Nothing here is a forecast.
 */
export function Review() {
  const [month, setMonth] = useState<string | undefined>(undefined)
  const review = useCoachReview(month)
  const r = review.data
  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-[22px] font-bold text-ink">{T.title}</h1>
        <p className="mt-1 text-[15px] leading-6 text-ink-2">{T.intro}</p>
      </header>
      <Card
        title={r && !r.empty ? monthLabel(r.month) : T.monthCard}
        actions={
          r && r.months_available.length > 0 ? (
            <label className="text-sm">
              <span className="sr-only">{T.pick}</span>
              <select
                aria-label={T.pick}
                value={month ?? r.month}
                onChange={(e) => setMonth(e.target.value)}
                className="rounded-lg border border-line bg-surface px-3 py-1.5 text-sm"
              >
                {r.months_available.map((m) => (
                  <option key={m} value={m}>
                    {monthLabel(m)}
                  </option>
                ))}
              </select>
            </label>
          ) : undefined
        }
      >
        {review.error ? (
          <ErrorBox error={review.error} />
        ) : !r ? (
          <Skeleton className="h-40" />
        ) : r.empty ? (
          <p className="text-[14px] text-ink-2">{T.empty}</p>
        ) : (
          <div className={review.isFetching ? 'opacity-50 transition-opacity' : ''}>
            <ReviewBody r={r} />
          </div>
        )}
      </Card>
      <p className="text-[13px] text-muted">{COACH_FOOTER_KO}</p>
    </div>
  )
}

function FlagList({ flags }: { flags: CoachFlag[] }) {
  return (
    <ul className="num space-y-1 text-[14px]">
      {flags.map((f) => (
        <li key={f.trade_id}>
          <span className="text-ink-2">{formatDate(f.date)}</span>
          <span className="ml-2 font-semibold">{displaySymbol(f.symbol)}</span>
          <span className="ml-2 text-ink-2">{f.detail}</span>
        </li>
      ))}
    </ul>
  )
}

function ReviewBody({ r }: { r: CoachReview }) {
  // With a mis-priced trade inside the month's figures the deposit/market split is distorted
  // (the first caveat says so): those amounts show their sign only, no gain/loss colour.
  const doubtful = r.suspicious_trades > 0
  const result = (v: number) => (doubtful ? <span>{signedKrw(v)}</span> : <PnL value={v} format={formatKrw} />)
  return (
    <div className="space-y-4">
      <p className="num text-[14px] text-ink-2">
        {formatDate(r.start)} 종가 → {formatDate(r.end)} 종가. 거래 {r.trades.buys + r.trades.sells}건 (매수 {r.trades.buys} · 매도{' '}
        {r.trades.sells}) · {reviewViolationsLabel(r.violations_now)}.
      </p>
      <dl className="num">
        <InfoRow label="시작 자산" value={r.start_value_krw === 0 ? '없음 (보유 전)' : formatKrw(r.start_value_krw)} />
        {/* This month's end is today's total, home's figure (plan N: one place): named and linked,
            not printed again (ISSUE-104). A past month's end is its own figure. */}
        {isCurrentMonth(r.month) ? (
          <InfoRow
            label={REVIEW_END_NOW.label}
            value={
              <Link to="/" className="font-semibold text-accent hover:underline">
                {REVIEW_END_NOW.link} ›
              </Link>
            }
          />
        ) : (
          <InfoRow label="끝 자산" value={formatKrw(r.end_value_krw)} />
        )}
        <InfoRow label="변화" value={formatKrw(r.change_krw)} />
        <InfoRow label="= 넣은 돈 (매수 − 매도)" value={formatKrw(r.contributions_krw)} />
        <InfoRow label="+ 시장 손익" value={result(r.market_pnl_krw)} />
        <InfoRow label="실현손익" value={<PnL value={r.realized_pnl_krw} format={formatKrw} />} />
        <InfoRow label="배당 (원천징수 후)" value={<PnL value={r.dividends_krw} format={formatKrw} />} />
      </dl>
      <div>
        <h2 className="text-[15px] font-semibold">{T.sameMoney}</h2>
        <dl className="num">
          {r.benchmarks.map((b) => (
            <InfoRow
              key={b.symbol}
              label={`${b.name_ko} 대비`}
              value={
                <span>
                  {result(b.excess_krw)}
                  <span className="ml-1 text-[13px] font-normal text-ink-2">
                    ({T.theirChange} {formatKrw(b.change_krw)})
                  </span>
                </span>
              }
            />
          ))}
        </dl>
      </div>
      <div>
        {r.flags_counted ? (
          <>
            <h2 className="text-[15px] font-semibold">{T.flagged(r.flagged_trades.length)}</h2>
            {r.flagged_trades.length > 0 ? (
              <div className="mt-2">
                <FlagList flags={r.flagged_trades} />
              </div>
            ) : (
              <p className="mt-1 text-[14px] text-ink-2">{T.noFlags}</p>
            )}
          </>
        ) : (
          <>
            <h2 className="text-[15px] font-semibold">{T.notCounted}</h2>
            <p className="mt-1 text-[14px] text-ink-2">{FLAGS_NOT_COUNTED_KO}</p>
          </>
        )}
      </div>
      {r.caveats.length > 0 && (
        <ul className="space-y-1 text-[13px] leading-5 text-ink-2">
          {r.caveats.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
