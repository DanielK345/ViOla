import { Suspense, lazy, useMemo } from "react";
import { formatDistance, formatMoney, VEHICLE_LABEL } from "@/features/booking-map/lib/format";
import { tilesFromEnv } from "@/features/booking-map/lib/tiles";
import type { HandoffRecord } from "../api";
import { readCallContext, ROLE_LABELS } from "../lib/callContext";

const TripMap = lazy(() => import("@/features/booking-map/components/TripMap").then((m) => ({ default: m.TripMap })));

function Row({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="flex justify-between gap-3 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right font-medium text-slate-800 dark:text-slate-100">{value || "—"}</dd>
    </div>
  );
}

export function CallContext({ handoff }: { handoff: HandoffRecord }) {
  const context = useMemo(() => readCallContext(handoff), [handoff]);
  const tiles = useMemo(() => tilesFromEnv(import.meta.env as Record<string, string | undefined>), []);
  const { snapshot, transcript, pickup, dropoff } = context;

  return (
    <div className="space-y-4">
      <div className="rounded-2xl bg-slate-50 p-4 dark:bg-white/5">
        <p className="font-semibold text-slate-800 dark:text-slate-100">{handoff.reason}</p>
        <p className="mt-2 whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{handoff.summary}</p>
      </div>
      {snapshot ? (
        <dl className="space-y-1 rounded-2xl bg-white p-4 shadow-sm dark:bg-slate-950" aria-label="Thông tin đặt xe">
          <Row label="Điểm đón" value={snapshot.pickup.selected?.display_name} />
          <Row label="Điểm đến" value={snapshot.dropoff.selected?.display_name} />
          <Row label="Loại xe" value={snapshot.vehicle.selected ? VEHICLE_LABEL[snapshot.vehicle.selected] ?? snapshot.vehicle.selected : null} />
          <Row label="Giờ đón" value={snapshot.schedule?.kind === "now" ? "Đi ngay" : snapshot.schedule?.raw ?? snapshot.schedule?.pickup_at} />
          <Row label="Giá ước tính" value={snapshot.quote ? `${formatMoney(snapshot.quote.amount, snapshot.quote.currency)} · ${formatDistance(snapshot.quote.distance_km)}` : null} />
          <Row label="Trạng thái" value={snapshot.status} />
        </dl>
      ) : (
        <p className="text-sm text-slate-500">Trợ lý chưa gửi thông tin đặt xe.</p>
      )}
      {pickup || dropoff ? (
        <Suspense fallback={<div className="h-56 animate-pulse rounded-2xl bg-slate-100" />}>
          <TripMap pickup={pickup} dropoff={dropoff} route={null} tiles={tiles} className="h-56 w-full overflow-hidden rounded-2xl" />
        </Suspense>
      ) : null}
      {transcript.length ? (
        <ol className="max-h-64 space-y-2 overflow-y-auto rounded-2xl bg-white p-4 text-sm shadow-sm dark:bg-slate-950" aria-label="Lời thoại đã che thông tin cá nhân">
          {transcript.map((line, index) => (
            <li key={index}>
              <span className="font-semibold text-slate-500">{ROLE_LABELS[line.role] ?? line.role}: </span>
              <span className="text-slate-800 dark:text-slate-100">{line.text}</span>
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
