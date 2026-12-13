import { useCallback, useEffect, useRef, useState } from 'react'

import { milestoneOf } from './milestone'
import type { CallSnapshot } from './types'

/**
 * «Chạy demo» — auto-pilot for the person presenting.
 *
 * The prototype's demo runner is a fixed timeline that moves a `stage` counter
 * and speaks pre-written lines: nothing is asked of a server, so nothing can
 * disagree with it. That cannot be copied here, because in v1 the server owns
 * the conversation and would simply ignore a client that decided the call had
 * moved on.
 *
 * So this drives the real thing. It watches the published snapshot and, when
 * the call is waiting on the customer, types what a customer would say. Every
 * step is an ordinary `text.input` — nothing this does is unavailable to a
 * person with a keyboard, and the gateway applies its usual rules to all of it.
 * If the agent asks something unscripted, the runner has no reply for that
 * state and simply waits, which is the correct behaviour for auto-pilot.
 *
 * ## It stops before booking, on purpose
 *
 * The last step is `READY_TO_BOOK`, and the runner halts there rather than
 * sending `booking.confirm`. Confirming would create a real ride on a real
 * backend from a button labelled "demo" — and the moment a presenter wants on
 * screen is the one where a human presses the green button anyway.
 */

export interface DemoAddresses {
  pickup: string
  destination: string
}

/**
 * Two Hanoi landmarks that the offline fixtures and a live geocoder both
 * resolve. Unambiguous on purpose: the runner is meant to show the happy path,
 * and a demo that lands on a disambiguation prompt is showing a different one.
 */
export const DEMO_ADDRESSES: DemoAddresses = {
  pickup: 'Hồ Hoàn Kiếm, Đinh Tiên Hoàng',
  destination: 'Times City, 458 Minh Khai',
}

/** Milliseconds between steps. Long enough to read what just happened. */
const STEP_MS = 2600

export type DemoStatus = 'idle' | 'running' | 'finished'

/**
 * What a customer would say next, given where the call is.
 *
 * Returns `null` when the runner has nothing scripted for this state — either
 * because the call is busy, or because the agent went somewhere the script
 * does not cover.
 */
export function demoUtteranceFor(
  snapshot: CallSnapshot,
  addresses: DemoAddresses = DEMO_ADDRESSES,
): string | null {
  switch (snapshot.status) {
    case 'GREETING':
    case 'COLLECTING_INTENT':
      return 'Tôi muốn đặt xe'
    case 'COLLECTING_PICKUP':
      return addresses.pickup
    case 'COLLECTING_DESTINATION':
      return addresses.destination
    case 'CONFIRMING_PICKUP':
    case 'CONFIRMING_DESTINATION':
      // Only ever "yes" to a readback the script itself supplied. The runner
      // never confirms an address it did not dictate.
      return 'Đúng rồi'
    case 'COLLECTING_SCHEDULE':
      return 'Đi luôn bây giờ'
    default:
      return null
  }
}

export interface DemoRunner {
  status: DemoStatus
  start: () => void
  stop: () => void
}

export function useDemoRunner({
  snapshot,
  vehicleIds,
  busy,
  speaking,
  submitUtterance,
  chooseVehicle,
}: {
  snapshot: CallSnapshot
  vehicleIds: string[]
  busy: boolean
  speaking: boolean
  submitUtterance: (text: string) => void
  chooseVehicle: (vehicleId: string) => void
}): DemoRunner {
  const [status, setStatus] = useState<DemoStatus>('idle')

  // Everything the tick reads goes through a ref, so the interval is installed
  // once per run instead of being torn down and rebuilt on every snapshot.
  const latest = useRef({ snapshot, vehicleIds, busy, speaking, submitUtterance, chooseVehicle })
  latest.current = { snapshot, vehicleIds, busy, speaking, submitUtterance, chooseVehicle }

  // The last thing sent, so a state that has not moved yet is not answered
  // twice — the gateway would treat the repeat as a fresh utterance.
  const lastSent = useRef<string | null>(null)

  const stop = useCallback(() => setStatus('idle'), [])
  const start = useCallback(() => {
    lastSent.current = null
    setStatus('running')
  }, [])

  useEffect(() => {
    if (status !== 'running') return

    const timer = window.setInterval(() => {
      const current = latest.current
      const state = current.snapshot

      // Wait out anything in flight rather than talking over it.
      if (current.busy || current.speaking) return
      if (state.status === 'CONNECTING' || state.status === 'EXECUTING_TOOL') return

      // A human took over, or the call ended: the script has no business here.
      if (
        state.status === 'HANDOFF_PENDING' ||
        state.status === 'HUMAN_ACTIVE' ||
        state.status === 'FAILED' ||
        state.status === 'COMPLETED'
      ) {
        setStatus('finished')
        return
      }

      // The vehicle step is a command, not an utterance.
      if (milestoneOf(state) === 1 && !state.vehicleId) {
        const [first] = current.vehicleIds
        if (!first) return
        const key = `vehicle:${first}`
        if (lastSent.current === key) return
        lastSent.current = key
        current.chooseVehicle(first)
        return
      }

      // Everything is collected and confirmed. Hand the green button back.
      if (state.status === 'READY_TO_BOOK') {
        setStatus('finished')
        return
      }

      const text = demoUtteranceFor(state)
      if (!text) return
      const key = `${state.status}:${state.version}:${text}`
      if (lastSent.current === key) return
      lastSent.current = key
      current.submitUtterance(text)
    }, STEP_MS)

    return () => window.clearInterval(timer)
  }, [status])

  return { status, start, stop }
}
