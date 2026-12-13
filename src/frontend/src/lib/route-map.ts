/**
 * Map-shaped decisions, kept out of the component so they can be tested without
 * a WebGL canvas.
 *
 * MapLibre is imperative: one map object is created once and then mutated. That
 * is deliberate — a map that is destroyed and rebuilt loses the customer's pan
 * and zoom, which is the single most un-map-like thing a map can do. Everything
 * here answers "given the state, what should the one map be showing".
 */

import type { AddressCandidate, DrivingRoute } from './types'

export interface MapPoint {
  lat: number
  lng: number
}

/** Hoàn Kiếm. Where the map looks before the customer has said anything. */
export const DEFAULT_CENTER: MapPoint = { lat: 21.0285, lng: 105.8542 }
export const DEFAULT_ZOOM = 12
/** Close enough to read street names when only one point is known. */
export const SINGLE_POINT_ZOOM = 15

export type CameraTarget =
  | { kind: 'default'; center: MapPoint; zoom: number }
  | { kind: 'point'; center: MapPoint; zoom: number }
  | { kind: 'bounds'; points: MapPoint[] }

/**
 * Where the camera belongs for the state we have.
 *
 * A route wins over its endpoints: fitting the two addresses alone can cut off
 * a road that loops around a river, which Hanoi's do.
 */
export function cameraTarget(
  pickup: AddressCandidate | null,
  destination: AddressCandidate | null,
  route: DrivingRoute | null,
): CameraTarget {
  if (route && route.points.length >= 2) {
    return { kind: 'bounds', points: route.points.map((point) => ({ ...point })) }
  }
  const known = [pickup, destination].filter((value): value is AddressCandidate => value !== null)
  if (known.length >= 2) {
    return { kind: 'bounds', points: known.map(({ lat, lng }) => ({ lat, lng })) }
  }
  if (known.length === 1) {
    const [only] = known
    return { kind: 'point', center: { lat: only.lat, lng: only.lng }, zoom: SINGLE_POINT_ZOOM }
  }
  return { kind: 'default', center: DEFAULT_CENTER, zoom: DEFAULT_ZOOM }
}

/**
 * Identity of a camera target.
 *
 * The camera moves when this changes and stays put when it does not, so a
 * republished snapshot — or a re-render for any other reason — never yanks the
 * view back from wherever the customer dragged it.
 */
export function cameraKey(target: CameraTarget): string {
  if (target.kind === 'bounds') {
    const first = target.points[0]
    const last = target.points[target.points.length - 1]
    return `bounds:${target.points.length}:${first.lat},${first.lng}:${last.lat},${last.lng}`
  }
  return `${target.kind}:${target.center.lat},${target.center.lng}:${target.zoom}`
}

/** GeoJSON for the route line, empty until a route exists. */
export function routeFeature(route: DrivingRoute | null): {
  type: 'Feature'
  properties: Record<string, never>
  geometry: { type: 'LineString'; coordinates: [number, number][] }
} {
  return {
    type: 'Feature',
    properties: {},
    geometry: {
      type: 'LineString',
      coordinates: route ? route.points.map((point) => [point.lng, point.lat]) : [],
    },
  }
}

/**
 * Dash pattern for the route line.
 *
 * A straight-line estimate is dashed so it cannot be read as a road; a resolved
 * route is solid. `[1, 0]` is MapLibre's way of spelling "no dashes".
 */
export function routeDashArray(route: DrivingRoute | null): [number, number] {
  return route?.status === 'OK' ? [1, 0] : [2, 2]
}
