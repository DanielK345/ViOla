import { useCallback, useEffect, useRef, useState } from 'react'
import { Room, RoomEvent, Track } from 'livekit-client'

import { api } from '@/api'
import type { VoiceCallController, VoiceCallState } from './use-voice-call'

function supportsLiveKit(): boolean {
  return typeof window !== 'undefined'
    && typeof navigator !== 'undefined'
    && Boolean(navigator.mediaDevices?.getUserMedia)
}

/** Joins the customer's existing LiveKit room after an operator accepts the handoff. */
export function useLiveKitOperatorCall(
  handoffId: string | null,
  token: string | null,
): VoiceCallController {
  const [state, setState] = useState<VoiceCallState>('idle')
  const [micPermission, setMicPermission] = useState<VoiceCallController['micPermission']>('idle')
  const [localMuted, setLocalMuted] = useState(false)
  const [remoteMuted, setRemoteMuted] = useState(false)
  const [remoteStream, setRemoteStream] = useState<MediaStream | null>(null)
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [signalingReady, setSignalingReady] = useState(Boolean(handoffId && token))
  const roomRef = useRef<Room | null>(null)
  const localMutedRef = useRef(false)
  const activeHandoffRef = useRef(handoffId)
  activeHandoffRef.current = handoffId

  const cleanupRoom = useCallback(() => {
    const room = roomRef.current
    roomRef.current = null
    if (room) {
      room.removeAllListeners()
      room.disconnect()
    }
    setRemoteStream(null)
  }, [])

  useEffect(() => {
    cleanupRoom()
    setState('idle')
    setMicPermission('idle')
    setLocalMuted(false)
    localMutedRef.current = false
    setRemoteMuted(false)
    setStartedAt(null)
    setErrorMessage(null)
    setSignalingReady(Boolean(handoffId && token))
    return cleanupRoom
  }, [cleanupRoom, handoffId, token])

  const startCall = useCallback(async () => {
    if (!handoffId || !token || roomRef.current || !supportsLiveKit()) {
      if (!supportsLiveKit()) setErrorMessage('Trình duyệt này không hỗ trợ micro cần cho LiveKit.')
      return
    }
    setErrorMessage(null)
    setMicPermission('requesting')
    setState('connecting')
    let room: Room | null = null
    try {
      const credentials = await api().createOperatorLiveKitToken(handoffId)
      if (activeHandoffRef.current !== handoffId) return
      room = new Room({ adaptiveStream: true, dynacast: true })
      roomRef.current = room
      const remoteTracks = new Map<string, MediaStreamTrack>()
      const publishRemoteStream = () => {
        setRemoteStream(new MediaStream([...remoteTracks.values()]))
      }
      room.on(RoomEvent.TrackSubscribed, (track, publication) => {
        if (track.kind !== Track.Kind.Audio) return
        remoteTracks.set(publication.trackSid, track.mediaStreamTrack)
        publishRemoteStream()
      })
      room.on(RoomEvent.TrackUnsubscribed, (_track, publication) => {
        remoteTracks.delete(publication.trackSid)
        publishRemoteStream()
      })
      room.on(RoomEvent.Reconnecting, () => setState('reconnecting'))
      room.on(RoomEvent.Reconnected, () => setState('connected'))
      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current !== room) return
        roomRef.current = null
        setRemoteStream(null)
        setState('ended')
      })
      await room.connect(credentials.serverUrl, credentials.participantToken)
      if (activeHandoffRef.current !== handoffId) {
        room.disconnect()
        return
      }
      try {
        await room.localParticipant.setMicrophoneEnabled(true, { echoCancellation: true, noiseSuppression: true })
        setMicPermission('granted')
      } catch {
        setMicPermission('denied')
        throw new Error('Không thể truy cập micro. Kiểm tra quyền microphone của trình duyệt.')
      }
      await room.startAudio().catch(() => {})
      setStartedAt(Date.now())
      setState('connected')
    } catch (error) {
      room?.disconnect()
      if (roomRef.current === room) roomRef.current = null
      setState('failed')
      setErrorMessage(error instanceof Error ? error.message : 'Không kết nối được phòng LiveKit của khách.')
    }
  }, [handoffId, token])

  const hangup = useCallback(() => {
    if (!roomRef.current) return
    cleanupRoom()
    setState('ended')
    setStartedAt(null)
    setLocalMuted(false)
    localMutedRef.current = false
  }, [cleanupRoom])

  const toggleMute = useCallback(() => {
    const next = !localMutedRef.current
    localMutedRef.current = next
    setLocalMuted(next)
    const room = roomRef.current
    if (room) void room.localParticipant.setMicrophoneEnabled(!next).catch(() => {})
  }, [])

  return {
    state,
    role: state === 'idle' ? null : 'caller',
    micPermission,
    localMuted,
    remoteMuted,
    remoteStream,
    startedAt,
    errorMessage,
    supported: supportsLiveKit(),
    signalingReady,
    startCall,
    acceptCall: startCall,
    rejectCall: hangup,
    toggleMute,
    hangup,
  }
}
