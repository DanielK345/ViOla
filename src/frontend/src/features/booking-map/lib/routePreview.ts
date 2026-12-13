import { straightLine, type MapPoint, type RouteLine } from "./mapView";

export type RoutePreviewFetcher = (pickup: MapPoint, dropoff: MapPoint, signal: AbortSignal) => Promise<RouteLine | null>;

type PreviewBody = {
  geometry?: { type?: string; coordinates?: unknown } | null;
  distance_meters?: number;
  duration_seconds?: number;
};

/** GeoJSON LineString [lng, lat] pairs -> points. Anything malformed yields null, not a half-drawn line. */
export function pointsFromGeometry(geometry: PreviewBody["geometry"]): MapPoint[] | null {
  if (!geometry || geometry.type !== "LineString" || !Array.isArray(geometry.coordinates)) return null;
  const points: MapPoint[] = [];
  for (const pair of geometry.coordinates) {
    if (!Array.isArray(pair) || pair.length < 2) return null;
    const [lng, lat] = pair;
    if (typeof lat !== "number" || typeof lng !== "number" || !Number.isFinite(lat) || !Number.isFinite(lng)) return null;
    points.push({ lat, lng });
  }
  return points.length >= 2 ? points : null;
}

export function routeFromBody(body: PreviewBody): RouteLine | null {
  const points = pointsFromGeometry(body.geometry);
  if (!points) return null;
  return {
    status: "OK",
    points,
    distanceMeters: typeof body.distance_meters === "number" ? body.distance_meters : 0,
    durationSeconds: typeof body.duration_seconds === "number" ? body.duration_seconds : 0,
  };
}

/** Fetcher for `POST /api/v1/routes/preview`. Returns null on any failure so the map falls back to a dashed line. */
export function createRoutePreviewFetcher(options: {
  apiBaseUrl: string;
  sessionId: string;
  getAccessToken: () => string | null;
  fetchImpl?: typeof fetch;
}): RoutePreviewFetcher {
  const doFetch = options.fetchImpl ?? fetch;
  return async (pickup, dropoff, signal) => {
    const token = options.getAccessToken();
    if (!token) return null;
    try {
      const response = await doFetch(`${options.apiBaseUrl}/api/v1/routes/preview`, {
        method: "POST",
        signal,
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ session_id: options.sessionId, pickup, destination: dropoff }),
      });
      if (!response.ok) return null;
      return routeFromBody((await response.json()) as PreviewBody);
    } catch {
      return null;
    }
  };
}

export function routeKey(a: MapPoint, b: MapPoint): string {
  return `${a.lat.toFixed(5)},${a.lng.toFixed(5)}>${b.lat.toFixed(5)},${b.lng.toFixed(5)}`;
}

export { straightLine };
