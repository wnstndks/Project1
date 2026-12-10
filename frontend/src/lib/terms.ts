import { createContext, useContext } from 'react'

import type { GlossaryMine, GlossaryTerm } from '../api/client'

/**
 * The words a beginner may not know, as a short card each (`components/Term.tsx`): what the word
 * means in one plain sentence and which lesson explains it.
 *
 * The cards come from the server (`GET /api/learn/glossary`, plan L-2), read through
 * `GlossaryContext` (`components/GlossaryProvider.tsx`, inside the app's layout). The few cards
 * below are the fallback for the words the screens underline themselves: they are drawn while
 * the glossary has not been asked for yet, when it fails, and in tests without the provider. Same
 * wording rules as every other text file (`welcomePhrases` test): no advice or promise words, no
 * grading words, no arrows.
 */
export type TermCard = {
  /** The glossary id (kebab-case, the server's `id`). */
  id: string
  /** The word as it appears on screen and as the card's title. */
  name: string
  /** One plain sentence. */
  short: string
  /** The lesson that explains it at length (`/learn/:lessonId`), when there is one. */
  lessonId?: string
  /** Whether the server can show a "내 돈으로 보면" line for it (`/glossary/{id}/mine`). */
  exampleKind: GlossaryTerm['example_kind']
}

export const FALLBACK_TERMS = {
  sp500: {
    id: 'sp500',
    name: 'S&P500',
    short:
      '미국을 대표하는 큰 회사 약 500개의 주가를 묶어 계산한 지수예요. 미국 주식시장이 전체로 얼마나 오르내렸는지 볼 때 기준으로 많이 써요.',
    lessonId: 'sp500-first',
    exampleKind: 'sp500',
  },
  etf: {
    id: 'etf',
    name: 'ETF',
    short:
      '여러 종목을 한 바구니에 담아 주식처럼 사고팔 수 있게 만든 상품이에요. 한 주만 사도 그 안에 든 여러 회사를 조금씩 갖는 셈이에요.',
    lessonId: 'etf-and-index',
    exampleKind: 'etf',
  },
  'stop-loss-line': {
    id: 'stop-loss-line',
    name: '손절선',
    short:
      '"이 가격 아래로 내려가면 다시 생각해 보겠다"고 미리 정해 둔 가격이에요. 그 가격에 꼭 팔린다는 뜻은 아니고, 판단을 시작하는 기준이에요.',
    lessonId: 'stop-loss-and-rules',
    exampleKind: null,
  },
  weight: {
    id: 'weight',
    name: '비중',
    // "총 자산": home's name for what I hold now (ISSUE-106; "투자금" also meant the money put in).
    short: '총 자산(가진 종목의 지금 가치) 가운데 한 종목이 차지하는 몫이에요. 한 종목의 비중이 크면 그 종목 하나에 내 돈이 크게 흔들려요.',
    lessonId: 'position-sizing',
    exampleKind: 'concentration',
  },
  'max-single-weight': {
    id: 'max-single-weight',
    name: '한 종목 최대 비중',
    // Seen before a standard is chosen too: no "내가 정해 둔" (ISSUE-106).
    short: '한 종목이 총 자산에서 차지해도 되는 가장 큰 몫으로, 기준에 정해 둔 값이에요.',
    lessonId: 'position-sizing',
    exampleKind: 'concentration',
  },
  'average-cost': {
    id: 'average-cost',
    name: '평균단가',
    short: '여러 번 나눠 산 값을 수량으로 평균 낸 한 주(한 개)의 값이에요. 지금 가격이 이보다 높으면 이익, 낮으면 손실이에요.',
    lessonId: 'handling-losses',
    exampleKind: null,
  },
} as const satisfies Record<string, TermCard>

/** The words the screens underline in their own text: each has a fallback card. */
export type TermId = keyof typeof FALLBACK_TERMS

/** Kept for the tests and the plain-text helper below: the fallback cards by id. */
export const TERMS: Record<TermId, TermCard> = FALLBACK_TERMS

/** A server card in the shape the Term component draws. */
export function cardFromGlossary(t: GlossaryTerm): TermCard {
  return { id: t.id, name: t.name_ko, short: t.short_ko, lessonId: t.lesson_ids[0], exampleKind: t.example_kind }
}

/**
 * A sentence with terms in it, as pieces: plain text, or a term drawn as its button
 * (`TermText` in `components/Term.tsx`). Lets the wording stay in a text file while the
 * page draws the terms.
 */
export type TermSegment = string | { term: TermId }

/** The sentence as plain text, each term by its visible name (for tests and screen-reader checks). */
export function segmentsText(segments: readonly TermSegment[]): string {
  return segments.map((s) => (typeof s === 'string' ? s : TERMS[s.term].name)).join('')
}

export const TERM_TEXT = {
  /** Spoken after the word on its button: "S&P500, 뜻 보기". */
  open: '뜻 보기',
  close: '닫기',
  mine: '내 돈으로 보면',
  mineLoading: '내 기록에서 찾는 중이에요…',
  lesson: '자세히 배우기',
} as const

// --- the glossary from the server --------------------------------------------------------------

/**
 * What the layout hands down (`GlossaryProvider`): the server's cards once asked for, a way to ask
 * for them (the first time any card opens), and the "내 돈으로 보면" loader. The default, with
 * no provider, is the fallback cards alone and no example lines.
 */
export type GlossaryContextValue = {
  cards: ReadonlyMap<string, TermCard> | undefined
  want?: () => void
  loadMine?: (id: string) => Promise<GlossaryMine>
}

export const GlossaryContext = createContext<GlossaryContextValue>({ cards: undefined })

export const useGlossaryContext = () => useContext(GlossaryContext)

/** The card for a glossary id: the server's when loaded, else the fallback, else undefined. */
export function termCard(ctx: GlossaryContextValue, id: string): TermCard | undefined {
  return ctx.cards?.get(id) ?? (FALLBACK_TERMS as Record<string, TermCard>)[id]
}

// --- the glossary page ------------------------------------------------------------------------

export const GLOSSARY_PATH = '/learn/terms'

export const GLOSSARY_TEXT = {
  title: '용어 사전',
  intro: '이 앱에 나오는 말을 쉬운 말로 풀었어요. 말을 누르면 뜻과 내 기록으로 본 예시가 나와요.',
  searchLabel: '용어 찾기',
  searchPlaceholder: '예: 손절선, ETF, 배당',
  empty: (q: string) => `'${q}'에 맞는 말이 없어요.`,
  count: (n: number) => `${n}개`,
  failed: '용어 사전을 불러오지 못했어요. 자주 나오는 말만 먼저 보여 드려요.',
  loadErrors: (n: number) => `용어 ${n}개는 내용 점검을 통과하지 못해 목록에서 뺐어요.`,
  /** The link from the study page. */
  entry: '용어 사전',
  entryHint: '모르는 말을 찾아보세요',
} as const

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, '')

/** The cards whose name, other names or one-line meaning hold what was typed (spaces and case ignored). */
export function searchGlossary(terms: readonly GlossaryTerm[], query: string): GlossaryTerm[] {
  const q = norm(query)
  if (!q) return [...terms]
  const hit = (t: GlossaryTerm) => [t.name_ko, ...t.aliases, t.short_ko].some((s) => norm(s).includes(q))
  // Names first: a match on the word itself or another name of it, then a match in the meaning.
  const byName = terms.filter((t) => [t.name_ko, ...t.aliases].some((s) => norm(s).includes(q)))
  return [...byName, ...terms.filter((t) => hit(t) && !byName.includes(t))]
}
