import { describe, expect, it, vi } from "vitest";
import { formatDistance, formatEta, formatMoney, formatPickupTime, formatRouteSummary } from "../lib/format";
import {
  DEFAULT_CENTER,
  SINGLE_POINT_ZOOM,
  cameraKey,
  cameraTarget,
  pointOf,
  routeDashArray,
  routeFeature,
  straightLine,
} from "../lib/mapView";
import { createRoutePreviewFetcher, pointsFromGeometry, routeFromBody, routeKey } from "../lib/routePreview";

const A = { lat: 21.0285, lng: 105.8542 };
const B = { lat: 21.2187, lng: 105.8042 };

describe("pointOf", () => {
  it("returns null without coordinates so the legacy gazetteer never puts a pin at 0,0", () => {
    expect(pointOf(null)).toBeNull();
    expect(pointOf({ lat: null, lng: 1 })).toBeNull();
    expect(pointOf({ lat: 1 })).toBeNull();
    expect(pointOf({ lat: Number.NaN, lng: 1 })).toBeNull();
    expect(pointOf({ lat: 0, lng: 0 })).toEqual({ lat: 0, lng: 0 });
  });
});

describe("cameraTarget", () => {
  it("looks at Hoàn Kiếm before anything is known", () => {
    expect(cameraTarget(null, null, null)).toMatchObject({ kind: "default", center: DEFAULT_CENTER });
  });

  it("zooms to a single known point", () => {
    expect(cameraTarget(A, null, null)).toEqual({ kind: "point", center: A, zoom: SINGLE_POINT_ZOOM });
    expect(cameraTarget(null, B, null)).toMatchObject({ kind: "point", center: B });
  });

  it("fits both endpoints, and prefers the route when there is one", () => {
    expect(cameraTarget(A, B, null)).toEqual({ kind: "bounds", points: [A, B] });
    const mid = { lat: 21.1, lng: 105.9 };
    const route = { status: "OK" as const, points: [A, mid, B], distanceMeters: 1, durationSeconds: 1 };
    expect(cameraTarget(A, B, route)).toEqual({ kind: "bounds", points: [A, mid, B] });
  });

  it("keeps the same key for an unchanged target and changes it when the target moves", () => {
    expect(cameraKey(cameraTarget(A, B, null))).toBe(cameraKey(cameraTarget({ ...A }, { ...B }, null)));
    expect(cameraKey(cameraTarget(A, B, null))).not.toBe(cameraKey(cameraTarget(A, { lat: 21.3, lng: 105.8 }, null)));
  });
});

describe("route drawing", () => {
  it("emits [lng, lat] and an empty line without a route", () => {
    expect(routeFeature(straightLine(A, B)).geometry.coordinates).toEqual([
      [A.lng, A.lat],
      [B.lng, B.lat],
    ]);
    expect(routeFeature(null).geometry.coordinates).toEqual([]);
  });

  it("dashes an estimate and draws a resolved road solid", () => {
    expect(routeDashArray(straightLine(A, B))).toEqual([2, 2]);
    expect(routeDashArray({ ...straightLine(A, B), status: "OK" })).toEqual([1, 0]);
    expect(routeDashArray(null)).toEqual([2, 2]);
  });
});

describe("route preview decoding", () => {
  const geometry = { type: "LineString", coordinates: [[105.85, 21.02], [105.8, 21.2]] };

  it("reads GeoJSON [lng, lat] into points", () => {
    expect(pointsFromGeometry(geometry)).toEqual([
      { lat: 21.02, lng: 105.85 },
      { lat: 21.2, lng: 105.8 },
    ]);
  });

  it("refuses malformed geometry instead of drawing half a line", () => {
    expect(pointsFromGeometry(null)).toBeNull();
    expect(pointsFromGeometry({ type: "Point", coordinates: [1, 2] })).toBeNull();
    expect(pointsFromGeometry({ type: "LineString", coordinates: [[1, 2]] })).toBeNull();
    expect(pointsFromGeometry({ type: "LineString", coordinates: [[1, 2], ["x", 2]] })).toBeNull();
  });

  it("marks a decoded route OK and keeps unknown duration at zero", () => {
    expect(routeFromBody({ geometry, distance_meters: 5200 })).toMatchObject({
      status: "OK",
      distanceMeters: 5200,
      durationSeconds: 0,
    });
  });

  it("keys coordinates with fixed precision", () => {
    expect(routeKey(A, B)).toBe(routeKey({ ...A }, { ...B }));
  });
});

describe("createRoutePreviewFetcher", () => {
  const make = (fetchImpl: typeof fetch, token: string | null = "tok") =>
    createRoutePreviewFetcher({ apiBaseUrl: "https://api.test", sessionId: "ses_1", getAccessToken: () => token, fetchImpl });
  const controller = new AbortController();

  it("posts coordinates with the session and bearer token", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ geometry: { type: "LineString", coordinates: [[1, 2], [3, 4]] }, distance_meters: 10, duration_seconds: 60 })),
    );
    const route = await make(fetchImpl as unknown as typeof fetch)(A, B, controller.signal);

    expect(route?.status).toBe("OK");
    const [url, init] = fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.test/api/v1/routes/preview");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(JSON.parse(init.body as string)).toEqual({ session_id: "ses_1", pickup: A, destination: B });
  });

  it("returns null on a refusal, a network error or a missing token, so the map falls back to a dashed line", async () => {
    expect(await make(vi.fn().mockResolvedValue(new Response("{}", { status: 422 })) as unknown as typeof fetch)(A, B, controller.signal)).toBeNull();
    expect(await make(vi.fn().mockRejectedValue(new Error("offline")) as unknown as typeof fetch)(A, B, controller.signal)).toBeNull();
    const unused = vi.fn();
    expect(await make(unused as unknown as typeof fetch, null)(A, B, controller.signal)).toBeNull();
    expect(unused).not.toHaveBeenCalled();
  });
});

describe("format", () => {
  it("formats money, distance and ETA the way Vietnamese riders read them", () => {
    expect(formatMoney(85000, "VND")).toBe("85.000 ₫");
    expect(formatMoney(12, "USD")).toBe("12 USD");
    expect(formatDistance(5.24)).toBe("5,2 km");
    expect(formatEta(0)).toBe("dưới 1 phút");
    expect(formatEta(12)).toBe("12 phút");
    expect(formatEta(125)).toBe("2 giờ 5 phút");
    expect(formatEta(120)).toBe("2 giờ");
  });

  it("never invents a duration for a route that has none", () => {
    expect(formatRouteSummary({ distanceMeters: 5200, durationSeconds: 0 })).toBe("5,2 km");
    expect(formatRouteSummary({ distanceMeters: 0, durationSeconds: 0 })).toBeNull();
    expect(formatRouteSummary({ distanceMeters: 5200, durationSeconds: 900 })).toBe("5,2 km · 15 phút");
  });

  it("shows pickup time in Vietnam time and rejects junk", () => {
    expect(formatPickupTime("2026-12-12T08:30:00+07:00")).toContain("08:30");
    expect(formatPickupTime("2026-12-12T01:30:00Z")).toContain("08:30");
    expect(formatPickupTime("nonsense")).toBeNull();
    expect(formatPickupTime(null)).toBeNull();
  });
});
