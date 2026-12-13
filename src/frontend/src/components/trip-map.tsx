import { useEffect, useRef, useState } from 'react'
import { Navigation, Route } from 'lucide-react'

import { api } from '@/api'
import { config } from '@/lib/config'
import {
  DEFAULT_CENTER,
  DEFAULT_ZOOM,
  cameraKey,
  cameraTarget,
  routeDashArray,
  routeFeature,
} from '@/lib/route-map'
import { formatRouteSummary, projectRoute, routeAnchorKey, routeCaption } from '@/lib/route-preview'
import type { AddressCandidate, DrivingRoute, SlotKind } from '@/lib/types'
import { cx } from '@/ui/primitives'

/**
 * The trip on a real map.
 *
 * Ported from v0's `RoutePreview` with the palette moved to Direction D and
 * the card chrome replaced by this design's frameless panel. The imperative
 * MapLibre lifecycle is unchanged and deliberately so — one map object created
 * on mount and mutated afterwards, because a map that is destroyed and rebuilt
 * loses the customer's pan and zoom.
 *
 * The prototype's `InteractiveMap` positioned two pins at hard-coded CSS
 * percentages over a drawn background. That is fine for a mockup and wrong
 * here: the coordinates are real, so the map is real.
 */

type MapLibreModule = typeof import('maplibre-gl')
type MapInstance = import('maplibre-gl').Map
type MarkerInstance = import('maplibre-gl').Marker

const ROUTE_SOURCE = 'driving-route'

const drivingRouteCache = new Map<string, Promise<DrivingRoute>>()

function cachedDrivingRoute(
  key: string,
  pickup: AddressCandidate,
  destination: AddressCandidate,
): Promise<DrivingRoute> {
  const existing = drivingRouteCache.get(key)
  if (existing) return existing
  const request = api()
    .getDrivingRoute(pickup, destination)
    .catch((error) => {
      drivingRouteCache.delete(key)
      throw error
    })
  drivingRouteCache.set(key, request)
  while (drivingRouteCache.size > 32) {
    const oldest = drivingRouteCache.keys().next().value
    if (oldest) drivingRouteCache.delete(oldest)
    else break
  }
  return request
}

/**
 * CARTO Voyager over OpenStreetMap data. Muted land and white roads leave the
 * route line as the brightest thing on screen. Both attributions are required
 * and MapLibre renders them in the corner control. Neither source is licensed
 * for production traffic — see ADR 0003 / 0007.
 */
const BASEMAP_STYLE = {
  version: 8 as const,
  sources: {
    basemap: {
      type: 'raster' as const,
      tiles: [
        'https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}@2x.png',
        'https://b.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}@2x.png',
        'https://c.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}@2x.png',
      ],
      tileSize: 256,
      attribution: '© OpenStreetMap contributors © CARTO',
    },
  },
  layers: [{ id: 'basemap', type: 'raster' as const, source: 'basemap' }],
}

// Green SM cyan for the pickup, deep ink for the destination — the same two
// roles the address cards use, so the map needs no legend to be read.
const MARKER_STYLE: Record<SlotKind, { label: string; background: string }> = {
  pickup: { label: 'Đón', background: '#1f7e7e' },
  destination: { label: 'Đến', background: '#08383a' },
}

const ROUTE_COLOR = '#1f7e7e'

function markerElement(kind: SlotKind): HTMLElement {
  const { label, background } = MARKER_STYLE[kind]
  const element = document.createElement('div')
  element.className = 'alosm-map-pin'
  element.style.cssText = [
    `background:${background}`,
    'color:#fff',
    "font:700 0.78rem/1 'Be Vietnam Pro',system-ui,sans-serif",
    'padding:6px 10px',
    'border-radius:999px 999px 999px 3px',
    'border:2px solid #fff',
    'box-shadow:0 2px 6px rgba(8,56,58,0.35)',
    'white-space:nowrap',
    'cursor:pointer',
  ].join(';')
  element.textContent = label
  element.setAttribute('aria-label', `${label} trên bản đồ`)
  return element
}

export function TripMap({
  pickup,
  destination,
  className = '',
}: {
  pickup: AddressCandidate | null
  destination: AddressCandidate | null
  className?: string
}) {
  const schematic = pickup && destination ? projectRoute(pickup, destination) : null
  const mapNode = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<MapInstance | null>(null)
  const libRef = useRef<MapLibreModule | null>(null)
  const markersRef = useRef<Partial<Record<SlotKind, MarkerInstance>>>({})
  const lastCameraRef = useRef<string | null>(null)
  const [mapReady, setMapReady] = useState(false)
  const [mapUnavailable, setMapUnavailable] = useState(false)
  const [route, setRoute] = useState<DrivingRoute | null>(null)
  const [routeError, setRouteError] = useState(false)
  const [routeAttempt, setRouteAttempt] = useState(0)
  const routeKey = routeAnchorKey(pickup, destination)

  // Primitives, not the candidate objects: the gateway republishes the whole
  // snapshot on every transition, so the objects are new even when the trip is
  // not. Depending on their identity would move the camera on every publish.
  const pickupLat = pickup?.lat ?? null
  const pickupLng = pickup?.lng ?? null
  const pickupLabel = pickup?.displayAddress ?? null
  const destinationLat = destination?.lat ?? null
  const destinationLng = destination?.lng ?? null
  const destinationLabel = destination?.displayAddress ?? null

  useEffect(() => {
    let cancelled = false
    setRoute(null)
    setRouteError(false)
    if (!pickup || !destination || !routeKey) return
    if (routeAttempt > 0) drivingRouteCache.delete(routeKey)
    void cachedDrivingRoute(routeKey, pickup, destination)
      .then((result) => !cancelled && setRoute(result))
      .catch(() => !cancelled && setRouteError(true))
    return () => {
      cancelled = true
    }
    // Keyed by the trip, not by the candidate objects — see the note above.
  }, [routeKey, routeAttempt])

  // Create the map exactly once. No data in the dependency list, by design.
  useEffect(() => {
    const container = mapNode.current
    if (!container) return
    let disposed = false
    void import('maplibre-gl')
      .then((maplibregl) => {
        if (disposed) return
        const useGoong = config.goongMapStyleUrl !== null
        let fellBack = false
        const map = new maplibregl.Map({
          container,
          style: config.goongMapStyleUrl ?? BASEMAP_STYLE,
          center: [DEFAULT_CENTER.lng, DEFAULT_CENTER.lat],
          zoom: DEFAULT_ZOOM,
          attributionControl: { compact: true },
        })
        libRef.current = maplibregl
        mapRef.current = map
        map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
        map.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: 'metric' }), 'bottom-left')

        const installRouteLayers = () => {
          if (map.getSource(ROUTE_SOURCE)) return
          map.addSource(ROUTE_SOURCE, { type: 'geojson', data: routeFeature(null) })
          // Two lines: a white casing under a coloured stroke, so the route
          // stays readable over both pale streets and dark parkland.
          map.addLayer({
            id: `${ROUTE_SOURCE}-outline`,
            type: 'line',
            source: ROUTE_SOURCE,
            layout: { 'line-cap': 'round', 'line-join': 'round' },
            paint: { 'line-color': '#ffffff', 'line-width': 8, 'line-opacity': 0.95 },
          })
          map.addLayer({
            id: ROUTE_SOURCE,
            type: 'line',
            source: ROUTE_SOURCE,
            layout: { 'line-cap': 'round', 'line-join': 'round' },
            paint: {
              'line-color': ROUTE_COLOR,
              'line-width': 5,
              'line-dasharray': routeDashArray(null),
            },
          })
        }

        map.on('error', () => {
          // Style/tile/network/quota failures happen asynchronously, outside
          // the import promise. One failover only.
          if (useGoong && !fellBack && !disposed) {
            fellBack = true
            setMapReady(false)
            map.setStyle(BASEMAP_STYLE)
          }
        })
        map.on('style.load', () => {
          if (!fellBack || disposed) return
          installRouteLayers()
          setMapReady(true)
        })
        map.on('load', () => {
          installRouteLayers()
          if (!disposed) setMapReady(true)
        })
      })
      .catch(() => {
        // No WebGL, or the chunk could not load. The schematic is still true.
        if (!disposed) setMapUnavailable(true)
      })

    return () => {
      disposed = true
      Object.values(markersRef.current).forEach((marker) => marker?.remove())
      markersRef.current = {}
      mapRef.current?.remove()
      mapRef.current = null
      lastCameraRef.current = null
      setMapReady(false)
    }
  }, [])

  // Push the current state into the one map: markers, the route line, camera.
  useEffect(() => {
    const map = mapRef.current
    const maplibregl = libRef.current
    if (!map || !maplibregl || !mapReady) return

    const place = (kind: SlotKind, lat: number | null, lng: number | null, label: string | null) => {
      const existing = markersRef.current[kind]
      if (lat === null || lng === null) {
        existing?.remove()
        delete markersRef.current[kind]
        return
      }
      // Position first, attach second. `Marker.addTo` immediately projects the
      // marker's `lngLat`, and MapLibre reads `.lng` off `undefined` if it was
      // never set — which takes the whole React tree down with it.
      const marker =
        existing ?? new maplibregl.Marker({ element: markerElement(kind), anchor: 'bottom' })
      marker.setLngLat([lng, lat])
      if (label) marker.setPopup(new maplibregl.Popup({ offset: 28 }).setText(label))
      if (!existing) marker.addTo(map)
      markersRef.current[kind] = marker
    }

    place('pickup', pickupLat, pickupLng, pickupLabel)
    place('destination', destinationLat, destinationLng, destinationLabel)

    const source = map.getSource(ROUTE_SOURCE) as
      | { setData: (data: ReturnType<typeof routeFeature>) => void }
      | undefined
    source?.setData(routeFeature(route))
    map.setPaintProperty(ROUTE_SOURCE, 'line-dasharray', routeDashArray(route))

    const target = cameraTarget(pickup, destination, route)
    const key = cameraKey(target)
    // Move only when the trip itself changed. Anything else fights the
    // customer for control of the view.
    if (key === lastCameraRef.current) return
    lastCameraRef.current = key
    if (target.kind === 'bounds') {
      const [first, ...rest] = target.points
      const bounds = rest.reduce(
        (box, point) => box.extend([point.lng, point.lat]),
        new maplibregl.LngLatBounds([first.lng, first.lat], [first.lng, first.lat]),
      )
      map.fitBounds(bounds, { padding: 56, maxZoom: 16, duration: 600 })
    } else {
      map.easeTo({
        center: [target.center.lng, target.center.lat],
        zoom: target.zoom,
        duration: 600,
      })
    }
    // The primitives above stand in for `pickup`/`destination`; see the note
    // at their declaration for why the objects themselves are not dependencies.
  }, [
    mapReady,
    route,
    pickupLat,
    pickupLng,
    pickupLabel,
    destinationLat,
    destinationLng,
    destinationLabel,
  ])

  const summary = route ? formatRouteSummary(route) : null
  const endpointsKnown = (pickup ? 1 : 0) + (destination ? 1 : 0)
  const caption = routeCaption(route, endpointsKnown)
  const endpoints =
    pickup && destination
      ? `từ ${pickup.displayAddress} đến ${destination.displayAddress}`
      : null

  return (
    <div
      className={cx(
        // `h-full` as well as `flex-1`: everything inside this box is
        // absolutely positioned, so in a parent that is *not* a flex column it
        // has no content to derive a height from and collapses to zero. That
        // is exactly what happened on the receipt and takeover screens, where
        // the wrapper is a plain `div` with a fixed height — the map was
        // mounted, sized 0px, and looked like a missing feature. In a flex
        // column `flex-basis` still wins, so this changes nothing there.
        'relative h-full min-h-0 flex-1 overflow-hidden rounded-2xl border border-[#b9dcdc] bg-[#e8f4f4]',
        className,
      )}
      {...(mapUnavailable
        ? {
            role: 'img',
            'aria-label': endpoints
              ? `Sơ đồ minh hoạ ${endpoints}`
              : 'Sơ đồ hành trình đang chờ đủ điểm đón và điểm đến',
          }
        : {})}
    >
      {mapUnavailable && (
        <>
          <svg
            className="absolute inset-0 h-full w-full"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            aria-hidden
          >
            <defs>
              <pattern id="alosm-grid" width="12" height="12" patternUnits="userSpaceOnUse">
                <path d="M 12 0 L 0 0 0 12" fill="none" stroke="#d3e9e9" strokeWidth="0.35" />
              </pattern>
            </defs>
            <rect width="100%" height="100%" fill="url(#alosm-grid)" />
            <path
              d="M -5 24 C 18 14 30 36 52 24 S 84 18 105 8"
              fill="none"
              stroke="#b9dcdc"
              strokeWidth="1.2"
            />
            <path
              d="M 8 105 C 20 78 43 82 48 58 S 76 38 96 -5"
              fill="none"
              stroke="#b9dcdc"
              strokeWidth="1.4"
            />
            {schematic && (
              <>
                <path
                  d={`M ${schematic.pickup.x} ${schematic.pickup.y} Q 50 42 ${schematic.destination.x} ${schematic.destination.y}`}
                  fill="none"
                  stroke="white"
                  strokeWidth="4.5"
                  strokeLinecap="round"
                />
                <path
                  d={`M ${schematic.pickup.x} ${schematic.pickup.y} Q 50 42 ${schematic.destination.x} ${schematic.destination.y}`}
                  fill="none"
                  stroke={ROUTE_COLOR}
                  strokeWidth="2.3"
                  strokeLinecap="round"
                  strokeDasharray="4 3"
                />
              </>
            )}
          </svg>
          {schematic && (
            <>
              <SchematicPin point={schematic.pickup} kind="pickup" />
              <SchematicPin point={schematic.destination} kind="destination" />
            </>
          )}
        </>
      )}

      <p className="sr-only">
        {caption} {endpoints ? `Hành trình ${endpoints}.` : ''}
        {summary ? ` ${summary}.` : ''}
      </p>

      {/*
        The positioning lives on this wrapper, never on the element MapLibre is
        given. MapLibre stamps `maplibregl-map` on its container and its
        unlayered stylesheet sets `position: relative` there — which beats
        Tailwind's `absolute` in `@layer utilities` no matter the import order.
        The element would then collapse to zero height around a working map.
      */}
      <div className={cx('absolute inset-0', mapUnavailable && 'hidden')}>
        <div ref={mapNode} className="h-full w-full" />
      </div>

      {/*
        The route strip.

        The prototype floats a white pill along the bottom edge of the map
        reading «7,2 km · Thời gian di chuyển ~19 phút · Tuyến đường tối ưu AI».
        Two of those three are real and stay; the third is a marketing claim
        with no field behind it, so this prints what the provider actually
        said about the line it drew — a road route, or a straight line between
        two coordinates. `routeCaption` already distinguishes them.
      */}
      <div className="pointer-events-none absolute right-3 bottom-3 left-3 z-10 flex justify-center">
        <div className="pointer-events-auto flex max-w-full flex-wrap items-center gap-x-2.5 gap-y-1 rounded-xl border border-[#d3e9e9] bg-white/95 px-3.5 py-2 shadow-[0_4px_16px_rgba(8,56,58,0.14)] backdrop-blur-sm">
          <span className="inline-flex items-center gap-1.5 text-[0.8rem] font-bold text-[#08383a]">
            <Route size={13} className="flex-none text-[#186a6a]" />
            {summary ?? 'Chưa có tuyến'}
          </span>
          <span aria-hidden className="h-3 w-px bg-[#d3e9e9]" />
          <span
            className={cx(
              'inline-flex items-center gap-1.5 text-[0.78rem] font-semibold',
              route?.status === 'OK'
                ? 'text-[#106b45]'
                : route
                  ? 'text-[#9c5a00]'
                  : 'text-[#456669]',
            )}
          >
            <Navigation size={12} className="flex-none" />
            {caption}
          </span>
        </div>
      </div>

      {routeError && (
        <div className="absolute top-3 left-1/2 z-10 flex -translate-x-1/2 items-center gap-2 rounded-lg bg-white/95 px-3 py-1.5 text-xs font-semibold text-[#c0332a] shadow">
          <span>Chưa tải được tuyến ô tô.</span>
          <button
            type="button"
            className="shrink-0 cursor-pointer font-extrabold text-[#186a6a] underline underline-offset-2"
            onClick={() => setRouteAttempt((value) => value + 1)}
          >
            Thử lại
          </button>
        </div>
      )}
    </div>
  )
}

function SchematicPin({ point, kind }: { point: { x: number; y: number }; kind: SlotKind }) {
  const { label, background } = MARKER_STYLE[kind]
  return (
    <div
      className="absolute -translate-x-1/2 -translate-y-1/2"
      style={{ left: `${point.x}%`, top: `${point.y}%` }}
    >
      <span
        className="inline-flex items-center rounded-full border-2 border-white px-2.5 py-1 text-[0.78rem] font-bold text-white shadow-md"
        style={{ background }}
      >
        {label}
      </span>
    </div>
  )
}
