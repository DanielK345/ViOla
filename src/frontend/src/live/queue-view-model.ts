import { formatDuration, formatTime } from '@/lib/format'
import {
  HANDOFF_REASON_LABEL,
  RESOLUTION_REASON_LABEL,
  TRANSCRIPT_ROLE_LABEL,
} from '@/lib/labels'
import type { AddressSlot, QueueEntry } from '@/lib/types'

import { shortRoute } from './address-text'

import type { DispatchCall } from '../types'

/**
 * One handoff, as the prototype's operator table wants it.
 *
 * `HandoffPayload` is the versioned contract between the agent and a human
 * (`docs/specs/02-architecture.md`, "HITL contract"). It carries the call id,
 * the **masked** phone, the reason, both address slots, the intent and its
 * confidence, a Vietnamese summary and the redacted transcript. That is the
 * closed set — anything the prototype drew that is not in that list has no
 * source, and is marked on screen rather than invented here.
 *
 * Two fields are deliberately blanked rather than filled with a constant:
 *
 *   - `customerName`. Every other simulated value is a number nobody will act
 *     on; a *name* attached to a real caller's masked phone is a claim about
 *     who is on the line. A wrong one is worse than an empty one.
 *   - `customerPhone`. The prototype printed full digits from `data.ts`. The
 *     payload only ever carries `customer_phone_masked`, and that is what goes
 *     on screen — the raw number does not exist on this side of the boundary
 *     (AGENTS.md, PII invariant).
 */

/**
 * Where a row sits on the board, lowest first.
 *
 * Ordered by what the operator has to *do*, not by what the row is:
 *
 *   0. someone is on the line, waiting — the only rows with a person hearing
 *      silence right now, so nothing outranks them;
 *   1. the caller hung up — no one is waiting, but the row still needs closing
 *      before the seat holding it can take anything else;
 *   2. work already in hand, then other seats' work, then finished rows.
 *
 * A hung-up row keeps its place in band 1 whether it is still `waiting` or
 * already accepted: in both cases the queue is holding something that can only
 * be finished, never answered.
 */
/**
 * Hàng này có đúng là một người đang chờ nghe máy không.
 *
 * WAITING mà khách đã cúp thì không phải người đang chờ — đó là một hồ sơ còn
 * mở, chờ tổng đài viên đóng lại. Đếm nó vào ô «Hàng đợi N chờ» là báo cho cả
 * ca trực một khối lượng việc không có thật: hàng đợi của bản demo này có 44
 * dòng WAITING nhưng 29 dòng khách đã bỏ máy.
 *
 * Cùng một luật với `waiting_ahead` ở gateway, để con số khách đọc trên màn
 * của họ và con số tổng đài viên đọc trên bảng không nói hai chuyện khác nhau.
 *
 * Những hàng đó **không biến mất khỏi bảng** — chúng vẫn cần được đóng. Chúng
 * nằm ở «Tất cả», ngay dưới nhóm đang chờ thật (`queuePriority` xếp chúng vào
 * bậc 1), mang thẻ «Đã cúp» đỏ nhạt.
 */
export function isStillWaiting(call: DispatchCall): boolean {
  const waiting = !call.dispatcherStatus || call.dispatcherStatus === 'waiting'
  return waiting && !call.customerLeft
}

export function queuePriority(call: DispatchCall): number {
  const done = call.dispatcherStatus === 'completed' || call.status === 'completed'
  if (done) return 4
  if (call.customerLeft) return 1
  if (!call.dispatcherStatus || call.dispatcherStatus === 'waiting') return 0
  if (call.dispatcherStatus === 'processing_nv1') return 2
  return 3
}

const STATUS: Record<QueueEntry['status'], DispatchCall['status']> = {
  WAITING: 'incoming',
  ACCEPTED: 'in_call',
  RESOLVED: 'completed',
  ABANDONED: 'cancelled',
}

/**
 * The operator's seat, as the board says it: `nv001` → `#001`.
 *
 * A seat tag has to stay short. It sits in a table cell next to a status word,
 * and every row on the board carries one — so it is a number where there is a
 * number, and initials where there is not.
 *
 * The fallback used to be the whole login, uppercased. That is fine for
 * `nv001` and wrong the moment somebody signs in as something wordy: the demo
 * login accepts any employee id, so "TONG DAI A" became the chip
 * `#TONG DAI A`, which wrapped the column and read like shouting. Initials
 * keep the shape of a seat — `#TDA` — and still tell two operators apart.
 *
 * Two consoles comparing `nv001` against `NV001` must agree, hence the
 * normalisation rather than printing the raw value.
 */
export function operatorTagOf(raw: string | null | undefined): string | undefined {
  const value = raw?.trim()
  if (!value) return undefined

  const digits = value.replace(/\D/g, '')
  if (digits) return `#${digits.slice(-3).padStart(3, '0')}`

  // No number anywhere: initials of each word, capped so the column holds.
  const initials = value
    .split(/[\s._-]+/)
    .filter(Boolean)
    .map((word) => word[0])
    .join('')
    .toUpperCase()
    .slice(0, 4)
  return initials ? `#${initials}` : undefined
}

function addressOf(slot: AddressSlot): string {
  return slot.selected?.displayAddress ?? slot.raw ?? '—'
}

/** Short, stable label for a call id that is a uuid on the wire. */
export function callCodeOf(callId: string): string {
  const tail = callId.replace(/[^a-zA-Z0-9]/g, '').slice(-6).toUpperCase()
  return `CALL-${tail}`
}

/**
 * Who holds this row, as the board says it.
 *
 * `acceptedByOperatorId` first, and that ordering is the point.
 *
 * A `QueueEntry` carries two names for its holder. `acceptedBy` is whatever
 * string the accepting client sent — the gateway stores it verbatim
 * (`store.py`, `operator_name`). `acceptedByOperatorId` is set by the server
 * from the bearer token (`rest.py`, `actor.id`), so it cannot be chosen by the
 * caller and always looks like `op-nv002`.
 *
 * The board read the first one, and the two backends happen to put different
 * things there: the offline fake records the employee id, so `nv002` produced
 * `#002` and looked correct, while the live gateway records the display name,
 * so a real shift produced `#Tong dai A`. Same code, same screen, two answers
 * — because the field was never the seat.
 *
 * Reading the server-set id fixes all three at once: the tag is a seat again,
 * a client cannot spoof whose name is on a ticket, and an operator's personal
 * name stops being painted across a shared board (`AGENTS.md`, PII).
 */
function heldSeatOf(entry: QueueEntry): string | undefined {
  return operatorTagOf(entry.acceptedByOperatorId) ?? operatorTagOf(entry.acceptedBy)
}

/**
 * @param meCode the signed-in operator's employee id — the fallback for
 *   comparing seats when the entry predates `acceptedByOperatorId`.
 * @param meId the signed-in operator's `AuthUser.id`, which is what the
 *   gateway wrote onto the entry. Comparing ids is what lets the board tell
 *   «tôi đang xử lý» from «người khác đang xử lý»; a row held by someone else
 *   is not openable, because two operators editing one ticket would be two
 *   people promising one customer two different cars.
 */
export function dispatchCallFrom(
  entry: QueueEntry,
  now: number,
  meCode?: string | null,
  meId?: string | null,
): DispatchCall {
  const payload = entry.payload
  // What the operator actually booked, when they did. Preferred over the
  // payload for every field both carry: the payload holds what the agent knew
  // when it gave up, which may be the address the operator then corrected.
  const outcome = entry.outcome ?? null
  const heldBy = heldSeatOf(entry)
  const mySeat = operatorTagOf(meId) ?? operatorTagOf(meCode)
  const mine = heldBy !== undefined && heldBy === mySeat
  const dispatcherStatus: DispatchCall['dispatcherStatus'] =
    entry.status === 'WAITING'
      ? 'waiting'
      : entry.status === 'ACCEPTED'
        ? mine
          ? 'processing_nv1'
          : 'processing_nv2'
        : 'completed'
  const waitedMs = (entry.acceptedAt ?? now) - entry.enqueuedAt
  const waitedSeconds = Math.max(0, Math.round(waitedMs / 1000))

  return {
    // The queue-entry id, because every operator action addresses this row:
    // accept and resolve both take it.
    id: entry.id,
    code: callCodeOf(payload.callId),
    customerName: '—',
    // Told to the operator, not decided for them: the row stays theirs to
    // close. Set only by an explicit hang-up, so it never fires on a blip.
    customerLeft: entry.customerLeftAt != null,
    customerPhone: payload.customerPhoneMasked,
    customerType: 'Mới',
    pickupAddress: outcome?.pickupAddress ?? addressOf(payload.pickup),
    destinationAddress: outcome?.destinationAddress ?? addressOf(payload.destination),
    // One line for the board. Null while neither end has resolved — «— ➔ —»
    // tells an operator nothing they cannot see from the reason column.
    routeShort:
      outcome || payload.pickup.selected || payload.destination.selected
        ? shortRoute(
            outcome?.pickupAddress ?? addressOf(payload.pickup),
            outcome?.destinationAddress ?? addressOf(payload.destination),
          )
        : undefined,
    // Em dash and zero while no ride exists: a caller who hung up booked no
    // car at no price, and inventing either would misread the history board.
    carCategory: outcome?.vehicleLabel ?? '—',
    estimatedPrice: outcome?.fareAmount ?? 0,
    note: payload.summary,
    status: STATUS[entry.status],
    callDuration: waitedSeconds,
    transcript: payload.transcript.map(
      (line) => `${TRANSCRIPT_ROLE_LABEL[line.role] ?? line.role}: ${line.text}`,
    ),
    aiConfidence: payload.intentConfidence,
    transferReason: HANDOFF_REASON_LABEL[payload.reason],
    summary: payload.summary,
    audioClarityPercent:
      payload.lastSttConfidence === null ? undefined : Math.round(payload.lastSttConfidence * 100),
    waitTimeFormatted: formatDuration(waitedSeconds),
    dispatcherStatus,
    // After a close the seat is released, so the held seat is gone — the row
    // would forget who worked it. The outcome remembers.
    assignedAgent: heldBy ?? operatorTagOf(outcome?.bookedByOperator ?? null),
    // «ViOla» only when no human ever held this row. Every entry here reached
    // the queue, so that is rare — but a row released back and closed by the
    // agent later would otherwise name an operator who did not finish it.
    handledBy:
      heldBy ??
      operatorTagOf(outcome?.bookedByOperator ?? null) ??
      operatorTagOf(entry.acceptedBy ?? null) ??
      'ViOla',
    resolutionLabel: entry.resolutionReason
      ? RESOLUTION_REASON_LABEL[entry.resolutionReason]
      : undefined,
    resolutionNote: entry.resolutionNote ?? undefined,
    createdAt: formatTime(entry.enqueuedAt),
  }
}

/** Live rows — waiting or being handled right now. */
export function liveCallsFrom(
  entries: QueueEntry[],
  now: number,
  meCode?: string | null,
  meId?: string | null,
): DispatchCall[] {
  return entries
    .filter((entry) => entry.status === 'WAITING' || entry.status === 'ACCEPTED')
    .sort((left, right) => left.enqueuedAt - right.enqueuedAt)
    .map((entry) => dispatchCallFrom(entry, now, meCode, meId))
}

/** The shift so far — everything this console has already finished with. */
export function historyCallsFrom(
  entries: QueueEntry[],
  now: number,
  meCode?: string | null,
  meId?: string | null,
): DispatchCall[] {
  return entries
    .filter((entry) => entry.status === 'RESOLVED' || entry.status === 'ABANDONED')
    .sort((left, right) => (right.resolvedAt ?? 0) - (left.resolvedAt ?? 0))
    .map((entry) => dispatchCallFrom(entry, now, meCode, meId))
}

/**
 * Whether the "resolve conversation" control may act on this row.
 *
 * `processing_nv1` already means exactly the two things this needs: ACCEPTED
 * (connected — mirrored server-side as the call's own `HUMAN_ACTIVE`) *and*
 * held by the signed-in operator (`dispatchCallFrom`'s `mine`). A `waiting`
 * row was never accepted, a `processing_nv2` row belongs to someone else, and
 * `completed` is already resolved or abandoned — none of those are this
 * operator's to close. Pulled out on its own (rather than inlined at the
 * button) so the exact same rule the button's visibility uses is what gets
 * tested, not a restatement of it.
 */
export function canResolveConversation(status: DispatchCall['dispatcherStatus']): boolean {
  return status === 'processing_nv1'
}
