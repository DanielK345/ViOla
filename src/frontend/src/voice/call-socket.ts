import { config } from '@/lib/config'
import type {
  Booking,
  CallSnapshot,
  HandoffProgress,
  HandoffReason,
  ScheduleKind,
  SlotKind,
  TranscriptEntry,
} from '@/lib/types'

/**
 * Typed client for the gateway's call socket.
 *
 * Mirrors `src/viola_api/ws/events.py`. Everything the customer does
 * leaves as a *command*; everything the customer sees arrives as published
 * state. The client never sends a resolved address, a coordinate or a
 * `confirmed` flag — see `docs/claude-mvp-demo-guide.md` §7.
 */

const PROTOCOL_VERSION = 1

export type ServerEvent =
  | {
      type: 'session.accepted'
      callId: string
      resumed: boolean
      sttProvider: string
      ttsMode: 'server' | 'client'
    }
  | { type: 'command.ack'; command: string; applied: boolean }
  | { type: 'stt.partial'; text: string; sequence: number }
  | { type: 'stt.segment.final'; text: string; sequence: number }
  | {
      type: 'stt.final'
      text: string
      confidence: number | null
      sequence: number
      source: 'stt' | 'manual'
    }
  | { type: 'conversation.state'; status: CallSnapshot['status']; snapshot: CallSnapshot | null }
  | { type: 'transcript.append'; entry: TranscriptEntry }
  | { type: 'booking.created'; booking: Booking }
  | { type: 'handoff.created'; queueEntryId: string }
  // Còn bao nhiêu người vào hàng trước mà vẫn đang chờ. Sự kiện riêng vì con
  // số đổi khi *người khác* được tiếp nhận — lúc trạng thái của khách này
  // không đổi và `handoff.updated` không có lý do gì để phát lại.
  | { type: 'handoff.position'; queueEntryId: string; ahead: number }
  | ({ type: 'handoff.updated' } & HandoffProgress)
  | { type: 'tts.start'; cancellationId: string; sampleRate: number }
  | { type: 'tts.end'; cancellationId: string; cancelled: boolean }
  | { type: 'error'; code: string; recoverable: boolean; message: string }
  | { type: 'pong' }

export type ClientCommand =
  | { type: 'session.start'; callId: string }
  | { type: 'text.input'; text: string }
  | { type: 'tts.cancel'; cancellationId: string }
  | { type: 'slot.choose'; slot: SlotKind; candidateId: string }
  | { type: 'slot.confirm'; slot: SlotKind }
  | { type: 'slot.reject'; slot: SlotKind }
  | { type: 'vehicle.choose'; vehicleId: string }
  // `text` is what the customer typed — "20:30", "8 giờ tối". The server
  // resolves it against its own clock; the client never sends an instant.
  | { type: 'schedule.choose'; kind: ScheduleKind; text?: string }
  | { type: 'booking.confirm' }
  | { type: 'handoff.request'; reason: HandoffReason }
  // Live human chat, once an operator has accepted (`HUMAN_ACTIVE`). Deliberately
  // not `text.input`: that turn goes to `ConversationMachine`, which stops
  // accepting turns the moment a call is handed off (docs/PLAN.md Phase 2, P2.5)
  // — this one bypasses the machine entirely. `id` is client-generated so a
  // resend after a dropped ack is idempotent server-side rather than duplicated.
  | { type: 'chat.send'; id: string; text: string }
  | { type: 'session.end' }
  | { type: 'ping' }

export interface CallSocketHandlers {
  onEvent(event: ServerEvent): void
  /** Binary TTS audio. Only arrives when the server reports `ttsMode: 'server'`. */
  onAudio?(frame: ArrayBuffer): void
  onClose(code: number): void
}

export interface CallSocket {
  send(command: ClientCommand): void
  sendAudio(chunk: ArrayBuffer): void
  close(): void
}

/** Application close code for "the token was missing or invalid". */
export const CLOSE_UNAUTHORIZED = 4401

export function openCallSocket(token: string, handlers: CallSocketHandlers): CallSocket {
  const socket = new WebSocket(`${config.wsBaseUrl}/ws/call?token=${encodeURIComponent(token)}`)
  socket.binaryType = 'arraybuffer'
  let lastPong = Date.now()
  let heartbeat: ReturnType<typeof setInterval> | null = null

  socket.addEventListener('message', (message) => {
    if (typeof message.data !== 'string') {
      handlers.onAudio?.(message.data as ArrayBuffer)
      return
    }
    try {
      const event = JSON.parse(message.data) as ServerEvent
      if (event.type === 'pong') {
        lastPong = Date.now()
        return
      }
      handlers.onEvent(event)
    } catch {
      // A frame we cannot parse is a contract bug, not a customer problem.
      // Dropping it keeps the call alive; the server logs the real cause.
    }
  })

  socket.addEventListener('close', (event) => {
    if (heartbeat !== null) clearInterval(heartbeat)
    handlers.onClose(event.code)
  })
  // A browser WebSocket error is followed by `close`, which carries the
  // actionable code. Reporting both can leave a stale disconnect banner.

  // Commands sent before the socket opens would be lost, so they queue here.
  const pending: ClientCommand[] = []
  socket.addEventListener('open', () => {
    lastPong = Date.now()
    heartbeat = setInterval(() => {
      if (Date.now() - lastPong > config.heartbeatTimeoutMs) {
        socket.close()
        return
      }
      socket.send(JSON.stringify({ type: 'ping', version: PROTOCOL_VERSION }))
    }, config.heartbeatIntervalMs)
    for (const command of pending.splice(0)) {
      socket.send(JSON.stringify({ ...command, version: PROTOCOL_VERSION }))
    }
  })

  return {
    send(command) {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ ...command, version: PROTOCOL_VERSION }))
        return
      }
      if (socket.readyState === WebSocket.CONNECTING) pending.push(command)
    },
    sendAudio(chunk) {
      // Audio is realtime and must never build an unbounded pre-connect queue.
      if (socket.readyState === WebSocket.OPEN) socket.send(chunk)
    },
    close() {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'session.end', version: PROTOCOL_VERSION }))
      }
      socket.close()
    },
  }
}
