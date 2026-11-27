import { AUTH_TEXT } from '../lib/auth'
import { ApiError } from './errors'
import type { components } from './schema'

type Schemas = components['schemas']
export type AssetType = Schemas['AssetType']
export type Side = Schemas['Side']
export type Currency = Schemas['Currency']
export type KimchiPremium = Schemas['KimchiPremiumOut']
export type CorporateAction = Schemas['CorporateActionOut']
export type ActionStatus = Schemas['ActionStatus']
export type Bar = Schemas['BarOut']
export type Quote = Schemas['QuoteOut']
export type AssetInfo = Schemas['AssetInfo']
export type Holding = Schemas['HoldingOut']
export type Summary = Schemas['SummaryOut']
export type HistoryPoint = Schemas['HistoryPointOut']
export type Sparkline = Schemas['SparklineOut']
export type Transaction = Schemas['TransactionOut']
export type TransactionInput = Schemas['TransactionIn']
export type SymbolForecast = Schemas['SymbolForecastOut']
export type HorizonForecast = Schemas['HorizonForecastOut']
export type PortfolioForecast = Schemas['PortfolioForecastOut']
export type ForecastStatus = Schemas['ForecastStatusOut']
export type ForecastJob = Schemas['ForecastJobOut']
export type ForecastBacktestPoint = Schemas['ForecastBacktestPoint']
export type TrackRecord = Schemas['TrackRecordOut']
export type Assumptions = Schemas['AssumptionsOut']
export type ProjectionInput = Schemas['ProjectionIn']
export type Projection = Schemas['ProjectionOut']
export type ImportStatus = Schemas['ImportStatusOut']
export type News = Schemas['NewsOut']
export type ImportPreview = Schemas['PreviewOut']
export type ImportPreviewRow = Schemas['PreviewRowOut']
export type ImportCommit = Schemas['CommitIn']
export type ManualImport = Schemas['ManualIn']
// Rule checks (plan G): the user's own buy-more / stop-loss rules, not trading signals.
export type RuleCheckAll = Schemas['RuleCheckAllOut']
export type RuleCheck = Schemas['RuleCheckOut']
export type RuleTrigger = Schemas['RuleTriggerOut']
export type RuleSettings = Schemas['RuleSettingsOut']
export type RuleSettingsInput = Schemas['RuleSettingsIn']

export { ApiError }

/** FastAPI returns `detail` as a string for domain errors and as a list for validation errors. */
function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: unknown[]; msg?: string }) => `${d.loc?.slice(1).join('.') ?? ''}: ${d.msg}`)
        .join(', ')
    }
  }
  return fallback
}

/** `Retry-After` as whole seconds (the backend sends a number, never a date). */
function retryAfterSeconds(res: Response): number | undefined {
  const seconds = Number(res.headers.get('Retry-After') ?? NaN)
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // FormData bodies must let the browser set the multipart boundary header itself.
  const json = !(init?.body instanceof FormData)
  const res = await fetch(`/api${path}`, {
    // The session cookie (HttpOnly, SameSite=Strict) goes to this app's own origin only.
    credentials: 'same-origin',
    ...init,
    headers: { ...(json && { 'Content-Type': 'application/json' }), ...init?.headers },
  })
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const code = body && typeof body === 'object' && 'code' in body ? String(body.code) : undefined
    // A request limit can also come from a proxy in front, with no JSON body to read a reason from.
    const message = res.status === 429 ? AUTH_TEXT.tooManyRequests : errorMessage(body, res.statusText)
    throw new ApiError(res.status, message, code, retryAfterSeconds(res))
  }
  return body as T
}

function query(params: Record<string, string | undefined>): string {
  const entries = Object.entries(params).filter((e): e is [string, string] => e[1] !== undefined)
  return entries.length ? `?${new URLSearchParams(entries)}` : ''
}

// --- Login and the read-only demo (D-035). The session is an HttpOnly cookie the server sets;
// this code never sees the token and only asks what to show. ---
export type AuthSession = Schemas['SessionOut']

export const authApi = {
  /** Always reachable: whether this server needs a login, whether this browser has one, demo or not. */
  session: () => request<AuthSession>('/auth/session'),
  login: (password: string) =>
    request<void>('/auth/login', { method: 'POST', body: JSON.stringify({ password } satisfies Schemas['LoginIn']) }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
}

export const api = {
  summary: () => request<Summary>('/portfolio/summary'),
  holdings: () => request<Holding[]>('/portfolio/holdings'),
  portfolioHistory: (start?: string) => request<HistoryPoint[]>(`/portfolio/history${query({ start })}`),
  sparklines: (days = 30) => request<Sparkline[]>(`/portfolio/sparklines?days=${days}`),

  transactions: () => request<Transaction[]>('/transactions'),
  createTransaction: (data: TransactionInput) =>
    request<Transaction>('/transactions', { method: 'POST', body: JSON.stringify(data) }),
  updateTransaction: (id: number, data: TransactionInput) =>
    request<Transaction>(`/transactions/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  convertCurrency: (symbol: string, currency: Currency) =>
    request<Transaction[]>('/transactions/convert-currency', {
      method: 'POST',
      body: JSON.stringify({ symbol, currency }),
    }),
  deleteTransaction: (id: number) => request<void>(`/transactions/${id}`, { method: 'DELETE' }),
  deleteAllTransactions: (scope: 'all' | 'imports') =>
    request<{ deleted: number }>(`/transactions${query({ confirm: scope })}`, { method: 'DELETE' }),

  supportedCrypto: () => request<AssetInfo[]>('/market/crypto'),
  assetInfo: (symbol: string) => request<AssetInfo>(`/market/${encodeURIComponent(symbol)}/info`),
  forecastStatus: () => request<ForecastStatus>('/forecasts/status'),
  startForecastTraining: () => request<ForecastJob>('/forecasts/train', { method: 'POST' }),
  forecast: (symbol: string) => request<SymbolForecast>(`/forecasts/${encodeURIComponent(symbol)}`),
  trackRecord: (symbol?: string) => request<TrackRecord>(`/forecasts/track-record${query({ symbol })}`),
  portfolioForecast: () => request<PortfolioForecast>('/forecasts/portfolio'),
  forecastBacktest: (symbol: string, horizon: string) =>
    request<ForecastBacktestPoint[]>(
      `/forecasts/${encodeURIComponent(symbol)}/backtest${query({ horizon })}`,
    ),
  assumptions: () => request<Assumptions>('/projection/assumptions'),
  simulate: (input: ProjectionInput) =>
    request<Projection>('/projection/simulate', { method: 'POST', body: JSON.stringify(input) }),
  importStatus: () => request<ImportStatus>('/imports/status'),
  previewScreenshots: (files: File[]) => {
    const form = new FormData()
    files.forEach((f) => form.append('files', f))
    return request<ImportPreview>('/imports/screenshot', { method: 'POST', body: form })
  },
  // Holdings typed in by hand come back as preview rows for the same review table.
  manualImport: (data: ManualImport) =>
    request<ImportPreview>('/imports/manual', { method: 'POST', body: JSON.stringify(data) }),
  commitImport: (data: ImportCommit) =>
    request<{ created: number }>('/imports/commit', { method: 'POST', body: JSON.stringify(data) }),
  news: (symbol: string) => request<News>(`/news/${encodeURIComponent(symbol)}`),
  corporateActions: () => request<CorporateAction[]>('/corporate-actions'),
  setActionStatus: (id: number, status: ActionStatus) =>
    request<CorporateAction[]>(
      `/corporate-actions/${id}/${status === 'confirmed' ? 'confirm' : 'ignore'}`,
      { method: 'POST' },
    ),
  setWithholding: (symbol: string, rate: string) =>
    request<CorporateAction[]>('/corporate-actions/withholding', {
      method: 'POST',
      body: JSON.stringify({ symbol, rate }),
    }),
  confirmAllDividends: () =>
    request<CorporateAction[]>('/corporate-actions/dividends/confirm-all', { method: 'POST' }),
  kimchi: () => request<KimchiPremium[]>('/market/kimchi'),
  usdKrw: () => request<Quote>('/market/fx/usdkrw'),
  quote: (symbol: string) => request<Quote>(`/market/${encodeURIComponent(symbol)}/quote`),
  history: (symbol: string, start?: string, end?: string) =>
    request<Bar[]>(`/market/${encodeURIComponent(symbol)}/history${query({ start, end })}`),

  // Rule checks and settings. Percentages go as strings so the backend parses exact decimals.
  rulesCheck: () => request<RuleCheckAll>('/rules/check'),
  rulesSettings: () => request<RuleSettings>('/rules/settings'),
  updateRulesSettings: (data: RuleSettingsInput) =>
    request<RuleSettings>('/rules/settings', { method: 'PUT', body: JSON.stringify(data) }),
  /** The user resets the kill switch; the server records the actor, never the request. */
  resetKillSwitch: (detail = '') =>
    request<KillSwitchState>('/rules/kill-switch/reset', { method: 'POST', body: JSON.stringify({ detail }) }),

  /** Every held symbol's forecast in one request (ratios to the latest close). */
  forecastsHeld: () => request<HeldForecast[]>('/forecasts/held'),
}

// --- Well-known investors and "same money" benchmarks (Compare page) ---
export type Guru = Schemas['GuruOut']
export type GuruHolding = Schemas['GuruHoldingOut']
export type GuruHoldings = Schemas['GuruHoldingsOut']
export type GuruCompare = Schemas['GuruCompareOut']
export type GuruCompareResult = Schemas['CompareOut']
export type GuruSync = Schemas['SyncOut']
export type Overlap = Schemas['OverlapOut']
export type MissingHolding = Schemas['MissingOut']
export type Benchmark = Schemas['BenchmarkOut']
export type BenchmarkSeries = Schemas['BenchmarkSeriesOut']
export type BenchmarkPoint = Schemas['BenchmarkPointOut']

/** Kept apart from `api` so parallel edits to that object never collide; same `request` underneath. */
export const compareApi = {
  gurus: () => request<Guru[]>('/gurus'),
  guruCompare: () => request<GuruCompareResult>('/gurus/compare'),
  guruHoldings: (id: string, top = 20) =>
    request<GuruHoldings>(`/gurus/${encodeURIComponent(id)}/holdings?top=${top}`),
  syncGurus: () => request<GuruSync>('/gurus/sync', { method: 'POST' }),
  benchmark: (symbols: string[], start?: string) =>
    request<Benchmark>(`/portfolio/benchmark${query({ symbols: symbols.join(',') || undefined, start })}`),
}

// --- US House members' STOCK Act trade disclosures (Compare page, asset detail) ---
export type CongressTrade = Schemas['CongressTradeOut']
export type CongressTrades = Schemas['CongressTradesOut']
export type CongressStatus = Schemas['CongressStatusOut']
export type CongressSync = Schemas['CongressSyncOut']

/** Own object like `compareApi`, so edits here never collide with `api`. */
export const congressApi = {
  trades: (symbols: string[], days = 180) =>
    request<CongressTrades>(
      `/congress/trades${query({ symbols: symbols.join(',') || undefined, days: String(days) })}`,
    ),
  status: () => request<CongressStatus>('/congress/status'),
  sync: () => request<CongressSync>('/congress/sync', { method: 'POST' }),
}

// --- Forecasts: all held symbols at once (`api.forecastsHeld`) and the live verdict ---
export type HeldForecast = Schemas['HeldForecastOut']
export type HeldHorizonForecast = Schemas['HeldHorizonOut']
/** `ForecastStatus.live[assetClass][horizon]`: reasons, not the report's raw edge flags. */
export type LiveVerdict = Schemas['LiveVerdictOut']

// --- Portfolio coach (D-033): the user's own policy checked against the holdings. Not a forecast,
// not a stock pick, not advice; nothing here places an order. ---
export type CoachPolicy = Schemas['PolicyOut']
export type CoachPolicyFields = Schemas['PolicyFieldsOut']
export type CoachPolicyInput = Schemas['PolicyIn']
export type CoachPresets = Schemas['PresetsOut']
export type CoachPreset = Schemas['PresetOut']
export type CoachPresetName = Schemas['PresetIn']['name']
export type KillSwitchState = Schemas['KillSwitchOut']
export type CoachDiagnosis = Schemas['DiagnosisOut']
export type CoachRiskWindow = Schemas['RiskWindowOut']
export type CoachViolation = Schemas['ViolationOut']
export type CoachBeta = Schemas['BetaOut']
export type CoachRebalance = Schemas['RebalanceOut']
export type CoachOrder = Schemas['RebalanceOrderOut']
export type CoachPatterns = Schemas['PatternsOut']
export type CoachPattern = Schemas['PatternOut']
export type CoachFlag = Schemas['FlagOut']
export type CoachLagFlag = Schemas['LagFlagOut']
export type CoachReview = Schemas['ReviewOut']
// D-039: the before-buy check, each holding's share of the swing, and the what-if weights.
export type CoachContributions = Schemas['RiskContributionsOut']
export type CoachContribution = Schemas['RiskContributionOut']
export type Pretrade = Schemas['PretradeOut']
export type PretradeItem = Schemas['PretradeItemOut']
export type PretradeStatus = PretradeItem['status']
export type WhatIf = Schemas['WhatIfOut']
export type WhatIfSide = Schemas['WhatIfSideOut']
/** One weight per symbol, in the order sent; the server reads both lists side by side. */
export type WhatIfInput = { symbols: string[]; weights: number[] }
// Plan M-B: past crashes applied to today's holdings (a past assumption, not a forecast).
export type CoachStress = Schemas['StressOut']
export type StressScenario = Schemas['StressScenarioOut']
export type StressHolding = Schemas['StressHoldingOut']
export type StressRecovery = Schemas['StressRecoveryOut']

/** Own object like `compareApi`, so edits here never collide with `api`. */
export const coachApi = {
  policy: () => request<CoachPolicy>('/coach/policy'),
  // Numbers go as strings so the backend parses exact decimals.
  updatePolicy: (data: CoachPolicyInput) =>
    request<CoachPolicy>('/coach/policy', { method: 'PUT', body: JSON.stringify(data) }),
  // "내 기준": three presets that set the policy's limits and the rule settings together.
  presets: () => request<CoachPresets>('/coach/presets'),
  applyPreset: (name: CoachPresetName) =>
    request<CoachPresets>('/coach/preset', { method: 'PUT', body: JSON.stringify({ name }) }),
  // The checks: weights and past-window risk, the rebalance the policy implies (never placed),
  // habits in the trade log, and one calendar month (`month` = YYYY-MM, this month by default).
  diagnosis: () => request<CoachDiagnosis>('/coach/diagnosis'),
  rebalance: () => request<CoachRebalance>('/coach/rebalance'),
  patterns: () => request<CoachPatterns>('/coach/patterns'),
  review: (month?: string) => request<CoachReview>(`/coach/review${query({ month })}`),
  // Both are reads (nothing is placed or stored), so they also work in the read-only demo.
  pretrade: (symbol: string, amountKrw: number) =>
    request<Pretrade>(`/coach/pretrade${query({ symbol, amount_krw: String(amountKrw) })}`),
  whatIf: (input: WhatIfInput) =>
    request<WhatIf>(`/coach/what-if${query({ symbols: input.symbols.join(','), weights_pct: input.weights.join(',') })}`),
  // "과거 폭락이 지금 내 돈에 오면" (plan M-B): fixed past windows on today's holdings, a read.
  stress: () => request<CoachStress>('/coach/stress'),
}

// --- Learn coach (D-034): evidence from my own trade log, what to check this week, and the study
// material behind each concept. Not a signal, not a rule check, not a policy check, not advice;
// habit levels are the strength of evidence, never a grade. ---
export type LessonSummary = Schemas['LessonSummaryOut']
export type LessonDetail = Schemas['LessonOut']
export type LessonList = Schemas['LessonsOut']
export type LessonSection = Schemas['SectionOut']
export type LessonReference = Schemas['ReferenceOut']
export type LessonQuestion = Schemas['QuestionOut']
export type LessonProgress = Schemas['ProgressOut']
export type LessonProgressInput = Schemas['ProgressIn']

export type LearnEvidenceLine = Schemas['EvidenceLineOut']
export type LearnSkill = Schemas['SkillOut']
/** Strength of the evidence (뚜렷함 / 조금 보임 / 걸린 것 없음 / 기록 부족), never a grade. */
export type LearnLevel = LearnSkill['level']
export type LearnSkills = Schemas['SkillsOut']
export type LearnWatchItem = Schemas['WatchItemOut']
/** now (지금 확인) / soon (이번 주) / setup (준비). */
export type LearnSeverity = LearnWatchItem['severity']
export type LearnWeek = Schemas['WeekOut']
/** The word cards (plan L-2), in beginner reading order. */
export type Glossary = Schemas['GlossaryOut']
export type GlossaryTerm = Schemas['GlossaryTermOut']
/** "내 돈으로 보면" for one word, from my own ledger. */
export type GlossaryMine = Schemas['GlossaryMineOut']

/** Own object like `coachApi`, so edits here never collide with `api`. */
export const learnApi = {
  skills: () => request<LearnSkills>('/learn/skills'),
  week: () => request<LearnWeek>('/learn/week'),
  glossary: () => request<Glossary>('/learn/glossary'),
  glossaryMine: (id: string) => request<GlossaryMine>(`/learn/glossary/${encodeURIComponent(id)}/mine`),
  lessons: () => request<LessonList>('/learn/lessons'),
  lesson: (id: string) => request<LessonDetail>(`/learn/lessons/${encodeURIComponent(id)}`),
  // `read` marks the lesson read/unread; `answers` (one choice index per question) is scored
  // on the server, which stores the score and total only.
  saveProgress: (id: string, body: LessonProgressInput) =>
    request<LessonProgress>(`/learn/progress/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
}

// --- Company fundamentals (D-036): published figures of a stock (PER, PBR, margins, income
// statement) with their source and date. Facts, not a signal and not advice; no figure is judged.
// Percent fields are on the 0-100 scale and money is in the statement currency. ---
export type Fundamentals = Schemas['FundamentalsOut']
export type FundamentalsStatement = Schemas['StatementRowOut']
/** Why a figure is missing, as a code; the wording is in `lib/fundamentals.ts`. */
export type FundamentalsNote = Fundamentals['notes'][number]
export type HeldFundamentals = Schemas['HeldFundamentalsOut']
/** Stock / ETF / coin and one plain line (plan L, part B). */
export type AssetKind = Schemas['AssetKindOut']

/** Own object like `learnApi`, so edits here never collide with `api`. */
export const fundamentalsApi = {
  /** Every held stock in one request, largest position first; coins are left out. */
  held: () => request<HeldFundamentals>('/fundamentals/held'),
  /** The badge and one plain line per symbol, in the order given. */
  kinds: (symbols: string[]) =>
    request<Schemas['AssetKindsOut']>(`/fundamentals/kinds${query({ symbols: symbols.join(',') || undefined })}`),
  /** One symbol. A coin or an ETF answers `supported: false` with every figure null. */
  one: (symbol: string) => request<Fundamentals>(`/fundamentals/${encodeURIComponent(symbol)}`),
}
