/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

import { backLinkOf, MENU_GROUPS, NAV_TEXT, placeOf, PRIMARY_TABS, tabOf } from './nav'

// The routes as the router has them (the test runs from the frontend root). `LOGIN_PATH` is an
// identifier there, not a quoted path, so the login page is not in this list; it has no shell.
const mainSource = readFileSync(resolve(process.cwd(), 'src/main.tsx'), 'utf8')
const routePatterns = Array.from(mainSource.matchAll(/path:\s*'([^']+)'/g), (m) => m[1]).filter((p) => p !== '*')
// Synthetic values for the `:param` segments.
const concrete = (pattern: string) => pattern.replace(':symbol', 'AAA').replace(':lessonId', 'lesson-one')

const tabId = (pathname: string) => tabOf(pathname)?.id ?? null

describe('the four destinations', () => {
  it('are 홈 · 사기 전 확인 · 배우기 · 전체, in that order, each opening its own first page', () => {
    expect(PRIMARY_TABS.map((t) => [t.label, t.to])).toEqual([
      ['홈', '/'],
      ['사기 전 확인', '/pretrade'],
      ['배우기', '/learn'],
      ['전체', '/menu'],
    ])
    for (const tab of PRIMARY_TABS) expect(tab.top[0]).toBe(tab.to)
    // The owner's rule from the usability pass: never more than five.
    expect(PRIMARY_TABS.length).toBeLessThanOrEqual(5)
  })

  it('light the right tab for every page', () => {
    const expected: Record<string, string> = {
      '/': 'home',
      '/assets/AAA': 'home',
      '/assets/BBB-USD': 'home',
      '/portfolio': 'home',
      '/welcome': 'home',
      '/pretrade': 'pretrade',
      '/learn': 'learn',
      '/learn/lesson-one': 'learn',
      '/menu': 'menu',
      '/my-standard': 'menu',
      '/review': 'menu',
      // Old addresses that redirect to "내 기준" (plan N): the same tab until they land.
      '/rules': 'menu',
      '/coach': 'menu',
      '/transactions': 'menu',
      '/import': 'menu',
      '/compare': 'menu',
      '/projection': 'menu',
    }
    for (const [pathname, id] of Object.entries(expected)) expect(tabId(pathname), pathname).toBe(id)
  })

  it('judge a path the way the router does: trailing slash and letter case do not matter', () => {
    expect(tabId('/coach/')).toBe('menu')
    expect(tabId('/Rules')).toBe('menu')
    expect(tabId('/Pretrade')).toBe('pretrade')
    expect(tabId('/learn/lesson-one/')).toBe('learn')
    expect(tabId('/assets/aaa')).toBe('home')
  })

  it('light nothing for a path the app has no page for', () => {
    for (const pathname of ['/nope', '/assets', '/assets/AAA/extra', '/learn/a/b', '/rules/extra', '/menu/extra', '/login']) {
      expect(placeOf(pathname), pathname).toBeNull()
      expect(backLinkOf(pathname), pathname).toBeNull()
    }
  })

  it('never claim one path for two tabs', () => {
    for (const pattern of routePatterns) {
      const pathname = concrete(pattern)
      const owners = PRIMARY_TABS.filter((t) => [...t.top, ...t.below].includes(pattern))
      expect(owners.map((t) => t.id), pattern).toHaveLength(1)
      expect(tabOf(pathname)?.id, pattern).toBe(owners[0].id)
    }
  })
})

describe('the map and the router agree', () => {
  it('found the routes in main.tsx', () => {
    expect(routePatterns).toContain('/')
    expect(routePatterns).toContain('/assets/:symbol')
    expect(routePatterns).toContain('/welcome')
    expect(routePatterns.length).toBeGreaterThanOrEqual(13)
  })

  it('gives every route in main.tsx a tab, so no page is left without a lit tab', () => {
    for (const pattern of routePatterns) expect(tabOf(concrete(pattern)), pattern).not.toBeNull()
  })

  it('names only routes that exist in main.tsx', () => {
    const named = PRIMARY_TABS.flatMap((t) => [...t.top, ...t.below])
    for (const pattern of named) expect(routePatterns, pattern).toContain(pattern)
    for (const link of MENU_GROUPS.flatMap((g) => g.links)) expect(routePatterns, link.to).toContain(link.to)
  })
})

describe('the link back to the tab', () => {
  it('is drawn on pages one level below a tab and leads to the tab itself', () => {
    const expected: Record<string, [string, string]> = {
      '/assets/AAA': ['/', '홈'],
      '/portfolio': ['/', '홈'],
      '/welcome': ['/', '홈'],
      '/learn/lesson-one': ['/learn', '배우기'],
      '/my-standard': ['/menu', '전체'],
      '/review': ['/menu', '전체'],
      '/transactions': ['/menu', '전체'],
      '/import': ['/menu', '전체'],
      '/compare': ['/menu', '전체'],
      '/projection': ['/menu', '전체'],
    }
    for (const [pathname, [to, label]] of Object.entries(expected)) {
      const back = backLinkOf(pathname)
      expect(back, pathname).not.toBeNull()
      expect([back!.to, back!.label], pathname).toEqual([to, label])
      // What is spoken contains what is seen.
      expect(back!.name).toContain(label)
      expect(back!.name).toMatch(/돌아가기$/)
    }
  })

  it('is not drawn on a tab’s own pages', () => {
    for (const pathname of ['/', '/pretrade', '/learn', '/menu']) {
      expect(backLinkOf(pathname), pathname).toBeNull()
    }
  })
})

describe('the 전체 page rows', () => {
  const links = MENU_GROUPS.flatMap((g) => g.links)

  it('are 내 투자, 기록, and 더 깊이 보기 with the expert pages', () => {
    expect(MENU_GROUPS.map((g) => g.title)).toEqual(['내 투자', '기록', '더 깊이 보기'])
    expect(MENU_GROUPS[1].links.map((l) => [l.title, l.to])).toEqual([['거래 내역', '/transactions'], ['가져오기', '/import']])
    expect(MENU_GROUPS[2].links.map((l) => [l.title, l.to])).toEqual([
      ['투자자 비교', '/compare'],
      ['장기 시뮬레이션', '/projection'],
    ])
    // "내 투자 한눈에" folded into home (plan N): no row opens the old page. "내 돈 자세히" (the one
    // analysis page, four tabs) leads 내 투자; the investor page keeps the investors and members only.
    // "내 기준" is the one place the limits are changed, and the month review is its own page.
    expect(MENU_GROUPS[0].links.map((l) => [l.title, l.to])).toEqual([
      ['내 돈 자세히', '/portfolio'],
      ['내 기준', '/my-standard'],
      ['이번 달 돌아보기', '/review'],
    ])
    expect(links.map((l) => l.to)).not.toContain('/rules')
    expect(links.map((l) => l.to)).not.toContain('/coach')
    expect(MENU_GROUPS[0].links[0].description).toBe('성과·구성·흔들림·앞으로를 봐요')
    expect(MENU_GROUPS[2].links.find((l) => l.to === '/compare')?.description).toBe('유명 투자자·의원 거래와 내 종목을 견줘요')
    expect(links.map((l) => l.to)).not.toContain('/welcome')
  })

  it('reach every page that is not a tab and has no other way in from the shell', () => {
    const menuTab = PRIMARY_TABS.find((t) => t.id === 'menu')!
    // A route that only redirects (`element: <Navigate …>`) is not a page of its own.
    const redirects = new Set(Array.from(mainSource.matchAll(/path:\s*'([^']+)',\s*element:\s*<Navigate\b/g), (m) => m[1]))
    expect([...redirects].sort()).toEqual(['/coach', '/rules', '/welcome'])
    for (const pattern of menuTab.below.filter((p) => !redirects.has(p))) expect(links.map((l) => l.to), pattern).toContain(pattern)
    for (const link of links) expect(redirects.has(link.to), link.to).toBe(false)
    // Each row opens a page with a link back to a tab, so nobody is stranded there.
    for (const link of links) expect(backLinkOf(link.to), link.to).not.toBeNull()
  })

  it('describe each page in one short plain line, without advice or promises', () => {
    const banned = /추천|사세요|파세요|오를|예상 수익|보장|반드시|확실히|무조건|틀림없이|저평가|고평가/
    for (const link of links) {
      expect(link.description.length, link.title).toBeGreaterThan(5)
      expect(link.description.length, link.title).toBeLessThanOrEqual(24)
      expect(link.description, link.title).not.toMatch(/[.\n]/)
      expect(`${link.title} ${link.description}`).not.toMatch(banned)
    }
  })
})

describe('shell wording', () => {
  it('keeps the disclaimer and the names assistive tech relies on', () => {
    expect(NAV_TEXT.footer).toContain('투자 조언이 아닙니다')
    expect(NAV_TEXT.primaryNav).toBe('주요 메뉴')
    expect(NAV_TEXT.search).toBe('종목 검색')
  })
})

describe('app name', () => {
  it('is Know Money, with its one line and the favicon as its mark', () => {
    expect(NAV_TEXT.brand).toBe('Know Money')
    expect(NAV_TEXT.tagline).toBe('돈은 아직 없어도, 아는 건 지금부터')
    expect(NAV_TEXT.logoSrc).toBe('/favicon.svg')
  })
})
