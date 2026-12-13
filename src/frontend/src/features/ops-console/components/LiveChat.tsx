import { useChat } from "@livekit/components-react";
import { useState, type FormEvent } from "react";

/** Text chat with the customer in the call's room. Messages travel on LiveKit's own chat topic. */
export function LiveChat() {
  const { chatMessages, send, isSending } = useChat();
  const [draft, setDraft] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    await send(text);
  };

  return (
    <section aria-label="Trò chuyện với khách" className="flex flex-col gap-2 rounded-2xl bg-white p-4 shadow-sm dark:bg-slate-950">
      <ul className="max-h-48 space-y-1 overflow-y-auto text-sm">
        {chatMessages.map((message) => (
          <li key={`${message.timestamp}-${message.message}`}>
            <span className="font-semibold text-slate-500">{message.from?.isLocal ? "Bạn" : message.from?.name || "Khách"}: </span>
            {message.message}
          </li>
        ))}
      </ul>
      <form onSubmit={(event) => void submit(event)} className="flex gap-2">
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          aria-label="Tin nhắn"
          className="min-w-0 flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm dark:border-white/10 dark:bg-transparent"
        />
        <button type="submit" disabled={isSending || !draft.trim()} className="rounded-xl bg-[#00A99D] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
          Gửi
        </button>
      </form>
    </section>
  );
}
