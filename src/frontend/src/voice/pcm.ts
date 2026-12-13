/**
 * Microphone audio → the encoding Blaze realtime STT accepts.
 *
 * ADR 0002 records the contract: raw signed 16-bit PCM, 16 kHz, mono. Browsers
 * capture at whatever the device runs at (44.1 or 48 kHz is typical), so the
 * conversion happens here, once, in a pure function that can be tested without
 * a microphone.
 */

/** The only rate the Blaze realtime endpoint accepts. */
export const TARGET_SAMPLE_RATE = 16_000

/**
 * Downsamples to 16 kHz and quantises to signed 16-bit.
 *
 * Each output sample averages the input samples it covers rather than picking
 * one of them. Point sampling is cheaper but folds everything above 8 kHz back
 * into the speech band as aliasing noise, which a recognizer hears as
 * distortion — the one thing that must not be introduced between the customer
 * and the STT provider.
 */
export function downsampleToPcm16(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  if (inputSampleRate <= 0) throw new RangeError('inputSampleRate must be positive')

  const ratio = inputSampleRate / TARGET_SAMPLE_RATE
  if (ratio < 1) {
    // Upsampling would invent detail the microphone never captured. The
    // caller should open the AudioContext at 16 kHz or higher instead.
    throw new RangeError(`cannot upsample from ${inputSampleRate} Hz`)
  }

  const length = Math.max(1, Math.floor(input.length / ratio))
  const pcm = new Int16Array(length)

  for (let index = 0; index < length; index += 1) {
    const start = Math.floor(index * ratio)
    const end = Math.min(input.length, Math.max(start + 1, Math.floor((index + 1) * ratio)))

    let sum = 0
    for (let source = start; source < end; source += 1) sum += input[source] ?? 0
    const averaged = sum / (end - start)

    const clamped = Math.max(-1, Math.min(1, averaged))
    pcm[index] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff
  }

  return pcm.buffer
}
