import { useEffect, useRef, useState } from 'react'

import { api } from '@/api'
import { queueEntryFromApi } from '@/api/http-client'
import { useAuth } from '@/auth/auth-context'
import { config, isOfflineMode } from '@/lib/config'
import type { QueueEntry } from '@/lib/types'
import { openOperatorStream, type OperatorStream } from './operator-stream'

/** The operator's live view of the P-160 handoff queue. */
export interface OperatorConsole {
  entries: QueueEntry[]
  /** True while the authenticated P-160 event stream is open. */
  live: boolean
}

export function useOperatorConsole(): OperatorConsole {
  const { user } = useAuth()
  const token = user?.token
  const [entries, setEntries] = useState<QueueEntry[]>([])
  const [live, setLive] = useState(false)
  const generationRef = useRef(0)
  const streamRef = useRef<OperatorStream | null>(null)

  useEffect(() => {
    const generation = ++generationRef.current
    if (isOfflineMode) {
      const refresh = () => {
        void api().listQueue().then(setEntries).catch(() => setEntries([]))
      }
      refresh()
      const unsubscribe = api().subscribe(refresh)
      return () => {
        generationRef.current += 1
        unsubscribe()
      }
    }

    if (!token) {
      setEntries([])
      setLive(false)
      return () => { generationRef.current += 1 }
    }

    let stopped = false
    let retryTimer: number | null = null
    let fallbackTimer: number | null = null
    let attempts = 0
    const refreshSnapshot = () => {
      void api().listQueue().then((next) => {
        if (generationRef.current === generation) setEntries(next)
      }).catch(() => {})
    }
    const connect = () => {
      if (stopped) return
      const stream = openOperatorStream(token, {
        onOpen() {
          attempts = 0
          if (fallbackTimer !== null) window.clearInterval(fallbackTimer)
          fallbackTimer = null
          if (generationRef.current === generation) setLive(true)
        },
        onEvent(event) {
          if (generationRef.current !== generation) return
          if (event.type === 'snapshot') {
            setEntries(event.entries.map(queueEntryFromApi))
          } else if (event.type === 'queue.updated') {
            const entry = queueEntryFromApi(event.entry)
            setEntries((current) => {
              const index = current.findIndex((item) => item.id === entry.id)
              if (index === -1) return [entry, ...current]
              const next = [...current]
              next[index] = entry
              return next
            })
          }
        },
        onClose(code) {
          if (streamRef.current !== stream) return
          streamRef.current = null
          if (generationRef.current === generation) setLive(false)
          if (stopped || code === 1000 || code === 4401) return
          if (attempts >= config.reconnectMaxAttempts) {
            refreshSnapshot()
            if (fallbackTimer === null) fallbackTimer = window.setInterval(refreshSnapshot, 5_000)
            retryTimer = window.setTimeout(connect, 30_000)
            return
          }
          retryTimer = window.setTimeout(
            connect,
            Math.min(config.reconnectMaxMs, config.reconnectBaseMs * 2 ** attempts++),
          )
        },
      })
      streamRef.current = stream
    }
    connect()

    return () => {
      stopped = true
      if (retryTimer !== null) window.clearTimeout(retryTimer)
      if (fallbackTimer !== null) window.clearInterval(fallbackTimer)
      streamRef.current?.close()
      streamRef.current = null
      generationRef.current += 1
    }
  }, [token])

  return { entries, live }
}
