import React from 'react'
import { AlertTriangle, FileCheck, PhoneOff, X } from 'lucide-react'

/**
 * The two confirmations on the operator's ticket.
 *
 * Both actions here are one-way from the customer's side: «Chốt đơn» creates a
 * ride, and «Ngắt máy» ends a conversation someone is waiting in. A misclick on
 * either is not undoable by the operator, so both stop and ask — and the stop
 * shows *what* is about to happen, not a bare «bạn có chắc không».
 */

export type HangUpReason = 'CUSTOMER_LEFT' | 'NO_RIDE_NEEDED' | 'OTHER'

interface Shell {
  onCancel: () => void
  children: React.ReactNode
  title: string
  tone: 'ok' | 'danger'
}

function DialogShell({ onCancel, children, title, tone }: Shell) {
  return (
    // `role`/`aria-modal` were missing here while the customer-facing
    // `EndCallDialog` has always had them. Both of these stop a call — one
    // books a ride, one ends a conversation someone is waiting in — and
    // neither was announced as a dialog or reachable by role.
    <div
      className="absolute inset-0 z-50 grid place-items-center bg-[#08383a]/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="w-full max-w-sm overflow-hidden rounded-2xl border border-[#b9dcdc] bg-white shadow-[0_24px_60px_rgba(8,56,58,0.35)]">
        <header
          className={`flex items-center justify-between px-4 py-3 ${
            tone === 'ok' ? 'bg-[#e2f4ea] text-[#0c5336]' : 'bg-[#fef2f2] text-[#a82a22]'
          }`}
        >
          <span className="flex items-center gap-2 text-sm font-extrabold">
            {tone === 'ok' ? <FileCheck size={15} /> : <AlertTriangle size={15} />}
            {title}
          </span>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Đóng"
            className="cursor-pointer rounded-lg p-1 hover:bg-black/5"
          >
            <X size={14} />
          </button>
        </header>
        <div className="px-4 py-3.5">{children}</div>
      </div>
    </div>
  )
}

const Row: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div className="flex items-baseline gap-2 py-1 text-xs">
    <span className="w-[86px] flex-none text-[12px] font-bold tracking-wide text-[#456669] uppercase">
      {label}
    </span>
    <span className="min-w-0 flex-1 font-semibold text-[#08383a]">{children}</span>
  </div>
)

/** «Chốt đơn» — read back what the gateway is about to be asked for. */
export const ConfirmBookingDialog: React.FC<{
  code: string
  pickup: string
  destination: string
  vehicleLabel: string
  fare: string
  pending: boolean
  onConfirm: () => void
  onCancel: () => void
}> = ({ code, pickup, destination, vehicleLabel, fare, pending, onConfirm, onCancel }) => (
  <DialogShell title="Xác nhận chốt đơn" tone="ok" onCancel={onCancel}>
    <div className="rounded-xl border border-[#d3e9e9] bg-[#f8fdfd] px-3 py-2">
      <Row label="Cuộc gọi">{code}</Row>
      <Row label="Điểm đón">{pickup}</Row>
      <Row label="Điểm đến">{destination}</Row>
      <Row label="Hạng xe">{vehicleLabel}</Row>
      <Row label="Cước">{fare}</Row>
    </div>

    <p className="mt-3 text-[12px] leading-relaxed text-[#456669]">
      Chốt đơn tạo chuyến đi thật cho khách và đóng cuộc chuyển giao này. Máy chủ báo giá lại
      lần nữa khi nhận lệnh.
    </p>

    <div className="mt-3.5 flex gap-2">
      <button
        type="button"
        onClick={onConfirm}
        disabled={pending}
        className="flex-1 cursor-pointer rounded-xl bg-[#106b45] py-2.5 text-xs font-extrabold text-white transition-colors hover:bg-[#0c5336] disabled:cursor-not-allowed disabled:bg-[#c3ddd2]"
      >
        {pending ? 'Đang chốt…' : 'Xác nhận chốt đơn'}
      </button>
      <button
        type="button"
        onClick={onCancel}
        className="cursor-pointer rounded-xl border border-[#b9dcdc] bg-white px-4 py-2.5 text-xs font-bold text-[#456669] hover:bg-[#f2fbfb]"
      >
        Huỷ
      </button>
    </div>
  </DialogShell>
)

/**
 * «Ngắt máy» — the reason is recorded, not just acted on.
 *
 * Three endings, and they are not all failures: «Kết thúc, không đặt xe» closes
 * the handoff as `RESOLVED` because the work was done — a fare question
 * answered, a wrong number — there is simply no trip at the end of it. The
 * other two close it as `ABANDONED`.
 *
 * Handing the call back to the queue is *not* here. It ends nothing, so it is a
 * button of its own rather than a fourth answer to "why did this call end".
 *
 * «Kết thúc, không đặt xe» closes it as `RESOLVED`; the other two close it as
 * `ABANDONED`. They differ in the reason stored beside it. That reason is the
 * operator's, kept apart from the agent's `handoffReason`: a call escalated for
 * a tool failure can still end with the caller hanging up, and one column could
 * never say both.
 *
 * «Lý do khác» used to close nothing at all — the console let go of the call
 * locally, so the ticket stayed `ACCEPTED` and assigned to a seat nobody was
 * sitting at, no other operator could take it, and the caller was never told.
 * The note went nowhere either. Both now travel to the gateway, so the note is
 * required for that answer: a reason of "other" with nothing after it records
 * less than no reason at all.
 */
export const ConfirmHangUpDialog: React.FC<{
  code: string
  reason: HangUpReason
  note: string
  onReasonChange: (reason: HangUpReason) => void
  onNoteChange: (note: string) => void
  onConfirm: () => void
  onCancel: () => void
}> = ({ code, reason, note, onReasonChange, onNoteChange, onConfirm, onCancel }) => (
  <DialogShell title="Ngắt máy" tone="danger" onCancel={onCancel}>
    <p className="text-xs font-semibold text-[#08383a]">
      Ngắt cuộc gọi <span className="font-mono">{code}</span> vì lý do gì?
    </p>

    <div className="mt-2.5 flex flex-col gap-1.5">
      {(
        [
          ['CUSTOMER_LEFT', 'Khách ngắt máy', 'Đóng cuộc chuyển giao, ghi nhận khách rời máy.'],
          [
            'NO_RIDE_NEEDED',
            'Kết thúc, không đặt xe',
            'Đã xử lý xong nhưng khách không đặt chuyến — hỏi giá, gọi nhầm, đổi ý.',
          ],
          ['OTHER', 'Lý do khác', 'Đóng cuộc chuyển giao, ghi lại lý do anh/chị nhập bên dưới.'],
        ] as const
      ).map(([value, label, hint]) => (
        <label
          key={value}
          className={`cursor-pointer rounded-xl border px-3 py-2 transition-colors ${
            reason === value
              ? 'border-[#1f7e7e] bg-[#e4f8f8]'
              : 'border-[#b9dcdc] bg-white hover:bg-[#f8fdfd]'
          }`}
        >
          <span className="flex items-center gap-2">
            <span
              className={`grid h-3.5 w-3.5 flex-none place-items-center rounded-full border ${
                reason === value ? 'border-[#1f7e7e]' : 'border-[#b9dcdc]'
              }`}
            >
              {reason === value && <span className="h-2 w-2 rounded-full bg-[#1f7e7e]" />}
            </span>
            <span className="text-xs font-extrabold text-[#08383a]">{label}</span>
          </span>
          <span className="mt-0.5 block pl-5.5 text-[12px] text-[#456669]">{hint}</span>
          <input
            type="radio"
            name="hangup-reason"
            className="sr-only"
            checked={reason === value}
            onChange={() => onReasonChange(value)}
          />
        </label>
      ))}
    </div>

    {reason === 'OTHER' && (
      <label className="mt-2.5 block">
        <span className="text-[12px] font-bold text-[#456669]">Lý do (bắt buộc)</span>
        <input
          type="text"
          value={note}
          onChange={(event) => onNoteChange(event.target.value)}
          placeholder="Vì sao kết thúc cuộc gọi này…"
          className="mt-1 w-full rounded-lg border border-[#b9dcdc] bg-white px-2.5 py-1.5 text-xs text-[#08383a] outline-none focus:border-[#1f7e7e]"
        />
        <span className="mt-1 block text-[11px] leading-relaxed text-[#456669]">
          Lý do được lưu vào lịch sử cuộc gọi cùng cuộc chuyển giao này.
        </span>
      </label>
    )}

    <div className="mt-3.5 flex gap-2">
      <button
        type="button"
        onClick={onConfirm}
        disabled={reason === 'OTHER' && !note.trim()}
        className="flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-[#dc2626] py-2.5 text-xs font-extrabold text-white transition-colors hover:bg-[#b91c1c] disabled:cursor-not-allowed disabled:bg-[#e5b4b1] disabled:hover:bg-[#e5b4b1]"
      >
        <PhoneOff size={13} /> Ngắt máy
      </button>
      <button
        type="button"
        onClick={onCancel}
        className="cursor-pointer rounded-xl border border-[#b9dcdc] bg-white px-4 py-2.5 text-xs font-bold text-[#456669] hover:bg-[#f2fbfb]"
      >
        Huỷ
      </button>
    </div>
  </DialogShell>
)
