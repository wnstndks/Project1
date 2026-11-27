/* oxlint-disable react/only-export-components -- context provider and its hooks live together */
import { createContext, useContext } from 'react'

import type { AuthSession } from '../api/client'

/**
 * What the server said about this browser's session (`GET /api/auth/session`), handed down by the
 * app shell. A context rather than a query hook so that a page rendered on its own (tests, a
 * failed session request) simply sees "not a demo, not a guest room" and works as before.
 */
const SessionContext = createContext<AuthSession | null>(null)

export const SessionProvider = SessionContext.Provider

/**
 * True on the public read-only demo. Screens use it to switch their save buttons off up front;
 * the server refuses the write either way (403 `demo_read_only`).
 */
export function useDemoMode(): boolean {
  return useContext(SessionContext)?.demo_mode === true
}

/**
 * Whether a session payload is a guest room (D-038): an instance lent to a guest for their own
 * holdings. It is writable and always behind the login, unlike the demo. False for no payload
 * (still loading, the request failed), so nothing guest-only shows up by accident. For the pages
 * that read the session query themselves because they sit outside the shell (login) or already
 * hold it (menu).
 */
export function isGuestRoom(session: AuthSession | null | undefined): boolean {
  return session?.guest_room === true
}

/**
 * True inside a guest room. Screens use it for wording only: where the entries are kept and who
 * reads a photo are different for a guest than for the owner at their own PC. Nothing is
 * switched off by it; a room accepts writes.
 */
export function useGuestRoom(): boolean {
  return isGuestRoom(useContext(SessionContext))
}
