/** @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

/**
 * The token store is a module singleton, so every case needs a fresh copy of
 * the module *and* a clean `sessionStorage` — otherwise the in-memory variable
 * from the previous test answers before storage is ever consulted.
 */
async function freshModule() {
  vi.resetModules()
  return import('./session-token')
}

beforeEach(() => {
  window.sessionStorage.clear()
  window.localStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('session token', () => {
  it('survives a page load — the whole point of the change', async () => {
    const first = await freshModule()
    first.setSessionToken('a-real-bearer-token')

    // A reload keeps the tab and its `sessionStorage`, and re-evaluates every
    // module, so the in-memory copy is gone.
    const afterReload = await freshModule()

    expect(afterReload.getSessionToken()).toBe('a-real-bearer-token')
  })

  it('is not written where it would outlive the tab', async () => {
    const store = await freshModule()
    store.setSessionToken('a-real-bearer-token')

    // `localStorage` survives the tab closing, which is exactly what v0's note
    // warned about. Nothing may put a credential there.
    expect(JSON.stringify(window.localStorage)).not.toContain('a-real-bearer-token')
    expect(window.sessionStorage.getItem('alosm.token.v1')).toBe('a-real-bearer-token')
  })

  it('clears storage on sign-out, not just memory', async () => {
    const store = await freshModule()
    store.setSessionToken('a-real-bearer-token')

    store.setSessionToken(null)

    expect(store.getSessionToken()).toBeNull()
    expect(window.sessionStorage.getItem('alosm.token.v1')).toBeNull()
    const afterReload = await freshModule()
    expect(afterReload.getSessionToken()).toBeNull()
  })

  it('reads back what it just wrote without touching storage again', async () => {
    const store = await freshModule()
    store.setSessionToken('t')
    const spy = vi.spyOn(window.sessionStorage, 'getItem')

    expect(store.getSessionToken()).toBe('t')

    expect(spy).not.toHaveBeenCalled()
  })

  it('still works for this page view when storage is blocked', async () => {
    // Private windows and some embedded views throw on access rather than
    // returning null. A credential holder that throws takes the app down.
    vi.spyOn(window.sessionStorage, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError')
    })
    const store = await freshModule()

    expect(() => store.setSessionToken('t')).not.toThrow()
    expect(store.getSessionToken()).toBe('t')
  })
})
