import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { RuleCheckAll } from '../api/client'
import { useRuleCheck, useStandardState } from '../api/hooks'
import { dayUnitKo, displaySymbol, formatKrw, formatKrwShort } from '../lib/format'
import { PRETRADE_ENTRY_LINK_KO, PRETRADE_ENTRY_NEW_LINK_KO, pretradePath } from '../lib/pretrade'
import {
  addPricePhrase,
  addStepPhrase,
  ALREADY_BELOW_STOP_KO,
  alreadyBelowStop,
  blockedPhrase,
  distancePhrase,
  formatInCurrency,
  maPriceKo,
  NEXT_ADD_PRICE_KO,
  OFF_HIGH_IN_PROFIT_KO,
  OFF_HIGH_KO,
  offHighInProfit,
  PROB_FOLD_KO,
  PROB_NO_EDGE_KO,
  probPhrase,
  riskSharePhrase,
  ruleChip,
  ruleProblemLine,
  ruleCardTitle,
  rulesFootnote,
  STOP_LINE_KO,
  TRAILING_STOP_LINE_KO,
  weightRoomPhrase,
} from '../lib/rules'
import { STANDARD_PATH, type StandardState } from '../lib/standard'
import { RuleStatusChip } from './RuleStatusChip'
import { Term } from './Term'
import { Card, Disclosure, ErrorBox, InfoRow, Muted, Skeleton } from './ui'

/**
 * "내 기준으로 보면" on the asset page (plan N; "기본 기준(보통)으로 보면" before a standard was
 * chosen, `ruleCardTitle`): the rules against this position. The average cost and the price are
 * not repeated here: they are the "내 보유" block's, right above (one number, one place); this card
 * has what follows from them (the stop line and how far, the next add-on price, the loss at the
 * stop, how much room the one-holding cap leaves). Levels are in the position's currency (dollars
 * for stocks, won for coins held on Upbit) with a won conversion at today's rate (`fx`) in small
 * print; distances are in that currency too. Everything shown comes from `/api/rules/check`;
 * nothing is recomputed here.
 */
export function RuleCard({ symbol, fx, forecastTrusted = false }: {
  symbol: string
  fx?: number
  /**
   * Whether this symbol's forecast leads (direction and range edge, `forecastLeads`). Without it
   * the range-forecast line is folded with "참고만" (ISSUE-100), so the card never puts forward a
   * forecast figure the same page calls "우위 없음".
   */
  forecastTrusted?: boolean
}) {
  const rules = useRuleCheck()
  // Whose rules the title, the chip's hover text and the footnote name (D-040).
  const std = useStandardState()
  return (
    <Card title={ruleCardTitle(std)}>
      {rules.error ? (
        <ErrorBox error={rules.error} />
      ) : !rules.data ? (
        <Skeleton className="h-40" />
      ) : (
        <RuleCardBody data={rules.data} symbol={symbol} fx={fx} std={std} forecastTrusted={forecastTrusted} />
      )}
    </Card>
  )
}

function RuleCardBody({ data, symbol, fx, std, forecastTrusted }: {
  data: RuleCheckAll
  symbol: string
  fx?: number
  std: StandardState
  forecastTrusted: boolean
}) {
  const check = data.checks.find((c) => c.symbol === symbol)
  if (!check) {
    const skipped = data.skipped.find((s) => s.symbol === symbol)
    return (
      <>
        <Muted>{skipped ? ruleProblemLine(skipped.reason, 'skipped') : '이 종목은 기준으로 점검한 결과가 없어요.'}</Muted>
        <p className="mb-2 text-right">
          <PretradeLink symbol={symbol} label={skipped ? PRETRADE_ENTRY_LINK_KO : PRETRADE_ENTRY_NEW_LINK_KO} />
        </p>
        <Footnote std={std} />
      </>
    )
  }
  const krwPosition = check.currency === 'KRW'
  // Won view of a dollar level at today's rate; a won position needs none.
  const toKrw = (v: number): number | undefined => (krwPosition ? v : fx !== undefined ? v * fx : undefined)
  const inPos = (v: number) => formatInCurrency(v, check.currency)
  const { levels, rule } = check
  const fired = check.triggers.filter((t) => t.kind !== 'info')
  const info = check.triggers.filter((t) => t.kind === 'info')
  const prob = probPhrase(check, data.labels.prob_caveat)
  const riskKrw = toKrw(levels.risk_amount)
  const blocked = blockedPhrase(check.blocked_labels)
  // One stop line: the one the backend uses (`levels.cut_price`, the higher of the two). The
  // other is folded, so a beginner does not have to pick between two "손절선" rows.
  // Which basis set the line is the server's `stop_basis` (and its words `stop_basis_ko`).
  const inUse = check.stop_basis === 'trailing' ? 'high' : 'cost'
  const costDetail = `평균단가보다 ${rule.cut_loss_pct}% 아래`
  const highDetail = `최근 ${rule.trailing_lookback_days}${dayUnitKo(check.asset_type)} 중 가장 높았던 값 ${inPos(levels.trailing_high)}보다 ${rule.trailing_drop_pct}% 아래`
  const basis = `${check.stop_basis_ko} · ${inUse === 'high' ? highDetail : costDetail}`
  const other =
    inUse === 'high'
      ? { name: `평균단가 기준 ${STOP_LINE_KO}`, basis: costDetail, price: levels.cut_loss_price }
      : { name: TRAILING_STOP_LINE_KO, basis: highDetail, price: levels.trailing_stop_price }
  // "이미 손절선 아래" only when the server says `below_stop` (the amber chip's field). In profit
  // and at or under the stop from the recent high, the chip is the grey "고점에서 내려옴", and so
  // are the stop line's note and the loss row (ISSUE-073).
  const below = alreadyBelowStop(check)
  const offHigh = offHighInProfit(check)
  const stopNote = offHigh ? OFF_HIGH_KO : distancePhrase(STOP_LINE_KO, check.cut_distance_pct)
  const room = weightRoomPhrase(check)
  // The label beside the chip, minus what the chip already says: nothing when they are the same
  // words (손절선 아래, 그대로 두기), only the rest when an older label adds to them (`A · B` → `B`).
  const chipLabel = ruleChip(check).label
  const labelRest =
    check.label_ko === chipLabel
      ? undefined
      : check.label_ko.startsWith(`${chipLabel} · `)
        ? check.label_ko.slice(chipLabel.length + 3)
        : check.label_ko

  const addRow = (
    <InfoRow
      label={
        <>
          <Term id="add-on-buy">{NEXT_ADD_PRICE_KO}</Term>
          <Sub>{addStepPhrase(check)}</Sub>
        </>
      }
      value={
        levels.add_price !== null ? (
          <Level main={inPos(levels.add_price)} krw={krwPosition ? undefined : toKrw(levels.add_price)} note={distancePhrase(NEXT_ADD_PRICE_KO, check.add_distance_pct)} />
        ) : (
          <span className="font-normal text-ink-2">{addPricePhrase(check)}</span>
        )
      }
    />
  )

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <RuleStatusChip check={check} std={std} />
        {labelRest && <span className="text-[15px] font-semibold">{labelRest}</span>}
      </div>

      <dl className="divide-y divide-line">
        <InfoRow
          label={
            <>
              {STOP_LINE_KO}
              <Sub>{basis}</Sub>
            </>
          }
          value={<Level main={inPos(levels.cut_price)} krw={krwPosition ? undefined : toKrw(levels.cut_price)} note={stopNote} />}
        />
        {/* Under the stop line the next add-on price is not put forward (ISSUE-097 d): it is in
            the fold below instead. */}
        {!below && addRow}
        {/* One figure, one name per row (ISSUE-100: two averages on one row split at 390px). */}
        <InfoRow
          label={maPriceKo(rule.ma_short)}
          value={levels.ma_short !== null ? inPos(levels.ma_short) : <span className="font-normal text-muted">가격 기록 부족</span>}
        />
        <InfoRow
          label={<Term id="below-60-day-average">{maPriceKo(rule.ma_long)}</Term>}
          value={levels.ma_long !== null ? inPos(levels.ma_long) : <span className="font-normal text-muted">가격 기록 부족</span>}
        />
        {/* How much room the one-holding cap leaves, in the server's words. The weight itself is
            "내 보유"'s (one number, one place). The sentence goes under the name, so the name is
            never broken in two beside it at phone width. */}
        <div className="py-2 text-[15px]" data-testid="cap-room">
          <dt className="whitespace-nowrap text-ink-2">
            <Term id="max-single-weight" />
            {levels.target_weight_pct !== null && <Sub>목표 비중 {levels.target_weight_pct}%</Sub>}
          </dt>
          <dd className="num mt-0.5 text-ink-2">{room ?? '확인 못 함'}</dd>
        </div>
        <InfoRow
          label="손절 시 손실"
          value={
            below || offHigh ? (
              // Already at or under the stop the backend counts no further loss (0): say where the price is instead.
              <span className="font-normal text-ink-2">{below ? ALREADY_BELOW_STOP_KO : OFF_HIGH_IN_PROFIT_KO}</span>
            ) : (
              <>
                약 {riskKrw !== undefined ? formatKrwShort(riskKrw) : inPos(levels.risk_amount)}
                {check.risk_pct_equity !== null && (
                  // Home's name for the whole (ISSUE-106); with cash written down the holdings alone
                  // are named, because the weight on this card then counts that cash (ISSUE-125).
                  <span className="ml-1.5 text-[13px] font-normal text-muted">
                    {riskSharePhrase(check.risk_pct_equity, check.weight_includes_cash)}
                  </span>
                )}
              </>
            )
          }
        />
      </dl>

      <Disclosure summary="다른 손절선 보기">
        <dl className="divide-y divide-line">
          <InfoRow
            label={
              <>
                {other.name}
                <Sub>{other.basis} · 지금은 쓰지 않아요 (더 높은 쪽을 씀)</Sub>
              </>
            }
            value={<Level main={inPos(other.price)} krw={krwPosition ? undefined : toKrw(other.price)} />}
          />
        </dl>
      </Disclosure>

      {below && (
        <Disclosure summary={`${NEXT_ADD_PRICE_KO} 보기`}>
          <dl className="divide-y divide-line">{addRow}</dl>
        </Disclosure>
      )}

      {forecastTrusted ? (
        <p className={`text-sm ${prob.available ? 'text-ink-2' : 'text-muted'}`}>{prob.text}</p>
      ) : (
        // Without an edge the forecast line is not put forward (ISSUE-100): folded, said first.
        <Disclosure summary={PROB_FOLD_KO}>
          <p className="text-sm text-ink-2" data-testid="prob-no-edge">
            {PROB_NO_EDGE_KO} <span className={prob.available ? '' : 'text-muted'}>{prob.text}</span>
          </p>
        </Disclosure>
      )}

      <div>
        <h3 className="text-sm font-semibold">발동한 조건</h3>
        {fired.length ? (
          <ul className="mt-1 space-y-1 text-sm">
            {fired.map((t) => (
              <li key={t.code}>
                <span className="font-medium">{t.label_ko}</span>
                {/* The server's sentence as sent (the 60-day one says "N거래일째예요 (M거래일 이어지면 알려요)"). */}
                <span className="num ml-1.5 text-ink-2">{t.detail}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-sm text-muted">없음</p>
        )}
        {(blocked || info.length > 0 || check.notes.length > 0 || check.history_error || data.kill_switch.tripped) && (
          <ul className="mt-2 space-y-1 text-[13px] text-muted">
            {blocked && <li className="text-ink-2">{blocked}</li>}
            {data.kill_switch.tripped && <li className="text-warn">킬스위치 발동 중: 추가 매수 검토를 하지 않아요 ({data.kill_switch.detail})</li>}
            {info.map((t) => (
              <li key={t.code}>
                <span className="font-medium text-ink-2">{t.label_ko}</span>
                <span className="num ml-1.5">{t.detail}</span>
              </li>
            ))}
            {check.notes.map((n) => <li key={n}>{n}</li>)}
            {check.history_error && <li className="text-warn">{ruleProblemLine(check.history_error, 'history')}</li>}
          </ul>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-muted">
        <span className="num">
          {check.as_of} 마감 기준 · 가격 기록 {check.bars}일
        </span>
        <Link to={STANDARD_PATH} className="font-medium text-accent hover:underline">
          기준 바꾸기 ›
        </Link>
      </div>
      <p>
        <PretradeLink symbol={symbol} label={PRETRADE_ENTRY_LINK_KO} />
      </p>
      <Footnote usdAtTodayRate={!krwPosition && fx !== undefined} std={std} />
    </div>
  )
}

/** Opens "사기 전 확인" with this symbol filled in. Ink, not the accent: it is a way on, not a status. */
function PretradeLink({ symbol, label }: { symbol: string; label: string }) {
  return (
    <Link
      to={pretradePath(displaySymbol(symbol))}
      className="text-[15px] font-semibold text-ink underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-accent"
    >
      {label} ›
    </Link>
  )
}

function Sub({ children }: { children: ReactNode }) {
  return <span className="num block text-[13px] text-muted">{children}</span>
}

/** A level in the position currency, its won view in small print, and the distance under it. */
function Level({ main, krw, note }: { main: string; krw?: number; note?: string }) {
  return (
    <>
      {main}
      {krw !== undefined && <span className="ml-1.5 text-[13px] font-normal text-muted">{formatKrw(krw)}</span>}
      {note && <div className="text-[13px] font-normal text-ink-2">{note}</div>}
    </>
  )
}

/** `usdAtTodayRate`: the won figures beside a dollar position's levels and loss use today's rate. */
function Footnote({ usdAtTodayRate = false, std }: { usdAtTodayRate?: boolean; std: StandardState }) {
  return (
    <p className="text-[13px] text-muted">
      {rulesFootnote(std)}
      {usdAtTodayRate && ' 달러 종목의 원화 금액은 오늘 환율로 환산했습니다.'}
    </p>
  )
}
