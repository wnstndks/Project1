import { useState, type ComponentType, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { NAV_TEXT, PRIMARY_TABS, tabOf, type BackLink as BackLinkTarget, type TabId } from '../lib/nav'
import { CheckIcon, ChevronLeftIcon, HomeIcon, LearnIcon, MenuIcon, SearchIcon } from './navIcons'

const TAB_ICONS: Record<TabId, ComponentType<{ className?: string }>> = {
  home: HomeIcon,
  pretrade: CheckIcon,
  learn: LearnIcon,
  menu: MenuIcon,
}

const FOCUS_RING = 'focus-visible:outline-2 focus-visible:outline-accent'

/**
 * The four destinations, as ONE <nav> in two shapes:
 * - app form (below `lg`, the default): a bar fixed to the bottom of the screen, as wide as the
 *   screen, icon above label, each tab at least 56px tall. `env(safe-area-inset-bottom)` keeps it
 *   clear of a phone's home indicator. The shell pads the page by the same height.
 * - wide (from `lg`): the same links sit in the header row, icon beside label.
 * One element rather than two copies, so assistive tech and tests meet a single "주요 메뉴".
 *
 * The lit tab comes from `tabOf` (lib/nav.ts), not from each link's own address: 홈 stays lit on
 * a ticker page, 전체 on the pages listed there (/rules and /coach included). It is shown three ways at once
 * (tinted pill, bold ink label, accent icon) and never with the gain/loss colors.
 */
export function PrimaryNav({ pathname }: { pathname: string }) {
  const current = tabOf(pathname)?.id
  return (
    <nav
      aria-label={NAV_TEXT.primaryNav}
      className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:static lg:z-auto lg:border-0 lg:bg-transparent lg:pb-0"
    >
      <div className="mx-auto flex max-w-2xl lg:max-w-none lg:gap-1">
        {PRIMARY_TABS.map((tab) => {
          const active = tab.id === current
          const TabIcon = TAB_ICONS[tab.id]
          return (
            <Link
              key={tab.id}
              to={tab.to}
              aria-current={active ? 'page' : undefined}
              className={`group flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 py-1 text-[13px] ${FOCUS_RING} focus-visible:-outline-offset-2 lg:min-h-0 lg:flex-none lg:flex-row lg:gap-2 lg:rounded-full lg:px-4 lg:py-2 lg:text-[15px] ${
                active
                  ? 'font-bold text-ink lg:bg-accent-soft'
                  : 'font-medium text-muted hover:text-ink lg:text-ink-2 lg:hover:bg-hover'
              }`}
            >
              {/* In app form the pill behind the icon carries the lit and hover states; from `lg`
                  the whole link is the pill, so this one goes transparent. */}
              <span
                className={`flex h-7 w-14 items-center justify-center rounded-full lg:h-auto lg:w-auto lg:bg-transparent ${
                  active ? 'bg-accent-soft text-accent' : 'group-hover:bg-hover lg:group-hover:bg-transparent'
                }`}
              >
                <TabIcon className="size-6 lg:size-5" />
              </span>
              <span className="whitespace-nowrap">{tab.label}</span>
            </Link>
          )
        })}
      </div>
    </nav>
  )
}

/** "‹ 홈" on a page one level below a tab: a real link to the tab's route, not history.back. */
export function BackLink({ back }: { back: BackLinkTarget }) {
  return (
    // The link is 44px tall for touch; the negative margin keeps the page from starting too low.
    <div className="-mt-2 mb-1">
      <Link
        to={back.to}
        aria-label={back.name}
        className={`-ml-2 inline-flex min-h-11 items-center gap-0.5 rounded-lg px-2 text-[15px] font-semibold text-ink-2 hover:bg-hover hover:text-ink ${FOCUS_RING}`}
      >
        <ChevronLeftIcon className="size-4" />
        {back.label}
      </Link>
    </div>
  )
}

/**
 * Ticker search: uppercases what was typed and opens that ticker's page. The text is 16px in app
 * form because iOS zooms the whole page when a smaller input takes focus.
 */
export function SearchBox() {
  const navigate = useNavigate()
  const [search, setSearch] = useState('')

  const onSearch = (e: FormEvent) => {
    e.preventDefault()
    const symbol = search.trim().toUpperCase()
    if (symbol) navigate(`/assets/${encodeURIComponent(symbol)}`)
    setSearch('')
  }

  return (
    <form role="search" onSubmit={onSearch} className="relative ml-auto min-w-0">
      <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
      <input
        aria-label={NAV_TEXT.search}
        placeholder={NAV_TEXT.search}
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        enterKeyHint="search"
        autoCapitalize="characters"
        autoComplete="off"
        spellCheck={false}
        className="w-44 max-w-full rounded-full border border-line bg-surface py-2 pr-3 pl-9 text-base outline-none placeholder:text-muted focus:border-accent focus:ring-2 focus:ring-accent-soft lg:w-52 lg:py-1.5 lg:text-sm"
      />
    </form>
  )
}
