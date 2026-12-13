// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, renderHook } from '@testing-library/react'

import type { QueueEntry } from '@/lib/types'
import type { OperatorStreamHandlers } from './operator-stream'

const listQueue = vi.fn(async () => [] as QueueEntry[])
const subscribe = vi.fn((_listener: () => void) => () => {})
let offline = false
let handlers: OperatorStreamHandlers | null = null
let openCalls = 0
const close = vi.fn()

vi.mock('@/api', () => ({ api: () => ({ listQueue, subscribe }) }))
vi.mock('@/api/http-client', () => ({
  queueEntryFromApi: (value: unknown) => {
    const raw = value as Record<string, unknown>
    return { id: raw.handoff_id, status: raw.status === 'accepted' ? 'ACCEPTED' : 'WAITING' }
  },
}))
vi.mock('@/auth/auth-context', () => ({ useAuth: () => ({ user: { token: 'tok' } }) }))
vi.mock('@/lib/config', () => ({
  get isOfflineMode() { return offline },
  config: { reconnectBaseMs: 500, reconnectMaxMs: 8000, reconnectMaxAttempts: 5 },
}))
vi.mock('./operator-stream', () => ({
  openOperatorStream: (_token: string, given: OperatorStreamHandlers) => {
    openCalls += 1
    handlers = given
    return { close }
  },
}))

const { useOperatorConsole } = await import('./use-operator-console')

function eventEntry(id: string, status = 'pending') {
  return { handoff_id: id, status }
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  listQueue.mockReset().mockResolvedValue([])
  subscribe.mockClear()
  close.mockClear()
  handlers = null
  offline = false
  openCalls = 0
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe('useOperatorConsole with P-160', () => {
  it('opens the authenticated event stream and waits for its handshake', () => {
    const { result } = renderHook(() => useOperatorConsole())
    expect(openCalls).toBe(1)
    expect(result.current.live).toBe(false)
    act(() => handlers?.onOpen())
    expect(result.current.live).toBe(true)
  })

  it('replaces entries on snapshots and applies queue updates', () => {
    const { result } = renderHook(() => useOperatorConsole())
    act(() => handlers?.onEvent({ type: 'snapshot', entries: [eventEntry('a'), eventEntry('b')] }))
    expect(result.current.entries.map((item) => item.id)).toEqual(['a', 'b'])

    act(() => handlers?.onEvent({ type: 'queue.updated', entry: eventEntry('b', 'accepted') }))
    expect(result.current.entries.map((item) => item.status)).toEqual(['WAITING', 'ACCEPTED'])
  })

  it('reconnects after an unexpected stream close and closes the stream on unmount', () => {
    vi.useFakeTimers()
    const { unmount } = renderHook(() => useOperatorConsole())
    act(() => handlers?.onClose(1006))
    act(() => vi.advanceTimersByTime(500))
    expect(openCalls).toBe(2)
    unmount()
    expect(close).toHaveBeenCalled()
  })
})

describe('useOperatorConsole offline', () => {
  it('uses the fake store subscription rather than opening a stream', async () => {
    offline = true
    await act(async () => {
      renderHook(() => useOperatorConsole())
      await Promise.resolve()
    })
    expect(listQueue).toHaveBeenCalled()
    expect(subscribe).toHaveBeenCalled()
    expect(openCalls).toBe(0)
  })
})
