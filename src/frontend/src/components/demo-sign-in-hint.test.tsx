// @vitest-environment jsdom

/**
 * The hint prints sign-in details, so what it must never do matters more than
 * what it shows.
 *
 * The rules changed shape but not substance. Every value now arrives from the
 * gateway (`GET /auth/demo-accounts`) instead of being written into this
 * bundle — which is what fixed the operator row, hard-coded to `alosm-demo` and
 * therefore wrong on any deployment that changed `DEMO_OPERATOR_PASSWORD`.
 *
 * The admin password may now appear, but only because it travels the same way:
 * out of the environment, through a server that refuses to answer under
 * `APP_ENV=production`, never through the repository. Nothing on this panel is
 * invented, which is the rule that survived intact.
 */

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { DemoAccounts } from '@/lib/types'

/*
 * Pin online mode: the offline branch names a concrete seat (`nv001`) because
 * the in-browser fake grants admin from the shape of an employee id, and these
 * cases are about what a real gateway hands over.
 */
vi.mock('@/lib/config', () => ({ isOfflineMode: false }))

import { DemoSignInHint } from './DemoSignInHint'

const WITHOUT_ADMIN: DemoAccounts = {
  otp: '123456',
  operatorPassword: 'alosm-demo',
  adminId: null,
  adminPassword: null,
}

const WITH_ADMIN: DemoAccounts = {
  otp: '123456',
  operatorPassword: 'alosm-demo',
  adminId: 'admin001',
  adminPassword: 'chin-ky-tu-tro-len',
}

function open(accounts: DemoAccounts | null, env: string | null = 'development') {
  const onFill = vi.fn()
  const view = render(
    <DemoSignInHint serverEnv={env} accounts={accounts} onFill={onFill} />,
  )
  return { onFill, ...view }
}

describe('DemoSignInHint', () => {
  // No `globals: true` in this project's vitest config, so renders would
  // otherwise stack across cases.
  afterEach(cleanup)

  it('says nothing on a production gateway', () => {
    expect(open(WITH_ADMIN, 'production').container.innerHTML).toBe('')
  })

  /*
   * Null is «the check has not answered», which covers both the moment before
   * the request lands and a gateway that never replied. Neither is proof of a
   * demo, and a hint that cannot prove it is talking to one has no business
   * printing sign-in details.
   */
  it('says nothing before it knows, and nothing if it never finds out', () => {
    expect(open(WITH_ADMIN, null).container.innerHTML).toBe('')
    expect(open(null).container.innerHTML).toBe('')
  })

  it('is folded away until asked for', () => {
    // Someone signing in already knows their own credential. The block is for
    // the one visit where they do not, so it must not sit open on every visit
    // after that — and `<details>` keeps the content findable while shut.
    const { container } = open(WITHOUT_ADMIN)
    const panel = container.querySelector('details')
    expect(panel?.open).toBe(false)
    expect(screen.getByText('Tài khoản dùng thử')).toBeTruthy()
  })

  it('covers every role a person can sign in as', () => {
    open(WITHOUT_ADMIN)
    for (const role of ['Khách hàng', 'Tổng đài viên', 'Quản trị viên']) {
      expect(screen.getByText(role)).toBeTruthy()
    }
  })

  it('prints what the gateway said, not what this file used to say', () => {
    // The operator password was the literal `alosm-demo` here. A deployment
    // that set `DEMO_OPERATOR_PASSWORD` to anything else got a login screen
    // confidently telling people the wrong thing.
    open({ ...WITHOUT_ADMIN, otp: '778899', operatorPassword: 'mot-mat-khau-khac' })

    expect(screen.getByText('OTP 778899')).toBeTruthy()
    expect(screen.getByText('mot-mat-khau-khac')).toBeTruthy()
    expect(screen.queryByText('alosm-demo')).toBeNull()
  })

  it('still refuses to invent an admin password', () => {
    // `DEMO_ADMIN_ID` / `DEMO_ADMIN_PASSWORD` unset on this gateway. Inventing
    // a plausible value would be worse than the gap: someone would type it,
    // fail, and conclude the console is broken.
    const { container } = open(WITHOUT_ADMIN)

    expect(screen.getByText('liên hệ')).toBeTruthy()

    // On its own line, not in a `title`. A tooltip never opens on a touch
    // screen and needs a hover nobody has a reason to try, so «Tài khoản đã
    // seed sẵn · liên hệ» read as a broken button rather than as a deployment
    // that withheld the password — and the fix is two environment variables
    // the reader cannot guess at.
    expect(screen.getByText(/DEMO_ADMIN_ID/)).toBeTruthy()

    const secrets = [...container.querySelectorAll('dd span.font-mono')].map((n) => n.textContent)
    expect(secrets).toEqual(['OTP 123456', 'alosm-demo', 'liên hệ'])
  })

  it('offers no button for an account it does not have both halves of', () => {
    const { onFill } = open({ ...WITHOUT_ADMIN, adminId: 'admin001' })

    // An id with no password would fill one field and leave the other blank,
    // which reads as the form having failed.
    expect(screen.getByText('liên hệ')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Điền mật khẩu' })).toBeNull()
    expect(screen.getByText(/DEMO_ADMIN_PASSWORD/)).toBeTruthy()
    expect(onFill).not.toHaveBeenCalled()
  })

  it('says nothing about configuration once it is configured', () => {
    // The note exists to explain an absence. Leaving it up beside a working
    // button would read as an unresolved warning.
    const { container } = open(WITH_ADMIN)

    expect(container.textContent).not.toContain('DEMO_ADMIN_ID')
  })

  it('never prints the admin password, only fills it', () => {
    // The one real credential on this panel. Filling a `type="password"` field
    // gets it to the person who needs it without leaving it readable over a
    // shoulder or in a screenshot of the login page.
    const { container } = open(WITH_ADMIN)

    expect(screen.getByText('admin001')).toBeTruthy()
    expect(container.textContent).not.toContain('chin-ky-tu-tro-len')
    expect(screen.getByRole('button', { name: 'Điền mật khẩu' })).toBeTruthy()
  })

  it('hands over the password and nothing else', () => {
    // The account name is printed on the row and typed by hand: one field the
    // person fills themselves, so the panel saves the part nobody can remember
    // without becoming a one-press way into the administrator console.
    const { onFill } = open(WITH_ADMIN)

    fireEvent.click(screen.getByRole('button', { name: 'Điền mật khẩu' }))

    expect(onFill).toHaveBeenCalledWith('chin-ky-tu-tro-len')
  })

  it('still shows which account the password belongs to', () => {
    // Filling only the password is no help if the reader cannot see what to
    // type beside it.
    open(WITH_ADMIN)

    expect(screen.getByText('admin001')).toBeTruthy()
  })

  it('puts the button on the administrator row and nowhere else', () => {
    // The operator password is printed in full right there; a button beside a
    // value already on screen only adds a thing to explain.
    open(WITH_ADMIN)

    const buttons = screen.getAllByRole('button', { name: 'Điền mật khẩu' })
    expect(buttons).toHaveLength(1)
    expect(buttons[0].closest('div')?.textContent).toContain('Quản trị viên')
  })

  it('fills, and does not sign in', () => {
    // An affordance, not a one-click role switch: the person still presses
    // «Đăng nhập», and still sees which account they are about to use.
    const { onFill } = open(WITH_ADMIN)

    fireEvent.click(screen.getByRole('button', { name: 'Điền mật khẩu' }))

    expect(onFill).toHaveBeenCalledTimes(1)
  })

  it('tells the reader why they are seeing it', () => {
    open(WITHOUT_ADMIN)
    expect(screen.getByText(/Chỉ hiện trên bản dùng thử/)).toBeTruthy()
  })
})
