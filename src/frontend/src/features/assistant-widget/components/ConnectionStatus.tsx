import type { ConnectionView } from "../lib/connection";

type Props = { view: ConnectionView; autoRetry: boolean; onRetry: () => void };

export function ConnectionStatus({ view, autoRetry, onRetry }: Props) {
  return (
    <div className="text-center" aria-live="polite">
      <h2 className="text-xl font-bold text-slate-900">Trợ lý đặt xe</h2>
      <p className="mt-1 text-sm text-slate-500">{view.label}</p>
      {view.showRecovery ? (
        <div className="mt-2">
          <p className="text-sm text-rose-600">{view.recoveryMessage}</p>
          <button
            type="button"
            onClick={onRetry}
            disabled={autoRetry}
            className="mt-3 rounded-xl bg-teal-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
          >
            {autoRetry ? "Đang khôi phục cuộc gọi…" : "Khôi phục cuộc gọi"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
