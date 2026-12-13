import { describe, expect, it, vi } from "vitest";
import { commandPayload, validateCommand } from "../contracts/commands";
import { createAssistantRpc, type PerformRpc } from "../rpc/client";

const agent = () => "agent-1";

describe("createAssistantRpc", () => {
  it("sends the method as the rpc method and the rest as the payload", async () => {
    const perform = vi.fn<PerformRpc>().mockResolvedValue('{"ok":true}');
    const send = createAssistantRpc(perform, agent, 5000);

    const result = await send({ method: "slot.choose", slot: "pickup", place_id: "goong:1" });

    expect(result).toEqual({ ok: true });
    expect(perform).toHaveBeenCalledWith({
      destinationIdentity: "agent-1",
      method: "slot.choose",
      payload: '{"slot":"pickup","place_id":"goong:1"}',
      responseTimeout: 5000,
    });
  });

  it("never repeats the method inside the payload", () => {
    expect(commandPayload({ method: "session.end" })).toBe("{}");
    expect(commandPayload({ method: "booking.confirm", quote_fingerprint: "fp" })).toBe('{"quote_fingerprint":"fp"}');
  });

  it("refuses a booking confirmation without a fingerprint and does not call the worker", async () => {
    const perform = vi.fn<PerformRpc>();
    const result = await createAssistantRpc(perform, agent)({ method: "booking.confirm", quote_fingerprint: "" });
    expect(result).toEqual({ ok: false, error: "MISSING_FINGERPRINT" });
    expect(perform).not.toHaveBeenCalled();
  });

  it("reports a missing agent without throwing", async () => {
    const perform = vi.fn<PerformRpc>();
    const result = await createAssistantRpc(perform, () => undefined)({ method: "tts.cancel" });
    expect(result).toEqual({ ok: false, error: "AGENT_UNAVAILABLE" });
    expect(perform).not.toHaveBeenCalled();
  });

  it("turns a transport failure into an error result", async () => {
    const perform = vi.fn<PerformRpc>().mockRejectedValue(new Error("timeout"));
    expect(await createAssistantRpc(perform, agent)({ method: "tts.cancel" })).toEqual({
      ok: false,
      error: "RPC_FAILED",
    });
  });

  it("flags a reply that is not a command result", async () => {
    const send = (reply: string) => createAssistantRpc(vi.fn<PerformRpc>().mockResolvedValue(reply), agent);
    expect(await send("not json")({ method: "tts.cancel" })).toEqual({ ok: false, error: "BAD_RESPONSE" });
    expect(await send("[1]")({ method: "tts.cancel" })).toEqual({ ok: false, error: "BAD_RESPONSE" });
  });

  it("passes the worker's refusal through, e.g. a stale quote", async () => {
    const perform = vi.fn<PerformRpc>().mockResolvedValue('{"ok":false,"error":"QUOTE_STALE"}');
    const result = await createAssistantRpc(perform, agent)({ method: "booking.confirm", quote_fingerprint: "old" });
    expect(result).toEqual({ ok: false, error: "QUOTE_STALE" });
  });
});

describe("validateCommand", () => {
  it("applies the same limits as the worker", () => {
    expect(validateCommand({ method: "text.input", text: "   " })).toBe("EMPTY_TEXT");
    expect(validateCommand({ method: "text.input", text: "a".repeat(501) })).toBe("TEXT_TOO_LONG");
    expect(validateCommand({ method: "text.input", text: "a".repeat(500) })).toBeNull();
    expect(validateCommand({ method: "schedule.choose", kind: "scheduled" })).toBe("MISSING_PICKUP_TIME");
    expect(validateCommand({ method: "schedule.choose", kind: "now" })).toBeNull();
    expect(validateCommand({ method: "handoff.request", reason: "x".repeat(241) })).toBe("REASON_TOO_LONG");
    expect(validateCommand({ method: "slot.choose", slot: "dropoff", place_id: "" })).toBe("MISSING_PLACE");
  });
});
