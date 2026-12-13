import { describe, expect, it } from 'vitest'

import type { AddressCandidate, DrivingRoute } from './types'
import {
  formatRouteSummary,
  projectRoute,
  routeAnchorKey,
  routeCaption,
  straightLineDistanceKm,
} from './route-preview'

function point(lat: number, lng: number): AddressCandidate {
  return { id: `${lat}:${lng}`, displayAddress: 'Điểm thử', city: 'Hà Nội', lat, lng, confidence: null }
}

function drivingRoute(overrides: Partial<DrivingRoute> = {}): DrivingRoute {
  return {
    status: 'OK',
    distanceMeters: 31_500,
    durationSeconds: 2_100,
    points: [
      { lat: 21, lng: 105 },
      { lat: 22, lng: 106 },
    ],
    ...overrides,
  }
}

describe('route preview', () => {
  it('keeps both projected points inside the padded canvas', () => {
    const route = projectRoute(point(21.0285, 105.8542), point(21.2187, 105.8042))
    for (const position of [route.pickup, route.destination]) {
      expect(position.x).toBeGreaterThanOrEqual(20)
      expect(position.x).toBeLessThanOrEqual(80)
      expect(position.y).toBeGreaterThanOrEqual(20)
      expect(position.y).toBeLessThanOrEqual(80)
    }
  })

  it('preserves north and east orientation', () => {
    const route = projectRoute(point(21, 105), point(22, 106))
    expect(route.destination.x).toBeGreaterThan(route.pickup.x)
    expect(route.destination.y).toBeLessThan(route.pickup.y)
  })

  it('calculates a plausible straight-line distance', () => {
    const distance = straightLineDistanceKm(point(21.0285, 105.8542), point(21.2187, 105.8042))
    expect(distance).toBeGreaterThan(20)
    expect(distance).toBeLessThan(25)
  })

  it('handles identical coordinates without NaN', () => {
    const route = projectRoute(point(21, 105), point(21, 105))
    expect(route.pickup).toEqual({ x: 50, y: 50 })
    expect(route.destination).toEqual({ x: 50, y: 50 })
    expect(route.distanceKm).toBe(0)
  })
})

describe('formatRouteSummary', () => {
  it('reports the distance and duration a provider actually gave', () => {
    expect(formatRouteSummary(drivingRoute())).toBe('31.5 km · 35 phút')
  })

  it('never turns an unreported duration into a travel time', () => {
    // The fakes and any provider that omits duration send 0. Rounding it up to
    // "1 phút" would put an unmeasured number in front of the customer.
    expect(formatRouteSummary(drivingRoute({ durationSeconds: 0 }))).toBe('31.5 km')
  })

  it('says "dưới 1 phút" rather than rounding a real short trip to zero', () => {
    expect(formatRouteSummary(drivingRoute({ durationSeconds: 20 }))).toBe('31.5 km · dưới 1 phút')
  })

  it('drops the distance too when nothing was reported', () => {
    expect(formatRouteSummary(drivingRoute({ distanceMeters: 0, durationSeconds: 0 }))).toBeNull()
  })
})

describe('routeCaption', () => {
  it('calls a resolved route a road route', () => {
    expect(routeCaption(drivingRoute())).toMatch(/Tuyến đường ô tô/)
  })

  it('refuses to call a straight line a road route', () => {
    const caption = routeCaption(drivingRoute({ status: 'ESTIMATED' }))
    expect(caption).toMatch(/chưa phải tuyến đường bộ/)
  })

  it('says what the map is waiting for instead of apologising for itself', () => {
    // The map is a real map from the first frame; only the line is missing.
    expect(routeCaption(null, 0)).toMatch(/sẽ vẽ tuyến khi có đủ/)
    expect(routeCaption(null, 1)).toMatch(/sẽ vẽ tuyến khi có đủ/)
  })

  it('distinguishes "no addresses yet" from "both addresses, route loading"', () => {
    expect(routeCaption(null, 2)).toMatch(/đang tải tuyến đường/)
  })
})

describe('routeAnchorKey', () => {
  it('is stable across the fresh objects each snapshot publish creates', () => {
    const first = routeAnchorKey(point(21.0285, 105.8542), point(21.2187, 105.8042))
    const second = routeAnchorKey(point(21.0285, 105.8542), point(21.2187, 105.8042))
    expect(first).toBe(second)
  })

  it('changes when an endpoint moves', () => {
    const before = routeAnchorKey(point(21.0285, 105.8542), point(21.2187, 105.8042))
    const after = routeAnchorKey(point(21.0285, 105.8542), point(20.9, 105.7))
    expect(after).not.toBe(before)
  })

  it('is null until both endpoints exist', () => {
    expect(routeAnchorKey(null, point(21, 105))).toBeNull()
    expect(routeAnchorKey(point(21, 105), null)).toBeNull()
  })
})
