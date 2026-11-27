import { useEffect, useRef, useState, type DragEvent, type FormEvent, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import type { AssetType, Currency, ImportPreview, ImportPreviewRow, ImportStatus } from '../api/client'
import {
  useCommitImport,
  useImportStatus,
  useManualImport,
  usePreviewScreenshots,
  useSupportedCrypto,
} from '../api/hooks'
import { Card, CARD_BLEED, CARD_PX, ErrorBox, Muted, SegmentedControl } from '../components/ui'
import { AUTH_TEXT } from '../lib/auth'
import { displaySymbol, formatKrw, formatQty, isoDate } from '../lib/format'
import {
  DATE_ESTIMATES,
  DATE_GROUP_ORDER,
  dateQuestion,
  datePickReason,
  estimatedDate,
  IMPORT_DATE_TEXT,
  isEstimate,
  type DateEstimate,
  type DateGroup,
} from '../lib/importDates'
import { IMPORT_TEXT } from '../lib/importPage'
import { useDemoMode, useGuestRoom } from '../lib/session'
import { WELCOME_PATH } from '../lib/welcome'

const MAX_FILES = 5

// Preview URLs are created when a file is added and revoked when it is removed, not in an
// effect: StrictMode re-runs effects and would revoke a URL that is still on screen.
type Picked = { file: File; url: string }

type EditableRow = {
  include: boolean
  name: string
  asset_type: AssetType
  symbol: string
  quantity: string
  currency: Currency
  price: string
  fx_rate: string
  source: ImportPreviewRow
}

function toEditable(r: ImportPreviewRow): EditableRow {
  // The screenshot (or the typed-in quantity) shows TOTAL holdings. For a symbol already held,
  // only the extra units are recorded (at the price that keeps the average cost equal to the
  // screenshot's), so a re-upload never double counts. Rows held in the same or a smaller
  // amount start unticked, and so does a row whose price the backend doubts (`warning`): the
  // user confirms it first.
  const delta = r.diff === 'different' && r.delta_quantity != null && r.delta_price != null
  return {
    include: r.status === 'ok' && (r.diff === 'new' || delta) && !r.warning,
    name: r.name,
    asset_type: r.asset_type,
    symbol: r.symbol ? displaySymbol(r.symbol) : '',
    quantity: String((delta ? r.delta_quantity : r.quantity) ?? ''),
    currency: r.currency,
    price: String((delta ? r.delta_price : r.avg_price) ?? ''),
    fx_rate: r.implied_fx != null ? String(r.implied_fx) : '',
    source: r,
  }
}

/**
 * The won purchase amount to send with a row, so the server can keep it exact on a past date:
 * only for a dollar row whose price the preview derived from that amount at today's rate (a
 * Toss-style screen), with no rate of its own, recorded as the whole row (not the extra units of
 * a symbol already held), and with the quantity and price left as previewed. Anything the user
 * changed is sent as typed. The server re-derives price and rate at the trade date (ISSUE-069).
 */
function wonCostToKeep(r: EditableRow): string | null {
  const s = r.source
  if (r.currency !== 'USD' || !s.price_estimated || s.cost_krw == null || s.implied_fx != null) return null
  if (r.fx_rate.trim() !== '' || s.diff === 'different') return null
  if (r.quantity !== String(s.quantity ?? '') || r.price !== String(s.avg_price ?? '')) return null
  return String(s.cost_krw)
}

/**
 * Rows are keyed by the resolved symbol: adding a symbol again, or recognizing a screenshot that
 * shows one already typed in, replaces the earlier row instead of listing it twice. Rows whose
 * ticker could not be resolved have no key and are appended.
 */
function merge(prev: EditableRow[], added: EditableRow[]): EditableRow[] {
  const out = [...prev]
  for (const row of added) {
    const key = row.source.symbol
    const i = key ? out.findIndex((r) => r.source.symbol === key) : -1
    if (i >= 0) out[i] = row
    else out.push(row)
  }
  return out
}

export function Import() {
  const status = useImportStatus()
  const [files, setFiles] = useState<Picked[]>([])
  const preview = usePreviewScreenshots()
  const commit = useCommitImport()
  // The read-only demo neither reads screenshots nor records anything.
  const demo = useDemoMode()
  // A guest room (D-038) works like the owner's instance; only two sentences differ, because the
  // guest's photo is read on the room owner's PC and the guest cannot set the reader up.
  const guest = useGuestRoom()
  const navigate = useNavigate()
  const { hash } = useLocation()
  const manualRef = useRef<HTMLDivElement>(null)
  // The router does not scroll to a hash itself; `#manual` comes from the home start card.
  useEffect(() => {
    if (hash === '#manual') manualRef.current?.scrollIntoView({ block: 'start' })
  }, [hash])
  const [rows, setRows] = useState<EditableRow[]>([])
  const [today] = useState(() => isoDate(new Date()))
  // "대략 언제 샀어요?", asked per group (stocks, coins). No default: "모름(오늘)" is picked like
  // any other answer, and 기록하기 waits until every group in the batch has one.
  const [dates, setDates] = useState<Record<DateGroup, DatePick>>({ stock: NO_PICK, crypto: NO_PICK })
  const [created, setCreated] = useState<number | null>(null)

  const setPick = (group: DateGroup, pick: DatePick) => setDates((d) => ({ ...d, [group]: pick }))

  const addFiles = (list: FileList | null) => {
    if (!list) return
    const room = MAX_FILES - files.length
    const picked = Array.from(list)
      .filter((f) => f.type.startsWith('image/'))
      .slice(0, Math.max(room, 0))
      .map((file) => ({ file, url: URL.createObjectURL(file) }))
    setFiles((prev) => [...prev, ...picked])
  }

  const removeFile = (i: number) =>
    setFiles((prev) => {
      URL.revokeObjectURL(prev[i].url)
      return prev.filter((_, j) => j !== i)
    })

  const clearFiles = () =>
    setFiles((prev) => {
      prev.forEach((p) => URL.revokeObjectURL(p.url))
      return []
    })

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    addFiles(e.dataTransfer.files)
  }

  const recognize = () =>
    preview.mutate(files.map((p) => p.file), {
      onSuccess: (data: ImportPreview) => {
        // A new reading replaces the earlier screenshot rows; rows typed in by hand stay.
        setRows((prev) => merge(prev.filter((r) => r.source.origin === 'manual'), data.rows.map(toEditable)))
        setCreated(null)
      },
    })

  const addManual = (added: ImportPreviewRow[]) => {
    setRows((prev) => merge(prev, added.map(toEditable)))
    setCreated(null)
  }

  const update = (i: number, patch: Partial<EditableRow>) =>
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  const selected = rows.filter((r) => r.include)
  // The groups asked about: those with a ticked row (or, before any is ticked, any row).
  const asked = DATE_GROUP_ORDER.filter((g) => (selected.length > 0 ? selected : rows).some((r) => r.asset_type === g))
  const mixed = asked.length > 1
  const missing = asked.filter((g) => dates[g].date === '')
  const reason = selected.length > 0 ? datePickReason(missing, mixed) : undefined

  /**
   * One request, all or nothing: every row carries its own group's date and whether it was a rough
   * pick (the server takes a date per row). The request-level date is only the server's fallback
   * for a row without one; every row here has its own. On an error nothing was written and every
   * row stays on screen.
   */
  const submit = () => {
    const first = dates[asked[0]]
    commit.mutate(
      {
        trade_date: first.date,
        date_estimated: isEstimate(first.estimate),
        rows: selected.map((r) => {
          const pick = dates[r.asset_type as DateGroup]
          return {
            asset_type: r.asset_type,
            symbol: r.symbol,
            quantity: r.quantity,
            currency: r.currency,
            price: r.price,
            fx_rate: r.currency === 'KRW' ? null : r.fx_rate || null,
            cost_krw: wonCostToKeep(r),
            trade_date: pick.date,
            date_estimated: isEstimate(pick.estimate),
          }
        }),
      },
      {
        onSuccess: (res) => {
          setRows((rs) => rs.filter((r) => !selected.includes(r)))
          setCreated(res.created)
          clearFiles()
          // Straight to the summary of what was just put in, instead of staying on this form.
          navigate(WELCOME_PATH)
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{IMPORT_TEXT.title}</h1>
        <p className="mt-2 text-[15px] leading-6 font-semibold text-ink" data-testid="import-trust">
          {IMPORT_TEXT.trust}
        </p>
        <p className="mt-1 text-[14px] leading-6 text-ink-2">{IMPORT_TEXT.intro}</p>
        {demo && (
          <p role="status" className="mt-2 text-sm font-medium text-ink">
            {AUTH_TEXT.demoReadOnly}
          </p>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="1. 스크린샷 선택">
          {status.data && !status.data.configured ? (
            guest ? (
              // No setup steps and no server message: they are about a PC the guest cannot reach.
              <p className="text-sm text-ink-2">{AUTH_TEXT.guestReaderUnavailable}</p>
            ) : (
              <SetupNeeded status={status.data} />
            )
          ) : (
            <>
              <label
                onDragOver={(e) => e.preventDefault()}
                onDrop={onDrop}
                className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-line px-6 py-10 text-center hover:bg-hover focus-within:ring-2 focus-within:ring-accent"
              >
                <span className="text-[15px] font-medium">{IMPORT_TEXT.pick}</span>
                <span className="mt-1 text-[13px] text-muted">{IMPORT_TEXT.pickHint}</span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  multiple
                  className="sr-only"
                  onChange={(e) => {
                    addFiles(e.target.files)
                    e.target.value = ''
                  }}
                />
              </label>

              {files.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-3">
                  {files.map((p, i) => (
                    <Thumbnail key={p.url} name={p.file.name} url={p.url} onRemove={() => removeFile(i)} />
                  ))}
                </div>
              )}

              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={files.length === 0 || preview.isPending || demo}
                  title={demo ? AUTH_TEXT.demoReadOnly : undefined}
                  onClick={recognize}
                  className="rounded-lg bg-ink px-4 py-2 text-sm font-medium text-surface disabled:opacity-50"
                >
                  {preview.isPending ? '읽는 중… (처음엔 30초 정도)' : '보유 종목 읽기'}
                </button>
                {/* Who reads the picture, without a model name. The owner's line ("이 PC… 밖으로
                    보내지 않아요") would be false for a guest: their photo travels to the room owner's PC. */}
                <span className="text-[13px] text-muted">
                  {status.data?.engine === 'claude'
                    ? IMPORT_TEXT.readerClaude
                    : status.data?.engine === 'ollama'
                      ? guest
                        ? AUTH_TEXT.guestReaderLine
                        : IMPORT_TEXT.readerLocal
                      : IMPORT_TEXT.readerDemo}
                </span>
              </div>
              {preview.error && (
                <div className="mt-3">
                  <ErrorBox error={preview.error} />
                </div>
              )}
            </>
          )}
        </Card>

        {/* `#manual`: the home start card's "직접 입력" opens the page here. */}
        <div id="manual" ref={manualRef} className="scroll-mt-4">
          <Card title="또는 직접 입력">
            <ManualEntry onAdd={addManual} />
          </Card>
        </div>
      </div>

      {preview.data && rows.length === 0 && created === null && !preview.isPending && (
        <Card>
          <Muted>보유 종목을 찾지 못했습니다. 잔고 화면이 잘 보이게 다시 캡처하거나 직접 입력해 주세요.</Muted>
        </Card>
      )}

      {rows.length > 0 && (
        <Card
          title={`${IMPORT_TEXT.reviewTitle}${preview.data?.broker ? ` · ${preview.data.broker}` : ''}`}
        >
          {/* One card per row at every width: the fields wrap instead of a wide table that
              scrolled sideways on a phone (persona review). */}
          <ul className={`${CARD_BLEED} divide-y divide-line border-y border-line`} aria-label={IMPORT_TEXT.reviewTitle}>
            {rows.map((r, i) => (
              <ReviewRow key={i} row={r} onChange={(patch) => update(i, patch)} />
            ))}
          </ul>

          {/* A screenshot has no buy date: asked per group, a mixed batch once for stocks and
              once for coins. */}
          <div className="mt-5 space-y-5">
            {asked.map((group) => (
              <DateQuestion
                key={group}
                group={group}
                mixed={mixed}
                today={today}
                pick={dates[group]}
                onPick={(pick) => setPick(group, pick)}
              />
            ))}
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <button
              type="button"
              disabled={selected.length === 0 || commit.isPending || demo || missing.length > 0}
              title={demo ? AUTH_TEXT.demoReadOnly : undefined}
              aria-describedby={reason ? 'import-commit-reason' : undefined}
              onClick={submit}
              className="min-h-11 rounded-xl bg-ink px-5 text-[15px] font-semibold text-surface disabled:opacity-50"
            >
              {IMPORT_TEXT.commit(selected.length)}
            </button>
            {reason && (
              <p id="import-commit-reason" className="text-[14px] text-ink-2">
                {reason}
              </p>
            )}
          </div>
          <p className="mt-2 text-[13px] text-muted">
            매입 환율이나 원화 매입금액이 있으면 원화 원금은 그 값을 그대로 지키고, 없으면 기록한 날짜의 환율로
            계산합니다. 기록한 내용은 거래 내역에서 수정·삭제할 수 있습니다.
          </p>
          {commit.error && (
            <div className="mt-3">
              <ErrorBox error={commit.error} />
            </div>
          )}
        </Card>
      )}
    </div>
  )
}

type ManualState = {
  asset_type: AssetType
  symbol: string
  quantity: string
  price: string
  currency: Currency
}

const emptyManual = (): ManualState => ({
  asset_type: 'stock',
  symbol: '',
  quantity: '',
  price: '',
  currency: 'USD',
})

const inputClass =
  'w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-accent'

/**
 * Type a holding in instead of photographing it. The backend turns it into the same preview
 * row a screenshot would give (ticker check, difference from current holdings, price doubts),
 * filling a missing average price with the current one, and the row joins the review table.
 */
function ManualEntry({ onAdd }: { onAdd: (rows: ImportPreviewRow[]) => void }) {
  const crypto = useSupportedCrypto()
  const manual = useManualImport()
  const demo = useDemoMode()
  const [form, setForm] = useState<ManualState>(emptyManual)
  const set = <K extends keyof ManualState>(key: K, value: ManualState[K]) =>
    setForm((f) => ({ ...f, [key]: value }))

  const submit = (e: FormEvent) => {
    e.preventDefault()
    // Numbers stay strings so the backend parses them as exact decimals.
    manual.mutate(
      {
        rows: [
          {
            asset_type: form.asset_type,
            symbol: form.symbol.trim(),
            quantity: form.quantity.trim(),
            avg_price: form.price.trim() || null,
            currency: form.currency,
          },
        ],
      },
      {
        onSuccess: (data) => {
          onAdd(data.rows)
          // Keep the asset type and currency for the next entry; clear the rest.
          setForm((f) => ({ ...emptyManual(), asset_type: f.asset_type, currency: f.currency }))
        },
      },
    )
  }

  const isCrypto = form.asset_type === 'crypto'
  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm text-ink-2">
        스크린샷 없이 종목과 수량만 적어도 같은 확인 표에 올라갑니다. 평균단가를 비우면 현재가로 채우고 그렇게
        표시합니다.
      </p>
      <div className="flex flex-wrap gap-3">
        <SegmentedControl
          label="자산 종류"
          value={form.asset_type}
          // Coins default to won (bought on Upbit/Bithumb); stocks are always USD.
          onChange={(v) =>
            setForm((f) => ({ ...f, asset_type: v, symbol: '', currency: v === 'crypto' ? 'KRW' : 'USD' }))
          }
          options={[
            { value: 'stock', label: '주식' },
            { value: 'crypto', label: '코인' },
          ]}
        />
        {isCrypto && (
          <SegmentedControl
            label="거래 통화"
            value={form.currency}
            onChange={(v) => set('currency', v)}
            options={[
              { value: 'KRW', label: '원화 (업비트·빗썸)' },
              { value: 'USD', label: '달러 (해외 거래소)' },
            ]}
          />
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={isCrypto ? '코인' : '티커'}>
          {isCrypto ? (
            <select
              required
              className={inputClass}
              value={form.symbol}
              onChange={(e) => set('symbol', e.target.value)}
            >
              <option value="">선택</option>
              {crypto.data?.map((c) => (
                <option key={c.symbol} value={c.symbol}>
                  {displaySymbol(c.symbol)} · {c.name}
                </option>
              ))}
            </select>
          ) : (
            <input
              required
              className={`${inputClass} uppercase`}
              placeholder="AAPL"
              value={form.symbol}
              onChange={(e) => set('symbol', e.target.value.toUpperCase())}
            />
          )}
        </Field>
        <Field label="수량">
          <input
            required
            inputMode="decimal"
            className={`${inputClass} num`}
            placeholder={isCrypto ? '0.05' : '10'}
            value={form.quantity}
            onChange={(e) => set('quantity', e.target.value)}
          />
        </Field>
        <Field label={`평균단가 (${form.currency}, 선택)`}>
          <input
            inputMode="decimal"
            className={`${inputClass} num`}
            placeholder="비우면 현재가"
            value={form.price}
            onChange={(e) => set('price', e.target.value)}
          />
        </Field>
      </div>
      {!isCrypto && <p className="text-[13px] text-muted">주식은 달러(USD)로 기록합니다.</p>}
      {manual.error && <ErrorBox error={manual.error} />}
      <button
        type="submit"
        disabled={manual.isPending || demo}
        title={demo ? AUTH_TEXT.demoReadOnly : undefined}
        className="rounded-lg bg-ink px-4 py-2 text-sm font-medium text-surface disabled:opacity-50"
      >
        {manual.isPending ? '확인 중…' : '목록에 추가'}
      </button>
    </form>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[13px] text-muted">{label}</span>
      {children}
    </label>
  )
}

/**
 * The screenshot reader is not configured: say how to set it up. Typing holdings in still works.
 * Neither case shows the server's own message (`status.problem`): it names a settings variable or
 * an address, which no screen shows (plan L §7, ISSUE-077). One plain line each, and the steps
 * below say what to do.
 */
const SETUP_LINE_KO = {
  ollama: '이 PC의 사진 읽기 프로그램에 아직 연결하지 못했어요.',
  key: '사진을 읽을 Anthropic API 키가 아직 설정되지 않았어요.',
} as const

function SetupNeeded({ status }: { status: ImportStatus }) {
  const ollama = status.engine === 'ollama'
  return (
    <div className="space-y-2 text-sm text-ink-2">
      <p className="font-medium text-ink">스크린샷 읽기 준비 필요</p>
      <p>{ollama ? SETUP_LINE_KO.ollama : SETUP_LINE_KO.key}</p>
      {ollama ? (
        <ol className="list-decimal space-y-1 pl-5">
          <li>시작 메뉴에서 Ollama 앱을 실행합니다(무료, 내 PC에서 동작).</li>
          <li>
            처음 한 번은 터미널에서{' '}
            <code className="rounded bg-hover px-1">ollama pull {status.model}</code>을 실행해 모델을
            받습니다(약 6GB).
          </li>
          <li>이 페이지를 새로고침합니다.</li>
        </ol>
      ) : (
        <ol className="list-decimal space-y-1 pl-5">
          <li>
            <code className="rounded bg-hover px-1">backend/.env</code> 파일에 Anthropic API 키를 넣습니다(넣을 자리는{' '}
            <code className="rounded bg-hover px-1">.env.example</code>에 적혀 있어요).
          </li>
          <li>백엔드 서버를 다시 시작합니다.</li>
        </ol>
      )}
      <p className="text-[13px] text-muted">그동안은 '또는 직접 입력'에서 종목을 넣을 수 있습니다.</p>
    </div>
  )
}

function RowStatus({ row }: { row: ImportPreviewRow }) {
  // Something to check, in the amber of "단가 확인" (red is kept for gains only).
  if (row.status !== 'ok')
    return <span className="rounded-md bg-warn-soft px-1.5 py-0.5 text-warn" data-tone="warn">{row.message}</span>
  // `ok` rows can still carry a doubt (`warning`: two readings disagree) or a note (`message`:
  // how the price was derived). The derivation note sits by the price when it was estimated.
  const confidence = (
    <>
      {row.warning && (
        <div className="max-w-72 rounded-md bg-warn-soft px-1.5 py-0.5 text-warn" data-tone="warn">
          확인 필요: {row.warning}
        </div>
      )}
      {row.message && !row.price_estimated && <div className="max-w-72 text-ink-2">{row.message}</div>}
      {row.confidence === 'low' && <div className="text-muted">인식 불확실 · 값을 확인하세요</div>}
    </>
  )
  if (row.diff === 'same')
    return (
      <>
        <span className="text-ink-2">이미 같은 수량 보유</span>
        {confidence}
      </>
    )
  if (row.diff === 'different')
    return (
      <>
        <span className="text-ink-2">
          {row.delta_quantity != null && row.delta_price != null
            ? `현재 ${formatQty(row.current_quantity ?? 0)} → 입력 ${formatQty(row.quantity ?? 0)}: 차이 ${formatQty(row.delta_quantity)}만 매수로 기록`
            : (row.quantity ?? 0) > (row.current_quantity ?? 0)
              ? `현재 ${formatQty(row.current_quantity ?? 0)} 보유. 늘어난 수량의 매입가를 계산할 수 없어 자동 기록하지 않습니다. 거래 내역에서 직접 입력하세요`
              : `입력 수량이 현재(${formatQty(row.current_quantity ?? 0)})보다 적습니다. 매도는 거래 내역에서 직접 기록하세요`}
        </span>
        {confidence}
      </>
    )
  return (
    <>
      <span className="text-ink">신규</span>
      {confidence}
    </>
  )
}

/**
 * One row of the review as a card: the tick and the name, then the fields under their names
 * (two to a line on a phone, four from `lg`), then what the server said about it. The field
 * names are visible text; each input's accessible name carries the row's name too
 * (`AAPL 수량`), so the manual form's "티커"/"수량" stay unique.
 */
function ReviewRow({ row: r, onChange }: { row: EditableRow; onChange: (patch: Partial<EditableRow>) => void }) {
  return (
    <li className={`${CARD_PX} py-3`}>
      <label className="flex min-h-9 items-start gap-3">
        <input
          type="checkbox"
          aria-label={`${r.name} 가져오기`}
          checked={r.include}
          onChange={(e) => onChange({ include: e.target.checked })}
          className="mt-1 size-4 shrink-0"
        />
        <span className="min-w-0">
          <span className="block text-[15px] font-semibold break-words text-ink">{r.name}</span>
          <span className="block text-[13px] text-ink-2">
            {r.asset_type === 'crypto' ? '코인' : '주식'}
            {r.source.origin === 'manual' && ' · 직접 입력'}
          </span>
        </span>
      </label>
      <div className="num mt-2 grid grid-cols-2 gap-x-3 gap-y-2 pl-7 lg:grid-cols-4">
        <ReviewField name="티커" label={`${r.name} 티커`} value={r.symbol} onChange={(v) => onChange({ symbol: v.toUpperCase() })}>
          {r.source.ticker_guessed && r.source.symbol && <FieldNote>이름으로 추정 · 확인 필요</FieldNote>}
        </ReviewField>
        <ReviewField name="수량" label={`${r.name} 수량`} value={r.quantity} onChange={(v) => onChange({ quantity: v })} />
        <ReviewField
          name={`평균단가 (${r.currency})`}
          label={`${r.name} 평균단가`}
          value={r.price}
          onChange={(v) => onChange({ price: v })}
        >
          {r.source.price_estimated && (
            // The backend says how it got the price (market value - P&L, cost / rate, the current
            // price for a typed-in row without one, ...).
            <FieldNote>{r.source.message ?? '원화 매입금액÷오늘 환율로 추정'}</FieldNote>
          )}
        </ReviewField>
        {r.currency === 'KRW' ? (
          <div className="min-w-0">
            <span className="block text-[13px] text-ink-2">매입 환율</span>
            <span className="block py-1.5 text-[13px] text-muted">원화 거래</span>
            {r.source.cost_krw != null && <FieldNote>매입 {formatKrw(r.source.cost_krw)}</FieldNote>}
          </div>
        ) : (
          <ReviewField
            name="매입 환율"
            label={`${r.name} 매입 환율`}
            value={r.fx_rate}
            placeholder="자동"
            onChange={(v) => onChange({ fx_rate: v })}
          >
            {r.source.cost_krw != null && <FieldNote>매입 {formatKrw(r.source.cost_krw)}</FieldNote>}
          </ReviewField>
        )}
      </div>
      <div className="mt-2 pl-7 text-[13px] leading-5">
        <span className="text-ink-2">확인 상태 · </span>
        <RowStatus row={r.source} />
      </div>
    </li>
  )
}

function ReviewField({ name, label, value, onChange, placeholder, children }: {
  /** The visible field name. */
  name: string
  /** The input's accessible name, with the row's name. */
  label: string
  value: string
  onChange: (v: string) => void
  placeholder?: string
  children?: ReactNode
}) {
  return (
    <div className="min-w-0">
      <span aria-hidden="true" className="block text-[13px] text-ink-2">
        {name}
      </span>
      <input
        aria-label={label}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="w-full min-w-0 rounded-md border border-line bg-surface px-2 py-1.5 text-[15px] outline-none focus:border-accent"
      />
      {children}
    </div>
  )
}

function FieldNote({ children }: { children: ReactNode }) {
  return <span className="mt-1 block text-[13px] leading-5 break-words text-muted">{children}</span>
}

/** A picked date: the rough pick (null once an exact date is typed) and the date it stands for. */
type DatePick = { estimate: DateEstimate | null; date: string }
const NO_PICK: DatePick = { estimate: null, date: '' }

/**
 * "대략 언제 샀어요?" for one group: five chips (none picked at first; "모름(오늘)" is one of
 * them) and an exact date for whoever knows it.
 */
function DateQuestion({ group, mixed, today, pick, onPick }: {
  group: DateGroup
  mixed: boolean
  today: string
  pick: DatePick
  onPick: (pick: DatePick) => void
}) {
  const id = `import-when-${group}`
  return (
    <div role="group" aria-labelledby={id}>
      <h3 id={id} className="text-[15px] font-semibold text-ink">
        {dateQuestion(group, mixed)}
      </h3>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {DATE_ESTIMATES.map((e) => (
          <button
            key={e.value}
            type="button"
            aria-pressed={pick.estimate === e.value}
            onClick={() => onPick({ estimate: e.value, date: estimatedDate(e.value) })}
            className={`min-h-10 rounded-full px-3.5 text-[14px] font-semibold focus-visible:outline-2 focus-visible:outline-accent ${
              pick.estimate === e.value ? 'bg-ink text-surface' : 'bg-fill text-ink-2 hover:text-ink'
            }`}
          >
            {e.label}
          </button>
        ))}
      </div>
      <p className="mt-2 text-[13px] text-ink-2">{IMPORT_DATE_TEXT.hint}</p>
      <label className="mt-3 block">
        <span className="mb-1 block text-[13px] text-ink-2">
          {IMPORT_DATE_TEXT.exact} · {IMPORT_DATE_TEXT.exactHint}
        </span>
        <input
          type="date"
          max={today}
          value={pick.estimate === null ? pick.date : ''}
          onChange={(e) => onPick({ estimate: null, date: e.target.value })}
          className="rounded-lg border border-line bg-surface px-3 py-2 text-[15px]"
        />
      </label>
    </div>
  )
}

function Thumbnail({ name, url, onRemove }: { name: string; url: string; onRemove: () => void }) {
  return (
    <div className="relative">
      <img src={url} alt={name} className="h-28 w-20 rounded-lg border border-line object-cover" />
      <button
        type="button"
        aria-label={`${name} 제거`}
        onClick={onRemove}
        className="absolute -top-2 -right-2 size-6 rounded-full border border-line bg-surface text-xs"
      >
        ✕
      </button>
    </div>
  )
}
