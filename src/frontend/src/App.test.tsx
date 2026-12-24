// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

import App from './App'

vi.mock('./live/customer-home', () => ({ CustomerHomeScreen: () => <p>Customer home</p> }))
vi.mock('./live/customer-console', () => ({ CustomerConsole: () => null }))
vi.mock('./live/operator-console', () => ({ OperatorConsole: () => null }))
vi.mock('./live/admin-console', () => ({ AdminConsole: () => null }))
vi.mock('@/api', () => ({
  api: () => ({
    serverEnv: async () => 'development',
    getDemoAccounts: async () => null,
    loginOperator: async () => ({ id: '1', role: 'customer', displayName: 'Guest' }),
  }),
}))

afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
})

it.each([
  ['user', 'Khách hàng'],
  ['operator', 'Tổng đài viên'],
  ['admin', 'Quản trị'],
])('opens the %s form without granting a role', async (mode, label) => {
  vi.stubEnv('MODE', mode)
  render(<App />)
  expect((await screen.findByRole('tab', { selected: true })).textContent).toBe(label)
  expect(screen.queryByText('Mô phỏng')).toBeNull()
})

it('uses the server role even when a customer signs in on the admin port', async () => {
  vi.stubEnv('MODE', 'admin')
  render(<App />)
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '0900000000' } })
  fireEvent.change(screen.getByLabelText('Mật khẩu'), { target: { value: 'test-only' } })
  fireEvent.click(screen.getByRole('button', { name: 'Đăng nhập' }))
  expect(await screen.findByText('Customer home')).toBeTruthy()
})
