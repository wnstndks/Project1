import { useState } from 'react'

import type { CoachPolicy, CoachPreset, CoachPresetName, RuleCheckAll } from '../api/client'
import {
  useApplyCoachPreset,
  useCoachDiagnosis,
  useCoachPolicy,
  useCoachPresets,
  useResetKillSwitch,
  useRuleCheck,
  useRuleSettings,
} from '../api/hooks'
import { RebalanceList } from '../components/RebalanceList'
import { StandardFineTune } from '../components/StandardFineTune'
import { Term } from '../components/Term'
import { CARD_PAD, Disclosure, ErrorBox, Skeleton } from '../components/ui'
import { WhatIfWeights } from '../components/WhatIfWeights'
import { AUTH_TEXT } from '../lib/auth'
import { EMPTY_NOTE_KO, KILL_SWITCH_RESET_CONFIRM_KO, killSwitchChip, liveTradingChip, riskWindow } from '../lib/coach'
import { useDemoMode } from '../lib/session'
import {
  appliedLine,
  NOW_FIGURES_TEXT,
  nowFigures,
  nowStandardLine,
  PAST_DRAWDOWN_TEXT,
  pastDrawdownLine,
  SAFETY_TEXT,
  STANDARD_FIGURE_LABELS,
  STANDARD_TEXT as T,
  standardFigures,
  STOP_HIGHER_OF_TWO_KO,
  type StandardFigureKey,
} from '../lib/standard'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/**
 * "내 기준" (`/my-standard`, plan N principle 4: the one place the limits are changed). On top, one
 * of three ready-made sets of limits (plan L-5): each card shows the server's one-line summary in
 * won, its numbers under their names, and what to know before choosing it; the one in use is
 * marked. Choosing is one radio and one button, so a stray tap changes nothing.
 *
 * Under it three folds, closed: "세부 조정" (every field of the old rules and coach forms, each
 * part saved with its own API), "비중 맞추기" (the rebalance amounts) and "비중을 바꿔 보면" (past
 * swing of other weights). The two checks ask nothing until opened. While the stored standard
 * cannot be read they are not drawn: they would only repeat the same refusal (ISSUE-092).
 * The kill switch shows in the header only while it is on, with its reset; real trading is shown
 * read-only and never turned on here. Writes are off in the read-only demo.
 *
 * Not a recommendation and not a forecast: the cards are the same shape and colour, none is
 * marked better, and nothing here says what to buy.
 */
export function MyStandard() {
  const presets = useCoachPresets()
  const apply = useApplyCoachPreset()
  const policy = useCoachPolicy()
  const rules = useRuleCheck()
  const demo = useDemoMode()
  const [picked, setPicked] = useState<CoachPresetName | null>(null)
  const [applied, setApplied] = useState<string | null>(null)

  if (presets.error) return <ErrorBox error={presets.error} />
  if (!presets.data) return <StandardSkeleton />
  const { current, saved, presets: items, stored_invalid: storedInvalid } = presets.data
  const choice = picked ?? current ?? null
  const chosen = items.find((p) => p.name === choice)
  const currentLabel = items.find((p) => p.name === current)?.label_ko ?? null
  // Before anything was saved the default is in use but was never chosen: it can still be saved.
  // A stored standard the server could not read (ISSUE-092) has no current one: any choice saves.
  const isSavedCurrent = (name: CoachPresetName) => saved && !storedInvalid && name === current
  // The two checks and the past fall read the stored policy and its cash: while either cannot be
  // read the server only answers the same refusal, so they wait until a standard is chosen or the
  // form is saved (the header says which).
  const readable = !storedInvalid && policy.data !== undefined && !policy.data.stored_invalid

  const submit = () => {
    if (!chosen) return
    apply.mutate(chosen.name, {
      onSuccess: () => {
        setApplied(appliedLine(chosen.label_ko))
        setPicked(null)
      },
    })
  }

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-[22px] font-bold text-ink">{T.title}</h1>
        <p className="mt-1 text-[15px] leading-6 text-ink-2">{T.intro}</p>
        {storedInvalid ? (
          // The stored standard could not be read: the server's one sentence says so, and the
          // three cards below are drawn so choosing one replaces it (ISSUE-092).
          <p
            role="status"
            data-testid="stored-invalid"
            className="mt-3 rounded-xl bg-warn-soft px-4 py-3 text-[15px] leading-6 text-ink"
          >
            {presets.data.stored_invalid_ko}
          </p>
        ) : (
          <>
            <p className="mt-3 text-[17px] font-bold text-ink" data-testid="standard-now">
              {nowStandardLine(saved, currentLabel)}
            </p>
            {!saved && <p className="mt-1 text-[14px] leading-6 text-ink-2">{T.notChosen}</p>}
            {current === null && <p className="mt-1 text-[14px] leading-6 text-ink-2">{T.custom}</p>}
            {/* Only the written-down cash could not be read: the server's one sentence; it is
                fixed by saving "세부 조정 › 비중·목표·현금". */}
            {presets.data.stored_cash_invalid && presets.data.stored_cash_invalid_ko && (
              <p
                role="status"
                data-testid="stored-cash-invalid"
                className="mt-3 rounded-xl bg-warn-soft px-4 py-3 text-[15px] leading-6 text-ink"
              >
                {presets.data.stored_cash_invalid_ko}
              </p>
            )}
            <NowFigures policy={policy.data} cashOnly={presets.data.stored_cash_invalid} />
          </>
        )}
        <SafetyStrip rules={rules.data} />
      </header>

      <fieldset>
        <legend className="sr-only">{T.groupLabel}</legend>
        <div className="space-y-3">
          {items.map((p) => (
            <PresetCard
              key={p.name}
              preset={p}
              checked={choice === p.name}
              current={current === p.name ? (saved ? T.current : T.currentDefault) : null}
              onPick={() => {
                setPicked(p.name)
                setApplied(null)
              }}
            />
          ))}
        </div>
      </fieldset>
      <p className="text-[14px] leading-6 text-ink-2" data-testid="drawdown-explain">
        {T.drawdownName}: {presets.data.drawdown_tolerance_explain_ko}
      </p>
      {readable && <PastDrawdown />}

      <div className="space-y-2">
        <button
          type="button"
          onClick={submit}
          disabled={demo || apply.isPending || !chosen || isSavedCurrent(chosen.name)}
          title={demo ? AUTH_TEXT.demoReadOnly : undefined}
          className={`flex h-12 w-full items-center justify-center rounded-xl bg-ink px-5 text-[16px] font-semibold text-surface hover:opacity-90 disabled:opacity-40 sm:w-auto ${FOCUS}`}
        >
          {apply.isPending ? T.applying : chosen && isSavedCurrent(chosen.name) ? T.alreadyCurrent : T.apply}
        </button>
        {demo && <p className="text-[13px] text-ink-2">{AUTH_TEXT.demoReadOnly}</p>}
        {applied && (
          <p role="status" className="text-[15px] font-semibold text-ink">
            {applied}
          </p>
        )}
        {apply.error && <ErrorBox error={apply.error} />}
        <p className="text-[13px] leading-5 text-ink-2">{T.keeps}</p>
      </div>

      {/* The one place the limits are changed (plan N). The past crashes on my money moved to
          "내 돈 자세히 › 흔들림"; the rule results are read on home, the asset pages and 사기 전 확인. */}
      <div className="space-y-3">
        <Disclosure card summary={T.fineTune}>
          <StandardFineTune />
        </Disclosure>
        {readable && (
          <Disclosure card lazy summary={T.rebalance}>
            <RebalanceList />
          </Disclosure>
        )}
        {readable && (
          <Disclosure card lazy summary={T.whatIf}>
            <WhatIfPart />
          </Disclosure>
        )}
      </div>
      {rules.data && <LiveTradingLine on={rules.data.live_trading} />}
      <p className="text-[13px] text-muted">{T.footer}</p>
    </div>
  )
}

/**
 * "지금 쓰는 숫자" (ISSUE-101): the four numbers the other screens check against now, right under
 * "지금: …", each under the name its field has in "세부 조정". From the stored policy and rule
 * settings (their defaults while nothing was saved). Nothing while either is loading or failed;
 * not while the stored standard cannot be read (the header says so instead). `policy.stored_invalid`
 * covers the cash too: when only the cash is unreadable (`cashOnly`, the presets' own flag) the
 * standard in `policy` is the stored one, so its numbers stay (ISSUE-118).
 */
function NowFigures({ policy, cashOnly }: { policy: CoachPolicy | undefined; cashOnly: boolean }) {
  const settings = useRuleSettings().data
  if (!policy || !settings || (policy.stored_invalid && !cashOnly)) return null
  const figures = nowFigures(policy.policy, settings)
  return (
    <section aria-label={NOW_FIGURES_TEXT.title} className="mt-3 rounded-xl bg-surface px-4 py-3" data-testid="now-figures">
      <h2 className="text-[14px] font-semibold text-ink-2">{NOW_FIGURES_TEXT.title}</h2>
      <dl className="mt-1 divide-y divide-line">
        {figures.map((f) => (
          <div key={f.key} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1.5 text-[15px]" data-figure={f.name}>
            <dt className="text-ink-2">{f.name}</dt>
            {/* One short line per basis, so neither breaks in two at phone width. */}
            <dd className="num text-right font-semibold text-ink">
              {f.lines.map((line) => (
                <span key={line} className="block">
                  {line}
                </span>
              ))}
            </dd>
            {f.note && <dd className="basis-full text-[13px] leading-5 text-ink-2">{f.note}</dd>}
          </div>
        ))}
      </dl>
    </section>
  )
}

/**
 * Beside "견딜 수 있는 하락": the deepest fall today's mix would have had over the last three years
 * (the coach diagnosis's 3-year window), named, with its window and that the past is no promise.
 * A past figure: no gain/loss colour, no arrow. Nothing while loading, failing or holding nothing.
 */
function PastDrawdown() {
  const d = useCoachDiagnosis().data
  if (!d || d.empty) return null
  const w = riskWindow(d, '3y')
  if (!w) return null
  const line = pastDrawdownLine(w, Number(d.policy.drawdown_tolerance_pct))
  return (
    <div className="rounded-xl bg-fill px-4 py-3" data-figure="past-drawdown-3y">
      <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-[14px] text-ink-2">
        <span>{PAST_DRAWDOWN_TEXT.name}</span>
        <span className="num text-[17px] font-bold text-ink">{line.value}</span>
      </p>
      <p className="num mt-1 text-[13px] leading-5 text-ink-2">{line.note}</p>
    </div>
  )
}

/** The weights to start "비중을 바꿔 보면" from: today's, from the coach diagnosis. */
function WhatIfPart() {
  const diagnosis = useCoachDiagnosis()
  const d = diagnosis.data
  if (diagnosis.error) return <ErrorBox error={diagnosis.error} />
  if (!d) return <Skeleton className="h-40" />
  if (d.empty) return <p className="text-[14px] text-ink-2">{EMPTY_NOTE_KO}</p>
  // Remounted when the holdings change, so the form never keeps a symbol that was sold.
  return <WhatIfWeights key={d.weights.map((w) => w.symbol).join(',')} weights={d.weights} folded={false} />
}

/**
 * The kill switch, only while it is on: what stopped and since when, and its reset, which asks
 * twice inline (no modal, no `window.confirm`). Hidden while the check loads or fails.
 */
function SafetyStrip({ rules }: { rules: RuleCheckAll | undefined }) {
  const reset = useResetKillSwitch()
  const [confirming, setConfirming] = useState(false)
  const demo = useDemoMode()
  if (!rules) return null
  const kill = rules.kill_switch
  const live = liveTradingChip(rules.live_trading)
  if (!kill.tripped && !rules.live_trading) return null
  const chip = killSwitchChip(true)
  return (
    <div className="mt-3 space-y-2 text-[14px]" data-testid="safety-strip">
      {rules.live_trading && (
        <p className="flex flex-wrap items-center gap-2">
          <span className={`rounded-md px-2 py-0.5 text-[13px] font-semibold ${live.className}`}>{live.label}</span>
          <span className="text-ink-2">{live.description}</span>
        </p>
      )}
      {kill.tripped && (
        <p className="flex flex-wrap items-center gap-2">
          <span className={`rounded-md px-2 py-0.5 text-[13px] font-semibold ${chip.className}`}>{chip.label}</span>
          <span className="text-ink-2">
            {kill.detail || kill.reason_code}
            {kill.since && (
              <span className="num">
                {' '}
                · {new Date(kill.since + 'Z').toLocaleString('ko-KR')}
                {SAFETY_TEXT.since}
              </span>
            )}
          </span>
          {!confirming && (
            <button
              type="button"
              onClick={() => setConfirming(true)}
              disabled={demo}
              title={demo ? AUTH_TEXT.demoReadOnly : undefined}
              className={`rounded-lg border border-line px-3 py-1 text-[13px] font-medium hover:bg-hover disabled:opacity-50 ${FOCUS}`}
            >
              {SAFETY_TEXT.reset}
            </button>
          )}
          {confirming && (
            <span role="group" aria-label={SAFETY_TEXT.confirmGroup} className="flex flex-wrap items-center gap-2">
              <span className="text-ink-2">{KILL_SWITCH_RESET_CONFIRM_KO}</span>
              <button
                type="button"
                disabled={reset.isPending}
                onClick={() => reset.mutate(undefined, { onSettled: () => setConfirming(false) })}
                className={`rounded-lg bg-ink px-3 py-1 text-[13px] font-medium text-surface disabled:opacity-50 ${FOCUS}`}
              >
                {reset.isPending ? SAFETY_TEXT.resetting : SAFETY_TEXT.confirm}
              </button>
              <button
                type="button"
                onClick={() => setConfirming(false)}
                className={`rounded-lg border border-line px-3 py-1 text-[13px] font-medium hover:bg-hover ${FOCUS}`}
              >
                {SAFETY_TEXT.cancel}
              </button>
            </span>
          )}
        </p>
      )}
      {reset.error ? <ErrorBox error={reset.error} /> : null}
    </div>
  )
}

/** Real trading, read-only and always said: nothing on this screen turns it on. */
function LiveTradingLine({ on }: { on: boolean }) {
  // While on, the header says it in amber; this line stays for the "off" state only.
  if (on) return null
  const live = liveTradingChip(false)
  return (
    <p className="flex flex-wrap items-center gap-2 text-[13px] text-ink-2" data-testid="live-trading">
      <span className={`rounded-md px-2 py-0.5 font-semibold ${live.className}`}>{live.label}</span>
      <span>{live.description}</span>
    </p>
  )
}

/** The words of a figure name that open a term card; a tap on them does not pick the card. */
const FIGURE_TERMS: Partial<Record<StandardFigureKey, { id: string; word: string }>> = {
  max_position_weight_pct: { id: 'max-single-weight', word: '한 종목 최대 비중' },
  cut_loss_pct: { id: 'stop-loss-line', word: '손절선' },
  drawdown_tolerance_pct: { id: 'drawdown-tolerance', word: '견딜 수 있는 하락' },
}

function FigureName({ k }: { k: StandardFigureKey }) {
  const label = STANDARD_FIGURE_LABELS[k]
  const term = FIGURE_TERMS[k]
  if (!term || !label.startsWith(term.word)) return <>{label}</>
  return (
    // The card is a click target; the term's own button must not pick it.
    <span onClick={(e) => e.stopPropagation()}>
      <Term id={term.id}>{term.word}</Term>
      {label.slice(term.word.length)}
    </span>
  )
}

function PresetCard({
  preset: p,
  checked,
  current,
  onPick,
}: {
  preset: CoachPreset
  checked: boolean
  /** The chip on the card in use: "지금 쓰는 기준", or with "기본값" while none was chosen. */
  current: string | null
  onPick: () => void
}) {
  // The radio and its name are the control; a click anywhere else on the card picks it too
  // (a mouse convenience; the keyboard and screen readers use the radio).
  return (
    <div
      onClick={onPick}
      className={`cursor-pointer rounded-2xl bg-surface ${CARD_PAD} ring-inset ${checked ? 'ring-2 ring-ink' : 'ring-1 ring-line'}`}
      data-preset={p.name}
    >
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex min-h-9 items-center gap-2.5">
          <input type="radio" name="preset" value={p.name} checked={checked} onChange={onPick} className={`size-4 shrink-0 accent-ink ${FOCUS}`} />
          <span className="text-[17px] font-bold text-ink">{p.label_ko}</span>
        </label>
        {current && <span className="rounded-md bg-fill px-2 py-0.5 text-[13px] font-semibold text-ink-2">{current}</span>}
      </div>
      <p className="mt-1 text-[14px] leading-6 text-ink-2">{p.blurb_ko}</p>
      <p className="num mt-2 text-[15px] leading-6 text-ink">{p.summary_ko}</p>
      <p className="num text-[14px] leading-6 text-ink-2">{p.crypto_summary_ko}</p>
      <dl className="mt-3 grid grid-cols-1 gap-x-4 gap-y-1 text-[14px] sm:grid-cols-2">
        {standardFigures(p).map(({ key, value }) => (
          <div key={key} className="flex justify-between gap-3 border-t border-line pt-1">
            <dt className="text-ink-2">
              <FigureName k={key} />
            </dt>
            <dd className="num font-semibold text-ink">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-[13px] leading-5 text-ink-2">{STOP_HIGHER_OF_TWO_KO}</p>
      {p.notes_ko.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-[13px] leading-5 text-ink-2">
          {p.notes_ko.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function StandardSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <p role="status" className="sr-only">
        불러오는 중
      </p>
      <Skeleton className="h-8 w-32" />
      <Skeleton className="h-40" />
      <Skeleton className="h-40" />
      <Skeleton className="h-40" />
    </div>
  )
}
