/**
 * Runtime configuration.
 *
 * The thresholds here only drive UI affordances (when to warn, when to offer
 * manual input). The server re-evaluates every policy decision; a client that
 * lies about its thresholds must not be able to widen what it is allowed to do.
 */

function num(value: string | undefined, fallback: number): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

const env = import.meta.env
const httpOrigin = typeof location === 'undefined' ? 'http://localhost:8000' : location.origin
const wsOrigin = httpOrigin.replace(/^http/, 'ws')
const goongMaptilesKey = import.meta.env.VITE_GOONG_MAPTILES_KEY?.trim()

export const config = {
  apiMode: (import.meta.env.VITE_API_MODE as 'fake' | 'http') ?? 'http',
  apiBaseUrl: env.VITE_API_BASE_URL ?? '/api/v1',
  wsBaseUrl: env.VITE_WS_BASE_URL ?? wsOrigin,
  sttConfidenceThreshold: num(env.VITE_STT_CONFIDENCE_THRESHOLD, 0.8),
  intentConfidenceThreshold: num(env.VITE_INTENT_CONFIDENCE_THRESHOLD, 0.8),
  maxRecognitionFailures: num(env.VITE_MAX_RECOGNITION_FAILURES, 3),
  maxAddressClarifications: num(env.VITE_MAX_ADDRESS_CLARIFICATIONS, 3),
  reconnectMaxAttempts: num(env.VITE_RECONNECT_MAX_ATTEMPTS, 5),
  reconnectBaseMs: num(env.VITE_RECONNECT_BASE_MS, 500),
  reconnectMaxMs: num(env.VITE_RECONNECT_MAX_MS, 8000),
  heartbeatIntervalMs: num(env.VITE_HEARTBEAT_INTERVAL_MS, 15_000),
  heartbeatTimeoutMs: num(env.VITE_HEARTBEAT_TIMEOUT_MS, 30_000),
  goongMapStyleUrl: goongMaptilesKey
    ? `https://tiles.goong.io/assets/goong_map_web.json?api_key=${encodeURIComponent(goongMaptilesKey)}`
    : null,
} as const

export const isOfflineMode = config.apiMode !== 'http'
