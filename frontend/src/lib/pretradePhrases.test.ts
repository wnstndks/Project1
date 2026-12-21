import { describe, expect, it } from 'vitest'

import type { CoachContribution, Pretrade, PretradeItem, PretradeStatus, WhatIfSide } from '../api/client'
import * as phrases from './pretrade'
import {
  addAmount,
  AMOUNT_CHIPS,
  checkChange,
  checkFigure,
  checkKey,
  checkName,
  excludedPhrase,
  formatAmountInput,
  foldGroups,
  groupChecks,
  pretradeBuyLines,
  mismatchPhrase,
  parseAmount,
  parseWeight,
  PRETRADE_MAX_KRW,
  pretradeBuyVerdict,
  pretradeDefaultNoteParts,
  pretradeFigures,
  pretradeInput,
  pretradeInputFromSearch,
  pretradeItemSentence,
  pretradeMoreSummary,
  pretradeMovedListTitle,
  pretradeNotes,
  pretradeReason,
  pretradeReasonLine,
  pretradeOutsideTitle,
  pretradePath,
  pretradeRoomLine,
  pretradeUnchangedNote,
  pretradeUnchangedTitle,
  pretradeUnknownTitle,
  sharePhrase,
  STATUS_LABELS_KO,
  STATUS_ORDER,
  SWING_OFFSET_KO,
  lineNotes,
  swingBarWidth,
  swingReason,
  swingRestLabel,
  swingScale,
  swingWindowPhrase,
  weightsToForm,
  WHAT_IF_FIXED_KO,
  whatIfDirty,
  whatIfDrawdown,
  whatIfInput,
  whatIfMixPhrase,
  whatIfReason,
  whatIfSum,
  whatIfSumPhrase,
  whatIfSwing,
  whatIfWindowTitle,
} from './pretrade'
import type { StandardState } from './standard'
import { FROM_PRETRADE, STATUS_CHIP_TONE } from './status'

// Synthetic values only (public repo).
const BANNED = /추천|사세요|파세요|오를|예상 수익/
const STATUSES: PretradeStatus[] = ['over', 'warn', 'unknown', 'ok']

const check = (over: Partial<PretradeItem>): PretradeItem => ({
  code: 'position_cap',
  subject: 'AAA',
  status: 'ok',
  status_label_ko: '기준 안',
  label_ko: '한 종목 최대 비중',
  detail_ko: '',
  value: 12.34,
  limit: 20,
  status_before: 'ok',
  effect: 'same',
  effect_label_ko: '이 매수로 달라지지 않음',
  already_outside: false,
  ...over,
})

const base: Pretrade = {
  as_of: '2026-10-16',
  symbol: 'AAA',
  asset_class: 'stock',
  currency: 'USD',
  buy_krw: 1_000_000,
  price: 100,
  price_krw: 135_000,
  approx_qty: 7.4074,
  usd_krw: 1350,
  is_new_symbol: false,
  holdings_after: 2,
  policy_set: true,
  cash_known: true,
  cash_as_of: '2026-10-10',
  cash_stale: false,
  equity_before_krw: 10_000_000,
  equity_after_krw: 10_000_000,
  invested_before_krw: 8_000_000,
  invested_after_krw: 9_000_000,
  new_money_krw: 0,
  buy_pct_equity: 10,
  weight_before_pct: 5,
  weight_after_pct: 15,
  cap_pct: 20,
  room_krw: 1_500_000,
  room_after_krw: 500_000,
  room_withheld: null,
  room_withheld_ko: null,
  crypto_before_pct: 10,
  crypto_after_pct: 10,
  crypto_cap_pct: 30,
  crypto_room_krw: 2_000_000,
  crypto_room_after_krw: 2_000_000,
  usd_before_pct: 70,
  usd_after_pct: 80,
  classes: [
    { asset_class: 'stock', label_ko: '주식', before_pct: 70, after_pct: 80, target_pct: 80, drift_pt: 0, within_band: true },
    { asset_class: 'crypto', label_ko: '코인', before_pct: 10, after_pct: 10, target_pct: 20, drift_pt: -10, within_band: false },
  ],
  band_pt: 5,
  cut_loss_pct: 12.5,
  buy_risk_krw: 125_000,
  buy_risk_basis: 'rule_check',
  below_stop_before: false,
  stop_price_before: 87.5,
  stop_price_after: 88,
  total_risk_before_pct: 4,
  total_risk_after_pct: 5.25,
  total_risk_cap_pct: 8,
  total_risk_left_out: 0,
  cash_before_krw: 2_000_000,
  cash_after_krw: 1_000_000,
  cash_shortfall_krw: 0,
  checks: [],
  status: 'ok',
  status_label_ko: '정책 안',
  counts: { over: 0, warn: 0, unknown: 0, ok: 5 },
  status_from_buy: 'ok',
  status_from_buy_label_ko: '정책 안',
  already_outside: 0,
  headline_ko: '',
  caveats: [],
  line_notes_ko: {},
  price_facts: { usable: false, reason_ko: '지난 시세가 3일치뿐이라 계산하지 못했어요', as_of: null, change_rows: 20, chasing: false, sentences_ko: [], caveats_ko: [] },
  disclaimer_ko: '',
  checked_at: '2026-10-16T01:00:00',
}

/** A standard the user chose, the default while none was, and not known yet (still loading). */
const MINE: StandardState = { saved: true, defaultLabel: '보통' }
const DEFAULT: StandardState = { saved: false, defaultLabel: '보통' }
const figure = (p: Pretrade, key: string, std: StandardState = MINE) => pretradeFigures(p, std).find((f) => f.key === key)!

const share = (symbol: string, weight: number, contribution: number): CoachContribution => ({
  symbol,
  weight_pct: weight,
  invested_weight_pct: weight,
  standalone_vol_pct: 30,
  contribution_pct: contribution,
  vol_contribution_pct: contribution / 4,
})

const side = (over: Partial<WhatIfSide> = {}): WhatIfSide => ({
  annual_vol_pct: 24.5,
  swing_1sigma_krw: 12_340_000,
  max_drawdown_pct: 18.2,
  drawdown_peak: '2026-02-01',
  drawdown_trough: '2026-04-01',
  peak_at_window_start: false,
  rows: 250,
  start: '2025-10-16',
  end: '2026-10-16',
  coverage_pct: 100,
  excluded: [],
  usable: true,
  reason: null,
  ...over,
})

describe('the amount field', () => {
  it('reads whole won, with or without separators, and nothing else', () => {
    expect(parseAmount('1,500,000')).toBe(1_500_000)
    expect(parseAmount(' 300000 ')).toBe(300_000)
    expect(parseAmount('0')).toBe(0)
    for (const bad of ['', '1.5', '-1', '1e6', '백만', '1 000']) expect(parseAmount(bad), bad).toBeNull()
    // Past what a number can hold exactly, it is not an amount.
    expect(parseAmount('99999999999999999999')).toBeNull()
  })

  it('writes thousands separators as you type and drops what is not a digit', () => {
    expect(formatAmountInput('1500000')).toBe('1,500,000')
    expect(formatAmountInput('1,50')).toBe('150')
    expect(formatAmountInput('12a3')).toBe('123')
    expect(formatAmountInput('000120')).toBe('120')
    expect(formatAmountInput('0')).toBe('0')
    expect(formatAmountInput('')).toBe('')
    expect(formatAmountInput('-5.5')).toBe('55')
  })

  it('has three chips that ADD to the amount, a blank counting as 0', () => {
    expect(AMOUNT_CHIPS.map((c) => [c.label, c.add])).toEqual([
      ['+10만', 100_000],
      ['+50만', 500_000],
      ['+100만', 1_000_000],
    ])
    expect(addAmount('', 100_000)).toBe('100,000')
    expect(addAmount('1,500,000', 500_000)).toBe('2,000,000')
    expect(addAmount('abc', 1_000_000)).toBe('1,000,000')
  })

  it('turns the form into a request or says in Korean why not', () => {
    expect(pretradeInput(' aaa ', '1,000,000')).toEqual({ symbol: 'AAA', amount: 1_000_000 })
    expect(pretradeInput('BBB-USD', '1')).toEqual({ symbol: 'BBB-USD', amount: 1 })
    expect(() => pretradeInput('', '1000')).toThrow('종목을 입력하세요')
    expect(() => pretradeInput('삼성', '1000')).toThrow('종목은 영문 티커로 입력하세요')
    expect(() => pretradeInput('AAA', '')).toThrow('금액을 원 단위 숫자로 입력하세요')
    expect(() => pretradeInput('AAA', '0')).toThrow('금액은 0보다 커야 합니다')
    expect(() => pretradeInput('AAA', String(PRETRADE_MAX_KRW + 1))).toThrow('금액은 1,000억원 이하여야 합니다')
    expect(pretradeInput('AAA', String(PRETRADE_MAX_KRW)).amount).toBe(PRETRADE_MAX_KRW)
  })

  it('builds the page address and reads a check back from it', () => {
    expect(pretradePath()).toBe('/pretrade')
    expect(pretradePath('AAA')).toBe('/pretrade?symbol=AAA')
    expect(pretradePath('BBB-USD', 1_000_000)).toBe('/pretrade?symbol=BBB-USD&amount=1000000')
    const read = (query: string) => pretradeInputFromSearch(new URLSearchParams(query))
    expect(read('symbol=aaa&amount=1000000')).toEqual({ symbol: 'AAA', amount: 1_000_000 })
    // Half an address, or a broken one, is no check: the page then waits for the button.
    for (const query of ['', 'symbol=AAA', 'amount=1000', 'symbol=AAA&amount=0', 'symbol=AAA&amount=abc', 'symbol=%EC%82%BC&amount=1']) {
      expect(read(query), query).toBeUndefined()
    }
  })
})

describe('status', () => {
  it('says every status in the app’s four words, worst first', () => {
    expect([...STATUS_ORDER]).toEqual(['over', 'warn', 'unknown', 'ok'])
    expect(STATUS_LABELS_KO).toEqual({ over: '기준 넘음', warn: '기준 가까움', unknown: '확인 못 함', ok: '기준 안' })
  })

  it('keeps one colour to one meaning: amber for outside or near the line, never gain/loss or the accent', () => {
    const tone = (s: PretradeStatus) => STATUS_CHIP_TONE[FROM_PRETRADE[s]]
    expect(tone('over')).toContain('warn')
    expect(tone('warn')).toContain('warn')
    for (const s of ['ok', 'unknown'] as const) expect(tone(s)).not.toContain('warn')
    for (const s of STATUSES) expect(tone(s)).not.toMatch(/gain|loss|accent|danger/)
    // "Could not be checked" does not look like a pass.
    expect(tone('unknown')).not.toBe(tone('ok'))
    expect(tone('unknown')).toContain('border-dashed')
  })

  it('says what this buy itself does, without saying what to do', () => {
    // "기준", not "내가 정한 기준": until one is chosen it is the default.
    expect(pretradeBuyVerdict('over')).toBe('이 매수로 기준을 벗어나거나 기준에서 더 멀어지는 항목이 있어요.')
    expect(pretradeBuyVerdict('warn')).toBe('이 매수로 한도에 가까워지는 항목이 있어요.')
    expect(pretradeBuyVerdict('ok')).toBe('이 매수 때문에 기준을 벗어나거나 한도에 가까워지는 항목은 없어요.')
    expect(pretradeBuyVerdict('unknown')).toContain('확인하지 못했어요')
    // Every sentence is about the buy, and none is a verdict on the whole book.
    for (const s of STATUSES) {
      expect(pretradeBuyVerdict(s), s).toMatch(/^이 매수/)
      expect(pretradeBuyVerdict(s), s).not.toMatch(/하세요|마세요|좋아요|괜찮/)
    }
  })

  it('names the fold by what it holds, counted from its own rows (ISSUE-097 c)', () => {
    const over = check({ code: 'class_drift', subject: 'stock', status: 'over', status_before: 'over', effect: 'same', already_outside: true })
    const unknown = check({ code: 'cash', subject: null, status: 'unknown', status_before: 'unknown', effect: 'unknown' })
    const fine = check({ code: 'crypto_cap', subject: 'crypto', status: 'ok', status_before: 'ok', effect: 'same' })
    const fold = (o: number, u: number) => ({ moved: [], retargeted: [], outside: Array(o).fill(over), unknown: Array(u).fill(unknown), unchanged: [fine] })
    expect(pretradeMoreSummary(fold(2, 1), 1)).toBe('자세히 보기 · 기준 넘는 것 2개 더 · 확인하지 못한 것 1개')
    expect(pretradeMoreSummary(fold(2, 1), 0)).toBe('자세히 보기 · 기준 넘는 것 2개 · 확인하지 못한 것 1개')
    expect(pretradeMoreSummary(fold(0, 1), 1)).toBe('자세히 보기 · 확인하지 못한 것 1개')
    expect(pretradeMoreSummary(fold(0, 0), 0)).toBe('자세히 보기')
    // The first screen's lines are not in the fold: it leaves them out of its groups.
    const groups = groupChecks([over, unknown, fine])
    expect(foldGroups(groups, [over]).outside).toEqual([])
    expect(pretradeOutsideTitle(2)).toBe('이미 기준 밖이던 것 2개')
    expect(pretradeUnknownTitle(1)).toBe('확인하지 못한 것 1개')
    expect(pretradeUnchangedTitle(4)).toBe('이 매수로 달라지지 않는 것 4개')
  })

  it('explains the first line this buy makes worse at status_from_buy, else where the symbol ends up', () => {
    const cap = check({ status: 'ok', status_before: 'ok', effect: 'worse', value: 12, limit: 20 })
    const risk = check({ code: 'total_risk', subject: null, status: 'warn', status_before: 'ok', effect: 'worse', value: 7.6, limit: 8 })
    const better = check({ code: 'crypto_cap', subject: 'crypto', status: 'warn', status_before: 'over', effect: 'better', value: 29, limit: 30 })
    const p = { ...base, cash_before_krw: null, status_from_buy: 'warn' as const, checks: [cap, better, risk] }
    // A line made better is not "from the buy", even at the same status.
    expect(pretradeReasonLine(p)).toBe(risk)
    expect(pretradeReason(p, MINE)).toBe('가진 종목이 모두 손절선까지 내려가면 평가액의 7.6%를 잃게 돼요. 내가 정한 한도는 8%예요.')
    expect(pretradeReasonLine({ ...p, status_from_buy: 'ok' })).toBe(cap)
    expect(pretradeReason({ ...p, status_from_buy: 'ok' }, MINE)).toBe('사면 AAA 비중이 전체의 12.0%가 돼요. 내가 정한 한 종목 최대 비중은 20%예요.')
    // Before a standard was chosen the line is the default's, never "내가 정한"; while that is
    // not known yet (loading), it has no owner at all.
    expect(pretradeReason({ ...p, status_from_buy: 'ok' }, DEFAULT)).toBe('사면 AAA 비중이 전체의 12.0%가 돼요. 기본 기준(보통)의 한 종목 최대 비중은 20%예요.')
    expect(pretradeReason(p)).toBe('가진 종목이 모두 손절선까지 내려가면 평가액의 7.6%를 잃게 돼요. 한도는 8%예요.')
    // A line without figures is the server's sentence as given.
    const below = check({ code: 'below_stop', status: 'warn', status_before: 'warn', effect: 'worse', value: null, limit: null, detail_ko: '지금 이미 손절선 아래에 있어요.' })
    expect(pretradeReason({ ...p, checks: [cap, below] })).toBe('지금 이미 손절선 아래에 있어요.')
    expect(checkFigure(below)).toBeUndefined()
    expect(checkName(below, base)).toBe(`${below.label_ko} · AAA`)
    // No band in %포인트 on the first screen.
    expect(pretradeReason({ ...p, checks: [check({ code: 'class_drift', subject: 'stock', status: 'over', status_before: 'ok', effect: 'worse', value: 90, limit: 80 })], status_from_buy: 'over' })).not.toMatch(/포인트/)
  })
})

describe('what this buy does, apart from what was there already', () => {
  const pushed = check({ code: 'position_cap', status: 'over', status_before: 'ok', effect: 'worse' })
  const nearer = check({ code: 'crypto_cap', subject: 'crypto', status: 'ok', status_before: 'warn', effect: 'better' })
  const closer = check({ code: 'total_risk', subject: null, status: 'warn', status_before: 'ok', effect: 'worse' })
  const further = check({ code: 'class_drift', subject: 'stock', status: 'over', status_before: 'over', effect: 'worse' })
  const outsideSame = check({ code: 'class_drift', subject: 'crypto', status: 'over', status_before: 'over', effect: 'same', already_outside: true })
  const outsideNearer = check({ code: 'class_drift', subject: 'cash', status: 'warn', status_before: 'over', effect: 'better', already_outside: true })
  const unchecked = check({ code: 'cash', subject: null, status: 'unknown', status_before: 'unknown', effect: 'unknown' })
  const still = check({ code: 'crypto_cap', subject: 'crypto', status: 'ok', effect: 'same' })
  const stillNear = check({ code: 'total_risk', subject: null, status: 'warn', status_before: 'warn', effect: 'same' })

  it('reads each line’s group from the server’s fields', () => {
    const groups = groupChecks([nearer, outsideSame, closer, unchecked, pushed, still, outsideNearer, further, stillNear])
    // Worst first among the lines the buy moves; a line it pushes further out is one of them.
    expect(groups.moved).toEqual([pushed, further, closer, nearer])
    // The server's flag decides "outside already", also for a line the buy brings nearer.
    expect(groups.outside).toEqual([outsideSame, outsideNearer])
    expect(groups.unknown).toEqual([unchecked])
    expect(groups.unchanged).toEqual([still, stillNear])
  })

  it('puts every line in exactly one group, and never an unchecked one among the passes', () => {
    const all = [nearer, outsideSame, closer, unchecked, pushed, still, outsideNearer, further, stillNear]
    const groups = groupChecks(all)
    expect(Object.values(groups).flat()).toHaveLength(all.length)
    expect(new Set(Object.values(groups).flat()).size).toBe(all.length)
    expect(groups.unchanged).not.toContain(unchecked)
    expect(groups.moved).not.toContain(unchecked)
    expect(groupChecks([])).toEqual({ moved: [], retargeted: [], outside: [], unknown: [], unchanged: [] })
  })

  it('says on the fold of unchanged lines when one of them is near its limit', () => {
    expect(pretradeUnchangedNote([still])).toBe('모두 기준 안')
    expect(pretradeUnchangedNote([still, stillNear])).toBe('기준 가까움 1개 포함')
  })

  it('writes a moved line as today → after the buy, from the answer’s own fields', () => {
    expect(checkChange(check({ value: 15, limit: 20 }), base)).toEqual({ value: '5.0% → 15.0%', against: '최대 20%' })
    expect(checkChange(check({ code: 'crypto_cap', subject: 'crypto', value: 10, limit: 30 }), base)).toEqual({ value: '10.0% → 10.0%', against: '최대 30%' })
    expect(checkChange(check({ code: 'class_drift', subject: 'stock', value: 80, limit: 80 }), base)).toEqual({ value: '70.0% → 80.0%', against: '목표 80%' })
    expect(checkChange(check({ code: 'total_risk', subject: null, value: 5.25, limit: 8 }), base)).toEqual({ value: '4.0% → 5.3%', against: '최대 8%' })
    // No "before" to show: the plain figure, never a made-up start.
    expect(checkChange(check({ code: 'cash', subject: null, value: 1_000_000, limit: 2_000_000 }), base)).toEqual({ value: '100만원', against: '현금 200만원' })
    expect(checkChange(check({ code: 'total_risk', subject: null, value: 5, limit: 8 }), { ...base, total_risk_before_pct: null })).toEqual({ value: '5.0%', against: '최대 8%' })
    expect(checkChange(check({ code: 'class_drift', subject: 'cash', value: 12, limit: 10 }), base)).toEqual({ value: '12.0%', against: '목표 10%' })
  })

  it('prints the headline first and each caveat once, leaving out the not-advice line the page says once at its foot', () => {
    const p = { headline_ko: '차이예요.', disclaimer_ko: '투자 조언이 아닙니다.', caveats: ['기준 A', '기준 B', '기준 A', '투자 조언이 아닙니다.', '차이예요.'], line_notes_ko: {} }
    expect(pretradeNotes(p)).toEqual({ visible: [], more: ['차이예요.', '기준 A', '기준 B'] })
    expect(pretradeNotes({ ...p, caveats: ['투자 조언이 아닙니다.'] }).more).toEqual(['차이예요.'])
    expect(pretradeNotes({ headline_ko: '', disclaimer_ko: '', caveats: [], line_notes_ko: {} })).toEqual({ visible: [], more: [] })
  })

  it('prints a caveat about one line beside that line, not again in the small print', () => {
    const cash = '현금 기준일이 30일 넘게 지났어요.'
    const skipped = '손절선을 계산하지 못한 종목(BBB)이 있어 손절선 손실이 실제보다 적을 수 있어요.'
    const p = { headline_ko: '', disclaimer_ko: '', caveats: [cash, '기준 A', skipped], line_notes_ko: { cash: [cash], total_risk: [skipped] } }
    expect(lineNotes(p, 'cash')).toEqual([cash])
    expect(lineNotes(p, 'total_risk')).toEqual([skipped])
    expect(lineNotes(p, 'position_cap')).toEqual([])
    expect(pretradeNotes(p).more).toEqual(['기준 A'])
  })
})

describe('one row per check', () => {
  it('names whose line it is', () => {
    expect(checkName(check({ subject: 'BBB-USD' }), base)).toBe('한 종목 최대 비중 · BBB')
    expect(checkName(check({ code: 'class_drift', subject: 'crypto', label_ko: '자산군 목표 비중' }), base)).toBe('자산군 목표 비중 · 코인')
    expect(checkName(check({ code: 'class_drift', subject: 'cash', label_ko: '자산군 목표 비중' }), base)).toBe('자산군 목표 비중')
    expect(checkName(check({ code: 'total_risk', subject: null, label_ko: '손절선 손실 한도' }), base)).toBe('손절선 손실 한도')
  })

  it('keys class rows apart: the code alone repeats', () => {
    const keys = ['stock', 'crypto', 'cash'].map((subject) => checkKey({ code: 'class_drift', subject }))
    expect(new Set(keys).size).toBe(3)
    expect(checkKey({ code: 'cash', subject: null })).toBe('cash:')
  })

  it('writes the number beside what it is measured against, in the unit of the line', () => {
    expect(checkFigure(check({ value: 23.44, limit: 20 }))).toEqual({ value: '23.4%', against: '최대 20%' })
    expect(checkFigure(check({ code: 'class_drift', value: 73, limit: 62.5 }))).toEqual({ value: '73.0%', against: '목표 62.5%' })
    expect(checkFigure(check({ code: 'cash', value: 1_000_000, limit: 3_000_000 }))).toEqual({ value: '100만원', against: '현금 300만원' })
  })

  it('writes a missing figure as a dash or "없음", never as 0', () => {
    expect(checkFigure(check({ code: 'cash', status: 'unknown', value: 1_000_000, limit: null }))).toEqual({
      value: '100만원',
      against: '현금 기록 없음',
    })
    expect(checkFigure(check({ code: 'total_risk', status: 'unknown', value: null, limit: 8 }))).toEqual({ value: '—', against: '최대 8%' })
    expect(checkFigure(check({ code: 'class_drift', value: null, limit: null }))).toEqual({ value: '—', against: '목표 없음' })
  })
})

describe('named figures', () => {
  it('gives every figure a name, in a fixed order, and repeats none of the check rows', () => {
    // The room is on the first screen (`pretradeRoomLine`), so it is not repeated here.
    expect(pretradeFigures(base).map((f) => [f.key, f.label])).toEqual([
      ['buy_risk', '손절선까지 내려가면 잃는 금액'],
      ['qty', '이 금액으로 사는 수량'],
      ['new', '처음 사는 종목인가요'],
    ])
  })

  it('says on the first screen how much more fits under the cap, from the server figure as it is', () => {
    // Named "사기 전": the cap line's "산 뒤 최대까지 N원 남음" is the room after the buy.
    expect(pretradeRoomLine(base)).toBe('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 1,500,000원')
    // At or above the cap there is no room: one meaning, never a second "how much over" number.
    expect(pretradeRoomLine({ room_krw: 0 })).toBe('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 없음')
    expect(pretradeRoomLine({ room_krw: -1_200_000 })).toBe('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 없음')
    // No cap, no line.
    expect(pretradeRoomLine({ room_krw: null })).toBeUndefined()
  })

  it('says which standard the reasons used while none was chosen', () => {
    // In pieces, so the page draws "기본 기준" as a term.
    const parts = pretradeDefaultNoteParts(DEFAULT)!
    expect(parts.before + parts.term + parts.after).toBe('아직 기준을 고르지 않아 기본 기준(보통)과 견줬어요.')
    expect(pretradeDefaultNoteParts(MINE)).toBeUndefined()
    expect(pretradeDefaultNoteParts({ saved: null, defaultLabel: '보통' })).toBeUndefined()
  })

  it('shows what this buy loses at its stop line, naming whose stop line it is', () => {
    // A held symbol: the server moved its stop line with the average cost after the buy.
    expect(figure(base, 'buy_risk')).toMatchObject({ value: '125,000원', note: '산 뒤 평균단가로 다시 잡은 내 손절선으로 계산' })
    // The default's owner never doubles "기준" (ISSUE-085).
    expect(figure(base, 'buy_risk', DEFAULT).note).toBe('산 뒤 평균단가로 다시 잡은 기본 기준의 손절선으로 계산')
    expect(figure(base, 'buy_risk', DEFAULT).note).not.toMatch(/손절선 기준/)
    // A first buy: the buy × my stop line.
    const fresh = { ...base, is_new_symbol: true, buy_risk_basis: 'new_lot' as const, stop_price_before: null, stop_price_after: null }
    expect(figure(fresh, 'buy_risk')).toMatchObject({ value: '125,000원', note: '이 매수분 × 내 손절선 −12.5%' })
    expect(figure(fresh, 'buy_risk', DEFAULT).note).toBe('이 매수분 × 기본 기준의 손절선 −12.5%')
  })

  it('leaves the stop-line loss out when there is no figure, and says "already under it" with the server sentence', () => {
    const none = { ...base, buy_risk_krw: null, buy_risk_basis: 'no_stop_basis' as const, total_risk_after_pct: null }
    expect(pretradeFigures(none).map((f) => f.key)).toEqual(['qty', 'new'])
    const line = check({ code: 'total_risk', subject: null, detail_ko: '모든 손절선에 닿으면 가진 종목 평가액의 2.0% · 한도 8% (지금 2.0%)' })
    const belowLine = check({ code: 'below_stop', status: 'over', status_before: 'over', effect: 'worse', value: null, limit: null, detail_ko: '이미 손절선 아래예요(현재가 108,000원 · 손절선 118,125원, 최근 고점 기준).' })
    const below = { ...base, buy_risk_krw: null, below_stop_before: true, checks: [line, belowLine] }
    // The "already under the stop line" sentence is on the first screen: the figure does not say it
    // again (ISSUE-097 e).
    expect(figure(below, 'buy_risk')).toEqual({
      key: 'buy_risk',
      label: '손절선까지 내려가면 잃는 금액',
      value: '지금 이미 손절선 아래',
      note: undefined,
    })
    const listed = { ...below, checks: [{ ...line, status: 'warn' as const }, belowLine] }
    expect(figure(listed, 'buy_risk')?.note).toBeUndefined()
    // That line is on the first screen whatever its status.
    expect(pretradeBuyLines({ ...listed, status_from_buy: 'ok' })).toEqual([belowLine])
    // Without that line (an older server), the stop-line row's own sentence.
    expect(figure({ ...below, checks: [line] }, 'buy_risk')?.note).toBe(line.detail_ko)
    expect(pretradeFigures(listed).map((f) => f.note ?? '').join(' ')).not.toMatch(/줄에 적었어요|위 '/)
    // Never a bare "0원" that would read as "no risk".
    expect(pretradeFigures(below).map((f) => f.value)).not.toContain('0원')
    expect(figure(base, 'new')).toMatchObject({ value: '아니요, 보유 중이에요', note: '사면 보유 2종목' })
  })

  it('builds no figure from what is left after the buy: that is the server sentence on the row', () => {
    for (const after of [-340_000, 0, 500_000]) {
      const texts = pretradeFigures({ ...base, room_after_krw: after }).flatMap((f) => [f.label, f.value, f.note ?? ''])
      expect(texts.join(' '), String(after)).not.toMatch(/340,000|상한보다|많음/)
      const p: Pretrade = { ...base, room_after_krw: after }
      expect(pretradeRoomLine(p)).toBe('지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 1,500,000원')
    }
  })

  it('counts shares in 주 and coins in 개, with the price it used', () => {
    expect(figure(base, 'qty')).toMatchObject({ value: '약 7.41주', note: '현재가 $100.00 (135,000원) · 수수료 미포함' })
    const coin = { ...base, symbol: 'BBB-USD', asset_class: 'crypto', currency: 'KRW', price: 90_000_000, price_krw: 90_000_000, approx_qty: 0.0111111111 }
    expect(figure(coin, 'qty')).toMatchObject({ value: '약 0.011111개', note: '현재가 90,000,000원 · 수수료 미포함' })
    expect(figure({ ...base, is_new_symbol: true, holdings_after: 3 }, 'new').value).toBe('네, 처음이에요')
  })
})

describe('which holding makes the swing', () => {
  it('puts weight and share side by side, a negative share with a real minus', () => {
    // "지금 비중": the one name of a weight that feeds a calculation (ISSUE-104).
    expect(sharePhrase(share('AAA', 10, 25))).toBe('지금 비중 10.0% · 흔들림 몫 25.0%')
    expect(sharePhrase(share('AAA', 40, -8.04))).toBe('지금 비중 40.0% · 흔들림 몫 −8.0%')
    expect(swingWindowPhrase('1y', { rows: 250 })).toBe('지난 1년 (250일) 기준')
    expect(swingWindowPhrase('3y', { rows: 740 })).toBe('지난 3년 (740일) 기준')
    expect(swingRestLabel(3)).toBe('나머지 3종목 보기')
  })

  it('names the holding whose share is furthest above its weight, only when it stands out', () => {
    expect(mismatchPhrase([share('BBB-USD', 40, 45), share('CCC', 50, 30), share('AAA', 10, 25)])).toBe(
      'AAA는 지금 비중은 10%인데 흔들림의 25%를 만들어요.',
    )
    expect(mismatchPhrase([share('AAA', 50, 54.9), share('CCC', 50, 45.1)])).toBe('종목마다 흔들림 몫이 지금 비중과 비슷해요.')
    expect(mismatchPhrase([share('BBB-USD', 100, 100)])).toBe('BBB 하나뿐이라 흔들림이 모두 이 종목에서 나와요.')
    expect(mismatchPhrase([])).toBeUndefined()
  })

  it('says first that holdings offset each other when a share is past 100%, instead of a bare "270%"', () => {
    const pair = [share('BBB-USD', 50, 270), share('AAA', 50, -170)]
    expect(mismatchPhrase(pair)).toBe(SWING_OFFSET_KO)
    expect(SWING_OFFSET_KO).toContain('모두 더하면 100%예요')
    // The numbers themselves are the true values, minus sign included.
    expect(sharePhrase(pair[0])).toBe('지금 비중 50.0% · 흔들림 몫 270.0%')
    expect(sharePhrase(pair[1])).toBe('지금 비중 50.0% · 흔들림 몫 −170.0%')
  })

  it('cuts the drawn bar to its track: nothing below zero, never wider than 100%', () => {
    const pair = [share('BBB-USD', 50, 270), share('AAA', 50, -170)]
    expect(swingScale(pair)).toBe(100)
    expect(swingBarWidth(270, 100)).toBe(100)
    expect(swingBarWidth(-170, 100)).toBe(0)
    expect(swingBarWidth(50, 100)).toBe(50)
    // Ordinary shares keep the scale of the largest share or weight, so rows still compare by eye.
    expect(swingScale([share('AAA', 10, 25), share('CCC', 50, 30)])).toBe(50)
    expect(swingBarWidth(45, 50)).toBe(90)
    expect(swingScale([])).toBe(1)
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY]) expect(swingBarWidth(bad, 100)).toBe(0)
    expect(swingBarWidth(10, 0)).toBe(0)
  })

  it('lists what was left out and why, and gives the server reason when nothing was computed', () => {
    expect(excludedPhrase([])).toBeUndefined()
    expect(excludedPhrase([{ symbol: 'BBB-USD', bars: 35 }, { symbol: 'CCC', bars: 0 }])).toBe(
      '이력이 짧아 몫을 계산하지 않은 종목: BBB (이력 35일), CCC (이력 0일). 남은 종목이 가진 종목 전체를 대신한 것으로 계산했어요.',
    )
    expect(swingReason({ usable: true, reason: null })).toBeUndefined()
    expect(swingReason({ usable: false, reason: '겹치는 날이 부족합니다' })).toBe('계산하지 못했어요: 겹치는 날이 부족합니다')
    expect(swingReason({ usable: false, reason: null })).toBe('계산하지 못했어요: 자료 부족')
    expect(swingReason(undefined)).toBe('과거 변동 자료가 없어요.')
  })
})

describe('what-if weights', () => {
  it('reads a typed weight: a blank is 0, anything else must be a plain non-negative number', () => {
    expect(parseWeight('')).toBe(0)
    expect(parseWeight(' 12.5 ')).toBe(12.5)
    expect(parseWeight('0')).toBe(0)
    for (const bad of ['-1', '1e2', 'abc', '1,5', '.5', '5.']) expect(parseWeight(bad), bad).toBeNull()
  })

  it('keeps a running total and says where the rest goes', () => {
    expect(whatIfSum({ AAA: '40', 'BBB-USD': '12.5', CCC: '' })).toBe(52.5)
    expect(whatIfSum({ AAA: '40', CCC: 'x' })).toBeNull()
    expect(whatIfSumPhrase(52.5)).toEqual({ text: '합계 52.5% · 나머지 47.5%는 현금으로 계산', ok: true })
    expect(whatIfSumPhrase(100)).toEqual({ text: '합계 100% · 나머지 0%는 현금으로 계산', ok: true })
    // Float noise in a sum of typed decimals is not "over 100".
    expect(whatIfSumPhrase(33.3 + 33.3 + 33.4).ok).toBe(true)
    expect(whatIfSumPhrase(110)).toEqual({ text: '합계 110% · 100%를 넘을 수 없어요', ok: false })
    expect(whatIfSumPhrase(0)).toEqual({ text: '합계 0% · 비중이 0보다 큰 종목이 하나는 있어야 해요', ok: false })
    expect(whatIfSumPhrase(null)).toEqual({ text: '비중은 0 이상의 숫자로 적어 주세요', ok: false })
  })

  it('starts from today’s weights in two decimals that add up to today’s total, never over 100', () => {
    const form = weightsToForm([
      { symbol: 'AAA', weight_pct: 33.336 },
      { symbol: 'BBB-USD', weight_pct: 33.336 },
      { symbol: 'CCC', weight_pct: 33.328 },
    ])
    // Each weight is cut to two decimals; the 0.02 lost by cutting goes to the largest one.
    expect(form).toEqual({ AAA: '33.35', 'BBB-USD': '33.33', CCC: '33.32' })
    expect(whatIfSumPhrase(whatIfSum(form))).toEqual({ text: '합계 100% · 나머지 0%는 현금으로 계산', ok: true })
    expect(weightsToForm([{ symbol: 'AAA', weight_pct: 70 }, { symbol: 'CCC', weight_pct: 0.29 }])).toEqual({ AAA: '70', CCC: '0.29' })
    // Twenty weights that would each round up still stay at 100.
    const twenty = weightsToForm(Array.from({ length: 20 }, (_, i) => ({ symbol: `S${i}`, weight_pct: 5.0001 })))
    expect(whatIfSumPhrase(whatIfSum(twenty)).ok).toBe(true)
    // A book that keeps cash keeps it: the form adds up to the invested part, not to 100.
    const withCash = weightsToForm([{ symbol: 'AAA', weight_pct: 40.126 }, { symbol: 'CCC', weight_pct: 39.877 }])
    expect(whatIfSum(withCash)).toBeCloseTo(80, 6)
    expect(weightsToForm([])).toEqual({})
  })

  it('builds the request in the order of the holdings, or throws the reason', () => {
    expect(whatIfInput(['AAA', 'BBB-USD'], { 'BBB-USD': '30', AAA: '40' })).toEqual({ symbols: ['AAA', 'BBB-USD'], weights: [40, 30] })
    expect(whatIfInput(['AAA', 'BBB-USD'], { AAA: '40' })).toEqual({ symbols: ['AAA', 'BBB-USD'], weights: [40, 0] })
    expect(() => whatIfInput(['AAA', 'BBB-USD'], { AAA: '80', 'BBB-USD': '30' })).toThrow('100%를 넘을 수 없어요')
    expect(() => whatIfInput(['AAA'], { AAA: 'x' })).toThrow('비중은 0 이상의 숫자로 적어 주세요')
    expect(() => whatIfInput(['AAA'], { AAA: '0' })).toThrow('하나는 있어야 해요')
  })

  it('knows when the typed weights are no longer the ones on screen', () => {
    const symbols = ['AAA', 'BBB-USD']
    const computed = { symbols, weights: [40, 30] }
    expect(whatIfDirty(symbols, { AAA: '40', 'BBB-USD': '30' }, undefined)).toBe(false)
    expect(whatIfDirty(symbols, { AAA: '40', 'BBB-USD': '30' }, computed)).toBe(false)
    expect(whatIfDirty(symbols, { AAA: '40.0', 'BBB-USD': '30' }, computed)).toBe(false)
    expect(whatIfDirty(symbols, { AAA: '41', 'BBB-USD': '30' }, computed)).toBe(true)
    expect(whatIfDirty(symbols, { AAA: 'x', 'BBB-USD': '30' }, computed)).toBe(true)
    expect(whatIfDirty(['AAA'], { AAA: '40' }, computed)).toBe(true)
  })

  it('writes the swing as ± won with the yearly percent, and the fall with a minus and its dates', () => {
    expect(whatIfSwing(side())).toEqual({ value: '±1,234만원', sub: '연 ±24.5%' })
    const fall = whatIfDrawdown(side())
    expect(fall.value).toBe('−18.2%')
    expect(fall.sub).toMatch(/ → /)
    expect(whatIfDrawdown(side({ peak_at_window_start: true, drawdown_peak: null })).sub).toMatch(/^기간 시작부터 .+까지$/)
    expect(whatIfDrawdown(side({ drawdown_peak: null, drawdown_trough: null, max_drawdown_pct: 0 }))).toEqual({ value: '−0.0%', sub: undefined })
  })

  it('gives a dash and the reason for a side that could not be computed', () => {
    const none = side({ usable: false, reason: '겹치는 날이 부족합니다', annual_vol_pct: 0, swing_1sigma_krw: 0, max_drawdown_pct: 0 })
    expect(whatIfReason(side())).toBeUndefined()
    expect(whatIfSwing(none)).toEqual({ value: '—', sub: '계산하지 못했어요: 겹치는 날이 부족합니다' })
    expect(whatIfDrawdown(none)).toEqual({ value: '—', sub: '계산하지 못했어요: 겹치는 날이 부족합니다' })
    expect(whatIfReason(side({ usable: false, reason: null }))).toBe('계산하지 못했어요: 자료 부족')
  })

  it('says what each side was computed with, and keeps the fixed sentence word for word', () => {
    expect(whatIfMixPhrase({ invested_pct: 70, cash_pct: 30, current_invested_pct: 87.654, current_cash_pct: 12.346 })).toBe(
      '지금은 투자 87.65% · 현금 12.35%, 바꾼 비중은 투자 70% · 현금 30%로 계산했어요.',
    )
    expect(whatIfWindowTitle('3y')).toBe('지난 3년')
    expect(WHAT_IF_FIXED_KO).toBe(
      '과거 구간을 그 비중으로 다시 지나 본 값이에요. 수익이 아니라 흔들림만 비교합니다. 어떤 비중이 좋은지는 말하지 않아요.',
    )
  })
})

describe('wording rules', () => {
  // Every string this module exports, plus every sentence its functions can build.
  const constants = Object.values(phrases).flatMap((v): string[] => {
    if (typeof v === 'string') return [v]
    if (Array.isArray(v)) return v.flatMap((x) => (typeof x === 'string' ? [x] : Object.values(x as object).map(String)))
    if (v && typeof v === 'object') return Object.values(v).map(String)
    return []
  })
  const noCash = { ...base, cash_before_krw: null, cash_after_krw: null, total_risk_before_pct: null, total_risk_after_pct: null }
  const built = [
    ...STATUSES.map(pretradeBuyVerdict),
    pretradeMoreSummary(groupChecks(base.checks), 1),
    pretradeMovedListTitle(3),
    pretradeMovedListTitle(3, true),
    ...['position_cap', 'crypto_cap', 'class_drift', 'total_risk', 'below_stop', 'cash'].map(
      (code) =>
        pretradeReason({
          ...base,
          status_from_buy: 'over',
          checks: [check({ code, subject: code === 'class_drift' ? 'stock' : 'AAA', status: 'over', status_before: 'ok', effect: 'worse', value: 25, limit: 20 })],
        }) ?? '',
    ),
    pretradeOutsideTitle(2),
    pretradeUnknownTitle(1),
    pretradeUnchangedTitle(3),
    pretradeUnchangedNote([]),
    pretradeUnchangedNote(STATUSES.map((status) => check({ status }))),
    ...[base, noCash, { ...base, room_krw: -1, room_after_krw: -2, cash_shortfall_krw: 5, is_new_symbol: true }, { ...base, room_krw: null }].flatMap((p) =>
      [MINE, DEFAULT].flatMap((std) => pretradeFigures(p, std).flatMap((f) => [f.label, f.value, f.note ?? ''])),
    ),
    pretradeRoomLine(base) ?? '',
    pretradeRoomLine({ room_krw: 0 }) ?? '',
    ...Object.values(pretradeDefaultNoteParts(DEFAULT) ?? {}),
    ...['position_cap', 'crypto_cap', 'class_drift', 'total_risk', 'below_stop', 'cash'].flatMap((code) => {
      const f = checkFigure(check({ code, value: null, limit: null }))
      const g = checkFigure(check({ code }))
      return [f?.value ?? '', f?.against ?? '', g?.value ?? '', g?.against ?? '', checkName(check({ code, subject: 'stock' }), base)]
    }),
    sharePhrase(share('AAA', 10, -5)),
    mismatchPhrase([share('AAA', 10, 60), share('CCC', 90, 40)]) ?? '',
    mismatchPhrase([share('AAA', 50, 50), share('CCC', 50, 50)]) ?? '',
    mismatchPhrase([share('AAA', 100, 100)]) ?? '',
    excludedPhrase([{ symbol: 'AAA', bars: 3 }]) ?? '',
    swingReason(undefined) ?? '',
    swingReason({ usable: false, reason: null }) ?? '',
    swingWindowPhrase('1y', { rows: 250 }),
    swingRestLabel(2),
    ...[null, 0, 50, 120].map((s) => whatIfSumPhrase(s).text),
    whatIfSwing(side()).sub ?? '',
    whatIfDrawdown(side()).sub ?? '',
    whatIfDrawdown(side({ peak_at_window_start: true })).sub ?? '',
    whatIfReason(side({ usable: false })) ?? '',
    whatIfMixPhrase({ invested_pct: 70, cash_pct: 30, current_invested_pct: 100, current_cash_pct: 0 }),
    whatIfWindowTitle('1y'),
  ]

  it('found the module’s sentences', () => {
    expect(constants.length).toBeGreaterThan(30)
    expect(constants).toContain('사기 전 확인')
    expect(constants).toContain('더 사기 전에 확인')
    expect(constants).toContain('다른 종목과 반대로 움직여 전체 흔들림을 줄였어요')
    expect(constants).toContain('이 매수로 달라지는 것')
    expect(constants).toContain('계산 기준')
    expect(constants).toContain('자세히 보기')
  })

  it('says "최대 비중", never "상한은", where the note names other symbols', () => {
    expect(phrases.PRETRADE_OUTSIDE_NOTE_KO).toContain('다른 종목의 최대 비중은 여기서 보지 않아요')
    for (const s of [...constants, ...built]) expect(s, s).not.toMatch(/상한은/)
  })

  it('never uses 추천 · 사세요 · 파세요 · 오를 · 예상 수익', () => {
    for (const s of [...constants, ...built]) expect(s, s).not.toMatch(BANNED)
  })

  it('never promises, grades a choice or tells the user what to do', () => {
    const more = /반드시|확실히|무조건|틀림없이|저평가|고평가|하세요$|마세요|유리|불리|더 좋|더 나은|안전합니다/
    for (const s of [...constants, ...built]) expect(s, s).not.toMatch(more)
  })

  it('never puts a gain/loss arrow in a sentence', () => {
    for (const s of [...constants, ...built]) expect(s, s).not.toMatch(/[▲▼]/)
  })

  it('uses plain words on this beginner screen: no setting names, trading-bar or window jargon', () => {
    for (const s of [...constants, ...built]) expect(s, s).not.toMatch(/AM_|봉|%p|창 시작|실질 종목 수/)
  })

  it('says "사면 / 산 뒤", never "사고 나면 / 사고 난 뒤" (which also reads as "after an accident")', () => {
    const after = [
      pretradeReason({ ...base, status_from_buy: 'ok' }, MINE) ?? '',
      ...pretradeFigures(base, MINE).flatMap((f) => [f.value, f.note ?? '']),
      ...pretradeFigures({ ...base, buy_risk_basis: 'rule_check', buy_risk_krw: 100_000 }, MINE).map((f) => f.note ?? ''),
    ]
    expect(after.join(' ')).toMatch(/사면|산 뒤/)
    for (const s of [...constants, ...built, ...after]) expect(s, s).not.toMatch(/사고 나|사고 난/)
  })

  it('says on the page itself that it is arithmetic, stores nothing and is not advice', () => {
    // The drawn intro, with its words as terms; the not-advice line is said once, at the foot of
    // the page.
    const drawn = phrases.PRETRADE_WHAT_SEGMENTS.map((s) => (typeof s === 'string' ? s : '')).join('')
    expect(drawn).toBe('넣을 금액이 기준(··) 안에 있는지 계산해요.')
    expect(drawn).not.toContain('투자 조언')
    expect(phrases.PRETRADE_FOOTER_KO).toContain('투자 조언이 아닙니다')
    // A link to look at the standard, not one that invites loosening it.
    expect(phrases.PRETRADE_POLICY_LINK_KO).toBe('내 기준 보기')
    expect(phrases.PRETRADE_NOTHING_SAVED_KO).toContain('주문하지 않아요')
    expect(phrases.PAST_ONLY_KO).toContain('과거는 미래를 보장하지 않습니다')
  })
})

describe('the typed amount read out (ISSUE-096)', () => {
  it('says the amount exactly in 억·만, with no decimals', () => {
    expect(phrases.amountReadKo(99_000_000_000)).toBe('990억원')
    expect(phrases.amountReadKo(100_000_000_000)).toBe('1,000억원')
    expect(phrases.amountReadKo(123_456_789)).toBe('1억 2,345만 6,789원')
    expect(phrases.amountReadKo(1_500_000)).toBe('150만원')
    expect(phrases.amountReadKo(50_000)).toBe('5만원')
    expect(phrases.amountReadKo(8_500)).toBe('8,500원')
    expect(phrases.amountReadKo(210_000_000)).not.toContain('.')
  })
})

describe('the first screen of the result (ISSUE-097)', () => {
  const pushed = (code: string, subject: string | null) =>
    check({ code, subject, status: 'over', status_before: 'ok', effect: 'worse', already_outside: false })

  it('shows every line the buy pushes past the standard, and counts them in the sentence above', () => {
    const lines = [pushed('position_cap', 'AAA'), pushed('crypto_cap', 'crypto'), check({ code: 'cash', subject: null, status: 'ok', status_before: 'ok', effect: 'same' })]
    const p = { ...base, status_from_buy: 'over' as const, checks: lines }
    expect(pretradeBuyLines(p)).toEqual(lines.slice(0, 2))
    expect(pretradeBuyVerdict('over', 2)).toBe('이 매수로 기준을 벗어나거나 기준에서 더 멀어지는 항목이 2개 있어요.')
    expect(pretradeBuyVerdict('warn', 1)).toBe('이 매수로 한도에 가까워지는 항목이 1개 있어요.')
    // Nothing made worse: no line, the sentence says where the symbol ends up instead.
    expect(pretradeBuyLines({ ...p, status_from_buy: 'ok' })).toEqual([])
  })

  it('says why there is no room instead of an amount when the server withholds it', () => {
    const why = '이미 손절선 아래라 더 넣을 수 있는 돈을 계산하지 않아요'
    expect(pretradeRoomLine({ room_krw: null, room_withheld: 'below_stop', room_withheld_ko: why })).toBe(why)
    expect(pretradeRoomLine({ room_krw: 500_000, room_withheld: 'below_stop', room_withheld_ko: why })).toBe(why)
    expect(pretradeRoomLine({ room_krw: 500_000, room_withheld: null, room_withheld_ko: null })).toBe(
      '지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 500,000원',
    )
  })

  it('says after the room which limit it runs into first, in the server’s words (ISSUE-112)', () => {
    expect(pretradeRoomLine({ room_krw: 500_000, room_limit_ko: '코인 전체 최대 비중에 먼저 닿는 금액이에요' })).toBe(
      '지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 500,000원 · 코인 전체 최대 비중에 먼저 닿는 금액이에요',
    )
    expect(pretradeRoomLine({ room_krw: 0, room_limit_ko: '이미 한 종목 최대 비중에 닿아 있어요' })).toBe(
      '지금(사기 전) 비중 기준으로 더 넣을 수 있는 돈: 없음 · 이미 한 종목 최대 비중에 닿아 있어요',
    )
  })

  it('says the stop-line total leaves out holdings already under their stop lines (ISSUE-114)', () => {
    const risk = check({ code: 'total_risk', subject: null, status: 'over', status_before: 'over', effect: 'worse', value: 9, limit: 8 })
    const p = { ...base, cash_before_krw: null, status_from_buy: 'over' as const, checks: [risk], total_risk_left_out: 2 }
    expect(pretradeReason(p, MINE)).toBe('손절선 아래 2종목은 빼고, 나머지가 모두 손절선까지 내려가면 평가액의 9.0%를 잃게 돼요. 내가 정한 한도는 8%예요.')
  })

  it('keeps a class line only the re-shared targets put outside off the first screen, in its own group (ISSUE-113)', () => {
    const cap = pushed('position_cap', 'AAA')
    const nearer = check({ code: 'class_drift', subject: 'stock', status: 'over', status_before: 'ok', effect: 'better', value: 99, limit: 80 })
    const same = { ...nearer, subject: 'crypto', effect: 'same' as const }
    const p = { ...base, status_from_buy: 'over' as const, checks: [nearer, cap, same] }
    expect(pretradeBuyLines(p)).toEqual([cap])
    const groups = groupChecks(p.checks)
    expect(groups.retargeted).toEqual([nearer, same])
    expect(groups.moved).toEqual([cap])
    expect(pretradeMoreSummary(foldGroups(groups, [cap]), 1)).toBe('자세히 보기 · 목표가 다시 맞춰지는 것 2개')
    // Direction unknown but a status the buy raised still counts, as on the server.
    const raised = check({ code: 'crypto_cap', subject: 'crypto', status: 'over', status_before: 'ok', effect: 'unknown' })
    expect(pretradeBuyLines({ ...p, checks: [raised] })).toEqual([raised])
  })

  it('shows why there is no room when cash is already under its target, as sent (ISSUE-130)', () => {
    const why = '현금이 이미 목표보다 적어 더 넣을 수 있는 돈을 계산하지 않아요'
    expect(pretradeRoomLine({ room_krw: null, room_withheld: 'cash_under', room_withheld_ko: why })).toBe(why)
  })

  it('puts a line whose effect is not known under "확인하지 못한 것", never under "이미 기준 밖이던 것" (ISSUE-128)', () => {
    // The server's shape: over before and after, the effect unknown, so not `already_outside`.
    const unclear = check({ code: 'total_risk', subject: null, status: 'over', status_before: 'over', effect: 'unknown', already_outside: false })
    const outside = check({ code: 'class_drift', subject: 'stock', status: 'over', status_before: 'over', effect: 'better', already_outside: true })
    const groups = groupChecks([unclear, outside])
    expect(groups.unknown).toEqual([unclear])
    expect(groups.outside).toEqual([outside])
    expect(pretradeBuyLines({ ...base, checks: [unclear, outside] })).toEqual([])
    expect(pretradeMoreSummary(groups, 0)).toBe('자세히 보기 · 기준 넘는 것 1개 · 확인하지 못한 것 1개')
  })

  it('names what each share is a share of once cash is written down (ISSUE-125)', () => {
    const noCash = { ...base, cash_before_krw: null }
    const cap = check({ value: 12, limit: 20 })
    const coins = check({ code: 'crypto_cap', subject: 'crypto', value: 33, limit: 30 })
    const stocks = check({ code: 'class_drift', subject: 'stock', value: 90, limit: 80 })
    const risk = check({ code: 'total_risk', subject: null, value: 7.6, limit: 8 })
    const say = (item: PretradeItem, p: Pretrade) => pretradeItemSentence(item, p, MINE).split('. ')[0]
    expect([cap, coins, stocks, risk].map((i) => say(i, noCash))).toEqual([
      '사면 AAA 비중이 전체의 12.0%가 돼요',
      '사면 코인 전체가 전체의 33.0%가 돼요',
      '사면 주식이 전체의 90.0%가 돼요',
      '가진 종목이 모두 손절선까지 내려가면 평가액의 7.6%를 잃게 돼요',
    ])
    // No cash target (the cash row has no share): the class weights are of the holdings alone.
    const cashRow = { asset_class: 'cash', label_ko: '현금', before_pct: null, after_pct: null, target_pct: null, drift_pt: null, within_band: null }
    const kept = { ...base, classes: [...base.classes, cashRow] }
    expect([cap, coins, stocks, risk].map((i) => say(i, kept))).toEqual([
      '사면 AAA 비중이 현금까지 넣은 전체의 12.0%가 돼요',
      '사면 코인 전체가 현금까지 넣은 전체의 33.0%가 돼요',
      '사면 가진 종목 안에서 주식이 90.0%가 돼요',
      '가진 종목이 모두 손절선까지 내려가면 현금을 뺀 가진 종목의 7.6%를 잃게 돼요',
    ])
    const compared = { ...base, classes: [...base.classes, { ...cashRow, before_pct: 20, after_pct: 10, target_pct: 10 }] }
    expect(say(stocks, compared)).toBe('사면 주식이 현금까지 넣은 전체의 90.0%가 돼요')
  })
})
