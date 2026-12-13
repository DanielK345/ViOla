import { config } from '@/lib/config'
import type { QueueEntry } from '@/lib/types'

/**
 * Typed client for the operator console socket.
 *
 * Mirrors `src/viola_api/ws/operator_events.py`.
 *
 * Read-only in the strict sense: it sends nothing at all. The actions a console
 * takes — accept, resolve, book — stay on the REST endpoints that already own
 * their conflict and idempotency rules, and putting them here too would mean
 * two places deciding who got the call first. A command the app never sends
 * would be protocol nobody exercises, so there is none.
 */

export type OperatorEvent =
  | { type: 'queue.snapshot'; entries: QueueEntry[]; resynchronised: boolean }
  | { type: 'queue.updated'; entry: QueueEntry }
  | { type: 'error'; code: string; message: string }
  | { type: 'pong' }

export interface OperatorSocketHandlers {
  /** Connected. Until this fires the console must not claim to be live. */
  onOpen?(): void
  onEvent(event: OperatorEvent): void
  onClose(code: number): void
}

export interface OperatorSocket {
  close(): void
}

/** Application close code for "the token was missing or invalid". */
export const CLOSE_UNAUTHORIZED = 4401

function socketUrl(token: string): string {
  const base =
    config.wsBaseUrl || `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`
  return `${base}/ws/operator?token=${encodeURIComponent(token)}`
}

export function openOperatorSocket(
  token: string,
  handlers: OperatorSocketHandlers,
): OperatorSocket {
  const ws = new WebSocket(socketUrl(token))
  let lastPong = Date.now()
  let heartbeat: ReturnType<typeof setInterval> | null = null

  ws.addEventListener('open', () => {
    lastPong = Date.now()
    heartbeat = setInterval(() => {
      if (Date.now() - lastPong > config.heartbeatTimeoutMs) {
        ws.close()
        return
      }
      ws.send(JSON.stringify({ type: 'ping', version: 1 }))
    }, config.heartbeatIntervalMs)
    handlers.onOpen?.()
  })

  ws.addEventListener('message', (message) => {
    if (typeof message.data !== 'string') return
    try {
      const event = JSON.parse(message.data) as OperatorEvent
      if (event.type === 'pong') {
        lastPong = Date.now()
        return
      }
      handlers.onEvent(event)
    } catch {
      // A frame we cannot parse is a contract mismatch, not console input to
      // act on. Dropping it keeps one bad message from tearing down a console
      // that is otherwise working.
    }
  })

  ws.addEventListener('close', (event) => {
    if (heartbeat !== null) clearInterval(heartbeat)
    handlers.onClose(event.code)
  })

  return {
    close() {
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close()
    },
  }
}
