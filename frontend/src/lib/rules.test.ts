import { describe, expect, it } from 'vitest'

import type { RuleSettings } from '../api/client'
import {
  addPricePhrase,
  ALREADY_BELOW_STOP_KO,
  alreadyBelowStop,
  OFF_HIGH_IN_PROFIT_KO,
  offHighInProfit,
  stopInUse,
  weightRoomPhrase,
  blockedPhrase,
  defaultsToForm,
  distancePhrase,
  formatInCurrency,
  formToPayload,
  probPhrase,
  reviewGroupPhrase,
  reviewGroups,
  ruleChip,
  ruleChipKind,
  ruleChipTitle,
  rulesAttention,
  rulesFootnote,
  rulesRowCaption,
  settingsToForm,
  STOP_DISTANCE_NOTE_KO,
  STOP_LINE_CODE,
  stopDistancePhrase,
} from './rules'
import { type StandardState, UNKNOWN_STANDARD } from './standard'

// `GET /api/coach/presets`' `saved`: a chosen standard, the default one, and not known yet.
const MINE: StandardState = { saved: true, defaultLabel: '보통' }
const DEFAULT: StandardState = { saved: false, defaultLabel: '보통' }

const settings: RuleSettings = {
  global: {
    cut_loss_pct: 15,
    trailing_lookback_days: 60,
    trailing_drop_pct: 20,
    below_ma_days: 5,
    ma_long: 60,
    ma_short: 20,
    add_step_pct: 5,
    add_max_steps: 2,
    add_requires_above_ma_short: true,
    target_weight_gap_pt: 5,
    max_risk_pct: 2,
  },
  crypto: { cut_loss_pct: 25, trailing_drop_pct: null, add_step_pct: 8 },
  targets: { OLD: { target_weight_pct: 10, cut_loss_pct: null, trailing_drop_pct: null, add_step_pct: null, add_max_steps: 1 } },
  defaults: {
    global: {
      cut_loss_pct: 15,
      trailing_lookback_days: 60,
      trailing_drop_pct: 20,
      below_ma_days: 5,
      ma_long: 60,
      ma_short: 20,
      add_step_pct: 5,
      add_max_steps: 2,
      add_requires_above_ma_short: true,
      target_weight_gap_pt: 5,
      max_risk_pct: 2,
    },
    crypto: { cut_loss_pct: 25, trailing_drop_pct: 30, add_step_pct: 8 },
  },
  warnings: [],
  updated_at: null,
  live_trading: false,
}

// Checks shaped as the backend sends them (strategy/rules.py): every sell review has the same
// `chip_ko`, and `label_ko` plus the trigger codes say which kind it is. Synthetic symbols only.
const trigger = (code: string) => ({ code })
const SELL = '팔지 다시 볼 때'
const stopCheck = { status: 'cut', chip_ko: SELL, label_ko: '손절선 아래', triggers: [trigger('cut_loss'), trigger('below_ma')] }
const trendCheck = { status: 'cut', chip_ko: SELL, label_ko: '60일 평균 아래', triggers: [trigger('below_ma')] }
const profitCheck = { status: 'cut', chip_ko: SELL, label_ko: '고점에서 내려옴', triggers: [trigger('trailing_stop')] }
const addCheck = { status: 'add', chip_ko: '더 살지 볼 때', label_ko: '더 살지 볼 때', triggers: [trigger('add_step')] }
const holdCheck = { status: 'hold', chip_ko: '그대로 두기', label_ko: '그대로 두기', triggers: [trigger('insufficient_history')] }

describe('chip wording', () => {
  it('tells a holding past the stop line from one flagged only by the trend conditions', () => {
    expect(ruleChip(stopCheck)).toEqual({ kind: 'stop', label: '손절선 아래', className: 'bg-warn-soft text-warn' })
    expect(ruleChip(trendCheck)).toEqual({ kind: 'trend', label: '60일 평균 아래', className: 'bg-fill text-ink-2' })
    // Off the recent high the backend words the trend review by that fact, and the chip keeps its words.
    expect(ruleChip(profitCheck)).toEqual({ kind: 'trend', label: '고점에서 내려옴', className: 'bg-fill text-ink-2' })
    // The one-size sell words never reach a chip while the label is there.
    for (const c of [stopCheck, trendCheck, profitCheck]) expect(ruleChip(c).label).not.toBe(SELL)
    expect(ruleChip(addCheck)).toEqual({ kind: 'add', label: '더 살지 볼 때', className: 'bg-accent/10 text-accent' })
    expect(ruleChip(holdCheck)).toEqual({ kind: 'hold', label: '그대로 두기', className: 'bg-fill text-ink-2' })
  })

  it('decides by the trigger codes the backend sent, not by the label and not by any price', () => {
    expect(STOP_LINE_CODE).toBe('cut_loss')
    expect(ruleChipKind({ status: 'cut', triggers: [trigger('trailing_stop'), trigger('cut_loss')] })).toBe('stop')
    expect(ruleChipKind({ status: 'cut', triggers: [trigger('trailing_stop'), trigger('below_ma')] })).toBe('trend')
    // A stop-line trigger on a check that is not a sell review does not make it one.
    expect(ruleChipKind({ status: 'hold', triggers: [trigger('cut_loss')] })).toBe('hold')
    expect(ruleChipKind({ status: 'whatever' })).toBe('hold')
  })

  it("lets the server's below_stop alone decide the amber stop chip when it is sent", () => {
    // Under the stop from the recent high while in a loss: no cut_loss trigger, still the stop chip.
    expect(ruleChipKind({ status: 'cut', below_stop: true, triggers: [trigger('trailing_stop')] })).toBe('stop')
    // Off the recent high but in a profit: the same trigger, a gray trend review.
    expect(ruleChipKind({ status: 'cut', below_stop: false, triggers: [trigger('trailing_stop')] })).toBe('trend')
    // The field wins over the trigger code either way.
    expect(ruleChipKind({ status: 'cut', below_stop: false, triggers: [trigger('cut_loss')] })).toBe('trend')
    expect(ruleChip({ status: 'cut', below_stop: true, label_ko: '손절선 아래', triggers: [] })).toMatchObject({
      kind: 'stop',
      label: '손절선 아래',
      className: 'bg-warn-soft text-warn',
    })
  })

  it('falls back to plain words when a check carries no label or triggers', () => {
    expect(ruleChip({ status: 'cut', chip_ko: SELL })).toMatchObject({ kind: 'trend', label: SELL })
    expect(ruleChip({ status: 'cut', chip_ko: SELL, triggers: [trigger('cut_loss')] })).toMatchObject({
      kind: 'stop',
      label: '손절선 아래',
    })
    expect(ruleChip({ status: 'cut', chip_ko: SELL, label_ko: '', triggers: [] }).label).toBe(SELL)
    // An older label with a separator keeps only its first part.
    expect(ruleChip({ status: 'cut', label_ko: '60일 평균 아래 · 더 보기', triggers: [] }).label).toBe('60일 평균 아래')
  })

  it('keeps amber for the stop line only and never borrows the gain/loss colours', () => {
    const chips = [stopCheck, trendCheck, profitCheck, addCheck, holdCheck].map(ruleChip)
    expect(chips.filter((c) => c.className.includes('warn')).map((c) => c.kind)).toEqual(['stop'])
    // A rule check is not a gain or a loss: red and blue stay with the P&L figures.
    for (const chip of chips) expect(chip.className).not.toMatch(/gain|loss|danger/)
    // The two grays are told apart by their words.
    expect(new Set(chips.map((c) => c.label)).size).toBe(chips.length)
  })

  it('falls back for a buy-more or hold check without its own words', () => {
    expect(ruleChip({ status: 'add' })).toMatchObject({ kind: 'add', label: '더 살지 볼 때' })
    expect(ruleChip({ status: 'hold', chip_ko: ' ' })).toMatchObject({ kind: 'hold', label: '그대로 두기' })
  })
})

describe('counting reviews', () => {
  it('groups the holdings under review by the words on their chips, most pressing first', () => {
    const checks = [holdCheck, addCheck, profitCheck, trendCheck, stopCheck, trendCheck, stopCheck, trendCheck, stopCheck]
    expect(reviewGroups(checks)).toEqual([
      { kind: 'stop', label: '손절선 아래', count: 3 },
      // Trend-only reviews are not lumped together: one off its recent high reads 고점에서 내려옴 on its chip.
      { kind: 'trend', label: '60일 평균 아래', count: 3 },
      { kind: 'trend', label: '고점에서 내려옴', count: 1 },
      { kind: 'add', label: '더 살지 볼 때', count: 1 },
    ])
    // Every counted holding is counted once, and under exactly the words its chip shows.
    const groups = reviewGroups(checks)
    expect(groups.reduce((n, g) => n + g.count, 0)).toBe(checks.filter((c) => c.status !== 'hold').length)
    for (const check of checks.filter((c) => c.status !== 'hold')) {
      expect(groups.map((g) => g.label)).toContain(ruleChip(check).label)
    }
  })

  it('orders the trend groups by size, then by name, whatever order the holdings come in', () => {
    const a = reviewGroups([trendCheck, profitCheck, profitCheck])
    const b = reviewGroups([profitCheck, trendCheck, profitCheck])
    expect(a).toEqual(b)
    expect(a.map((g) => g.label)).toEqual(['고점에서 내려옴', '60일 평균 아래'])
    const tie = reviewGroups([profitCheck, trendCheck])
    expect(tie).toEqual(reviewGroups([trendCheck, profitCheck]))
  })

  it('is empty when nothing is under review, and writes a group as "words N종목"', () => {
    expect(reviewGroups([])).toEqual([])
    expect(reviewGroups([holdCheck, holdCheck])).toEqual([])
    expect(reviewGroupPhrase({ label: '손절선 아래', count: 3 })).toBe('손절선 아래 3종목')
  })
})

describe('the stop-distance sentence', () => {
  it('says the loss is the further fall from here to the stops, not a total', () => {
    expect(stopDistancePhrase(4.25)).toBe('손절선까지 다 내리면 총자산의 4.3%를 더 잃어요')
    expect(stopDistancePhrase(0)).toBe('손절선까지 다 내리면 총자산의 0.0%를 더 잃어요')
    // "더": on top of what is already lost. The old sentence read like the whole loss.
    expect(stopDistancePhrase(1)).toContain('더 잃어요')
    expect(stopDistancePhrase(1)).not.toContain('모든 손절이 걸리면')
    // Where there is room the page also says a holding already under its stop adds nothing.
    expect(STOP_DISTANCE_NOTE_KO).toContain('지금 가격에서')
    expect(STOP_DISTANCE_NOTE_KO).toContain('이미 손절선 아래인 종목은 0으로')
    for (const s of [stopDistancePhrase(3), STOP_DISTANCE_NOTE_KO]) {
      expect(s).not.toMatch(/추천|사세요|파세요|오를|예상 수익|반드시|확실히|무조건|틀림없이|신호|예측/)
    }
  })
})

describe('home row', () => {
  // Without a known standard (the default argument) the caption names nobody's rules (D-040).
  const CAPTION = '규칙 점검 결과예요'

  it('leads with the holdings past the stop line, in the warning tone, and names the rest in the caption', () => {
    expect(
      rulesAttention({ checks: [stopCheck, stopCheck, stopCheck, trendCheck, trendCheck, profitCheck, holdCheck], total_risk_pct_equity: 4.25 }),
    ).toEqual({
      name: '손절선 아래',
      count: 3,
      unit: '종목',
      warn: true,
      // The chips' own words: a review off the recent high is not counted as 60일 평균 아래.
      caption: `60일 평균 아래 2종목 · 고점에서 내려옴 1종목 · ${CAPTION}`,
      note: '손절선까지 다 내리면 총자산의 4.3%를 더 잃어요',
    })
    // Only the stop line: the caption is the fixed sentence alone.
    expect(rulesAttention({ checks: [stopCheck, holdCheck], total_risk_pct_equity: 1 })).toMatchObject({
      name: '손절선 아래',
      count: 1,
      warn: true,
      caption: CAPTION,
    })
    expect(rulesAttention({ checks: [stopCheck, trendCheck, addCheck] })?.caption).toBe(
      `60일 평균 아래 1종목 · 더 살지 볼 때 1종목 · ${CAPTION}`,
    )
  })

  it('is neutral when nothing is past the stop line: the trend reviews lead, then the buy-more ones', () => {
    expect(
      rulesAttention({ checks: [trendCheck, trendCheck, profitCheck, addCheck, holdCheck], total_risk_pct_equity: 0 }),
    ).toEqual({
      name: '60일 평균 아래',
      count: 2,
      unit: '종목',
      warn: false,
      caption: `고점에서 내려옴 1종목 · 더 살지 볼 때 1종목 · ${CAPTION}`,
      note: '손절선까지 다 내리면 총자산의 0.0%를 더 잃어요',
    })
    // Only holdings off their recent high are flagged: the row says what their chips say.
    expect(rulesAttention({ checks: [profitCheck, holdCheck] })).toMatchObject({
      name: '고점에서 내려옴',
      count: 1,
      warn: false,
      caption: CAPTION,
    })
    expect(rulesAttention({ checks: [addCheck, holdCheck] })).toMatchObject({
      name: '더 살지 볼 때',
      count: 1,
      unit: '종목',
      warn: false,
      caption: CAPTION,
    })
  })

  it('leaves the total out when the backend has none, and never calls the row a signal', () => {
    const row = rulesAttention({ checks: [stopCheck, trendCheck], total_risk_pct_equity: null })
    expect(row?.note).toBeUndefined()
    expect(row?.caption).toContain(rulesRowCaption(UNKNOWN_STANDARD))
    expect(rulesRowCaption(UNKNOWN_STANDARD)).toBe(CAPTION)
    expect(`${row?.name} ${row?.caption}`).not.toMatch(/신호|예측/)
  })

  it('is hidden while loading and when nothing is under review', () => {
    expect(rulesAttention(undefined)).toBeUndefined()
    expect(rulesAttention({ checks: [] })).toBeUndefined()
    expect(rulesAttention({ checks: [holdCheck, holdCheck], total_risk_pct_equity: 3 })).toBeUndefined()
  })
})

describe('distance and level wording', () => {
  it('writes the move to the level with sign and one decimal', () => {
    expect(distancePhrase('손절선', -8.24)).toBe('손절선까지 −8.2%')
    expect(distancePhrase('다음 추매가', -4)).toBe('다음 추매가까지 −4.0%')
  })

  it('says the level is already reached when the distance is not negative', () => {
    expect(distancePhrase('손절선', 0)).toBe('이미 손절선 이하')
    expect(distancePhrase('손절선', 3.1)).toBe('이미 손절선 이하')
    expect(distancePhrase('다음 추매가', null)).toBeUndefined()
  })

  it('explains a missing add price', () => {
    const base = { levels: { add_price: null }, rule: { add_max_steps: 2 }, add_steps_done: 2 }
    expect(addPricePhrase(base as never)).toBe('추가 매수 2번 모두 했어요')
    expect(addPricePhrase({ ...base, rule: { add_max_steps: 0 } } as never)).toBe('추가 매수 규칙 없음')
    expect(addPricePhrase({ ...base, levels: { add_price: 90 } } as never)).toBeUndefined()
  })

  it('formats in the position currency', () => {
    expect(formatInCurrency(85, 'USD')).toBe('$85.00')
    expect(formatInCurrency(60_000_000, 'KRW')).toBe('60,000,000원')
  })

  it('lists why a buy is blocked', () => {
    expect(blockedPhrase(['종목 비중 상한', '킬스위치 발동 중'])).toBe('추가 매수 보류: 종목 비중 상한, 킬스위치 발동 중')
    expect(blockedPhrase([])).toBeUndefined()
  })
})

describe('probability wording', () => {
  // The backend's caveat and interval sentence (strategy/rules.py PROB_CAVEAT_KO, prob_below_label).
  const caveat = '기간이 끝나는 날의 종가 기준이에요. 기간 중간에 잠깐 그 아래로 내려갔다가 다시 올라오는 경우는 이보다 더 자주 있어요'
  const label = '1개월 뒤 손절선 아래로 끝날 가능성: 낮은 편(10번 중 1~3번)'

  it("uses the backend's interval sentence verbatim with its caveat, adding no number of its own", () => {
    const r = probPhrase({ cut_prob_1m_label: label, forecast_status: 'ok' }, caveat)
    expect(r.available).toBe(true)
    expect(r.text).toBe(`${label} (범위 예측 기준, 참고). ${caveat}.`)
    // Nothing client-side adds a multiplier or a percentage.
    expect(r.text).not.toMatch(/두 배|\d+%/)
    // A caveat that already ends its sentence is not given a second full stop.
    expect(probPhrase({ cut_prob_1m_label: label, forecast_status: 'ok' }, '참고만 하세요.').text).not.toContain('..')
    expect(probPhrase({ cut_prob_1m_label: label, forecast_status: 'ok' }, '').text).toBe(`${label} (범위 예측 기준, 참고).`)
  })

  it('names the reason when there is no probability', () => {
    expect(probPhrase({ cut_prob_1m_label: null, forecast_status: 'not_trained' }, caveat)).toEqual({
      text: '1개월 뒤 손절선 아래로 끝날 가능성: 예측 모델이 아직 학습되지 않아 계산하지 않았습니다',
      available: false,
    })
    expect(probPhrase({ cut_prob_1m_label: null, forecast_status: 'error:KeyError' }, caveat).text).toContain('실패')
    expect(probPhrase({ cut_prob_1m_label: null, forecast_status: 'whatever' }, caveat).text).toContain('쓸 수 없어')
  })

  it('keeps the required disclosures in the footnote, and leaves "not advice" to the page footer', () => {
    for (const std of [MINE, DEFAULT, UNKNOWN_STANDARD]) {
      const note = rulesFootnote(std)
      for (const s of ['예측이 아니라', "'우위 없음'", '다시 볼 때', '마감된 종가']) {
        expect(note).toContain(s)
      }
      expect(note).not.toContain('투자 조언')
      expect(note).not.toMatch(/갭|체결/)
    }
  })
})

describe('weight room wording', () => {
  it("shows the backend's sentence as it is and builds none of its own", () => {
    expect(weightRoomPhrase({ weight_room_ko: '최대 비중보다 3.0%포인트 많아요' })).toBe('최대 비중보다 3.0%포인트 많아요')
    expect(weightRoomPhrase({ weight_room_ko: null })).toBeUndefined()
    expect(weightRoomPhrase({ weight_room_ko: ' ' })).toBeUndefined()
    expect(weightRoomPhrase({})).toBeUndefined()
  })
})

describe('the stop line in use', () => {
  it("names the backend's choice: the higher of the two stops, the stop line on a tie", () => {
    expect(stopInUse({ cut_price: 85, cut_loss_price: 85, trailing_stop_price: 80 })).toBe('cost')
    expect(stopInUse({ cut_price: 90, cut_loss_price: 85, trailing_stop_price: 90 })).toBe('high')
    expect(stopInUse({ cut_price: 85, cut_loss_price: 85, trailing_stop_price: 85 })).toBe('cost')
  })

  it("reads \"already under the stop\" from the server's below_stop alone (ISSUE-073)", () => {
    expect(alreadyBelowStop({ below_stop: true })).toBe(true)
    expect(alreadyBelowStop({ below_stop: false })).toBe(false)
    // In profit at or under the stop from the recent high: the distance is ≥ 0 but the server
    // says not below_stop, so it is "고점에서 내려옴", never "이미 손절선 아래".
    expect(offHighInProfit({ below_stop: false, cut_distance_pct: 1.2 })).toBe(true)
    expect(offHighInProfit({ below_stop: false, cut_distance_pct: 0 })).toBe(true)
    expect(offHighInProfit({ below_stop: true, cut_distance_pct: 1.2 })).toBe(false)
    expect(offHighInProfit({ below_stop: false, cut_distance_pct: -15 })).toBe(false)
    expect(ALREADY_BELOW_STOP_KO).toBe('이미 손절선 아래예요')
    expect(OFF_HIGH_IN_PROFIT_KO).toContain('고점에서 내려옴')
    expect(OFF_HIGH_IN_PROFIT_KO).not.toContain('손절선 아래')
  })
})

describe('settings form', () => {
  it('turns settings into text with a row per held symbol and keeps stored overrides', () => {
    const form = settingsToForm(settings, ['AAPL', 'BTC-USD'])
    expect(form.global.cut_loss_pct).toBe('15')
    expect(form.global.add_requires_above_ma_short).toBe(true)
    expect(form.crypto).toEqual({ cut_loss_pct: '25', trailing_drop_pct: '', add_step_pct: '8' })
    expect(Object.keys(form.targets)).toEqual(['AAPL', 'BTC-USD', 'OLD'])
    expect(form.targets.AAPL.target_weight_pct).toBe('')
    expect(form.targets.OLD).toEqual({ target_weight_pct: '10', cut_loss_pct: '', trailing_drop_pct: '', add_step_pct: '', add_max_steps: '1' })
  })

  it('resets to the defaults and clears every symbol override', () => {
    const form = defaultsToForm({ ...settings, global: { ...settings.global, cut_loss_pct: 7 } }, ['AAPL'])
    expect(form.global.cut_loss_pct).toBe('15')
    expect(form.crypto.trailing_drop_pct).toBe('30')
    expect(form.targets.AAPL.target_weight_pct).toBe('')
    expect(form.targets.OLD.target_weight_pct).toBe('')
  })

  it('sends percentages as the typed strings, integers as numbers and blanks as null', () => {
    const form = settingsToForm(settings, ['AAPL'])
    form.global.cut_loss_pct = ' 12.5 '
    form.targets.AAPL.target_weight_pct = '20'
    const body = formToPayload(form)
    expect(body.global.cut_loss_pct).toBe('12.5')
    expect(body.global.trailing_lookback_days).toBe(60)
    expect(body.global.add_requires_above_ma_short).toBe(true)
    expect(body.crypto).toEqual({ cut_loss_pct: '25', trailing_drop_pct: null, add_step_pct: '8' })
    expect(body.targets.AAPL).toEqual({
      target_weight_pct: '20',
      cut_loss_pct: null,
      trailing_drop_pct: null,
      add_step_pct: null,
      add_max_steps: null,
    })
    expect(body.targets.OLD.add_max_steps).toBe(1)
  })

  it('rejects blanks and non-integers with a Korean message naming the field', () => {
    const form = settingsToForm(settings, [])
    form.global.cut_loss_pct = ''
    expect(() => formToPayload(form)).toThrow('손절선 (평균단가 대비 −%): 값을 입력하세요')
    form.global.cut_loss_pct = '15'
    form.global.ma_long = '60.5'
    expect(() => formToPayload(form)).toThrow('장기 이동평균 (주식은 거래일, 코인은 일): 정수를 입력하세요')
    form.global.ma_long = '60'
    form.targets.OLD.add_max_steps = 'x'
    expect(() => formToPayload(form)).toThrow('OLD 최대 횟수: 정수를 입력하세요')
  })
})

describe('whose rules the check names (D-040)', () => {
  it('says "내가 정한" only once a standard was saved, the default name before that, nobody while unknown', () => {
    expect(rulesRowCaption(MINE)).toBe('내가 정한 규칙의 점검 결과예요')
    expect(rulesRowCaption(DEFAULT)).toBe('기본 기준(보통)으로 점검한 결과예요')
    expect(rulesRowCaption(UNKNOWN_STANDARD)).toBe('규칙 점검 결과예요')
    expect(ruleChipTitle(MINE)).toBe('내가 정한 규칙의 점검 결과예요. 예측이 아닙니다.')
    expect(ruleChipTitle(DEFAULT)).toBe('기본 기준(보통)으로 점검한 결과예요. 예측이 아닙니다.')
    expect(ruleChipTitle(UNKNOWN_STANDARD)).toBe('규칙 점검 결과예요. 예측이 아닙니다.')
    expect(rulesFootnote(MINE)).toMatch(/^규칙 점검은 예측이 아니라 내가 정한 규칙의 결과예요\. /)
    expect(rulesFootnote(DEFAULT)).toMatch(/^규칙 점검은 예측이 아니라 기본 기준\(보통\)으로 점검한 결과예요\. /)
    expect(rulesFootnote(UNKNOWN_STANDARD)).toMatch(/^규칙 점검은 예측이 아니라 정해 둔 손절·추매 규칙의 결과예요\. /)
  })

  it('puts the same words in the home row caption, and never "내가 정한" for the default', () => {
    expect(rulesAttention({ checks: [stopCheck] }, MINE)?.caption).toBe('내가 정한 규칙의 점검 결과예요')
    expect(rulesAttention({ checks: [stopCheck, trendCheck] }, DEFAULT)?.caption).toBe(
      '60일 평균 아래 1종목 · 기본 기준(보통)으로 점검한 결과예요',
    )
    for (const s of [rulesRowCaption(DEFAULT), ruleChipTitle(DEFAULT), rulesFootnote(DEFAULT), rulesFootnote(UNKNOWN_STANDARD)]) {
      expect(s).not.toContain('내가 정한')
    }
    // The footnote names the model's signal on purpose ("매매 신호는 지금 '우위 없음'"); the rest never.
    for (const s of [rulesRowCaption(DEFAULT), ruleChipTitle(DEFAULT), rulesRowCaption(UNKNOWN_STANDARD)]) {
      expect(s).not.toMatch(/신호/)
    }
  })
})
