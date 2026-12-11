import type { ReactNode } from 'react'

/**
 * Small line icons for the home hero's buttons. Decorative: the text beside each one carries the
 * meaning, so they are hidden from assistive tech. They take the text colour (`currentColor`),
 * which keeps them inside the CSS-variable palette in both themes. (The attention-row icons went
 * with the old rows, ISSUE-107; the tab bar has its own set in `navIcons.tsx`.)
 */
function Icon({ children, className = 'size-5' }: { children: ReactNode; className?: string }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
    >
      {children}
    </svg>
  )
}

type IconProps = { className?: string }

export function PlusIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M12 5v14M5 12h14" />
    </Icon>
  )
}

/** The middle of each lens in `GlassesIcon`. */
const LENSES = [7.25, 22.75]

/**
 * The logo's glasses (`public/favicon.svg`), looking (금액 보임) or with the eyes closed in a smile
 * (금액 숨김). Same lenses, bridge and glance to the lower right as the logo, with a thinner rim so
 * rim and eye stay apart at 30x15px, the size it is drawn at. Rim and eyes in ink on a
 * card-coloured lens: dark on white in the light theme, light on dark in the dark one.
 */
export function GlassesIcon({ open }: { open: boolean }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 30 15"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      className="h-[15px] w-[30px] shrink-0 fill-surface text-ink"
    >
      <path d="M14 7.5h2" />
      {LENSES.map((x) => (
        <circle key={x} cx={x} cy={7.5} r={6.25} />
      ))}
      {LENSES.map((x) =>
        open ? (
          <circle key={x} cx={x + 1} cy={8.1} r={2.6} fill="currentColor" stroke="none" />
        ) : (
          <path key={x} d={`M${x - 2.75} 7a3.2 3.2 0 0 0 5.5 0`} fill="none" strokeWidth={1.8} />
        ),
      )}
    </svg>
  )
}

/** Arrow into a tray: bring holdings in. */
export function ImportIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M12 4v10M8 10l4 4 4-4" />
      <path d="M5 19h14" />
    </Icon>
  )
}
