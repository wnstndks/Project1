import { describe, expect, it } from 'vitest'

import { ApiError } from '../api/errors'
import { ERROR_TEXT, errorLine, isReadableKorean } from './errorText'

describe('errorLine (ISSUE-079)', () => {
  it('turns an unknown ticker into the ticker hint where the reader asked about a ticker, for 404 and 422 alike', () => {
    const symbol = { context: 'symbol' } as const
    expect(errorLine(new ApiError(404, "Unknown symbol 'AAA'"), symbol)).toBe(ERROR_TEXT.unknownSymbol)
    expect(errorLine(new ApiError(422, "Invalid stock symbol '애플'"), symbol)).toBe(ERROR_TEXT.unknownSymbol)
    expect(errorLine(new ApiError(404, 'Not Found'), symbol)).toBe(ERROR_TEXT.unknownSymbol)
    expect(ERROR_TEXT.unknownSymbol).toBe('이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요')
  })

  it('never gives the ticker hint outside the symbol context (ISSUE-084)', () => {
    // A series the page needed behind the scenes (the exchange rate) is not something the reader typed.
    expect(errorLine(new ApiError(404, "Unknown symbol 'KRW=X'"))).toBe(ERROR_TEXT.notFound)
    expect(errorLine(new ApiError(422, "Invalid stock symbol 'x'"))).toBe(ERROR_TEXT.invalidInput)
    expect(errorLine(new ApiError(404, "Unknown symbol 'KRW=X'"), { context: 'general' })).toBe(ERROR_TEXT.notFound)
  })

  it('says a provider outage is an outage, in the symbol context too', () => {
    expect(errorLine(new ApiError(502, "Unknown symbol 'AAA'"), { context: 'symbol' })).toBe(ERROR_TEXT.upstream)
    expect(errorLine(new ApiError(502, '시세를 지금 받지 못했어요'))).toBe(ERROR_TEXT.upstream)
  })

  it("keeps the server's own Korean refusal about a ticker in the symbol context", () => {
    const own = "'ZZZZ' 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 적어 주세요."
    expect(errorLine(new ApiError(422, own, 'unknown_symbol'), { context: 'symbol' })).toBe(own)
  })

  it('never shows a 5xx message, even a Korean one', () => {
    expect(errorLine(new ApiError(502, 'AAA info failed for provider: timeout'))).toBe(ERROR_TEXT.upstream)
    expect(errorLine(new ApiError(502, 'Upbit request failed: 503'))).toBe(ERROR_TEXT.upstream)
    expect(errorLine(new ApiError(500, 'Internal Server Error'))).toBe(ERROR_TEXT.upstream)
    expect(errorLine(new ApiError(503, '서버가 바빠요'))).toBe(ERROR_TEXT.upstream)
  })

  it('says the server could not be reached for a browser network failure', () => {
    expect(errorLine(new TypeError('Failed to fetch'))).toBe(ERROR_TEXT.network)
    expect(errorLine(new TypeError('NetworkError when attempting to fetch resource.'))).toBe(ERROR_TEXT.network)
  })

  it("shows the server's own Korean guidance for a 4xx", () => {
    // A DomainError written for the user (policy check) and the demo's refusal.
    const policy = '자산군 목표 비중(주식·코인·현금)의 합이 100이어야 합니다'
    expect(errorLine(new ApiError(422, policy))).toBe(policy)
    expect(errorLine(new ApiError(403, '데모에서는 저장·수정할 수 없어요', 'demo_read_only'))).toBe('데모에서는 저장·수정할 수 없어요')
    const training = '예측 모델 학습이 이미 진행 중이에요. 끝난 뒤에 다시 확인해 주세요.'
    expect(errorLine(new ApiError(409, training))).toBe(training)
    // The reason the reader must fix (ISSUE-083): sold more than held that day.
    const oversell = '2026-11-20에 VOO 99,999주를 팔 수 없어요. 그날 가진 수량은 13주예요. 수량이나 날짜를 확인해 주세요.'
    expect(errorLine(new ApiError(422, oversell))).toBe(oversell)
    // Tickers and currency codes inside a Korean sentence are fine.
    expect(errorLine(new ApiError(422, '주식은 달러(USD)로만 기록합니다'))).toBe('주식은 달러(USD)로만 기록합니다')
  })

  it('falls back to the status line when a 4xx message is English or carries raw traces', () => {
    expect(errorLine(new ApiError(422, 'quantity: Input should be greater than 0'))).toBe(ERROR_TEXT.invalidInput)
    expect(errorLine(new ApiError(422, 'trade_date cannot be in the future'))).toBe(ERROR_TEXT.invalidInput)
    // Korean head, engine message tail (field name): not readable as a whole.
    expect(errorLine(new ApiError(422, '정책이 잘못되었습니다: max_weight_pct must be positive'))).toBe(ERROR_TEXT.invalidInput)
    expect(errorLine(new ApiError(404, 'Transaction 5 not found'))).toBe(ERROR_TEXT.notFound)
    expect(errorLine(new ApiError(409, 'Training for AAA is already running'))).toBe(ERROR_TEXT.conflict)
    expect(errorLine(new ApiError(403, 'Forbidden'))).toBe(ERROR_TEXT.notAllowed)
    expect(errorLine(new ApiError(413, 'Payload Too Large'))).toBe(ERROR_TEXT.tooLarge)
    expect(errorLine(new ApiError(418, "I'm a teapot"))).toBe(ERROR_TEXT.general)
  })

  it("passes this app's own Korean form checks and hides anything else", () => {
    expect(errorLine(new Error('금액은 0보다 커야 합니다'))).toBe('금액은 0보다 커야 합니다')
    expect(errorLine('목표 비중: 숫자를 입력하세요')).toBe('목표 비중: 숫자를 입력하세요')
    expect(errorLine(new Error('Something broke'))).toBe(ERROR_TEXT.general)
    expect(errorLine(undefined)).toBe(ERROR_TEXT.general)
    expect(errorLine({ detail: 'x' })).toBe(ERROR_TEXT.general)
  })
})

describe('isReadableKorean', () => {
  it('needs Hangul and no raw trace', () => {
    expect(isReadableKorean('로그인이 필요합니다')).toBe(true)
    expect(isReadableKorean('No transactions for AAA')).toBe(false)
    expect(isReadableKorean('설정 AM_SEC_USER_AGENT가 없어요')).toBe(false)
    expect(isReadableKorean('모델이 없습니다. `ollama pull x`을 실행하세요')).toBe(false)
    expect(isReadableKorean('시세를 Yahoo에서 받지 못했어요')).toBe(false)
    expect(isReadableKorean('정책 오류: weights must sum to 100')).toBe(false)
  })

  it('keeps every fixed line itself readable', () => {
    for (const line of Object.values(ERROR_TEXT)) expect(isReadableKorean(line), line).toBe(true)
  })
})
