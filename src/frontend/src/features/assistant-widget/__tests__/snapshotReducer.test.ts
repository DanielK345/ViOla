import { describe, expect, it } from "vitest";
import { parseSnapshot } from "../contracts/snapshot";
import { initialSnapshotState, snapshotReducer } from "../state/snapshotReducer";
import { snapshot } from "./fixtures";

const apply = (state = initialSnapshotState, ...events: Parameters<typeof snapshotReducer>[1][]) =>
  events.reduce(snapshotReducer, state);

describe("snapshotReducer", () => {
  it("keeps the first snapshot and binds to its session", () => {
    const state = apply(undefined, { type: "snapshot", snapshot: snapshot({ revision: 3 }) });
    expect(state.snapshot?.revision).toBe(3);
    expect(state.sessionId).toBe("ses_1");
  });

  it("moves forward only: stale or replayed revisions are ignored", () => {
    const newer = snapshot({ revision: 5, status: "QUOTED" });
    const state = apply(
      undefined,
      { type: "snapshot", snapshot: newer },
      { type: "snapshot", snapshot: snapshot({ revision: 4, status: "COLLECTING" }) },
      { type: "snapshot", snapshot: snapshot({ revision: 5, status: "IDLE" }) },
    );
    expect(state.snapshot).toBe(newer);
  });

  it("accepts a higher revision", () => {
    const state = apply(
      undefined,
      { type: "snapshot", snapshot: snapshot({ revision: 1 }) },
      { type: "snapshot", snapshot: snapshot({ revision: 2, status: "COLLECTING" }) },
    );
    expect(state.snapshot?.status).toBe("COLLECTING");
  });

  it("drops snapshots from a session the widget is not bound to", () => {
    const state = apply(
      undefined,
      { type: "session", sessionId: "ses_new" },
      { type: "snapshot", snapshot: snapshot({ session_id: "ses_old", revision: 9 }) },
    );
    expect(state.snapshot).toBeNull();
  });

  it("clears the previous session's snapshot when the session changes", () => {
    const state = apply(
      undefined,
      { type: "snapshot", snapshot: snapshot({ revision: 7 }) },
      { type: "session", sessionId: "ses_2" },
      { type: "snapshot", snapshot: snapshot({ session_id: "ses_2", revision: 1 }) },
    );
    expect(state.snapshot?.session_id).toBe("ses_2");
    expect(state.snapshot?.revision).toBe(1);
  });

  it("keeps state identity when rebinding to the same session", () => {
    const bound = apply(undefined, { type: "session", sessionId: "ses_1" });
    expect(snapshotReducer(bound, { type: "session", sessionId: "ses_1" })).toBe(bound);
  });
});

describe("parseSnapshot", () => {
  const encode = (value: unknown) => new TextEncoder().encode(JSON.stringify(value));

  it("fills defaults for a minimal payload", () => {
    const parsed = parseSnapshot(encode({ session_id: "ses_1", revision: 0 }));
    expect(parsed).toMatchObject({ status: "IDLE", pickup: { candidates: [], confirmed: false }, recovered: false });
  });

  it("rejects malformed json, unknown fields and a wrong version", () => {
    expect(parseSnapshot("{not json")).toBeNull();
    expect(parseSnapshot(encode({ session_id: "ses_1", revision: 1, surprise: true }))).toBeNull();
    expect(parseSnapshot(encode({ session_id: "ses_1", revision: 1, version: 1 }))).toBeNull();
    expect(parseSnapshot(encode({ session_id: "ses_1", revision: -1 }))).toBeNull();
  });

  it("rejects coordinates outside the valid range", () => {
    const place = { place_id: "p", display_name: "x", address: "x", provider: "goong", lat: 95, lng: 0 };
    expect(parseSnapshot(encode({ session_id: "s", revision: 1, pickup: { candidates: [place] } }))).toBeNull();
  });
});
