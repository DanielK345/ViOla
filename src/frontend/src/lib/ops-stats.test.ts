import { describe, expect, it } from 'vitest'

import { callFunnel, roster } from './ops-stats'
import type { CallLogRecord, ManagedUser } from './types'

function log(overrides: Partial<CallLogRecord>): CallLogRecord {
  return {
    callId: 'CA-1',
    customerPhoneMasked: '0901***567',
    outcome: 'AI_COMPLETED',
    handoffReason: null,
    durationSeconds: 60,
    startedAt: 0,
    transcript: [],
    redacted: true,
    recordingAvailable: false,
    ...overrides,
  }
}

function user(overrides: Partial<ManagedUser>): ManagedUser {
  return { id: 'u1', role: 'driver', displayName: 'A', isActive: true, ...overrides }
}

describe('callFunnel', () => {
  it('reports nulls rather than zeroes when there are no calls', () => {
    const funnel = callFunnel([])
    expect(funnel.total).toBe(0)
    expect(funnel.autonomyRate).toBeNull()
    expect(funnel.meanDurationSeconds).toBeNull()
  })

  it('counts outcomes and derives the autonomy share', () => {
    const funnel = callFunnel([
      log({ callId: 'a' }),
      log({ callId: 'b' }),
      log({ callId: 'c', outcome: 'HITL_COMPLETED', handoffReason: 'CUSTOMER_REQUESTED' }),
      log({ callId: 'd', outcome: 'FAILED', handoffReason: 'TOOL_FAILURE' }),
    ])
    expect(funnel.byOutcome).toEqual({ AI_COMPLETED: 2, HITL_COMPLETED: 1, FAILED: 1 })
    expect(funnel.autonomyRate).toBe(0.5)
  })

  it('averages duration over every call, not only the successful ones', () => {
    const funnel = callFunnel([
      log({ callId: 'a', durationSeconds: 30 }),
      log({ callId: 'b', outcome: 'FAILED', durationSeconds: 90 }),
    ])
    expect(funnel.meanDurationSeconds).toBe(60)
  })

  it('ranks handoff reasons by frequency', () => {
    const funnel = callFunnel([
      log({ callId: 'a', handoffReason: 'TOOL_FAILURE' }),
      log({ callId: 'b', handoffReason: 'CUSTOMER_REQUESTED' }),
      log({ callId: 'c', handoffReason: 'CUSTOMER_REQUESTED' }),
    ])
    expect(funnel.handoffReasons).toEqual([
      { reason: 'CUSTOMER_REQUESTED', count: 2 },
      { reason: 'TOOL_FAILURE', count: 1 },
    ])
  })
})

describe('roster', () => {
  it('keeps driver availability and operator shift status in separate tallies', () => {
    const result = roster([
      user({ id: 'd1', role: 'driver', availability: 'AVAILABLE' }),
      user({ id: 'd2', role: 'driver', availability: 'ON_TRIP' }),
      user({ id: 'o1', role: 'operator', shiftStatus: 'BUSY' }),
      user({ id: 'a1', role: 'admin' }),
    ])
    expect(result.byRole).toEqual({ customer: 0, driver: 2, operator: 1, admin: 1 })
    expect(result.drivers).toEqual({ offline: 0, available: 1, onTrip: 1 })
    expect(result.operators).toEqual({ offline: 0, available: 0, busy: 1 })
  })

  it('counts deactivated accounts across every role', () => {
    const result = roster([
      user({ id: 'd1', isActive: false }),
      user({ id: 'o1', role: 'operator', isActive: false }),
      user({ id: 'o2', role: 'operator' }),
    ])
    expect(result.inactive).toBe(2)
  })
})
