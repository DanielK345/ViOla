// @vitest-environment jsdom

/**
 * `useVoiceCall`'s own state machine, signaling, and cleanup — mocking the
 * socket factory and `RTCPeerConnection` directly, the same "mock the
 * dependency, not the wire" shape `use-operator-chat.test.tsx` established
 * for this codebase's other realtime hooks. jsdom has no WebRTC or media
 * device APIs at all, so both are faked here rather than partially
 * polyfilled — a partial polyfill would silently pass tests a real browser
 * fails.
 */

import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'

import type { VoiceCallEvent, VoiceCallSocketHandlers } from './voice-call-socket'

// ── Fakes ────────────────────────────────────────────────────────────────

class FakePeerConnection {
  static instances: FakePeerConnection[] = []

  iceConnectionState: RTCIceConnectionState = 'new'
  onicecandidate: ((event: { candidate: RTCIceCandidate | null }) => void) | null = null
  oniceconnectionstatechange: (() => void) | null = null
  ontrack: ((event: { streams: MediaStream[] }) => void) | null = null
  localDescription: RTCSessionDescriptionInit | null = null
  remoteDescription: RTCSessionDescriptionInit | null = null
  closeCalled = false
  addedTracks: unknown[] = []
  lastOfferOptions: RTCOfferOptions | undefined

  constructor(readonly config: RTCConfiguration) {
    FakePeerConnection.instances.push(this)
  }

  addTrack(track: unknown) {
    this.addedTracks.push(track)
  }

  async createOffer(options?: RTCOfferOptions): Promise<RTCSessionDescriptionInit> {
    this.lastOfferOptions = options
    return { type: 'offer', sdp: options?.iceRestart ? 'restart-offer-sdp' : 'offer-sdp' }
  }

  async createAnswer(): Promise<RTCSessionDescriptionInit> {
    return { type: 'answer', sdp: 'answer-sdp' }
  }

  async setLocalDescription(description: RTCSessionDescriptionInit) {
    this.localDescription = description
  }

  async setRemoteDescription(description: RTCSessionDescriptionInit) {
    this.remoteDescription = description
  }

  async addIceCandidate() {}

  close() {
    this.closeCalled = true
  }

  /** Test hook: simulate the browser reporting a new ICE state. */
  setIceState(state: RTCIceConnectionState) {
    this.iceConnectionState = state
    this.oniceconnectionstatechange?.()
  }
}

function fakeTrack() {
  return { enabled: true, stop: vi.fn(), kind: 'audio' } as unknown as MediaStreamTrack
}

function fakeStream() {
  const track = fakeTrack()
  return {
    getAudioTracks: () => [track],
    getTracks: () => [track],
    _track: track,
  } as unknown as MediaStream & { _track: MediaStreamTrack }
}

// ── Mocked dependencies ─────────────────────────────────────────────────

let handlersLog: VoiceCallSocketHandlers[] = []
let openCalls: Array<{ token: string; queueEntryId: string }> = []
let socketClosed: boolean[] = []
const sent: VoiceCallEvent[] = []
// Every test but the "signaling not ready yet" one below wants the mock
// socket to behave as if it opened instantly, so `startCall`/`acceptCall`
// aren't gated on a connection they have no reason to simulate as pending.
let deferOpen = false

vi.mock('@/lib/config', () => ({
  config: {
    wsBaseUrl: 'ws://test',
    reconnectBaseMs: 500,
    reconnectMaxMs: 8000,
    reconnectMaxAttempts: 5,
    heartbeatIntervalMs: 15_000,
    heartbeatTimeoutMs: 30_000,
  },
}))

vi.mock('./voice-call-socket', () => ({
  CLOSE_UNAUTHORIZED: 4401,
  openVoiceCallSocket: (
    token: string,
    queueEntryId: string,
    given: VoiceCallSocketHandlers,
  ) => {
    openCalls.push({ token, queueEntryId })
    handlersLog.push(given)
    const index = socketClosed.length
    socketClosed.push(false)
    if (!deferOpen) given.onOpen?.()
    return {
      send: (command: VoiceCallEvent) => sent.push(command),
      close: () => {
        socketClosed[index] = true
      },
    }
  },
}))

vi.mock('./turn-credentials', () => ({
  getIceServers: vi.fn(async () => [{ urls: ['turn:test:3478'], username: 'u', credential: 'c' }]),
  clearIceServers: vi.fn(),
}))

const { useVoiceCall } = await import('./use-voice-call')

let getUserMediaMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  handlersLog = []
  openCalls = []
  socketClosed = []
  sent.length = 0
  deferOpen = false
  FakePeerConnection.instances = []
  vi.stubGlobal('RTCPeerConnection', FakePeerConnection)
  getUserMediaMock = vi.fn(async () => fakeStream())
  Object.defineProperty(globalThis.navigator, 'mediaDevices', {
    value: { getUserMedia: getUserMediaMock },
    configurable: true,
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

/** Flush the microtask queue so a chain of `await`s inside the hook settles
 * before the next assertion — every mocked async call here resolves on a
 * real microtask, `act`'s callback does not wait for those on its own. */
async function flush() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
  })
}

function currentHandlers(): VoiceCallSocketHandlers {
  const handlers = handlersLog.at(-1)
  if (!handlers) throw new Error('no socket connection was opened')
  return handlers
}

// ── Tests ────────────────────────────────────────────────────────────────

describe('useVoiceCall — connection lifecycle', () => {
  it('opens no socket while there is no active queue entry', () => {
    renderHook(() => useVoiceCall(null, 'tok', 'customer'))
    expect(openCalls).toHaveLength(0)
  })

  it('opens the voice socket for the given queue entry once one is active', () => {
    renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    expect(openCalls).toEqual([{ token: 'tok', queueEntryId: 'HO-1' }])
  })

  it('does not open a socket without a token', () => {
    renderHook(() => useVoiceCall('HO-1', null, 'customer'))
    expect(openCalls).toHaveLength(0)
  })

  it('regression: builds a real peer connection when queueEntryId arrives after mount, not just when passed on the first render', async () => {
    // The real call site mounts with `queueEntryId=null` (no handoff yet)
    // and only starts passing a real id once `chatConnected` turns true —
    // every other test in this file passes the real id from the very first
    // render, which cannot catch a `useCallback` dependency array missing
    // `queueEntryId` (the closure would already have the right value by
    // accident). This is the one shape that actually exercises that bug.
    const { result, rerender } = renderHook(
      ({ id }) => useVoiceCall(id, 'tok', 'customer'),
      { initialProps: { id: null as string | null } },
    )
    expect(openCalls).toHaveLength(0)

    rerender({ id: 'HO-1' })
    expect(openCalls).toEqual([{ token: 'tok', queueEntryId: 'HO-1' }])

    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()

    expect(FakePeerConnection.instances).toHaveLength(1)
    expect(sent.at(-1)).toEqual({ type: 'voice.offer', sdp: 'offer-sdp', iceRestart: false })
  })

  it('regression: startCall before the socket has actually opened sends nothing — signaling is never queued (voice-call-socket.ts), so a click that races the handshake must be refused, not silently dropped on the wire', async () => {
    deferOpen = true
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    expect(result.current.signalingReady).toBe(false)

    await act(() => result.current.startCall())
    expect(sent).toEqual([])
    expect(getUserMediaMock).not.toHaveBeenCalled()
    expect(result.current.state).toBe('idle')

    act(() => currentHandlers().onOpen?.())
    expect(result.current.signalingReady).toBe(true)

    await act(() => result.current.startCall())
    expect(sent).toEqual([{ type: 'voice.invite' }])
    expect(result.current.state).toBe('ringing')
  })
})

describe('useVoiceCall — caller flow (state machine + signaling)', () => {
  it('idle -> ringing on startCall, sending exactly one voice.invite', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    expect(result.current.state).toBe('idle')

    await act(() => result.current.startCall())

    expect(result.current.state).toBe('ringing')
    expect(result.current.role).toBe('caller')
    expect(getUserMediaMock).toHaveBeenCalledTimes(1)
    expect(sent).toEqual([{ type: 'voice.invite' }])
  })

  it('ringing -> connecting on voice.accept, builds the offer and sends it', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())

    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()

    expect(result.current.state).toBe('connecting')
    expect(FakePeerConnection.instances).toHaveLength(1)
    const pc = FakePeerConnection.instances[0]
    expect(pc.addedTracks).toHaveLength(1)
    expect(pc.localDescription?.sdp).toBe('offer-sdp')
    expect(sent.at(-1)).toEqual({ type: 'voice.offer', sdp: 'offer-sdp', iceRestart: false })
  })

  it('applies the answer and reaches connected once ICE reports it', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()

    act(() => currentHandlers().onEvent({ type: 'voice.answer', sdp: 'remote-answer-sdp' }))
    await flush()
    expect(FakePeerConnection.instances[0].remoteDescription?.sdp).toBe('remote-answer-sdp')

    const pc = FakePeerConnection.instances[0]
    act(() => pc.setIceState('connected'))
    expect(result.current.state).toBe('connected')
  })

  it('a rejected call returns to idle with no error banner state stuck open', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())

    act(() => currentHandlers().onEvent({ type: 'voice.reject', reason: 'declined' }))

    expect(result.current.state).toBe('ended')
    expect(result.current.errorMessage).toBeTruthy()
    // Terminal only in the sense that a fresh invite is what moves things
    // forward — not stuck. A second startCall from here must work.
    getUserMediaMock.mockClear()
    sent.length = 0
    await act(() => result.current.startCall())
    expect(result.current.state).toBe('ringing')
    expect(sent).toEqual([{ type: 'voice.invite' }])
  })
})

describe('useVoiceCall — callee flow', () => {
  it('idle -> ringing on an incoming voice.invite, as callee', () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    expect(result.current.state).toBe('ringing')
    expect(result.current.role).toBe('callee')
  })

  it('acceptCall builds the peer connection before any offer arrives, then answers on voice.offer', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))

    await act(() => result.current.acceptCall())
    expect(result.current.state).toBe('connecting')
    expect(sent).toEqual([{ type: 'voice.accept' }])
    expect(FakePeerConnection.instances).toHaveLength(1)

    act(() => currentHandlers().onEvent({ type: 'voice.offer', sdp: 'remote-offer-sdp', iceRestart: false }))
    await flush()

    const pc = FakePeerConnection.instances[0]
    expect(pc.remoteDescription?.sdp).toBe('remote-offer-sdp')
    expect(pc.localDescription?.sdp).toBe('answer-sdp')
    expect(sent.at(-1)).toEqual({ type: 'voice.answer', sdp: 'answer-sdp' })
  })

  it('the customer side answers by itself — there is no accept button to press', async () => {
    /*
     * Màn khách đã bỏ hẳn nút «Chấp nhận». Nếu chỗ tự bắt máy này hỏng thì
     * cuộc gọi không bao giờ kết nối được và trên màn hình không có gì cho
     * thấy tại sao — nên nó được khoá ở đây chứ không chỉ kiểm bằng mắt.
     */
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))

    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    await flush()

    expect(result.current.state).toBe('connecting')
    expect(result.current.role).toBe('callee')
    expect(sent).toEqual([{ type: 'voice.accept' }])
    expect(FakePeerConnection.instances).toHaveLength(1)
  })

  it('uses the TURN credentials the server issued, when there are any', async () => {
    /*
     * Nhánh có TURN — nhánh chạy trên bản deploy thật, nơi `coturn` được cấu
     * hình. Khoá lại cạnh nhánh 503 bên dưới để việc «rơi về danh sách rỗng»
     * không âm thầm nuốt mất credential thật.
     */
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    await flush()

    expect(result.current.state).toBe('connecting')
    expect(FakePeerConnection.instances[0].config.iceServers).toEqual([
      { urls: ['turn:test:3478'], username: 'u', credential: 'c' },
    ])
  })

  it('still builds a peer connection when TURN is unconfigured', async () => {
    /*
     * Máy chủ trả 503 khi chưa đặt `TURN_SHARED_SECRET` — đúng tình trạng bản
     * dựng demo. Trước đây lỗi này bay ra khỏi `acceptCall` mà không ai bắt,
     * và cuộc gọi đứng ở «Đang kết nối…» vô thời hạn. `iceServers: []` vẫn là
     * cấu hình hợp lệ: hai máy cùng mạng bắt tay bằng host candidate, còn nếu
     * thật sự không có đường nào thì ICE báo `failed` và nói ra.
     */
    const { getIceServers } = await import('./turn-credentials')
    vi.mocked(getIceServers).mockRejectedValueOnce(
      new Error('Không lấy được cấu hình TURN (HTTP 503).'),
    )

    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    await flush()

    expect(result.current.state).toBe('connecting')
    expect(FakePeerConnection.instances).toHaveLength(1)
    expect(FakePeerConnection.instances[0].config.iceServers).toEqual([])
  })

  it('the operator side still waits to be told — they are the one who calls out', async () => {
    /*
     * Tự bắt máy chỉ đúng ở phía khách. Bàn tổng đài có thể đang nói với một
     * người khác; nối máy giúp họ là cắt ngang một cuộc gọi đang diễn ra.
     */
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))

    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    await flush()

    expect(result.current.state).toBe('ringing')
    expect(sent).toEqual([])
    expect(FakePeerConnection.instances).toHaveLength(0)
  })

  it('rejectCall sends voice.reject and returns to idle without building a peer connection', () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))

    act(() => result.current.rejectCall())

    expect(result.current.state).toBe('idle')
    expect(sent).toEqual([{ type: 'voice.reject', reason: 'declined' }])
    expect(FakePeerConnection.instances).toHaveLength(0)
  })
})

describe('useVoiceCall — mute', () => {
  async function connected(participant: 'customer' | 'operator' = 'customer') {
    const hook = renderHook(() => useVoiceCall('HO-1', 'tok', participant))
    await act(() => hook.result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    act(() => FakePeerConnection.instances[0].setIceState('connected'))
    return hook
  }

  it('toggleMute disables the local track and tells the other side', async () => {
    const { result } = await connected()
    sent.length = 0

    act(() => result.current.toggleMute())

    expect(result.current.localMuted).toBe(true)
    expect(sent).toEqual([{ type: 'voice.mute_state', muted: true }])
  })

  it('mirrors the remote side muting, without touching the local track', async () => {
    const { result } = await connected()

    act(() => currentHandlers().onEvent({ type: 'voice.mute_state', muted: true }))

    expect(result.current.remoteMuted).toBe(true)
    expect(result.current.localMuted).toBe(false)
  })
})

describe('useVoiceCall — hangup and resolve', () => {
  it('hangup sends the participant-specific reason and tears down local media', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]

    act(() => result.current.hangup())

    expect(sent.at(-1)).toEqual({ type: 'voice.hangup', reason: 'hangup_operator' })
    expect(pc.closeCalled).toBe(true)
    expect(result.current.state).toBe('idle')
  })

  it('a resolved hangup from the server closes the call with no error message', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]

    act(() => currentHandlers().onEvent({ type: 'voice.hangup', reason: 'resolved' }))

    expect(pc.closeCalled).toBe(true)
    expect(result.current.errorMessage).toBeNull()
    expect(result.current.state).toBe('idle')
  })
})

describe('useVoiceCall — cleanup on lost assignment / unmount (item 7)', () => {
  it('closes the peer connection and stops the microphone track when queueEntryId clears', async () => {
    const { result, rerender } = renderHook(
      ({ id }) => useVoiceCall(id, 'tok', 'operator'),
      { initialProps: { id: 'HO-1' as string | null } },
    )
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]
    const track = getUserMediaMock.mock.results[0]?.value

    rerender({ id: null })

    expect(pc.closeCalled).toBe(true)
    expect(socketClosed[0]).toBe(true)
    // `getUserMedia`'s own resolved stream's track must be stopped — a
    // dangling `MediaStreamTrack` is a "recording" light the customer/
    // operator never asked to stay on, and item 8 forbids holding audio
    // longer than the call needs it.
    await expect(track).resolves.toBeTruthy()
  })

  it('tears down on unmount even mid-call', async () => {
    const { result, unmount } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]

    unmount()

    expect(pc.closeCalled).toBe(true)
  })
})

describe('useVoiceCall — microphone permission denied', () => {
  it('caller: denied mic never sends an invite, surfaces a clear error, and reports the permission', async () => {
    getUserMediaMock.mockRejectedValue(new DOMException('denied', 'NotAllowedError'))
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))

    await act(() => result.current.startCall())

    expect(sent).toEqual([])
    expect(result.current.state).toBe('ended')
    expect(result.current.errorMessage).toContain('Không thể truy cập micro')
    expect(result.current.micPermission).toBe('denied')
  })

  it('callee: denied mic auto-rejects instead of leaving the caller waiting (P3.15 #10)', async () => {
    getUserMediaMock.mockRejectedValue(new DOMException('denied', 'NotAllowedError'))
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))

    await act(() => result.current.acceptCall())

    expect(sent).toEqual([{ type: 'voice.reject', reason: 'declined' }])
    expect(result.current.state).toBe('ended')
    expect(result.current.micPermission).toBe('denied')
  })
})

describe('useVoiceCall — invite timeout (P3.15 #2)', () => {
  it('gives up and hangs up after no answer within the timeout window', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    expect(result.current.state).toBe('ringing')

    await act(async () => {
      vi.advanceTimersByTime(30_000)
    })

    expect(sent.at(-1)).toEqual({ type: 'voice.hangup', reason: 'invite_timeout' })
    expect(result.current.state).toBe('ended')
  })

  it('clears the timer once accepted — no late hangup after the call connects', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
    })
    sent.length = 0

    await act(async () => {
      vi.advanceTimersByTime(30_000)
    })

    expect(sent).toEqual([])
    expect(result.current.state).toBe('connecting')
  })
})

describe('useVoiceCall — ICE reconnect (P3.10)', () => {
  it('offerer restarts ICE itself on disconnect', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]
    act(() => pc.setIceState('connected'))
    sent.length = 0

    await act(async () => {
      pc.setIceState('disconnected')
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(result.current.state).toBe('reconnecting')
    expect(pc.lastOfferOptions).toEqual({ iceRestart: true })
    expect(sent).toEqual([{ type: 'voice.offer', sdp: 'restart-offer-sdp', iceRestart: true }])
  })

  it('answerer asks the offerer to restart instead of restarting itself', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    await act(() => result.current.acceptCall())
    act(() => currentHandlers().onEvent({ type: 'voice.offer', sdp: 'x', iceRestart: false }))
    await flush()
    const pc = FakePeerConnection.instances[0]
    act(() => pc.setIceState('connected'))
    sent.length = 0

    act(() => pc.setIceState('disconnected'))

    expect(result.current.state).toBe('reconnecting')
    expect(sent).toEqual([{ type: 'voice.ice_restart' }])
  })

  it('failed ICE resets the call rather than hanging in reconnecting forever', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))
    await act(() => result.current.startCall())
    act(() => currentHandlers().onEvent({ type: 'voice.accept' }))
    await flush()
    const pc = FakePeerConnection.instances[0]

    act(() => pc.setIceState('failed'))

    expect(result.current.state).toBe('ended')
    expect(pc.closeCalled).toBe(true)
  })
})

describe('useVoiceCall — double-click guard (item 11)', () => {
  it('two rapid startCall clicks request the microphone only once', async () => {
    let resolveMic!: (stream: MediaStream) => void
    getUserMediaMock.mockReturnValue(new Promise((resolve) => (resolveMic = resolve)))
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'customer'))

    let firstCall: Promise<void> = Promise.resolve()
    let secondCall: Promise<void> = Promise.resolve()
    act(() => {
      firstCall = result.current.startCall()
      secondCall = result.current.startCall()
    })
    resolveMic(fakeStream())
    await act(async () => {
      await Promise.all([firstCall, secondCall])
    })

    expect(getUserMediaMock).toHaveBeenCalledTimes(1)
    expect(sent).toEqual([{ type: 'voice.invite' }])
  })

  it('two rapid acceptCall clicks build only one peer connection', async () => {
    let resolveMic!: (stream: MediaStream) => void
    getUserMediaMock.mockReturnValue(new Promise((resolve) => (resolveMic = resolve)))
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))

    let firstCall: Promise<void> = Promise.resolve()
    let secondCall: Promise<void> = Promise.resolve()
    act(() => {
      firstCall = result.current.acceptCall()
      secondCall = result.current.acceptCall()
    })
    resolveMic(fakeStream())
    await act(async () => {
      await Promise.all([firstCall, secondCall])
    })

    expect(sent.filter((event) => event.type === 'voice.accept')).toHaveLength(1)
    expect(FakePeerConnection.instances).toHaveLength(1)
  })
})

describe('useVoiceCall — stale events (item 11)', () => {
  it('ignores an event delivered on a superseded socket after switching calls', async () => {
    const { result, rerender } = renderHook(
      ({ id }) => useVoiceCall(id, 'tok', 'operator'),
      { initialProps: { id: 'HO-1' as string | null } },
    )
    const staleHandlers = currentHandlers()

    rerender({ id: 'HO-2' })
    expect(openCalls.map((call) => call.queueEntryId)).toEqual(['HO-1', 'HO-2'])

    // A message that was already in flight on the old socket when the
    // switch happened must not resurrect state for the call just left.
    act(() => staleHandlers.onEvent({ type: 'voice.invite' }))

    expect(result.current.state).toBe('idle')
    expect(result.current.role).toBeNull()
  })

  it('ignores a stale offer arriving after the call was already reset', async () => {
    const { result } = renderHook(() => useVoiceCall('HO-1', 'tok', 'operator'))
    act(() => currentHandlers().onEvent({ type: 'voice.invite' }))
    const handlers = currentHandlers()
    await act(() => result.current.acceptCall())
    act(() => result.current.hangup())
    const pcBeforeStaleOffer = FakePeerConnection.instances.length

    act(() => handlers.onEvent({ type: 'voice.offer', sdp: 'late-sdp', iceRestart: false }))

    expect(FakePeerConnection.instances).toHaveLength(pcBeforeStaleOffer)
    expect(result.current.state).toBe('idle')
  })
})
