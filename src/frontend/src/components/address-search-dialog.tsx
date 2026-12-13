import { useEffect, useRef, useState } from 'react'
import { MapPin, Search, Send, X } from 'lucide-react'

import { api } from '@/api'
import type { AddressCandidate, SlotKind } from '@/lib/types'
import { Btn, cx } from '@/ui/primitives'

/**
 * Typing an address instead of saying it.
 *
 * Direction D's first constraint is that voice alone completes the journey;
 * the second is that the screen may never be the *only* route to an action.
 * This dialog is the second route for the hardest step — a street name the
 * recogniser keeps missing.
 *
 * What it deliberately does not do is set the slot.
 *
 * The prototype's `ManualAddressModal` wrote the typed string straight into
 * booking state with `status: 'ok'`, which would have made the client the
 * authority on a normalized, confirmed address. Two product invariants forbid
 * that (AGENTS.md): never invent or silently select an address, and never book
 * until the customer has explicitly confirmed the readback.
 *
 * So this searches the real geocoder for orientation, and whatever the
 * customer picks is *spoken back into the conversation* as an utterance. The
 * server geocodes it again, publishes its own candidates, and asks for the
 * confirmation it always asks for. Typing changes the input channel, not the
 * rules.
 */
export function AddressSearchDialog({
  kind,
  open,
  initialQuery,
  onSubmit,
  onClose,
}: {
  kind: SlotKind
  open: boolean
  initialQuery?: string
  /** Sends the text into the conversation, exactly as if it had been spoken. */
  onSubmit: (text: string) => void
  onClose: () => void
}) {
  const [query, setQuery] = useState(initialQuery ?? '')
  const [results, setResults] = useState<AddressCandidate[]>([])
  const [searching, setSearching] = useState(false)
  const [failed, setFailed] = useState(false)
  const inputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    if (open) {
      setQuery(initialQuery ?? '')
      setResults([])
      setFailed(false)
      inputRef.current?.focus()
    }
  }, [open, initialQuery])

  // Debounced lookahead. Purely advisory — nothing here is committed.
  useEffect(() => {
    if (!open) return
    const trimmed = query.trim()
    if (trimmed.length < 3) {
      setResults([])
      return
    }
    let cancelled = false
    setSearching(true)
    const timer = window.setTimeout(() => {
      void api()
        .searchAddress(trimmed)
        .then((found) => {
          if (cancelled) return
          setResults(found)
          setFailed(false)
        })
        .catch(() => !cancelled && setFailed(true))
        .finally(() => !cancelled && setSearching(false))
    }, 300)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [query, open])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  const title = kind === 'pickup' ? 'Nhập điểm đón' : 'Nhập điểm đến'

  const send = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed) return
    onSubmit(trimmed)
    onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(event) => event.target === event.currentTarget && onClose()}
    >
      <div className="w-full max-w-lg rounded-2xl border border-[#b9dcdc] bg-white p-5 shadow-2xl">
        <header className="flex items-start justify-between gap-3 border-b border-[#d3e9e9] pb-3">
          <div className="flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-[#e4f8f8] text-[#186a6a]">
              <MapPin size={17} />
            </span>
            <div>
              <h3 className="text-[1.05rem] font-extrabold text-[#08383a]">{title}</h3>
              <p className="text-[0.76rem] text-[#456669]">
                AloSM vẫn sẽ đọc lại và hỏi xác nhận trước khi đặt xe
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="grid h-7 w-7 flex-none cursor-pointer place-items-center rounded-full bg-[#f2fbfb] text-[#456669] transition-colors hover:bg-[#d3e9e9]"
          >
            <X size={15} />
          </button>
        </header>

        <form
          className="mt-3.5"
          onSubmit={(event) => {
            event.preventDefault()
            send(query)
          }}
        >
          <div className="relative">
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Số nhà, tên toà nhà, tên đường…"
              className="w-full rounded-xl border border-[#b9dcdc] bg-[#f2fbfb] py-2.5 pr-3.5 pl-10 text-[0.9rem] font-medium text-[#08383a] outline-none placeholder:text-[#456669] focus:border-[#1f7e7e]"
            />
            <Search
              className="absolute top-1/2 left-3.5 -translate-y-1/2 text-[#186a6a]"
              size={16}
            />
          </div>

          <Btn type="submit" variant="primary" className="mt-2.5 w-full py-2.5" disabled={!query.trim()}>
            <Send size={14} /> Gửi cho AloSM
          </Btn>
        </form>

        <div className="mt-4">
          <p className="mb-2 text-[0.72rem] font-bold tracking-[0.14em] text-[#456669] uppercase">
            {searching ? 'Đang tra cứu…' : failed ? 'Không tra cứu được' : 'Địa chỉ tìm thấy'}
          </p>

          {results.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#d3e9e9] bg-[#f8fdfd] p-3 text-center text-[0.8rem] text-[#456669]">
              {query.trim().length < 3
                ? 'Nhập ít nhất 3 ký tự để tra cứu.'
                : searching
                  ? 'Đang hỏi bộ chuẩn hoá địa chỉ…'
                  : 'Chưa có kết quả nào khớp.'}
            </p>
          ) : (
            <ul className="max-h-52 space-y-1 overflow-y-auto pr-1">
              {results.map((candidate) => (
                <li key={candidate.id}>
                  <button
                    type="button"
                    onClick={() => send(candidate.displayAddress)}
                    className={cx(
                      'flex w-full cursor-pointer items-start gap-2.5 rounded-xl border border-[#d3e9e9] bg-[#f2fbfb] p-2.5 text-left transition-all',
                      'hover:border-[#40c0c0] hover:bg-[#e4f8f8]',
                    )}
                  >
                    <MapPin size={14} className="mt-0.5 flex-none text-[#186a6a]" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[0.86rem] font-bold text-[#08383a]">
                        {candidate.displayAddress}
                      </span>
                      <span className="block truncate text-[0.76rem] text-[#456669]">
                        {[candidate.ward, candidate.district, candidate.city]
                          .filter(Boolean)
                          .join(' · ')}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
