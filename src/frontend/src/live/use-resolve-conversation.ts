import { useCallback, useRef, useState } from 'react'

/**
 * Loading and double-submit guard for one "resolve conversation" action.
 *
 * Deliberately does not own error *display* — this console already has one
 * shared convention for that (`operator-console.tsx`'s `guard`/`failure`
 * Alert, used by accept/abandon/booking too), and duplicating it here would
 * give resolve errors a different look from every other action's. What this
 * owns instead: which id is in flight (so the button can show "Đang xử lý…"
 * and disable itself), and refusing a second call while the first is still
 * running. `action` is expected to already be wrapped in whatever error
 * handling the caller wants; a rejection here is only ever the caller's
 * request rejecting, re-thrown so `guard` still runs.
 */
export interface ResolveConversationController {
  /** The queue-entry id currently being resolved, or null. */
  resolvingId: string | null
  resolveConversation: (id: string, action: () => Promise<unknown>) => Promise<void>
}

export function useResolveConversation(): ResolveConversationController {
  const [resolvingId, setResolvingId] = useState<string | null>(null)
  // State alone cannot guard re-entrancy within the same synchronous click
  // handler invocation (React batches the update), so the actual gate is a
  // ref — `resolvingId` is read-model only, for rendering.
  const inFlight = useRef(false)

  const resolveConversation = useCallback(async (id: string, action: () => Promise<unknown>) => {
    if (inFlight.current) return
    inFlight.current = true
    setResolvingId(id)
    try {
      await action()
    } finally {
      inFlight.current = false
      setResolvingId(null)
    }
  }, [])

  return { resolvingId, resolveConversation }
}
