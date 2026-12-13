import { describe, expect, it } from "vitest";
import { readEventStream, SseParser, StreamHttpError } from "../lib/sse";

describe("SseParser", () => {
  it("returns a message only once its blank line has arrived, however the text is chunked", () => {
    const parser = new SseParser();
    expect(parser.push('event: snapshot\ndata: {"a"')).toEqual([]);
    expect(parser.push(":1}\n")).toEqual([]);
    expect(parser.push("\n")).toEqual([{ event: "snapshot", data: '{"a":1}' }]);
  });

  it("ignores heartbeat comments and handles CRLF and several messages in one chunk", () => {
    const parser = new SseParser();
    const out = parser.push(": ping\r\n\r\nevent: presence\r\ndata: {}\r\n\r\nevent: queue.updated\ndata: {\"entry\":1}\n\n");
    expect(out).toEqual([
      { event: "presence", data: "{}" },
      { event: "queue.updated", data: '{"entry":1}' },
    ]);
  });

  it("joins multi-line data and defaults the event name", () => {
    expect(new SseParser().push("data: a\ndata: b\n\n")).toEqual([{ event: "message", data: "a\nb" }]);
  });
});

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

describe("readEventStream", () => {
  it("sends the auth header and delivers messages split across reads", async () => {
    const seen: string[] = [];
    let sentHeaders: HeadersInit | undefined;
    const fetchImpl = (async (_url: string, init?: RequestInit) => {
      sentHeaders = init?.headers;
      return new Response(streamOf("event: snapshot\nda", 'ta: {"x":1}\n\n'), { status: 200 });
    }) as unknown as typeof fetch;

    await readEventStream({
      url: "/s",
      headers: { Authorization: "Bearer t" },
      signal: new AbortController().signal,
      onMessage: (m) => seen.push(`${m.event}:${m.data}`),
      fetchImpl,
    });

    expect(seen).toEqual(['snapshot:{"x":1}']);
    expect(sentHeaders).toMatchObject({ Authorization: "Bearer t", Accept: "text/event-stream" });
  });

  it("rejects with the status so the caller can tell a sign-out from a network blip", async () => {
    const fetchImpl = (async () => new Response("no", { status: 401 })) as unknown as typeof fetch;
    await expect(
      readEventStream({ url: "/s", headers: {}, signal: new AbortController().signal, onMessage: () => {}, fetchImpl }),
    ).rejects.toMatchObject({ name: "StreamHttpError", status: 401 } satisfies Partial<StreamHttpError>);
  });
});
