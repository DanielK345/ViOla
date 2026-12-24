import { Mic, PhoneOff, X } from 'lucide-react'

/**
 * The stop before a call ends.
 *
 * Hanging up is one-way from the caller's side: the socket closes, the gateway
 * writes the call log, and a conversation that was mid-booking cannot be
 * resumed — the next call starts over with a new greeting. So the button asks,
 * and the question says what is about to be lost rather than a bare «bạn có
 * chắc không».
 *
 * After a ride exists the wording changes: nothing is lost by hanging up then,
 * and telling someone their booking is at risk when it is not would stop them
 * from ending a call they are finished with.
 *
 * Reached two ways. The «Kết thúc gọi» button opens it, and so does saying
 * «kết thúc cuộc gọi» or «hủy chuyến» — the gateway hears those, asks the same
 * question out loud, and publishes `endRequest: 'PENDING'` so this appears
 * beside it. It is one question with two answers, not two questions: whoever
 * asked, «Tiếp tục gọi» and «Kết thúc gọi» both settle it.
 */
export function EndCallDialog({
  hasBooking,
  bookingCode,
  bookingCodeFull = null,
  askedByVoice = false,
  onConfirm,
  onCancel,
}: {
  /** True once the call produced a ride — by the agent or by an operator. */
  hasBooking: boolean
  /**
   * The short reference from `bookingRefOf`, shown so the caller can see the
   * trip is already recorded.
   */
  bookingCode?: string | null
  /** Raw id behind the reference — tooltip only, never rendered. */
  bookingCodeFull?: string | null
  /**
   * True when the customer asked out loud rather than pressing the button.
   *
   * ViOla has just said this question, so the dialog names where it came from
   * — an unexplained modal appearing mid-sentence reads as a glitch, and the
   * line also tells someone who did not mean it that speaking is enough to
   * answer.
   */
  askedByVoice?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="Kết thúc gọi"
      onClick={(event) => event.target === event.currentTarget && onCancel()}
    >
      <div className="w-full max-w-sm rounded-2xl border border-[#b9dcdc] bg-white p-5 shadow-2xl">
        <header className="flex items-start justify-between gap-3 border-b border-[#d3e9e9] pb-3">
          <div className="flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-[#fef2f2] text-[#a82a22]">
              <PhoneOff size={17} />
            </span>
            <h3 className="text-[1.05rem] font-extrabold text-[#08383a]">Kết thúc gọi?</h3>
          </div>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Đóng"
            className="grid h-7 w-7 flex-none cursor-pointer place-items-center rounded-full bg-[#f2fbfb] text-[#456669] transition-colors hover:bg-[#d3e9e9]"
          >
            <X size={15} />
          </button>
        </header>

        <p className="mt-3.5 text-[0.82rem] leading-relaxed text-[#456669]">
          {hasBooking ? (
            <>
              Chuyến{' '}
              {bookingCode && bookingCode !== '—' ? (
                // Wraps rather than widens: a composite key that slipped past
                // `bookingRefOf` must not push the dialog off the screen.
                <span
                  className="font-bold break-all text-[#08383a]"
                  title={bookingCodeFull ?? bookingCode}
                >
                  {bookingCode}
                </span>
              ) : (
                'của anh chị'
              )}{' '}
              đã được ghi nhận và không bị ảnh hưởng. Anh chị có thể xem lại trong lịch sử chuyến
              đi.
            </>
          ) : (
            <>
              Cuộc gọi này chưa đặt được xe. Kết thúc bây giờ thì nội dung đang trao đổi sẽ không
              tiếp tục được — lần gọi sau sẽ bắt đầu lại từ đầu.
            </>
          )}
        </p>

        {askedByVoice && (
          <p className="mt-2.5 flex items-start gap-1.5 rounded-lg bg-[#f2fbfb] px-2.5 py-2 text-[0.78rem] leading-relaxed font-semibold text-[#186a6a]">
            <Mic size={14} className="mt-0.5 flex-none" />
            ViOla vừa hỏi lại câu này. Anh chị trả lời bằng lời cũng được.
          </p>
        )}

        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="flex-1 cursor-pointer rounded-xl border border-[#b9dcdc] bg-white px-3 py-2.5 text-[0.82rem] font-bold text-[#08383a] transition-colors hover:bg-[#f2fbfb]"
          >
            Tiếp tục gọi
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="flex-1 cursor-pointer rounded-xl bg-[#a82a22] px-3 py-2.5 text-[0.82rem] font-bold text-white transition-colors hover:bg-[#8d211a]"
          >
            Kết thúc gọi
          </button>
        </div>
      </div>
    </div>
  )
}
