import { useCallback, useEffect, useMemo, useState } from 'react'

import { ApiError, api } from '@/api'
import { indexPresence } from '@/lib/operator-roster'
import { callFunnel, roster } from '@/lib/ops-stats'
import type { CallLogRecord, ManagedUser, OperatorPresence, SpanLatency } from '@/lib/types'
import { Alert } from '@/ui/primitives'

import { AdminLayout } from '../components/AdminLayout'

/**
 * The administration console over real endpoints.
 *
 * Five calls: `GET /calls` for the funnel, `GET /admin/users` for the roster,
 * `GET /health` for the technical pane, `GET /hitl/operators` for who is
 * actually signed in, and `GET /admin/latency` for the measured spans. The gateway rejects the users call for every role but
 * admin — the console renders whatever it is allowed to see and says so when
 * it is not.
 */
export function AdminConsole() {
  const [logs, setLogs] = useState<CallLogRecord[]>([])
  const [users, setUsers] = useState<ManagedUser[]>([])
  // Live sign-ins, not `ManagedUser.shiftStatus`. That column is edited by
  // hand on a profile: nothing writes it when an operator signs in and nothing
  // clears it when they go home, so the roster badge drifted until this screen
  // read «0 rảnh · 15 bận» for an office with nobody in it.
  const [presence, setPresence] = useState<OperatorPresence[]>([])
  const [health, setHealth] = useState<{ status: string; env: string } | null>(null)
  // What the gateway has actually measured. A span it has never observed is
  // absent from this map rather than zero — the technical screen renders the
  // difference, and inventing a zero there is what it exists to prevent.
  const [latency, setLatency] = useState<Record<string, SpanLatency>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  /**
   * @param background true for the poll below, which must not touch `loading`.
   *   Flipping the spinner every twenty seconds would blank a screen somebody
   *   is reading, and a poll that fails is not the same event as an initial
   *   load that fails — the numbers already on screen are still the last ones
   *   the server gave.
   */
  const load = useCallback((background = false) => {
    if (!background) {
      setLoading(true)
      setError(null)
    }
    void Promise.allSettled([
      api().listCallLogs({ outcome: 'ALL' }),
      api().listManagedUsers(),
      api().getHealth(),
      api().listOperatorPresence(),
      api().getLatencySpans(),
    ]).then(([logResult, userResult, healthResult, presenceResult, latencyResult]) => {
      if (logResult.status === 'fulfilled') setLogs(logResult.value)
      if (userResult.status === 'fulfilled') setUsers(userResult.value)
      if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
      // Nobody signed in is a valid answer, so a failed read falls back to the
      // empty list rather than to whatever was on screen a minute ago.
      setPresence(presenceResult.status === 'fulfilled' ? presenceResult.value : [])
      setLatency(latencyResult.status === 'fulfilled' ? latencyResult.value : {})

      const failure = [logResult, userResult].find((result) => result.status === 'rejected')
      if (failure && failure.status === 'rejected') {
        const cause = failure.reason as unknown
        setError(
          cause instanceof ApiError ? cause.message : 'Không tải được dữ liệu quản trị từ máy chủ.',
        )
      } else {
        setError(null)
      }
      setLoading(false)
    })
  }, [])

  // None of this has a push channel: who is signed in, and how many calls each
  // of them has closed, both change without anything telling this screen. The
  // refresh button stays — this is what makes the numbers right for somebody
  // who leaves the console open and never presses it.
  useEffect(() => {
    load()
    const timer = window.setInterval(() => load(true), 20_000)
    return () => window.clearInterval(timer)
  }, [load])

  const funnel = useMemo(() => callFunnel(logs), [logs])
  const people = useMemo(() => roster(users), [users])
  const operators = useMemo(() => users.filter((user) => user.role === 'operator'), [users])

  const presenceOf = useMemo(() => indexPresence(presence), [presence])

  // Newest first: the log endpoint does not promise an order.
  const sortedLogs = useMemo(
    () => [...logs].sort((left, right) => right.startedAt - left.startedAt),
    [logs],
  )

  return (
    <main className="relative z-10 flex w-full max-w-[1520px] flex-1 min-h-0 flex-col items-center gap-3 overflow-x-auto px-4 pt-4 pb-[74px]">
      {error && (
        <Alert tone="danger" title="Không tải được dữ liệu quản trị">
          {error}
        </Alert>
      )}

      <AdminLayout
        funnel={funnel}
        roster={people}
        operators={operators}
        presenceOf={presenceOf}
        latency={latency}
        logs={sortedLogs}
        health={health}
        loading={loading}
        error={error}
        onRefresh={load}
      />
    </main>
  )
}
