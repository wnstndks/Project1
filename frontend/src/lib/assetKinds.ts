import type { AssetKind } from '../api/client'

/**
 * Words around the server's kind badge and one-liner (plan L, part B). The badge label, the line
 * and the leveraged/inverse caution are the server's (`GET /api/fundamentals/kinds`, from
 * `data.etf_catalog`); the screen only frames them. Facts about the asset: no colour of gain or
 * loss, no amber (nothing to check), no advice.
 */
export const KIND_TEXT = {
  /** Read before the badge by a screen reader: "종류 ETF". */
  badgeLabel: '종류',
  /** Before the daily-reset caution of a leveraged or inverse fund. */
  cautionLead: '알아 둘 점',
} as const

/**
 * The phone row's short form of the server line, so a figure inside it ("3배", "500개") is not
 * cut off by the ellipsis of a narrow row: a fund's name without its issuer (`short_ko`, else the
 * full Korean name), a stock's sector, a coin's
 * line (which has no figures). Null when there is none; the wide row and the asset page keep the
 * full line.
 */
export function shortKindLine(kind: AssetKind | undefined): string | null {
  if (!kind) return null
  if (kind.kind === 'etf') return kind.short_ko ?? kind.name_ko ?? null
  if (kind.kind === 'stock') return kind.sector_ko ? `${kind.sector_ko} 업종` : null
  return kind.one_line_ko
}

/** The kinds joined by symbol; a symbol the server did not answer for is simply absent. */
export function kindsBySymbol(items: readonly AssetKind[] | undefined): Map<string, AssetKind> {
  return new Map((items ?? []).map((k) => [k.symbol, k]))
}

/** The symbols of a list as one stable request: the home sort order must not refetch it. */
export function kindsRequest(symbols: readonly string[]): string[] {
  return [...new Set(symbols)].sort()
}
