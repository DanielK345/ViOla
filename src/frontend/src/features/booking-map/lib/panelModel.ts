import type { AddressSlot, BookingSnapshot, PlaceView } from "@/features/assistant-widget/contracts/snapshot";

/** What an address row should offer. Derived from the snapshot; the widget never infers booking state itself. */
export type SlotMode = "empty" | "choose" | "confirm" | "done";

export function slotMode(slot: AddressSlot): SlotMode {
  if (slot.confirmed && slot.selected) return "done";
  if (slot.selected) return "confirm";
  if (slot.candidates.length > 0) return "choose";
  return "empty";
}

/** Candidates worth offering as chips: everything except the one already selected. */
export function alternatives(slot: AddressSlot): PlaceView[] {
  const selected = slot.selected?.place_id;
  return slot.candidates.filter((place) => place.place_id !== selected);
}

export type PanelModel = {
  pickup: SlotMode;
  dropoff: SlotMode;
  showVehicles: boolean;
  showSchedule: boolean;
  showFare: boolean;
  canConfirm: boolean;
  /** Why the confirm button is off, for the user. Null when it is on or not relevant. */
  confirmHint: string | null;
  booked: boolean;
  handoffActive: boolean;
  cancellationPending: boolean;
};

const HANDOFF_ACTIVE = new Set(["pending", "accepted", "connected"]);

export function panelModel(snapshot: BookingSnapshot | null): PanelModel {
  if (!snapshot) {
    return {
      pickup: "empty",
      dropoff: "empty",
      showVehicles: false,
      showSchedule: false,
      showFare: false,
      canConfirm: false,
      confirmHint: null,
      booked: false,
      handoffActive: false,
      cancellationPending: false,
    };
  }
  const pickup = slotMode(snapshot.pickup);
  const dropoff = slotMode(snapshot.dropoff);
  const addressesDone = pickup === "done" && dropoff === "done";
  const booked = Boolean(snapshot.booking);
  const handoffActive = snapshot.handoff ? HANDOFF_ACTIVE.has(snapshot.handoff.status) : false;
  const awaiting = snapshot.status === "AWAITING_CONFIRMATION" && Boolean(snapshot.quote);
  const canConfirm = awaiting && !booked && !handoffActive && !snapshot.cancellation_confirmation_pending;

  let confirmHint: string | null = null;
  if (!booked && !canConfirm && snapshot.quote) {
    confirmHint = snapshot.vehicle.selected ? "Hoàn tất giờ đón để xác nhận." : "Chọn loại xe để xác nhận.";
  }

  return {
    pickup,
    dropoff,
    showVehicles: addressesDone && !booked && snapshot.vehicle.options.length > 0,
    showSchedule: addressesDone && !booked && Boolean(snapshot.vehicle.selected),
    showFare: Boolean(snapshot.quote) && !booked,
    canConfirm,
    confirmHint,
    booked,
    handoffActive,
    cancellationPending: snapshot.cancellation_confirmation_pending,
  };
}

/** Sentence sent as typed text when a customer fills an address box. The engine reads it like speech. */
export function addressUtterance(slot: "pickup" | "dropoff", query: string): string {
  const text = query.trim();
  return slot === "pickup" ? `Đón tôi ở ${text}` : `Đi đến ${text}`;
}

/** `<input type="datetime-local">` value ("2026-12-12T08:30") -> ISO with the Vietnam offset. Null if unparsable or in the past. */
export function pickupAtFromLocalInput(value: string, now: Date = new Date()): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) return null;
  const iso = `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:00+07:00`;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime()) || at.getTime() <= now.getTime()) return null;
  return iso;
}
