import React, { useEffect, useRef, useState } from 'react'
import { AlertCircle } from 'lucide-react'

import { ApiError, api } from '@/api'
import { useAuth } from '@/auth/auth-context'
import { isOfflineMode } from '@/lib/config'
import type { DemoAccounts } from '@/lib/types'
import { DemoSignInHint } from './DemoSignInHint'

type Tab = 'customer' | 'staff'

const staffLabels: Record<string, string> = { admin: 'Quản trị', operator: 'Tổng đài viên' }

interface LoginScreenProps {
  initialTab: Tab
  onBack: () => void
}

/**
 * Sign-in, against the gateway.
 *
 * Two forms, one rule: **the server decides the role**. The tab picks which
 * credential is being offered, never which console follows — a client that
 * could choose its own role would be choosing its own permissions. Whatever
 * `AuthUser.role` comes back is what `App` renders, and every request behind
 * it is authorized again on the server.
 *
 * `VITE_API_MODE=fake` swaps the gateway for the in-browser fake
 * (`api/fake/fake-client.ts`) — same calls, same contract, no network.
 */
export const LoginScreen: React.FC<LoginScreenProps> = ({ initialTab, onBack }) => {
  const [tab, setTab] = useState<Tab>(initialTab)

  /**
   * Which environment the gateway says it is, for the demo hint below.
   *
   * Asked rather than assumed. A build flag would be the wrong signal — the
   * production *build* is what the demo deployment runs too — so the only
   * honest answer comes from the server. Failure leaves it `null`, and the
   * hint stays hidden: sign-in details are not something to print on a guess.
   */
  const [serverEnv, setServerEnv] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    void api()
      .serverEnv()
      .then((env) => live && setServerEnv(env))
      .catch(() => live && setServerEnv(null))
    return () => {
      live = false
    }
  }, [])

  /**
   * Sign-in details, from the gateway rather than from this bundle.
   *
   * `null` means «not answered», which covers both the moment before the
   * request lands and a gateway that never replied — the hint stays hidden for
   * either, on the same reasoning as `serverEnv`.
   */
  const [accounts, setAccounts] = useState<DemoAccounts | null>(null)
  useEffect(() => {
    let live = true
    void api()
      .getDemoAccounts()
      .then((value) => live && setAccounts(value))
      .catch(() => live && setAccounts(null))
    return () => {
      live = false
    }
  }, [])

  /**
   * The password «Điền mật khẩu» wrote, if any.
   *
   * The password only. The account name is printed on the row beside the
   * button and is typed by hand — one field the person fills themselves, so
   * the panel is a convenience for the part nobody can remember rather than a
   * one-press way into the administrator console.
   *
   * Held here rather than in `StaffLogin` because the panel is that form's
   * sibling. Keyed by a counter so pressing the button twice fills again:
   * without it, clearing the field and pressing once more would look like the
   * button had stopped working.
   */
  const [prefill, setPrefill] = useState<{ password: string; nonce: number } | null>(null)

  return (
    <div className="flex w-full max-w-md flex-col justify-center py-10">
      <div className="overflow-hidden rounded-2xl border border-[#d3e9e9] bg-white shadow-[0_18px_45px_-24px_rgba(8,56,58,0.45)]">
        <div
          role="tablist"
          aria-label="Chọn vai trò"
          className="grid grid-cols-2 border-b border-[#e3f2f2]"
        >
          {(
            [
              ['customer', 'Khách hàng'],
              ['staff', staffLabels[import.meta.env.MODE] ?? 'Nội bộ'],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              role="tab"
              type="button"
              aria-selected={tab === value}
              onClick={() => setTab(value)}
              className={`min-h-13 cursor-pointer text-[0.95rem] font-extrabold transition-colors ${
                tab === value
                  ? 'border-b-2 border-[#1f7e7e] text-[#186a6a]'
                  : 'text-[#456669] hover:bg-[#f2fbfb]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="px-5 py-6">
          {tab === 'customer' ? <CustomerLogin /> : <StaffLogin prefill={prefill} />}

          <DemoSignInHint
            serverEnv={serverEnv}
            accounts={accounts}
            onFill={(password) => {
              // The staff form is the only one this fills, so switch to it —
              // otherwise the button appears to do nothing while the customer
              // tab is showing.
              setTab('staff')
              setPrefill((previous) => ({ password, nonce: (previous?.nonce ?? 0) + 1 }))
            }}
          />

          <p className="mt-6 border-t border-[#e3f2f2] pt-4 text-center text-[0.85rem]">
            <button
              type="button"
              onClick={onBack}
              className="cursor-pointer font-bold text-[#186a6a] hover:text-[#08383a]"
            >
              ← Quay lại trang chủ
            </button>
          </p>
        </div>
      </div>
    </div>
  )
}

const Field: React.FC<
  React.InputHTMLAttributes<HTMLInputElement> & {
    label: string
    hint?: string
    /** Named rather than `ref`, so this stays a plain function component. */
    inputRef?: React.Ref<HTMLInputElement>
  }
> = ({ label, hint, inputRef, ...inputProps }) => (
  <label className="flex flex-col gap-1.5">
    <span className="text-[0.8rem] font-bold text-[#08383a]">{label}</span>
    <input
      {...inputProps}
      ref={inputRef}
      className="h-11 rounded-xl border border-[#b9dcdc] bg-white px-3 text-[0.95rem] text-[#08383a] outline-none placeholder:text-[#8fb4b6] focus:border-[#1f7e7e] focus:ring-2 focus:ring-[#40c0c0]/45"
    />
    {hint && <span className="text-[0.75rem] text-[#456669]">{hint}</span>}
  </label>
)

const SubmitBtn: React.FC<React.ButtonHTMLAttributes<HTMLButtonElement>> = ({
  children,
  ...buttonProps
}) => (
  <button
    {...buttonProps}
    className="h-12 cursor-pointer rounded-xl bg-[#1f7e7e] text-[0.95rem] font-extrabold text-white transition-colors hover:bg-[#186a6a] disabled:cursor-not-allowed disabled:bg-[#a8ecec] disabled:text-[#456669]"
  >
    {children}
  </button>
)

const ErrorNote: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="flex items-start gap-2 rounded-xl border border-[#f0c4c0] bg-[#fdf0ef] px-3 py-2 text-[0.82rem] font-semibold text-[#c0332a]">
    <AlertCircle size={15} className="mt-0.5 flex-none" />
    {children}
  </p>
)

const CustomerLogin: React.FC = () => {
  const { signIn } = useAuth()
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [otp, setOtp] = useState('')
  const [otpSent, setOtpSent] = useState(false)
  const [twoFactorToken, setTwoFactorToken] = useState<string | null>(null)
  const [twoFactorCode, setTwoFactorCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  async function sendOtp() {
    setPending(true)
    setError(null)
    try {
      await api().requestOtp(phone)
      setOtpSent(true)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Không gửi được mã OTP.')
    } finally {
      setPending(false)
    }
  }

  async function verify() {
    setPending(true)
    setError(null)
    try {
      signIn(await api().verifyOtp(phone, otp))
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Xác thực không thành công.')
    } finally {
      setPending(false)
    }
  }

  async function loginWithPassword() {
    setPending(true)
    setError(null)
    try {
      const result = await api().loginCustomer(phone, password)
      if ('twoFactorRequired' in result) setTwoFactorToken(result.pendingToken)
      else signIn(result)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Đăng nhập không thành công.')
    } finally {
      setPending(false)
    }
  }

  async function verifyTwoFactor() {
    if (!twoFactorToken) return
    setPending(true)
    setError(null)
    try {
      signIn(await api().verifyTwoFactorLogin(twoFactorToken, twoFactorCode))
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Xác thực không thành công.')
    } finally {
      setPending(false)
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (isOfflineMode) void (otpSent ? verify() : sendOtp())
        else if (twoFactorToken) void verifyTwoFactor()
        else void loginWithPassword()
      }}
    >
      <Field
        label="Số điện thoại"
        type="tel"
        inputMode="tel"
        autoComplete="tel"
        placeholder="09xx xxx xxx"
        value={phone}
        onChange={(event) => setPhone(event.target.value)}
        hint="Số này chỉ dùng để liên hệ về chuyến đi, và được che trước khi lưu."
      />

      {!isOfflineMode && twoFactorToken ? (
        <>
          <Field
            label="Mã xác thực 2 bước"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            placeholder="______"
            value={twoFactorCode}
            onChange={(event) => setTwoFactorCode(event.target.value.replace(/\D/g, ''))}
          />
          <SubmitBtn type="submit" disabled={pending || twoFactorCode.length !== 6}>
            {pending ? 'Đang xác thực…' : 'Xác nhận & tiếp tục'}
          </SubmitBtn>
          <button type="button" className="text-sm font-bold text-[#186a6a]" onClick={() => {
            setTwoFactorToken(null)
            setTwoFactorCode('')
          }}>
            Quay lại đăng nhập
          </button>
        </>
      ) : !isOfflineMode ? (
        <>
          <Field
            label="Mật khẩu"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <SubmitBtn type="submit" disabled={pending || phone.trim().length < 8 || !password}>
            {pending ? 'Đang đăng nhập…' : 'Đăng nhập'}
          </SubmitBtn>
        </>
      ) : !otpSent ? (
        <SubmitBtn type="submit" disabled={pending || phone.trim().length < 9}>
          {pending ? 'Đang gửi…' : 'Gửi mã OTP'}
        </SubmitBtn>
      ) : (
        <>
          <Field
            label="Mã OTP (6 số)"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            placeholder="______"
            value={otp}
            onChange={(event) => setOtp(event.target.value.replace(/\D/g, ''))}
            hint={isOfflineMode ? 'Chế độ mô phỏng: nhập 123456.' : 'Mã có hiệu lực trong 2 phút.'}
          />
          <SubmitBtn type="submit" disabled={pending || otp.length < 6}>
            {pending ? 'Đang xác thực…' : 'Xác nhận & tiếp tục'}
          </SubmitBtn>
          <button
            type="button"
            onClick={() => void sendOtp()}
            disabled={pending}
            className="cursor-pointer text-[0.85rem] font-bold text-[#186a6a] hover:text-[#08383a] disabled:text-[#8fb4b6]"
          >
            Gửi lại mã
          </button>
        </>
      )}

      {error && <ErrorNote>{error}</ErrorNote>}
    </form>
  )
}

/**
 * One form for operators and admins.
 *
 * Which console the sign-in leads to is decided by the role the gateway
 * returns, not by anything typed here.
 */
const StaffLogin: React.FC<{
  prefill: { password: string; nonce: number } | null
}> = ({ prefill }) => {
  const { signIn } = useAuth()
  const [employeeId, setEmployeeId] = useState('')
  const [password, setPassword] = useState('')
  const [twoFactorToken, setTwoFactorToken] = useState<string | null>(null)
  const [twoFactorCode, setTwoFactorCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const employeeIdRef = useRef<HTMLInputElement>(null)

  /**
   * The password only, and never the account name.
   *
   * Whatever is already typed in the id field stays — the person is the one
   * choosing which account to sign in as, and the panel is only saving them
   * from a password nobody could be expected to remember. Focus moves to the
   * id so the next keystroke lands where the remaining work is.
   */
  useEffect(() => {
    if (!prefill) return
    setPassword(prefill.password)
    setError(null)
    employeeIdRef.current?.focus()
  }, [prefill])

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        setPending(true)
        setError(null)
        const task = twoFactorToken
          ? api().verifyTwoFactorLogin(twoFactorToken, twoFactorCode).then(signIn)
          : api().loginOperator(employeeId, password).then((result) => {
              if ('twoFactorRequired' in result) setTwoFactorToken(result.pendingToken)
              else signIn(result)
            })
        void task
          .catch((cause: unknown) => {
            setError(cause instanceof ApiError ? cause.message : 'Đăng nhập không thành công.')
          })
          .finally(() => setPending(false))
      }}
    >
      {twoFactorToken ? (
        <>
          <Field
            label="Mã xác thực 2 bước"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            placeholder="______"
            value={twoFactorCode}
            onChange={(event) => setTwoFactorCode(event.target.value.replace(/\D/g, ''))}
          />
          <SubmitBtn type="submit" disabled={pending || twoFactorCode.length !== 6}>
            {pending ? 'Đang xác thực…' : 'Xác nhận & tiếp tục'}
          </SubmitBtn>
          <button type="button" className="text-sm font-bold text-[#186a6a]" onClick={() => {
            setTwoFactorToken(null)
            setTwoFactorCode('')
          }}>
            Quay lại đăng nhập
          </button>
        </>
      ) : (
        <>
          <Field
            label={isOfflineMode ? 'Mã nhân viên' : 'Số điện thoại'}
            type={isOfflineMode ? 'text' : 'tel'}
            inputMode={isOfflineMode ? undefined : 'tel'}
            autoComplete={isOfflineMode ? 'username' : 'tel'}
            placeholder={isOfflineMode ? 'nv001' : '09xx xxx xxx'}
            inputRef={employeeIdRef}
            value={employeeId}
            onChange={(event) => setEmployeeId(event.target.value)}
          />
          <Field
            label="Mật khẩu"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            hint={isOfflineMode ? 'Chế độ mô phỏng: mật khẩu alosm-demo.' : undefined}
          />
          <SubmitBtn type="submit" disabled={pending || employeeId.trim().length === 0 || !password}>
            {pending ? 'Đang đăng nhập…' : 'Đăng nhập'}
          </SubmitBtn>
        </>
      )}
      <p className="text-[0.76rem] text-[#456669]">
        Tổng đài viên vào hàng đợi; quản trị viên vào bảng vận hành. Vai trò do máy chủ quyết định.
        {isOfflineMode && ' Chế độ mô phỏng: mã bắt đầu bằng «ad» được cấp quyền quản trị.'}
      </p>

      {error && <ErrorNote>{error}</ErrorNote>}
    </form>
  )
}
