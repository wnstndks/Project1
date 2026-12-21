import { useState, type FormEvent, type ReactNode } from 'react'

import type { CoachPolicy, CoachPolicyInput, Holding, RuleSettings } from '../api/client'
import {
  useCoachPolicy,
  useHoldings,
  useRuleSettings,
  useUpdateCoachPolicy,
  useUpdateRuleSettings,
} from '../api/hooks'
import { AUTH_TEXT } from '../lib/auth'
import {
  CASH_LABELS_KO,
  CASH_NOTE_KO,
  CASH_STALE_NOTE_KO,
  CASH_TARGET_HINT_KO,
  DEFAULTS_NOTE_KO,
  defaultsToForm as policyDefaultsToForm,
  formToPolicyPayload,
  POLICY_LABELS_KO,
  policyToForm,
  targetSum,
  type CashForm,
  type CoachForm,
  type PolicyForm,
} from '../lib/coach'
import { displaySymbol } from '../lib/format'
import {
  CRYPTO_KEYS,
  CRYPTO_LABELS,
  defaultsToForm as rulesDefaultsToForm,
  formToPayload,
  GLOBAL_LABELS,
  settingsToForm,
  SYMBOL_LABELS,
  SYMBOL_PCT_KEYS,
  type CryptoKey,
  type GlobalForm,
  type RuleForm,
  type SymbolForm,
} from '../lib/rules'
import { useDemoMode } from '../lib/session'
import { CASH_FIELDS_ID, FINE_TUNE_TEXT as T } from '../lib/standard'
import { Field } from './FormField'
import { ErrorBox, Skeleton } from './ui'

const BUTTON = 'rounded-lg bg-ink px-4 py-2 text-sm font-medium text-surface disabled:opacity-50'
const BUTTON_LINE = 'rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-hover'

/**
 * "세부 조정" of "내 기준" (plan N, principle 4: the one place the limits are changed). Two forms in
 * one fold, each saved with its own button through its own API: the stop-loss and buy-more rules
 * (`PUT /api/rules/settings`) and the weights, goal and cash (`PUT /api/coach/policy`). Nothing is
 * computed here: the backend checks the ranges and answers in Korean, and the forms only turn the
 * typed text into the request body (`lib/rules.ts`, `lib/coach.ts`).
 */
export function StandardFineTune() {
  return (
    <div className="space-y-8">
      <p className="text-[14px] leading-6 text-ink-2">{T.intro}</p>
      <RulesPart />
      <PolicyPart />
    </div>
  )
}

/** A titled group inside the fold; `h3` under the page's `h2`-sized fold summary. */
function Group({ id, title, note, children }: { id?: string; title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <fieldset id={id} className="space-y-3">
      <legend className="text-[16px] font-bold text-ink">{title}</legend>
      <div className="grid gap-4 sm:grid-cols-2">{children}</div>
      {note && <p className="text-[13px] leading-5 text-ink-2">{note}</p>}
    </fieldset>
  )
}

/** Save, reset, last saved and the outcome, shared by both forms. */
function SaveRow({ pending, onReset, resetHint, updatedAt, formError, error, saved, warnings, quiet }: {
  pending: boolean
  onReset: () => void
  resetHint: boolean
  updatedAt: string | null | undefined
  formError: string | null
  error: unknown
  saved: boolean
  warnings: string[]
  /** The "nothing to note" line when the save had no warnings. */
  quiet: string
}) {
  const demo = useDemoMode()
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={pending || demo} title={demo ? AUTH_TEXT.demoReadOnly : undefined} className={BUTTON}>
          {pending ? T.saving : T.save}
        </button>
        <button type="button" onClick={onReset} className={BUTTON_LINE}>
          {T.reset}
        </button>
        {resetHint && <span className="text-[13px] text-ink-2">{T.resetHint}</span>}
        {updatedAt && (
          <span className="num text-[13px] text-ink-2">
            {T.lastSaved} {new Date(updatedAt + 'Z').toLocaleString('ko-KR')}
          </span>
        )}
      </div>
      {demo && <p className="text-[13px] text-ink-2">{AUTH_TEXT.demoReadOnly}</p>}
      {formError && <ErrorBox error={formError} />}
      {error ? <ErrorBox error={error} /> : null}
      {saved && (
        <div role="status" className="rounded-lg bg-fill px-4 py-3 text-[14px]">
          <p className="font-semibold text-ink">{T.saved}</p>
          {warnings.length > 0 ? (
            <ul className="mt-1 list-inside list-disc text-ink-2">
              {warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-ink-2">{quiet}</p>
          )}
        </div>
      )}
    </div>
  )
}

// --- stop-loss and buy-more rules -------------------------------------------------------------------

function RulesPart() {
  const settings = useRuleSettings()
  const holdings = useHoldings()
  const update = useUpdateRuleSettings()
  return (
    <section aria-labelledby="fine-tune-rules" className="space-y-4">
      <h3 id="fine-tune-rules" className="text-[17px] font-bold text-ink">
        {T.rulesTitle}
      </h3>
      {settings.error ? (
        <ErrorBox error={settings.error} />
      ) : holdings.error ? (
        <ErrorBox error={holdings.error} />
      ) : !settings.data || !holdings.data ? (
        <Skeleton className="h-64" />
      ) : (
        <RulesForm
          // Remount on every save so the form shows exactly what was stored.
          key={settings.data.updated_at ?? 'defaults'}
          settings={settings.data}
          holdings={holdings.data}
          onSave={(body) => update.mutateAsync(body)}
          pending={update.isPending}
          saved={update.isSuccess ? update.data : undefined}
          error={update.error}
        />
      )}
    </section>
  )
}

/** The rule fields by what they are about, in the order a beginner reads them. */
const STOP_KEYS = ['cut_loss_pct', 'trailing_drop_pct', 'trailing_lookback_days'] as const
const TREND_KEYS = ['below_ma_days', 'ma_long', 'ma_short'] as const
const ADD_KEYS = ['add_step_pct', 'add_max_steps', 'target_weight_gap_pt'] as const
const INT_KEYS: ReadonlySet<string> = new Set(['trailing_lookback_days', 'below_ma_days', 'ma_long', 'ma_short', 'add_max_steps'])

function RulesForm({ settings, holdings, onSave, pending, saved, error }: {
  settings: RuleSettings
  holdings: Holding[]
  onSave: (body: ReturnType<typeof formToPayload>) => Promise<unknown>
  pending: boolean
  saved?: RuleSettings
  error: unknown
}) {
  const symbols = holdings.map((h) => h.symbol)
  const assetType = new Map(holdings.map((h) => [h.symbol, h.asset_type]))
  const [form, setForm] = useState<RuleForm>(() => settingsToForm(settings, symbols))
  const [formError, setFormError] = useState<string | null>(null)
  const [resetHint, setResetHint] = useState(false)

  const setGlobal = (key: keyof GlobalForm, value: string | boolean) =>
    setForm((f) => ({ ...f, global: { ...f.global, [key]: value } }))
  const setCrypto = (key: CryptoKey, value: string) => setForm((f) => ({ ...f, crypto: { ...f.crypto, [key]: value } }))
  const setSymbol = (symbol: string, key: keyof SymbolForm, value: string) =>
    setForm((f) => ({ ...f, targets: { ...f.targets, [symbol]: { ...f.targets[symbol], [key]: value } } }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    setResetHint(false)
    let body
    try {
      body = formToPayload(form)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err))
      return
    }
    try {
      await onSave(body)
    } catch {
      // The save row shows the backend's sentence.
    }
  }

  function reset() {
    setForm(rulesDefaultsToForm(settings, symbols))
    setFormError(null)
    setResetHint(true)
  }

  /** What a blank coin or per-holding field falls back to, shown as its placeholder. */
  const fallback = (symbol: string | null, key: CryptoKey): string => {
    const crypto = symbol !== null && assetType.get(symbol) === 'crypto'
    const c = form.crypto[key].trim()
    return crypto && c ? c : form.global[key]
  }

  const globalField = (key: (typeof STOP_KEYS | typeof TREND_KEYS | typeof ADD_KEYS)[number] | 'max_risk_pct') => (
    <Field
      key={key}
      label={GLOBAL_LABELS[key]}
      value={form.global[key]}
      onChange={(v) => setGlobal(key, v)}
      integer={INT_KEYS.has(key)}
    />
  )

  return (
    <form onSubmit={submit} className="space-y-6" aria-label={T.rulesTitle}>
      <Group title={T.stopGroup} note={T.stopNote}>
        {STOP_KEYS.map(globalField)}
      </Group>
      <Group title={T.trendGroup} note={T.trendNote}>
        {TREND_KEYS.map(globalField)}
      </Group>
      <Group title={T.addGroup} note={T.addNote}>
        {ADD_KEYS.map(globalField)}
        <label className="flex items-center gap-2 self-end text-sm sm:col-span-2">
          <input
            type="checkbox"
            checked={form.global.add_requires_above_ma_short}
            onChange={(e) => setGlobal('add_requires_above_ma_short', e.target.checked)}
            className="size-4 accent-[var(--accent)]"
          />
          <span className="text-ink-2">{GLOBAL_LABELS.add_requires_above_ma_short}</span>
        </label>
      </Group>
      <Group title={T.riskGroup} note={T.riskNote}>
        {globalField('max_risk_pct')}
      </Group>
      <Group title={T.cryptoGroup} note={T.cryptoNote}>
        {CRYPTO_KEYS.map((key) => (
          <Field
            key={key}
            label={CRYPTO_LABELS[key]}
            value={form.crypto[key]}
            onChange={(v) => setCrypto(key, v)}
            placeholder={`${T.blankUses} ${form.global[key] || '—'}`}
          />
        ))}
      </Group>

      <fieldset className="space-y-3">
        <legend className="text-[16px] font-bold text-ink">{T.symbolGroup}</legend>
        <p className="text-[13px] leading-5 text-ink-2">{T.symbolNote}</p>
        {Object.keys(form.targets).length === 0 ? (
          <p className="text-[14px] text-ink-2">{T.noHoldings}</p>
        ) : (
          <ul className="divide-y divide-line">
            {Object.entries(form.targets).map(([symbol, t]) => {
              const name = displaySymbol(symbol)
              return (
                <li key={symbol} className="py-4 first:pt-1" data-symbol-rules={symbol}>
                  <p className="text-[15px] font-bold text-ink">
                    {name}
                    {!assetType.has(symbol) && <span className="ml-1.5 text-[13px] font-normal text-ink-2">{T.notHeld}</span>}
                  </p>
                  <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {SYMBOL_PCT_KEYS.map((key) => (
                      <SymbolField
                        key={key}
                        symbol={name}
                        label={SYMBOL_LABELS[key]}
                        value={t[key]}
                        placeholder={key === 'target_weight_pct' ? T.none : fallback(symbol, key)}
                        onChange={(v) => setSymbol(symbol, key, v)}
                      />
                    ))}
                    <SymbolField
                      symbol={name}
                      label={SYMBOL_LABELS.add_max_steps}
                      value={t.add_max_steps}
                      placeholder={form.global.add_max_steps}
                      integer
                      onChange={(v) => setSymbol(symbol, 'add_max_steps', v)}
                    />
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </fieldset>

      <SaveRow
        pending={pending}
        onReset={reset}
        resetHint={resetHint}
        updatedAt={settings.updated_at}
        formError={formError}
        error={error}
        saved={saved !== undefined}
        warnings={saved?.warnings ?? []}
        quiet={T.rulesQuiet}
      />
    </form>
  )
}

/** One per-holding input: the visible label is the field, the spoken one names the holding too. */
function SymbolField({ symbol, label, value, placeholder, integer = false, onChange }: {
  symbol: string
  label: string
  value: string
  placeholder: string
  integer?: boolean
  onChange: (v: string) => void
}) {
  return (
    <label className="block text-[13px]">
      <span className="text-ink-2">{label}</span>
      <input
        aria-label={`${symbol} ${label}`}
        inputMode={integer ? 'numeric' : 'decimal'}
        className="num mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-accent"
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  )
}

// --- weights, goal and cash -------------------------------------------------------------------------

function PolicyPart() {
  const policy = useCoachPolicy()
  const update = useUpdateCoachPolicy()
  return (
    <section aria-labelledby="fine-tune-policy" className="space-y-4">
      <h3 id="fine-tune-policy" className="text-[17px] font-bold text-ink">
        {T.policyTitle}
      </h3>
      {policy.error ? (
        <ErrorBox error={policy.error} />
      ) : !policy.data ? (
        <Skeleton className="h-64" />
      ) : (
        <PolicyForm
          key={policy.data.updated_at ?? 'defaults'}
          data={policy.data}
          onSave={(body) => update.mutateAsync(body)}
          pending={update.isPending}
          saved={update.isSuccess ? update.data : undefined}
          error={update.error}
        />
      )}
    </section>
  )
}

const LIMIT_KEYS = ['max_position_weight_pct', 'max_crypto_weight_pct', 'drawdown_tolerance_pct', 'max_total_risk_pct', 'rebalance_band_pt'] as const
const TARGET_FIELDS = ['target_stock_pct', 'target_crypto_pct', 'target_cash_pct'] as const

function PolicyForm({ data, onSave, pending, saved, error }: {
  data: CoachPolicy
  onSave: (body: CoachPolicyInput) => Promise<unknown>
  pending: boolean
  saved?: CoachPolicy
  error: unknown
}) {
  const [form, setForm] = useState<CoachForm>(() => policyToForm(data))
  const [formError, setFormError] = useState<string | null>(null)
  const [resetHint, setResetHint] = useState(false)

  const setPolicy = (key: keyof PolicyForm, value: string) =>
    setForm((f) => ({ ...f, policy: { ...f.policy, [key]: value } }))
  const setCash = (key: keyof CashForm, value: string) => setForm((f) => ({ ...f, cash: { ...f.cash, [key]: value } }))

  const sum = targetSum(form.policy)
  const sumOk = sum !== null && Math.abs(sum - 100) <= 1e-6

  async function submit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    setResetHint(false)
    let body: CoachPolicyInput
    try {
      body = formToPolicyPayload(form)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err))
      return
    }
    try {
      await onSave(body)
    } catch {
      // The save row shows the backend's sentence.
    }
  }

  /** The defaults; the cash record is the user's data and stays. Nothing is stored until 저장. */
  function reset() {
    setForm(policyDefaultsToForm(data))
    setFormError(null)
    setResetHint(true)
  }

  return (
    <form onSubmit={submit} className="space-y-6" aria-label={T.policyTitle}>
      {data.stored_invalid ? (
        // The stored row could not be read: the defaults (and no cash) are filled in, and saving
        // replaces the row (ISSUE-092). The sentence is the server's.
        <p role="status" data-testid="policy-stored-invalid" className="rounded-lg bg-warn-soft px-4 py-3 text-[14px] text-ink">
          {data.stored_invalid_ko}
        </p>
      ) : (
        !data.policy_set && <p className="text-[13px] leading-5 text-ink-2">{DEFAULTS_NOTE_KO}</p>
      )}

      <Group title={T.limitGroup} note={T.limitNote}>
        {LIMIT_KEYS.map((key) => (
          <Field key={key} label={POLICY_LABELS_KO[key]} value={form.policy[key]} onChange={(v) => setPolicy(key, v)} />
        ))}
      </Group>

      <fieldset className="space-y-3">
        <legend className="text-[16px] font-bold text-ink">{T.targetGroup}</legend>
        <div className="grid gap-4 sm:grid-cols-3">
          {TARGET_FIELDS.map((key) => (
            <Field
              key={key}
              label={POLICY_LABELS_KO[key]}
              value={form.policy[key]}
              onChange={(v) => setPolicy(key, v)}
              // 0 is "no cash target", not "hold no cash" (ISSUE-109).
              hint={key === 'target_cash_pct' ? CASH_TARGET_HINT_KO : undefined}
            />
          ))}
        </div>
        <p className={`num text-[14px] ${sumOk ? 'text-ink-2' : 'text-warn'}`} aria-live="polite">
          {T.sum} {sum === null ? '—' : `${Math.round(sum * 1e6) / 1e6}%`} {sumOk ? '' : T.sumMust}
        </p>
        <p className="text-[13px] leading-5 text-ink-2">{T.targetNote}</p>
      </fieldset>

      <Group title={T.goalGroup} note={T.goalNote}>
        <Field
          label={POLICY_LABELS_KO.goal_manwon}
          value={form.policy.goal_manwon}
          onChange={(v) => setPolicy('goal_manwon', v)}
          placeholder={T.goalBlank}
          hint={T.manwonHint}
        />
        <Field label={POLICY_LABELS_KO.goal_date} type="date" value={form.policy.goal_date} onChange={(v) => setPolicy('goal_date', v)} />
        <Field
          label={POLICY_LABELS_KO.monthly_manwon}
          value={form.policy.monthly_manwon}
          onChange={(v) => setPolicy('monthly_manwon', v)}
          placeholder="0"
        />
      </Group>

      <Group
        id={CASH_FIELDS_ID}
        title={T.cashGroup}
        note={
          <>
            {CASH_NOTE_KO}
            {data.cash_stale && <span className="mt-1 block text-warn">{CASH_STALE_NOTE_KO}</span>}
          </>
        }
      >
        <Field label={CASH_LABELS_KO.krw} value={form.cash.krw} onChange={(v) => setCash('krw', v)} placeholder="0" />
        <Field label={CASH_LABELS_KO.usd} value={form.cash.usd} onChange={(v) => setCash('usd', v)} placeholder="0" />
        <Field label={CASH_LABELS_KO.as_of} type="date" value={form.cash.as_of} onChange={(v) => setCash('as_of', v)} />
      </Group>

      <SaveRow
        pending={pending}
        onReset={reset}
        resetHint={resetHint}
        updatedAt={data.updated_at}
        formError={formError}
        error={error}
        saved={saved !== undefined}
        warnings={saved?.warnings ?? []}
        quiet={T.policyQuiet}
      />
    </form>
  )
}
