/**
 * The admin roster's view of who is actually working.
 *
 * None of it reads `ManagedUser.shiftStatus` any more. That is a profile
 * column an admin edits by hand: nothing writes it when an operator signs in,
 * nothing clears it when they go home, and the screen drifted until it read
 * «0 rảnh · 15 bận» for an office with nobody in it.
 */

import { describe, expect, it } from 'vitest'

import {
  handledCountFor,
  indexPresence,
  liveStatusOf,
  presenceFor,
  shiftBreakdown,
  sortByAvailability,
  tallyHandled,
  tallyLive,
} from './operator-roster'
import type { CallLogRecord, ManagedUser, OperatorPresence } from './types'

function operator(over: Partial<ManagedUser> = {}): ManagedUser {
  return {
    id: 'op-1',
    role: 'operator',
    displayName: 'Người trực',
    isActive: true,
    employeeId: 'TD-01',
    // Deliberately the value that used to drive the badge. Nothing here may
    // depend on it.
    shiftStatus: 'BUSY',
    ...over,
  }
}

function presence(over: Partial<OperatorPresence> = {}): OperatorPresence {
  return { operatorId: 'op-1', employeeId: 'TD-01', status: 'AVAILABLE', onBreak: false, ...over }
}

describe('presenceFor', () => {
  it('matches on the operator id', () => {
    const index = indexPresence([presence({ operatorId: 'op-1', employeeId: null })])
    expect(presenceFor(operator({ id: 'op-1' }), index)).toBeDefined()
  })

  it('matches on the staff id when the operator id does not line up', () => {
    // A seeded operator authenticates through the demo path and is keyed
    // `op-<employee id>` on the hub, while the roster keys on `external_id`.
    const index = indexPresence([presence({ operatorId: 'op-td-01', employeeId: 'TD-01' })])
    expect(presenceFor(operator({ id: 'demo-operator-001' }), index)).toBeDefined()
  })

  it('finds nobody when they have not signed in', () => {
    expect(presenceFor(operator(), indexPresence([]))).toBeUndefined()
  })
})

describe('liveStatusOf', () => {
  it('ignores the profile column entirely', () => {
    // `shiftStatus: 'BUSY'` on the fixture. Signed in and free wins.
    const index = indexPresence([presence({ status: 'AVAILABLE' })])
    expect(liveStatusOf(operator(), index)).toBe('available')
  })

  it('reads an operator who never signed in as off shift', () => {
    expect(liveStatusOf(operator(), indexPresence([]))).toBe('break')
  })

  it('puts a ticket in hand ahead of a break', () => {
    // An operator who paused while still holding a call is not free, and the
    // badge that matters is the one saying why they cannot take another.
    const index = indexPresence([presence({ status: 'BUSY', onBreak: true })])
    expect(liveStatusOf(operator(), index)).toBe('busy')
  })

  it('reads a paused operator as resting', () => {
    const index = indexPresence([presence({ status: 'OFFLINE', onBreak: true })])
    expect(liveStatusOf(operator(), index)).toBe('break')
  })
})

describe('tallyLive', () => {
  const roster = [
    operator({ id: 'a', employeeId: 'TD-01', displayName: 'An' }),
    operator({ id: 'b', employeeId: 'TD-02', displayName: 'Bình' }),
    operator({ id: 'c', employeeId: 'TD-03', displayName: 'Cường' }),
  ]

  it('counts each state once', () => {
    const index = indexPresence([
      presence({ operatorId: 'a', employeeId: 'TD-01', status: 'AVAILABLE' }),
      presence({ operatorId: 'b', employeeId: 'TD-02', status: 'BUSY' }),
      presence({ operatorId: 'c', employeeId: 'TD-03', status: 'OFFLINE', onBreak: true }),
    ])

    expect(tallyLive(roster, index)).toEqual({ available: 1, busy: 1, onBreak: 1 })
  })

  it('counts somebody who never signed in as absent, not resting', () => {
    // Otherwise a roster full of accounts that have never logged in reports a
    // full break room.
    expect(tallyLive(roster, indexPresence([]))).toEqual({ available: 0, busy: 0, onBreak: 0 })
  })

  it('counts a rest reached through the staff id', () => {
    // The bug this module was extracted for: the badge matched on either
    // identifier while the tally matched on one, so this operator read «tạm
    // nghỉ» on their card and counted as absent in the total.
    const index = indexPresence([
      presence({ operatorId: 'op-td-01', employeeId: 'TD-01', status: 'OFFLINE', onBreak: true }),
    ])

    expect(tallyLive([operator({ id: 'demo-operator-001', employeeId: 'TD-01' })], index)).toEqual({
      available: 0,
      busy: 0,
      onBreak: 1,
    })
  })
})

describe('sortByAvailability', () => {
  it('puts whoever can take a call first', () => {
    const roster = [
      operator({ id: 'c', employeeId: 'TD-03', displayName: 'Cường' }),
      operator({ id: 'b', employeeId: 'TD-02', displayName: 'Bình' }),
      operator({ id: 'a', employeeId: 'TD-01', displayName: 'An' }),
    ]
    const index = indexPresence([
      presence({ operatorId: 'c', employeeId: 'TD-03', status: 'OFFLINE', onBreak: true }),
      presence({ operatorId: 'b', employeeId: 'TD-02', status: 'BUSY' }),
      presence({ operatorId: 'a', employeeId: 'TD-01', status: 'AVAILABLE' }),
    ])

    expect(sortByAvailability(roster, index).map((row) => row.id)).toEqual(['a', 'b', 'c'])
  })

  it('breaks ties on the name so a re-fetch never reorders the grid', () => {
    // Only a change of state may move a card. Otherwise the cards shuffle on
    // every poll under whatever order `/admin/users` happened to return.
    const roster = [
      operator({ id: 'b', employeeId: 'TD-02', displayName: 'Bình' }),
      operator({ id: 'a', employeeId: 'TD-01', displayName: 'An' }),
    ]
    const index = indexPresence([
      presence({ operatorId: 'a', employeeId: 'TD-01' }),
      presence({ operatorId: 'b', employeeId: 'TD-02' }),
    ])

    expect(sortByAvailability(roster, index).map((row) => row.displayName)).toEqual(['An', 'Bình'])
    expect(sortByAvailability([...roster].reverse(), index).map((row) => row.displayName)).toEqual([
      'An',
      'Bình',
    ])
  })

  it('does not mutate the list it was given', () => {
    const roster = [operator({ id: 'b', displayName: 'Bình' }), operator({ id: 'a', displayName: 'An' })]

    sortByAvailability(roster, indexPresence([]))

    expect(roster.map((row) => row.id)).toEqual(['b', 'a'])
  })
})

describe('shiftBreakdown', () => {
  it('names all three states', () => {
    expect(shiftBreakdown({ available: 2, busy: 1, onBreak: 1 })).toBe('2 rảnh · 1 bận · 1 nghỉ')
  })

  it('keeps a zero rather than dropping the segment', () => {
    // A segment that vanished at zero reads as a number the screen does not
    // have, rather than one that is none — and the three are a partition of
    // the headcount printed above them, so the reader checks them against it.
    expect(shiftBreakdown({ available: 0, busy: 0, onBreak: 0 })).toBe('0 rảnh · 0 bận · 0 nghỉ')
  })

  it('separates resting from busy', () => {
    // Both mean nobody is picking up, but only one of them is somebody
    // working. A supervisor deciding whether to call people back needs to see
    // which — that is the whole reason «nghỉ» is its own segment.
    expect(shiftBreakdown({ available: 0, busy: 3, onBreak: 0 })).not.toEqual(
      shiftBreakdown({ available: 0, busy: 0, onBreak: 3 }),
    )
  })

  it('words the two screens the same', () => {
    // The dispatcher header gets its counts from the gateway and the admin
    // roster derives them from presence; the same three numbers must not be
    // phrased differently depending on which screen is showing them.
    const fromGateway = { onDuty: 3, available: 1, busy: 1, onBreak: 1, viewerOnBreak: false }
    const fromPresence = tallyLive(
      [
        operator({ id: 'a', employeeId: 'TD-01', displayName: 'An' }),
        operator({ id: 'b', employeeId: 'TD-02', displayName: 'Bình' }),
        operator({ id: 'c', employeeId: 'TD-03', displayName: 'Cường' }),
      ],
      indexPresence([
        presence({ operatorId: 'a', employeeId: 'TD-01', status: 'AVAILABLE' }),
        presence({ operatorId: 'b', employeeId: 'TD-02', status: 'BUSY' }),
        presence({ operatorId: 'c', employeeId: 'TD-03', status: 'OFFLINE', onBreak: true }),
      ]),
    )

    expect(shiftBreakdown(fromPresence)).toBe(shiftBreakdown(fromGateway))
  })
})

function log(handledBy: string | null): CallLogRecord {
  return {
    callId: 'CA-1',
    customerPhoneMasked: '0901***567',
    outcome: handledBy ? 'HITL_COMPLETED' : 'AI_COMPLETED',
    handoffReason: null,
    handledBy,
    durationSeconds: 90,
    startedAt: 1_787_000_000_000,
    transcript: [],
    redacted: true,
    recordingAvailable: false,
  }
}

describe('tallyHandled', () => {
  it('counts a closed call for whoever closed it', () => {
    const counts = tallyHandled([log('TD-01'), log('TD-01'), log('TD-02')])

    expect(handledCountFor(operator({ employeeId: 'TD-01' }), counts)).toBe(2)
    expect(handledCountFor(operator({ employeeId: 'TD-02' }), counts)).toBe(1)
  })

  it('counts a call AloSM finished alone for nobody', () => {
    const counts = tallyHandled([log(null), log('  ')])

    expect(counts.size).toBe(0)
    expect(handledCountFor(operator(), counts)).toBe(0)
  })

  it('reads zero for an operator who has closed nothing', () => {
    // Not «—». Nothing closed is a real answer and the tile should say it.
    expect(handledCountFor(operator({ employeeId: 'TD-09' }), tallyHandled([log('TD-01')]))).toBe(0)
  })

  it('matches a full name against the card that carries an id', () => {
    // `handledBy` is the display name at the time of the resolve: an employee
    // id for a demo login, a full name for a stored account.
    const counts = tallyHandled([log('Nguyễn Văn Hùng')])

    expect(handledCountFor(operator({ displayName: 'Nguyễn Văn Hùng' }), counts)).toBe(1)
  })

  it('bridges an employee id to the seat tag the log renders', () => {
    // `TD-01` and `#001` are the same seat; the log table already joins them
    // this way.
    const counts = tallyHandled([log('#001')])

    expect(handledCountFor(operator({ id: 'x', employeeId: 'TD-01' }), counts)).toBe(1)
  })

  it('prefers an exact spelling over a tag that happens to collide', () => {
    // `operatorTagOf` reduces to the last three digits, so `TD-01` and
    // `demo-operator-001` both become `#001`. An exact match must win.
    const counts = tallyHandled([log('TD-01'), log('TD-01'), log('Demo Operator')])

    expect(
      handledCountFor(operator({ id: 'x', displayName: 'Demo Operator', employeeId: null }), counts),
    ).toBe(1)
  })
})
