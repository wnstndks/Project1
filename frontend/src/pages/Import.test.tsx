import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession, ImportCommit, ImportPreview, ImportPreviewRow, ImportStatus, ManualImport } from '../api/client'
import { IMPORTED_STATE_KEY } from '../lib/home'
import { estimatedDate } from '../lib/importDates'
import { SessionProvider } from '../lib/session'
import { Import } from './Import'

type MutateOptions = { onSuccess?: (data: ImportPreview) => void }

const ready: ImportStatus = { configured: true, engine: 'fake', model: 'demo', problem: null }
const state: { status: ImportStatus } = { status: ready }
/** Fields the next preview's rows take over (a doubt, a refused row); reset per test. */
const rowOver: { over: Partial<ImportPreviewRow> | null } = { over: null }

// What the backend answers for a typed-in row: the resolved symbol, and the current price
// (marked as such) when none was given. Synthetic values only.
function previewFor(data: ManualImport): ImportPreview {
  return {
    broker: null,
    rows: data.rows.map((r): ImportPreviewRow => {
      const base = String(r.symbol).replace(/-USD$/, '')
      const symbol = r.asset_type === 'crypto' ? `${base}-USD` : base
      const filled = r.avg_price == null
      return {
        name: symbol === 'BTC-USD' ? 'Bitcoin' : symbol,
        symbol,
        asset_type: r.asset_type,
        quantity: Number(r.quantity),
        currency: r.currency ?? 'USD',
        avg_price: filled ? 123.45 : Number(r.avg_price),
        cost_krw: null,
        implied_fx: null,
        price_estimated: filled,
        ticker_guessed: false,
        confidence: 'high',
        status: 'ok',
        message: filled ? '평균단가를 입력하지 않아 현재가로 채웠어요.' : null,
        warning: null,
        current_quantity: null,
        diff: 'new',
        delta_quantity: null,
        delta_price: null,
        origin: 'manual',
        ...(rowOver.over ?? {}),
      }
    }),
  }
}

const manualMutate = vi.fn((data: ManualImport, opts?: MutateOptions) => opts?.onSuccess?.(previewFor(data)))
/** The one commit request; with `fail` set the server refuses it whole and writes nothing. */
const commits = vi.hoisted(() => ({ fail: false }))
const commitMutate = vi.fn((data: ImportCommit, opts?: { onSuccess?: (res: { created: number }) => void }) => {
  if (!commits.fail) opts?.onSuccess?.({ created: data.rows.length })
})

vi.mock('../api/hooks', () => ({
  useImportStatus: () => ({ data: state.status }),
  usePreviewScreenshots: () => ({ mutate: vi.fn(), isPending: false, data: undefined, error: null }),
  useCommitImport: () => ({ mutate: commitMutate, isPending: false, error: commits.fail ? new Error('기록하지 못했어요') : null }),
  useManualImport: () => ({ mutate: manualMutate, isPending: false, error: null }),
  useSupportedCrypto: () => ({
    data: [
      { symbol: 'BTC-USD', name: 'Bitcoin', asset_type: 'crypto' },
      { symbol: 'ETH-USD', name: 'Ethereum', asset_type: 'crypto' },
    ],
  }),
}))

// Session payloads as the server sends them. A guest room is writable and behind the login.
const mine: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: false }
const room: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: true }

const renderPage = (session?: AuthSession) =>
  render(
    <MemoryRouter>
      {session ? (
        <SessionProvider value={session}>
          <Import />
        </SessionProvider>
      ) : (
        <Import />
      )}
    </MemoryRouter>,
  )

const submitManual = () =>
  fireEvent.submit(screen.getByRole('button', { name: '목록에 추가' }).closest('form')!)

const addStock = (symbol: string, quantity: string, price = '') => {
  fireEvent.change(screen.getByLabelText('티커'), { target: { value: symbol } })
  fireEvent.change(screen.getByLabelText('수량'), { target: { value: quantity } })
  fireEvent.change(screen.getByPlaceholderText('비우면 현재가'), { target: { value: price } })
  submitManual()
}

describe('Import page: typing holdings in', () => {
  beforeEach(() => {
    manualMutate.mockClear()
    state.status = ready
    rowOver.over = null
  })
  afterEach(cleanup)

  it('marks a doubt and a refused row in the amber of things to check, never the gain red', () => {
    rowOver.over = { warning: '두 값이 달라요: 100 / 1,000' }
    renderPage()
    addStock('AAA', '1', '100')
    const doubt = screen.getByText(/확인 필요: 두 값이 달라요/)
    expect(doubt).toHaveClass('bg-warn-soft', 'text-warn')
    cleanup()
    rowOver.over = { status: 'invalid', message: '단가를 읽지 못했어요' }
    renderPage()
    addStock('BBB', '1', '100')
    const refused = screen.getByText('단가를 읽지 못했어요')
    expect(refused).toHaveClass('bg-warn-soft', 'text-warn')
    expect(document.querySelector('[class*="danger"], [class*="text-gain"]')).toBeNull()
  })

  it('adds a typed-in stock to the review table, ticked, and notes the filled-in price', () => {
    renderPage()
    expect(screen.getByRole('heading', { name: '보유 종목 가져오기' })).toBeInTheDocument()
    expect(screen.queryByText('2. 확인 및 수정')).not.toBeInTheDocument()

    addStock('aapl', '10')

    // Strings, not numbers: the backend parses exact decimals. No price -> null.
    expect(manualMutate).toHaveBeenCalledTimes(1)
    expect(manualMutate.mock.calls[0][0]).toEqual({
      rows: [{ asset_type: 'stock', symbol: 'AAPL', quantity: '10', avg_price: null, currency: 'USD' }],
    })
    expect(screen.getByText('2. 확인 및 수정')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'AAPL 가져오기' })).toBeChecked()
    expect(screen.getByText('주식 · 직접 입력')).toBeInTheDocument()
    expect(screen.getByText(/현재가로 채웠어요/)).toBeInTheDocument()
    // Not before the buy date is answered.
    expect(screen.getByRole('button', { name: '1개 종목 기록하기' })).toBeDisabled()
    // The row's fields are named with the row, so the form's own names stay unique.
    expect(screen.getByLabelText('AAPL 수량')).toHaveValue('10')
    // The form is cleared for the next entry.
    expect(screen.getByLabelText('티커')).toHaveValue('')
    expect(screen.getByLabelText('수량')).toHaveValue('')
  })

  it('sends a typed price as is and does not mark the row as estimated', () => {
    renderPage()
    addStock('MSFT', '2', '300.5')
    expect(manualMutate.mock.calls[0][0]).toEqual({
      rows: [{ asset_type: 'stock', symbol: 'MSFT', quantity: '2', avg_price: '300.5', currency: 'USD' }],
    })
    expect(screen.getByDisplayValue('300.5')).toBeInTheDocument()
    expect(screen.queryByText(/현재가로 채웠어요/)).not.toBeInTheDocument()
  })

  it('offers the supported coins and a currency toggle that defaults to won', () => {
    renderPage()
    fireEvent.click(within(screen.getByRole('radiogroup', { name: '자산 종류' })).getByRole('radio', { name: '코인' }))

    const select = screen.getByLabelText('코인')
    expect(within(select).getByRole('option', { name: 'BTC · Bitcoin' })).toBeInTheDocument()
    expect(within(select).getByRole('option', { name: 'ETH · Ethereum' })).toBeInTheDocument()
    const currency = screen.getByRole('radiogroup', { name: '거래 통화' })
    expect(within(currency).getByRole('radio', { name: '원화 (업비트·빗썸)' })).toBeChecked()
    expect(screen.getByPlaceholderText('비우면 현재가')).toBeInTheDocument()
    expect(screen.getByText('평균단가 (KRW, 선택)')).toBeInTheDocument()

    fireEvent.change(select, { target: { value: 'BTC-USD' } })
    fireEvent.change(screen.getByLabelText('수량'), { target: { value: '0.01' } })
    submitManual()

    expect(manualMutate.mock.calls[0][0]).toEqual({
      rows: [{ asset_type: 'crypto', symbol: 'BTC-USD', quantity: '0.01', avg_price: null, currency: 'KRW' }],
    })
    expect(screen.getByRole('checkbox', { name: 'Bitcoin 가져오기' })).toBeChecked()
    expect(screen.getByText('코인 · 직접 입력')).toBeInTheDocument()
    expect(screen.getByText('원화 거래')).toBeInTheDocument()
    // Someone else's name in a spoken name: that attribute alone is left out of the screen check (ISSUE-116).
    for (const el of screen.getAllByLabelText(/^Bitcoin /)) expect(el).toHaveAttribute('data-external-attr', 'aria-label')
  })

  it('switching to dollars for a coin is sent along', () => {
    renderPage()
    fireEvent.click(within(screen.getByRole('radiogroup', { name: '자산 종류' })).getByRole('radio', { name: '코인' }))
    fireEvent.click(
      within(screen.getByRole('radiogroup', { name: '거래 통화' })).getByRole('radio', { name: '달러 (해외 거래소)' }),
    )
    fireEvent.change(screen.getByLabelText('코인'), { target: { value: 'ETH-USD' } })
    fireEvent.change(screen.getByLabelText('수량'), { target: { value: '0.5' } })
    submitManual()
    expect(manualMutate.mock.calls[0][0]).toMatchObject({ rows: [{ symbol: 'ETH-USD', currency: 'USD' }] })
  })

  it('adding the same symbol again replaces the earlier row', () => {
    renderPage()
    addStock('MSFT', '2', '300')
    addStock('MSFT', '5', '310')
    expect(screen.getAllByRole('checkbox', { name: 'MSFT 가져오기' })).toHaveLength(1)
    expect(screen.getByDisplayValue('5')).toBeInTheDocument()
    expect(screen.queryByDisplayValue('2')).not.toBeInTheDocument()

    addStock('AAPL', '1', '100')
    expect(screen.getAllByRole('checkbox', { name: /가져오기$/ })).toHaveLength(2)
    expect(screen.getByRole('button', { name: '2개 종목 기록하기' })).toBeInTheDocument()
  })

  it('keeps the manual entry available when the screenshot reader is not set up', () => {
    state.status = {
      configured: false,
      engine: 'claude',
      model: 'claude-demo',
      problem: 'AM_ANTHROPIC_API_KEY가 설정되지 않았습니다.',
    }
    const { container } = renderPage()
    // Said in plain words: no settings variable, provider, file or setup step (ISSUE-087).
    expect(screen.getByText('사진 읽기가 아직 준비되지 않았어요. 직접 입력으로 넣어 주세요.')).toBeInTheDocument()
    expect(container.textContent).not.toMatch(/AM_|Anthropic|Claude|\.env|backend|다시 시작/)
    expect(container.querySelector('ol, code')).toBeNull()
    expect(screen.queryByRole('button', { name: '보유 종목 읽기' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '목록에 추가' })).toBeInTheDocument()

    addStock('AAPL', '3')
    expect(screen.getByRole('checkbox', { name: 'AAPL 가져오기' })).toBeChecked()
  })
})

describe('Import page: "대략 언제 샀어요?" and the page after it', () => {
  beforeEach(() => {
    manualMutate.mockClear()
    commitMutate.mockClear()
    state.status = ready
  })
  afterEach(cleanup)

  /** Home, saying whether it was reached from the import (the state its one-time note reads). */
  function HomeProbe() {
    const state = useLocation().state as Record<string, unknown> | null
    return <p>home page{state?.[IMPORTED_STATE_KEY] === true ? ' (from import)' : ''}</p>
  }
  // Since plan N an import lands on home (its value history), not on "/welcome".
  const renderWithHome = () =>
    render(
      <MemoryRouter initialEntries={['/import']}>
        <Routes>
          <Route path="/import" element={<Import />} />
          <Route path="/" element={<HomeProbe />} />
        </Routes>
      </MemoryRouter>,
    )

  const addCoin = (symbol: string, quantity: string) => {
    fireEvent.click(within(screen.getByRole('radiogroup', { name: '자산 종류' })).getByRole('radio', { name: '코인' }))
    fireEvent.change(screen.getByLabelText('코인'), { target: { value: symbol } })
    fireEvent.change(screen.getByLabelText('수량'), { target: { value: quantity } })
    submitManual()
  }
  const commitButton = () => screen.getByRole('button', { name: /개 종목 기록하기$/ })

  it('asks once for a batch of one kind, with nothing picked: 기록하기 waits, and says why', () => {
    renderPage()
    addStock('AAA', '3', '50')
    const group = screen.getByRole('group', { name: '대략 언제 샀어요?' })
    const chips = within(group).getAllByRole('button')
    expect(chips.map((c) => c.textContent)).toEqual(['최근 한 달쯤', '3개월쯤', '6개월쯤', '1년 넘게', '모름(오늘)'])
    for (const chip of chips) expect(chip).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText(/매수일 추정/)).toBeInTheDocument()
    expect(commitButton()).toBeDisabled()
    expect(commitButton()).toHaveAccessibleDescription('언제 샀는지 고르면 기록할 수 있어요. 모르면 "모름(오늘)"을 고르세요.')
    // "모름" is an answer like the others.
    fireEvent.click(within(group).getByRole('button', { name: '모름(오늘)' }))
    expect(commitButton()).toBeEnabled()
    expect(screen.queryByText(/고르면 기록할 수 있어요/)).toBeNull()
  })

  it('records a rough pick as an estimated buy date and lands on home, marked as from the import', async () => {
    renderWithHome()
    addStock('AAA', '3', '50')
    const group = screen.getByRole('group', { name: '대략 언제 샀어요?' })
    fireEvent.click(within(group).getByRole('button', { name: '3개월쯤' }))
    expect(within(group).getByRole('button', { name: '3개월쯤' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(group).getByRole('button', { name: '모름(오늘)' })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', { name: '1개 종목 기록하기' }))
    expect(await screen.findByText('home page (from import)')).toBeInTheDocument()
    expect(commitMutate).toHaveBeenCalledTimes(1)
    expect(commitMutate.mock.calls[0][0]).toMatchObject({ trade_date: estimatedDate('quarter'), date_estimated: true })
  })

  it('does not mark "모름(오늘)" as an estimate, nor a date typed in', async () => {
    renderWithHome()
    addStock('AAA', '3', '50')
    fireEvent.click(screen.getByRole('button', { name: '모름(오늘)' }))
    fireEvent.click(commitButton())
    expect(await screen.findByText('home page (from import)')).toBeInTheDocument()
    expect(commitMutate.mock.calls[0][0]).toMatchObject({ trade_date: estimatedDate('unknown'), date_estimated: false })
    cleanup()
    commitMutate.mockClear()
    renderWithHome()
    addStock('AAA', '3', '50')
    fireEvent.change(screen.getByLabelText(/정확한 날짜를 알면/), { target: { value: '2026-03-02' } })
    fireEvent.click(commitButton())
    expect(await screen.findByText('home page (from import)')).toBeInTheDocument()
    expect(commitMutate.mock.calls[0][0]).toMatchObject({ trade_date: '2026-03-02', date_estimated: false })
  })

  it('asks stocks and coins separately and records both in one request, each row with its own date', async () => {
    renderWithHome()
    addStock('AAA', '3', '50')
    addCoin('BTC-USD', '0.01')
    const stocks = screen.getByRole('group', { name: '주식은 대략 언제 샀어요?' })
    const coins = screen.getByRole('group', { name: '코인은 대략 언제 샀어요?' })
    expect(commitButton()).toHaveAccessibleDescription('주식과 코인 각각 언제 샀는지 고르면 기록할 수 있어요. 모르면 "모름(오늘)"을 고르세요.')
    fireEvent.click(within(stocks).getByRole('button', { name: '1년 넘게' }))
    expect(commitButton()).toBeDisabled()
    expect(commitButton()).toHaveAccessibleDescription('코인은 언제 샀는지 고르면 기록할 수 있어요. 모르면 "모름(오늘)"을 고르세요.')
    fireEvent.click(within(coins).getByRole('button', { name: '최근 한 달쯤' }))
    fireEvent.click(commitButton())
    expect(await screen.findByText('home page (from import)')).toBeInTheDocument()
    // One request, all or nothing: each row carries its own group's date.
    expect(commitMutate).toHaveBeenCalledTimes(1)
    const sent = commitMutate.mock.calls[0][0]
    expect(sent.rows).toEqual([
      expect.objectContaining({ asset_type: 'stock', trade_date: estimatedDate('year'), date_estimated: true }),
      expect.objectContaining({ asset_type: 'crypto', trade_date: estimatedDate('month'), date_estimated: true }),
    ])
  })

  it('keeps every row on screen when the one request is refused: nothing went in', () => {
    commits.fail = true
    try {
      renderWithHome()
      addStock('AAA', '3', '50')
      addCoin('BTC-USD', '0.01')
      fireEvent.click(within(screen.getByRole('group', { name: '주식은 대략 언제 샀어요?' })).getByRole('button', { name: '모름(오늘)' }))
      fireEvent.click(within(screen.getByRole('group', { name: '코인은 대략 언제 샀어요?' })).getByRole('button', { name: '모름(오늘)' }))
      fireEvent.click(commitButton())
      expect(commitMutate).toHaveBeenCalledTimes(1)
      expect(screen.getByRole('alert')).toHaveTextContent('기록하지 못했어요')
      expect(screen.queryByText(/home page/)).toBeNull()
      expect(screen.queryByText(/기록했어요/)).toBeNull()
      expect(screen.getByRole('checkbox', { name: 'AAA 가져오기' })).toBeChecked()
      expect(screen.getByRole('checkbox', { name: 'Bitcoin 가져오기' })).toBeChecked()
    } finally {
      commits.fail = false
    }
  })

  it('says first that it links to no account and places no order, with no model name or drag-and-drop', () => {
    state.status = { configured: true, engine: 'ollama', model: 'demo-vision', problem: null }
    const { container } = renderPage(mine)
    expect(screen.getByTestId('import-trust')).toHaveTextContent('이 앱은 증권사·거래소 계좌에 연결하지 않고, 주문도 하지 않아요. 사진에서 숫자만 읽어요.')
    expect(screen.getByRole('heading', { level: 1 }).nextElementSibling).toBe(screen.getByTestId('import-trust'))
    expect(container.textContent).not.toMatch(/demo-vision|끌어다|AI\(/)
  })

  it('draws each review row as a card with named fields, no wide table', () => {
    const { container } = renderPage()
    addStock('AAA', '3', '50')
    expect(container.querySelector('table')).toBeNull()
    const list = screen.getByRole('list', { name: '2. 확인 및 수정' })
    expect(container.querySelector('[class*="min-w-["]')).toBeNull()
    expect(list.closest('.overflow-x-auto')).toBeNull()
    const row = list.querySelector('li') as HTMLElement
    expect(row).toHaveTextContent('티커')
    expect(row).toHaveTextContent('수량')
    expect(row).toHaveTextContent('평균단가 (USD)')
    expect(row).toHaveTextContent('확인 상태 · 신규')
  })

  it('shows no settings variable or chart jargon on the page', () => {
    const { container } = renderPage()
    addStock('AAA', '3', '50')
    expect(container.textContent).not.toMatch(/AM_|봉|%p|창 시작|실질 종목 수/)
  })
})

describe('Import page: who reads the photo, for the owner and for a guest', () => {
  const ollama: ImportStatus = { configured: true, engine: 'ollama', model: 'demo-vision', problem: null }
  const ollamaDown: ImportStatus = {
    configured: false,
    engine: 'ollama',
    model: 'demo-vision',
    problem: 'Ollama에 연결하지 못했습니다 (http://localhost:11434).',
  }
  const keyMissing: ImportStatus = {
    configured: false,
    engine: 'claude',
    model: 'claude-demo',
    problem: 'AM_ANTHROPIC_API_KEY가 설정되지 않았습니다.',
  }
  const OWNER_LINE = '사진은 이 PC에서 읽고, 컴퓨터 밖으로 보내지 않아요.'
  const GUEST_LINE = '사진은 이 방을 연 사람의 PC에서 읽고, 저장하지 않아요.'
  const GUEST_UNAVAILABLE = "지금은 사진 읽기를 쓸 수 없어요. '직접 입력'에서 종목과 수량을 넣어 주세요."
  /** Words only the person at the room's PC could act on. */
  const OWNER_ONLY = /내 PC|이 PC에서 읽고|컴퓨터 밖|backend|\.env|터미널|Ollama|ollama|localhost|AM_[A-Z]|다시 시작/

  beforeEach(() => {
    manualMutate.mockClear()
    state.status = ready
  })
  afterEach(cleanup)

  it('tells the owner their own PC reads the image, on their own instance and on a page without a session', () => {
    state.status = ollama
    renderPage(mine)
    expect(screen.getByText(OWNER_LINE)).toHaveClass('text-[13px]', 'text-muted')
    expect(screen.queryByText(GUEST_LINE)).not.toBeInTheDocument()
    cleanup()
    renderPage()
    expect(screen.getByText(OWNER_LINE)).toBeInTheDocument()
  })

  it("tells a guest the photo is read on the room owner's PC, never that it stays on their device", () => {
    state.status = ollama
    const { container } = renderPage(room)
    const line = screen.getByText(GUEST_LINE)
    expect(line).toHaveClass('text-[13px]', 'text-muted')
    expect(line.className).not.toMatch(/warn|accent|danger/)
    expect(screen.queryByText(OWNER_LINE)).not.toBeInTheDocument()
    expect(container.textContent).not.toMatch(OWNER_ONLY)
    // Everything else is the ordinary page: the reader and the manual entry both work in a room.
    expect(screen.getByRole('button', { name: '보유 종목 읽기' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '목록에 추가' })).toBeEnabled()
  })

  it.each([
    ['the local reader is not running', ollamaDown],
    ['the reader key is missing', keyMissing],
  ])('gives a guest no setup steps when %s, only the other way in', (_, status) => {
    state.status = status
    const { container } = renderPage(room)
    expect(screen.getByText(GUEST_UNAVAILABLE)).toHaveClass('text-sm', 'text-ink-2')
    // No developer steps, no server message, no list of things to install.
    expect(screen.queryByText('스크린샷 읽기 준비 필요')).not.toBeInTheDocument()
    expect(screen.queryByText(status.problem as string)).not.toBeInTheDocument()
    expect(container.querySelector('ol, code')).toBeNull()
    expect(container.textContent).not.toMatch(OWNER_ONLY)
    expect(screen.queryByRole('button', { name: '보유 종목 읽기' })).not.toBeInTheDocument()
    // Typing holdings in still works and is what the sentence points to.
    expect(screen.getByRole('heading', { name: '또는 직접 입력' })).toBeInTheDocument()
    addStock('AAA', '3')
    expect(screen.getByRole('checkbox', { name: 'AAA 가져오기' })).toBeChecked()
  })

  it.each([
    ['the local reader is not running', ollamaDown],
    ['the reader key is missing', keyMissing],
  ])('gives the owner one plain sentence and a way to the manual entry when %s (ISSUE-087)', (_, status) => {
    state.status = status
    const scrolled = vi.fn()
    const original = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = scrolled
    try {
      const { container } = renderPage(mine)
      expect(screen.getByTestId('reader-not-ready')).toHaveTextContent(
        '사진 읽기가 아직 준비되지 않았어요. 직접 입력으로 넣어 주세요.',
      )
      // No setup steps, provider, model, file or address: they are for whoever runs the server.
      expect(container.querySelector('ol, code')).toBeNull()
      expect(container.textContent).not.toMatch(OWNER_ONLY)
      expect(container.textContent).not.toMatch(/Anthropic|Claude|demo-vision|API 키|터미널|\.env/)
      expect(screen.queryByText(status.problem as string)).not.toBeInTheDocument()
      expect(screen.queryByText(GUEST_UNAVAILABLE)).not.toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: '직접 입력하기 ›' }))
      expect(scrolled).toHaveBeenCalled()
      expect(scrolled.mock.contexts.at(-1)).toBe(container.querySelector('#manual'))
    } finally {
      Element.prototype.scrollIntoView = original
    }
  })

  it('leaves the other readers\' lines alone in a room: they are true for a guest too', () => {
    state.status = { configured: true, engine: 'claude', model: 'claude-demo', problem: null }
    renderPage(room)
    expect(screen.getByText('사진은 숫자를 읽기 위해 바깥 AI 서비스로 보내고, 이 앱에 저장하지 않아요.')).toBeInTheDocument()
    expect(screen.queryByText(GUEST_LINE)).not.toBeInTheDocument()
    cleanup()
    state.status = ready
    renderPage(room)
    expect(screen.getByText('데모 모드: 실제 사진을 읽지 않고 예시 결과를 보여 줘요.')).toBeInTheDocument()
  })

  it('does not switch anything off in a room: it is not the read-only demo', () => {
    state.status = ollama
    renderPage(room)
    expect(screen.queryByText('데모에서는 저장·수정할 수 없어요')).not.toBeInTheDocument()
    addStock('AAA', '2', '50')
    fireEvent.click(screen.getByRole('button', { name: '모름(오늘)' }))
    expect(screen.getByRole('button', { name: '1개 종목 기록하기' })).toBeEnabled()
  })
})
