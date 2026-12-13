import { useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Phone, PhoneOff } from 'lucide-react';

import { formatDuration } from '@/lib/format';
import type { VoiceCallController } from '@/voice-call/use-voice-call';

/**
 * The voice-call control surface, shared by the customer screen and the
 * operator console — same states, same buttons, same "not available right
 * now" hiding rule. One component so the two sides cannot drift into
 * disagreeing about what "ringing" or "reconnecting" looks like, the same
 * reasoning `LiveChatPanel` already applies to the text-chat thread.
 *
 * Owns exactly one piece of real DOM state beyond what it is handed: the
 * hidden `<audio>` element that plays `voiceCall.remoteStream`. The hook
 * deliberately never touches the DOM itself (`use-voice-call.ts`), so
 * something has to bind the stream to a playable element, and this is the
 * one place both sides render one.
 */
export function VoiceCallPanel({
  voiceCall,
  /** Whether the "Bắt đầu gọi" control may even be offered right now — mine
   * and connected (operator) / chat-connected (customer). Not a security
   * boundary, `/ws/voice` enforces that; this only avoids showing a button
   * that would just come back as an error. */
  canCall,
  /**
   * Có vẽ nút tắt tiếng / kết thúc trong lúc đang gọi hay không.
   *
   * `false` ở màn khách: hàng nút dưới cùng của màn đó đã có «Tắt micro» và
   * «Kết thúc gọi» — hai cặp nút cùng nghĩa, cách nhau vài chục pixel, buộc
   * người ta phải đoán cặp nào ăn vào cuộc gọi nào. Cặp còn lại là cặp thật:
   * `customer-console.tsx` đấu «Tắt micro» thẳng vào track WebRTC khi đang có
   * cuộc gọi. Bàn tổng đài giữ nguyên vì ở đó không có hàng nút nào khác.
   */
  showCallControls = true,
}: {
  voiceCall: VoiceCallController;
  canCall: boolean;
  showCallControls?: boolean;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.srcObject = voiceCall.remoteStream;
  }, [voiceCall.remoteStream]);

  const {
    state,
    role,
    micPermission,
    localMuted,
    remoteMuted,
    startedAt,
    errorMessage,
    supported,
    signalingReady,
    startCall,
    toggleMute,
    hangup,
  } = voiceCall;

  // Rendered exactly once, outside every state branch below. Each branch
  // used to repeat `{remoteAudio}` inline, which put it at a different
  // child index in each branch's own JSX tree (a state's own status line and
  // buttons come before it, and those vary in count across states) — React
  // reconciles children by position, so moving to a different index reads
  // as a brand new element and remounts a fresh `<audio>` node. The
  // `useEffect` above only re-binds `srcObject` when `remoteStream` itself
  // changes, not on remount, so a remount right as `connecting` became
  // `connected` silently dropped the very audio the call had just started
  // carrying. A single stable position outside the branching fixes that:
  // the same DOM node persists across every state transition, and every
  // branch below returns only its state-specific content, or `null`.
  // eslint-disable-next-line jsx-a11y/media-has-caption -- live audio, no track to caption
  const remoteAudio = <audio ref={audioRef} autoPlay aria-hidden="true" className="hidden" />;

  return (
    <>
      {remoteAudio}
      <VoiceCallContent
        state={state}
        role={role}
        startedAt={startedAt}
        micPermission={micPermission}
        localMuted={localMuted}
        remoteMuted={remoteMuted}
        errorMessage={errorMessage}
        supported={supported}
        signalingReady={signalingReady}
        canCall={canCall}
        showCallControls={showCallControls}
        startCall={startCall}
        toggleMute={toggleMute}
        hangup={hangup}
      />
    </>
  );
}

/**
 * How long this call has been running, ticking once a second.
 *
 * Anchored to `startedAt` from the hook — the ring, not this component's
 * mount — so the operator's timer and the customer's read the same number
 * even though the two screens mounted their panels at different moments.
 */
function CallTimer({ startedAt }: { startedAt: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <span
      className="font-mono text-xs font-extrabold text-[#186a6a]"
      aria-label="Thời lượng cuộc gọi"
    >
      {formatDuration((now - startedAt) / 1000)}
    </span>
  );
}

function VoiceCallContent({
  state,
  role,
  startedAt,
  micPermission,
  localMuted,
  remoteMuted,
  errorMessage,
  supported,
  signalingReady,
  canCall,
  showCallControls,
  startCall,
  toggleMute,
  hangup,
}: Pick<
  VoiceCallController,
  | 'state'
  | 'role'
  | 'micPermission'
  | 'localMuted'
  | 'remoteMuted'
  | 'startedAt'
  | 'errorMessage'
  | 'supported'
  | 'signalingReady'
  | 'startCall'
  | 'toggleMute'
  | 'hangup'
> & { canCall: boolean; showCallControls: boolean }) {
  if (!supported) return null;

  if (state === 'idle' || state === 'ended' || state === 'failed') {
    const notice =
      errorMessage ??
      (micPermission === 'denied'
        ? 'Không thể truy cập micro. Kiểm tra quyền micro của trình duyệt.'
        : null);
    // Không có nút gọi không có nghĩa là không có gì để nói. Màn khách giờ tự
    // bắt máy, nên khi việc đó hỏng (trình duyệt chặn micro) thì đây là chỗ
    // duy nhất còn lại để báo — trả về `null` ở đây là để người ta ngồi nhìn
    // một cuộc gọi im lặng mà không hiểu chuyện gì.
    if (!canCall)
      return notice ? (
        <p role="status" className="text-[11px] font-semibold text-[#a82a22]">
          {notice}
        </p>
      ) : null;
    return (
      <div className="flex flex-col gap-1.5">
        {notice && (
          <p role="status" className="text-[11px] font-semibold text-[#a82a22]">
            {notice}
          </p>
        )}
        <button
          type="button"
          onClick={() => void startCall()}
          disabled={!signalingReady}
          aria-label="Bắt đầu gọi thoại"
          className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#186a6a] py-2.5 text-xs font-extrabold text-white shadow-xs transition-all hover:bg-[#0f4f4f] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Phone size={14} /> Bắt đầu gọi
        </button>
      </div>
    );
  }

  // Bên nhận không phải chọn gì: `use-voice-call.ts` tự bắt máy cho khách
  // ngay khi lời mời tới. Khối này chỉ còn là một dòng thông báo, và nó tồn
  // tại đúng khoảnh khắc giữa lúc chuông đổ và lúc micro mở — bỏ hẳn đi thì
  // màn hình nháy một nhịp trống rồi mới hiện «Đang kết nối…».
  if (state === 'ringing' && role === 'callee') {
    return (
      <div className="flex flex-col gap-1.5 rounded-xl border border-[#c6e4e4] bg-[#e4f8f8] p-2.5">
        <p
          role="status"
          aria-label="Cuộc gọi đến"
          className="flex items-center justify-center gap-2 text-xs font-extrabold text-[#08383a]"
        >
          Tổng đài viên đang gọi…
          {startedAt !== null && <CallTimer startedAt={startedAt} />}
        </p>
      </div>
    );
  }

  if (state === 'ringing' && role === 'caller') {
    return (
      <div className="flex flex-col gap-1.5 rounded-xl border border-[#c6e4e4] bg-[#e4f8f8] p-2.5">
        <p
          role="status"
          className="flex items-center justify-center gap-2 text-xs font-extrabold text-[#08383a]"
        >
          Đang gọi…
          {startedAt !== null && <CallTimer startedAt={startedAt} />}
        </p>
        <button
          type="button"
          onClick={hangup}
          aria-label="Huỷ cuộc gọi"
          className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#dc2626] py-2 text-xs font-extrabold text-white transition-all hover:bg-[#b91c1c] active:scale-[0.98]"
        >
          <PhoneOff size={14} /> Huỷ
        </button>
      </div>
    );
  }

  if (state === 'connecting') {
    return (
      <div className="flex flex-col gap-1.5 rounded-xl border border-[#c6e4e4] bg-[#e4f8f8] p-2.5">
        <p
          role="status"
          className="flex items-center justify-center gap-2 text-xs font-extrabold text-[#08383a]"
        >
          Đang kết nối…
          {startedAt !== null && <CallTimer startedAt={startedAt} />}
        </p>
      </div>
    );
  }

  // `connected` and `reconnecting` share the in-call control surface — the
  // only difference is the status line and that mute/hangup are disabled
  // mid-reconnect (nothing to mute/hang up on a peer connection that is, for
  // the moment, not carrying audio either way — the buttons stay visible so
  // the layout does not jump, just inert).
  const inCall = state === 'connected' || state === 'reconnecting';
  if (inCall) {
    return (
      <div className="flex flex-col gap-1.5 rounded-xl border border-[#c6e4e4] bg-[#e4f8f8] p-2.5">
        <p
          role="status"
          className="flex items-center justify-center gap-2 text-xs font-extrabold text-[#08383a]"
        >
          {state === 'connected' ? 'Đang trong cuộc gọi' : 'Đang kết nối lại…'}
          {startedAt !== null && <CallTimer startedAt={startedAt} />}
        </p>
        {remoteMuted && (
          <p className="text-center text-[11px] font-semibold text-[#456669]">
            Đầu bên kia đang tắt tiếng.
          </p>
        )}
        {/* Dòng «đầu bên kia đang tắt tiếng» ở trên vẫn giữ kể cả khi không vẽ
            nút: đó là thông tin, không phải điều khiển — người ta cần biết vì
            sao đầu dây im lặng. */}
        {showCallControls && (
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={toggleMute}
              disabled={state !== 'connected'}
              aria-label={localMuted ? 'Bật tiếng' : 'Tắt tiếng'}
              aria-pressed={localMuted}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-[#c6e4e4] bg-white py-2 text-xs font-extrabold text-[#08383a] transition-all hover:bg-[#f2fbfb] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {localMuted ? <MicOff size={14} /> : <Mic size={14} />}
              {localMuted ? 'Bật tiếng' : 'Tắt tiếng'}
            </button>
            <button
              type="button"
              onClick={hangup}
              disabled={state !== 'connected'}
              aria-label="Kết thúc cuộc gọi thoại"
              className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#dc2626] py-2 text-xs font-extrabold text-white transition-all hover:bg-[#b91c1c] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <PhoneOff size={14} /> Kết thúc
            </button>
          </div>
        )}
      </div>
    );
  }

  return null;
}
