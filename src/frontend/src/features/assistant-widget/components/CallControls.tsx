import { Mic, MicOff, PhoneOff, Volume2, VolumeX } from "lucide-react";

type Props = {
  micEnabled: boolean;
  micBlocked: boolean;
  speakerMuted: boolean;
  onToggleMic: () => void;
  onToggleSpeaker: () => void;
  onEnd: () => void;
};

export function CallControls({ micEnabled, micBlocked, speakerMuted, onToggleMic, onToggleSpeaker, onEnd }: Props) {
  return (
    <div className="flex items-center justify-center gap-5">
      <button
        type="button"
        onClick={onToggleSpeaker}
        aria-label={speakerMuted ? "Bật loa" : "Tắt loa"}
        className="grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-slate-700"
      >
        {speakerMuted ? <VolumeX className="h-5 w-5" aria-hidden /> : <Volume2 className="h-5 w-5" aria-hidden />}
      </button>
      <button
        type="button"
        onClick={onToggleMic}
        disabled={micBlocked}
        title={micBlocked ? "Micro đang bị chặn. Bạn có thể nhập tin nhắn." : undefined}
        aria-label={micEnabled ? "Tắt micro" : "Bật micro"}
        className={`grid h-14 w-14 place-items-center rounded-full text-white disabled:opacity-40 ${
          micEnabled ? "bg-teal-600" : "bg-slate-500"
        }`}
      >
        {micEnabled ? <Mic className="h-6 w-6" aria-hidden /> : <MicOff className="h-6 w-6" aria-hidden />}
      </button>
      <button
        type="button"
        onClick={onEnd}
        aria-label="Kết thúc cuộc gọi"
        className="grid h-12 w-12 place-items-center rounded-full bg-rose-600 text-white"
      >
        <PhoneOff className="h-5 w-5" aria-hidden />
      </button>
    </div>
  );
}
