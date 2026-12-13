import { bookingSnapshotSchema, type BookingSnapshot } from "../contracts/snapshot";

export const PICKUP = {
  place_id: "goong:pickup",
  display_name: "Hồ Hoàn Kiếm",
  address: "Đinh Tiên Hoàng, Hoàn Kiếm, Hà Nội",
  provider: "goong",
  city: "Hà Nội",
  lat: 21.0285,
  lng: 105.8542,
};

export const DROPOFF = {
  place_id: "goong:dropoff",
  display_name: "Sân bay Nội Bài",
  address: "Phú Minh, Sóc Sơn, Hà Nội",
  provider: "goong",
  city: "Hà Nội",
  lat: 21.2187,
  lng: 105.8042,
};

export function snapshot(overrides: Record<string, unknown> = {}): BookingSnapshot {
  return bookingSnapshotSchema.parse({ session_id: "ses_1", revision: 1, ...overrides });
}
