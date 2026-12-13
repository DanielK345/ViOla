import type { HandoffRecord } from "../api";
import { RESOLUTION_LABELS, type ResolutionReason } from "../api";
import { formatTime, waitingFor } from "../lib/format";

type Props = {
  open: HandoffRecord[];
  closed: HandoffRecord[];
  operatorId: string | null;
  /** True while this operator already holds a call: the backend allows one, so Accept is off. */
  seatBusy: boolean;
  loadingId: string | null;
  onAccept: (handoff: HandoffRecord) => void;
};

function stateLabel(entry: HandoffRecord, operatorId: string | null): string {
  if (entry.status === "pending") return "Đang chờ";
  if (entry.status === "accepted" || entry.status === "connected") {
    return entry.operator_id === operatorId ? "Bạn đang xử lý" : "Có người xử lý";
  }
  return entry.status === "failed" ? "Không thành công" : "Đã xong";
}

export function QueueList({ open, closed, operatorId, seatBusy, loadingId, onAccept }: Props) {
  if (!open.length && !closed.length) {
    return <p className="rounded-2xl bg-white p-8 text-center text-sm text-slate-500 shadow dark:bg-slate-950">Chưa có yêu cầu chuyển tổng đài viên.</p>;
  }
  return (
    <div className="space-y-6">
      <ul className="grid gap-3" aria-label="Hàng chờ">
        {open.map((entry) => {
          const mine = entry.operator_id === operatorId;
          const takeable = entry.status === "pending";
          return (
            <li
              key={entry.handoff_id}
              data-testid={`queue-${entry.handoff_id}`}
              className={`rounded-2xl border bg-white p-4 shadow-sm dark:bg-slate-950 ${entry.severity === "CRITICAL" ? "border-rose-400" : "border-slate-200 dark:border-white/10"}`}
            >
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="font-bold text-slate-900 dark:text-white">
                    {entry.reason_code} · {entry.queue}
                  </p>
                  <p className="mt-1 text-sm text-slate-500">
                    Ưu tiên {entry.priority} · {entry.severity} · chờ {waitingFor(entry.created_at)}
                  </p>
                  <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">{entry.summary}</p>
                  {entry.customer_left_at ? (
                    <p className="mt-2 text-xs font-semibold text-amber-700">Khách đã rời cuộc gọi lúc {formatTime(entry.customer_left_at)}</p>
                  ) : null}
                </div>
                <div className="shrink-0 text-right">
                  <p className={`text-xs font-semibold ${mine ? "text-[#008F88]" : "text-slate-500"}`}>{stateLabel(entry, operatorId)}</p>
                  {takeable ? (
                    <button
                      type="button"
                      disabled={seatBusy || loadingId === entry.handoff_id}
                      onClick={() => onAccept(entry)}
                      title={seatBusy ? "Bạn đang xử lý một cuộc gọi khác" : undefined}
                      className="mt-2 rounded-xl bg-[#00A99D] px-4 py-2 text-sm font-bold text-white disabled:opacity-50"
                    >
                      {loadingId === entry.handoff_id ? "Đang kết nối…" : "Nhận cuộc gọi"}
                    </button>
                  ) : null}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      {closed.length ? (
        <section aria-label="Đã đóng gần đây">
          <h2 className="mb-2 text-xs font-bold uppercase tracking-[0.18em] text-slate-400">Đã đóng gần đây</h2>
          <ul className="grid gap-2">
            {closed.map((entry) => (
              <li key={entry.handoff_id} className="rounded-xl bg-slate-50 px-4 py-2 text-sm text-slate-600 dark:bg-white/5 dark:text-slate-300">
                {entry.reason_code} · {stateLabel(entry, operatorId)}
                {entry.resolution_reason ? ` · ${RESOLUTION_LABELS[entry.resolution_reason as ResolutionReason] ?? entry.resolution_reason}` : ""}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
