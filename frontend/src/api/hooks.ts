import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef } from 'react'

import {
  api,
  authApi,
  coachApi,
  compareApi,
  congressApi,
  fundamentalsApi,
  learnApi,
  type ActionStatus,
  type CoachPolicyInput,
  type CoachPresetName,
  type Currency,
  type ImportCommit,
  type LessonProgressInput,
  type ManualImport,
  type News,
  type ProjectionInput,
  type RuleSettingsInput,
  type TransactionInput,
  type WhatIfInput,
} from './client'
import { pollDelay, sessionKey } from './queryClient'
import { UNKNOWN_STANDARD, type StandardState } from '../lib/standard'

// --- Login and the read-only demo (D-035). Keys under ['auth']. ---

/** Whether this server needs a login, whether this browser has one, and whether it is the demo.
 *  The route is always reachable, so a failure is shown rather than retried. */
export const useAuthSession = () =>
  useQuery({ queryKey: sessionKey, queryFn: authApi.session, retry: false })

/** Logs in. Everything fetched before (the 401 errors included) is dropped and the session is
 *  asked again before the mutation settles, so `authenticated` comes from the server. */
export function useLogin() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (password: string) => authApi.login(password),
    onSuccess: async () => {
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== sessionKey[0] })
      await client.invalidateQueries({ queryKey: sessionKey })
    },
  })
}

/** Logs out and forgets everything this browser had fetched, the session included. */
export function useLogout() {
  const client = useQueryClient()
  return useMutation({ mutationFn: authApi.logout, onSuccess: () => client.clear() })
}

export const keys = {
  summary: ['portfolio', 'summary'] as const,
  holdings: ['portfolio', 'holdings'] as const,
  portfolioHistory: (start?: string) => ['portfolio', 'history', start] as const,
  transactions: ['transactions'] as const,
  crypto: ['market', 'crypto'] as const,
  usdKrw: ['market', 'fx', 'usdkrw'] as const,
  assetInfo: (symbol: string) => ['market', symbol, 'info'] as const,
  history: (symbol: string, start?: string) => ['market', symbol, 'history', start] as const,
  forecastStatus: ['forecasts', 'status'] as const,
  forecast: (symbol: string) => ['forecasts', symbol] as const,
  forecastBacktest: (symbol: string, horizon: string) => ['forecasts', symbol, 'backtest', horizon] as const,
  portfolioForecast: ['portfolio', 'forecast'] as const,
  assumptions: ['portfolio', 'projection', 'assumptions'] as const,
  projection: (input: ProjectionInput) => ['portfolio', 'projection', input] as const,
}

export const useSummary = () => useQuery({ queryKey: keys.summary, queryFn: api.summary })
export const useHoldings = () => useQuery({ queryKey: keys.holdings, queryFn: api.holdings })

/** Under ['portfolio'] so that ledger changes (new holdings) refresh it. */
export const useSparklines = (days = 30) =>
  useQuery({
    queryKey: ['portfolio', 'sparklines', days] as const,
    queryFn: () => api.sparklines(days),
    staleTime: 5 * 60_000,
  })

// keepPreviousData: on a range change the chart keeps its frame instead of flashing empty.
export const usePortfolioHistory = (start?: string) =>
  useQuery({
    queryKey: keys.portfolioHistory(start),
    queryFn: () => api.portfolioHistory(start),
    placeholderData: keepPreviousData,
  })

export const useTransactions = () =>
  useQuery({ queryKey: keys.transactions, queryFn: api.transactions })

export const useSupportedCrypto = () =>
  useQuery({ queryKey: keys.crypto, queryFn: api.supportedCrypto, staleTime: Infinity })

export const useUsdKrw = () => useQuery({ queryKey: keys.usdKrw, queryFn: api.usdKrw })

export const useAssetInfo = (symbol: string) =>
  useQuery({ queryKey: keys.assetInfo(symbol), queryFn: () => api.assetInfo(symbol), retry: false })

export const useHistory = (symbol: string, start?: string) =>
  useQuery({
    queryKey: keys.history(symbol, start),
    queryFn: () => api.history(symbol, start),
    placeholderData: keepPreviousData,
  })

/** Any ledger change invalidates every portfolio view derived from it. */
function useLedgerMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.transactions })
      void client.invalidateQueries({ queryKey: ['portfolio'] })
      // Held shares (and so which events apply, and their effect) depend on the trades.
      void client.invalidateQueries({ queryKey: ['corporate-actions'] })
      // Rule checks read the positions (average cost, steps done, weights).
      void client.invalidateQueries({ queryKey: ['rules'] })
      // The coach's checks are built on the same holdings.
      void client.invalidateQueries({ queryKey: ['coach'] })
      // The learn coach's evidence and week list are built on the trade log too.
      void client.invalidateQueries({ queryKey: ['learn'] })
      // Which stocks the home fundamentals summary lists follows the holdings.
      void client.invalidateQueries({ queryKey: ['fundamentals', 'held'] })
    },
  })
}

export const useCreateTransaction = () =>
  useLedgerMutation((data: TransactionInput) => api.createTransaction(data))

export const useUpdateTransaction = () =>
  useLedgerMutation(({ id, data }: { id: number; data: TransactionInput }) =>
    api.updateTransaction(id, data),
  )

export const useDeleteTransaction = () => useLedgerMutation((id: number) => api.deleteTransaction(id))

export const useDeleteAllTransactions = () =>
  useLedgerMutation((scope: 'all' | 'imports') => api.deleteAllTransactions(scope))

export const useConvertCurrency = () =>
  useLedgerMutation(({ symbol, currency }: { symbol: string; currency: Currency }) =>
    api.convertCurrency(symbol, currency),
  )

export const useImportStatus = () =>
  useQuery({ queryKey: ['imports', 'status'], queryFn: api.importStatus, staleTime: 0 })

export const usePreviewScreenshots = () =>
  useMutation({ mutationFn: (files: File[]) => api.previewScreenshots(files) })

/** Rows typed in by hand come back as preview rows; nothing is written until commit. */
export const useManualImport = () =>
  useMutation({ mutationFn: (data: ManualImport) => api.manualImport(data) })

export const useCommitImport = () => useLedgerMutation((data: ImportCommit) => api.commitImport(data))

export const useForecastStatus = () =>
  useQuery({ queryKey: keys.forecastStatus, queryFn: api.forecastStatus })

export const useForecast = (symbol: string, enabled = true) =>
  useQuery({ queryKey: keys.forecast(symbol), queryFn: () => api.forecast(symbol), retry: false, enabled })

/** Under ['portfolio'] so that ledger changes (new holdings) refresh it. */
export const usePortfolioForecast = (enabled = true) =>
  useQuery({ queryKey: keys.portfolioForecast, queryFn: api.portfolioForecast, retry: false, enabled })

export const useTrackRecord = (symbol?: string) =>
  useQuery({ queryKey: ['forecasts', 'track-record', symbol], queryFn: () => api.trackRecord(symbol) })

export const useForecastBacktest = (symbol: string, horizon: string) =>
  useQuery({ queryKey: keys.forecastBacktest(symbol, horizon), queryFn: () => api.forecastBacktest(symbol, horizon) })

/** Starts the one global training job and polls every 3s while it runs. When it finishes,
 *  every forecast is refetched from the new model. */
export function useForecastTraining() {
  const client = useQueryClient()
  const status = useForecastStatus()
  const running = status.data?.job?.state === 'running'
  useQuery({
    queryKey: [...keys.forecastStatus, 'poll'],
    queryFn: async () => {
      const next = await api.forecastStatus()
      client.setQueryData(keys.forecastStatus, next)
      if (next.job?.state !== 'running') {
        void client.invalidateQueries({ queryKey: ['forecasts'] })
        void client.invalidateQueries({ queryKey: keys.portfolioForecast })
      }
      return next
    },
    enabled: running,
    refetchInterval: running ? 3000 : false,
  })
  const start = useMutation({
    mutationFn: api.startForecastTraining,
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.forecastStatus }),
  })
  return { status, running: running || start.isPending, start }
}

export const useAssumptions = () =>
  useQuery({ queryKey: keys.assumptions, queryFn: api.assumptions, staleTime: 5 * 60_000 })

/** Identical inputs (fixed seed) give identical results, so they are served from cache. */
export const useProjection = (input: ProjectionInput) =>
  useQuery({
    queryKey: keys.projection(input),
    queryFn: () => api.simulate(input),
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  })

// News fetches are slow the first time (GDELT throttling, FinBERT model load).
/** How often, and how many times at most, the news is asked again while the server is still fetching. */
export const NEWS_ASK_AGAIN_MS = 5000
export const NEWS_ASK_AGAIN_MAX = 6

type NewsState = { data?: News; dataUpdateCount: number; errorUpdateCount: number }
/** Answers a query has had so far, failures included, so a failing server is not asked for ever. */
const answersOf = (s: NewsState | undefined) => (s ? s.dataUpdateCount + s.errorUpdateCount : 0)

/**
 * News about one symbol. The server answers with what it has and `refreshing: true` while it is still
 * fetching; only then is it asked again, every 5s, at most `NEWS_ASK_AGAIN_MAX` times for one visit.
 * What is already shown stays through every re-ask (`data` is kept while fetching and on a failure).
 * `askingAgain`: more may still come by itself; false with `data.refreshing` true means it gave up.
 */
export function useNews(symbol: string) {
  const client = useQueryClient()
  // Answers from earlier visits to the same page do not count against this one.
  const before = useMemo(() => answersOf(client.getQueryState<News>(['news', symbol])), [client, symbol])
  const more = (s: NewsState | undefined) => s?.data?.refreshing === true && answersOf(s) - before <= NEWS_ASK_AGAIN_MAX
  const query = useQuery({
    queryKey: ['news', symbol],
    queryFn: () => api.news(symbol),
    staleTime: 10 * 60_000,
    retry: false,
    refetchInterval: (q) => pollDelay(more(q.state), q.state.error, NEWS_ASK_AGAIN_MS),
    // The count above moves even when the answer is the same, so every answer draws again.
    notifyOnChangeProps: 'all',
  })
  return { data: query.data, error: query.error, askingAgain: more(client.getQueryState<News>(['news', symbol])) }
}

export const useKimchi = () =>
  useQuery({ queryKey: ['market', 'kimchi'], queryFn: api.kimchi, staleTime: 5 * 60_000 })

export const useCorporateActions = () =>
  useQuery({ queryKey: ['corporate-actions'], queryFn: api.corporateActions, staleTime: 10 * 60_000 })

/** Confirming or ignoring an action changes the ledger, so every portfolio view refreshes. */
export function useSetActionStatus() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, status }: { id: number; status: ActionStatus }) =>
      api.setActionStatus(id, status),
    onSuccess: (data) => {
      client.setQueryData(['corporate-actions'], data)
      void client.invalidateQueries({ queryKey: ['portfolio'] })
      // The week list counts actions still awaiting confirmation.
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

export function useSetWithholding() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ symbol, rate }: { symbol: string; rate: string }) => api.setWithholding(symbol, rate),
    onSuccess: (data) => {
      client.setQueryData(['corporate-actions'], data)
      void client.invalidateQueries({ queryKey: ['portfolio'] })
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

export function useConfirmAllDividends() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: api.confirmAllDividends,
    onSuccess: (data) => {
      client.setQueryData(['corporate-actions'], data)
      void client.invalidateQueries({ queryKey: ['portfolio'] })
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

/** All held symbols' forecasts in one request, instead of one `useForecast` per holding.
 *  Under the `['forecasts']` prefix, so a finished training run refetches it too. */
export const useHeldForecasts = (enabled = true) =>
  useQuery({
    queryKey: ['forecasts', 'held'] as const,
    queryFn: api.forecastsHeld,
    retry: false,
    staleTime: 5 * 60_000,
    enabled,
  })

// --- rule checks (plan G): the user's own rules against their holdings, not signals ---------

/** One request for the whole holdings list, the home banner and the detail card (same key). */
export const useRuleCheck = () =>
  useQuery({ queryKey: ['rules', 'check'] as const, queryFn: api.rulesCheck, staleTime: 5 * 60_000 })

export const useRuleSettings = () =>
  useQuery({ queryKey: ['rules', 'settings'] as const, queryFn: api.rulesSettings })

/** Saving rules changes every check, so both rule queries refetch; the coach reads the
 *  per-symbol targets from the same settings. */
export function useUpdateRuleSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (data: RuleSettingsInput) => api.updateRulesSettings(data),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['rules'] })
      void client.invalidateQueries({ queryKey: ['coach'] })
      // The week list and the rule-breaking evidence read the same rules.
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

// --- Portfolio coach (D-033): the user's policy, not a forecast. Keys under ['coach']. ---

export const useCoachPolicy = () =>
  useQuery({ queryKey: ['coach', 'policy'] as const, queryFn: coachApi.policy })

export function useUpdateCoachPolicy() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (data: CoachPolicyInput) => coachApi.updatePolicy(data),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['coach'] })
      // The learn coach reads the policy (class drift, policy_unset, cash items).
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

/** "내 기준": the three presets and which one is in use. */
export const useCoachPresets = () =>
  useQuery({ queryKey: ['coach', 'presets'] as const, queryFn: coachApi.presets, retry: false })

/**
 * Whether the user chose a standard, and the default's label, for the sentences that name it
 * ("내 기준은 …" only once one was chosen; "기본 기준(보통)은 …" before). Unknown while loading.
 */
export function useStandardState(): StandardState {
  const d = useCoachPresets().data
  if (!d) return UNKNOWN_STANDARD
  const label = d.presets.find((p) => p.name === d.default)?.label_ko ?? UNKNOWN_STANDARD.defaultLabel
  // A stored standard the server could not read (ISSUE-092) is neither "mine" nor the default:
  // its numbers were not read at all, so no sentence names an owner until one is chosen again.
  if (d.stored_invalid) return { saved: null, defaultLabel: label }
  return { saved: d.saved, defaultLabel: label }
}

/**
 * Choose a preset: it writes the policy and the rule settings together, so everything that
 * reads either is refreshed (the rule check, the coach, the before-buy check, the study page).
 */
export function useApplyCoachPreset() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (name: CoachPresetName) => coachApi.applyPreset(name),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['coach'] })
      void client.invalidateQueries({ queryKey: ['rules'] })
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

// The checks load years of bars on a first visit; five minutes of staleness is fine and a
// failure is shown, not retried.
const coachQuery = { staleTime: 5 * 60_000, retry: false } as const

/** Where the holdings stand against the policy; the home card and the coach page share it. */
export const useCoachDiagnosis = (enabled = true) =>
  useQuery({ queryKey: ['coach', 'diagnosis'] as const, queryFn: coachApi.diagnosis, ...coachQuery, enabled })

export const useCoachRebalance = (enabled = true) =>
  useQuery({ queryKey: ['coach', 'rebalance'] as const, queryFn: coachApi.rebalance, ...coachQuery, enabled })

/** One calendar month (`undefined` = this month). Keeps the last month's data while switching. */
export const useCoachReview = (month?: string, enabled = true) =>
  useQuery({
    queryKey: ['coach', 'review', month] as const,
    queryFn: () => coachApi.review(month),
    ...coachQuery,
    placeholderData: keepPreviousData,
    enabled,
  })

/**
 * "사기 전 확인" (D-039): asked only once both inputs are set, i.e. after the button is pressed.
 * Under ['coach'], so a ledger, rule or policy change refreshes an open result; the last result
 * stays on screen while the next one loads.
 */
export const usePretrade = (symbol: string | undefined, amountKrw: number | undefined) =>
  useQuery({
    queryKey: ['coach', 'pretrade', symbol, amountKrw] as const,
    queryFn: () => coachApi.pretrade(symbol!, amountKrw!),
    ...coachQuery,
    placeholderData: keepPreviousData,
    enabled: symbol !== undefined && amountKrw !== undefined,
  })

/** "비중을 바꿔 보면" (D-039): asked only with the weights of a pressed "다시 계산". */
export const useWhatIf = (input: WhatIfInput | undefined) =>
  useQuery({
    queryKey: ['coach', 'what-if', input?.symbols.join(','), input?.weights.join(',')] as const,
    queryFn: () => coachApi.whatIf(input!),
    ...coachQuery,
    placeholderData: keepPreviousData,
    enabled: input !== undefined,
  })

/** "과거 폭락이 지금 내 돈에 오면" (plan M-B). Under ['coach'], so a ledger, rule or policy change
 *  refreshes it; the first call may take a few seconds while long histories load. */
export const useCoachStress = () =>
  useQuery({ queryKey: ['coach', 'stress'] as const, queryFn: coachApi.stress, ...coachQuery })

/** The user turns the kill switch off from the app (the server fixes the actor). The rule
 *  check carries the switch state and the coach shows it, so both refetch. */
export function useResetKillSwitch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (detail?: string) => api.resetKillSwitch(detail),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['rules'] })
      void client.invalidateQueries({ queryKey: ['coach'] })
      void client.invalidateQueries({ queryKey: ['learn'] })
    },
  })
}

// --- Learn coach (D-034): evidence from my records and study material. Keys under ['learn']. ---

// Evidence and the week list load a year of bars on a first visit; five minutes of staleness is
// fine and a failure is shown, not retried.
const learnQuery = { staleTime: 5 * 60_000, retry: false } as const

/** Habit evidence from my own trade log (strength levels, never a grade). Shared by the learn
 *  page, the lesson page's "from my records" box and the home card. */
export const useLearnSkills = (enabled = true) =>
  useQuery({ queryKey: ['learn', 'skills'] as const, queryFn: learnApi.skills, ...learnQuery, enabled })

/** What to check in the next seven days, tied to my own rules and policy. */
export const useLearnWeek = (enabled = true) =>
  useQuery({ queryKey: ['learn', 'week'] as const, queryFn: learnApi.week, ...learnQuery, enabled })

export const useLessons = () =>
  useQuery({ queryKey: ['learn', 'lessons'] as const, queryFn: learnApi.lessons, ...learnQuery })

/**
 * The word cards (plan L-2). Static content, so it is kept for the whole visit; a failure falls
 * back to the few built-in cards (`lib/terms.ts`). The "내 돈으로 보면" line of one word is
 * fetched when its card opens (`glossaryMineKey`, read by `GlossaryProvider`) and is under
 * ['learn'], so a ledger change refreshes it.
 */
export const useGlossary = (enabled = true) =>
  useQuery({
    queryKey: ['learn', 'glossary'] as const,
    queryFn: learnApi.glossary,
    staleTime: Infinity,
    retry: false,
    enabled,
  })

export const glossaryMineKey = (id: string) => ['learn', 'glossary', id, 'mine'] as const

export const useLesson = (id: string | undefined) =>
  useQuery({
    queryKey: ['learn', 'lessons', id] as const,
    queryFn: () => learnApi.lesson(id ?? ''),
    ...learnQuery,
    enabled: !!id,
  })

/** Saves reading state and/or self-check answers; the list and that lesson refetch. */
export function useSaveProgress(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: LessonProgressInput) => learnApi.saveProgress(id, body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['learn', 'lessons'] })
      void client.invalidateQueries({ queryKey: ['learn', 'lessons', id] })
    },
  })
}

// --- Company fundamentals (D-036): published figures, not a signal. Keys under ['fundamentals']. ---

// The server caches a symbol for a day, so an hour of staleness here costs nothing; a failure is
// shown, not retried (an unknown ticker stays unknown).
const fundamentalsQuery = { staleTime: 60 * 60_000, retry: false } as const

/** One symbol's figures (asset detail). Symbols are upper-case, so none collides with 'held'. */
export const useFundamentals = (symbol: string) =>
  useQuery({
    queryKey: ['fundamentals', symbol] as const,
    queryFn: () => fundamentalsApi.one(symbol),
    ...fundamentalsQuery,
    enabled: !!symbol,
  })

/** Every held stock's figures in one request (home summary); refetched after a ledger change. */
export const useHeldFundamentals = () =>
  useQuery({ queryKey: ['fundamentals', 'held'] as const, queryFn: fundamentalsApi.held, ...fundamentalsQuery })

/**
 * Stock / ETF / coin and one plain line per symbol (plan L, part B), keyed by the symbols in
 * the order asked. Static words except a stock's sector, which the server caches for a day.
 */
export const useAssetKinds = (symbols: readonly string[]) =>
  useQuery({
    queryKey: ['fundamentals', 'kinds', symbols.join(',')] as const,
    queryFn: async () => (await fundamentalsApi.kinds([...symbols])).items,
    ...fundamentalsQuery,
    enabled: symbols.length > 0,
  })

// --- Well-known investors and "same money" benchmarks (Compare page) ---
const compareKeys = {
  gurus: ['gurus'] as const,
  // Under ['portfolio']: the overlap uses my weights, so ledger changes must refresh it.
  guruCompare: ['portfolio', 'gurus', 'compare'] as const,
  guruHoldings: (id: string, top: number) => ['gurus', id, 'holdings', top] as const,
  benchmark: (symbols: string[], start?: string) => ['portfolio', 'benchmark', symbols.join(','), start] as const,
}

/**
 * Overlap with each investor. A first visit starts a background sync on the server and answers
 * `syncing: true`; the hook polls every 5s until it is done, then refreshes the investor lists
 * (holdings tables) that were empty meanwhile.
 */
export function useGuruCompare() {
  const client = useQueryClient()
  const result = useQuery({
    queryKey: compareKeys.guruCompare,
    queryFn: compareApi.guruCompare,
    staleTime: 5 * 60_000,
    refetchInterval: (q) => pollDelay(q.state.data?.syncing, q.state.error, 5000),
  })
  const syncing = result.data?.syncing
  const wasSyncing = useRef(false)
  useEffect(() => {
    if (wasSyncing.current && syncing === false) void client.invalidateQueries({ queryKey: compareKeys.gurus })
    wasSyncing.current = syncing === true
  }, [syncing, client])
  return result
}

export const useGuruHoldings = (id: string | undefined, top = 20) =>
  useQuery({
    queryKey: compareKeys.guruHoldings(id ?? '', top),
    queryFn: () => compareApi.guruHoldings(id ?? '', top),
    enabled: id !== undefined,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  })

/** Asks the server to refresh every investor (202); the compare query then polls while it runs. */
export function useSyncGurus() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: compareApi.syncGurus,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: compareKeys.gurus })
      void client.invalidateQueries({ queryKey: compareKeys.guruCompare })
    },
  })
}

/** My history beside benchmarks fed with the same cash flows. Disabled with no symbols. */
export const useBenchmark = (symbols: string[], start?: string, enabled = true) =>
  useQuery({
    queryKey: compareKeys.benchmark(symbols, start),
    queryFn: () => compareApi.benchmark(symbols, start),
    enabled: enabled && symbols.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  })

// --- US House members' trade disclosures (Compare page, asset detail). Keys under ['congress']. ---

/** Upper-cased, de-duplicated and sorted, so the same holdings in any order share one cache entry. */
const congressSymbolKey = (symbols: string[]) =>
  Array.from(new Set(symbols.map((s) => s.toUpperCase()))).sort().join(',')

/**
 * House members' trades in my symbols over the last `days`. Disabled with no symbols. A first visit
 * starts a background sync on the server and answers `syncing: true`; the hook then polls every
 * 15s until the server says it is done.
 */
export const useCongressTrades = (symbols: string[], days = 180) => {
  const key = congressSymbolKey(symbols)
  return useQuery({
    queryKey: ['congress', 'trades', key, days] as const,
    queryFn: () => congressApi.trades(key.split(','), days),
    enabled: key.length > 0,
    staleTime: 5 * 60_000,
    refetchInterval: (q) => pollDelay(q.state.data?.syncing, q.state.error, 15_000),
  })
}

/** The trades response carries the same status; this is for screens without symbols to ask about. */
export const useCongressStatus = (enabled = true) =>
  useQuery({
    queryKey: ['congress', 'status'] as const,
    queryFn: congressApi.status,
    staleTime: 5 * 60_000,
    enabled,
  })

/** Asks the server for the next batch of filings (202); every congress query then refetches. */
export function useSyncCongress() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: congressApi.sync,
    onSuccess: () => void client.invalidateQueries({ queryKey: ['congress'] }),
  })
}
