import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { QueueList } from "../components/QueueList";
import { SeatPanel } from "../components/SeatPanel";
import { TakeoverControls } from "../components/TakeoverControls";
import { handoff } from "./fixtures";

const listProps = { closed: [], operatorId: "op_a", seatBusy: false, loadingId: null, onAccept: vi.fn() };

describe("QueueList", () => {
  it("offers Accept only on pending calls and disables it while the operator holds a seat", () => {
    const open = [handoff({ handoff_id: "p" }), handoff({ handoff_id: "t", status: "connected", operator_id: "op_b" })];
    const { rerender } = render(<QueueList {...listProps} open={open} />);
    expect(screen.getAllByRole("button", { name: "Nhận cuộc gọi" })).toHaveLength(1);

    rerender(<QueueList {...listProps} open={open} seatBusy />);
    expect(screen.getByRole("button", { name: "Nhận cuộc gọi" })).toBeDisabled();
  });

  it("passes the chosen call to onAccept and flags a customer who already left", () => {
    const onAccept = vi.fn();
    const entry = handoff({ customer_left_at: "2026-12-12T08:01:00Z" });
    render(<QueueList {...listProps} open={[entry]} onAccept={onAccept} />);
    expect(screen.getByText(/Khách đã rời cuộc gọi/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Nhận cuộc gọi" }));
    expect(onAccept).toHaveBeenCalledWith(entry);
  });

  it("shows an empty state", () => {
    render(<QueueList {...listProps} open={[]} />);
    expect(screen.getByText(/Chưa có yêu cầu/)).toBeInTheDocument();
  });
});

describe("SeatPanel", () => {
  const availability = { operators_on_duty: 3, operators_available: 2, operators_on_break: 1 };

  it("reports connection state and toggles the break", () => {
    const onToggleBreak = vi.fn();
    const { rerender } = render(<SeatPanel availability={availability} onBreak={false} live busy={false} onToggleBreak={onToggleBreak} />);
    expect(screen.getByRole("status")).toHaveTextContent("Đang cập nhật trực tiếp");
    fireEvent.click(screen.getByRole("button", { name: /Nghỉ giải lao/ }));
    expect(onToggleBreak).toHaveBeenCalled();

    rerender(<SeatPanel availability={availability} onBreak live={false} busy={false} onToggleBreak={onToggleBreak} />);
    expect(screen.getByRole("status")).toHaveTextContent("Mất kết nối");
    expect(screen.getByRole("button", { name: /Quay lại làm việc/ })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("TakeoverControls", () => {
  const base = { micOn: true, busy: false, onToggleMic: vi.fn(), onRelease: vi.fn(), onResolve: vi.fn() };

  it("lets the operator hand a call back only while it is merely accepted", () => {
    const { rerender } = render(<TakeoverControls {...base} handoff={handoff({ status: "accepted" })} />);
    expect(screen.getByRole("button", { name: /Trả lại hàng chờ/ })).toBeInTheDocument();
    rerender(<TakeoverControls {...base} handoff={handoff({ status: "connected" })} />);
    expect(screen.queryByRole("button", { name: /Trả lại hàng chờ/ })).toBeNull();
  });

  it("closes with the chosen reason and note", () => {
    const onResolve = vi.fn();
    render(<TakeoverControls {...base} onResolve={onResolve} handoff={handoff({ status: "connected" })} />);
    fireEvent.change(screen.getByLabelText("Kết quả"), { target: { value: "BOOKED" } });
    fireEvent.change(screen.getByLabelText(/Ghi chú/), { target: { value: "đã đặt xe 4 chỗ" } });
    fireEvent.click(screen.getByRole("button", { name: /Đóng cuộc gọi/ }));
    expect(onResolve).toHaveBeenCalledWith({ reason: "BOOKED", note: "đã đặt xe 4 chỗ" });
  });

  it("warns when the customer left and preselects that reason", () => {
    render(<TakeoverControls {...base} handoff={handoff({ status: "connected", customer_left_at: "2026-12-12T08:05:00Z" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Khách đã rời cuộc gọi");
    expect(screen.getByLabelText("Kết quả")).toHaveValue("CUSTOMER_LEFT");
  });
});
