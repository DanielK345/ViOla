import type { AddressSlot } from "@/features/assistant-widget/contracts/snapshot";
import { alternatives, type SlotMode } from "../lib/panelModel";
import type { SendCommand } from "./types";

type Props = {
  slot: "pickup" | "dropoff";
  value: AddressSlot;
  mode: SlotMode;
  onCommand: SendCommand;
  disabled?: boolean;
};

/** Tapping a chip is the same transition as saying "chọn cái thứ hai". */
export function CandidateChips({ slot, value, mode, onCommand, disabled }: Props) {
  if (mode === "confirm") {
    const others = alternatives(value);
    return (
      <div className="space-y-2">
        <div className="flex gap-2">
          <button
            type="button"
            disabled={disabled}
            onClick={() => void onCommand({ method: "slot.confirm", slot })}
            className="rounded-full bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40"
          >
            Đúng rồi
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => void onCommand({ method: "slot.reject", slot })}
            className="rounded-full border border-slate-300 px-3 py-1.5 text-sm text-slate-700 disabled:opacity-40"
          >
            Không phải
          </button>
        </div>
        {others.length > 0 ? <ChipList places={others} slot={slot} onCommand={onCommand} disabled={disabled} /> : null}
      </div>
    );
  }
  if (mode === "choose") {
    return <ChipList places={value.candidates} slot={slot} onCommand={onCommand} disabled={disabled} />;
  }
  return null;
}

function ChipList({
  places,
  slot,
  onCommand,
  disabled,
}: {
  places: AddressSlot["candidates"];
  slot: "pickup" | "dropoff";
  onCommand: SendCommand;
  disabled?: boolean;
}) {
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Gợi ý địa chỉ">
      {places.map((place) => (
        <li key={place.place_id}>
          <button
            type="button"
            disabled={disabled}
            onClick={() => void onCommand({ method: "slot.choose", slot, place_id: place.place_id })}
            className="max-w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-left text-sm disabled:opacity-40"
          >
            <span className="block font-medium text-slate-900">{place.display_name}</span>
            <span className="block truncate text-xs text-slate-500">{place.address}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
