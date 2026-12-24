import { TripMap } from '../components/trip-map'
import type { AddressCandidate } from '@/lib/types'

/**
 * The prototype's map frame with v1's real map inside it.
 *
 * `InteractiveMap` drew a fixed CARTO tile of one square of Hanoi, two
 * hard-coded street labels and an SVG line between two percentages. It is a
 * picture of a route, not a route. `TripMap` renders the actual pickup and
 * destination on MapLibre and asks the gateway for the driving line
 * (`GET /routes`, Goong `/v2/direction` behind it).
 *
 * The frame — rounded panel, empty state — is kept because that is the design.
 * The prototype's floating «7,2 km · ~19 phút» chip is not: `TripMap` already
 * prints the real distance and duration in its own caption, and two chips in
 * one corner sat on top of each other.
 */
export function LiveTripMap({
  pickup,
  destination,
  fill = false,
}: {
  pickup: AddressCandidate | null
  destination: AddressCandidate | null
  /**
   * Fill the parent instead of flexing. The phone frame gives the map a fixed
   * 224px strip that is not a flex column — `flex-1` there resolves to nothing
   * and MapLibre initialises into a zero-height box, which renders as an empty
   * grey panel.
   */
  fill?: boolean
}) {
  if (!pickup) {
    return (
      <div
        className={`relative overflow-hidden rounded-[20px] border border-[#b9dcdc] bg-[#f2fbfb] shadow-inner ${
          fill ? 'h-full w-full' : 'flex-1 min-h-[180px]'
        }`}
      >
        <div className="absolute inset-0 grid place-items-center bg-white/75 p-4 text-center">
          <p className="text-[0.92rem] font-medium text-[#456669]">
            Bản đồ sẽ hiển thị khi ViOla xác nhận được điểm đón.
          </p>
        </div>
      </div>
    )
  }

  return (
    <div
      className={`relative overflow-hidden rounded-[20px] border border-[#b9dcdc] bg-[#eef7f7] shadow-[inset_0_2px_8px_rgba(8,56,58,0.06)] ${
        fill ? 'h-full w-full' : 'flex-1 min-h-[160px]'
      }`}
    >
      <TripMap pickup={pickup} destination={destination} className="absolute inset-0 h-full" />
    </div>
  )
}
