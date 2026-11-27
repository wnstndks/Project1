import { useId, useState } from 'react'

import type { GlossaryTerm } from '../api/client'
import { useGlossary } from '../api/hooks'
import { inputClass } from '../components/FormField'
import { Term } from '../components/Term'
import { Card, Skeleton } from '../components/ui'
import { LEARN_FOOTER_KO } from '../lib/learn'
import { FALLBACK_TERMS, GLOSSARY_TEXT as T, searchGlossary } from '../lib/terms'

/** The built-in cards as list rows, for when the server's glossary cannot be read. */
const FALLBACK_ROWS: GlossaryTerm[] = Object.values(FALLBACK_TERMS).map((c) => ({
  id: c.id,
  name_ko: c.name,
  aliases: [],
  short_ko: c.short,
  body_ko: '',
  example_kind: c.exampleKind,
  lesson_ids: c.lessonId ? [c.lessonId] : [],
  references: [],
}))

/**
 * "용어 사전" (`/learn/terms`, under 배우기): every word of the server's glossary
 * (`GET /api/learn/glossary`, the same query the term cards read), with a search over the names,
 * other names and meanings. Each word is a `Term`: pressing it opens the same card as anywhere
 * else in the app, with "내 돈으로 보면" for the words that have one.
 *
 * If the glossary fails, the few built-in cards are listed with a note saying so; terms the server
 * left out because their content failed its check are counted, never hidden silently. Study
 * material: no gain/loss colour, no advice.
 */
export function Glossary() {
  const glossary = useGlossary()
  const [query, setQuery] = useState('')
  const searchId = useId()
  const countId = useId()

  const failed = glossary.error !== null && glossary.error !== undefined
  const all = glossary.data?.terms ?? (failed ? FALLBACK_ROWS : undefined)
  const found = all ? searchGlossary(all, query) : []
  const loadErrors = glossary.data?.load_errors.length ?? 0

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-[22px] font-bold text-ink">{T.title}</h1>
        <p className="mt-1 text-[15px] text-ink-2">{T.intro}</p>
      </header>

      <Card>
        <label htmlFor={searchId} className="text-[14px] font-semibold text-ink-2">
          {T.searchLabel}
        </label>
        <input
          id={searchId}
          type="search"
          className={`mt-1 ${inputClass}`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={T.searchPlaceholder}
          autoComplete="off"
          spellCheck={false}
          aria-describedby={all ? countId : undefined}
        />

        {failed && (
          <p role="status" className="mt-3 text-[14px] text-ink-2">
            {T.failed}
          </p>
        )}

        {!all ? (
          <div className="mt-4 space-y-3" aria-busy="true">
            <p role="status" className="sr-only">
              불러오는 중
            </p>
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : (
          <>
            <p id={countId} className="mt-3 text-[13px] text-muted" aria-live="polite">
              {T.count(found.length)}
            </p>
            {found.length === 0 ? (
              <p className="py-6 text-center text-[15px] text-ink-2">{T.empty(query.trim())}</p>
            ) : (
              <ul className="mt-1 divide-y divide-line" aria-label={T.title} data-testid="glossary-list">
                {found.map((t) => (
                  <li key={t.id} className="py-3">
                    <p className="text-[16px] font-semibold text-ink">
                      <Term id={t.id}>{t.name_ko}</Term>
                    </p>
                    <p className="mt-0.5 text-[14px] leading-6 text-ink-2">{t.short_ko}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}

        {loadErrors > 0 && <p className="mt-3 text-[13px] text-muted">{T.loadErrors(loadErrors)}</p>}
      </Card>

      <p className="text-[13px] text-muted">{LEARN_FOOTER_KO}</p>
    </div>
  )
}
