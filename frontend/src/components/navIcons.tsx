import type { ReactNode } from 'react'

/**
 * The shell's icons: hand-drawn outlines on a 24-unit grid, in the text color of whatever holds
 * them (`stroke="currentColor"`), so they follow the theme tokens and never carry a gain/loss hue.
 * Decorative only: every icon sits next to its label, hence `aria-hidden`.
 */
type IconProps = { className?: string }

function Icon({ className = 'size-5', children }: IconProps & { children: ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
    >
      {children}
    </svg>
  )
}

/** 홈: a house. */
export function HomeIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M3.5 10.5 12 3.5l8.5 7" />
      <path d="M5.5 9.5V19A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V9.5" />
      <path d="M10 20.5v-5h4v5" />
    </Icon>
  )
}

/** 점검: a clipboard with a tick. */
export function CheckIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M9 5H7.5A1.5 1.5 0 0 0 6 6.5v12A1.5 1.5 0 0 0 7.5 20h9a1.5 1.5 0 0 0 1.5-1.5v-12A1.5 1.5 0 0 0 16.5 5H15" />
      <rect x="9" y="3" width="6" height="4" rx="1" />
      <path d="m9.2 13.3 2 2 3.8-4.2" />
    </Icon>
  )
}

/** 공부: an open book. */
export function LearnIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M12 6.5C10.2 5.2 7.8 4.5 5 4.5a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1c2.8 0 5.2.7 7 2" />
      <path d="M12 6.5c1.8-1.3 4.2-2 7-2a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1c-2.8 0-5.2.7-7 2" />
      <path d="M12 6.5v14" />
    </Icon>
  )
}

/** 전체: four tiles. */
export function MenuIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <rect x="4" y="4" width="6.5" height="6.5" rx="1.5" />
      <rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" />
      <rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" />
      <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" />
    </Icon>
  )
}

/** 종목 검색: a magnifying glass. */
export function SearchIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4 4" />
    </Icon>
  )
}

/** Opens something: points right. */
export function ChevronRightIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="m9 5 7 7-7 7" />
    </Icon>
  )
}

/** Goes back: points left. */
export function ChevronLeftIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="m15 5-7 7 7 7" />
    </Icon>
  )
}

/** 거래 내역: a receipt. */
export function TransactionsIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M6 3.5h12v17l-3-2-3 2-3-2-3 2z" />
      <path d="M9 8.5h6M9 12.5h6" />
    </Icon>
  )
}

/** 가져오기: an arrow into a tray. */
export function ImportIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M12 4v10.5" />
      <path d="m8 10.5 4 4 4-4" />
      <path d="M4.5 15.5v3A1.5 1.5 0 0 0 6 20h12a1.5 1.5 0 0 0 1.5-1.5v-3" />
    </Icon>
  )
}

/** 내 자산 자세히: a pie with one slice marked. */
export function PortfolioIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 3.5V12h8.5" />
    </Icon>
  )
}

/** 투자자 비교: two people. */
export function CompareIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="9" cy="8.5" r="3" />
      <path d="M3.5 19.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5" />
      <path d="M15.5 5.8a3 3 0 0 1 0 5.4" />
      <path d="M17 14.8c2 .6 3.5 2.3 3.5 4.7" />
    </Icon>
  )
}

/**
 * 장기 시뮬레이션: one path that fans out into a range. Deliberately not a single rising line,
 * because the simulation shows a spread of outcomes, not a direction.
 */
export function ProjectionIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 4v16h16" />
      <path d="M7.5 14.5 12 12l7.5-4.5" />
      <path d="m12 12 7.5 3.5" />
    </Icon>
  )
}

/** 내 투자 한눈에: a card with a big figure and two short lines. */
export function WelcomeIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <rect x="3.5" y="5" width="17" height="14" rx="2" />
      <path d="M7 10h6" />
      <path d="M7 14h10" />
    </Icon>
  )
}

/** 내 기준: three sliders, the three settings set together. */
export function StandardIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M5 4.5v15M12 4.5v15M19 4.5v15" />
      <circle cx="5" cy="14" r="2" />
      <circle cx="12" cy="9" r="2" />
      <circle cx="19" cy="15.5" r="2" />
    </Icon>
  )
}

/** 내 규칙 점검: a ruler. */
export function RulesIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <rect x="3.5" y="8" width="17" height="8" rx="1.5" />
      <path d="M7.5 8v3M11 8v4M14.5 8v3M18 8v4" />
    </Icon>
  )
}

/** 포트폴리오 코치: a target, the policy I wrote down. */
export function CoachIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="4" />
      <path d="M12 12h.01" />
    </Icon>
  )
}

/** 표시 통화: two arrows passing each other. */
export function CurrencyIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 8.5h13.5" />
      <path d="m14 5 3.5 3.5L14 12" />
      <path d="M20 15.5H6.5" />
      <path d="m10 12-3.5 3.5L10 19" />
    </Icon>
  )
}

/** 화면 테마: a disc, half light and half dark. */
export function ThemeIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" stroke="none" />
    </Icon>
  )
}

/** 로그아웃: an arrow leaving a door. */
export function LogoutIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M10 4H6.5A1.5 1.5 0 0 0 5 5.5v13A1.5 1.5 0 0 0 6.5 20H10" />
      <path d="m14 8 4 4-4 4" />
      <path d="M18 12H9.5" />
    </Icon>
  )
}
