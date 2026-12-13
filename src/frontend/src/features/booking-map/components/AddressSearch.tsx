import { MapPin, Navigation, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import type { AddressSlot } from "@/features/assistant-widget/contracts/snapshot";
import { addressUtterance, slotMode } from "../lib/panelModel";
import { CandidateChips } from "./CandidateChips";
import type { SendCommand } from "./types";

type Props = {
  slot: "pickup" | "dropoff";
  value: AddressSlot;
  onCommand: SendCommand;
  disabled?: boolean;
};

const COPY = {
  pickup: { label: "Điểm đón", placeholder: "Bạn muốn được đón ở đâu?", Icon: Navigation },
  dropoff: { label: "Điểm đến", placeholder: "Bạn muốn đi đâu?", Icon: MapPin },
} as const;

/**
 * One end of the trip. Typing sends the same sentence a rider would say, so a typed address and a
 * spoken one take the same path through the conversation engine.
 */
export function AddressSearch({ slot, value, onCommand, disabled }: Props) {
  const [query, setQuery] = useState("");
  const mode = slotMode(value);
  const { label, placeholder, Icon } = COPY[slot];

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = query.trim();
    if (!text || disabled) return;
    void onCommand({ method: "text.input", text: addressUtterance(slot, text) });
    setQuery("");
  }

  return (
    <section aria-label={label} className="space-y-2">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
        <Icon className="h-4 w-4" aria-hidden />
        {label}
      </div>

      {value.selected ? (
        <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
          <div className="text-sm font-medium text-slate-900">{value.selected.display_name}</div>
          <div className="text-xs text-slate-500">{value.selected.address}</div>
        </div>
      ) : null}

      <CandidateChips slot={slot} value={value} mode={mode} onCommand={onCommand} disabled={disabled} />

      {mode === "done" ? null : (
        <form onSubmit={submit} className="flex gap-2">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            aria-label={`${label}: nhập địa chỉ`}
            disabled={disabled}
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={disabled || !query.trim()}
            aria-label={`Tìm ${label.toLowerCase()}`}
            className="rounded-lg bg-slate-900 px-3 text-white disabled:opacity-40"
          >
            <Search className="h-4 w-4" aria-hidden />
          </button>
        </form>
      )}
    </section>
  );
}
