import { config } from '@/lib/config'

/**
 * Typed client for one call's WebRTC signaling socket.
 *
 * Mirrors `src/viola_api/ws/voice_gateway.py` (docs/PLAN.md Phase 3, P3.5/P3.6)
 * — a route dedicated to signaling relay, separate from `/ws/call` and
 * `/ws/operator/chat` for the same reason those two stay separate from each
 * other (docs/decisions/0010-webrtc-p2p-voice-with-turn-fallback.md): one
 * call's media signaling is a different concern from that call's AI turns or
 * its text chat, and mixing them risks a regression in either from a change
 * meant for the third.
 *
 * Deliberately opaque about *why* an event was sent — this file only relays
 * validated JSON in and out, exactly the "server validates shape, relays
 * value, never interprets SDP" contract from PLAN.md P3.6. All negotiation
 * logic lives in `use-voice-call.ts`.
 */

export type VoiceCallEvent =
  | { type: 'voice.invite' }
  | { type: 'voice.accept' }
  | { type: 'voice.reject'; reason: 'busy' | 'declined' }
  | { type: 'voice.offer'; sdp: string; iceRestart: boolean }
  | { type: 'voice.answer'; sdp: string }
  | {
      type: 'voice.ice_candidate'
      candidate: string
      sdpMid: string | null
      sdpMLineIndex: number | null
    }
  | { type: 'voice.ice_restart' }
  | { type: 'voice.mute_state'; muted: boolean }
  | {
      type: 'voice.hangup'
      reason:
        | 'hangup_customer'
        | 'hangup_operator'
        | 'resolved'
        | 'rejected'
        | 'failed'
        | 'invite_timeout'
        | 'max_duration_exceeded'
    }
  | { type: 'error'; code: string; message: string }
  | { type: 'pong' }

/** What this side may send. Same union as the wire contract minus `pong`. */
export type VoiceCallCommand = Exclude<VoiceCallEvent, { type: 'error' } | { type: 'pong' }>

export interface VoiceCallSocketHandlers {
  onOpen?(): void
  onEvent(event: VoiceCallEvent): void
  onClose(code: number): void
}

export interface VoiceCallSocket {
  send(command: VoiceCallCommand): void
  close(): void
}

/** Application close code for "the token was missing or invalid". */
export const CLOSE_UNAUTHORIZED = 4401

function socketUrl(token: string, queueEntryId: string): string {
  const base =
    config.wsBaseUrl || `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`
  return `${base}/ws/voice?token=${encodeURIComponent(token)}&queueEntryId=${encodeURIComponent(queueEntryId)}`
}

export function openVoiceCallSocket(
  token: string,
  queueEntryId: string,
  handlers: VoiceCallSocketHandlers,
): VoiceCallSocket {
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
      const event = JSON.parse(message.data) as VoiceCallEvent
      if (event.type === 'pong') {
        lastPong = Date.now()
        return
      }
      handlers.onEvent(event)
    } catch {
      // A frame we cannot parse is a contract mismatch, not a call event to
      // act on. Dropping it keeps a call that is otherwise working from
      // being torn down by one bad message.
    }
  })

  ws.addEventListener('close', (event) => {
    if (heartbeat !== null) clearInterval(heartbeat)
    handlers.onClose(event.code)
  })

  return {
    send(command) {
      if (ws.readyState !== WebSocket.OPEN) return
      ws.send(JSON.stringify({ ...command, version: 1 }))
    },
    close() {
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close()
    },
  }
}
