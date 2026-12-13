// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, renderHook } from '@testing-library/react'

import type { HandoffPayload, QueueEntry, TranscriptEntry } from '@/lib/types'

const getQueueEntry = vi.fn<() => Promise<QueueEntry>>()
vi.mock('@/api', () => ({ api: () => ({ getQueueEntry }) }))

const { useOperatorChat } = await import('./use-operator-chat')

function entry(id: string, role: TranscriptEntry['role'] = 'customer'): TranscriptEntry {
  return { id, role, text: `message-${id}`, at: 1, final: true }
}

function queueEntry(status: QueueEntry['status'] = 'ACCEPTED'): QueueEntry {
  return {
    id: 'HO-1',
    callId: 'call-1',
    status,
    enqueuedAt: 1,
    acceptedAt: 2,
    acceptedBy: 'operator-1',
    resolvedAt: null,
    payload: { schemaVersion: 1, transcript: [entry('customer-1')] } as HandoffPayload,
  }
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  getQueueEntry.mockReset().mockResolvedValue(queueEntry())
})

afterEach(() => cleanup())

describe('useOperatorChat', () => {
  it('does not load context until a handoff is selected', () => {
    renderHook(() => useOperatorChat(null))
    expect(getQueueEntry).not.toHaveBeenCalled()
  })

  it('loads the persisted handoff transcript without opening an unsupported chat socket', async () => {
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await act(async () => { await Promise.resolve() })

    expect(getQueueEntry).toHaveBeenCalledWith('HO-1')
    expect(result.current.entries.map((item) => item.id)).toEqual(['customer-1'])
    expect(result.current.live).toBe(false)
    expect(result.current.available).toBe(false)
  })

  it('marks resolved handoffs closed', async () => {
    getQueueEntry.mockResolvedValueOnce(queueEntry('RESOLVED'))
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await act(async () => { await Promise.resolve() })
    expect(result.current.closed).toBe(true)
  })

  it('clears the previous transcript when switching handoffs', async () => {
    const { result, rerender } = renderHook(({ id }) => useOperatorChat(id), {
      initialProps: { id: 'HO-1' as string | null },
    })
    await act(async () => { await Promise.resolve() })
    expect(result.current.entries).toHaveLength(1)

    rerender({ id: 'HO-2' })
    expect(result.current.entries).toHaveLength(0)
    expect(getQueueEntry).toHaveBeenLastCalledWith('HO-2')
  })
})
