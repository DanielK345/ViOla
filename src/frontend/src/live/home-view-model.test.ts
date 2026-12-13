import { describe, expect, it } from 'vitest'

import type { AddressCandidate, Booking } from '@/lib/types'

import { shortPlace } from './address-text'
import { compactWhen, recentTripsOf, tripRowFrom } from './home-view-model'

const PICKUP: AddressCandidate = {
  id: 'p1',
  displayAddress: 'Cầu Thê Húc, Hồ Hoàn Kiếm',
  city: 'Hà Nội',
  lat: 21.028,
  lng: 105.852,
  confidence: null,
}

const DESTINATION: AddressCandidate = {
  id: 'd1',
  displayAddress: 'CGV Times City, 458 Minh Khai',
  city: 'Hà Nội',
  lat: 20.995,
  lng: 105.867,
  confidence: null,
}

function booking(overrides: Partial<Booking> = {}): Booking {
  return {
    id: 'CA-20260823-AHD9:p1:d1:sedan4',
    callId: 'CA-20260823-AHD9',
    customerPhoneMasked: '0912***678',
    pickup: PICKUP,
    destination: DESTINATION,
    vehicleLabel: 'Xe 4 chỗ',
    fare: {
      vehicleId: 'sedan4',
      vehicleLabel: 'Xe 4 chỗ',
      currency: 'VND',
      amount: 61000,
      distanceKm: 5.3,
      etaMinutes: 16,
    },
    schedule: { kind: 'NOW', atEpochMs: null, display: 'Đi ngay' },
    status: 'CONFIRMED',
    bookedBy: 'ai',
    createdAt: Date.UTC(2026, 7, 23, 7, 31),
    ...overrides,
  }
}

describe('compactWhen', () => {
  it('fits a fixed-width column', () => {
    expect(compactWhen(Date.UTC(2026, 7, 23, 7, 31))).toMatch(/^\d{2}\/\d{2} · \d{2}:\d{2}$/)
  })
})

describe('shortPlace', () => {
  it('keeps the landmark and folds the ward, district and city away', () => {
    expect(shortPlace('Cầu Thê Húc, Hồ Hoàn Kiếm, Đinh Tiên Hoàng, Hoàn Kiếm, Hà Nội')).toBe(
      'Cầu Thê Húc, Hồ Hoàn Kiếm',
    )
  })

  it('borrows the next segment when the head alone would not identify a place', () => {
    expect(shortPlace('CGV, Times City, 458 Minh Khai, Vĩnh Tuy, Hà Nội')).toBe('CGV, Times City')
  })

  it('leaves an address with nothing to fold alone', () => {
    expect(shortPlace('Sân bay Quốc tế Nội Bài')).toBe('Sân bay Quốc tế Nội Bài')
  })
})

describe('tripRowFrom', () => {
  it('shows the readable reference, never the idempotency key', () => {
    const row = tripRowFrom(booking())
    expect(row.ref).toBe('CA-20260823-AHD9')
    expect(row.ref).not.toContain(':')
  })

  it('keeps the whole address for the tooltip and the spoken sentence', () => {
    const row = tripRowFrom(booking())
    expect(row.pickupFull).toBe('Cầu Thê Húc, Hồ Hoàn Kiếm')
    expect(row.repeatUtterance).toContain(row.destinationFull)
  })

  it('says the route back in the phrasing the server can read', () => {
    // «Đón tôi ở …, đi …» scored UNKNOWN on the server and lost the pickup, so
    // «Đi lại» opened a call and then asked what the customer wanted. The
    // wording here is part of a contract with the server's conversation policy.
    expect(tripRowFrom(booking()).repeatUtterance).toBe(
      'Đặt xe từ Cầu Thê Húc, Hồ Hoàn Kiếm đến CGV Times City, 458 Minh Khai',
    )
  })

  it('keeps the pickup in the sentence, not just the destination', () => {
    // The dropped half of the old bug: the destination survived and the pickup
    // did not, so the shortcut half-worked and looked like a geocoder problem.
    const row = tripRowFrom(booking())
    expect(row.repeatUtterance).toContain(row.pickupFull)
    expect(row.repeatUtterance).toContain(row.destinationFull)
  })

  it('marks who booked it and whether it is still running', () => {
    const operatorRow = tripRowFrom(booking({ bookedBy: 'operator', status: 'COMPLETED' }))
    expect(operatorRow.byOperator).toBe(true)
    expect(operatorRow.active).toBe(false)
  })
})

describe('recentTripsOf', () => {
  const at = (day: number, id: string) =>
    booking({ id, callId: id, createdAt: Date.UTC(2026, 7, day, 3, 0) })

  it('takes the three newest, newest first, whatever order the API returned', () => {
    const rows = recentTripsOf([at(19, 'c'), at(23, 'a'), at(17, 'd'), at(21, 'b')])
    expect(rows.map((row) => row.id)).toEqual(['a', 'b', 'c'])
  })

  it('does not pad a short history', () => {
    expect(recentTripsOf([at(23, 'a')])).toHaveLength(1)
    expect(recentTripsOf([])).toEqual([])
  })

  it('leaves the list it was given untouched', () => {
    const list = [at(19, 'c'), at(23, 'a')]
    recentTripsOf(list)
    expect(list.map((item) => item.id)).toEqual(['c', 'a'])
  })
})
