import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import { api } from '@/api'
import { getSessionToken, setSessionToken } from '@/api/session-token'
import { isOfflineMode } from '@/lib/config'
import { maskPhone } from '@/lib/pii'
import type { AuthUser } from '@/lib/types'

const STORAGE_KEY = 'alosm.session.v1'

/**
 * Where the session is in its lifecycle.
 *
 * `restoring` is the state this file existed without, and its absence was the
 * whole of the "reload signs me out" bug. A reloaded page cannot know whether
 * it is signed in until the server answers, and during that gap `App.tsx` saw
 * `user === null` and drew the landing screen. By the time the answer arrived
 * the customer had already concluded they were signed out.
 */
export type AuthStatus = 'restoring' | 'authenticated' | 'anonymous'

interface AuthContextValue {
  user: AuthUser | null
  status: AuthStatus
  signIn: (user: AuthUser) => void
  signOut: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

/**
/**
 * What may be written to `localStorage`.
 *
 * Only a masked phone, and never the token — `session-token.ts` owns that and
 * keeps it in `sessionStorage`, which dies with the tab. `maskPhone` is
 * idempotent, so re-masking a restored session is safe.
 */
export function persistable(user: AuthUser): AuthUser {
  const { token: _token, ...rest } = user
  return rest.phone ? { ...rest, phone: maskPhone(rest.phone) } : rest
}

function readStored(): AuthUser | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as AuthUser) : null
  } catch {
    return null
  }
}

/**
 * The first status a page load can be sure of, before any network call.
 *
 * Offline mode has no server and no credential, so a stored profile is the
 * whole truth and restoring is instant. In `http` mode a stored profile means
 * nothing without a live token, and the token means nothing until the server
 * confirms it — so the honest starting point is `restoring` when a token is
 * present and `anonymous` when it is not.
 */
function initialStatus(): AuthStatus {
  if (isOfflineMode) return readStored() ? 'authenticated' : 'anonymous'
  return getSessionToken() ? 'restoring' : 'anonymous'
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => (isOfflineMode ? readStored() : null))
  const [status, setStatus] = useState<AuthStatus>(initialStatus)

  const signIn = useCallback((next: AuthUser) => {
    setSessionToken(next.token ?? null)
    setUser(next)
    setStatus('authenticated')
  }, [])

  const signOut = useCallback(() => {
    setSessionToken(null)
    setUser(null)
    setStatus('anonymous')
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.removeItem(STORAGE_KEY)
      } catch {
        /* nothing to clear */
      }
    }
  }, [])

  /*
   * Re-establish an `http` session after a reload.
   *
   * The stored profile is *not* trusted: `GET /auth/session` re-states who the
   * token belongs to, and that answer wins. A role read back from
   * `localStorage` is client-controlled data, and in v2 the role picks the
   * whole console — so it must come from the server, never from storage. A
   * 401 — a token the server forgot, or a restarted gateway — signs the
   * session out rather than leaving a page half-authenticated.
   */
  useEffect(() => {
    if (isOfflineMode) return
    if (!getSessionToken()) return

    let cancelled = false
    void api()
      .currentSession()
      .then((confirmed) => {
        if (cancelled) return
        // Keep the token: the response carries the server's copy, but if it
        // ever omitted one, dropping ours would sign the customer out.
        setUser({ ...confirmed, token: confirmed.token ?? getSessionToken() ?? undefined })
        setStatus('authenticated')
      })
      .catch(() => {
        if (cancelled) return
        setSessionToken(null)
        setUser(null)
        setStatus('anonymous')
      })
    return () => {
      cancelled = true
    }
  }, [])

  // The profile is a convenience for offline mode, where there is no server to
  // ask. In `http` mode the server is the source, so nothing is written.
  useEffect(() => {
    if (typeof window === 'undefined' || !isOfflineMode) return
    try {
      if (user) window.localStorage.setItem(STORAGE_KEY, JSON.stringify(persistable(user)))
      else window.localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* storage unavailable; the session still works for this page view */
    }
  }, [user])

  const value = useMemo(
    () => ({ user, status, signIn, signOut }),
    [user, status, signIn, signOut],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>')
  return context
}
