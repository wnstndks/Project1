import { Link } from 'react-router-dom'

import { useCoachDiagnosis, useCorporateActions, useHoldings, useLearnWeek, useRuleCheck, useStandardState } from '../api/hooks'
import { isSuspiciousCost } from '../lib/holdings'
import {
  ATTENTION_MORE_KO,
  ATTENTION_TITLE_KO,
  attentionMoreLabel,
  coachAttentionItem,
  learnAttentionItem,
  pendingActionsAttention,
  pickAttention,
  SETUP_NAG_KINDS,
  stopAttentionItem,
  suspiciousCostAttention,
  trendAttentionItem,
  type AttentionHolding,
  type AttentionItem,
} from '../lib/home'
import { watchRows } from '../lib/learn'
import { reviewGroups, ruleChip } from '../lib/rules'
import { TermText } from './Term'
import { Card } from './ui'

/**
 * Home card "지금 확인할 것" (plan L §3, lead review): at most three rows, each one sentence that
 * names the biggest single item (`AAA 비중이 전체의 27%예요. 내 기준은 한 종목 최대 비중 20%예요.`)
 * with its word as a term, the next step a beginner can take (the asset page, my standard, the
 * trade log) and, small and second, "자세히 ›" to the page an expert reads. Amber rows (something
 * to check) come before neutral ones (trend-only reviews, this week's study items).
 *
 * Every row reads its own query and the numbers the server sent; a query still loading or failed
 * simply adds no row. With no row at all the card and its heading are not drawn. Reminders to
 * fill in settings (no policy saved, no cash written down) are not rows here.
 */
export function AttentionList() {
  const actions = useCorporateActions()
  const holdings = useHoldings()
  const rules = useRuleCheck()
  const diagnosis = useCoachDiagnosis()
  const week = useLearnWeek()
  const std = useStandardState()

  const checks = rules.data?.checks ?? []
  const asHolding = (c: { symbol: string; weight_pct?: number }): AttentionHolding => ({ symbol: c.symbol, weight: c.weight_pct ?? 0 })
  const stops = checks.filter((c) => ruleChip(c).kind === 'stop').map(asHolding)
  // The trend reviews in the words their chips carry, in the shared order (`reviewGroups`).
  const trend = reviewGroups(checks)
    .filter((g) => g.kind === 'trend')
    .map((g) => ({
      label: g.label,
      items: checks.filter((c) => ruleChip(c).kind === 'trend' && ruleChip(c).label === g.label).map(asHolding),
    }))
  const d = diagnosis.data
  const items = pickAttention([
    rules.data ? stopAttentionItem(stops, std) : undefined,
    pendingActionsAttention(actions.data?.filter((a) => a.status === 'detected').length ?? 0),
    suspiciousCostAttention(
      (holdings.data ?? [])
        .filter((h) => isSuspiciousCost(h.avg_cost, h.price))
        .map((h) => ({ symbol: h.symbol, weight: h.weight ?? 0 })),
    ),
    d && !d.empty ? coachAttentionItem(d.violations ?? [], std) : undefined,
    rules.data ? trendAttentionItem(trend, std) : undefined,
    // Counted as the learn page draws the week (`watchRows`: one line per rule kind), so the
    // home number matches the lines a beginner finds there.
    learnAttentionItem(
      watchRows(week.data?.items.filter((i) => !SETUP_NAG_KINDS.includes(i.kind)) ?? []).map((r) => ({
        title_ko: r.type === 'item' ? r.item.title_ko : r.title,
      })),
    ),
  ])
  if (items.length === 0) return null

  return (
    <Card title={ATTENTION_TITLE_KO}>
      <ul className="-my-1 divide-y divide-line" data-testid="attention-list">
        {items.map((item) => (
          <li key={item.key}>
            <AttentionSentence item={item} />
          </li>
        ))}
      </ul>
    </Card>
  )
}

/**
 * One row: a dot in the row's tone (amber for "check this", grey otherwise), the sentence with its
 * term, then the next step as a real link and "자세히 ›" beside it, smaller and grey. The links
 * are their own elements, not the whole row, so the sentence (and its term) can be used in place.
 */
function AttentionSentence({ item }: { item: AttentionItem }) {
  const warn = item.tone === 'warn'
  return (
    <div className="flex gap-3 py-3" data-tone={item.tone}>
      <span aria-hidden="true" className={`mt-[7px] size-2.5 shrink-0 rounded-full ${warn ? 'bg-warn' : 'bg-muted'}`} />
      <div className="min-w-0 flex-1">
        <p className="num text-[15px] leading-6 text-ink">
          <TermText segments={item.sentence} />
        </p>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-4">
          <Link
            to={item.next.to}
            className="inline-flex min-h-9 items-center text-[14px] font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent"
          >
            {item.next.label} <span aria-hidden="true">&nbsp;›</span>
          </Link>
          {item.more && (
            <Link
              to={item.more.to}
              aria-label={attentionMoreLabel(item.more.label)}
              className="inline-flex min-h-9 items-center text-[13px] font-medium text-ink-2 hover:underline focus-visible:outline-2 focus-visible:outline-accent"
            >
              {ATTENTION_MORE_KO} <span aria-hidden="true">&nbsp;›</span>
            </Link>
          )}
          {item.pick && (
            <Link
              to={item.pick.to}
              className="inline-flex min-h-9 items-center text-[13px] font-medium text-ink-2 hover:underline focus-visible:outline-2 focus-visible:outline-accent"
            >
              {item.pick.label} <span aria-hidden="true">&nbsp;›</span>
            </Link>
          )}
        </div>
      </div>
    </div>
  )
}
