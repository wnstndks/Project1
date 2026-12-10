import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession } from './api/client'
import { useTransactions } from './api/hooks'
import { createQueryClient, sessionKey } from './api/queryClient'
import { Layout } from './App'
import { AUTH_TEXT } from './lib/auth'
import { CurrencyProvider } from './lib/currency'
import { footerOf, OWN_NOTICE_PATHS } from './lib/nav'
import { useDemoMode } from './lib/session'
import { ThemeProvider } from './lib/theme'
import { Login } from './pages/Login'
import { Menu } from './pages/Menu'
import { authRequired, fakeApi, json, noContent, type Route as ApiRoute } from './testing/fakeApi'

const open: AuthSession = { auth_required: false, authenticated: false, demo_mode: false, guest_room: false }
const demo: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }
const loggedOut: AuthSession = { auth_required: true, authenticated: false, demo_mode: false, guest_room: false }
const loggedIn: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: false }

/** Outside the shell: shows the address and stands in for the browser's back button. */
function Where() {
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <>
      <span data-testid="where">{`${location.pathname}${location.search}${location.hash}`}</span>
      <button type="button" onClick={() => navigate(-1)}>
        browser back
      </button>
    </>
  )
}

/**
 * Stands in for a page: says whether it sees the demo, loads something protected, and carries the
 * two kinds of deep link real pages have (a query target and a hash target).
 */
function Page() {
  const isDemo = useDemoMode()
  const transactions = useTransactions()
  return (
    <div>
      <span data-testid="page">{isDemo ? 'demo page' : 'page'}</span>
      <span data-testid="rows">{transactions.data ? `${transactions.data.length} rows` : 'no rows'}</span>
      <Link to="/transactions?check=1">query target</Link>
      <Link to="/compare#congress">hash target</Link>
    </div>
  )
}

/** The shell as main.tsx builds it; only 전체 is the real page, every other route is the stand-in. */
function renderApp(at: string): QueryClient {
  const client = createQueryClient()
  render(
    <QueryClientProvider client={client}>
      <CurrencyProvider>
        <ThemeProvider>
          <MemoryRouter initialEntries={[at]}>
            <Where />
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route element={<Layout />}>
                <Route path="/menu" element={<Menu />} />
                <Route path="*" element={<Page />} />
              </Route>
            </Routes>
          </MemoryRouter>
        </ThemeProvider>
      </CurrencyProvider>
    </QueryClientProvider>,
  )
  return client
}

const server = (session: () => AuthSession, extra: Record<string, ApiRoute> = {}) =>
  fakeApi({
    'GET /api/auth/session': () => json(200, session()),
    'GET /api/transactions': () => json(200, []),
    ...extra,
  })

const primaryNav = () => screen.getByRole('navigation', { name: '주요 메뉴' })
const tabs = () => within(primaryNav()).getAllByRole('link')
const litTabs = () => tabs().filter((a) => a.getAttribute('aria-current') === 'page').map((a) => a.textContent)

// jsdom has no layout and does not implement scrolling; the shell calls it when a page opens.
const scrolled = vi.fn<(x: number, y: number) => void>()
beforeEach(() => {
  scrolled.mockClear()
  vi.stubGlobal('scrollTo', scrolled)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

describe('Layout: who gets in', () => {
  it('draws nothing protected until the server has answered, then the app', async () => {
    const api = server(() => open)
    renderApp('/review')
    // First paint: only the waiting line, and no page request has gone out.
    expect(screen.getByRole('status')).toHaveTextContent(AUTH_TEXT.checking)
    expect(api.count('GET /api/transactions')).toBe(0)
    expect(await screen.findByTestId('page')).toHaveTextContent(/^page$/)
    expect(primaryNav()).toBeInTheDocument()
  })

  it('on a server without a login shows no logout row and no demo strip', async () => {
    server(() => open)
    renderApp('/menu')
    await screen.findByRole('heading', { level: 1, name: '전체' })
    expect(screen.queryByRole('button', { name: '로그아웃' })).not.toBeInTheDocument()
    expect(screen.queryByText(AUTH_TEXT.demoBanner)).not.toBeInTheDocument()
  })

  it('sends a visitor without a session to the login page, remembering where they were going', async () => {
    const api = server(() => loggedOut)
    renderApp('/transactions?check=1')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login?next=%2Ftransactions%3Fcheck%3D1'))
    expect(await screen.findByLabelText('비밀번호')).toBeInTheDocument()
    // The page behind the gate was never drawn, so nothing protected was requested.
    expect(screen.queryByTestId('page')).not.toBeInTheDocument()
    expect(api.count('GET /api/transactions')).toBe(0)
  })

  it('lets a logged-in user log out from the 전체 tab, and logging out forgets everything', async () => {
    const state = { session: loggedIn }
    const api = server(() => state.session, {
      'POST /api/auth/logout': () => {
        state.session = loggedOut
        return noContent()
      },
    })
    const client = renderApp('/review')
    await waitFor(() => expect(screen.getByTestId('rows')).toHaveTextContent('0 rows'))
    // Logout is no longer in the header: it is a row on the 전체 page.
    expect(screen.queryByRole('button', { name: '로그아웃' })).not.toBeInTheDocument()
    fireEvent.click(within(primaryNav()).getByRole('link', { name: '전체' }))
    const logout = await screen.findByRole('button', { name: '로그아웃' })
    // The 전체 page reads the session the gate already has; it does not ask the server again.
    expect(api.count('GET /api/auth/session')).toBe(1)
    fireEvent.click(logout)

    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/login$/))
    expect(await screen.findByLabelText('비밀번호')).toBeInTheDocument()
    expect(api.count('POST /api/auth/logout')).toBe(1)
    // Nothing fetched as the logged-in user is left in memory.
    expect(client.getQueryData(['transactions'])).toBeUndefined()
    expect(client.getQueryData(sessionKey)).toEqual(loggedOut)
  })

  it('says so when logging out failed, and stays logged in', async () => {
    server(() => loggedIn, { 'POST /api/auth/logout': () => json(502, { detail: 'Bad Gateway' }) })
    renderApp('/menu')
    fireEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(AUTH_TEXT.logoutFailed)
    expect(screen.getByTestId('where')).toHaveTextContent('/menu')
    expect(screen.getByRole('button', { name: '로그아웃' })).toBeEnabled()
  })
})

describe('Layout: the session ends while the app is open', () => {
  it('goes to the login page once, on the first 401, without asking the same thing again', async () => {
    // The browser still believes it is logged in; the server no longer does.
    const api = server(() => loggedIn, { 'GET /api/transactions': authRequired })
    renderApp('/transactions')

    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login?next=%2Ftransactions'))
    expect(await screen.findByLabelText('비밀번호')).toBeInTheDocument()
    expect(screen.queryByTestId('page')).not.toBeInTheDocument()

    // No loop: the refused request went out once, and the login page asked for nothing protected.
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(api.count('GET /api/transactions')).toBe(1)
    expect(api.count('GET /api/auth/session')).toBe(1)
    expect(screen.getByTestId('where')).toHaveTextContent('/login?next=%2Ftransactions')
  })
})

describe('Layout: the public demo', () => {
  it('shows the demo strip on every page and tells pages they are read-only', async () => {
    server(() => demo)
    renderApp('/my-standard')
    expect(await screen.findByTestId('page')).toHaveTextContent('demo page')
    const strip = screen.getByText('데모 데이터입니다. 실제 계좌가 아니며 저장·수정은 막혀 있어요.')
    expect(strip).toHaveAttribute('role', 'status')
    // A notice about the data: neutral ink, never the gain/loss colours or arrows.
    expect(strip.className).not.toMatch(/gain|loss|danger/)
    expect(strip.textContent).not.toMatch(/[▲▼]/)
  })

  it('has nothing to log out of, and leaves the browser-only settings usable', async () => {
    server(() => demo)
    renderApp('/menu')
    await screen.findByRole('heading', { level: 1, name: '전체' })
    expect(screen.getByText(AUTH_TEXT.demoBanner)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '로그아웃' })).not.toBeInTheDocument()
    // Theme and currency are saved in this browser, not on the server, so the demo allows them.
    for (const radio of screen.getAllByRole('radio')) expect(radio).toBeEnabled()
  })

  it('still draws the app when the session request itself fails (the server decides every request anyway)', async () => {
    fakeApi({
      'GET /api/auth/session': () => json(502, { detail: 'Bad Gateway' }),
      'GET /api/transactions': () => json(200, []),
    })
    renderApp('/')
    expect(await screen.findByTestId('page')).toHaveTextContent(/^page$/)
    expect(screen.queryByText(AUTH_TEXT.demoBanner)).not.toBeInTheDocument()
  })
})

describe('Shell: four destinations', () => {
  it('offers 홈 · 사기 전 확인 · 배우기 · 전체 and nothing else in the main menu', async () => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    expect(tabs().map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
      ['홈', '/'],
      ['사기 전 확인', '/pretrade'],
      ['배우기', '/learn'],
      ['전체', '/menu'],
    ])
    // One menu, not a copy per screen size.
    expect(screen.getAllByRole('navigation')).toHaveLength(1)
  })

  it.each([
    ['/', '홈'],
    ['/assets/AAA', '홈'],
    ['/portfolio', '홈'],
    ['/welcome', '홈'],
    ['/pretrade', '사기 전 확인'],
    // A filled-in check is the same page: the query does not change the tab.
    ['/pretrade?symbol=AAA&amount=1000000', '사기 전 확인'],
    ['/learn', '배우기'],
    ['/learn/lesson-one', '배우기'],
    // The pages under 전체 (내 기준 and the month review since plan N; the old rules and coach
    // addresses redirect to 내 기준 and light the same tab).
    ['/my-standard', '전체'],
    ['/review', '전체'],
    ['/rules', '전체'],
    ['/coach', '전체'],
    ['/menu', '전체'],
    ['/transactions', '전체'],
    ['/import', '전체'],
    ['/compare', '전체'],
    ['/projection', '전체'],
  ])('on %s lights only %s', async (path, label) => {
    server(() => open)
    renderApp(path)
    await waitFor(() => expect(primaryNav()).toBeInTheDocument())
    expect(litTabs()).toEqual([label])
  })

  it('lights nothing on an address the app has no page for', async () => {
    server(() => open)
    renderApp('/nope')
    await screen.findByTestId('page')
    expect(litTabs()).toEqual([])
    expect(screen.queryByRole('link', { name: /돌아가기$/ })).not.toBeInTheDocument()
  })

  it('goes where a tab says when it is pressed', async () => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    fireEvent.click(within(primaryNav()).getByRole('link', { name: '배우기' }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/learn$/)
    expect(litTabs()).toEqual(['배우기'])
    fireEvent.click(within(primaryNav()).getByRole('link', { name: '전체' }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/menu$/)
    expect(await screen.findByRole('heading', { level: 1, name: '전체' })).toBeInTheDocument()
  })

  it('marks the lit tab without the gain/loss colours or arrows', async () => {
    server(() => open)
    renderApp('/review')
    await screen.findByTestId('page')
    for (const el of primaryNav().querySelectorAll('*')) expect(el.getAttribute('class') ?? '').not.toMatch(/gain|loss|danger/)
    expect(primaryNav().textContent).not.toMatch(/[▲▼]/)
    // Icons are decoration next to a label.
    for (const svg of primaryNav().querySelectorAll('svg')) expect(svg).toHaveAttribute('aria-hidden', 'true')
    expect(primaryNav().querySelectorAll('svg')).toHaveLength(4)
  })
})

describe('Shell: the way back', () => {
  it.each(['/', '/pretrade', '/my-standard', '/review', '/learn', '/menu', '/transactions', '/assets/AAA'])('shows no second tab row on %s', async (path) => {
    server(() => open)
    renderApp(path)
    await waitFor(() => expect(primaryNav()).toBeInTheDocument())
    expect(screen.getAllByRole('navigation')).toHaveLength(1)
  })

  it.each([
    ['/assets/AAA', '홈으로 돌아가기', '홈', '/'],
    ['/portfolio', '홈으로 돌아가기', '홈', '/'],
    ['/welcome', '홈으로 돌아가기', '홈', '/'],
    ['/learn/lesson-one', '배우기 목록으로 돌아가기', '배우기', '/learn'],
    ['/my-standard', '전체 메뉴로 돌아가기', '전체', '/menu'],
    ['/review', '전체 메뉴로 돌아가기', '전체', '/menu'],
    ['/transactions', '전체 메뉴로 돌아가기', '전체', '/menu'],
    ['/import', '전체 메뉴로 돌아가기', '전체', '/menu'],
    ['/compare', '전체 메뉴로 돌아가기', '전체', '/menu'],
    ['/projection', '전체 메뉴로 돌아가기', '전체', '/menu'],
  ])('on %s draws a real link back to the tab', async (path, name, text, href) => {
    server(() => open)
    renderApp(path)
    await screen.findByTestId('page')
    const back = screen.getByRole('link', { name })
    expect(back).toHaveTextContent(new RegExp(`^${text}$`))
    expect(back).toHaveAttribute('href', href)
    expect(back.compareDocumentPosition(screen.getByTestId('page')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.click(back)
    expect(screen.getByTestId('where')).toHaveTextContent(new RegExp(`^${href}$`))
  })

  it.each(['/', '/pretrade', '/learn', '/menu'])('draws no link back on %s, a tab’s own page', async (path) => {
    server(() => open)
    renderApp(path)
    await waitFor(() => expect(primaryNav()).toBeInTheDocument())
    expect(screen.queryByRole('link', { name: /돌아가기$/ })).not.toBeInTheDocument()
  })
})

describe('Shell: where a page opens', () => {
  it('starts a page opened from the tab bar at its top, not at the depth the last one was scrolled to', async () => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    // Arriving (a reload, a typed address) is the browser's business.
    expect(scrolled).not.toHaveBeenCalled()

    fireEvent.click(within(primaryNav()).getByRole('link', { name: '배우기' }))
    expect(scrolled).toHaveBeenCalledTimes(1)
    expect(scrolled).toHaveBeenLastCalledWith(0, 0)
    // Pressing the tab one is already on goes back to the top as well.
    fireEvent.click(within(primaryNav()).getByRole('link', { name: '배우기' }))
    expect(scrolled).toHaveBeenCalledTimes(2)
    // So does the link back to a tab, and a search.
    fireEvent.change(screen.getByLabelText('종목 검색'), { target: { value: 'aaa' } })
    fireEvent.submit(screen.getByRole('search'))
    expect(scrolled).toHaveBeenCalledTimes(3)
    fireEvent.click(screen.getByRole('link', { name: '홈으로 돌아가기' }))
    expect(scrolled).toHaveBeenCalledTimes(4)
  })

  it('leaves back/forward to the browser, which restores where the user was', async () => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    fireEvent.click(within(primaryNav()).getByRole('link', { name: '사기 전 확인' }))
    expect(scrolled).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: 'browser back' }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/$/)
    expect(scrolled).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['query target', '/transactions?check=1'],
    ['hash target', '/compare#congress'],
  ])('leaves an address with a %s to its page, which scrolls to its own section', async (link, address) => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    fireEvent.click(screen.getByRole('link', { name: link }))
    expect(screen.getByTestId('where')).toHaveTextContent(address)
    expect(scrolled).not.toHaveBeenCalled()
  })
})

describe('Shell: the top bar', () => {
  it('opens the ticker page for what was typed, in capitals, and empties the box', async () => {
    server(() => open)
    renderApp('/')
    await screen.findByTestId('page')
    const box = screen.getByLabelText('종목 검색')
    fireEvent.change(box, { target: { value: ' aaa ' } })
    fireEvent.submit(screen.getByRole('search'))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/assets\/AAA$/)
    expect(box).toHaveValue('')
    expect(litTabs()).toEqual(['홈'])
  })

  it('stays put when the search box is empty', async () => {
    server(() => open)
    renderApp('/review')
    await screen.findByTestId('page')
    fireEvent.change(screen.getByLabelText('종목 검색'), { target: { value: '   ' } })
    fireEvent.submit(screen.getByRole('search'))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/review$/)
  })

  it('links the brand to home', async () => {
    server(() => open)
    renderApp('/review')
    await screen.findByTestId('page')
    expect(screen.getByRole('link', { name: 'Know Money' })).toHaveAttribute('href', '/')
  })

  it('keeps one ₩/$ switch for the wide header, and no theme switch or logout', async () => {
    server(() => loggedIn)
    renderApp('/review')
    await screen.findByTestId('page')
    const currency = screen.getByRole('radiogroup', { name: '표시 통화' })
    // Shown only from `lg`; in app form the switch is on the 전체 page.
    expect(currency.parentElement?.className).toMatch(/\bhidden\b.*\blg:block\b/)
    fireEvent.click(within(currency).getByRole('radio', { name: '$ 달러' }))
    expect(localStorage.getItem('asset-manager.currency')).toBe('USD')
    expect(within(currency).getByRole('radio', { name: '$ 달러' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByRole('radiogroup', { name: '화면 테마' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '로그아웃' })).not.toBeInTheDocument()
  })

  it('is the app form by default: bottom tab bar and a centred column, the wide header only from lg', async () => {
    server(() => open)
    renderApp('/review')
    await screen.findByTestId('page')
    // jsdom has no layout, so the contract is read off the classes.
    const bar = primaryNav()
    for (const cls of ['fixed', 'inset-x-0', 'bottom-0', 'pb-[env(safe-area-inset-bottom)]', 'lg:static']) {
      expect(bar.className.split(' '), cls).toContain(cls)
    }
    // Each tab is at least 56px tall for a thumb.
    for (const tab of tabs()) expect(tab.className.split(' ')).toContain('min-h-14')
    // The page is padded by the bar's height and the phone's safe area, so the bar covers nothing.
    const shell = bar.closest('.min-h-screen')
    expect(shell?.className.split(' ')).toEqual(
      expect.arrayContaining(['pb-[calc(3.75rem+env(safe-area-inset-bottom))]', 'lg:pb-0']),
    )
    expect(screen.getByRole('main').className.split(' ')).toEqual(expect.arrayContaining(['mx-auto', 'max-w-2xl', 'lg:max-w-6xl']))
    // The slim top bar holds the brand and the search; the only other thing in it waits for lg.
    const topBar = screen.getByRole('banner')
    expect(within(topBar).getByRole('link', { name: 'Know Money' })).toBeInTheDocument()
    expect(within(topBar).getByRole('search')).toBeInTheDocument()
    expect(within(topBar).queryByRole('button')).not.toBeInTheDocument()
  })

  it('keeps the disclaimer under every page', async () => {
    server(() => open)
    renderApp('/menu')
    await screen.findByRole('heading', { level: 1, name: '전체' })
    expect(screen.getByRole('contentinfo')).toHaveTextContent(
      '시세: Yahoo Finance. 예측과 시뮬레이션은 참고용이며 투자 조언이 아닙니다.',
    )
    // The source by name; no library name (yfinance) on a reader's screen.
    expect(screen.getByRole('contentinfo').textContent).not.toMatch(/yfinance/i)
  })

  it('says the not-advice line once on a page that ends with its own', () => {
    // Those pages carry a line worded for them; the shell then gives only the price source.
    for (const path of OWN_NOTICE_PATHS) expect(footerOf(path), path).toBe('시세: Yahoo Finance.')
    for (const path of ['/', '/import', '/menu', '/assets/AAA', '/learn/terms']) expect(footerOf(path), path).toContain('투자 조언이 아닙니다')
  })
})
