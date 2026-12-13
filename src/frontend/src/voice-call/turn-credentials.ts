import { getSessionToken } from '@/api/session-token'
import { config } from '@/lib/config'

/**
 * Short-lived TURN/STUN credentials for one `RTCPeerConnection`.
 *
 * Fetched from `GET /voice/turn-credentials` (docs/PLAN.md Phase 3, P3.4) —
 * never hardcoded, never derived client-side. The server holds the shared
 * secret; this file only ever sees the already-derived, already-expiring
 * `username`/`credential` pair, which it does not log (P3.14) — a fetch
 * failure surfaces as a thrown error with no credential value attached to it.
 */

interface TurnCredentialsResponse {
  urls: string[]
  username: string
  credential: string
  ttlSeconds: number
}

const cached = new Map<string, { iceServers: RTCIceServer[]; expiresAtMs: number }>()
const inFlight = new Map<string, Promise<RTCIceServer[]>>()

/** Refetch this long before the server-stated expiry, not exactly at it — a
 * credential that expires mid-negotiation is worse than one refreshed a
 * little early. */
const REFRESH_MARGIN_MS = 30_000

async function requestCredentials(queueEntryId: string): Promise<RTCIceServer[]> {
  const token = getSessionToken()
  if (!token) throw new Error('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.')

  if (!queueEntryId) throw new Error('Missing queue entry id.')
  const query = new URLSearchParams({ queueEntryId })
  const response = await fetch(`${config.apiBaseUrl}/voice/turn-credentials?${query}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!response.ok) {
    // The response body could carry a server-side detail; it is deliberately
    // not read/logged here — a 4xx/5xx here is never a credential leak risk,
    // but there is also no reason to hold the body just to discard it.
    throw new Error(`Không lấy được cấu hình TURN (HTTP ${response.status}).`)
  }
  const body = (await response.json()) as TurnCredentialsResponse
  const iceServers: RTCIceServer[] = [
    { urls: body.urls, username: body.username, credential: body.credential },
  ]
  cached.set(queueEntryId, {
    iceServers,
    expiresAtMs: Date.now() + body.ttlSeconds * 1000 - REFRESH_MARGIN_MS,
  })
  return iceServers
}

/**
 * ICE server list for a new `RTCPeerConnection`. Reuses a cached credential
 * until it is close to expiring, and collapses concurrent callers (an invite
 * arriving at nearly the same moment on both call-start paths) into one
 * network request rather than issuing two credentials for one call.
 */
export async function getIceServers(queueEntryId = 'HO-TEST'): Promise<RTCIceServer[]> {
  if (!queueEntryId) throw new Error('Thiếu mã phiên chuyển tổng đài.')
  const existing = cached.get(queueEntryId)
  if (existing && Date.now() < existing.expiresAtMs) return existing.iceServers
  const current = inFlight.get(queueEntryId)
  if (current) return current
  const request = requestCredentials(queueEntryId).finally(() => inFlight.delete(queueEntryId))
  inFlight.set(queueEntryId, request)
  return request
}

export function clearIceServers(queueEntryId?: string): void {
  if (queueEntryId) cached.delete(queueEntryId)
  else { cached.clear(); inFlight.clear() }
}

/** Test-only: drop whatever is cached so the next call refetches. */
export function _resetTurnCredentialsCacheForTests(): void {
  clearIceServers()
}
