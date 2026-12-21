// Screen check for the running app (development only; not part of the build, no dependency).
//
// Opens every route at several widths in its own headless Chrome (throwaway profile, never the
// user's browser) over the DevTools protocol and looks for what the eye keeps missing:
//   1. the page scrolls sideways (something is wider than the window);
//   2. text cut by an ellipsis or clipped by its box, and whether a NUMBER is in the part cut off
//      (each digit's own box is measured, so "기초 · 3분 · 긴 요약…" with the 3 still showing is
//      text that is cut, while "비중 1…" is a number that is cut);
//   3. an element that sticks out of the card it is in;
//   4. rows that should all have one shape and do not: every element marked
//      data-even-height="<group>" must be as high as the others of its group (a line that wraps
//      in some rows only makes them differ), and its content must not be wider than the row;
//   5. words the drawn page must not carry (ISSUE-077, ISSUE-079): "투자 조언이 아닙니다" more than
//      once (the frame's footer says it), a setting name (`AM_…`), or raw server/browser error text
//      ("Unknown symbol", "Failed to fetch", …), or a negative figure written with the ASCII hyphen
//      ("-4,749,897원"; a hyphen after a letter or digit, as in "KRW-BTC" or a date, does not count,
//      ISSUE-085), or a provider, model or library name ("Anthropic", "Ollama", "LightGBM"; the
//      credit "Yahoo Finance" is allowed; text written by others and shown as it is, a fund's
//      company names `data-company-name` and news headlines `data-external-text`, is not counted,
//      nor is the one attribute named in `data-external-attr="title"` / `"aria-label"`)
//      or a file path or setting file ("backend/.env",
//      ".env.example", ISSUE-087). Read from the rendered page, not the source, so a sentence split
//      over JSX lines or a server message shown as sent is caught too.
//   6. the same named figure twice on one screen (plan N, "숫자 하나는 한 곳에"): a figure block
//      marks its number with data-figure="<name>" (총 자산, 투자원금, 평균단가, 현재가, 평가금액,
//      손익; a name from the code, never from the ledger). More than one visible element with the
//      same name fails. Rows of a list are not marked (a list repeats its columns by design); a
//      deliberate repeat is marked data-figure-echo and not counted (the asset page's 현재가 beside
//      the average cost, under the headline price);
//   7. an old name of a screen or figure (src/lib/oldScreenWords.json), in the text or in a
//      tooltip, spoken name, placeholder, value or image text (ISSUE-133: the source scans miss a
//      word put together at run time or split by a tag). Text of inline elements is joined as it
//      reads, closed folds and spoken-only text (sr-only) are read too, text of others is left out
//      by the same marks as in 5, and a lesson page may use the words its file is exempt for in
//      backend/tests/old_words.py;
//   8. text drawn under 13px by its computed size, whatever class or style set it (ISSUE-133),
//      closed folds included. Left out, as in src/lib/textSize.test.ts: text of a recharts drawing
//      (axis ticks and labels; its figures are also written beside the chart), the marks ▲▼✕ on
//      their own, and spoken-only text.
// A page that has not settled after --wait is loaded once more; one that still has not settled is
// measured, and fails the run (what was measured was not the finished page). --wait is 30 seconds:
// the news of an asset page alone takes 12 to 14 when its source limits requests (two requests 6
// seconds apart), and a second load then queues behind the first. A load over 15 seconds is named.
// It exits non-zero when a number is cut, something sticks out of its card, a page scrolls
// sideways, marked rows differ, a page never settled, or any of checks 5 to 8 finds anything. Text
// that is cut with every digit still showing is listed and counted but does not fail.
//
// Not read: what a canvas draws (the candle chart), text that a ::before/::after adds, text shrunk
// by a transform, and whatever only appears after a click (a fold that draws its content on
// opening, a chart tooltip, a dialog).
//
// Usage (--base also takes a file:///C:/… folder, to try a check on a static page):
//   node scripts/screen-check.mjs [outDir] [--base http://localhost:5173] [--widths 390,640,770,1024]
//        [--paths /,/review] [--wait 30000] [--dark] [--usd] [--no-shots] [--scale 1] [--slice 1500]
//   (--slice N saves a page taller than N pixels as numbered pieces instead of one long picture)
//   npm run check:screens            (all fourteen routes, "사기 전 확인" once more with a result on
//                                     screen and the other three tabs of "내 돈 자세히", at 390, 640,
//                                     770 and 1024, then the synthetic page
//                                     /layout-check.html at 360, 390 and 430)
//
// /layout-check.html is a development-only page that draws the holdings list with made-up rows
// whose numbers are as short and as long as they get (src/testing/holdingRows.ts). The real
// ledger only has the numbers it has; this page is where check 4 meets nine-digit amounts.
//
// The screenshots show whatever ledger the app is serving, so the output directory must be
// outside the repository; the default is a folder under the system temp directory. The log and
// report.json carry tag names, class names and numbers only: never the page's text, a ticker or
// an amount. The routes with a parameter are looked up at run time and printed as the route
// pattern (`/assets/:symbol`, `/learn/:lessonId`, `/pretrade?symbol=:symbol&amount=1000000`), and
// their captures are named after the pattern.
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, isAbsolute, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')

/**
 * "사기 전 확인" with a result on screen: the first holding and a round amount, filled in at run time
 * (`resolvePath`). Printed and saved under this pattern, never under the ticker.
 */
const PRETRADE_FILLED = '/pretrade?symbol=:symbol&amount=1000000'

/**
 * The fourteen routes of `src/main.tsx` that draw a page (the login page sits outside the shell;
 * `/welcome` only redirects home, and `/rules` and `/coach` only redirect to `/my-standard`, since
 * plan N), one of them a second time in its filled-in
 * state, and "내 돈 자세히" once per tab (plan N: 성과 is the bare `/portfolio`, then 구성 · 흔들림 ·
 * 앞으로 by their address).
 */
const ROUTES = [
  '/',
  '/my-standard',
  '/portfolio',
  '/portfolio?tab=composition',
  '/portfolio?tab=swing',
  '/portfolio?tab=future',
  '/menu',
  '/review',
  '/pretrade',
  PRETRADE_FILLED,
  '/learn',
  '/learn/terms',
  '/learn/:lessonId',
  '/transactions',
  '/import',
  '/compare',
  '/projection',
  '/assets/:symbol',
]
const DEFAULT_WIDTHS = [390, 640, 770, 1024]
/** Synthetic pages, checked at phone widths after the routes when no `--paths` is given. */
const FIXTURES = ['/layout-check.html']
const FIXTURE_WIDTHS = [360, 390, 430]

// --- arguments -------------------------------------------------------------------------------------

function parseArgs(argv) {
  const opts = { outDir: undefined, base: 'http://localhost:5173', widths: undefined, paths: undefined, wait: 30000, dark: false, usd: false, shots: true, scale: 1, slice: 0 }
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i]
    const value = () => {
      const v = argv[++i]
      if (v === undefined) throw new Error(`${arg} needs a value`)
      return v
    }
    if (arg === '--base') opts.base = value().replace(/\/$/, '')
    else if (arg === '--widths') opts.widths = value().split(',').map(Number)
    else if (arg === '--paths') opts.paths = value().split(',')
    else if (arg === '--wait') opts.wait = Number(value())
    else if (arg === '--scale') opts.scale = Number(value())
    else if (arg === '--slice') opts.slice = Number(value())
    else if (arg === '--dark') opts.dark = true
    else if (arg === '--usd') opts.usd = true
    else if (arg === '--no-shots') opts.shots = false
    else if (arg.startsWith('--')) throw new Error(`unknown option ${arg}`)
    else if (opts.outDir === undefined) opts.outDir = arg
    else throw new Error(`unexpected argument ${arg}`)
  }
  if (opts.widths?.some((w) => !Number.isInteger(w) || w < 280)) throw new Error('--widths takes whole numbers of 280 or more')
  // What to open and at which widths. Named paths use `--widths`; the default run is every route
  // at `--widths` (or the default four) and then each synthetic page at its own phone widths.
  const widths = opts.widths ?? DEFAULT_WIDTHS
  opts.jobs = opts.paths
    ? opts.paths.map((route) => ({ route, widths }))
    : [...ROUTES.map((route) => ({ route, widths })), ...FIXTURES.map((route) => ({ route, widths: FIXTURE_WIDTHS }))]
  return opts
}

/** True when `dir` is the repository or anything under it. */
function insideRepo(dir) {
  const rel = relative(REPO_ROOT, resolve(dir))
  return rel === '' || (!rel.startsWith('..') && !isAbsolute(rel))
}

/**
 * The start of a request's path, safe to print: `/api/forecasts/*`, `/src/*`. The rest of the path
 * and the query are dropped because that is where a ticker would be (`/api/forecasts/XXX`,
 * `?symbols=`).
 */
function maskPath(url) {
  try {
    const parts = new URL(url).pathname.split('/').filter(Boolean)
    const keep = parts[0] === 'api' ? 2 : 1
    return `/${parts.slice(0, keep).join('/')}${parts.length > keep ? '/*' : ''}`
  } catch {
    return '(not a url)'
  }
}

const stamp = () => new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// --- Chrome over the DevTools protocol --------------------------------------------------------------

function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    process.env.LOCALAPPDATA && `${process.env.LOCALAPPDATA}/Google/Chrome/Application/chrome.exe`,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ]
  const found = candidates.find((p) => p && existsSync(p))
  if (!found) throw new Error('Chrome not found. Set CHROME_PATH to a Chrome or Chromium executable.')
  return found
}

/** Starts Chrome on a free port (it writes the port it chose into its profile folder). */
async function startChrome(profileDir) {
  rmSync(profileDir, { recursive: true, force: true })
  mkdirSync(profileDir, { recursive: true })
  const proc = spawn(
    findChrome(),
    ['--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars', '--remote-debugging-port=0', `--user-data-dir=${profileDir}`, 'about:blank'],
    { stdio: 'ignore' },
  )
  const portFile = join(profileDir, 'DevToolsActivePort')
  for (let i = 0; i < 100; i++) {
    if (existsSync(portFile)) {
      const port = Number(readFileSync(portFile, 'utf8').split('\n')[0])
      try {
        const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
        const page = list.find((t) => t.type === 'page')
        if (page) return { proc, wsUrl: page.webSocketDebuggerUrl }
      } catch {
        // not listening yet
      }
    }
    await sleep(150)
  }
  proc.kill()
  throw new Error('Chrome did not start')
}

async function connect(wsUrl) {
  if (typeof WebSocket === 'undefined') throw new Error('This script needs Node 22 or newer (global WebSocket).')
  const ws = new WebSocket(wsUrl)
  await new Promise((ok, fail) => {
    ws.addEventListener('open', ok, { once: true })
    ws.addEventListener('error', () => fail(new Error('could not connect to Chrome')), { once: true })
  })
  let id = 0
  const pending = new Map()
  // Requests the page has started and not finished: the page is not done while there are any.
  // Each is kept as the start of its path only (see `maskPath`), for the "still loading" note.
  const inFlight = new Map()
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) {
      pending.get(m.id)(m)
      pending.delete(m.id)
    } else if (m.method === 'Network.requestWillBeSent') inFlight.set(m.params.requestId, maskPath(m.params.request.url))
    else if (m.method === 'Network.loadingFinished' || m.method === 'Network.loadingFailed') inFlight.delete(m.params.requestId)
  })
  const send = (method, params = {}) =>
    new Promise((ok) => {
      const mid = ++id
      pending.set(mid, ok)
      ws.send(JSON.stringify({ id: mid, method, params }))
    })
  const evaluate = async (expression) => {
    const res = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
    if (res.result?.exceptionDetails) throw new Error(`page script failed: ${res.result.exceptionDetails.text}`)
    return res.result?.result?.value
  }
  return { send, evaluate, inFlight, close: () => ws.close() }
}

// --- what runs inside the page ------------------------------------------------------------------------

/**
 * The length of the page's text once nothing shows as loading (no busy region, no skeleton), else
 * -1. The run waits until this stops changing and no request is in flight: rows that appear
 * without a placeholder (the home card "지금 확인할 것") would otherwise be missed.
 */
const SETTLED = `(() => {
  if (document.readyState !== 'complete') return -1
  if (document.querySelector('[aria-busy="true"], .animate-pulse')) return -1
  return document.body.innerText.length
})()`

/**
 * Raw server or browser error text a screen must never show (ISSUE-079): the error box and the
 * status lines draw plain Korean lines from `src/lib/errorText.ts` instead. Matched as written.
 */
const RAW_ERROR_PHRASES = [
  'Unknown symbol',
  'Invalid stock symbol',
  'Failed to fetch',
  'Internal Server Error',
  'Input should be',
  'request failed',
  'info failed',
]

/**
 * Provider, model and library names a screen must not show (D-040, ISSUE-087): a beginner cannot
 * act on them. Matched as whole words, any case. The data-source credit "Yahoo Finance" is the one
 * exception (`Yahoo` counts only when "Finance" does not follow).
 */
const SOURCE_NAMES = [
  'Anthropic',
  'Claude',
  'OpenAI',
  'ChatGPT',
  'Gemini',
  'Ollama',
  'qwen',
  'GDELT',
  'FinBERT',
  'Finnhub',
  'LightGBM',
  'yfinance',
  'OpenFIGI',
  'Upbit',
  'Yahoo(?!\\s*Finance)',
  // ISSUE-095: more model, library and service names.
  'GPT',
  'Llama',
  'Mistral',
  'Hugging\\s*Face',
  'pypdf',
  'Cloudflare',
  'LGBM',
]
/**
 * File paths and setting-file names (ISSUE-087, ISSUE-095): "backend/.env", ".env.example",
 * "statement_import.py", "dev-backend.ps1", "asset_manager.db", "alembic.ini", "server.log",
 * "C:\\…", "C:/…", "/home/…", "/Users/…", "%USERPROFILE%". Regex sources, compiled on the page;
 * only the count leaves it.
 */
const FILE_PATH_PATTERNS = [
  '\\.env\\b',
  '\\b(?:backend|frontend|app|src|scripts)/',
  '\\b[\\w-]+\\.(?:py|ts|tsx|mjs|json|toml|ps1|db|ini|log)\\b',
  '\\b[A-Za-z]:[\\\\/]',
  '/(?:home|Users)/',
  '%[A-Z_]+%',
]
/** Attributes whose words reach the reader too (a placeholder, a typed value, a tooltip, a spoken name). */
const READ_ATTRIBUTES = ['placeholder', 'value', 'title', 'aria-label', 'alt']
/** Text written by others and shown as it is: data, not the app's own words. */
const DATA_TEXT = '[data-company-name], [data-external-text]'

/**
 * The probe. It returns numbers, tag names and class names only (never text), so nothing from
 * the ledger reaches the log. Coordinates are CSS pixels. `__WIDTH__` is the width that was asked
 * for: a phone-emulating Chrome zooms out to fit a page that is too wide, and then `innerWidth`
 * grows with the page and hides the very overflow this is looking for.
 */
const PROBE = `(() => {
  const iw = __WIDTH__
  const cls = (el) => (el.className?.baseVal ?? el.className ?? '').toString().replace(/\\s+/g, ' ').trim().slice(0, 90)
  const visible = (el) => {
    const r = el.getBoundingClientRect()
    if (r.width === 0 || r.height === 0) return false
    const s = getComputedStyle(el)
    return s.visibility !== 'hidden' && s.display !== 'none'
  }
  const describe = (el) => el.tagName.toLowerCase() + (cls(el) ? ' .' + cls(el).split(' ').slice(0, 6).join('.') : '')
  const ownText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim())
  const all = [...document.querySelectorAll('body *')]

  // 1. The page scrolls sideways, and which boxes reach past the window without a scroller around them.
  const pageOverflow = Math.max(0, document.documentElement.scrollWidth - iw)
  const past = []
  if (pageOverflow > 1) {
    for (const el of all) {
      if (!visible(el)) continue
      const r = el.getBoundingClientRect()
      if (r.right <= iw + 1 && r.left >= -1) continue
      let p = el.parentElement, contained = false
      while (p && p !== document.body) {
        if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(p).overflowX)) { contained = true; break }
        p = p.parentElement
      }
      if (!contained) past.push({ el: describe(el), left: Math.round(r.left), right: Math.round(r.right) })
    }
  }

  // 2. Text cut by an ellipsis or a line clamp, or clipped by its own box. Is a digit among the
  //    characters that are cut off? A teaser sentence losing its tail is a design choice; a figure
  //    losing its digits ("비중 1…") is a defect. Each digit's own box is compared with the box
  //    that clips it, and with an ellipsis the last em counts as hidden (the "…" sits there).
  const hiddenDigits = (el, box, pad) => {
    let hidden = 0
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    const range = document.createRange()
    while (walker.nextNode()) {
      const node = walker.currentNode
      const text = node.nodeValue
      for (let i = 0; i < text.length; i++) {
        if (text[i] < '0' || text[i] > '9') continue
        range.setStart(node, i)
        range.setEnd(node, i + 1)
        const r = range.getBoundingClientRect()
        if (r.width === 0 && r.height === 0) continue
        if (r.right > box.right - pad + 0.5 || r.left < box.left - 0.5 || r.bottom > box.bottom + 1) hidden++
      }
    }
    return hidden
  }
  const cut = []
  for (const el of all) {
    if (!visible(el) || el.closest('.sr-only')) continue
    const s = getComputedStyle(el)
    const hidesX = /(hidden|clip)/.test(s.overflowX)
    const ellipsis = s.textOverflow === 'ellipsis' && hidesX
    const clamp = s.webkitLineClamp !== 'none' && s.webkitLineClamp !== '' && /(hidden|clip)/.test(s.overflowY)
    const clipsText = hidesX && s.whiteSpace === 'nowrap' && ownText(el)
    if (!ellipsis && !clamp && !clipsText) continue
    const wide = el.scrollWidth > el.clientWidth + 1
    const tall = clamp && el.scrollHeight > el.clientHeight + 1
    if (!wide && !tall) continue
    const digits = hiddenDigits(el, el.getBoundingClientRect(), ellipsis || clamp ? parseFloat(s.fontSize) : 0)
    cut.push({
      el: describe(el),
      how: ellipsis ? 'ellipsis' : clamp ? 'line-clamp' : 'clipped',
      shown: el.clientWidth,
      needed: el.scrollWidth,
      number: digits > 0,
      digits,
    })
  }

  // 3. Elements that stick out of their card. A card is the app's white rounded surface. Content
  //    inside a sideways scroller (or a box that clips) is that box's business, so it is skipped;
  //    the scroller itself is checked like any other element.
  const cards = [...document.querySelectorAll('.card-pad, [class*="rounded-2xl"][class*="bg-surface"]')]
    .filter(visible)
    .filter((card, _, list) => !list.some((other) => other !== card && other.contains(card)))
  const out = []
  for (const card of cards) {
    const c = card.getBoundingClientRect()
    for (const el of card.querySelectorAll('*')) {
      if (!visible(el) || el.closest('.sr-only')) continue
      const position = getComputedStyle(el).position
      if (position === 'fixed') continue
      const r = el.getBoundingClientRect()
      const left = c.left - r.left, right = r.right - c.right
      if (left <= 1 && right <= 1) continue
      let p = el.parentElement, contained = false
      while (p && p !== card) {
        if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(p).overflowX)) { contained = true; break }
        p = p.parentElement
      }
      if (contained) continue
      // Report the outermost offender only: its children stick out for the same reason.
      if (out.some((o) => o.node.contains(el))) continue
      out.push({ node: el, card: describe(card), el: describe(el), left: Math.max(0, Math.round(left)), right: Math.max(0, Math.round(right)) })
    }
  }

  // 4. Rows that are meant to have one shape. A list marks each such row with
  //    data-even-height="<group>" (a name from the code, never from the ledger). Rows of a group
  //    that differ in height mean a line wrapped in some rows and not in others; a row whose
  //    content is wider than the row means a line does not fit and spills sideways.
  const groups = new Map()
  for (const el of document.querySelectorAll('[data-even-height]')) {
    if (!visible(el)) continue
    const key = el.getAttribute('data-even-height')
    if (!groups.has(key)) groups.set(key, { heights: [], spill: 0 })
    const g = groups.get(key)
    g.heights.push(Math.round(el.getBoundingClientRect().height * 10) / 10)
    g.spill = Math.max(g.spill, el.scrollWidth - el.clientWidth)
  }
  const rows = [...groups].map(([group, g]) => ({
    group,
    count: g.heights.length,
    min: Math.min(...g.heights),
    max: Math.max(...g.heights),
    shapes: new Set(g.heights).size,
    uneven: Math.max(...g.heights) - Math.min(...g.heights) > 0.5,
    spill: g.spill > 1 ? g.spill : 0,
  }))

  // 5. Words that must not be on screen, read from the drawn page rather than the source (a
  //    sentence split over JSX lines, or a server message shown as sent, escapes a source scan;
  //    ISSUE-077 and ISSUE-079). The "not advice" notice is counted in what is drawn (innerText:
  //    a closed fold does not count); setting names and raw error text are looked for in all the
  //    page's text, folds included (textContent). Only counts and the names of the patterns that
  //    matched leave the page, never the text itself.
  const drawn = document.body.innerText
  const whole = document.body.textContent
  const notices = (drawn.match(/투자\\s*조언이\\s*아닙니다/g) || []).length
  const settingNames = (whole.match(/AM_[A-Z]/g) || []).length
  const RAW = ${JSON.stringify(RAW_ERROR_PHRASES)}
  const rawErrors = RAW.filter((p) => whole.includes(p))
  // A negative figure written with the ASCII hyphen ("-4,749,897원") instead of the real minus
  // (ISSUE-085). Not after a letter or digit, so "KRW-BTC" and the date "2026-11-30" do not count.
  const asciiMinus = (whole.match(/(?<![A-Za-z0-9])-\\d/g) || []).length
  // Provider/model names and file paths (ISSUE-087, ISSUE-095). Only the names from the fixed list
  // (not the page's text) and the path count leave the page.
  // Text written by others that the app shows as it is, is data, not the app naming its provider
  // or a path of its own (ISSUE-091): a company a fund holds ("ANTHROPIC PBC",
  // data-company-name), a company's own description, a news headline and its outlet, a House
  // member's name (data-external-text). Those elements, attributes included, are left out of these
  // two counts only. An element of ours with their name in one attribute only (a company in a
  // tooltip or a checkbox's spoken name) lists that attribute in data-external-attr="title": its
  // own words and its other attributes are still read (ISSUE-116).
  const DATA_TEXT = ${JSON.stringify(DATA_TEXT)}
  const withoutData = document.body.cloneNode(true)
  for (const el of withoutData.querySelectorAll(DATA_TEXT)) el.remove()
  // The words a reader meets outside the text too (ISSUE-095): a placeholder, a typed or preset
  // value, a tooltip, a spoken name, an image's alternative text. Read from the live page (a
  // typed value is a property, not in a clone).
  const attrWords = []
  for (const el of document.body.querySelectorAll('*')) {
    if (el.closest(DATA_TEXT)) continue
    const theirs = (el.getAttribute('data-external-attr') || '').split(' ')
    for (const a of ${JSON.stringify(READ_ATTRIBUTES)}) {
      if (theirs.includes(a)) continue
      const v = a === 'value' && 'value' in el && typeof el.value === 'string' ? el.value : el.getAttribute(a)
      if (v) attrWords.push(v)
    }
  }
  const ours = withoutData.textContent + '\\n' + attrWords.join('\\n')
  const sourceNames = []
  let sourceNameCount = 0
  for (const name of ${JSON.stringify(SOURCE_NAMES)}) {
    const n = (ours.match(new RegExp('(?<![A-Za-z])' + name + '(?![A-Za-z])', 'gi')) || []).length
    if (n) {
      sourceNames.push(name.replace(/\\(.*$/, '').replace(/\\\\s\\*/, ' '))
      sourceNameCount += n
    }
  }
  const filePaths = ${JSON.stringify(FILE_PATH_PATTERNS)}.reduce(
    (n, p) => n + (ours.match(new RegExp(p, 'g')) || []).length,
    0,
  )

  // 6. The same named figure twice on one screen. Names come from the code (data-figure), so they
  //    may leave the page; the figures themselves do not.
  const figureCounts = {}
  for (const el of document.querySelectorAll('[data-figure]:not([data-figure-echo])')) {
    if (!visible(el) || el.closest('.sr-only')) continue
    const name = el.getAttribute('data-figure')
    figureCounts[name] = (figureCounts[name] || 0) + 1
  }
  const repeatedFigures = Object.entries(figureCounts)
    .filter(([, n]) => n > 1)
    .map(([name, n]) => name + ' x' + n)

  return JSON.stringify({
    width: iw,
    height: document.documentElement.scrollHeight,
    pageOverflow,
    past: past.slice(0, 8),
    cut,
    stickOut: out.map(({ node, ...rest }) => rest),
    cards: cards.length,
    rows,
    notices,
    settingNames,
    rawErrors,
    asciiMinus,
    sourceNames,
    sourceNameCount,
    filePaths,
    repeatedFigures,
  })
})()`

/** Text a reader needs is at least this big (CLAUDE.md). */
const MIN_TEXT_PX = 13

/** Old names of screens and figures with the name to use now: the list both source scans use. */
const OLD_NAMES = JSON.parse(readFileSync(join(REPO_ROOT, 'frontend', 'src', 'lib', 'oldScreenWords.json'), 'utf8')).words

/**
 * Lesson id → the old words its page may use. Read from the server test's own list (`EXEMPT` in
 * backend/tests/old_words.py), so there is no second list to keep in step. An entry this does not
 * recognise exempts nothing: the page then fails, it does not pass.
 */
function lessonExemptions() {
  const file = join(REPO_ROOT, 'backend', 'tests', 'old_words.py')
  const out = new Map()
  if (!existsSync(file)) return out
  for (const [, id, word] of readFileSync(file, 'utf8').matchAll(/\("learn\/content\/(\w+)\.py",\s*"([^"]+)"\)\s*:/g)) {
    out.set(id, [...(out.get(id) ?? []), word])
  }
  return out
}

/**
 * Checks 7 and 8, sent to the page as source text (so it may use nothing from this file). Walks the
 * drawn tree once. Returns tag and class names, sizes and words of the fixed list, never the text.
 */
function readDrawnText({ names, dataText, attributes, minPx }) {
  const describe = (el) => {
    const cls = (el.className?.baseVal ?? el.className ?? '').toString().replace(/\s+/g, ' ').trim().slice(0, 90)
    return el.tagName.toLowerCase() + (cls ? ' .' + cls.split(' ').slice(0, 6).join('.') : '')
  }
  const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const patterns = names.map(({ old, now }) => ({ old, now, re: new RegExp(old.trim().split(/\s+/).map(escape).join('\\s+'), 'g') }))
  // Characters that draw nothing must not hide a word: zero-width ones and the soft hyphen.
  const plain = (s) => s.replace(/​|‌|‍|⁠|﻿|­/g, '').normalize('NFC')

  const oldNames = []
  const look = (text, where, elementAt) => {
    for (const { old, now, re } of patterns) {
      for (const m of text.matchAll(re)) oldNames.push({ el: elementAt(m.index), where, old, now })
    }
  }
  // One run of text that reads as one line: the pieces of inline neighbours, each with its element.
  const flush = (run) => {
    if (run.text) look(run.text, 'text', (i) => describe(run.pieces.findLast((p) => p.at <= i).el))
    run.text = ''
    run.pieces = []
  }
  const add = (run, text, el) => {
    if (!text) return
    run.pieces.push({ at: run.text.length, el })
    run.text += text
  }

  const small = new Map()
  const size = (el, style) => {
    const px = parseFloat(style.fontSize)
    if (px >= minPx - 0.01) return
    const key = `${describe(el)}|${px}`
    small.set(key, { el: describe(el), px: Math.round(px * 100) / 100, count: (small.get(key)?.count ?? 0) + 1 })
  }

  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'TEXTAREA', 'DEFS'])
  const NOT_TEXT_INPUT = new Set(['hidden', 'checkbox', 'radio', 'range', 'file', 'color', 'image'])
  const walk = (el, style, run, inherited) => {
    const box = el.getBoundingClientRect()
    const tag = el.tagName.toUpperCase()
    const theirs = inherited.theirs || el.matches(dataText)
    // Read aloud only (sr-only, or the title of a drawing): words count, the size does not.
    const clipped = style.position === 'absolute' && style.overflowX === 'hidden' && box.width <= 1 && box.height <= 1
    const spoken = inherited.spoken || tag === 'TITLE' || tag === 'DESC' || clipped
    const shown = style.visibility !== 'hidden' && style.visibility !== 'collapse'

    if (!theirs) {
      const external = (el.getAttribute('data-external-attr') || '').split(' ')
      for (const a of attributes) {
        if (external.includes(a)) continue
        const v = a === 'value' && typeof el.value === 'string' ? el.value : el.getAttribute(a)
        if (v) look(plain(v), a, () => describe(el))
      }
    }
    const typed = (tag === 'INPUT' && !NOT_TEXT_INPUT.has(el.type)) || tag === 'TEXTAREA'
    if (typed && shown && !spoken && (el.value || el.getAttribute('placeholder'))) size(el, style)
    if (SKIP.has(tag)) return

    const chartText = el.closest('.recharts-wrapper') !== null && el.closest('svg') !== null
    let sized = false
    for (const node of el.childNodes) {
      if (node.nodeType === 3) {
        if (!shown || !node.nodeValue.trim()) {
          // Blank text between inline elements is still the space between two words.
          if (shown && node.nodeValue) add(run, ' ', el)
          continue
        }
        // Words of others stand in the line as one mark, so nothing joins across them.
        add(run, theirs ? '\u0001' : plain(node.nodeValue), el)
        if (!sized && !spoken && !chartText && !/^[\s▲▼✕]+$/.test(node.nodeValue)) {
          size(el, style)
          sized = true
        }
      } else if (node.nodeType === 1) {
        const s = getComputedStyle(node)
        // recharts keeps a span far above the page to measure its labels in: nobody sees it.
        if (s.display === 'none' || node.id === 'recharts_measurement_span') continue
        const next = { theirs, spoken }
        if (node.tagName === 'BR') add(run, '\n', el)
        else if (s.position === 'absolute' || s.position === 'fixed' || s.float !== 'none') {
          // Out of the line: read on its own, and the line around it goes on.
          const own = { text: '', pieces: [] }
          walk(node, s, own, next)
          flush(own)
        } else if (s.display.startsWith('inline') || s.display === 'contents' || s.display.startsWith('ruby')) walk(node, s, run, next)
        else {
          flush(run)
          walk(node, s, run, next)
          flush(run)
        }
      }
    }
  }
  const run = { text: '', pieces: [] }
  walk(document.body, getComputedStyle(document.body), run, { theirs: false, spoken: false })
  flush(run)
  look(plain(document.title), 'the tab title', () => 'title')
  return { oldNames, smallText: [...small.values()] }
}

// --- the run -------------------------------------------------------------------------------------------

/**
 * Opens a page and waits until it has settled (`SETTLED`) or `wait` ms are over. `waitingFor` says
 * what it was still waiting for, as path starts only: it tells a slow API from a page that never
 * settles.
 */
async function openPage(cdp, url, wait) {
  cdp.inFlight.clear()
  const nav = await cdp.send('Page.navigate', { url })
  // Chrome draws its own error page, which settles at once and is not the app.
  if (nav.result?.errorText) return { settled: false, waitingFor: `the page did not open (${nav.result.errorText})`, loadMs: 0 }
  const started = Date.now()
  const deadline = started + wait
  let last = -2
  let same = 0
  while (Date.now() < deadline && same < 3) {
    await sleep(300)
    const now = await cdp.evaluate(SETTLED).catch(() => -1)
    same = now >= 0 && now === last && cdp.inFlight.size === 0 ? same + 1 : 0
    last = now
  }
  const loadMs = Date.now() - started
  if (same >= 3) return { settled: true, waitingFor: '', loadMs }
  const open = [...new Set(cdp.inFlight.values())].slice(0, 6)
  return { settled: false, loadMs, waitingFor: open.length ? `requests open to ${open.join(', ')}` : 'no request open, but the page kept changing or shows a placeholder' }
}

/** Fills in the two parameter routes from the running app; returns undefined when it cannot. */
async function resolvePath(base, route) {
  const first = async (path, pick) => {
    try {
      const res = await fetch(`${base}${path}`)
      if (!res.ok) return undefined
      return pick(await res.json())
    } catch {
      return undefined
    }
  }
  if (route === '/assets/:symbol') {
    const symbol = await first('/api/portfolio/holdings', (rows) => rows?.[0]?.symbol)
    return symbol ? `/assets/${encodeURIComponent(symbol)}` : undefined
  }
  if (route === '/learn/:lessonId') {
    const id = await first('/api/learn/lessons', (body) => body?.lessons?.[0]?.id)
    return id ? `/learn/${encodeURIComponent(id)}` : undefined
  }
  if (route === PRETRADE_FILLED) {
    const symbol = await first('/api/portfolio/holdings', (rows) => rows?.[0]?.symbol)
    return symbol ? route.replace(':symbol', encodeURIComponent(symbol)) : undefined
  }
  return route
}

// `?`, `=` and `&` cannot be in a file name on Windows; the pattern, not the ticker, is what is named.
const fileName = (route, width) => `${route === '/' ? 'home' : route.replace(/^\//, '').replace(/[/:?=&]+/g, '-')}@${width}.png`

async function main() {
  const opts = parseArgs(process.argv.slice(2))
  const outDir = resolve(opts.outDir ?? join(tmpdir(), 'asset-manager-screen-check', stamp()))
  if (insideRepo(outDir)) {
    console.error(`Refusing to write into the repository: ${outDir}`)
    console.error('The screenshots show the ledger the app is serving. Give a folder outside the repo, or none for the temp default.')
    return 2
  }
  mkdirSync(outDir, { recursive: true })

  try {
    if (!opts.base.startsWith('file:')) await fetch(`${opts.base}/`)
  } catch {
    console.error(`Nothing answers at ${opts.base}. Start the app first (npm run dev, backend on 8001).`)
    return 2
  }

  const { proc, wsUrl } = await startChrome(join(outDir, 'chrome-profile'))
  const report = []
  const exemptions = lessonExemptions()
  try {
    const cdp = await connect(wsUrl)
    await cdp.send('Page.enable')
    await cdp.send('Network.enable')
    await cdp.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: opts.dark ? 'dark' : 'light' }] })
    // The app keeps its own theme and currency; set them before its scripts run.
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', {
      source: `try { localStorage.setItem('asset-manager.theme', '${opts.dark ? 'dark' : 'light'}'); localStorage.setItem('asset-manager.currency', '${opts.usd ? 'USD' : 'KRW'}') } catch {}`,
    })

    for (const { route, widths } of opts.jobs) {
      const path = await resolvePath(opts.base, route)
      if (!path) {
        console.log(`${route.padEnd(18)} skipped: nothing to open it with (no holding / no lesson, or the API refused)`)
        report.push({ route, skipped: true })
        continue
      }
      // One load per route at the first width; the other widths only resize the same page.
      const setWidth = (width) =>
        cdp.send('Emulation.setDeviceMetricsOverride', { width, height: width < 700 ? 844 : 900, deviceScaleFactor: opts.scale, mobile: width < 700 })
      await setWidth(widths[0])
      let { settled, waitingFor, loadMs } = await openPage(cdp, opts.base + path, opts.wait)
      let loads = 1
      if (!settled) {
        // Once more from an empty page: a cold dev server or one slow answer is over by now.
        console.log(`${route.padEnd(18)} not settled after ${opts.wait}ms (${waitingFor}); loading it once more`)
        await cdp.send('Page.navigate', { url: 'about:blank' })
        await sleep(300)
        ;({ settled, waitingFor, loadMs } = await openPage(cdp, opts.base + path, opts.wait))
        loads = 2
      }
      if (settled && loadMs > 15000) console.log(`${route.padEnd(18)} slow: settled after ${Math.round(loadMs / 1000)} seconds`)
      const exempt = exemptions.get(path.match(/^\/learn\/(\w+)/)?.[1]) ?? []
      const drawnText = `JSON.stringify((${readDrawnText})(${JSON.stringify({
        names: OLD_NAMES.filter(({ old }) => !exempt.includes(old)),
        dataText: DATA_TEXT,
        attributes: READ_ATTRIBUTES,
        minPx: MIN_TEXT_PX,
      })}))`

      for (const width of widths) {
        await setWidth(width)
        // Charts and anything else that measures itself re-lay out after the resize.
        await sleep(500)
        const probe = JSON.parse(await cdp.evaluate(PROBE.replace('__WIDTH__', String(width))))
        const { oldNames, smallText } = JSON.parse(await cdp.evaluate(drawnText))
        const smallCount = smallText.reduce((n, t) => n + t.count, 0)
        const numbersCut = probe.cut.filter((c) => c.number).length
        const unevenRows = probe.rows.filter((r) => r.uneven).length
        const rowSpill = probe.rows.filter((r) => r.spill).length
        // More than one "not advice" notice: the frame's footer already says it once (D-040 2nd round).
        const extraNotices = Math.max(0, probe.notices - 1)
        const entry = { route, ...probe, numbersCut, unevenRows, rowSpill, extraNotices, oldNames, smallText, smallCount, settled, loads, loadMs, waitingFor }
        report.push(entry)
        if (opts.shots) {
          // A fixed bar (the bottom tabs) is painted at the bottom of the window, which in a
          // picture of the whole page lands in the middle and covers what is there. So the window
          // is made as tall as the page for the picture: the bar then sits where the page ends.
          await cdp.send('Emulation.setDeviceMetricsOverride', { width, height: Math.max(probe.height, 600), deviceScaleFactor: opts.scale, mobile: width < 700 })
          await sleep(250)
          const pageHeight = await cdp.evaluate('document.documentElement.scrollHeight')
          const name = fileName(route, width)
          if (opts.slice > 0 && pageHeight > opts.slice) {
            // Tall pages in pieces, so each piece can be read at full size.
            for (let y = 0, n = 1; y < pageHeight; y += opts.slice, n++) {
              const clip = { x: 0, y, width, height: Math.min(opts.slice, pageHeight - y), scale: 1 }
              const shot = await cdp.send('Page.captureScreenshot', { format: 'png', clip })
              writeFileSync(join(outDir, name.replace(/\.png$/, `-${n}.png`)), Buffer.from(shot.result.data, 'base64'))
            }
          } else {
            const shot = await cdp.send('Page.captureScreenshot', { format: 'png' })
            writeFileSync(join(outDir, name), Buffer.from(shot.result.data, 'base64'))
          }
        }
        const flags = [
          probe.pageOverflow > 1 ? `SIDEWAYS +${probe.pageOverflow}px` : '',
          numbersCut ? `NUMBER CUT x${numbersCut}` : '',
          probe.stickOut.length ? `OUT OF CARD x${probe.stickOut.length}` : '',
          unevenRows ? `ROWS UNEVEN x${unevenRows}` : '',
          rowSpill ? `ROW TOO WIDE x${rowSpill}` : '',
          extraNotices ? `NOTICE x${probe.notices}` : '',
          probe.settingNames ? `SETTING NAME x${probe.settingNames}` : '',
          probe.rawErrors.length ? `RAW ERROR (${probe.rawErrors.join(' | ')})` : '',
          probe.asciiMinus ? `ASCII MINUS x${probe.asciiMinus} (hyphen before a digit)` : '',
          probe.sourceNameCount ? `PROVIDER OR MODEL NAME x${probe.sourceNameCount} (${probe.sourceNames.join(' | ')})` : '',
          probe.filePaths ? `FILE PATH x${probe.filePaths}` : '',
          probe.repeatedFigures.length ? `SAME FIGURE TWICE (${probe.repeatedFigures.join(' | ')})` : '',
          oldNames.length ? `OLD NAME x${oldNames.length}` : '',
          smallCount ? `TEXT UNDER ${MIN_TEXT_PX}PX x${smallCount}` : '',
          settled ? '' : 'NEVER SETTLED',
        ].filter(Boolean)
        console.log(
          `${route.padEnd(18)} @${String(width).padEnd(5)} height ${String(probe.height).padStart(6)}  sideways ${probe.pageOverflow > 1 ? probe.pageOverflow : 0}` +
            `  cut ${probe.cut.length} (numbers ${numbersCut})  out of card ${probe.stickOut.length}` +
            `  notices ${probe.notices}` +
            (flags.length ? `   <-- ${flags.join(', ')}` : ''),
        )
        if (!settled && width === widths[0]) console.log(`      not settled after two loads of ${opts.wait}ms: ${waitingFor}`)
        for (const o of oldNames) console.log(`      old name "${o.old}" (now: ${o.now}) in ${o.where}: ${o.el}`)
        for (const t of smallText) console.log(`      text at ${t.px}px x${t.count}: ${t.el}`)
        for (const r of probe.rows) {
          const heights = r.uneven ? `${r.shapes} different heights, ${r.min}..${r.max}px` : `all ${r.max}px high`
          console.log(`      rows "${r.group}": ${r.count} rows, ${heights}${r.spill ? `, content up to ${r.spill}px wider than its row` : ''}`)
        }
        for (const c of probe.cut) {
          console.log(`      ${c.number ? `NUMBER (${c.digits} digit${c.digits === 1 ? '' : 's'} hidden) ` : 'text   '}${c.how}: ${c.el}  shown ${c.shown}px of ${c.needed}px`)
        }
        for (const o of probe.stickOut) console.log(`      out of card: ${o.el}  left +${o.left}px right +${o.right}px  (card ${o.card})`)
        for (const p of probe.past) console.log(`      past the window: ${p.el}  ${p.left}..${p.right}px of ${probe.width}px`)
      }
    }
    cdp.close()
  } finally {
    proc.kill()
  }

  const checked = report.filter((r) => !r.skipped)
  const totals = {
    pages: checked.length,
    skipped: report.length - checked.length,
    sideways: checked.filter((r) => r.pageOverflow > 1).length,
    textCut: checked.reduce((n, r) => n + r.cut.length, 0),
    numbersCut: checked.reduce((n, r) => n + r.numbersCut, 0),
    outOfCard: checked.reduce((n, r) => n + r.stickOut.length, 0),
    unevenRows: checked.reduce((n, r) => n + r.unevenRows, 0),
    rowSpill: checked.reduce((n, r) => n + r.rowSpill, 0),
    extraNotices: checked.filter((r) => r.extraNotices > 0).length,
    settingNames: checked.reduce((n, r) => n + r.settingNames, 0),
    rawErrors: checked.filter((r) => r.rawErrors.length > 0).length,
    asciiMinus: checked.reduce((n, r) => n + (r.asciiMinus ?? 0), 0),
    sourceNames: checked.reduce((n, r) => n + (r.sourceNameCount ?? 0), 0),
    filePaths: checked.reduce((n, r) => n + (r.filePaths ?? 0), 0),
    repeatedFigures: checked.filter((r) => (r.repeatedFigures ?? []).length > 0).length,
    oldNames: checked.reduce((n, r) => n + r.oldNames.length, 0),
    smallText: checked.reduce((n, r) => n + r.smallCount, 0),
    stillLoading: checked.filter((r) => !r.settled).length,
  }
  writeFileSync(join(outDir, 'report.json'), JSON.stringify({ base: opts.base, jobs: opts.jobs, totals, pages: report }, null, 1))
  // The profile holds nothing worth keeping. Chrome may still be letting go of it; that is not a failure.
  try {
    rmSync(join(outDir, 'chrome-profile'), { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
  } catch {
    // left behind in the output folder, outside the repository
  }

  console.log('')
  console.log(
    `${totals.pages} page x width checks${totals.skipped ? ` (${totals.skipped} route skipped)` : ''}: ` +
      `sideways scroll ${totals.sideways}, numbers cut ${totals.numbersCut}, out of card ${totals.outOfCard}, ` +
      `uneven rows ${totals.unevenRows}, rows too wide ${totals.rowSpill}, ` +
      `pages with a second notice ${totals.extraNotices}, setting names ${totals.settingNames}, pages with raw errors ${totals.rawErrors}, ` +
      `ascii minus ${totals.asciiMinus}, provider or model names ${totals.sourceNames}, file paths ${totals.filePaths}, ` +
      `pages with a figure twice ${totals.repeatedFigures}, ` +
      `old names ${totals.oldNames}, text under ${MIN_TEXT_PX}px ${totals.smallText}, pages never settled ${totals.stillLoading}, ` +
      `other text cut ${totals.textCut - totals.numbersCut}`,
  )
  console.log(`Captures and report.json: ${outDir}`)
  const failed =
    totals.sideways + totals.numbersCut + totals.outOfCard + totals.unevenRows + totals.rowSpill +
      totals.extraNotices + totals.settingNames + totals.rawErrors + totals.asciiMinus +
      totals.sourceNames + totals.filePaths + totals.repeatedFigures + totals.oldNames + totals.smallText +
      totals.stillLoading >
    0
  console.log(
    failed
      ? 'FAILED: a number is cut, something sticks out of its card, a page scrolls sideways, rows that should match do not, ' +
          'or a page shows a second "not advice" notice, a setting name, raw error text, a negative figure with an ASCII hyphen, ' +
          `a provider or model name, a file path, the same named figure twice, an old screen or figure name, text under ${MIN_TEXT_PX}px, ` +
          'or never finished loading.'
      : 'OK',
  )
  return failed ? 1 : 0
}

main().then(
  (code) => process.exit(code),
  (error) => {
    console.error(error.message)
    process.exit(2)
  },
)
