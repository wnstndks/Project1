import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RuleCheckAll, RuleSettings } from '../api/client'
import { ApiError } from '../api/errors'
import { ERROR_TEXT } from '../lib/errorText'
import { RULE_SKIPPED_KO } from '../lib/rules'
import type { StandardState } from '../lib/standard'
import { ownStandardClaims } from '../testing/ownStandardWords'
import { Rules } from './Rules'

// Synthetic values only (public repo): CCC is a made-up ticker.
const globalRule = {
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
}
const cryptoRule = { cut_loss_pct: 25, trailing_drop_pct: 30, add_step_pct: 8 }
const settings = {
  global: globalRule,
  crypto: cryptoRule,
  targets: {},
  defaults: { global: globalRule, crypto: cryptoRule },
  warnings: [],
  updated_at: null,
  live_trading: false,
} as unknown as RuleSettings

const check = {
  checks: [],
  // An older server's engine reason: never drawn as it is (ISSUE-084).
  skipped: [{ symbol: 'CCC', reason: 'avg_cost and price must be positive numbers' }],
  total_risk_pct_equity: null,
  kill_switch: { tripped: false, reason_code: null, detail: '', since: null },
  live_trading: false,
  labels: { status: { cut: '팔지 다시 볼 때', add: '더 살지 볼 때', hold: '그대로 두기' }, block: {}, prob_caveat: '' },
  settings_notes: [],
  checked_at: '2026-11-30T01:00:00',
} as unknown as RuleCheckAll

type Q = { data?: unknown; error?: unknown }
const state: { settings: Q; holdings: Q; check: Q; standard: StandardState; saveError: unknown } = {
  settings: { data: settings },
  holdings: { data: [] },
  check: { data: check },
  standard: { saved: false, defaultLabel: '보통' },
  saveError: null,
}

vi.mock('../api/hooks', () => ({
  useRuleSettings: () => ({ data: state.settings.data, error: state.settings.error ?? null }),
  useHoldings: () => ({ data: state.holdings.data, error: state.holdings.error ?? null }),
  useUpdateRuleSettings: () => ({ mutateAsync: vi.fn(), isPending: false, isSuccess: false, error: state.saveError }),
  useStandardState: () => state.standard,
  useRuleCheck: () => ({ data: state.check.data, error: state.check.error ?? null, isFetching: false }),
  useUsdKrw: () => ({ data: { price: 1400 } }),
}))

function renderPage() {
  return render(
    <MemoryRouter>
      <Rules />
    </MemoryRouter>,
  )
}

function reset() {
  state.settings = { data: settings }
  state.holdings = { data: [] }
  state.check = { data: check }
  state.standard = { saved: false, defaultLabel: '보통' }
  state.saveError = null
}

describe('Rules page', () => {
  afterEach(() => {
    cleanup()
    reset()
  })

  it('never calls the rules the reader\'s own before a standard was chosen (D-040, ISSUE-081)', () => {
    renderPage()
    expect(ownStandardClaims(document.body.textContent ?? '')).toEqual([])
    expect(document.body.textContent).toContain('기본 기준(보통)')
  })

  it('says a skipped symbol in plain words, never the engine reason (ISSUE-084)', () => {
    renderPage()
    expect(screen.getByText(RULE_SKIPPED_KO)).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('avg_cost')
  })

  it('says a provider outage is an outage, never "search for a ticker" (ISSUE-084)', () => {
    state.settings = { error: new ApiError(502, 'KRW=X 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요') }
    state.check = { error: new ApiError(404, "Unknown symbol 'KRW=X'") }
    renderPage()
    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toContain(ERROR_TEXT.upstream)
    expect(document.body.textContent).not.toContain('티커')
    expect(document.body.textContent).not.toContain('Unknown symbol')
  })

  it('shows the server sentence as it is when a short average is not shorter (ISSUE-089)', () => {
    // The user's to fix (422): the sentence names both periods, nothing is rewritten.
    const sentence = '짧은 이동평균 기간(200일)은 긴 이동평균 기간(20일)보다 짧아야 해요.'
    state.saveError = new ApiError(422, sentence, 'invalid_rule_settings')
    renderPage()
    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toContain(sentence)
    expect(alerts).not.toContain(ERROR_TEXT.upstream)
  })
})
