import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { AuthSession } from '../api/client'
import { createQueryClient } from '../api/queryClient'
import { AUTH_TEXT } from '../lib/auth'
import { CurrencyProvider, useCurrency } from '../lib/currency'
import { MENU_GROUPS } from '../lib/nav'
import { THEME_STORAGE_KEY, ThemeProvider } from '../lib/theme'
import { fakeApi, json, noContent, type Route as ApiRoute } from '../testing/fakeApi'
import { Menu } from './Menu'

const open: AuthSession = { auth_required: false, authenticated: false, demo_mode: false, guest_room: false }
const demo: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }
const loggedIn: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: false }
// A room lent to a guest: writable and always behind the login.
const room: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: true }

function Where() {
  const location = useLocation()
  return <span data-testid="where">{location.pathname}</span>
}

/** What any other page would see of the display currency. */
function CurrencyProbe() {
  return <span data-testid="currency">{useCurrency().currency}</span>
}

function renderMenu(session: AuthSession | 'unreachable', extra: Record<string, ApiRoute> = {}) {
  const api = fakeApi({
    'GET /api/auth/session': () => (session === 'unreachable' ? json(502, { detail: 'Bad Gateway' }) : json(200, session)),
    ...extra,
  })
  const view = render(
    <QueryClientProvider client={createQueryClient()}>
      <CurrencyProvider>
        <ThemeProvider>
          <MemoryRouter initialEntries={['/menu']}>
            <Where />
            <CurrencyProbe />
            <Routes>
              <Route path="/menu" element={<Menu />} />
              <Route path="*" element={<span data-testid="elsewhere" />} />
            </Routes>
          </MemoryRouter>
        </ThemeProvider>
      </CurrencyProvider>
    </QueryClientProvider>,
  )
  return { api, ...view }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

describe('전체: the pages that are not tabs', () => {
  it('lists them as grouped rows: a name, one plain line, and where it leads', () => {
    renderMenu(open)
    expect(screen.getByRole('heading', { level: 1, name: '전체' })).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['내 투자', '기록', '더 깊이 보기', '설정'])

    const rows = (group: string) =>
      within(screen.getByRole('region', { name: group }))
        .getAllByRole('link')
        .map((a) => [a.getAttribute('href'), a.getAttribute('aria-labelledby'), a.getAttribute('aria-describedby')])
    // "내 투자 한눈에" folded into home (plan N); "내 돈 자세히", the one analysis page, leads 내 투자.
    // "내 기준" is the one place the limits are changed and the month review is a page of its own
    // (plan N); the rule check and the coach are gone from the menu (their addresses redirect).
    expect(rows('내 투자').map(([href]) => href)).toEqual(['/portfolio', '/my-standard', '/review'])
    expect(rows('기록').map(([href]) => href)).toEqual(['/transactions', '/import'])
    expect(rows('더 깊이 보기').map(([href]) => href)).toEqual(['/compare', '/projection'])

    for (const link of MENU_GROUPS.flatMap((g) => g.links)) {
      // The name is the title alone; the plain line is read after it as the description.
      const row = screen.getByRole('link', { name: link.title })
      expect(row).toHaveAttribute('href', link.to)
      expect(row).toHaveAccessibleDescription(link.description)
      // At least 52px tall for a thumb (64px), with an icon in front and a chevron behind.
      expect(row.className).toMatch(/\bmin-h-16\b/)
      expect(row.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(2)
    }
  })

  it('opens the page a row names', () => {
    renderMenu(open)
    fireEvent.click(screen.getByRole('link', { name: '장기 시뮬레이션' }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/projection$/)
    expect(screen.getByTestId('elsewhere')).toBeInTheDocument()
  })

  it('uses neither the gain/loss colours nor arrows anywhere', () => {
    const { container } = renderMenu(loggedIn)
    for (const el of container.querySelectorAll('[class]')) {
      expect(el.getAttribute('class')).not.toMatch(/\b(text|bg|border)-(gain|loss)\b/)
    }
    expect(container.textContent).not.toMatch(/[▲▼]/)
  })
})

describe('전체: settings', () => {
  it('switches the display currency for the whole app and remembers it', () => {
    renderMenu(open)
    const group = within(screen.getByRole('region', { name: '설정' })).getByRole('radiogroup', { name: '표시 통화' })
    expect(within(group).getAllByRole('radio').map((r) => r.textContent)).toEqual(['₩ 원화', '$ 달러'])
    expect(within(group).getByRole('radio', { name: '₩ 원화' })).toHaveAttribute('aria-checked', 'true')

    fireEvent.click(within(group).getByRole('radio', { name: '$ 달러' }))
    expect(within(group).getByRole('radio', { name: '$ 달러' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByTestId('currency')).toHaveTextContent('USD')
    expect(localStorage.getItem('asset-manager.currency')).toBe('USD')
  })

  it('switches the theme at once and remembers it', () => {
    renderMenu(open)
    const group = within(screen.getByRole('region', { name: '설정' })).getByRole('radiogroup', { name: '화면 테마' })
    expect(within(group).getAllByRole('radio').map((r) => r.textContent)).toEqual(['밝게', '어둡게', '시스템'])
    expect(document.documentElement.dataset.theme).toBe('light')

    fireEvent.click(within(group).getByRole('radio', { name: '어둡게' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    fireEvent.click(within(group).getByRole('radio', { name: '시스템' }))
    expect(document.documentElement.dataset.theme).toBe('system')
  })

  it('leaves both usable on the read-only demo: they are saved in this browser, not on the server', async () => {
    const { api } = renderMenu(demo)
    await waitFor(() => expect(api.count('GET /api/auth/session')).toBe(1))
    for (const radio of screen.getAllByRole('radio')) expect(radio).toBeEnabled()
    fireEvent.click(screen.getByRole('radio', { name: '어둡게' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    // Nothing was sent anywhere.
    expect(api.calls.map((c) => c.key)).toEqual(['GET /api/auth/session'])
  })
})

describe('전체: in a guest room', () => {
  it('ends the settings with one quiet line saying whose PC keeps the entries', async () => {
    renderMenu(room)
    const settings = within(screen.getByRole('region', { name: '설정' }))
    const notice = await settings.findByRole('note')
    expect(notice).toHaveTextContent(AUTH_TEXT.guestRoomNotice)
    expect(notice).toHaveTextContent('체험용 방이에요. 여기에 넣은 종목은 이 방을 연 사람의 PC에 저장돼요.')
    // Quiet: muted gray at a readable size, no amber (things to check), no blue (links), no red.
    expect(notice).toHaveClass('text-[13px]', 'text-muted')
    expect(notice.className).not.toMatch(/warn|accent|danger|gain|loss/)
    // Said once, and the settings and logout are all still there: a room is an ordinary writable instance.
    expect(screen.getAllByRole('note')).toHaveLength(1)
    expect(settings.getByRole('radiogroup', { name: '표시 통화' })).toBeInTheDocument()
    expect(settings.getByRole('button', { name: '로그아웃' })).toBeEnabled()
  })

  it.each([
    ['my own instance behind a login', loggedIn],
    ['a server without a login', open],
    ['the public demo', demo],
    ['a server that could not be asked', 'unreachable'],
  ] as const)('says nothing of the kind on %s', async (_, session) => {
    const { api } = renderMenu(session)
    await waitFor(() => expect(api.count('GET /api/auth/session')).toBe(1))
    // Give the answer a moment to arrive before concluding the line is absent.
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    expect(screen.queryByText(/체험용 방/)).not.toBeInTheDocument()
  })
})

describe('전체: logout', () => {
  it.each([
    ['a server without a login', open],
    ['the public demo', demo],
    ['a server that could not be asked', 'unreachable'],
  ] as const)('is not offered on %s', async (_, session) => {
    const { api } = renderMenu(session)
    await waitFor(() => expect(api.count('GET /api/auth/session')).toBe(1))
    // Give the answer a moment to arrive before concluding the row is absent.
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(screen.queryByRole('button', { name: '로그아웃' })).not.toBeInTheDocument()
    expect(screen.getByRole('radiogroup', { name: '화면 테마' })).toBeInTheDocument()
  })

  it('logs out and leaves for the login page', async () => {
    const { api } = renderMenu(loggedIn, { 'POST /api/auth/logout': noContent })
    fireEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/login$/))
    expect(api.count('POST /api/auth/logout')).toBe(1)
  })

  it('says so when it failed, stays on the page, and can be tried again', async () => {
    const { api } = renderMenu(loggedIn, { 'POST /api/auth/logout': () => json(502, { detail: 'Bad Gateway' }) })
    fireEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(AUTH_TEXT.logoutFailed)
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/menu$/)
    const button = screen.getByRole('button', { name: '로그아웃' })
    expect(button).toBeEnabled()
    fireEvent.click(button)
    await waitFor(() => expect(api.count('POST /api/auth/logout')).toBe(2))
  })
})
