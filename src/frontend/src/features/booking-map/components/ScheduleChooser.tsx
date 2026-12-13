import { useState } from "react";
import type { RideSchedule } from "@/features/assistant-widget/contracts/snapshot";
import { formatPickupTime } from "../lib/format";
import { pickupAtFromLocalInput } from "../lib/panelModel";
import type { SendCommand } from "./types";

type Props = { value: RideSchedule | null | undefined; onCommand: SendCommand; disabled?: boolean; now?: () => Date };

export function ScheduleChooser({ value, onCommand, disabled, now = () => new Date() }: Props) {
  const [local, setLocal] = useState("");
  const [error, setError] = useState<string | null>(null);
  const scheduled = value?.kind === "scheduled" || value?.kind === "later";
  const chosen = formatPickupTime(value?.pickup_at, value?.timezone);

  function submitScheduled() {
    const pickupAt = pickupAtFromLocalInput(local, now());
    if (!pickupAt) {
      setError("Chọn một thời điểm trong tương lai.");
      return;
    }
    setError(null);
    void onCommand({ method: "schedule.choose", kind: "scheduled", pickup_at: pickupAt });
  }

  return (
    <section aria-label="Giờ đón" className="space-y-2">
      <div className="text-sm font-medium text-slate-700">Giờ đón</div>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={disabled}
          aria-pressed={value?.kind === "now"}
          onClick={() => void onCommand({ method: "schedule.choose", kind: "now" })}
          className={`rounded-lg border px-3 py-1.5 text-sm disabled:opacity-40 ${
            value?.kind === "now" ? "border-emerald-600 bg-emerald-50" : "border-slate-300 bg-white"
          }`}
        >
          Đón ngay
        </button>
      </div>
      <div className="flex gap-2">
        <input
          type="datetime-local"
          value={local}
          onChange={(event) => setLocal(event.target.value)}
          aria-label="Hẹn giờ đón"
          disabled={disabled}
          className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
        />
        <button
          type="button"
          disabled={disabled || !local}
          onClick={submitScheduled}
          className="rounded-lg bg-slate-900 px-3 text-sm text-white disabled:opacity-40"
        >
          Hẹn giờ
        </button>
      </div>
      {error ? <p role="alert" className="text-xs text-red-600">{error}</p> : null}
      {scheduled && chosen ? <p className="text-xs text-slate-600">Đã hẹn đón lúc {chosen}.</p> : null}
    </section>
  );
}
