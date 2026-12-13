import { API_BASE_URL } from "@/app/config/api";
import { getAccessToken } from "@/features/auth/storage";
import type { AssistantWidgetConfig } from "@/features/assistant-widget";
import { tilesFromEnv } from "@/features/booking-map/lib/tiles";
import { LIVEKIT_AGENT_NAME } from "./tokenSource";

/** How AloSM's own app hosts the assistant widget. A different ride app passes its own values here. */
export const aloSMWidgetConfig: AssistantWidgetConfig = {
  tokenEndpoint: `${API_BASE_URL}/api/v1/livekit/token`,
  apiBaseUrl: API_BASE_URL,
  getAccessToken,
  agentName: LIVEKIT_AGENT_NAME,
  tiles: tilesFromEnv(import.meta.env as Record<string, string | undefined>),
  audioCaptureDefaults: {
    autoGainControl: true,
    echoCancellation: true,
    noiseSuppression: true,
    voiceIsolation: true,
  },
};
