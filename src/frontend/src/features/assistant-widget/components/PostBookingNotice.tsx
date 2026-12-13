import type { PostBookingSupport } from "../contracts/snapshot";

/** Driver progress after a booking. Rendered from the snapshot only. */
export function PostBookingNotice({ support }: { support: PostBookingSupport | null | undefined }) {
  if (!support) return null;
  if (support.stage === "tracking") {
    return (
      <p className="rounded-lg bg-sky-50 p-2 text-sm font-medium text-sky-800">
        Tài xế còn {support.distance_to_pickup_km.toLocaleString("vi-VN")} km, dự kiến {support.eta_minutes} phút tới điểm đón.
      </p>
    );
  }
  if (support.stage === "driver_request_sent" && support.last_driver_request) {
    return (
      <p className="rounded-lg bg-emerald-50 p-2 text-sm font-medium text-emerald-800">
        Đã gửi cho tài xế: {support.last_driver_request}
      </p>
    );
  }
  return null;
}
