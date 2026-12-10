import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import { BRAND } from './brand'
import { NAV_TEXT } from './nav'

/**
 * The app's name and icons outside React: the tab title, the page description, the icon links in
 * index.html, the web manifest and the icon files in public/ (copied as they are into the build).
 */
const root = process.cwd()
const html = readFileSync(resolve(root, 'index.html'), 'utf8')
const doc = new DOMParser().parseFromString(html, 'text/html')
const publicFile = (href: string) => resolve(root, 'public', href.replace(/^\//, ''))

/** Width and height from a PNG's IHDR chunk. */
function pngSize(path: string): [number, number] {
  const bytes = readFileSync(path)
  expect(bytes.subarray(1, 4).toString('latin1'), path).toBe('PNG')
  return [bytes.readUInt32BE(16), bytes.readUInt32BE(20)]
}

describe('index.html', () => {
  it('names the tab Know Money and describes the app in its one line, Korean and English', () => {
    expect(doc.title).toBe('Know Money')
    expect(doc.title).toBe(NAV_TEXT.brand)
    const description = doc.querySelector('meta[name="description"]')?.getAttribute('content') ?? ''
    expect(description).toContain('Know Money')
    expect(description).toContain(BRAND.nameKo)
    expect(description).toContain(NAV_TEXT.tagline)
    expect(description).toContain(BRAND.taglineEn)
    expect(html).not.toMatch(/Asset Manager|Fondly/i)
  })

  it('links the SVG and PNG icons, the touch icon and the manifest, and every file exists', () => {
    const hrefs = {
      svg: doc.querySelector('link[rel="icon"][type="image/svg+xml"]')?.getAttribute('href'),
      png: doc.querySelector('link[rel="icon"][type="image/png"]')?.getAttribute('href'),
      touch: doc.querySelector('link[rel="apple-touch-icon"]')?.getAttribute('href'),
      manifest: doc.querySelector('link[rel="manifest"]')?.getAttribute('href'),
    }
    expect(hrefs).toEqual({
      svg: '/favicon.svg',
      png: '/favicon-32.png',
      touch: '/apple-touch-icon.png',
      manifest: '/manifest.webmanifest',
    })
    for (const href of Object.values(hrefs)) expect(existsSync(publicFile(href ?? '')), href ?? 'missing').toBe(true)
  })
})

describe('icons', () => {
  it('are PNGs of the size their names and links say', () => {
    expect(pngSize(publicFile('/favicon-32.png'))).toEqual([32, 32])
    expect(pngSize(publicFile('/apple-touch-icon.png'))).toEqual([180, 180])
    expect(pngSize(publicFile('/icon-192.png'))).toEqual([192, 192])
    expect(pngSize(publicFile('/icon-512.png'))).toEqual([512, 512])
  })

  it('draw the coin in glasses on its own teal disc, so it shows on light and dark tabs alike', () => {
    const svg = readFileSync(publicFile(NAV_TEXT.logoSrc), 'utf8')
    expect(svg).toMatch(/<circle [^>]*fill="#0E6B5C"/)
    expect(svg).toContain('<title>Know Money</title>')
    // Simple enough for 16px: no dotted rim, no smile, no text that depends on a font.
    expect(svg).not.toMatch(/stroke-dasharray|<text/)
  })
})

describe('manifest.webmanifest', () => {
  const manifest = JSON.parse(readFileSync(publicFile('/manifest.webmanifest'), 'utf8')) as {
    name: string
    short_name: string
    description: string
    start_url: string
    icons: { src: string; sizes: string; type: string }[]
  }

  it('names the app Know Money and carries its one line', () => {
    expect(manifest.name).toBe(NAV_TEXT.brand)
    expect(manifest.short_name).toBe(NAV_TEXT.brand)
    expect(manifest.short_name.length).toBeLessThanOrEqual(12) // fits under a home-screen icon
    expect(manifest.description).toContain(NAV_TEXT.tagline)
    expect(manifest.description).toContain(BRAND.taglineEn)
    expect(manifest.start_url).toBe('/')
  })

  it('lists icons that exist, at the sizes they claim', () => {
    expect(manifest.icons.map((i) => i.sizes)).toEqual(expect.arrayContaining(['192x192', '512x512']))
    for (const icon of manifest.icons) {
      const path = publicFile(icon.src)
      expect(existsSync(path), icon.src).toBe(true)
      if (icon.type === 'image/png') {
        const [w, h] = pngSize(path)
        expect(`${w}x${h}`, icon.src).toBe(icon.sizes)
      }
    }
  })
})

describe('brand colours in index.css', () => {
  const css = readFileSync(resolve(root, 'src/index.css'), 'utf8')
  const tokens = (selector: string): Record<string, string> => {
    const open = css.indexOf('{', css.indexOf(selector))
    const body = css.slice(open + 1, css.indexOf('}', open))
    return Object.fromEntries(
      [...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim().toLowerCase()]),
    )
  }
  const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const luminance = (hex: string) => {
    const [r, g, b] = rgb(hex).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const contrast = (a: string, b: string) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
    return (hi + 0.05) / (lo + 0.05)
  }
  const hue = (hex: string) => {
    const [r, g, b] = rgb(hex)
    const max = Math.max(r, g, b)
    const d = max - Math.min(r, g, b)
    if (d === 0) return 0
    const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
    return (h * 60 + 360) % 360
  }

  it('uses the logo teal and mint on a mint page with white cards in the light theme (mint breath)', () => {
    const t = tokens(':root {')
    expect(t['--brand']).toBe('#0e6b5c')
    expect(t['--brand-soft']).toBe('#ddf1ea')
    expect(t['--page']).toBe('#edf5f1')
    expect(t['--surface']).toBe('#ffffff') // cards stay white on the mint page
    expect(t['--ink']).toBe('#14201d')
    expect(t['--muted']).toBe('#5b6b66')
    expect(css).toMatch(/--color-brand:\s*var\(--brand\);/)
    expect(css).toMatch(/--color-brand-soft:\s*var\(--brand-soft\);/)
  })

  it.each([
    ['light', ':root {'],
    ['dark', ":root[data-theme='dark']"],
  ])('gives the accent the brand teal, never the loss blue, in the %s theme', (_, selector) => {
    const t = tokens(selector)
    // One colour, one meaning: blue is for losses only, so links and the selected tab are teal.
    expect(t['--accent']).toBe(t['--brand'])
    expect(t['--accent-soft']).toBe(t['--brand-soft'])
    expect(t['--accent']).not.toBe(t['--loss'])
    expect(hue(t['--accent'])).toBeGreaterThanOrEqual(150)
    expect(hue(t['--accent'])).toBeLessThanOrEqual(185)
    // Readable text wherever it sits, the selected tab's tint included (WCAG 4.5:1).
    for (const bg of ['--surface', '--page', '--fill', '--accent-soft']) {
      expect(contrast(t['--accent'], t[bg]), `--accent on ${bg}`).toBeGreaterThanOrEqual(4.5)
    }
    // A filled accent button writes its label in the card tone.
    expect(contrast(t['--surface'], t['--accent'])).toBeGreaterThanOrEqual(4.5)
    // Body, muted, gain, loss and warning text stay readable on the page, the cards and the fill.
    for (const fg of ['--ink', '--ink-2', '--muted', '--gain', '--loss', '--warn']) {
      for (const bg of ['--surface', '--page', '--fill']) {
        expect(contrast(t[fg], t[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })
})

describe('mint breath page colours (2026-12-04)', () => {
  const css = readFileSync(resolve(root, 'src/index.css'), 'utf8')
  const tokens = (selector: string): Record<string, string> => {
    const open = css.indexOf('{', css.indexOf(selector))
    const body = css.slice(open + 1, css.indexOf('}', open))
    return Object.fromEntries(
      [...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim().toLowerCase()]),
    )
  }
  const light = tokens(':root {')
  const dark = tokens(":root[data-theme='dark']")
  const luminance = (hex: string) =>
    [1, 3, 5]
      .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)

  it('draws the dark theme in teal-black, the logo family, not the old purple-grey', () => {
    expect(dark['--page']).toBe('#0d1613')
    expect(dark['--surface']).toBe('#15211d')
    expect(dark['--ink']).toBe('#e6efeb')
    expect(dark['--muted']).toBe('#93a39d')
    expect(dark['--accent']).toBe('#4fc1a6')
    expect(dark['--accent-soft']).toBe('#173a33')
    // Every neutral of both themes leans green (G is the largest channel), none purple (B over G).
    for (const t of [light, dark]) {
      for (const name of ['--page', '--fill', '--ink', '--ink-2', '--muted', '--grid', '--axis']) {
        const [r, g, b] = [1, 3, 5].map((i) => parseInt(t[name].slice(i, i + 2), 16))
        expect(g, name).toBeGreaterThanOrEqual(r)
        expect(g, name).toBeGreaterThanOrEqual(b)
      }
    }
    for (const old of ['#f7f2e9', '#17161c', '#211f28', '#2d2b35']) expect(css).not.toContain(old)
  })

  it('makes the fill a touch darker than the page in light, so a field still shows on it', () => {
    expect(luminance(light['--fill'])).toBeLessThan(luminance(light['--page']))
    expect(luminance(light['--page'])).toBeLessThan(luminance(light['--surface']))
  })

  it('paints the browser bar and the install splash in the same page colour', () => {
    const page = readFileSync(resolve(root, 'index.html'), 'utf8')
    const bar = new DOMParser().parseFromString(page, 'text/html').querySelector('meta[name="theme-color"]')
    expect(bar?.getAttribute('content')).toBe(light['--page'])
    const manifest = JSON.parse(readFileSync(publicFile('/manifest.webmanifest'), 'utf8')) as Record<string, string>
    expect(manifest.background_color).toBe(light['--page'])
    expect(manifest.theme_color).toBe(light['--page'])
    expect(readFileSync(publicFile('/theme-init.js'), 'utf8')).toContain(`'${dark['--page']}'`)
  })
})

describe('the first chart colour keeps clear of the meaning colours (ISSUE-108)', () => {
  const css = readFileSync(resolve(root, 'src/index.css'), 'utf8')
  const tokens = (selector: string): Record<string, string> => {
    const open = css.indexOf('{', css.indexOf(selector))
    const body = css.slice(open + 1, css.indexOf('}', open))
    return Object.fromEntries(
      [...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim().toLowerCase()]),
    )
  }
  // OKLab ΔE ×100, the dataviz validator's measure (`scripts/validate_palette.js`), with its Machado
  // (severity 1.0) protan/deutan simulation.
  const lin = (hex: string) =>
    [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  const MACHADO: Record<'protan' | 'deutan', number[][]> = {
    protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  }
  const simulate = (c: number[], kind?: 'protan' | 'deutan') =>
    kind ? MACHADO[kind].map((row) => Math.max(0, Math.min(1, row[0] * c[0] + row[1] * c[1] + row[2] * c[2]))) : c
  const oklab = ([r, g, b]: number[]) => {
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ]
  }
  const deltaE = (a: string, b: string, kind?: 'protan' | 'deutan') => {
    const [x, y] = [oklab(simulate(lin(a), kind)), oklab(simulate(lin(b), kind))]
    return 100 * Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2])
  }

  /** Normal vision: the validator's floor, below which full-colour readers cannot tell two apart. */
  const NORMAL_MIN = 15
  /** Simulated protan/deutan vision against the loss blue: the validator's target. */
  const CVD_MIN = 8

  it('measures like the validator', () => {
    // Pairs the validator reported (light): series-1 against the loss blue 16.8 normal, 8.1 protan.
    expect(deltaE('#8e44ad', '#1b64da')).toBeCloseTo(16.8, 0)
    expect(deltaE('#8e44ad', '#1b64da', 'protan')).toBeCloseTo(8.1, 0)
  })

  it.each([
    ['light', ':root {'],
    ['dark', ":root[data-theme='dark']"],
  ])('is far from loss, accent, warn, gain and the second series in the %s theme', (_, selector) => {
    const t = tokens(selector)
    for (const other of ['--loss', '--loss-mark', '--accent', '--warn', '--gain', '--gain-mark', '--series-2']) {
      expect(deltaE(t['--series-1'], t[other]), `--series-1 vs ${other}`).toBeGreaterThanOrEqual(NORMAL_MIN)
    }
    // The "총 자산" line sits under a blue loss figure on home: told apart in colour blindness too.
    for (const kind of ['protan', 'deutan'] as const) {
      expect(deltaE(t['--series-1'], t['--loss'], kind), `--series-1 vs --loss (${kind})`).toBeGreaterThanOrEqual(CVD_MIN)
    }
    // A mark on a card still clears 3:1 (non-text contrast).
    const lum = (hex: string) => lin(hex).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)
    const [hi, lo] = [lum(t['--series-1']), lum(t['--surface'])].sort((x, y) => y - x)
    expect((hi + 0.05) / (lo + 0.05)).toBeGreaterThanOrEqual(3)
  })
})
