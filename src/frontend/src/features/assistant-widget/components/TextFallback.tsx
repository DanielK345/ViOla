import { Send } from "lucide-react";
import { useState } from "react";

type Props = {
  /** Resolves with an error code when the worker refused or the call failed. */
  onSend: (text: string) => Promise<{ ok: boolean; error?: string }>;
  micBlocked: boolean;
  disabled?: boolean;
};

const ERRORS: Record<string, string> = {
  AGENT_UNAVAILABLE: "Tổng đài chưa sẵn sàng. Bạn vui lòng thử lại sau giây lát.",
  RPC_FAILED: "Không gửi được tin nhắn. Bạn vui lòng thử lại.",
  BAD_RESPONSE: "Không gửi được tin nhắn. Bạn vui lòng thử lại.",
  TEXT_TOO_LONG: "Tin nhắn quá dài (tối đa 500 ký tự).",
  FORBIDDEN: "Bạn không có quyền điều khiển cuộc gọi này.",
};

/** Typed input. It is the main control when the microphone is blocked, and a fallback when speech is noisy. */
export function TextFallback({ onSend, micBlocked, disabled }: Props) {
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    const text = draft.trim();
    if (!text || pending || disabled) return;
    setPending(true);
    setError(null);
    const result = await onSend(text);
    setPending(false);
    if (result.ok) setDraft((current) => (current === text ? "" : current));
    else setError(ERRORS[result.error ?? ""] ?? "Tổng đài chưa hiểu yêu cầu này. Bạn thử diễn đạt lại nhé.");
  }

  return (
    <div className="space-y-2">
      {micBlocked ? (
        <p role="status" className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">
          Micro đang bị chặn hoặc không có. Bạn vẫn đặt xe được bằng cách nhập tin nhắn bên dưới.
        </p>
      ) : null}
      <div className="flex gap-2">
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") void submit();
          }}
          placeholder={micBlocked ? "Nhập yêu cầu đặt xe của bạn" : "Hoặc gõ nếu nói không tiện"}
          aria-label="Nhập tin nhắn"
          disabled={disabled}
          maxLength={500}
          className="min-w-0 flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
        />
        <button
          type="button"
          onClick={() => void submit()}
          disabled={!draft.trim() || pending || disabled}
          aria-label="Gửi tin nhắn"
          className="grid h-10 w-10 place-items-center rounded-xl bg-teal-600 text-white disabled:opacity-40"
        >
          <Send className="h-4 w-4" aria-hidden />
        </button>
      </div>
      {error ? (
        <p role="alert" className="text-xs text-amber-800">
          {error} Nội dung bạn gõ vẫn được giữ lại.
        </p>
      ) : null}
    </div>
  );
}
