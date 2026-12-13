import { useEffect, useRef, useState } from "react";
import type { MapPoint, RouteLine } from "./mapView";
import { straightLine } from "./mapView";
import { routeKey, type RoutePreviewFetcher } from "./routePreview";

/**
 * The line between pickup and dropoff. A dashed straight line shows immediately; it is swapped for the
 * road route when the backend answers. Routes are cached per coordinate pair, so tapping between
 * candidates does not refetch.
 */
export function useRoute(pickup: MapPoint | null, dropoff: MapPoint | null, fetchRoute?: RoutePreviewFetcher): RouteLine | null {
  const cache = useRef(new Map<string, RouteLine>());
  const [resolved, setResolved] = useState<{ key: string; route: RouteLine } | null>(null);
  const key = pickup && dropoff ? routeKey(pickup, dropoff) : null;

  useEffect(() => {
    if (!pickup || !dropoff || !key || !fetchRoute) return;
    const hit = cache.current.get(key);
    if (hit) {
      setResolved({ key, route: hit });
      return;
    }
    const controller = new AbortController();
    void fetchRoute(pickup, dropoff, controller.signal).then((route) => {
      if (!route || controller.signal.aborted) return;
      cache.current.set(key, route);
      setResolved({ key, route });
    });
    return () => controller.abort();
  }, [key, pickup, dropoff, fetchRoute]);

  if (!pickup || !dropoff || !key) return null;
  return resolved?.key === key ? resolved.route : straightLine(pickup, dropoff);
}
