import { LogOut, Mic, MicOff, Undo2 } from "lucide-react";
import { useState } from "react";
import { RESOLUTION_LABELS, RESOLUTION_REASONS, type HandoffRecord, type ResolutionReason } from "../api";

type Props = {
  handoff: HandoffRecord;
  micOn: boolean;
  busy: boolean;
  onToggleMic: () => void;
  /** Hand the call back to the queue. Only offered while nobody has joined the room yet. */
  onRelease: () => void;
  onResolve: (resolution: { reason: ResolutionReason; note: string }) => void;
};

export function TakeoverControls({ handoff, micOn, busy, onToggleMic, onRelease, onResolve }: Props) {
  const left = Boolean(handoff.customer_left_at);
  const [reason, setReason] = useState<ResolutionReason>(left ? "CUSTOMER_LEFT" : "ANSWERED");
  const [note, setNote] = useState("");

  return (
    <div className="space-y-3 rounded-2xl bg-white p-4 shadow-sm dark:bg-slate-950">
      {left ? (
        <p role="alert" className="rounded-xl bg-amber-50 p-3 text-sm font-semibold text-amber-800">
          Khách đã rời cuộc gọi. Bạn có thể ghi chú và đóng cuộc gọi.
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onToggleMic}
          aria-pressed={micOn}
          className={`grid h-11 w-11 place-items-center rounded-full text-white ${micOn ? "bg-[#00A99D]" : "bg-slate-500"}`}
          aria-label={micOn ? "Tắt micro" : "Bật micro"}
        >
          {micOn ? <Mic className="h-5 w-5" /> : <MicOff className="h-5 w-5" />}
        </button>
        {handoff.status === "accepted" ? (
          <button type="button" disabled={busy} onClick={onRelease} className="flex items-center gap-2 rounded-xl border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 disabled:opacity-50">
            <Undo2 className="h-4 w-4" /> Trả lại hàng chờ
          </button>
        ) : null}
      </div>
      <div className="grid gap-2 sm:grid-cols-[14rem_1fr]">
        <label className="text-sm">
          <span className="mb-1 block text-slate-500">Kết quả</span>
          <select value={reason} onChange={(event) => setReason(event.target.value as ResolutionReason)} className="w-full rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10 dark:bg-transparent">
            {RESOLUTION_REASONS.map((value) => (
              <option key={value} value={value}>
                {RESOLUTION_LABELS[value]}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-slate-500">Ghi chú (không ghi thông tin cá nhân)</span>
          <input value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} className="w-full rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10 dark:bg-transparent" />
        </label>
      </div>
      <button
        type="button"
        disabled={busy}
        onClick={() => onResolve({ reason, note })}
        className="flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 font-semibold text-white disabled:opacity-50"
      >
        <LogOut className="h-4 w-4" /> Đóng cuộc gọi
      </button>
    </div>
  );
}
