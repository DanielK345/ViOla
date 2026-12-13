import { useEffect, useReducer, useState } from "react";
import { API_BASE_URL } from "@/app/config/api";
import { authHeader, type Availability, type HandoffRecord, type QueueSnapshot } from "../api";
import { readEventStream, StreamHttpError, type SseMessage } from "../lib/sse";
import { initialQueueState, queueReducer, type QueueAction, type QueueState } from "./queueReducer";

const RETRY_MS = [1_000, 2_000, 5_000, 10_000];

/** Turn one stream message into a reducer action. Unknown or malformed messages are ignored. */
export function toAction(message: SseMessage): QueueAction | null {
  let data: unknown;
  try {
    data = JSON.parse(message.data);
  } catch {
    return null;
  }
  if (!data || typeof data !== "object") return null;
  const body = data as Record<string, unknown>;
  switch (message.event) {
    case "snapshot":
      return Array.isArray(body.entries) && body.availability && body.me ? { type: "snapshot", snapshot: body as unknown as QueueSnapshot } : null;
    case "queue.updated":
      return body.entry && typeof body.entry === "object" ? { type: "entry", entry: body.entry as HandoffRecord } : null;
    case "presence": {
      const me = body.me as { on_break?: boolean } | undefined;
      return body.availability ? { type: "presence", availability: body.availability as Availability, onBreak: Boolean(me?.on_break) } : null;
    }
    default:
      return null;
  }
}

export type HandoffQueue = {
  state: QueueState;
  /** Set when the server rejected the stream for good (signed out, not an operator). */
  fatal: StreamHttpError | null;
  apply: (action: QueueAction) => void;
};

/** Live queue. Reconnects with backoff, and every reconnect starts from a fresh snapshot. */
export function useHandoffQueue(): HandoffQueue {
  const [state, dispatch] = useReducer(queueReducer, initialQueueState);
  const [fatal, setFatal] = useState<StreamHttpError | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let attempt = 0;
    void (async () => {
      while (!controller.signal.aborted) {
        try {
          await readEventStream({
            url: `${API_BASE_URL}/api/v1/hitl/stream`,
            headers: authHeader(),
            signal: controller.signal,
            onMessage: (message) => {
              attempt = 0;
              const action = toAction(message);
              if (action) dispatch(action);
            },
          });
        } catch (cause) {
          if (controller.signal.aborted) return;
          if (cause instanceof StreamHttpError && (cause.status === 401 || cause.status === 403)) {
            dispatch({ type: "disconnected" });
            setFatal(cause);
            return;
          }
        }
        dispatch({ type: "disconnected" });
        const wait = RETRY_MS[Math.min(attempt, RETRY_MS.length - 1)];
        attempt += 1;
        await new Promise((resolve) => window.setTimeout(resolve, wait));
      }
    })();
    return () => controller.abort();
  }, []);

  return { state, fatal, apply: dispatch };
}
