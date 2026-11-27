import { describe, expect, it } from 'vitest'

import { BANNED_WORDS_RE, GRADE_WORDS_RE } from './learn'
import {
  durationKo,
  monthKo,
  periodKo,
  recoveryLabel,
  shortSeriesName,
  STRESS_TEXT,
  subjectParticle,
  toleranceLine,
  toleranceRest,
} from './stress'

describe('stress wording', () => {
  it('keeps every fixed text free of advice, grade and gain/loss words', () => {
    const texts = [
      ...Object.values(STRESS_TEXT),
      toleranceLine({ tolerance_pct: 20, saved: false }),
      toleranceLine({ tolerance_pct: 15, saved: true }),
    ]
    for (const t of texts) {
      expect(t).not.toMatch(BANNED_WORDS_RE)
      expect(t).not.toMatch(GRADE_WORDS_RE)
      expect(t).not.toMatch(/[▲▼]|AM_|사고 나|사고 난|%p|봉/)
    }
  })

  it('says the default standard until one is chosen', () => {
    expect(toleranceRest({ tolerance_pct: 20, saved: false })).toBe('20% · 기본 기준(보통)')
    expect(toleranceRest({ tolerance_pct: 12.5, saved: true })).toBe('12.5% · 내 기준')
  })

  it('turns dates and day counts into plain words', () => {
    expect(monthKo('2000-03-24')).toBe('2000년 3월')
    expect(periodKo({ start: '2007-10-09', end: '2009-03-09' })).toBe('2007년 10월 ~ 2009년 3월')
    expect(durationKo(0)).toBe('0일')
    expect(durationKo(33)).toBe('약 1개월')
    expect(durationKo(30)).toBe('30일')
    expect(durationKo(150)).toBe('약 5개월')
    expect(durationKo(365)).toBe('약 1년')
    expect(durationKo(2624)).toBe('약 7년 2개월')
  })

  it('names the recovered series with the right subject particle', () => {
    expect(recoveryLabel({ reference_name_ko: 'S&P500(미국 큰 회사 500곳)' })).toBe('S&P500이 회복하기까지')
    expect(recoveryLabel({ reference_name_ko: '비트코인(달러 가격)' })).toBe('비트코인이 회복하기까지')
    expect(recoveryLabel({ reference_name_ko: '나스닥100(미국 기술 회사 중심 100곳)' })).toBe('나스닥100이 회복하기까지')
    expect(recoveryLabel({ reference_name_ko: null })).toBe('지수가 회복하기까지')
    expect(subjectParticle('코스피')).toBe('가')
    expect(subjectParticle('AAA2')).toBe('가')
    expect(shortSeriesName('비트코인(업비트 원화 가격)')).toBe('비트코인')
  })
})
