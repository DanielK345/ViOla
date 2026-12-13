/** Small client-side speech-start detector used only for immediate barge-in. */
export interface SpeechStartDetector {
  push(samples: Float32Array, sampleRate: number): boolean
  reset(): void
}

/**
 * How loud the input must be before it counts as the customer talking.
 *
 * The level meter publishes `min(1, rms * 3.2)`, so this is the same energy the
 * call screen calls loud. One number, deliberately: this detector and the meter
 * used to disagree by a factor of six, and since the detector decides first, the
 * looser of the two was the only one that ever fired.
 */
export const BARGE_IN_RMS = 0.05

/**
 * How long that level must hold before we believe it.
 *
 * A single loud frame is not speech. Laptop speakers bleed into the microphone,
 * echo cancellation is imperfect, and a cough or a door is enough to cross the
 * threshold once — each of which cuts AloSM off mid-sentence
 * (`docs/claude-mvp-demo-guide.md` §9 warns against trusting the raw level).
 * Requiring the level to hold costs a quarter second of barge-in latency and
 * removes the whole class of brief false positives. At 40 ms — one or two audio
 * callbacks — AloSM was interrupted by the sound of her own voice.
 */
export const BARGE_IN_SUSTAIN_MS = 250

export function createSpeechStartDetector({
  threshold = BARGE_IN_RMS,
  minSpeechMs = BARGE_IN_SUSTAIN_MS,
  rearmSilenceMs = 200,
} = {}): SpeechStartDetector {
  let speechMs = 0
  let silenceMs = 0
  let active = false

  return {
    push(samples, sampleRate) {
      if (samples.length === 0 || sampleRate <= 0) return false
      let sum = 0
      for (const sample of samples) sum += sample * sample
      const rms = Math.sqrt(sum / samples.length)
      const durationMs = (samples.length / sampleRate) * 1000
      if (rms >= threshold) {
        silenceMs = 0
        speechMs += durationMs
        if (!active && speechMs >= minSpeechMs) {
          active = true
          return true
        }
        return false
      }
      speechMs = 0
      if (active) {
        silenceMs += durationMs
        if (silenceMs >= rearmSilenceMs) {
          active = false
          silenceMs = 0
        }
      }
      return false
    },
    reset() {
      speechMs = 0
      silenceMs = 0
      active = false
    },
  }
}
