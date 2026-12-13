import maplibregl, { type GeoJSONSource, type Map as MapLibreMap, type Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useMemo, useRef } from "react";
import {
  DEFAULT_CENTER,
  DEFAULT_ZOOM,
  cameraKey,
  cameraTarget,
  routeDashArray,
  routeFeature,
  type MapPoint,
  type RouteLine,
} from "../lib/mapView";
import type { MapTiles } from "../lib/tiles";

const ROUTE_SOURCE = "trip-route";
const ROUTE_LAYER = "trip-route-line";

type Props = {
  pickup: MapPoint | null;
  dropoff: MapPoint | null;
  route: RouteLine | null;
  tiles: MapTiles;
  className?: string;
};

function pin(color: string, label: string): HTMLElement {
  const element = document.createElement("div");
  element.setAttribute("role", "img");
  element.setAttribute("aria-label", label);
  element.style.cssText = `width:18px;height:18px;border-radius:9999px;background:${color};border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)`;
  return element;
}

function mapStyle(tiles: MapTiles) {
  return {
    version: 8 as const,
    sources: {
      basemap: {
        type: "raster" as const,
        tiles: tiles.tiles,
        tileSize: tiles.tileSize ?? 256,
        maxzoom: tiles.maxZoom ?? 19,
        attribution: tiles.attribution,
      },
    },
    layers: [{ id: "basemap", type: "raster" as const, source: "basemap" }],
  };
}

/**
 * One MapLibre map for the lifetime of the component. It is mutated, never rebuilt, so a republished
 * snapshot does not throw away the customer's pan and zoom; the camera only moves when its target changes.
 */
export function TripMap({ pickup, dropoff, route, tiles, className }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibreMap | null>(null);
  const ready = useRef(false);
  const markers = useRef<{ pickup?: Marker; dropoff?: Marker }>({});
  const lastCamera = useRef<string | null>(null);
  const latest = useRef({ route, pickup, dropoff });
  latest.current = { route, pickup, dropoff };

  const target = useMemo(() => cameraTarget(pickup, dropoff, route), [pickup, dropoff, route]);
  const key = cameraKey(target);

  useEffect(() => {
    if (!container.current) return;
    const instance = new maplibregl.Map({
      container: container.current,
      style: mapStyle(tiles),
      center: [DEFAULT_CENTER.lng, DEFAULT_CENTER.lat],
      zoom: DEFAULT_ZOOM,
      attributionControl: { compact: true },
    });
    instance.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    instance.on("load", () => {
      instance.addSource(ROUTE_SOURCE, { type: "geojson", data: routeFeature(latest.current.route) });
      instance.addLayer({
        id: ROUTE_LAYER,
        type: "line",
        source: ROUTE_SOURCE,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#2563eb",
          "line-width": 5,
          "line-dasharray": routeDashArray(latest.current.route),
        },
      });
      ready.current = true;
      // The route may have arrived while the style was loading.
      (instance.getSource(ROUTE_SOURCE) as GeoJSONSource | undefined)?.setData(routeFeature(latest.current.route));
    });
    map.current = instance;
    return () => {
      ready.current = false;
      markers.current.pickup?.remove();
      markers.current.dropoff?.remove();
      markers.current = {};
      lastCamera.current = null;
      instance.remove();
      map.current = null;
    };
    // The basemap is fixed for the life of the widget; changing tiles remounts the component.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const instance = map.current;
    if (!instance) return;
    for (const [name, point, color, label] of [
      ["pickup", pickup, "#16a34a", "Điểm đón"],
      ["dropoff", dropoff, "#dc2626", "Điểm đến"],
    ] as const) {
      const existing = markers.current[name];
      if (!point) {
        existing?.remove();
        markers.current[name] = undefined;
      } else if (existing) {
        existing.setLngLat([point.lng, point.lat]);
      } else {
        markers.current[name] = new maplibregl.Marker({ element: pin(color, label) })
          .setLngLat([point.lng, point.lat])
          .addTo(instance);
      }
    }
  }, [pickup, dropoff]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !ready.current) return;
    (instance.getSource(ROUTE_SOURCE) as GeoJSONSource | undefined)?.setData(routeFeature(route));
    instance.setPaintProperty(ROUTE_LAYER, "line-dasharray", routeDashArray(route));
  }, [route]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || lastCamera.current === key) return;
    lastCamera.current = key;
    if (target.kind === "bounds") {
      const bounds = new maplibregl.LngLatBounds();
      for (const point of target.points) bounds.extend([point.lng, point.lat]);
      instance.fitBounds(bounds, { padding: 56, maxZoom: 16, duration: 600 });
    } else {
      instance.easeTo({ center: [target.center.lng, target.center.lat], zoom: target.zoom, duration: 600 });
    }
  }, [key, target]);

  return <div ref={container} className={className ?? "h-64 w-full rounded-xl"} data-testid="trip-map" />;
}
