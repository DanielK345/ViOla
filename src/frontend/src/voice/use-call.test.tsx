// @vitest-environment jsdom

/**
 * What the customer is told when a service behind the call fails.
 *
 * The gateway sends an `error` frame for every provider outage it survives:
 * the address service, the fare service, recognition, speech. This handler
 * showed only `recoverable: false` — which is close to none of them — so all
 * of those arrived and were dropped on the floor.
 *
 * The call does survive a recoverable error, but surviving is not the same as
 * being unaffected: the customer is being transferred to a human, or hearing
 * nothing at all, and had no way to tell that apart from the app having
 * frozen. ViOla says most of these out loud as well; the banner is the only
 * channel left for the one case where it cannot, which is TTS itself failing.
 */

import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ServerEvent } from './call-socket'

const sendSpy = vi.fn()
let emit: ((event: ServerEvent) => void) | null = null

vi.mock('./call-socket', () => ({
  openCallSocket: (_token: string, handlers: { onEvent: (event: ServerEvent) => void }) => {
    emit = handlers.onEvent
    return { send: sendSpy, close: vi.fn() }
  },
}))

vi.mock('@/api/session-token', () => ({ getSessionToken: () => 'test-token' }))

vi.mock('@/api', () => ({
  api: () => ({ listVehicles: () => Promise.resolve([]) }),
}))

const { useSocketCall: useCall } = await import('./use-call-socket')

function errorFrame(message: string, recoverable: boolean): ServerEvent {
  return { type: 'error', code: 'UNAVAILABLE', message, recoverable } as ServerEvent
}

const player = {
  prepare: vi.fn(),
  begin: vi.fn(),
  enqueue: vi.fn(),
  end: vi.fn(),
  cancel: vi.fn(),
  stop: vi.fn(),
  dispose: vi.fn(),
  isPlaying: vi.fn(() => false),
  describe: () => ({ contextRate: 24_000, streamRate: 24_000, resampling: false }),
}

vi.mock('./pcm-player', () => ({ createPcmStreamPlayer: () => player }))

async function openCall() {
  const view = renderHook(() => useCall())
  await act(async () => {
    await view.result.current.start()
  })
  return view
}

describe('a server error frame', () => {
  beforeEach(() => {
    emit = null
    sendSpy.mockClear()
  })

  it('shows a recoverable failure instead of swallowing it', async () => {
    const view = await openCall()

    act(() => emit?.(errorFrame('Dịch vụ đọc giọng nói bị gián đoạn.', true)))

    expect(view.result.current.serviceError).toBe('Dịch vụ đọc giọng nói bị gián đoạn.')
  })

  it('does not present a recoverable failure as a lost connection', async () => {
    // The two have different alerts and different meanings. A recoverable
    // error leaves the call alive, so it must not take over the screen the way
    // a dropped socket does.
    const view = await openCall()

    act(() => emit?.(errorFrame('Dịch vụ nhận dạng giọng nói bị gián đoạn.', true)))

    expect(view.result.current.connectionError).toBeNull()
  })

  it('still treats an unrecoverable failure as a lost connection', async () => {
    const view = await openCall()

    act(() => emit?.(errorFrame('Phiên gọi đã đóng.', false)))

    expect(view.result.current.connectionError).toBe('Phiên gọi đã đóng.')
    expect(view.result.current.serviceError).toBeNull()
  })

  it('can be dismissed', async () => {
    const view = await openCall()
    act(() => emit?.(errorFrame('Dịch vụ tìm địa chỉ không phản hồi.', true)))

    act(() => view.result.current.dismissServiceError())

    expect(view.result.current.serviceError).toBeNull()
  })

  it('clears once the customer acts, rather than lingering over a live call', async () => {
    // If the service is still down the server sends the frame again on the
    // next attempt, so nothing is lost by clearing it here — while a banner
    // left over from an outage that has since recovered is simply wrong.
    const view = await openCall()
    act(() => emit?.(errorFrame('Dịch vụ tìm địa chỉ không phản hồi.', true)))

    await act(async () => {
      await view.result.current.confirmSlot('pickup')
    })

    expect(view.result.current.serviceError).toBeNull()
  })
})

describe('a cut turn', () => {
  beforeEach(() => {
    emit = null
    sendSpy.mockClear()
    player.end.mockClear()
    player.cancel.mockClear()
  })

  /**
   * The gateway reports which side is speaking; only `server` puts audio
   * through the PCM player at all, so these cases have to say so.
   */
  async function speaking() {
    const view = await openCall()
    act(() =>
      emit?.({
        type: 'session.accepted',
        callId: 'CA-1',
        resumed: false,
        sttProvider: 'fake',
        ttsMode: 'server',
      } as ServerEvent),
    )
    act(() =>
      emit?.({ type: 'tts.start', cancellationId: 't1', sampleRate: 24_000 } as ServerEvent),
    )
    return view
  }

  /*
   * Barge-in ends on the wire exactly like a finished sentence — one
   * `tts.end`, told apart only by `cancelled`. The client ignored that flag
   * and called `end()` for both, and `end()` keeps the tail: it flushes what
   * is left and lets everything already scheduled play out. With
   * `TTS_STREAM_AUDIO` the browser sits seconds ahead of the playhead, so a
   * customer who interrupted went on being talked over for that long.
   */
  it('drops the audio still queued when the server says it was cancelled', async () => {
    const view = await speaking()

    act(() => emit?.({ type: 'tts.end', cancellationId: 't1', cancelled: true } as ServerEvent))

    expect(player.cancel).toHaveBeenCalledWith('t1')
    expect(player.end).not.toHaveBeenCalled()
    expect(view.result.current.speaking).toBe(false)
  })

  it('lets a finished sentence play out', async () => {
    await speaking()

    act(() => emit?.({ type: 'tts.end', cancellationId: 't1', cancelled: false } as ServerEvent))

    expect(player.end).toHaveBeenCalledWith('t1')
    expect(player.cancel).not.toHaveBeenCalled()
  })
})

describe('bargeIn', () => {
  beforeEach(() => {
    emit = null
    sendSpy.mockClear()
    player.stop.mockClear()
    player.isPlaying.mockReturnValue(false)
  })

  it('cuts audio the server has already finished sending', async () => {
    /*
     * The window that made barge-in look broken. `tts.end` clears the
     * cancellation id, but with TTS_STREAM_AUDIO the browser is still seconds
     * behind — so this returned early for most of every reply, and the
     * customer talked over a ViOla that would not stop.
     */
    const view = await openCall()
    player.isPlaying.mockReturnValue(true)

    act(() => view.result.current.bargeIn())

    expect(player.stop).toHaveBeenCalled()
    expect(view.result.current.bargedIn).toBe(true)
  })

  it('does nothing when the speaker is silent', async () => {
    // Otherwise every noise in the room flashes «đã ngắt lời» at a customer
    // who interrupted nothing.
    const view = await openCall()

    act(() => view.result.current.bargeIn())

    expect(player.stop).not.toHaveBeenCalled()
    expect(view.result.current.bargedIn).toBe(false)
  })
})
