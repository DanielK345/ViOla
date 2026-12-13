/**
 * Server-sent events over `fetch`. EventSource cannot send an Authorization header, and putting the
 * operator's token in a query string would leak it into logs, so the stream is read by hand.
 */

export type SseMessage = { event: string; data: string };

/** Incremental parser: feed it decoded text in any chunking and it returns the messages completed so far. */
export class SseParser {
  private buffer = "";

  push(chunk: string): SseMessage[] {
    this.buffer += chunk.replace(/\r\n?/g, "\n");
    const messages: SseMessage[] = [];
    let boundary = this.buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = this.buffer.slice(0, boundary);
      this.buffer = this.buffer.slice(boundary + 2);
      const message = parseBlock(block);
      if (message) messages.push(message);
      boundary = this.buffer.indexOf("\n\n");
    }
    return messages;
  }
}

function parseBlock(block: string): SseMessage | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue; // heartbeat or comment
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  return data.length ? { event, data: data.join("\n") } : null;
}

export type StreamOptions = {
  url: string;
  headers: Record<string, string>;
  signal: AbortSignal;
  onMessage: (message: SseMessage) => void;
  fetchImpl?: typeof fetch;
};

export class StreamHttpError extends Error {
  status: number;
  constructor(status: number) {
    super(`Stream request failed with status ${status}`);
    this.name = "StreamHttpError";
    this.status = status;
  }
}

/** Resolves when the server closes the stream; rejects on a network error or a non-2xx response. */
export async function readEventStream({ url, headers, signal, onMessage, fetchImpl = fetch }: StreamOptions): Promise<void> {
  const response = await fetchImpl(url, { headers: { Accept: "text/event-stream", ...headers }, signal });
  if (!response.ok || !response.body) throw new StreamHttpError(response.status);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    for (const message of parser.push(decoder.decode(value, { stream: true }))) onMessage(message);
  }
}
