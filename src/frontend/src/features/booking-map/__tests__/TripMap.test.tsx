import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const created: Array<Record<string, ReturnType<typeof vi.fn>>> = [];
const markerInstances: Array<Record<string, ReturnType<typeof vi.fn>>> = [];

vi.mock("maplibre-gl/dist/maplibre-gl.css", () => ({}));
vi.mock("maplibre-gl", () => {
  class MapMock {
    handlers: Record<string, () => void> = {};
    source = { setData: vi.fn() };
    addControl = vi.fn();
    addSource = vi.fn();
    addLayer = vi.fn();
    getSource = vi.fn(() => this.source);
    setPaintProperty = vi.fn();
    fitBounds = vi.fn();
    easeTo = vi.fn();
    remove = vi.fn();
    constructor() {
      created.push(this as unknown as Record<string, ReturnType<typeof vi.fn>>);
    }
    on(event: string, handler: () => void) {
      this.handlers[event] = handler;
    }
  }
  class MarkerMock {
    setLngLat = vi.fn(() => this);
    addTo = vi.fn(() => this);
    remove = vi.fn();
    constructor() {
      markerInstances.push(this as unknown as Record<string, ReturnType<typeof vi.fn>>);
    }
  }
  class BoundsMock {
    extend = vi.fn(() => this);
  }
  class NavMock {}
  return { default: { Map: MapMock, Marker: MarkerMock, LngLatBounds: BoundsMock, NavigationControl: NavMock } };
});

import { TripMap } from "../components/TripMap";
import { DEV_TILES } from "../lib/tiles";

const A = { lat: 21.0285, lng: 105.8542 };
const B = { lat: 21.2187, lng: 105.8042 };
const line = (status: "OK" | "ESTIMATED") => ({ status, points: [A, B], distanceMeters: 1, durationSeconds: 1 });

const mapOf = () => created[0] as unknown as {
  handlers: Record<string, () => void>;
  source: { setData: ReturnType<typeof vi.fn> };
  fitBounds: ReturnType<typeof vi.fn>;
  easeTo: ReturnType<typeof vi.fn>;
  remove: ReturnType<typeof vi.fn>;
  addLayer: ReturnType<typeof vi.fn>;
  setPaintProperty: ReturnType<typeof vi.fn>;
};

beforeEach(() => {
  created.length = 0;
  markerInstances.length = 0;
});

describe("TripMap", () => {
  it("builds one map and keeps it across re-renders", () => {
    const { rerender } = render(<TripMap pickup={A} dropoff={null} route={null} tiles={DEV_TILES} />);
    rerender(<TripMap pickup={A} dropoff={B} route={line("ESTIMATED")} tiles={DEV_TILES} />);
    rerender(<TripMap pickup={A} dropoff={B} route={line("OK")} tiles={DEV_TILES} />);
    expect(created).toHaveLength(1);
  });

  it("adds the route layer on load and swaps the line when a road route arrives", () => {
    const { rerender } = render(<TripMap pickup={A} dropoff={B} route={line("ESTIMATED")} tiles={DEV_TILES} />);
    mapOf().handlers.load();
    expect(mapOf().addLayer).toHaveBeenCalledOnce();

    rerender(<TripMap pickup={A} dropoff={B} route={line("OK")} tiles={DEV_TILES} />);
    expect(mapOf().setPaintProperty).toHaveBeenLastCalledWith("trip-route-line", "line-dasharray", [1, 0]);
    expect(mapOf().source.setData).toHaveBeenCalled();
  });

  it("does not yank the camera when the same target is republished", () => {
    const { rerender } = render(<TripMap pickup={A} dropoff={B} route={null} tiles={DEV_TILES} />);
    expect(mapOf().fitBounds).toHaveBeenCalledTimes(1);
    rerender(<TripMap pickup={{ ...A }} dropoff={{ ...B }} route={null} tiles={DEV_TILES} />);
    expect(mapOf().fitBounds).toHaveBeenCalledTimes(1);
  });

  it("flies to a lone point, and places no marker for a missing one", () => {
    render(<TripMap pickup={A} dropoff={null} route={null} tiles={DEV_TILES} />);
    expect(mapOf().easeTo).toHaveBeenCalledTimes(1);
    expect(markerInstances).toHaveLength(1);
  });

  it("removes the map on unmount", () => {
    const { unmount } = render(<TripMap pickup={A} dropoff={B} route={null} tiles={DEV_TILES} />);
    unmount();
    expect(mapOf().remove).toHaveBeenCalledOnce();
  });
});
