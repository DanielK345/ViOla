// @vitest-environment jsdom

/**
 * Loading state and double-submit guard for the "Xử lý xong" (resolve
 * conversation) button. Error *display* is deliberately not this hook's
 * concern — see the file-level comment in use-resolve-conversation.ts — so
 * these tests only cover what the hook itself owns: which id is in flight,
 * and refusing a second call while the first is still running.
 */

import { act } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'

import { useResolveConversation } from './use-resolve-conversation'

afterEach(() => {
  cleanup()
})

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('useResolveConversation', () => {
  it('starts with nothing resolving', () => {
    const { result } = renderHook(() => useResolveConversation())
    expect(result.current.resolvingId).toBeNull()
  })

  it('marks the given id as resolving while the action is in flight', async () => {
    const { result } = renderHook(() => useResolveConversation())
    const { promise, resolve } = deferred<void>()
    const action = vi.fn(() => promise)

    let call: Promise<void> = Promise.resolve()
    act(() => {
      call = result.current.resolveConversation('HO-1', action)
    })
    expect(result.current.resolvingId).toBe('HO-1')

    await act(async () => {
      resolve()
      await call
    })
    expect(result.current.resolvingId).toBeNull()
    expect(action).toHaveBeenCalledTimes(1)
  })

  it('clears resolvingId even when the action rejects, and rethrows', async () => {
    const { result } = renderHook(() => useResolveConversation())
    const action = vi.fn(() => Promise.reject(new Error('Máy chủ từ chối.')))

    await act(async () => {
      await expect(result.current.resolveConversation('HO-1', action)).rejects.toThrow(
        'Máy chủ từ chối.',
      )
    })
    expect(result.current.resolvingId).toBeNull()
  })

  it('ignores a second call for the same id while the first is still running', async () => {
    const { result } = renderHook(() => useResolveConversation())
    const { promise, resolve } = deferred<void>()
    const action = vi.fn(() => promise)

    let first: Promise<void> = Promise.resolve()
    act(() => {
      first = result.current.resolveConversation('HO-1', action)
    })
    // A double-click before the first request settles.
    await act(async () => {
      await result.current.resolveConversation('HO-1', action)
    })
    expect(action).toHaveBeenCalledTimes(1)

    await act(async () => {
      resolve()
      await first
    })
    expect(result.current.resolvingId).toBeNull()
  })

  it('ignores a call for a different id while one is already running', async () => {
    const { result } = renderHook(() => useResolveConversation())
    const { promise, resolve } = deferred<void>()
    const action = vi.fn(() => promise)

    let first: Promise<void> = Promise.resolve()
    act(() => {
      first = result.current.resolveConversation('HO-1', action)
    })
    await act(async () => {
      await result.current.resolveConversation('HO-2', action)
    })
    expect(action).toHaveBeenCalledTimes(1)
    // Still the first id — a second row cannot piggyback a resolve while
    // this one hasn't finished.
    expect(result.current.resolvingId).toBe('HO-1')

    await act(async () => {
      resolve()
      await first
    })
  })

  it('allows resolving again once the previous call has settled', async () => {
    const { result } = renderHook(() => useResolveConversation())
    const action = vi.fn(() => Promise.resolve())

    await act(async () => {
      await result.current.resolveConversation('HO-1', action)
    })
    await act(async () => {
      await result.current.resolveConversation('HO-2', action)
    })

    expect(action).toHaveBeenCalledTimes(2)
    expect(result.current.resolvingId).toBeNull()
  })
})
