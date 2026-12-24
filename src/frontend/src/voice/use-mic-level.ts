import { useCallback, useEffect, useRef, useState } from 'react'

import { TARGET_SAMPLE_RATE, downsampleToPcm16 } from './pcm'
import { createSpeechStartDetector } from './vad'

export type MicPermission = 'idle' | 'requesting' | 'granted' | 'denied' | 'unsupported'

/** ~15 Hz. Smooth enough for a meter, a quarter of the renders. */
const LEVEL_PUBLISH_INTERVAL_MS = 66

interface UseMicLevelResult {
  /** Smoothed input level, 0..1. */
  level: number
  permission: MicPermission
  muted: boolean
  /** False when the device captures below 16 kHz, so audio cannot reach Blaze. */
  streamable: boolean
  setMuted: (muted: boolean) => void
  start: () => Promise<void>
  stop: () => void
}

/**
 * Real microphone level meter.
 *
 * Audio is converted immediately to signed 16-bit, 16 kHz mono PCM for the
 * authenticated ViOla socket. No audio buffer is retained or logged (raw audio
 * is PII, AGENTS.md). The level also drives the visualizer and barge-in.
 */
export function useMicLevel(
  onAudioChunk?: (chunk: ArrayBuffer) => void,
  onSpeechStart?: () => void,
): UseMicLevelResult {
  const [level, setLevel] = useState(0)
  const [permission, setPermission] = useState<MicPermission>('idle')
  const [muted, setMutedState] = useState(false)
  const [streamable, setStreamable] = useState(true)

  const streamRef = useRef<MediaStream | null>(null)
  //: The capture currently being set up, so a second caller joins it instead
  //: of building a rival graph.
  const startingRef = useRef<Promise<void> | null>(null)
  //: Bumped by `stop`. An attempt that was already waiting on the device
  //: checks this before installing anything: without it, stopping mid-start
  //: leaves a graph that begins streaming after the customer hung up.
  const generationRef = useRef(0)
  const contextRef = useRef<AudioContext | null>(null)
  const frameRef = useRef<number | null>(null)
  const processorRef = useRef<AudioNode | null>(null)
  const workletRef = useRef<AudioWorkletNode | null>(null)
  const sinkRef = useRef<GainNode | null>(null)
  const mutedRef = useRef(false)
  const audioHandlerRef = useRef(onAudioChunk)
  const speechHandlerRef = useRef(onSpeechStart)
  const speechDetectorRef = useRef(createSpeechStartDetector())
  audioHandlerRef.current = onAudioChunk
  speechHandlerRef.current = onSpeechStart

  const stop = useCallback(() => {
    // Invalidates any attempt still waiting on the device, and frees the guard
    // so the microphone can be started again without waiting for it.
    generationRef.current += 1
    startingRef.current = null
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current)
    frameRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    processorRef.current?.disconnect()
    processorRef.current = null
    if (workletRef.current) workletRef.current.port.onmessage = null
    workletRef.current = null
    sinkRef.current?.disconnect()
    sinkRef.current = null
    void contextRef.current?.close().catch(() => {})
    contextRef.current = null
    speechDetectorRef.current.reset()
    setLevel(0)
  }, [])

  const start = useCallback(async () => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setPermission('unsupported')
      return
    }
    if (streamRef.current) return
    // The in-flight promise is the guard, not `streamRef`. Checking the ref
    // alone leaves a window across the `await` below that two callers both walk
    // through, and each then builds its own capture graph. Both send, so the
    // recognizer receives two interleaved copies of the same speech — a call
    // measured 50.3 s of audio in 25.7 s and took six seconds to produce its
    // first hypothesis from the mess. React double-invokes effects in
    // development, so this was the normal path, not a rare race.
    if (startingRef.current) return startingRef.current

    const generation = generationRef.current
    const attempt = (async () => {
    setPermission('requesting')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      if (streamRef.current || generationRef.current !== generation) {
        // Either another capture won the race, or the call ended while this
        // one was waiting on the device. Hand the microphone back rather than
        // hold it open for the life of the tab.
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      streamRef.current = stream
      setPermission('granted')

      // Deliberately the device's own rate. Forcing 16 kHz here saved a little
      // conversion work, but this graph is connected to the output device (the
      // silent sink below), and a capture context running at a different rate
      // from the playback context is a known source of artefacts. The
      // conversion is cheap and tested; the audio quality is not worth risking
      // for it.
      const context = new AudioContext()
      contextRef.current = context
      const source = context.createMediaStreamSource(stream)
      const analyser = context.createAnalyser()
      analyser.fftSize = 512
      source.connect(analyser)

      const sink = context.createGain()
      sink.gain.value = 0
      sinkRef.current = sink
      // A device that captures below 16 kHz cannot feed Blaze, and throwing
      // once per audio callback would drown the console without telling anyone
      // anything. Decide once, here, and leave the level meter working so the
      // customer still has the manual-input fallback.
      const canStream = context.sampleRate >= TARGET_SAMPLE_RATE
      if (!canStream) setStreamable(false)

      const forward = (input: Float32Array) => {
        if (!canStream || mutedRef.current || !audioHandlerRef.current) return
        if (speechDetectorRef.current.push(input, context.sampleRate)) {
          speechHandlerRef.current?.()
        }
        audioHandlerRef.current(downsampleToPcm16(input, context.sampleRate))
      }

      // Capture off the main thread so map/React rendering cannot starve audio
      // scheduling. Older embedded browsers retain the tested fallback.
      let workletInstalled = false
      if (context.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
        try {
          await context.audioWorklet.addModule('/pcm-capture-worklet.js')
          const worklet = new AudioWorkletNode(context, 'alosm-pcm-capture', {
            numberOfInputs: 1,
            numberOfOutputs: 1,
            outputChannelCount: [1],
          })
          worklet.port.onmessage = (event: MessageEvent<Float32Array>) => forward(event.data)
          workletRef.current = worklet
          processorRef.current = worklet
          source.connect(worklet)
          worklet.connect(sink)
          workletInstalled = true
        } catch {
          // A restrictive CSP or stale deployment can block the module asset.
          // The call remains usable through the compatibility path.
        }
      }
      if (!workletInstalled) {
        const processor = context.createScriptProcessor(2048, 1, 1)
        processor.onaudioprocess = (event) =>
          forward(new Float32Array(event.inputBuffer.getChannelData(0)))
        processorRef.current = processor
        source.connect(processor)
        processor.connect(sink)
      }
      sink.connect(context.destination)

      const buffer = new Uint8Array(analyser.frequencyBinCount)
      let smoothed = 0
      let lastPublished = 0

      const tick = () => {
        analyser.getByteTimeDomainData(buffer)
        let sum = 0
        for (const sample of buffer) {
          const centered = (sample - 128) / 128
          sum += centered * centered
        }
        const rms = Math.sqrt(sum / buffer.length)
        const next = mutedRef.current ? 0 : Math.min(1, rms * 3.2)
        smoothed = smoothed * 0.72 + next * 0.28

        // Sampling stays at frame rate so the smoothing keeps its response,
        // but publishing does not: every `setLevel` re-renders the whole call
        // screen, and that main-thread work is what starves audio scheduling.
        // A meter has nothing useful to say sixty times a second anyway.
        const now = performance.now()
        if (now - lastPublished >= LEVEL_PUBLISH_INTERVAL_MS) {
          lastPublished = now
          setLevel(smoothed)
        }
        frameRef.current = requestAnimationFrame(tick)
      }
      frameRef.current = requestAnimationFrame(tick)
    } catch {
      setPermission('denied')
    }
    })()

    startingRef.current = attempt
    try {
      await attempt
    } finally {
      startingRef.current = null
    }
  }, [])

  const setMuted = useCallback((next: boolean) => {
    mutedRef.current = next
    setMutedState(next)
    streamRef.current?.getAudioTracks().forEach((track) => {
      track.enabled = !next
    })
  }, [])

  useEffect(() => stop, [stop])

  return { level, permission, muted, streamable, setMuted, start, stop }
}
