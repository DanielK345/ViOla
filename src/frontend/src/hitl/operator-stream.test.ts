import { afterEach, describe, expect, it, vi } from 'vitest'

import { openOperatorStream } from './operator-stream'

vi.mock('@/lib/config', () => ({ config: { apiBaseUrl: '/api/v1' } }))

afterEach(() => vi.unstubAllGlobals())

describe('openOperatorStream', () => {
  it('attaches the bearer token and parses P-160 SSE snapshots and updates', async () => {
    const encoder = new TextEncoder()
    const responseBody = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('event: snapshot\r'))
        controller.enqueue(encoder.encode('\ndata: {"entries":[{"handoff_id":"h1"}]}\r\n\r\n'))
        controller.enqueue(encoder.encode('event: queue.updated\ndata: {"entry":{"handoff_id":"h2"}}\n\n'))
        controller.close()
      },
    })
    const fetchMock = vi.fn(async () => new Response(responseBody, { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const events: unknown[] = []
    let opened = false
    const closed = new Promise<number>((resolve) => {
      openOperatorStream('secret-token', {
        onOpen: () => { opened = true },
        onEvent: (event) => events.push(event),
        onClose: resolve,
      })
    })
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]

    expect(url).toBe('/api/v1/hitl/stream')
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer secret-token')
    expect(await closed).toBe(1000)
    expect(opened).toBe(true)
    expect(events).toEqual([
      { type: 'snapshot', entries: [{ handoff_id: 'h1' }] },
      { type: 'queue.updated', entry: { handoff_id: 'h2' } },
    ])
  })
})
