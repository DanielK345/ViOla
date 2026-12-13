/**
 * Map-shaped decisions, kept out of the component so they run without a WebGL canvas.
 * MapLibre is imperative: one map object is created once and then mutated, so the
 * customer's pan and zoom survive a republished snapshot. Ported from ViOla's route-map.
 */

export interface MapPoint {
  lat: number;
  lng: number;
}

export type PlaceLike = { lat?: number | null; lng?: number | null };

/** Hoàn Kiếm: where the map looks before the customer has said anything. */
export const DEFAULT_CENTER: MapPoint = { lat: 21.0285, lng: 105.8542 };
export const DEFAULT_ZOOM = 12;
/** Close enough to read street names when only one point is known. */
export const SINGLE_POINT_ZOOM = 15;

export type CameraTarget =
  | { kind: "default"; center: MapPoint; zoom: number }
  | { kind: "point"; center: MapPoint; zoom: number }
  | { kind: "bounds"; points: MapPoint[] };

export type RouteLine = {
  /** `OK` is a road route from the routing provider; `ESTIMATED` is a straight line. */
  status: "OK" | "ESTIMATED";
  points: MapPoint[];
  distanceMeters: number;
  durationSeconds: number;
};

/** A place with usable coordinates, or null. The legacy gazetteer has none. */
export function pointOf(place: PlaceLike | null | undefined): MapPoint | null {
  if (!place || place.lat == null || place.lng == null) return null;
  if (!Number.isFinite(place.lat) || !Number.isFinite(place.lng)) return null;
  return { lat: place.lat, lng: place.lng };
}

/** A route beats its endpoints: fitting two addresses alone can cut off a road that loops around a lake. */
export function cameraTarget(pickup: MapPoint | null, dropoff: MapPoint | null, route: RouteLine | null): CameraTarget {
  if (route && route.points.length >= 2) return { kind: "bounds", points: route.points.map((p) => ({ ...p })) };
  const known = [pickup, dropoff].filter((p): p is MapPoint => p !== null);
  if (known.length >= 2) return { kind: "bounds", points: known.map((p) => ({ ...p })) };
  if (known.length === 1) return { kind: "point", center: { ...known[0] }, zoom: SINGLE_POINT_ZOOM };
  return { kind: "default", center: DEFAULT_CENTER, zoom: DEFAULT_ZOOM };
}

/** The camera moves when this changes and stays put when it does not. */
export function cameraKey(target: CameraTarget): string {
  if (target.kind === "bounds") {
    const first = target.points[0];
    const last = target.points[target.points.length - 1];
    return `bounds:${target.points.length}:${first.lat},${first.lng}:${last.lat},${last.lng}`;
  }
  return `${target.kind}:${target.center.lat},${target.center.lng}:${target.zoom}`;
}

export function routeFeature(route: RouteLine | null) {
  return {
    type: "Feature" as const,
    properties: {},
    geometry: {
      type: "LineString" as const,
      coordinates: route ? route.points.map((p): [number, number] => [p.lng, p.lat]) : [],
    },
  };
}

/** Dashed for a straight-line estimate so it cannot be read as a road; solid once a route resolved. */
export function routeDashArray(route: RouteLine | null): [number, number] {
  return route?.status === "OK" ? [1, 0] : [2, 2];
}

/** Straight line between the two points, marked ESTIMATED. Used until (or instead of) a real route. */
export function straightLine(a: MapPoint, b: MapPoint): RouteLine {
  return { status: "ESTIMATED", points: [a, b], distanceMeters: 0, durationSeconds: 0 };
}
