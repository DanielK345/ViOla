import { useCallback, useEffect, useState } from 'react'

import { api } from '@/api'
import type { HandoffPayload, TranscriptEntry } from '@/lib/types'

/** Authenticated REST chat for the operator's currently assigned handoff. */
export interface OperatorChat {
  entries: TranscriptEntry[]
  payload: HandoffPayload | null
  live: boolean
  available: boolean
  closed: boolean
  send: (text: string) => void
}

const EMPTY: OperatorChat = {
  entries: [], payload: null, live: false, available: false, closed: false, send: () => {},
}

function mergeEntries(snapshot: TranscriptEntry[], messages: TranscriptEntry[]): TranscriptEntry[] {
  const unique = new Map<string, TranscriptEntry>()
  for (const entry of [...snapshot, ...messages]) unique.set(entry.id, entry)
  return [...unique.values()].sort((a, b) => a.at - b.at)
}

export function useOperatorChat(queueEntryId: string | null): OperatorChat {
  const [entries, setEntries] = useState<TranscriptEntry[]>([])
  const [payload, setPayload] = useState<HandoffPayload | null>(null)
  const [live, setLive] = useState(false)
  const [available, setAvailable] = useState(false)
  const [closed, setClosed] = useState(false)

  useEffect(() => {
    setEntries([])
    setPayload(null)
    setLive(false)
    setAvailable(false)
    setClosed(false)
    if (!queueEntryId) return

    let stopped = false
    let transcript: TranscriptEntry[] = []
    const poll = async () => {
      try {
        const [entry, messages] = await Promise.all([
          api().getQueueEntry(queueEntryId),
          api().listHandoffMessages(queueEntryId),
        ])
        if (stopped) return
        transcript = entry.payload.transcript
        setPayload(entry.payload)
        setEntries(mergeEntries(transcript, messages))
        const isClosed = entry.status === 'RESOLVED' || entry.status === 'ABANDONED'
        setClosed(isClosed)
        setAvailable(entry.status === 'ACCEPTED' && !isClosed)
        setLive(true)
      } catch {
        if (!stopped) setLive(false)
      }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), 1500)
    return () => { stopped = true; window.clearInterval(timer) }
  }, [queueEntryId])

  const send = useCallback((text: string) => {
    const clean = text.trim()
    if (!queueEntryId || !clean || closed || !available) return
    void api().sendHandoffMessage(queueEntryId, clean).then((message) => {
      setEntries((current) => mergeEntries(current, [message]))
    }).catch(() => setLive(false))
  }, [available, closed, queueEntryId])

  if (!queueEntryId) return EMPTY
  return { entries, payload, live, available, closed, send }
}
