import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ParticipantKind, Room, RoomEvent, Track } from 'livekit-client'

import { ApiError, api } from '@/api'
import type { CallSnapshot, HandoffProgress, HandoffReason, QueueStatus, TranscriptEntry, VehicleOption } from '@/lib/types'
import { EMPTY_SLOT } from '@/lib/types'
import { evaluateBookingReadiness } from '@/lib/booking-guard'
import type { CallController, UseCallOptions } from './call-types'

const BOOKING_STATE_V1 = 'alosm.booking_state.v1'
const BOOKING_STATE_V2 = 'alosm.booking_state.v2'
const RPC_TIMEOUT_MS = 8_000

/** What the worker answers to a UI command. Anything else is treated as a failed call. */
type CommandReply = { ok: boolean; error?: string }

/** Why a command was refused, in words the customer can act on. */
const REFUSAL_TEXT: Record<string, string> = {
  QUOTE_STALE: 'Giá đã thay đổi. Anh/chị xem lại giá mới rồi xác nhận lại nhé.',
  NO_QUOTE: 'Chưa có báo giá để xác nhận.',
  FORBIDDEN: 'Lệnh này không được phép từ thiết bị này.',
  INVALID_COMMAND: 'Lệnh không hợp lệ.',
  AGENT_UNAVAILABLE: 'Trợ lý chưa sẵn sàng. Anh/chị thử lại sau giây lát.',
}

/** Said when a transport failure forces the three handoff buttons to go as words instead. */
const SAY_CHUYEN = 'Tôi muốn chuyển cho tổng đài viên.'
const SAY_THU_LAI = 'Tôi muốn thử lại.'
const SAY_QUAY_LAI = 'Thôi không cần tổng đài nữa, tôi tự đặt.'

function pendingSnapshot(callId: string): CallSnapshot {
  return {
    callId,
    customerPhoneMasked: '',
    status: 'CONNECTING',
    intent: 'UNKNOWN',
    intentConfidence: 0,
    lastSttConfidence: null,
    pickup: { ...EMPTY_SLOT },
    destination: { ...EMPTY_SLOT },
    vehicleId: null,
    schedule: null,
    fare: null,
    tripReference: null,
    recognitionFailures: 0,
    clarificationAttempts: 0,
    intentAttempts: 0,
    scheduleAttempts: 0,
    handoffReason: null,
    handoffOffer: null,
    endRequest: 'NONE',
    lastError: null,
    startedAt: Date.now(),
    version: 0,
  }
}

function object(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null
}

function place(value: unknown) {
  const raw = object(value)
  if (!raw) return null
  const address = String(raw.display_address ?? raw.display_name ?? raw.address ?? '')
  const id = String(raw.id ?? raw.place_id ?? '')
  if (!id || !address) return null
  return {
    id,
    displayAddress: address,
    city: String(raw.city ?? address.split(',').at(-1)?.trim() ?? ''),
    lat: Number(raw.lat ?? raw.latitude ?? 0),
    lng: Number(raw.lng ?? raw.longitude ?? 0),
    confidence: null,
    provider: typeof raw.provider === 'string' ? raw.provider : undefined,
    providerPlaceId: typeof raw.provider_place_id === 'string' ? raw.provider_place_id : undefined,
    formattedAddress: typeof raw.formatted_address === 'string' ? raw.formatted_address : address,
    types: Array.isArray(raw.types) ? raw.types.map(String) : [],
  }
}

function slot(value: unknown) {
  const raw = object(value) ?? {}
  const candidates = Array.isArray(raw.candidates)
    ? raw.candidates.map(place).filter((candidate): candidate is NonNullable<ReturnType<typeof place>> => candidate !== null)
    : []
  const selected = place(raw.selected)
  if (selected && !candidates.some((candidate) => candidate.id === selected.id)) candidates.push(selected)
  return {
    raw: typeof raw.raw === 'string' ? raw.raw : null,
    candidates,
    selected,
    confirmed: raw.confirmed === true,
  }
}

function statusFrom(value: string, handoffStatus: string | null, hasBooking = false): CallSnapshot['status'] {
  if (value === 'HANDOFF' || handoffStatus) {
    return handoffStatus === 'connected' || handoffStatus === 'accepted' ? 'HUMAN_ACTIVE' : 'HANDOFF_PENDING'
  }
  if (value === 'BOOKED') return 'COMPLETED'
  if (value === 'AWAITING_CONFIRMATION' || value === 'QUOTED') return 'READY_TO_BOOK'
  if (value === 'ENDED') return hasBooking ? 'COMPLETED' : 'FAILED'
  return 'COLLECTING_PICKUP'
}

function scheduleFrom(schedule: Record<string, unknown>): NonNullable<CallSnapshot['schedule']> {
  const kind = String(schedule.kind ?? '').toLowerCase()
  const later = kind === 'scheduled' || kind === 'later'
  const at = typeof schedule.pickup_at === 'string' ? Date.parse(schedule.pickup_at) : Number.NaN
  return {
    kind: later ? 'LATER' : 'NOW',
    atEpochMs: later && Number.isFinite(at) ? at : null,
    display: String(schedule.raw ?? schedule.display ?? (later ? 'Đã hẹn giờ' : 'Đặt ngay')),
  }
}

function snapshotFromVoiceState(
  raw: Record<string, unknown>,
  current: CallSnapshot,
  vehicles: VehicleOption[],
): CallSnapshot {
  const pickup = slot(raw.pickup)
  const destination = slot(raw.dropoff ?? raw.destination)
  const vehicleSlot = object(raw.vehicle)
  const v1Vehicle = typeof raw.vehicle_type === 'string' ? raw.vehicle_type : null
  const vehicleId = typeof vehicleSlot?.selected === 'string' ? vehicleSlot.selected : v1Vehicle
  const quote = object(raw.quote)
  const v1Quote = object(raw.fare)
  const fareSource = quote ?? v1Quote
  const fare = fareSource && vehicleId
    ? {
        vehicleId,
        vehicleLabel: vehicles.find((vehicle) => vehicle.id === vehicleId)?.label ?? vehicleId,
        currency: String(fareSource.currency ?? 'VND') as 'VND',
        amount: Number(fareSource.amount ?? fareSource.fare_amount ?? 0),
        distanceKm: Number(fareSource.distance_km ?? 0),
        etaMinutes: Number(fareSource.eta_minutes ?? 0),
      }
    : null
  const booking = object(raw.booking)
  const handoff = object(raw.handoff)
  const handoffId = typeof handoff?.handoff_id === 'string' ? handoff.handoff_id : null
  const failure = object(raw.failure)
  const snapshotStatus = String(raw.status ?? '')
  const schedule = object(raw.schedule)
  return {
    ...current,
    callId: String(raw.call_id ?? raw.session_id ?? current.callId),
    status: statusFrom(
      snapshotStatus,
      typeof handoff?.status === 'string' ? handoff.status : (handoffId ? 'pending' : null),
      typeof booking?.booking_id === 'string',
    ),
    intent: String(raw.intent ?? 'BOOK_RIDE').toUpperCase() as CallSnapshot['intent'],
    intentConfidence: 1,
    pickup,
    destination,
    vehicleId,
    schedule: schedule ? scheduleFrom(schedule) : null,
    fare,
    tripReference: typeof booking?.booking_id === 'string' ? booking.booking_id : current.tripReference,
    handoffReason: handoffId ? 'CUSTOMER_REQUESTED' : null,
    handoffOffer: typeof raw.handoff_offer === 'string' ? raw.handoff_offer as HandoffReason : null,
    lastError: failure ? String(failure.code ?? 'VOICE_AGENT_ERROR') : null,
    version: Number(raw.revision ?? raw.version ?? current.version + 1),
    endRequest: raw.cancellation_confirmation_pending === true ? 'PENDING' : current.endRequest,
  }
}

const HANDOFF_STATUS: Record<string, QueueStatus> = {
  pending: 'WAITING',
  accepted: 'ACCEPTED',
  connected: 'ACCEPTED',
  resolved: 'RESOLVED',
  failed: 'ABANDONED',
}
const HANDOFF_ORDER: QueueStatus[] = ['WAITING', 'ACCEPTED', 'RESOLVED', 'ABANDONED']

/** ISO-8601 with the +07:00 offset the command contract requires, whatever zone the browser is in. */
function toVietnamIso(epochMs: number): string {
  return new Date(epochMs + 7 * 3_600_000).toISOString().replace(/\.\d{3}Z$/, '+07:00')
}

function failureText(value: unknown): string | null {
  const failure = object(value)
  if (!failure) return null
  const code = String(failure.code ?? '')
  return code ? `Dịch vụ đang gặp sự cố (${code}).` : null
}

function uuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  throw new ApiError('UNAVAILABLE', 'Trình duyệt cần hỗ trợ tạo định danh an toàn để mở cuộc gọi.')
}

export function useLiveKitCall({ onBooked, onHandedOff }: UseCallOptions = {}): CallController {
  const [callId, setCallId] = useState('pending')
  const [snapshot, setSnapshot] = useState(() => pendingSnapshot('pending'))
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [vehicles, setVehicles] = useState<VehicleOption[]>([])
  const [speaking, setSpeaking] = useState(false)
  const [audioMuted, setAudioMutedState] = useState(false)
  const [microphoneMuted, setMicrophoneMutedState] = useState(false)
  const [microphoneLevel, setMicrophoneLevel] = useState(0)
  const [audioPlaybackBlocked, setAudioPlaybackBlocked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [connected, setConnected] = useState(false)
  const [booking, setBooking] = useState<CallController['booking']>(null)
  const [handoff, setHandoff] = useState<HandoffProgress | null>(null)
  const [chatEntries, setChatEntries] = useState<TranscriptEntry[]>([])
  const [connectionError, setConnectionError] = useState<string | null>(null)
  const [serviceError, setServiceError] = useState<string | null>(null)
  const [refusedCommand, setRefusedCommand] = useState<string | null>(null)
  const [liveTranscript, setLiveTranscript] = useState('')
  const snapshotRef = useRef(snapshot)
  const vehiclesRef = useRef(vehicles)
  snapshotRef.current = snapshot
  vehiclesRef.current = vehicles
  const roomRef = useRef<Room | null>(null)
  const addTranscriptRef = useRef<(role: TranscriptEntry['role'], text: string) => void>(() => {})
  const sessionIdRef = useRef<string | null>(null)
  const callIdRef = useRef('')
  const startedRef = useRef(false)
  const endedRef = useRef(false)
  const transcriptSequenceRef = useRef(0)
  const audioElementsRef = useRef(new Set<HTMLMediaElement>())
  const audioMutedRef = useRef(false)
  // v2 is the booking state of record. v1 still arrives (failures, operator takeover) and must not
  // overwrite it, or the screen flips between two descriptions of the same call on every turn.
  const sawV2Ref = useRef(false)
  const revisionRef = useRef(-1)
  const fingerprintRef = useRef<string | null>(null)
  const callbacksRef = useRef({ onBooked, onHandedOff })
  callbacksRef.current = { onBooked, onHandedOff }

  useEffect(() => {
    let cancelled = false
    void api().listVehicles().then((items) => !cancelled && setVehicles(items)).catch(() => {})
    return () => { cancelled = true }
  }, [])

  /**
   * One line per LiveKit transcription segment. A customer's words arrive as a stream of growing interim
   * results and then a final one; each belongs to the same segment, so it replaces the line instead of adding one.
   */
  const upsertSegment = useCallback((role: TranscriptEntry['role'], text: string, segmentId: string | undefined, final: boolean) => {
    const clean = text.trim()
    if (!clean) return
    if (role === 'customer' && !final) {
      setLiveTranscript(clean)
      return
    }
    if (!segmentId) {
      addTranscriptRef.current(role, clean)
      return
    }
    const id = `livekit-${callIdRef.current}-${segmentId}`
    setTranscript((current) => {
      const index = current.findIndex((item) => item.id === id)
      if (index >= 0) return current.map((item, i) => (i === index ? { ...item, text: clean, final: true } : item))
      return [...current, { id, role, text: clean, at: Date.now(), final: true }]
    })
    if (role === 'customer') setLiveTranscript('')
  }, [])

  const addTranscript = useCallback((role: TranscriptEntry['role'], text: string) => {
    const clean = text.trim()
    if (!clean) return
    transcriptSequenceRef.current += 1
    const entry: TranscriptEntry = {
      id: `livekit-${callIdRef.current}-${transcriptSequenceRef.current}`,
      role,
      text: clean,
      at: Date.now(),
      final: true,
    }
    setTranscript((current) => {
      if (current.some((item) => item.role === role && item.text === clean && Math.abs(item.at - entry.at) < 5000)) {
        return current
      }
      return [...current, entry]
    })
    if (role === 'customer') setLiveTranscript('')
  }, [])
  addTranscriptRef.current = addTranscript

  const applyBookingState = useCallback((raw: Record<string, unknown>) => {
    const quoteView = object(raw.quote)
    fingerprintRef.current = typeof quoteView?.fingerprint === 'string' ? quoteView.fingerprint : null
    const next = snapshotFromVoiceState(raw, snapshotRef.current, vehiclesRef.current)
    snapshotRef.current = next
    setSnapshot(next)
    const failure = failureText(raw.failure)
    setServiceError(failure)

    const handoffState = object(raw.handoff)
    const handoffId = typeof handoffState?.handoff_id === 'string' ? handoffState.handoff_id : null
    if (handoffId) {
      const published = HANDOFF_STATUS[String(handoffState?.status ?? '')] ?? 'WAITING'
      setHandoff((current) => {
        if (current?.queueEntryId === handoffId) {
          // The snapshot only ever moves the status forward; the queue poll stays the source of the detail.
          return HANDOFF_ORDER.indexOf(published) > HANDOFF_ORDER.indexOf(current.status)
            ? { ...current, status: published }
            : current
        }
        callbacksRef.current.onHandedOff?.(handoffId)
        return { queueEntryId: handoffId, status: published }
      })
    } else if (String(raw.status ?? '') !== 'HANDOFF') {
      // The customer went back to the assistant: the snapshot no longer describes any handoff. Forget one that
      // was still only waiting; one an operator has touched stays, because the queue poll owns its ending.
      setHandoff((current) => (current?.status === 'WAITING' ? null : current))
    }

    const bookingState = object(raw.booking)
    const bookingId = typeof bookingState?.booking_id === 'string' ? bookingState.booking_id : null
    if (bookingId && next.pickup.selected && next.destination.selected && next.fare) {
      setBooking((current) => {
        if (current?.id === bookingId) return current
        const created = {
          id: bookingId,
          callId: callIdRef.current,
          customerPhoneMasked: '',
          pickup: next.pickup.selected!,
          destination: next.destination.selected!,
          vehicleLabel: next.fare!.vehicleLabel,
          fare: next.fare!,
          schedule: next.schedule ?? { kind: 'NOW' as const, atEpochMs: null, display: 'Đặt ngay' },
          status: 'CONFIRMED' as const,
          bookedBy: 'ai' as const,
          createdAt: Date.now(),
        }
        callbacksRef.current.onBooked?.(created)
        return created
      })
    }
  }, [])

  const start = useCallback(async () => {
    if (startedRef.current) return
    startedRef.current = true
    endedRef.current = false
    setBusy(true)
    setConnectionError(null)
    let sessionId: string | null = null
    let room: Room | null = null
    try {
      const id = uuid()
      const created = await api().createConversationSession('WEB_VOICE')
      sessionId = created.sessionId
      sessionIdRef.current = sessionId
      callIdRef.current = id
      setCallId(id)
      setSnapshot(pendingSnapshot(id))
      const credentials = await api().createLiveKitToken(id)
      room = new Room({ adaptiveStream: true, dynacast: true })
      roomRef.current = room

      room.registerTextStreamHandler('lk.transcription', (reader, participantInfo) => {
        void reader.readAll().then((text) => {
          const identity = participantInfo.identity.toLowerCase()
          const role = identity.startsWith('customer-') ? 'customer' : identity.startsWith('operator-') ? 'operator' : 'agent'
          // Attributes are read after the stream closes: the trailer is where LiveKit marks a segment final.
          const attributes = reader.info.attributes ?? {}
          upsertSegment(role, text, attributes['lk.segment_id'], attributes['lk.transcription_final'] !== 'false')
        }).catch(() => {})
      })
      const applyData = (payload: Uint8Array, _participant?: unknown, _kind?: unknown, topic?: string) => {
        if (topic !== BOOKING_STATE_V1 && topic !== BOOKING_STATE_V2) return
        try {
          const decoded = JSON.parse(new TextDecoder().decode(payload)) as unknown
          const state = object(decoded)
          if (!state) return
          if (topic === BOOKING_STATE_V2) {
            const revision = Number(state.revision ?? -1)
            // The data channel is ordered, but a re-published older snapshot must never rewind the screen.
            if (Number.isFinite(revision) && revision < revisionRef.current) return
            sawV2Ref.current = true
            revisionRef.current = Number.isFinite(revision) ? revision : revisionRef.current
            applyBookingState(state)
          } else if (sawV2Ref.current) {
            // Only the failure notice is v1-only; the rest would contradict the v2 snapshot.
            setServiceError(failureText(state.failure))
          } else {
            applyBookingState(state)
          }
        } catch {
          setServiceError('Không đọc được trạng thái cuộc gọi từ LiveKit.')
        }
      }
      room.on(RoomEvent.DataReceived, applyData)
      room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
        setSpeaking(speakers.some((speaker) => speaker.identity !== room?.localParticipant.identity))
        setMicrophoneLevel(speakers.find((speaker) => speaker.identity === room?.localParticipant.identity)?.audioLevel ?? 0)
      })
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind !== Track.Kind.Audio) return
        const element = track.attach()
        element.autoplay = true
        element.muted = audioMutedRef.current
        element.setAttribute('aria-hidden', 'true')
        element.style.display = 'none'
        document.body.appendChild(element)
        audioElementsRef.current.add(element)
      })
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        for (const element of track.detach()) {
          audioElementsRef.current.delete(element)
          element.remove()
        }
      })
      room.on(RoomEvent.Disconnected, () => {
        setConnected(false)
        if (!endedRef.current) setConnectionError('Kết nối LiveKit đã ngắt. Hãy tải lại màn hình để kết nối lại.')
      })
      room.on(RoomEvent.AudioPlaybackStatusChanged, (playing) => setAudioPlaybackBlocked(!playing))

      await room.connect(credentials.serverUrl, credentials.participantToken)
      setConnected(true)
      try {
        await room.localParticipant.setMicrophoneEnabled(true, { echoCancellation: true, noiseSuppression: true })
      } catch {
        setServiceError('Không mở được micro. Anh/chị vẫn có thể nhắn bằng ô nhập văn bản.')
      }
      await room.startAudio().then(() => setAudioPlaybackBlocked(false)).catch(() => setAudioPlaybackBlocked(true))
    } catch (error) {
      room?.disconnect()
      roomRef.current = null
      if (sessionId) {
        void api().endConversationSession(sessionId, 'LIVEKIT_CONNECT_FAILED').catch(() => {})
        sessionIdRef.current = null
      }
      setConnectionError(error instanceof Error ? error.message : 'Không kết nối được cuộc gọi LiveKit.')
      startedRef.current = false
    } finally {
      setBusy(false)
    }
  }, [addTranscript, applyBookingState, upsertSegment])

  const sendText = useCallback(async (text: string) => {
    const message = text.trim()
    const room = roomRef.current
    if (!message || endedRef.current) return
    if (!room || room.state !== 'connected') {
      setConnectionError('Cuộc gọi chưa kết nối với LiveKit.')
      return
    }
    if (message.length > 2000) {
      setServiceError('Tin nhắn không được vượt quá 2.000 ký tự.')
      return
    }
    setBusy(true)
    setServiceError(null)
    try {
      await room.localParticipant.sendText(message, { topic: 'lk.chat' })
      addTranscript('customer', message)
    } catch (error) {
      setServiceError(error instanceof Error ? error.message : 'Không gửi được nội dung vào cuộc gọi.')
    } finally {
      setBusy(false)
    }
  }, [addTranscript])

  const agentIdentity = useCallback((): string | undefined => {
    const room = roomRef.current
    if (!room) return undefined
    for (const participant of room.remoteParticipants.values()) {
      if (participant.kind === ParticipantKind.AGENT) return participant.identity
    }
    return undefined
  }, [])

  /** One typed UI command over LiveKit RPC. Never throws: a failure comes back as `{ ok: false, error }`. */
  const sendCommand = useCallback(async (method: string, payload: Record<string, unknown> = {}): Promise<CommandReply> => {
    const room = roomRef.current
    const destinationIdentity = agentIdentity()
    if (!room || room.state !== 'connected' || !destinationIdentity) return { ok: false, error: 'AGENT_UNAVAILABLE' }
    try {
      const raw = await room.localParticipant.performRpc({
        destinationIdentity,
        method,
        payload: JSON.stringify(payload),
        responseTimeout: RPC_TIMEOUT_MS,
      })
      const reply = object(JSON.parse(raw))
      if (reply && typeof reply.ok === 'boolean') {
        return { ok: reply.ok, error: typeof reply.error === 'string' ? reply.error : undefined }
      }
      return { ok: false, error: 'BAD_RESPONSE' }
    } catch {
      return { ok: false, error: 'RPC_FAILED' }
    }
  }, [agentIdentity])

  /**
   * Prefer the typed command: it is exact, and it skips the language model. If the worker cannot be reached
   * by RPC the same intent goes as a sentence instead, so the button still does something. A rejected
   * command is shown to the customer and is not retried as text, because the worker said no on purpose.
   */
  const runCommand = useCallback(async (method: string, payload: Record<string, unknown>, fallbackText?: string) => {
    const reply = await sendCommand(method, payload)
    if (reply.ok) return
    const transport = reply.error === 'AGENT_UNAVAILABLE' || reply.error === 'RPC_FAILED' || reply.error === 'BAD_RESPONSE'
    if (transport && fallbackText) {
      await sendText(fallbackText)
      return
    }
    setRefusedCommand((reply.error && REFUSAL_TEXT[reply.error]) || 'Trợ lý chưa xử lý được thao tác này. Anh/chị nói hoặc nhắn lại giúp em.')
  }, [sendCommand, sendText])

  const slotName = (kind: 'pickup' | 'destination') => (kind === 'pickup' ? 'pickup' : 'dropoff')
  const slotLabel = (kind: 'pickup' | 'destination') => (kind === 'pickup' ? 'điểm đón' : 'điểm đến')

  const chooseCandidate = useCallback(async (kind: 'pickup' | 'destination', candidateId: string) => {
    const candidate = snapshot[kind].candidates.find((item) => item.id === candidateId)
    if (!candidate) return
    await runCommand('slot.choose', { slot: slotName(kind), place_id: candidate.id },
      `Tôi chọn ${candidate.displayAddress} làm ${slotLabel(kind)}.`)
  }, [runCommand, snapshot])
  const confirmSlot = useCallback(async (kind: 'pickup' | 'destination') => {
    await runCommand('slot.confirm', { slot: slotName(kind) }, `Tôi xác nhận ${slotLabel(kind)} này.`)
  }, [runCommand])
  const correctSlot = useCallback(async (kind: 'pickup' | 'destination') => {
    await runCommand('slot.reject', { slot: slotName(kind) }, `Tôi muốn sửa ${slotLabel(kind)}.`)
  }, [runCommand])
  const chooseVehicle = useCallback(async (vehicleId: string) => {
    const vehicle = vehicles.find((item) => item.id === vehicleId)
    await runCommand('vehicle.choose', { vehicle_type: vehicleId }, `Tôi chọn ${vehicle?.label ?? vehicleId}.`)
  }, [runCommand, vehicles])
  const chooseSchedule = useCallback(async (kind: 'NOW' | 'LATER', text?: string, pickupAtMs?: number) => {
    if (kind === 'NOW') {
      await runCommand('schedule.choose', { kind: 'now' }, 'Tôi muốn đặt xe ngay bây giờ.')
      return
    }
    const spoken = `Tôi muốn đặt xe ${text ?? 'vào thời gian đã nói'}.`
    if (pickupAtMs !== undefined && Number.isFinite(pickupAtMs)) {
      // A picked instant is a typed command; the worker converts it with its own clock and refuses far days.
      await runCommand('schedule.choose', { kind: 'scheduled', pickup_at: toVietnamIso(pickupAtMs) }, spoken)
      return
    }
    // A time said in words ("8 giờ sáng mai") is for the worker's own parser, so it goes as speech would.
    await sendText(spoken)
  }, [runCommand, sendText])
  const confirmBooking = useCallback(async () => {
    const fingerprint = fingerprintRef.current
    if (!fingerprint) {
      setRefusedCommand(REFUSAL_TEXT.NO_QUOTE)
      return
    }
    // No text fallback: the fingerprint is what ties this tap to the price on screen.
    await runCommand('booking.confirm', { quote_fingerprint: fingerprint })
  }, [runCommand])
  const escalate = useCallback(async (reason: string) => {
    await runCommand('handoff.request', { reason: reason.slice(0, 240) }, `Tôi muốn gặp tổng đài viên. Lý do: ${reason}.`)
  }, [runCommand])
  const acceptHandoffOffer = useCallback(() => runCommand('handoff.accept_offer', {}, SAY_CHUYEN), [runCommand])
  const declineHandoffOffer = useCallback(() => runCommand('handoff.decline_offer', {}, SAY_THU_LAI), [runCommand])
  const returnToAssistant = useCallback(() => runCommand('handoff.cancel', {}, SAY_QUAY_LAI), [runCommand])

  const sendChatMessage = useCallback(async (text: string) => {
    const id = handoff?.queueEntryId
    if (!id || handoff.status === 'RESOLVED' || handoff.status === 'ABANDONED') {
      setServiceError('Cuộc gọi đã kết thúc, không thể gửi tin nhắn.')
      return
    }
    try {
      const message = await api().sendHandoffMessage(id, text)
      setChatEntries((current) => current.some((entry) => entry.id === message.id) ? current : [...current, message])
    } catch (error) {
      setServiceError(error instanceof Error ? error.message : 'Không gửi được tin nhắn cho tổng đài viên.')
    }
  }, [handoff])

  const submitUtterance = useCallback(async (text: string) => {
    if (handoff?.queueEntryId) {
      await sendChatMessage(text)
      return
    }
    await sendText(text)
  }, [handoff?.queueEntryId, sendChatMessage, sendText])

  useEffect(() => {
    const id = handoff?.queueEntryId
    if (!id || handoff?.status === 'RESOLVED' || handoff?.status === 'ABANDONED') return
    let stopped = false
    const poll = async () => {
      try {
        const [entry, messages] = await Promise.all([api().getQueueEntry(id), api().listHandoffMessages(id)])
        if (stopped) return
        setHandoff({
          queueEntryId: entry.id,
          status: entry.status,
          acceptedBy: entry.acceptedBy,
          acceptedAt: entry.acceptedAt,
          outcome: entry.outcome,
        })
        setChatEntries(messages)
        if (entry.outcome) {
          const currentSnapshot = snapshotRef.current
          const outcomeAddress = (idValue: string, displayAddress: string) => ({
            id: `${entry.outcome!.bookingId}:${idValue}`,
            displayAddress,
            city: displayAddress.split(',').at(-1)?.trim() ?? '',
            lat: 0,
            lng: 0,
            confidence: null,
          })
          const pickup = currentSnapshot.pickup.selected?.displayAddress === entry.outcome.pickupAddress
            ? currentSnapshot.pickup.selected
            : outcomeAddress('pickup', entry.outcome.pickupAddress)
          const destination = currentSnapshot.destination.selected?.displayAddress === entry.outcome.destinationAddress
            ? currentSnapshot.destination.selected
            : outcomeAddress('destination', entry.outcome.destinationAddress)
          const fare = {
            vehicleId: entry.outcome.vehicleId ?? currentSnapshot.vehicleId ?? '',
            vehicleLabel: entry.outcome.vehicleLabel,
            currency: 'VND' as const,
            amount: entry.outcome.fareAmount,
            distanceKm: currentSnapshot.fare?.distanceKm ?? 0,
            etaMinutes: currentSnapshot.fare?.etaMinutes ?? 0,
          }
          const completedSnapshot = {
            ...currentSnapshot,
            status: 'COMPLETED',
            vehicleId: fare.vehicleId,
            fare,
            tripReference: entry.outcome!.bookingId,
          } satisfies CallSnapshot
          snapshotRef.current = completedSnapshot
          setSnapshot(completedSnapshot)
          const created = {
            id: entry.outcome.bookingId,
            callId: currentSnapshot.callId,
            customerPhoneMasked: currentSnapshot.customerPhoneMasked,
            pickup,
            destination,
            vehicleLabel: entry.outcome.vehicleLabel,
            fare,
            schedule: currentSnapshot.schedule ?? { kind: 'NOW' as const, atEpochMs: null, display: 'Đặt ngay' },
            status: 'CONFIRMED' as const,
            bookedBy: 'operator' as const,
            createdAt: Date.now(),
          }
          setBooking((current) => current?.id === created.id ? current : created)
        }
      } catch {
        // The queue is supplemental to the active audio session.
      }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), 2000)
    return () => { stopped = true; window.clearInterval(timer) }
  }, [handoff?.queueEntryId, handoff?.status])

  const endCall = useCallback(async (outcome?: 'AI_COMPLETED' | 'HITL_COMPLETED' | 'FAILED') => {
    endedRef.current = true
    setConnected(false)
    const room = roomRef.current
    roomRef.current = null
    room?.disconnect()
    for (const element of audioElementsRef.current) element.remove()
    audioElementsRef.current.clear()
    const sessionId = sessionIdRef.current
    sessionIdRef.current = null
    if (sessionId) {
      try {
        const defaultOutcome = booking?.bookedBy === 'operator'
          ? 'HITL_COMPLETED'
          : booking ? 'AI_COMPLETED' : 'USER_ENDED'
        await api().endConversationSession(sessionId, outcome ?? defaultOutcome)
      } catch (error) {
        setServiceError(error instanceof Error ? error.message : 'Không đóng được phiên cuộc gọi.')
      }
    }
  }, [booking])

  const setAudioMuted = useCallback((muted: boolean) => {
    audioMutedRef.current = muted
    setAudioMutedState(muted)
    for (const element of audioElementsRef.current) element.muted = muted
  }, [])
  const setMicrophoneMuted = useCallback((muted: boolean) => {
    setMicrophoneMutedState(muted)
    const room = roomRef.current
    if (room) void room.localParticipant.setMicrophoneEnabled(!muted).catch(() => {})
  }, [])
  const resumeAudioPlayback = useCallback(async () => {
    const room = roomRef.current
    if (!room) return
    await room.startAudio()
    setAudioPlaybackBlocked(false)
  }, [])

  const readiness = useMemo(() => evaluateBookingReadiness(snapshot), [snapshot])
  const allTranscript = useMemo(() => {
    const byId = new Map([...transcript, ...chatEntries].map((entry) => [entry.id, entry]))
    return [...byId.values()].sort((a, b) => a.at - b.at)
  }, [chatEntries, transcript])

  return {
    snapshot,
    transcript: allTranscript,
    vehicles,
    speaking,
    audioMuted,
    microphoneMuted,
    microphoneLevel,
    setMicrophoneMuted,
    audioPlaybackBlocked,
    resumeAudioPlayback,
    busy,
    bargedIn: false,
    connected,
    sttProvider: connected ? 'LiveKit' : null,
    liveTranscript,
    partialsApplied: 0,
    booking,
    handoff,
    waitingAhead: null,
    readiness,
    connectionError,
    serviceError,
    dismissServiceError: () => setServiceError(null),
    audio: { contextRate: null, streamRate: 0, resampling: false },
    refusedCommand,
    dismissRefusal: () => setRefusedCommand(null),
    start,
    submitUtterance,
    sendAudio: () => undefined,
    chooseCandidate,
    confirmSlot,
    correctSlot,
    chooseVehicle,
    chooseSchedule,
    confirmBooking,
    escalate,
    acceptHandoffOffer,
    declineHandoffOffer,
    returnToAssistant,
    chatConnected: handoff?.status === 'ACCEPTED',
    chatAvailable: Boolean(handoff?.queueEntryId)
      && handoff?.status !== 'RESOLVED'
      && handoff?.status !== 'ABANDONED',
    chatClosed: handoff?.status === 'RESOLVED' || handoff?.status === 'ABANDONED',
    sendChatMessage,
    bargeIn: () => { void sendCommand('tts.cancel') },
    setAudioMuted,
    endCall,
  } as CallController
}
