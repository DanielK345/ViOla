import { useEffect, useRef } from 'react';

import { TRANSCRIPT_ROLE_LABEL } from '@/lib/labels';
import type { TranscriptEntry } from '@/lib/types';

/**
 * The live human-chat thread, shared by the customer screen and the operator
 * console — same bubbles, same ordering rule (`at`, already chronological on
 * both `call.transcript` and `useOperatorChat().entries`), same "no more
 * sending" state once closed. One component so the two sides cannot drift
 * into disagreeing about whose message a bubble belongs to.
 *
 * Presentational only: sending is the caller's `<form>`, this only renders
 * what has arrived. Deliberately does not filter by role — a caller passes
 * exactly the entries it wants shown (see `customer-console.tsx`, which keeps
 * this to `customer`/`operator` turns so it reads as one continuous chat
 * rather than replaying the AI's own turns twice).
 */
export function LiveChatPanel({
  entries,
  closed,
  emptyHint,
}: {
  entries: TranscriptEntry[];
  closed: boolean;
  emptyHint?: string;
}) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' });
  }, [entries.length]);

  return (
    <div
      className="flex max-h-[220px] flex-col gap-1.5 overflow-y-auto rounded-xl border border-[#d3e9e9] bg-[#f8fdfd] p-2.5"
      aria-live="polite"
      aria-label="Trò chuyện trực tiếp với tổng đài viên"
    >
      {entries.length === 0 && (
        <p className="py-2 text-center text-[11px] text-[#456669]">
          {emptyHint ?? 'Chưa có tin nhắn nào.'}
        </p>
      )}
      {entries.map((entry) => {
        const isCustomer = entry.role === 'customer';
        return (
          <div key={entry.id} className={`flex ${isCustomer ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`max-w-[85%] rounded-xl px-2.5 py-1.5 text-[12px] leading-relaxed ${
                isCustomer
                  ? 'bg-[#1f7e7e] text-white'
                  : 'border border-[#d3e9e9] bg-white text-[#08383a]'
              }`}
            >
              <p
                className={`mb-0.5 text-[10px] font-bold uppercase tracking-wide ${
                  isCustomer ? 'text-white/75' : 'text-[#456669]'
                }`}
              >
                {TRANSCRIPT_ROLE_LABEL[entry.role] ?? entry.role}
              </p>
              {entry.text}
            </div>
          </div>
        );
      })}
      {closed && (
        <p className="pt-1 text-center text-[11px] font-semibold text-[#456669]">
          Cuộc trò chuyện đã kết thúc.
        </p>
      )}
      <div ref={endRef} />
    </div>
  );
}
