import { SessionProvider, useSession } from "@livekit/components-react";
import { Room } from "livekit-client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AssistantCall } from "./AssistantCall";
import type { AssistantHostHandlers, AssistantWidgetConfig } from "./config";
import { newCallId } from "./lib/callId";
import { buildTokenSource } from "./lib/tokenSource";

type Props = {
  config: AssistantWidgetConfig;
  handlers?: AssistantHostHandlers;
  /** The host's booking session id; snapshots from any other session are ignored. */
  sessionId: string | null;
  onClose: () => void;
  onRetry: () => void;
  /** True for the first attempt: the widget may reconnect once on its own. */
  autoRetry: boolean;
};

const NO_HANDLERS: AssistantHostHandlers = {};
const AGENT_CONNECT_TIMEOUT_MS = 20_000;

/**
 * One call attempt: a LiveKit room, the agent dispatch and the call UI. The host remounts it with a
 * new key to retry, so a failed Room is never reused.
 */
export function AssistantWidget({ config, handlers = NO_HANDLERS, sessionId, onClose, onRetry, autoRetry }: Props) {
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const callId = useMemo(() => newCallId(), []);
  const tokenSource = useMemo(() => buildTokenSource(config.tokenEndpoint, config.getAccessToken), [config]);
  const room = useMemo(() => new Room({ audioCaptureDefaults: config.audioCaptureDefaults }), [config.audioCaptureDefaults]);
  const session = useSession(tokenSource, {
    room,
    agentName: config.agentName,
    participantAttributes: { "alosm.call_id": callId },
    agentConnectTimeoutMilliseconds: AGENT_CONNECT_TIMEOUT_MS,
  });
  const sessionRef = useRef(session);
  sessionRef.current = session;

  useEffect(() => {
    let active = true;
    void sessionRef.current.start({ tracks: { microphone: { enabled: true } } }).catch((error: unknown) => {
      if (active) setConnectionError(error instanceof Error ? error.message : "Không thể kết nối cuộc gọi.");
    });
    return () => {
      active = false;
      void sessionRef.current.end();
    };
  }, [tokenSource]);

  const endCall = useCallback(() => void sessionRef.current.end().finally(onClose), [onClose]);
  const retryCall = useCallback(() => void sessionRef.current.end().finally(onRetry), [onRetry]);

  if (connectionError) {
    return (
      <div className="rounded-3xl bg-white p-6 text-center shadow-2xl">
        <p role="alert" className="text-sm text-rose-600">{connectionError}</p>
        <div className="mt-4 flex justify-center gap-3">
          <button type="button" onClick={retryCall} className="rounded-xl bg-teal-600 px-4 py-2 text-white">
            Tạo lại cuộc gọi
          </button>
          <button type="button" onClick={endCall} className="rounded-xl bg-slate-900 px-4 py-2 text-white">
            Đóng
          </button>
        </div>
      </div>
    );
  }

  return (
    <SessionProvider session={session}>
      {handlers.renderDiagnostics?.(room)}
      <AssistantCall
        config={config}
        handlers={handlers}
        sessionId={sessionId}
        onClose={endCall}
        onRetry={retryCall}
        autoRetry={autoRetry}
      />
    </SessionProvider>
  );
}
