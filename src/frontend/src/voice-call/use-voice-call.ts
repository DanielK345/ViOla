import { useCallback, useEffect, useRef, useState } from 'react'

import { config } from '@/lib/config'
import { clearIceServers, getIceServers } from './turn-credentials'
import {
  openVoiceCallSocket,
  type VoiceCallEvent,
  type VoiceCallSocket,
} from './voice-call-socket'

/**
 * One call's WebRTC session — state machine, `RTCPeerConnection`, and the
 * microphone track that belongs to it.
 *
 * State machine matches docs/PLAN.md Phase 3, P3.8 exactly:
 * `idle -> ringing -> connecting -> connected -> reconnecting -> ended|failed`.
 * Server-side arbitration (glare, capacity) lives behind `/ws/voice` — this
 * hook only reacts to what the server actually relays or refuses, it never
 * decides on its own whether a call is allowed to start (docs/PLAN.md P3.7,
 * P3.3).
 *
 * Offerer role is fixed for the call's whole lifetime by who sent
 * `voice.invite` (P3.7) — deliberately not "perfect negotiation": one
 * fixed-at-start audio track per side never needs the glare-handling that
 * pattern exists for, and a fixed role is far easier to reason about and to
 * unit test.
 */

export type VoiceCallState =
  | 'idle'
  | 'ringing'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'ended'
  | 'failed'

export type MicPermission = 'idle' | 'requesting' | 'granted' | 'denied' | 'unsupported'

export interface VoiceCallController {
  state: VoiceCallState
  /** Who I am in this call, once one has started. `null` in `idle`. */
  role: 'caller' | 'callee' | null
  micPermission: MicPermission
  /** My own mute state — reflects `toggleMute`, not the network. */
  localMuted: boolean
  /** The other side's mute state, as last reported by `voice.mute_state`. */
  remoteMuted: boolean
  /** The other side's audio, once ICE has produced a track. `null` until
   * then and after teardown — a caller renders this into a hidden
   * `<audio autoPlay>` element; the hook does not touch the DOM itself. */
  remoteStream: MediaStream | null
  /**
   * When this call started ringing, in epoch ms — `null` outside a call.
   *
   * Both sides anchor their timer here rather than each counting from their
   * own «connected», so the two consoles do not drift apart by a handshake:
   * the caller enters `ringing` when it sends the invite and the callee when
   * it receives one, which is the same event a network hop apart. It is the
   * closest thing to a shared clock this pipeline has — no signalling message
   * carries a server timestamp.
   */
  startedAt: number | null
  /** Set on `ended`/`failed`; cleared on the next `startCall`. */
  errorMessage: string | null
  /** `false` when this browser has no `RTCPeerConnection` support at all —
   * the caller should hide the "Bắt đầu gọi" control rather than show an
   * error nobody can act on (P3.15 #7). */
  supported: boolean
  /** `true` once the `/ws/voice` socket for this `queueEntryId` has actually
   * completed its handshake. `startCall`/`acceptCall` send over this socket
   * the instant they run — signaling is deliberately never queued for a
   * socket that is not open yet (`voice-call-socket.ts`: a command sent to a
   * socket that never opens describes a call that never happened). So a
   * control that can be clicked before this is `true` would silently drop
   * its own invite/accept. The caller should disable, not just show, the
   * "Bắt đầu gọi"/"Chấp nhận" controls while this is `false`. */
  signalingReady: boolean
  startCall: () => Promise<void>
  acceptCall: () => Promise<void>
  rejectCall: () => void
  toggleMute: () => void
  hangup: () => void
}

/** How long an invite may go unanswered before the caller gives up (P3.15 #2). */
const INVITE_TIMEOUT_MS = 30_000

function supportsWebRTC(): boolean {
  return typeof window !== 'undefined' && typeof window.RTCPeerConnection !== 'undefined'
}

export function useVoiceCall(
  queueEntryId: string | null,
  token: string | null,
  /** Who is *using* this hook instance — the customer app or the operator
   * console — not to be confused with the returned `role` (`caller`/`callee`),
   * which is about who initiated this particular call. Needed only to pick
   * the right `voice.hangup` reason string. */
  participant: 'customer' | 'operator',
): VoiceCallController {
  const [state, setState] = useState<VoiceCallState>('idle')
  const [role, setRole] = useState<'caller' | 'callee' | null>(null)
  const [micPermission, setMicPermission] = useState<MicPermission>('idle')
  const [localMuted, setLocalMuted] = useState(false)
  const [remoteMuted, setRemoteMuted] = useState(false)
  const [remoteStream, setRemoteStream] = useState<MediaStream | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [signalingReady, setSignalingReady] = useState(false)

  const socketRef = useRef<VoiceCallSocket | null>(null)
  const pcRef = useRef<RTCPeerConnection | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const roleRef = useRef<'caller' | 'callee' | null>(null)
  const stateRef = useRef<VoiceCallState>('idle')
  const inviteTimerRef = useRef<number | null>(null)
  const localMutedRef = useRef(false)
  const signalingReadyRef = useRef(false)
  // Synchronous re-entrancy guard for `startCall`/`acceptCall`. Both await
  // `requestMic()` before touching `state`, so the state check alone leaves a
  // window — two rapid clicks both see `idle`/`ringing` and both proceed —
  // exactly the double-click case the acceptance criteria names explicitly.
  // Mirrors `use-mic-level.ts`'s `startingRef`: the in-flight attempt itself
  // is the guard, checked and set synchronously before any `await`.
  const actionInFlightRef = useRef(false)

  // Bumped on every teardown (socket close, queueEntryId change, unmount).
  // Every async continuation below — a `getUserMedia`/`createOffer`/
  // `createAnswer` promise, a `setTimeout` — checks its own captured
  // generation against this before touching state or the peer connection, so
  // a stale continuation from a call that already ended cannot resurrect it
  // or mutate a `RTCPeerConnection` that no longer exists. This is the "stale
  // events" guard the acceptance criteria names explicitly.
  const generationRef = useRef(0)

  const [startedAt, setStartedAt] = useState<number | null>(null)

  const setStateTracked = useCallback((next: VoiceCallState) => {
    const previous = stateRef.current
    stateRef.current = next
    setState(next)
    // The clock starts at the ring and runs until the call is over. Restarting
    // it on `connected` would make the callee's timer trail the caller's by
    // however long the person took to answer.
    if (next === 'ringing' && previous !== 'ringing') setStartedAt(Date.now())
    else if (next === 'idle' || next === 'ended' || next === 'failed') setStartedAt(null)
  }, [])
  const setRoleTracked = useCallback((next: 'caller' | 'callee' | null) => {
    roleRef.current = next
    setRole(next)
  }, [])

  const clearInviteTimer = useCallback(() => {
    if (inviteTimerRef.current !== null) {
      window.clearTimeout(inviteTimerRef.current)
      inviteTimerRef.current = null
    }
  }, [])

  /** Tear down the peer connection and release the microphone. Idempotent —
   * safe to call from any state, including states that never built either. */
  const teardownMedia = useCallback(() => {
    clearInviteTimer()
    const pc = pcRef.current
    pcRef.current = null
    if (pc) {
      pc.onicecandidate = null
      pc.oniceconnectionstatechange = null
      pc.ontrack = null
      pc.close()
    }
    const stream = streamRef.current
    streamRef.current = null
    stream?.getTracks().forEach((track) => track.stop())
    setRemoteStream(null)
  }, [clearInviteTimer])

  const resetToIdle = useCallback(
    (message: string | null) => {
      teardownMedia()
      setRoleTracked(null)
      setLocalMuted(false)
      localMutedRef.current = false
      setRemoteMuted(false)
      setErrorMessage(message)
      setStateTracked(message ? 'ended' : 'idle')
    },
    [setRoleTracked, setStateTracked, teardownMedia],
  )

  const send = useCallback((command: Parameters<VoiceCallSocket['send']>[0]) => {
    socketRef.current?.send(command)
  }, [])

  const requestMic = useCallback(async (): Promise<MediaStream | null> => {
    if (!supportsWebRTC()) {
      setMicPermission('unsupported')
      return null
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setMicPermission('unsupported')
      return null
    }
    setMicPermission('requesting')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      setMicPermission('granted')
      return stream
    } catch {
      setMicPermission('denied')
      return null
    }
  }, [])

  const buildPeerConnection = useCallback(
    async (stream: MediaStream, generation: number) => {
      if (!queueEntryId) return null
      // Thiếu TURN thì gọi kém đi, chứ không phải không gọi được.
      //
      // Trước đây lỗi này ném ra khỏi `acceptCall`/`startCall` và không ai
      // bắt: cuộc gọi đứng ở «Đang kết nối…» vô thời hạn, không lời giải
      // thích. Mà `iceServers: []` vẫn là một cấu hình hợp lệ — hai máy trong
      // cùng mạng LAN (hoặc cùng máy, như lúc demo) bắt tay được bằng host
      // candidate. Nếu thật sự không có đường nào thì ICE báo `failed` và
      // `oniceconnectionstatechange` bên dưới đã có sẵn câu trả lời.
      //
      // Máy chủ trả 503 khi `TURN_SHARED_SECRET`/`TURN_EXTERNAL_IP` chưa được
      // đặt — đúng tình trạng của bản dựng demo này.
      let iceServers: RTCIceServer[] = []
      try {
        iceServers = await getIceServers(queueEntryId)
      } catch {
        iceServers = []
      }
      if (generation !== generationRef.current) return null
      const pc = new RTCPeerConnection({ iceServers })
      for (const track of stream.getAudioTracks()) pc.addTrack(track, stream)

      pc.ontrack = (event) => {
        if (generation !== generationRef.current) return
        setRemoteStream(event.streams[0] ?? null)
      }

      pc.onicecandidate = (event) => {
        if (generation !== generationRef.current) return
        if (!event.candidate) return
        send({
          type: 'voice.ice_candidate',
          candidate: event.candidate.candidate,
          sdpMid: event.candidate.sdpMid,
          sdpMLineIndex: event.candidate.sdpMLineIndex,
        })
      }

      pc.oniceconnectionstatechange = () => {
        if (generation !== generationRef.current) return
        const iceState = pc.iceConnectionState
        if (iceState === 'connected' || iceState === 'completed') {
          setStateTracked('connected')
          return
        }
        if (iceState === 'disconnected') {
          // Only the offerer actually restarts (P3.7/P3.10); the answerer's
          // role here is to notice and ask, not to act unilaterally — acting
          // from both sides would race two independent restarts.
          setStateTracked('reconnecting')
          if (roleRef.current === 'caller') {
            void performIceRestartRef.current?.()
          } else {
            send({ type: 'voice.ice_restart' })
          }
          return
        }
        if (iceState === 'failed') {
          resetToIdle('Kết nối cuộc gọi thất bại.')
        }
      }

      pcRef.current = pc
      return pc
    },
    // `queueEntryId` is load-bearing here, not incidental: `resetToIdle`/
    // `send`/`setStateTracked` never change identity across this hook's
    // life, so without `queueEntryId` in this array `useCallback` would
    // freeze this closure at whatever `queueEntryId` was on the render that
    // first created it — `null`, before any call is ever assigned — and
    // every real call would hit the `if (!queueEntryId) return null` guard
    // above forever. Found by tracing why `buildPeerConnection` could never
    // actually build anything once a real queue entry existed.
    [queueEntryId, resetToIdle, send, setStateTracked],
  )

  // `performIceRestart` reads `pcRef`/`send`, which is naturally recursive
  // with `buildPeerConnection`'s `oniceconnectionstatechange` closure — a
  // ref indirection avoids a circular useCallback dependency.
  const performIceRestartRef = useRef<(() => Promise<void>) | null>(null)
  const performIceRestart = useCallback(async () => {
    const pc = pcRef.current
    const generation = generationRef.current
    if (!pc) return
    try {
      const offer = await pc.createOffer({ iceRestart: true })
      if (generation !== generationRef.current || pcRef.current !== pc) return
      await pc.setLocalDescription(offer)
      send({ type: 'voice.offer', sdp: offer.sdp ?? '', iceRestart: true })
    } catch {
      if (generation === generationRef.current) resetToIdle('Không thể khôi phục kết nối.')
    }
  }, [resetToIdle, send])
  performIceRestartRef.current = performIceRestart

  // `ended`/`failed` are re-enterable, not stuck states: P3.8 calls both
  // terminal only in the sense that "a new `voice.invite` is what moves
  // things forward" — not that the UI must force an idle waiting period
  // first. Only `ringing`/`connecting`/`connected`/`reconnecting` block a
  // fresh call, because one is already in progress.
  const canStartFresh = useCallback(
    () => stateRef.current === 'idle' || stateRef.current === 'ended' || stateRef.current === 'failed',
    [],
  )

  const startCall = useCallback(async () => {
    if (actionInFlightRef.current) return
    if (!canStartFresh() || !queueEntryId || !token || !signalingReadyRef.current) return
    actionInFlightRef.current = true
    setErrorMessage(null)
    // Read, not bump: this call continues the *current* signaling session
    // (the socket opened for `queueEntryId`), it does not start a new one.
    // Bumping here would desync the already-open socket's `onEvent` closure,
    // which captured the pre-bump generation — every event after would then
    // fail the generation check and be silently dropped.
    const generation = generationRef.current
    try {
      const stream = await requestMic()
      if (generation !== generationRef.current || !canStartFresh()) return
      if (!stream) {
        // Micro không truy cập được (từ chối quyền, unsupported, hoặc lỗi
        // getUserMedia) — trước đây return câm khiến người gọi thấy "không có
        // gì xảy ra". Giờ hiện lỗi rõ như nhánh `acceptCall` bên dưới, và
        // trạng thái 'ended' vẫn hiện nút "Bắt đầu gọi" để thử lại.
        resetToIdle('Không thể truy cập micro. Vui lòng cho phép quyền microphone rồi thử lại.')
        return
      }
      streamRef.current = stream
      setRoleTracked('caller')
      setStateTracked('ringing')
      send({ type: 'voice.invite' })
      inviteTimerRef.current = window.setTimeout(() => {
        if (generation !== generationRef.current) return
        send({ type: 'voice.hangup', reason: 'invite_timeout' })
        resetToIdle('Không có phản hồi. Cuộc gọi đã huỷ.')
      }, INVITE_TIMEOUT_MS)
    } finally {
      actionInFlightRef.current = false
    }
  }, [canStartFresh, queueEntryId, requestMic, resetToIdle, send, setRoleTracked, setStateTracked, token])

  const acceptCall = useCallback(async () => {
    if (actionInFlightRef.current) return
    if (stateRef.current !== 'ringing' || roleRef.current !== 'callee') return
    actionInFlightRef.current = true
    const generation = generationRef.current
    try {
      const stream = await requestMic()
      if (generation !== generationRef.current) return
      // The invite could have been withdrawn (caller hung up, or the invite
      // timeout on their side) while this browser was waiting on the
      // permission prompt — `resetToIdle` already ran and moved state away
      // from `ringing`. Accepting into that would resurrect a dead call.
      if (stateRef.current !== 'ringing' || roleRef.current !== 'callee') return
      if (!stream) {
        send({ type: 'voice.reject', reason: 'declined' })
        resetToIdle('Không thể truy cập micro.')
        return
      }
      streamRef.current = stream
      setStateTracked('connecting')
      send({ type: 'voice.accept' })
      // The offer arrives from the caller next (P3.7) — the peer connection
      // is built here, before it, so it exists the instant `voice.offer`
      // lands.
      await buildPeerConnection(stream, generation)
    } finally {
      actionInFlightRef.current = false
    }
  }, [buildPeerConnection, requestMic, resetToIdle, send, setStateTracked])

  const rejectCall = useCallback(() => {
    if (stateRef.current !== 'ringing' || roleRef.current !== 'callee') return
    send({ type: 'voice.reject', reason: 'declined' })
    resetToIdle(null)
  }, [resetToIdle, send])

  const hangup = useCallback(() => {
    if (stateRef.current === 'idle' || stateRef.current === 'ended') return
    send({
      type: 'voice.hangup',
      reason: participant === 'operator' ? 'hangup_operator' : 'hangup_customer',
    })
    resetToIdle(null)
  }, [participant, resetToIdle, send])

  const toggleMute = useCallback(() => {
    const next = !localMutedRef.current
    localMutedRef.current = next
    setLocalMuted(next)
    streamRef.current?.getAudioTracks().forEach((track) => {
      track.enabled = !next
    })
    send({ type: 'voice.mute_state', muted: next })
  }, [send])

  const handleEvent = useCallback(
    (event: VoiceCallEvent, generation: number) => {
      if (generation !== generationRef.current) return
      switch (event.type) {
        case 'voice.invite':
          // Accepted from `idle`/`ended`/`failed` — a previous call having
          // just finished must not block the next one. A stray invite while
          // a call is actually in progress (should not happen, the server
          // arbitrates one call per `call_id`) is ignored rather than
          // clobbering an active session.
          if (!canStartFresh()) return
          setRoleTracked('callee')
          setStateTracked('ringing')
          setErrorMessage(null)
          // Máy khách tự bắt máy. Người ta vừa bấm «Gặp tổng đài viên» và
          // đang ngồi đợi đúng cuộc gọi này — hỏi lại «có nhận không» là hỏi
          // một câu đã có câu trả lời, và mỗi giây do dự là một giây tổng đài
          // viên nghe chuông.
          //
          // Nằm ở đây chứ không ở console vì màn khách đã bỏ hẳn nút «Chấp
          // nhận»: nếu chỗ tự bắt máy ở một tầng khác thì chỉ cần một lần
          // quên nối là cuộc gọi không bao giờ kết nối được nữa, mà không có
          // gì trên màn hình cho thấy tại sao. Hai thứ đó phải ở cùng một
          // nơi. Bên tổng đài viên vẫn giữ nguyên: họ là người gọi đi.
          //
          // `setStateTracked`/`setRoleTracked` ghi ref ngay lập tức, nên
          // `acceptCall` đọc được 'ringing'/'callee' ở dòng dưới đây.
          if (participant === 'customer') void acceptCall()
          return
        case 'voice.accept':
          if (stateRef.current !== 'ringing' || roleRef.current !== 'caller') return
          clearInviteTimer()
          setStateTracked('connecting')
          void (async () => {
            const stream = streamRef.current
            if (!stream) return
            const pc = await buildPeerConnection(stream, generation)
            if (!pc || generation !== generationRef.current) return
            try {
              const offer = await pc.createOffer()
              if (generation !== generationRef.current) return
              await pc.setLocalDescription(offer)
              send({ type: 'voice.offer', sdp: offer.sdp ?? '', iceRestart: false })
            } catch {
              if (generation === generationRef.current) {
                resetToIdle('Không thể khởi tạo cuộc gọi.')
              }
            }
          })()
          return
        case 'voice.reject':
          if (roleRef.current !== 'caller') return
          resetToIdle('Cuộc gọi đã bị từ chối.')
          return
        case 'voice.offer': {
          const pc = pcRef.current
          if (!pc || roleRef.current !== 'callee') return
          void (async () => {
            try {
              await pc.setRemoteDescription({ type: 'offer', sdp: event.sdp })
              if (generation !== generationRef.current || pcRef.current !== pc) return
              const answer = await pc.createAnswer()
              if (generation !== generationRef.current || pcRef.current !== pc) return
              await pc.setLocalDescription(answer)
              send({ type: 'voice.answer', sdp: answer.sdp ?? '' })
            } catch {
              if (generation === generationRef.current) resetToIdle('Không thể kết nối cuộc gọi.')
            }
          })()
          return
        }
        case 'voice.answer': {
          const pc = pcRef.current
          if (!pc || roleRef.current !== 'caller') return
          void pc
            .setRemoteDescription({ type: 'answer', sdp: event.sdp })
            .catch(() => {
              if (generation === generationRef.current) resetToIdle('Không thể kết nối cuộc gọi.')
            })
          return
        }
        case 'voice.ice_candidate': {
          const pc = pcRef.current
          if (!pc) return
          void pc
            .addIceCandidate({
              candidate: event.candidate,
              sdpMid: event.sdpMid ?? undefined,
              sdpMLineIndex: event.sdpMLineIndex ?? undefined,
            })
            .catch(() => {
              // A candidate that fails to add (arrived before the remote
              // description, or the connection has already moved on) is not
              // fatal — ICE keeps working with whatever candidates did land.
            })
          return
        }
        case 'voice.ice_restart':
          if (roleRef.current === 'caller') void performIceRestart()
          return
        case 'voice.mute_state':
          setRemoteMuted(event.muted)
          return
        case 'voice.hangup':
          resetToIdle(
            event.reason === 'resolved'
              ? null
              : event.reason === 'max_duration_exceeded'
                ? 'Cuộc gọi đã đạt giới hạn thời lượng.'
                : 'Cuộc gọi đã kết thúc.',
          )
          return
        case 'error':
          resetToIdle(event.message || 'Lỗi tín hiệu cuộc gọi.')
          return
        default:
          return
      }
    },
    [
      acceptCall,
      buildPeerConnection,
      canStartFresh,
      clearInviteTimer,
      participant,
      performIceRestart,
      resetToIdle,
      send,
      setRoleTracked,
      setStateTracked,
    ],
  )

  useEffect(() => {
    // A new `queueEntryId` (or losing one — resolve, lost assignment, or
    // simply switching to a different call) always tears down whatever call
    // this hook was holding, never carries it across. A voice session
    // belongs to exactly one accepted handoff.
    generationRef.current += 1
    resetToIdle(null)
    signalingReadyRef.current = false
    setSignalingReady(false)

    if (!queueEntryId || !token) return

    // The P-160 API issues LiveKit tokens, while this copied widget expects
    // OlaSM's custom `/ws/voice` signaling and `/voice/turn-credentials` routes.
    // Do not start reconnecting against routes this backend does not expose.
    if (config.apiMode === 'http') {
      setErrorMessage('Luồng gọi trực tiếp của P-160 dùng LiveKit; client LiveKit chưa được nối vào giao diện này.')
      setStateTracked('failed')
      return
    }
    const generation = generationRef.current

    let stopped = false
    let timer: number | null = null
    let attempts = 0
    const connect = () => {
      if (stopped) return
      const socket = openVoiceCallSocket(token, queueEntryId, {
        onOpen() {
          attempts = 0
          signalingReadyRef.current = true
          setSignalingReady(true)
        },
        onEvent(event) {
          handleEvent(event, generation)
        },
        onClose(code) {
          if (socketRef.current !== socket) return
          socketRef.current = null
          signalingReadyRef.current = false
          setSignalingReady(false)
          if (stopped || code === 1000 || code === 4401) return
          if (attempts >= config.reconnectMaxAttempts) return
          const delay =
            Math.min(config.reconnectMaxMs, config.reconnectBaseMs * 2 ** attempts++) +
            Math.floor(Math.random() * 250)
          timer = window.setTimeout(connect, delay)
        },
      })
      socketRef.current = socket
    }
    connect()

    return () => {
      stopped = true
      if (timer !== null) window.clearTimeout(timer)
      socketRef.current?.close()
      socketRef.current = null
      if (queueEntryId) clearIceServers(queueEntryId)
    }
    // `handleEvent`/`resetToIdle` intentionally excluded: both are stable
    // across the generation this effect owns (they read current values
    // through refs), and including them would reconnect the socket on every
    // render that happens to produce a new callback identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queueEntryId, token])

  useEffect(() => () => teardownMedia(), [teardownMedia])

  return {
    state,
    role,
    micPermission,
    localMuted,
    remoteMuted,
    remoteStream,
    startedAt,
    errorMessage,
    supported: supportsWebRTC(),
    signalingReady,
    startCall,
    acceptCall,
    rejectCall,
    toggleMute,
    hangup,
  }
}
