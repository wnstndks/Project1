import { describe, expect, it } from 'vitest'

import type { CoachRiskWindow } from '../api/client'
import {
  ANALYSIS_TAB_OPTIONS,
  ANALYSIS_TABS,
  ANALYSIS_TEXT,
  analysisPath,
  analysisTabOf,
  BENCHMARK_EXPLAIN_KO,
  breakdownNote,
  coinsTogether,
  CONCENTRATION_TEXT,
  ETF_TEXT,
  swingFigure,
  topLine,
  usdNote,
  weightsIntro,
  weightsRest,
} from './analysis'
import { BENCHMARK_ORDER } from './benchmarks'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from './learn'

// Synthetic figures only.
const window1y = (over: Partial<CoachRiskWindow> = {}) =>
  ({ name: '1y', usable: true, reason: null, annual_vol_pct: 20, swing_1sigma_krw: 12_340_000, ...over }) as CoachRiskWindow

describe('"내 돈 자세히" wording', () => {
  const usable = swingFigure(window1y())
  const sentences = [
    ...Object.values(ANALYSIS_TEXT),
    ...ANALYSIS_TAB_OPTIONS.map((o) => o.label),
    breakdownNote({ otherPnl: true, krw: true, stock: true }),
    weightsIntro(3),
    weightsRest(2),
    topLine('AAA').before + '비중' + topLine('AAA').after,
    CONCENTRATION_TEXT.before + CONCENTRATION_TEXT.term + CONCENTRATION_TEXT.after,
    coinsTogether(2),
    usdNote(true),
    usdNote(false),
    `ETF${ETF_TEXT.after}`,
    usable.sub,
    swingFigure(window1y({ usable: false, reason: '자료 부족' })).sub,
    swingFigure(undefined).sub,
  ]

  it('never uses an advice word, a promise, a grading word, an arrow, a setting name or an expert word', () => {
    for (const s of sentences) {
      expect(s, s).not.toMatch(BANNED_WORDS_RE)
      expect(s, s).not.toMatch(GRADE_WORDS_RE)
      expect(s, s).not.toMatch(/[▲▼]/)
      expect(s, s).not.toMatch(/AM_/)
      // Plain words on a beginner page (plan L §6).
      expect(s, s).not.toMatch(/봉|%p|창|실질 종목 수|상한|사고 나면|사고 난 뒤/)
      // Never "my own standard" here: this page reads no standard.
      expect(s, s).not.toMatch(/내가 정한|내 정책|내 규칙/)
    }
  })

  it('names the four tabs in plain words, in order, and keeps the chosen one in the address', () => {
    expect(ANALYSIS_TEXT.title).toBe('내 돈 자세히')
    expect(ANALYSIS_TAB_OPTIONS.map((o) => [o.value, o.label])).toEqual([
      ['performance', '성과'],
      ['composition', '구성'],
      ['swing', '흔들림'],
      ['future', '앞으로'],
    ])
    expect(ANALYSIS_TAB_OPTIONS.map((o) => o.value)).toEqual([...ANALYSIS_TABS])
    expect(analysisTabOf(null)).toBe('performance')
    expect(analysisTabOf('swing')).toBe('swing')
    expect(analysisTabOf('SWING')).toBe('performance')
    expect(analysisTabOf('nonsense')).toBe('performance')
    expect(analysisPath('performance')).toBe('/portfolio')
    expect(analysisPath('composition')).toBe('/portfolio?tab=composition')
  })

  it('says past figures are past, with the window, and gives the server reason when there is none', () => {
    expect(usable.usable).toBe(true)
    if (usable.usable) expect(usable.value).toMatch(/^±/)
    expect(usable.sub).toContain('지난 1년')
    expect(usable.sub).toContain('과거는 미래를 보장하지 않아요')
    expect(swingFigure(window1y({ usable: false, reason: '자료 부족' }))).toEqual({
      usable: false,
      sub: '흔들림을 계산하지 못했어요: 자료 부족',
    })
  })

  it('names the hero figures in words only, never as a second number', () => {
    // The formula heads the card in names only (ISSUE-099); the note says only what applies.
    expect(ANALYSIS_TEXT.formula).toBe('지금까지 손익 = 평가손익 + 실현손익 + 배당')
    expect(ANALYSIS_TEXT.formula).not.toMatch(/\d/)
    expect(breakdownNote({ otherPnl: false, krw: false, stock: false })).toBe('')
    // 환차손익 is named as a part of 평가손익, not a fourth part of the sum.
    expect(ANALYSIS_TEXT.fxWithin).toBe('평가손익 안의 환율 몫')
    expect(breakdownNote({ otherPnl: false, krw: true, stock: false })).toContain('(환차손익)이 평가손익 안에 들어 있어요')
    // The coin sentence carries no weight: the asset mix beside it has the figure.
    expect(coinsTogether(2)).not.toMatch(/%/)
  })
})

describe('what each comparison line is (ISSUE-100)', () => {
  it('says in one plain line what every benchmark on the chart is', () => {
    for (const symbol of BENCHMARK_ORDER) {
      const line = BENCHMARK_EXPLAIN_KO[symbol]
      expect(line, symbol).toBeTruthy()
      expect(line).not.toMatch(BANNED_WORDS_RE)
      expect(line).not.toMatch(GRADE_WORDS_RE)
    }
    expect(BENCHMARK_EXPLAIN_KO.QQQ).toContain('100개')
  })
})
