import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { createBrowserTts } from './tts'

/**
 * Browser speech output.
 *
 * The property that matters is that one reply is spoken whole. The machine says
 * two things in a row on several paths — "để tôi tra cứu" then the answer, a
 * fare then the offer to book — and the caller must hear both.
 */

class FakeUtterance {
  lang = ''
  rate = 1
  voice: unknown = null
  onend: (() => void) | null = null
  onerror: (() => void) | null = null

  constructor(public text: string) {}
}

class FakeSynthesis {
  /** Queued in the order the browser would speak them. */
  queue: FakeUtterance[] = []
  cancels = 0

  speak(utterance: FakeUtterance) {
    this.queue.push(utterance)
  }

  cancel() {
    this.cancels += 1
    // The real API drops the queue; utterances that never started emit nothing.
    this.queue = []
  }

  getVoices() {
    return [{ lang: 'vi-VN', name: 'Vietnamese' }]
  }

  /** The device finishing the utterance at the head of the queue. */
  finishNext() {
    const utterance = this.queue.shift()
    utterance?.onend?.()
  }
}

/** Lets pending `done` callbacks run without waiting on any one of them. */
const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

let synthesis: FakeSynthesis

beforeEach(() => {
  synthesis = new FakeSynthesis()
  Object.assign(globalThis, {
    window: { speechSynthesis: synthesis },
    speechSynthesis: synthesis,
    SpeechSynthesisUtterance: FakeUtterance,
  })
})

afterEach(() => {
  Reflect.deleteProperty(globalThis, 'window')
  Reflect.deleteProperty(globalThis, 'speechSynthesis')
  Reflect.deleteProperty(globalThis, 'SpeechSynthesisUtterance')
})

describe('createBrowserTts', () => {
  it('speaks a second line after the first instead of cutting it off', () => {
    const tts = createBrowserTts()
    tts.speak('Để tôi tra cứu địa chỉ giúp anh chị.')
    tts.speak('Điểm đón là Hồ Hoàn Kiếm, đã đúng chưa ạ?')

    expect(synthesis.cancels).toBe(0)
    expect(synthesis.queue.map((item) => item.text)).toEqual([
      'Để tôi tra cứu địa chỉ giúp anh chị.',
      'Điểm đón là Hồ Hoàn Kiếm, đã đúng chưa ạ?',
    ])
  })

  it('reports a reply as pending until its last line has been spoken', async () => {
    const tts = createBrowserTts()
    // Recorded rather than awaited: a `done` that never resolves is a real
    // failure mode here, and awaiting it would report that as a timeout minutes
    // later instead of as this assertion.
    const settled: string[] = []
    void tts.speak('Câu một.').done.then(() => settled.push('một'))
    void tts.speak('Câu hai.').done.then(() => settled.push('hai'))
    expect(tts.pending).toBe(2)

    synthesis.finishNext()
    await flush()
    expect(settled).toEqual(['một'])
    expect(tts.pending).toBe(1)

    synthesis.finishNext()
    await flush()
    expect(settled).toEqual(['một', 'hai'])
    expect(tts.pending).toBe(0)
  })

  it('settles every queued line when the customer interrupts', async () => {
    const tts = createBrowserTts()
    // A queued utterance the browser never started fires no event of its own,
    // so nothing but `cancelAll` will ever settle the second handle — and the
    // call screen waits on these to stop showing ViOla as speaking.
    const settled: string[] = []
    void tts.speak('Câu một.').done.then(() => settled.push('một'))
    void tts.speak('Câu hai.').done.then(() => settled.push('hai'))

    tts.cancelAll()
    await flush()

    expect(settled).toEqual(['một', 'hai'])
    expect(synthesis.cancels).toBe(1)
    expect(tts.pending).toBe(0)
  })

  it('cancelling one line stops the whole reply, not just that line', async () => {
    const tts = createBrowserTts()
    const first = tts.speak('Câu một.')
    const settled: string[] = []
    void first.done.then(() => settled.push('một'))
    void tts.speak('Câu hai.').done.then(() => settled.push('hai'))

    first.cancel()
    await flush()

    expect(synthesis.queue).toHaveLength(0)
    expect(settled).toEqual(['một', 'hai'])
  })

  it('survives a cancelled utterance still reporting its end afterwards', async () => {
    const tts = createBrowserTts()
    let settlements = 0
    void tts.speak('Câu một.').done.then(() => {
      settlements += 1
    })
    const [utterance] = synthesis.queue

    tts.cancelAll()
    utterance.onend?.()
    await flush()

    expect(settlements).toBe(1)
    expect(tts.pending).toBe(0)
  })

  it('picks a Vietnamese voice and speaks Vietnamese', () => {
    const tts = createBrowserTts()
    tts.speak('Xin chào.')
    expect(synthesis.queue[0].lang).toBe('vi-VN')
    expect(synthesis.queue[0].voice).toEqual({ lang: 'vi-VN', name: 'Vietnamese' })
  })

  it('ignores an empty line rather than queueing silence', () => {
    const tts = createBrowserTts()
    tts.speak('   ')
    expect(synthesis.queue).toHaveLength(0)
    expect(tts.pending).toBe(0)
  })
})
