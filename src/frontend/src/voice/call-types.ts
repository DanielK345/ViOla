import type { evaluateBookingReadiness } from '@/lib/booking-guard'
import type {
  Booking,
  CallSnapshot,
  HandoffProgress,
  HandoffReason,
  ScheduleKind,
  SlotKind,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'

/** Contract of a call screen driver (LiveKit transport or the offline prototype). */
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
   * customer presses it and AloSM keeps talking.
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
   * the app having frozen. AloSM says most of these out loud too; this is the
   * copy for the one case where it cannot, which is TTS itself failing.
   */
  serviceError: string | null
  dismissServiceError: () => void
  /** What the audio device actually gave us, for diagnosing playback complaints. */
  audio: { contextRate: number | null; streamRate: number; resampling: boolean }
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
  /** `pickupAtMs` (epoch ms) sends a typed command; without it a LATER ride is described in words. */
  chooseSchedule: (kind: ScheduleKind, text?: string, pickupAtMs?: number) => Promise<void>
  confirmBooking: () => Promise<void>
  escalate: (reason: HandoffReason) => Promise<void>
  /** «Chuyển»: yes to AloSM's suggestion of an operator (`snapshot.handoffOffer`). */
  acceptHandoffOffer: () => Promise<void>
  /** «Thử lại»: no to the suggestion; AloSM carries on from where it was. */
  declineHandoffOffer: () => Promise<void>
  /**
   * «Quay lại trợ lý»: leave the operator queue while nobody has taken the
   * call. Refused by the worker once an operator has accepted it.
   */
  returnToAssistant: () => Promise<void>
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
