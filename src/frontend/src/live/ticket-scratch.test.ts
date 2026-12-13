import { describe, expect, it } from 'vitest'

import { BLANK_SCRATCH, scratchFor, type TicketScratch } from './ticket-scratch'

const entered: TicketScratch = {
  callId: 'HO-A',
  closedAs: 'CUSTOMER_LEFT',
  hangUpReason: 'OTHER',
  hangUpNote: 'Khách gọi nhầm số',
}

describe('scratch belongs to one ticket', () => {
  it('is read back for the call it was entered for', () => {
    expect(scratchFor(entered, 'HO-A')).toBe(entered)
  })

  /*
   * The reported bug: a customer asks for an operator, the operator opens the
   * new row, and the ticket greets them with «Đã ghi nhận khách rời máy & lưu
   * vào lịch sử» — the panel from the call they closed a moment earlier.
   */
  it('does not describe the previous call on the next one', () => {
    expect(scratchFor(entered, 'HO-B').closedAs).toBeNull()
  })

  /*
   * Not a bug that was reaching users: «Ngắt máy» blanked the reason and the
   * note every time it opened the dialog, so one click handler was carrying
   * the whole invariant on its own.
   *
   * Kept as a test because of what it protects. `handleHangUp` sends whatever
   * is in the note box, and a note left over from another caller would be
   * written into *this* call's history, reading as something this customer
   * said. That is not a property to leave depending on a `setState` someone
   * might tidy away.
   */
  it('never carries one caller’s note onto another', () => {
    expect(scratchFor(entered, 'HO-B').hangUpNote).toBe('')
    expect(scratchFor(entered, 'HO-B').hangUpReason).toBe('CUSTOMER_LEFT')
  })

  it('is blank when no ticket is open', () => {
    expect(scratchFor(entered, null)).toBe(BLANK_SCRATCH)
  })

  /*
   * `callId: null` means «nothing entered yet», so it must not match the
   * «no ticket open» case and hand back someone's leftovers.
   */
  it('treats an unassigned scratch as blank rather than as everyone’s', () => {
    const unassigned = { ...entered, callId: null }
    expect(scratchFor(unassigned, null)).toBe(BLANK_SCRATCH)
    expect(scratchFor(unassigned, 'HO-A')).toBe(BLANK_SCRATCH)
  })

  it('starts on the common answer, not on nothing', () => {
    // The dialog needs a reason selected; «Khách ngắt máy» is both the usual
    // one and the one that claims least.
    expect(BLANK_SCRATCH.hangUpReason).toBe('CUSTOMER_LEFT')
    expect(BLANK_SCRATCH.closedAs).toBeNull()
  })
})
