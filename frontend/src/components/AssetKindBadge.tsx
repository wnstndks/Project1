import type { AssetKind } from '../api/client'
import { KIND_TEXT } from '../lib/assetKinds'

/**
 * The neutral 주식 / ETF / 코인 badge. Grey on purpose: colour is left to gains, losses and things
 * to check, and the badge is none of them.
 */
export function KindBadge({ kind, className = '' }: { kind: AssetKind; className?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-md bg-fill px-1.5 text-[13px] font-medium leading-5 text-ink-2 ${className}`}
      data-kind={kind.kind}
    >
      <span className="sr-only">{KIND_TEXT.badgeLabel} </span>
      {kind.label_ko}
    </span>
  )
}

/** The leveraged / inverse caution in plain grey, or nothing for any other asset. */
export function KindCaution({ kind, className = '' }: { kind?: AssetKind; className?: string }) {
  if (!kind?.caution_ko) return null
  return (
    <p className={`text-[13px] leading-5 text-ink-2 ${className}`} data-testid="kind-caution">
      <span className="font-semibold">{KIND_TEXT.cautionLead}</span> · {kind.caution_ko}
    </p>
  )
}
