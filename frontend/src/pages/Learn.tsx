import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { LearnSkills, LearnWeek, LessonList } from '../api/client'
import { useLearnSkills, useLearnWeek, useLessons } from '../api/hooks'
import { SkillChip } from '../components/SkillChip'
import { Card, ErrorBox, ListRow, SegmentedControl, Skeleton } from '../components/ui'
import { displaySymbol } from '../lib/format'
import { GLOSSARY_PATH, GLOSSARY_TEXT } from '../lib/terms'
import {
  EMPTY_WEEK_KO,
  EVIDENCE_NOTE_KO,
  firstTopicsNote,
  LEARN_FOOTER_KO,
  LEARN_HONESTY_KO,
  LEARN_INTRO_KO,
  LESSON_LEVEL_LABELS_KO,
  lessonLinkLabels,
  ownSkillCaveat,
  progressLabel,
  progressTotal,
  SEVERITY_LABELS_KO,
  SEVERITY_TONE,
  sharedSkillCaveatPhrase,
  sharedSkillCaveats,
  skillLine,
  skillsHeaderPhrase,
  skillWindowNote,
  watchItemPhrase,
  watchKindLabel,
  watchRows,
} from '../lib/learn'

type LevelFilter = 'all' | 'basic' | 'intermediate'
const LEVEL_OPTIONS: { value: LevelFilter; label: string }[] = [
  { value: 'all', label: '전체' },
  { value: 'basic', label: '기초' },
  { value: 'intermediate', label: '중급' },
]

/**
 * The learn coach page (D-034): what to check this week, habits seen in my own trade log,
 * the topics to read first and the whole lesson list. Not a signal, not a rule check, not a
 * policy check and not advice; the habit chips describe the evidence, never the person, and
 * nothing on the page carries a gain/loss colour.
 */
export function Learn() {
  const lessons = useLessons()
  const skills = useLearnSkills()
  const week = useLearnWeek()

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">투자 공부</h1>
        <p className="mt-2 max-w-3xl text-sm text-ink-2">{LEARN_INTRO_KO}</p>
        <p className="mt-1 text-sm text-ink-2">{LEARN_HONESTY_KO}</p>
      </header>

      <Link
        to={GLOSSARY_PATH}
        className="flex min-h-14 items-center justify-between gap-3 rounded-2xl bg-surface px-5 py-3 hover:bg-hover focus-visible:outline-2 focus-visible:outline-accent"
      >
        <span className="min-w-0">
          <span className="block text-[16px] font-semibold text-ink">{GLOSSARY_TEXT.entry}</span>
          <span className="block text-[14px] text-ink-2">{GLOSSARY_TEXT.entryHint}</span>
        </span>
        <span aria-hidden="true" className="text-[18px] text-muted">
          ›
        </span>
      </Link>

      <WeekSection week={week.data} loading={week.isLoading} error={week.error} />
      <SkillsSection skills={skills.data} loading={skills.isLoading} error={skills.error} lessons={lessons.data} />
      <FirstTopicsCard skills={skills.data} failed={!!skills.error && !skills.data} lessons={lessons.data} />

      <SectionState title="전체 공부 목록" error={lessons.error} loading={!lessons.data && !lessons.error}>
        {lessons.data && <LessonListBody data={lessons.data} />}
      </SectionState>

      <p className="text-xs text-muted">{LEARN_FOOTER_KO}</p>
    </div>
  )
}

/** Loading and error states shared by the sections (the coach page's shape). */
function SectionState({ title, error, loading, children }: {
  title: string
  error: unknown
  loading: boolean
  children: ReactNode
}) {
  return (
    <Card title={title}>
      {error ? <ErrorBox error={error} /> : loading ? <Skeleton className="h-40" /> : children}
    </Card>
  )
}

// --- this week --------------------------------------------------------------------------------------

/** A skeleton while loading; a failure says so in plain words (ISSUE-084), never "nothing this week". */
function WeekSection({ week, loading, error }: { week: LearnWeek | undefined; loading: boolean; error: unknown }) {
  if (loading) return <Skeleton className="h-24" />
  if (!week) {
    if (!error) return null
    return (
      <Card title="이번 주 볼 것">
        <ErrorBox error={error} />
      </Card>
    )
  }
  return (
    <Card title="이번 주 볼 것">
      {week.items.length === 0 ? (
        <p className="text-sm text-muted">{EMPTY_WEEK_KO}</p>
      ) : (
        <ul className="divide-y divide-line">
          {watchRows(week.items).map((row) =>
            row.type === 'group' ? (
              <li key={row.key} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-3" data-testid="watch-group">
                <span className={`rounded-md px-2 py-0.5 text-[13px] font-semibold ${SEVERITY_TONE[row.severity]}`}>
                  {SEVERITY_LABELS_KO[row.severity]}
                </span>
                <span className="text-[13px] text-muted">{watchKindLabel(row.kind, week.standard_saved)}</span>
                <span className="num text-[15px] font-semibold text-ink">{row.title}</span>
                {row.detail && <span className="basis-full text-sm text-ink-2">{row.detail}</span>}
                {row.route && (
                  <Link to={row.route} className="text-sm text-accent hover:underline">
                    {row.route === '/rules' ? '규칙 점검에서 보기' : '보기'}
                  </Link>
                )}
                {row.lesson_id && (
                  <Link to={`/learn/${row.lesson_id}`} className="text-sm text-accent hover:underline">
                    관련 주제
                  </Link>
                )}
              </li>
            ) : (
              <WatchLine key={row.key} item={row.item} standardSaved={week.standard_saved} />
            ),
          )}
        </ul>
      )}
      {/* `week.errors` are the calendar source's raw reasons; the "일정 갱신 실패" line already says
          which holdings missed an update, in plain words (ISSUE-079). */}
      <Caveats items={week.caveats} />
    </Card>
  )
}

/** One server item as it is: severity, kind, date and title, detail, and its links. */
function WatchLine({ item, standardSaved }: { item: LearnWeek['items'][number]; standardSaved: boolean }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-3">
      <span className={`rounded-md px-2 py-0.5 text-[13px] font-semibold ${SEVERITY_TONE[item.severity]}`}>
        {SEVERITY_LABELS_KO[item.severity]}
      </span>
      <span className="text-[13px] text-muted">{watchKindLabel(item.kind, standardSaved)}</span>
      <span className="num text-[15px] font-semibold text-ink">
        {watchItemPhrase(item)}
        {item.estimated && <span className="ml-1 text-[13px] font-normal text-muted">(추정)</span>}
      </span>
      {item.detail_ko && <span className="basis-full text-sm text-ink-2">{item.detail_ko}</span>}
      {item.symbol && (
        <Link to={`/assets/${encodeURIComponent(item.symbol)}`} className="text-sm text-accent hover:underline">
          {displaySymbol(item.symbol)} 보기
        </Link>
      )}
      {item.route && (
        <Link to={item.route} className="text-sm text-accent hover:underline">
          보기
        </Link>
      )}
      {item.lesson_id && (
        <Link to={`/learn/${item.lesson_id}`} className="text-sm text-accent hover:underline">
          관련 주제
        </Link>
      )}
    </li>
  )
}

// --- habits in my records ---------------------------------------------------------------------------

/**
 * Server order is kept as it is. A failure says so in plain words and is never drawn as an empty
 * record ("거래 기록이 없어 …", ISSUE-084).
 */
function SkillsSection({ skills, loading, error, lessons }: {
  skills: LearnSkills | undefined
  loading: boolean
  error: unknown
  lessons: LessonList | undefined
}) {
  if (loading) return <Skeleton className="h-24" />
  if (!skills) {
    if (!error) return null
    return (
      <Card title="내 기록으로 본 습관">
        <ErrorBox error={error} />
      </Card>
    )
  }
  const shared = sharedSkillCaveats(skills)
  return (
    <Card title="내 기록으로 본 습관">
      <p className="text-sm text-ink-2">{EVIDENCE_NOTE_KO}</p>
      {/* The shared period and what "(N건)" means, once, instead of on every line. */}
      <p className="num mt-1 text-[13px] text-muted" data-testid="skills-header">
        {skillsHeaderPhrase(skills)}
      </p>
      {/* A note the server repeats under several habits (the import note), said once here. */}
      {shared.map((c) => (
        <p key={c.codes.join(',')} className="num mt-2 text-[13px] text-ink-2" data-testid="skills-shared-caveat">
          {sharedSkillCaveatPhrase(c)}
        </p>
      ))}
      {skills.empty && <p className="mt-2 text-sm text-muted">거래 기록이 없어 모든 습관이 "기록 부족"이에요.</p>}
      <ul className="mt-4 space-y-5">
        {skills.skills.map((s) => {
          const own = skillWindowNote(s, skills)
          const caveat = ownSkillCaveat(s, skills)
          const linkLabels = lessonLinkLabels(s.lesson_ids, lessons?.lessons)
          return (
          <li key={s.code}>
            <div className="flex flex-wrap items-center gap-2">
              <SkillChip level={s.level} label={s.label_ko} />
              <span className="num text-[13px] text-muted">
                표본 {s.sample_n}건{own && ` · ${own}`}
              </span>
            </div>
            {s.lines.length > 0 && (
              <ul className="num mt-2 space-y-1 text-[15px] text-ink">
                {s.lines.map((l) => <li key={l.text_ko}>{skillLine(l)}</li>)}
              </ul>
            )}
            {caveat && <p className="mt-1 text-xs text-muted">{caveat}</p>}
            {s.lesson_ids.length > 0 && (
              <p className="mt-2 flex flex-wrap gap-2">
                {s.lesson_ids.map((id, i) => (
                  <Link key={id} to={`/learn/${id}`} className="rounded-md bg-fill px-2 py-0.5 text-xs font-semibold text-accent hover:underline">
                    {linkLabels[i]}
                  </Link>
                ))}
              </p>
            )}
          </li>
          )
        })}
      </ul>
      <Caveats items={skills.caveats} />
    </Card>
  )
}

// --- first topics and the list ------------------------------------------------------------------------

/**
 * Three topics to read first: from the habit ranking when the evidence is there, else the
 * basics-first order the lesson list carries. "Read first", never "recommended".
 */
function FirstTopicsCard({ skills, failed, lessons }: {
  skills: LearnSkills | undefined
  failed: boolean
  lessons: LessonList | undefined
}) {
  if (!lessons) return null
  // While the record loads the card waits: the basics order would claim there is no record.
  const note = firstTopicsNote(skills, failed)
  if (note === null) return null
  const ranked = skills && skills.first_topics_source === 'ranking' && skills.first_topics.length > 0
  const ids = ranked ? skills.first_topics : lessons.default_first_topics
  const items = ids.map((id) => lessons.lessons.find((l) => l.id === id)).filter((l) => l !== undefined)
  if (items.length === 0) return null
  return (
    <Card title="먼저 볼 주제">
      <p className="mb-2 text-sm text-ink-2">{note}</p>
      <div className="divide-y divide-line">
        {items.map((l, i) => (
          <ListRow
            key={l.id}
            to={`/learn/${l.id}`}
            avatar={<span className="num flex size-10 shrink-0 items-center justify-center rounded-full bg-fill text-sm font-bold text-ink-2">{i + 1}</span>}
            title={l.title_ko}
            subtitle={lessonSubtitle(l)}
            footer={<LessonSummaryLine text={l.summary_ko} />}
            value={progressLabel(l.progress)}
            chevron
          />
        ))}
      </div>
    </Card>
  )
}

/** Level and minutes on the one-line subtitle; the summary wraps on its own line (`LessonSummaryLine`). */
function lessonSubtitle(l: LessonList['lessons'][number]): string {
  return [LESSON_LEVEL_LABELS_KO[l.level] ?? l.level, `${l.minutes}분`].join(' · ')
}

/** The summary under a lesson row, wrapped rather than cut off with "…" on a phone. */
function LessonSummaryLine({ text }: { text: string }) {
  return <p className="text-[13px] text-ink-2">{text}</p>
}

function LessonListBody({ data }: { data: LessonList }) {
  const [level, setLevel] = useState<LevelFilter>('all')
  const shown = data.lessons.filter((l) => level === 'all' || l.level === level)
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl label="수준" options={LEVEL_OPTIONS} value={level} onChange={setLevel} />
        <span className="num text-sm text-ink-2">{progressTotal(data.lessons)}</span>
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-muted">이 수준의 강의가 아직 없어요.</p>
      ) : (
        <div className="divide-y divide-line">
          {shown.map((l) => (
            <ListRow
              key={l.id}
              to={`/learn/${l.id}`}
              title={l.title_ko}
              subtitle={lessonSubtitle(l)}
              footer={<LessonSummaryLine text={l.summary_ko} />}
              value={progressLabel(l.progress)}
              chevron
            />
          ))}
        </div>
      )}
      {/* A lesson that failed its content contract is left out and said so, never hidden. */}
      <Caveats items={data.caveats} />
    </>
  )
}

function Caveats({ items }: { items: string[] }) {
  if (items.length === 0) return null
  return (
    <ul className="mt-4 space-y-1 text-xs text-muted">
      {items.map((c) => <li key={c}>{c}</li>)}
    </ul>
  )
}
