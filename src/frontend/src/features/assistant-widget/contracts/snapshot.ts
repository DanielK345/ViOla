import { z } from "zod";

/** Booking snapshot v2. Mirrors `contracts/alosm.booking_state.v2.schema.json`; a test keeps them aligned. */
export const BOOKING_STATE_TOPIC_V2 = "alosm.booking_state.v2";

export const VEHICLE_TYPES = ["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"] as const;
export const vehicleTypeSchema = z.enum(VEHICLE_TYPES);
export type VehicleType = z.infer<typeof vehicleTypeSchema>;

export const placeViewSchema = z.strictObject({
  place_id: z.string(),
  display_name: z.string(),
  address: z.string(),
  provider: z.string(),
  city: z.string().nullish(),
  lat: z.number().min(-90).max(90).nullish(),
  lng: z.number().min(-180).max(180).nullish(),
});
export type PlaceView = z.infer<typeof placeViewSchema>;

export const addressSlotSchema = z.strictObject({
  raw: z.string().nullish(),
  candidates: z.array(placeViewSchema).default([]),
  selected: placeViewSchema.nullish(),
  confirmed: z.boolean().default(false),
});
export type AddressSlot = z.infer<typeof addressSlotSchema>;

export const vehicleOptionSchema = z.strictObject({
  value: vehicleTypeSchema,
  display_name: z.string(),
  subtitle: z.string(),
});

export const vehicleSlotSchema = z.strictObject({
  query: z.string().nullish(),
  options: z.array(vehicleOptionSchema).default([]),
  selected: vehicleTypeSchema.nullish(),
});
export type VehicleSlot = z.infer<typeof vehicleSlotSchema>;

export const quoteViewSchema = z.strictObject({
  quote_id: z.string(),
  amount: z.number().int().min(0),
  currency: z.string(),
  distance_km: z.number().min(0),
  eta_minutes: z.number().int().min(0),
  fingerprint: z.string(),
  expires_at: z.string().nullish(),
  estimated: z.boolean(),
});
export type QuoteView = z.infer<typeof quoteViewSchema>;

export const rideScheduleSchema = z.strictObject({
  kind: z.string().default("now"),
  pickup_at: z.string().nullish(),
  raw: z.string().nullish(),
  timezone: z.string().default("Asia/Ho_Chi_Minh"),
});
export type RideSchedule = z.infer<typeof rideScheduleSchema>;

export const bookingResultSchema = z.strictObject({
  booking_id: z.string(),
  status: z.string(),
  estimated_fare: z.number().int(),
  currency: z.string().default("VND"),
  eta_minutes: z.number().int(),
});
export type BookingResult = z.infer<typeof bookingResultSchema>;

export const handoffStateSchema = z.strictObject({
  handoff_id: z.string(),
  status: z.string().default("pending"),
  reason_code: z.string(),
  room_name: z.string().nullish(),
  operator_id: z.string().nullish(),
});
export type HandoffState = z.infer<typeof handoffStateSchema>;

export const postBookingSupportSchema = z.strictObject({
  booking_id: z.string(),
  stage: z.string().default("menu"),
  last_driver_request: z.string().max(240).nullish(),
  driver_request_count: z.number().int().default(0),
  eta_minutes: z.number().int(),
  distance_to_pickup_km: z.number(),
  elapsed_minutes: z.number().int().default(0),
});
export type PostBookingSupport = z.infer<typeof postBookingSupportSchema>;

export const voiceFailureSchema = z.strictObject({
  code: z.string(),
  message: z.string(),
  retryable: z.boolean().default(false),
  fallback_action: z.string().default("none"),
});
export type VoiceFailure = z.infer<typeof voiceFailureSchema>;

export const SNAPSHOT_STATUSES = [
  "IDLE",
  "COLLECTING",
  "QUOTED",
  "AWAITING_CONFIRMATION",
  "BOOKED",
  "HANDOFF",
  "ENDED",
] as const;
export type SnapshotStatus = (typeof SNAPSHOT_STATUSES)[number];

export const BOOKING_FIELDS = ["pickup", "destination", "vehicle_type"] as const;

export const bookingSnapshotSchema = z.strictObject({
  version: z.literal(2).default(2),
  session_id: z.string(),
  revision: z.number().int().min(0),
  status: z.enum(SNAPSHOT_STATUSES).default("IDLE"),
  intent: z.enum(["BOOK_RIDE", "FARE_ESTIMATE", "TRIP_STATUS", "UNKNOWN"]).default("UNKNOWN"),
  pickup: addressSlotSchema.default(() => addressSlotSchema.parse({})),
  dropoff: addressSlotSchema.default(() => addressSlotSchema.parse({})),
  schedule: rideScheduleSchema.nullish(),
  vehicle: vehicleSlotSchema.default(() => vehicleSlotSchema.parse({})),
  quote: quoteViewSchema.nullish(),
  booking: bookingResultSchema.nullish(),
  handoff: handoffStateSchema.nullish(),
  support: postBookingSupportSchema.nullish(),
  failure: voiceFailureSchema.nullish(),
  next_required_field: z.enum(BOOKING_FIELDS).nullish(),
  cancellation_confirmation_pending: z.boolean().default(false),
  recovered: z.boolean().default(false),
});
export type BookingSnapshot = z.infer<typeof bookingSnapshotSchema>;

/** Decode a data-channel payload. Returns null for anything that is not a valid v2 snapshot. */
export function parseSnapshot(payload: Uint8Array | string): BookingSnapshot | null {
  try {
    const text = typeof payload === "string" ? payload : new TextDecoder().decode(payload);
    const result = bookingSnapshotSchema.safeParse(JSON.parse(text));
    return result.success ? result.data : null;
  } catch {
    return null;
  }
}
