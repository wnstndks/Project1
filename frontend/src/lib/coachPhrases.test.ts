import { describe, expect, it } from 'vitest'

import type { CoachDiagnosis, CoachLagFlag, CoachOrder, CoachRiskWindow, RuleCheckAll } from '../api/client'
import {
  ACTUAL_CURVE_SHORT_KO,
  actualCurveNote,
  betaPhrase,
  checklistSourceLine,
  firedRulesLabel,
  noViolationsLine,
  coachAttention,
  coachRowCaption,
  drawdownPhrase,
  FLAGS_NOT_COUNTED_KO,
  fullDate,
  inLossChecklist,
  lagPhrase,
  monthLabel,
  NO_SELL_REVIEW_KO,
  patternPhrase,
  preBuyChecklist,
  rebalanceActionPhrase,
  requiredReturnPhrase,
  reviewViolationsLabel,
  signedKrw,
  SMALLER_DECISIONS_KO,
  swingPhrase,
  checklistStateWord,
  DRAWDOWN_LINE_KO,
  POLICY_LABELS_KO,
  violationStatus,
  windowLabel,
  windowSpanPhrase,
} from './coach'
import { reviewGroupPhrase, reviewGroups, rulesAttention, stopDistancePhrase } from './rules'
import { type StandardState, UNKNOWN_STANDARD } from './standard'

// `GET /api/coach/presets`' `saved` (D-040): a chosen standard and the default one.
const MINE: StandardState = { saved: true, defaultLabel: '보통' }
const DEFAULT: StandardState = { saved: false, defaultLabel: '보통' }

// Synthetic values only (public repo).
const window1y: CoachRiskWindow = {
  name: '1y',
  grid: 'stock',
  periods_per_year: 252,
  rows: 250,
  start: '2025-10-16',
  end: '2026-10-16',
  annual_vol_pct: 24.5,
  swing_1sigma_krw: 12_340_000,
  max_drawdown_pct: 18.2,
  drawdown_peak: '2026-02-01',
  drawdown_trough: '2026-04-01',
  coverage_pct: 100,
  included: ['AAA', 'BBB'],
  excluded: [],
  method: 'ledoit_wolf',
  usable: true,
  reason: null,
  peak_at_window_start: false,
  contributions: {
    usable: true,
    reason: null,
    rows: 250,
    start: '2025-10-16',
    end: '2026-10-16',
    annual_vol_pct: 24.5,
    coverage_pct: 100,
    items: [],
    excluded: [],
  },
}
const unusable: CoachRiskWindow = { ...window1y, name: '3y', usable: false, reason: '겹치는 날이 80일로 120일보다 적습니다' }

const diagnosis: CoachDiagnosis = {
  as_of: '2026-10-16',
  empty: false,
  policy_set: true,
  policy: {
    goal_krw: 100_000_000,
    goal_date: '2036-10-16',
    monthly_contribution_krw: 500_000,
    drawdown_tolerance_pct: 15,
    max_position_weight_pct: 20,
    max_crypto_weight_pct: 30,
    max_total_risk_pct: 8,
    rebalance_band_pt: 5,
    target_stock_pct: 60,
    target_crypto_pct: 20,
    target_cash_pct: 20,
  },
  equity_krw: 50_000_000,
  invested_krw: 40_000_000,
  cash_krw: 10_000_000,
  cash_as_of: '2026-10-10',
  cash_stale: false,
  usd_krw: 1350,
  weights: [
    { symbol: 'AAA', asset_class: 'stock', currency: 'USD', value_krw: 25_000_000, weight_pct: 50, invested_weight_pct: 62.5, target_pct: null, cap_pct: 20 },
    { symbol: 'BBB-USD', asset_class: 'crypto', currency: 'KRW', value_krw: 15_000_000, weight_pct: 30, invested_weight_pct: 37.5, target_pct: null, cap_pct: 20 },
  ],
  concentration: { count: 2, top1_symbol: 'AAA', top1_pct: 62.5, top3_pct: 100, hhi: 0.53, effective_n: 1.9 },
  exposure: { equity_krw: 50_000_000, invested_krw: 40_000_000, stock_pct: 50, crypto_pct: 30, cash_pct: 20, usd_pct: 50 },
  risk: {
    windows: [window1y, unusable],
    actual: {
      since: '2026-01-05',
      points: 285,
      twr_max_drawdown_pct: 22.4,
      current_drawdown_pct: 16.5,
      daily_loss_breaches_1y: 2,
      drawdown_breaches_1y: 1,
      limit_drawdown_pct: 20,
      limit_daily_loss_pct: 3,
    },
    actual_error: null,
  },
  correlation: { symbols: ['AAA', 'BBB-USD'], matrix: [[1, 0.3], [0.3, 1]], method: 'ledoit_wolf', rows: 250, excluded: [] },
  betas: [{ symbol: 'AAA', benchmark: 'SPY', window: '1y', beta: 1.2, r2: 0.45, rows: 250, reason: null }],
  total_risk_pct_equity: 9.5,
  violations: [
    { code: 'position_over_cap', severity: 'warn', label_ko: '종목 비중 상한 초과', detail: 'AAA 비중 50.0%가 상한 20%를 넘음', value: 50, limit: 20, subject: 'AAA' },
    { code: 'cash_stale', severity: 'info', label_ko: '현금 기준일 오래됨', detail: '', value: 40, limit: 30, subject: null },
  ],
  required_annual_return_pct: 4.2,
  goal_years: 10,
  caveats: [],
  checked_at: '2026-10-16T01:00:00',
}

// Checks as the backend sends them: one `chip_ko` for every sell review, with the label and the
// trigger codes telling the stop line from the trend conditions.
const check = (status: string, label_ko: string, ...codes: string[]) => ({
  status,
  chip_ko: status === 'cut' ? '팔지 다시 볼 때' : label_ko,
  label_ko,
  triggers: codes.map((code) => ({ code })),
})
const stopCheck = check('cut', '손절선 아래', 'cut_loss')
const trendCheck = check('cut', '60일 평균 아래', 'below_ma')
const profitCheck = check('cut', '고점에서 내려옴', 'trailing_stop')
const addCheck = check('add', '더 살지 볼 때', 'add_step')
const holdCheck = check('hold', '그대로 두기')
const rulesWith = (...checks: ReturnType<typeof check>[]) =>
  ({ checks, kill_switch: { tripped: false, reason_code: null, detail: '', since: null } }) as unknown as RuleCheckAll

const rules = rulesWith(stopCheck, holdCheck)

const BANNED = /추천|사세요|파세요|오를|예상 수익/

describe('diagnosis wording', () => {
  it('names the window and the won swing without a gain/loss cue', () => {
    expect(windowLabel('1y')).toBe('1년')
    const swing = swingPhrase(window1y)
    expect(swing.value).toBe('±1,234만원')
    expect(swing.text).toContain('10번 중 7번 안')
    expect(swing.text).toContain('지난 1년 기준')
    expect(swing.value).not.toMatch(/[▲▼]/)
    expect(swingPhrase(unusable).usable).toBe(false)
    expect(swingPhrase(unusable).text).toContain('겹치는 날이 80일')
    expect(swingPhrase(undefined).value).toBe('—')
  })

  it('puts the past drawdown beside the tolerance the user wrote', () => {
    const over = drawdownPhrase(window1y, 15)
    expect(over.value).toBe('−18.2%')
    expect(over.over).toBe(true)
    expect(over.text).toContain('지난 1년을 지났다면')
    expect(over.text).toContain('견딜 수 있는 하락은 15%이고, 그보다 깊어요.')
    expect(over.text).not.toContain('내가')
    expect(over.text).toContain('고점 ')
    expect(over.text).toContain('→ 저점 ')
    expect(drawdownPhrase(window1y, 25).over).toBe(false)
    expect(drawdownPhrase(unusable, 15).over).toBeNull()
    // The window opened at the peak: no peak date, so the span starts at the window.
    const fromStart = drawdownPhrase({ ...window1y, drawdown_peak: null, peak_at_window_start: true }, 15)
    expect(fromStart.text).toContain('기간 시작부터')
    expect(fromStart.text).not.toContain('고점')
    expect(drawdownPhrase({ ...window1y, drawdown_peak: null, drawdown_trough: null }, 15).text).not.toContain('(')
  })

  it('names a violation in the shared status words: past my line, or could not check', () => {
    expect(violationStatus({ severity: 'warn', code: 'position_over_cap' })).toBe('over')
    expect(violationStatus({ severity: 'info', code: 'cash_stale' })).toBe('unknown')
    expect(violationStatus({ severity: 'info', code: 'cash_missing' })).toBe('unknown')
    // Other info lines are notes on how the check was done: no status word.
    expect(violationStatus({ severity: 'info', code: 'targets_scaled' })).toBeUndefined()
  })

  it('gives the home row its count, name and caption, and warns only on a real violation', () => {
    // Without a known standard (the default argument) the caption names nobody's policy (D-040).
    const caption = '정책 기준의 점검이에요.'
    expect(coachRowCaption(UNKNOWN_STANDARD)).toBe(caption)
    // One `warn` violation; the `info` one (old cash date) is not counted.
    expect(coachAttention(diagnosis)).toEqual({ name: '정책 위반', count: 1, unit: '건', caption, warn: true })
    expect(coachAttention(diagnosis, { saved: true, defaultLabel: '보통' })?.caption).toBe('내가 정한 정책 기준의 점검이에요.')
    expect(coachAttention(diagnosis, { saved: false, defaultLabel: '보통' })?.caption).toBe('기본 기준(보통)으로 본 점검이에요.')
    // A saved policy with nothing violated has nothing to say: no "0건" row.
    expect(coachAttention({ ...diagnosis, violations: [diagnosis.violations[1]] })).toBeUndefined()
    expect(coachAttention({ ...diagnosis, violations: [] })).toBeUndefined()
    // No policy yet is not a row: the defaults already work, and home does not nag.
    expect(coachAttention({ ...diagnosis, policy_set: false })).toEqual({ name: '정책 위반', count: 1, unit: '건', caption, warn: true })
    expect(coachAttention({ ...diagnosis, policy_set: false, violations: [] })).toBeUndefined()
    expect(coachAttention({ ...diagnosis, empty: true })).toBeUndefined()
    // Nothing held: hidden even before a policy is saved (N-COACH-4).
    expect(coachAttention({ ...diagnosis, empty: true, policy_set: false })).toBeUndefined()
    expect(coachAttention(undefined)).toBeUndefined()
  })

  it('shows why the real curve is missing, verbatim, as a note', () => {
    const reason = '단가 확인이 필요한 거래 2건(AAA, BBB)이 있어 실제 추이의 낙폭을 계산하지 않았습니다. 거래 페이지에서 단가를 고치면 계산됩니다.'
    const withoutCurve: CoachDiagnosis = { ...diagnosis, risk: { ...diagnosis.risk, actual: null, actual_error: reason } }
    expect(actualCurveNote(withoutCurve)).toBe(reason)
    expect(actualCurveNote({ risk: { windows: [], actual: null, actual_error: null } })).toBe(ACTUAL_CURVE_SHORT_KO)
    const item = inLossChecklist(withoutCurve, rules)[1]
    expect(item).toEqual({ label: DRAWDOWN_LINE_KO, state: 'unknown', detail: reason })
    expect(checklistStateWord(item.state)).toBe('확인 못 함')
    // No figure is shown, so no pass/fail either.
    expect(item.detail).not.toMatch(/%/)
  })

  it('reads beta and the goal arithmetic as plain sentences', () => {
    expect(betaPhrase(diagnosis.betas[0])).toBe('SPY가 1% 움직일 때 평균 1.20% 움직였어요 (250일, 설명력 45%, 지난 1년)')
    expect(betaPhrase({ ...diagnosis.betas[0], beta: null, r2: null, rows: 0, reason: '겹치는 날이 적음' })).toContain('계산하지 못했어요')
    expect(requiredReturnPhrase(diagnosis)).toBe('목표까지 10.0년 · 해마다 4.2% 수익이 필요해요 (산수이지 예측이 아닙니다).')
    expect(requiredReturnPhrase({ goal_years: null, required_annual_return_pct: null })).toBeUndefined()
    expect(requiredReturnPhrase({ goal_years: 10, required_annual_return_pct: null })).toContain('계산하지 않았어요')
    expect(requiredReturnPhrase({ goal_years: -1, required_annual_return_pct: null })).toContain('목표일이 지났어요')
  })
})

describe('checklists', () => {
  it('builds the pre-buy list from caps, the stop total, cash and the switch', () => {
    const items = preBuyChecklist(diagnosis, rules)
    expect(items.map((i) => [i.label, i.state])).toEqual([
      ['한 종목 최대 비중까지 여유', 'over'],
      ['손절선 손실 vs 한도', 'over'],
      // Exactly at the coin line: inside it, but in its last tenth.
      ['코인 전체 비중까지 여유', 'near'],
      ['현금 여유', 'inside'],
      ['킬스위치', 'inside'],
    ])
    expect(items.map((i) => checklistStateWord(i.state))).toEqual(['기준 넘음', '기준 넘음', '기준 가까움', '기준 안', '기준 안'])
    // Past the cap the room is said in words, never as a negative room (ISSUE-085).
    expect(items[0].detail).toBe('가장 큰 종목 AAA 50.0% · 최대 20% · 최대보다 30%포인트 많아요')
    expect(items[2].detail).toBe('코인 전체 30.0% · 최대 30% · 여유 0%포인트')
    expect(preBuyChecklist({ ...diagnosis, exposure: { ...diagnosis.exposure!, crypto_pct: 10 } }, rules)[2]).toMatchObject({ state: 'inside' })
    // The further loss from today's price to each stop, worded as on the rules page: not a total.
    expect(items[1].detail).toBe('손절선까지 다 내리면 총자산의 9.5%를 더 잃어요 · 상한 8%')
    expect(items[1].detail).toBe(`${stopDistancePhrase(9.5)} · 상한 8%`)
    expect(items[3].detail).toContain('1,000만원')
    // Missing or old cash, no rule check, no switch state: "could not check", never a pass.
    expect(preBuyChecklist({ ...diagnosis, cash_krw: null }, rules)[3]).toMatchObject({ state: 'unknown' })
    expect(preBuyChecklist({ ...diagnosis, cash_stale: true }, rules)[3]).toMatchObject({ state: 'unknown' })
    expect(preBuyChecklist({ ...diagnosis, total_risk_pct_equity: null }, undefined)[1]).toMatchObject({ state: 'unknown' })
    expect(preBuyChecklist(diagnosis, undefined)[4]).toMatchObject({ state: 'unknown' })
  })

  it('names the policy fields in plain words', () => {
    expect(POLICY_LABELS_KO.max_position_weight_pct).toBe('한 종목 최대 비중 (%)')
    expect(POLICY_LABELS_KO.max_total_risk_pct).toBe('손절선 손실 한도 (총자산 %)')
    for (const label of Object.values(POLICY_LABELS_KO)) expect(label).not.toMatch(/%p|봉|창/)
  })

  it('builds the in-loss list with the general principle, verbatim', () => {
    const items = inLossChecklist(diagnosis, rules, MINE)
    expect(items.map((i) => [i.label, i.state])).toEqual([
      ['발동한 내 규칙', 'over'],
      ['고점 대비 하락 vs 견딜 수 있는 하락', 'over'],
      ['킬스위치', 'inside'],
      ['판단 크기 줄이기', 'note'],
    ])
    // A reminder has no status word.
    expect(checklistStateWord('note')).toBeUndefined()
    expect(items[0].detail).toBe('손절선 아래 1종목 — 규칙 페이지에서 확인하세요.')
    expect(items[1].detail).toContain('−16.5%')
    expect(items[3].detail).toContain(SMALLER_DECISIONS_KO)
    const tripped = { ...rules, kill_switch: { ...rules.kill_switch, tripped: true, detail: '일일 손실' } }
    expect(inLossChecklist(diagnosis, tripped)[2]).toMatchObject({ state: 'over' })
    expect(inLossChecklist({ ...diagnosis, risk: { ...diagnosis.risk, actual: null } }, rules)[1]).toMatchObject({ state: 'unknown' })
  })

  it('counts "손절선 아래" exactly as the home row does: one fixture, both screens (ISSUE-064)', () => {
    // Three holdings past the stop line, five flagged by the trend only, one of them in profit.
    const checks = [
      stopCheck, stopCheck, stopCheck,
      trendCheck, trendCheck, trendCheck, trendCheck,
      profitCheck,
      addCheck, holdCheck,
    ]
    const home = rulesAttention({ checks, total_risk_pct_equity: 4.2 })!
    const coach = inLossChecklist(diagnosis, rulesWith(...checks))[0]

    // The same number under the same words on both screens, never "손절선 아래 8종목" on one of them.
    expect(`${home.name} ${home.count}${home.unit}`).toBe('손절선 아래 3종목')
    expect(coach.detail).toBe('손절선 아래 3종목 · 60일 평균 아래 4종목 · 고점에서 내려옴 1종목 — 규칙 페이지에서 확인하세요.')
    expect(coach.state).toBe('over')

    // Every "words N종목" the coach writes is written the same way on the home row.
    const homeText = `${home.name} ${home.count}${home.unit} · ${home.caption}`
    // Split on the separators: a label may carry digits ("60일 평균 아래").
    const phrases = coach.detail.split(' — ')[0].split(' · ').map((p) => p.trim())
    expect(phrases).toHaveLength(3)
    for (const phrase of phrases) expect(homeText).toContain(phrase)

    // Both are the one grouping in lib/rules.ts, and their numbers add up to the sell reviews.
    const sells = reviewGroups(checks).filter((g) => g.kind !== 'add')
    expect(sells.map(reviewGroupPhrase)).toEqual(phrases)
    expect(sells.reduce((n, g) => n + g.count, 0)).toBe(checks.filter((c) => c.status === 'cut').length)
  })

  it('treats a trend-only review as a note, not a warning, and says so in the chips words', () => {
    const trendOnly = inLossChecklist(diagnosis, rulesWith(trendCheck, trendCheck, holdCheck), MINE)[0]
    expect(trendOnly).toEqual({
      label: '발동한 내 규칙',
      state: 'note',
      detail: '60일 평균 아래 2종목 — 규칙 페이지에서 확인하세요.',
    })
    // The home row leads with the same words in the neutral tone.
    expect(rulesAttention({ checks: [trendCheck, trendCheck, holdCheck] })).toMatchObject({ name: '60일 평균 아래', count: 2, warn: false })
    // A buy-more review is not a sell review: nothing fired for this item.
    expect(inLossChecklist(diagnosis, rulesWith(addCheck, holdCheck), MINE)[0]).toEqual({
      label: '발동한 내 규칙',
      state: 'inside',
      detail: NO_SELL_REVIEW_KO,
    })
    expect(NO_SELL_REVIEW_KO).toContain('손절선 아래')
  })
})

describe('rebalancing and pattern wording', () => {
  const order: CoachOrder = {
    symbol: 'AAA',
    side: 'sell',
    requested_krw: 15_000_000,
    allowed_krw: 15_000_000,
    status: 'accepted',
    reasons: [],
    labels: [],
    approx_qty: 37.5,
    price: 300,
    currency: 'USD',
    price_krw: 405_000,
    realized_pnl_krw_if_sold: 2_000_000,
  }

  it('says 줄이기/늘리기 with the amount and rough quantity, and why a buy is blocked', () => {
    expect(rebalanceActionPhrase(order)).toBe('줄이기 1,500만원 · 약 37.5주')
    const buy: CoachOrder = { ...order, symbol: 'BBB-USD', side: 'buy', status: 'clipped', allowed_krw: 2_500_000, reasons: ['max_order_fraction'], labels: ['1회 주문 상한'], approx_qty: 0.0123 }
    expect(rebalanceActionPhrase(buy)).toBe('늘리기 250만원 · 약 0.0123개 (요청 1,500만원 중)')
    const blocked: CoachOrder = { ...buy, status: 'rejected', allowed_krw: 0, reasons: ['cash'], labels: ['현금 부족'], approx_qty: 0 }
    expect(rebalanceActionPhrase(blocked)).toBe('늘리기 막힘 (현금 부족)')
  })

  it('writes the hypothetical "if sold" P&L with its sign only, no arrow', () => {
    expect(signedKrw(2_000_000)).toBe('+2,000,000원')
    expect(signedKrw(-500_000)).toBe('−500,000원')
    expect(signedKrw(0)).toBe('0원')
    expect(signedKrw(1234.6)).toBe('+1,235원')
    expect(signedKrw(order.realized_pnl_krw_if_sold!)).not.toMatch(/[▲▼]/)
  })

  it('counts patterns and names months', () => {
    expect(patternPhrase({ label_ko: '급등 뒤 매수', count: 2 })).toBe('급등 뒤 매수 2건')
    expect(monthLabel('2026-10')).toBe('2026년 10월')
    expect(monthLabel('abc')).toBe('abc')
  })

  it('writes both ends of the habit window in one format, year included', () => {
    expect(fullDate('2025-10-27')).toBe('2025년 10월 27일')
    expect(fullDate('2026-01-05')).toBe('2026년 1월 5일')
    expect(fullDate('nonsense')).toBe('nonsense')
    expect(windowSpanPhrase('2025-10-27', '2026-10-27')).toBe('2025년 10월 27일부터 2026년 10월 27일까지')
  })

  it('reads a position below its stop with "이상" when the loaded bars were all below it', () => {
    const lag: CoachLagFlag = {
      symbol: 'AAA',
      currency: 'USD',
      cut_price: 120,
      days: 12,
      since: '2026-09-01',
      last_close: 100,
      since_window_start: false,
      day_unit_ko: '거래일',
    }
    expect(lagPhrase(lag)).toBe('AAA: 2026년 9월 1일부터 12거래일째 손절선 아래 ($120.00)')
    expect(lagPhrase({ ...lag, since_window_start: true })).toBe(
      'AAA: 2026년 9월 1일부터 12거래일 이상 (조회 범위 처음부터) 손절선 아래 ($120.00)',
    )
    // A coin trades every day: the server's unit says "일", never "거래일" (ISSUE-075).
    const won: CoachLagFlag = { ...lag, symbol: 'BBB-USD', currency: 'KRW', cut_price: 60_000_000, days: 282, since_window_start: true, day_unit_ko: '일' }
    expect(lagPhrase(won)).toContain('BBB: ')
    expect(lagPhrase(won)).toContain('282일 이상')
    expect(lagPhrase(won)).not.toContain('거래일')
    expect(lagPhrase(won)).toContain('(60,000,000원)')
    expect(lagPhrase({ ...won, since_window_start: false })).toContain('282일째')
    expect(lagPhrase({ ...lag, day_unit_ko: '거래일' })).toContain('12거래일째')
  })

  it('names what the review headline counts', () => {
    expect(reviewViolationsLabel(3)).toBe('지금 비중·자산군 위반 3건')
    expect(reviewViolationsLabel(0)).toBe('지금 비중·자산군 위반 0건')
    expect(FLAGS_NOT_COUNTED_KO).toContain('최근 1년')
  })

  it('never uses the banned words in any generated sentence', () => {
    const lag: CoachLagFlag = { symbol: 'AAA', currency: 'USD', cut_price: 120, days: 12, since: '2026-09-01', last_close: 100, since_window_start: true, day_unit_ko: '거래일' }
    const sentences = [
      swingPhrase(window1y).text,
      drawdownPhrase(window1y, 15).text,
      betaPhrase(diagnosis.betas[0]),
      requiredReturnPhrase(diagnosis) ?? '',
      rebalanceActionPhrase(order),
      ...[coachAttention(diagnosis), coachAttention({ ...diagnosis, policy_set: false })].flatMap((row) => [
        row?.name ?? '',
        String(row?.count ?? ''),
        row?.caption ?? '',
      ]),
      signedKrw(-1),
      lagPhrase(lag),
      windowSpanPhrase('2025-10-27', '2026-10-27'),
      reviewViolationsLabel(1),
      FLAGS_NOT_COUNTED_KO,
      ACTUAL_CURVE_SHORT_KO,
      ...preBuyChecklist(diagnosis, rules).flatMap((i) => [i.label, i.detail]),
      ...inLossChecklist(diagnosis, rules).flatMap((i) => [i.label, i.detail]),
    ]
    for (const s of sentences) {
      expect(s).not.toMatch(BANNED)
      expect(s, s).not.toMatch(/봉|%p|창 시작/)
    }
  })
})

describe('whose rules and policy the coach checklists name (D-040)', () => {
  it('says "내" only once a standard was saved, the default name before that, nobody while unknown', () => {
    expect(firedRulesLabel(MINE)).toBe('발동한 내 규칙')
    expect(firedRulesLabel(DEFAULT)).toBe('기본 기준(보통)에서 걸린 규칙')
    expect(firedRulesLabel(UNKNOWN_STANDARD)).toBe('발동한 규칙')
    expect(noViolationsLine(MINE)).toBe('내 정책을 벗어난 항목이 없어요.')
    expect(noViolationsLine(DEFAULT)).toBe('기본 기준(보통)을 벗어난 항목이 없어요.')
    expect(noViolationsLine(UNKNOWN_STANDARD)).toBe('정책 기준을 벗어난 항목이 없어요.')
    const rest = ' 규칙 점검에서 조합한 확인 목록이에요. 무엇을 살지 말지는 정하지 않습니다.'
    expect(checklistSourceLine(MINE)).toBe(`내 정책과${rest}`)
    expect(checklistSourceLine(DEFAULT)).toBe(`기본 기준(보통)의 정책과${rest}`)
    expect(checklistSourceLine(UNKNOWN_STANDARD)).toBe(`정책과${rest}`)
  })

  it('names the in-loss rule line the same way, whether or not the rule check has arrived', () => {
    expect(inLossChecklist(diagnosis, rules, DEFAULT)[0].label).toBe('기본 기준(보통)에서 걸린 규칙')
    expect(inLossChecklist(diagnosis, undefined, DEFAULT)[0]).toMatchObject({ label: '기본 기준(보통)에서 걸린 규칙', state: 'unknown' })
    expect(inLossChecklist(diagnosis, rules)[0].label).toBe('발동한 규칙')
    expect(inLossChecklist(diagnosis, undefined, MINE)[0].label).toBe('발동한 내 규칙')
    for (const std of [DEFAULT, UNKNOWN_STANDARD]) {
      for (const s of [firedRulesLabel(std), noViolationsLine(std), checklistSourceLine(std)]) {
        expect(s).not.toMatch(/내 |내가 정한/)
      }
    }
  })
})
