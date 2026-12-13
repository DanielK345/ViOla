import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { ApiError, api } from '@/api'
import { isOfflineMode } from '@/lib/config'
import { useAuth } from '@/auth/auth-context'
import { useOperatorConsole } from '@/hitl/use-operator-console'
import { useOperatorChat } from '@/hitl/use-operator-chat'
import type { FareQuote, QueueEntry, ShiftSummary, SlotKind, VehicleOption } from '@/lib/types'
import { Alert } from '@/ui/primitives'
import { useLiveKitOperatorCall } from '@/voice-call/use-livekit-operator-call'

import { DispatcherLayout } from '../components/DispatcherLayout'
import { historyCallsFrom, liveCallsFrom, operatorTagOf } from './queue-view-model'
import { shiftNameAt } from './shift'
import {
  seedSlotDraft,
  slotFromDraft,
  ticketBlockers,
  withCandidates,
  withQuery,
  withReadBack,
  withSelection,
  searching as markSearching,
  type SlotDraft,
} from './ticket-draft'

/**
 * The operator console over the real queue.
 *
 * `useOperatorConsole` holds the authenticated SSE stream: the gateway sends a
 * full snapshot on connect and one event per change after it. Offline mode
 * falls back to the in-browser fake's `subscribe`.
 *
 * This component also owns the **ticket draft** — the two addresses and the
 * vehicle class the operator is working on for the open call. That draft is
 * per queue entry and lives here rather than in the panel, because switching
 * rows must not silently carry one caller's address onto another's ticket.
 */
interface TicketDraft {
  pickup: SlotDraft
  destination: SlotDraft
  vehicleId: string
}

export function OperatorConsole() {
  const { user } = useAuth()
  const { entries, live } = useOperatorConsole()
  const [vehicles, setVehicles] = useState<VehicleOption[]>([])
  const [failure, setFailure] = useState<string | null>(null)
  const [ticketState, setTicketState] = useState<'idle' | 'pending' | 'done'>('idle')
  const [activeId, setActiveId] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, TicketDraft>>({})
  const [quote, setQuote] = useState<FareQuote | null>(null)
  const [quotedKey, setQuotedKey] = useState<string | null>(null)
  const [quoting, setQuoting] = useState(false)

  // Wait times are «đã chờ bao lâu», so they move on their own. One tick a
  // second re-derives them; the queue itself only changes when the server says.
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    void api()
      .listVehicles()
      .then(setVehicles)
      .catch(() => setVehicles([]))
  }, [])

  // The one number on this screen with no push channel behind it. A queue
  // change arrives over SSE; another operator opening or closing their
  // console does not, and nothing about this call would tell us. So it is
  // polled — slowly, because a shift changes on the scale of people walking to
  // a desk, and the header is where the cost of being a minute stale is
  // lowest. `null` renders «—» rather than a zero nobody measured.
  const [shift, setShift] = useState<ShiftSummary | null>(null)
  useEffect(() => {
    let cancelled = false
    const read = () =>
      void api()
        .getShiftSummary()
        .then((summary) => !cancelled && setShift(summary))
        .catch(() => !cancelled && setShift(null))
    read()
    const timer = window.setInterval(read, 15_000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [])

  // Three identifiers, three jobs, and mixing them up is what put
  // «#Tong dai A» on the board:
  //   `employeeId`  — the login. Fallback only, for entries accepted before
  //                   the gateway recorded an operator id.
  //   `operatorId`  — `AuthUser.id`, the value the gateway itself writes onto
  //                   an entry it accepts. This is what decides «mine».
  //   `operatorName`— the display name, sent on accept for the audit trail.
  //                   Never used to derive a seat.
  const employeeId = user?.employeeId ?? user?.displayName ?? ''
  const operatorId = user?.id ?? ''
  const operatorName = user?.displayName ?? 'Tổng đài viên'
  const operatorCode = operatorTagOf(operatorId) ?? operatorTagOf(employeeId) ?? '—'

  const calls = useMemo(
    () => liveCallsFrom(entries, now, employeeId, operatorId),
    [employeeId, operatorId, entries, now],
  )
  const history = useMemo(
    () => historyCallsFrom(entries, now, employeeId, operatorId),
    [employeeId, operatorId, entries, now],
  )

  const entryOf = useCallback(
    (id: string): QueueEntry | undefined => entries.find((entry) => entry.id === id),
    [entries],
  )

  // Seed a ticket from the handoff payload the first time its row is opened:
  // whatever the agent already resolved and the customer already confirmed is
  // work the operator should not have to redo.
  const draftFor = useCallback(
    (id: string | null): TicketDraft => {
      const blank: TicketDraft = {
        pickup: seedSlotDraft({ raw: null, candidates: [], selected: null, confirmed: false }),
        destination: seedSlotDraft({ raw: null, candidates: [], selected: null, confirmed: false }),
        vehicleId: '',
      }
      if (!id) return blank
      const existing = drafts[id]
      if (existing) return existing
      const entry = entryOf(id)
      if (!entry) return blank
      return {
        pickup: seedSlotDraft(entry.payload.pickup),
        destination: seedSlotDraft(entry.payload.destination),
        vehicleId: vehicles[0]?.id ?? '',
      }
    },
    [drafts, entryOf, vehicles],
  )

  const activeDraft = draftFor(activeId)

  // Live chat only makes sense once *this* operator holds the entry — not
  // merely "someone accepted it". `handleSelectCall` in DispatcherLayout opens
  // a row optimistically and races `onAcceptCall` against the server; on a
  // lost race the row comes back ACCEPTED by a different operator, and
  // `status === 'ACCEPTED'` alone would still load chat for another
  // operator's call. The backend checks operator assignment on queue
  // mutations; this check prevents showing another operator's transcript.
  const activeEntry = activeId ? entryOf(activeId) : undefined
  const callMine =
    activeEntry?.status === 'ACCEPTED' && activeEntry.acceptedByOperatorId === user?.id
  // The API issues a room-scoped LiveKit token only to the operator assigned
  // to this accepted handoff. Joining the shared room lets the voice worker
  // yield audio to the operator.
  const voiceCall = useLiveKitOperatorCall(callMine ? activeId : null, user?.token ?? null)
  // The chat API checks assignment on the server; this also avoids opening a
  // transcript while the queue selection is still optimistic.
  const chat = useOperatorChat(callMine ? activeId : null)

  const patchDraft = useCallback(
    (id: string, patch: (draft: TicketDraft) => TicketDraft) => {
      setDrafts((current) => ({ ...current, [id]: patch(current[id] ?? draftFor(id)) }))
    },
    [draftFor],
  )

  // A vehicle list that arrives after the ticket was opened still needs a
  // default, otherwise «Chốt đơn» stays blocked on a class nobody chose.
  useEffect(() => {
    if (!activeId || vehicles.length === 0 || activeDraft.vehicleId) return
    patchDraft(activeId, (draft) => ({ ...draft, vehicleId: vehicles[0].id }))
  }, [activeDraft.vehicleId, activeId, patchDraft, vehicles])

  const guard = useCallback((work: Promise<unknown>) => {
    setFailure(null)
    return work.catch((cause: unknown) => {
      setFailure(cause instanceof ApiError ? cause.message : 'Máy chủ từ chối thao tác vừa rồi.')
      throw cause
    })
  }, [])

  /** Ask the geocoder. The operator picks; this never selects on their behalf. */
  const searchSlot = useCallback(
    (kind: SlotKind) => {
      if (!activeId) return
      const draft = draftFor(activeId)[kind]
      const query = draft.query.trim()
      if (!query) return
      patchDraft(activeId, (current) => ({ ...current, [kind]: markSearching(current[kind]) }))
      void api()
        .searchAddress(query)
        .then((candidates) =>
          patchDraft(activeId, (current) => ({
            ...current,
            [kind]: withCandidates(current[kind], candidates),
          })),
        )
        .catch(() =>
          patchDraft(activeId, (current) => ({
            ...current,
            [kind]: withCandidates(current[kind], []),
          })),
        )
    },
    [activeId, draftFor, patchDraft],
  )

  // Quote the two picked addresses. Keyed by the trip, not the objects: the
  // SSE republishes entries and would otherwise re-quote on every event.
  const pickupPoint = activeDraft.pickup.selected
  const destinationPoint = activeDraft.destination.selected
  const quoteKey =
    pickupPoint && destinationPoint && activeDraft.vehicleId
      ? `${activeId}:${pickupPoint.id}->${destinationPoint.id}:${activeDraft.vehicleId}`
      : null
  const activeQuote = quoteKey && quotedKey === quoteKey ? quote : null
  const lastQuoteKey = useRef<string | null>(null)
  useEffect(() => {
    if (!quoteKey || !pickupPoint || !destinationPoint) {
      setQuote(null)
      setQuotedKey(null)
      setQuoting(false)
      lastQuoteKey.current = null
      return
    }
    if (lastQuoteKey.current === quoteKey) return
    lastQuoteKey.current = quoteKey
    setQuote(null)
    setQuotedKey(null)
    setQuoting(true)
    if (!activeId) return
    void api()
      .quoteHandoffFare(activeId, pickupPoint, destinationPoint, activeDraft.vehicleId)
      .then((result) => {
        if (lastQuoteKey.current === quoteKey) {
          setQuote(result.fare)
          setQuotedKey(quoteKey)
        }
      })
      .catch(() => {
        if (lastQuoteKey.current === quoteKey) {
          setQuote(null)
          setQuotedKey(null)
        }
      })
      .finally(() => {
        if (lastQuoteKey.current === quoteKey) setQuoting(false)
      })
  }, [activeDraft.vehicleId, activeId, destinationPoint, pickupPoint, quoteKey])

  const bookingBlockersFor = useCallback(
    (id: string): string[] => {
      const entry = entryOf(id)
      if (!entry) return ['Không tìm thấy cuộc gọi trong hàng đợi.']
      const draft = draftFor(id)
      const blockers = ticketBlockers({
        pickup: draft.pickup,
        destination: draft.destination,
        vehicleId: draft.vehicleId,
        vehiclesLoaded: vehicles.length > 0,
      })
      if (!isOfflineMode && id === activeId && (quoting || !activeQuote)) {
        blockers.push(quoting ? 'Đang lấy báo giá cho khách.' : 'Chưa lấy được báo giá mới cho địa chỉ và hạng xe đã chọn.')
      }
      return blockers
    },
    [activeId, activeQuote, draftFor, entryOf, quoting, vehicles.length],
  )

  const submitTicket = useCallback(
    (id: string, vehicleId: string) => {
      const entry = entryOf(id)
      if (!entry) return
      const draft = draftFor(id)
      const pickup = slotFromDraft(entry.payload.pickup, draft.pickup)
      const destination = slotFromDraft(entry.payload.destination, draft.destination)
      if (!pickup.selected || !destination.selected) return

      setTicketState('pending')
      const create = async () => {
        const keySource = `${entry.id}|${pickup.selected!.id}|${destination.selected!.id}|${vehicleId}`
        const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(keySource))
        const idempotencyKey = `operator-${Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')}`
        await api()
          .createHandoffBooking(
            entry.id,
            {
              callId: entry.payload.callId,
              customerPhoneMasked: entry.payload.customerPhoneMasked,
              // Whole slots, not bare candidates: `confirmed` is the operator's
              // attestation that the address was read back, and the server
              // re-checks it rather than taking this client's word.
              pickup,
              destination,
              vehicleId,
              bookedBy: 'operator',
            },
            idempotencyKey,
          )
          .then(async () => {
            await api()
              .appendCallLog({
                callId: entry.payload.callId,
                customerPhoneMasked: entry.payload.customerPhoneMasked,
                outcome: 'HITL_COMPLETED',
                handoffReason: entry.payload.reason,
                durationSeconds: Math.round((Date.now() - entry.payload.createdAt) / 1000),
                startedAt: entry.payload.createdAt,
                transcript: entry.payload.transcript,
                redacted: true,
                recordingAvailable: false,
              })
              .catch(() => {
                // The ride exists and the queue is closed; a missing log line
                // is not worth showing the operator an error over.
              })
          })
      }
      void guard(create())
        .then(() => setTicketState('done'))
        .catch(() => setTicketState('idle'))
    },
    [draftFor, entryOf, guard],
  )

  return (
    <main className="relative z-10 flex w-full max-w-[1520px] flex-1 min-h-0 flex-col items-center gap-3 overflow-x-auto px-4 pt-4 pb-[74px]">
      {failure && (
        <Alert tone="danger" title="Không thực hiện được">
          {failure}
        </Alert>
      )}

      <DispatcherLayout
        calls={calls}
        historyCalls={history}
        // Both the header and the row chips speak in seat tags; the employee id
        // only ever travels to the server.
        operatorName={operatorCode}
        operatorCode={operatorCode}
        live={live}
        shiftLabel={shiftNameAt(now)}
        shift={shift}
        onSetBreak={(onBreak) =>
          void api()
            .setShiftBreak(onBreak)
            .then(setShift)
            .catch(() => setFailure('Không đổi được trạng thái ca trực.'))
        }
        onAcceptCall={(id) => void guard(api().acceptQueueEntry(id, operatorName)).catch(() => {})}
        onOpenCall={(id) => {
          setActiveId(id)
          setTicketState('idle')
        }}
        onReleaseCall={(id) => void guard(api().releaseQueueEntry(id)).catch(() => {})}
        onAbandonCall={(id, reason, note) =>
          void guard(
            api().resolveQueueEntry(
              id,
              // Ba lý do, hai kết cục. «Kết thúc, không đặt xe» là việc đã làm
              // xong — hỏi giá, gọi nhầm, khách đổi ý — nên đóng bằng
              // `RESOLVED`, đúng như hộp thoại nói và đúng như nút «Xử lý
              // xong» (đã gỡ) từng làm. Hai lý do kia là cuộc gọi đứt giữa
              // chừng: `ABANDONED`.
              reason === 'NO_RIDE_NEEDED' ? 'RESOLVED' : 'ABANDONED',
              { reason, note },
            ),
          ).catch(() => {})
        }
        // Promise-returning, unlike the actions above. The «Xử lý xong»
        // button that awaited it is gone; the prop stays because closing a
        // ticket by booking still ends with a `RESOLVED`.
        onResolveCall={(id) => guard(api().resolveQueueEntry(id, 'RESOLVED'))}
        vehicles={vehicles}
        ticketPickup={activeDraft.pickup}
        ticketDestination={activeDraft.destination}
        onTicketQuery={(kind, query) =>
          activeId &&
          patchDraft(activeId, (draft) => ({ ...draft, [kind]: withQuery(draft[kind], query) }))
        }
        onTicketSearch={(kind) => searchSlot(kind)}
        onTicketSelect={(kind, candidateId) =>
          activeId &&
          patchDraft(activeId, (draft) => {
            const candidate = draft[kind].candidates.find((item) => item.id === candidateId)
            return candidate ? { ...draft, [kind]: withSelection(draft[kind], candidate) } : draft
          })
        }
        onTicketReadBack={(kind, checked) =>
          activeId &&
          patchDraft(activeId, (draft) => ({
            ...draft,
            [kind]: withReadBack(draft[kind], checked),
          }))
        }
        ticketVehicleId={activeDraft.vehicleId}
        onTicketVehicle={(vehicleId) =>
          activeId && patchDraft(activeId, (draft) => ({ ...draft, vehicleId }))
        }
        ticketQuote={activeQuote}
        ticketQuoting={quoting}
        bookingBlockersFor={bookingBlockersFor}
        onSubmitTicket={submitTicket}
        ticketState={ticketState}
        liveEntries={chat.entries}
        onSendChat={chat.send}
        chatAvailable={chat.available}
        chatClosed={chat.closed}
        voiceCall={voiceCall}
        voiceCallAvailable={callMine}
      />
    </main>
  )
}
