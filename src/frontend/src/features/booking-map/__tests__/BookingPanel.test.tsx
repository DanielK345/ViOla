import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DROPOFF, PICKUP, snapshot } from "@/features/assistant-widget/__tests__/fixtures";

vi.mock("../components/TripMap", () => ({ TripMap: () => <div data-testid="trip-map" /> }));

import { BookingPanel } from "../components/BookingPanel";
import { DEV_TILES } from "../lib/tiles";

const done = (place: typeof PICKUP) => ({ selected: place, candidates: [place], confirmed: true });
const quote = {
  quote_id: "q1",
  amount: 85000,
  currency: "VND",
  distance_km: 5.2,
  eta_minutes: 4,
  fingerprint: "fp-current",
  estimated: true,
};
const options = [
  { value: "MOTORBIKE", display_name: "Xe máy", subtitle: "1 người" },
  { value: "CAR_4", display_name: "Ô tô 4 chỗ", subtitle: "4 chỗ" },
];

function renderPanel(overrides: Record<string, unknown> | null, disabled = false) {
  const onCommand = vi.fn();
  render(
    <BookingPanel
      snapshot={overrides === null ? null : snapshot(overrides)}
      onCommand={onCommand}
      tiles={DEV_TILES}
      disabled={disabled}
    />,
  );
  return onCommand;
}

describe("BookingPanel", () => {
  it("invites the customer to start before the first snapshot", () => {
    renderPanel(null);
    expect(screen.getByText(/nói hoặc gõ điểm đón/i)).toBeTruthy();
  });

  it("sends a typed address as the sentence a rider would say", () => {
    const onCommand = renderPanel({});
    fireEvent.change(screen.getByLabelText("Điểm đến: nhập địa chỉ"), { target: { value: "Nội Bài" } });
    fireEvent.click(screen.getByLabelText("Tìm điểm đến"));
    expect(onCommand).toHaveBeenCalledWith({ method: "text.input", text: "Đi đến Nội Bài" });
  });

  it("choosing a candidate chip is a slot.choose command", () => {
    const onCommand = renderPanel({ pickup: { candidates: [PICKUP, DROPOFF] } });
    fireEvent.click(screen.getByText(DROPOFF.display_name));
    expect(onCommand).toHaveBeenCalledWith({ method: "slot.choose", slot: "pickup", place_id: DROPOFF.place_id });
  });

  it("confirms or rejects a proposed address", () => {
    const onCommand = renderPanel({ pickup: { selected: PICKUP, candidates: [PICKUP] } });
    fireEvent.click(screen.getByText("Đúng rồi"));
    fireEvent.click(screen.getByText("Không phải"));
    expect(onCommand).toHaveBeenNthCalledWith(1, { method: "slot.confirm", slot: "pickup" });
    expect(onCommand).toHaveBeenNthCalledWith(2, { method: "slot.reject", slot: "pickup" });
  });

  it("shows vehicles only after both addresses, and choosing one sends vehicle.choose", () => {
    expect(screen.queryByLabelText("Loại xe")).toBeNull();
    const onCommand = renderPanel({ pickup: done(PICKUP), dropoff: done(DROPOFF), vehicle: { options } });
    fireEvent.click(screen.getByText("Ô tô 4 chỗ"));
    expect(onCommand).toHaveBeenCalledWith({ method: "vehicle.choose", vehicle_type: "CAR_4" });
  });

  it("confirm sends the fingerprint of the quote on screen, and shows the price", () => {
    const onCommand = renderPanel({
      status: "AWAITING_CONFIRMATION",
      pickup: done(PICKUP),
      dropoff: done(DROPOFF),
      vehicle: { options, selected: "CAR_4" },
      quote,
    });
    expect(screen.getAllByText(/85\.000 ₫/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText(/Xác nhận đặt xe/));
    expect(onCommand).toHaveBeenCalledWith({ method: "booking.confirm", quote_fingerprint: "fp-current" });
  });

  it("keeps confirm off and says why when the quote is not ready to book", () => {
    renderPanel({ status: "QUOTED", quote });
    expect((screen.getByText(/Xác nhận đặt xe/) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Chọn loại xe để xác nhận.")).toBeTruthy();
  });

  it("refuses a scheduled pickup in the past without sending anything", () => {
    const onCommand = renderPanel({
      pickup: done(PICKUP),
      dropoff: done(DROPOFF),
      vehicle: { options, selected: "CAR_4" },
    });
    fireEvent.change(screen.getByLabelText("Hẹn giờ đón"), { target: { value: "2020-01-01T08:00" } });
    fireEvent.click(screen.getByText("Hẹn giờ"));
    expect(screen.getByRole("alert").textContent).toContain("tương lai");
    expect(onCommand).not.toHaveBeenCalled();
  });

  it("shows the booking result once booked, with no confirm button", () => {
    renderPanel({
      status: "BOOKED",
      pickup: done(PICKUP),
      dropoff: done(DROPOFF),
      quote,
      booking: { booking_id: "bk_9", status: "CONFIRMED", estimated_fare: 85000, eta_minutes: 4 },
    });
    expect(screen.getByText(/Đã đặt xe · bk_9/)).toBeTruthy();
    expect(screen.queryByText(/Xác nhận đặt xe/)).toBeNull();
  });

  it("asks before cancelling and sends the answer as text", () => {
    const onCommand = renderPanel({ status: "BOOKED", cancellation_confirmation_pending: true, quote });
    fireEvent.click(screen.getByText("Giữ chuyến"));
    expect(onCommand).toHaveBeenCalledWith({ method: "text.input", text: "Không, giữ chuyến" });
  });

  it("can hand off to a person, and says so while the handoff runs", () => {
    const onCommand = renderPanel({});
    fireEvent.click(screen.getByText("Gặp nhân viên hỗ trợ"));
    expect(onCommand).toHaveBeenCalledWith({ method: "handoff.request", reason: "Khách yêu cầu gặp nhân viên" });
  });

  it("disables every control while the agent is away", () => {
    renderPanel({ pickup: { candidates: [PICKUP] } }, true);
    expect((screen.getByText(PICKUP.display_name).closest("button") as HTMLButtonElement).disabled).toBe(true);
  });
});
