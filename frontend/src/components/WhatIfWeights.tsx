import { useId, useState, type FormEvent } from 'react'

import type { CoachDiagnosis, WhatIf, WhatIfInput } from '../api/client'
import { useWhatIf } from '../api/hooks'
import { withoutAdviceLine } from '../lib/coach'
import { displaySymbol } from '../lib/format'
import {
  NOW_WEIGHT_KO,
  WHAT_IF_DIRTY_KO,
  WHAT_IF_FIXED_KO,
  WHAT_IF_RECALC_KO,
  WHAT_IF_RESET_KO,
  WHAT_IF_ROW_LABELS_KO,
  WHAT_IF_START_KO,
  WHAT_IF_TITLE_KO,
  weightsToForm,
  whatIfDirty,
  whatIfDrawdown,
  whatIfInput,
  whatIfMixPhrase,
  whatIfSum,
  whatIfSumPhrase,
  whatIfSwing,
  whatIfWindowTitle,
  type WhatIfFigure,
  type WhatIfForm,
} from '../lib/pretrade'
import { inputClass } from './FormField'
import { Disclosure, ErrorBox, Skeleton } from './ui'

/**
 * "비중을 바꿔 보면" (D-039): the user types a weight for each holding and sees how much that mix
 * would have moved over the same past windows, beside today's mix. Only the swing and the deepest
 * fall are compared: there is no return figure anywhere, so no mix can look like the one that
 * "would have earned more", and the screen never says which weights are better.
 *
 * Nothing is asked while typing; the request goes out when "다시 계산" is pressed. It is a read
 * (nothing is stored, no order), so it stays on in the read-only demo. The figures come from
 * `/api/coach/what-if` as they are.
 */
export function WhatIfWeights({ weights, folded = true }: {
  weights: CoachDiagnosis['weights']
  /** False inside a fold of its own ("내 기준" › 비중을 바꿔 보면): no second fold with the same name. */
  folded?: boolean
}) {
  const symbols = weights.map((w) => w.symbol)
  const [form, setForm] = useState<WhatIfForm>(() => weightsToForm(weights))
  const [asked, setAsked] = useState<WhatIfInput | undefined>(undefined)
  const [formError, setFormError] = useState<string | null>(null)
  const result = useWhatIf(asked)
  const sumId = useId()

  const sum = whatIfSumPhrase(whatIfSum(form))
  const dirty = whatIfDirty(symbols, form, asked)

  function submit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    try {
      const input = whatIfInput(symbols, form)
      if (asked && !dirty) {
        // The same weights again: ask afresh instead of showing the cached answer.
        void result.refetch()
        return
      }
      setAsked(input)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err))
    }
  }

  const body = (
    <>
      <p className="text-[13px] leading-5 text-ink-2">{WHAT_IF_FIXED_KO}</p>

      <form onSubmit={submit} className="mt-3 space-y-3">
        <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {weights.map((w) => (
            <li key={w.symbol}>
              <label className="flex items-center justify-between gap-3">
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-semibold break-all text-ink">{displaySymbol(w.symbol)}</span>
                  {/* Today's weight as the start of the form: an input, repeated on purpose (ISSUE-104). */}
                  <span className="num block text-[13px] whitespace-nowrap text-ink-2" data-figure={NOW_WEIGHT_KO} data-figure-echo="">
                    {NOW_WEIGHT_KO} {w.weight_pct.toFixed(1)}%
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {/* `inputClass` is full-width: the box around it sets the width, so the input
                      cannot grow over the name beside it (it did at 640px, two columns). */}
                  <span className="block w-24">
                    <input
                      aria-label={`${displaySymbol(w.symbol)} 바꾼 비중 (%)`}
                      className={`${inputClass} text-right`}
                      inputMode="decimal"
                      autoComplete="off"
                      value={form[w.symbol] ?? ''}
                      aria-describedby={sumId}
                      onChange={(e) => setForm((f) => ({ ...f, [w.symbol]: e.target.value }))}
                    />
                  </span>
                  <span className="text-[13px] text-ink-2">%</span>
                </span>
              </label>
            </li>
          ))}
        </ul>

        <p id={sumId} aria-live="polite" className={`num text-[15px] font-semibold ${sum.ok ? 'text-ink' : 'text-warn'}`}>
          {sum.text}
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="submit"
            disabled={!sum.ok}
            className="min-h-10 rounded-xl bg-ink px-4 text-[15px] font-semibold text-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-50"
          >
            {WHAT_IF_RECALC_KO}
          </button>
          <button
            type="button"
            onClick={() => {
              setForm(weightsToForm(weights))
              setFormError(null)
            }}
            className="min-h-10 rounded-xl border border-line px-4 text-[13px] font-medium text-ink-2 hover:bg-hover focus-visible:outline-2 focus-visible:outline-accent"
          >
            {WHAT_IF_RESET_KO}
          </button>
        </div>
        {formError && <ErrorBox error={formError} />}
      </form>

      <div className="mt-4">
        {result.error ? (
          <ErrorBox error={result.error} />
        ) : !asked ? (
          <p className="text-[13px] text-ink-2">{WHAT_IF_START_KO}</p>
        ) : !result.data ? (
          <Skeleton className="h-40" />
        ) : (
          <>
            {dirty && (
              <p role="status" className="mb-2 text-[13px] font-semibold text-ink">
                {WHAT_IF_DIRTY_KO}
              </p>
            )}
            {/* The last answer stays, dimmed, while the next one is on its way. */}
            <div className={result.isPlaceholderData || dirty ? 'opacity-50 transition-opacity' : ''} aria-busy={result.isPlaceholderData}>
              <Result r={result.data} />
            </div>
          </>
        )}
      </div>
    </>
  )
  return folded ? <Disclosure summary={WHAT_IF_TITLE_KO}>{body}</Disclosure> : body
}

function Result({ r }: { r: WhatIf }) {
  // The server's caveats may already end with the disclaimer; say it once, and without its
  // "not advice" sentence, which is the frame footer's (ISSUE-077).
  const raw = r.caveats.includes(r.disclaimer_ko) ? r.caveats : [...r.caveats, r.disclaimer_ko]
  const notes = [...new Set(raw.map(withoutAdviceLine).filter(Boolean))]
  return (
    <div className="space-y-4">
      <p className="num text-[13px] leading-5 text-ink-2">{whatIfMixPhrase(r)}</p>
      {r.windows.map((w) => (
        <section key={w.name} aria-label={whatIfWindowTitle(w.name)} className="rounded-xl bg-page p-4">
          <h4 className="text-[15px] font-semibold text-ink">{whatIfWindowTitle(w.name)}</h4>
          <Compare label={WHAT_IF_ROW_LABELS_KO.swing} current={whatIfSwing(w.current)} whatIf={whatIfSwing(w.what_if)} />
          <Compare label={WHAT_IF_ROW_LABELS_KO.drawdown} current={whatIfDrawdown(w.current)} whatIf={whatIfDrawdown(w.what_if)} />
        </section>
      ))}
      <ul className="space-y-1 text-[13px] leading-5 text-ink-2">
        {notes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
    </div>
  )
}

/** One figure of the two mixes side by side, each under its own name. Text only: no colour, no arrow. */
function Compare({ label, current, whatIf }: { label: string; current: WhatIfFigure; whatIf: WhatIfFigure }) {
  return (
    <div className="mt-3">
      <p className="text-[13px] text-ink-2">{label}</p>
      <dl className="mt-1 grid grid-cols-2 gap-3">
        <Side name={WHAT_IF_ROW_LABELS_KO.current} figure={current} />
        <Side name={WHAT_IF_ROW_LABELS_KO.whatIf} figure={whatIf} />
      </dl>
    </div>
  )
}

function Side({ name, figure }: { name: string; figure: WhatIfFigure }) {
  return (
    <div className="min-w-0">
      <dt className="text-[13px] font-semibold text-ink-2">{name}</dt>
      <dd className="num">
        <div className="text-[17px] font-bold text-ink">{figure.value}</div>
        {figure.sub && <div className="text-[13px] leading-5 text-ink-2">{figure.sub}</div>}
      </dd>
    </div>
  )
}
