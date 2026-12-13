import { describe, expect, it } from "vitest";
import { readCallContext } from "../lib/callContext";
import { DROPOFF, PICKUP, snapshot } from "@/features/assistant-widget/__tests__/fixtures";
import { handoff } from "./fixtures";

const withContext = (context: Record<string, unknown> | null) => handoff({ context_snapshot: context });

describe("readCallContext", () => {
  it("parses the snapshot and takes map points from the selected places", () => {
    const snap = snapshot({
      pickup: { selected: PICKUP, confirmed: true },
      dropoff: { selected: DROPOFF, confirmed: true },
    });
    const ctx = readCallContext(withContext({ snapshot: snap, transcript: [{ role: "customer", text: "xin chào" }] }));
    expect(ctx.snapshot?.session_id).toBe("ses_1");
    expect(ctx.pickup).toEqual({ lat: PICKUP.lat, lng: PICKUP.lng });
    expect(ctx.dropoff).toEqual({ lat: DROPOFF.lat, lng: DROPOFF.lng });
    expect(ctx.transcript).toHaveLength(1);
  });

  it("leaves the map empty for a masked place without coordinates", () => {
    const masked = { ...PICKUP, display_name: "Địa điểm đã xác nhận", address: "", lat: null, lng: null };
    const ctx = readCallContext(withContext({ snapshot: snapshot({ pickup: { selected: masked } }) }));
    expect(ctx.snapshot).not.toBeNull();
    expect(ctx.pickup).toBeNull();
  });

  it("survives a missing or malformed context instead of crashing the console", () => {
    for (const bad of [null, {}, { snapshot: { version: 1 }, transcript: "nope" }]) {
      const ctx = readCallContext(withContext(bad));
      expect(ctx.snapshot).toBeNull();
      expect(ctx.transcript).toEqual([]);
    }
  });
});
