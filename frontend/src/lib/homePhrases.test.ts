import { describe, expect, it } from 'vitest'

import {
  ATTENTION_MAX,
  ATTENTION_MORE_KO,
  ATTENTION_TITLE_KO,
  attentionMoreLabel,
  coachAttentionItem,
  HERO_TEXT,
  HOLDINGS_TEXT,
  learnAttentionItem,
  namesPhrase,
  pendingActionsAttention,
  pickAttention,
  PORTFOLIO_PATH,
  PORTFOLIO_TEXT,
  SETUP_NAG_KINDS,
  START_LINKS,
  START_TEXT,
  stopAttentionItem,
  suspiciousCostAttention,
  trendAttentionItem,
  type AttentionItem,
  type AttentionViolation,
} from './home'
import { BANNED_WORDS_RE, GRADE_WORDS_RE } from './learn'
import type { StandardState } from './standard'
import { segmentsText } from './terms'

// Synthetic tickers only (public repo).
const h = (symbol: string, weight: number) => ({ symbol, weight })
/** The user chose a standard / nothing chosen yet (the defaults, "보통"). */
const mine: StandardState = { saved: true, defaultLabel: '보통' }
const dflt: StandardState = { saved: false, defaultLabel: '보통' }
const violation = (over: Partial<AttentionViolation>): AttentionViolation => ({
  code: 'position_over_cap',
  severity: 'warn',
  label_ko: '한 종목 최대 비중 넘음',
  detail: 'AAA 비중 27.0%가 한 종목 최대 비중 20%를 넘어요',
  value: 27,
  limit: 20,
  subject: 'AAA',
  ...over,
})

const allRows: AttentionItem[] = [
  pendingActionsAttention(2)!,
  suspiciousCostAttention([h('BBB', 3)])!,
  stopAttentionItem([h('AAA', 10)], mine)!,
  stopAttentionItem([h('AAA', 5), h('BBB-USD', 20), h('CCC', 1), h('DDD', 2), h('EEE', 3)], mine)!,
  trendAttentionItem([{ label: '60일 평균 아래', items: [h('AAA', 5), h('BBB', 9)] }], mine)!,
  coachAttentionItem([violation({})], mine)!,
  coachAttentionItem([violation({ code: 'crypto_over_cap', subject: 'crypto', value: 45, limit: 30 })], mine)!,
  coachAttentionItem([violation({ code: 'class_drift', subject: 'stock', value: 90, limit: 70 })], mine)!,
  coachAttentionItem([violation({ code: 'total_risk_over_cap', subject: null, value: 12.5, limit: 10 })], mine)!,
  coachAttentionItem([violation({ code: 'drawdown_over_tolerance', subject: '3y', detail: '지난 3년을 지났다면 가장 깊은 하락이 35.0%로, 견딜 수 있는 하락 30%보다 커요' })], mine)!,
  learnAttentionItem([{ title_ko: 'AAA 실적 발표' }, { title_ko: '휴장일' }])!,
  // The same rows before any standard was chosen.
  stopAttentionItem([h('AAA', 10)], dflt)!,
  coachAttentionItem([violation({})], dflt)!,
  coachAttentionItem([violation({ code: 'class_drift', subject: 'stock', value: 90, limit: 70 })], dflt)!,
]
const text = (row: AttentionItem) => segmentsText(row.sentence)

describe('home wording', () => {
  const sentences = [
    ATTENTION_TITLE_KO,
    ATTENTION_MORE_KO,
    attentionMoreLabel('내 규칙 점검'),
    ...Object.values(HERO_TEXT),
    ...Object.values(HOLDINGS_TEXT),
    ...Object.values(PORTFOLIO_TEXT),
    ...Object.values(START_TEXT),
    ...allRows.flatMap((r) => [text(r), r.next.label, r.more?.label ?? '', r.pick?.label ?? '']),
  ]

  it('never uses an advice word, a promise, a grading word, an arrow glyph or a setting name', () => {
    for (const s of sentences) {
      expect(s, s).not.toMatch(BANNED_WORDS_RE)
      expect(s, s).not.toMatch(GRADE_WORDS_RE)
      expect(s, s).not.toMatch(/[▲▼]/)
      expect(s, s).not.toMatch(/AM_/)
      // Plain words on the beginner surface (plan L §6).
      expect(s, s).not.toMatch(/봉|%p|창|실질 종목 수|상한/)
    }
  })

  it('names the two figures of a holdings row in plain words', () => {
    expect(HOLDINGS_TEXT.title).toBe('보유 종목')
    expect([HOLDINGS_TEXT.value, HOLDINGS_TEXT.pnl]).toEqual(['평가금액', '손익'])
    // The column name is made of the in-row names, so the eye and a screen reader get the same words.
    expect(HOLDINGS_TEXT.valueColumn).toBe(`${HOLDINGS_TEXT.value} · ${HOLDINGS_TEXT.pnl}`)
    expect(HOLDINGS_TEXT.costCheckLink).toContain(HOLDINGS_TEXT.costCheck)
  })

  it('starts in one step, a photo or typing it in, and promises nothing', () => {
    expect(START_TEXT.title).toBe('사진 한 장으로 시작해요')
    expect([START_TEXT.primary, START_TEXT.secondary]).toEqual(['사진 올리기', '직접 입력'])
    expect(START_LINKS).toEqual({ primary: '/import', secondary: '/import#manual' })
    const start = Object.values(START_TEXT).join(' ')
    expect(start).not.toMatch(/수익률|수익을|벌 수|불어|늘어/)
    // The not-advice line is the shell's footer under home, said once (`footerOf`).
    expect(start).not.toContain('투자 조언')
  })

  it('names the hero link after the page it opens', () => {
    expect(PORTFOLIO_PATH).toBe('/portfolio')
    expect(HERO_TEXT.detailLabel).toBe(PORTFOLIO_TEXT.title)
    expect(HERO_TEXT.detailLabel).toContain(HERO_TEXT.detail)
  })
})

describe('"지금 확인할 것" rows', () => {
  it('are one sentence each with a next step a beginner can take', () => {
    for (const row of allRows) {
      expect(text(row).length, text(row)).toBeGreaterThan(10)
      expect(row.next.label.length).toBeGreaterThan(2)
      expect(row.next.to).toMatch(/^\//)
      if (row.more) expect(row.more.to).toMatch(/^\//)
    }
  })

  it('name the holdings under the stop line, biggest first, and open the biggest one', () => {
    const one = stopAttentionItem([h('AAA', 10)], mine)!
    expect(one.tone).toBe('warn')
    expect(text(one)).toBe('1종목이 내 손절선 아래로 내려왔어요: AAA')
    expect(one.sentence).toContainEqual({ term: 'stop-loss-line' })
    expect(one.next).toEqual({ to: '/assets/AAA', label: 'AAA 화면에서 보기' })
    expect(one.more).toEqual({ to: '/rules', label: '내 규칙 점검' })
    expect(one.pick).toBeUndefined()
    const five = stopAttentionItem([h('AAA', 5), h('BBB-USD', 20), h('CCC', 1), h('DDD', 2), h('EEE', 3)], mine)!
    expect(text(five)).toBe('5종목이 내 손절선 아래로 내려왔어요: BBB · AAA · EEE · DDD 외 1종목')
    expect(five.next).toEqual({ to: '/assets/BBB-USD', label: 'BBB 화면에서 보기' })
    expect(stopAttentionItem([])).toBeUndefined()
  })

  it('never say "내" or "내가 정한" before a standard was chosen, and offer to choose one', () => {
    const stop = stopAttentionItem([h('AAA', 10)], dflt)!
    expect(text(stop)).toBe('1종목이 기본 기준의 손절선 아래로 내려왔어요: AAA')
    expect(stop.pick).toEqual({ to: '/my-standard', label: '내 기준 고르기' })
    const cap = coachAttentionItem([violation({})], dflt)!
    expect(text(cap)).toBe('AAA 비중이 전체의 27%예요. 기본 기준(보통)은 한 종목 최대 비중 20%예요.')
    expect(cap.pick).toEqual({ to: '/my-standard', label: '내 기준 고르기' })
    const cls = coachAttentionItem([violation({ code: 'class_drift', subject: 'stock', value: 90, limit: 70 })], dflt)!
    expect(text(cls)).toBe('주식이 전체의 90%예요. 기본 기준(보통)의 주식 목표는 70%예요.')
    expect(cls.next).toEqual({ to: '/my-standard', label: '내 기준 고르기' })
    const trend = trendAttentionItem([{ label: '60일 평균 아래', items: [h('AAA', 5)] }], dflt)!
    expect(text(trend)).toBe('60일 평균 아래 1종목: AAA. 기본 기준(보통)의 추세 조건에 걸렸어요.')
    for (const row of [stop, cap, cls, trend]) expect(text(row)).not.toMatch(/내 |내가 정한/)
    // Unknown (still loading): no owner at all rather than a guess.
    expect(text(stopAttentionItem([h('AAA', 10)])!)).toBe('1종목이 손절선 아래로 내려왔어요: AAA')
  })

  it('keep trend-only reviews neutral, in the words of their chips, with the names', () => {
    const row = trendAttentionItem([
      { label: '60일 평균 아래', items: [h('AAA', 5), h('BBB', 9)] },
      { label: '고점에서 내려옴', items: [h('CCC', 1)] },
    ], mine)!
    expect(row.tone).toBe('neutral')
    expect(text(row)).toBe('60일 평균 아래 2종목: BBB · AAA / 고점에서 내려옴 1종목: CCC. 내가 정한 추세 조건에 걸렸어요.')
    expect(trendAttentionItem([{ label: '60일 평균 아래', items: [] }])).toBeUndefined()
  })

  it('name the symbol furthest over its cap with my own limit as a term, and open its page', () => {
    const row = coachAttentionItem([
      violation({ subject: 'BBB', value: 22, limit: 20 }),
      violation({ subject: 'AAA', value: 27.04, limit: 20 }),
      violation({ code: 'crypto_over_cap', subject: 'crypto', value: 45, limit: 30 }),
      violation({ code: 'cash_missing', severity: 'info' }),
    ], mine)!
    expect(text(row)).toBe('AAA 비중이 전체의 27%예요. 내 기준은 한 종목 최대 비중 20%예요. 이 밖에 2건 더 있어요.')
    expect(row.sentence).toContainEqual({ term: 'max-single-weight' })
    expect(row.next).toEqual({ to: '/assets/AAA', label: 'AAA 화면에서 보기' })
    expect(row.more).toEqual({ to: '/coach', label: '포트폴리오 코치' })
  })

  it('word the other lines past my policy with their own figures, never "%포인트"', () => {
    const [crypto, cls, risk, fall] = allRows.slice(6, 10)
    expect(text(crypto)).toBe('코인 전체가 전체의 45%예요. 내 기준은 코인 전체 최대 30%예요.')
    expect(text(cls)).toBe('주식이 전체의 90%예요. 내가 정한 주식 목표는 70%예요.')
    expect(text(risk)).toBe('가진 종목이 모두 손절선까지 내려가면 전체의 12.5%를 잃어요. 내 기준은 최대 10%예요.')
    expect(text(fall)).toContain('견딜 수 있는 하락 30%보다 커요.')
    for (const row of [crypto, cls, fall]) expect(row.next).toEqual({ to: '/my-standard', label: '내 기준 보기' })
    for (const row of allRows) expect(text(row)).not.toMatch(/포인트/)
  })

  it('name the suspicious costs and the first thing of the week', () => {
    expect(text(suspiciousCostAttention([h('AAA', 1), h('BBB', 5)])!)).toBe(
      '평균단가가 이상해 보이는 종목이 2개 있어요: BBB · AAA. 사진에서 값을 잘못 읽었을 수 있어요.',
    )
    expect(text(learnAttentionItem([{ title_ko: 'AAA 실적 발표' }, { title_ko: '휴장일' }])!)).toBe('이번 주에 볼 것 2개: AAA 실적 발표 외 1개.')
    expect(namesPhrase([h('AAA', 1)])).toBe('AAA')
  })

  it('are absent with nothing to count', () => {
    expect(pendingActionsAttention(0)).toBeUndefined()
    expect(suspiciousCostAttention([])).toBeUndefined()
    expect(coachAttentionItem([], mine)).toBeUndefined()
    expect(coachAttentionItem([violation({ severity: 'info' })], mine)).toBeUndefined()
    expect(learnAttentionItem([])).toBeUndefined()
  })

  it('keep at most three, amber ones first', () => {
    expect(ATTENTION_MAX).toBe(3)
    const picked = pickAttention([
      learnAttentionItem([{ title_ko: '휴장일' }]),
      undefined,
      pendingActionsAttention(1),
      coachAttentionItem([violation({})], mine),
      suspiciousCostAttention([h('AAA', 1)]),
    ])
    expect(picked.map((r) => r.key)).toEqual(['actions', 'coach', 'cost'])
    expect(pickAttention([learnAttentionItem([{ title_ko: '휴장일' }]), undefined]).map((r) => r.key)).toEqual(['learn'])
    expect(pickAttention([])).toEqual([])
  })

  it('do not nag about settings: no policy or cash rows', () => {
    expect(SETUP_NAG_KINDS).toEqual(['policy_unset', 'cash_missing', 'cash_stale'])
    for (const row of allRows) expect(text(row)).not.toMatch(/미설정|현금 미입력/)
  })
})
