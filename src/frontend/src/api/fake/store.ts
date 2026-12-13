import type { Booking, CallLogRecord, QueueEntry } from '@/lib/types'

/**
 * Offline backend state.
 *
 * Persisted to `localStorage` so the customer tab and the operator tab in the
 * same browser see the same handoff queue — that is what makes the HITL flow
 * demonstrable without the FastAPI gateway. Only already-masked data is stored;
 * see `maskPhone` at every write site.
 */

const STORAGE_KEY = 'alosm.fake-backend.v1'
const CHANNEL = 'alosm.fake-backend'

export interface FakeState {
  queue: QueueEntry[]
  bookings: Booking[]
  logs: CallLogRecord[]
}

const EMPTY: FakeState = { queue: [], bookings: [], logs: [] }

const listeners = new Set<() => void>()
let state: FakeState = load()
let channel: BroadcastChannel | null = null

function hasWindow(): boolean {
  return typeof window !== 'undefined'
}

function load(): FakeState {
  if (!hasWindow()) return structuredClone(EMPTY)
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return structuredClone(EMPTY)
    const parsed = JSON.parse(raw) as Partial<FakeState>
    return {
      queue: parsed.queue ?? [],
      bookings: parsed.bookings ?? [],
      logs: parsed.logs ?? [],
    }
  } catch {
    // A corrupt cache must not brick the app; start clean.
    return structuredClone(EMPTY)
  }
}

function persist(): void {
  if (!hasWindow()) return
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch {
    // Quota or private-mode failure: keep the in-memory state authoritative.
  }
}

function notifyLocal(): void {
  for (const listener of listeners) listener()
}

function ensureChannel(): BroadcastChannel | null {
  if (!hasWindow() || typeof BroadcastChannel === 'undefined') return null
  if (!channel) {
    channel = new BroadcastChannel(CHANNEL)
    channel.onmessage = () => {
      state = load()
      notifyLocal()
    }
  }
  return channel
}

export function getState(): FakeState {
  return state
}

export function mutate(recipe: (draft: FakeState) => void): void {
  const next: FakeState = structuredClone(state)
  recipe(next)
  state = next
  persist()
  notifyLocal()
  ensureChannel()?.postMessage('changed')
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  ensureChannel()
  return () => {
    listeners.delete(listener)
  }
}

/** Test/support hook: wipes the offline backend. */
export function resetStore(): void {
  mutate((draft) => {
    draft.queue = []
    draft.bookings = []
    draft.logs = []
  })
}
