import { describe, expect, it } from 'vitest'

import {
  displayedRecognition,
  EMPTY_RECOGNITION,
  recognitionDisplayReducer,
} from './recognition-display'

describe('realtime recognition display', () => {
  it('replaces corrected partials instead of duplicating hypotheses', () => {
    let state = recognitionDisplayReducer(EMPTY_RECOGNITION, { type: 'partial', text: 'hello' })
    state = recognitionDisplayReducer(state, { type: 'partial', text: 'hello there' })
    state = recognitionDisplayReducer(state, {
      type: 'partial',
      text: 'hello there friend',
    })
    expect(displayedRecognition(state)).toBe('hello there friend')
  })

  it('keeps finalized acoustic segments while the next partial is revised', () => {
    let state = recognitionDisplayReducer(EMPTY_RECOGNITION, {
      type: 'segment-final',
      text: 'xin chào',
    })
    state = recognitionDisplayReducer(state, { type: 'partial', text: 'tôi muốn' })
    state = recognitionDisplayReducer(state, { type: 'partial', text: 'tôi muốn đặt xe' })
    expect(displayedRecognition(state)).toBe('xin chào tôi muốn đặt xe')
  })
})

describe('hypothesis counter', () => {
  it('climbs with each hypothesis applied', () => {
    // Server logs prove the gateway forwards one every ~300 ms. This is the
    // only signal that says whether the browser applied them as they arrived
    // or all at once at the end.
    let state = EMPTY_RECOGNITION
    for (const text of ['tôi', 'tôi muốn', 'tôi muốn đặt xe']) {
      state = recognitionDisplayReducer(state, { type: 'partial', text })
    }
    expect(state.partials).toBe(3)
  })

  it('survives a committed segment', () => {
    let state = recognitionDisplayReducer(EMPTY_RECOGNITION, { type: 'partial', text: 'a' })
    state = recognitionDisplayReducer(state, { type: 'segment-final', text: 'a b' })
    expect(state.partials).toBe(1)
  })

  it('survives a committed turn, because it counts the call', () => {
    // Resetting here would hide a recognizer that went quiet after the first
    // turn — the count is a health signal, not part of the sentence.
    let state = recognitionDisplayReducer(EMPTY_RECOGNITION, { type: 'partial', text: 'a' })
    state = recognitionDisplayReducer(state, { type: 'turn-committed' })
    expect(state).toEqual({ finalText: '', partialText: '', partials: 1 })
  })
})
