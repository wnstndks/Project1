import type { ReactNode } from 'react'

/**
 * Small line icons for the home page (attention rows, hero buttons). Decorative: the text beside
 * each one carries the meaning, so they are hidden from assistive tech. They take the text
 * colour (`currentColor`), which keeps them inside the CSS-variable palette in both themes.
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

/** Clipboard with a check: my own rules, checked. */
export function RulesIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M9 5H6.5A1.5 1.5 0 0 0 5 6.5v12A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-12A1.5 1.5 0 0 0 17.5 5H15" />
      <rect x="9" y="3.5" width="6" height="3" rx="1" />
      <path d="M9 13.5l2 2 4-4" />
    </Icon>
  )
}

/** Target: the policy I wrote down. */
export function CoachIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="4" />
      <path d="M12 12h.01" />
    </Icon>
  )
}

/** Open book: study material. */
export function LearnIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M12 7c-1.7-1.1-3.9-1.7-6.5-1.7v12c2.6 0 4.8.6 6.5 1.7 1.7-1.1 3.9-1.7 6.5-1.7v-12c-2.6 0-4.8.6-6.5 1.7z" />
      <path d="M12 7v12" />
    </Icon>
  )
}

/** Inbox tray: a dividend or split arrived and waits for a decision. */
export function InboxIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M4 13l2.3-7a1.5 1.5 0 0 1 1.4-1h8.6a1.5 1.5 0 0 1 1.4 1L20 13v4.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z" />
      <path d="M4 13h4.5l1 2h5l1-2H20" />
    </Icon>
  )
}

/** Price tag: an average cost to check. */
export function PriceTagIcon({ className }: IconProps) {
  return (
    <Icon className={className}>
      <path d="M12.6 4H19a1 1 0 0 1 1 1v6.4a1 1 0 0 1-.3.7l-7.6 7.6a1 1 0 0 1-1.4 0l-6.4-6.4a1 1 0 0 1 0-1.4l7.6-7.6a1 1 0 0 1 .7-.3z" />
      <path d="M16 8h.01" />
    </Icon>
  )
}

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
