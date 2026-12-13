import type {
  AddressCandidate,
  AddressSlot,
  AuthUser,
  Booking,
  CallLogRecord,
  CreateBookingInput,
  FareQuote,
  DrivingRoute,
  HandoffPayload,
  DemoAccounts,
  ManagedUser,
  OperatorPresence,
  SpanLatency,
  ShiftSummary,
  QueueEntry,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'
import {
  ApiError,
  type ApiClient,
  type CallLogFilter,
  type ConversationCommand,
  type ConversationTurn,
  type LoginResult,
} from './contracts'

let activeSessionId: string | null = null
const issuedQuotes = new Map<string, { quoteId: string; fare: FareQuote }>()
const handoffQuotes = new Map<string, { quoteId: string; fare: FareQuote; pickupId: string; destinationId: string }>()
const resolvedPlaces = new Map<string, Promise<string>>()

function apiRoot(baseUrl: string): string {
  return baseUrl.replace(/\/api\/v1\/?$/, '').replace(/\/$/, '')
}

function roleFromApi(role: unknown): AuthUser['role'] {
  const normalized = String(role ?? '').toLowerCase()
  if (normalized === 'operator' || normalized === 'admin' || normalized === 'driver') return normalized
  return 'customer'
}

function authUserFromApi(payload: Record<string, unknown>): AuthUser {
  const token = typeof payload.access_token === 'string' ? payload.access_token : undefined
  activeSessionId = typeof payload.session_id === 'string' ? payload.session_id : null
  return {
    id: String(payload.user_id ?? ''),
    role: roleFromApi(payload.role),
    displayName: String(payload.full_name ?? payload.phone ?? 'AloSM user'),
    phone: typeof payload.phone === 'string' ? payload.phone : undefined,
    token,
    sessionId: activeSessionId ?? undefined,
  }
}

function quoteKey(sessionId: string, pickup: AddressCandidate, destination: AddressCandidate, vehicleId: string) {
  return [sessionId, pickup.id, destination.id, vehicleId].join('|')
}

function addressFromApi(payload: Record<string, unknown>): AddressCandidate {
  const provider = String(payload.provider ?? 'unknown')
  const providerPlaceId = String(payload.provider_place_id ?? '')
  const displayAddress = String(payload.formatted_address || payload.display_name || '')
  const parts = displayAddress.split(',').map((part) => part.trim()).filter(Boolean)
  return {
    id: `${provider}:${providerPlaceId}`,
    displayAddress,
    city: parts.at(-1) ?? '',
    lat: Number(payload.latitude ?? 0),
    lng: Number(payload.longitude ?? 0),
    confidence: null,
    provider,
    providerPlaceId,
    formattedAddress: String(payload.formatted_address ?? displayAddress),
    types: Array.isArray(payload.types) ? payload.types.map(String) : [],
  }
}

function numberFrom(value: unknown): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

function slotFromHandoff(value: unknown): AddressSlot {
  const slot = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  const place = (raw: unknown): AddressCandidate | null => {
    if (!raw || typeof raw !== 'object') return null
    const item = raw as Record<string, unknown>
    const displayAddress = String(item.display_name ?? item.address ?? 'Địa điểm đã xác nhận')
    const id = String(item.place_id ?? item.id ?? '')
    const provider = typeof item.provider === 'string' ? item.provider : id.split(':')[0]
    const providerPlaceId = typeof item.provider_place_id === 'string'
      ? item.provider_place_id
      : id.split(':').slice(1).join(':')
    return {
      id,
      displayAddress,
      city: displayAddress.split(',').at(-1)?.trim() ?? '',
      lat: numberFrom(item.lat ?? item.latitude),
      lng: numberFrom(item.lng ?? item.longitude),
      confidence: null,
      provider,
      providerPlaceId,
      formattedAddress: String(item.formatted_address ?? displayAddress),
      types: Array.isArray(item.types) ? item.types.map(String) : [],
    }
  }
  const usable = (candidate: AddressCandidate | null): candidate is AddressCandidate =>
    candidate !== null
      && candidate.displayAddress !== 'Địa điểm đã xác nhận'
      && candidate.provider !== 'external'
      && Boolean(candidate.providerPlaceId)
      && !(candidate.lat === 0 && candidate.lng === 0)
  const candidates = Array.isArray(slot.candidates)
    ? slot.candidates.map(place).filter(usable)
    : []
  const rawSelected = place(slot.selected)
  const selected = usable(rawSelected) ? rawSelected : null
  if (selected && !candidates.some((item) => item.id === selected.id)) candidates.push(selected)
  return { raw: typeof slot.raw === 'string' ? slot.raw : null, candidates, selected, confirmed: slot.confirmed === true }
}

export function queueEntryFromApi(value: unknown): QueueEntry {
  const raw = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  const context = raw.context_snapshot && typeof raw.context_snapshot === 'object'
    ? raw.context_snapshot as Record<string, unknown>
    : {}
  const snapshot = context.snapshot && typeof context.snapshot === 'object'
    ? context.snapshot as Record<string, unknown>
    : {}
  const statusMap: Record<string, QueueEntry['status']> = {
    pending: 'WAITING', accepted: 'ACCEPTED', connected: 'ACCEPTED', resolved: 'RESOLVED', failed: 'ABANDONED',
  }
  const reasonMap: Record<string, HandoffPayload['reason']> = {
    USER_REQUEST: 'CUSTOMER_REQUESTED', LOW_CONFIDENCE: 'LOW_INTENT_CONFIDENCE',
    CUSTOMER_REQUESTED: 'CUSTOMER_REQUESTED', LOW_INTENT_CONFIDENCE: 'LOW_INTENT_CONFIDENCE',
    LOW_STT_CONFIDENCE: 'LOW_STT_CONFIDENCE', REPEATED_RECOGNITION_FAILURE: 'REPEATED_RECOGNITION_FAILURE',
    ADDRESS_DISAMBIGUATION_EXHAUSTED: 'ADDRESS_DISAMBIGUATION_EXHAUSTED', TURN_LIMIT_EXCEEDED: 'TURN_LIMIT_EXCEEDED',
    RETRY_LIMIT: 'TURN_LIMIT_EXCEEDED',
    TOOL_FAILURE: 'TOOL_FAILURE', UNSUPPORTED_REQUEST: 'UNSUPPORTED_REQUEST',
    SUSPECTED_INJECTION: 'UNSUPPORTED_REQUEST',
    PROVIDER_FAILURE: 'TOOL_FAILURE', CRITICAL_TOOL_ERROR: 'TOOL_FAILURE',
    MODEL_UNAVAILABLE: 'TOOL_FAILURE', POLICY_BLOCK: 'UNSUPPORTED_REQUEST',
  }
  const id = String(raw.handoff_id ?? '')
  const sessionId = String(raw.session_id ?? '')
  const createdAt = Date.parse(String(raw.created_at ?? '')) || Date.now()
  const transcript = Array.isArray(context.transcript) ? context.transcript : []
  const scheduleRaw = snapshot.schedule && typeof snapshot.schedule === 'object'
    ? snapshot.schedule as Record<string, unknown>
    : null
  const scheduleKind = String(scheduleRaw?.kind ?? '').toLowerCase()
  const scheduleAt = typeof scheduleRaw?.pickup_at === 'string' ? Date.parse(scheduleRaw.pickup_at) : NaN
  const payload = {
    schemaVersion: 1 as const,
    callId: String(snapshot.call_id ?? sessionId),
    customerPhoneMasked: '',
    customerId: undefined,
    reason: reasonMap[String(raw.reason_code ?? '')] ?? 'UNSUPPORTED_REQUEST' as const,
    intent: 'UNKNOWN' as const,
    intentConfidence: 0,
    lastSttConfidence: null,
    pickup: slotFromHandoff(snapshot.pickup),
    destination: slotFromHandoff(snapshot.dropoff ?? snapshot.destination),
    schedule: scheduleRaw ? {
      kind: scheduleKind === 'scheduled' ? 'LATER' as const : 'NOW' as const,
      atEpochMs: Number.isFinite(scheduleAt) ? scheduleAt : null,
      display: String(scheduleRaw.raw ?? (scheduleKind === 'scheduled' ? 'Đã hẹn giờ' : 'Đặt ngay')),
    } : undefined,
    summary: String(raw.summary ?? ''),
    transcript: transcript.map((entry, index) => {
      const item = entry && typeof entry === 'object' ? entry as Record<string, unknown> : {}
      return {
        id: `handoff-${id}-${index}`,
        role: (['agent', 'customer', 'operator', 'system'].includes(String(item.role)) ? String(item.role) : 'system') as TranscriptEntry['role'],
        text: String(item.text ?? ''),
        at: numberFrom(item.at) || createdAt,
        final: true,
      }
    }),
    transcriptCursor: transcript.length,
    createdAt,
  } satisfies HandoffPayload
  const status = statusMap[String(raw.status ?? 'pending')] ?? 'WAITING'
  return {
    id,
    callId: payload.callId,
    status,
    payload,
    enqueuedAt: createdAt,
    acceptedAt: Date.parse(String(raw.accepted_at ?? '')) || null,
    acceptedBy: typeof raw.operator_id === 'string' ? raw.operator_id : null,
    acceptedByOperatorId: typeof raw.operator_id === 'string' ? raw.operator_id : null,
    resolvedAt: Date.parse(String(raw.resolved_at ?? '')) || null,
    resolutionReason: (raw.resolution_reason === 'CUSTOMER_LEFT' || raw.resolution_reason === 'NO_RIDE_NEEDED' || raw.resolution_reason === 'OTHER')
      ? raw.resolution_reason : null,
    resolutionNote: typeof raw.resolution_note === 'string' ? raw.resolution_note : null,
    customerLeftAt: Date.parse(String(raw.customer_left_at ?? '')) || null,
    outcome: (() => {
      const outcome = raw.outcome_json && typeof raw.outcome_json === 'object'
        ? raw.outcome_json as Record<string, unknown>
        : raw.outcome && typeof raw.outcome === 'object'
          ? raw.outcome as Record<string, unknown>
          : null
      if (!outcome) return null
      return {
        bookingId: String(outcome.booking_id ?? outcome.bookingId ?? ''),
        vehicleId: typeof outcome.vehicle_type === 'string' ? outcome.vehicle_type : null,
        vehicleLabel: String(outcome.vehicle_label ?? outcome.vehicleLabel ?? ''),
        fareAmount: numberFrom(outcome.fare_amount ?? outcome.fareAmount),
        pickupAddress: String(outcome.pickup_address ?? outcome.pickupAddress ?? ''),
        destinationAddress: String(outcome.destination_address ?? outcome.destinationAddress ?? ''),
        bookedByOperator: typeof outcome.booked_by_operator === 'string'
          ? outcome.booked_by_operator
          : typeof outcome.bookedByOperator === 'string' ? outcome.bookedByOperator : null,
      }
    })(),
  }
}

function handoffMessageFromApi(value: unknown): TranscriptEntry {
  const raw = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  return {
    id: String(raw.message_id ?? raw.id ?? ''),
    role: (raw.role === 'operator' || raw.role === 'customer' ? raw.role : 'system'),
    text: String(raw.text ?? ''),
    at: Date.parse(String(raw.created_at ?? raw.at ?? '')) || numberFrom(raw.at) || Date.now(),
    final: true,
  }
}

/** HTTP client for the P-160 FastAPI gateway. Unsupported APIs fail explicitly. */

interface HttpOptions {
  baseUrl: string
  /** Bearer token from the auth provider; kept in memory only. */
  getToken?: () => string | null
}

function toApiError(status: number, message: string): ApiError {
  if (status === 400 || status === 422) return new ApiError('INVALID_INPUT', message)
  if (status === 401 || status === 403) return new ApiError('UNAUTHORIZED', message)
  if (status === 404) return new ApiError('NOT_FOUND', message)
  if (status === 409) return new ApiError('CONFLICT', message)
  if (status === 504) return new ApiError('PROVIDER_TIMEOUT', message)
  return new ApiError('UNAVAILABLE', message)
}

function apiErrorMessage(raw: string): string {
  if (!raw) return 'Yêu cầu không thành công.'
  try {
    const payload: unknown = JSON.parse(raw)
    if (!payload || typeof payload !== 'object') return raw
    const body = payload as Record<string, unknown>
    const detail = body.detail
    if (typeof detail === 'string') return detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const fields = detail as Record<string, unknown>
      if (typeof fields.msg === 'string') return fields.msg
      if (typeof fields.message === 'string') return fields.message
    }
    if (Array.isArray(detail)) {
      const messages = detail.flatMap((item) =>
        item && typeof item === 'object' && typeof (item as Record<string, unknown>).msg === 'string'
          ? [String((item as Record<string, unknown>).msg)]
          : [],
      )
      if (messages.length) return messages.join(' ')
    }
    if (typeof body.message === 'string') return body.message
  } catch {
    // Several P-160 endpoints return a plain-text detail instead of JSON.
  }
  return raw
}

export function createHttpApiClient({ baseUrl, getToken }: HttpOptions): ApiClient {
  const normalizedBase = baseUrl.replace(/\/$/, '')
  const apiBaseUrl = normalizedBase.endsWith('/api/v1')
    ? normalizedBase
    : `${normalizedBase}/api/v1`
  async function request<T>(
    path: string,
    init: RequestInit & { idempotencyKey?: string } = {},
    root = false,
  ): Promise<T> {
    const { idempotencyKey, ...rest } = init
    const headers = new Headers(rest.headers)
    headers.set('Content-Type', 'application/json')
    headers.set('Accept-Language', 'vi-VN')
    const token = getToken?.()
    if (token) headers.set('Authorization', `Bearer ${token}`)
    if (idempotencyKey) headers.set('Idempotency-Key', idempotencyKey)

    let response: Response
    try {
      const requestBase = root ? apiRoot(normalizedBase) : apiBaseUrl
      response = await fetch(`${requestBase}${path}`, { ...rest, headers })
    } catch (cause) {
      throw new ApiError('UNAVAILABLE', 'Không kết nối được máy chủ AloSM.')
    }

    if (!response.ok) {
      const detail = await response.text().catch(() => '')
      throw toApiError(response.status, apiErrorMessage(detail))
    }
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  }

  const body = (payload: unknown): RequestInit => ({
    method: 'POST',
    body: JSON.stringify(payload),
  })

  async function login(phone: string, password: string): Promise<LoginResult> {
    const result = await request<Record<string, unknown>>('/auth/login', body({ phone, password }))
    if (result.requires_2fa) {
      const pendingToken = typeof result.pending_token === 'string' ? result.pending_token : ''
      if (!pendingToken) throw new ApiError('UNAVAILABLE', 'Máy chủ không trả về mã xác thực đang chờ.')
      return { twoFactorRequired: true, pendingToken }
    }
    const user = authUserFromApi(result)
    if (!user.token) throw new ApiError('UNAUTHORIZED', 'Máy chủ không trả về access token.')
    return user
  }

  async function resolveCandidate(candidate: AddressCandidate): Promise<string> {
    const sessionId = activeSessionId
    if (!sessionId) throw new ApiError('UNAUTHORIZED', 'Không có phiên đặt xe đang hoạt động.')
    const key = `${sessionId}|${candidate.id}`
    const existing = resolvedPlaces.get(key)
    if (existing) return existing
    const providerPlaceId = candidate.providerPlaceId ?? candidate.id.split(':').slice(1).join(':')
    const provider = candidate.provider ?? candidate.id.split(':')[0]
    if (!providerPlaceId || !provider) throw new ApiError('INVALID_INPUT', 'Địa điểm chưa có mã từ nhà cung cấp bản đồ.')
    const pending = request<{ place_id: string }>('/places/resolve', body({
      provider,
      provider_place_id: providerPlaceId,
      session_id: sessionId,
      display_name: candidate.displayAddress,
      formatted_address: candidate.formattedAddress ?? candidate.displayAddress,
      latitude: candidate.lat,
      longitude: candidate.lng,
      types: candidate.types ?? [],
    })).then((result) => result.place_id)
    resolvedPlaces.set(key, pending)
    try {
      return await pending
    } catch (error) {
      resolvedPlaces.delete(key)
      throw error
    }
  }

  async function quote(pickup: AddressCandidate, destination: AddressCandidate, vehicleId: string) {
    const sessionId = activeSessionId
    if (!sessionId) throw new ApiError('UNAUTHORIZED', 'Không có phiên đặt xe đang hoạt động.')
    const [pickupId, destinationId] = await Promise.all([
      resolveCandidate(pickup),
      resolveCandidate(destination),
    ])
    const result = await request<Record<string, unknown>>('/quotes', body({
      session_id: sessionId,
      pickup_place_id: pickupId,
      destination_place_id: destinationId,
      vehicle_type: vehicleId,
    }))
    const route = result.route_snapshot as Record<string, unknown> | undefined
    const fare: FareQuote = {
      vehicleId,
      vehicleLabel: String((result.pricing_snapshot as Record<string, unknown> | undefined)?.vehicle_label ?? vehicleId),
      currency: 'VND',
      amount: Number(result.fare_amount ?? 0),
      distanceKm: Number(route?.distance_meters ?? 0) / 1000,
      etaMinutes: Math.round(Number(route?.duration_seconds ?? 0) / 60),
    }
    issuedQuotes.set(quoteKey(sessionId, pickup, destination, vehicleId), { quoteId: String(result.quote_id), fare })
    return { fare, quoteId: String(result.quote_id) }
  }

  return {
    requestOtp: async () => {
      throw new ApiError('INVALID_INPUT', 'P-160 đăng nhập bằng số điện thoại và mật khẩu, không dùng OTP.')
    },
    verifyOtp: async () => {
      throw new ApiError('INVALID_INPUT', 'P-160 đăng nhập bằng số điện thoại và mật khẩu, không dùng OTP.')
    },
    loginOperator: (phone, password) => login(phone, password),
    loginCustomer: (phone, password) => login(phone, password),
    verifyTwoFactorLogin: async (pendingToken, code) => {
      const result = await request<Record<string, unknown>>('/auth/2fa/verify-login', body({
        pending_token: pendingToken,
        code,
      }))
      const user = authUserFromApi(result)
      if (!user.token) throw new ApiError('UNAUTHORIZED', 'Máy chủ không trả về access token.')
      return user
    },
    currentSession: async () => {
      const result = await request<Record<string, unknown>>('/auth/me')
      const user = authUserFromApi({ ...result, access_token: getToken?.() })
      return user
    },
    serverEnv: async () => (await request<{ status: string; env: string }>('/health', {}, true)).env,

    createConversationSession: async (channel = 'WEB_TEXT') => {
      const result = await request<{ session_id: string }>('/sessions', body({ channel, device_id: 'browser' }))
      activeSessionId = result.session_id
      return { sessionId: result.session_id }
    },
    createLiveKitToken: async (callId) => {
      const result = await request<{ server_url: string; participant_token: string }>(
        '/livekit/token', body({ participant_attributes: { 'alosm.call_id': callId } }),
      )
      return { serverUrl: result.server_url, participantToken: result.participant_token }
    },
    createOperatorLiveKitToken: async (handoffId) => {
      const result = await request<{
        server_url: string; participant_token: string; handoff_id: string; room_name: string
      }>('/livekit/operator-token', body({ handoff_id: handoffId }))
      return {
        serverUrl: result.server_url,
        participantToken: result.participant_token,
        handoffId: result.handoff_id,
        roomName: result.room_name,
      }
    },
    startConversation: (sessionId) => request<ConversationTurn>(`/sessions/${encodeURIComponent(sessionId)}/start`, body({})),
    sendConversationMessage: (sessionId, message) => request<ConversationTurn>(
      `/sessions/${encodeURIComponent(sessionId)}/messages`, body({ message, source: 'TEXT' }),
    ),
    sendConversationCommand: (sessionId, command: ConversationCommand) => request<ConversationTurn>(
      `/sessions/${encodeURIComponent(sessionId)}/commands`, body(command),
    ),
    endConversationSession: async (sessionId, reason) => {
      await request(`/sessions/${encodeURIComponent(sessionId)}/end`, body({ reason }))
      if (activeSessionId === sessionId) activeSessionId = null
    },

    searchAddress: async (query) => {
      const result = await request<{ candidates?: Array<Record<string, unknown>> }>(
        `/places/search?q=${encodeURIComponent(query)}`,
      )
      return (result.candidates ?? []).map(addressFromApi)
    },
    getDrivingRoute: async (pickup, destination) => {
      if (!activeSessionId) throw new ApiError('UNAUTHORIZED', 'Không có phiên đặt xe đang hoạt động.')
      const result = await request<Record<string, unknown>>('/routes/preview', body({
        session_id: activeSessionId,
        pickup: { lat: pickup.lat, lng: pickup.lng },
        destination: { lat: destination.lat, lng: destination.lng },
      }))
      const geometry = result.geometry as { coordinates?: unknown[] } | null
      const points = Array.isArray(geometry?.coordinates)
        ? geometry.coordinates.flatMap((point) => Array.isArray(point) && point.length >= 2
          ? [{ lat: numberFrom(point[1]), lng: numberFrom(point[0]) }]
          : [])
        : [{ lat: pickup.lat, lng: pickup.lng }, { lat: destination.lat, lng: destination.lng }]
      return {
        status: 'OK',
        distanceMeters: numberFrom(result.distance_meters),
        durationSeconds: numberFrom(result.duration_seconds),
        points,
      } satisfies DrivingRoute
    },
    listVehicles: async () => {
      const rows = await request<Array<Record<string, unknown>>>('/vehicles')
      return rows.map((row) => ({
        id: String(row.id),
        label: String(row.label),
        seats: numberFrom(row.seats),
        baseFare: numberFrom(row.base_fare),
        perKm: numberFrom(row.per_km),
      }))
    },
    quoteFare: async (pickup, destination, vehicleId) => (await quote(pickup, destination, vehicleId)).fare,

    createBooking: async (input: CreateBookingInput, idempotencyKey) => {
      if (input.bookedBy === 'operator') {
        throw new ApiError(
          'UNAVAILABLE',
          'P-160 chưa có endpoint để operator đặt chuyến thay khách trong handoff; chưa tạo booking để tránh ghi chuyến vào tài khoản operator.',
        )
      }
      const sessionId = activeSessionId
      if (!sessionId) throw new ApiError('UNAUTHORIZED', 'Không có phiên đặt xe đang hoạt động.')
      const pickup = input.pickup.selected
      const destination = input.destination.selected
      if (!pickup || !destination || !input.pickup.confirmed || !input.destination.confirmed) {
        throw new ApiError('INVALID_INPUT', 'Cần xác nhận cả điểm đón và điểm đến trước khi đặt xe.')
      }
      const cached = issuedQuotes.get(quoteKey(sessionId, pickup, destination, input.vehicleId))
      const quoteResult = cached ?? (await quote(pickup, destination, input.vehicleId))
      const [pickupId, destinationId] = await Promise.all([resolveCandidate(pickup), resolveCandidate(destination)])
      const result = await request<Record<string, unknown>>('/bookings', {
        ...body({
          session_id: sessionId,
          quote_id: quoteResult.quoteId,
          pickup: { name: pickup.displayAddress, lat: pickup.lat, lng: pickup.lng, place_id: pickupId },
          destination: { name: destination.displayAddress, lat: destination.lat, lng: destination.lng, place_id: destinationId },
        }),
        idempotencyKey,
      })
      return {
        id: String(result.booking_id),
        callId: input.callId,
        customerPhoneMasked: input.customerPhoneMasked,
        pickup,
        destination,
        vehicleLabel: quoteResult.fare.vehicleLabel,
        fare: quoteResult.fare,
        schedule: { kind: 'NOW', atEpochMs: null, display: 'Đặt ngay' },
        status: 'CONFIRMED',
        bookedBy: input.bookedBy,
        createdAt: Date.now(),
      } satisfies Booking
    },
    listBookings: async () => {
      const rows = await request<Array<Record<string, unknown>>>('/bookings')
      return rows.map((row) => {
        const location = (value: unknown): AddressCandidate => {
          const item = value && typeof value === 'object' ? value as Record<string, unknown> : {}
          const displayAddress = String(item.display_name ?? item.name ?? item.address ?? 'Địa điểm đã xác nhận')
          return {
            id: String(item.place_id ?? ''), displayAddress, city: displayAddress.split(',').at(-1)?.trim() ?? '',
            lat: numberFrom(item.lat), lng: numberFrom(item.lng), confidence: null,
          }
        }
        const vehicleId = String(row.vehicle_type ?? 'CAR_4')
        const fare: FareQuote = {
          vehicleId, vehicleLabel: vehicleId, currency: 'VND', amount: numberFrom(row.estimated_fare),
          distanceKm: 0, etaMinutes: 0,
        }
        return {
          id: String(row.booking_id), callId: '', customerPhoneMasked: '', pickup: location(row.pickup),
          destination: location(row.destination), vehicleLabel: vehicleId, fare,
          schedule: { kind: 'NOW', atEpochMs: null, display: 'Đặt ngay' },
          status: String(row.status).toUpperCase() === 'CANCELLED' ? 'CANCELLED' : 'CONFIRMED',
          bookedBy: 'ai', createdAt: Date.parse(String(row.created_at ?? '')) || Date.now(),
        } as Booking
      })
    },

    requestHandoff: async (payload: HandoffPayload) => {
      if (!activeSessionId) throw new ApiError('UNAUTHORIZED', 'Không có phiên đặt xe đang hoạt động.')
      const result = await request('/handoffs', body({
        session_id: activeSessionId,
        // The backend requires both texts non-empty and caps them (500 / 4000), so an empty or long
        // summary would turn into a 422 on the one request that gets a customer to a human.
        reason: (payload.summary.trim() || 'Khách yêu cầu gặp tổng đài viên').slice(0, 500),
        reason_code: payload.reason,
        summary: (payload.summary.trim() || 'Khách yêu cầu gặp tổng đài viên').slice(0, 4000),
        pending_action: 'CONTINUE_BOOKING',
      }))
      return queueEntryFromApi(result)
    },
    listQueue: async () => {
      const result = await request<{ entries?: unknown[] }>('/hitl/queue')
      return (result.entries ?? []).map(queueEntryFromApi)
    },
    getQueueEntry: async (id) => queueEntryFromApi(await request(`/handoffs/${encodeURIComponent(id)}`)),
    listHandoffMessages: async (id) => {
      const result = await request<unknown[]>(`/handoffs/${encodeURIComponent(id)}/messages`)
      return result.map(handoffMessageFromApi)
    },
    sendHandoffMessage: async (id, text) => handoffMessageFromApi(await request(
      `/handoffs/${encodeURIComponent(id)}/messages`, body({ text }),
    )),
    quoteHandoffFare: async (id, pickup, destination, vehicleId) => {
      const candidate = (value: AddressCandidate) => ({
        provider: value.provider ?? value.id.split(':')[0],
        provider_place_id: value.providerPlaceId ?? value.id.split(':').slice(1).join(':'),
        display_name: value.displayAddress,
        formatted_address: value.formattedAddress ?? value.displayAddress,
        latitude: value.lat,
        longitude: value.lng,
        types: value.types ?? [],
      })
      const result = await request<Record<string, unknown>>(
        `/handoffs/${encodeURIComponent(id)}/quotes`,
        body({ pickup: candidate(pickup), destination: candidate(destination), vehicle_type: vehicleId }),
      )
      const route = result.route_snapshot as Record<string, unknown> | undefined
      const pricing = result.pricing_snapshot as Record<string, unknown> | undefined
      const fare: FareQuote = {
        vehicleId,
        vehicleLabel: String(result.vehicle_label ?? pricing?.vehicle_label ?? vehicleId),
        currency: 'VND',
        amount: numberFrom(result.fare_amount),
        distanceKm: numberFrom(route?.distance_meters) / 1000,
        etaMinutes: Math.round(numberFrom(route?.duration_seconds) / 60),
      }
      const quoteId = String(result.quote_id ?? '')
      if (!quoteId) throw new ApiError('UNAVAILABLE', 'Máy chủ không trả về mã báo giá.')
      handoffQuotes.set(`${id}|${pickup.id}|${destination.id}|${vehicleId}`, {
        quoteId, fare, pickupId: String(result.pickup_place_id ?? ''),
        destinationId: String(result.destination_place_id ?? ''),
      })
      return { quoteId, fare }
    },
    createHandoffBooking: async (id, input: CreateBookingInput, idempotencyKey) => {
      if (input.bookedBy !== 'operator') {
        throw new ApiError('INVALID_INPUT', 'API này chỉ dành cho operator đặt chuyến trong handoff.')
      }
      const pickup = input.pickup.selected
      const destination = input.destination.selected
      if (!pickup || !destination || !input.pickup.confirmed || !input.destination.confirmed) {
        throw new ApiError('INVALID_INPUT', 'Cần đọc lại và xác nhận cả điểm đón, điểm đến với khách.')
      }
      const quote = handoffQuotes.get(`${id}|${pickup.id}|${destination.id}|${input.vehicleId}`)
      if (!quote) throw new ApiError('CONFLICT', 'Báo giá đã thay đổi; hãy lấy báo giá mới trước khi chốt chuyến.')
      const result = await request<Record<string, unknown>>(
        `/handoffs/${encodeURIComponent(id)}/bookings`,
        {
          ...body({
            quote_id: quote.quoteId,
            pickup_place_id: quote.pickupId,
            destination_place_id: quote.destinationId,
            vehicle_type: input.vehicleId,
            pickup_confirmed: input.pickup.confirmed,
            destination_confirmed: input.destination.confirmed,
          }),
          idempotencyKey,
        },
      )
      const scheduleRaw = result.schedule && typeof result.schedule === 'object'
        ? result.schedule as Record<string, unknown>
        : null
      const scheduleKind = String(scheduleRaw?.kind ?? '').toLowerCase()
      const scheduledAt = typeof scheduleRaw?.pickup_at === 'string' ? Date.parse(scheduleRaw.pickup_at) : NaN
      return {
        id: String(result.booking_id),
        callId: input.callId,
        customerPhoneMasked: input.customerPhoneMasked,
        pickup,
        destination,
        vehicleLabel: quote.fare.vehicleLabel,
        fare: quote.fare,
        schedule: scheduleRaw ? {
          kind: scheduleKind === 'scheduled' ? 'LATER' as const : 'NOW' as const,
          atEpochMs: Number.isFinite(scheduledAt) ? scheduledAt : null,
          display: String(scheduleRaw.raw ?? (scheduleKind === 'scheduled' ? 'Đã hẹn giờ' : 'Đặt ngay')),
        } : { kind: 'NOW', atEpochMs: null, display: 'Đặt ngay' },
        status: 'CONFIRMED',
        bookedBy: 'operator',
        createdAt: Date.now(),
      } satisfies Booking
    },
    acceptQueueEntry: async (id) => {
      await request(`/handoffs/${encodeURIComponent(id)}/accept`, body({}))
      return queueEntryFromApi(await request(`/handoffs/${encodeURIComponent(id)}`))
    },
    releaseQueueEntry: async (id) => {
      await request(`/handoffs/${encodeURIComponent(id)}/release`, body({}))
      return queueEntryFromApi(await request(`/handoffs/${encodeURIComponent(id)}`))
    },
    resolveQueueEntry: async (id, resolution, close) => {
      const reason = close?.reason ?? (resolution === 'RESOLVED' ? 'ANSWERED' : 'OTHER')
      await request(`/handoffs/${encodeURIComponent(id)}/resolve`, body({ reason, note: close?.note }))
      return queueEntryFromApi(await request(`/handoffs/${encodeURIComponent(id)}`))
    },

    listOperatorPresence: async () => {
      // P-160 exposes aggregate counts, not operator identities.
      return []
    },
    getShiftSummary: async () => {
      const result = await request<{
        availability?: Record<string, unknown>
        me?: Record<string, unknown>
      }>('/hitl/queue')
      const availability = result.availability ?? {}
      const onDuty = numberFrom(availability.operators_on_duty)
      const available = numberFrom(availability.operators_available)
      const onBreak = numberFrom(availability.operators_on_break)
      return { onDuty, available, onBreak, busy: Math.max(0, onDuty - available - onBreak), viewerOnBreak: result.me?.on_break === true }
    },
    setShiftBreak: async (onBreak) => {
      const result = await request<{ availability?: Record<string, unknown> }>('/hitl/break', body({ on_break: onBreak }))
      const availability = result.availability ?? {}
      const onDuty = numberFrom(availability.operators_on_duty)
      const available = numberFrom(availability.operators_available)
      const onBreakCount = numberFrom(availability.operators_on_break)
      return { onDuty, available, onBreak: onBreakCount, busy: Math.max(0, onDuty - available - onBreakCount), viewerOnBreak: onBreak }
    },

    getHealth: () => request<{ status: string; env: string }>('/health', {}, true),
    getDemoAccounts: async () => ({ otp: null, operatorPassword: null, adminId: null, adminPassword: null }),

    listManagedUsers: async () => {
      throw new ApiError('UNAVAILABLE', 'P-160 chưa cung cấp API danh sách người dùng quản trị.')
    },
    getLatencySpans: async () => {
      throw new ApiError('UNAVAILABLE', 'P-160 chưa cung cấp API độ trễ theo span.')
    },

    listCallLogs: (filter: CallLogFilter) => {
      const params = new URLSearchParams()
      if (filter.fromDate) params.set('from', filter.fromDate)
      if (filter.toDate) params.set('to', filter.toDate)
      if (filter.phoneQuery) params.set('phone', filter.phoneQuery)
      if (filter.outcome && filter.outcome !== 'ALL') params.set('outcome', filter.outcome)
      void params
      return Promise.reject(new ApiError('UNAVAILABLE', 'P-160 lưu lịch sử hội thoại theo session, chưa có API call log.'))
    },
    appendCallLog: async (_record) => undefined,

    // The operator queue uses the authenticated SSE stream. Other subscribers
    // use this lightweight refresh until they have a dedicated event channel.
    subscribe: (listener) => {
      const timer = globalThis.setInterval(listener, 5_000)
      return () => globalThis.clearInterval(timer)
    },
  }
}
