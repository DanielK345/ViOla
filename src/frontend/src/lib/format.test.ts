/**
 * `formatMinutes` — durations someone reads rather than watches.
 *
 * `formatDuration` stays as it is: `mm:ss` is right on a live call timer, where
 * the number ticks and the reader is watching it move. It is wrong on a KPI
 * card. «185s» and «03:05» both make a manager do arithmetic before they know
 * whether a call was long, and that is the only question the card is there to
 * answer.
 */

import { describe, expect, it } from 'vitest'

import { formatDuration, formatMinutes } from './format'

describe('formatMinutes', () => {
  it('reads a duration in minutes', () => {
    expect(formatMinutes(200)).toBe('3 phút 20 giây')
  })

  it('drops the seconds when there are none', () => {
    // «2 phút 0 giây» is noise; nobody says it out loud.
    expect(formatMinutes(120)).toBe('2 phút')
  })

  it('keeps seconds below a minute rather than saying «0 phút»', () => {
    // The whole point is telling the reader how long the call was. «0 phút»
    // tells them less than the raw number did.
    expect(formatMinutes(45)).toBe('45 giây')
    expect(formatMinutes(0)).toBe('0 giây')
  })

  it('rounds to the nearest second, since an average is fractional', () => {
    expect(formatMinutes(185.4)).toBe('3 phút 5 giây')
    expect(formatMinutes(59.6)).toBe('1 phút')
  })

  it('never renders a negative duration', () => {
    // Clock skew between the gateway and the browser has produced one before.
    expect(formatMinutes(-30)).toBe('0 giây')
  })

  it('leaves the call timer alone', () => {
    expect(formatDuration(200)).toBe('03:20')
  })
})
