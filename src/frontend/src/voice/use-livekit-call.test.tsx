// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, renderHook } from '@testing-library/react'

type Handler = (...args: never[]) => void

/** Just enough of a LiveKit room: the hook talks to it only through these members. */
class FakeRoom {
  static last: FakeRoom
  static failConnect = false
  state = 'connected'
  handlers = new Map<string, Handler>()
  streamHandlers = new Map<string, (reader: unknown, info: { identity: string }) => void>()
  remoteParticipants = new Map<string, { identity: string; kind: number }>()
  performRpc = vi.fn<(args: { destinationIdentity: string; method: string; payload: string }) => Promise<string>>()
  sendText = vi.fn(async () => undefined)
  localParticipant = {
    identity: 'customer-1',
    setMicrophoneEnabled: vi.fn(async () => undefined),
    performRpc: (args: { destinationIdentity: string; method: string; payload: string }) => this.performRpc(args),
    sendText: (...args: unknown[]) => (this.sendText as (...a: unknown[]) => Promise<undefined>)(...args),
  }
  constructor() {
    FakeRoom.last = this
  }
  on(event: string, handler: Handler) {
    this.handlers.set(event, handler)
    return this
  }
  registerTextStreamHandler(topic: string, handler: (reader: unknown, info: { identity: string }) => void) {
    this.streamHandlers.set(topic, handler)
  }
  connect = vi.fn(async () => {
    if (FakeRoom.failConnect) throw new Error('no route')
  })
  startAudio = vi.fn(async () => undefined)
  disconnect = vi.fn()
}

vi.mock('livekit-client', async (original) => ({ ...(await original<typeof import('livekit-client')>()), Room: FakeRoom }))

const api = {
  listVehicles: vi.fn(async () => [{ id: 'CAR_4', label: 'Xe 4 chỗ', seats: 4, baseFare: 0, perKm: 0 }]),
  createConversationSession: vi.fn(async () => ({ sessionId: 'ses-1' })),
  createLiveKitToken: vi.fn(async () => ({ serverUrl: 'wss://lk.test', participantToken: 'tok' })),
  endConversationSession: vi.fn(async () => undefined),
}
vi.mock('@/api', () => ({
  api: () => api,
  ApiError: class extends Error {},
}))

const { useLiveKitCall } = await import('./use-livekit-call')
const { ParticipantKind } = await import('livekit-client')

const TOPIC_V1 = 'alosm.booking_state.v1'
const TOPIC_V2 = 'alosm.booking_state.v2'

const place = (id: string, name: string) => ({
  place_id: id, display_name: name, address: name, provider: 'goong', lat: 21.03, lng: 105.85,
})

function v2(overrides: Record<string, unknown> = {}) {
  return {
    version: 2,
    session_id: 'ses-1',
    revision: 3,
    status: 'AWAITING_CONFIRMATION',
    pickup: { candidates: [], selected: place('goong:a', 'Hồ Gươm'), confirmed: true },
    dropoff: { candidates: [place('goong:c1', 'Times City')], selected: place('goong:b', 'Times City'), confirmed: true },
    vehicle: { selected: 'CAR_4', options: [] },
    quote: { quote_id: 'q1', amount: 85000, currency: 'VND', distance_km: 6, eta_minutes: 4, fingerprint: 'fp-1', estimated: true },
    schedule: { kind: 'scheduled', pickup_at: '2026-12-14T08:00:00+07:00', raw: '8 giờ sáng mai' },
    ...overrides,
  }
}

function push(topic: string, state: unknown) {
  const handler = FakeRoom.last.handlers.get('dataReceived') as unknown as (p: Uint8Array, _a: unknown, _b: unknown, t: string) => void
  act(() => handler(new TextEncoder().encode(JSON.stringify(state)), undefined, undefined, topic))
}

function transcription(identity: string, text: string, attributes: Record<string, string>) {
  const handler = FakeRoom.last.streamHandlers.get('lk.transcription')!
  return act(async () => {
    handler({ readAll: async () => text, info: { attributes } }, { identity })
    await Promise.resolve()
    await Promise.resolve()
  })
}

async function started() {
  const view = renderHook(() => useLiveKitCall())
  await act(async () => { await view.result.current.start() })
  FakeRoom.last.remoteParticipants.set('agent-1', { identity: 'agent-1', kind: ParticipantKind.AGENT })
  return view
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  vi.stubGlobal('crypto', { randomUUID: () => '11111111-1111-4111-8111-111111111111' })
  for (const fn of Object.values(api)) fn.mockClear()
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('useLiveKitCall — connecting', () => {
  it('opens a WEB_VOICE session, asks for a token for this call and joins the room with the mic on', async () => {
    const { result } = await started()

    expect(api.createConversationSession).toHaveBeenCalledWith('WEB_VOICE')
    expect(api.createLiveKitToken).toHaveBeenCalledWith('11111111-1111-4111-8111-111111111111')
    expect(FakeRoom.last.connect).toHaveBeenCalledWith('wss://lk.test', 'tok')
    expect(FakeRoom.last.localParticipant.setMicrophoneEnabled).toHaveBeenCalledWith(true, expect.anything())
    expect(result.current.connected).toBe(true)
  })

  it('ends the session it opened when the room cannot be joined', async () => {
    const view = renderHook(() => useLiveKitCall())
    FakeRoom.failConnect = true
    await act(async () => { await view.result.current.start() })
    FakeRoom.failConnect = false

    expect(api.endConversationSession).toHaveBeenCalledWith('ses-1', 'LIVEKIT_CONNECT_FAILED')
    expect(view.result.current.connectionError).toBe('no route')
  })
})

describe('useLiveKitCall — booking state', () => {
  it('shows the v2 snapshot, including the real pickup time of a scheduled ride', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2())

    const { snapshot } = result.current
    expect(snapshot.pickup.selected?.displayAddress).toBe('Hồ Gươm')
    expect(snapshot.fare?.amount).toBe(85000)
    expect(snapshot.status).toBe('READY_TO_BOOK')
    expect(snapshot.schedule).toMatchObject({ kind: 'LATER', atEpochMs: Date.parse('2026-12-14T08:00:00+07:00') })
  })

  it('does not let a v1 snapshot overwrite v2, but still shows the failure only v1 carries', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2())
    push(TOPIC_V1, { pickup: { selected: null }, status: 'collecting', failure: { code: 'TTS_UNAVAILABLE' } })

    expect(result.current.snapshot.pickup.selected?.displayAddress).toBe('Hồ Gươm')
    expect(result.current.serviceError).toContain('TTS_UNAVAILABLE')
  })

  it('shows the failure carried by v2 and clears it when the next v2 snapshot has none', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2({ revision: 3, failure: { code: 'STT_UNAVAILABLE', message: 'x', retryable: true, fallback_action: 'repeat_or_text' } }))
    expect(result.current.serviceError).toContain('STT_UNAVAILABLE')

    push(TOPIC_V2, v2({ revision: 3, failure: null }))
    expect(result.current.serviceError).toBeNull()
  })

  it('moves the handoff forward from the snapshot and never back', async () => {
    const { result } = await started()
    const handoff = (status: string) => ({ handoff_id: 'h-1', status, reason_code: 'CUSTOMER_REQUESTED' })
    push(TOPIC_V2, v2({ revision: 4, handoff: handoff('pending') }))
    expect(result.current.chatAvailable).toBe(true)
    expect(result.current.chatConnected).toBe(false)

    push(TOPIC_V2, v2({ revision: 5, handoff: handoff('connected') }))
    expect(result.current.chatConnected).toBe(true)

    push(TOPIC_V2, v2({ revision: 6, handoff: handoff('pending') }))
    expect(result.current.chatConnected).toBe(true)
  })

  it('shows the suggested operator as a question to answer, and clears it with the next snapshot', async () => {
    const { result } = await started()
    expect(result.current.snapshot.handoffOffer).toBeNull()

    push(TOPIC_V2, v2({ revision: 4, status: 'COLLECTING', handoff_offer: 'ADDRESS_DISAMBIGUATION_EXHAUSTED' }))
    expect(result.current.snapshot.handoffOffer).toBe('ADDRESS_DISAMBIGUATION_EXHAUSTED')
    expect(result.current.handoff).toBeNull()

    push(TOPIC_V2, v2({ revision: 5, status: 'COLLECTING', handoff_offer: null }))
    expect(result.current.snapshot.handoffOffer).toBeNull()
  })

  it('sends the Chuyển and Thử lại buttons as typed commands', async () => {
    const { result } = await started()
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":true}')

    await act(async () => { await result.current.acceptHandoffOffer() })
    await act(async () => { await result.current.declineHandoffOffer() })

    const methods = FakeRoom.last.performRpc.mock.calls.map(([call]) => call.method)
    expect(methods).toEqual(['handoff.accept_offer', 'handoff.decline_offer'])
    expect(FakeRoom.last.sendText).not.toHaveBeenCalled()
  })

  it('falls back to the sentence a spoken answer would be when the agent is out of reach', async () => {
    const { result } = await started()
    FakeRoom.last.remoteParticipants.clear()

    await act(async () => { await result.current.acceptHandoffOffer() })
    await act(async () => { await result.current.declineHandoffOffer() })
    await act(async () => { await result.current.returnToAssistant() })

    expect((FakeRoom.last.sendText.mock.calls as unknown[][]).map(([text]) => text)).toEqual([
      'Tôi muốn chuyển cho tổng đài viên.',
      'Tôi muốn thử lại.',
      'Thôi không cần tổng đài nữa, tôi tự đặt.',
    ])
  })

  it('forgets a wait the customer walked away from, and routes typing back to the assistant', async () => {
    const { result } = await started()
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":true}')
    const waiting = { handoff_id: 'h-1', status: 'pending', reason_code: 'CUSTOMER_REQUESTED' }
    push(TOPIC_V2, v2({ revision: 4, status: 'HANDOFF', handoff: waiting }))
    expect(result.current.handoff?.status).toBe('WAITING')

    await act(async () => { await result.current.returnToAssistant() })
    expect(FakeRoom.last.performRpc.mock.calls[0][0].method).toBe('handoff.cancel')

    push(TOPIC_V2, v2({ revision: 5, status: 'AWAITING_CONFIRMATION', handoff: null }))
    expect(result.current.handoff).toBeNull()
    expect(result.current.chatAvailable).toBe(false)

    await act(async () => { await result.current.submitUtterance('xác nhận') })
    expect(FakeRoom.last.sendText).toHaveBeenCalledWith('xác nhận', { topic: 'lk.chat' })
  })

  it('keeps a handoff an operator has already taken when a later snapshot omits it', async () => {
    const { result } = await started()
    const taken = { handoff_id: 'h-1', status: 'connected', reason_code: 'CUSTOMER_REQUESTED' }
    push(TOPIC_V2, v2({ revision: 4, status: 'HANDOFF', handoff: taken }))

    push(TOPIC_V2, v2({ revision: 5, status: 'AWAITING_CONFIRMATION', handoff: null }))

    expect(result.current.handoff?.status).toBe('ACCEPTED')
  })

  it('does not drop a wait because the engine published HANDOFF before it knew the record id', async () => {
    const { result } = await started()
    const waiting = { handoff_id: 'h-1', status: 'pending', reason_code: 'CUSTOMER_REQUESTED' }
    push(TOPIC_V2, v2({ revision: 4, status: 'HANDOFF', handoff: waiting }))

    push(TOPIC_V2, v2({ revision: 5, status: 'HANDOFF', handoff: null }))

    expect(result.current.handoff?.status).toBe('WAITING')
  })

  it('ignores a v2 snapshot older than the one on screen', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2({ revision: 5 }))
    push(TOPIC_V2, v2({ revision: 4, pickup: { candidates: [], selected: place('goong:x', 'Nơi cũ'), confirmed: true } }))

    expect(result.current.snapshot.pickup.selected?.displayAddress).toBe('Hồ Gươm')
  })

  it('treats a normal end after a booking as completed, not failed', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2({ status: 'ENDED', booking: { booking_id: 'b1', status: 'SEARCHING_DRIVER', estimated_fare: 85000, currency: 'VND', eta_minutes: 4 } }))

    expect(result.current.snapshot.status).toBe('COMPLETED')
  })
})

describe('useLiveKitCall — typed commands', () => {
  it('confirms a booking with the fingerprint of the quote on screen', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2())
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":true}')

    await act(async () => { await result.current.confirmBooking() })

    expect(FakeRoom.last.performRpc).toHaveBeenCalledWith(expect.objectContaining({
      destinationIdentity: 'agent-1',
      method: 'booking.confirm',
      payload: JSON.stringify({ quote_fingerprint: 'fp-1' }),
    }))
    expect(result.current.refusedCommand).toBeNull()
  })

  it('tells the customer when the price moved, and does not retry the confirmation as a sentence', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2())
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":false,"error":"QUOTE_STALE"}')

    await act(async () => { await result.current.confirmBooking() })

    expect(result.current.refusedCommand).toMatch(/Giá đã thay đổi/)
    expect(FakeRoom.last.sendText).not.toHaveBeenCalled()
  })

  it('refuses to confirm when there is no quote yet, without calling the worker', async () => {
    const { result } = await started()

    await act(async () => { await result.current.confirmBooking() })

    expect(FakeRoom.last.performRpc).not.toHaveBeenCalled()
    expect(result.current.refusedCommand).toMatch(/Chưa có báo giá/)
  })

  it('maps slots and vehicles onto the worker contract', async () => {
    const { result } = await started()
    push(TOPIC_V2, v2())
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":true}')

    await act(async () => {
      await result.current.chooseCandidate('destination', 'goong:c1')
      await result.current.confirmSlot('pickup')
      await result.current.correctSlot('destination')
      await result.current.chooseVehicle('CAR_4')
      await result.current.chooseSchedule('NOW')
    })

    const calls = FakeRoom.last.performRpc.mock.calls.map(([call]) => [call.method, JSON.parse(call.payload)])
    expect(calls).toEqual([
      ['slot.choose', { slot: 'dropoff', place_id: 'goong:c1' }],
      ['slot.confirm', { slot: 'pickup' }],
      ['slot.reject', { slot: 'dropoff' }],
      ['vehicle.choose', { vehicle_type: 'CAR_4' }],
      ['schedule.choose', { kind: 'now' }],
    ])
  })

  it('sends a picked pickup time as a typed command with the Vietnam offset', async () => {
    const { result } = await started()
    // 2026-12-14T01:30:00Z is 08:30 in Vietnam.
    await act(async () => {
      await result.current.chooseSchedule('LATER', '8 giờ 30 sáng mai', Date.UTC(2026, 11, 14, 1, 30))
    })

    const [call] = FakeRoom.last.performRpc.mock.calls[0]
    expect(call.method).toBe('schedule.choose')
    expect(JSON.parse(call.payload)).toEqual({ kind: 'scheduled', pickup_at: '2026-12-14T08:30:00+07:00' })
  })

  it('falls back to a sentence when the agent cannot be reached by RPC', async () => {
    const { result } = await started()
    FakeRoom.last.remoteParticipants.clear()

    await act(async () => { await result.current.chooseVehicle('CAR_4') })

    expect(FakeRoom.last.performRpc).not.toHaveBeenCalled()
    expect(FakeRoom.last.sendText).toHaveBeenCalledWith('Tôi chọn Xe 4 chỗ.', { topic: 'lk.chat' })
  })

  it('shows a refusal when the worker says no, instead of silently doing nothing', async () => {
    const { result } = await started()
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":false}')

    await act(async () => { await result.current.confirmSlot('pickup') })

    expect(result.current.refusedCommand).toBeTruthy()
    expect(FakeRoom.last.sendText).not.toHaveBeenCalled()
  })

  it('cancels the agent speech on barge-in', async () => {
    const { result } = await started()
    FakeRoom.last.performRpc.mockResolvedValue('{"ok":true}')

    await act(async () => { result.current.bargeIn() })

    expect(FakeRoom.last.performRpc).toHaveBeenCalledWith(expect.objectContaining({ method: 'tts.cancel' }))
  })
})

describe('useLiveKitCall — transcript', () => {
  it('shows growing interim speech live and keeps one line per finished segment', async () => {
    const { result } = await started()

    await transcription('customer-1', 'Tôi muốn', { 'lk.segment_id': 'seg-1', 'lk.transcription_final': 'false' })
    expect(result.current.liveTranscript).toBe('Tôi muốn')
    expect(result.current.transcript).toHaveLength(0)

    await transcription('customer-1', 'Tôi muốn đặt xe', { 'lk.segment_id': 'seg-1', 'lk.transcription_final': 'true' })
    await transcription('customer-1', 'Tôi muốn đặt xe', { 'lk.segment_id': 'seg-1', 'lk.transcription_final': 'true' })

    expect(result.current.liveTranscript).toBe('')
    expect(result.current.transcript.map((entry) => [entry.role, entry.text])).toEqual([['customer', 'Tôi muốn đặt xe']])
  })

  it('labels agent and operator speech by who spoke', async () => {
    const { result } = await started()

    await transcription('agent-1', 'Dạ, anh đi đâu ạ?', { 'lk.segment_id': 'a1' })
    await transcription('operator-9', 'Em hỗ trợ anh nhé', { 'lk.segment_id': 'o1' })

    expect(result.current.transcript.map((entry) => entry.role)).toEqual(['agent', 'operator'])
  })
})
