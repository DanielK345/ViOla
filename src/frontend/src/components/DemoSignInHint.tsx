import React from 'react'
import { ChevronDown, KeyRound } from 'lucide-react'

import { isOfflineMode } from '@/lib/config'
import type { DemoAccounts } from '@/lib/types'

/**
 * What to type to get in, per role — folded away until asked for.
 *
 * Collapsed by default because of who is reading. Someone signing in already
 * knows their own credential; the block is for the one visit where they do
 * not, and an open panel of accounts would otherwise sit under the form on
 * every visit after that.
 *
 * `<details>` rather than a `useState` toggle: it opens on Enter and Space,
 * announces its own expanded state, and is found by in-page search even while
 * shut. None of that would come free from a div.
 *
 * Only ever shown on a demo gateway, and every value on it now comes **from
 * that gateway** (`GET /auth/demo-accounts`) rather than from this file. The
 * operator password used to be the literal `viola-demo` written here, which
 * was wrong on any deployment that changed `DEMO_OPERATOR_PASSWORD` — and a
 * hint that is wrong is worse than the gap it fills, because someone types it,
 * fails, and concludes the console is broken.
 *
 * That is also what lets the admin row carry a real password without one ever
 * entering the repository or the bundle. `DEMO_ADMIN_ID` and
 * `DEMO_ADMIN_PASSWORD` are unset by default, the endpoint refuses to answer
 * under `APP_ENV=production`, and with either half missing the row falls back
 * to «liên hệ» exactly as before. Nothing is invented here, ever.
 */

interface Row {
  role: string
  account: string
  /** Printed as-is. Absent on a row whose secret is filled rather than shown. */
  secret?: string
  /** Hover detail. Never the way a needed fact is delivered. */
  title?: string
  /**
   * The password this row's button writes into the form.
   *
   * The password only. The account name is printed beside it and typed by
   * hand, so the panel saves the part nobody can remember without becoming a
   * one-press way into the administrator console.
   */
  fill?: string
  /**
   * Why this row has no password, on its own line.
   *
   * A `title` was carrying this and a `title` is nobody's answer: it never
   * opens on a touch screen, and on a desktop it needs a hover the reader has
   * no reason to try. Somebody looking at «Tài khoản đã seed sẵn · liên hệ»
   * has no way to tell a deployment that withheld the password from a button
   * that is broken — and the fix is two environment variables they cannot
   * guess at.
   */
  note?: string
}

/** Sign-in is not the same in the two modes, so neither is the guidance. */
function rowsFor(offline: boolean, accounts: DemoAccounts): Row[] {
  const otp = accounts.otp ?? '—'
  const operatorPassword = accounts.operatorPassword ?? '—'
  // The fake grants admin from the shape of the employee id; a real gateway
  // grants it from the seeded account's own password.
  const operatorAccount = offline ? 'nv001' : 'Mã nhân viên bất kỳ'

  const rows: Row[] = [
    { role: 'Khách hàng', account: 'Số điện thoại bất kỳ', secret: `OTP ${otp}` },
    // No fill button: the operator password is printed right here, and a
    // button beside a value already on screen only adds a thing to explain.
    { role: 'Tổng đài viên', account: operatorAccount, secret: operatorPassword },
  ]

  if (accounts.adminId && accounts.adminPassword) {
    rows.push({
      role: 'Quản trị viên',
      account: accounts.adminId,
      // Deliberately not printed. The admin password is the one real
      // credential on this panel, and the button puts it straight into a
      // `type="password"` field — so it reaches the person who needs it
      // without ever being readable over their shoulder or in a screenshot of
      // the login page.
      fill: accounts.adminPassword,
    })
  } else {
    rows.push({
      role: 'Quản trị viên',
      account: 'Tài khoản đã seed sẵn',
      secret: 'liên hệ',
      note:
        'Máy chủ này chưa đặt DEMO_ADMIN_ID và DEMO_ADMIN_PASSWORD, nên không có gì để điền. ' +
        'Đặt hai biến đó (khớp tài khoản đã seed) thì dòng này thành nút điền mật khẩu.',
    })
  }
  return rows
}

export const DemoSignInHint: React.FC<{
  serverEnv: string | null
  accounts: DemoAccounts | null
  /** Writes the password into the staff form and switches to that tab. */
  onFill: (password: string) => void
}> = ({ serverEnv, accounts, onFill }) => {
  // Null while either check is in flight, and on a gateway that did not
  // answer. Staying quiet is the right failure: a hint that cannot prove it is
  // talking to a demo has no business printing sign-in details.
  if (serverEnv === null || serverEnv === 'production' || accounts === null) return null

  const rows = rowsFor(isOfflineMode, accounts)

  return (
    <details className="group mt-5 rounded-xl border border-[#e6c78f] bg-[#fffdf5] open:pb-3">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-xl p-3 text-[0.78rem] font-extrabold tracking-wide text-[#9c5a00] uppercase hover:bg-[#fff8e6] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9c5a00] [&::-webkit-details-marker]:hidden">
        <KeyRound size={13} className="flex-none" />
        Tài khoản dùng thử
        <ChevronDown
          size={14}
          aria-hidden="true"
          className="ml-auto flex-none transition-transform group-open:rotate-180"
        />
      </summary>

      {/* `pt-0.5` because the summary's own padding already ends the header —
          any more and the first row reads as a second block. */}
      <dl className="space-y-2 px-3 pt-0.5">
        {rows.map((row) => (
          <div
            key={row.role}
            title={row.title}
            className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5"
          >
            <dt className="text-[0.8rem] font-bold text-[#08383a]">{row.role}</dt>
            <dd className="flex flex-wrap items-baseline gap-x-1.5 text-[0.8rem] text-[#5c4408]">
              <span>{row.account}</span>
              <span aria-hidden="true" className="text-[#b08a3a]">
                ·
              </span>
              {row.secret !== undefined && (
                <span className="font-mono font-bold text-[#08383a]">{row.secret}</span>
              )}
              {row.fill !== undefined && (
                <button
                  type="button"
                  onClick={() => onFill(row.fill!)}
                  className="cursor-pointer rounded-md border border-[#e6c78f] bg-white px-2 py-0.5 text-[0.75rem] font-bold text-[#9c5a00] hover:bg-[#fff8e6] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#9c5a00]"
                >
                  Điền mật khẩu
                </button>
              )}
              {row.note && (
                <p className="w-full text-[0.72rem] leading-snug text-[#7a6220]">{row.note}</p>
              )}
            </dd>
          </div>
        ))}
      </dl>

      <p className="mx-3 mt-2.5 border-t border-[#f0dcae] pt-2 text-[0.72rem] leading-snug text-[#7a6220]">
        Chỉ hiện trên bản dùng thử. Máy chủ chạy ở chế độ <code>production</code> sẽ không hiển thị
        khối này.
      </p>
    </details>
  )
}
