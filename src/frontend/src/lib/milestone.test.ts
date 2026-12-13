import { describe, expect, it } from 'vitest'

import { milestoneOf } from './milestone'
import { EMPTY_SLOT } from './types'
import type { AddressCandidate, AddressSlot, CallSnapshot, CallStatus } from './types'

const candidate: AddressCandidate = {
  id: 'a1',
  displayAddress: 'Số 1 Phạm Hùng, Nam Từ Liêm, Hà Nội',
  city: 'Hà Nội',
  lat: 21.017,
  lng: 105.783,
  confidence: null,
}

function confirmedSlot(): AddressSlot {
  return { raw: 'phạm hùng', candidates: [candidate], selected: candidate, confirmed: true }
}

function snapshot(overrides: Partial<CallSnapshot> = {}): CallSnapshot {
  return {
    callId: 'CA-1',
    customerPhoneMasked: '0901***567',
    status: 'COLLECTING_PICKUP' as CallStatus,
    intent: 'BOOK_RIDE',
    intentConfidence: 0.9,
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
    startedAt: 0,
    version: 1,
    ...overrides,
  }
}

describe('milestoneOf', () => {
  it('stays on the address milestone until both slots are confirmed', () => {
    expect(milestoneOf(snapshot())).toBe(0)
    expect(milestoneOf(snapshot({ pickup: confirmedSlot() }))).toBe(0)
  })

  it('does not advance on a selected-but-unconfirmed address', () => {
    const selectedOnly: AddressSlot = { ...confirmedSlot(), confirmed: false }
    expect(milestoneOf(snapshot({ pickup: confirmedSlot(), destination: selectedOnly }))).toBe(0)
  })

  it('moves to vehicle choice once both addresses are confirmed', () => {
    expect(
      milestoneOf(snapshot({ pickup: confirmedSlot(), destination: confirmedSlot() })),
    ).toBe(1)
  })

  it('moves to fare confirmation once a vehicle is chosen', () => {
    expect(
      milestoneOf(
        snapshot({
          pickup: confirmedSlot(),
          destination: confirmedSlot(),
          vehicleId: 'sedan-4',
        }),
      ),
    ).toBe(2)
  })

  it('keeps the schedule question inside the fare milestone', () => {
    expect(
      milestoneOf(
        snapshot({
          status: 'COLLECTING_SCHEDULE',
          pickup: confirmedSlot(),
          destination: confirmedSlot(),
          vehicleId: 'sedan-4',
        }),
      ),
    ).toBe(2)
  })

  it('reports the final milestone for a completed call even with sparse slots', () => {
    expect(milestoneOf(snapshot({ status: 'COMPLETED' }))).toBe(3)
    expect(milestoneOf(snapshot({ tripReference: 'VN-20260823-4417' }))).toBe(3)
  })
})
