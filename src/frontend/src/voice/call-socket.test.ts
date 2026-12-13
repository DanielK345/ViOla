import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { openCallSocket, type ServerEvent } from './call-socket'

/**
 * The CP2 client rewrite had no tests at all, which is how CP1 shipped a client
 * that never sent its bearer token. These pin the wire behaviour: what goes
 * out, what comes back, and what happens before the socket is open.
 */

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

  /** Test hooks. */
  open() {
    this.readyState = FakeWebSocket.OPEN
    this.emit('open', {})
  }
  deliver(event: ServerEvent | string) {
    this.emit('message', { data: typeof event === 'string' ? event : JSON.stringify(event) })
  }
  deliverBinary(frame: ArrayBuffer) {
    this.emit('message', { data: frame })
  }
  serverClose(code: number) {
    this.emit('close', { code })
  }
  raiseError() {
    this.emit('error', {})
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

function connect() {
  const events: ServerEvent[] = []
  const audio: ArrayBuffer[] = []
  const closes: number[] = []
  const socket = openCallSocket('a-token', {
    onEvent: (event) => events.push(event),
    onAudio: (frame) => audio.push(frame),
    onClose: (code) => closes.push(code),
  })
  return { socket, events, audio, closes, ws: FakeWebSocket.instances[0] }
}

describe('openCallSocket', () => {
  it('puts the token in the query string, never in a message', () => {
    const { ws } = connect()
    expect(ws.url).toContain('token=a-token')
  })

  it('stamps the protocol version on every command', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.send({ type: 'slot.confirm', slot: 'pickup' })
    expect(ws.parsedSent).toEqual([{ type: 'slot.confirm', slot: 'pickup', version: 1 }])
  })

  it('sends the scheduling choice as words, never as a timestamp', () => {
    // The server resolves "20:30" against its own clock. A client that sent an
    // instant would be asserting a derived value, the same way a client sending
    // a normalized address would.
    const { socket, ws } = connect()
    ws.open()
    socket.send({ type: 'schedule.choose', kind: 'LATER', text: '20:30' })
    socket.send({ type: 'schedule.choose', kind: 'NOW' })
    expect(ws.parsedSent).toEqual([
      { type: 'schedule.choose', kind: 'LATER', text: '20:30', version: 1 },
      { type: 'schedule.choose', kind: 'NOW', version: 1 },
    ])
  })

  it('queues commands sent before the socket opens, then flushes them in order', () => {
    const { socket, ws } = connect()
    socket.send({ type: 'session.start', callId: 'CA-1' })
    socket.send({ type: 'text.input', text: 'xin chào' })
    expect(ws.sent).toEqual([])

    ws.open()
    expect(ws.parsedSent.map((command) => command.type)).toEqual([
      'session.start',
      'text.input',
    ])
  })

  it('drops audio sent before the socket opens rather than queueing it', () => {
    // Audio is realtime; a backlog would be played late and out of context.
    const { socket, ws } = connect()
    socket.sendAudio(new ArrayBuffer(320))
    expect(ws.sent).toEqual([])

    ws.open()
    expect(ws.sent).toEqual([])
  })

  it('forwards audio as a binary frame once open', () => {
    const { socket, ws } = connect()
    ws.open()
    const chunk = new ArrayBuffer(320)
    socket.sendAudio(chunk)
    expect(ws.sent).toEqual([chunk])
  })

  it('routes JSON to onEvent and binary to onAudio', () => {
    const { events, audio, ws } = connect()
    ws.open()
    ws.deliver({ type: 'command.ack', command: 'slot.confirm', applied: true })
    const frame = new ArrayBuffer(8)
    ws.deliverBinary(frame)

    expect(events).toEqual([{ type: 'command.ack', command: 'slot.confirm', applied: true }])
    expect(audio).toEqual([frame])
  })

  it('survives an unparseable frame instead of dropping the call', () => {
    const { events, ws } = connect()
    ws.open()
    ws.deliver('{not json')
    ws.deliver({ type: 'command.ack', command: 'x', applied: true })
    expect(events).toHaveLength(1)
  })

  it('reports the close code so the UI can tell 4401 from a network drop', () => {
    const { closes, ws } = connect()
    ws.open()
    ws.serverClose(4401)
    expect(closes).toEqual([4401])
  })

  it('does not report a close twice when an error precedes it', () => {
    // A browser error event is always followed by close, which carries the
    // actionable code. Reporting both leaves a stale disconnect banner.
    const { closes, ws } = connect()
    ws.open()
    ws.raiseError()
    ws.serverClose(1006)
    expect(closes).toEqual([1006])
  })

  it('says goodbye before closing so the server can log the outcome', () => {
    const { socket, ws } = connect()
    ws.open()
    socket.close()
    expect(ws.parsedSent.at(-1)).toEqual({ type: 'session.end', version: 1 })
    expect(ws.closed).toBe(true)
  })

  it('closes without a goodbye when the socket never opened', () => {
    const { socket, ws } = connect()
    socket.close()
    expect(ws.sent).toEqual([])
    expect(ws.closed).toBe(true)
  })

  it('uses ping/pong to close a connection that stopped answering', () => {
    vi.useFakeTimers()
    vi.setSystemTime(0)
    try {
      const { events, ws } = connect()
      ws.open()
      vi.advanceTimersByTime(15_000)
      expect(ws.parsedSent.at(-1)).toEqual({ type: 'ping', version: 1 })
      ws.deliver({ type: 'pong' })
      // Heartbeat frames stay below the application event contract.
      expect(events).toEqual([])
      vi.advanceTimersByTime(45_000)
      expect(ws.closed).toBe(true)
    } finally {
      vi.useRealTimers()
    }
  })
})
