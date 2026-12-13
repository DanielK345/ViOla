import type { ReactNode } from "react";
import type { Room } from "livekit-client";
import type { MapTiles } from "@/features/booking-map/lib/tiles";
import type { BookingSnapshot } from "./contracts/snapshot";

/**
 * Everything the widget needs from its host. It reads no app context and no globals, so any ride app
 * can embed it by passing these props.
 */
export type AssistantWidgetConfig = {
  /** LiveKit token endpoint, e.g. `${api}/api/v1/livekit/token`. */
  tokenEndpoint: string;
  /** Base URL for the route preview call. Empty string means same origin. */
  apiBaseUrl: string;
  /** Bearer token for the host's API. Null when signed out; the widget then cannot start. */
  getAccessToken: () => string | null;
  /** Name of the LiveKit agent to dispatch. */
  agentName: string;
  /** Basemap. Defaults to a development-only tile source; production hosts must supply their own. */
  tiles?: MapTiles;
  audioCaptureDefaults?: {
    autoGainControl?: boolean;
    echoCancellation?: boolean;
    noiseSuppression?: boolean;
    voiceIsolation?: boolean;
  };
};

/** Callbacks into the host app. All optional: the widget works standalone. */
export type AssistantHostHandlers = {
  /** Fired once per booking when the worker reports it as created. */
  onBookingCreated?: (bookingId: string) => void;
  /**
   * The customer cancelled and asked to start over. The host resets its own session; the widget
   * calls this once per booking after the agent has finished speaking.
   */
  onRestartRequested?: () => Promise<boolean> | void;
  /** Extra UI over the call, e.g. the post-booking rating dialog. */
  renderOverlay?: (context: { snapshot: BookingSnapshot | null }) => ReactNode;
  /** Mounted inside the LiveKit session with the room, for diagnostics. */
  renderDiagnostics?: (room: Room) => ReactNode;
};
