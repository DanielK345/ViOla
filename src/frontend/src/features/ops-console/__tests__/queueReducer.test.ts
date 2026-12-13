import { describe, expect, it } from "vitest";
import { initialQueueState, myCall, queueReducer, sortedQueue } from "../state/queueReducer";
import { toAction } from "../state/useHandoffQueue";
import { handoff, queueSnapshot } from "./fixtures";

const seeded = (...entries: ReturnType<typeof handoff>[]) =>
  queueReducer(initialQueueState, { type: "snapshot", snapshot: queueSnapshot(entries) });

describe("queueReducer", () => {
  it("a snapshot replaces everything, so a call that vanished is gone", () => {
    const first = seeded(handoff({ handoff_id: "h1" }), handoff({ handoff_id: "h2" }));
    const next = queueReducer(first, { type: "snapshot", snapshot: queueSnapshot([handoff({ handoff_id: "h2" })]) });
    expect(Object.keys(next.entries)).toEqual(["h2"]);
    expect(next.live).toBe(true);
  });

  it("never rolls a call backwards on a re-delivered update", () => {
    const state = seeded(handoff({ status: "connected", operator_id: "op_a" }));
    const next = queueReducer(state, { type: "entry", entry: handoff({ status: "pending" }) });
    expect(next).toBe(state);
  });

  it("does let a released call return to pending when the operator is cleared", () => {
    const state = seeded(handoff({ status: "accepted", operator_id: "op_a" }));
    const next = queueReducer(state, { type: "entry", entry: handoff({ status: "pending", operator_id: null }) });
    expect(next.entries.h1.status).toBe("pending");
  });

  it("marks the list stale on disconnect and presence updates break state", () => {
    const state = queueReducer(seeded(handoff()), { type: "disconnected" });
    expect(state.live).toBe(false);
    const next = queueReducer(state, {
      type: "presence",
      availability: { operators_on_duty: 2, operators_available: 1, operators_on_break: 1 },
      onBreak: true,
    });
    expect(next.me).toMatchObject({ operator_id: "op_a", on_break: true });
    expect(next.availability.operators_on_break).toBe(1);
  });

  it("orders open calls by priority then age, and keeps closed ones apart", () => {
    const state = seeded(
      handoff({ handoff_id: "old", priority: 5, created_at: "2026-12-12T08:00:00Z" }),
      handoff({ handoff_id: "new", priority: 5, created_at: "2026-12-12T09:00:00Z" }),
      handoff({ handoff_id: "urgent", priority: 9, created_at: "2026-12-12T10:00:00Z" }),
      handoff({ handoff_id: "done", status: "resolved", resolved_at: "2026-12-12T07:00:00Z" }),
    );
    const { open, closed } = sortedQueue(state);
    expect(open.map((e) => e.handoff_id)).toEqual(["urgent", "old", "new"]);
    expect(closed.map((e) => e.handoff_id)).toEqual(["done"]);
  });

  it("finds the call this operator holds and ignores other operators' calls", () => {
    const state = seeded(
      handoff({ handoff_id: "theirs", status: "connected", operator_id: "op_b" }),
      handoff({ handoff_id: "mine", status: "accepted", operator_id: "op_a" }),
    );
    expect(myCall(state)?.handoff_id).toBe("mine");
    expect(myCall(initialQueueState)).toBeNull();
  });
});

describe("toAction", () => {
  it("maps the three stream events and drops anything malformed", () => {
    const snap = queueSnapshot([handoff()]);
    expect(toAction({ event: "snapshot", data: JSON.stringify(snap) })?.type).toBe("snapshot");
    expect(toAction({ event: "queue.updated", data: JSON.stringify({ entry: handoff() }) })?.type).toBe("entry");
    expect(toAction({ event: "presence", data: JSON.stringify({ availability: snap.availability, me: { on_break: true } }) })).toMatchObject({
      type: "presence",
      onBreak: true,
    });
    expect(toAction({ event: "snapshot", data: "{not json" })).toBeNull();
    expect(toAction({ event: "snapshot", data: "{}" })).toBeNull();
    expect(toAction({ event: "mystery", data: "{}" })).toBeNull();
  });
});
