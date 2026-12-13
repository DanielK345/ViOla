// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, renderHook } from '@testing-library/react'

import type { HandoffPayload, QueueEntry, TranscriptEntry } from '@/lib/types'

const getQueueEntry = vi.fn<(id: string) => Promise<QueueEntry>>()
const listHandoffMessages = vi.fn<(id: string) => Promise<TranscriptEntry[]>>()
const sendHandoffMessage = vi.fn<(id: string, text: string) => Promise<TranscriptEntry>>()
vi.mock('@/api', () => ({ api: () => ({ getQueueEntry, listHandoffMessages, sendHandoffMessage }) }))

const { useOperatorChat } = await import('./use-operator-chat')

function entry(id: string, at: number, role: TranscriptEntry['role'] = 'customer'): TranscriptEntry {
  return { id, role, text: `message-${id}`, at, final: true }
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
    payload: { schemaVersion: 1, transcript: [entry('customer-1', 10)] } as HandoffPayload,
  }
}

const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve() })

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  getQueueEntry.mockReset().mockResolvedValue(queueEntry())
  listHandoffMessages.mockReset().mockResolvedValue([entry('operator-1', 30, 'operator'), entry('customer-2', 20)])
  sendHandoffMessage.mockReset().mockImplementation(async (_id, text) => ({ ...entry('sent-1', 40, 'operator'), text }))
})

afterEach(() => cleanup())

describe('useOperatorChat', () => {
  it('does not poll until a handoff is selected', () => {
    renderHook(() => useOperatorChat(null))
    expect(getQueueEntry).not.toHaveBeenCalled()
    expect(listHandoffMessages).not.toHaveBeenCalled()
  })

  it('merges the persisted snapshot transcript with chat messages in time order', async () => {
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await settle()

    expect(getQueueEntry).toHaveBeenCalledWith('HO-1')
    expect(listHandoffMessages).toHaveBeenCalledWith('HO-1')
    expect(result.current.entries.map((item) => item.id)).toEqual(['customer-1', 'customer-2', 'operator-1'])
    expect(result.current.live).toBe(true)
    expect(result.current.available).toBe(true)
  })

  it('is read-only once the handoff is resolved', async () => {
    getQueueEntry.mockResolvedValue(queueEntry('RESOLVED'))
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await settle()

    expect(result.current.closed).toBe(true)
    expect(result.current.available).toBe(false)
    act(() => result.current.send('xin chào'))
    expect(sendHandoffMessage).not.toHaveBeenCalled()
  })

  it('cannot send before the operator has accepted the call', async () => {
    getQueueEntry.mockResolvedValue(queueEntry('WAITING'))
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await settle()

    act(() => result.current.send('xin chào'))
    expect(sendHandoffMessage).not.toHaveBeenCalled()
  })

  it('sends trimmed text and shows it without waiting for the next poll', async () => {
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await settle()

    act(() => result.current.send('  em nghe đây  '))
    await settle()

    expect(sendHandoffMessage).toHaveBeenCalledWith('HO-1', 'em nghe đây')
    expect(result.current.entries.at(-1)?.text).toBe('em nghe đây')
  })

  it('marks the chat offline when the server cannot be reached', async () => {
    getQueueEntry.mockRejectedValue(new Error('network'))
    const { result } = renderHook(() => useOperatorChat('HO-1'))
    await settle()

    expect(result.current.live).toBe(false)
  })

  it('clears the previous transcript when switching handoffs', async () => {
    const { result, rerender } = renderHook(({ id }) => useOperatorChat(id), {
      initialProps: { id: 'HO-1' as string | null },
    })
    await settle()
    expect(result.current.entries.length).toBeGreaterThan(0)

    rerender({ id: 'HO-2' })
    expect(result.current.entries).toHaveLength(0)
    expect(getQueueEntry).toHaveBeenLastCalledWith('HO-2')
  })
})
