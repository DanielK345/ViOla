/** Operator ↔ customer voice leg, as the call panels see it. */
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
  /** `true` once the room for this handoff is ready to join; controls stay disabled until then. */
  signalingReady: boolean
  startCall: () => Promise<void>
  acceptCall: () => Promise<void>
  rejectCall: () => void
  toggleMute: () => void
  hangup: () => void
}

/** A controller that never starts a call: the customer's own leg lives in the LiveKit room. */
export const IDLE_VOICE_CALL: VoiceCallController = {
  state: 'idle',
  role: null,
  micPermission: 'idle',
  localMuted: false,
  remoteMuted: false,
  remoteStream: null,
  startedAt: null,
  errorMessage: null,
  supported: false,
  signalingReady: false,
  startCall: async () => {},
  acceptCall: async () => {},
  rejectCall: () => {},
  toggleMute: () => {},
  hangup: () => {},
}
