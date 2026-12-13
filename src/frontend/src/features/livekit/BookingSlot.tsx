import { CircleCheck, CircleQuestionMark, CircleX } from "lucide-react";
import { type BookingSlotStatus } from "./contracts";

const bookingSlotVisuals = {
  missing: {
    Icon: CircleX,
    value: "Chưa Chọn",
    cardClass: "border-rose-200 bg-rose-50/80 dark:border-rose-900/60 dark:bg-rose-950/20",
    valueClass: "text-rose-600 dark:text-rose-400",
  },
  needs_clarification: {
    Icon: CircleQuestionMark,
    value: "Cần làm rõ",
    cardClass: "border-amber-200 bg-amber-50/80 dark:border-amber-900/60 dark:bg-amber-950/20",
    valueClass: "text-amber-600 dark:text-amber-400",
  },
  resolved: {
    Icon: CircleCheck,
    value: "Đã xác định",
    cardClass: "border-emerald-200 bg-emerald-50/80 dark:border-emerald-900/60 dark:bg-emerald-950/20",
    valueClass: "text-emerald-600 dark:text-emerald-400",
  },
} as const;

export function BookingSlot({
  title,
  status,
  resolvedValue,
  clarificationValue,
}: {
  title: string;
  status: BookingSlotStatus;
  resolvedValue?: string;
  clarificationValue?: string | null;
}) {
  const visual = bookingSlotVisuals[status];
  const displayValue = status === "resolved" && resolvedValue
    ? resolvedValue
    : status === "needs_clarification" && clarificationValue
      ? clarificationValue
      : visual.value;

  return (
    <div className={`min-w-0 rounded-xl border px-3 py-2.5 ${visual.cardClass}`}>
      <p className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">
        {title}
      </p>
      <div className={`mt-1.5 flex min-w-0 items-center gap-1.5 font-semibold ${visual.valueClass}`}>
        <visual.Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="truncate text-xs" title={displayValue}>{displayValue}</span>
      </div>
    </div>
  );
}
