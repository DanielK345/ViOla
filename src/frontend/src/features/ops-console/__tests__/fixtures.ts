import type { HandoffRecord, QueueSnapshot } from "../api";

export function handoff(overrides: Partial<HandoffRecord> = {}): HandoffRecord {
  return {
    handoff_id: "h1",
    session_id: "s1",
    reason: "Khách yêu cầu gặp người",
    reason_code: "CUSTOMER_REQUEST",
    summary: "Khách muốn đổi điểm đón",
    priority: 5,
    severity: "NORMAL",
    queue: "general",
    requires_immediate_transfer: false,
    status: "pending",
    created_at: "2026-12-12T08:00:00Z",
    operator_id: null,
    ...overrides,
  };
}

export function queueSnapshot(entries: HandoffRecord[], me = "op_a"): QueueSnapshot {
  return {
    entries,
    availability: { operators_on_duty: 1, operators_available: 1, operators_on_break: 0 },
    me: { operator_id: me, on_break: false },
  };
}
