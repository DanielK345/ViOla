import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createPcmStreamPlayer } from './pcm-player'

/**
 * Playback of Blaze's 24 kHz PCM.
 *
 * The properties that matter are the ones that make speech sound clean: no
 * per-buffer resampling, few seams, a cushion against main-thread stalls — and
 * barge-in that unschedules audio, since it has already been handed to the
 * device before the customer interrupts.
 */

const STREAM_RATE = 24_000
/** 100 ms at 24 kHz — one coalesced buffer's worth. */
const BUFFER_SAMPLES = 2_400

class FakeSource {
  buffer: { duration: number; length: number; getChannelData: (channel: number) => Float32Array } | null = null
  started: number | null = null
  stopped = false
  onended: (() => void) | null = null

  connect() {}
  disconnect() {}
  start(when: number) {
    this.started = when
  }
  stop() {
    if (this.stopped) throw new Error('already stopped')
    this.stopped = true
  }
}

class FakeAudioContext {
  static instances: FakeAudioContext[] = []
  static refuseCustomRate = false

  readonly sampleRate: number
  currentTime = 0
  state = 'running'
  destination = {}
  closed = false
  sources: FakeSource[] = []

  /** Browsers commonly hand back a suspended context; resume is async. */
  static startSuspended = false
  private resumers: (() => void)[] = []

  constructor(options?: { sampleRate?: number }) {
    if (options?.sampleRate && FakeAudioContext.refuseCustomRate) {
      throw new Error('unsupported sample rate')
    }
    // A device that ignores the hint reports its own rate.
    this.sampleRate = options?.sampleRate ?? 48_000
    if (FakeAudioContext.startSuspended) this.state = 'suspended'
    FakeAudioContext.instances.push(this)
  }

  /** Completes the pending `resume()`, as the device eventually would. */
  async settle(atTime: number) {
    this.currentTime = atTime
    this.state = 'running'
    const waiting = this.resumers
    this.resumers = []
    for (const resolve of waiting) resolve()
    await Promise.resolve()
    await Promise.resolve()
  }

  createBuffer(_channels: number, length: number, rate: number) {
    const data = new Float32Array(length)
    return { duration: length / rate, length, getChannelData: (_channel: number) => data }
  }

  createBufferSource() {
    const source = new FakeSource()
    this.sources.push(source)
    return source
  }

  async close() {
    this.closed = true
  }

  resume() {
    if (this.state === 'running') return Promise.resolve()
    return new Promise<void>((resolve) => this.resumers.push(resolve))
  }
}

function pcmFrame(samples: number[]): ArrayBuffer {
  const buffer = new ArrayBuffer(samples.length * 2)
  const view = new DataView(buffer)
  samples.forEach((value, index) => view.setInt16(index * 2, value, true))
  return buffer
}

/** One frame of `count` silent samples. */
function silence(count: number): ArrayBuffer {
  return new ArrayBuffer(count * 2)
}

beforeEach(() => {
  FakeAudioContext.instances = []
  FakeAudioContext.refuseCustomRate = false
  FakeAudioContext.startSuspended = false
  vi.stubGlobal('AudioContext', FakeAudioContext)
})
afterEach(() => vi.unstubAllGlobals())

function context(): FakeAudioContext {
  return FakeAudioContext.instances.at(-1)!
}

describe('createPcmStreamPlayer', () => {
  it('lets a finished utterance play out before the next one starts', () => {
    // The gateway says two things in a row on several paths — «đang tra địa
    // chỉ» and then the read-back that follows it. It queues them, but sent is
    // not heard: with TTS_STREAM_AUDIO the frames arrive far faster than they
    // play, so the first sentence is still scheduled ahead of the playhead
    // when the second begins. Stopping it there clipped the tail of every one
    // of those pairs.
    const player = createPcmStreamPlayer()
    player.begin('filler', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.end('filler')
    const scheduled = context().sources.length
    expect(scheduled).toBeGreaterThan(0)

    player.begin('read-back', STREAM_RATE)

    expect(context().sources.some((source) => source.stopped)).toBe(false)
  })

  it('queues the next utterance after the tail rather than over it', () => {
    const player = createPcmStreamPlayer()
    player.begin('filler', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.end('filler')
    const first = context().sources.at(-1)!
    const firstEnds = first.started! + first.buffer!.duration

    player.begin('read-back', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.end('read-back')

    const second = context().sources.at(-1)!
    expect(second).not.toBe(first)
    expect(second.started!).toBeGreaterThanOrEqual(firstEnds)
  })

  it('still cuts an utterance the server never finished', () => {
    // No `end` — this turn is being superseded, not followed. Barge-in and a
    // cancelled turn both land here, and both must stop.
    const player = createPcmStreamPlayer()
    player.begin('interrupted', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    const scheduled = context().sources.at(-1)!

    player.begin('replacement', STREAM_RATE)

    expect(scheduled.stopped).toBe(true)
  })

  it('warms the audio context before the first server turn', () => {
    const player = createPcmStreamPlayer()

    player.prepare()

    expect(FakeAudioContext.instances).toHaveLength(1)
    expect(context().sampleRate).toBe(STREAM_RATE)
  })

  it('holds the first turn until the device clock is actually running', async () => {
    // A suspended context reports currentTime frozen at zero, and `resume()`
    // takes a variable moment. Scheduling against that frozen clock puts every
    // buffer in the past by the time the device starts, so they all fire at
    // once — noise at the very start of the greeting, varying run to run.
    FakeAudioContext.startSuspended = true
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)

    player.enqueue(silence(BUFFER_SAMPLES))
    player.enqueue(silence(BUFFER_SAMPLES))
    expect(context().sources).toHaveLength(0)

    // The device starts, and its clock is already well past zero.
    await context().settle(3.2)

    const started = context().sources.map((source) => source.started ?? 0)
    expect(started).toHaveLength(1)
    expect(started[0]).toBeGreaterThan(3.2)
  })

  it('keeps the held audio rather than dropping it', async () => {
    FakeAudioContext.startSuspended = true
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    await context().settle(1)

    expect(context().sources[0].buffer?.length).toBe(BUFFER_SAMPLES)
  })

  it('opens the device at the stream rate so nothing is resampled', () => {
    // A buffer whose rate differs from its context is resampled per buffer,
    // and the filter state does not carry across buffers — every seam becomes
    // a discontinuity, which at 20 ms frames is an audible buzz.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)

    expect(context().sampleRate).toBe(STREAM_RATE)
    expect(player.describe().resampling).toBe(false)
  })

  it('reports resampling when the device refuses the stream rate', () => {
    FakeAudioContext.refuseCustomRate = true
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)

    expect(player.describe()).toEqual({
      contextRate: 48_000,
      streamRate: STREAM_RATE,
      resampling: true,
    })
  })

  it('coalesces small frames into one buffer instead of one per frame', () => {
    // Every buffer boundary is a potential seam. 20 ms frames scheduled
    // individually would make fifty a second.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)

    for (let index = 0; index < 5; index += 1) player.enqueue(silence(480))

    expect(context().sources).toHaveLength(1)
    expect(context().sources[0].buffer?.length).toBe(2_400)
  })

  it('carries a split sample across frames instead of dropping the odd byte', () => {
    // The chunk size is one of the facts ADR 0002 still lists as UNKNOWN, so
    // nothing guarantees a frame holds whole samples. Dropping the odd byte
    // shifts every following sample by one byte, and byte-misaligned 16-bit
    // PCM is not a click — it is loud static for the rest of the turn.
    const wanted = [1000, -2000, 3000, -4000, 5000]
    const whole = new Uint8Array(pcmFrame(wanted))

    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    // Split so the second frame begins halfway through a sample.
    player.enqueue(whole.slice(0, 3).buffer)
    player.enqueue(whole.slice(3).buffer)
    player.end('turn-1')

    const decoded = context().sources[0].buffer!.getChannelData(0)
    expect(Array.from(decoded, (value) => Math.round(value * 0x8000))).toEqual(wanted)
  })

  it('recovers alignment across many odd-sized frames', () => {
    const wanted = Array.from({ length: 60 }, (_, index) =>
      index % 2 ? (index + 1) * 100 : -(index + 1) * 100,
    )
    const whole = new Uint8Array(pcmFrame(wanted))

    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    for (let offset = 0; offset < whole.length; offset += 7) {
      player.enqueue(whole.slice(offset, offset + 7).buffer)
    }
    player.end('turn-1')

    const decoded = context().sources[0].buffer!.getChannelData(0)
    expect(Array.from(decoded, (value) => Math.round(value * 0x8000))).toEqual(wanted)
  })

  it('forgets a half sample when a new turn starts', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(new Uint8Array([0x11]).buffer)

    player.begin('turn-2', STREAM_RATE)
    player.enqueue(pcmFrame([1234]))
    player.end('turn-2')

    const decoded = context().sources[0].buffer!.getChannelData(0)
    expect(Math.round(decoded[0] * 0x8000)).toBe(1234)
  })

  it('decodes signed 16-bit little-endian samples', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(pcmFrame([0, 16384, -16384, 32767]))
    player.end('turn-1')

    expect(context().sources[0].buffer?.length).toBe(4)
  })

  it('schedules coalesced buffers back to back so playback is gapless', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.enqueue(silence(BUFFER_SAMPLES))

    const [first, second] = context().sources
    expect(second.started).toBeCloseTo((first.started ?? 0) + (first.buffer?.duration ?? 0))
  })

  it('survives a stall without leaving a seam', () => {
    // A realtime speech stream has no surplus to coast on, so whatever lead
    // the player keeps is the longest stall it can absorb — and the main
    // thread here is also re-rendering the call screen.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    const audio = context()

    let gaps = 0
    let previousEnd: number | null = null
    for (let index = 0; index < 20; index += 1) {
      audio.currentTime += index === 10 ? 0.06 : 0.1
      player.enqueue(silence(BUFFER_SAMPLES))
      const source = audio.sources.at(-1)!
      if (previousEnd !== null && (source.started ?? 0) > previousEnd + 1e-9) gaps += 1
      previousEnd = (source.started ?? 0) + (source.buffer?.duration ?? 0)
    }

    expect(gaps).toBe(0)
  })

  it('starts a turn behind a cushion rather than against the playhead', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    const audio = context()
    audio.currentTime = 5

    player.enqueue(silence(BUFFER_SAMPLES))

    expect((audio.sources[0].started ?? 0) - 5).toBeGreaterThanOrEqual(0.1)
  })

  it('unschedules audio already queued ahead when the customer interrupts', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.enqueue(silence(BUFFER_SAMPLES))

    player.stop()

    expect(context().sources.every((source) => source.stopped)).toBe(true)
  })

  it('drops a half-filled buffer when the customer interrupts', () => {
    // The tail of a sentence nobody is listening to any more.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(480))

    player.stop()
    player.end('turn-1')

    expect(context().sources).toHaveLength(0)
  })

  it('plays the tail of the sentence when the turn ends', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(480))

    player.end('turn-1')

    expect(context().sources).toHaveLength(1)
  })

  it('drops frames that arrive after the turn ended', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.end('turn-1')
    player.enqueue(silence(BUFFER_SAMPLES))

    expect(context().sources).toHaveLength(0)
  })

  it('ignores an end for a turn that is no longer playing', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-2', STREAM_RATE)
    player.end('turn-1')
    player.enqueue(silence(BUFFER_SAMPLES))

    expect(context().sources).toHaveLength(1)
  })

  it('starting a new turn silences the previous one', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.begin('turn-2', STREAM_RATE)

    expect(context().sources[0].stopped).toBe(true)
  })

  it('keeps the audio device across a barge-in', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.stop()

    expect(context().closed).toBe(false)
    expect(FakeAudioContext.instances).toHaveLength(1)
  })

  it('hands the audio device back on dispose', () => {
    // Browsers cap live AudioContexts; leaking one per visit to the call
    // screen eventually makes playback fail outright.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    player.dispose()

    expect(context().closed).toBe(true)
  })

  it('survives being used again after dispose', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.dispose()

    player.begin('turn-2', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    expect(FakeAudioContext.instances).toHaveLength(2)
    expect(context().sources).toHaveLength(1)
  })

  it('ignores a runt frame that cannot hold a sample', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(new ArrayBuffer(1))
    player.end('turn-1')

    expect(context().sources).toHaveLength(0)
  })
})

describe('barge-in', () => {
  /*
   * Server-side barge-in was working and inaudible. `_maybe_barge_in` stops
   * sending frames and emits `tts.end` with `cancelled: true`, but the client
   * treated that like any other ending — `end()` flushes what is left and lets
   * everything already scheduled play out. With `TTS_STREAM_AUDIO` the frames
   * arrive far faster than they play, so the browser sits seconds ahead of the
   * playhead: the customer interrupts, and ViOla goes on talking over them for
   * as long as the buffer is deep.
   */
  it('drops the tail the server cut', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    expect(context().sources.length).toBeGreaterThan(0)

    player.cancel('turn-1')

    expect(context().sources.every((source) => source.stopped)).toBe(true)
  })

  it('keeps the tail when the server simply finished', () => {
    // The other half of the same decision, and the one `end()` exists for: a
    // sentence the gateway finished must play out.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    player.end('turn-1')

    expect(context().sources.some((source) => !source.stopped)).toBe(true)
  })

  it('ignores a cancel for a turn that is already over', () => {
    // `tts.end` and the next `tts.start` cross on the wire. An unscoped stop
    // would silence the utterance that had already begun — the same reason
    // `end()` is scoped by id.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.end('turn-1')
    player.begin('turn-2', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    player.cancel('turn-1')

    expect(context().sources.at(-1)?.stopped).toBe(false)
  })

  it('starts the reply after it from the playhead, not behind the audio it threw away', () => {
    // A false interruption makes the gateway say the line again. Queueing that
    // after a schedule nobody heard would leave the customer waiting through
    // silence as long as the tail that was discarded.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES * 10))
    player.cancel('turn-1')

    context().currentTime = 5
    player.begin('turn-2', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.end('turn-2')

    expect(context().sources.at(-1)?.started).toBeGreaterThanOrEqual(5)
    expect(context().sources.at(-1)?.started).toBeLessThan(6)
  })
})

describe('isPlaying', () => {
  /*
   * The question barge-in has to ask, and the one it was asking instead.
   *
   * `speaking` in `use-call` follows `tts.end`. With TTS_STREAM_AUDIO the
   * frames arrive far faster than they play, so the server finishes sending
   * seconds before the browser finishes playing — and a barge-in gated on that
   * flag was switched off for most of every reply. The customer spoke, ViOla
   * carried on, and nothing on either side looked broken.
   */
  it('is true while audio is scheduled ahead of the playhead', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    expect(player.isPlaying()).toBe(true)
  })

  it('stays true after the server said the turn was over', () => {
    // The exact window that was dead. `end()` means «nothing more is coming»,
    // not «nothing more will be heard».
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    player.end('turn-1')

    expect(player.isPlaying()).toBe(true)
  })

  it('counts a remainder too small to have been flushed', () => {
    // Under one coalesced buffer, so it is sitting in `pending` with nothing
    // scheduled yet — still a sentence about to be heard.
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(8))

    expect(player.isPlaying()).toBe(true)
  })

  it('is false before anything has been enqueued', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)

    expect(player.isPlaying()).toBe(false)
  })

  it('is false once the tail has been cut', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))

    player.cancel('turn-1')

    expect(player.isPlaying()).toBe(false)
  })

  it('is false once every source has finished', () => {
    const player = createPcmStreamPlayer()
    player.begin('turn-1', STREAM_RATE)
    player.enqueue(silence(BUFFER_SAMPLES))
    player.end('turn-1')

    context().sources.forEach((source) => source.onended?.())

    expect(player.isPlaying()).toBe(false)
  })
})
