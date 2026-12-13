import { z } from "zod";
import { bookingSnapshotSchema, type BookingSnapshot } from "@/features/assistant-widget/contracts/snapshot";
import { pointOf, type MapPoint } from "@/features/booking-map/lib/mapView";
import type { HandoffRecord } from "../api";

const transcriptSchema = z.array(
  z.object({ role: z.string(), text: z.string(), at: z.number().optional() }),
);
export type TranscriptLine = z.infer<typeof transcriptSchema>[number];

export type CallContext = {
  snapshot: BookingSnapshot | null;
  transcript: TranscriptLine[];
  pickup: MapPoint | null;
  dropoff: MapPoint | null;
};

/**
 * The backend hands the console a sanitised copy of what the assistant knew. It is untrusted input to this
 * component as much as anything else on the wire, so it is parsed, and a bad part is dropped rather than
 * crashing the console while a customer waits.
 */
export function readCallContext(handoff: HandoffRecord): CallContext {
  const raw = handoff.context_snapshot;
  const parsed = bookingSnapshotSchema.safeParse(raw?.snapshot);
  const snapshot = parsed.success ? parsed.data : null;
  const lines = transcriptSchema.safeParse(raw?.transcript);
  return {
    snapshot,
    transcript: lines.success ? lines.data : [],
    // Masked places carry no coordinates, so the map simply stays empty for them.
    pickup: pointOf(snapshot?.pickup.selected),
    dropoff: pointOf(snapshot?.dropoff.selected),
  };
}

export const ROLE_LABELS: Record<string, string> = {
  customer: "Khách",
  agent: "Trợ lý",
  operator: "Tổng đài",
  system: "Hệ thống",
};
