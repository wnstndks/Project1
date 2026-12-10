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

/** Arrow into a tray: bring holdings in. */
export function ImportIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M12 4v10M8 10l4 4 4-4" />
      <path d="M5 19h14" />
    </Icon>
  )
}
