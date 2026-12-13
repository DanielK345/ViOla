import type { AddressCandidate, AddressSlot, SlotKind } from '@/lib/types'

/**
 * What the operator is filling in on one address of the ticket.
 *
 * The customer's own screen never edits an address: it says a sentence and the
 * gateway decides. The operator's does, because the operator is on the phone
 * with a person who can answer «không, ngõ 12 cơ». But the two rules that
 * protect the customer still hold here, and they live in this file rather than
 * in the panel that draws it:
 *
 *   1. **The operator picks from what the geocoder returned.** Free text is a
 *      search query, never an address. `AGENTS.md`: never invent or silently
 *      select an address.
 *   2. **A confirmation belongs to one address.** Searching again, or picking a
 *      different candidate, drops the read-back tick — otherwise a booking
 *      could carry «khách đã xác nhận» about a place the customer never heard.
 *
 * The gateway re-checks both when the booking arrives; nothing here authorizes
 * anything.
 */
export interface SlotDraft {
  /** What is in the search box — a query, or the address that was picked. */
  query: string
  candidates: AddressCandidate[]
  selected: AddressCandidate | null
  /** Ticked only after the operator read this address back and got a yes. */
  confirmedWithCustomer: boolean
  searching: boolean
  searched: boolean
}

/** Pre-fills from the handoff payload, keeping any confirmation the agent got. */
export function seedSlotDraft(slot: AddressSlot): SlotDraft {
  return {
    query: slot.selected?.displayAddress ?? slot.raw ?? '',
    candidates: slot.candidates,
    selected: slot.selected,
    confirmedWithCustomer: slot.confirmed,
    searching: false,
    searched: slot.candidates.length > 0,
  }
}

export function withQuery(draft: SlotDraft, query: string): SlotDraft {
  return { ...draft, query }
}

export function searching(draft: SlotDraft): SlotDraft {
  return { ...draft, searching: true }
}

/** A fresh result set invalidates whatever was picked and confirmed before. */
export function withCandidates(draft: SlotDraft, candidates: AddressCandidate[]): SlotDraft {
  return {
    ...draft,
    candidates,
    selected: null,
    confirmedWithCustomer: false,
    searching: false,
    searched: true,
  }
}

export function withSelection(draft: SlotDraft, candidate: AddressCandidate): SlotDraft {
  const same = draft.selected?.id === candidate.id
  return {
    ...draft,
    selected: candidate,
    // Show what was picked, not the fragment typed to find it.
    query: candidate.displayAddress,
    confirmedWithCustomer: same ? draft.confirmedWithCustomer : false,
  }
}

/** The tick is meaningless without an address under it. */
export function withReadBack(draft: SlotDraft, checked: boolean): SlotDraft {
  if (!draft.selected) return { ...draft, confirmedWithCustomer: false }
  return { ...draft, confirmedWithCustomer: checked }
}

/**
 * The slot to send. `confirmed` is the operator's attestation, and the raw
 * utterance stays as the customer said it — the booking record should show
 * what was asked for as well as what it resolved to.
 */
export function slotFromDraft(base: AddressSlot, draft: SlotDraft): AddressSlot {
  return {
    ...base,
    candidates: draft.candidates.length > 0 ? draft.candidates : base.candidates,
    selected: draft.selected,
    confirmed: draft.confirmedWithCustomer && draft.selected !== null,
  }
}

const SLOT_LABEL: Record<SlotKind, string> = {
  pickup: 'điểm đón',
  destination: 'điểm đến',
}

function slotBlockers(draft: SlotDraft, kind: SlotKind): string[] {
  const label = SLOT_LABEL[kind]
  if (!draft.selected) {
    return draft.searched && draft.candidates.length === 0
      ? [`Không tìm thấy ${label} — hỏi khách thêm phường/quận rồi tìm lại.`]
      : [`Chưa chọn ${label} đã chuẩn hoá trong danh sách.`]
  }
  if (!draft.confirmedWithCustomer) return [`Chưa đọc lại ${label} cho khách xác nhận.`]
  return []
}

/**
 * Why «Chốt đơn» is still disabled, in the operator's words.
 *
 * The same shape as the gateway's own rule, asked here so the button can say
 * what is missing instead of failing after the click.
 */
export function ticketBlockers({
  pickup,
  destination,
  vehicleId,
  vehiclesLoaded,
}: {
  pickup: SlotDraft
  destination: SlotDraft
  vehicleId: string
  vehiclesLoaded: boolean
}): string[] {
  const blockers = [
    ...slotBlockers(pickup, 'pickup'),
    ...slotBlockers(destination, 'destination'),
  ]
  if (!vehiclesLoaded) blockers.push('Chưa tải được danh sách hạng xe.')
  else if (!vehicleId) blockers.push('Chưa chọn hạng xe.')
  return blockers
}
