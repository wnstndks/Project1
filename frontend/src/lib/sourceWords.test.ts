import { describe, expect, it } from 'vitest'
import oldWords from './oldScreenWords.json'

/**
 * Words a screen must not carry, checked over every non-test source file (the same scan as
 * `colorRoles.test.ts`). Test files are skipped: they name the words only to assert their absence.
 * Generated API types (`schema.d.ts`) and test fixtures are skipped too.
 *
 * - The old rule names (ISSUE-074): the chips are 손절선 아래 / 고점에서 내려옴 / 60일 평균 아래 /
 *   더 살지 볼 때 / 팔지 다시 볼 때 / 그대로 두기, and no sentence or comment may keep the old ones.
 * - Setting and model names (ISSUE-077): a beginner cannot act on `AM_…` or "LightGBM", so no
 *   string or JSX text names one. Comments may (they are for the next engineer). The data-source
 *   credit "Yahoo Finance" is allowed in the files below. The photo reader is "바깥 AI 서비스",
 *   with no company name (ISSUE-087).
 * - Old names of screens and figures (ISSUE-105, 106, 115): the list is `oldScreenWords.json`,
 *   shared with the server's test (`backend/tests/test_old_words.py`). Comments may name them.
 */
const sources = import.meta.glob<string>(
  ['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../**/*.fixtures.ts', '!../api/schema.d.ts'],
  { query: '?raw', import: 'default', eager: true },
)

const OLD_RULE_NAMES = /손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토|관망/
const SETTING_NAME = /AM_[A-Z]/
const MODEL_NAMES = /LightGBM|yfinance|GDELT|FinBERT|HGB|Yahoo|Anthropic|Claude|Ollama|OpenAI/

/** Each allowed name, the only files it may appear in, and why. */
const ALLOWED_NAMES: { phrase: string; files: string[]; why: string }[] = [
  // Paths as the glob gives them: `./` for this folder (src/lib), `../` for the others.
  { phrase: 'Yahoo Finance', files: ['./nav.ts', '../components/CorporateActions.tsx'], why: 'data-source credit' },
  {
    phrase: 'yfinance|Yahoo|Upbit|Ollama|Claude|Anthropic|GDELT|FinBERT|LightGBM|OpenFIGI',
    files: ['./errorText.ts'],
    why: 'the names a raw error message is recognised by, so it is never drawn (ISSUE-079)',
  },
]

/**
 * The code without its comments: block comments (JSX `{/* … *\/}` included) and line comments.
 * A `//` right after `:` is a URL (`https://`), not a comment. The line breaks of a block comment
 * stay, so a reported line number is the one in the file.
 */
export function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, '')).replace(/(^|[^:\\])\/\/.*$/gm, '$1')
}

/** An old name as it can stand in source: a space may be a line break of JSX text, `{' '}` or `&nbsp;`. */
const OLD_SCREEN_WORDS = oldWords.words.map(({ old, now }) => ({
  old,
  now,
  pattern: new RegExp(old.split(' ').join(String.raw`(?:\s|&nbsp;|\{['"]\s*['"]\})+`), 'g'),
}))

/** `path:line  old → now` for every old screen word outside comments. */
function oldScreenWords(files: Record<string, string>): string[] {
  return Object.entries(files).flatMap(([path, text]) => {
    const code = withoutComments(text)
    return OLD_SCREEN_WORDS.flatMap(({ old, now, pattern }) =>
      [...code.matchAll(pattern)].map((m) => `${path}:${code.slice(0, m.index).split('\n').length}  ${old} → ${now}`),
    )
  })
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

  it('keeps every old name of a screen or figure out of the source (ISSUE-105, 106, 115)', () => {
    // Use the name after the arrow.
    expect(oldScreenWords(sources)).toEqual([])
  })

  it('catches each old name wherever it is put', () => {
    expect(OLD_SCREEN_WORDS.length).toBeGreaterThanOrEqual(17)
    const places = ['./analysis.ts', './pretrade.ts', '../components/RuleCard.tsx', '../pages/Dashboard.tsx']
    for (const place of places) {
      expect(Object.keys(sources)).toContain(place)
      const lines = sources[place].split('\n').length
      for (const { old, now } of OLD_SCREEN_WORDS) {
        for (const code of [`const A = '${old}에서 봐요'`, `const A = \`\${n}개는 ${old}에서\``, `const a = <p title="${old}">글</p>`, `const a = <p>${old}에서</p>`]) {
          expect(oldScreenWords({ [place]: `${sources[place]}\n${code}\n` })).toEqual([`${place}:${lines + 1}  ${old} → ${now}`])
        }
      }
    }
  })

  it('catches an old name broken over two lines of JSX text', () => {
    for (const gap of ['\n      ', "{' '}\n      ", '&nbsp;']) expect(oldScreenWords({ a: `<p>자세한 것은 코치${gap}화면에서</p>` })).toHaveLength(1)
  })

  it('leaves comments, current names and the concepts alone', () => {
    const fine = ['규칙 점검은 예측이 아니에요', '허용 오차', '총 자산', '투자원금', '지금까지 손익', "홈의 '지금 확인할 것'", "'기준으로 보면' 카드", '손절 시 손실', '이번 주 실적 발표가 있어요', '목표 20%, 지금 15%']
    for (const s of fine) expect(oldScreenWords({ a: `const A = \`${s}\`` }), s).toEqual([])
    expect(oldScreenWords({ a: '/* 코치 화면 */ // 총자산\n/**\n * 투자금\n */\nconst a = <p>{/* 내 규칙 점검 */}글</p>' })).toEqual([])
    expect(oldScreenWords({ a: '/*\n\n*/\nconst A = "총자산"' })).toEqual([`a:4  총자산 → 총 자산`])
  })

  it('names the stop basis "최근 고점 기준", never the old "고점 기준" alone', () => {
    // Not in the shared list: there the old name would also hit inside the new one.
    expect(offenders(/(?<!최근 )고점 기준/, (_, text) => text)).toEqual([])
  })
})
