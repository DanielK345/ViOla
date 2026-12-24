/**
 * «Sẵn sàng» / «Tạm nghỉ» on the dispatcher header.
 *
 * Two things this fixes, both of which were invisible from the screen.
 *
 * The pair used to hold its own `useState`. Pressing «Tạm nghỉ» recoloured the
 * button and nothing else — the operator was paused on their own screen while
 * the queue kept routing to them and ViOla kept telling callers a human was
 * coming. The state now belongs to the server (`POST /hitl/shift/status`) and
 * this only renders it.
 *
 * And every button carries a border, transparent on the half that is not
 * selected. Only the selected one used to have an edge, so a 1px line appeared
 * and disappeared on each press — two pixels each way, on the one control whose
 * job is being clicked back and forth. `transition-colors` rather than
 * `transition-all` for the same reason: `all` animates geometry too, which
 * turns the jump into a slide.
 */
export function ShiftToggle({
  onBreak,
  onSetBreak,
}: {
  /** From `ShiftSummary.viewerOnBreak`; false while the summary is loading. */
  onBreak: boolean;
  onSetBreak: (onBreak: boolean) => void;
}) {
  return (
    <div className="flex items-center gap-1.5">
      <button
        type="button"
        // Pressed rather than disabled: after a reconnect the operator has to
        // be able to re-assert the state they are already showing, and a
        // control that goes dead under the cursor explains nothing.
        aria-pressed={!onBreak}
        onClick={() => onSetBreak(false)}
        className={`cursor-pointer rounded-lg border px-3 py-1 text-xs font-bold transition-colors ${
          onBreak
            ? 'border-[#d3e9e9] bg-white text-[#456669]'
            : 'border-transparent bg-[#106b45] text-white shadow-2xs'
        }`}
      >
        Sẵn sàng
      </button>
      <button
        type="button"
        aria-pressed={onBreak}
        onClick={() => onSetBreak(true)}
        className={`cursor-pointer rounded-lg border px-3 py-1 text-xs font-bold transition-colors ${
          onBreak
            ? 'border-transparent bg-[#9c5a00] text-white shadow-2xs'
            : 'border-[#d3e9e9] bg-white text-[#456669]'
        }`}
      >
        Tạm nghỉ
      </button>
    </div>
  );
}
