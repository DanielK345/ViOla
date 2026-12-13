import type { HangUpReason } from '../components/TicketDialog'

/**
 * What the operator typed or settled for **one** ticket.
 *
 * This lived as three loose pieces of state on `DispatcherLayout`, and nothing
 * reset them when the open call changed — only «Thu gọn» cleared the first.
 *
 * The reported bug: an operator closes a call, the next customer reaches them,
 * and the fresh ticket opens saying «Đã ghi nhận khách rời máy & lưu vào lịch
 * sử» — the panel from the call before. Worse than it looks, because closing a
 * call unmounts its own ticket, so that panel was only ever seen on the wrong
 * call.
 *
 * The reason and the note did *not* leak, and the reason is worth writing
 * down: the «Ngắt máy» button blanked both every time it opened the dialog.
 * One click handler was carrying the whole invariant. Keying the scratch to
 * its call moves that from «a handler remembers» to «cannot be read at all»,
 * which is the point — one caller's note reaching another caller's history is
 * not a class of bug worth leaving to a `setState` someone might tidy away.
 *
 * Adding a reset to `handleSelectCall` would have fixed the paths that existed
 * that day and broken again on the next one that moves `activeCallId`. Read
 * through {@link scratchFor} instead: a value belonging to another call is not
 * shown, not sent, and not reachable.
 */
export interface TicketScratch {
  /** The call it was entered for. `null` means nothing has been entered. */
  callId: string | null
  /** Set once the call is closed, so the panel can say which ending it was. */
  closedAs: HangUpReason | null
  hangUpReason: HangUpReason
  hangUpNote: string
}

/** «Khách ngắt máy» is the common answer and the safe default. */
export const BLANK_SCRATCH: TicketScratch = {
  callId: null,
  closedAs: null,
  hangUpReason: 'CUSTOMER_LEFT',
  hangUpNote: '',
}

/**
 * The scratch for this call, or a blank one.
 *
 * The whole guard: scratch entered for a different call reads as blank rather
 * than as this call's. Never returns a value whose `callId` disagrees with the
 * one asked for.
 */
export function scratchFor(scratch: TicketScratch, callId: string | null): TicketScratch {
  return scratch.callId !== null && scratch.callId === callId ? scratch : BLANK_SCRATCH
}
