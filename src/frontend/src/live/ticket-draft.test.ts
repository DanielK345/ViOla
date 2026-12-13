import { describe, expect, it } from 'vitest'

import { EMPTY_SLOT } from '@/lib/types'
import type { AddressCandidate } from '@/lib/types'

import {
  seedSlotDraft,
  slotFromDraft,
  ticketBlockers,
  withCandidates,
  withReadBack,
  withSelection,
} from './ticket-draft'

const A: AddressCandidate = {
  id: 'a',
  displayAddress: 'Hồ Hoàn Kiếm, Đinh Tiên Hoàng',
  ward: 'Hàng Trống',
  district: 'Hoàn Kiếm',
  city: 'Hà Nội',
  lat: 21.028,
  lng: 105.852,
  confidence: null,
}
const B: AddressCandidate = { ...A, id: 'b', displayAddress: 'Ngõ 12 Đinh Tiên Hoàng' }

const confirmedSlot = { raw: 'hồ hoàn kiếm', candidates: [A], selected: A, confirmed: true }

describe('seedSlotDraft', () => {
  it('keeps a confirmation the agent already obtained', () => {
    const draft = seedSlotDraft(confirmedSlot)
    expect(draft.selected).toEqual(A)
    expect(draft.confirmedWithCustomer).toBe(true)
    expect(draft.query).toBe('Hồ Hoàn Kiếm, Đinh Tiên Hoàng')
  })

  it('starts from the raw utterance when nothing resolved', () => {
    const draft = seedSlotDraft({ ...EMPTY_SLOT, raw: 'chỗ hôm trước' })
    expect(draft.selected).toBeNull()
    expect(draft.query).toBe('chỗ hôm trước')
    expect(draft.searched).toBe(false)
  })
})

describe('a confirmation belongs to one address', () => {
  it('drops the read-back when a new search comes back', () => {
    const draft = withCandidates(seedSlotDraft(confirmedSlot), [A, B])
    expect(draft.selected).toBeNull()
    expect(draft.confirmedWithCustomer).toBe(false)
  })

  it('drops the read-back when a different candidate is picked', () => {
    const draft = withSelection(seedSlotDraft(confirmedSlot), B)
    expect(draft.selected).toEqual(B)
    expect(draft.confirmedWithCustomer).toBe(false)
  })

  it('keeps it when the same candidate is picked again', () => {
    expect(withSelection(seedSlotDraft(confirmedSlot), A).confirmedWithCustomer).toBe(true)
  })

  it('refuses to tick with no address under it', () => {
    const empty = seedSlotDraft(EMPTY_SLOT)
    expect(withReadBack(empty, true).confirmedWithCustomer).toBe(false)
  })
})

describe('slotFromDraft', () => {
  it('sends confirmed only when the operator actually ticked', () => {
    const picked = withSelection(withCandidates(seedSlotDraft(EMPTY_SLOT), [A, B]), A)
    expect(slotFromDraft(EMPTY_SLOT, picked).confirmed).toBe(false)
    expect(slotFromDraft(EMPTY_SLOT, withReadBack(picked, true)).confirmed).toBe(true)
  })

  it('keeps what the customer originally said', () => {
    const base = { ...EMPTY_SLOT, raw: 'chỗ hôm trước' }
    const draft = withReadBack(withSelection(withCandidates(seedSlotDraft(base), [A]), A), true)
    expect(slotFromDraft(base, draft).raw).toBe('chỗ hôm trước')
    expect(slotFromDraft(base, draft).selected).toEqual(A)
  })
})

describe('ticketBlockers', () => {
  const ready = withReadBack(withSelection(withCandidates(seedSlotDraft(EMPTY_SLOT), [A]), A), true)
  const picked = withSelection(withCandidates(seedSlotDraft(EMPTY_SLOT), [A]), A)

  it('is empty only when both addresses are picked, read back, and a class chosen', () => {
    expect(
      ticketBlockers({
        pickup: ready,
        destination: ready,
        vehicleId: 'sedan4',
        vehiclesLoaded: true,
      }),
    ).toEqual([])
  })

  it('names the missing read-back rather than just refusing', () => {
    expect(
      ticketBlockers({
        pickup: picked,
        destination: ready,
        vehicleId: 'sedan4',
        vehiclesLoaded: true,
      }),
    ).toEqual(['Chưa đọc lại điểm đón cho khách xác nhận.'])
  })

  it('tells the operator to ask for a ward when the search came back empty', () => {
    const nothing = withCandidates(seedSlotDraft(EMPTY_SLOT), [])
    expect(
      ticketBlockers({
        pickup: nothing,
        destination: ready,
        vehicleId: 'sedan4',
        vehiclesLoaded: true,
      })[0],
    ).toContain('hỏi khách thêm phường/quận')
  })

  it('blocks on the vehicle class too', () => {
    expect(
      ticketBlockers({ pickup: ready, destination: ready, vehicleId: '', vehiclesLoaded: true }),
    ).toEqual(['Chưa chọn hạng xe.'])
  })
})
