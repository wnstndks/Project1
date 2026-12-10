import { useId, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import type { Pretrade as PretradeResult, PretradeItem, PretradeStatus } from '../api/client'
import { useHoldings, usePretrade, useStandardState } from '../api/hooks'
import { inputClass } from '../components/FormField'
import { StatusChip } from '../components/StatusChip'
import { Term, TermText } from '../components/Term'
import { Card, Disclosure, ErrorBox, Skeleton } from '../components/ui'
import { displaySymbol, formatDate, formatKrw } from '../lib/format'
import {
  addAmount,
  amountReadKo,
  AMOUNT_CHIPS,
  checkChange,
  checkKey,
  checkName,
  foldGroups,
  formatAmountInput,
  groupChecks,
  parseAmount,
  PRETRADE_BASIS_TITLE_KO,
  PRETRADE_CASH_LINK_KO,
  PRETRADE_EMPTY_KO,
  PRETRADE_FIGURES_TITLE_KO,
  PRETRADE_FOOTER_KO,
  PRETRADE_MOVED_TITLE_KO,
  PRETRADE_NOTHING_MOVED_KO,
  PRETRADE_NOTHING_SAVED_KO,
  PRETRADE_OUTSIDE_NOTE_KO,
  PRETRADE_POLICY_LINK_KO,
  PRETRADE_RECORD_LINK_KO,
  PRETRADE_RETARGETED_NOTE_KO,
  PRETRADE_TITLE_KO,
  PRETRADE_UNKNOWN_NOTE_KO,
  PRETRADE_WHAT_SEGMENTS,
  PRICE_FACTS_TITLE_KO,
  priceFactsAsOf,
  pretradeBuyLines,
  pretradeBuyVerdict,
  pretradeItemSentence,
  pretradeFigures,
  pretradeInput,
  pretradeInputFromSearch,
  pretradeMoreSummary,
  pretradeMovedListTitle,
  pretradeNotes,
  pretradeOutsideTitle,
  pretradeReason,
  pretradeReasonLine,
  pretradeRetargetedTitle,
  pretradeUnchangedNote,
  pretradeUnchangedTitle,
  pretradeUnknownTitle,
  pretradeDefaultNoteParts,
  pretradeRoomLine,
  lineNotes,
} from '../lib/pretrade'
import { PICK_STANDARD, STANDARD_PATH } from '../lib/standard'
import { FROM_PRETRADE } from '../lib/status'

/**
 * "사기 전 확인" (D-039): a symbol and an amount in won, and what that buy changes against the
 * policy the user wrote down. Arithmetic only: it never says whether to buy or which way a price
 * goes, places nothing and stores nothing. The request is a read, so the button stays on in the
 * read-only demo.
 *
 * The check that is on screen is the one in the address (`?symbol=&amount=`): pressing 확인 writes
 * the inputs there, so a result can be reloaded or opened from a link (the asset page links here
 * with the symbol filled in). Status is always a word on a chip; the only colour is the amber of
 * "outside my policy / close to it". No gain/loss colour and no arrow anywhere on this page.
 *
 * The result says two things apart, in this order: what this buy itself changes (the headline, from
 * the server's `status_from_buy`), and what was outside the policy already. A line that could not
 * be checked gets its own group and is never shown as a pass.
 */
export function Pretrade() {
  const [params, setParams] = useSearchParams()
  const asked = pretradeInputFromSearch(params)
  const [symbol, setSymbol] = useState(() => (params.get('symbol') ?? '').toUpperCase())
  const [amount, setAmount] = useState(() => formatAmountInput(params.get('amount') ?? ''))
  const [formError, setFormError] = useState<string | null>(null)
  const holdings = useHoldings()
  const check = usePretrade(asked?.symbol, asked?.amount)
  const symbolId = useId()
  const amountId = useId()
  const amountHintId = useId()

  function submit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    try {
      const input = pretradeInput(symbol, amount)
      if (asked && asked.symbol === input.symbol && asked.amount === input.amount) {
        // The same check again: ask afresh instead of showing the cached answer.
        void check.refetch()
        return
      }
      setParams({ symbol: input.symbol, amount: String(input.amount) }, { replace: true })
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err))
    }
  }

  const typed = parseAmount(amount)
  const held = (holdings.data ?? []).map((h) => displaySymbol(h.symbol))

  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-2xl font-bold">{PRETRADE_TITLE_KO}</h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-ink-2">
          <TermText segments={PRETRADE_WHAT_SEGMENTS} />
        </p>
      </header>

      <Card>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label htmlFor={symbolId} className="block text-sm text-ink-2">
              종목
            </label>
            <input
              id={symbolId}
              className={`mt-1 ${inputClass}`}
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              placeholder="티커 (예: 미국 주식 티커, BTC)"
              autoCapitalize="characters"
              autoComplete="off"
              spellCheck={false}
            />
            {held.length > 0 && (
              <div role="group" aria-label="보유 종목에서 고르기" className="mt-2 flex flex-wrap gap-1.5">
                {held.map((s) => (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={symbol === s}
                    onClick={() => setSymbol(s)}
                    className={`min-h-8 rounded-full px-3 text-[13px] font-semibold focus-visible:outline-2 focus-visible:outline-accent ${
                      symbol === s ? 'bg-ink text-surface' : 'bg-fill text-ink-2 hover:text-ink'
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div>
            <label htmlFor={amountId} className="block text-sm text-ink-2">
              넣을 금액 (원)
            </label>
            <input
              id={amountId}
              className={`mt-1 ${inputClass}`}
              inputMode="numeric"
              value={amount}
              onChange={(e) => setAmount(formatAmountInput(e.target.value))}
              placeholder="0"
              autoComplete="off"
              aria-describedby={amountHintId}
            />
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {AMOUNT_CHIPS.map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => setAmount((v) => addAmount(v, chip.add))}
                  className="min-h-8 rounded-full bg-fill px-3 text-[13px] font-semibold text-ink-2 hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
                >
                  {chip.label}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setAmount('')}
                className="min-h-8 rounded-full px-3 text-[13px] font-medium text-ink-2 hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
              >
                지우기
              </button>
              <span id={amountHintId} className="num ml-auto text-[13px] text-ink-2">
                {typed !== null && typed > 0 ? amountReadKo(typed) : ''}
              </span>
            </div>
          </div>

          <button
            type="submit"
            className="min-h-11 w-full rounded-xl bg-ink px-4 text-[15px] font-semibold text-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-50 sm:w-auto sm:min-w-32"
          >
            확인
          </button>
          <p className="text-[13px] text-ink-2">{PRETRADE_NOTHING_SAVED_KO}</p>
          {formError && <ErrorBox error={formError} />}
        </form>
      </Card>

      {check.error ? (
        <ErrorBox error={check.error} context="symbol" />
      ) : !asked ? (
        <p className="py-6 text-center text-sm text-ink-2">{PRETRADE_EMPTY_KO}</p>
      ) : !check.data ? (
        <Skeleton className="h-96" />
      ) : (
        // The last answer stays, dimmed, while the next one is on its way.
        <div className={check.isPlaceholderData ? 'opacity-50 transition-opacity' : ''} aria-busy={check.isPlaceholderData}>
          <Result p={check.data} />
        </div>
      )}
      <p className="text-[13px] text-muted">{PRETRADE_FOOTER_KO}</p>
    </div>
  )
}

/** The chip in the app's one status vocabulary (`lib/status.ts`), from the server's code. */
function Chip({ status }: { status: PretradeStatus }) {
  return <StatusChip status={FROM_PRETRADE[status]} />
}

/**
 * The server's caveats about this line (an old cash record, symbols the rule check skipped),
 * right under it: a reader looking at the cash or stop-line figure sees why it may be off
 * without opening "계산 기준 자세히" (V-3). Amber text: something to check, not a loss.
 */
function LineNotes({ item, p }: { item: PretradeItem; p: PretradeResult }) {
  const notes = lineNotes(p, item.code)
  if (notes.length === 0) return null
  return (
    <ul className="mt-1 space-y-0.5 text-[13px] leading-5 font-medium text-warn">
      {notes.map((n) => (
        <li key={n}>{n}</li>
      ))}
    </ul>
  )
}

/**
 * A line the buy moves: the status after the buy on a chip, whose line it is, the figure as
 * today → after the buy beside its limit, and the server's sentence.
 */
function MovedRow({ item, p }: { item: PretradeItem; p: PretradeResult }) {
  const figure = checkChange(item, p)
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <Chip status={item.status} />
          <span className="text-[15px] font-semibold text-ink">{checkName(item, p)}</span>
        </div>
        {figure && (
          <div className="num ml-auto shrink-0 text-right">
            <div className="text-[15px] font-semibold whitespace-nowrap text-ink">{figure.value}</div>
            <div className="text-[13px] text-ink-2">{figure.against}</div>
          </div>
        )}
      </div>
      <p className="num mt-1 text-[13px] leading-5 text-ink-2">{item.detail_ko}</p>
      <LineNotes item={item} p={p} />
    </li>
  )
}

/**
 * A line the buy does not make worse, drawn quietly: the chip, the name in regular weight and the
 * server's sentence, which already holds the figures with their names.
 */
function QuietRow({ item, p }: { item: PretradeItem; p: PretradeResult }) {
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Chip status={item.status} />
        <span className="text-sm text-ink">{checkName(item, p)}</span>
      </div>
      <p className="num mt-1 text-[13px] leading-5 text-ink-2">{item.detail_ko}</p>
      <LineNotes item={item} p={p} />
      {item.code === 'cash' && item.status === 'unknown' && (
        <Link to={STANDARD_PATH} className="mt-1 inline-block text-[13px] font-semibold text-ink underline underline-offset-2">
          {PRETRADE_CASH_LINK_KO} ›
        </Link>
      )}
    </li>
  )
}

function QuietGroup({ title, note, items, p }: { title: string; note: string; items: PretradeItem[]; p: PretradeResult }) {
  if (items.length === 0) return null
  return (
    <section aria-label={title} className="mt-4 border-t border-line pt-3">
      <h3 className="text-sm font-semibold text-ink-2">{title}</h3>
      <p className="mt-0.5 text-[13px] leading-5 text-ink-2">{note}</p>
      <ul className="mt-1 divide-y divide-line">
        {items.map((item) => (
          <QuietRow key={checkKey(item)} item={item} p={p} />
        ))}
      </ul>
    </section>
  )
}

/**
 * "이 종목의 지난 가격": the server's sentences about the symbol's past closes for this amount,
 * as given, then its caveats. When the closes could not be had, the reason instead.
 */
function PriceFacts({ facts }: { facts: PretradeResult['price_facts'] }) {
  return (
    <Card title={PRICE_FACTS_TITLE_KO}>
      {facts.usable ? (
        <>
          <ul className="space-y-2" data-testid="price-facts">
            {/* The server's lines as sent: when today is the bottom of the year's deepest fall it
                already says that fall once (`low_point_sentence_ko`, ISSUE-097 e). */}
            {facts.sentences_ko.map((s) => (
              <li key={s} className="num text-[15px] leading-6 text-ink">
                {s}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[13px] leading-5 text-ink-2">
            {facts.as_of && <>{priceFactsAsOf(formatDate(facts.as_of, 'long'))} · </>}
            {facts.caveats_ko.join(' ')}
          </p>
        </>
      ) : (
        <p className="text-[15px] text-ink-2">{facts.reason_ko}</p>
      )}
    </Card>
  )
}

/**
 * The result, first screen three things only (lead review): (a) one chip and one sentence about
 * this buy (`status_from_buy`), (b) the one line that decided it in a plain sentence, (c) the
 * symbol's past prices. Everything else (every changed line, what was outside already, what could
 * not be checked, the unchanged lines, the named figures and the basis) is in ONE fold, closed.
 */
function Result({ p }: { p: PretradeResult }) {
  const std = useStandardState()
  // Every line this buy pushes past (or toward) the standard is on the first screen, the
  // "already under the stop line" line too; the fold holds the rest and is named by it (ISSUE-097).
  const buyLines = pretradeBuyLines(p)
  const fold = foldGroups(groupChecks(p.checks), buyLines)
  const figures = pretradeFigures(p, std)
  const notes = pretradeNotes(p)
  const reason = pretradeReason(p, std)
  const reasonLine = pretradeReasonLine(p)
  const reasonNotes = reasonLine ? lineNotes(p, reasonLine.code) : []
  const room = pretradeRoomLine(p)
  const defaultNote = pretradeDefaultNoteParts(std)
  const standardLink = std.saved === false ? PICK_STANDARD : { to: STANDARD_PATH, label: PRETRADE_POLICY_LINK_KO }
  return (
    <div className="space-y-5">
      <Card title="확인 결과">
        <section aria-label={PRETRADE_MOVED_TITLE_KO}>
          <p className="num text-[15px] text-ink-2">
            <span className="font-semibold text-ink">{displaySymbol(p.symbol)}</span>에 {formatKrw(p.buy_krw)}을 넣으면
          </p>
          <p className="mt-2 flex flex-wrap items-center gap-2">
            <Chip status={p.status_from_buy} />
            <span className="text-[17px] font-bold text-ink">
              {pretradeBuyVerdict(p.status_from_buy, buyLines.filter((l) => l.status === p.status_from_buy).length)}
            </span>
          </p>
          {buyLines.length > 0 ? (
            <ul className="mt-2 divide-y divide-line" data-testid="pretrade-buy-lines">
              {buyLines.map((item, i) => (
                <li key={checkKey(item)} className="py-2.5" data-testid="pretrade-buy-line">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <Chip status={item.status} />
                    <span className="text-[15px] font-semibold text-ink">{checkName(item, p)}</span>
                  </div>
                  <p className="num mt-1 text-[15px] leading-6 text-ink" data-testid={i === 0 ? 'pretrade-reason' : undefined}>
                    {pretradeItemSentence(item, p, std)}
                  </p>
                  <LineNotes item={item} p={p} />
                </li>
              ))}
            </ul>
          ) : (
            <>
              {reason && (
                <p className="num mt-2 text-[15px] leading-6 text-ink" data-testid="pretrade-reason">
                  {reason}
                </p>
              )}
              {reasonNotes.length > 0 && (
                <ul className="mt-1 space-y-0.5 text-[13px] leading-5 font-medium text-warn">
                  {reasonNotes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              )}
            </>
          )}
          {room && (
            <p className="num mt-2 text-[15px] leading-6 text-ink" data-testid="pretrade-room">
              {room}
            </p>
          )}
          {defaultNote && (
            <p className="mt-2 text-[14px] leading-6 text-ink-2" data-testid="pretrade-default">
              {defaultNote.before}
              <Term id="default-standard">{defaultNote.term}</Term>
              {defaultNote.after}
            </p>
          )}
          {/* After the reasons, never beside the status chip: a look at the standard, not an invitation to loosen it. */}
          <Link
            to={standardLink.to}
            className="mt-2 inline-flex min-h-9 items-center text-[14px] font-semibold text-ink-2 hover:underline focus-visible:outline-2 focus-visible:outline-accent"
          >
            {standardLink.label} <span aria-hidden="true">&nbsp;›</span>
          </Link>
        </section>
      </Card>

      <PriceFacts facts={p.price_facts} />

      <Disclosure card summary={<span className="text-[17px]">{pretradeMoreSummary(fold, buyLines.length)}</span>}>
        {/* The moved lines not already on the first screen; when every one is there, nothing is listed again. */}
        {(fold.moved.length > 0 || buyLines.length === 0) && (
          <section aria-label={pretradeMovedListTitle(fold.moved.length, buyLines.length > 0)}>
            <h3 className="text-sm font-semibold text-ink-2">{pretradeMovedListTitle(fold.moved.length, buyLines.length > 0)}</h3>
            {fold.moved.length === 0 ? (
              <p className="mt-1 text-sm text-ink-2">{PRETRADE_NOTHING_MOVED_KO}</p>
            ) : (
              <ul className="mt-1 divide-y divide-line">
                {fold.moved.map((item) => (
                  <MovedRow key={checkKey(item)} item={item} p={p} />
                ))}
              </ul>
            )}
          </section>
        )}

        {/* Ends outside only because a first buy of a class re-shared the targets, and brought
            nearer by the buy: not counted as made worse, so not in the list above (ISSUE-113). */}
        <QuietGroup
          title={pretradeRetargetedTitle(fold.retargeted.length)}
          note={PRETRADE_RETARGETED_NOTE_KO}
          items={fold.retargeted}
          p={p}
        />
        <QuietGroup title={pretradeOutsideTitle(fold.outside.length)} note={PRETRADE_OUTSIDE_NOTE_KO} items={fold.outside} p={p} />
        <QuietGroup title={pretradeUnknownTitle(fold.unknown.length)} note={PRETRADE_UNKNOWN_NOTE_KO} items={fold.unknown} p={p} />
        <QuietGroup
          title={pretradeUnchangedTitle(fold.unchanged.length)}
          note={pretradeUnchangedNote(fold.unchanged)}
          items={fold.unchanged}
          p={p}
        />

        <section aria-label={PRETRADE_FIGURES_TITLE_KO} className="mt-4 border-t border-line pt-3">
          <h3 className="text-sm font-semibold text-ink-2">{PRETRADE_FIGURES_TITLE_KO}</h3>
          <dl className="divide-y divide-line">
            {figures.map((f) => (
              <div key={f.key} className="flex items-start justify-between gap-4 py-2.5">
                <dt className="min-w-0 text-[15px] text-ink-2">{f.label}</dt>
                <dd className="num max-w-[60%] text-right">
                  <div className="text-[15px] font-semibold text-ink">{f.value}</div>
                  {f.note && <div className="text-[13px] text-ink-2">{f.note}</div>}
                </dd>
              </div>
            ))}
          </dl>
        </section>

        {notes.visible.length + notes.more.length > 0 && (
          <section aria-label={PRETRADE_BASIS_TITLE_KO} className="mt-4 border-t border-line pt-3">
            <h3 className="text-sm font-semibold text-ink-2">{PRETRADE_BASIS_TITLE_KO}</h3>
            <ul className="mt-1 space-y-1 text-[13px] leading-5 text-ink-2">
              {[...notes.visible, ...notes.more].map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </section>
        )}
      </Disclosure>

      <nav aria-label="다음에 할 일" className="flex flex-wrap gap-x-5 gap-y-2 text-[15px] font-semibold">
        <Link to="/transactions" className="text-ink underline underline-offset-2">
          {PRETRADE_RECORD_LINK_KO} ›
        </Link>
      </nav>
    </div>
  )
}
