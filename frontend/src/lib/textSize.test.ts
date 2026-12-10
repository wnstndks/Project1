import { describe, expect, it } from 'vitest'

/**
 * Text a reader needs is at least 13px (CLAUDE.md; ISSUE-118: the asset page still had 12px lines).
 * Every component source is scanned for a smaller Tailwind size. Chart axis ticks and the labels
 * drawn on a chart are SVG `fontSize`, not classes, and are not covered: their figures are also
 * written beside the chart.
 */
const sources = import.meta.glob<string>(['../**/*.tsx', '!../**/*.test.tsx'], {
  query: '?raw',
  import: 'default',
  eager: true,
})
const SMALL = /\btext-(?:xs|\[(?:\d|1[0-2])(?:\.\d+)?px\])/

/** A glyph, not words: the one place a smaller size stays. */
const ALLOWED = [{ file: '../pages/Import.tsx', line: 'size-6 rounded-full border', why: 'the ✕ on a photo; its name is spoken' }]

describe('text size', () => {
  it('writes no informational text under 13px', () => {
    const small = Object.entries(sources).flatMap(([file, text]) =>
      text
        .split('\n')
        .map((line, i) => ({ line, at: `${file}:${i + 1}` }))
        .filter(({ line }) => SMALL.test(line) && !ALLOWED.some((a) => a.file === file && line.includes(a.line)))
        .map(({ at }) => at),
    )
    expect(Object.keys(sources).length).toBeGreaterThan(40)
    expect(small).toEqual([])
  })
})
