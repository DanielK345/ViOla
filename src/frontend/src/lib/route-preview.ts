import type { AddressCandidate, DrivingRoute } from './types'

export interface PreviewPoint {
  x: number
  y: number
}

export interface PreviewRoute {
  pickup: PreviewPoint
  destination: PreviewPoint
  distanceKm: number
}

const EARTH_RADIUS_KM = 6371

function radians(value: number): number {
  return (value * Math.PI) / 180
}

/** Straight-line distance for orientation only; this is not road routing. */
export function straightLineDistanceKm(a: AddressCandidate, b: AddressCandidate): number {
  const latDelta = radians(b.lat - a.lat)
  const lngDelta = radians(b.lng - a.lng)
  const startLat = radians(a.lat)
  const endLat = radians(b.lat)
  const haversine =
    Math.sin(latDelta / 2) ** 2 +
    Math.cos(startLat) * Math.cos(endLat) * Math.sin(lngDelta / 2) ** 2
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(haversine))
}

/** Projects two coordinates into a padded, vendor-neutral schematic canvas. */
export function projectRoute(
  pickup: AddressCandidate,
  destination: AddressCandidate,
): PreviewRoute {
  const middleLat = (pickup.lat + destination.lat) / 2
  const lngScale = Math.max(Math.cos(radians(middleLat)), 0.2)
  const deltaX = (destination.lng - pickup.lng) * lngScale
  const deltaY = destination.lat - pickup.lat
  const extent = Math.max(Math.abs(deltaX), Math.abs(deltaY), 0.0001)
  const xOffset = (deltaX / extent) * 30
  const yOffset = (deltaY / extent) * 30

  return {
    pickup: { x: 50 - xOffset, y: 50 + yOffset },
    destination: { x: 50 + xOffset, y: 50 - yOffset },
    distanceKm: straightLineDistanceKm(pickup, destination),
  }
}

/**
 * Badge text for a driving route, or `null` when the provider gave nothing
 * worth showing.
 *
 * A provider that reports no duration reports no duration. Rounding zero up to
 * "1 phút" would put a travel time on screen that nobody measured — the same
 * invention this codebase refuses for geocoder relevance (ADR 0003). Distance
 * and duration are therefore dropped independently: a route may legitimately
 * know how far it is without knowing how long it takes.
 */
export function formatRouteSummary(route: DrivingRoute): string | null {
  const parts: string[] = []
  if (route.distanceMeters > 0) parts.push(`${(route.distanceMeters / 1000).toFixed(1)} km`)
  if (route.durationSeconds > 0) {
    const minutes = Math.round(route.durationSeconds / 60)
    parts.push(minutes < 1 ? 'dưới 1 phút' : `${minutes} phút`)
  }
  return parts.length > 0 ? parts.join(' · ') : null
}

/**
 * What the caption may claim about what is on the map.
 *
 * `OK` is a real road route from the directions provider; `ESTIMATED` is a
 * straight line between two points. Describing the first as a sketch understates
 * it, and the second as a route overstates it — so the caption follows the
 * status rather than being fixed copy. Before a route exists the map is still a
 * map, so the caption says what it is waiting for rather than apologising.
 */
export function routeCaption(route: DrivingRoute | null, endpointsKnown = 0): string {
  if (route) {
    return route.status === 'OK'
      ? 'Tuyến đường ô tô do dịch vụ bản đồ trả về.'
      : 'Đường nối thẳng giữa hai tọa độ, chưa phải tuyến đường bộ.'
  }
  return endpointsKnown >= 2
    ? 'Đã có hai điểm, đang tải tuyến đường.'
    : 'Bản đồ sẽ vẽ tuyến khi có đủ điểm đón và điểm đến.'
}

/**
 * Stable identity for a pair of endpoints.
 *
 * The gateway republishes a whole `CallSnapshot` on every accepted transition,
 * so `pickup`/`destination` are new objects many times per call even when the
 * addresses never change. Keying effects on the coordinates instead of the
 * object identity is what keeps the map from being torn down and rebuilt —
 * which would reset the customer's pan and zoom mid-call.
 */
export function routeAnchorKey(
  pickup: AddressCandidate | null,
  destination: AddressCandidate | null,
): string | null {
  if (!pickup || !destination) return null
  return `${pickup.lat},${pickup.lng}:${destination.lat},${destination.lng}`
}
