import React from 'react'
import { Check, Search } from 'lucide-react'

import type { SlotDraft } from '../live/ticket-draft'

interface TicketSlotEditorProps {
  label: string
  /** Green for pickup, ink for destination — same dots the ticket already used. */
  tone: 'pickup' | 'destination'
  draft: SlotDraft
  onQueryChange: (query: string) => void
  onSearch: () => void
  onSelect: (candidateId: string) => void
  onReadBack: (checked: boolean) => void
}

/**
 * One address on the operator's ticket.
 *
 * The prototype had a text input here that wrote straight into the ticket, so
 * whatever the operator typed became the address. This asks the geocoder
 * instead and lets the operator pick — free text is a query, never a place —
 * and then asks for one more thing the software cannot know: whether the
 * address was read back and the customer said yes.
 *
 * That checkbox is the whole point of the panel. It is the operator standing
 * in for the read-back the agent does on every call, and `slotFromDraft` will
 * not mark a slot confirmed without it.
 */
export const TicketSlotEditor: React.FC<TicketSlotEditorProps> = ({
  label,
  tone,
  draft,
  onQueryChange,
  onSearch,
  onSelect,
  onReadBack,
}) => {
  const settled = draft.selected !== null && draft.confirmedWithCustomer

  return (
    <div>
      <div className="mb-0.5 flex items-center justify-between">
        <label className="text-[12px] font-bold tracking-wide text-[#456669] uppercase">
          {label}
        </label>
        {settled ? (
          <span className="rounded-full border border-[#a3e4c4] bg-[#e2f4ea] px-2 py-0.5 text-[12px] font-extrabold text-[#106b45]">
            ✓ Khách đã xác nhận
          </span>
        ) : (
          <span className="rounded-full border border-[#fde68a] bg-[#fffdf0] px-2 py-0.5 text-[12px] font-extrabold text-[#b45309]">
            Chờ xác nhận
          </span>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        <span
          className={`h-2 w-2 flex-none rounded-full ${
            tone === 'pickup' ? 'bg-[#106b45]' : 'bg-[#08383a]'
          }`}
        />
        <input
          type="text"
          value={draft.query}
          placeholder="Tên đường, toà nhà, phường/quận…"
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              onSearch()
            }
          }}
          className="w-full rounded-lg border border-[#b9dcdc] bg-white px-2.5 py-2 text-[15px] leading-snug font-bold text-[#08383a] outline-none focus:border-[#1f7e7e]"
        />
        <button
          type="button"
          onClick={onSearch}
          disabled={draft.searching || draft.query.trim().length === 0}
          className="flex flex-none cursor-pointer items-center gap-1 self-stretch rounded-lg border border-[#b9dcdc] bg-[#f2fbfb] px-3 text-[13px] font-extrabold text-[#186a6a] hover:bg-[#e4f8f8] disabled:cursor-not-allowed disabled:text-[#8fb4b6]"
        >
          <Search size={12} /> {draft.searching ? 'Đang tìm…' : 'Tìm'}
        </button>
      </div>

      {draft.searched && draft.candidates.length === 0 && !draft.searching && (
        <p className="mt-1.5 text-[12px] font-semibold text-[#b45309]">
          Không có kết quả. Hỏi khách thêm tên phường/quận rồi tìm lại.
        </p>
      )}

      {draft.candidates.length > 0 && (
        <ul className="mt-1.5 flex max-h-[132px] flex-col gap-1 overflow-y-auto">
          {draft.candidates.map((candidate) => {
            const active = draft.selected?.id === candidate.id
            return (
              <li key={candidate.id}>
                <button
                  type="button"
                  onClick={() => onSelect(candidate.id)}
                  className={`w-full cursor-pointer rounded-lg border px-2.5 py-1.5 text-left transition-colors ${
                    active
                      ? 'border-[#1f7e7e] bg-[#e4f8f8]'
                      : 'border-[#b9dcdc] bg-white hover:bg-[#f8fdfd]'
                  }`}
                >
                  <span className="block text-[13px] leading-snug font-bold text-[#08383a]">
                    {candidate.displayAddress}
                  </span>
                  <span className="mt-0.5 block text-[12px] text-[#456669]">
                    {[candidate.ward, candidate.district, candidate.city]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {/*
        The one control on this screen that software cannot decide, and it used
        to be the quietest thing in the group — a grey tick box below two
        buttons that both looked louder than it.

        Three states now, and the middle one is the point: an address is picked
        but not yet read back, so this checkbox *is* what is blocking the
        booking. It borrows the amber the blocker notice at the bottom of the
        ticket already uses, so cause and cure look like the same thing instead
        of a warning in one place and a grey box in another. No new colour, no
        left-accent bar — the same border-plus-tint the rest of this console
        uses for a state.
      */}
      <label
        className={`mt-2 flex items-start gap-2 rounded-lg border px-2.5 py-2.5 text-[13px] leading-snug font-semibold transition-colors ${
          !draft.selected
            ? 'cursor-not-allowed border-[#e3f2f2] bg-[#f8fdfd] text-[#8fb4b6]'
            : draft.confirmedWithCustomer
              ? 'cursor-pointer border-[#a3e4c4] bg-[#e2f4ea] text-[#08383a]'
              : 'cursor-pointer border-[#fde68a] bg-[#fffdf0] text-[#b45309] hover:bg-[#fffae6]'
        }`}
      >
        <span
          className={`mt-px grid h-[18px] w-[18px] flex-none place-items-center rounded border-2 ${
            draft.confirmedWithCustomer
              ? 'border-[#106b45] bg-[#106b45] text-white'
              : draft.selected
                ? 'border-[#b45309] bg-white'
                : 'border-[#b9dcdc] bg-white'
          }`}
        >
          {draft.confirmedWithCustomer && <Check size={13} strokeWidth={3} />}
        </span>
        <input
          type="checkbox"
          className="sr-only"
          checked={draft.confirmedWithCustomer}
          disabled={!draft.selected}
          onChange={(event) => onReadBack(event.target.checked)}
        />
        <span>
          Tôi đã đọc lại địa chỉ này và <strong>khách xác nhận đúng</strong>.
        </span>
      </label>
    </div>
  )
}
