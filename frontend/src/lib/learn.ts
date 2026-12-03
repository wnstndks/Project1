/**
 * Wording for the learn coach (DECISIONS.md D-034): evidence from my own trade log, what to
 * check this week, and the study material behind each concept.
 *
 * Wording rules, enforced by `learnPhrases.test.ts` with the same regexes as the backend:
 * - never `추천|사세요|파세요|오를|예상 수익|수익(을|이)?\s?보장(?!하지 않)|반드시|확실히|무조건|틀림없이`
 *   ("수익을 보장하지 않습니다" is the honesty line and is allowed);
 * - never grade the person: no `실력|점수|등급|레벨`; habit levels are the strength of evidence
 *   (뚜렷함 / 조금 보임 / 걸린 것 없음 / 기록 부족) and every evidence line carries its sample;
 * - evidence and lessons get no gain/loss colour and no ▲▼: nothing here is a result.
 * Nothing here computes evidence: every figure comes from `/api/learn/*` as it is.
 */
import type {
  LearnEvidenceLine,
  LearnLevel,
  LearnSeverity,
  LearnSkill,
  LearnSkills,
  LearnWatchItem,
  LearnWeek,
  LessonDetail,
  LessonList,
  LessonProgress,
  LessonSummary,
} from '../api/client'
import { windowSpanPhrase } from './coach'
import { displaySymbol, formatDate } from './format'

/** Same regexes as `backend/app/learn/model.py` (BANNED_PATTERN, GRADE_PATTERN). */
export const BANNED_WORDS_RE = /추천|사세요|파세요|오를|예상 수익|수익(을|이)?\s?보장(?!하지 않)|반드시|확실히|무조건|틀림없이/
export const GRADE_WORDS_RE = /실력|점수|등급|레벨/

/** The "not advice" line is the app frame's footer, once per screen. */
export const LEARN_INTRO_KO =
  '내 거래 기록에서 보이는 습관, 이번 주에 확인할 것, 그 개념의 공부 자료를 모았어요. 예측이나 종목 고르기가 아니에요.'
export const LEARN_HONESTY_KO = '공부는 판단의 질을 높이지만 수익을 보장하지 않습니다.'
/** The "투자 조언이 아닙니다" sentence is the app frame's footer (`NAV_TEXT.footer`), under every page,
 *  so this line does not repeat it. */
export const LEARN_FOOTER_KO = '공부 자료는 일반 원칙이며, 내 상황에 맞는지는 스스로 판단합니다.'
export const FIRST_TOPICS_NOTE_KO = '내 기록에서 걸린 항목이 많은 순서예요. 읽는 순서일 뿐, 무엇을 사고팔지와는 관계없어요.'
/** Said only when the skills answer arrived and the record is empty (ISSUE-084). */
export const FIRST_TOPICS_DEFAULT_NOTE_KO = '거래 기록이 없어 기초부터 순서대로 보여 드려요.'
/** The record is there, but no habit showed up enough to pick topics from it. */
export const FIRST_TOPICS_NOTHING_SEEN_KO = '내 기록에서 뚜렷하게 걸린 습관이 없어 기초부터 순서대로 보여 드려요.'
/** The record could not be read (the habits card says so); the basics are shown meanwhile. */
export const FIRST_TOPICS_UNREAD_KO = '내 기록을 읽지 못해 우선 기초부터 순서대로 보여 드려요.'

/**
 * The note above "먼저 볼 주제" (ISSUE-084): never "거래 기록이 없어" unless the record was read
 * and is empty. `null` while the record is still loading (the card waits).
 */
export function firstTopicsNote(
  skills: { empty: boolean; first_topics_source: string; first_topics: readonly string[] } | undefined,
  failed: boolean,
): string | null {
  if (skills) {
    if (skills.first_topics_source === 'ranking' && skills.first_topics.length > 0) return FIRST_TOPICS_NOTE_KO
    return skills.empty ? FIRST_TOPICS_DEFAULT_NOTE_KO : FIRST_TOPICS_NOTHING_SEEN_KO
  }
  return failed ? FIRST_TOPICS_UNREAD_KO : null
}
export const NO_RECORD_EXAMPLE_KO = '내 기록에서 걸린 거래가 없어 일반 예시를 보여 드려요.'
export const EMPTY_WEEK_KO = '이번 주에 확인할 항목이 없어요.'
export const EXTERNAL_LINK_NOTE_KO = '외부 링크는 새 탭에서 열리며 내용은 각 기관의 책임입니다.'
export const EVIDENCE_NOTE_KO = '내 거래 기록에서 집계한 증거이며, 예측이나 신호가 아닙니다.'
export const LEARN_CARD_NOTE_KO = '내 기록으로 고른 읽는 순서예요.'

export const LEVEL_LABELS_KO: Record<LearnLevel, string> = {
  strong: '뚜렷함',
  some: '조금 보임',
  none: '걸린 것 없음',
  insufficient: '기록 부족',
}

/** Chip tone per level; the text always carries the level too. Red means a gain in this app, so the
 *  strongest level uses the amber "needs a look" tone instead. */
export const LEVEL_TONE: Record<LearnLevel, string> = {
  strong: 'bg-warn-soft text-warn',
  // Neutral, not the accent blue (that blue is also the loss colour): three steps of ink on the same
  // grey fill, darkest for "조금 보임", muted for "기록 부족". The label always says which.
  some: 'bg-fill text-ink',
  none: 'bg-fill text-ink-2',
  insufficient: 'bg-fill text-muted',
}

/** Habit labels (mirror of `strategy/skills.SKILL_LABELS_KO`) for chips drawn from a lesson's
 *  `skill_codes` before the evidence has loaded. */
export const SKILL_LABELS_KO: Record<string, string> = {
  concentration: '한 곳에 몰림',
  oversizing: '한 번에 크게 걸기',
  rule_breaking: '점검 기준 어기기',
  chasing: '급등 뒤 매수',
  loss_holding: '손실은 오래, 이익은 빨리',
  cost_blindness: '비용 무시',
  no_journal: '메모 없는 거래',
  short_holding: '짧은 보유·잦은 회전',
  class_drift: '목표 비중에서 벗어남',
}

export const LESSON_LEVEL_LABELS_KO: Record<string, string> = { basic: '기초', intermediate: '중급' }

export const SECTION_KIND_LABELS_KO: Record<string, string> = {
  fact: '사실',
  principle: '일반 원칙',
  app: '이 앱에서는',
}

export const WATCH_KIND_LABELS_KO: Record<string, string> = {
  kill_switch: '킬스위치',
  rule_triggered: '내 규칙에 걸림',
  suspicious_trade: '단가 확인',
  pending_action: '배당·분할 확인',
  earnings: '실적 발표',
  ex_dividend: '배당락',
  rule_near_cut: '손절선 가까움',
  rule_near_add: '추가 매수 가격 가까움',
  near_cap: '최대 비중 가까움',
  market_closure: '휴장·조기 폐장',
  events_stale: '일정 갱신 실패',
  cash_stale: '현금 기준일 지남',
}

/**
 * The kind chip of one week line. `standardSaved` is the week response's `standard_saved`
 * (`GET /api/coach/presets`' `saved`): until the user saves a standard, the rules are the
 * default's, so the chip says "기본 기준에 걸림", never "내 규칙" (D-040, ISSUE-081). The detail
 * sentence is the server's and follows the same flag.
 */
export function watchKindLabel(kind: string, standardSaved: boolean): string {
  if (kind === 'rule_triggered' && !standardSaved) return '기본 기준에 걸림'
  return WATCH_KIND_LABELS_KO[kind] ?? kind
}

export const SEVERITY_LABELS_KO: Record<LearnSeverity, string> = {
  now: '지금 확인',
  soon: '이번 주',
  setup: '준비',
}

/** Chip tone per severity; the label always says it. Amber, not red (red is a gain). */
export const SEVERITY_TONE: Record<LearnSeverity, string> = {
  now: 'bg-warn-soft text-warn',
  // Neutral, not the accent blue (the loss colour): darker ink for "이번 주", lighter for "준비".
  soon: 'bg-fill text-ink',
  setup: 'bg-fill text-ink-2',
}

// --- sentences ---------------------------------------------------------------------------------------

/**
 * `…문장 (12건)`: every evidence line keeps its own sample, short; what "(N건)" means is said once
 * in the section header (`SKILLS_HEADER_KO`). A line without a sample (a note) stays as it is.
 */
export function skillLine(l: Pick<LearnEvidenceLine, 'text_ko' | 'n'>): string {
  return l.n === null || l.n === undefined ? l.text_ko : `${l.text_ko} (${l.n}건)`
}

/** `…문장 · 표본 12건`: the long form, where no header explains "(N건)" (a lesson's "내 기록에서"). */
export function skillLineFull(l: Pick<LearnEvidenceLine, 'text_ko' | 'n'>): string {
  return l.n === null || l.n === undefined ? l.text_ko : `${l.text_ko} · 표본 ${l.n}건`
}

/** The window one habit's evidence covers; today-only habits (concentration, class drift) say so. */
export function skillWindowPhrase(s: Pick<LearnSkill, 'window_start' | 'window_end'>): string {
  return s.window_start ? windowSpanPhrase(s.window_start, s.window_end) : '오늘 기준'
}

/**
 * The habits section's one header line: the period most habits share and what "(N건)" means, so
 * the lines below do not repeat it.
 */
export function skillsHeaderPhrase(skills: Pick<LearnSkills, 'window_start' | 'window_end'>): string {
  return `기간은 따로 적지 않으면 ${windowSpanPhrase(skills.window_start, skills.window_end)}예요. 괄호 안 숫자는 그 줄을 센 거래 수(표본)예요.`
}

/**
 * The period beside one habit, only where it differs from the section's (today-only habits, the
 * whole record); undefined where it is the shared one already said in the header.
 */
export function skillWindowNote(
  s: Pick<LearnSkill, 'window_start' | 'window_end'>,
  skills: Pick<LearnSkills, 'window_start' | 'window_end'>,
): string | undefined {
  return s.window_start === skills.window_start && s.window_end === skills.window_end ? undefined : skillWindowPhrase(s)
}

/**
 * Habit notes the server repeats word for word under several habits (the import note under every
 * habit it leaves without trades), said once at the top of the section instead. A habit's note can
 * be several notes joined, so this works sentence by sentence: sentences found under two or more
 * habits are grouped by the set of habits that carry them, one top line per group. `count`: how
 * many habits; `allInsufficient`: every one of them is "기록 부족", so the top line can say so.
 * Sentences under one habit only stay on that habit (`ownSkillCaveat`).
 */
export type SharedSkillCaveat = { text: string; codes: string[]; count: number; allInsufficient: boolean }

/** A note cut into sentences: after `.`, or after a sentence-ending `요`/`다` followed by a space. */
export function caveatSentences(text: string): string[] {
  return text
    .split(/(?<=[.。]|[요다])\s+/)
    .map((s) => s.trim().replace(/[.。]$/, ''))
    .filter((s) => s.length > 0)
}

function sharedSentenceOwners(skills: readonly Pick<LearnSkill, 'code' | 'caveat_ko'>[]): Map<string, string[]> {
  const owners = new Map<string, string[]>()
  for (const s of skills) {
    if (!s.caveat_ko) continue
    for (const sentence of new Set(caveatSentences(s.caveat_ko))) owners.set(sentence, [...(owners.get(sentence) ?? []), s.code])
  }
  return new Map([...owners].filter(([, codes]) => codes.length > 1))
}

export function sharedSkillCaveats(skills: Pick<LearnSkills, 'skills'>): SharedSkillCaveat[] {
  const groups = new Map<string, { sentences: string[]; codes: string[] }>()
  for (const [sentence, codes] of sharedSentenceOwners(skills.skills)) {
    const key = codes.join(',')
    const g = groups.get(key)
    if (g) g.sentences.push(sentence)
    else groups.set(key, { sentences: [sentence], codes })
  }
  return [...groups.values()].map(({ sentences, codes }) => ({
    text: sentences.join('. '),
    codes,
    count: codes.length,
    allInsufficient: codes.every((c) => skills.skills.find((s) => s.code === c)?.level === 'insufficient'),
  }))
}

/** What is left of one habit's note once the shared sentences are said at the top; undefined if nothing. */
export function ownSkillCaveat(skill: Pick<LearnSkill, 'caveat_ko'>, skills: Pick<LearnSkills, 'skills'>): string | undefined {
  if (!skill.caveat_ko) return undefined
  const shared = sharedSentenceOwners(skills.skills)
  if (shared.size === 0) return skill.caveat_ko
  const own = caveatSentences(skill.caveat_ko).filter((s) => !shared.has(s))
  return own.length ? `${own.join('. ')}.` : undefined
}

/** `…가져오기 안내… 그래서 아래 6개 습관은 아직 기록 부족이에요.` */
export function sharedSkillCaveatPhrase(c: SharedSkillCaveat): string {
  const text = c.text.trim().replace(/[.。]?$/, '.')
  return c.allInsufficient
    ? `${text} 그래서 아래 ${c.count}개 습관은 아직 기록 부족이에요.`
    : `${text} (아래 ${c.count}개 습관에 해당해요.)`
}

/** `비용: 수수료·환전·세금` → `비용`: a lesson's short name for a link beside a habit. */
export function lessonShortTitle(title: string): string {
  const head = title.split(/[:：]/)[0].trim()
  return head || title
}

/**
 * The link text for each lesson beside a habit: `비용 공부하기 →`, so two links never read the same.
 * Before the lesson list has loaded (or for an id it lacks) a numbered fallback keeps them apart.
 */
export function lessonLinkLabels(
  ids: readonly string[],
  lessons: readonly Pick<LessonList['lessons'][number], 'id' | 'title_ko'>[] | undefined,
): string[] {
  const named = ids.map((id) => {
    const l = lessons?.find((x) => x.id === id)
    return l ? `${lessonShortTitle(l.title_ko)} 공부하기 →` : undefined
  })
  const unique = new Set(named.filter((n) => n !== undefined)).size === named.filter((n) => n !== undefined).length
  return named.map((n, i) =>
    n && unique ? n : ids.length > 1 ? `관련 주제 ${i + 1} →` : '관련 주제 →',
  )
}

// --- this week, grouped -------------------------------------------------------------------------------

/** Rule items, one per holding from the server, shown as one line per kind on the page. */
export const GROUPED_WATCH_KINDS: readonly string[] = ['rule_triggered', 'rule_near_cut', 'rule_near_add', 'near_cap']

/** The words in front of "N개: AAA, BBB" for a group of a kind whose titles carry a number. */
const GROUP_NAME_KO: Record<string, string> = {
  rule_near_cut: '손절선 가까운 종목',
  rule_near_add: '추가 매수 가격에 가까운 종목',
  near_cap: '한 종목 최대 비중에 가까운 종목',
}

export type WatchRow =
  | { type: 'item'; key: string; item: LearnWatchItem }
  | {
      type: 'group'
      key: string
      kind: string
      severity: LearnSeverity
      /** `손절선 가까운 종목 3개: AAA, BBB, CCC`. */
      title: string
      symbols: string[]
      /** The detail every member shares, else undefined. */
      detail?: string
      route: string | null
      lesson_id: string | null
    }

const SEVERITY_RANK: Record<LearnSeverity, number> = { now: 0, soon: 1, setup: 2 }

/** `AAA 손절선 아래` → `손절선 아래`: the server's title without its leading name. The server
 *  writes a coin by its short name (`BTC`, not `BTC-USD`); either form is taken off. */
function titleRest(item: Pick<LearnWatchItem, 'title_ko' | 'symbol'>): string {
  if (!item.symbol) return item.title_ko
  for (const sym of [item.symbol, displaySymbol(item.symbol)]) {
    if (item.title_ko.startsWith(`${sym} `)) return item.title_ko.slice(sym.length + 1).trim()
  }
  return item.title_ko
}

/**
 * The week list as the page draws it: dated events first (earnings, ex-dividend, closures, by
 * date), then everything else in the server's order, with the per-holding rule items folded into
 * one line per kind ("손절선 가까운 종목 3개: AAA, BBB, CCC"; a triggered rule is grouped by its
 * own words, "손절선 아래 종목 2개: …"). A group of one stays the server's own item. Nothing is
 * recomputed: titles, details and links are the server's.
 */
export function watchRows(items: readonly LearnWatchItem[]): WatchRow[] {
  const dated = items
    .map((item, i) => ({ item, i }))
    .filter((x) => x.item.date)
    .sort((a, b) => (a.item.date! < b.item.date! ? -1 : a.item.date! > b.item.date! ? 1 : a.i - b.i))
    .map(({ item, i }): WatchRow => ({ type: 'item', key: `d${i}`, item }))

  const groups = new Map<string, LearnWatchItem[]>()
  const order: { key: string; single?: LearnWatchItem; i: number }[] = []
  items.forEach((item, i) => {
    if (item.date) return
    if (!GROUPED_WATCH_KINDS.includes(item.kind) || !item.symbol) {
      order.push({ key: `u${i}`, single: item, i })
      return
    }
    const key = item.kind === 'rule_triggered' ? `${item.kind}:${titleRest(item)}` : item.kind
    const members = groups.get(key)
    if (members) members.push(item)
    else {
      groups.set(key, [item])
      order.push({ key, i })
    }
  })

  const rest = order.map(({ key, single }): WatchRow => {
    if (single) return { type: 'item', key, item: single }
    const members = groups.get(key)!
    if (members.length === 1) return { type: 'item', key, item: members[0] }
    const first = members[0]
    const symbols = members.map((m) => displaySymbol(m.symbol!))
    const name = first.kind === 'rule_triggered' ? `${titleRest(first)} 종목` : (GROUP_NAME_KO[first.kind] ?? first.kind)
    const details = new Set(members.map((m) => m.detail_ko))
    const routes = new Set(members.map((m) => m.route))
    return {
      type: 'group',
      key,
      kind: first.kind,
      severity: members.reduce((s, m) => (SEVERITY_RANK[m.severity] < SEVERITY_RANK[s] ? m.severity : s), first.severity),
      title: `${name} ${members.length}개: ${symbols.join(', ')}`,
      symbols,
      detail: details.size === 1 && first.detail_ko ? first.detail_ko : undefined,
      route: routes.size === 1 ? first.route : '/rules',
      lesson_id: first.lesson_id,
    }
  })
  return [...dated, ...rest]
}

/** `11월 3일 (화) · 실적 발표 예정일(추정)` or `이번 주 · 킬스위치 켜짐`. */
export function watchItemPhrase(item: Pick<LearnWatchItem, 'date' | 'title_ko'>, today = new Date()): string {
  return item.date ? `${formatDate(item.date, 'long', today)} · ${item.title_ko}` : `이번 주 · ${item.title_ko}`
}

export type LearnAttention = { name: string; count: number; unit: string; caption: string }

/**
 * The parts of the home row "지금 확인할 것 › 공부": `이번 주 볼 것` · `2개`, or with no trade record
 * `공부 목록` · `14개`, with the note that it is a reading order and not advice. Undefined (no
 * row) while any of the three responses is missing, and when the number would be zero: a week
 * with nothing in it (or an empty lesson list) is not something to check, so the row is not
 * drawn. The first topic to read is on the study page.
 */
export function learnAttention(
  week: Pick<LearnWeek, 'items'> | undefined,
  skills: Pick<LearnSkills, 'empty'> | undefined,
  lessons: Pick<LessonList, 'total'> | undefined,
): LearnAttention | undefined {
  if (!week || !skills || !lessons) return undefined
  // The week counts the lines the page draws (rule items folded per kind, `watchRows`).
  const row = skills.empty
    ? { name: '공부 목록', count: lessons.total }
    : { name: '이번 주 볼 것', count: watchRows(week.items).length }
  if (!(row.count > 0)) return undefined
  return { ...row, unit: '개', caption: LEARN_CARD_NOTE_KO }
}

/** `''` | `읽음 ✓` | `읽음 ✓ · 셀프 체크 2/3` | `셀프 체크 2/3`. A check mark, not a grade. */
export function progressLabel(p: LessonProgress | null | undefined): string {
  if (!p) return ''
  const parts: string[] = []
  if (p.read_at) parts.push('읽음 ✓')
  if (p.quiz_score !== null && p.quiz_total !== null) parts.push(`셀프 체크 ${p.quiz_score}/${p.quiz_total}`)
  return parts.join(' · ')
}

/** `3/14 읽음`. */
export function progressTotal(list: Pick<LessonSummary, 'progress'>[]): string {
  const read = list.filter((l) => l.progress?.read_at).length
  return `${read}/${list.length} 읽음`
}

/** After the last self-check question. Never a grade: it points back to the explanations. */
export function quizResultPhrase(score: number, total: number): string {
  const head = `${total}문제 중 ${score}문제 맞았어요.`
  return score >= total ? `${head} 설명도 한 번 더 읽어 두면 좋아요.` : `${head} 틀린 문제의 설명을 다시 읽어 보세요.`
}

export type RefMarker = { text: string } | { ref: number }

/** `'수수료[1]는 …[2]'` → `[{text:'수수료'},{ref:1},{text:'는 …'},{ref:2}]`, for footnote links. */
export function refMarkers(text: string): RefMarker[] {
  const out: RefMarker[] = []
  const re = /\[(\d+)\]/g
  let last = 0
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index) })
    out.push({ ref: Number(m[1]) })
    last = m.index + m[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last) })
  return out
}

export type OwnExample = {
  text: string
  /** The one symbol the line is about, when there is exactly one (for the `/assets/:symbol` link). */
  symbol?: string
  symbols: string[]
  tradeIds: number[]
  route?: string
}

/**
 * "From my records" on a lesson page: the evidence lines of the habits the lesson explains
 * (`skill_codes`) and the week items of the kinds it covers (`watch_kinds`), joined on the
 * client from the shared `skills` / `week` caches. Empty while either is missing.
 */
export function ownExamples(
  lesson: Pick<LessonDetail, 'skill_codes' | 'watch_kinds'>,
  skills: Pick<LearnSkills, 'skills'> | undefined,
  week: Pick<LearnWeek, 'items'> | undefined,
): OwnExample[] {
  const out: OwnExample[] = []
  for (const s of skills?.skills ?? []) {
    if (!lesson.skill_codes.includes(s.code)) continue
    for (const l of s.lines) {
      out.push({
        text: skillLineFull(l),
        symbol: l.symbols.length === 1 ? l.symbols[0] : undefined,
        symbols: l.symbols,
        tradeIds: l.trade_ids,
      })
    }
  }
  for (const item of week?.items ?? []) {
    if (!lesson.watch_kinds.includes(item.kind)) continue
    out.push({
      text: item.detail_ko ? `${watchItemPhrase(item)} — ${item.detail_ko}` : watchItemPhrase(item),
      symbol: item.symbol ?? undefined,
      symbols: item.symbol ? [item.symbol] : [],
      tradeIds: [],
      route: item.route ?? undefined,
    })
  }
  return out
}
