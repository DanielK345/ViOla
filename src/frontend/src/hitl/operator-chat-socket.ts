import { config } from '@/lib/config'
import type { HandoffPayload, TranscriptEntry } from '@/lib/types'

/**
 * Typed client for one operator's live-chat socket.
 *
 * Mirrors `src/viola_api/ws/operator_chat_gateway.py` (docs/PLAN.md Phase 2,
 * P2.5). Separate from `operator-socket.ts` on purpose, same reasoning as that
 * file's own separation from the customer socket: `/ws/operator` is one
 * console's view of *every* call in the queue, this is one call this operator
 * has actually accepted. An event that belongs to one must never leak into the
 * other's contract.
 *
 * Bidirectional, unlike the queue socket: this one exists specifically because
 * the operator now has something to say (docs/decisions/0009-*).
 */

export type OperatorChatEvent =
  | { type: 'chat.snapshot'; entries: TranscriptEntry[]; payload: HandoffPayload }
  | { type: 'chat.message'; entry: TranscriptEntry }
  | { type: 'chat.closed'; status: 'RESOLVED' | 'ABANDONED' }
  | { type: 'error'; code: string; message: string }
  | { type: 'pong' }

export interface OperatorChatSocketHandlers {
  onOpen?(): void
  onEvent(event: OperatorChatEvent): void
  onClose(code: number): void
}

export interface OperatorChatSocket {
  /** No-op once `chat.closed` has been seen server-side; the server is the
   * authority — this only avoids sending a frame nobody will act on. */
  send(text: string): void
  close(): void
}

/** Application close code for "the token was missing or invalid". */
export const CLOSE_UNAUTHORIZED = 4401

function socketUrl(token: string, queueEntryId: string): string {
  const base =
    config.wsBaseUrl || `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`
  return `${base}/ws/operator/chat?token=${encodeURIComponent(token)}&queueEntryId=${encodeURIComponent(queueEntryId)}`
}

export function openOperatorChatSocket(
  token: string,
  queueEntryId: string,
  handlers: OperatorChatSocketHandlers,
): OperatorChatSocket {
  const ws = new WebSocket(socketUrl(token, queueEntryId))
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
      const event = JSON.parse(message.data) as OperatorChatEvent
      if (event.type === 'pong') {
        lastPong = Date.now()
        return
      }
      handlers.onEvent(event)
    } catch {
      // A frame we cannot parse is a contract mismatch, not chat content to
      // act on. Dropping it keeps one bad message from tearing down a
      // conversation that is otherwise working.
    }
  })

  ws.addEventListener('close', (event) => {
    if (heartbeat !== null) clearInterval(heartbeat)
    handlers.onClose(event.code)
  })

  return {
    send(text) {
      if (ws.readyState !== WebSocket.OPEN) return
      ws.send(JSON.stringify({ type: 'chat.send', id: crypto.randomUUID(), text, version: 1 }))
    },
    close() {
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close()
    },
  }
}
