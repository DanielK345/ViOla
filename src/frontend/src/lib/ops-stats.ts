import type { CallLogRecord, CallOutcome, HandoffReason, ManagedUser } from './types'

/**
 * Aggregates the admin console can honestly compute.
 *
 * Every number below is a count or a mean over rows the client already
 * fetched. Nothing is estimated, projected, or compared against a baseline
 * that does not exist.
 *
 * What is *not* here is as deliberate as what is. Revenue and trip totals are
 * absent because `GET /bookings` requires a `customer` query parameter and
 * returns one customer's rides — there is no endpoint that returns all of
 * them, so the front end cannot sum them. `fe-data-audit.md` filed those two
 * under "suy được"; re-reading `rest.py:404` shows they are not, and the admin
 * screen says so rather than adding them up from nothing.
 */

export interface CallFunnel {
  total: number
  byOutcome: Record<CallOutcome, number>
  /** Share of calls the agent finished alone, 0..1, or null with no calls. */
  autonomyRate: number | null
  /** Mean call length in seconds, or null with no calls. */
  meanDurationSeconds: number | null
  /** Handoff reasons, most frequent first. Only calls that were handed off. */
  handoffReasons: Array<{ reason: HandoffReason; count: number }>
}

const EMPTY_OUTCOMES: Record<CallOutcome, number> = {
  AI_COMPLETED: 0,
  HITL_COMPLETED: 0,
  FAILED: 0,
}

export function callFunnel(logs: CallLogRecord[]): CallFunnel {
  const byOutcome = { ...EMPTY_OUTCOMES }
  const reasons = new Map<HandoffReason, number>()
  let durationTotal = 0

  for (const log of logs) {
    byOutcome[log.outcome] += 1
    durationTotal += log.durationSeconds
    if (log.handoffReason) {
      reasons.set(log.handoffReason, (reasons.get(log.handoffReason) ?? 0) + 1)
    }
  }

  return {
    total: logs.length,
    byOutcome,
    autonomyRate: logs.length > 0 ? byOutcome.AI_COMPLETED / logs.length : null,
    meanDurationSeconds: logs.length > 0 ? durationTotal / logs.length : null,
    handoffReasons: [...reasons.entries()]
      .map(([reason, count]) => ({ reason, count }))
      .sort((a, b) => b.count - a.count),
  }
}

export interface Roster {
  total: number
  byRole: Record<'customer' | 'driver' | 'operator' | 'admin', number>
  drivers: { offline: number; available: number; onTrip: number }
  /**
   * What the roster *claims* about each operator's shift, not who is signed in.
   *
   * `shiftStatus` is a profile column an admin edits by hand: nothing writes it
   * when an operator connects and nothing clears it when they go home. The
   * admin screen used to badge people from this and drifted until it read
   * «0 rảnh · 15 bận» for an office with nobody in it — it now reads
   * `GET /hitl/operators` instead. This tally is kept because it is the honest
   * answer to a different question, "what does the roster say", which the
   * user-management screen still asks.
   */
  operators: { offline: number; available: number; busy: number }
  inactive: number
}

export function roster(users: ManagedUser[]): Roster {
  const result: Roster = {
    total: users.length,
    byRole: { customer: 0, driver: 0, operator: 0, admin: 0 },
    drivers: { offline: 0, available: 0, onTrip: 0 },
    operators: { offline: 0, available: 0, busy: 0 },
    inactive: 0,
  }

  for (const user of users) {
    result.byRole[user.role] += 1
    if (!user.isActive) result.inactive += 1

    // Availability and shift status are separate columns on separate roles;
    // a driver has no shift status and an operator has no availability.
    switch (user.availability) {
      case 'OFFLINE':
        result.drivers.offline += 1
        break
      case 'AVAILABLE':
        result.drivers.available += 1
        break
      case 'ON_TRIP':
        result.drivers.onTrip += 1
        break
      default:
        break
    }
    switch (user.shiftStatus) {
      case 'OFFLINE':
        result.operators.offline += 1
        break
      case 'AVAILABLE':
        result.operators.available += 1
        break
      case 'BUSY':
        result.operators.busy += 1
        break
      default:
        break
    }
  }

  return result
}
