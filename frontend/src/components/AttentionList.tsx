import { useId, useState } from 'react'
import { Link } from 'react-router-dom'

import {
  useCoachDiagnosis,
  useCorporateActions,
  useHoldings,
  useLearnWeek,
  useLessons,
  useRuleCheck,
  useStandardState,
} from '../api/hooks'
import { isSuspiciousCost } from '../lib/holdings'
import {
  ATTENTION_MAX,
  ATTENTION_TITLE_KO,
  attentionMoreToggle,
  capDetail,
  coachAttentionItem,
  entriesToggle,
  pendingActionsAttention,
  pickAttention,
  stopAttentionItem,
  stopEntryDetail,
  suspiciousCostAttention,
  trendAttentionItem,
  trendEntryDetail,
  trendEntryLines,
  WEEK_ATTENTION_KINDS,
  weekAttentionItems,
  type AttentionCheck,
  type AttentionEntry,
  type AttentionHolding,
  type AttentionItem,
} from '../lib/home'
import { lessonShortTitle } from '../lib/learn'
import { reviewGroups, ruleChip } from '../lib/rules'
import { TermText } from './Term'
import { Card } from './ui'

/**
 * Home card "지금 확인할 것" (plan L §3, plan N §3): the app's one list of things to look at now.
 * One row per kind, each one sentence that names the biggest single item
 * (`AAA 비중이 전체의 27%예요. 내 기준은 한 종목 최대 비중 20%예요.`) with its word as a term. Home is
 * the only place this list lives, so a row that counts several holdings opens them right here
 * (ISSUE-098), one line each with its own figures and "종목 보기 ›"; every link is named after
 * where it goes (종목 보기 · 기준 바꾸기 · ○○ 강의 보기). Amber rows (something to check) come
 * before neutral ones (this week's calendar, holdings near a line, trend-only reviews). The first
 * `ATTENTION_MAX` rows show; the rest open under "더 보기".
 *
 * Every row reads its own query and the numbers the server sent; a query still loading or failed
 * simply adds no row (and a line inside a row whose figures are not loaded keeps its name and
 * link). With no row at all the card and its heading are not drawn. Reminders to fill in settings
 * (no policy saved, no cash written down) are not rows here, and the week's items that repeat a
 * row of home's own queries (a triggered rule, a suspicious trade, a pending dividend) are not
 * taken twice (`WEEK_ATTENTION_KINDS`).
 */
export function AttentionList() {
  const actions = useCorporateActions()
  const holdings = useHoldings()
  const rules = useRuleCheck()
  const diagnosis = useCoachDiagnosis()
  const week = useLearnWeek()
  const lessons = useLessons()
  const std = useStandardState()
  const [open, setOpen] = useState(false)
  const restId = useId()

  const checks = rules.data?.checks ?? []
  const asHolding =
    (detail: (c: AttentionCheck) => string | undefined) =>
    (c: AttentionCheck & { symbol: string; weight_pct?: number }): AttentionHolding => ({
      symbol: c.symbol,
      // For the order only (biggest first), never drawn: it counts written-down cash (ISSUE-123).
      weight: c.weight_pct ?? 0,
      detail: detail(c),
    })
  const stops = checks.filter((c) => ruleChip(c).kind === 'stop').map(asHolding(stopEntryDetail))
  // The trend reviews in the words their chips carry, in the shared order (`reviewGroups`).
  const trend = reviewGroups(checks)
    .filter((g) => g.kind === 'trend')
    .map((g) => ({
      label: g.label,
      items: checks
        .filter((c) => ruleChip(c).kind === 'trend' && ruleChip(c).label === g.label)
        .map((c) => ({ ...asHolding(trendEntryDetail)(c), lines: trendEntryLines(c) })),
    }))
  const d = diagnosis.data
  // With cash written down the coach's weights are shares of the holdings plus that cash.
  const withCash = (d?.cash_krw ?? 0) > 0
  // The class weights count that cash only with a cash target (0 is "no target", ISSUE-109).
  const cashTarget = (d?.policy?.target_cash_pct ?? 0) > 0
  const weekRows = weekAttentionItems(
    (week.data?.items ?? []).filter((i) => WEEK_ATTENTION_KINDS.includes(i.kind)),
    std,
    undefined,
    {
      stopDetail: new Map(checks.flatMap((c) => {
        const detail = stopEntryDetail(c)
        return detail ? [[c.symbol, detail] as const] : []
      })),
      capDetail: new Map((d && !d.empty ? (d.weights ?? []) : []).map((w) => [w.symbol, capDetail(w.weight_pct, w.cap_pct, withCash)])),
      lessonTitle: (id) => {
        const title = lessons.data?.lessons.find((l) => l.id === id)?.title_ko
        return title ? lessonShortTitle(title) : undefined
      },
    },
  )
  const items = pickAttention([
    rules.data ? stopAttentionItem(stops, std) : undefined,
    d && !d.empty ? coachAttentionItem(d.violations ?? [], std, { leftOut: d.total_risk_left_out, withCash, cashTarget }) : undefined,
    ...weekRows.filter((r) => r.tone === 'warn'),
    suspiciousCostAttention(
      (holdings.data ?? [])
        .filter((h) => isSuspiciousCost(h.avg_cost, h.price))
        .map((h) => ({ symbol: h.symbol, weight: h.weight ?? 0 })),
    ),
    pendingActionsAttention(actions.data?.filter((a) => a.status === 'detected').length ?? 0),
    ...weekRows.filter((r) => r.tone !== 'warn'),
    rules.data ? trendAttentionItem(trend, std) : undefined,
  ])
  if (items.length === 0) return null
  const shown = items.slice(0, ATTENTION_MAX)
  const rest = items.slice(ATTENTION_MAX)

  return (
    <Card title={ATTENTION_TITLE_KO}>
      <ul className="-my-1 divide-y divide-line" data-testid="attention-list">
        {shown.map((item) => (
          <li key={item.key} data-testid="attention-row">
            <AttentionSentence item={item} />
          </li>
        ))}
      </ul>
      {rest.length > 0 && (
        <>
          <ul id={restId} hidden={!open} className="divide-y divide-line border-t border-line" data-testid="attention-rest">
            {rest.map((item) => (
              <li key={item.key} data-testid="attention-row">
                <AttentionSentence item={item} />
              </li>
            ))}
          </ul>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={restId}
            onClick={() => setOpen((v) => !v)}
            className="mt-1 inline-flex min-h-11 items-center text-[14px] font-semibold text-ink-2 hover:underline focus-visible:outline-2 focus-visible:outline-accent"
          >
            {attentionMoreToggle(rest.length, open)}
          </button>
        </>
      )}
    </Card>
  )
}

const LINK = 'inline-flex min-h-9 items-center text-[14px] font-semibold hover:underline focus-visible:outline-2 focus-visible:outline-accent'

/**
 * One row: a dot in the row's tone (amber for "check this", grey otherwise), the sentence with its
 * term, the lines it counts (one shown in place, several behind "하나씩 보기"), then its links, each
 * with its own name. The links are their own elements, not the whole row, so the sentence (and its
 * term) can be used in place.
 */
function AttentionSentence({ item }: { item: AttentionItem }) {
  const [open, setOpen] = useState(false)
  const listId = useId()
  const warn = item.tone === 'warn'
  const entries = item.entries ?? []
  const folded = entries.length > 1
  const hasLinks = item.next || item.more || item.pick || folded
  return (
    <div className="flex gap-3 py-3" data-tone={item.tone}>
      <span aria-hidden="true" className={`mt-[7px] size-2.5 shrink-0 rounded-full ${warn ? 'bg-warn' : 'bg-muted'}`} />
      <div className="min-w-0 flex-1">
        <p className="num text-[15px] leading-6 text-ink">
          <TermText segments={item.sentence} />
        </p>
        {entries.length === 1 && <EntryList entries={entries} />}
        {folded && (
          <div id={listId} hidden={!open} data-testid="attention-entries">
            <EntryList entries={entries} />
          </div>
        )}
        {hasLinks && (
          <div className="mt-0.5 flex flex-wrap items-center gap-x-4">
            {folded && (
              <button
                type="button"
                aria-expanded={open}
                aria-controls={listId}
                onClick={() => setOpen((v) => !v)}
                className={`${LINK} text-accent`}
              >
                {entriesToggle(entries.length, open)}
              </button>
            )}
            {item.next && (
              <Link to={item.next.to} className={`${LINK} text-accent`}>
                {item.next.label} <span aria-hidden="true">&nbsp;›</span>
              </Link>
            )}
            {item.more && (
              <Link to={item.more.to} className={`${LINK} text-ink-2`}>
                {item.more.label} <span aria-hidden="true">&nbsp;›</span>
              </Link>
            )}
            {item.pick && (
              <Link to={item.pick.to} className={`${LINK} text-ink-2`}>
                {item.pick.label} <span aria-hidden="true">&nbsp;›</span>
              </Link>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

/**
 * The lines of a row: the name (and its figures under it, each named) on the left, the link on
 * the right. The figures wrap under the name, so nothing is cut at phone width.
 */
function EntryList({ entries }: { entries: readonly AttentionEntry[] }) {
  return (
    <ul className="mt-1 divide-y divide-line rounded-xl bg-fill px-3" data-testid="attention-entry-list">
      {entries.map((e) => (
        <li key={e.key} className="flex items-center justify-between gap-3 py-2" data-testid="attention-entry">
          <span className="min-w-0">
            <span className="block text-[15px] font-semibold text-ink">{e.name}</span>
            {e.detail && <span className="num block text-[14px] text-ink-2">{e.detail}</span>}
            {e.lines?.map((line) => (
              <span key={line} className="num block text-[14px] text-ink-2">
                {line}
              </span>
            ))}
          </span>
          <Link to={e.to} aria-label={`${e.name} ${e.linkLabel}`} className={`${LINK} shrink-0 text-accent`}>
            {e.linkLabel} <span aria-hidden="true">&nbsp;›</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}
