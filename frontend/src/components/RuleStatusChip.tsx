import { ruleChip, ruleChipTitle, type RuleChipInput } from '../lib/rules'
import { type StandardState, UNKNOWN_STANDARD } from '../lib/standard'

/**
 * Short status of the user's own rule check for list rows and tables: 손절선 아래 (past the stop
 * line, amber), 고점에서 내려옴 or 60일 평균 아래 (trend conditions only, quiet gray), 더 살지 볼 때
 * (accent) and 그대로 두기 (gray). The words come from the check itself (`ruleChip`), so the holdings list, the
 * asset page and the rules page always agree. Text carries the meaning; the tone only echoes it
 * and never uses the gain/loss colours. No price or probability belongs here: those live on the
 * detail card. The hover text names whose rules they are from `std` (the parent's
 * `useStandardState()`): "내가 정한" only once a standard was saved (D-040).
 */
export function RuleStatusChip({
  check,
  className = '',
  std = UNKNOWN_STANDARD,
}: {
  check: RuleChipInput
  className?: string
  std?: StandardState
}) {
  const chip = ruleChip(check)
  return (
    <span
      className={`whitespace-nowrap rounded-md px-1.5 py-0.5 text-[13px] font-semibold ${chip.className} ${className}`}
      title={ruleChipTitle(std)}
    >
      {chip.label}
    </span>
  )
}
