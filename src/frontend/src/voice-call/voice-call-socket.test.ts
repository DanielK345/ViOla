import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { openVoiceCallSocket, type VoiceCallEvent } from './voice-call-socket'

/**
 * Wire framing for `/ws/voice` — what goes out, what comes back, and the
 * connection-lifecycle edges. Mirrors `voice/call-socket.test.ts`'s shape,
 * the proven pattern for this codebase's other typed WebSocket clients.
 */

class FakeWebSocket {
  static OPEN = 1
  static CONNECTING = 0
  static CLOSED = 3
  static instances: FakeWebSocket[] = []

  readyState = FakeWebSocket.CONNECTING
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
  deliver(event: VoiceCallEvent | string) {
    this.emit('message', { data: typeof event === 'string' ? event : JSON.stringify(event) })
  }
  serverClose(code: number) {
    this.emit('close', { code })
  }

  get parsedSent() {
    return this.sent.filter((p): p is string => typeof p === 'string').map((p) => JSON.parse(p))
  }
}

beforeEach(() => {
  FakeWebSocket.instances = []
  vi.stubGlobal('WebSocket', FakeWebSocket)
})
afterEach(() => vi.unstubAllGlobals())

function connect(token = 'a-token', queueEntryId = 'HO-1') {
  const events: VoiceCallEvent[] = []
  const closes: number[] = []
  const socket = openVoiceCallSocket(token, queueEntryId, {
    onEvent: (event) => events.push(event),
    onClose: (code) => closes.push(code),
  })
  return { socket, events, closes, ws: FakeWebSocket.instances[0] }
}

describe('openVoiceCallSocket', () => {
  it('puts the token and queue entry id in the query string, never in a message', () => {
    const { ws } = connect('a-token', 'HO-42')
    expect(ws.url).toContain('token=a-token')
    expect(ws.url).toContain('queueEntryId=HO-42')
  })

  it('stamps the protocol version on every command', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.send({ type: 'voice.invite' })
    expect(ws.parsedSent).toEqual([{ type: 'voice.invite', version: 1 }])
  })

  it('queues nothing sent before the socket opens — a command dropped before open is not resent', () => {
    // Unlike the call socket's queued commands, signaling has no meaningful
    // "resend later": an invite/offer sent to a socket that never opened
    // describes a call that never happened from this browser's side.
    const { socket, ws } = connect()
    socket.send({ type: 'voice.invite' })
    expect(ws.sent).toEqual([])
    ws.open()
    expect(ws.sent).toEqual([])
  })

  it('sends an SDP offer with iceRestart carried through', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.send({ type: 'voice.offer', sdp: 'v=0...', iceRestart: true })
    expect(ws.parsedSent).toEqual([
      { type: 'voice.offer', sdp: 'v=0...', iceRestart: true, version: 1 },
    ])
  })

  it('sends an ICE candidate with null sdpMid/sdpMLineIndex preserved as null', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.send({ type: 'voice.ice_candidate', candidate: 'candidate:1', sdpMid: null, sdpMLineIndex: null })
    expect(ws.parsedSent).toEqual([
      { type: 'voice.ice_candidate', candidate: 'candidate:1', sdpMid: null, sdpMLineIndex: null, version: 1 },
    ])
  })

  it('routes every non-pong event to onEvent', () => {
    const { events, ws } = connect()
    ws.open()
    ws.deliver({ type: 'voice.accept' })
    ws.deliver({ type: 'voice.mute_state', muted: true })
    expect(events).toEqual([{ type: 'voice.accept' }, { type: 'voice.mute_state', muted: true }])
  })

  it('consumes pong as a heartbeat, never surfacing it to onEvent', () => {
    const { events, ws } = connect()
    ws.open()
    ws.deliver({ type: 'pong' })
    expect(events).toEqual([])
  })

  it('survives an unparseable frame instead of dropping the call', () => {
    const { events, ws } = connect()
    ws.open()
    ws.deliver('{not json')
    ws.deliver({ type: 'voice.hangup', reason: 'hangup_customer' })
    expect(events).toEqual([{ type: 'voice.hangup', reason: 'hangup_customer' }])
  })

  it('reports the close code so the caller can tell 4401 from a network drop', () => {
    const { closes, ws } = connect()
    ws.open()
    ws.serverClose(4401)
    expect(closes).toEqual([4401])
  })

  it('does not send once closed', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.close()
    socket.send({ type: 'voice.hangup', reason: 'hangup_customer' })
    expect(ws.parsedSent).toEqual([])
  })

  it('uses ping/pong to close a connection that stopped answering', () => {
    vi.useFakeTimers()
    vi.setSystemTime(0)
    try {
      const { ws } = connect()
      ws.open()
      vi.advanceTimersByTime(15_000)
      expect(ws.parsedSent.at(-1)).toEqual({ type: 'ping', version: 1 })
      ws.deliver({ type: 'pong' })
      vi.advanceTimersByTime(45_000)
      expect(ws.closed).toBe(true)
    } finally {
      vi.useRealTimers()
    }
  })
})
