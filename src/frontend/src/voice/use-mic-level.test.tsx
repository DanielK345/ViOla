// @vitest-environment jsdom

/**
 * Starting the microphone.
 *
 * The bug worth pinning: `start` guarded on `streamRef`, which is only set
 * *after* `getUserMedia` resolves. Two callers both walked through that window
 * and each built its own capture graph, so every chunk of speech was sent
 * twice, interleaved. A measured call streamed 50.3 s of audio in 25.7 s and
 * took six seconds to get a first hypothesis out of the mess.
 *
 * React double-invokes effects in development, so two callers was the normal
 * case rather than a rare race.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, renderHook } from '@testing-library/react'

import { useMicLevel } from './use-mic-level'

const processors: FakeProcessor[] = []
let resolveStream: ((stream: unknown) => void) | null = null
let getUserMedia: ReturnType<typeof vi.fn>
const stoppedTracks: string[] = []

class FakeProcessor {
  onaudioprocess: ((event: unknown) => void) | null = null
  constructor() {
    processors.push(this)
  }
  connect() {}
  disconnect() {}
}

function fakeStream(id: string) {
  return {
    id,
    getTracks: () => [{ stop: () => stoppedTracks.push(id) }],
    getAudioTracks: () => [{ enabled: true }],
  }
}

class FakeAudioContext {
  sampleRate = 48_000
  destination = {}
  createMediaStreamSource() {
    return { connect() {} }
  }
  createAnalyser() {
    return { fftSize: 0, frequencyBinCount: 8, getByteTimeDomainData() {}, connect() {} }
  }
  createScriptProcessor() {
    return new FakeProcessor()
  }
  createGain() {
    return { gain: { value: 1 }, connect() {}, disconnect() {} }
  }
  close() {
    return Promise.resolve()
  }
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  processors.length = 0
  stoppedTracks.length = 0
  resolveStream = null
  getUserMedia = vi.fn(
    () =>
      new Promise((resolve) => {
        resolveStream = resolve
      }),
  )
  vi.stubGlobal('AudioContext', FakeAudioContext)
  vi.stubGlobal('requestAnimationFrame', () => 0)
  vi.stubGlobal('cancelAnimationFrame', () => {})
  Object.defineProperty(globalThis.navigator, 'mediaDevices', {
    value: { getUserMedia },
    configurable: true,
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('useMicLevel', () => {
  it('builds one capture graph when started twice at once', async () => {
    // Exactly what React does in development: the effect runs, is torn down,
    // and runs again, with the device request still in flight.
    const { result } = renderHook(() => useMicLevel(() => {}))

    await act(async () => {
      void result.current.start()
      void result.current.start()
      await Promise.resolve()
    })

    expect(getUserMedia).toHaveBeenCalledTimes(1)

    await act(async () => {
      resolveStream?.(fakeStream('first'))
      await Promise.resolve()
    })

    expect(processors).toHaveLength(1)
  })

  it('does not start capturing after the call has already stopped', async () => {
    // Hanging up while the browser is still asking for the microphone. Without
    // a generation check the device arrives afterwards and quietly starts
    // streaming into a call that is over.
    const { result } = renderHook(() => useMicLevel(() => {}))

    await act(async () => {
      void result.current.start()
      await Promise.resolve()
    })

    act(() => result.current.stop())

    await act(async () => {
      resolveStream?.(fakeStream('late'))
      await Promise.resolve()
    })

    expect(processors).toHaveLength(0)
    expect(stoppedTracks).toContain('late')
  })

  it('can be started again after stopping mid-request', async () => {
    // A guard that outlives its attempt would block every later start.
    const { result } = renderHook(() => useMicLevel(() => {}))

    await act(async () => {
      void result.current.start()
      await Promise.resolve()
    })
    act(() => result.current.stop())

    await act(async () => {
      void result.current.start()
      await Promise.resolve()
    })

    expect(getUserMedia).toHaveBeenCalledTimes(2)
  })
})
