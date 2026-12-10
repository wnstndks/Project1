import { matchPath } from 'react-router-dom'

import type { Currency } from './currency'
import type { Theme } from './theme'

/**
 * The map of the app shell: four destinations, and every word the shell and the "전체" page show.
 * Pure data and pure functions; the routes themselves live in `main.tsx`, and `nav.test.ts` reads
 * that file to check that every route has a place here.
 *
 * The tabs are for someone starting out (plan L §6): 홈 · 사기 전 확인 · 배우기 · 전체. The expert
 * pages (investor comparison, the long-run simulation) are under 전체 › 더 깊이 보기. "내 돈 자세히"
 * (`/portfolio`), "내 기준" and "이번 달 돌아보기" are 전체 › 내 투자 (plan N; the rule check and the
 * coach pages became "내 기준" and `/review`, and their old addresses redirect).
 *
 * A page is either a tab's own page (`top`) or one level below a tab (`below`). On a `below` page
 * the tab stays lit and the shell draws a link back to the tab's route. There is no second tab
 * row any more: the pages that had one are each a row of 더 깊이 보기.
 */
export type TabId = 'home' | 'pretrade' | 'learn' | 'menu'

export interface PrimaryTab {
  id: TabId
  label: string
  /** Where the tab's link goes. Always the first entry of `top`. */
  to: string
  /** Route patterns (as written in main.tsx) of the tab's own pages. */
  top: readonly string[]
  /** Route patterns of the pages one level below the tab. */
  below: readonly string[]
  /** Spoken name of the link back to this tab; the visible text is a chevron and `label`. */
  backName: string
}

export const PRIMARY_TABS: readonly PrimaryTab[] = [
  {
    id: 'home',
    label: '홈',
    to: '/',
    top: ['/'],
    // `/welcome` ("내 투자 한눈에") folded into home (plan N); the route only redirects to `/`.
    below: ['/assets/:symbol', '/portfolio', '/welcome'],
    backName: '홈으로 돌아가기',
  },
  {
    id: 'pretrade',
    label: '사기 전 확인',
    to: '/pretrade',
    top: ['/pretrade'],
    below: [],
    backName: '사기 전 확인으로 돌아가기',
  },
  {
    id: 'learn',
    label: '배우기',
    to: '/learn',
    top: ['/learn'],
    // `/learn/terms` is the glossary (용어 사전).
    below: ['/learn/terms', '/learn/:lessonId'],
    backName: '배우기 목록으로 돌아가기',
  },
  {
    id: 'menu',
    label: '전체',
    to: '/menu',
    top: ['/menu'],
    // `/rules` and `/coach` only redirect to `/my-standard` now (plan N); they keep the tab that
    // page has, so an old link lights the same tab for the moment before it lands.
    below: ['/my-standard', '/review', '/transactions', '/import', '/rules', '/coach', '/compare', '/projection'],
    backName: '전체 메뉴로 돌아가기',
  },
]

// The router's own matcher, so a trailing slash, letter case and `:param` segments are judged
// exactly as the routes in main.tsx are.
const matches = (patterns: readonly string[], pathname: string) =>
  patterns.some((path) => matchPath({ path, end: true }, pathname) !== null)

export interface Place {
  tab: PrimaryTab
  /** True on a page one level below the tab. */
  below: boolean
}

/** Which tab a path belongs to and at which level; null for a path the app has no page for. */
export function placeOf(pathname: string): Place | null {
  for (const tab of PRIMARY_TABS) {
    if (matches(tab.top, pathname)) return { tab, below: false }
    if (matches(tab.below, pathname)) return { tab, below: true }
  }
  return null
}

/** The tab to light up for a path. */
export function tabOf(pathname: string): PrimaryTab | null {
  return placeOf(pathname)?.tab ?? null
}

export interface BackLink {
  to: string
  /** Visible text, after the chevron. */
  label: string
  /** Accessible name; contains `label`, so what is seen is also what is spoken. */
  name: string
}

/** The link back to the tab, on pages one level below it. A real route, never history.back. */
export function backLinkOf(pathname: string): BackLink | null {
  const place = placeOf(pathname)
  if (!place?.below) return null
  return { to: place.tab.to, label: place.tab.label, name: place.tab.backName }
}

export type MenuIconId =
  | 'standard'
  | 'transactions'
  | 'import'
  | 'review'
  | 'portfolio'
  | 'compare'
  | 'projection'

export interface MenuLink {
  to: string
  icon: MenuIconId
  title: string
  /** One plain line saying what the page is for. */
  description: string
}

export interface MenuGroup {
  title: string
  links: readonly MenuLink[]
}

/** The link rows of the "전체" page, in order. Settings follow them (see `NAV_TEXT`). */
export const MENU_GROUPS: readonly MenuGroup[] = [
  {
    // "내 투자 한눈에" (`/welcome`) folded into home (plan N): the total, the S&P500 line and the
    // value history are on home's first card. "내 돈 자세히" is the app's one analysis page (plan N),
    // so it leads this group rather than sitting among the expert pages.
    title: '내 투자',
    links: [
      { to: '/portfolio', icon: 'portfolio', title: '내 돈 자세히', description: '성과·구성·흔들림·앞으로를 봐요' },
      // The one place the limits are changed (plan N): the rule and coach forms are in it now.
      { to: '/my-standard', icon: 'standard', title: '내 기준', description: '성향을 고르고 숫자를 정해요' },
      { to: '/review', icon: 'review', title: '이번 달 돌아보기', description: '한 달 동안 바뀐 돈을 돌아봐요' },
    ],
  },
  {
    title: '기록',
    links: [
      { to: '/transactions', icon: 'transactions', title: '거래 내역', description: '사고판 기록을 적고 고쳐요' },
      { to: '/import', icon: 'import', title: '가져오기', description: '보유 종목을 사진이나 입력으로 넣어요' },
    ],
  },
  {
    // The expert pages, moved here from the tab bar (plan L §6). The rule check and the coach are
    // gone (plan N): their forms are "내 기준", their results on home and the asset pages.
    title: '더 깊이 보기',
    links: [
      { to: '/compare', icon: 'compare', title: '투자자 비교', description: '유명 투자자·의원 거래와 내 종목을 견줘요' },
      { to: '/projection', icon: 'projection', title: '장기 시뮬레이션', description: '가정을 넣어 먼 미래 자산을 그려 봐요' },
    ],
  },
]

// Mutable arrays because that is what `SegmentedControl` takes.
type Options<T extends string> = { value: T; label: string }[]

export const CURRENCY_OPTIONS: Options<Currency> = [
  { value: 'KRW', label: '₩ 원화' },
  { value: 'USD', label: '$ 달러' },
]

export const THEME_OPTIONS: Options<Theme> = [
  { value: 'light', label: '밝게' },
  { value: 'dark', label: '어둡게' },
  { value: 'system', label: '시스템' },
]

/** Shell wording that is not about login (that stays in `lib/auth.ts`). */
export const NAV_TEXT = {
  /** The app's name as read aloud (link name, <title>, manifest). Drawn as "KNOW money", `lib/brand.ts`. */
  brand: 'Know Money',
  /** The one line under the name (login page, index.html's description). */
  tagline: '돈은 아직 없어도, 아는 건 지금부터',
  /** The small mark beside the name: the favicon itself, decorative (the name is the link text). */
  logoSrc: '/favicon.svg',
  primaryNav: '주요 메뉴',
  search: '종목 검색',
  menuTitle: '전체',
  settings: '설정',
  currency: '표시 통화',
  theme: '화면 테마',
  // The data source by its name only: the library that fetches it is a developer detail.
  footer: '시세: Yahoo Finance. 예측과 시뮬레이션은 참고용이며 투자 조언이 아닙니다.',
  /** The footer under a page that says its own not-advice line at its foot. */
  sourceFooter: '시세: Yahoo Finance.',
} as const

/**
 * Pages that end with their own not-advice line, worded for that page. Under them the shell's
 * footer gives only the price source, so the line is said once per screen (round 2 item 6).
 * Every other page gets the shell's full line as its one notice.
 */
export const OWN_NOTICE_PATHS: readonly string[] = ['/pretrade', '/my-standard']

/** The shell footer for a page. */
export const footerOf = (pathname: string): string =>
  OWN_NOTICE_PATHS.includes(pathname) ? NAV_TEXT.sourceFooter : NAV_TEXT.footer
