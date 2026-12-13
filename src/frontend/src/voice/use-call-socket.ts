import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'

import { api } from '@/api'
import { getSessionToken } from '@/api/session-token'
import { evaluateBookingReadiness } from '@/lib/booking-guard'
import { config } from '@/lib/config'
import { EMPTY_SLOT } from '@/lib/types'
import type {
  HandoffProgress,
  Booking,
  CallSnapshot,
  HandoffReason,
  ScheduleKind,
  SlotKind,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'
import { createBrowserTts, type TtsHandle } from './tts'
import { openCallSocket, type CallSocket, type ServerEvent } from './call-socket'
import { createPcmStreamPlayer, type PcmStreamPlayer } from './pcm-player'
import {
  displayedRecognition,
  EMPTY_RECOGNITION,
  recognitionDisplayReducer,
} from './recognition-display'

/**
 * Call screen driver.
 *
 * Since CP2 this holds no conversation logic. It opens the gateway socket,
 * forwards what the customer did, and renders the snapshot the server
 * publishes (`docs/claude-mvp-demo-guide.md` §11.7). There is no local copy of
 * the intent classifier, the slot rules or the booking guard — the previous
 * `conversation-policy.ts` moved to `src/viola_conversation` and the tests
 * moved with it.
 *
 * Speech is still produced in the browser while the TTS provider is fake: the
 * server sends `ttsMode: 'client'` and this speaks the agent's transcript with
 * `speechSynthesis`. When CP4 lands the real adapter the server streams audio
 * instead and this stops speaking.
 */

export interface UseCallOptions {
  onBooked?: (booking: Booking) => void
  onHandedOff?: (queueEntryId: string) => void
}

export interface CallController {
  snapshot: CallSnapshot
  transcript: TranscriptEntry[]
  vehicles: VehicleOption[]
  /** True while the agent's voice is playing — barge-in cancels it. */
  speaking: boolean
  /**
   * Speaker muted. The conversation carries on; only playback stops.
   *
   * The prototype's header has this toggle and it silences `speechSynthesis`.
   * v1 shipped it as local component state that changed an icon and nothing
   * else — a dead control, which is worse than no control, because the
   * customer presses it and ViOla keeps talking.
   */
  audioMuted: boolean
  /** LiveKit microphone state; absent on the text-only transport. */
  microphoneMuted?: boolean
  microphoneLevel?: number
  setMicrophoneMuted?: (muted: boolean) => void
  audioPlaybackBlocked?: boolean
  resumeAudioPlayback?: () => Promise<void>
  busy: boolean
  bargedIn: boolean
  connected: boolean
  sttProvider: string | null
  liveTranscript: string
  /** Hypotheses this browser has applied. Diagnostic only. */
  partialsApplied: number
  booking: Booking | null
  /** Realtime lifecycle of this call's human handoff. */
  /** Progress of this call's handoff, once one exists. */
  handoff: HandoffProgress | null
  /**
   * Còn bao nhiêu người vào hàng trước mà vẫn đang chờ.
   *
   * `null` là «không có gì để hiện» — chưa chuyển tổng đài, hoặc đã được tiếp
   * nhận. Khác hẳn `0`, nghĩa là «không còn ai trước bạn». Máy chủ tự im khi
   * hàng rời khỏi WAITING, nên đây chỉ giữ lại đúng con số nó gửi.
   */
  waitingAhead: number | null
  /** Vietnamese reasons the booking action is unavailable, mirrored for the UI. */
  readiness: ReturnType<typeof evaluateBookingReadiness>
  /** Set when the socket could not be established or was closed by the server. */
  connectionError: string | null
  /**
   * A recoverable server-side failure, in Vietnamese: the address service, the
   * fare service, recognition, speech.
   *
   * These used to be dropped on the floor — the handler showed only
   * `recoverable: false`, which is nearly none of them. The call does survive
   * a recoverable error, but "survives" is not "unaffected": the customer is
   * being transferred, or hearing nothing, and had no way to tell that from
   * the app having frozen. ViOla says most of these out loud too; this is the
   * copy for the one case where it cannot, which is TTS itself failing.
   */
  serviceError: string | null
  dismissServiceError: () => void
  /** What the audio device actually gave us, for diagnosing playback complaints. */
  audio: ReturnType<PcmStreamPlayer['describe']>
  /**
   * The last command the server declined (`command.ack` with `applied: false`).
   * A decline is a normal outcome — confirming an address that is still
   * ambiguous, for instance — but it must be visible, or the customer taps a
   * button and nothing happens.
   */
  refusedCommand: string | null
  dismissRefusal: () => void
  start: () => Promise<void>
  submitUtterance: (text: string) => Promise<void>
  sendAudio: (chunk: ArrayBuffer) => void
  chooseCandidate: (slot: SlotKind, candidateId: string) => Promise<void>
  confirmSlot: (slot: SlotKind) => Promise<void>
  correctSlot: (slot: SlotKind) => Promise<void>
  chooseVehicle: (vehicleId: string) => Promise<void>
  /** `text` carries what the customer typed; required for `LATER`, ignored for `NOW`. */
  chooseSchedule: (kind: ScheduleKind, text?: string) => Promise<void>
  confirmBooking: () => Promise<void>
  escalate: (reason: HandoffReason) => Promise<void>
  /**
   * True once an operator has accepted (`snapshot.status === 'HUMAN_ACTIVE'`)
   * and the operator has not resolved/abandoned the call since. Gates whether
   * `sendChatMessage` does anything — see docs/PLAN.md Phase 2, P2.7.
   */
  chatConnected: boolean
  /** True while an open handoff can accept customer messages, including queue wait. */
  chatAvailable?: boolean
  /** True once the operator has resolved or the customer abandoned. Terminal. */
  chatClosed: boolean
  /** Live human chat, once `chatConnected`. A no-op otherwise. */
  sendChatMessage: (text: string) => Promise<void>
  bargeIn: () => void
  setAudioMuted: (muted: boolean) => void
  endCall: (outcome?: 'AI_COMPLETED' | 'HITL_COMPLETED' | 'FAILED') => Promise<void>
}

function newCallId(): string {
  const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, '')
  return `CA-${stamp}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`
}

/**
 * Typed shortcuts for the same escalation the "Gặp tổng đài" button sends.
 * Case/whitespace-insensitive, and only when the whole message is the
 * command — `/transfer` mixed into a sentence is still just a sentence.
 */
const MANUAL_TRANSFER_COMMANDS = new Set(['/transfer', '/agent'])

/** Mirrors the `disabled` guard the transfer button uses in `customer-console.tsx`. */
function isHandedOff(status: CallSnapshot['status']): boolean {
  return status === 'HANDOFF_PENDING' || status === 'HUMAN_ACTIVE'
}

/** Placeholder rendered until the server publishes the first snapshot. */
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
    endRequest: 'NONE',
    lastError: null,
    startedAt: Date.now(),
    version: 0,
  }
}

export function useSocketCall({ onBooked, onHandedOff }: UseCallOptions = {}): CallController {
  const callIdRef = useRef(newCallId())
  const [snapshot, setSnapshot] = useState<CallSnapshot>(() => pendingSnapshot(callIdRef.current))
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [vehicles, setVehicles] = useState<VehicleOption[]>([])
  const [speaking, setSpeaking] = useState(false)
  const [audioMuted, setAudioMutedState] = useState(false)
  const [busy, setBusy] = useState(false)
  const [bargedIn, setBargedIn] = useState(false)
  const [connected, setConnected] = useState(false)
  const [chatClosed, setChatClosed] = useState(false)
  const [sttProvider, setSttProvider] = useState<string | null>(null)
  const [recognition, updateRecognition] = useReducer(
    recognitionDisplayReducer,
    EMPTY_RECOGNITION,
  )
  const [booking, setBooking] = useState<Booking | null>(null)
  const [handoff, setHandoff] = useState<HandoffProgress | null>(null)
  const [waitingAhead, setWaitingAhead] = useState<number | null>(null)
  const [connectionError, setConnectionError] = useState<string | null>(null)
  const [serviceError, setServiceError] = useState<string | null>(null)
  const [refusedCommand, setRefusedCommand] = useState<string | null>(null)
  const [audio, setAudio] = useState<ReturnType<PcmStreamPlayer['describe']>>({
    contextRate: null,
    streamRate: 0,
    resampling: false,
  })

  const socketRef = useRef<CallSocket | null>(null)
  const ttsRef = useRef(createBrowserTts())
  const pcmPlayerRef = useRef(createPcmStreamPlayer())
  const utteranceRef = useRef<TtsHandle | null>(null)
  const ttsModeRef = useRef<'server' | 'client'>('client')
  const cancellationRef = useRef<string | null>(null)
  // Read inside the event handler, which is memoised and would otherwise close
  // over the first value of the state.
  const mutedRef = useRef(false)
  const startedRef = useRef(false)
  const reconnectTimerRef = useRef<number | null>(null)
  const reconnectAttemptsRef = useRef(0)
  const intentionalCloseRef = useRef(false)
  const connectRef = useRef<((token: string) => void) | null>(null)

  // Callbacks are read through a ref so reconnect logic never depends on the
  // identity of a prop the parent re-creates each render.
  const handlersRef = useRef({ onBooked, onHandedOff })
  handlersRef.current = { onBooked, onHandedOff }

  useEffect(() => {
    let cancelled = false
    void api()
      .listVehicles()
      .then((list) => !cancelled && setVehicles(list))
      .catch(() => !cancelled && setVehicles([]))
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const tts = ttsRef.current
    return () => {
      tts.cancelAll()
      pcmPlayerRef.current.dispose()
      // React StrictMode intentionally runs setup -> cleanup -> setup in dev.
      // Clear the ref before closing so the old socket's delayed close event
      // cannot mark the replacement connection as lost.
      const socket = socketRef.current
      socketRef.current = null
      startedRef.current = false
      intentionalCloseRef.current = true
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current)
      socket?.close()
    }
  }, [])

  /** Speaks one agent turn locally. Only used while `ttsMode` is `client`.
   *
   * Deliberately does not pre-empt what is already playing. One reply arrives
   * as several `transcript.append` events — the machine says two things in a
   * row on several paths — and cancelling the previous line here cut ViOla off
   * mid-sentence every time, which is the opposite of what the server's speech
   * queue is for. The player speaks them in order instead.
   */
  const speakLocally = useCallback((text: string) => {
    if (mutedRef.current) return
    const handle = ttsRef.current.speak(text)
    utteranceRef.current = handle
    setSpeaking(true)
    void handle.done.then(() => {
      // The reply is over when the *last* line is, not the first. Checking the
      // handle identity instead would clear the indicator while ViOla is still
      // reading the rest of the answer.
      if (ttsRef.current.pending > 0) return
      utteranceRef.current = null
      setSpeaking(false)
    })
  }, [])

  const handleEvent = useCallback(
    (event: ServerEvent) => {
      switch (event.type) {
        case 'session.accepted':
          reconnectAttemptsRef.current = 0
          if (event.resumed) setTranscript([])
          ttsModeRef.current = event.ttsMode
          setSttProvider(event.sttProvider)
          setConnectionError(null)
          setConnected(true)
          return
        case 'stt.partial':
          // Blaze partials are revisions of one hypothesis, not deltas.
          updateRecognition({ type: 'partial', text: event.text })
          return
        case 'stt.segment.final':
          updateRecognition({ type: 'segment-final', text: event.text })
          return
        case 'stt.final':
          return
        case 'conversation.state':
          if (event.snapshot) setSnapshot(event.snapshot)
          return
        case 'transcript.append':
          setTranscript((current) => [...current, event.entry])
          if (event.entry.role === 'customer') {
            updateRecognition({ type: 'turn-committed' })
          }
          if (event.entry.role === 'agent' && ttsModeRef.current === 'client') {
            speakLocally(event.entry.text)
          }
          return
        case 'command.ack':
          setBusy(false)
          if (!event.applied) setRefusedCommand(event.command)
          return
        case 'tts.start':
          cancellationRef.current = event.cancellationId
          // Still tracked while muted: `tts.cancel` needs the id, so barge-in
          // keeps working with the speaker off.
          if (ttsModeRef.current === 'server' && !mutedRef.current) {
            pcmPlayerRef.current.begin(event.cancellationId, event.sampleRate)
            setAudio(pcmPlayerRef.current.describe())
            setSpeaking(true)
          }
          return
        case 'tts.end':
          if (cancellationRef.current === event.cancellationId) cancellationRef.current = null
          if (ttsModeRef.current === 'server') {
            // A cut turn and a finished one end the same way on the wire and
            // must not end the same way here. `end()` keeps the tail, which is
            // right when the server ran out of sentence and wrong when the
            // customer interrupted — the browser buffers seconds ahead of the
            // playhead, and that is exactly how long ViOla would keep talking
            // over them.
            if (event.cancelled) pcmPlayerRef.current.cancel(event.cancellationId)
            else pcmPlayerRef.current.end(event.cancellationId)
            setSpeaking(false)
          }
          return
        case 'booking.created':
          setBooking(event.booking)
          handlersRef.current.onBooked?.(event.booking)
          return
        case 'handoff.created':
          handlersRef.current.onHandedOff?.(event.queueEntryId)
          return
        case 'handoff.position':
          setWaitingAhead(event.ahead)
          return
        case 'handoff.updated':
          // Bất kỳ trạng thái nào khác WAITING đều đã trả lời câu hỏi rõ hơn
          // con số. Xoá tại đây chứ không đợi máy chủ gửi thêm: máy chủ cố ý
          // im lặng khi hàng rời khỏi WAITING, nên nếu không xoá thì «còn 0
          // người chờ» sẽ đứng cạnh «tổng đài viên đã tiếp nhận».
          if (event.status !== 'WAITING') setWaitingAhead(null)
          setHandoff({
            queueEntryId: event.queueEntryId,
            status: event.status,
            acceptedBy: event.acceptedBy,
            acceptedAt: event.acceptedAt,
          })
          // Terminal, once reached: an operator does not un-resolve a call, so
          // there is no path back to `chatConnected` for this session.
          if (event.status === 'RESOLVED' || event.status === 'ABANDONED') {
            setChatClosed(true)
          }
          return
        case 'error':
          setBusy(false)
          // Both are shown. A recoverable error leaves the call alive, so it
          // must not take over the screen the way a dropped socket does — but
          // silence is what made an outage look like a frozen app.
          if (event.recoverable) setServiceError(event.message)
          else setConnectionError(event.message)
          return
        default:
          // Final turns are rendered from transcript.append; partial text is
          // held separately and never becomes conversation state.
          return
      }
    },
    [speakLocally],
  )

  const start = useCallback(async () => {
    if (startedRef.current) return
    startedRef.current = true

    // Must happen synchronously in the start-call click. Waiting for the first
    // TTS frame can put AudioContext.resume() outside the browser's user
    // activation window and lose the greeting at the start of the call.
    pcmPlayerRef.current.prepare()

    const token = getSessionToken()
    if (!token) {
      setConnectionError('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.')
      return
    }

    intentionalCloseRef.current = false
    const connect = (sessionToken: string) => {
      const socket = openCallSocket(sessionToken, {
        onEvent: handleEvent,
        onAudio: (frame) => pcmPlayerRef.current.enqueue(frame),
        onClose: (code) => {
          if (socketRef.current !== socket) return
          socketRef.current = null
          setConnected(false)
          setSpeaking(false)
          pcmPlayerRef.current.stop()
          ttsRef.current.cancelAll()
          if (code === 4401) {
            setConnectionError('Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.')
            return
          }
          if (intentionalCloseRef.current || code === 1000) return
          const attempt = reconnectAttemptsRef.current++
          if (attempt >= config.reconnectMaxAttempts) {
            setConnectionError('Không thể kết nối lại máy chủ ViOla. Anh chị vẫn có thể thử lại trang.')
            return
          }
          setConnectionError('Đang kết nối lại máy chủ ViOla…')
          const delay =
            Math.min(config.reconnectMaxMs, config.reconnectBaseMs * 2 ** attempt) +
            Math.floor(Math.random() * 250)
          reconnectTimerRef.current = window.setTimeout(
            () => connectRef.current?.(sessionToken),
            delay,
          )
        },
      })
      socketRef.current = socket
      socket.send({ type: 'session.start', callId: callIdRef.current })
    }
    connectRef.current = connect
    setConnectionError(null)
    connect(token)
  }, [handleEvent])

  /** US-04: cancel local playback before the new utterance is processed. */
  const bargeIn = useCallback(() => {
    const active = utteranceRef.current
    const serverTurn = cancellationRef.current
    // The speaker, not the socket. With `TTS_STREAM_AUDIO` the frames arrive
    // far faster than they play, so `tts.end` clears `cancellationRef` seconds
    // before the sentence is over — and this used to return here for all of
    // them, which is most of every reply. The customer spoke, ViOla carried on,
    // and nothing on either side was broken enough to look at.
    const stillAudible = pcmPlayerRef.current.isPlaying()
    if (!active && !serverTurn && !stillAudible) return


    active?.cancel()
    pcmPlayerRef.current.stop()
    utteranceRef.current = null
    setSpeaking(false)
    setBargedIn(true)
    window.setTimeout(() => setBargedIn(false), 2200)
    if (serverTurn) socketRef.current?.send({ type: 'tts.cancel', cancellationId: serverTurn })
  }, [])

  const command = useCallback(
    async (payload: Parameters<CallSocket['send']>[0]) => {
      if (!socketRef.current) return
      setBusy(true)
      setRefusedCommand(null)
      // Stale after the customer has moved on. If the service is still down
      // the server sends the frame again on the next attempt.
      setServiceError(null)
      socketRef.current.send(payload)
    },
    [],
  )

  const escalate = useCallback(
    (reason: HandoffReason) => {
      bargeIn()
      return command({ type: 'handoff.request', reason })
    },
    [bargeIn, command],
  )

  const chatConnected = snapshot.status === 'HUMAN_ACTIVE' && !chatClosed

  const sendChatMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim()
      // Silent no-op rather than a refused command: the composer's own
      // `chatConnected` guard is what decides whether this is reachable at
      // all, so a call here with nothing connected is a caller bug, not
      // something the customer needs told about.
      if (!trimmed || !chatConnected) return
      await command({ type: 'chat.send', id: crypto.randomUUID(), text: trimmed })
    },
    [chatConnected, command],
  )

  const submitUtterance = useCallback(
    async (text: string) => {
      const trimmed = text.trim()
      if (!trimmed) return
      if (MANUAL_TRANSFER_COMMANDS.has(trimmed.toLowerCase())) {
        if (isHandedOff(snapshot.status)) return
        await escalate('CUSTOMER_REQUESTED')
        return
      }
      bargeIn()
      await command({ type: 'text.input', text: trimmed })
    },
    [bargeIn, command, escalate, snapshot.status],
  )

  const sendAudio = useCallback((chunk: ArrayBuffer) => {
    socketRef.current?.sendAudio(chunk)
  }, [])

  const chooseCandidate = useCallback(
    (slot: SlotKind, candidateId: string) => command({ type: 'slot.choose', slot, candidateId }),
    [command],
  )
  const confirmSlot = useCallback(
    (slot: SlotKind) => command({ type: 'slot.confirm', slot }),
    [command],
  )
  const correctSlot = useCallback(
    (slot: SlotKind) => command({ type: 'slot.reject', slot }),
    [command],
  )
  const chooseVehicle = useCallback(
    (vehicleId: string) => command({ type: 'vehicle.choose', vehicleId }),
    [command],
  )
  const chooseSchedule = useCallback(
    (kind: ScheduleKind, text?: string) => command({ type: 'schedule.choose', kind, text }),
    [command],
  )
  const confirmBooking = useCallback(() => command({ type: 'booking.confirm' }), [command])

  const endCall = useCallback(
    async (outcome: 'AI_COMPLETED' | 'HITL_COMPLETED' | 'FAILED' = 'FAILED') => {
      intentionalCloseRef.current = true
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current)
      ttsRef.current.cancelAll()
      pcmPlayerRef.current.stop()
      socketRef.current?.close()
      socketRef.current = null
      await api()
        .appendCallLog({
          callId: snapshot.callId,
          customerPhoneMasked: snapshot.customerPhoneMasked,
          outcome,
          handoffReason: snapshot.handoffReason,
          durationSeconds: Math.round((Date.now() - snapshot.startedAt) / 1000),
          startedAt: snapshot.startedAt,
          transcript,
          redacted: true,
          recordingAvailable: false,
        })
        .catch(() => {
          /* logging must never block the customer from hanging up */
        })
    },
    [snapshot, transcript],
  )

  /**
   * Mute or unmute the agent's voice.
   *
   * Muting stops what is playing now and drops what arrives next; it does not
   * pause the conversation. The transcript keeps filling, so a customer who
   * muted in a quiet carriage can still read what ViOla said.
   */
  const setAudioMuted = useCallback((muted: boolean) => {
    mutedRef.current = muted
    setAudioMutedState(muted)
    if (!muted) return
    ttsRef.current.cancelAll()
    pcmPlayerRef.current.stop()
    utteranceRef.current = null
    setSpeaking(false)
  }, [])

  const dismissRefusal = useCallback(() => setRefusedCommand(null), [])
  const dismissServiceError = useCallback(() => setServiceError(null), [])

  const readiness = useMemo(() => evaluateBookingReadiness(snapshot), [snapshot])
  const liveTranscript = displayedRecognition(recognition)

  return {
    snapshot,
    transcript,
    vehicles,
    speaking,
    audioMuted,
    busy,
    bargedIn,
    connected,
    sttProvider,
    liveTranscript,
    partialsApplied: recognition.partials,
    booking,
    handoff,
    waitingAhead,
    readiness,
    connectionError,
    serviceError,
    dismissServiceError,
    audio,
    refusedCommand,
    dismissRefusal,
    start,
    submitUtterance,
    sendAudio,
    chooseCandidate,
    confirmSlot,
    correctSlot,
    chooseVehicle,
    chooseSchedule,
    confirmBooking,
    escalate,
    chatConnected,
    chatClosed,
    sendChatMessage,
    bargeIn,
    setAudioMuted,
    endCall,
  }
}
