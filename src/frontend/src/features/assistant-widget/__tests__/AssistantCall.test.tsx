import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BOOKING_STATE_TOPIC_V2 } from "../contracts/snapshot";
import { DROPOFF, PICKUP } from "./fixtures";

const live = vi.hoisted(() => ({
  agent: { state: "listening", identity: "agent-1", failureReasons: null as string[] | null },
  message: null as { payload: Uint8Array } | null,
  topics: [] as string[],
  performRpc: vi.fn(),
  setMicrophoneEnabled: vi.fn(),
  messages: [] as Array<{ id: string; message: string; type?: string; from?: { identity: string } }>,
}));

vi.mock("@livekit/components-react", () => ({
  RoomAudioRenderer: () => null,
  useAgent: () => live.agent,
  useSessionMessages: () => ({ messages: live.messages }),
  useLocalParticipant: () => ({
    isMicrophoneEnabled: true,
    localParticipant: { identity: "me", performRpc: live.performRpc, setMicrophoneEnabled: live.setMicrophoneEnabled },
  }),
  useDataChannel: (topic: string) => {
    live.topics.push(topic);
    return { message: live.message };
  },
}));
vi.mock("@/features/booking-map/components/TripMap", () => ({ TripMap: () => <div data-testid="trip-map" /> }));

import { AssistantCall } from "../AssistantCall";
import type { AssistantHostHandlers, AssistantWidgetConfig } from "../config";

const config: AssistantWidgetConfig = {
  tokenEndpoint: "https://api.test/token",
  apiBaseUrl: "https://api.test",
  getAccessToken: () => "tok",
  agentName: "alosm-voice",
};

const encode = (value: unknown) => ({ payload: new TextEncoder().encode(JSON.stringify(value)) });
const snap = (extra: Record<string, unknown> = {}, revision = 1) =>
  encode({ session_id: "ses_1", revision, ...extra });

function mount(handlers: AssistantHostHandlers = {}, props: Partial<{ autoRetry: boolean; onRetry: () => void }> = {}) {
  const onRetry = props.onRetry ?? vi.fn();
  const view = render(
    <AssistantCall
      config={config}
      handlers={handlers}
      sessionId="ses_1"
      onClose={vi.fn()}
      onRetry={onRetry}
      autoRetry={props.autoRetry ?? false}
    />,
  );
  return { ...view, onRetry };
}

beforeEach(() => {
  live.agent = { state: "listening", identity: "agent-1", failureReasons: null };
  live.message = null;
  live.topics = [];
  live.messages = [];
  live.performRpc.mockReset().mockResolvedValue('{"ok":true}');
});
afterEach(() => vi.useRealTimers());

describe("AssistantCall", () => {
  it("listens on the v2 topic only", () => {
    mount();
    expect(new Set(live.topics)).toEqual(new Set([BOOKING_STATE_TOPIC_V2]));
  });

  it("renders the booking from the snapshot the worker published", () => {
    live.message = snap({ pickup: { selected: PICKUP, candidates: [PICKUP], confirmed: true } });
    mount();
    expect(screen.getByText(PICKUP.display_name)).toBeTruthy();
  });

  it("sends typed text to the agent as a text.input command", async () => {
    mount();
    fireEvent.change(screen.getByLabelText("Nhập tin nhắn"), { target: { value: "đi Nội Bài" } });
    await act(async () => {
      fireEvent.click(screen.getByLabelText("Gửi tin nhắn"));
    });
    expect(live.performRpc).toHaveBeenCalledWith(
      expect.objectContaining({ destinationIdentity: "agent-1", method: "text.input", payload: '{"text":"đi Nội Bài"}' }),
    );
    expect((screen.getByLabelText("Nhập tin nhắn") as HTMLInputElement).value).toBe("");
  });

  it("keeps what the customer typed when the agent cannot be reached", async () => {
    live.performRpc.mockRejectedValue(new Error("timeout"));
    mount();
    fireEvent.change(screen.getByLabelText("Nhập tin nhắn"), { target: { value: "đi Nội Bài" } });
    await act(async () => {
      fireEvent.click(screen.getByLabelText("Gửi tin nhắn"));
    });
    expect((screen.getByLabelText("Nhập tin nhắn") as HTMLInputElement).value).toBe("đi Nội Bài");
    expect(screen.getByRole("alert").textContent).toContain("giữ lại");
  });

  it("tells the customer the mic is blocked and still lets them type", () => {
    const original = navigator.mediaDevices;
    Object.defineProperty(navigator, "mediaDevices", { value: undefined, configurable: true });
    try {
      mount();
      expect(screen.getByRole("status").textContent).toContain("Micro đang bị chặn");
      expect((screen.getByLabelText("Tắt micro") as HTMLButtonElement).disabled).toBe(true);
      expect((screen.getByLabelText("Nhập tin nhắn") as HTMLInputElement).disabled).toBe(false);
    } finally {
      Object.defineProperty(navigator, "mediaDevices", { value: original, configurable: true });
    }
  });

  it("disables the form and the text box while the agent is away", () => {
    live.agent = { ...live.agent, state: "disconnected" };
    live.message = snap({ pickup: { candidates: [PICKUP] } });
    mount();
    expect((screen.getByLabelText("Nhập tin nhắn") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByText(PICKUP.display_name).closest("button") as HTMLButtonElement).disabled).toBe(true);
  });

  it("announces a created booking once, even when the snapshot is republished", () => {
    const onBookingCreated = vi.fn();
    const booking = { booking_id: "bk_1", status: "CONFIRMED", estimated_fare: 85000, eta_minutes: 4 };
    live.message = snap({ status: "BOOKED", booking }, 5);
    const { rerender } = mount({ onBookingCreated });
    live.message = snap({ status: "BOOKED", booking }, 6);
    rerender(
      <AssistantCall config={config} handlers={{ onBookingCreated }} sessionId="ses_1" onClose={vi.fn()} onRetry={vi.fn()} autoRetry={false} />,
    );
    expect(onBookingCreated).toHaveBeenCalledTimes(1);
    expect(onBookingCreated).toHaveBeenCalledWith("bk_1");
  });

  it("asks the host to restart once after a cancellation, once the agent stops talking", () => {
    vi.useFakeTimers();
    const onRestartRequested = vi.fn().mockResolvedValue(true);
    live.message = snap({
      support: { booking_id: "bk_1", stage: "restart_requested", eta_minutes: 1, distance_to_pickup_km: 1 },
    });
    mount({ onRestartRequested });
    expect(onRestartRequested).not.toHaveBeenCalled();
    act(() => void vi.advanceTimersByTime(1300));
    expect(onRestartRequested).toHaveBeenCalledTimes(1);
  });

  it("reconnects once on its own after a drop, and not at all when that retry was used", () => {
    vi.useFakeTimers();
    live.agent = { ...live.agent, state: "listening" };
    const first = mount({}, { autoRetry: true });
    live.agent = { ...live.agent, state: "disconnected" };
    first.rerender(
      <AssistantCall config={config} handlers={{}} sessionId="ses_1" onClose={vi.fn()} onRetry={first.onRetry} autoRetry />,
    );
    act(() => void vi.advanceTimersByTime(4100));
    expect(first.onRetry).toHaveBeenCalledTimes(1);
  });

  it("shows the transcript, marking the customer's own lines", () => {
    live.messages = [
      { id: "1", message: "đón tôi ở Hồ Gươm", type: "userTranscript" },
      { id: "2", message: "Bạn đi đâu ạ?", from: { identity: "agent-1" } },
    ];
    mount();
    expect(screen.getByText("đón tôi ở Hồ Gươm")).toBeTruthy();
    expect(screen.getByText("Bạn đi đâu ạ?")).toBeTruthy();
  });

  it("renders the host's overlay with the current snapshot", () => {
    live.message = snap({ dropoff: { selected: DROPOFF, candidates: [DROPOFF], confirmed: true } });
    mount({ renderOverlay: ({ snapshot }) => <div>overlay:{snapshot?.dropoff.selected?.display_name}</div> });
    expect(screen.getByText(`overlay:${DROPOFF.display_name}`)).toBeTruthy();
  });
});
