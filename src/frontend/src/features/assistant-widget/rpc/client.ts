import { commandPayload, validateCommand, type AssistantCommand, type CommandResult } from "../contracts/commands";

export type PerformRpc = (params: {
  destinationIdentity: string;
  method: string;
  payload: string;
  responseTimeout?: number;
}) => Promise<string>;

export const DEFAULT_RPC_TIMEOUT_MS = 8000;

/**
 * Send one UI command to the agent. It never throws: the widget shows `error` instead.
 * Commands the worker would reject are refused here, so a bad tap costs no round trip.
 */
export function createAssistantRpc(
  perform: PerformRpc,
  agentIdentity: () => string | undefined,
  timeoutMs = DEFAULT_RPC_TIMEOUT_MS,
) {
  return async function send(command: AssistantCommand): Promise<CommandResult> {
    const invalid = validateCommand(command);
    if (invalid) return { ok: false, error: invalid };
    const destinationIdentity = agentIdentity();
    if (!destinationIdentity) return { ok: false, error: "AGENT_UNAVAILABLE" };
    try {
      const raw = await perform({
        destinationIdentity,
        method: command.method,
        payload: commandPayload(command),
        responseTimeout: timeoutMs,
      });
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && "ok" in parsed) return parsed as CommandResult;
      return { ok: false, error: "BAD_RESPONSE" };
    } catch (error) {
      return { ok: false, error: error instanceof SyntaxError ? "BAD_RESPONSE" : "RPC_FAILED" };
    }
  };
}
