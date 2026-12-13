import { useEffect, useState } from 'react'

import { api } from '@/api'
import type { AddressCandidate, FareQuote, VehicleOption } from './types'

/**
 * A real price per vehicle class, for the selection step.
 *
 * The prototype hard-coded three prices in `data.ts`. They do not need to be
 * hard-coded: `POST /fares/quote` takes a vehicle id and both endpoints, so
 * once the addresses are confirmed every row on the selector can carry a
 * quoted amount rather than a plausible one.
 *
 * One request per vehicle class, issued once per trip. The gateway also quotes
 * the chosen vehicle itself and publishes that on `CallSnapshot.fare`; that
 * published quote — not this one — is what the customer confirms. This exists
 * so the choice is informed, and the two agree because they call the same
 * endpoint with the same inputs.
 */
export interface VehicleQuotes {
  quotes: Record<string, FareQuote>
  loading: boolean
  /** True when at least one class could not be priced. */
  partial: boolean
}

export function useVehicleQuotes(
  vehicles: VehicleOption[],
  pickup: AddressCandidate | null,
  destination: AddressCandidate | null,
): VehicleQuotes {
  const [quotes, setQuotes] = useState<Record<string, FareQuote>>({})
  const [loading, setLoading] = useState(false)
  const [partial, setPartial] = useState(false)

  // Keyed by the trip, not by the candidate objects: the gateway republishes
  // the whole snapshot on every transition, so the objects are new even when
  // the trip is not, and depending on them would re-quote on every publish.
  const tripKey =
    pickup && destination
      ? `${pickup.lat},${pickup.lng}->${destination.lat},${destination.lng}`
      : null
  const vehicleKey = vehicles.map((vehicle) => vehicle.id).join(',')

  useEffect(() => {
    if (!pickup || !destination || vehicles.length === 0) {
      setQuotes({})
      setPartial(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setPartial(false)

    void Promise.all(
      vehicles.map((vehicle) =>
        api()
          .quoteFare(pickup, destination, vehicle.id)
          .then((quote) => [vehicle.id, quote] as const)
          .catch(() => null),
      ),
    ).then((results) => {
      if (cancelled) return
      const next: Record<string, FareQuote> = {}
      let missing = false
      for (const result of results) {
        if (result) next[result[0]] = result[1]
        else missing = true
      }
      setQuotes(next)
      setPartial(missing)
      setLoading(false)
    })

    return () => {
      cancelled = true
    }
    // `tripKey` and `vehicleKey` stand in for the objects above.
  }, [tripKey, vehicleKey])

  return { quotes, loading, partial }
}
