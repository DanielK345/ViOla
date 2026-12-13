import { Coffee, Radio } from "lucide-react";
import type { Availability } from "../api";

type Props = {
  availability: Availability;
  onBreak: boolean;
  live: boolean;
  busy: boolean;
  onToggleBreak: () => void;
};

export function SeatPanel({ availability, onBreak, live, busy, onToggleBreak }: Props) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-4 shadow-sm dark:bg-slate-950">
      <div className="flex items-center gap-3 text-sm">
        <Radio className={`h-4 w-4 ${live ? "text-emerald-500" : "text-amber-500"}`} aria-hidden />
        <span role="status" className="font-semibold text-slate-700 dark:text-slate-200">
          {live ? "Đang cập nhật trực tiếp" : "Mất kết nối, đang nối lại…"}
        </span>
        <span className="text-slate-500">
          {availability.operators_available} sẵn sàng · {availability.operators_on_break} nghỉ · {availability.operators_on_duty} trực
        </span>
      </div>
      <button
        type="button"
        aria-pressed={onBreak}
        disabled={busy}
        onClick={onToggleBreak}
        className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-sm font-semibold disabled:opacity-50 ${onBreak ? "border-amber-400 bg-amber-50 text-amber-800" : "border-slate-200 text-slate-600 dark:border-white/10 dark:text-slate-200"}`}
      >
        <Coffee className="h-4 w-4" aria-hidden /> {onBreak ? "Quay lại làm việc" : "Nghỉ giải lao"}
      </button>
    </div>
  );
}
