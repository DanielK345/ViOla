/**
 * The operator console's socket client.
 *
 * Mirrors `test_ws_operator.py` from the other side of the wire. The cases that
 * matter are the ones where a console keeps running while showing something
 * untrue: claiming to be live before the handshake finished, or one malformed
 * frame taking down a console that is otherwise fine.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { OperatorEvent } from './operator-socket'
import { CLOSE_UNAUTHORIZED, openOperatorSocket } from './operator-socket'

class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static readonly CLOSED = 3

  readyState = FakeWebSocket.CONNECTING
  sent: string[] = []
  closed = false
  private listeners = new Map<string, ((event: unknown) => void)[]>()

  constructor(public url: string) {
    FakeWebSocket.instances.push(this)
  }

  addEventListener(type: string, listener: (event: unknown) => void) {
    const existing = this.listeners.get(type) ?? []
    this.listeners.set(type, [...existing, listener])
  }

  send(data: string) {
    this.sent.push(data)
  }

  close() {
    this.closed = true
    this.readyState = FakeWebSocket.CLOSED
  }

  private fire(type: string, event: unknown) {
    for (const listener of this.listeners.get(type) ?? []) listener(event)
  }

  open() {
    this.readyState = FakeWebSocket.OPEN
    this.fire('open', {})
  }

  deliver(payload: unknown) {
    this.fire('message', { data: typeof payload === 'string' ? payload : JSON.stringify(payload) })
  }

  /** A frame whose `data` is not a string, which `deliver` would stringify. */
  deliverBinary(payload: ArrayBuffer) {
    this.fire('message', { data: payload })
  }

  serverClose(code: number) {
    this.readyState = FakeWebSocket.CLOSED
    this.fire('close', { code })
  }
}

const original = globalThis.WebSocket

beforeEach(() => {
  FakeWebSocket.instances = []
  ;(globalThis as { WebSocket: unknown }).WebSocket = FakeWebSocket
})

afterEach(() => {
  ;(globalThis as { WebSocket: unknown }).WebSocket = original
})

function connect() {
  const events: OperatorEvent[] = []
  const closes: number[] = []
  const socket = openOperatorSocket('tok-123', {
    onEvent: (event) => events.push(event),
    onClose: (code) => closes.push(code),
  })
  return { socket, events, closes, ws: FakeWebSocket.instances[0] }
}

describe('openOperatorSocket', () => {
  it('carries the token in the query string, escaped', () => {
    const events: OperatorEvent[] = []
    openOperatorSocket('tok/with space', { onEvent: (e) => events.push(e), onClose: () => {} })
    expect(FakeWebSocket.instances[0].url).toContain('/ws/operator?token=tok%2Fwith%20space')
  })

  it('parses each server event', () => {
    const { events, ws } = connect()
    ws.open()
    ws.deliver({ type: 'queue.snapshot', entries: [], resynchronised: true })
    ws.deliver({ type: 'error', code: 'INVALID_INPUT', message: 'Sự kiện không hợp lệ.' })

    expect(events).toEqual([
      { type: 'queue.snapshot', entries: [], resynchronised: true },
      { type: 'error', code: 'INVALID_INPUT', message: 'Sự kiện không hợp lệ.' },
    ])
  })

  it('survives a frame it cannot parse', () => {
    // One bad frame is a contract mismatch, not a reason to blank the console.
    const { events, ws } = connect()
    ws.open()
    ws.deliver('{not json')
    ws.deliver({ type: 'queue.updated', entry: null })

    expect(events).toEqual([{ type: 'queue.updated', entry: null }])
  })

  it('emits nothing for a binary frame', () => {
    // Documents intent; it does not pin the `typeof` guard. Removing that guard
    // leaves this passing, because the surrounding catch swallows the parse
    // failure and the observable is identical either way. Said plainly rather
    // than propped up with a contrived assertion.
    const { events, ws } = connect()
    ws.open()
    ws.deliverBinary(new ArrayBuffer(8))
    expect(events).toEqual([])
  })

  it('reports being open so the console does not claim to be live too early', () => {
    let opened = 0
    const socket = openOperatorSocket('tok', {
      onOpen: () => (opened += 1),
      onEvent: () => {},
      onClose: () => {},
    })
    expect(opened).toBe(0)
    FakeWebSocket.instances[0].open()
    expect(opened).toBe(1)
    socket.close()
  })

  it('reports the close code so an unauthorized console can say so', () => {
    const { closes, ws } = connect()
    ws.serverClose(CLOSE_UNAUTHORIZED)
    expect(closes).toEqual([CLOSE_UNAUTHORIZED])
  })

  it('does not close a socket that already closed', () => {
    const { socket, ws } = connect()
    ws.serverClose(1000)
    const closeSpy = vi.spyOn(ws, 'close')
    socket.close()
    expect(closeSpy).not.toHaveBeenCalled()
  })

  it('keeps heartbeat frames out of the queue event stream', () => {
    vi.useFakeTimers()
    vi.setSystemTime(0)
    try {
      const { events, ws } = connect()
      ws.open()
      vi.advanceTimersByTime(15_000)
      expect(JSON.parse(ws.sent.at(-1) ?? '{}')).toEqual({ type: 'ping', version: 1 })
      ws.deliver({ type: 'pong' })
      expect(events).toEqual([])
    } finally {
      vi.useRealTimers()
    }
  })
})
