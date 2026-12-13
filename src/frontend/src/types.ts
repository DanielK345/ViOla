import type { RideSchedule } from './lib/types';

export interface LocationPoint {
  id?: string;
  name: string;
  address: string;
  wardDistrictCity: string;
  isCurrentLocation?: boolean;
  status: 'ok' | 'gps' | 'now' | 'pending';
  lat?: number;
  lng?: number;
}

export interface CarOption {
  id: string;
  name: string;
  category: string;
  seats: string;
  priceFormatted: string;
  priceNumber: number;
  sayPrompt: string;
  etaPickupMinutes: number;
  highlightBadge?: string;
  tag?: string;
}

export interface DriverInfo {
  id?: string;
  name: string;
  rating: number;
  tripCount: number;
  carModel: string;
  licensePlate: string;
  color: string;
  phone: string;
  avatarUrl: string;
  etaMinutes: number;
  distanceKm: number;
  statusText: string;
  status?: 'ready' | 'busy' | 'offline';
  currentLocationName?: string;
  lat?: number;
  lng?: number;
}

export interface QuickSayOption {
  text: string;
  isAlt?: boolean;
  actionIntent?: string;
}

export interface VoiceState {
  isListening: boolean;
  isSpeaking: boolean;
  orbState: 'talking' | 'hearing' | 'idle';
  statusLead: string;
  agentSpokenText: string;
  userHeardText: string;
  audioLevel: number;
  quickSays: QuickSayOption[];
}

export interface BookingState {
  /**
   * Derived from the published `CallSnapshot` by `live/call-view-model.ts`,
   * never advanced locally: 0 Xác định điểm · 1 Chọn xe · 2 Xác nhận cước ·
   * 3 Đón xe.
   */
  stage: number;
  statusLabel: string;
  isCompleted: boolean;
  /** Null until the geocoder has returned a candidate for this slot. */
  pickup: LocationPoint | null;
  destination: LocationPoint | null;
  /** Index into `cars`, or -1 while no class has been chosen yet. */
  selectedCarIndex: number;
  /** Readable reference — see `bookingRefOf`. Never the raw idempotency key. */
  bookingCode: string;
  /** The whole id, for copy and tooltip only. */
  bookingCodeFull?: string | null;
  driver: DriverInfo;
  /**
   * When the car was booked for, once a ride exists.
   *
   * The arrival screen reads differently for a scheduled ride: there is no
   * driver on the way and no ETA to show, because dispatch happens near the
   * pickup hour. Showing the arriving-driver card for a car booked tomorrow
   * puts a name, a plate and «7 phút» on screen that nothing stands behind.
   */
  schedule: RideSchedule | null;
  callDurationSeconds: number;
  isCallMuted: boolean;
  routeDistanceKm: number;
  estimatedTripMinutes: number;
}

export type DeviceViewMode = 'web' | 'app' | 'split';
export type AppUserRole = 'customer' | 'dispatcher' | 'admin';

/**
 * Who is signed in. Lives in memory only: this build has no gateway, no token
 * and no storage, so a reload is a sign-out.
 */
export interface DemoSession {
  role: AppUserRole;
  /** Chrome identity line: a masked phone, or an employee id. */
  identity: string;
}

export interface DispatchCall {
  /** Queue-entry id — accept and resolve both address the row by it. */
  id: string;
  /** Short human label for the call id, e.g. «CALL-4F21A0». */
  code?: string;
  customerName: string;
  customerPhone: string;
  customerType: 'VIP' | 'Thành viên' | 'Mới';
  pickupAddress: string;
  destinationAddress: string;
  /** Both ends folded onto one line for the queue table — see `shortRoute`. */
  routeShort?: string;
  carCategory: string;
  estimatedPrice: number;
  note: string;
  status: 'incoming' | 'in_call' | 'dispatched' | 'completed' | 'cancelled' | 'missed';
  callDuration: number;
  transcript: string[];
  aiConfidence: number;
  transferReason?: string;
  summary?: string;
  audioClarityPercent?: number;
  waitTimeFormatted?: string;
  dispatcherStatus?: 'waiting' | 'processing_nv1' | 'processing_nv2' | 'completed';
  /**
   * The customer hung up before this ticket was closed.
   *
   * A fact, not a status — the operator still owns the entry and still has to
   * record an outcome. See `QueueEntry.customerLeftAt`.
   */
  customerLeft?: boolean;
  assignedAgent?: string;
  assignedDriverId?: string;
  assignedDriverName?: string;
  assignedDriverPlate?: string;
  assignedDriverAvatar?: string;
  createdAt: string;
  callQualityScore?: number;
  rating?: number;
  /**
   * Who handled the call — a seat tag like `#001`, or «AloSM» when the agent
   * finished it alone. Kept as display text: the console speaks in seat tags
   * and the employee id only ever travels to the server.
   */
  handledBy?: string;
  /** Why the operator closed it, already in Vietnamese. Absent while open. */
  resolutionLabel?: string;
  /** What the operator typed for «Lý do khác». */
  resolutionNote?: string;
}

export interface AdminFleetMetric {
  totalRevenueToday: number;
  totalTripsToday: number;
  onlineDrivers: number;
  activeTrips: number;
  aiAccuracyPercent: number;
  avgDispatchTimeSeconds: number;
}
