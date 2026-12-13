export type AgentConnectionState =
  | "disconnected"
  | "connecting"
  | "pre-connect-buffering"
  | "initializing"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "failed";

const LIVE_STATES: ReadonlySet<string> = new Set(["initializing", "idle", "listening", "thinking", "speaking"]);

export const STATE_LABELS: Record<AgentConnectionState, string> = {
  disconnected: "Đã ngắt kết nối",
  connecting: "Đang kết nối",
  "pre-connect-buffering": "Đang mở micro",
  initializing: "Tổng đài đang vào phòng",
  idle: "Đang khởi tạo",
  listening: "Đang nghe bạn",
  thinking: "Đang xử lý",
  speaking: "Đang trả lời",
  failed: "Kết nối thất bại",
};

/** True once the agent has been in the room, so a later "disconnected" means a drop and not a start. */
export function hasBeenLive(state: string): boolean {
  return LIVE_STATES.has(state);
}

export type ConnectionInput = {
  agentState: AgentConnectionState;
  failureReasons?: readonly string[];
  wasLive: boolean;
  bookingCompleted: boolean;
  handoffConnected: boolean;
  autoRetry: boolean;
};

export type ConnectionView = {
  label: string;
  connectionLost: boolean;
  showRecovery: boolean;
  recoveryMessage: string | null;
  /** Delay before one automatic reconnect attempt, or null when none should be scheduled. */
  autoRetryDelayMs: number | null;
};

/**
 * What the header should say. LiveKit gets a chance to reconnect on its own before the widget
 * creates a new Room, and a booked trip is never retried.
 */
export function connectionView(input: ConnectionInput): ConnectionView {
  const providerFailed = input.agentState === "failed" && Boolean(input.failureReasons?.length);
  const connectionLost = input.wasLive && input.agentState === "disconnected" && !input.handoffConnected;
  const showRecovery = !input.bookingCompleted && !input.handoffConnected && (providerFailed || connectionLost);

  let label: string = STATE_LABELS[input.agentState];
  if (input.bookingCompleted) label = "Đã đặt chuyến thành công";
  else if (input.handoffConnected) label = "Đã kết nối tổng đài viên";
  else if (connectionLost && input.autoRetry) label = "Mất kết nối, đang khôi phục phiên…";

  const shouldRetry = input.autoRetry && !input.bookingCompleted && (providerFailed || connectionLost);
  return {
    label,
    connectionLost,
    showRecovery,
    recoveryMessage: showRecovery
      ? connectionLost
        ? "Kết nối cuộc gọi bị gián đoạn. Thông tin đặt xe đã nhập vẫn được giữ lại."
        : "Dịch vụ thoại đang tạm thời gián đoạn. Bạn có thể tạo lại cuộc gọi hoặc tiếp tục bằng tin nhắn."
      : null,
    autoRetryDelayMs: shouldRetry ? (connectionLost ? 4000 : 1500) : null,
  };
}
