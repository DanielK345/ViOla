import type {
  AddressCandidate,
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
  ResolutionReason,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'

/** Typed error surface so the UI can show a recoverable message per failure. */
export class ApiError extends Error {
  constructor(
    readonly code:
      | 'INVALID_INPUT'
      | 'UNAUTHORIZED'
      | 'NOT_FOUND'
      | 'CONFLICT'
      | 'PROVIDER_TIMEOUT'
      | 'UNAVAILABLE',
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface CallLogFilter {
  fromDate?: string
  toDate?: string
  /** Matches against the masked phone; the raw number never leaves the server. */
  phoneQuery?: string
  outcome?: CallLogRecord['outcome'] | 'ALL'
}

export interface TwoFactorLoginChallenge {
  twoFactorRequired: true
  pendingToken: string
}

export type LoginResult = AuthUser | TwoFactorLoginChallenge

/**
 * The only boundary the UI is allowed to reach through. Two implementations
 * exist: an offline fake and an HTTP/SSE client for the
 * FastAPI gateway. Business authorization lives on the server side of this
 * interface, never in the components.
 */
export interface ApiClient {
  // ── Auth ────────────────────────────────────────────────────────────────
  requestOtp(phone: string): Promise<{ expiresInSeconds: number }>
  verifyOtp(phone: string, otp: string): Promise<AuthUser>
  loginOperator(employeeId: string, password: string): Promise<LoginResult>
  loginCustomer(phone: string, password: string): Promise<LoginResult>
  verifyTwoFactorLogin(pendingToken: string, code: string): Promise<AuthUser>
  /**
   * `GET /api/v1/auth/me` — who the held bearer token belongs to.
   *
   * Called once after a reload so the app can stay signed in without trusting
   * the role it wrote to browser storage. Rejects with `UNAUTHORIZED` when the
   * server has forgotten the token, which is the signal to sign out.
   */
  currentSession(): Promise<AuthUser>
  /**
   * `GET /health` — which environment the gateway is running as.
   *
   * Used only to decide whether the demo sign-in hint may be shown. The values
   * in that hint are the published demo constants from the gateway config,
   * and a gateway running as `production` does not get them on screen even if
   * it still accepts them.
   */
  serverEnv(): Promise<string>

  createConversationSession(channel?: 'WEB_TEXT' | 'WEB_VOICE'): Promise<{ sessionId: string }>
  createLiveKitToken(callId: string): Promise<{ serverUrl: string; participantToken: string }>
  createOperatorLiveKitToken(handoffId: string): Promise<{
    serverUrl: string
    participantToken: string
    handoffId: string
    roomName: string
  }>
  startConversation(sessionId: string): Promise<ConversationTurn>
  sendConversationMessage(sessionId: string, message: string): Promise<ConversationTurn>
  sendConversationCommand(sessionId: string, command: ConversationCommand): Promise<ConversationTurn>
  endConversationSession(sessionId: string, reason: string): Promise<void>

  // ── Geocoding and pricing ───────────────────────────────────────────────
  /** Returns 0..n candidates. Never auto-selects on the client's behalf. */
  searchAddress(query: string): Promise<AddressCandidate[]>
  getDrivingRoute(pickup: AddressCandidate, destination: AddressCandidate): Promise<DrivingRoute>
  listVehicles(): Promise<VehicleOption[]>
  quoteFare(
    pickup: AddressCandidate,
    destination: AddressCandidate,
    vehicleId: string,
  ): Promise<FareQuote>

  // ── Booking ─────────────────────────────────────────────────────────────
  /** Idempotent: the same key must never create a second ride. */
  createBooking(input: CreateBookingInput, idempotencyKey: string): Promise<Booking>
  listBookings(customerPhoneMasked: string): Promise<Booking[]>

  // ── HITL ────────────────────────────────────────────────────────────────
  requestHandoff(payload: HandoffPayload): Promise<QueueEntry>
  listQueue(): Promise<QueueEntry[]>
  getQueueEntry(id: string): Promise<QueueEntry>
  listHandoffMessages(id: string): Promise<TranscriptEntry[]>
  sendHandoffMessage(id: string, text: string): Promise<TranscriptEntry>
  quoteHandoffFare(
    id: string,
    pickup: AddressCandidate,
    destination: AddressCandidate,
    vehicleId: string,
  ): Promise<{ quoteId: string; fare: FareQuote }>
  createHandoffBooking(
    id: string,
    input: CreateBookingInput,
    idempotencyKey: string,
  ): Promise<Booking>
  acceptQueueEntry(id: string, operatorName: string): Promise<QueueEntry>
  resolveQueueEntry(
    id: string,
    resolution: 'RESOLVED' | 'ABANDONED',
    close?: { reason: ResolutionReason; note?: string },
  ): Promise<QueueEntry>
  /** Hand an accepted call back to the queue — the one exit that is not an ending. */
  releaseQueueEntry(id: string): Promise<QueueEntry>
  /**
   * Who is on the queue right now, counted from open operator consoles.
   *
   * Not `ManagedUser.shiftStatus`: an admin sets that column on a profile and
   * nothing clears it when somebody goes home, so it says who was rostered
   * rather than who is reachable.
   */
  /** Who is signed in right now, one row per person. */
  listOperatorPresence(): Promise<OperatorPresence[]>
  getShiftSummary(): Promise<ShiftSummary>
  /**
   * «Tạm nghỉ» (true) / «Sẵn sàng» (false) on the console header.
   *
   * Session state, not a stored profile column: a break lasts as long as the
   * console is open. Returns the whole summary because pausing changes the
   * counters beside the button.
   */
  setShiftBreak(onBreak: boolean): Promise<ShiftSummary>

  // ── Diagnostics ─────────────────────────────────────────────────────────
  /**
   * `GET /health`. Unauthenticated and deliberately thin — it answers
   * "is the gateway reachable and which environment is it", nothing more.
   */
  getHealth(): Promise<{ status: string; env: string }>
  /**
   * Sign-in details for a test deployment. All `null` in production, and the
   * admin pair is `null` unless a deployer configured both halves.
   */
  getDemoAccounts(): Promise<DemoAccounts>

  // ── Administration ──────────────────────────────────────────────────────
  /** Admin only; the gateway rejects the call for every other role. */
  listManagedUsers(): Promise<ManagedUser[]>
  /**
   * Latency per span, measured. Spans with no observation are absent, so the
   * technical console can tell «not measured» from «measured as zero».
   */
  getLatencySpans(): Promise<Record<string, SpanLatency>>

  // ── Logs ────────────────────────────────────────────────────────────────
  listCallLogs(filter: CallLogFilter): Promise<CallLogRecord[]>
  appendCallLog(record: CallLogRecord): Promise<void>

  /** Live updates (queue/bookings). Returns an unsubscribe function. */
  subscribe(listener: () => void): () => void
}

export type ConversationCommand =
  | { type: 'slot.choose'; slot: 'pickup' | 'destination'; candidate_id: string }
  | { type: 'slot.confirm' | 'slot.reject'; slot: 'pickup' | 'destination' }
  | { type: 'vehicle.choose'; vehicle_id: string }
  | { type: 'schedule.choose'; kind: 'NOW' | 'LATER'; text?: string }
  | { type: 'booking.confirm' }
  | { type: 'handoff.request'; reason: string }

export interface ConversationTurn {
  message_id: string
  action: string
  message: string
  state: Record<string, unknown>
  booking: Record<string, unknown> | null
  snapshot: Record<string, unknown> | null
  transcript_entries: Array<Record<string, unknown>>
  booking_detail: Record<string, unknown> | null
  applied?: boolean
  command?: string
}
