class AloSMPcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frames = []
    this.length = 0
  }

  process(inputs) {
    const channel = inputs[0]?.[0]
    if (!channel?.length) return true
    this.frames.push(new Float32Array(channel))
    this.length += channel.length
    if (this.length < 2048) return true

    const joined = new Float32Array(this.length)
    let offset = 0
    for (const frame of this.frames) {
      joined.set(frame, offset)
      offset += frame.length
    }
    this.frames = []
    this.length = 0
    this.port.postMessage(joined, [joined.buffer])
    return true
  }
}

registerProcessor('alosm-pcm-capture', AloSMPcmCaptureProcessor)
