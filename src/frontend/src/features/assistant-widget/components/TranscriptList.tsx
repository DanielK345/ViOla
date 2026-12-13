import { useEffect, useRef } from "react";
import type { TranscriptItem } from "../lib/transcript";

export function TranscriptList({ items }: { items: TranscriptItem[] }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [items.length]);

  return (
    <div className="max-h-48 min-h-0 space-y-2 overflow-y-auto rounded-2xl bg-slate-50 p-3" role="log" aria-label="Hội thoại">
      {items.length === 0 ? (
        <p className="text-center text-sm text-slate-400">Hội thoại sẽ xuất hiện tại đây.</p>
      ) : (
        items.map((item) => (
          <div key={item.id} className={`flex ${item.isUser ? "justify-end" : "justify-start"}`}>
            <p
              className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
                item.isUser ? "bg-teal-600 text-white" : "bg-white text-slate-700 shadow-sm"
              }`}
            >
              {item.text}
            </p>
          </div>
        ))
      )}
      <div ref={end} />
    </div>
  );
}
