import type { BookingSnapshot } from "../contracts/snapshot";

export type SnapshotState = {
  /** Session the widget is bound to. Snapshots from any other session are dropped. */
  sessionId: string | null;
  snapshot: BookingSnapshot | null;
};

export type SnapshotEvent =
  | { type: "snapshot"; snapshot: BookingSnapshot }
  | { type: "session"; sessionId: string | null };

export const initialSnapshotState: SnapshotState = { sessionId: null, snapshot: null };

/**
 * The worker is the only author of booking state, so this only decides which snapshot to keep.
 * `revision` is shared with the persisted state's optimistic lock, so it only moves forward;
 * a snapshot that arrives late (reordered or replayed) must not overwrite a newer one.
 */
export function snapshotReducer(state: SnapshotState, event: SnapshotEvent): SnapshotState {
  switch (event.type) {
    case "session":
      return state.sessionId === event.sessionId ? state : { sessionId: event.sessionId, snapshot: null };
    case "snapshot": {
      const { snapshot } = event;
      if (state.sessionId && snapshot.session_id !== state.sessionId) return state;
      const current = state.snapshot;
      if (current && current.session_id === snapshot.session_id && snapshot.revision <= current.revision) {
        return state;
      }
      return { sessionId: state.sessionId ?? snapshot.session_id, snapshot };
    }
  }
}
