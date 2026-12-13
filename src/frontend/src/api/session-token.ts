/**
 * Bearer token holder.
 *
 * The `ApiClient` singleton is created outside React, so it cannot read the
 * auth context. This module is the one seam between them: `AuthProvider`
 * writes the token here on sign-in, `createHttpApiClient` reads it per request.
 *
 * ## Why `sessionStorage`, and why not the other two
 *
 * v0 kept the token in a module variable and nowhere else, with the reasoning
 * that persisting it "would leave a usable credential on a shared machine
 * after the tab closes". The concern is right; the conclusion overshot. The
 * cost was that **every page reload signed the customer out** — mid-booking,
 * on a refresh they did not mean to make.
 *
 * `sessionStorage` answers the actual objection: it is cleared when the tab
 * closes, so nothing outlives the sitting. It is also per-tab, so a second tab
 * starts signed out rather than inheriting a session.
 *
 * `localStorage` would survive the tab and is therefore exactly what the v0
 * note warned about. It is still used for the *masked* profile in offline mode
 * — see `auth-context.tsx` — but never for a token.
 *
 * What this does **not** buy is XSS protection. Injected script in a SPA can
 * read the module variable just as easily as it can read storage; the honest
 * defence there is a server-set `HttpOnly` cookie, which is a backend change
 * and an open decision in the PRD. This bounds *persistence*, not *access*.
 */

const STORAGE_KEY = 'alosm.token.v1'

let token: string | null = null

/** Storage throws in some embedded and private contexts; never let it escape. */
function safeSession(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.sessionStorage
  } catch {
    return null
  }
}

export function setSessionToken(value: string | null): void {
  token = value
  const store = safeSession()
  if (!store) return
  try {
    if (value) store.setItem(STORAGE_KEY, value)
    else store.removeItem(STORAGE_KEY)
  } catch {
    // Full or blocked. The in-memory copy still serves this page view; the
    // only thing lost is surviving a reload, which is where we started.
  }
}

/**
 * The current token.
 *
 * Falls back to storage because on a fresh page load the first request can be
 * issued before `AuthProvider` has mounted and re-armed the module variable.
 */
export function getSessionToken(): string | null {
  if (token) return token
  const stored = safeSession()?.getItem(STORAGE_KEY) ?? null
  token = stored
  return stored
}
