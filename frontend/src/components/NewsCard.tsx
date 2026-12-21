import type { News } from '../api/client'
import { useNews } from '../api/hooks'
import { Card, Muted } from './ui'

type Article = News['articles'][number]

export const NEWS_TITLE_KO = '최근 해외 뉴스'
/** Every failure (a news source that is rate-limited, a key that is not set, the request itself). */
export const NEWS_UNAVAILABLE_KO = '뉴스를 지금 가져오지 못했어요.'
/** Some sources failed but saved articles are shown. */
export const NEWS_STALE_KO = '일부 뉴스를 새로 받지 못해 저장된 것을 보여 드려요.'
export const NEWS_LOADING_KO = '해외 뉴스를 모으는 중… (처음에는 30초 정도 걸려요)'
/** The server is still fetching and the card asks again by itself: not a failure. */
export const NEWS_FETCHING_KO = '뉴스를 가져오는 중이에요.'
export const NEWS_FETCHING_MORE_KO = '새 뉴스를 더 가져오는 중이에요.'
/** Still fetching after the last automatic re-ask. */
export const NEWS_STILL_FETCHING_KO = '아직 받는 중인 뉴스가 있어요. 잠시 뒤 이 화면을 다시 열어 주세요.'
export const NEWS_NONE_KO = '최근 기사가 없어요.'
export const HEADLINE_MOOD_KO = '헤드라인 분위기'
export const COVERAGE_MOOD_KO = '해외 뉴스 전체 분위기 (30일 평균)'

/**
 * A headline's mood in words only. Not red/blue and not ▲▼: those mean a gain or a loss on this
 * app, and a headline is neither (one colour, one meaning).
 */
function label(a: Article): string {
  const score = a.positive - a.negative
  if (a.neutral >= Math.max(a.positive, a.negative) || Math.abs(score) < 0.2) return '중립'
  return score > 0 ? '긍정' : '부정'
}

function relative(iso: string): string {
  // published_at is UTC without an offset.
  const ms = Date.now() - new Date(`${iso}Z`).getTime()
  const h = Math.round(ms / 3_600_000)
  if (h < 1) return '방금'
  if (h < 24) return `${h}시간 전`
  return `${Math.round(h / 24)}일 전`
}

/**
 * "최근 해외 뉴스" on the asset page, card included. The reader is a beginner: no source, model or
 * setting names (GDELT, FinBERT, `AM_…`, `.env`) and no raw error text on screen. A failed
 * request, or a server that has neither headlines nor a news tone to show (no key, rate limit,
 * no scoring model), draws one plain line; sources that failed beside saved articles add one
 * quiet line, and the articles stay. While the server is still fetching (`refreshing`) the hook asks
 * again a few times: that is said as fetching, never as a failure, and what is drawn stays drawn.
 */
export function NewsCard({ symbol }: { symbol: string }) {
  const news = useNews(symbol)

  // A failed re-ask keeps what is already drawn.
  if (news.error && !news.data) {
    return (
      <Card title={NEWS_TITLE_KO}>
        <p className="text-[13px] text-muted">{NEWS_UNAVAILABLE_KO}</p>
      </Card>
    )
  }
  if (!news.data) {
    return (
      <Card title={NEWS_TITLE_KO}>
        <Muted>{NEWS_LOADING_KO}</Muted>
      </Card>
    )
  }

  const { articles, days, sentiment_enabled, warnings, refreshing } = news.data
  const failed = warnings.length > 0 || Boolean(news.error)
  const tones = days.map((d) => d.tone).filter((t): t is number => t != null)
  const avgTone = tones.length ? tones.reduce((a, b) => a + b, 0) / tones.length : null
  const recent = articles.slice(0, 8)
  const scored =
    sentiment_enabled && articles.length
      ? articles.reduce((s, a) => s + a.positive - a.negative, 0) / articles.length
      : null

  // Nothing to show at all: one plain line. `warnings` also lists sources still being fetched, so
  // "still fetching" is asked first.
  if (recent.length === 0 && avgTone === null) {
    const line = news.askingAgain
      ? NEWS_FETCHING_KO
      : refreshing
        ? NEWS_STILL_FETCHING_KO
        : failed
          ? NEWS_UNAVAILABLE_KO
          : NEWS_NONE_KO
    return (
      <Card title={NEWS_TITLE_KO}>
        <p role="status" className="text-[13px] text-muted">
          {line}
        </p>
      </Card>
    )
  }
  const note = news.askingAgain ? NEWS_FETCHING_MORE_KO : refreshing ? NEWS_STILL_FETCHING_KO : failed ? NEWS_STALE_KO : undefined

  return (
    <Card title={NEWS_TITLE_KO}>
      <div className="space-y-4">
        {note && <p className="text-[13px] text-muted">{note}</p>}
        <div className="grid grid-cols-2 gap-3 text-sm">
          {scored !== null && (
            <div>
              <div className="text-[13px] text-muted">
                {HEADLINE_MOOD_KO} (최근 {articles.length}건)
              </div>
              <div className="mt-1 font-semibold">
                {`${scored >= 0 ? '+' : '−'}${Math.abs(scored).toFixed(2)}`}
                <span className="ml-1 text-[13px] font-normal text-muted">−1 부정 ~ +1 긍정</span>
              </div>
            </div>
          )}
          {avgTone !== null && (
            <div>
              <div className="text-[13px] text-muted">{COVERAGE_MOOD_KO}</div>
              <div className="mt-1 font-semibold">
                {avgTone.toFixed(2)}
                <span className="ml-1 text-[13px] font-normal text-muted">0보다 크면 긍정적</span>
              </div>
            </div>
          )}
        </div>

        {recent.length > 0 && (
          <ul className="divide-y divide-[var(--border)]">
            {recent.map((a) => {
              return (
                <li key={a.url} className="flex gap-3 py-2.5 text-sm">
                  <span className="w-10 shrink-0 text-[13px] font-medium text-ink-2">{label(a)}</span>
                  <div className="min-w-0">
                    {/* A headline and its outlet are other people's words (a story about a company's
                        AI model, say), not the app naming its provider: the screen check skips them. */}
                    <a href={a.url} target="_blank" rel="noreferrer noopener" className="hover:underline" data-external-text="">
                      {a.headline}
                    </a>
                    <div className="mt-0.5 text-[13px] text-muted">
                      <span data-external-text="">{a.source}</span> · {relative(a.published_at)}
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </Card>
  )
}
