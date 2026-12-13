import { describe, expect, it } from "vitest";
import { connectionView, hasBeenLive, type ConnectionInput } from "../lib/connection";
import { transcriptRows } from "../lib/transcript";

const base: ConnectionInput = {
  agentState: "listening",
  wasLive: true,
  bookingCompleted: false,
  handoffConnected: false,
  autoRetry: true,
};

describe("connectionView", () => {
  it("labels a healthy call by what the agent is doing", () => {
    expect(connectionView(base)).toMatchObject({ label: "Đang nghe bạn", showRecovery: false, autoRetryDelayMs: null });
  });

  it("treats a drop after the agent was live as a lost connection and retries once, slowly", () => {
    const view = connectionView({ ...base, agentState: "disconnected" });
    expect(view).toMatchObject({ connectionLost: true, showRecovery: true, autoRetryDelayMs: 4000 });
    expect(view.label).toContain("khôi phục");
  });

  it("does not call a call that never started a lost one", () => {
    expect(connectionView({ ...base, agentState: "disconnected", wasLive: false })).toMatchObject({
      connectionLost: false,
      showRecovery: false,
    });
  });

  it("retries a provider failure sooner, but only when the failure has a reason", () => {
    expect(connectionView({ ...base, agentState: "failed", failureReasons: ["stt down"] }).autoRetryDelayMs).toBe(1500);
    expect(connectionView({ ...base, agentState: "failed" }).autoRetryDelayMs).toBeNull();
  });

  it("never retries a booked trip and shows the booking instead of the outage", () => {
    const view = connectionView({ ...base, agentState: "disconnected", bookingCompleted: true });
    expect(view).toMatchObject({ label: "Đã đặt chuyến thành công", showRecovery: false, autoRetryDelayMs: null });
  });

  it("leaves a connected handoff alone: the agent leaving the room is expected", () => {
    const view = connectionView({ ...base, agentState: "disconnected", handoffConnected: true });
    expect(view).toMatchObject({ label: "Đã kết nối tổng đài viên", connectionLost: false, autoRetryDelayMs: null });
  });

  it("stops scheduling after the one automatic retry was used", () => {
    const view = connectionView({ ...base, agentState: "disconnected", autoRetry: false });
    expect(view.showRecovery).toBe(true);
    expect(view.autoRetryDelayMs).toBeNull();
  });

  it("knows which agent states mean the agent was in the room", () => {
    expect(hasBeenLive("listening")).toBe(true);
    expect(hasBeenLive("connecting")).toBe(false);
    expect(hasBeenLive("disconnected")).toBe(false);
  });
});

describe("transcriptRows", () => {
  it("marks user transcripts and our own messages as the customer's, and drops empty rows", () => {
    const rows = transcriptRows(
      [
        { id: "1", message: "đón tôi ở Hồ Gươm", type: "userTranscript" },
        { id: "2", message: "Bạn đi đâu?", from: { identity: "agent-1" } },
        { id: "3", message: "tôi gõ", from: { identity: "me" } },
        { id: "4", message: "   " },
      ],
      "me",
    );
    expect(rows.map((r) => [r.id, r.isUser])).toEqual([
      ["1", true],
      ["2", false],
      ["3", true],
    ]);
  });
});
