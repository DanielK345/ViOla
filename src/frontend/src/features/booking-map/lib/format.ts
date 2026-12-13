const vnd = new Intl.NumberFormat("vi-VN");

/** 85000 -> "85.000 ₫". Other currencies fall back to the ISO code. */
export function formatMoney(amount: number, currency: string): string {
  const text = vnd.format(amount);
  return currency === "VND" ? `${text} ₫` : `${text} ${currency}`;
}

export function formatDistance(km: number): string {
  return `${km.toFixed(1).replace(".", ",")} km`;
}

export function formatEta(minutes: number): string {
  if (minutes < 1) return "dưới 1 phút";
  if (minutes < 60) return `${minutes} phút`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} giờ ${rest} phút` : `${hours} giờ`;
}

/** Badge for a drawn route. A provider that reports no duration reports none: zero is never rounded up. */
export function formatRouteSummary(route: { distanceMeters: number; durationSeconds: number }): string | null {
  const parts: string[] = [];
  if (route.distanceMeters > 0) parts.push(formatDistance(route.distanceMeters / 1000));
  if (route.durationSeconds > 0) parts.push(formatEta(Math.round(route.durationSeconds / 60)));
  return parts.length ? parts.join(" · ") : null;
}

export const VEHICLE_LABEL: Record<string, string> = {
  MOTORBIKE: "Xe máy",
  CAR_4: "Ô tô 4 chỗ",
  CAR_7: "Ô tô 7 chỗ",
  LUXURY: "Xe sang",
};

/** Pickup time for the schedule row; ISO with offset in, local Vietnam time out. */
export function formatPickupTime(iso: string | null | undefined, timeZone = "Asia/Ho_Chi_Minh"): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  }).format(date);
}
