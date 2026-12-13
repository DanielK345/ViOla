/** Player for Blaze signed 16-bit, 24 kHz mono PCM frames.
 *
 * Two things make streamed PCM crackle, and both are structural rather than a
 * matter of tuning:
 *
 * 1. An `AudioBuffer` whose sample rate differs from its context is resampled
 *    by the browser *per buffer*. Filter state does not carry across buffers,
 *    so every seam gets a discontinuity — at 20 ms frames that is fifty
 *    discontinuities a second, which is a buzz, not a click. The context is
 *    therefore opened at the stream's own rate so no resampling happens.
 * 2. One `AudioBufferSourceNode` per frame means a scheduling decision per
 *    frame, each quantised to a sample boundary. Frames are coalesced into
 *    longer buffers so there are a handful of seams a second instead of fifty.
 *
 * On top of that, playback runs behind a cushion: frames are scheduled from
 * the main thread, which is also re-rendering the call screen, and a realtime
 * speech stream has no surplus to coast on.
 */

/**
 * How far ahead of the playhead a turn starts.
 *
 * Costs this much latency at the start of each agent turn — negligible
 * against the seconds Blaze takes to produce its first frame.
 */
const JITTER_BUFFER_SECONDS = 0.12

/** Below this a frame would be scheduled too close to the clock to be safe. */
const MIN_LEAD_SECONDS = 0.02

/**
 * How much audio to gather before handing it to the device.
 *
 * Every buffer boundary is a potential seam, so fewer and longer is better;
 * too long and barge-in has more already-scheduled audio to cut.
 */
const COALESCE_SECONDS = 0.1

export interface PcmStreamPlayer {
  /** Unlock the browser audio device inside the user's start-call gesture. */
  prepare(): void
  begin(cancellationId: string, sampleRate: number): void
  enqueue(frame: ArrayBuffer): void
  end(cancellationId: string): void
  /** Barge-in: drop the tail of `cancellationId`, if it is still playing. */
  cancel(cancellationId: string): void
  /**
   * Whether audio is still coming out of the speaker.
   *
   * Not the same question as «is the server still sending». With
   * `TTS_STREAM_AUDIO` the frames arrive far faster than they play, so
   * `tts.end` lands seconds before the sentence is over — and a barge-in
   * gated on the socket rather than on this is disabled for exactly those
   * seconds, which is most of every reply.
   */
  isPlaying(): boolean
  /** Barge-in: silence everything scheduled, but keep the context warm. */
  stop(): void
  /**
   * Release the audio device. Browsers cap the number of live AudioContexts,
   * so a call screen that is entered and left repeatedly must hand it back —
   * `stop()` deliberately does not, because re-creating one mid-call can
   * require a fresh user gesture.
   */
  dispose(): void
  /** What the device actually gave us, for diagnosing playback complaints. */
  describe(): { contextRate: number | null; streamRate: number; resampling: boolean }
}

export function createPcmStreamPlayer(): PcmStreamPlayer {
  let context: AudioContext | null = null
  let activeId: string | null = null
  let sampleRate = 24_000
  let nextStart = 0
  let pending: Int16Array[] = []
  let pendingSamples = 0
  /** Trailing byte of a frame that split a sample in half. */
  let carry: number | null = null
  const sources = new Set<AudioBufferSourceNode>()

  function ensureContext(): AudioContext | null {
    if (typeof AudioContext === 'undefined') return null
    if (context && context.sampleRate !== sampleRate) {
      // The stream changed rate; a mismatched context would resample every
      // buffer, so hand this one back and open one that matches.
      void context.close().catch(() => {})
      context = null
    }
    if (!context) {
      try {
        context = new AudioContext({ sampleRate })
      } catch {
        // Some browsers refuse a non-native rate. Falling back means the
        // browser resamples, which is worse but still audible speech.
        context = new AudioContext()
      }
    }
    if (context.state === 'suspended') {
      // `resume()` is asynchronous and its latency varies. Until it lands the
      // clock is frozen, so anything scheduled against `currentTime` is
      // scheduled against a lie — see `flush`.
      const resuming = context
      void resuming
        .resume()
        .then(() => {
          if (context === resuming) flush()
        })
        .catch(() => {})
    }
    return context
  }

  function stopSources() {
    for (const source of sources) {
      try {
        source.stop()
      } catch {
        // Already ended.
      }
      source.disconnect()
    }
    sources.clear()
  }

  /** Schedules everything gathered so far as one buffer. */
  function flush() {
    const audioContext = context
    if (!audioContext || pendingSamples === 0) return

    // A suspended context reports `currentTime` frozen at zero. Scheduling
    // against it puts every buffer at a timestamp that is already in the past
    // by the time the device actually starts, and they all fire at once —
    // garbled audio at the very start of a turn, varying with however long
    // `resume()` happened to take. Hold the audio until the clock is real;
    // `ensureContext` flushes again once it is.
    if (audioContext.state !== 'running') return

    const buffer = audioContext.createBuffer(1, pendingSamples, sampleRate)
    const channel = buffer.getChannelData(0)
    let offset = 0
    for (const block of pending) {
      for (let index = 0; index < block.length; index += 1) {
        channel[offset + index] = block[index] / 0x8000
      }
      offset += block.length
    }
    pending = []
    pendingSamples = 0

    const source = audioContext.createBufferSource()
    source.buffer = buffer
    source.connect(audioContext.destination)
    sources.add(source)
    source.onended = () => {
      sources.delete(source)
      source.disconnect()
    }

    // First buffer of a turn, or the stream fell behind the clock: rebuild the
    // cushion rather than butting it against the playhead, where the next
    // stall would leave another seam.
    const now = audioContext.currentTime
    if (nextStart < now + MIN_LEAD_SECONDS) nextStart = now + JITTER_BUFFER_SECONDS

    source.start(nextStart)
    nextStart += buffer.duration
  }

  return {
    prepare() {
      // Browsers may reject `resume()` once the WebSocket callback runs because
      // it is no longer part of the user's click. Warming the context here
      // keeps the opening greeting from being silently discarded.
      ensureContext()
    },

    begin(cancellationId, rate) {
      // Only a stream that never ended is being *superseded* — barge-in, or a
      // turn the server cut — and that one has to stop. A stream the server
      // finished is still playing out audio scheduled ahead of the playhead,
      // and stopping that is what clipped the end of every sentence the agent
      // said two of in a row: "đang tra địa chỉ" cut mid-word by the read-back
      // that followed it.
      //
      // The gateway already queues its utterances (`CallSession.speak`), but
      // sent is not heard. With `TTS_STREAM_AUDIO` the frames arrive far
      // faster than they play, so by the time the next `tts.start` lands the
      // client is still seconds behind — the cushion below is only the floor.
      const superseded = activeId !== null
      const previousContext = context
      if (superseded) {
        stopSources()
        nextStart = 0
      }
      pending = []
      pendingSamples = 0
      carry = null
      activeId = cancellationId
      sampleRate = rate
      const audioContext = ensureContext()
      // A rate change hands the context back, and everything scheduled on it
      // goes too — there is no tail left to protect.
      if (audioContext !== previousContext) {
        sources.clear()
        nextStart = 0
      }
      const now = audioContext?.currentTime ?? 0
      if (nextStart < now) nextStart = now
    },

    enqueue(frame) {
      const audioContext = ensureContext()
      if (!audioContext || !activeId || frame.byteLength === 0) return

      // Nothing guarantees a frame carries a whole number of samples — the
      // chunk size is one of the facts ADR 0002 still lists as UNKNOWN. A
      // dropped odd byte would shift every following sample by one byte, and
      // byte-misaligned 16-bit PCM is not a click, it is loud static for the
      // rest of the turn. So the odd byte waits for its other half.
      const incoming = new Uint8Array(frame)
      const bytes =
        carry === null
          ? incoming
          : (() => {
              const joined = new Uint8Array(incoming.length + 1)
              joined[0] = carry as number
              joined.set(incoming, 1)
              return joined
            })()

      const samples = Math.floor(bytes.length / 2)
      carry = bytes.length % 2 === 1 ? bytes[bytes.length - 1] : null
      if (samples === 0) return

      const block = new Int16Array(samples)
      for (let index = 0; index < samples; index += 1) {
        // Little-endian, matching the encoding recorded in ADR 0002.
        block[index] = (bytes[index * 2] | (bytes[index * 2 + 1] << 8)) << 16 >> 16
      }
      pending.push(block)
      pendingSamples += samples

      if (pendingSamples >= COALESCE_SECONDS * sampleRate) flush()
    },

    end(cancellationId) {
      if (activeId !== cancellationId) return
      // Whatever is left is the tail of the sentence; dropping it would clip
      // the last word.
      flush()
      activeId = null
    },

    /**
     * Barge-in, for the stream the server names.
     *
     * `end()` is the wrong answer to a cancelled turn: it flushes what is left
     * and lets everything already scheduled play out. With `TTS_STREAM_AUDIO`
     * the frames arrive far faster than they play, so the browser can be
     * seconds ahead — and the customer who just interrupted goes on being
     * talked over for exactly that long.
     *
     * Scoped by id for the same reason `end()` is: `tts.end` and the next
     * `tts.start` can cross on the wire, and an unscoped stop would silence
     * the utterance that had already begun.
     */
    cancel(cancellationId) {
      if (activeId !== cancellationId) return
      activeId = null
      nextStart = 0
      pending = []
      pendingSamples = 0
      carry = null
      stopSources()
    },

    stop() {
      activeId = null
      nextStart = 0
      pending = []
      pendingSamples = 0
      carry = null
      stopSources()
    },

    dispose() {
      activeId = null
      nextStart = 0
      pending = []
      pendingSamples = 0
      carry = null
      stopSources()
      const audioContext = context
      context = null
      void audioContext?.close().catch(() => {})
    },

    isPlaying() {
      // A scheduled source lives in `sources` until `onended` removes it, so
      // this covers both what is sounding now and what is queued ahead of the
      // playhead. `pending` is the not-yet-flushed remainder of the same turn.
      return sources.size > 0 || pendingSamples > 0
    },

    describe() {
      return {
        contextRate: context?.sampleRate ?? null,
        streamRate: sampleRate,
        resampling: context !== null && context.sampleRate !== sampleRate,
      }
    },
  }
}
