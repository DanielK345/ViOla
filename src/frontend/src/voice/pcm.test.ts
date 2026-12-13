import { describe, expect, it } from 'vitest'

import { TARGET_SAMPLE_RATE, downsampleToPcm16 } from './pcm'

/**
 * The audio path is the one part of the call the customer cannot see going
 * wrong: bad conversion just makes the recognizer worse. These pin the format
 * ADR 0002 records — signed 16-bit, 16 kHz, mono — and the anti-aliasing that
 * point sampling would skip.
 */

function pcm(buffer: ArrayBuffer): Int16Array {
  return new Int16Array(buffer)
}

/** A sine at `frequency` Hz, `seconds` long, sampled at `rate`. */
function tone(frequency: number, rate: number, seconds: number): Float32Array {
  const samples = new Float32Array(Math.round(rate * seconds))
  for (let index = 0; index < samples.length; index += 1) {
    samples[index] = Math.sin((2 * Math.PI * frequency * index) / rate)
  }
  return samples
}

function rms(samples: Int16Array): number {
  let total = 0
  for (const sample of samples) total += sample * sample
  return Math.sqrt(total / samples.length)
}

describe('downsampleToPcm16', () => {
  it('produces one sample per 16 kHz frame', () => {
    const input = new Float32Array(4800) // 100 ms at 48 kHz
    expect(pcm(downsampleToPcm16(input, 48_000))).toHaveLength(1600)
  })

  it('passes 16 kHz audio through at the same length', () => {
    const input = tone(440, TARGET_SAMPLE_RATE, 0.05)
    expect(pcm(downsampleToPcm16(input, TARGET_SAMPLE_RATE))).toHaveLength(input.length)
  })

  it('encodes full scale without wrapping around', () => {
    const loud = new Float32Array(48).fill(1)
    const quiet = new Float32Array(48).fill(-1)
    expect(Math.max(...pcm(downsampleToPcm16(loud, 48_000)))).toBe(32767)
    expect(Math.min(...pcm(downsampleToPcm16(quiet, 48_000)))).toBe(-32768)
  })

  it('clamps samples beyond the valid range instead of wrapping', () => {
    const hot = new Float32Array(48).fill(4)
    const samples = pcm(downsampleToPcm16(hot, 48_000))
    expect(Math.max(...samples)).toBe(32767)
    expect(Math.min(...samples)).toBeGreaterThan(0)
  })

  it('attenuates content above the 8 kHz Nyquist limit', () => {
    // A 15 kHz tone cannot survive a 16 kHz stream. Point sampling would fold
    // it back into the speech band at full strength; averaging removes most of
    // it. Anything under a third of the in-band level is doing real work.
    const speech = rms(pcm(downsampleToPcm16(tone(1_000, 48_000, 0.1), 48_000)))
    const ultrasonic = rms(pcm(downsampleToPcm16(tone(15_000, 48_000, 0.1), 48_000)))

    expect(speech).toBeGreaterThan(10_000)
    expect(ultrasonic).toBeLessThan(speech / 3)
  })

  it('keeps a speech-band tone essentially intact', () => {
    const original = rms(pcm(downsampleToPcm16(tone(500, 16_000, 0.1), 16_000)))
    const resampled = rms(pcm(downsampleToPcm16(tone(500, 48_000, 0.1), 48_000)))
    expect(resampled).toBeGreaterThan(original * 0.8)
  })

  it('never returns an empty buffer for a non-empty frame', () => {
    expect(pcm(downsampleToPcm16(new Float32Array(10), 48_000)).length).toBeGreaterThan(0)
  })

  it('refuses to invent detail by upsampling', () => {
    expect(() => downsampleToPcm16(new Float32Array(8), 8_000)).toThrow(RangeError)
  })

  it('rejects a nonsensical sample rate', () => {
    expect(() => downsampleToPcm16(new Float32Array(8), 0)).toThrow(RangeError)
  })
})
