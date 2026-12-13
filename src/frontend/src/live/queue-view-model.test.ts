import { describe, expect, it } from 'vitest'

import { EMPTY_SLOT } from '@/lib/types'
import type { AddressCandidate, QueueEntry } from '@/lib/types'
import type { DispatchCall } from '../types'

import {
  callCodeOf,
  canResolveConversation,
  dispatchCallFrom,
  historyCallsFrom,
  isStillWaiting,
  liveCallsFrom,
  operatorTagOf,
  queuePriority,
} from './queue-view-model'

const CANDIDATE: AddressCandidate = {
  id: 'c1',
  displayAddress: 'Times City, 458 Minh Khai',
  ward: 'Phường Vĩnh Tuy',
  district: 'Quận Hai Bà Trưng',
  city: 'Hà Nội',
  lat: 20.995,
  lng: 105.867,
  confidence: null,
}

function entry(overrides: Partial<QueueEntry> = {}): QueueEntry {
  return {
    id: 'q-1',
    callId: 'call-abc123def',
    status: 'WAITING',
    enqueuedAt: 1_000_000,
    acceptedAt: null,
    acceptedBy: null,
    resolvedAt: null,
    payload: {
      schemaVersion: 1,
      callId: 'call-abc123def',
      customerPhoneMasked: '0912***678',
      reason: 'CUSTOMER_REQUESTED',
      intent: 'BOOK_RIDE',
      intentConfidence: 0.82,
      lastSttConfidence: null,
      pickup: { ...EMPTY_SLOT, raw: 'hồ hoàn kiếm' },
      destination: { ...EMPTY_SLOT, selected: CANDIDATE, confirmed: true },
      summary: 'Khách muốn gặp tổng đài viên.',
      transcript: [
        { id: 't1', role: 'agent', text: 'ViOla nghe ạ', at: 1, final: true },
        { id: 't2', role: 'customer', text: 'cho tôi gặp người thật', at: 2, final: true },
      ],
      transcriptCursor: 2,
      createdAt: 1_000_000,
    },
    ...overrides,
  }
}

describe('dispatchCallFrom', () => {
  it('carries only the masked phone, never raw digits', () => {
    const call = dispatchCallFrom(entry(), 1_060_000)
    expect(call.customerPhone).toBe('0912***678')
    expect(call.customerPhone).not.toMatch(/\d{7,}/)
  })

  it('leaves the customer name blank rather than naming a stranger', () => {
    expect(dispatchCallFrom(entry(), 1_000_000).customerName).toBe('—')
  })

  it('addresses the row by queue-entry id so accept and resolve reach it', () => {
    expect(dispatchCallFrom(entry(), 1_000_000).id).toBe('q-1')
  })

  it('shows the confirmed address, and the raw utterance only when there is nothing else', () => {
    const call = dispatchCallFrom(entry(), 1_000_000)
    expect(call.destinationAddress).toBe('Times City, 458 Minh Khai')
    expect(call.pickupAddress).toBe('hồ hoàn kiếm')
  })

  it('counts waiting time up to acceptance, then stops', () => {
    expect(dispatchCallFrom(entry(), 1_060_000).waitTimeFormatted).toBe('01:00')
    const accepted = entry({ status: 'ACCEPTED', acceptedAt: 1_030_000, acceptedBy: 'NV001' })
    expect(dispatchCallFrom(accepted, 9_000_000).waitTimeFormatted).toBe('00:30')
  })

  it('names the reason in Vietnamese and keeps the redacted transcript', () => {
    const call = dispatchCallFrom(entry(), 1_000_000)
    expect(call.transferReason).toBe('Khách yêu cầu gặp người thật')
    expect(call.transcript).toEqual([
      'ViOla: ViOla nghe ạ',
      'Khách: cho tôi gặp người thật',
    ])
  })

  it('omits audio clarity when the provider reports no confidence', () => {
    expect(dispatchCallFrom(entry(), 1_000_000).audioClarityPercent).toBeUndefined()
  })
})

describe('the customer hung up', () => {
  it('is off until the server says otherwise', () => {
    expect(dispatchCallFrom(entry(), 1_060_000).customerLeft).toBe(false)
  })

  it('is a fact on the row, not a status change', () => {
    // The operator still owns the entry and still has to record an outcome: a
    // call that reached «xác nhận đặt xe» before the line dropped may still be
    // worth booking. So the row keeps saying who is on it.
    const call = dispatchCallFrom(
      entry({
        status: 'ACCEPTED',
        acceptedAt: 1_010_000,
        acceptedBy: 'nv002',
        customerLeftAt: 1_050_000,
      }),
      1_060_000,
      'nv002',
    )

    expect(call.customerLeft).toBe(true)
    expect(call.dispatcherStatus).toBe('processing_nv1')
  })

  it('reads the timestamp, not its truthiness', () => {
    // `customerLeftAt: 0` is a real epoch and would be falsy. Unlikely from
    // this server, but «== null» is the cheap way to never care.
    expect(dispatchCallFrom(entry({ customerLeftAt: 0 }), 1).customerLeft).toBe(true)
    expect(dispatchCallFrom(entry({ customerLeftAt: null }), 1).customerLeft).toBe(false)
  })
})

describe('queuePriority', () => {
  const call = (over: Partial<DispatchCall> = {}): DispatchCall =>
    ({ ...dispatchCallFrom(entry(), 1_060_000), ...over }) as DispatchCall

  it('puts someone still waiting on the line above everything', () => {
    // The only rows with a person hearing silence right now.
    expect(queuePriority(call({ dispatcherStatus: 'waiting' }))).toBe(0)
  })

  it('puts a hung-up row next — nobody waiting, but it still needs closing', () => {
    expect(queuePriority(call({ dispatcherStatus: 'waiting', customerLeft: true }))).toBe(1)
  })

  it('keeps a hung-up row in that band even once it is accepted', () => {
    // Accepted or not, the queue is holding something that can only be
    // finished, never answered — and the seat holding it is blocked until it is.
    expect(
      queuePriority(call({ dispatcherStatus: 'processing_nv1', customerLeft: true })),
    ).toBe(1)
  })

  it('orders the rest: mine, then other seats, then finished', () => {
    expect(queuePriority(call({ dispatcherStatus: 'processing_nv1' }))).toBe(2)
    expect(queuePriority(call({ dispatcherStatus: 'processing_nv2' }))).toBe(3)
    expect(queuePriority(call({ dispatcherStatus: 'completed' }))).toBe(4)
  })

  it('leaves a finished row finished, hang-up or not', () => {
    // Otherwise closed calls would climb back over live ones every time the
    // caller had rung off — which is every closed call.
    expect(queuePriority(call({ dispatcherStatus: 'completed', customerLeft: true }))).toBe(4)
  })

  it('sorts a real board the way an operator works down it', () => {
    const board = [
      call({ id: 'done', dispatcherStatus: 'completed' }),
      call({ id: 'theirs', dispatcherStatus: 'processing_nv2' }),
      call({ id: 'left', dispatcherStatus: 'waiting', customerLeft: true }),
      call({ id: 'mine', dispatcherStatus: 'processing_nv1' }),
      call({ id: 'waiting', dispatcherStatus: 'waiting' }),
    ]

    const order = [...board].sort((a, b) => queuePriority(a) - queuePriority(b)).map((c) => c.id)

    expect(order).toEqual(['waiting', 'left', 'mine', 'theirs', 'done'])
  })
})

describe('queue partitioning', () => {
  const waiting = entry({ id: 'q-waiting' })
  const active = entry({ id: 'q-active', status: 'ACCEPTED', acceptedAt: 1_010_000, acceptedBy: 'NV001' })
  const done = entry({ id: 'q-done', status: 'RESOLVED', resolvedAt: 1_020_000 })
  const gone = entry({ id: 'q-gone', status: 'ABANDONED', resolvedAt: 1_030_000 })
  const all = [done, gone, waiting, active]

  it('puts waiting and accepted rows on the live board', () => {
    expect(liveCallsFrom(all, 1_100_000).map((call) => call.id)).toEqual(['q-waiting', 'q-active'])
  })

  it('puts finished rows in the shift history, newest first', () => {
    expect(historyCallsFrom(all, 1_100_000).map((call) => call.id)).toEqual(['q-gone', 'q-done'])
  })
})

describe('callCodeOf', () => {
  it('shortens a wire id into something an operator can read aloud', () => {
    expect(callCodeOf('call-abc123def')).toBe('CALL-123DEF')
  })
})

describe('who is holding the row', () => {
  const waiting = entry({ id: 'q-waiting' })
  const mine = entry({
    id: 'q-mine',
    status: 'ACCEPTED',
    acceptedAt: 1_010_000,
    acceptedBy: 'nv001',
  })
  const theirs = entry({
    id: 'q-theirs',
    status: 'ACCEPTED',
    acceptedAt: 1_010_000,
    acceptedBy: 'nv002',
  })

  it('reads an employee id as a seat tag', () => {
    expect(operatorTagOf('nv001')).toBe('#001')
    expect(operatorTagOf('NV002')).toBe('#002')
    expect(operatorTagOf('  op-7 ')).toBe('#007')
    expect(operatorTagOf(null)).toBeUndefined()
    expect(operatorTagOf('   ')).toBeUndefined()
  })

  /*
   * The demo login accepts any employee id, so a seat tag has to survive one
   * that carries no number. It used to print the whole login uppercased —
   * signing in as "TONG DAI A" produced the chip `#TONG DAI A`, which wrapped
   * the status column and read like shouting.
   */
  /*
   * The bug the seat tag actually had.
   *
   * A `QueueEntry` names its holder twice: `acceptedBy` is whatever string the
   * accepting client sent, `acceptedByOperatorId` is what the gateway wrote
   * from the bearer token. The board read the first, and the two backends put
   * different things there — the offline fake records the employee id
   * (`nv002` → `#002`, which looked right), the live gateway records the
   * display name (`Tong dai A` → `#Tong dai A`, which did not).
   */
  it('takes the seat from the id the server wrote, not the name a client sent', () => {
    const held = entry({
      status: 'ACCEPTED',
      acceptedAt: 1_010_000,
      acceptedBy: 'Tong dai A',
      acceptedByOperatorId: 'op-op001',
    })

    expect(dispatchCallFrom(held, 1_100_000, 'nv002', 'op-nv002').assignedAgent).toBe('#001')
  })

  it('still reads an older entry that has no operator id on it', () => {
    const held = entry({
      status: 'ACCEPTED',
      acceptedAt: 1_010_000,
      acceptedBy: 'nv002',
      acceptedByOperatorId: null,
    })

    expect(dispatchCallFrom(held, 1_100_000, 'nv001', 'op-nv001').assignedAgent).toBe('#002')
  })

  it('knows its own row by operator id, not by display name', () => {
    const held = entry({
      status: 'ACCEPTED',
      acceptedAt: 1_010_000,
      acceptedBy: 'Tong dai A',
      acceptedByOperatorId: 'op-nv002',
    })

    expect(dispatchCallFrom(held, 1_100_000, 'nv002', 'op-nv002').dispatcherStatus).toBe(
      'processing_nv1',
    )
    expect(dispatchCallFrom(held, 1_100_000, 'nv001', 'op-nv001').dispatcherStatus).toBe(
      'processing_nv2',
    )
  })

  it('falls back to initials when a login carries no number', () => {
    expect(operatorTagOf('TONG DAI A')).toBe('#TDA')
    expect(operatorTagOf('tong-dai-b')).toBe('#TDB')
    expect(operatorTagOf('ca_sang')).toBe('#CS')
  })

  it('keeps the fallback short enough for the column', () => {
    expect(operatorTagOf('mot hai ba bon nam sau')).toBe('#MHBB')
  })

  it('shows nothing but «đang chờ» while no one has taken it', () => {
    const call = dispatchCallFrom(waiting, 1_100_000, 'nv001')
    expect(call.dispatcherStatus).toBe('waiting')
    expect(call.assignedAgent).toBeUndefined()
  })

  it('marks my own row as mine, so the ticket opens', () => {
    const call = dispatchCallFrom(mine, 1_100_000, 'nv001')
    expect(call.dispatcherStatus).toBe('processing_nv1')
    expect(call.assignedAgent).toBe('#001')
  })

  it("marks another operator's row so this console cannot open it", () => {
    const call = dispatchCallFrom(theirs, 1_100_000, 'nv001')
    expect(call.dispatcherStatus).toBe('processing_nv2')
    expect(call.assignedAgent).toBe('#002')
  })

  it('does not care how the two ids were capitalised', () => {
    expect(dispatchCallFrom(mine, 1_100_000, 'NV001').dispatcherStatus).toBe('processing_nv1')
  })

  it('treats every accepted row as someone else’s when nobody is signed in', () => {
    expect(dispatchCallFrom(mine, 1_100_000, null).dispatcherStatus).toBe('processing_nv2')
  })

  it('carries the holder through the live board', () => {
    const rows = liveCallsFrom([waiting, mine, theirs], 1_100_000, 'nv001')
    expect(rows.map((row) => row.dispatcherStatus)).toEqual([
      'waiting',
      'processing_nv1',
      'processing_nv2',
    ])
  })

  describe('canResolveConversation', () => {
    // The "Xử lý xong" button's exact visibility rule — see docs/PLAN.md
    // Phase 2 follow-up: an operator could otherwise not close a handoff
    // without either booking a ride or abandoning it.
    it('allows resolving only a row this operator holds and has accepted', () => {
      expect(canResolveConversation(dispatchCallFrom(mine, 1_100_000, 'nv001').dispatcherStatus)).toBe(
        true,
      )
    })

    it('refuses a row still waiting — never accepted, nothing to resolve', () => {
      expect(
        canResolveConversation(dispatchCallFrom(waiting, 1_100_000, 'nv001').dispatcherStatus),
      ).toBe(false)
    })

    it("refuses another operator's row", () => {
      expect(
        canResolveConversation(dispatchCallFrom(theirs, 1_100_000, 'nv001').dispatcherStatus),
      ).toBe(false)
    })

    it('refuses a row already resolved or abandoned', () => {
      const done = entry({ id: 'q-done', status: 'RESOLVED', resolvedAt: 1_020_000 })
      const gone = entry({ id: 'q-gone', status: 'ABANDONED', resolvedAt: 1_030_000 })
      expect(canResolveConversation(dispatchCallFrom(done, 1_100_000, 'nv001').dispatcherStatus)).toBe(
        false,
      )
      expect(canResolveConversation(dispatchCallFrom(gone, 1_100_000, 'nv001').dispatcherStatus)).toBe(
        false,
      )
    })
  })
})

describe('a closed call on the history board', () => {
  const OUTCOME = {
    bookingId: 'BK-1',
    vehicleLabel: 'Xe 4 chỗ',
    fareAmount: 96_000,
    pickupAddress: 'Hồ Hoàn Kiếm, Hoàn Kiếm',
    destinationAddress: 'Times City, 458 Minh Khai',
    bookedByOperator: 'TD-07',
  }

  it('shows the car and the price the operator actually booked', () => {
    const call = dispatchCallFrom(
      entry({ status: 'RESOLVED', resolvedAt: 1_200_000, outcome: OUTCOME }),
      2_000_000,
    )

    expect(call.carCategory).toBe('Xe 4 chỗ')
    expect(call.estimatedPrice).toBe(96_000)
  })

  it('prefers the booked addresses over the ones the agent gave up on', () => {
    // The agent never resolved the pickup — that is why it handed off. The
    // operator's ticket is the only place the real address exists.
    const call = dispatchCallFrom(
      entry({ status: 'RESOLVED', resolvedAt: 1_200_000, outcome: OUTCOME }),
      2_000_000,
    )

    expect(call.pickupAddress).toBe('Hồ Hoàn Kiếm, Hoàn Kiếm')
    expect(call.routeShort).toBeDefined()
  })

  it('remembers who worked it after the seat is released', () => {
    const call = dispatchCallFrom(
      entry({ status: 'RESOLVED', resolvedAt: 1_200_000, outcome: OUTCOME }),
      2_000_000,
    )

    expect(call.assignedAgent).toBe(operatorTagOf('TD-07'))
  })

  it('books no car at no price when the caller hung up', () => {
    // ABANDONED with no ticket: inventing a car or a fare here would put a
    // ride on the board that never happened.
    const call = dispatchCallFrom(entry({ status: 'ABANDONED', resolvedAt: 1_200_000 }), 2_000_000)

    expect(call.carCategory).toBe('—')
    expect(call.estimatedPrice).toBe(0)
  })

  it('names the seat that worked it, and the reason it ended', () => {
    const call = dispatchCallFrom(
      entry({
        status: 'ABANDONED',
        resolvedAt: 1_200_000,
        acceptedBy: 'TD-002',
        resolutionReason: 'OTHER',
        resolutionNote: 'Khách gọi nhầm',
      }),
      2_000_000,
    )

    expect(call.handledBy).toBe(operatorTagOf('TD-002'))
    expect(call.resolutionLabel).toBe('Lý do khác')
    expect(call.resolutionNote).toBe('Khách gọi nhầm')
  })

  it('says ViOla when no human ever held the row', () => {
    const call = dispatchCallFrom(entry({ status: 'ABANDONED', resolvedAt: 1_200_000 }), 2_000_000)

    expect(call.handledBy).toBe('ViOla')
    expect(call.resolutionLabel).toBeUndefined()
  })

  it('lists both closed kinds in the history', () => {
    const rows = historyCallsFrom(
      [
        entry({ id: 'q-1', status: 'RESOLVED', resolvedAt: 1_100_000, outcome: OUTCOME }),
        entry({ id: 'q-2', status: 'ABANDONED', resolvedAt: 1_200_000 }),
        entry({ id: 'q-3', status: 'WAITING' }),
      ],
      2_000_000,
    )

    expect(rows.map((row) => row.id)).toEqual(['q-2', 'q-1'])
  })
})

describe('isStillWaiting', () => {
  /*
   * Con số «Hàng đợi N chờ» là thứ cả ca trực đọc để biết còn bao nhiêu việc.
   * Đếm cả những hàng khách đã cúp là báo một khối lượng việc không có thật —
   * và nó phình theo thời gian chứ không tự hết: hàng đợi thật của bản demo
   * này có 44 dòng WAITING, 29 dòng khách đã bỏ máy.
   */
  const call = (over: Partial<DispatchCall>): DispatchCall =>
    ({ ...dispatchCallFrom(entry(), 1_000_000), ...over }) as DispatchCall

  it('counts a row nobody has picked up yet', () => {
    expect(isStillWaiting(call({ dispatcherStatus: 'waiting', customerLeft: false }))).toBe(true)
  })

  it('does not count a caller who hung up, even while the row is still open', () => {
    expect(isStillWaiting(call({ dispatcherStatus: 'waiting', customerLeft: true }))).toBe(false)
  })

  it('does not count rows another seat is already handling', () => {
    expect(isStillWaiting(call({ dispatcherStatus: 'processing_nv1' }))).toBe(false)
    expect(isStillWaiting(call({ dispatcherStatus: 'processing_nv2' }))).toBe(false)
    expect(isStillWaiting(call({ dispatcherStatus: 'completed' }))).toBe(false)
  })

  it('agrees with the board that a hung-up row still needs closing', () => {
    /*
     * Không đếm không có nghĩa là giấu đi. `queuePriority` vẫn xếp hàng đã cúp
     * lên bậc 1 — ngay dưới nhóm đang chờ thật — để nó nổi lên đầu «Tất cả».
     */
    const left = call({ dispatcherStatus: 'waiting', customerLeft: true })
    expect(isStillWaiting(left)).toBe(false)
    expect(queuePriority(left)).toBe(1)
  })
})
