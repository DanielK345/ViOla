import { quickSaysFor, statusLead } from '@/lib/call-copy'
import { CALL_STATUS_LABEL } from '@/lib/labels'
import { milestoneOf } from '@/lib/milestone'
import type {
  AddressSlot,
  Booking,
  CallSnapshot,
  FareQuote,
  TranscriptEntry,
  VehicleOption,
} from '@/lib/types'

import { INITIAL_DRIVER } from '../data'
import type { BookingState, CarOption, LocationPoint, VoiceState } from '../types'

/**
 * The prototype's view model, computed from what the gateway published.
 *
 * The gg-studio components take two objects — `BookingState` and `VoiceState`
 * — and draw them. Those objects were local state a demo advanced on click.
 * Here they are **derived, never stored**: every field below is a pure
 * function of one `CallSnapshot` plus device facts (mic open, audio muted,
 * seconds elapsed) that no snapshot can carry.
 *
 * That is the whole reason this file exists instead of `setBooking(...)` calls
 * spread through a console component. The gateway owns the conversation; a
 * second copy of it in the browser would eventually disagree with what the
 * agent just said out loud.
 *
 * ## What is still a constant
 *
 * Marked `SIMULATED` below, and marked on screen with `SimulatedValue` /
 * `SimulatedBlock`. The audit in
 * `design/directions/gg-studio/fe-data-audit.md` lists every one; nothing here
 * invents a value the backend could have supplied.
 */

/** One `AddressSlot` as the prototype's address card wants it. */
export function locationFromSlot(slot: AddressSlot): LocationPoint | null {
  const candidate = slot.selected
  if (!candidate) {
    // A raw utterance is not an address. Showing it as one would be the client
    // asserting a normalization the geocoder never made.
    return slot.raw
      ? {
          name: slot.raw,
          address: slot.raw,
          wardDistrictCity: 'Đang xác minh địa chỉ…',
          status: 'pending',
        }
      : null
  }

  return {
    id: candidate.id,
    name: candidate.displayAddress,
    address: candidate.displayAddress,
    wardDistrictCity: [candidate.ward, candidate.district, candidate.city]
      .filter((part): part is string => Boolean(part))
      .join(' · '),
    // `ok` draws the green «đã xác nhận» chip; `now` draws the highlighted
    // "waiting on you" card. Only an explicit confirmation earns the former.
    status: slot.confirmed ? 'ok' : 'now',
    lat: candidate.lat,
    lng: candidate.lng,
  }
}

function locationFromBooking(candidate: Booking['pickup']): LocationPoint {
  return {
    id: candidate.id,
    name: candidate.displayAddress,
    address: candidate.displayAddress,
    wardDistrictCity: [candidate.ward, candidate.district, candidate.city]
      .filter((part): part is string => Boolean(part))
      .join(' · '),
    status: 'ok',
    lat: candidate.lat,
    lng: candidate.lng,
  }
}

/**
 * Vietnamese for the number of seats, because that is what a customer says.
 * Anything unmapped falls back to the label the server gave.
 */
function sayPromptFor(vehicle: VehicleOption): string {
  if (vehicle.seats === 4) return 'xe bốn chỗ'
  if (vehicle.seats === 7) return 'xe bảy chỗ'
  return vehicle.label.toLowerCase()
}

/**
 * The selector rows: one per vehicle class the gateway offers, priced by
 * `POST /fares/quote` rather than by the three amounts `data.ts` hard-coded.
 *
 * SIMULATED: `etaPickupMinutes` — how long until a car reaches the pickup.
 * `FareQuote.eta_minutes` is the length of the *trip*, a different quantity,
 * so it is left at 0 and the selector hides the row rather than passing off
 * one number as the other.
 */
export function carOptionsFrom(
  vehicles: VehicleOption[],
  quotes: Record<string, FareQuote>,
): CarOption[] {
  return vehicles.map((vehicle) => {
    const quote = quotes[vehicle.id] ?? null
    return {
      id: vehicle.id,
      name: vehicle.label,
      category: `${vehicle.seats} chỗ`,
      seats: `${vehicle.seats} chỗ`,
      priceFormatted: quote ? `${quote.amount.toLocaleString('vi-VN')} ₫` : '—',
      priceNumber: quote?.amount ?? 0,
      sayPrompt: sayPromptFor(vehicle),
      etaPickupMinutes: 0,
    }
  })
}

/**
 * A booking reference a person can read out loud.
 *
 * `Booking.id` is the idempotency key the domain builds — `call_id` plus both
 * geocoder place ids plus the vehicle id.
 * Against Goong that is ~250 characters of base64 with no spaces, and
 * `CallSnapshot.tripReference` is set to the same string Printed whole it cannot wrap, so it
 * pushed the arrival panel 356px wider than its own frame.
 *
 * The readable part is the first segment: the call id, e.g. `CA-20260823-IW48`.
 * The rest is machine plumbing — kept in `bookingRefFull` for copy and tooltip,
 * never rendered as the reference itself.
 */
export function bookingRefOf(id: string | null | undefined): string {
  if (!id) return '—'
  const head = id.split(':')[0]?.trim()
  if (!head) return '—'
  // Short enough to be a reference already (a real code, not a composite key).
  if (id.length <= 24) return id
  // Still unreasonable after the split: show a head-and-tail elision rather
  // than a line of base64.
  if (head.length > 24) return `${head.slice(0, 12)}…${head.slice(-4)}`
  return head
}

export interface BookingStateInput {
  snapshot: CallSnapshot
  vehicles: VehicleOption[]
  quotes: Record<string, FareQuote>
  booking: Booking | null
  /** Seconds since the call screen opened — a device fact, not a snapshot one. */
  elapsedSeconds: number
  /** Whether TTS playback is muted; also a device fact. */
  audioMuted: boolean
}

export function bookingStateFrom({
  snapshot,
  vehicles,
  quotes,
  booking,
  elapsedSeconds,
  audioMuted,
}: BookingStateInput): BookingState {
  const selectedIndex = vehicles.findIndex((vehicle) => vehicle.id === snapshot.vehicleId)
  const selectedQuote =
    snapshot.fare ?? (snapshot.vehicleId ? (quotes[snapshot.vehicleId] ?? null) : null)

  return {
    // Derived from the published state, never advanced by a click.
    stage: milestoneOf(snapshot),
    statusLabel: CALL_STATUS_LABEL[snapshot.status],
    isCompleted: snapshot.status === 'COMPLETED',
    pickup: booking ? locationFromBooking(booking.pickup) : locationFromSlot(snapshot.pickup),
    destination: booking ? locationFromBooking(booking.destination) : locationFromSlot(snapshot.destination),
    // -1, not 0, while the customer has not chosen: folding "none" onto the
    // first car had the selector draw «Xe 4 chỗ» as picked before anyone said
    // it, and a screen that shows a choice nobody made is a screen the customer
    // has to argue with.
    selectedCarIndex: selectedIndex,
    bookingCode: bookingRefOf(booking?.id ?? snapshot.tripReference),
    bookingCodeFull: booking?.id ?? snapshot.tripReference ?? null,
    // SIMULATED — no driver identity, rating, plate-with-model, position or
    // pickup ETA exists on the wire. Kept whole so the arrival screen still
    // reads as designed; the screen frames it as simulated.
    driver: INITIAL_DRIVER,
    // The booking is the authority once it exists; the snapshot carries the
    // answer before that, and after an operator books it carries it too.
    schedule: booking?.schedule ?? snapshot.schedule ?? null,
    callDurationSeconds: elapsedSeconds,
    isCallMuted: audioMuted,
    routeDistanceKm: selectedQuote?.distanceKm ?? 0,
    estimatedTripMinutes: selectedQuote?.etaMinutes ?? 0,
  }
}

export interface VoiceStateInput {
  snapshot: CallSnapshot
  /** True while TTS audio is playing. */
  speaking: boolean
  /** True when the microphone is open and streaming. */
  listening: boolean
  /** Partial STT hypothesis for the turn in progress. */
  liveTranscript: string
  lastAgentLine: TranscriptEntry | null
  micLevel: number
}

export function voiceStateFrom({
  snapshot,
  speaking,
  listening,
  liveTranscript,
  lastAgentLine,
  micLevel,
}: VoiceStateInput): VoiceState {
  return {
    isListening: listening,
    isSpeaking: speaking,
    orbState: speaking ? 'talking' : listening ? 'hearing' : 'idle',
    statusLead: statusLead(snapshot, { speaking, listening }),
    agentSpokenText: lastAgentLine?.text ?? '',
    userHeardText: liveTranscript,
    audioLevel: micLevel,
    // Every chip corresponds to a transition the server will accept — see
    // `lib/call-copy.ts`. No canned addresses, ever.
    quickSays: quickSaysFor(snapshot).map((item) => ({ text: item.text, isAlt: item.alt })),
  }
}

/** The most recent thing the agent said, for the speech bubble. */
export function lastAgentLineOf(transcript: TranscriptEntry[]): TranscriptEntry | null {
  for (let index = transcript.length - 1; index >= 0; index -= 1) {
    const entry = transcript[index]
    if ((entry.role === 'agent' || entry.role === 'operator') && entry.final) return entry
  }
  return null
}
