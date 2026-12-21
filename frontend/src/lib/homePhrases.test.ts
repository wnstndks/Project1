import { describe, expect, it } from 'vitest'

import {
  ATTENTION_MAX,
  ATTENTION_TITLE_KO,
  attentionMoreToggle,
  capDetail,
  CHANGE_STANDARD,
  coachAttentionItem,
  ENTRY_LINK_KO,
  entriesToggle,
  lessonLinkLabel,
  stopEntryDetail,
  trendEntryDetail,
  trendEntryLines,
  HERO_TEXT,
  HISTORY_TEXT,
  HOLDINGS_TEXT,
  IMPORTED_NOTE_TEXT,
  namesPhrase,
  pendingActionsAttention,
  pickAttention,
  PORTFOLIO_PATH,
  START_LINKS,
  START_TEXT,
  stopAttentionItem,
  suspiciousCostAttention,
  trendAttentionItem,
  WEEK_ATTENTION_KINDS,
  weekAttentionItems,
  type AttentionItem,
  type AttentionViolation,
  type WeekItem,
} from './home'
import { ANALYSIS_TEXT } from './analysis'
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

/** The server's week items (`/api/learn/week`), synthetic; "today" is a Tuesday, 2026-12-01. */
const TODAY = new Date('2026-12-01T00:00:00')
const week: WeekItem[] = [
  { kind: 'earnings', title_ko: 'BBB 실적 발표 예정일', date: '2026-12-04', symbol: 'BBB', lesson_id: 'earnings-week' },
  { kind: 'earnings', title_ko: 'AAA 실적 발표 예정일', date: '2026-12-03', symbol: 'AAA', lesson_id: 'earnings-week' },
  { kind: 'ex_dividend', title_ko: 'CCC 배당락일', date: '2026-12-02', symbol: 'CCC', lesson_id: 'ex-dividend-date' },
  { kind: 'market_closure', title_ko: '미국 휴장', date: '2026-12-25', lesson_id: 'crypto-specifics' },
  { kind: 'rule_near_cut', title_ko: 'AAA 손절선까지 3.0%', symbol: 'AAA' },
  { kind: 'rule_near_cut', title_ko: 'BBB-USD 손절선까지 1.0%', symbol: 'BBB-USD' },
  { kind: 'near_cap', title_ko: 'CCC 비중 19.0% · 한 종목 최대 비중 20%', symbol: 'CCC' },
  { kind: 'kill_switch', title_ko: '킬스위치가 켜져 있어요', detail_ko: '한도를 넘어 모의투자 주문이 멈춰 있어요.' },
  { kind: 'events_stale', title_ko: '2종목 일정을 최신으로 못 받았어요' },
]
const weekRows = (std: StandardState) => weekAttentionItems(week, std, TODAY)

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
  ...weekRows(mine),
  // The same rows before any standard was chosen.
  stopAttentionItem([h('AAA', 10)], dflt)!,
  coachAttentionItem([violation({})], dflt)!,
  coachAttentionItem([violation({ code: 'class_drift', subject: 'stock', value: 90, limit: 70 })], dflt)!,
  ...weekRows(dflt),
]
const text = (row: AttentionItem) => segmentsText(row.sentence)

describe('home wording', () => {
  const sentences = [
    ATTENTION_TITLE_KO,
    ENTRY_LINK_KO,
    CHANGE_STANDARD.label,
    entriesToggle(3, false),
    entriesToggle(3, true),
    lessonLinkLabel('실적 발표 주간'),
    lessonLinkLabel(undefined),
    ...Object.values(HERO_TEXT),
    ...Object.values(HOLDINGS_TEXT),
    ...Object.values(START_TEXT),
    ...Object.values(HISTORY_TEXT),
    ...Object.values(IMPORTED_NOTE_TEXT),
    attentionMoreToggle(3, false),
    attentionMoreToggle(3, true),
    ...allRows.flatMap((r) => [
      text(r),
      r.next?.label ?? '',
      r.more?.label ?? '',
      r.pick?.label ?? '',
      ...(r.entries ?? []).flatMap((e) => [e.name, e.detail ?? '', e.linkLabel]),
    ]),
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
    expect(HERO_TEXT.detailLabel).toBe(ANALYSIS_TEXT.title)
    expect(HERO_TEXT.detailLabel).toBe('내 돈 자세히')
    expect(HERO_TEXT.detailLabel).toContain(HERO_TEXT.detail)
  })
})

describe('"지금 확인할 것" rows', () => {
  it('are one sentence each with a way on a beginner can take, every link named after where it goes', () => {
    for (const row of allRows) {
      expect(text(row).length, text(row)).toBeGreaterThan(10)
      // Only a failed calendar update has nothing to open.
      if (row.key === 'events_stale') continue
      expect(row.next !== undefined || (row.entries?.length ?? 0) > 0, row.key).toBe(true)
      for (const link of [row.next, row.more, row.pick].filter((l) => l !== undefined)) {
        expect(link!.label.length).toBeGreaterThan(2)
        expect(link!.to).toMatch(/^\//)
        // ISSUE-098: no bare "자세히" that goes somewhere different on each row.
        expect(link!.label, row.key).not.toMatch(/자세히/)
      }
      for (const e of row.entries ?? []) {
        expect(e.to).toMatch(/^\//)
        expect(e.linkLabel).toMatch(/보기|바꾸기/)
      }
    }
  })

  it('name the holdings under the stop line, biggest first, and open each one in place (ISSUE-098)', () => {
    const one = stopAttentionItem([h('AAA', 10)], mine)!
    expect(one.tone).toBe('warn')
    expect(text(one)).toBe('1종목이 내 손절선 아래로 내려왔어요: AAA')
    expect(one.sentence).toContainEqual({ term: 'stop-loss-line' })
    expect(one.entries).toEqual([{ key: 'AAA', name: 'AAA', detail: undefined, to: '/assets/AAA', linkLabel: '종목 보기' }])
    expect(one.next).toBeUndefined()
    // The second link is "기준 바꾸기", named after its page's job.
    expect(one.more).toEqual({ to: '/my-standard', label: '기준 바꾸기' })
    expect(one.pick).toBeUndefined()
    const five = stopAttentionItem([h('AAA', 5), { ...h('BBB-USD', 20), detail: '현재가 $1.00 · 손절선 $2.00' }, h('CCC', 1), h('DDD', 2), h('EEE', 3)], mine)!
    expect(text(five)).toBe('5종목이 내 손절선 아래로 내려왔어요: BBB · AAA · EEE · DDD 외 1종목')
    // Every one of them, the "외 1종목" too, is a line.
    expect(five.entries!.map((e) => e.name)).toEqual(['BBB', 'AAA', 'EEE', 'DDD', 'CCC'])
    expect(five.entries![0]).toMatchObject({ to: '/assets/BBB-USD', detail: '현재가 $1.00 · 손절선 $2.00' })
    expect(stopAttentionItem([])).toBeUndefined()
  })

  it('word the figures of a line with their names, from the server values', () => {
    const check = { currency: 'USD', price: 90, levels: { cut_price: 92, trailing_high: 112.5, ma_long: 95 }, rule: { ma_long: 60 } }
    expect(stopEntryDetail(check)).toBe('현재가 $90.00 · 손절선 $92.00')
    expect(stopEntryDetail({ ...check, currency: 'KRW', price: 90000, levels: { cut_price: 92000 } })).toBe('현재가 90,000원 · 손절선 92,000원')
    expect(trendEntryDetail(check)).toBe('현재가 $90.00')
    // Each fired condition with its own figures (ISSUE-118).
    const high = '최근 고점 기준: 최근 60거래일 중 가장 높았던 값 $112.50보다 20.0% 내려왔어요(손절선 −15%)'
    expect(trendEntryLines({ ...check, triggers: [{ code: 'below_ma' }] })).toEqual(['60일 평균 가격 $95.00'])
    expect(trendEntryLines({ ...check, triggers: [{ code: 'trailing_stop', detail: high }] })).toEqual([high])
    expect(trendEntryLines({ ...check, triggers: [{ code: 'trailing_stop' }] })).toEqual(['최근 고점 $112.50'])
    expect(trendEntryLines({ ...check, triggers: [{ code: 'trailing_stop', detail: high }, { code: 'below_ma' }] })).toEqual([high, '60일 평균 가격 $95.00'])
    expect(trendEntryLines({ ...check, levels: { cut_price: 92, ma_long: null }, triggers: [{ code: 'below_ma' }] })).toEqual([])
    expect(capDetail(27.04, 20)).toBe('지금 27% · 최대 20%')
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
    expect(cls.pick).toEqual({ to: '/my-standard', label: '내 기준 고르기' })
    expect(cls.more).toBeUndefined()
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
    // Each line past the policy opens in place, the symbols over their cap with "지금 · 최대".
    expect(row.entries!.map((e) => [e.name, e.detail, e.to])).toEqual([
      ['AAA', '지금 27% · 최대 20%', '/assets/AAA'],
      ['BBB', '지금 22% · 최대 20%', '/assets/BBB'],
      ['코인 전체', '지금 45% · 최대 30%', '/portfolio?tab=composition'],
    ])
    expect(row.more).toEqual({ to: '/my-standard', label: '기준 바꾸기' })
  })

  it('open every trend-only holding in place, and never a page that is gone (plan N)', () => {
    const row = trendAttentionItem([{ label: '60일 평균 아래', items: [h('AAA', 5), h('BBB', 9)] }], mine)!
    expect(row.entries!.map((e) => [e.name, e.detail, e.to])).toEqual([
      ['BBB', '60일 평균 아래', '/assets/BBB'],
      ['AAA', '60일 평균 아래', '/assets/AAA'],
    ])
    // Before a standard was chosen the pick link goes to "내 기준"; no second link to the same page.
    expect(stopAttentionItem([h('AAA', 10)], dflt)!.more).toBeUndefined()
    for (const r of allRows) {
      for (const link of [r.next, r.more, r.pick, ...(r.entries ?? [])]) expect(link?.to ?? '', r.key).not.toMatch(/^\/(rules|coach)\b/)
      if (r.more && r.next) expect(r.more.to, r.key).not.toBe(r.next.to)
      if (r.more && r.pick) expect(r.more.to, r.key).not.toBe(r.pick.to)
      if (r.more) for (const e of r.entries ?? []) expect(e.to, r.key).not.toBe(r.more.to)
    }
  })

  it('word the other lines past my policy with their own figures, never "%포인트"', () => {
    const [crypto, cls, risk, fall] = allRows.slice(6, 10)
    expect(text(crypto)).toBe('코인 전체가 전체의 45%예요. 내 기준은 코인 전체 최대 30%예요.')
    expect(text(cls)).toBe('주식이 전체의 90%예요. 내가 정한 주식 목표는 70%예요.')
    expect(text(risk)).toBe('가진 종목이 모두 손절선까지 내려가면 전체의 12.5%를 잃어요. 내 기준은 최대 10%예요.')
    expect(text(fall)).toContain('견딜 수 있는 하락 30%보다 커요.')
    // A single line: named and linked where its figure is shown; its figures are the sentence's.
    expect(crypto.entries).toEqual([{ key: 'crypto', name: '코인 전체', detail: undefined, to: '/portfolio?tab=composition', linkLabel: '구성 보기' }])
    expect(cls.entries![0]).toMatchObject({ name: '주식 비중', to: '/portfolio?tab=composition' })
    expect(risk.entries![0]).toMatchObject({ to: '/my-standard', linkLabel: '기준 바꾸기' })
    expect(fall.entries![0]).toMatchObject({ to: '/portfolio?tab=swing', linkLabel: '흔들림 보기' })
    for (const row of [crypto, cls, fall]) expect(row.more).toEqual({ to: '/my-standard', label: '기준 바꾸기' })
    // Its one line already opens "내 기준": no second link to the same page.
    expect(risk.more).toBeUndefined()
    for (const row of allRows) expect(text(row)).not.toMatch(/포인트/)
  })

  it('say the stop-line total leaves out holdings already under their stop lines (ISSUE-114)', () => {
    const total = violation({ code: 'total_risk_over_cap', subject: null, value: 12.5, limit: 10 })
    expect(text(coachAttentionItem([total], mine, { leftOut: 2 })!)).toBe(
      '손절선 아래 2종목은 빼고, 나머지가 모두 손절선까지 내려가면 전체의 12.5%를 잃어요. 내 기준은 최대 10%예요.',
    )
    // Beside another line it is named in place, with the same words first.
    const both = coachAttentionItem([violation({}), total], mine, { leftOut: 2 })!
    expect(both.entries!.find((e) => e.key === 'total-risk')?.detail).toBe('손절선 아래 2종목은 빼고 · 잃는 몫 12.5% · 최대 10%')
  })

  it('name the whole a weight is a share of once cash is written down (ISSUE-123)', () => {
    expect(capDetail(16.7, 20, true)).toBe('현금까지 넣은 전체의 16.7% · 최대 20%')
    const cap = violation({ subject: 'AAA', value: 27, limit: 20 })
    const coins = violation({ code: 'crypto_over_cap', subject: 'crypto', value: 45, limit: 30 })
    expect(text(coachAttentionItem([cap], mine, { withCash: true })!)).toContain('AAA 비중이 현금까지 넣은 전체의 27%예요.')
    expect(text(coachAttentionItem([coins], mine, { withCash: true })!)).toContain('코인 전체가 현금까지 넣은 전체의 45%예요.')
    expect(coachAttentionItem([cap, coins], mine, { withCash: true })!.entries!.map((e) => e.detail)).toEqual([
      '현금까지 넣은 전체의 27% · 최대 20%',
      '현금까지 넣은 전체의 45% · 최대 30%',
    ])
  })

  it('name the holdings alone where the cash is not counted: the stop total, and classes with no cash target (ISSUE-125)', () => {
    const cls = violation({ code: 'class_drift', subject: 'stock', value: 90, limit: 70 })
    const total = violation({ code: 'total_risk_over_cap', subject: null, value: 12.5, limit: 10 })
    expect(text(coachAttentionItem([total], mine, { withCash: true })!)).toBe(
      '가진 종목이 모두 손절선까지 내려가면 현금을 뺀 가진 종목의 12.5%를 잃어요. 내 기준은 최대 10%예요.',
    )
    expect(text(coachAttentionItem([cls], mine, { withCash: true })!)).toBe('가진 종목 안에서 주식이 90%예요. 내가 정한 주식 목표는 70%예요.')
    expect(text(coachAttentionItem([cls], mine, { withCash: true, cashTarget: true })!)).toBe(
      '주식이 현금까지 넣은 전체의 90%예요. 내가 정한 주식 목표는 70%예요.',
    )
    expect(coachAttentionItem([cls, total], mine, { withCash: true })!.entries!.map((e) => e.detail)).toEqual([
      '가진 종목 안에서 90% · 목표 70%',
      '현금을 뺀 가진 종목의 12.5% · 최대 10%',
    ])
    // Without cash written down the words stay as they were, cash target or not.
    expect(text(coachAttentionItem([cls], mine, { cashTarget: true })!)).toContain('주식이 전체의 90%예요.')
  })

  it('name the suspicious costs', () => {
    expect(text(suspiciousCostAttention([h('AAA', 1), h('BBB', 5)])!)).toBe(
      '평균단가가 이상해 보이는 종목이 2개 있어요: BBB · AAA. 사진에서 값을 잘못 읽었을 수 있어요.',
    )
    expect(namesPhrase([h('AAA', 1)])).toBe('AAA')
  })

  it('are absent with nothing to count', () => {
    expect(pendingActionsAttention(0)).toBeUndefined()
    expect(suspiciousCostAttention([])).toBeUndefined()
    expect(coachAttentionItem([], mine)).toBeUndefined()
    expect(coachAttentionItem([violation({ severity: 'info' })], mine)).toBeUndefined()
    expect(weekAttentionItems([], mine, TODAY)).toEqual([])
  })

  it('show four, amber ones first, and fold the rest under "더 보기"', () => {
    expect(ATTENTION_MAX).toBe(4)
    const picked = pickAttention([
      weekAttentionItems([week[3]], mine, TODAY)[0],
      undefined,
      pendingActionsAttention(1),
      coachAttentionItem([violation({})], mine),
      suspiciousCostAttention([h('AAA', 1)]),
    ])
    expect(picked.map((r) => r.key)).toEqual(['actions', 'coach', 'cost', 'closure'])
    expect(pickAttention([])).toEqual([])
    expect(attentionMoreToggle(3, false)).toBe('더 보기 (3개)')
    expect(attentionMoreToggle(3, true)).toBe('접기')
  })

  it('do not nag about settings, and do not take twice what home already counts', () => {
    // Settings reminders and the week kinds that repeat a home row (triggered rule = stop/trend,
    // suspicious trade = cost, pending action = actions) are not taken from the week.
    for (const kind of ['policy_unset', 'cash_missing', 'cash_stale', 'rule_triggered', 'suspicious_trade', 'pending_action', 'rule_near_add']) {
      expect(WEEK_ATTENTION_KINDS, kind).not.toContain(kind)
    }
    for (const row of allRows) expect(text(row)).not.toMatch(/미설정|현금 미입력/)
  })
})

describe('"지금 확인할 것" rows from the week (moved from the study page, plan N)', () => {
  const byKey = (std: StandardState) => new Map(weekRows(std).map((r) => [r.key, r]))

  it('are one row per kind, the kill switch amber and the rest neutral, in a fixed order', () => {
    const rows = weekRows(mine)
    expect(rows.map((r) => r.key)).toEqual(['kill', 'earnings', 'ex_dividend', 'closure', 'near_cut', 'near_cap', 'events_stale'])
    expect(rows.map((r) => r.tone)).toEqual(['warn', 'neutral', 'neutral', 'neutral', 'neutral', 'neutral', 'neutral'])
    expect(rows[0].next).toEqual({ to: '/my-standard', label: '내 기준에서 보기' })
  })

  it('name the holdings with their dates, earliest first, and open the first one', () => {
    const rows = byKey(mine)
    expect(text(rows.get('earnings')!)).toBe('이번 주 실적 발표가 있어요: AAA 12월 3일 (목) · BBB 12월 4일 (금).')
    // Each holding opens in place with its date; the lesson link names the lesson.
    expect(rows.get('earnings')!.entries!.map((e) => [e.name, e.detail, e.to])).toEqual([
      ['AAA', '12월 3일 (목)', '/assets/AAA'],
      ['BBB', '12월 4일 (금)', '/assets/BBB'],
    ])
    expect(rows.get('earnings')!.next).toEqual({ to: '/learn/earnings-week', label: '관련 강의 보기' })
    expect(text(rows.get('ex_dividend')!)).toBe('이번 주 배당락일이 있어요: CCC 12월 2일 (수). 그 전날까지 가진 수량에 배당이 붙어요.')
    expect(text(rows.get('closure')!)).toBe('이번 주 미국 시장 일정: 12월 25일 (금) 미국 휴장. 코인은 쉬지 않아요.')
    expect(rows.get('closure')!.next).toEqual({ to: '/learn/crypto-specifics', label: '관련 강의 보기' })
    expect(rows.get('events_stale')!.next).toBeUndefined()
    const titled = weekAttentionItems(week, mine, TODAY, { lessonTitle: (id) => (id === 'earnings-week' ? '실적 발표 주간' : undefined) })
    expect(titled.find((r) => r.key === 'earnings')!.next!.label).toBe('실적 발표 주간 강의 보기')
  })

  it('put the figures home knows on the lines near a line', () => {
    const rows = new Map(
      weekAttentionItems(week, mine, TODAY, {
        stopDetail: new Map([['AAA', '현재가 $90.00 · 손절선 $88.00']]),
        capDetail: new Map([['CCC', capDetail(19, 20)]]),
      }).map((r) => [r.key, r]),
    )
    expect(rows.get('near_cut')!.entries!.map((e) => [e.name, e.detail])).toEqual([
      ['AAA', '현재가 $90.00 · 손절선 $88.00'],
      ['BBB', undefined],
    ])
    expect(rows.get('near_cap')!.entries![0]).toMatchObject({ name: 'CCC', detail: '지금 19% · 최대 20%', to: '/assets/CCC' })
  })

  it('say whose stop line only once a standard was chosen', () => {
    expect(text(byKey(mine).get('near_cut')!)).toBe('내 손절선에 가까운 종목 2개: AAA · BBB')
    expect(byKey(mine).get('near_cut')!.pick).toBeUndefined()
    const dfltRow = byKey(dflt).get('near_cut')!
    expect(text(dfltRow)).toBe('기본 기준의 손절선에 가까운 종목 2개: AAA · BBB')
    expect(dfltRow.pick).toEqual({ to: '/my-standard', label: '내 기준 고르기' })
    expect(text(byKey(dflt).get('near_cap')!)).toBe('한 종목 최대 비중에 가까운 종목 1개: CCC. 더 사면 넘을 수 있어요.')
    for (const row of weekRows(dflt)) expect(text(row)).not.toMatch(/내 손절선|내가 정한/)
  })
})
