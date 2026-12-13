import { useAgent, useLocalParticipant } from "@livekit/components-react";
import { useMemo, useRef } from "react";
import { createAssistantRpc } from "./client";

/** `send(command)` for the current call. Resolves with `{ ok: false, error }` instead of throwing. */
export function useAssistantRpc() {
  const agent = useAgent();
  const { localParticipant } = useLocalParticipant();
  const identity = useRef<string | undefined>(undefined);
  identity.current = agent.state === "disconnected" ? undefined : agent.identity;

  return useMemo(
    () => createAssistantRpc((params) => localParticipant.performRpc(params), () => identity.current),
    [localParticipant],
  );
}
