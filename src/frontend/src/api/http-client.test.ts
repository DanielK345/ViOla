import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from './contracts'
import { createHttpApiClient } from './http-client'
import type { AddressSlot } from '@/lib/types'

function confirmedSlot(id: string): AddressSlot {
  const candidate = {
    id: `nominatim:${id}`,
    displayAddress: `Địa chỉ ${id}`,
    city: 'Hà Nội',
    lat: 21,
    lng: 105,
    confidence: 0.9,
    provider: 'nominatim',
    providerPlaceId: id,
    formattedAddress: `Địa chỉ ${id}, Hà Nội`,
    types: ['address'],
  }
  return { raw: 'raw', candidates: [candidate], selected: candidate, confirmed: true }
}

/**
 * The gateway rejects every unauthenticated request with 401, so a client that
 * forgets to attach the bearer token fails on the first real call. These pin
 * the header, not the transport.
 */

/** A fresh `Response` per call — a body may only be read once. */
function stubFetch(make: () => Response = () => new Response('[]', { status: 200 })) {
  const fetchMock = vi.fn(async () => make())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function headersOf(fetchMock: ReturnType<typeof stubFetch>): Headers {
  return (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].headers as Headers
}

afterEach(() => vi.unstubAllGlobals())

describe('createHttpApiClient', () => {
  it('sends the bearer token on authenticated calls', async () => {
    const fetchMock = stubFetch()
    const client = createHttpApiClient({
      baseUrl: 'http://localhost:8000',
      getToken: () => 'a-session-token',
    })

    await client.listVehicles()

    expect(headersOf(fetchMock).get('Authorization')).toBe('Bearer a-session-token')
  })

  it('reads the token per request, so signing out takes effect immediately', async () => {
    let token: string | null = 'first'
    const fetchMock = stubFetch()
    const client = createHttpApiClient({
      baseUrl: 'http://localhost:8000',
      getToken: () => token,
    })

    await client.listVehicles()
    token = null
    await client.listVehicles()

    const second = (fetchMock.mock.calls[1] as unknown as [string, RequestInit])[1]
      .headers as Headers
    expect(headersOf(fetchMock).get('Authorization')).toBe('Bearer first')
    expect(second.get('Authorization')).toBeNull()
  })

  it('omits the header entirely when there is no session', async () => {
    const fetchMock = stubFetch()
    await createHttpApiClient({ baseUrl: 'http://localhost:8000' }).listVehicles()
    expect(headersOf(fetchMock).has('Authorization')).toBe(false)
  })

  it('forwards the idempotency key on booking', async () => {
    const responses = [
      { session_id: 'session-1' },
      { place_id: 'pickup-place' },
      { place_id: 'destination-place' },
      {
        quote_id: 'quote-1', fare_amount: 40000,
        route_snapshot: { distance_meters: 3000, duration_seconds: 600 },
        pricing_snapshot: { vehicle_type: 'sedan4' },
      },
      { booking_id: 'booking-1' },
    ]
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(responses.shift()), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const client = createHttpApiClient({
      baseUrl: 'http://localhost:8000',
      getToken: () => 't',
    })

    await client.createConversationSession()
    await client.createBooking(
      {
        callId: 'CA-1',
        customerPhoneMasked: '0901***567',
        pickup: confirmedSlot('a'),
        destination: confirmedSlot('b'),
        vehicleId: 'sedan4',
        bookedBy: 'ai',
      },
      'CA-1:a:b:sedan4',
    )

    const bookingRequest = fetchMock.mock.calls.at(-1) as unknown as [string, RequestInit]
    expect(new Headers(bookingRequest[1].headers).get('Idempotency-Key')).toBe('CA-1:a:b:sedan4')
  })

  it('does not create a customer handoff booking under the operator session', async () => {
    const fetchMock = stubFetch()
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000', getToken: () => 'operator-token' })

    await expect(client.createBooking(
      {
        callId: 'CA-1',
        customerPhoneMasked: '0901***567',
        pickup: confirmedSlot('a'),
        destination: confirmedSlot('b'),
        vehicleId: 'sedan4',
        bookedBy: 'operator',
      },
      'CA-1:a:b:sedan4',
    )).rejects.toMatchObject({ code: 'UNAVAILABLE' })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('keeps the handoff request inside the backend limits even for an empty or huge summary', async () => {
    const bodies: Record<string, unknown>[] = []
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body ?? '{}')))
      return new Response(JSON.stringify({ session_id: 's-1', handoff_id: 'h-1', status: 'pending' }), { status: 200 })
    }))
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000', getToken: () => 'token' })
    await client.createConversationSession('WEB_VOICE')

    for (const summary of ['', '   ', 'x'.repeat(5_000)]) {
      await client.requestHandoff({ reason: 'CUSTOMER_REQUESTED', summary } as never).catch(() => undefined)
    }

    const sent = bodies.slice(1)
    expect(sent).toHaveLength(3)
    for (const item of sent) {
      expect(String(item.reason).length).toBeGreaterThan(0)
      expect(String(item.reason).length).toBeLessThanOrEqual(500)
      expect(String(item.summary).length).toBeGreaterThan(0)
      expect(String(item.summary).length).toBeLessThanOrEqual(4_000)
    }
  })

  it('finishes a server two-factor login challenge', async () => {
    const responses = [
      new Response(JSON.stringify({ requires_2fa: true, pending_token: 'pending-1' }), { status: 200 }),
      new Response(JSON.stringify({
        user_id: 'user-1', full_name: 'Operator', phone: '0900000000', role: 'OPERATOR',
        access_token: 'access-1', session_id: 'session-1',
      }), { status: 200 }),
    ]
    const fetchMock = vi.fn(async () => responses.shift()!)
    vi.stubGlobal('fetch', fetchMock)
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000' })

    const challenge = await client.loginOperator('0900000000', 'password')
    expect(challenge).toEqual({ twoFactorRequired: true, pendingToken: 'pending-1' })
    const user = await client.verifyTwoFactorLogin('pending-1', '123456')
    expect(user.token).toBe('access-1')
    const [url, init] = fetchMock.mock.calls[1] as unknown as [string, RequestInit]
    expect(url).toBe('http://localhost:8000/api/v1/auth/2fa/verify-login')
    expect(init.body).toBe(JSON.stringify({ pending_token: 'pending-1', code: '123456' }))
  })

  it('maps a 401 to UNAUTHORIZED so the UI can prompt a re-login', async () => {
    stubFetch(() => new Response('Phiên đăng nhập không hợp lệ.', { status: 401 }))
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000' })

    await expect(client.listVehicles()).rejects.toMatchObject({
      name: 'ApiError',
      code: 'UNAUTHORIZED',
    })
  })

  it('extracts the operator-safe message from structured handoff errors', async () => {
    stubFetch(() => new Response(JSON.stringify({ detail: { msg: 'Cuộc gọi đã được nhận.', error: 'ALREADY_ACCEPTED' } }), { status: 409 }))
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000' })

    await expect(client.listVehicles()).rejects.toMatchObject({
      code: 'CONFLICT',
      message: 'Cuộc gọi đã được nhận.',
    })
  })

  it('maps a transport failure to UNAVAILABLE', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('network down')
      }),
    )
    const client = createHttpApiClient({ baseUrl: 'http://localhost:8000' })

    await expect(client.listVehicles()).rejects.toBeInstanceOf(ApiError)
  })
})
