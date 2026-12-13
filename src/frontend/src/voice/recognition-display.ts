export interface RecognitionDisplay {
  finalText: string
  partialText: string
  /** Hypotheses received this call. Shown as a diagnostic, not as content.
   *
   * Server logs proved the gateway forwards one every ~300 ms; what they
   * cannot show is whether the browser applied them as they arrived. A number
   * that climbs while someone is speaking answers that from the screen. */
  partials: number
}

export type RecognitionDisplayAction =
  | { type: 'partial'; text: string }
  | { type: 'segment-final'; text: string }
  | { type: 'turn-committed' }

export const EMPTY_RECOGNITION: RecognitionDisplay = {
  finalText: '',
  partialText: '',
  partials: 0,
}

export function recognitionDisplayReducer(
  state: RecognitionDisplay,
  action: RecognitionDisplayAction,
): RecognitionDisplay {
  switch (action.type) {
    case 'partial':
      return { ...state, partialText: action.text, partials: state.partials + 1 }
    case 'segment-final':
      return {
        finalText: [state.finalText, action.text].filter(Boolean).join(' '),
        partialText: '',
        partials: state.partials,
      }
    case 'turn-committed':
      // The count survives a committed turn: it measures the call, not the
      // sentence, and resetting it would hide a recognizer that went quiet.
      return { ...EMPTY_RECOGNITION, partials: state.partials }
  }
}

export function displayedRecognition(state: RecognitionDisplay): string {
  return [state.finalText, state.partialText].filter(Boolean).join(' ')
}
