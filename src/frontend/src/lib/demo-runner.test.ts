import { describe, expect, it } from 'vitest'

import { DEMO_ADDRESSES, demoUtteranceFor } from './demo-runner'
import { EMPTY_SLOT } from './types'
import type { CallSnapshot, CallStatus } from './types'

function snapshot(status: CallStatus): CallSnapshot {
  return {
    callId: 'CA-1',
    customerPhoneMasked: '0901***567',
    status,
    intent: 'BOOK_RIDE',
    intentConfidence: 0.9,
    lastSttConfidence: null,
    pickup: { ...EMPTY_SLOT },
    destination: { ...EMPTY_SLOT },
    vehicleId: null,
    schedule: null,
    fare: null,
    tripReference: null,
    recognitionFailures: 0,
    clarificationAttempts: 0,
    intentAttempts: 0,
    scheduleAttempts: 0,
    handoffReason: null,
    endRequest: 'NONE',
    lastError: null,
    startedAt: 0,
    version: 1,
  }
}

describe('demoUtteranceFor', () => {
  it('walks the happy path in order', () => {
    expect(demoUtteranceFor(snapshot('COLLECTING_INTENT'))).toBe('Tôi muốn đặt xe')
    expect(demoUtteranceFor(snapshot('COLLECTING_PICKUP'))).toBe(DEMO_ADDRESSES.pickup)
    expect(demoUtteranceFor(snapshot('CONFIRMING_PICKUP'))).toBe('Đúng rồi')
    expect(demoUtteranceFor(snapshot('COLLECTING_DESTINATION'))).toBe(DEMO_ADDRESSES.destination)
    expect(demoUtteranceFor(snapshot('CONFIRMING_DESTINATION'))).toBe('Đúng rồi')
    expect(demoUtteranceFor(snapshot('COLLECTING_SCHEDULE'))).toBe('Đi luôn bây giờ')
  })

  it('never answers at READY_TO_BOOK — confirming a real ride is the human’s', () => {
    expect(demoUtteranceFor(snapshot('READY_TO_BOOK'))).toBeNull()
  })

  it('stays silent once a human has the call', () => {
    expect(demoUtteranceFor(snapshot('HANDOFF_PENDING'))).toBeNull()
    expect(demoUtteranceFor(snapshot('HUMAN_ACTIVE'))).toBeNull()
  })

  it('stays silent while connecting or while a tool is running', () => {
    expect(demoUtteranceFor(snapshot('CONNECTING'))).toBeNull()
    expect(demoUtteranceFor(snapshot('EXECUTING_TOOL'))).toBeNull()
  })

  it('stays silent on a finished or failed call', () => {
    expect(demoUtteranceFor(snapshot('COMPLETED'))).toBeNull()
    expect(demoUtteranceFor(snapshot('FAILED'))).toBeNull()
  })

  it('only ever says yes at a readback, never volunteers an address there', () => {
    for (const status of ['CONFIRMING_PICKUP', 'CONFIRMING_DESTINATION'] as const) {
      const text = demoUtteranceFor(snapshot(status))
      expect(text).toBe('Đúng rồi')
      expect(text).not.toContain(DEMO_ADDRESSES.pickup)
      expect(text).not.toContain(DEMO_ADDRESSES.destination)
    }
  })
})
