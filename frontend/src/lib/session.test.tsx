import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it } from 'vitest'

import type { AuthSession, Transaction } from '../api/client'
import { BulkDelete } from '../components/BulkDelete'
import { AUTH_TEXT } from './auth'
import { isGuestRoom, SessionProvider, useDemoMode, useGuestRoom } from './session'

const demo: AuthSession = { auth_required: false, authenticated: false, demo_mode: true, guest_room: false }
const mine: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: false }
// A room lent to a guest: writable and always behind the login.
const room: AuthSession = { auth_required: true, authenticated: true, demo_mode: false, guest_room: true }

function Probe() {
  return <span data-testid="demo">{String(useDemoMode())}</span>
}

function RoomProbe() {
  return <span data-testid="room">{String(useGuestRoom())}</span>
}

const withSession = (session: AuthSession | null, children: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      {session ? <SessionProvider value={session}>{children}</SessionProvider> : children}
    </QueryClientProvider>,
  )

// Synthetic rows only; the note is the one the backend puts on screenshot imports.
const rows = [
  { id: 1, symbol: 'AAA', note: '스크린샷 가져오기' },
  { id: 2, symbol: 'BBB', note: null },
] as unknown as Transaction[]

afterEach(cleanup)

describe('useDemoMode', () => {
  it('is true only inside the demo session', () => {
    withSession(demo, <Probe />)
    expect(screen.getByTestId('demo')).toHaveTextContent('true')
    cleanup()
    withSession(mine, <Probe />)
    expect(screen.getByTestId('demo')).toHaveTextContent('false')
  })

  it('is false for a page rendered on its own, so nothing is switched off by accident', () => {
    withSession(null, <Probe />)
    expect(screen.getByTestId('demo')).toHaveTextContent('false')
  })
})

describe('useGuestRoom', () => {
  it('is true only inside a guest room, which is not the demo', () => {
    withSession(room, <RoomProbe />)
    expect(screen.getByTestId('room')).toHaveTextContent('true')
    cleanup()
    // A room is writable: it must not be mistaken for the read-only demo, nor the demo for a room.
    withSession(room, <Probe />)
    expect(screen.getByTestId('demo')).toHaveTextContent('false')
    cleanup()
    for (const session of [demo, mine]) {
      withSession(session, <RoomProbe />)
      expect(screen.getByTestId('room')).toHaveTextContent('false')
      cleanup()
    }
  })

  it('is false while the session is unknown (still loading, the request failed, a page on its own)', () => {
    withSession(null, <RoomProbe />)
    expect(screen.getByTestId('room')).toHaveTextContent('false')
    expect(isGuestRoom(undefined)).toBe(false)
    expect(isGuestRoom(null)).toBe(false)
  })

  it('reads the payload the same way for the pages that hold the session query themselves', () => {
    expect(isGuestRoom(room)).toBe(true)
    expect(isGuestRoom(mine)).toBe(false)
    expect(isGuestRoom(demo)).toBe(false)
    // A server from before the field existed sends none: not a room.
    expect(isGuestRoom({ auth_required: true, authenticated: true, demo_mode: false } as AuthSession)).toBe(false)
  })
})

describe('a write screen in a guest room', () => {
  it('leaves its buttons on: a room accepts writes', () => {
    withSession(room, <BulkDelete transactions={rows} />)
    for (const name of ['전체 삭제', '가져온 거래만 삭제 (1)']) {
      const button = screen.getByRole('button', { name })
      expect(button).toBeEnabled()
      expect(button).not.toHaveAttribute('title')
    }
  })
})

describe('a write screen on the demo', () => {
  it('switches its buttons off and says why', () => {
    withSession(demo, <BulkDelete transactions={rows} />)
    for (const name of ['전체 삭제', '가져온 거래만 삭제 (1)']) {
      const button = screen.getByRole('button', { name })
      expect(button).toBeDisabled()
      expect(button).toHaveAttribute('title', AUTH_TEXT.demoReadOnly)
    }
  })

  it('leaves the same buttons alone on my own instance', () => {
    withSession(mine, <BulkDelete transactions={rows} />)
    for (const name of ['전체 삭제', '가져온 거래만 삭제 (1)']) {
      const button = screen.getByRole('button', { name })
      expect(button).toBeEnabled()
      expect(button).not.toHaveAttribute('title')
    }
  })
})
