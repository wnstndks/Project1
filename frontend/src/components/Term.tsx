import { Fragment, useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { GlossaryMine } from '../api/client'
import { TERM_TEXT, termCard, useGlossaryContext, type TermSegment } from '../lib/terms'

/** A sentence from a text file with its terms drawn as `Term` buttons (see `TermSegment`). */
export function TermText({ segments }: { segments: readonly TermSegment[] }) {
  return (
    <>
      {segments.map((s, i) =>
        typeof s === 'string' ? <Fragment key={i}>{s}</Fragment> : <Term key={i} id={s.term} />,
      )}
    </>
  )
}

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/**
 * A word a beginner may not know, with its meaning one tap away (plan L §2): the word is drawn
 * with a dotted underline and is a button; pressing it opens a short card with what it means, an
 * optional "내 돈으로 보면" line (`mine`) and a link to the lesson that explains it.
 *
 * The card is a sheet at the bottom of the screen on a phone (over the tab bar, with a dimmed
 * backdrop) and a popover under the word from `sm` up. Accessibility: the button says whether
 * the card is open (`aria-expanded`) and which element it opens (`aria-controls`); opening moves
 * focus into the card, Esc or 닫기 closes it and puts focus back on the word, and a tap anywhere
 * else closes it without moving focus. Every element is a `span`, so a Term can sit inside a
 * sentence (`<p>`) without breaking the HTML; it must not sit inside a link.
 *
 * Neutral colours only: ink text, the underline in ink-2. Not the accent (which means "link" and
 * "the tab you are on") and never a gain/loss or warning colour.
 *
 * The card is the server's (plan L-2, through `GlossaryContext`) once the glossary is loaded;
 * opening any card asks for it the first time. Until then, and when it fails, the built-in
 * fallback card. A word the server can show "내 돈으로 보면" for gets that line, fetched when its
 * card opens, unless the caller passes its own `mine`. A word with no card yet asks for the
 * glossary and is drawn as plain text until (and unless) its card arrives.
 */
export function Term({ id, children, mine }: { id: string; children?: ReactNode; mine?: ReactNode }) {
  const ctx = useGlossaryContext()
  const card = termCard(ctx, id)
  const [open, setOpen] = useState(false)
  const [fetched, setFetched] = useState<GlossaryMine | 'loading' | 'failed' | undefined>(undefined)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLSpanElement>(null)
  const panelId = useId()
  const titleId = useId()

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false)
    if (returnFocus) buttonRef.current?.focus()
  }, [])

  const { want, loadMine } = ctx
  const exampleKind = card?.exampleKind ?? null
  const canLoadMine = mine === undefined && exampleKind !== null && loadMine !== undefined
  const wantsMine = open && canLoadMine
  const toggle = () => {
    // Shown as "finding it" from the tap that opens the card until the answer comes.
    if (!open && canLoadMine) setFetched((f) => (f === undefined || f === 'failed' ? 'loading' : f))
    setOpen((o) => !o)
  }
  useEffect(() => {
    if (!open) return
    want?.()
  }, [open, want])
  // A word with no built-in card (only the server has it): ask for the glossary now, so the
  // word becomes a button as soon as it arrives instead of staying plain text.
  const missing = card === undefined
  useEffect(() => {
    if (missing) want?.()
  }, [missing, want])
  useEffect(() => {
    if (!wantsMine || !loadMine) return
    let live = true
    loadMine(id).then(
      (m) => live && setFetched(m),
      () => live && setFetched('failed'),
    )
    return () => {
      live = false
    }
  }, [wantsMine, loadMine, id])

  useEffect(() => {
    if (!open) return
    panelRef.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        close(true)
      }
    }
    const onDown = (e: PointerEvent) => {
      const target = e.target as Node
      if (panelRef.current?.contains(target) || buttonRef.current?.contains(target)) return
      close(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onDown)
    }
  }, [open, close])

  if (!card) return <>{children ?? id}</>
  const mineBody = mine ?? (fetched === undefined || fetched === 'failed' ? undefined : <FetchedMine mine={fetched} />)

  return (
    <span className="relative inline">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={toggle}
        className={`inline cursor-help rounded-sm text-left underline decoration-ink-2 decoration-dotted decoration-1 underline-offset-4 ${FOCUS}`}
      >
        {children ?? card.name}
        {/* Spoken after the visible word, so what is seen is also what is heard first. */}
        <span className="sr-only">, {TERM_TEXT.open}</span>
      </button>
      {open && (
        <>
          {/* Phone only: dims the page behind the sheet; a tap on it closes the sheet. */}
          <span aria-hidden="true" className="fixed inset-0 z-40 bg-ink/30 sm:hidden" />
          <span
            ref={panelRef}
            id={panelId}
            role="dialog"
            aria-labelledby={titleId}
            tabIndex={-1}
            className="fixed inset-x-0 bottom-0 z-50 block rounded-t-2xl bg-surface px-5 pt-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] text-left text-[15px] font-normal text-ink shadow-xl outline-none sm:absolute sm:inset-x-auto sm:top-full sm:bottom-auto sm:left-0 sm:mt-2 sm:w-80 sm:rounded-2xl sm:p-4 sm:ring-1 sm:ring-line"
          >
            <span className="flex items-start justify-between gap-3">
              <span id={titleId} className="block text-[17px] font-bold">
                {card.name}
              </span>
              <button
                type="button"
                onClick={() => close(true)}
                className={`-mt-1 -mr-1 min-h-9 shrink-0 rounded-lg px-2 text-[14px] font-semibold text-ink-2 hover:bg-hover ${FOCUS}`}
              >
                {TERM_TEXT.close}
              </button>
            </span>
            <span className="mt-2 block leading-6 text-ink-2">{card.short}</span>
            {mineBody && (
              <span className="mt-3 block rounded-xl bg-fill px-3 py-2.5" data-testid="term-mine">
                <span className="block text-[13px] font-semibold text-ink-2">{TERM_TEXT.mine}</span>
                <span className="num mt-0.5 block text-ink">{mineBody}</span>
              </span>
            )}
            {card.lessonId && (
              <Link
                to={`/learn/${encodeURIComponent(card.lessonId)}`}
                className={`mt-3 inline-flex min-h-11 items-center rounded-lg text-[15px] font-semibold text-accent hover:underline ${FOCUS}`}
              >
                {TERM_TEXT.lesson} <span aria-hidden="true">&nbsp;›</span>
              </Link>
            )}
          </span>
        </>
      )}
    </span>
  )
}

/**
 * The server's "내 돈으로 보면" for this word: its sentences, then the past-is-not-future caveat
 * when it has one; or why there is no example (in grey). Plain ink: facts, no gain/loss colour.
 */
function FetchedMine({ mine }: { mine: GlossaryMine | 'loading' }) {
  if (mine === 'loading') return <span className="block text-ink-2">{TERM_TEXT.mineLoading}</span>
  if (!mine.available) return <span className="block text-ink-2">{mine.reason_ko}</span>
  return (
    <>
      {mine.lines_ko.map((line) => (
        <span key={line} className="block leading-6">
          {line}
        </span>
      ))}
      {mine.caveat_ko && <span className="mt-1 block text-[13px] leading-5 text-ink-2">{mine.caveat_ko}</span>}
    </>
  )
}
