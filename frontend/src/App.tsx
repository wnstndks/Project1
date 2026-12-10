import { useEffect } from 'react'
import { Link, Navigate, NavigationType, Outlet, useLocation, useNavigationType } from 'react-router-dom'

import type { AuthSession } from './api/client'
import { useAuthSession } from './api/hooks'
import { BackLink, PrimaryNav, SearchBox } from './components/AppNav'
import { GlossaryProvider } from './components/GlossaryProvider'
import { SegmentedControl } from './components/ui'
import { BrandLogo, Wordmark } from './components/Wordmark'
import { AUTH_TEXT, loginPath } from './lib/auth'
import { useCurrency } from './lib/currency'
import { backLinkOf, CURRENCY_OPTIONS, footerOf, NAV_TEXT } from './lib/nav'
import { SessionProvider } from './lib/session'

/**
 * The gate in front of every page (D-035). It asks the server once what this browser may see:
 * - still asking: nothing is drawn yet, because every page request would come back 401;
 * - a login is required and there is no session: off to the login page, remembering this one.
 *   The same happens later when any request is answered 401 (`createQueryClient` marks the
 *   session logged out);
 * - otherwise the app, with the session handed down for the demo strip and `useDemoMode()`.
 * If the session request itself fails the app is drawn as before; the server still decides
 * every request, so this gate is a convenience, not the lock.
 */
export function Layout() {
  const session = useAuthSession()
  const location = useLocation()

  if (session.isPending) {
    return (
      <p role="status" className="py-16 text-center text-sm text-muted">
        {AUTH_TEXT.checking}
      </p>
    )
  }
  if (session.data?.auth_required && !session.data.authenticated) {
    return <Navigate to={loginPath(location)} replace />
  }
  return (
    <SessionProvider value={session.data ?? null}>
      {/* Inside the gate: the word cards are a protected route, never asked on the login page. */}
      <GlossaryProvider>
        <Shell session={session.data ?? null} />
      </GlossaryProvider>
    </SessionProvider>
  )
}

/**
 * A page opened from inside the app starts at its top. The tab bar is fixed to the bottom of the
 * screen, so it is pressed while scrolled deep into a long page; without this the next page would
 * open at that same depth. Pressing the tab one is already on does the same (every navigation
 * gets a new `key`). Two cases are left alone: back/forward (the browser restores the old
 * position), and an address carrying `?…` or `#…`, whose page scrolls to its own target
 * (`/transactions?check=1`, `/compare#congress`).
 */
function useStartAtTop() {
  const { key, search, hash } = useLocation()
  const type = useNavigationType()
  useEffect(() => {
    if (type === NavigationType.Pop || search || hash) return
    window.scrollTo(0, 0)
  }, [key, search, hash, type])
}

/**
 * The app shell. Four destinations (홈 · 사기 전 확인 · 배우기 · 전체, `lib/nav.ts`) in one of two forms:
 *
 * - app form, the default below `lg` (1024px), so also the usual ~770px desktop window: a slim top
 *   bar with only the brand and the ticker search, a tab bar fixed to the bottom of the screen
 *   (`PrimaryNav`), and the page in a centred 672px column. The wrapper is padded at the bottom by
 *   the bar's height plus the phone's safe area, so the bar never covers the footer.
 * - wide, from `lg`: one header row with the brand, the same four links, the search and the ₩/$
 *   switch, over the full-width page.
 *
 * Currency (below `lg`), theme and logout live on the 전체 page (`pages/Menu.tsx`), not here.
 * At the top of `main` the shell draws, on pages one level below a tab, a link back to the tab;
 * pages do not know about it.
 */
function Shell({ session }: { session: AuthSession | null }) {
  const { pathname } = useLocation()
  useStartAtTop()
  const { currency, setCurrency } = useCurrency()
  const back = backLinkOf(pathname)

  return (
    <div className="min-h-screen pb-[calc(3.75rem+env(safe-area-inset-bottom))] lg:pb-0">
      {session?.demo_mode && (
        // Neutral ink on purpose: this is a notice about the data, not a gain or a loss.
        <p role="status" className="bg-ink px-4 py-2 text-center text-[13px] font-medium text-surface">
          {AUTH_TEXT.demoBanner}
        </p>
      )}
      {/* The top bar is the page colour (mint breath, 2026-12-04): one surface with the page below. */}
      <header className="border-b border-line bg-page">
        <div className="mx-auto flex max-w-2xl items-center gap-3 px-4 py-2 lg:max-w-6xl lg:gap-6 lg:py-3">
          <Link
            to="/"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md text-[17px] whitespace-nowrap text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            {/* The mark is decoration: the link's name is the brand name alone ("Know Money"). */}
            <BrandLogo size={22} className="size-[22px]" />
            <Wordmark />
          </Link>
          <PrimaryNav pathname={pathname} />
          <SearchBox />
          <div className="hidden shrink-0 lg:block">
            <SegmentedControl label={NAV_TEXT.currency} value={currency} onChange={setCurrency} options={CURRENCY_OPTIONS} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-2xl px-4 py-5 lg:max-w-6xl lg:py-6">
        {back && <BackLink back={back} />}
        <Outlet />
      </main>
      <footer className="mx-auto max-w-2xl px-4 pb-8 text-[13px] text-muted lg:max-w-6xl">{footerOf(pathname)}</footer>
    </div>
  )
}
