import { useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { useAuthSession, useLogin } from '../api/hooks'
import { Card, ErrorBox } from '../components/ui'
import { BrandLogo, Wordmark } from '../components/Wordmark'
import { AUTH_TEXT, loginErrorMessage, nextPath } from '../lib/auth'
import { BRAND } from '../lib/brand'
import { NAV_TEXT } from '../lib/nav'
import { isGuestRoom } from '../lib/session'

/**
 * The single-account login (D-035). The password goes to the server once; the session is an
 * HttpOnly cookie this page never reads. On a server without a login (local development, the
 * public demo) there is nothing to do here, so the page leaves for home.
 *
 * In a guest room (D-038) the page says, before the guest types anything, that this is a trial
 * room and whose PC keeps what they enter. This page sits outside the shell, so it reads the
 * session query itself rather than the shell's context.
 */
export function Login() {
  const session = useAuthSession()
  const login = useLogin()
  const location = useLocation()
  const [password, setPassword] = useState('')

  if (session.isPending) {
    return (
      <p role="status" className="py-16 text-center text-sm text-muted">
        {AUTH_TEXT.checking}
      </p>
    )
  }
  if (session.data && !session.data.auth_required) return <Navigate to="/" replace />
  if (session.data?.authenticated) return <Navigate to={nextPath(location.search)} replace />

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!password || login.isPending) return
    // A refused password is cleared, so the same one is not sent again by habit.
    login.mutate(password, { onError: () => setPassword('') })
  }
  const message = login.error
    ? loginErrorMessage(login.error)
    : login.isSuccess
      ? AUTH_TEXT.cookieNotKept // accepted, yet the session check above still says logged out
      : null

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center px-4 py-10">
      <Card>
        <div className="flex items-center gap-2.5">
          <BrandLogo size={36} className="size-9" />
          <div>
            <p className="text-[20px] leading-tight text-ink">
              <Wordmark />
            </p>
            <p className="mt-0.5 text-[13px] leading-snug text-muted">
              {BRAND.nameKo} · {NAV_TEXT.tagline}
            </p>
          </div>
        </div>
        <h1 className="mt-4 text-[20px] font-bold text-ink">{AUTH_TEXT.loginTitle}</h1>
        <p className="mt-1 text-sm text-ink-2">{AUTH_TEXT.loginIntro}</p>
        {isGuestRoom(session.data) && (
          // Plain gray on purpose: a fact about where the entries are kept. Amber is for things
          // to check and blue for links, and this is neither.
          <p role="note" className="mt-3 rounded-xl bg-fill px-3 py-2.5 text-[13px] text-ink-2">
            {AUTH_TEXT.guestRoomNotice}
          </p>
        )}
        {session.error ? (
          <div className="mt-4">
            <ErrorBox error={session.error} />
          </div>
        ) : null}
        <form onSubmit={submit} className="mt-5 space-y-3">
          {/* One account, so no name to type; password managers still want a field to file it under. */}
          <input type="text" name="username" autoComplete="username" value="asset-manager" readOnly hidden />
          <label className="block text-sm">
            <span className="text-ink-2">{AUTH_TEXT.passwordLabel}</span>
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              autoFocus
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-invalid={message ? true : undefined}
              aria-describedby={message ? 'login-message' : undefined}
              className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2.5 text-[15px] outline-none focus:border-accent"
            />
          </label>
          {message && (
            <p id="login-message" role="alert" className="text-sm text-warn">
              {message}
            </p>
          )}
          <button
            type="submit"
            disabled={login.isPending}
            className="w-full rounded-xl bg-ink py-3 text-[15px] font-semibold text-surface disabled:opacity-50"
          >
            {login.isPending ? AUTH_TEXT.submitting : AUTH_TEXT.submit}
          </button>
        </form>
      </Card>
    </main>
  )
}
