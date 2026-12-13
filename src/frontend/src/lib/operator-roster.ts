import { operatorTagOf } from '@/live/queue-view-model'

import type { CallLogRecord, ManagedUser, OperatorPresence } from './types'

/**
 * The admin roster's view of who is actually working.
 *
 * Pulled out of `AdminLayout` because all of it is a pure function of two
 * lists, and because the version living inline had the bug this module exists
 * to prevent: the badge looked a person up under either identifier while the
 * tally beside it looked them up under one, so the same operator could read
 * «tạm nghỉ» on their card and count as absent in the total.
 *
 * None of this reads `ManagedUser.shiftStatus`. That is a profile column an
 * admin edits by hand — nothing writes it when an operator signs in, nothing
 * clears it when they go home — and the screen drifted until it read
 * «0 rảnh · 15 bận» for an office with nobody in it. An operator missing from
 * the presence list is off shift, whatever their profile says.
 */
export type LiveOperatorState = 'available' | 'busy' | 'break'

export interface LiveTally {
  available: number
  busy: number
  /** Signed in and paused. Somebody who never signed in is in none of these. */
  onBreak: number
}

/**
 * Presence keyed by every identifier an operator might be found under.
 *
 * Two are needed. A seeded operator authenticates through the demo path and is
 * keyed `op-<employee id>` on the hub, while the roster comes from
 * `/admin/users` and keys on `external_id`; neither alone joins every row.
 */
export function indexPresence(rows: OperatorPresence[]): Map<string, OperatorPresence> {
  const byKey = new Map<string, OperatorPresence>()
  for (const row of rows) {
    byKey.set(row.operatorId, row)
    if (row.employeeId) byKey.set(row.employeeId, row)
  }
  return byKey
}

/** This operator's live row, or `undefined` when they are not signed in. */
export function presenceFor(
  operator: ManagedUser,
  index: Map<string, OperatorPresence>,
): OperatorPresence | undefined {
  return (
    index.get(operator.id) ??
    (operator.employeeId ? index.get(operator.employeeId) : undefined)
  )
}

/**
 * «đang trực» / «đang giữ cuốc» / «tạm nghỉ hoặc chưa vào ca».
 *
 * A ticket in hand outranks a break, matching `_presence_status` on the
 * gateway — an operator who paused while still holding a call is not free, and
 * the badge that matters is the one saying why they cannot take another.
 */
export function liveStatusOf(
  operator: ManagedUser,
  index: Map<string, OperatorPresence>,
): LiveOperatorState {
  const live = presenceFor(operator, index)
  if (!live) return 'break'
  if (live.status === 'BUSY') return 'busy'
  return live.onBreak ? 'break' : 'available'
}

/**
 * The header pill.
 *
 * Off shift and on a break both read «tạm nghỉ» on a card, so the tally asks
 * again who is actually signed in: resting is a person at their desk, absent
 * is nobody there, and a roster full of accounts that have never logged in
 * would otherwise report a full break room.
 */
export function tallyLive(
  operators: ManagedUser[],
  index: Map<string, OperatorPresence>,
): LiveTally {
  const tally: LiveTally = { available: 0, busy: 0, onBreak: 0 }
  for (const operator of operators) {
    const state = liveStatusOf(operator, index)
    if (state === 'busy') tally.busy += 1
    else if (state === 'available') tally.available += 1
    else if (presenceFor(operator, index)) tally.onBreak += 1
  }
  return tally
}

const STATE_ORDER: Record<LiveOperatorState, number> = {
  available: 0,
  busy: 1,
  break: 2,
}

/**
 * Whoever can take a call, first.
 *
 * The roster arrives in whatever order `/admin/users` returns, so the people a
 * supervisor is looking for were scattered through a grid of everybody who has
 * ever signed in. Ties break on the name so the order is stable between polls:
 * only a change of state moves a card, never a re-fetch.
 */
export function sortByAvailability(
  operators: ManagedUser[],
  index: Map<string, OperatorPresence>,
): ManagedUser[] {
  return [...operators].sort((left, right) => {
    const byState = STATE_ORDER[liveStatusOf(left, index)] - STATE_ORDER[liveStatusOf(right, index)]
    if (byState !== 0) return byState
    return left.displayName.localeCompare(right.displayName, 'vi')
  })
}

/**
 * «2 rảnh · 1 bận · 1 nghỉ» under the shift headcount.
 *
 * All three, always, including the zeroes. They are a partition of the people
 * signed in — `available + busy + onBreak === onDuty` — so printing the whole
 * set lets the reader check the headcount above against it at a glance, and a
 * segment that vanished at zero would read as a number the screen does not
 * have rather than one that is none.
 *
 * Typed on :type:`LiveTally` rather than `ShiftSummary` so both screens can
 * use it: the dispatcher header gets its three counts from the gateway, the
 * admin roster derives the same three from presence, and neither should be
 * able to word them differently.
 *
 * «nghỉ» is separate from «bận» on purpose: both mean nobody is picking up,
 * but only one of them is somebody working. A supervisor deciding whether to
 * call people back needs to see which.
 */
export function shiftBreakdown(shift: LiveTally): string {
  return `${shift.available} rảnh · ${shift.busy} bận · ${shift.onBreak} nghỉ`
}

/**
 * How many closed calls each operator has to their name.
 *
 * Replaces the «tốc độ chốt» tile, which was a dash: no column anywhere
 * records how long an operator took to close a ticket. This is the number the
 * data does support — `CallLogRecord.handledBy` is written on every resolve —
 * and it moves on its own as the log grows.
 *
 * Counted under every spelling of the handler at once, so a lookup by any one
 * of them is right. `handledBy` is the operator's *display name* at the time
 * of the resolve, which is the employee id for a demo login and a full name
 * for a stored account; the roster card knows an id and a staff id instead.
 * `operatorTagOf` is the bridge the log table already uses for the same join.
 *
 * Calls ViOla finished alone carry no handler and are counted for nobody.
 */
export function tallyHandled(logs: CallLogRecord[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const log of logs) {
    const handler = log.handledBy?.trim()
    if (!handler) continue
    // A set, because the two spellings collapse when the handler is already
    // written as a tag: `operatorTagOf('#001')` is `#001`, and incrementing
    // the same key twice would credit every such operator with double the
    // calls they closed.
    for (const key of new Set([handler, operatorTagOf(handler)])) {
      if (key) counts.set(key, (counts.get(key) ?? 0) + 1)
    }
  }
  return counts
}

export function handledCountFor(operator: ManagedUser, counts: Map<string, number>): number {
  const keys = [operator.displayName, operator.employeeId, operator.id].filter(
    (key): key is string => Boolean(key),
  )
  // Exact spellings first, every one of them.
  for (const key of keys) {
    const direct = counts.get(key)
    if (direct !== undefined) return direct
  }
  // Then the seat tag, and only from the staff id. `operatorTagOf` keeps the
  // last three digits, so widening this to `id` would read `op-1` as `#001`
  // and hand that operator somebody else's calls — a database key is not a
  // seat number, and initials off a display name are a guess. Better to
  // report nothing than to report another person's work.
  const tag = operator.employeeId ? operatorTagOf(operator.employeeId) : undefined
  return (tag ? counts.get(tag) : undefined) ?? 0
}
