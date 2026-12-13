// @vitest-environment jsdom

/**
 * `/transfer` and `/agent` typed into the manual text box must take the exact
 * path the "Gặp tổng đài" button does — `escalate('CUSTOMER_REQUESTED')` —
 * instead of becoming a `text.input` turn. The server's `detect_handoff_request`
 * only recognises natural Vietnamese phrases, not a slash-command, so a client
 * that sent this as ordinary text would have it treated as a nonsense sentence.
 * See docs/PLAN.md §2-3 and docs/TASKS.md (Task A).
 */

import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'

import { setSessionToken } from '@/api/session-token'
import { EMPTY_SLOT, type CallSnapshot } from '@/lib/types'
import type { ServerEvent } from './call-socket'
import { useSocketCall as useCall } from './use-call-socket'

class FakeWebSocket {
  static OPEN = 1
  static CONNECTING = 0
  static CLOSED = 3
  static instances: FakeWebSocket[] = []

  readyState = FakeWebSocket.CONNECTING
  binaryType = ''
  sent: unknown[] = []
  closed = false
  private listeners = new Map<string, ((event: unknown) => void)[]>()

  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this)
  }

  addEventListener(type: string, handler: (event: unknown) => void) {
    const existing = this.listeners.get(type) ?? []
    this.listeners.set(type, [...existing, handler])
  }

  send(payload: unknown) {
    this.sent.push(payload)
  }

  close() {
    this.closed = true
    this.readyState = FakeWebSocket.CLOSED
  }

  private emit(type: string, event: unknown) {
    for (const handler of this.listeners.get(type) ?? []) handler(event)
  }

  open() {
    this.readyState = FakeWebSocket.OPEN
    this.emit('open', {})
  }

  deliver(event: ServerEvent) {
    this.emit('message', { data: JSON.stringify(event) })
  }

  get parsedSent() {
    return this.sent
      .filter((p): p is string => typeof p === 'string')
      .map((p) => JSON.parse(p) as { type: string; [key: string]: unknown })
  }
}

function snapshot(overrides: Partial<CallSnapshot> = {}): CallSnapshot {
  return {
    callId: 'CA-TEST',
    customerPhoneMasked: '090***1234',
    status: 'COLLECTING_INTENT',
    intent: 'UNKNOWN',
    intentConfidence: 0,
    lastSttConfidence: null,
    pickup: { ...EMPTY_SLOT },
    destination: { ...EMPTY_SLOT },
    vehicleId: null,
    schedule: null,
    fare: null,
    tripReference: null,
    recognitionFailures: 0,
    clarificationAttempts: 0,
    intentAttempts: 0,
    scheduleAttempts: 0,
    handoffReason: null,
    endRequest: 'NONE',
    lastError: null,
    startedAt: Date.now(),
    version: 0,
    ...overrides,
  }
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  FakeWebSocket.instances = []
  vi.stubGlobal('WebSocket', FakeWebSocket)
  setSessionToken('test-token')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  setSessionToken(null)
})

/** Renders the hook, starts the call, and opens the underlying socket. */
async function startedCall() {
  const { result } = renderHook(() => useCall())
  await act(async () => {
    void result.current.start()
    await Promise.resolve()
  })
  const ws = FakeWebSocket.instances[0]
  act(() => ws.open())
  return { result, ws }
}

describe('useCall — manual /transfer command', () => {
  it('routes /transfer to handoff.request, not text.input', async () => {
    const { result, ws } = await startedCall()

    await act(async () => {
      await result.current.submitUtterance('/transfer')
    })

    expect(ws.parsedSent).toContainEqual(
      expect.objectContaining({ type: 'handoff.request', reason: 'CUSTOMER_REQUESTED' }),
    )
    expect(ws.parsedSent.some((command) => command.type === 'text.input')).toBe(false)
  })

  it('accepts /agent as an alias, case- and whitespace-insensitive', async () => {
    const { result, ws } = await startedCall()

    await act(async () => {
      await result.current.submitUtterance('  /AGENT  ')
    })

    expect(ws.parsedSent).toContainEqual(
      expect.objectContaining({ type: 'handoff.request', reason: 'CUSTOMER_REQUESTED' }),
    )
  })

  it('leaves an ordinary sentence as text.input, even one that mentions transferring', async () => {
    const { result, ws } = await startedCall()

    await act(async () => {
      await result.current.submitUtterance('anh muốn transfer sang xe khác')
    })

    expect(ws.parsedSent).toContainEqual(
      expect.objectContaining({ type: 'text.input', text: 'anh muốn transfer sang xe khác' }),
    )
    expect(ws.parsedSent.some((command) => command.type === 'handoff.request')).toBe(false)
  })

  it('does not send a second handoff.request once the call is already handed off', async () => {
    const { result, ws } = await startedCall()

    act(() => {
      ws.deliver({
        type: 'conversation.state',
        status: 'HANDOFF_PENDING',
        snapshot: snapshot({ status: 'HANDOFF_PENDING' }),
      })
    })

    await act(async () => {
      await result.current.submitUtterance('/transfer')
    })

    expect(ws.parsedSent.filter((command) => command.type === 'handoff.request')).toHaveLength(0)
  })

  it('still routes normal manual input to text.input as before', async () => {
    const { result, ws } = await startedCall()

    await act(async () => {
      await result.current.submitUtterance('từ Hồ Gươm đến Keangnam')
    })

    expect(ws.parsedSent).toContainEqual(
      expect.objectContaining({ type: 'text.input', text: 'từ Hồ Gươm đến Keangnam' }),
    )
  })
})

describe('useCall — realtime human chat (Phase 2)', () => {
  it('is not chat-connected before an operator accepts', async () => {
    const { result } = await startedCall()
    expect(result.current.chatConnected).toBe(false)
  })

  it('becomes chat-connected once the snapshot reports HUMAN_ACTIVE', async () => {
    const { result, ws } = await startedCall()

    act(() => {
      ws.deliver({
        type: 'conversation.state',
        status: 'HUMAN_ACTIVE',
        snapshot: snapshot({ status: 'HUMAN_ACTIVE' }),
      })
    })

    expect(result.current.chatConnected).toBe(true)
    expect(result.current.chatClosed).toBe(false)
  })

  it('sends chat.send with a client-generated id once connected', async () => {
    const { result, ws } = await startedCall()
    act(() => {
      ws.deliver({
        type: 'conversation.state',
        status: 'HUMAN_ACTIVE',
        snapshot: snapshot({ status: 'HUMAN_ACTIVE' }),
      })
    })

    await act(async () => {
      await result.current.sendChatMessage('Xin chào')
    })

    const sent = ws.parsedSent.find((command) => command.type === 'chat.send')
    expect(sent).toMatchObject({ type: 'chat.send', text: 'Xin chào' })
    expect(typeof sent?.id).toBe('string')
    expect((sent?.id as string).length).toBeGreaterThan(0)
  })

  it('does nothing when sendChatMessage is called before an operator connects', async () => {
    const { result, ws } = await startedCall()

    await act(async () => {
      await result.current.sendChatMessage('anyone there?')
    })

    expect(ws.parsedSent.some((command) => command.type === 'chat.send')).toBe(false)
  })

  it('closes chat and stops accepting sends once the handoff resolves', async () => {
    const { result, ws } = await startedCall()
    act(() => {
      ws.deliver({
        type: 'conversation.state',
        status: 'HUMAN_ACTIVE',
        snapshot: snapshot({ status: 'HUMAN_ACTIVE' }),
      })
    })
    expect(result.current.chatConnected).toBe(true)

    act(() => {
      ws.deliver({
        type: 'handoff.updated',
        queueEntryId: 'HO-1',
        status: 'RESOLVED',
      })
    })

    expect(result.current.chatClosed).toBe(true)
    expect(result.current.chatConnected).toBe(false)

    await act(async () => {
      await result.current.sendChatMessage('còn ai không')
    })
    expect(ws.parsedSent.some((command) => command.type === 'chat.send')).toBe(false)
  })

  it('closes chat on ABANDONED the same way as RESOLVED', async () => {
    const { result, ws } = await startedCall()
    act(() => {
      ws.deliver({
        type: 'conversation.state',
        status: 'HUMAN_ACTIVE',
        snapshot: snapshot({ status: 'HUMAN_ACTIVE' }),
      })
    })

    act(() => {
      ws.deliver({
        type: 'handoff.updated',
        queueEntryId: 'HO-1',
        status: 'ABANDONED',
      })
    })

    expect(result.current.chatClosed).toBe(true)
  })
})
