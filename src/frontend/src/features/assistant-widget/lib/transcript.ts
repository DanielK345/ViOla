export type TranscriptItem = { id: string; text: string; isUser: boolean };

type RawMessage = {
  id: string;
  message: string;
  type?: string;
  from?: { identity?: string } | null;
};

/** Normalise LiveKit session messages into rows. A row is the customer's if it is a user transcript or sent by us. */
export function transcriptRows(messages: readonly RawMessage[], localIdentity: string): TranscriptItem[] {
  return messages
    .filter((item) => item.message.trim().length > 0)
    .map((item) => ({
      id: item.id,
      text: item.message,
      isUser: item.type === "userTranscript" || item.from?.identity === localIdentity,
    }));
}
