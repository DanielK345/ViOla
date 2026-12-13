import { describe, expect, it } from "vitest";
import { snapshot, DROPOFF, PICKUP } from "@/features/assistant-widget/__tests__/fixtures";
import { addressUtterance, alternatives, panelModel, pickupAtFromLocalInput, slotMode } from "../lib/panelModel";

const done = { selected: PICKUP, candidates: [PICKUP], confirmed: true };
const quote = {
  quote_id: "q1",
  amount: 85000,
  currency: "VND",
  distance_km: 5.2,
  eta_minutes: 4,
  fingerprint: "fp1",
  estimated: true,
};
const options = [{ value: "CAR_4", display_name: "Ô tô 4 chỗ", subtitle: "4 chỗ" }];

describe("slotMode", () => {
  it("walks empty -> choose -> confirm -> done", () => {
    expect(slotMode(snapshot().pickup)).toBe("empty");
    expect(slotMode(snapshot({ pickup: { candidates: [PICKUP, DROPOFF] } }).pickup)).toBe("choose");
    expect(slotMode(snapshot({ pickup: { selected: PICKUP, candidates: [PICKUP] } }).pickup)).toBe("confirm");
    expect(slotMode(snapshot({ pickup: done }).pickup)).toBe("done");
  });

  it("offers every candidate except the selected one as an alternative", () => {
    const slot = snapshot({ pickup: { selected: PICKUP, candidates: [PICKUP, DROPOFF] } }).pickup;
    expect(alternatives(slot).map((p) => p.place_id)).toEqual([DROPOFF.place_id]);
  });
});

describe("panelModel", () => {
  it("shows nothing before the first snapshot", () => {
    expect(panelModel(null)).toMatchObject({ canConfirm: false, showFare: false, showVehicles: false, booked: false });
  });

  it("offers vehicles only once both addresses are confirmed, and schedule only after a vehicle", () => {
    const addresses = { pickup: done, dropoff: { ...done, selected: DROPOFF } };
    expect(panelModel(snapshot({ pickup: done })).showVehicles).toBe(false);
    expect(panelModel(snapshot({ ...addresses, vehicle: { options } })).showVehicles).toBe(true);
    expect(panelModel(snapshot({ ...addresses, vehicle: { options } })).showSchedule).toBe(false);
    expect(panelModel(snapshot({ ...addresses, vehicle: { options, selected: "CAR_4" } })).showSchedule).toBe(true);
  });

  it("enables confirm only when awaiting confirmation with a quote", () => {
    expect(panelModel(snapshot({ status: "AWAITING_CONFIRMATION", quote })).canConfirm).toBe(true);
    expect(panelModel(snapshot({ status: "QUOTED", quote })).canConfirm).toBe(false);
    expect(panelModel(snapshot({ status: "AWAITING_CONFIRMATION" })).canConfirm).toBe(false);
  });

  it("turns confirm off while a booking exists, a handoff runs, or a cancellation question is open", () => {
    const base = { status: "AWAITING_CONFIRMATION", quote };
    expect(panelModel(snapshot({ ...base, booking: { booking_id: "b", status: "CONFIRMED", estimated_fare: 1, eta_minutes: 1 } })).canConfirm).toBe(false);
    expect(panelModel(snapshot({ ...base, handoff: { handoff_id: "h", reason_code: "x", status: "connected" } })).canConfirm).toBe(false);
    expect(panelModel(snapshot({ ...base, cancellation_confirmation_pending: true })).canConfirm).toBe(false);
    expect(panelModel(snapshot({ ...base, handoff: { handoff_id: "h", reason_code: "x", status: "failed" } })).canConfirm).toBe(true);
  });

  it("explains why confirm is off instead of leaving a dead button", () => {
    expect(panelModel(snapshot({ status: "QUOTED", quote })).confirmHint).toBe("Chọn loại xe để xác nhận.");
    expect(panelModel(snapshot({ status: "QUOTED", quote, vehicle: { selected: "CAR_4" } })).confirmHint).toBe(
      "Hoàn tất giờ đón để xác nhận.",
    );
    expect(panelModel(snapshot({ status: "AWAITING_CONFIRMATION", quote })).confirmHint).toBeNull();
  });
});

describe("addressUtterance", () => {
  it("phrases a typed address the way a rider would say it", () => {
    expect(addressUtterance("pickup", "  Hồ Gươm ")).toBe("Đón tôi ở Hồ Gươm");
    expect(addressUtterance("dropoff", "Nội Bài")).toBe("Đi đến Nội Bài");
  });
});

describe("pickupAtFromLocalInput", () => {
  const now = new Date("2026-12-12T01:00:00Z");

  it("attaches the Vietnam offset", () => {
    expect(pickupAtFromLocalInput("2026-12-12T09:30", now)).toBe("2026-12-12T09:30:00+07:00");
  });

  it("rejects the past, the present and garbage", () => {
    expect(pickupAtFromLocalInput("2026-12-12T07:00", now)).toBeNull();
    expect(pickupAtFromLocalInput("2026-12-12T08:00", now)).toBeNull();
    expect(pickupAtFromLocalInput("", now)).toBeNull();
    expect(pickupAtFromLocalInput("12/12/2026 09:30", now)).toBeNull();
  });
});
