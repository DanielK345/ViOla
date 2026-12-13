import { config } from '@/lib/config'

export type OperatorStreamEvent =
  | { type: 'snapshot'; entries: unknown[] }
  | { type: 'queue.updated'; entry: unknown }
  | { type: 'presence' }

export interface OperatorStreamHandlers {
  onOpen(): void
  onEvent(event: OperatorStreamEvent): void
  onClose(code: number): void
}

export interface OperatorStream {
  close(): void
}

const CLOSE_UNAUTHORIZED = 4401

function streamUrl(): string {
  const base = config.apiBaseUrl.replace(/\/$/, '')
  const apiBase = base.endsWith('/api/v1') ? base : `${base}/api/v1`
  return `${apiBase}/hitl/stream`
}

function parseBlock(block: string): OperatorStreamEvent | null {
  let event = ''
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  if (!event || data.length === 0) return null
  try {
    const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
    if (event === 'snapshot' && Array.isArray(payload.entries)) {
      return { type: 'snapshot', entries: payload.entries }
    }
    if (event === 'queue.updated' && payload.entry) {
      return { type: 'queue.updated', entry: payload.entry }
    }
    if (event === 'presence') return { type: 'presence' }
  } catch {
    // Ignore malformed frames; the next snapshot can resynchronise the queue.
  }
  return null
}

/** Authenticated Fetch-based SSE client. Native EventSource cannot set Bearer. */
export function openOperatorStream(token: string, handlers: OperatorStreamHandlers): OperatorStream {
  const controller = new AbortController()
  let closed = false

  void (async () => {
    let closeCode = 1000
    try {
      const response = await fetch(streamUrl(), {
        headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
        cache: 'no-store',
        signal: controller.signal,
      })
      if (!response.ok) {
        closeCode = response.status === 401 || response.status === 403 ? CLOSE_UNAUTHORIZED : 1006
        return
      }
      if (!response.body) {
        closeCode = 1006
        return
      }

      handlers.onOpen()
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      while (!closed) {
        const { value, done } = await reader.read()
        if (done) break
        buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n')
        let boundary = buffer.indexOf('\n\n')
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary)
          buffer = buffer.slice(boundary + 2)
          const event = parseBlock(block)
          if (event) handlers.onEvent(event)
          boundary = buffer.indexOf('\n\n')
        }
      }
    } catch {
      if (!closed) closeCode = 1006
    } finally {
      if (!closed) handlers.onClose(closeCode)
    }
  })()

  return {
    close() {
      if (closed) return
      closed = true
      controller.abort()
    },
  }
}
