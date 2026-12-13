import { describe, expect, it } from 'vitest'

import { EMPTY_SLOT } from '@/lib/types'
import type {
  AddressCandidate,
  AddressSlot,
  CallSnapshot,
  FareQuote,
  VehicleOption,
} from '@/lib/types'

import {
  bookingRefOf,
  bookingStateFrom,
  carOptionsFrom,
  lastAgentLineOf,
  locationFromSlot,
} from './call-view-model'

const CANDIDATE: AddressCandidate = {
  id: 'c1',
  displayAddress: 'Hồ Hoàn Kiếm, Đinh Tiên Hoàng',
  ward: 'Phường Hàng Trống',
  district: 'Quận Hoàn Kiếm',
  city: 'Hà Nội',
  lat: 21.028,
  lng: 105.852,
  confidence: null,
}

function snapshot(overrides: Partial<CallSnapshot> = {}): CallSnapshot {
  return {
    callId: 'call-1',
    customerPhoneMasked: '0912***678',
    status: 'CONFIRMING_DESTINATION',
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

const confirmed: AddressSlot = { raw: 'hồ hoàn kiếm', candidates: [CANDIDATE], selected: CANDIDATE, confirmed: true }
const chosen: AddressSlot = { ...confirmed, confirmed: false }

describe('locationFromSlot', () => {
  it('is null when nothing has been said yet', () => {
    expect(locationFromSlot(EMPTY_SLOT)).toBeNull()
  })

  it('does not present a raw utterance as a normalized address', () => {
    const point = locationFromSlot({ ...EMPTY_SLOT, raw: 'chỗ hôm trước ấy' })
    expect(point?.status).toBe('pending')
    expect(point?.wardDistrictCity).toBe('Đang xác minh địa chỉ…')
  })

  it('only marks a slot confirmed after the customer confirmed it', () => {
    expect(locationFromSlot(chosen)?.status).toBe('now')
    expect(locationFromSlot(confirmed)?.status).toBe('ok')
  })

  it('joins ward, district and city as the card renders them', () => {
    expect(locationFromSlot(confirmed)?.wardDistrictCity).toBe(
      'Phường Hàng Trống · Quận Hoàn Kiếm · Hà Nội',
    )
  })
})

describe('carOptionsFrom', () => {
  const vehicles: VehicleOption[] = [
    { id: 'v4', label: 'Xe 4 chỗ', seats: 4, baseFare: 12000, perKm: 11000 },
    { id: 'v7', label: 'Xe 7 chỗ', seats: 7, baseFare: 16000, perKm: 14000 },
  ]
  const quote: FareQuote = {
    vehicleId: 'v4',
    vehicleLabel: 'Xe 4 chỗ',
    currency: 'VND',
    amount: 98000,
    distanceKm: 7.2,
    etaMinutes: 19,
  }

  it('prices a class from its quote and leaves an unpriced class blank', () => {
    const [four, seven] = carOptionsFrom(vehicles, { v4: quote })
    expect(four.priceNumber).toBe(98000)
    expect(four.priceFormatted).toContain('98')
    expect(seven.priceFormatted).toBe('—')
    expect(seven.priceNumber).toBe(0)
  })

  it('never passes trip duration off as a pickup ETA', () => {
    for (const car of carOptionsFrom(vehicles, { v4: quote })) {
      expect(car.etaPickupMinutes).toBe(0)
    }
  })

  it('offers what a customer would say for each class', () => {
    expect(carOptionsFrom(vehicles, {}).map((car) => car.sayPrompt)).toEqual([
      'xe bốn chỗ',
      'xe bảy chỗ',
    ])
  })
})

describe('bookingStateFrom', () => {
  const base = {
    vehicles: [{ id: 'v4', label: 'Xe 4 chỗ', seats: 4, baseFare: 12000, perKm: 11000 }],
    quotes: {},
    booking: null,
    elapsedSeconds: 42,
    audioMuted: false,
  }

  it('derives the milestone from the snapshot rather than storing one', () => {
    expect(bookingStateFrom({ ...base, snapshot: snapshot() }).stage).toBe(0)
    expect(
      bookingStateFrom({
        ...base,
        snapshot: snapshot({ pickup: confirmed, destination: confirmed }),
      }).stage,
    ).toBe(1)
    expect(
      bookingStateFrom({
        ...base,
        snapshot: snapshot({ pickup: confirmed, destination: confirmed, vehicleId: 'v4' }),
      }).stage,
    ).toBe(2)
  })

  it('reads distance and duration off the published fare', () => {
    const state = bookingStateFrom({
      ...base,
      snapshot: snapshot({
        pickup: confirmed,
        destination: confirmed,
        vehicleId: 'v4',
        fare: {
          vehicleId: 'v4',
          vehicleLabel: 'Xe 4 chỗ',
          currency: 'VND',
          amount: 98000,
          distanceKm: 7.2,
          etaMinutes: 19,
        },
      }),
    })
    expect(state.routeDistanceKm).toBe(7.2)
    expect(state.estimatedTripMinutes).toBe(19)
  })

  it('shows an em dash rather than inventing a booking code', () => {
    expect(bookingStateFrom({ ...base, snapshot: snapshot() }).bookingCode).toBe('—')
  })

  it('carries the pickup time onto the arrival screen', () => {
    // The arrival screen branches on this: a ride booked ahead has no driver
    // on the way and no ETA, so the arriving-driver card would put a name, a
    // plate and «7 phút» on screen with nothing behind them.
    const later = { kind: 'LATER' as const, atEpochMs: 1_770_000_000_000, display: '20:00 hôm nay' }
    const state = bookingStateFrom({
      ...base,
      snapshot: snapshot({ vehicleId: 'v4', schedule: later }),
    })

    expect(state.schedule).toEqual(later)
  })

  it('says nothing about a pickup time before one is named', () => {
    expect(bookingStateFrom({ ...base, snapshot: snapshot() }).schedule).toBeNull()
  })

  it('picks no car until the customer has chosen one', () => {
    // Folding "none" onto index 0 drew «Xe 4 chỗ» in the selector as already
    // picked, before anyone had said it — the screen showed a choice the
    // customer had not made and then asked them to make it.
    expect(bookingStateFrom({ ...base, snapshot: snapshot() }).selectedCarIndex).toBe(-1)
  })

  it('points at the chosen car once there is one', () => {
    const state = bookingStateFrom({
      ...base,
      snapshot: snapshot({ vehicleId: 'v4' }),
    })
    expect(state.selectedCarIndex).toBe(0)
  })
})

describe('lastAgentLineOf', () => {
  it('takes the newest final agent or operator turn', () => {
    const entry = lastAgentLineOf([
      { id: '1', role: 'agent', text: 'Xin chào', at: 1, final: true },
      { id: '2', role: 'customer', text: 'đi Times City', at: 2, final: true },
      { id: '3', role: 'agent', text: 'Điểm đến là Times City phải không ạ?', at: 3, final: true },
      { id: '4', role: 'customer', text: 'đúng…', at: 4, final: false },
    ])
    expect(entry?.text).toBe('Điểm đến là Times City phải không ạ?')
  })

  it('ignores partial agent hypotheses and empty transcripts', () => {
    expect(lastAgentLineOf([])).toBeNull()
    expect(
      lastAgentLineOf([{ id: '1', role: 'agent', text: 'đang nói…', at: 1, final: false }]),
    ).toBeNull()
  })
})

describe('bookingRefOf', () => {
  // What the gateway actually returns: the domain's idempotency key, which is
  // `call_id:pickup_place_id:destination_place_id:vehicle_id`. Against Goong
  // the place ids are ~100 characters of base64 each.
  const realId =
    'CA-20260823-IW48:7RsGSbJ9Se1p_r1ogr1Vj1GKucLOuVo_2Jj9GTql8scW_v1YImgiA1E6vH2iubJ:' +
    'Kp5dbQ7t-bI2nkbh1EXGGi183pcqlfPZqjS55NIlvjmlnrEs3uHzxynDLYQqibquLarhYTK5:sedan4'

  it('keeps the call id and drops the machine plumbing', () => {
    expect(bookingRefOf(realId)).toBe('CA-20260823-IW48')
  })

  it('never returns something too wide to sit in a card', () => {
    expect(bookingRefOf(realId).length).toBeLessThanOrEqual(24)
    expect(bookingRefOf(`${'x'.repeat(200)}:tail`).length).toBeLessThanOrEqual(24)
  })

  it('leaves an already-short reference alone', () => {
    expect(bookingRefOf('VN-20260813-4417')).toBe('VN-20260813-4417')
  })

  it('says «—» when there is no booking yet', () => {
    expect(bookingRefOf(null)).toBe('—')
    expect(bookingRefOf('')).toBe('—')
  })
})
