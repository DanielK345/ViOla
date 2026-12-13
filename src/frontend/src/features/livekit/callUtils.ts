import {
  type BookingSlotKey,
  type BookingSlotStatus,
  type BookingState,
  type ClarificationTarget,
} from "./contracts";

export function generateUUID(): string {
  if (
    typeof globalThis !== "undefined" &&
    globalThis.crypto &&
    typeof globalThis.crypto.randomUUID === "function"
  ) {
    return globalThis.crypto.randomUUID();
  }

  // RFC4122-compatible UUID v4 fallback
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export const voiceAudioCaptureDefaults = {
  autoGainControl: true,
  echoCancellation: true,
  noiseSuppression: true,
  voiceIsolation: true,
} as const;

export const stateLabels = {
  disconnected: "Đã ngắt kết nối",
  connecting: "Đang kết nối",
  "pre-connect-buffering": "Đang mở micro",
  initializing: "Tổng đài đang vào phòng",
  idle: "Đang khởi tạo",
  listening: "Đang nghe bạn",
  thinking: "Đang xử lý",
  speaking: "Đang trả lời",
  failed: "Kết nối thất bại",
} as const;

export const LIVEKIT_TEXT_SEND_TIMEOUT_MS = 10_000;

export function clarificationTargetForMessage(message: string): ClarificationTarget | null {
  const normalized = message.toLocaleLowerCase("vi");
  if (!normalized.includes("số thứ tự")) return null;
  const targetMentions: Array<[ClarificationTarget, number]> = [
    ["pickup", normalized.lastIndexOf("điểm đón")],
    ["destination", normalized.lastIndexOf("điểm đến")],
    ["vehicle_type", normalized.lastIndexOf("loại xe")],
  ];
  const [target, position] = targetMentions.reduce(
    (latest, current) => current[1] > latest[1] ? current : latest,
    ["pickup", -1] as [ClarificationTarget, number],
  );
  return position >= 0 ? target : null;
}

export async function withTimeout<T>(promise: Promise<T>, timeoutMs: number): Promise<T> {
  let timeoutId: number | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<T>((_, reject) => {
        timeoutId = window.setTimeout(
          () => reject(new Error("Không nhận được phản hồi từ kết nối. Bạn vui lòng thử lại.")),
          timeoutMs,
        );
      }),
    ]);
  } finally {
    if (timeoutId !== undefined) window.clearTimeout(timeoutId);
  }
}

export function bookingSlotStatus(
  state: BookingState | null,
  key: BookingSlotKey,
): BookingSlotStatus {
  const explicit = state?.slot_statuses?.[key];
  if (explicit) return explicit;
  const hasLegacyValue = key === "pickup"
    ? Boolean(state?.pickup)
    : key === "destination"
      ? Boolean(state?.destination)
      : Boolean(state?.vehicle_type);
  return hasLegacyValue ? "resolved" : "missing";
}
