import { useDataChannel } from "@livekit/components-react";
import { useEffect, useReducer } from "react";
import { BOOKING_STATE_TOPIC_V2, parseSnapshot, type BookingSnapshot } from "../contracts/snapshot";
import { initialSnapshotState, snapshotReducer } from "./snapshotReducer";

/** Latest valid booking snapshot for `sessionId`, read from the v2 data-channel topic. */
export function useBookingSnapshot(sessionId: string | null): BookingSnapshot | null {
  const [state, dispatch] = useReducer(snapshotReducer, initialSnapshotState);
  const { message } = useDataChannel(BOOKING_STATE_TOPIC_V2);

  useEffect(() => {
    dispatch({ type: "session", sessionId });
  }, [sessionId]);

  useEffect(() => {
    if (!message) return;
    const snapshot = parseSnapshot(message.payload);
    if (snapshot) dispatch({ type: "snapshot", snapshot });
  }, [message]);

  return state.snapshot;
}
