import { describe, expect, it } from 'vitest'

import type { GlossaryTerm } from '../api/client'
import {
  DATE_ESTIMATES,
  datePickReason,
  dateQuestion,
  estimatedDate,
  IMPORT_DATE_TEXT,
  isEstimate,
} from './importDates'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from './learn'
import { againstLimit, FROM_PRETRADE, pretradeStatusWord, STATUS_CHIP_TONE, STATUS_CODE_ORDER, STATUS_WORDS_KO } from './status'
import { GLOSSARY_TEXT, searchGlossary, segmentsText, TERM_TEXT, TERMS, type TermSegment } from './terms'
import { asOfLine, estimatedDateNote, sameMoneyParts, WELCOME_TEXT } from './welcome'
import { IMPORT_TEXT } from './importPage'

/** Every string a text object holds, functions called with synthetic values, segments joined. */
function strings(obj: Record<string, unknown>): string[] {
  const out: string[] = []
  for (const v of Object.values(obj)) {
    if (typeof v === 'string') out.push(v)
    else if (typeof v === 'function') {
      const r = (v as (...a: unknown[]) => unknown)('AAA', '42%')
      if (typeof r === 'string') out.push(r)
      else if (r && typeof r === 'object') out.push(...Object.values(r as Record<string, string>))
    } else if (Array.isArray(v)) out.push(segmentsText(v as TermSegment[]))
  }
  return out
}

/** Words a beginner screen does not use (plan L §7) and arrows that would read as gain/loss. */
const JARGON_RE = /AM_|봉|%p|창 시작|실질 종목 수/

const welcome = [
  ...strings(WELCOME_TEXT),
  ...Object.values(sameMoneyParts('1,234,000원')),
  asOfLine('11월 26일'),
  estimatedDateNote([{ trade_date: '2026-08-27', note: '스크린샷 가져오기 · 매수일 추정' }], (d) => d, new Date(2026, 10, 26)) ?? '',
]
const terms = [...Object.values(TERMS).flatMap((t) => [t.name, t.short]), ...Object.values(TERM_TEXT)]
const importDates = [
  ...DATE_ESTIMATES.map((e) => e.label),
  ...Object.values(IMPORT_DATE_TEXT),
  ...(['stock', 'crypto'] as const).map((g) => dateQuestion(g, true)),
  datePickReason(['stock'], false) ?? '',
  datePickReason(['stock', 'crypto'], true) ?? '',
  datePickReason(['crypto'], true) ?? '',
  ...Object.values(IMPORT_TEXT).map((v) => (typeof v === 'function' ? v(3) : v)),
]

describe('welcome, term and import-date wording', () => {
  it('has no advice, promise or grading word, no arrow and no jargon', () => {
    for (const s of [...welcome, ...terms, ...importDates, ...Object.values(STATUS_WORDS_KO)]) {
      expect(s, s).not.toMatch(BANNED_WORDS_RE)
      expect(s, s).not.toMatch(GRADE_WORDS_RE)
      expect(s, s).not.toMatch(/[▲▼]/)
      expect(s, s).not.toMatch(JARGON_RE)
    }
  })

  it('says a past comparison is past and the page is not advice', () => {
    expect(segmentsText(WELCOME_TEXT.spNote)).toContain('과거는 미래를 보장하지 않습니다')
    expect(segmentsText(WELCOME_TEXT.spNote)).toContain('수수료·세금은 빼고')
    expect(WELCOME_TEXT.footer).toContain('투자 조언이 아닙니다')
  })

  it('builds the S&P500 line around the term, and joins segments by the term names', () => {
    const p = sameMoneyParts('1,000원')
    expect(`${p.before}${TERMS.sp500.name}${p.after}`).toBe('같은 돈을 S&P500에 넣었다면 지금 1,000원')
    expect(segmentsText(['한 종목 ', { term: 'weight' }, ' · ', { term: 'stop-loss-line' }])).toBe('한 종목 비중 · 손절선')
    expect(segmentsText(WELCOME_TEXT.spNote)).toMatch(/^S&P500을 따라가는 ETF인 SPY를/)
  })
})

describe('terms', () => {
  it('has a short fallback card for each word the screens underline, keyed by its glossary id and linked to its lesson', () => {
    expect(Object.keys(TERMS).sort()).toEqual(['average-cost', 'etf', 'max-single-weight', 'sp500', 'stop-loss-line', 'weight'])
    for (const [id, t] of Object.entries(TERMS)) {
      expect(t.id).toBe(id)
      expect(id).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/)
      expect(t.short.length, id).toBeGreaterThan(20)
      expect(t.short.length, id).toBeLessThan(120)
      expect(t.lessonId, id).toMatch(/^[a-z0-9-]+$/)
    }
    expect(TERMS.sp500.lessonId).toBe('sp500-first')
    expect(TERMS.etf.lessonId).toBe('etf-and-index')
    expect(TERMS['stop-loss-line'].lessonId).toBe('stop-loss-and-rules')
  })

  it('says a stop line is where I think again, not a promised sale', () => {
    expect(TERMS['stop-loss-line'].short).toContain('꼭 팔린다는 뜻은 아니고')
  })

  it('keeps the fallback ids among the server glossary ids', () => {
    // The ids of app.learn.glossary (backend), in its order; a renamed id would orphan a fallback.
    const server = [
      'stock', 'etf', 'index', 'sp500', 'nasdaq100', 'leveraged-inverse-etf', 'diversification', 'principal',
      'average-cost', 'return-rate', 'stop-loss-line', 'weight', 'max-single-weight', 'fx-gain-loss', 'dividend',
      'ex-dividend', 'stock-split', 'volatility', 'drawdown', 'revenue-and-profit', 'market-cap', 'per',
      'earnings-release', 'coin', 'kimchi-premium', 'rebalancing', 'regular-investing', 'fees-and-taxes',
      'chasing-buy', 'past-and-future',
    ]
    for (const id of Object.keys(TERMS)) expect(server, id).toContain(id)
  })
})

describe('the glossary search', () => {
  const t = (id: string, name_ko: string, aliases: string[], short_ko: string): GlossaryTerm => ({
    id,
    name_ko,
    aliases,
    short_ko,
    body_ko: '',
    example_kind: null,
    lesson_ids: [],
    references: [],
  })
  const terms = [
    t('stop-loss-line', '손절선', ['손절 기준'], '다시 생각해 보겠다고 정해 둔 가격이에요.'),
    t('etf', 'ETF', ['상장지수펀드'], '여러 종목을 한 바구니에 담은 상품이에요.'),
    t('weight', '비중', [], '한 종목이 차지하는 몫이에요. 손절과는 달라요.'),
  ]

  it('finds a word by its name, another name or its meaning, ignoring spaces and case, names first', () => {
    expect(searchGlossary(terms, '').map((x) => x.id)).toEqual(['stop-loss-line', 'etf', 'weight'])
    expect(searchGlossary(terms, 'etf').map((x) => x.id)).toEqual(['etf'])
    expect(searchGlossary(terms, '상장 지수').map((x) => x.id)).toEqual(['etf'])
    expect(searchGlossary(terms, '손절').map((x) => x.id)).toEqual(['stop-loss-line', 'weight'])
    expect(searchGlossary(terms, '바구니').map((x) => x.id)).toEqual(['etf'])
    expect(searchGlossary(terms, '없는말')).toEqual([])
  })

  it('has plain words on the page', () => {
    const texts = Object.values(GLOSSARY_TEXT).map((v) => (typeof v === 'function' ? (v as (x: never) => string)('3' as never) : v))
    for (const s of texts) {
      expect(s, s).not.toMatch(BANNED_WORDS_RE)
      expect(s, s).not.toMatch(GRADE_WORDS_RE)
      expect(s, s).not.toMatch(JARGON_RE)
    }
  })
})

describe('the four status words', () => {
  it('has exactly four words, one tone each, worst first', () => {
    expect(STATUS_WORDS_KO).toEqual({ inside: '기준 안', near: '기준 가까움', over: '기준 넘음', unknown: '확인 못 함' })
    expect(STATUS_CODE_ORDER).toEqual(['over', 'near', 'unknown', 'inside'])
    expect(new Set(Object.values(STATUS_CHIP_TONE)).size).toBe(4)
  })

  it('never uses a gain/loss colour or the accent; amber only for what wants a look', () => {
    for (const [code, tone] of Object.entries(STATUS_CHIP_TONE)) {
      expect(tone, code).not.toMatch(/gain|loss|accent|danger/)
      expect(tone.includes('warn'), code).toBe(code === 'over' || code === 'near')
    }
    // "Could not check" differs from a pass by shape, not only by its words.
    expect(STATUS_CHIP_TONE.unknown).toContain('border-dashed')
  })

  it('maps the before-buy codes onto the same words', () => {
    expect(FROM_PRETRADE).toEqual({ ok: 'inside', warn: 'near', over: 'over', unknown: 'unknown' })
    expect(pretradeStatusWord('warn')).toBe('기준 가까움')
    expect(pretradeStatusWord('unknown')).toBe('확인 못 함')
  })

  it('compares a figure with its limit using the last tenth as "close"', () => {
    expect(againstLimit(21, 20)).toBe('over')
    expect(againstLimit(20, 20)).toBe('near')
    expect(againstLimit(18.5, 20)).toBe('near')
    expect(againstLimit(18, 20)).toBe('inside')
    expect(againstLimit(0, 0)).toBe('inside')
    expect(againstLimit(null, 20)).toBe('unknown')
    expect(againstLimit(10, undefined)).toBe('unknown')
    expect(againstLimit(Number.NaN, 20)).toBe('unknown')
  })
})

describe('"대략 언제 샀어요?"', () => {
  const today = new Date(2026, 10, 26) // 2026-11-26, local

  it('turns each pick into a local date that many days back', () => {
    expect(estimatedDate('month', today)).toBe('2026-11-11')
    expect(estimatedDate('quarter', today)).toBe('2026-08-27')
    expect(estimatedDate('half', today)).toBe('2026-05-28')
    expect(estimatedDate('year', today)).toBe('2025-11-26')
    expect(estimatedDate('unknown', today)).toBe('2026-11-26')
  })

  it('crosses a month and a year boundary by the calendar', () => {
    expect(estimatedDate('month', new Date(2026, 0, 5))).toBe('2025-12-21')
    expect(estimatedDate('year', new Date(2028, 1, 29))).toBe('2027-03-01')
  })

  it('marks every pick but "모름(오늘)" as an estimate', () => {
    expect(DATE_ESTIMATES.map((e) => e.value)).toEqual(['month', 'quarter', 'half', 'year', 'unknown'])
    expect(isEstimate('quarter')).toBe(true)
    expect(isEstimate('unknown')).toBe(false)
    expect(isEstimate(null)).toBe(false)
    expect(IMPORT_DATE_TEXT.hint).toContain('매수일 추정')
  })

  it('names the rough start date on the S&P500 card, and only for trades marked as estimated', () => {
    const est = '스크린샷 가져오기 · 매수일 추정'
    const day = (d: string) => d
    expect(estimatedDateNote([{ trade_date: '2026-08-27', note: est }], day, today)).toBe(
      '고른 날짜(대략 3개월 전, 2026-08-27)에 같은 돈을 넣었다고 가정했어요.',
    )
    expect(estimatedDateNote([{ trade_date: '2026-11-11', note: est }], day, today)).toContain('대략 한 달 전')
    expect(estimatedDateNote([{ trade_date: '2025-11-26', note: est }], day, today)).toContain('대략 1년 전')
    // Two groups picked apart: both dates, oldest first.
    expect(
      estimatedDateNote([{ trade_date: '2026-11-11', note: est }, { trade_date: '2026-05-28', note: est }], day, today),
    ).toBe('고른 날짜(대략 6개월 전, 2026-05-28 · 대략 한 달 전, 2026-11-11)에 같은 돈을 넣었다고 가정했어요.')
    expect(estimatedDateNote([{ trade_date: '2026-08-27', note: '스크린샷 가져오기' }], day, today)).toBeUndefined()
    expect(estimatedDateNote(undefined, day, today)).toBeUndefined()
  })
})

describe('the import page', () => {
  it('says first that the app links to no account and places no order, and names no model', () => {
    expect(IMPORT_TEXT.trust).toBe('이 앱은 증권사·거래소 계좌에 연결하지 않고, 주문도 하지 않아요. 사진에서 숫자만 읽어요.')
    const all = Object.values(IMPORT_TEXT).map((v) => (typeof v === 'function' ? v(3) : v)).join(' ')
    expect(all).not.toMatch(/끌어다|qwen|ollama|Ollama|AI\(|모델/)
  })
})
