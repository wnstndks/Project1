import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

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
  it('names the tab Fondly and describes the app in its one line', () => {
    expect(doc.title).toBe(NAV_TEXT.brand)
    const description = doc.querySelector('meta[name="description"]')?.getAttribute('content') ?? ''
    expect(description).toContain('Fondly')
    expect(description).toContain(NAV_TEXT.tagline)
    expect(html).not.toMatch(/Asset Manager/i)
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

  it('draw the mark on its own tile, so it shows on light and dark tabs alike', () => {
    const svg = readFileSync(publicFile(NAV_TEXT.logoSrc), 'utf8')
    expect(svg).toMatch(/<rect [^>]*fill="#FFB38A"/)
    expect(svg).toContain('<title>Fondly</title>')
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

  it('names the app Fondly and carries its one line', () => {
    expect(manifest.name).toBe('Fondly')
    expect(manifest.short_name).toBe('Fondly')
    expect(manifest.description).toContain(NAV_TEXT.tagline)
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
