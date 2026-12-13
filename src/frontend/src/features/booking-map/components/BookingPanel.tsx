import { Suspense, lazy, useMemo } from "react";
import type { BookingSnapshot } from "@/features/assistant-widget/contracts/snapshot";
import { pointOf } from "../lib/mapView";
import { panelModel } from "../lib/panelModel";
import type { RoutePreviewFetcher } from "../lib/routePreview";
import type { MapTiles } from "../lib/tiles";
import { useRoute } from "../lib/useRoute";
import { formatRouteSummary } from "../lib/format";
import { AddressSearch } from "./AddressSearch";
import { CarSelector } from "./CarSelector";
import { ConfirmBar } from "./ConfirmBar";
import { FareBreakdown } from "./FareBreakdown";
import { ScheduleChooser } from "./ScheduleChooser";
import type { SendCommand } from "./types";

// MapLibre is ~800 kB. Loading it on demand keeps the call screen, and the first spoken greeting, from waiting on it.
const TripMap = lazy(() => import("./TripMap").then((module) => ({ default: module.TripMap })));

type Props = {
  snapshot: BookingSnapshot | null;
  onCommand: SendCommand;
  tiles: MapTiles;
  fetchRoute?: RoutePreviewFetcher;
  /** Block every control, e.g. while the agent is disconnected. */
  disabled?: boolean;
};

/** The booking form and map. Everything on it is rendered from the snapshot; every action is a command. */
export function BookingPanel({ snapshot, onCommand, tiles, fetchRoute, disabled }: Props) {
  const model = useMemo(() => panelModel(snapshot), [snapshot]);
  const pickup = pointOf(snapshot?.pickup.selected);
  const dropoff = pointOf(snapshot?.dropoff.selected);
  const route = useRoute(pickup, dropoff, fetchRoute);
  const summary = route?.status === "OK" ? formatRouteSummary(route) : null;

  return (
    <div className="space-y-4">
      <div className="relative">
        <Suspense fallback={<div className="h-64 w-full animate-pulse rounded-xl bg-slate-100" aria-hidden />}>
          <TripMap pickup={pickup} dropoff={dropoff} route={route} tiles={tiles} />
        </Suspense>
        {summary ? (
          <div className="absolute bottom-2 left-2 rounded-full bg-white/95 px-3 py-1 text-xs font-medium text-slate-800 shadow">
            {summary}
          </div>
        ) : null}
        {route?.status === "ESTIMATED" ? (
          <div className="absolute bottom-2 left-2 rounded-full bg-white/95 px-3 py-1 text-xs text-slate-600 shadow">
            Đường đi ước tính
          </div>
        ) : null}
      </div>

      {snapshot ? (
        <>
          <AddressSearch slot="pickup" value={snapshot.pickup} onCommand={onCommand} disabled={disabled} />
          <AddressSearch slot="dropoff" value={snapshot.dropoff} onCommand={onCommand} disabled={disabled} />
          {model.showVehicles ? <CarSelector value={snapshot.vehicle} onCommand={onCommand} disabled={disabled} /> : null}
          {model.showSchedule ? (
            <ScheduleChooser value={snapshot.schedule} onCommand={onCommand} disabled={disabled} />
          ) : null}
          {model.showFare && snapshot.quote ? <FareBreakdown quote={snapshot.quote} /> : null}
          <ConfirmBar snapshot={snapshot} model={model} onCommand={onCommand} disabled={disabled} />
        </>
      ) : (
        <p className="text-sm text-slate-500">Hãy nói hoặc gõ điểm đón và điểm đến để bắt đầu.</p>
      )}
    </div>
  );
}
