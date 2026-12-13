import { describe, expect, it } from 'vitest'

import type { AddressCandidate, DrivingRoute } from './types'
import {
  DEFAULT_CENTER,
  SINGLE_POINT_ZOOM,
  cameraKey,
  cameraTarget,
  routeDashArray,
  routeFeature,
} from './route-map'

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
      { lat: 21.5, lng: 105.5 },
      { lat: 22, lng: 106 },
    ],
    ...overrides,
  }
}

describe('cameraTarget', () => {
  it('opens on a real place rather than the null island', () => {
    const target = cameraTarget(null, null, null)
    expect(target).toEqual({ kind: 'default', center: DEFAULT_CENTER, zoom: expect.any(Number) })
  })

  it('zooms to the one address the customer has given so far', () => {
    const target = cameraTarget(point(21.03, 105.85), null, null)
    expect(target).toEqual({
      kind: 'point',
      center: { lat: 21.03, lng: 105.85 },
      zoom: SINGLE_POINT_ZOOM,
    })
  })

  it('frames both addresses once they exist, before any route', () => {
    const target = cameraTarget(point(21, 105), point(22, 106), null)
    expect(target.kind).toBe('bounds')
    expect(target.kind === 'bounds' && target.points).toHaveLength(2)
  })

  it('frames the whole route, not just its endpoints', () => {
    // A road that loops out around a river leaves the map if only the two
    // addresses are fitted.
    const target = cameraTarget(point(21, 105), point(22, 106), drivingRoute())
    expect(target.kind === 'bounds' && target.points).toHaveLength(3)
  })
})

describe('cameraKey', () => {
  it('is unchanged when nothing about the trip moved', () => {
    const first = cameraKey(cameraTarget(point(21, 105), point(22, 106), drivingRoute()))
    const second = cameraKey(cameraTarget(point(21, 105), point(22, 106), drivingRoute()))
    expect(first).toBe(second)
  })

  it('changes when an endpoint moves', () => {
    const before = cameraKey(cameraTarget(point(21, 105), null, null))
    const after = cameraKey(cameraTarget(point(21.5, 105), null, null))
    expect(after).not.toBe(before)
  })

  it('changes when a route replaces bare endpoints', () => {
    const before = cameraKey(cameraTarget(point(21, 105), point(22, 106), null))
    const after = cameraKey(cameraTarget(point(21, 105), point(22, 106), drivingRoute()))
    expect(after).not.toBe(before)
  })
})

describe('routeFeature', () => {
  it('is an empty line before a route exists, so the source can be added early', () => {
    expect(routeFeature(null).geometry.coordinates).toEqual([])
  })

  it('emits GeoJSON lng,lat order, not the lat,lng the domain uses', () => {
    expect(routeFeature(drivingRoute()).geometry.coordinates[0]).toEqual([105, 21])
  })
})

describe('routeDashArray', () => {
  it('dashes anything that is not a resolved road route', () => {
    expect(routeDashArray(null)).toEqual([2, 2])
    expect(routeDashArray(drivingRoute({ status: 'ESTIMATED' }))).toEqual([2, 2])
  })

  it('draws a resolved route solid', () => {
    expect(routeDashArray(drivingRoute({ status: 'OK' }))).toEqual([1, 0])
  })
})
