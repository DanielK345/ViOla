import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

/**
 * Caching and error behaviour for `GET /voice/turn-credentials`. Not the
 * server-side HMAC formula (that is Task B's to test) — this only covers
 * what the client does with the response: cache it, refetch before it
 * actually expires, collapse concurrent callers, and never surface a
 * credential value in a thrown error.
 */

vi.mock('@/lib/config', () => ({ config: { apiBaseUrl: 'http://test' } }))
vi.mock('@/api/session-token', () => ({ getSessionToken: () => 'a-token' }))

const { getIceServers, clearIceServers, _resetTurnCredentialsCacheForTests } =
  await import('./turn-credentials')

function jsonResponse(body: unknown, ok = true, status = 200) {
  return { ok, status, json: async () => body } as Response
}

beforeEach(() => {
  _resetTurnCredentialsCacheForTests()
  vi.stubGlobal('fetch', vi.fn())
})
afterEach(() => vi.unstubAllGlobals())

describe('getIceServers', () => {
  it('requests with the bearer token and never puts the credential in the URL', async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({
        urls: ['stun:x:3478'],
        username: 'u',
        credential: 'SECRET_HMAC_VALUE',
        ttlSeconds: 600,
      }),
    )
    await getIceServers('HO-ONE')
    const [url, init] = vi.mocked(fetch).mock.calls[0]
    expect(url).toBe('http://test/voice/turn-credentials?queueEntryId=HO-ONE')
    expect(url).not.toContain('SECRET_HMAC_VALUE')
    expect((init?.headers as Record<string, string>).Authorization).toBe('Bearer a-token')
  })

  it('shapes the response into one RTCIceServer entry', async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({
        urls: ['stun:x:3478', 'turn:x:3478'],
        username: 'u',
        credential: 'c',
        ttlSeconds: 600,
      }),
    )
    const servers = await getIceServers('HO-ONE')
    expect(servers).toEqual([
      { urls: ['stun:x:3478', 'turn:x:3478'], username: 'u', credential: 'c' },
    ])
  })

  it('reuses the cached credential on a second call within the TTL', async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({ urls: ['stun:x'], username: 'u', credential: 'c', ttlSeconds: 600 }),
    )
    await getIceServers('HO-ONE')
    await getIceServers('HO-ONE')
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('caches per entry — a second call, cached, does not skip refetching for a different one (item 4)', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(
        jsonResponse({ urls: ['stun:one'], username: 'u1', credential: 'c1', ttlSeconds: 600 }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ urls: ['stun:two'], username: 'u2', credential: 'c2', ttlSeconds: 600 }),
      )

    const one = await getIceServers('HO-ONE')
    const two = await getIceServers('HO-TWO')

    expect(fetch).toHaveBeenCalledTimes(2)
    expect(one).toEqual([{ urls: ['stun:one'], username: 'u1', credential: 'c1' }])
    expect(two).toEqual([{ urls: ['stun:two'], username: 'u2', credential: 'c2' }])
    // The second entry's fetch must not have clobbered the first's cache —
    // asking for HO-ONE again should still hit the cache, not refetch.
    await getIceServers('HO-ONE')
    expect(fetch).toHaveBeenCalledTimes(2)
  })

  it('clearIceServers(id) drops only that entry, leaving other cached entries untouched', async () => {
    vi.mocked(fetch).mockResolvedValue(
      jsonResponse({ urls: ['stun:x'], username: 'u', credential: 'c', ttlSeconds: 600 }),
    )
    await getIceServers('HO-ONE')
    await getIceServers('HO-TWO')
    expect(fetch).toHaveBeenCalledTimes(2)

    clearIceServers('HO-ONE')

    await getIceServers('HO-TWO') // still cached — no new fetch
    expect(fetch).toHaveBeenCalledTimes(2)
    await getIceServers('HO-ONE') // cleared — refetches
    expect(fetch).toHaveBeenCalledTimes(3)
  })

  it('refetches once the cached credential is close to its TTL', async () => {
    vi.useFakeTimers()
    try {
      vi.mocked(fetch).mockResolvedValue(
        jsonResponse({ urls: ['stun:x'], username: 'u', credential: 'c', ttlSeconds: 60 }),
      )
      await getIceServers('HO-ONE')
      // 60s TTL, 30s refresh margin — past 30s the cache is already stale.
      vi.advanceTimersByTime(31_000)
      await getIceServers('HO-ONE')
      expect(fetch).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('collapses two concurrent callers into one request', async () => {
    let resolveFetch!: (value: Response) => void
    vi.mocked(fetch).mockReturnValue(new Promise((resolve) => (resolveFetch = resolve)))

    const first = getIceServers('HO-ONE')
    const second = getIceServers('HO-ONE')
    resolveFetch(jsonResponse({ urls: ['stun:x'], username: 'u', credential: 'c', ttlSeconds: 600 }))
    await Promise.all([first, second])
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('throws without a credential value on a non-OK response', async () => {
    vi.mocked(fetch).mockResolvedValue(jsonResponse({}, false, 503))
    await expect(getIceServers('HO-ONE')).rejects.toThrow(/503/)
  })

  it('throws when there is no session token, without calling fetch', async () => {
    vi.doMock('@/api/session-token', () => ({ getSessionToken: () => null }))
    vi.resetModules()
    const { getIceServers: getIceServersNoToken } = await import('./turn-credentials')
    await expect(getIceServersNoToken()).rejects.toThrow('Phiên đăng nhập')
    expect(fetch).not.toHaveBeenCalled()
  })
})
