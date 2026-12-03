import { describe, expect, it } from 'vitest'

/**
 * Words a screen must not carry, checked over every non-test source file (the same scan as
 * `colorRoles.test.ts`). Test files are skipped: they name the words only to assert their absence.
 * Generated API types (`schema.d.ts`) and test fixtures are skipped too.
 *
 * - The old rule names (ISSUE-074): the chips are 손절선 아래 / 고점에서 내려옴 / 60일 평균 아래 /
 *   더 살지 볼 때 / 팔지 다시 볼 때 / 그대로 두기, and no sentence or comment may keep the old ones.
 * - Setting and model names (ISSUE-077): a beginner cannot act on `AM_…` or "LightGBM", so no
 *   string or JSX text names one. Comments may (they are for the next engineer). The data-source
 *   credit "Yahoo Finance" and the photo reader's "Anthropic API" are allowed in the files below.
 */
const sources = import.meta.glob<string>(
  ['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../**/*.fixtures.ts', '!../api/schema.d.ts'],
  { query: '?raw', import: 'default', eager: true },
)

const OLD_RULE_NAMES = /손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토|관망/
const SETTING_NAME = /AM_[A-Z]/
const MODEL_NAMES = /LightGBM|yfinance|GDELT|FinBERT|HGB|Yahoo|Anthropic/

/** Each allowed name, the only files it may appear in, and why. */
const ALLOWED_NAMES: { phrase: string; files: string[]; why: string }[] = [
  // Paths as the glob gives them: `./` for this folder (src/lib), `../` for the others.
  { phrase: 'Yahoo Finance', files: ['./nav.ts', '../components/CorporateActions.tsx'], why: 'data-source credit' },
  { phrase: 'Anthropic API', files: ['./importPage.ts', '../pages/Import.tsx'], why: 'where the photo goes, and the key it needs' },
  {
    phrase: 'yfinance|Yahoo|Upbit|Ollama|Claude|Anthropic|GDELT|FinBERT|LightGBM|OpenFIGI',
    files: ['./errorText.ts'],
    why: 'the names a raw error message is recognised by, so it is never drawn (ISSUE-079)',
  },
]

/**
 * The code without its comments: block comments (JSX `{/* … *\/}` included) and line comments.
 * A `//` right after `:` is a URL (`https://`), not a comment.
 */
export function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:\\])\/\/.*$/gm, '$1')
}

function offenders(pattern: RegExp, code: (path: string, text: string) => string): string[] {
  return Object.entries(sources).flatMap(([path, text]) =>
    code(path, text)
      .split('\n')
      .map((line, i) => ({ line, at: `${path}:${i + 1}` }))
      .filter(({ line }) => pattern.test(line))
      .map(({ at, line }) => `${at}  ${line.trim()}`),
  )
}

describe('words on screen', () => {
  it('reads the source files', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(50)
  })

  it('strips comments but keeps URLs', () => {
    expect(withoutComments("const a = 'x' // AM_FOO\n/* AM_BAR */ const b = 'https://a.b'")).toBe("const a = 'x' \n const b = 'https://a.b'")
    expect(withoutComments('<p>{/* LightGBM */}글</p>')).toBe('<p>{}글</p>')
  })

  it('keeps none of the old rule names, in code or comments (ISSUE-074)', () => {
    expect(offenders(OLD_RULE_NAMES, (_, text) => text)).toEqual([])
  })

  it('names no setting (AM_…) in a string or on screen (ISSUE-077)', () => {
    expect(offenders(SETTING_NAME, (_, text) => withoutComments(text))).toEqual([])
  })

  it('names no model or library, except the allowed credits in their own files (ISSUE-077)', () => {
    const found = offenders(MODEL_NAMES, (path, text) =>
      ALLOWED_NAMES.reduce((code, a) => (a.files.includes(path) ? code.split(a.phrase).join('') : code), withoutComments(text)),
    )
    expect(found).toEqual([])
    // Every allowed file still exists and still carries its phrase, so the list cannot go stale.
    for (const a of ALLOWED_NAMES) for (const f of a.files) expect(sources[f], `${f} (${a.why})`).toContain(a.phrase)
  })
})
