import { ApiError } from '../api/errors'

/**
 * What a failed request says on screen: one plain Korean line, never the raw server or browser
 * message (ISSUE-079, D-040 2nd round). The raw text goes to the console for the next engineer.
 * Every error sentence the user sees for a failed call lives here.
 */
export const ERROR_TEXT = {
  unknownSymbol: '이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요',
  network: '서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요',
  upstream: '지금 정보를 가져오지 못했어요. 잠시 뒤 다시 시도해 주세요',
  invalidInput: '입력한 값을 확인해 주세요',
  notFound: '찾는 정보가 없어요. 화면을 새로 고쳐 다시 확인해 주세요',
  notAllowed: '지금은 할 수 없는 일이에요',
  conflict: '이미 진행 중인 일이 있어요. 잠시 뒤 다시 확인해 주세요',
  tooLarge: '보낸 파일이 너무 커요. 더 작은 파일로 다시 해 주세요',
  general: '문제가 생겼어요. 잠시 뒤 다시 시도해 주세요',
  /** A background refresh failed; what is on screen is the last copy that arrived. */
  refreshFailed: '최근 자료를 새로 받지 못했어요. 마지막으로 받은 자료를 보여 줘요',
  /** A background refresh failed and nothing arrived before. */
  fetchFailed: '자료를 받지 못했어요. 잠시 뒤 다시 시도해 주세요',
  trainingFailed: '예측 모델 학습을 끝내지 못했어요. 잠시 뒤 다시 시도해 주세요',
} as const

/**
 * "This name is not a ticker": FastAPI's 404 `Unknown symbol '…'` and the 422 `Invalid stock symbol '…'`.
 * Read only where the reader asked about one ticker (`context: 'symbol'`): elsewhere the same words
 * come from a series the page needed behind the scenes (the exchange rate, a benchmark), and a
 * ticker hint would send the reader to search for something they never typed (ISSUE-084).
 */
const UNKNOWN_SYMBOL = /Unknown symbol|Invalid stock symbol/i

/**
 * Traces of a raw message a beginner cannot act on: English error phrases, setting names, code
 * (backticks, snake_case field names such as `trade_date`), provider and model names, and any run
 * of three or more English words. The same phrases the screen check counts on drawn pages
 * (`scripts/screen-check.mjs`), plus the code-shaped ones.
 */
const RAW_TRACE =
  /Unknown symbol|Invalid stock symbol|Failed to fetch|Internal Server Error|Input should be|request failed|info failed|Error|Exception|Traceback|AM_[A-Z]|`|[a-z]+_[a-z]|[A-Za-z]+\s+[A-Za-z]+\s+[A-Za-z]+/
/** Provider and model names a raw message may carry; matched, never drawn (`sourceWords.test.ts` allows this line). */
const SOURCE_NAMES = /yfinance|Yahoo|Upbit|Ollama|Claude|Anthropic|GDELT|FinBERT|LightGBM|OpenFIGI/i

const HANGUL = /[가-힣]/

/**
 * Whether a message is a Korean sentence the user can read as it is. The server writes some of
 * its refusals for the user (a DomainError such as "자산군 목표 비중의 합은 100이어야 합니다",
 * the demo's "데모에서는 저장·수정할 수 없어요"); those are the guidance the reader needs, so they
 * are shown. The rule is fixed, and `errorText.test.ts` pins it:
 *
 * 1. it contains Hangul, and
 * 2. it carries none of the `RAW_TRACE` marks (an English phrase, a setting or field name, code,
 *    three English words in a row) and no provider or model name (`SOURCE_NAMES`).
 *
 * Anything else ("Unknown symbol 'AAA'", "정책이 잘못되었습니다: max_weight_pct must be …") gets
 * the plain line for its status instead.
 */
export function isReadableKorean(message: string): boolean {
  return HANGUL.test(message) && !RAW_TRACE.test(message) && !SOURCE_NAMES.test(message)
}

/** The plain line for an HTTP status, when the server's own words cannot be shown. */
function statusLine(status: number): string {
  if (status >= 500) return ERROR_TEXT.upstream
  if (status === 404) return ERROR_TEXT.notFound
  if (status === 400 || status === 422) return ERROR_TEXT.invalidInput
  if (status === 403 || status === 401) return ERROR_TEXT.notAllowed
  if (status === 409) return ERROR_TEXT.conflict
  if (status === 413) return ERROR_TEXT.tooLarge
  return ERROR_TEXT.general
}

/**
 * Where an error happened. `symbol`: a request about the one ticker the reader typed or opened
 * (the asset page's info, the price look-up of the trade form, the pre-trade check), so a 404 there
 * means "no such ticker". Anything else is `general`.
 */
export type ErrorContext = 'symbol' | 'general'

/**
 * The one line an error box shows for `error`:
 *
 * - 5xx (502 provider failures included) → `upstream`, whatever the server wrote: a 5xx message
 *   is about the server, not something the reader can fix;
 * - in the `symbol` context only, a ticker the server does not know (404, or the 422
 *   `Invalid stock symbol`) → `unknownSymbol`, with the ticker hint;
 * - any other `ApiError` → the server's sentence when `isReadableKorean`, else `statusLine`
 *   (outside the `symbol` context a 404 is the general `notFound`, never the ticker hint);
 * - the browser's own network failure (a `TypeError` from `fetch`) → `network`;
 * - another `Error` or a string (a form check of this app) → itself when readable, else `general`.
 */
export function errorLine(error: unknown, options: { context?: ErrorContext } = {}): string {
  if (error instanceof ApiError) {
    if (error.status >= 500) return ERROR_TEXT.upstream
    if (options.context === 'symbol') {
      if (error.status === 404 && !isReadableKorean(error.message)) return ERROR_TEXT.unknownSymbol
      if (UNKNOWN_SYMBOL.test(error.message)) return ERROR_TEXT.unknownSymbol
    }
    return isReadableKorean(error.message) ? error.message : statusLine(error.status)
  }
  if (error instanceof TypeError) return ERROR_TEXT.network
  const message = error instanceof Error ? error.message : typeof error === 'string' ? error : ''
  return isReadableKorean(message) ? message : ERROR_TEXT.general
}
