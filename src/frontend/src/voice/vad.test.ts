import { describe, expect, it } from 'vitest'

import { BARGE_IN_RMS, createSpeechStartDetector } from './vad'

const RATE = 48_000
const frame = (value: number, milliseconds = 20) =>
  new Float32Array(Math.round((RATE * milliseconds) / 1000)).fill(value)

/** Pushes `milliseconds` of constant level in the ~21 ms chunks the graph uses. */
function feed(
  detector: ReturnType<typeof createSpeechStartDetector>,
  value: number,
  milliseconds: number,
): boolean {
  let fired = false
  for (let elapsed = 0; elapsed < milliseconds; elapsed += 20) {
    if (detector.push(frame(value), RATE)) fired = true
  }
  return fired
}

describe('speech-start detector', () => {
  it('fires as soon as sustained speech crosses the configured window', () => {
    const detector = createSpeechStartDetector({ minSpeechMs: 40 })
    expect(detector.push(frame(0.08), RATE)).toBe(false)
    expect(detector.push(frame(0.08), RATE)).toBe(true)
  })

  it('fires once for continuous speech, then rearms after silence', () => {
    const detector = createSpeechStartDetector({ minSpeechMs: 20, rearmSilenceMs: 40 })
    expect(detector.push(frame(0.08), RATE)).toBe(true)
    expect(detector.push(frame(0.08), RATE)).toBe(false)
    detector.push(frame(0), RATE)
    detector.push(frame(0), RATE)
    expect(detector.push(frame(0.08), RATE)).toBe(true)
  })

  it('does not treat low-level noise as speech', () => {
    const detector = createSpeechStartDetector()
    expect(detector.push(frame(0.005, 100), RATE)).toBe(false)
  })

  describe('defaults', () => {
    /**
     * Reported from a live call: ViOla printed two lines and spoke neither.
     * Her own voice came back through the laptop speakers, and at the old
     * 0.025 / 40 ms setting that was a barge-in — so the whole reply was
     * cancelled before the customer heard any of it.
     */
    // Durations and levels here are literals on purpose. Deriving them from
    // the constants under test makes the case move with the value, so loosening
    // the guard back to what caused the fault would still pass.
    it('ignores speaker bleed that runs the length of an utterance', () => {
      const detector = createSpeechStartDetector()
      expect(feed(detector, 0.04, 3_000)).toBe(false)
    })

    it('ignores a brief knock at conversational level', () => {
      const detector = createSpeechStartDetector()
      expect(feed(detector, 0.2, 100)).toBe(false)
    })

    it('does not add up noise that keeps stopping and starting', () => {
      // Typing, a fan cycling, a television between lines: each burst is short
      // enough on its own, and a run of speech that broke is not a longer one.
      const detector = createSpeechStartDetector()
      let fired = false
      for (let round = 0; round < 8; round += 1) {
        if (feed(detector, 0.2, 100)) fired = true
        if (feed(detector, 0, 100)) fired = true
      }
      expect(fired).toBe(false)
    })

    it('still fires for someone actually talking over the agent', () => {
      const detector = createSpeechStartDetector()
      expect(feed(detector, 0.12, 400)).toBe(true)
    })

    it('agrees with the level the call screen calls loud', () => {
      // The meter publishes `min(1, rms * 3.2)` and the screen's own threshold
      // was 0.16. Anything below that must not decide a barge-in on its own.
      expect(BARGE_IN_RMS * 3.2).toBeCloseTo(0.16, 5)
    })
  })
})
