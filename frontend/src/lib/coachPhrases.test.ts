import { describe, expect, it } from 'vitest'

import type { CoachDiagnosis, CoachOrder, CoachRiskWindow } from '../api/client'
import {
  FLAGS_NOT_COUNTED_KO,
  fullDate,
  isCurrentMonth,
  monthLabel,
  REVIEW_END_NOW,
  POLICY_LABELS_KO,
  rebalanceActionPhrase,
  REVIEW_TEXT,
  reviewViolationsLabel,
  riskWindow,
  signedKrw,
  windowLabel,
  windowSpanPhrase,
} from './coach'
import { reviewGroups } from './rules'
import { FINE_TUNE_TEXT, PAST_DRAWDOWN_TEXT, pastDrawdownLine, REBALANCE_TEXT, SAFETY_TEXT, STANDARD_TEXT } from './standard'

// The coach page is gone (plan N): its policy form is "내 기준 › 세부 조정", its rebalance table
// "내 기준 › 비중 맞추기", its month review `/review`; the diagnosis tiles, checklists and the habit
// list moved to (or already were on) home, "내 돈 자세히" and 배우기. What is left is checked here.

// Synthetic values only (public repo).
const window3y: CoachRiskWindow = {
  name: '3y',
  grid: 'stock',
  periods_per_year: 252,
  rows: 740,
  start: '2023-10-16',
  end: '2026-10-16',
  annual_vol_pct: 24.5,
  swing_1sigma_krw: 12_340_000,
  max_drawdown_pct: 18.25,
  drawdown_peak: '2025-02-01',
  drawdown_trough: '2025-04-01',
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
    rows: 740,
    start: '2023-10-16',
    end: '2026-10-16',
    annual_vol_pct: 24.5,
    coverage_pct: 100,
    items: [],
    excluded: [],
  },
}

// Checks as the backend sends them: one `chip_ko` for every sell review, with the label and the
// trigger codes telling the stop line from the trend conditions.
const check = (status: string, label_ko: string, below_stop: boolean, ...codes: string[]) => ({
  status,
  chip_ko: status === 'cut' ? '팔지 다시 볼 때' : label_ko,
  label_ko,
  below_stop,
  triggers: codes.map((code) => ({ code })),
})
const stopCheck = check('cut', '손절선 아래', true, 'cut_loss')
const trendCheck = check('cut', '60일 평균 아래', false, 'below_ma')
const profitCheck = check('cut', '고점에서 내려옴', false, 'trailing_stop')
const addCheck = check('add', '더 살지 볼 때', false, 'add_step')
const holdCheck = check('hold', '그대로 두기', false)

const BANNED = /추천|사세요|파세요|오를|예상 수익/

describe('the 3-year past fall beside "견딜 수 있는 하락" (내 기준)', () => {
  it('names the window and the tolerance, says the past is no promise, and carries no gain/loss cue', () => {
    expect(windowLabel('3y')).toBe('3년')
    const d = { risk: { windows: [window3y], actual: null, actual_error: null } } as Pick<CoachDiagnosis, 'risk'>
    expect(riskWindow(d, '3y')).toBe(window3y)
    const over = pastDrawdownLine(window3y, 15)
    expect(PAST_DRAWDOWN_TEXT.name).toBe('지금 구성이었다면 지난 3년 가장 깊은 하락')
    expect(over.value).toBe('−18.3%')
    expect(over.note).toBe('2023년 10월~2026년 10월 시세로 본 값이에요. 견딜 수 있는 하락 15%보다 깊어요. 과거는 미래를 보장하지 않아요.')
    expect(pastDrawdownLine(window3y, 20).note).toContain('견딜 수 있는 하락 20% 안이에요.')
    for (const s of [over.value, over.note]) {
      expect(s).not.toMatch(/[▲▼]/)
      expect(s).not.toMatch(/내가|내 기준/)
    }
    const unusable = pastDrawdownLine({ ...window3y, usable: false }, 15)
    expect(unusable.value).toBe('—')
    expect(unusable.note).toContain('계산하지 못했어요')
  })
})

describe('"손절선 아래" is counted one way (ISSUE-064)', () => {
  it('groups the sell reviews by the chips words, the stop line first', () => {
    // Three holdings past the stop line, five flagged by the trend only, one of them in profit.
    const checks = [stopCheck, stopCheck, stopCheck, trendCheck, trendCheck, trendCheck, trendCheck, profitCheck, addCheck, holdCheck]
    const sells = reviewGroups(checks).filter((g) => g.kind !== 'add')
    expect(sells.map((g) => `${g.label} ${g.count}종목`)).toEqual(['손절선 아래 3종목', '60일 평균 아래 4종목', '고점에서 내려옴 1종목'])
    expect(sells.reduce((n, g) => n + g.count, 0)).toBe(checks.filter((c) => c.status === 'cut').length)
  })
})

describe('policy field names', () => {
  it('names the policy fields in plain words, with the server name of the stop-loss limit', () => {
    expect(POLICY_LABELS_KO.max_position_weight_pct).toBe('한 종목 최대 비중 (%)')
    expect(POLICY_LABELS_KO.max_crypto_weight_pct).toBe('코인 전체 최대 비중 (%)')
    expect(POLICY_LABELS_KO.max_total_risk_pct).toBe('손절선 손실 한도 (현금을 뺀 가진 종목의 %)')
    for (const label of Object.values(POLICY_LABELS_KO)) expect(label).not.toMatch(/%p|봉|창|총자산/)
  })
})

describe('rebalancing and month review wording', () => {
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
    const buy: CoachOrder = { ...order, symbol: 'BBB-USD', side: 'buy', status: 'clipped', allowed_krw: 2_500_000, reasons: ['max_order_fraction'], labels: ['한 번에 살 수 있는 최대 금액'], approx_qty: 0.0123 }
    expect(rebalanceActionPhrase(buy)).toBe('늘리기 250만원 · 약 0.0123개 (목표까지 1,500만원 중)')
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

  it('names months and both ends of a window in one format, year included', () => {
    expect(monthLabel('2026-10')).toBe('2026년 10월')
    expect(monthLabel('abc')).toBe('abc')
    expect(fullDate('2025-10-27')).toBe('2025년 10월 27일')
    expect(fullDate('nonsense')).toBe('nonsense')
    expect(windowSpanPhrase('2025-10-27', '2026-10-27')).toBe('2025년 10월 27일부터 2026년 10월 27일까지')
  })

  it('names what the review headline counts', () => {
    expect(reviewViolationsLabel(3)).toBe('지금 비중·자산군 위반 3건')
    expect(FLAGS_NOT_COUNTED_KO).toContain('최근 1년')
    expect(REVIEW_TEXT.title).toBe('이번 달 돌아보기')
  })

  it('never uses the banned words, jargon or an owner claim in the "내 기준" and review words', () => {
    const texts = (obj: Record<string, unknown>) =>
      Object.values(obj).map((v) => (typeof v === 'function' ? String((v as (x: number) => unknown)(5)) : String(v)))
    const sentences = [
      rebalanceActionPhrase(order),
      signedKrw(-1),
      reviewViolationsLabel(1),
      FLAGS_NOT_COUNTED_KO,
      ...texts(REVIEW_TEXT),
      ...texts(REBALANCE_TEXT),
      ...texts(FINE_TUNE_TEXT),
      ...texts(SAFETY_TEXT),
      ...texts(PAST_DRAWDOWN_TEXT),
      STANDARD_TEXT.fineTune,
      STANDARD_TEXT.rebalance,
      STANDARD_TEXT.whatIf,
    ]
    for (const s of sentences) {
      expect(s, s).not.toMatch(BANNED)
      expect(s, s).not.toMatch(/봉|%p|창 시작|AM_|정책대로|추매|총자산/)
      // These words are seen before a standard is chosen too (D-040).
      expect(s, s).not.toMatch(/내가 정한|내 정책|내 규칙/)
    }
  })
})

describe("this month's end is home's total (ISSUE-104)", () => {
  it('knows the calendar month, and names the row after home instead of a second figure', () => {
    const today = new Date(2026, 11, 4)
    expect(isCurrentMonth('2026-12', today)).toBe(true)
    expect(isCurrentMonth('2026-11', today)).toBe(false)
    expect(isCurrentMonth('2025-12', today)).toBe(false)
    expect(REVIEW_END_NOW.link).toBe('홈의 총 자산')
  })
})
