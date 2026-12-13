import { useCallback, useEffect, useState } from 'react'

import type { HandoffPayload, TranscriptEntry } from '@/lib/types'
import { api } from '@/api'

/**
 * One operator's live-chat view of the single call they currently have open.
 *
 * P-160 exposes the transcript captured at handoff, but no operator chat
 * endpoint. Load that persisted snapshot when a row is selected; do not open
 * the legacy OlaSM `/ws/operator/chat` endpoint.
 */
export interface OperatorChat {
  entries: TranscriptEntry[]
  /** The handoff payload for this call — customer info + booking context for
   * the panel that opened this chat. Null until the first snapshot arrives. */
  payload: HandoffPayload | null
  /** True while a supported operator chat transport is connected. */
  live: boolean
  /** P-160 currently exposes handoff context but not an operator chat API. */
  available: boolean
  /** True once the operator has resolved, or the customer abandoned. */
  closed: boolean
  send: (text: string) => void
}

const EMPTY: OperatorChat = {
  entries: [],
  payload: null,
  live: false,
  available: false,
  closed: false,
  send: () => {},
}

export function useOperatorChat(queueEntryId: string | null): OperatorChat {
  const [entries, setEntries] = useState<TranscriptEntry[]>([])
  const [payload, setPayload] = useState<HandoffPayload | null>(null)
  const [live, setLive] = useState(false)
  const [closed, setClosed] = useState(false)

  useEffect(() => {
    // Reset for the new (or cleared) entry before anything else — a stale
    // `entries` list from the previous call must never be visible even for one
    // render, or an operator reads someone else's chat as this customer's.
    setEntries([])
    setPayload(null)
    setLive(false)
    setClosed(false)

    if (!queueEntryId) return

    let stopped = false
    void api().getQueueEntry(queueEntryId).then((entry) => {
      if (stopped) return
      setEntries(entry.payload.transcript)
      setPayload(entry.payload)
      setClosed(entry.status === 'RESOLVED' || entry.status === 'ABANDONED')
    }).catch(() => {
      if (!stopped) setClosed(true)
    })

    return () => {
      stopped = true
    }
  }, [queueEntryId])

  const send = useCallback((_text: string) => {}, [])

  if (!queueEntryId) return EMPTY
  return { entries, payload, live, available: false, closed, send }
}
