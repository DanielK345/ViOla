import type { BookingSnapshot } from "@/features/assistant-widget/contracts/snapshot";
import { formatEta, formatMoney } from "../lib/format";
import type { PanelModel } from "../lib/panelModel";
import type { SendCommand } from "./types";

type Props = { snapshot: BookingSnapshot; model: PanelModel; onCommand: SendCommand; disabled?: boolean };

/** The only control that books. It carries the fingerprint of the quote the customer is looking at. */
export function ConfirmBar({ snapshot, model, onCommand, disabled }: Props) {
  const { quote, booking } = snapshot;

  if (booking) {
    return (
      <section aria-label="Đặt xe thành công" className="rounded-xl border border-emerald-300 bg-emerald-50 p-3">
        <div className="font-medium text-emerald-900">Đã đặt xe · {booking.booking_id}</div>
        <div className="text-sm text-emerald-800">
          {formatMoney(booking.estimated_fare, booking.currency)} · tài xế đến sau {formatEta(booking.eta_minutes)}
        </div>
      </section>
    );
  }

  if (model.cancellationPending) {
    return (
      <section aria-label="Xác nhận hủy" className="space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-3">
        <div className="text-sm text-amber-900">Bạn muốn hủy chuyến này?</div>
        <div className="flex gap-2">
          <button type="button" disabled={disabled} onClick={() => void onCommand({ method: "text.input", text: "Có, hủy chuyến" })} className="rounded-lg bg-red-600 px-3 py-1.5 text-sm text-white disabled:opacity-40">
            Hủy chuyến
          </button>
          <button type="button" disabled={disabled} onClick={() => void onCommand({ method: "text.input", text: "Không, giữ chuyến" })} className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm disabled:opacity-40">
            Giữ chuyến
          </button>
        </div>
      </section>
    );
  }

  return (
    <div className="space-y-2">
      {quote ? (
        <button
          type="button"
          disabled={disabled || !model.canConfirm}
          onClick={() => void onCommand({ method: "booking.confirm", quote_fingerprint: quote.fingerprint })}
          className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-base font-semibold text-white disabled:bg-slate-300"
        >
          Xác nhận đặt xe · {formatMoney(quote.amount, quote.currency)}
        </button>
      ) : null}
      {model.confirmHint ? <p className="text-xs text-slate-500">{model.confirmHint}</p> : null}
      {snapshot.failure ? (
        <p role="alert" className="text-xs text-red-600">{snapshot.failure.message}</p>
      ) : null}
      {model.handoffActive ? (
        <p className="text-xs text-slate-600">Đang kết nối bạn với nhân viên hỗ trợ…</p>
      ) : (
        <button
          type="button"
          disabled={disabled}
          onClick={() => void onCommand({ method: "handoff.request", reason: "Khách yêu cầu gặp nhân viên" })}
          className="text-xs text-slate-600 underline disabled:opacity-40"
        >
          Gặp nhân viên hỗ trợ
        </button>
      )}
    </div>
  );
}
