import { fetchApi } from "@/app/config/api";
import { getAccessToken } from "@/features/auth/storage";

export type HandoffStatus = "pending" | "accepted" | "connected" | "resolved" | "failed";

export const RESOLUTION_REASONS = ["BOOKED", "ANSWERED", "ESCALATED", "CUSTOMER_LEFT", "OTHER"] as const;
export type ResolutionReason = (typeof RESOLUTION_REASONS)[number];

export const RESOLUTION_LABELS: Record<ResolutionReason, string> = {
  BOOKED: "Đã đặt xe cho khách",
  ANSWERED: "Đã giải đáp",
  ESCALATED: "Chuyển cấp trên",
  CUSTOMER_LEFT: "Khách đã rời cuộc gọi",
  OTHER: "Lý do khác",
};

export type HandoffRecord = {
  handoff_id: string;
  session_id: string;
  reason: string;
  reason_code: string;
  summary: string;
  pending_action?: string | null;
  priority: number;
  severity: string;
  queue: string;
  requires_immediate_transfer: boolean;
  status: HandoffStatus;
  created_at: string;
  accepted_at?: string | null;
  connected_at?: string | null;
  resolved_at?: string | null;
  operator_id?: string | null;
  room_name?: string | null;
  customer_left_at?: string | null;
  resolution_reason?: string | null;
  resolution_note?: string | null;
  /** Sanitised by the backend: schema_version "2" carries a v2 `snapshot` and a redacted `transcript`. */
  context_snapshot?: {
    summary?: string;
    schema_version?: string;
    snapshot?: unknown;
    transcript?: unknown;
    booking_state?: Record<string, unknown>;
    last_failure?: Record<string, unknown> | null;
  } | null;
};

export type Availability = {
  operators_on_duty: number;
  operators_available: number;
  operators_on_break: number;
};

export type QueueSnapshot = {
  entries: HandoffRecord[];
  availability: Availability;
  me: { operator_id: string; on_break: boolean };
};

export type OperatorToken = { server_url: string; participant_token: string; handoff_id: string; room_name: string };

export function authHeader(): Record<string, string> {
  const token = getAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

const handoffPath = (id: string, action: string) => `/api/v1/handoffs/${encodeURIComponent(id)}/${action}`;

export function fetchQueue(): Promise<QueueSnapshot> {
  return fetchApi<QueueSnapshot>("/api/v1/hitl/queue", { headers: authHeader() });
}

export function acceptHandoff(id: string): Promise<{ handoff_id: string; status: string; operator_id: string | null }> {
  return fetchApi(handoffPath(id, "accept"), { method: "POST", headers: authHeader() });
}

export function releaseHandoff(id: string): Promise<HandoffRecord> {
  return fetchApi(handoffPath(id, "release"), { method: "POST", headers: authHeader() });
}

export function resolveHandoff(id: string, resolution?: { reason: ResolutionReason; note?: string }): Promise<HandoffRecord> {
  return fetchApi(handoffPath(id, "resolve"), {
    method: "POST",
    headers: authHeader(),
    ...(resolution ? { body: JSON.stringify({ reason: resolution.reason, note: resolution.note?.trim() || null }) } : {}),
  });
}

/** The console saw the customer leave the room. The backend frees the seat; safe to call twice. */
export function reportCustomerLeft(id: string): Promise<HandoffRecord> {
  return fetchApi(handoffPath(id, "customer-left"), { method: "POST", headers: authHeader() });
}

export function setBreak(onBreak: boolean): Promise<{ on_break: boolean; availability: Availability }> {
  return fetchApi("/api/v1/hitl/break", {
    method: "POST",
    headers: authHeader(),
    body: JSON.stringify({ on_break: onBreak }),
  });
}

export function getOperatorToken(handoffId: string): Promise<OperatorToken> {
  return fetchApi("/api/v1/livekit/operator-token", {
    method: "POST",
    headers: authHeader(),
    body: JSON.stringify({ handoff_id: handoffId }),
  });
}
