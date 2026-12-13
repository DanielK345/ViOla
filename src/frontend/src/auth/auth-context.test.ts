import { describe, expect, it } from 'vitest'

import { persistable } from './auth-context'

describe('persistable', () => {
  it('never writes the bearer token to storage', () => {
    const stored = persistable({
      id: 'cust-4567',
      role: 'customer',
      displayName: '0901***567',
      phone: '0901234567',
      token: 'a-real-bearer-token',
    })
    expect(stored).not.toHaveProperty('token')
    expect(JSON.stringify(stored)).not.toContain('a-real-bearer-token')
  })

  it('masks the phone before storage and is idempotent', () => {
    const once = persistable({ id: 'c', role: 'customer', displayName: 'x', phone: '0901234567' })
    expect(once.phone).toBe('0901***567')
    expect(persistable(once).phone).toBe('0901***567')
  })

  it('leaves an operator session untouched apart from the token', () => {
    const stored = persistable({
      id: 'op-td01',
      role: 'operator',
      displayName: 'TD-01',
      employeeId: 'TD-01',
      token: 't',
    })
    expect(stored).toEqual({
      id: 'op-td01',
      role: 'operator',
      displayName: 'TD-01',
      employeeId: 'TD-01',
    })
  })
})
