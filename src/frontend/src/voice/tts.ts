/**
 * Cancellable speech output.
 *
 * Barge-in invariant (AGENTS.md): customer speech must cancel the current TTS
 * output before the new utterance is processed. Every `speak` call therefore
 * returns a handle whose `cancel()` stops playback immediately.
 *
 * Consecutive `speak` calls are one continuous reply, not competing turns, and
 * are spoken in order. The conversation machine says two things in a row on
 * several paths — "để tôi tra cứu" then the answer, an address it could not
 * find then the re-ask, a fare then the offer to book — and the server queues
 * them for exactly that reason. Pre-empting here threw that away: the second
 * line cut the first off mid-sentence, which is what a caller hears as AloSM
 * not finishing what it was saying. Only `cancel`/`cancelAll` stop speech.
 *
 * In offline mode this uses the browser `speechSynthesis` API so the barge-in
 * path is genuinely exercised. In `http` mode the same interface will be
 * implemented by the streaming TTS adapter; components only see `TtsPlayer`.
 */

export interface TtsHandle {
  /** Resolves when playback finished or was cancelled. */
  done: Promise<void>
  /**
   * Barge-in. Stops the whole reply, not just this line: the browser's own
   * `cancel()` clears its queue, and a caller who interrupts wants silence, not
   * the next sentence of the same answer.
   */
  cancel(): void
}

export interface TtsPlayer {
  speak(text: string): TtsHandle
  cancelAll(): void
  /** How many utterances are still queued or playing. */
  readonly pending: number
  readonly supported: boolean
}

const NOOP_HANDLE: TtsHandle = { done: Promise.resolve(), cancel: () => {} }

interface LiveUtterance {
  /** Held so the browser cannot collect it mid-sentence. */
  utterance: SpeechSynthesisUtterance
  settle: () => void
}

export function createBrowserTts(): TtsPlayer {
  const supported =
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined'

  /**
   * Insertion-ordered, and the order matters: it is the order the browser will
   * speak them in, so cancelling settles them front to back.
   */
  const live = new Set<LiveUtterance>()

  function pickVietnameseVoice(): SpeechSynthesisVoice | null {
    if (!supported) return null
    const voices = window.speechSynthesis.getVoices()
    return voices.find((voice) => voice.lang?.toLowerCase().startsWith('vi')) ?? null
  }

  function cancelEverything() {
    if (supported) window.speechSynthesis.cancel()
    // Settled here rather than left to `onend`: a queued utterance that never
    // started may never fire one, and an unresolved `done` leaves the call
    // screen showing AloSM as speaking for the rest of the call.
    for (const entry of [...live]) {
      live.delete(entry)
      entry.settle()
    }
  }

  return {
    supported,

    get pending() {
      return live.size
    },

    speak(text: string): TtsHandle {
      if (!supported || !text.trim()) return NOOP_HANDLE

      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = 'vi-VN'
      utterance.rate = 0.98
      const voice = pickVietnameseVoice()
      if (voice) utterance.voice = voice

      let settle: () => void = () => {}
      const done = new Promise<void>((resolve) => {
        settle = resolve
      })

      const entry: LiveUtterance = { utterance, settle }
      live.add(entry)
      const finish = () => {
        // A cancelled utterance can still emit `end` afterwards, so this runs
        // twice. Both steps are idempotent, which is why there is no guard: a
        // `Set.delete` of an absent member and a second `resolve` are each a
        // no-op.
        live.delete(entry)
        settle()
      }
      utterance.onend = finish
      utterance.onerror = finish

      window.speechSynthesis.speak(utterance)

      return { done, cancel: cancelEverything }
    },

    cancelAll: cancelEverything,
  }
}
