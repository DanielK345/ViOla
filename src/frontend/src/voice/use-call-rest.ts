import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { api } from '@/api'
import type { ConversationTurn } from '@/api/contracts'
import { evaluateBookingReadiness } from '@/lib/booking-guard'
import { EMPTY_SLOT } from '@/lib/types'
import type {
  AddressCandidate,
  AddressSlot,
  Booking,
  CallSnapshot,
  HandoffProgress,
  HandoffReason,
  RideSchedule,
  ScheduleKind,
  SlotKind,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'
import { createBrowserTts, type TtsHandle } from './tts'
import type { CallController, UseCallOptions } from './call-types'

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

function addressCandidate(value: unknown): AddressCandidate | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Record<string, unknown>
  return {
    id: String(raw.id ?? ''),
    displayAddress: String(raw.display_address ?? raw.displayAddress ?? ''),
    ward: typeof raw.ward === 'string' ? raw.ward : undefined,
    district: typeof raw.district === 'string' ? raw.district : undefined,
    city: String(raw.city ?? ''),
    lat: Number(raw.lat ?? 0),
    lng: Number(raw.lng ?? 0),
    confidence: typeof raw.confidence === 'number' ? raw.confidence : null,
  }
}

function addressSlot(value: unknown): AddressSlot {
  const raw = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  const candidates = Array.isArray(raw.candidates)
    ? raw.candidates.map(addressCandidate).filter((item): item is AddressCandidate => item !== null)
    : []
  const selected = addressCandidate(raw.selected)
  if (selected && !candidates.some((item) => item.id === selected.id)) candidates.push(selected)
  return {
    raw: typeof raw.raw === 'string' ? raw.raw : null,
    candidates,
    selected,
    confirmed: raw.confirmed === true,
  }
}

function snapshotFromApi(value: Record<string, unknown> | null, fallback: CallSnapshot): CallSnapshot {
  if (!value) return fallback
  const fareRaw = value.fare && typeof value.fare === 'object' ? value.fare as Record<string, unknown> : null
  const scheduleRaw = value.schedule && typeof value.schedule === 'object' ? value.schedule as Record<string, unknown> : null
  const schedule: RideSchedule | null = scheduleRaw ? {
    kind: String(scheduleRaw.kind).toUpperCase() === 'LATER' ? 'LATER' : 'NOW',
    atEpochMs: typeof scheduleRaw.at_epoch_ms === 'number' ? scheduleRaw.at_epoch_ms : null,
    display: String(scheduleRaw.display ?? ''),
  } : null
  const fare = fareRaw ? {
    vehicleId: String(fareRaw.vehicle_id ?? ''),
    vehicleLabel: String(fareRaw.vehicle_label ?? ''),
    currency: 'VND' as const,
    amount: Number(fareRaw.amount ?? 0),
    distanceKm: Number(fareRaw.distance_km ?? 0),
    etaMinutes: Number(fareRaw.eta_minutes ?? 0),
  } : null
  return {
    callId: String(value.call_id ?? fallback.callId),
    customerPhoneMasked: String(value.customer_phone_masked ?? ''),
    status: String(value.status ?? 'CONNECTING').toUpperCase() as CallSnapshot['status'],
    intent: String(value.intent ?? 'UNKNOWN').toUpperCase() as CallSnapshot['intent'],
    intentConfidence: Number(value.intent_confidence ?? 0),
    lastSttConfidence: typeof value.last_stt_confidence === 'number' ? value.last_stt_confidence : null,
    pickup: addressSlot(value.pickup),
    destination: addressSlot(value.destination),
    vehicleId: typeof value.vehicle_id === 'string' ? value.vehicle_id : null,
    schedule,
    fare,
    tripReference: typeof value.trip_reference === 'string' ? value.trip_reference : null,
    recognitionFailures: Number(value.recognition_failures ?? 0),
    clarificationAttempts: Number(value.clarification_attempts ?? 0),
    intentAttempts: Number(value.intent_attempts ?? 0),
    scheduleAttempts: Number(value.schedule_attempts ?? 0),
    handoffReason: typeof value.handoff_reason === 'string' ? value.handoff_reason as HandoffReason : null,
    handoffOffer: typeof value.handoff_offer === 'string' ? value.handoff_offer as HandoffReason : null,
    endRequest: String(value.end_request ?? 'NONE').toUpperCase() as CallSnapshot['endRequest'],
    lastError: typeof value.last_error === 'string' ? value.last_error : null,
    startedAt: Number(value.started_at ?? Date.now()),
    version: Number(value.version ?? 0),
  }
}

function transcriptFromApi(value: Array<Record<string, unknown>>): TranscriptEntry[] {
  return value.map((entry, index) => ({
    id: String(entry.id ?? `rest-${Date.now()}-${index}`),
    role: String(entry.role ?? 'system') as TranscriptEntry['role'],
    text: String(entry.text ?? ''),
    at: Number(entry.at ?? Date.now()),
    final: entry.final !== false,
    confidence: typeof entry.confidence === 'number' ? entry.confidence : undefined,
  }))
}

function bookingFromTurn(value: Record<string, unknown> | null, snapshot: CallSnapshot): Booking | null {
  if (!value || !snapshot.pickup.selected || !snapshot.destination.selected || !snapshot.fare) return null
  const schedule = snapshot.schedule ?? { kind: 'NOW', atEpochMs: null, display: 'Đặt ngay' }
  return {
    id: String(value.id ?? value.booking_id ?? snapshot.tripReference ?? ''),
    callId: snapshot.callId,
    customerPhoneMasked: snapshot.customerPhoneMasked,
    pickup: snapshot.pickup.selected,
    destination: snapshot.destination.selected,
    vehicleLabel: snapshot.fare.vehicleLabel,
    fare: snapshot.fare,
    schedule,
    status: 'CONFIRMED',
    bookedBy: 'ai',
    createdAt: Date.now(),
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Yêu cầu không thành công.'
}

export function useRestCall({ onBooked, onHandedOff }: UseCallOptions = {}): CallController {
  const [snapshot, setSnapshot] = useState(() => pendingSnapshot('pending'))
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [vehicles, setVehicles] = useState<VehicleOption[]>([])
  const [speaking, setSpeaking] = useState(false)
  const [audioMuted, setAudioMutedState] = useState(false)
  const [busy, setBusy] = useState(false)
  const [bargedIn, setBargedIn] = useState(false)
  const [connected, setConnected] = useState(false)
  const [booking, setBooking] = useState<Booking | null>(null)
  const [handoff, setHandoff] = useState<HandoffProgress | null>(null)
  const [connectionError, setConnectionError] = useState<string | null>(null)
  const [serviceError, setServiceError] = useState<string | null>(null)
  const [refusedCommand, setRefusedCommand] = useState<string | null>(null)
  const sessionIdRef = useRef<string | null>(null)
  const startedRef = useRef(false)
  const endedRef = useRef(false)
  const ttsRef = useRef(createBrowserTts())
  const utteranceRef = useRef<TtsHandle | null>(null)
  const mutedRef = useRef(false)
  const callbacksRef = useRef({ onBooked, onHandedOff })
  const lastBookingIdRef = useRef<string | null>(null)
  const lastHandoffIdRef = useRef<string | null>(null)
  callbacksRef.current = { onBooked, onHandedOff }

  useEffect(() => {
    let cancelled = false
    void api().listVehicles().then((items) => !cancelled && setVehicles(items)).catch(() => !cancelled && setVehicles([]))
    return () => { cancelled = true }
  }, [])

  useEffect(() => () => {
    ttsRef.current.cancelAll()
  }, [])

  useEffect(() => {
    const id = handoff?.queueEntryId
    if (!id || handoff?.status === 'RESOLVED' || handoff?.status === 'ABANDONED') return
    let cancelled = false
    const poll = async () => {
      try {
        const entry = await api().getQueueEntry(id)
        if (cancelled) return
        setHandoff({
          queueEntryId: entry.id,
          status: entry.status,
          acceptedBy: entry.acceptedBy,
          acceptedAt: entry.acceptedAt,
        })
      } catch {
        // Queue state is supplementary; keep the active call readable on a poll failure.
      }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), 5_000)
    return () => { cancelled = true; window.clearInterval(timer) }
  }, [handoff?.queueEntryId, handoff?.status])

  const speak = useCallback((text: string) => {
    if (mutedRef.current || !text.trim()) return
    const handle = ttsRef.current.speak(text)
    utteranceRef.current = handle
    setSpeaking(true)
    void handle.done.then(() => {
      if (ttsRef.current.pending > 0) return
      utteranceRef.current = null
      setSpeaking(false)
    })
  }, [])

  const applyTurn = useCallback((turn: ConversationTurn) => {
    const next = snapshotFromApi(turn.snapshot, snapshot)
    setSnapshot(next)
    const entries = transcriptFromApi(turn.transcript_entries ?? [])
    if (entries.length) {
      setTranscript((current) => [...current, ...entries])
      entries.filter((entry) => entry.role === 'agent').forEach((entry) => speak(entry.text))
    }
    if (turn.applied === false) setRefusedCommand(turn.command ?? 'Lệnh không được áp dụng')
    else setRefusedCommand(null)
    if (turn.action === 'HANDOFF') {
      const queueEntryId = String(turn.state?.handoff_id ?? '')
      if (queueEntryId && lastHandoffIdRef.current !== queueEntryId) {
        lastHandoffIdRef.current = queueEntryId
        setHandoff({ queueEntryId, status: 'WAITING' })
        callbacksRef.current.onHandedOff?.(queueEntryId)
      }
    }
    const created = bookingFromTurn(turn.booking_detail, next)
    if (created && lastBookingIdRef.current !== created.id) {
      lastBookingIdRef.current = created.id
      setBooking(created)
      callbacksRef.current.onBooked?.(created)
    }
  }, [snapshot, speak])

  const start = useCallback(async () => {
    if (startedRef.current) return
    startedRef.current = true
    endedRef.current = false
    setBusy(true)
    setConnectionError(null)
    try {
      const created = await api().createConversationSession()
      sessionIdRef.current = created.sessionId
      setSnapshot(pendingSnapshot(created.sessionId))
      const turn = await api().startConversation(created.sessionId)
      applyTurn(turn)
      setConnected(true)
    } catch (error) {
      setConnectionError(errorMessage(error))
      startedRef.current = false
    } finally {
      setBusy(false)
    }
  }, [applyTurn])

  const runCommand = useCallback(async (command: Parameters<ReturnType<typeof api>['sendConversationCommand']>[1]) => {
    const sessionId = sessionIdRef.current
    if (!sessionId || endedRef.current) {
      setConnectionError('Cuộc gọi chưa kết nối với phiên hội thoại P-160.')
      return
    }
    setBusy(true)
    setServiceError(null)
    try {
      applyTurn(await api().sendConversationCommand(sessionId, command))
    } catch (error) {
      setServiceError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }, [applyTurn])

  const submitUtterance = useCallback(async (text: string) => {
    const message = text.trim()
    const sessionId = sessionIdRef.current
    if (!message || !sessionId || endedRef.current) return
    if (message === '/transfer' || message === '/agent') {
      await runCommand({ type: 'handoff.request', reason: 'CUSTOMER_REQUESTED' })
      return
    }
    setBusy(true)
    setServiceError(null)
    try {
      applyTurn(await api().sendConversationMessage(sessionId, message))
    } catch (error) {
      setServiceError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }, [applyTurn, runCommand])

  const chooseCandidate = useCallback((slot: SlotKind, candidateId: string) =>
    runCommand({ type: 'slot.choose', slot, candidate_id: candidateId }), [runCommand])
  const confirmSlot = useCallback((slot: SlotKind) => runCommand({ type: 'slot.confirm', slot }), [runCommand])
  const correctSlot = useCallback((slot: SlotKind) => runCommand({ type: 'slot.reject', slot }), [runCommand])
  const chooseVehicle = useCallback((vehicleId: string) => runCommand({ type: 'vehicle.choose', vehicle_id: vehicleId }), [runCommand])
  const chooseSchedule = useCallback((kind: ScheduleKind, text?: string) =>
    runCommand({ type: 'schedule.choose', kind, text }), [runCommand])
  const confirmBooking = useCallback(() => runCommand({ type: 'booking.confirm' }), [runCommand])
  const escalate = useCallback((reason: HandoffReason) => runCommand({ type: 'handoff.request', reason }), [runCommand])
  // The three handoff buttons go as the sentences they stand for: the text path has no typed command for them,
  // and the engine reads these the same way it reads a spoken yes, no or "quay lại".
  const acceptHandoffOffer = useCallback(() => submitUtterance('Tôi muốn chuyển cho tổng đài viên.'), [submitUtterance])
  const declineHandoffOffer = useCallback(() => submitUtterance('Tôi muốn thử lại.'), [submitUtterance])
  const returnToAssistant = useCallback(
    () => submitUtterance('Thôi không cần tổng đài nữa, tôi tự đặt.'),
    [submitUtterance],
  )

  const endCall = useCallback(async (outcome?: 'AI_COMPLETED' | 'HITL_COMPLETED' | 'FAILED') => {
    endedRef.current = true
    setConnected(false)
    ttsRef.current.cancelAll()
    const sessionId = sessionIdRef.current
    sessionIdRef.current = null
    if (sessionId) {
      try {
        await api().endConversationSession(
          sessionId,
          outcome ?? (snapshot.status === 'COMPLETED' ? 'AI_COMPLETED' : 'USER_ENDED'),
        )
      } catch (error) {
        setServiceError(errorMessage(error))
      }
    }
  }, [snapshot.status])

  const bargeIn = useCallback(() => {
    if (!speaking) return
    utteranceRef.current?.cancel()
    utteranceRef.current = null
    ttsRef.current.cancelAll()
    setSpeaking(false)
    setBargedIn(true)
    window.setTimeout(() => setBargedIn(false), 1800)
  }, [speaking])

  const setAudioMuted = useCallback((muted: boolean) => {
    mutedRef.current = muted
    setAudioMutedState(muted)
    if (muted) {
      ttsRef.current.cancelAll()
      utteranceRef.current = null
      setSpeaking(false)
    }
  }, [])

  const readiness = useMemo(() => evaluateBookingReadiness(snapshot), [snapshot])
  const audio = useMemo(() => ({ contextRate: null, streamRate: 0, resampling: false }), [])

  return {
    snapshot,
    transcript,
    vehicles,
    speaking,
    audioMuted,
    busy,
    bargedIn,
    connected,
    sttProvider: 'P-160 REST',
    liveTranscript: '',
    partialsApplied: 0,
    booking,
    handoff,
    waitingAhead: null,
    readiness,
    connectionError,
    serviceError,
    dismissServiceError: () => setServiceError(null),
    audio,
    refusedCommand,
    dismissRefusal: () => setRefusedCommand(null),
    start,
    submitUtterance,
    // P-160 receives voice through its LiveKit worker. The REST conversation
    // transport intentionally accepts finalized text only.
    sendAudio: (_chunk: ArrayBuffer) => undefined,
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
    chatConnected: false,
    chatClosed: handoff?.status === 'RESOLVED' || handoff?.status === 'ABANDONED',
    sendChatMessage: async (_text: string) => {
      setServiceError('Phiên hội thoại P-160 chưa cung cấp chat REST cho tổng đài viên.')
    },
    bargeIn,
    setAudioMuted,
    endCall,
  }
}
