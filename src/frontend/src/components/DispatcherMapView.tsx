import { MapPin } from 'lucide-react';

import type { AddressCandidate } from '@/lib/types';

import { TripMap } from './trip-map';

/**
 * The operator's map — the same map the customer is looking at.
 *
 * It used to be a picture of a map: one hard-coded CARTO raster tile of a
 * single square of Hanoi at zoom 12, four cabs at CSS percentages drifting on
 * `Math.sin(Date.now())`, an SVG curve between two fixed points, and zoom
 * buttons that moved a number and nothing else. None of it moved when the
 * addresses did, because it never had the coordinates — `DispatchCall` carries
 * the two addresses as *strings*.
 *
 * So this now takes the candidates and hands them to `TripMap`, which is what
 * the customer's `LiveTripMap` does: Goong vector tiles when
 * `VITE_GOONG_MAPTILES_KEY` is set, real markers at real coordinates, and the
 * driving line from `GET /routes` (Goong `/v2/direction` behind it). One map
 * component, so the two screens cannot disagree about where a ride is going.
 *
 * The source is the operator's working ticket, not the handoff payload: an
 * address the operator corrects has to move the pin, or the map is showing them
 * the thing they just fixed.
 */
export function DispatcherMapView({
  pickup,
  destination,
  compact = false,
}: {
  pickup: AddressCandidate | null;
  destination: AddressCandidate | null;
  /** Drop the caption strip when the map sits in the narrow takeover column. */
  compact?: boolean;
}) {
  if (!pickup && !destination) {
    return (
      <div className="grid h-full w-full place-items-center bg-[#f2fbfb] p-4 text-center">
        <p className="max-w-[260px] text-[13px] font-semibold text-[#456669]">
          <MapPin size={16} className="mx-auto mb-1.5 text-[#186a6a]" />
          Bản đồ hiện khi phiếu có ít nhất một địa chỉ đã chọn.
        </p>
      </div>
    );
  }

  return (
    <div className="relative h-full w-full">
      {!compact && (
        <div className="absolute top-3 left-3 z-10 rounded-lg border border-[#d3e9e9] bg-white/95 px-2.5 py-1.5 text-[12px] font-bold text-[#08383a] shadow-2xs">
          Lộ trình trên phiếu
        </div>
      )}
      <TripMap pickup={pickup} destination={destination} className="absolute inset-0 h-full" />
    </div>
  );
}
