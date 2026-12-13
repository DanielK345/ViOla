import type { Availability, HandoffRecord, QueueSnapshot } from "../api";

export type QueueState = {
  entries: Record<string, HandoffRecord>;
  availability: Availability;
  me: { operator_id: string | null; on_break: boolean };
  /** True once a full snapshot arrived on the current connection. Until then the list may be stale. */
  live: boolean;
};

export const initialQueueState: QueueState = {
  entries: {},
  availability: { operators_on_duty: 0, operators_available: 0, operators_on_break: 0 },
  me: { operator_id: null, on_break: false },
  live: false,
};

export type QueueAction =
  | { type: "snapshot"; snapshot: QueueSnapshot }
  | { type: "entry"; entry: HandoffRecord }
  | { type: "presence"; availability: Availability; onBreak: boolean }
  | { type: "disconnected" };

/** A re-delivered entry must never roll a call back: statuses only move forward. */
const RANK: Record<HandoffRecord["status"], number> = { pending: 0, accepted: 1, connected: 2, failed: 3, resolved: 3 };

function newer(current: HandoffRecord | undefined, incoming: HandoffRecord): HandoffRecord {
  if (!current) return incoming;
  // A released call goes accepted -> pending on purpose; the backend clears the operator when it does.
  const released = current.status === "accepted" && incoming.status === "pending" && !incoming.operator_id;
  if (RANK[incoming.status] < RANK[current.status] && !released) return current;
  return incoming;
}

export function queueReducer(state: QueueState, action: QueueAction): QueueState {
  switch (action.type) {
    case "snapshot": {
      // The snapshot is the truth: anything missing from it is gone, so replace instead of merging.
      const entries: Record<string, HandoffRecord> = {};
      for (const entry of action.snapshot.entries) entries[entry.handoff_id] = entry;
      return { entries, availability: action.snapshot.availability, me: action.snapshot.me, live: true };
    }
    case "entry": {
      const next = newer(state.entries[action.entry.handoff_id], action.entry);
      if (next === state.entries[action.entry.handoff_id]) return state;
      return { ...state, entries: { ...state.entries, [action.entry.handoff_id]: next } };
    }
    case "presence":
      return {
        ...state,
        availability: action.availability,
        me: { ...state.me, on_break: action.onBreak },
      };
    case "disconnected":
      return state.live ? { ...state, live: false } : state;
  }
}

const OPEN: ReadonlySet<string> = new Set(["pending", "accepted", "connected"]);

export const isOpen = (entry: HandoffRecord): boolean => OPEN.has(entry.status);

/** Highest priority first, then oldest first: whoever has waited longest is next. Closed calls trail. */
export function sortedQueue(state: QueueState): { open: HandoffRecord[]; closed: HandoffRecord[] } {
  const all = Object.values(state.entries);
  const open = all
    .filter(isOpen)
    .sort((a, b) => b.priority - a.priority || a.created_at.localeCompare(b.created_at));
  const closed = all
    .filter((entry) => !isOpen(entry))
    .sort((a, b) => (b.resolved_at ?? b.created_at).localeCompare(a.resolved_at ?? a.created_at));
  return { open, closed };
}

/** The call this operator is holding, if any. The backend allows at most one. */
export function myCall(state: QueueState): HandoffRecord | null {
  const mine = state.me.operator_id;
  if (!mine) return null;
  return (
    Object.values(state.entries).find(
      (entry) => entry.operator_id === mine && (entry.status === "accepted" || entry.status === "connected"),
    ) ?? null
  );
}
