import { describe, expect, it } from 'vitest'

import { evaluateBookingReadiness } from './booking-guard'
import type { AddressCandidate, AddressSlot, CallSnapshot } from './types'

function candidate(id: string): AddressCandidate {
  return {
    id,
    displayAddress: `Địa chỉ ${id}`,
    city: 'Hà Nội',
    lat: 21.03,
    lng: 105.85,
    confidence: 0.95,
  }
}

function confirmedSlot(id: string): AddressSlot {
  return { raw: 'raw', candidates: [candidate(id)], selected: candidate(id), confirmed: true }
}

function snapshot(overrides: Partial<CallSnapshot> = {}): CallSnapshot {
  return {
    callId: 'CA-1',
    customerPhoneMasked: '0901***567',
    status: 'READY_TO_BOOK',
    intent: 'BOOK_RIDE',
    intentConfidence: 0.93,
    lastSttConfidence: 0.91,
    pickup: confirmedSlot('p1'),
    destination: confirmedSlot('d1'),
    vehicleId: 'sedan4',
    schedule: { kind: 'NOW', atEpochMs: null, display: 'bây giờ' },
    fare: null,
    tripReference: null,
    recognitionFailures: 0,
    clarificationAttempts: 0,
    scheduleAttempts: 0,
    intentAttempts: 0,
    handoffReason: null,
    endRequest: 'NONE',
    lastError: null,
    startedAt: 0,
    version: 1,
    ...overrides,
  }
}

describe('evaluateBookingReadiness', () => {
  it('allows booking only when both slots are normalized and confirmed', () => {
    expect(evaluateBookingReadiness(snapshot()).allowed).toBe(true)
  })

  it('blocks when the destination is selected but not confirmed', () => {
    const result = evaluateBookingReadiness(
      snapshot({ destination: { ...confirmedSlot('d1'), confirmed: false } }),
    )
    expect(result.allowed).toBe(false)
    expect(result.blockers).toContain('Khách chưa xác nhận điểm đến.')
  })

  it('blocks when an ambiguous pickup has no selection', () => {
    const ambiguous: AddressSlot = {
      raw: 'Keangnam',
      candidates: [candidate('a'), candidate('b')],
      selected: null,
      confirmed: false,
    }
    const result = evaluateBookingReadiness(snapshot({ pickup: ambiguous }))
    expect(result.allowed).toBe(false)
    expect(result.blockers).toContain('Cần chọn đúng điểm đón trong danh sách gợi ý.')
  })

  it('blocks when coordinates are missing', () => {
    const noCoords = confirmedSlot('p1')
    const result = evaluateBookingReadiness(
      snapshot({ pickup: { ...noCoords, selected: { ...candidate('p1'), lat: Number.NaN } } }),
    )
    expect(result.allowed).toBe(false)
    expect(result.blockers).toContain('Không xác định được toạ độ của điểm đón.')
  })

  it('blocks a missing vehicle and an in-flight tool call', () => {
    expect(evaluateBookingReadiness(snapshot({ vehicleId: null })).allowed).toBe(false)
    expect(evaluateBookingReadiness(snapshot({ status: 'EXECUTING_TOOL' })).allowed).toBe(false)
  })

  it('blocks confirming while AloSM is still asking for the pickup time', () => {
    // Mirrors the server: a customer who asked to schedule must not get a car
    // dispatched right now because they reached for the booking button.
    const result = evaluateBookingReadiness(
      snapshot({ status: 'COLLECTING_SCHEDULE', schedule: null }),
    )
    expect(result.allowed).toBe(false)
    expect(result.blockers).toContain('Chưa chọn giờ đón.')
  })

  it('blocks re-booking a completed call', () => {
    expect(evaluateBookingReadiness(snapshot({ status: 'COMPLETED' })).allowed).toBe(false)
  })

  it('blocks once an operator has taken the call', () => {
    expect(evaluateBookingReadiness(snapshot({ status: 'HANDOFF_PENDING' })).allowed).toBe(false)
    expect(evaluateBookingReadiness(snapshot({ status: 'HUMAN_ACTIVE' })).allowed).toBe(false)
  })

  it('allows booking after a fare question, matching the server guard', () => {
    // The agent ends a fare quote with "muốn đặt xe luôn không ạ?", and the
    // server accepts it. A mirror that blocked here would hide the button the
    // customer was just offered.
    expect(evaluateBookingReadiness(snapshot({ intent: 'FARE_ESTIMATE' })).allowed).toBe(true)
  })
})
