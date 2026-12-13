import { LiveKitRoom } from "@livekit/components-react";
import { LogOut } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError } from "@/app/config/api";
import {
  acceptHandoff,
  getOperatorToken,
  releaseHandoff,
  reportCustomerLeft,
  resolveHandoff,
  setBreak,
  type HandoffRecord,
  type OperatorToken,
  type ResolutionReason,
} from "./api";
import { ActiveCall } from "./components/ActiveCall";
import { QueueList } from "./components/QueueList";
import { SeatPanel } from "./components/SeatPanel";
import { myCall, sortedQueue } from "./state/queueReducer";
import { useHandoffQueue } from "./state/useHandoffQueue";

type Props = { onSwitchAccount: () => void; onUnauthorized: () => void };

function messageOf(cause: unknown, fallback: string): string {
  return cause instanceof ApiError ? cause.message : fallback;
}

/**
 * The operator's whole screen: live queue, one seat, and the call they hold. Server state arrives over the
 * stream, so a button press only asks the server; the result shows up when the stream says so.
 */
export function OpsConsole({ onSwitchAccount, onUnauthorized }: Props) {
  const { state, fatal, apply } = useHandoffQueue();
  const [token, setToken] = useState<OperatorToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (fatal) onUnauthorized();
  }, [fatal, onUnauthorized]);

  const queue = useMemo(() => sortedQueue(state), [state]);
  const current = myCall(state);
  const operatorId = state.me.operator_id;

  const guard = useCallback(async (work: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (cause) {
      setError(messageOf(cause, fallback));
    } finally {
      setBusy(false);
    }
  }, []);

  const accept = async (handoff: HandoffRecord) => {
    setLoadingId(handoff.handoff_id);
    setError(null);
    try {
      await acceptHandoff(handoff.handoff_id);
      setToken(await getOperatorToken(handoff.handoff_id));
    } catch (cause) {
      // Someone else took it, or the seat is busy: the stream already shows the truth.
      setError(messageOf(cause, "Không thể nhận cuộc gọi"));
    } finally {
      setLoadingId(null);
    }
  };

  const toggleBreak = () =>
    void guard(async () => {
      const result = await setBreak(!state.me.on_break);
      apply({ type: "presence", availability: result.availability, onBreak: result.on_break });
    }, "Không đổi được trạng thái nghỉ");

  const leave = () => setToken(null);

  const release = (handoff: HandoffRecord) =>
    void guard(async () => {
      await releaseHandoff(handoff.handoff_id);
      leave();
    }, "Không trả lại được cuộc gọi");

  const resolve = (handoff: HandoffRecord, resolution: { reason: ResolutionReason; note: string }) =>
    void guard(async () => {
      await resolveHandoff(handoff.handoff_id, resolution);
      leave();
    }, "Không đóng được cuộc gọi");

  const customerLeft = (handoff: HandoffRecord) => {
    // The worker may already be gone after a takeover, so the console reports it as well. It is idempotent.
    void reportCustomerLeft(handoff.handoff_id).catch(() => undefined);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#008F88]">AloSM operator</p>
          <h1 className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">Hàng chờ tổng đài</h1>
        </div>
        <button type="button" onClick={onSwitchAccount} className="flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold text-slate-600 dark:border-white/10 dark:text-slate-200">
          <LogOut className="h-4 w-4" /> Đổi tài khoản
        </button>
      </div>
      <SeatPanel availability={state.availability} onBreak={state.me.on_break} live={state.live} busy={busy} onToggleBreak={toggleBreak} />
      {error ? <p role="alert" className="rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{error}</p> : null}
      {current && token && token.handoff_id === current.handoff_id ? (
        <LiveKitRoom token={token.participant_token} serverUrl={token.server_url} connect audio onDisconnected={leave}>
          <ActiveCall
            handoff={current}
            busy={busy}
            onRelease={() => release(current)}
            onResolve={(resolution) => resolve(current, resolution)}
            onCustomerLeft={() => customerLeft(current)}
          />
        </LiveKitRoom>
      ) : (
        <QueueList open={queue.open} closed={queue.closed} operatorId={operatorId} seatBusy={Boolean(current)} loadingId={loadingId} onAccept={(handoff) => void accept(handoff)} />
      )}
    </div>
  );
}
