import { describe, expect, it } from 'vitest'

import { maskPhone, redactText, safeLogFields } from './pii'

describe('maskPhone', () => {
  it('keeps only the first four and last three digits', () => {
    expect(maskPhone('0901234567')).toBe('0901***567')
  })

  it('normalizes formatting before masking', () => {
    expect(maskPhone('090 123 45 67')).toBe('0901***567')
  })

  it('does not leak short values', () => {
    expect(maskPhone('123')).toBe('***')
    expect(maskPhone('')).toBe('')
  })
})

describe('redactText', () => {
  it('redacts phone numbers embedded in free text', () => {
    expect(redactText('Gọi lại số 0912345678 giúp tôi')).toBe('Gọi lại số 0912***678 giúp tôi')
  })

  it('redacts the +84 form', () => {
    expect(redactText('+84912345678')).not.toContain('912345678')
  })

  it('leaves non-phone text untouched', () => {
    expect(redactText('Tôi muốn đi Keangnam')).toBe('Tôi muốn đi Keangnam')
  })
})

describe('safeLogFields', () => {
  it('drops PII-shaped keys and redacts remaining strings', () => {
    const fields = safeLogFields({
      call_id: 'CA-1',
      customerPhone: '0901234567',
      pickupAddress: '1 Lê Lợi',
      note: 'khách để lại số 0987654321',
      latencyMs: 420,
    })
    expect(fields).toEqual({
      call_id: 'CA-1',
      customerPhone: '[redacted]',
      pickupAddress: '[redacted]',
      note: 'khách để lại số 0987***321',
      latencyMs: 420,
    })
  })
})
