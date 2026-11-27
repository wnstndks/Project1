import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState, type ReactNode } from 'react'

import { learnApi } from '../api/client'
import { glossaryMineKey, useGlossary } from '../api/hooks'
import { cardFromGlossary, GlossaryContext, type GlossaryContextValue } from '../lib/terms'

/**
 * Hands the server's word cards (plan L-2) to every `Term` inside the app's layout. Nothing is
 * asked until a card is first opened (or a page such as the glossary asks for the list itself),
 * so pages that never open one make no extra request. "내 돈으로 보면" is fetched per word when
 * its card opens and kept for five minutes; it is under ['learn'], so a ledger change refreshes
 * it. When the list fails, `Term` keeps drawing its built-in fallback cards.
 */
export function GlossaryProvider({ children }: { children: ReactNode }) {
  const [wanted, setWanted] = useState(false)
  const glossary = useGlossary(wanted)
  const client = useQueryClient()
  const want = useCallback(() => setWanted(true), [])
  const loadMine = useCallback(
    (id: string) =>
      client.fetchQuery({
        queryKey: glossaryMineKey(id),
        queryFn: () => learnApi.glossaryMine(id),
        staleTime: 5 * 60_000,
        retry: false,
      }),
    [client],
  )
  const terms = glossary.data?.terms
  const value = useMemo<GlossaryContextValue>(
    () => ({ cards: terms ? new Map(terms.map((t) => [t.id, cardFromGlossary(t)])) : undefined, want, loadMine }),
    [terms, want, loadMine],
  )
  return <GlossaryContext.Provider value={value}>{children}</GlossaryContext.Provider>
}
