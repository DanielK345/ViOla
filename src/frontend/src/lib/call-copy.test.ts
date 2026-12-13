import { describe, expect, it } from 'vitest'

import {
  ADDRESS_COLLECTING_STATES,
  isInterceptedBeforeGeocoding,
  quickSayLead,
  quickSaysFor,
  statusLead,
} from './call-copy'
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

const texts = (status: CallStatus) => quickSaysFor(snapshot(status)).map((item) => item.text)

describe('quickSaysFor', () => {
  it('offers both answers at a readback, not just the affirmative', () => {
    expect(texts('CONFIRMING_PICKUP')).toEqual([
      'Đúng rồi',
      'Không phải, sửa lại',
      'Cho tôi gặp tổng đài viên',
    ])
  })

  it('never suggests a concrete address while an address is being collected', () => {
    for (const status of ADDRESS_COLLECTING_STATES) {
      for (const text of texts(status)) {
        expect(text).not.toMatch(/Hà Nội|sân bay|Times City|phố|đường/i)
      }
    }
  })

  /*
   * The regression this file exists for.
   *
   * In `COLLECTING_PICKUP` / `COLLECTING_DESTINATION` the machine sends the
   * whole turn to the geocoder unless every word is a preposition
   * (`policy.py:146`). So a chip in those states is only safe if the machine
   * intercepts its text *before* the extractor.
   *
   * «Nhắc lại giúp tôi» was not, and pressing it set the pickup to «Ban nhạc
   * Lai Anh Thuận» — a band, invented from a request to repeat. Anything added
   * to these states from now on has to pass this test.
   */
  it('offers nothing in an address state that the machine would geocode', () => {
    for (const status of ADDRESS_COLLECTING_STATES) {
      for (const text of texts(status)) {
        expect(
          isInterceptedBeforeGeocoding(text),
          `«${text}» is offered in ${status} but the gateway would read it as an address`,
        ).toBe(true)
      }
    }
  })

  /*
   * This used to assert the opposite — that no "nhắc lại" phrase appeared
   * anywhere — because at the time nothing on the server understood one, so
   * the only safe list was an empty one. That was a workaround, not the rule.
   *
   * The rule is the test above: a chip in an address state must be intercepted
   * before the extractor. `detect_repeat_request` now does that, so the
   * affordance is back, and what is worth asserting is that it is *offered*
   * where a customer needs it.
   */
  it('offers a way to ask AloSM to repeat, exactly where it is needed', () => {
    for (const status of ADDRESS_COLLECTING_STATES) {
      expect(texts(status)).toContain('Nhắc lại giúp tôi')
    }
  })

  it('keeps the human escalation available in every ordinary state', () => {
    for (const status of [
      'COLLECTING_INTENT',
      'CONFIRMING_DESTINATION',
      'COLLECTING_SCHEDULE',
      'READY_TO_BOOK',
    ] as const) {
      expect(texts(status)).toContain('Cho tôi gặp tổng đài viên')
    }
  })

  it('drops the escalation once a human is already handling the call', () => {
    expect(texts('HANDOFF_PENDING')).toEqual([])
    expect(texts('HUMAN_ACTIVE')).toEqual([])
  })

  it('offers nothing while the call is connecting or a tool is running', () => {
    expect(texts('CONNECTING')).toEqual([])
    expect(texts('EXECUTING_TOOL')).toEqual(['Cho tôi gặp tổng đài viên'])
  })
})

describe('statusLead', () => {
  const device = { speaking: false, listening: true }

  it('reports the connection before it reports the turn', () => {
    expect(statusLead(snapshot('CONNECTING'), { speaking: true, listening: true })).toBe(
      'Đang kết nối tới AloSM',
    )
  })

  it('gives the turn to the agent while audio is playing', () => {
    expect(statusLead(snapshot('COLLECTING_PICKUP'), { speaking: true, listening: true })).toBe(
      'AloSM đang nói',
    )
  })

  it('says the microphone is off rather than claiming to listen', () => {
    expect(
      statusLead(snapshot('COLLECTING_PICKUP'), { speaking: false, listening: false }),
    ).toBe('Micro đang tắt — bật để nói')
  })

  it('names the human once one has taken over', () => {
    expect(statusLead(snapshot('HUMAN_ACTIVE'), device)).toBe(
      'Tổng đài viên đang trực tiếp hỗ trợ',
    )
  })
})

describe('quickSayLead', () => {
  it('asks for the address in words where there is nothing safe to press', () => {
    expect(quickSayLead(snapshot('COLLECTING_PICKUP'))).toMatch(/điểm đón/)
    expect(quickSayLead(snapshot('COLLECTING_DESTINATION'))).toMatch(/điểm đến/)
  })

  it('keeps the neutral lead where chips exist', () => {
    expect(quickSayLead(snapshot('READY_TO_BOOK'))).toBe('Anh/chị chỉ cần nói:')
  })
})
