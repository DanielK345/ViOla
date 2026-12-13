import type { VehicleType } from "./snapshot";

/** UI -> worker commands over LiveKit RPC. Mirrors `contracts/alosm.commands.v1.schema.json`. */
export const COMMAND_METHODS = [
  "text.input",
  "tts.cancel",
  "slot.choose",
  "slot.confirm",
  "slot.reject",
  "vehicle.choose",
  "schedule.choose",
  "booking.confirm",
  "handoff.request",
  "session.end",
] as const;

export type CommandMethod = (typeof COMMAND_METHODS)[number];
export type SlotName = "pickup" | "dropoff";

/** The RPC method name carries the command type, so the payload never repeats it. */
export type AssistantCommand =
  | { method: "text.input"; text: string }
  | { method: "tts.cancel" }
  | { method: "slot.choose"; slot: SlotName; place_id: string }
  | { method: "slot.confirm"; slot: SlotName }
  | { method: "slot.reject"; slot: SlotName }
  | { method: "vehicle.choose"; vehicle_type: VehicleType }
  | { method: "schedule.choose"; kind: "now" | "scheduled"; pickup_at?: string | null }
  | { method: "booking.confirm"; quote_fingerprint: string }
  | { method: "handoff.request"; reason?: string | null }
  | { method: "session.end" };

export const TEXT_INPUT_MAX_LENGTH = 500;
export const HANDOFF_REASON_MAX_LENGTH = 240;

export type CommandResult = { ok: boolean; error?: string; [key: string]: unknown };

/** Everything except the method goes into the payload. */
export function commandPayload(command: AssistantCommand): string {
  const { method: _method, ...rest } = command;
  return JSON.stringify(rest);
}

/** Reject a command locally when the worker would reject it anyway. Returns an error code or null. */
export function validateCommand(command: AssistantCommand): string | null {
  switch (command.method) {
    case "text.input": {
      const text = command.text.trim();
      if (!text) return "EMPTY_TEXT";
      return text.length > TEXT_INPUT_MAX_LENGTH ? "TEXT_TOO_LONG" : null;
    }
    case "slot.choose":
      return command.place_id ? null : "MISSING_PLACE";
    case "booking.confirm":
      return command.quote_fingerprint ? null : "MISSING_FINGERPRINT";
    case "schedule.choose":
      return command.kind === "scheduled" && !command.pickup_at ? "MISSING_PICKUP_TIME" : null;
    case "handoff.request":
      return (command.reason?.length ?? 0) > HANDOFF_REASON_MAX_LENGTH ? "REASON_TOO_LONG" : null;
    default:
      return null;
  }
}
