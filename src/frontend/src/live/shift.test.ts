import { describe, expect, it } from 'vitest'

import { shiftNameAt } from './shift'

/** Local hours, because the operator's clock is the one on the wall by them. */
const at = (hour: number, minute = 0) => new Date(2026, 7, 23, hour, minute)

describe('shiftNameAt', () => {
  it('runs sáng from 06:00 to 11:59', () => {
    expect(shiftNameAt(at(6))).toBe('Ca sáng')
    expect(shiftNameAt(at(11, 59))).toBe('Ca sáng')
  })

  it('runs chiều from 12:00 to 17:59', () => {
    expect(shiftNameAt(at(12))).toBe('Ca chiều')
    expect(shiftNameAt(at(17, 59))).toBe('Ca chiều')
  })

  it('runs tối from 18:00 through the small hours', () => {
    expect(shiftNameAt(at(18))).toBe('Ca tối')
    expect(shiftNameAt(at(23, 30))).toBe('Ca tối')
    expect(shiftNameAt(at(0))).toBe('Ca tối')
    expect(shiftNameAt(at(5, 59))).toBe('Ca tối')
  })

  it('accepts a timestamp as well as a Date', () => {
    expect(shiftNameAt(at(9).getTime())).toBe('Ca sáng')
  })
})
