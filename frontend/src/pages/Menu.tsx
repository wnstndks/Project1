import { useId, type ComponentType, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useAuthSession, useLogout } from '../api/hooks'
import {
  ChevronRightIcon,
  CoachIcon,
  CompareIcon,
  CurrencyIcon,
  ImportIcon,
  LogoutIcon,
  PortfolioIcon,
  ProjectionIcon,
  RulesIcon,
  StandardIcon,
  ThemeIcon,
  TransactionsIcon,
  WelcomeIcon,
} from '../components/navIcons'
import { SegmentedControl } from '../components/ui'
import { AUTH_TEXT, LOGIN_PATH } from '../lib/auth'
import { useCurrency } from '../lib/currency'
import { CURRENCY_OPTIONS, MENU_GROUPS, NAV_TEXT, THEME_OPTIONS, type MenuIconId, type MenuLink } from '../lib/nav'
import { isGuestRoom } from '../lib/session'
import { useTheme } from '../lib/theme'

const LINK_ICONS: Record<MenuIconId, ComponentType<{ className?: string }>> = {
  welcome: WelcomeIcon,
  standard: StandardIcon,
  transactions: TransactionsIcon,
  import: ImportIcon,
  rules: RulesIcon,
  coach: CoachIcon,
  portfolio: PortfolioIcon,
  compare: CompareIcon,
  projection: ProjectionIcon,
}

const ROW = 'flex min-h-16 items-center gap-3 rounded-xl px-3 py-3'
const ROW_FOCUS = 'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent'

/**
 * The square behind a row's icon. Neutral gray on purpose: the accent tint means "this is the
 * tab you are on" in the tab bar, amber means "check this" on home, and red/blue are gain/loss.
 */
function Tile({ children }: { children: ReactNode }) {
  return (
    <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-fill text-ink-2">
      {children}
    </span>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="mb-2 px-2 text-sm font-bold text-ink-2">
        {title}
      </h2>
      <div className="rounded-2xl bg-surface p-2">{children}</div>
    </section>
  )
}

/** A whole-row link. The title is its name and the plain line under it its description. */
function LinkRow({ link }: { link: MenuLink }) {
  const id = useId()
  const LinkIcon = LINK_ICONS[link.icon]
  return (
    <li>
      <Link
        to={link.to}
        aria-labelledby={`${id}-title`}
        aria-describedby={`${id}-desc`}
        className={`${ROW} hover:bg-hover ${ROW_FOCUS}`}
      >
        <Tile>
          <LinkIcon />
        </Tile>
        <span className="min-w-0 flex-1">
          <span id={`${id}-title`} className="block text-base font-bold text-ink">
            {link.title}
          </span>
          <span id={`${id}-desc`} className="mt-0.5 block text-[13px] text-muted">
            {link.description}
          </span>
        </span>
        <ChevronRightIcon className="size-4 text-muted" />
      </Link>
    </li>
  )
}

/**
 * A setting: icon and name on the left, its switch on the right. On a narrow phone the switch
 * drops to its own line instead of squeezing the name (`flex-auto` keeps the name's width when
 * the row decides whether to wrap).
 */
function SettingRow({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className={`${ROW} flex-wrap gap-y-2`}>
      <Tile>{icon}</Tile>
      <span className="flex-auto text-base font-bold whitespace-nowrap text-ink">{title}</span>
      <div className="ml-auto max-w-full shrink-0">{children}</div>
    </div>
  )
}

/**
 * "전체" (`/menu`), the fourth tab: every page that is not a tab of its own, as grouped rows (내 투자,
 * 기록, and 더 깊이 보기 for the expert pages that left the tab bar), and
 * the settings that used to crowd the header (display currency, theme, logout). The rows and
 * their wording come from `lib/nav.ts`.
 *
 * Currency and theme are this browser's own preferences (localStorage), not writes to the server,
 * so they stay usable on the read-only demo. Logout appears only on a server with a login and
 * behaves as it did in the header: the cache is cleared, then the login page asks afresh; a
 * failure is said here and the user stays logged in.
 *
 * In a guest room (D-038) the settings end with one quiet line saying whose PC keeps what the
 * guest enters: the same sentence the login page showed, for anyone who wonders later.
 */
export function Menu() {
  const navigate = useNavigate()
  const session = useAuthSession()
  const logout = useLogout()
  const { currency, setCurrency } = useCurrency()
  const { theme, setTheme } = useTheme()
  const loggedIn = session.data?.auth_required === true && session.data.authenticated

  return (
    <div className="space-y-6">
      <h1 className="text-[22px] font-bold text-ink">{NAV_TEXT.menuTitle}</h1>

      {MENU_GROUPS.map((group) => (
        <Group key={group.title} title={group.title}>
          <ul>
            {group.links.map((link) => (
              <LinkRow key={link.to} link={link} />
            ))}
          </ul>
        </Group>
      ))}

      <Group title={NAV_TEXT.settings}>
        <SettingRow icon={<CurrencyIcon />} title={NAV_TEXT.currency}>
          <SegmentedControl label={NAV_TEXT.currency} value={currency} onChange={setCurrency} options={CURRENCY_OPTIONS} />
        </SettingRow>
        <SettingRow icon={<ThemeIcon />} title={NAV_TEXT.theme}>
          <SegmentedControl label={NAV_TEXT.theme} value={theme} onChange={setTheme} options={THEME_OPTIONS} />
        </SettingRow>
        {loggedIn && (
          <>
            <button
              type="button"
              disabled={logout.isPending}
              // The cache is cleared by the hook first; then the login page asks the server afresh.
              onClick={() => logout.mutate(undefined, { onSuccess: () => navigate(LOGIN_PATH, { replace: true }) })}
              className={`${ROW} w-full text-left hover:bg-hover disabled:opacity-50 ${ROW_FOCUS}`}
            >
              <Tile>
                <LogoutIcon />
              </Tile>
              <span className="text-base font-bold text-ink">
                {logout.isPending ? AUTH_TEXT.loggingOut : AUTH_TEXT.logout}
              </span>
            </button>
            {logout.error ? (
              <p role="alert" className="px-3 pb-3 text-sm text-warn">
                {AUTH_TEXT.logoutFailed}
              </p>
            ) : null}
          </>
        )}
        {isGuestRoom(session.data) && (
          // Muted gray, no icon: a fact to find when wanted, not something to act on.
          <p role="note" className="px-3 pt-1 pb-3 text-[13px] text-muted">
            {AUTH_TEXT.guestRoomNotice}
          </p>
        )}
      </Group>
    </div>
  )
}
