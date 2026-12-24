/**
 * Client-side mirror of the conversation/domain contract described in
 * `docs/specs/02-architecture.md`. The server owns the authoritative state; these
 * types describe the read model the UI renders and the commands it may send.
 */

export type UserRole = 'customer' | 'driver' | 'operator' | 'admin'

export interface AuthUser {
  id: string
  role: UserRole
  displayName: string
  /** Customer phone. PII — render through `maskPhone`, never log raw. */
  phone?: string
  employeeId?: string
  /**
   * Bearer token from the gateway. Present in `http` mode only, and kept in
   * memory for the life of the tab — `AuthProvider` strips it before anything
   * is written to `localStorage`.
   */
  token?: string
  /** Current server-bound conversation, set by `/auth/login` and `/auth/me`. */
  sessionId?: string
}

export type Intent = 'BOOK_RIDE' | 'FARE_ESTIMATE' | 'TRIP_STATUS' | 'UNKNOWN'

/** Mirrors the core states in docs/architecture.md. */
export type CallStatus =
  | 'IDLE'
  | 'CONNECTING'
  | 'GREETING'
  | 'COLLECTING_INTENT'
  | 'COLLECTING_PICKUP'
  | 'CONFIRMING_PICKUP'
  | 'COLLECTING_DESTINATION'
  | 'CONFIRMING_DESTINATION'
  | 'COLLECTING_SCHEDULE'
  | 'READY_TO_BOOK'
  | 'EXECUTING_TOOL'
  | 'COMPLETED'
  | 'HANDOFF_PENDING'
  | 'HUMAN_ACTIVE'
  | 'FAILED'

export type SlotKind = 'pickup' | 'destination'

/** Where a spoken request to hang up has got to. Mirrors `EndRequest`. */
export type EndRequest = 'NONE' | 'PENDING' | 'CONFIRMED'

export type ScheduleKind = 'NOW' | 'LATER'

/**
 * When the customer wants to be picked up.
 *
 * `atEpochMs` is resolved by the server from the customer's words and the
 * server clock — the client never computes it, for the same reason it never
 * computes a normalized address.
 *
 * `display` is already Vietnamese and already says which day, so the UI shows
 * it verbatim instead of formatting the timestamp itself and disagreeing with
 * what the agent said out loud.
 */
export interface RideSchedule {
  kind: ScheduleKind
  /** Set for `LATER`, null for `NOW`. */
  atEpochMs: number | null
  display: string
}

export interface AddressCandidate {
  id: string
  /** Normalized display address returned by the geocoder. */
  displayAddress: string
  ward?: string
  district?: string
  city: string
  lat: number
  lng: number
  /**
   * Geocoder relevance, 0..1, or null when the provider reports none —
   * GoGoDuk does not (ADR 0003). Display only; `formatPercent` renders `—`.
   */
  confidence: number | null
  provider?: string
  providerPlaceId?: string
  formattedAddress?: string
  types?: string[]
}

export interface DrivingRoute {
  status: 'OK' | 'ESTIMATED'
  distanceMeters: number
  durationSeconds: number
  points: Array<{ lat: number; lng: number }>
}

export interface AddressSlot {
  /** What the customer said/typed, before normalization. */
  raw: string | null
  candidates: AddressCandidate[]
  selected: AddressCandidate | null
  /** True only after the customer explicitly accepted the read-back. */
  confirmed: boolean
}

export const EMPTY_SLOT: AddressSlot = {
  raw: null,
  candidates: [],
  selected: null,
  confirmed: false,
}

export type TranscriptRole = 'agent' | 'customer' | 'operator' | 'system'

export interface TranscriptEntry {
  id: string
  role: TranscriptRole
  text: string
  /** Epoch milliseconds. */
  at: number
  /** False while the entry is still a partial STT hypothesis. */
  final: boolean
  /** STT confidence for customer turns, 0..1. */
  confidence?: number
}

export interface VehicleOption {
  id: string
  label: string
  seats: number
  baseFare: number
  perKm: number
}

export interface FareQuote {
  vehicleId: string
  vehicleLabel: string
  currency: 'VND'
  amount: number
  distanceKm: number
  etaMinutes: number
}

/**
 * The call read model, published by the gateway.
 *
 * Since CP2 the client never constructs or mutates this — it renders whatever
 * arrives on `conversation.state`. The raw phone is not part of it: the server
 * masks at the auth boundary and nothing downstream needs the digits.
 */
export interface CallSnapshot {
  callId: string
  customerPhoneMasked: string
  status: CallStatus
  intent: Intent
  intentConfidence: number
  /** Confidence of the most recent final customer utterance, 0..1. */
  lastSttConfidence: number | null
  pickup: AddressSlot
  destination: AddressSlot
  vehicleId: string | null
  /** Null until the customer has been asked when they want the car. */
  schedule: RideSchedule | null
  fare: FareQuote | null
  tripReference: string | null
  recognitionFailures: number
  clarificationAttempts: number
  /** Turns whose intent could not be classified. */
  intentAttempts: number
  /** Turns at the scheduling question that carried no readable time. */
  scheduleAttempts: number
  handoffReason: HandoffReason | null
  /**
   * ViOla has *suggested* an operator and is waiting for the answer — the
   * «Chuyển / Thử lại» pair. Nothing is queued yet; that only happens on yes.
   * Absent or `null` the rest of the time.
   */
  handoffOffer?: HandoffReason | null
  /**
   * A spoken «kết thúc cuộc gọi» / «hủy chuyến», waiting for the yes-or-no the
   * button flow has always asked for.
   *
   * `CONFIRMED` is an instruction to this client, not a state the server can
   * reach alone: hanging up closes the socket and writes the call log, and
   * both happen here (`use-call.ts`). The server says goodbye and sets this.
   */
  endRequest: EndRequest
  lastError: string | null
  startedAt: number
  /** Optimistic-concurrency token; bumped on every accepted transition. */
  version: number
}

export type HandoffReason =
  | 'LOW_STT_CONFIDENCE'
  | 'LOW_INTENT_CONFIDENCE'
  | 'REPEATED_RECOGNITION_FAILURE'
  | 'ADDRESS_DISAMBIGUATION_EXHAUSTED'
  | 'TOOL_FAILURE'
  | 'UNSUPPORTED_REQUEST'
  | 'CUSTOMER_REQUESTED'
  | 'SUSPECTED_INJECTION'
  | 'TURN_LIMIT_EXCEEDED'

/** Versioned handoff contract — see docs/architecture.md, "HITL contract". */
export interface HandoffPayload {
  schemaVersion: 1
  callId: string
  /** Already masked at the boundary. */
  customerPhoneMasked: string
  /**
   * The authenticated customer this call belongs to.
   *
   * An operator taking the call cannot work it out from the masked phone —
   * that value is not unique and the raw digits are gone — so the identity
   * travels with the handoff. The server reads it off the ticket when the
   * takeover screen books, so no client needs to send it back.
   */
  customerId?: string
  reason: HandoffReason
  intent: Intent
  intentConfidence: number
  lastSttConfidence: number | null
  pickup: AddressSlot
  destination: AddressSlot
  /**
   * The pickup time the customer already named, if they named one.
   *
   * Read-only here: the takeover screen shows it and the gateway applies it
   * when the operator books. A console that could type a timestamp could book
   * a ride for a moment nobody said — `atEpochMs` is resolved by the server
   * from the customer's words, never asserted by a client.
   */
  schedule?: RideSchedule | null
  /** Short Vietnamese summary for the operator. */
  summary: string
  /** Redacted transcript up to the handoff cursor. */
  transcript: TranscriptEntry[]
  transcriptCursor: number
  createdAt: number
}

export type QueueStatus = 'WAITING' | 'ACCEPTED' | 'RESOLVED' | 'ABANDONED'

/**
 * What the customer's waiting screen is told about their own handoff.
 *
 * Not a `QueueEntry`. That is an internal record — it carries the operator's
 * employee id and the whole redacted transcript, neither of which belongs on a
 * customer's device.
 */
export interface HandoffProgress {
  queueEntryId: string
  status: QueueStatus
  /** Operator display name, never the employee id. */
  acceptedBy?: string | null
  acceptedAt?: number | null
  outcome?: HandoffOutcome | null
}

/**
 * What the operator closed the call with.
 *
 * `HandoffPayload` is what the *agent* knew when it gave up, so it is the wrong
 * place to read the operator's work from: those addresses may be the ambiguous
 * ones the operator then corrected, and they name no car and no price. Absent
 * on a call that closed without a ride.
 */
export interface HandoffOutcome {
  bookingId: string
  vehicleId?: string | null
  vehicleLabel: string
  fareAmount: number
  pickupAddress: string
  destinationAddress: string
  /** Display name of the operator who closed it. */
  bookedByOperator?: string | null
}

/**
 * Why the operator closed the handoff.
 *
 * Deliberately not `HandoffReason`: that one says why the *agent* gave up. A
 * call escalated for a tool failure can still end with the caller hanging up,
 * and one field could never say both. Absent on a ticket closed by booking a
 * ride — the trip is the outcome.
 */
export type ResolutionReason = 'CUSTOMER_LEFT' | 'NO_RIDE_NEEDED' | 'OTHER'

export interface QueueEntry {
  id: string
  callId: string
  status: QueueStatus
  payload: HandoffPayload
  enqueuedAt: number
  acceptedAt: number | null
  acceptedBy: string | null
  acceptedByOperatorId?: string | null
  resolvedAt: number | null
  /** Why the operator closed it — null while open, and after a booking. */
  resolutionReason?: ResolutionReason | null
  /** What the operator typed for `OTHER`. Staff text, never customer speech. */
  resolutionNote?: string | null
  /** Set once the takeover screen books. See `HandoffOutcome`. */
  outcome?: HandoffOutcome | null
  /**
   * When the customer hung up, if they did so before the ticket was closed.
   *
   * Not a status: the entry is still the operator's to finish, and a call that
   * reached «xác nhận đặt xe» before the line dropped may still be worth
   * booking. Set only by an explicit end, never by a dropped socket — the
   * client reconnects after a blip.
   */
  customerLeftAt?: number | null
}

export type BookingStatus = 'CONFIRMED' | 'CANCELLED' | 'COMPLETED'

export interface Booking {
  id: string
  callId: string
  /** Masked at creation; the raw value never reaches the client store. */
  customerPhoneMasked: string
  customerId?: string
  driverId?: string
  pickup: AddressCandidate
  destination: AddressCandidate
  vehicleLabel: string
  fare: FareQuote
  /** When the car was booked for. Immediate rides carry `NOW`. */
  schedule: RideSchedule
  status: BookingStatus
  bookedBy: 'ai' | 'operator'
  createdAt: number
}

export type CallOutcome = 'AI_COMPLETED' | 'HITL_COMPLETED' | 'FAILED'

export interface CallLogRecord {
  callId: string
  customerPhoneMasked: string
  outcome: CallOutcome
  handoffReason: HandoffReason | null
  durationSeconds: number
  startedAt: number
  /** Transcript stored redacted; raw audio is never held by the web client. */
  transcript: TranscriptEntry[]
  redacted: boolean
  /** Present only when the deployment has recording consent configured. */
  recordingAvailable: boolean
  resolutionReason?: ResolutionReason | null
  resolutionNote?: string | null
  /**
   * Who closed the call — the operator's display name, or null when the agent
   * finished it alone. The console renders null as «ViOla» and a name as the
   * seat tag; see `operatorTagOf`.
   */
  handledBy?: string | null
}

/**
 * Whole slots, not bare candidates: the server re-checks `confirmed` itself.
 * Sending only the chosen candidate would let a caller assert "the customer
 * agreed to this" by withholding the evidence.
 */
export interface CreateBookingInput {
  callId: string
  customerPhoneMasked: string
  pickup: AddressSlot
  destination: AddressSlot
  vehicleId: string
  bookedBy: 'ai' | 'operator'
}

export type DriverAvailability = 'OFFLINE' | 'AVAILABLE' | 'ON_TRIP'
export type OperatorShiftStatus = 'OFFLINE' | 'AVAILABLE' | 'BUSY'

/**
 * `GET /hitl/operators`. One row per operator with a console open.
 *
 * The admin roster used to badge people from `ManagedUser.shiftStatus` — a
 * column an admin edits by hand, which nothing writes on sign-in and nothing
 * clears when somebody goes home. It drifted until the screen read
 * «0 rảnh · 15 bận» for an office with nobody in it. An operator absent from
 * this list is off shift, whatever their profile says.
 */
export interface OperatorPresence {
  operatorId: string
  /** Staff id when the session carried one; the roster matches on this. */
  employeeId: string | null
  status: OperatorShiftStatus
  /** `BUSY` covers a ticket in hand; this separates «tạm nghỉ» from it. */
  onBreak: boolean
}

/**
 * `GET /auth/demo-accounts`. What to type to get in, on a test deployment.
 *
 * Comes from the gateway, never from this bundle. The operator password used
 * to be the literal `viola-demo` in the sign-in panel, which was simply wrong
 * on any deployment that changed `DEMO_OPERATOR_PASSWORD` — and a hint that is
 * wrong is worse than no hint.
 *
 * The admin pair is a real credential rather than a published demo value, so
 * it is `null` unless a deployer set both halves on purpose, and `null` for
 * everything under `APP_ENV=production`.
 */
export interface DemoAccounts {
  otp: string | null
  operatorPassword: string | null
  adminId: string | null
  adminPassword: string | null
}

/**
 * `GET /admin/latency`. One entry per span the gateway has actually measured.
 *
 * A span with no observation is **absent from the map**, never zero: with
 * client-side TTS there are no audio frames, so `turn.speech_to_audio` has
 * nothing to measure, and `0 ms` would read as «instant» rather than «not
 * applicable». Render a missing key as «—».
 *
 * `count` travels with the percentiles and is not optional — a «p95» over four
 * turns is an order statistic of four numbers.
 */
export interface SpanLatency {
  count: number
  p50Ms: number
  p95Ms: number
  maxMs: number
  /** Samples past the cap; non-zero means these describe the first `count`. */
  dropped: number
}

/** `GET /hitl/shift`. Mirrors `ShiftSummary` in `routes/rest.py`. */
export interface ShiftSummary {
  /** Distinct operators with a console open. One person with two tabs is one. */
  onDuty: number
  /** On duty and currently holding an accepted ticket. */
  busy: number
  /** On duty, not paused, no ticket in hand — the ones who can pick up now. */
  available: number
  /** On duty but paused. At the desk, answering nothing. */
  onBreak: number
  /**
   * Whether the operator asking is paused, so their own header renders the
   * right button after a reload.
   */
  viewerOnBreak: boolean
}

/**
 * The administration view of a person, mirroring the server's managed-user record.
 *
 * Deliberately narrow. Password hashes never leave persistence, and there is
 * no performance, rating or trip-count field here because there is none in the
 * model — the admin console renders exactly this and marks the rest.
 */
export interface ManagedUser {
  id: string
  role: UserRole
  displayName: string
  /** PII — already masked by the gateway; render as given, never re-derive. */
  phone?: string | null
  isActive: boolean
  preferredName?: string | null
  driverCode?: string | null
  licenseNumber?: string | null
  vehiclePlate?: string | null
  availability?: DriverAvailability | null
  employeeId?: string | null
  shiftStatus?: OperatorShiftStatus | null
}
