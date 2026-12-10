import { BRAND } from '../lib/brand'
import { NAV_TEXT } from '../lib/nav'

/**
 * The drawn name: "KNOW" heavy in the brand colour, "money" light in ink, in the app's own font
 * (no web font is loaded: the deployed CSP allows none). Assistive tech reads the plain name
 * "Know Money" instead of the two styled words, so a link around this is named "Know Money".
 * Size comes from the caller's font size.
 */
export function Wordmark({ className = '' }: { className?: string }) {
  return (
    <span className={`whitespace-nowrap tracking-[-0.01em] ${className}`}>
      <span aria-hidden="true">
        <span className="font-extrabold text-brand">{BRAND.strong}</span>{' '}
        <span className="font-normal text-ink">{BRAND.rest}</span>
      </span>
      <span className="sr-only">{NAV_TEXT.brand}</span>
    </span>
  )
}

/** The coin in glasses beside the name: the favicon itself, decoration only. */
export function BrandLogo({ size, className }: { size: number; className: string }) {
  return <img src={NAV_TEXT.logoSrc} alt="" aria-hidden="true" width={size} height={size} className={`shrink-0 ${className}`} />
}
