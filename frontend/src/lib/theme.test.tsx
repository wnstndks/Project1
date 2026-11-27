/// <reference types="node" />
import { act, cleanup, render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { DEFAULT_THEME, readStoredTheme, THEME_STORAGE_KEY, ThemeProvider, useTheme } from './theme'

// Vitest resolves a `.css?raw` import to an empty string, so the stylesheet is read from disk
// (the test runs from the frontend root).
const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8')

function Probe() {
  const { theme, setTheme } = useTheme()
  return (
    <div>
      <output data-testid="theme">{theme}</output>
      <button type="button" onClick={() => setTheme('dark')}>
        dark
      </button>
      <button type="button" onClick={() => setTheme('system')}>
        system
      </button>
    </div>
  )
}

describe('ThemeProvider', () => {
  afterEach(() => {
    cleanup()
    localStorage.clear()
    delete document.documentElement.dataset.theme
  })

  it('defaults to light, whatever the OS prefers, and writes it to <html data-theme>', () => {
    expect(DEFAULT_THEME).toBe('light')
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )
    expect(screen.getByTestId('theme')).toHaveTextContent('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('stores a choice and reflects it on <html> at once', () => {
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )
    act(() => screen.getByText('dark').click())
    expect(screen.getByTestId('theme')).toHaveTextContent('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    act(() => screen.getByText('system').click())
    expect(document.documentElement.dataset.theme).toBe('system')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system')
  })

  it('still works when storage throws (private mode, blocked site data)', () => {
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked', 'QuotaExceededError')
    })
    try {
      expect(readStoredTheme()).toBe('light')
      render(
        <ThemeProvider>
          <Probe />
        </ThemeProvider>,
      )
      expect(document.documentElement.dataset.theme).toBe('light')
      act(() => screen.getByText('dark').click())
      // The choice applies for this page even though it cannot be remembered.
      expect(screen.getByTestId('theme')).toHaveTextContent('dark')
      expect(document.documentElement.dataset.theme).toBe('dark')
    } finally {
      getItem.mockRestore()
      setItem.mockRestore()
    }
  })

  it('restores the stored choice and ignores garbage', () => {
    localStorage.setItem(THEME_STORAGE_KEY, 'dark')
    expect(readStoredTheme()).toBe('dark')
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )
    expect(screen.getByTestId('theme')).toHaveTextContent('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    cleanup()
    localStorage.setItem(THEME_STORAGE_KEY, 'sepia')
    expect(readStoredTheme()).toBe('light')
  })
})

describe('first-paint theme preset (public/theme-init.js)', () => {
  const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
  const preset = readFileSync(resolve(process.cwd(), 'public/theme-init.js'), 'utf8')
  // The file is served as is and run by a plain <script>, so running its text is the same thing.
  const run = () => new Function(preset)()

  afterEach(() => {
    localStorage.clear()
    delete document.documentElement.dataset.theme
  })

  it('is a blocking same-origin file in <head>, and index.html has no inline script (CSP script-src self)', () => {
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const scripts = Array.from(doc.querySelectorAll('script'))
    expect(scripts.length).toBeGreaterThan(0)
    for (const s of scripts) {
      expect(s.getAttribute('src'), 'every script comes from a file').toMatch(/^\//)
      expect(s.textContent?.trim()).toBe('')
    }
    const tag = doc.querySelector('head script[src="/theme-init.js"]')
    expect(tag).not.toBeNull()
    for (const attr of ['async', 'defer', 'type']) expect(tag!.hasAttribute(attr)).toBe(false)
    // Inline handlers and style attributes would need 'unsafe-inline' as well.
    expect(html).not.toMatch(/\son[a-z]+\s*=/i)
    expect(html).not.toMatch(/\sstyle\s*=/i)
  })

  it('uses the same storage key as the provider', () => {
    expect(preset).toContain(`'${THEME_STORAGE_KEY}'`)
  })

  it('applies a stored dark or system choice and leaves everything else alone', () => {
    document.documentElement.dataset.theme = 'light' // what index.html ships with
    for (const stored of ['dark', 'system'] as const) {
      localStorage.setItem(THEME_STORAGE_KEY, stored)
      run()
      expect(document.documentElement.dataset.theme).toBe(stored)
      document.documentElement.dataset.theme = 'light'
    }
    for (const stored of ['light', 'sepia']) {
      localStorage.setItem(THEME_STORAGE_KEY, stored)
      run()
      expect(document.documentElement.dataset.theme).toBe('light')
    }
    localStorage.clear()
    run()
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('keeps the default when storage throws', () => {
    document.documentElement.dataset.theme = 'light'
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    try {
      expect(run).not.toThrow()
      expect(document.documentElement.dataset.theme).toBe('light')
    } finally {
      getItem.mockRestore()
    }
  })
})

describe('index.css theme tokens', () => {
  const block = (selector: string): string[] => {
    const start = css.indexOf(selector)
    expect(start, `${selector} present`).toBeGreaterThan(-1)
    const open = css.indexOf('{', start)
    const close = css.indexOf('}', open)
    return css
      .slice(open + 1, close)
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
  }

  it('applies dark tokens only on an explicit choice or on system + OS dark, never on OS dark alone', () => {
    expect(css).not.toMatch(/@media \(prefers-color-scheme: dark\)\s*\{\s*:root\s*\{/)
    expect(css).toMatch(/@media \(prefers-color-scheme: dark\)\s*\{\s*:root\[data-theme='system'\]/)
    expect(css).toMatch(/^:root\[data-theme='dark'\]/m)
  })

  it('keeps the two dark blocks identical, color-scheme included', () => {
    const explicit = block(":root[data-theme='dark']")
    const system = block(":root[data-theme='system']")
    expect(explicit).toContain('color-scheme: dark;')
    expect(explicit).toEqual(system)
    // Every light token has a dark counterpart.
    const light = block(':root {').filter((l) => l.startsWith('--')).map((l) => l.split(':')[0])
    const dark = explicit.filter((l) => l.startsWith('--')).map((l) => l.split(':')[0])
    expect(dark).toEqual(light)
  })

  // --- one colour, one meaning ---------------------------------------------------------------------

  const tokens = (selector: string): Record<string, string> =>
    Object.fromEntries(
      block(selector)
        .filter((l) => l.startsWith('--'))
        .map((l) => {
          const [name, value] = l.replace(/;$/, '').split(':')
          return [name.trim(), value.trim().toLowerCase()]
        }),
    )
  const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  /** Hue in degrees (0 red, 45 amber, 215 blue). */
  const hue = (hex: string): number => {
    const [r, g, b] = rgb(hex).map((v) => v / 255)
    const max = Math.max(r, g, b)
    const d = max - Math.min(r, g, b)
    if (d === 0) return 0
    const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
    return (h * 60 + 360) % 360
  }
  const hueGap = (a: string, b: string) => {
    const d = Math.abs(hue(a) - hue(b))
    return Math.min(d, 360 - d)
  }
  const luminance = (hex: string) => {
    const [r, g, b] = rgb(hex).map((v) => {
      const c = v / 255
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const contrast = (a: string, b: string) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
    return (hi + 0.05) / (lo + 0.05)
  }

  it.each([
    ['light', ':root {'],
    ['dark', ":root[data-theme='dark']"],
  ])('keeps the warning colour its own in the %s theme: amber, never the gain red or the loss blue', (_, selector) => {
    const t = tokens(selector)
    for (const name of ['--warn', '--warn-soft', '--gain', '--loss', '--accent', '--danger', '--surface', '--page']) {
      expect(t[name], name).toMatch(/^#[0-9a-f]{6}$/)
    }
    // Not the same value as any colour that already means something else...
    for (const other of ['--gain', '--loss', '--accent', '--danger', '--gain-mark', '--loss-mark']) {
      expect(t['--warn'], `--warn vs ${other}`).not.toBe(t[other])
      expect(t['--warn-soft'], `--warn-soft vs ${other}`).not.toBe(t[other])
    }
    // ...and not a near miss either: amber sits between orange and yellow, well away from the
    // gain red (hue near 355) and the loss blue (hue near 215).
    expect(hue(t['--warn'])).toBeGreaterThanOrEqual(30)
    expect(hue(t['--warn'])).toBeLessThanOrEqual(55)
    expect(hue(t['--warn-soft'])).toBeGreaterThanOrEqual(30)
    expect(hue(t['--warn-soft'])).toBeLessThanOrEqual(55)
    expect(hueGap(t['--warn'], t['--gain'])).toBeGreaterThanOrEqual(30)
    expect(hueGap(t['--warn'], t['--danger'])).toBeGreaterThanOrEqual(30)
    expect(hueGap(t['--warn'], t['--loss'])).toBeGreaterThanOrEqual(120)
    // Readable as text on its own tint, on a card and on the page (WCAG 4.5:1).
    for (const bg of ['--warn-soft', '--surface', '--page']) {
      expect(contrast(t['--warn'], t[bg]), `--warn on ${bg}`).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('maps the warning colour to Tailwind and pads cards from one variable', () => {
    expect(css).toMatch(/--color-warn:\s*var\(--warn\)/)
    expect(css).toMatch(/--color-warn-soft:\s*var\(--warn-soft\)/)
    // The card's padding and the "bleed to the card's edge" helper read the same variable, so a
    // table inside a card cannot stick out when the padding changes (ISSUE-063).
    expect(css).toMatch(/\.card-pad\s*\{\s*padding:\s*var\(--card-pad\);\s*\}/)
    expect(css).toMatch(/\.card-bleed\s*\{\s*margin-inline:\s*calc\(var\(--card-pad\) \* -1\);\s*\}/)
    expect(css).toMatch(/\.card-px\s*\{\s*padding-inline:\s*var\(--card-pad\);\s*\}/)
    expect(css).toMatch(/html\s*\{\s*--card-pad:\s*1\.25rem;\s*\}/)
    expect(css).toMatch(/@media \(min-width: 40rem\)\s*\{\s*html\s*\{\s*--card-pad:\s*1\.5rem;/)
  })
})
