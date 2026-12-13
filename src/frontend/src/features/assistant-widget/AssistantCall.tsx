import { RoomAudioRenderer, useAgent, useLocalParticipant, useSessionMessages } from "@livekit/components-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BookingPanel } from "@/features/booking-map/components/BookingPanel";
import { createRoutePreviewFetcher } from "@/features/booking-map/lib/routePreview";
import { DEV_TILES } from "@/features/booking-map/lib/tiles";
import { CallControls } from "./components/CallControls";
import { ConnectionStatus } from "./components/ConnectionStatus";
import { PostBookingNotice } from "./components/PostBookingNotice";
import { TextFallback } from "./components/TextFallback";
import { TranscriptList } from "./components/TranscriptList";
import type { AssistantHostHandlers, AssistantWidgetConfig } from "./config";
import type { AssistantCommand } from "./contracts/commands";
import { connectionView, hasBeenLive, type AgentConnectionState } from "./lib/connection";
import { transcriptRows } from "./lib/transcript";
import { micBlocked as isMicBlocked, useMicAvailability } from "./lib/useMicAvailability";
import { useAssistantRpc } from "./rpc/useAssistantRpc";
import { useBookingSnapshot } from "./state/useBookingSnapshot";

const RESTART_DELAY_MS = 1200;
const AGENT_AWAY: ReadonlySet<string> = new Set(["disconnected", "failed", "connecting", "pre-connect-buffering"]);

type Props = {
  config: AssistantWidgetConfig;
  handlers: AssistantHostHandlers;
  sessionId: string | null;
  onClose: () => void;
  onRetry: () => void;
  autoRetry: boolean;
};

/** The call UI. Must render inside a LiveKit `SessionProvider`. */
export function AssistantCall({ config, handlers, sessionId, onClose, onRetry, autoRetry }: Props) {
  const agent = useAgent();
  const { messages } = useSessionMessages();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const snapshot = useBookingSnapshot(sessionId);
  const send = useAssistantRpc();
  const mic = useMicAvailability();
  const micIsBlocked = isMicBlocked(mic);

  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [wasLive, setWasLive] = useState(false);
  const announcedBooking = useRef<string | null>(null);
  const restartedBooking = useRef<string | null>(null);

  const agentState = agent.state as AgentConnectionState;
  const bookingCompleted = Boolean(snapshot?.booking);
  const handoffConnected = snapshot?.handoff?.status === "connected";
  const view = connectionView({
    agentState,
    failureReasons: agent.failureReasons ?? undefined,
    wasLive,
    bookingCompleted,
    handoffConnected,
    autoRetry,
  });

  useEffect(() => {
    if (hasBeenLive(agentState)) setWasLive(true);
  }, [agentState]);

  useEffect(() => {
    const bookingId = snapshot?.booking?.booking_id ?? null;
    if (bookingId && announcedBooking.current !== bookingId) {
      announcedBooking.current = bookingId;
      handlers.onBookingCreated?.(bookingId);
    }
  }, [snapshot?.booking?.booking_id, handlers]);

  useEffect(() => {
    const support = snapshot?.support;
    if (support?.stage !== "restart_requested" || !handlers.onRestartRequested) return;
    if (restartedBooking.current === support.booking_id) return;
    if (agentState === "thinking" || agentState === "speaking") return;
    const timeoutId = window.setTimeout(() => {
      restartedBooking.current = support.booking_id;
      void Promise.resolve(handlers.onRestartRequested?.()).then((created) => {
        if (created === false) restartedBooking.current = null;
      });
    }, RESTART_DELAY_MS);
    return () => window.clearTimeout(timeoutId);
  }, [agentState, snapshot?.support, handlers]);

  useEffect(() => {
    if (view.autoRetryDelayMs === null) return;
    const timeoutId = window.setTimeout(onRetry, view.autoRetryDelayMs);
    return () => window.clearTimeout(timeoutId);
  }, [view.autoRetryDelayMs, onRetry]);

  const fetchRoute = useMemo(
    () =>
      sessionId
        ? createRoutePreviewFetcher({ apiBaseUrl: config.apiBaseUrl, sessionId, getAccessToken: config.getAccessToken })
        : undefined,
    [config.apiBaseUrl, config.getAccessToken, sessionId],
  );

  const sendCommand = useCallback((command: AssistantCommand) => send(command), [send]);
  const sendText = useCallback((text: string) => send({ method: "text.input", text }), [send]);
  const items = useMemo(() => transcriptRows(messages, localParticipant.identity), [messages, localParticipant.identity]);
  const toggleMic = useCallback(
    () => void localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled),
    [isMicrophoneEnabled, localParticipant],
  );

  return (
    <div className="relative flex h-full w-full flex-col gap-4 overflow-y-auto rounded-3xl bg-white p-5 shadow-2xl">
      <RoomAudioRenderer muted={speakerMuted} />
      <ConnectionStatus view={view} autoRetry={autoRetry} onRetry={onRetry} />

      <BookingPanel
        snapshot={snapshot}
        onCommand={sendCommand}
        tiles={config.tiles ?? DEV_TILES}
        fetchRoute={fetchRoute}
        disabled={AGENT_AWAY.has(agentState)}
      />
      <PostBookingNotice support={snapshot?.support} />

      <TranscriptList items={items} />
      <TextFallback onSend={sendText} micBlocked={micIsBlocked} disabled={AGENT_AWAY.has(agentState)} />
      <CallControls
        micEnabled={isMicrophoneEnabled}
        micBlocked={micIsBlocked}
        speakerMuted={speakerMuted}
        onToggleMic={toggleMic}
        onToggleSpeaker={() => setSpeakerMuted((value) => !value)}
        onEnd={onClose}
      />
      {handlers.renderOverlay?.({ snapshot })}
    </div>
  );
}
