import { formatVnd } from '@/lib/format'
import type { Booking } from '@/lib/types'

import { bookingRefOf } from './call-view-model'
import { shortPlace } from './address-text'

/**
 * The customer's home, as rows.
 *
 * Every field comes from `GET /bookings` for the signed-in masked phone —
 * there is no other source for a customer's own history, and nothing here is
 * padded when the list is short. A new customer sees an honest empty state,
 * not three sample trips.
 */

export interface TripRow {
  /** The booking id, for React keys. Never rendered raw — see `bookingRefOf`. */
  id: string
  /** Readable reference, e.g. `CA-20260823-AHD9`. */
  ref: string
  /** `23/08 · 14:31` — compact enough to sit in a fixed-width column. */
  when: string
  /** Folded for the row — see `shortPlace`. */
  pickup: string
  destination: string
  /** The whole normalized address, for the tooltip. */
  pickupFull: string
  destinationFull: string
  vehicleLabel: string
  fare: string
  /** True while this ride is still the current one. */
  active: boolean
  /** Booked by a human operator rather than the agent. */
  byOperator: boolean
  /**
   * What tapping «Đi lại» says into the conversation.
   *
   * It is an utterance, not a booking: the gateway geocodes it again and asks
   * for the same confirmation it always asks for. A client that re-sent the
   * old candidates would be asserting an address the customer has not agreed
   * to *this* time (AGENTS.md — never invent or silently select an address).
   *
   * The phrasing is «Đặt xe từ … đến …» because that is the one the server's
   * reader understands. It used to say «Đón tôi ở …, đi …», which
   * `classify_intent` scores as UNKNOWN and whose pickup `extract_addresses`
   * drops entirely — so the shortcut opened a call and then asked the customer
   * what they wanted, which is the opposite of a shortcut. Keep this in step
   * with the server's conversation policy; the contract is pinned in
   * `tests/test_core/engine/test_policy.py`.
   */
  repeatUtterance: string
}

const TIME = new Intl.DateTimeFormat('vi-VN', {
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

/** `23/08 · 14:31`, from whatever separator the runtime's locale data uses. */
export function compactWhen(epochMs: number): string {
  const parts = TIME.formatToParts(new Date(epochMs))
  const pick = (type: string) => parts.find((part) => part.type === type)?.value ?? '--'
  return `${pick('day')}/${pick('month')} · ${pick('hour')}:${pick('minute')}`
}

export function tripRowFrom(booking: Booking): TripRow {
  return {
    id: booking.id,
    ref: bookingRefOf(booking.id),
    when: compactWhen(booking.createdAt),
    pickup: shortPlace(booking.pickup.displayAddress),
    destination: shortPlace(booking.destination.displayAddress),
    pickupFull: booking.pickup.displayAddress,
    destinationFull: booking.destination.displayAddress,
    vehicleLabel: booking.vehicleLabel,
    fare: formatVnd(booking.fare.amount),
    active: booking.status === 'CONFIRMED',
    byOperator: booking.bookedBy === 'operator',
    repeatUtterance: `Đặt xe từ ${booking.pickup.displayAddress} đến ${booking.destination.displayAddress}`,
  }
}

/**
 * The three most recent rides, newest first.
 *
 * Three because that is what the approved design's footer holds without the
 * call button losing the centre of the screen (`direction-approved.md`). The
 * endpoint promises no ordering, so this sorts rather than trusting it.
 */
export function recentTripsOf(bookings: Booking[], limit = 3): TripRow[] {
  return [...bookings]
    .sort((left, right) => right.createdAt - left.createdAt)
    .slice(0, limit)
    .map(tripRowFrom)
}
