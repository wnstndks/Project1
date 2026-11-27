import { describe, expect, it } from 'vitest'

/**
 * One colour, one meaning. `--danger` is the same red as `--gain`, so any red error, chip or button
 * reads like a profit. Red is only for gains (`text-gain`); something that needs a look uses the amber
 * warn tone, an error the warn tone or the neutral ink. The `--danger` token stays in index.css but
 * no source file may use it. Test files are skipped: they name the class only to assert its absence.
 */
const sources = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../api/schema.d.ts'], {
  query: '?raw',
  import: 'default',
  eager: true,
})

/** Files allowed to use a danger class, with the reason. Keep it empty. */
const ALLOWED: Record<string, string> = {}

const DANGER_CLASS = /\b(?:text|bg|border|ring|fill|stroke|outline|divide|decoration)-danger\b|var\(--danger\)/

/**
 * The only files that may name `text-gain` / `text-loss`: the gain/loss helpers every profit,
 * loss and day-move figure goes through. A buy, a sell, a delete button or a chip is not a gain
 * or a loss, so it uses ink (ISSUE-078).
 */
const PNL_FILES: Record<string, string> = {
  './format.ts': '`changeMark` and `ChangeTone`: the one direction cue for every 손익·변동 figure',
}

const PNL_CLASS = /\btext-(?:gain|loss)\b/

describe('colour roles', () => {
  it('reads the source files', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(50)
  })

  it('never uses the danger red outside the allow-list (red means a gain)', () => {
    const offenders = Object.entries(sources)
      .filter(([path]) => !(path in ALLOWED))
      .flatMap(([path, text]) =>
        text
          .split('\n')
          .map((line, i) => ({ line, at: `${path}:${i + 1}` }))
          .filter(({ line }) => DANGER_CLASS.test(line))
          .map(({ at, line }) => `${at}  ${line.trim()}`),
      )
    expect(offenders).toEqual([])
  })

  it('keeps the gain red and the loss blue for gains and losses only (ISSUE-078)', () => {
    const found = Object.entries(sources)
      .filter(([path]) => !(path in PNL_FILES))
      .flatMap(([path, text]) =>
        text
          .split('\n')
          .map((line, i) => ({ line, at: `${path}:${i + 1}` }))
          .filter(({ line }) => PNL_CLASS.test(line))
          .map(({ at, line }) => `${at}  ${line.trim()}`),
      )
    expect(found).toEqual([])
    // The allowed files still exist and still use the classes, so the list cannot go stale.
    for (const path of Object.keys(PNL_FILES)) expect(sources[path], path).toMatch(PNL_CLASS)
  })
})
