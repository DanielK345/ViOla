import type { AddressSlot, CallSnapshot, SlotKind } from './types'

/**
 * Deterministic booking preconditions.
 *
 * Product invariant (AGENTS.md): never book a ride until both pickup and
 * destination have been normalized *and* explicitly confirmed by the customer.
 *
 * This is a UI mirror of the server guard, not an authorization decision. It
 * exists so the client cannot even offer the action in an unsafe state, and
 * so the customer can read *why* the button is disabled. The authority is
 * `src/viola_domain/booking_guard.py`, which re-checks every
 * precondition and owns the idempotency key and the rejection rule.
 */

export interface BookingReadiness {
  allowed: boolean
  /** Vietnamese, customer-facing reasons the booking action is unavailable. */
  blockers: string[]
}

export function isSlotReady(slot: AddressSlot): boolean {
  return (
    slot.selected !== null &&
    Number.isFinite(slot.selected.lat) &&
    Number.isFinite(slot.selected.lng) &&
    slot.confirmed
  )
}

const SLOT_LABEL: Record<SlotKind, string> = {
  pickup: 'điểm đón',
  destination: 'điểm đến',
}

function slotBlockers(slot: AddressSlot, kind: SlotKind): string[] {
  const label = SLOT_LABEL[kind]
  if (!slot.selected) {
    return slot.candidates.length > 1
      ? [`Cần chọn đúng ${label} trong danh sách gợi ý.`]
      : [`Chưa có ${label} đã được chuẩn hoá.`]
  }
  if (!Number.isFinite(slot.selected.lat) || !Number.isFinite(slot.selected.lng)) {
    return [`Không xác định được toạ độ của ${label}.`]
  }
  if (!slot.confirmed) return [`Khách chưa xác nhận ${label}.`]
  return []
}

export function evaluateBookingReadiness(snapshot: CallSnapshot): BookingReadiness {
  const blockers = [
    ...slotBlockers(snapshot.pickup, 'pickup'),
    ...slotBlockers(snapshot.destination, 'destination'),
  ]

  // No intent check. A fare question that ends in "muốn đặt xe luôn không ạ?"
  // is a legitimate route to a booking (US-05), so a stricter mirror would hide
  // a button the agent just offered.
  //
  // The server has one intent-sensitive rule the client deliberately does not
  // reproduce: it refuses a booking while a *ride* still owes a pickup time.
  // Mirroring it on the published state instead of re-deriving intent keeps
  // this file free of policy; the state below is that same moment, and a
  // refusal the client failed to predict is already handled as a refusal.
  if (snapshot.status === 'COLLECTING_SCHEDULE') {
    blockers.push('Chưa chọn giờ đón.')
  }

  if (!snapshot.vehicleId) {
    blockers.push('Chưa chọn loại xe.')
  }
  if (snapshot.status === 'EXECUTING_TOOL') {
    blockers.push('Đang xử lý yêu cầu trước đó.')
  }
  if (snapshot.status === 'COMPLETED') {
    blockers.push('Cuộc gọi này đã đặt xe xong.')
  }
  if (snapshot.status === 'HANDOFF_PENDING' || snapshot.status === 'HUMAN_ACTIVE') {
    blockers.push('Tổng đài viên đang tiếp nhận cuộc gọi này.')
  }

  return { allowed: blockers.length === 0, blockers }
}
