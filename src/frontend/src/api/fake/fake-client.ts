import { maskPhone } from '@/lib/pii'
import type {
  AddressCandidate,
  AuthUser,
  Booking,
  CreateBookingInput,
  FareQuote,
  HandoffPayload,
  OperatorPresence,
  QueueEntry,
  ShiftSummary,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'
import { ApiError, type ApiClient, type CallLogFilter } from '../contracts'
import { lookupAddress } from './geocoder-data'
import { getState, mutate, subscribe } from './store'

/** Offline stand-in for the FastAPI gateway. No network, no credentials. */

const VEHICLES: VehicleOption[] = [
  { id: 'sedan4', label: 'Xe 4 chỗ', seats: 4, baseFare: 15000, perKm: 11500 },
  { id: 'suv7', label: 'Xe 7 chỗ', seats: 7, baseFare: 20000, perKm: 14500 },
  { id: 'eco4', label: 'Xe tiết kiệm 4 chỗ', seats: 4, baseFare: 12000, perKm: 9500 },
]

/** Fixed OTP for the offline mode; documented in the README, never a secret. */
const FAKE_OTP = '123456'
const FAKE_OPERATOR_PASSWORD = 'viola-demo'

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function id(prefix: string): string {
  const random = Math.random().toString(36).slice(2, 8).toUpperCase()
  return `${prefix}-${random}`
}

/** Haversine distance in km — enough for a plausible offline fare. */
function distanceKm(a: AddressCandidate, b: AddressCandidate): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180
  const R = 6371
  const dLat = toRad(b.lat - a.lat)
  const dLng = toRad(b.lng - a.lng)
  const lat1 = toRad(a.lat)
  const lat2 = toRad(b.lat)
  const h =
    Math.sin(dLat / 2) ** 2 + Math.sin(dLng / 2) ** 2 * Math.cos(lat1) * Math.cos(lat2)
  return 2 * R * Math.asin(Math.sqrt(h))
}

/**
 * Offline mode has no sockets, so there is no console for the gateway to
 * count. One operator — whoever is driving the demo — plus the tickets they
 * are actually holding, so the header still moves when they take a call.
 */
let offlineOnBreak = false

function shiftSummary(): ShiftSummary {
  const busy = Math.min(
    1,
    getState().queue.filter((entry) => entry.status === 'ACCEPTED').length,
  )
  return {
    onDuty: 1,
    busy,
    available: offlineOnBreak || busy > 0 ? 0 : 1,
    onBreak: offlineOnBreak ? 1 : 0,
    viewerOnBreak: offlineOnBreak,
  }
}

export function createFakeApiClient(): ApiClient {
  return {
    async requestOtp(phone) {
      await delay(400)
      if (!/^0\d{8,10}$/.test(phone.replace(/\D/g, ''))) {
        throw new ApiError('INVALID_INPUT', 'Số điện thoại không hợp lệ.')
      }
      return { expiresInSeconds: 120 }
    },

    async verifyOtp(phone, otp) {
      await delay(400)
      if (otp.trim() !== FAKE_OTP) {
        throw new ApiError('UNAUTHORIZED', 'Mã OTP không đúng.')
      }
      const digits = phone.replace(/\D/g, '')
      return {
        id: `cust-${digits.slice(-4)}`,
        role: 'customer',
        displayName: maskPhone(digits),
        phone: digits,
      } satisfies AuthUser
    },

    /**
     * Offline sign-in for staff.
     *
     * An employee id starting `ad` issues an `admin` session, anything else an
     * `operator` one. That is a decision only a server may make, and offline
     * this fake *is* the server — the React side still never picks its own
     * role. Without it the three admin screens are unreachable in `fake` mode,
     * which is how they went unseen in the first pass of v1.
     */
    async loginOperator(employeeId, password) {
      await delay(400)
      const trimmed = employeeId.trim()
      if (!trimmed) {
        throw new ApiError('INVALID_INPUT', 'Vui lòng nhập mã nhân viên hoặc email.')
      }
      if (password !== FAKE_OPERATOR_PASSWORD) {
        throw new ApiError('UNAUTHORIZED', 'Sai mã nhân viên hoặc mật khẩu.')
      }
      const isAdmin = /^ad/i.test(trimmed)
      return {
        id: `${isAdmin ? 'adm' : 'op'}-${trimmed.toLowerCase()}`,
        role: isAdmin ? 'admin' : 'operator',
        displayName: trimmed,
        employeeId: trimmed,
      } satisfies AuthUser
    },

    async loginCustomer(phone, password) {
      await delay(300)
      if (password !== FAKE_OPERATOR_PASSWORD) {
        throw new ApiError('UNAUTHORIZED', 'Sai số điện thoại hoặc mật khẩu.')
      }
      const digits = phone.replace(/\D/g, '')
      if (!/^0\d{8,10}$/.test(digits)) {
        throw new ApiError('INVALID_INPUT', 'Số điện thoại không hợp lệ.')
      }
      return {
        id: `cust-${digits.slice(-4)}`,
        role: 'customer',
        displayName: maskPhone(digits),
        phone: digits,
      } satisfies AuthUser
    },

    async verifyTwoFactorLogin() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không hỗ trợ xác thực 2 bước.')
    },

    /**
     * Offline has no server to ask, so there is no session to look up.
     *
     * `AuthProvider` never calls this in `fake` mode — it restores the profile
     * from `localStorage` instead, which is safe there precisely because no
     * credential exists to leak. Throwing keeps the contract honest for
     * anything that calls it anyway.
     */
    async currentSession(): Promise<never> {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không có phiên máy chủ.')
    },

    /**
     * There is no gateway here, so «which environment is it» has one honest
     * answer: this is the demo. The sign-in hint is at its most useful in
     * exactly this mode, where the accounts are constants in this file.
     */
    async serverEnv() {
      return 'fake'
    },

    async createConversationSession() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không hỗ trợ cuộc gọi máy chủ.')
    },
    async createLiveKitToken() {
      throw new ApiError('UNAVAILABLE', 'LiveKit chỉ khả dụng khi kết nối máy chủ ViOla.')
    },
    async createOperatorLiveKitToken() {
      throw new ApiError('UNAVAILABLE', 'LiveKit chỉ khả dụng khi kết nối máy chủ ViOla.')
    },
    async startConversation() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không hỗ trợ cuộc gọi máy chủ.')
    },
    async sendConversationMessage() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không hỗ trợ cuộc gọi máy chủ.')
    },
    async sendConversationCommand() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không hỗ trợ cuộc gọi máy chủ.')
    },
    async endConversationSession() {
      return
    },

    async searchAddress(query) {
      await delay(260)
      return lookupAddress(query)
    },

    async getDrivingRoute(pickup, destination) {
      return {
        status: 'ESTIMATED',
        distanceMeters: distanceKm(pickup, destination) * 1000,
        durationSeconds: 0,
        points: [
          { lat: pickup.lat, lng: pickup.lng },
          { lat: destination.lat, lng: destination.lng },
        ],
      }
    },

    async listVehicles() {
      await delay(80)
      return VEHICLES.map((vehicle) => ({ ...vehicle }))
    },

    async quoteFare(pickup, destination, vehicleId) {
      await delay(320)
      const vehicle = VEHICLES.find((item) => item.id === vehicleId)
      if (!vehicle) throw new ApiError('INVALID_INPUT', 'Loại xe không hợp lệ.')

      const km = Math.max(1.2, distanceKm(pickup, destination))
      const amount = Math.round((vehicle.baseFare + km * vehicle.perKm) / 1000) * 1000
      return {
        vehicleId: vehicle.id,
        vehicleLabel: vehicle.label,
        currency: 'VND',
        amount,
        distanceKm: Math.round(km * 10) / 10,
        etaMinutes: Math.max(3, Math.round(km * 2.6)),
      } satisfies FareQuote
    },

    async createBooking(input: CreateBookingInput, idempotencyKey) {
      await delay(520)
      // Idempotency: the same key must return the existing ride, not a new one.
      const existing = getState().bookings.find((booking) => booking.id === idempotencyKey)
      if (existing) return existing

      const vehicle = VEHICLES.find((item) => item.id === input.vehicleId)
      if (!vehicle) throw new ApiError('INVALID_INPUT', 'Loại xe không hợp lệ.')

      // The same precondition the gateway enforces: whole slots arrive so the
      // backend can re-check `confirmed` rather than trust a bare candidate.
      const pickup = input.pickup.selected
      const destination = input.destination.selected
      if (!pickup || !destination || !input.pickup.confirmed || !input.destination.confirmed) {
        throw new ApiError('INVALID_INPUT', 'Cần xác nhận cả điểm đón và điểm đến trước khi đặt xe.')
      }

      const km = Math.max(1.2, distanceKm(pickup, destination))
      const booking: Booking = {
        id: idempotencyKey,
        callId: input.callId,
        customerPhoneMasked: input.customerPhoneMasked,
        pickup,
        destination,
        vehicleLabel: vehicle.label,
        // Offline mode has no conversation, so nothing has asked when the car
        // is wanted: an immediate ride is the only honest answer here.
        schedule: { kind: 'NOW', atEpochMs: null, display: 'bây giờ' },
        fare: {
          vehicleId: vehicle.id,
          vehicleLabel: vehicle.label,
          currency: 'VND',
          amount: Math.round((vehicle.baseFare + km * vehicle.perKm) / 1000) * 1000,
          distanceKm: Math.round(km * 10) / 10,
          etaMinutes: Math.max(3, Math.round(km * 2.6)),
        },
        status: 'CONFIRMED',
        bookedBy: input.bookedBy,
        createdAt: Date.now(),
      }
      mutate((draft) => {
        draft.bookings.unshift(booking)
        if (input.bookedBy !== 'operator') return
        // Mirrors the gateway: the history board reads the closing state off
        // the queue entry, not off the agent's handoff payload.
        const entry = draft.queue.find((item) => item.callId === input.callId)
        if (!entry) return
        entry.outcome = {
          bookingId: booking.id,
          vehicleLabel: booking.vehicleLabel,
          fareAmount: booking.fare.amount,
          pickupAddress: booking.pickup.displayAddress,
          destinationAddress: booking.destination.displayAddress,
          bookedByOperator: entry.acceptedBy ?? null,
        }
      })
      return booking
    },

    async listBookings(customerPhoneMasked) {
      await delay(160)
      return getState().bookings.filter(
        (booking) => booking.customerPhoneMasked === customerPhoneMasked,
      )
    },

    async requestHandoff(payload: HandoffPayload) {
      await delay(180)
      const entry: QueueEntry = {
        id: id('HO'),
        callId: payload.callId,
        status: 'WAITING',
        payload,
        enqueuedAt: Date.now(),
        acceptedAt: null,
        acceptedBy: null,
        resolvedAt: null,
      }
      mutate((draft) => {
        draft.queue.unshift(entry)
      })
      return entry
    },

    async listQueue() {
      await delay(120)
      return getState().queue
    },

    async getDemoAccounts() {
      await delay(40)
      // Offline mode is the in-browser fake: `viola-demo` is its own rule, not
      // a deployment's setting, and it grants admin from the shape of the
      // employee id rather than from a password.
      return {
        otp: '123456',
        operatorPassword: 'viola-demo',
        adminId: 'ad001',
        adminPassword: 'viola-demo',
      }
    },

    async getLatencySpans() {
      await delay(60)
      // Offline mode runs no gateway, so nothing was measured. An empty map is
      // the honest answer and the console renders «—» from it — inventing
      // plausible milliseconds here is exactly what the technical screen
      // exists to stop.
      return {}
    },

    async listOperatorPresence() {
      await delay(60)
      const { busy, onBreak } = shiftSummary()
      return [
        {
          operatorId: 'op-demo',
          employeeId: 'OP-DEMO-001',
          status: busy ? 'BUSY' : onBreak ? 'OFFLINE' : 'AVAILABLE',
          onBreak: offlineOnBreak,
        } satisfies OperatorPresence,
      ]
    },

    async getShiftSummary() {
      await delay(60)
      return shiftSummary()
    },

    async setShiftBreak(onBreak: boolean) {
      await delay(60)
      offlineOnBreak = onBreak
      return shiftSummary()
    },

    async getQueueEntry(entryId) {
      await delay(80)
      const entry = getState().queue.find((item) => item.id === entryId)
      if (!entry) throw new ApiError('NOT_FOUND', 'Không tìm thấy cuộc gọi trong hàng chờ.')
      return entry
    },

    async listHandoffMessages(entryId) {
      const entry = await this.getQueueEntry(entryId)
      return entry.payload.transcript.filter((message) => message.role === 'customer' || message.role === 'operator')
    },

    async sendHandoffMessage(entryId, text) {
      const entry = await this.getQueueEntry(entryId)
      if (entry.status === 'RESOLVED' || entry.status === 'ABANDONED') {
        throw new ApiError('CONFLICT', 'Cuộc trò chuyện đã kết thúc.')
      }
      const message: TranscriptEntry = {
        id: `chat-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: 'operator', text: text.trim(), at: Date.now(), final: true,
      }
      mutate((draft) => {
        const current = draft.queue.find((item) => item.id === entryId)
        current?.payload.transcript.push(message)
      })
      return message
    },

    async quoteHandoffFare(_id, pickup, destination, vehicleId) {
      const fare = await this.quoteFare(pickup, destination, vehicleId)
      return { quoteId: `fake-${pickup.id}-${destination.id}-${vehicleId}`, fare }
    },

    async createHandoffBooking(entryId, input, idempotencyKey) {
      const booking = await this.createBooking(input, idempotencyKey)
      mutate((draft) => {
        const entry = draft.queue.find((item) => item.id === entryId)
        if (!entry) return
        entry.status = 'RESOLVED'
        entry.resolvedAt = Date.now()
        entry.outcome = {
          bookingId: booking.id,
          vehicleLabel: booking.vehicleLabel,
          fareAmount: booking.fare.amount,
          pickupAddress: booking.pickup.displayAddress,
          destinationAddress: booking.destination.displayAddress,
          bookedByOperator: 'Operator',
        }
      })
      return booking
    },

    async acceptQueueEntry(entryId, operatorName) {
      await delay(140)
      const current = getState().queue.find((item) => item.id === entryId)
      if (!current) throw new ApiError('NOT_FOUND', 'Cuộc gọi không còn trong hàng chờ.')
      if (current.status !== 'WAITING') {
        throw new ApiError('CONFLICT', 'Cuộc gọi đã được tổng đài viên khác tiếp nhận.')
      }
      mutate((draft) => {
        const entry = draft.queue.find((item) => item.id === entryId)
        if (!entry) return
        entry.status = 'ACCEPTED'
        entry.acceptedAt = Date.now()
        entry.acceptedBy = operatorName
      })
      const accepted = getState().queue.find((item) => item.id === entryId)
      if (!accepted) throw new ApiError('NOT_FOUND', 'Cuộc gọi không còn trong hàng chờ.')
      return accepted
    },

    async releaseQueueEntry(entryId) {
      await delay(140)
      mutate((draft) => {
        const entry = draft.queue.find((item) => item.id === entryId)
        if (!entry) return
        // The seat goes with the status: a row that still names an operator is
        // one the board keeps showing as being worked.
        entry.status = 'WAITING'
        entry.acceptedAt = null
        entry.acceptedBy = null
        entry.acceptedByOperatorId = null
      })
      const released = getState().queue.find((item) => item.id === entryId)
      if (!released) throw new ApiError('NOT_FOUND', 'Không tìm thấy cuộc gọi.')
      return released
    },

    async resolveQueueEntry(entryId, resolution, close) {
      await delay(140)
      mutate((draft) => {
        const entry = draft.queue.find((item) => item.id === entryId)
        if (!entry) return
        entry.status = resolution
        entry.resolvedAt = Date.now()
        entry.resolutionReason = close?.reason ?? null
        entry.resolutionNote = close?.note?.trim() || null
      })
      const resolved = getState().queue.find((item) => item.id === entryId)
      if (!resolved) throw new ApiError('NOT_FOUND', 'Không tìm thấy cuộc gọi.')
      // Mirrors the gateway: every close is a history line, including the one
      // where the caller hung up and no ride was ever booked.
      await this.appendCallLog({
        callId: resolved.callId,
        customerPhoneMasked: resolved.payload.customerPhoneMasked,
        outcome: resolution === 'RESOLVED' ? 'HITL_COMPLETED' : 'FAILED',
        handoffReason: resolved.payload.reason,
        resolutionReason: resolved.resolutionReason ?? null,
        resolutionNote: resolved.resolutionNote ?? null,
        handledBy: resolved.acceptedBy ?? null,
        durationSeconds: Math.max(
          0,
          Math.round(((resolved.resolvedAt ?? Date.now()) - resolved.payload.createdAt) / 1000),
        ),
        startedAt: resolved.payload.createdAt,
        transcript: resolved.payload.transcript,
        redacted: true,
        recordingAvailable: false,
      })
      return resolved
    },

    async listCallLogs(filter: CallLogFilter) {
      await delay(160)
      const from = filter.fromDate ? new Date(`${filter.fromDate}T00:00:00`).getTime() : null
      const to = filter.toDate ? new Date(`${filter.toDate}T23:59:59`).getTime() : null
      const phone = filter.phoneQuery?.replace(/\D/g, '') ?? ''

      return getState().logs.filter((log) => {
        if (from !== null && log.startedAt < from) return false
        if (to !== null && log.startedAt > to) return false
        if (filter.outcome && filter.outcome !== 'ALL' && log.outcome !== filter.outcome) {
          return false
        }
        if (phone && !log.customerPhoneMasked.replace(/\D/g, '').includes(phone.slice(-3))) {
          return false
        }
        return true
      })
    },

    /**
     * There is no gateway in offline mode, so there is nothing to be healthy.
     * Reporting `ok` here would make the diagnostics screen claim a server
     * that does not exist is up.
     */
    async getHealth() {
      throw new ApiError('UNAVAILABLE', 'Chế độ ngoại tuyến không có máy chủ để kiểm tra.')
    },

    /**
     * Offline stand-in for `GET /admin/users`.
     *
     * The fake store models a conversation, not an organisation, so there is
     * no user table to read. Returning an empty list is the honest answer: the
     * admin console then renders its own "chưa có dữ liệu" state rather than
     * inventing a roster that would look exactly like a real one.
     */
    async listManagedUsers() {
      await delay(120)
      return []
    },

    async appendCallLog(record) {
      mutate((draft) => {
        draft.logs = [record, ...draft.logs.filter((log) => log.callId !== record.callId)]
      })
    },

    subscribe,
  }
}
