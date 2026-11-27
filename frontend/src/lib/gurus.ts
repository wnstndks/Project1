/**
 * Pure helpers for the well-known-investor screens (Compare page, CompareCard, GuruHolders).
 * The backend does the overlap join; this file only words and filters its result.
 */
import type { Guru, GuruCompare } from '../api/client'

/** Short names for one-line summaries ("버핏 3개"); ARK is named as a fund, not a person. */
const SHORT_NAME: Record<string, string> = {
  'cathie-wood': '캐시 우드(ARK)',
  'warren-buffett': '버핏',
  'michael-burry': '버리',
  'bill-ackman': '애크먼',
  'stanley-druckenmiller': '드러켄밀러',
  'ray-dalio': '달리오',
  'david-tepper': '테퍼',
  // Keys are the backend's guru ids (app/data/gurus.py); institutions keep a short institution name.
  'george-soros': '소로스',
  'carl-icahn': '아이칸',
  'howard-marks': '하워드 막스',
  'seth-klarman': '클라먼',
  'li-lu': '리 루',
  'gates-foundation': '게이츠 재단',
  'mohnish-pabrai': '파브라이',
  'terry-smith': '테리 스미스',
  'dan-loeb': '댄 롭',
  'national-pension-service': '국민연금',
  'norges-bank': '노르웨이 국부펀드',
}

export const shortName = (g: Pick<Guru, 'id' | 'name_ko'>) => SHORT_NAME[g.id] ?? g.name_ko

export const sourceLabel = (source: Guru['source']) =>
  source === 'ark' ? 'ARK 일일 공개' : 'SEC 13F 분기 보고'

/**
 * The backend's marker for 13F investors it cannot fetch without a SEC User-Agent (its error names
 * the setting). Only matched here, never shown: the screen says `SEC_SETUP_KO` instead (ISSUE-077).
 */
export const needsSecUserAgent = (g: Pick<Guru, 'error'>) => g.error?.includes('SEC_USER_AGENT') === true

/** What the screen says instead of the setting's name when the 13F investors cannot be fetched. */
export const SEC_SETUP_KO =
  '유명 투자자 공시(SEC 13F)를 받으려면 이 PC에서 설정이 하나 필요해요. 설정하면 버핏 등 13F 투자자도 비교할 수 있어요.'

/** Investors whose snapshot is usable: loaded without an error (stale data still counts). */
export const isLoaded = (g: Pick<Guru, 'synced_at' | 'error' | 'holdings_count'>) =>
  g.synced_at !== null && g.error === null && g.holdings_count > 0

export type OverlapCount = { id: string; name: string; count: number }

/** Investors who hold at least one of my tickers, most overlaps first, at most `limit`. */
export function overlapCounts(gurus: GuruCompare[], limit = 3): OverlapCount[] {
  return gurus
    .filter((g) => g.overlaps.length > 0)
    .map((g) => ({ id: g.guru.id, name: shortName(g.guru), count: g.overlaps.length }))
    .sort((a, b) => b.count - a.count)
    .slice(0, limit)
}

/** "캐시 우드(ARK)와 겹치는 종목 2개 · 버핏 1개" */
export function overlapSentence(counts: OverlapCount[]): string {
  if (counts.length === 0) return ''
  const [first, ...rest] = counts
  return [`${first.name}와 겹치는 종목 ${first.count}개`, ...rest.map((c) => `${c.name} ${c.count}개`)].join(' · ')
}

export type Holder = { id: string; name: string; weightPct: number; source: Guru['source'] }

/** Investors holding `symbol`, their weight in it, largest first. Compare rows are my holdings only. */
export function holdersOf(gurus: GuruCompare[], symbol: string): Holder[] {
  const key = symbol.toUpperCase()
  const out: Holder[] = []
  for (const g of gurus) {
    const row = g.overlaps.find((o) => o.symbol.toUpperCase() === key)
    if (row) out.push({ id: g.guru.id, name: shortName(g.guru), weightPct: row.guru_weight_pct, source: g.guru.source })
  }
  return out.sort((a, b) => b.weightPct - a.weightPct)
}

/** "캐시 우드(ARK 2.1%) · 버핏(0.4%)" */
export function holdersSentence(holders: Holder[]): string {
  return holders
    .map((h) => `${h.name.replace(/\(ARK\)$/, '')}(${h.source === 'ark' ? 'ARK ' : ''}${h.weightPct.toFixed(1)}%)`)
    .join(' · ')
}

/** Percent for the overlap bars: one decimal, no sign. */
export const pct = (v: number) => `${v.toFixed(1)}%`
