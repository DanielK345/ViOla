import type { VehicleSlot } from "@/features/assistant-widget/contracts/snapshot";
import type { SendCommand } from "./types";

type Props = { value: VehicleSlot; onCommand: SendCommand; disabled?: boolean };

export function CarSelector({ value, onCommand, disabled }: Props) {
  if (value.options.length === 0) return null;
  return (
    <section aria-label="Loại xe" className="space-y-2">
      <div className="text-sm font-medium text-slate-700">Loại xe</div>
      <ul className="grid grid-cols-2 gap-2">
        {value.options.map((option) => {
          const selected = value.selected === option.value;
          return (
            <li key={option.value}>
              <button
                type="button"
                aria-pressed={selected}
                disabled={disabled}
                onClick={() => void onCommand({ method: "vehicle.choose", vehicle_type: option.value })}
                className={`w-full rounded-lg border px-3 py-2 text-left disabled:opacity-40 ${
                  selected ? "border-emerald-600 bg-emerald-50" : "border-slate-300 bg-white"
                }`}
              >
                <span className="block text-sm font-medium text-slate-900">{option.display_name}</span>
                <span className="block text-xs text-slate-500">{option.subtitle}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
