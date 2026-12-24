import { useState } from 'react'
import { Headphones, Mic, ShieldAlert } from 'lucide-react'

import { AuthProvider, useAuth } from '@/auth/auth-context'
import { maskPhone } from '@/lib/pii'
import type { AuthUser } from '@/lib/types'

import { operatorTagOf } from './live/queue-view-model'
import { LandingScreen } from './components/LandingScreen'
import { LoginScreen } from './components/LoginScreen'
import { RestoringSession } from './components/RestoringSession'
import { StageShell } from './components/StageShell'
import { AdminConsole } from './live/admin-console'
import { CustomerConsole } from './live/customer-console'
import { CustomerHomeScreen } from './live/customer-home'
import { OperatorConsole } from './live/operator-console'
import { soundFx } from './utils/speech'

/**
 * ViOla v2 — the gg-studio prototype, driven by the real gateway.
 *
 * The prototype's three role tabs are gone. They were a demo device: one click
 * became another persona, which is exactly what a client must not be able to
 * do. **The role comes from the server.** `verify_otp` and the operator login
 * both return an `AuthUser` whose `role` the gateway decided, and that is the
 * only thing that picks a console here. Every request behind these screens is
 * authorized again server-side regardless of what this file renders.
 */
export default function App() {
  return (
    <AuthProvider>
      <Session />
    </AuthProvider>
  )
}

/**
 * The identity line in the chrome: each distinct value once, phone masked.
 *
 * An operator is known by their seat on every screen they touch — `nv001` is
 * the login, `#001` is what the board, the ticket and the chrome all call
 * them. The employee id still travels to the server untouched.
 */
function identityLine(user: AuthUser): string {
  const seat = user.role === 'operator' ? operatorTagOf(user.employeeId ?? user.displayName) : null
  const parts = seat
    ? [seat]
    : [user.displayName, user.phone ? maskPhone(user.phone) : null, user.employeeId]
  return [...new Set(parts.filter((part): part is string => Boolean(part)))].join(' · ')
}

function Session() {
  const { user, status, signOut } = useAuth()
  // Dev shortcuts only select the entry form. The authenticated user selects the console.
  const mode = import.meta.env.MODE
  const staff = mode === 'operator' || mode === 'admin'
  const initialScreen = staff || mode === 'user' ? 'login' : 'landing'
  const [entryScreen, setEntryScreen] = useState<'landing' | 'login'>(initialScreen)
  const [loginTab, setLoginTab] = useState<'customer' | 'staff'>(staff ? 'staff' : 'customer')
  // A customer lands on home, not mid-call. `null` means home; a string (even
  // empty) means a call is open, and a non-empty one is said into it.
  const [callOpening, setCallOpening] = useState<string | null>(null)

  /*
   * A reload cannot know whether it is signed in until the gateway answers.
   *
   * Without this the answer is assumed to be "no" for one request, the landing
   * screen is drawn, and the customer signs in again — the session was never
   * actually lost. `AuthProvider` resolves `restoring` either way within that
   * one request.
   */
  if (status === 'restoring') return <RestoringSession />

  if (!user) {
    return (
      <StageShell>
        <main className="relative z-10 flex w-full max-w-[1520px] flex-1 min-h-0 items-center justify-center px-4 py-4">
          {entryScreen === 'landing' ? (
            <LandingScreen
              onStart={() => {
                setLoginTab('customer')
                setEntryScreen('login')
                soundFx.playChime('click')
              }}
              onStaffLogin={() => {
                setLoginTab('staff')
                setEntryScreen('login')
                soundFx.playChime('click')
              }}
            />
          ) : (
            <LoginScreen initialTab={loginTab} onBack={() => setEntryScreen('landing')} />
          )}
        </main>
      </StageShell>
    )
  }

  const roleBadge = {
    customer: { icon: Mic, label: 'Khách đặt xe' },
    operator: { icon: Headphones, label: 'Tổng đài viên' },
    admin: { icon: ShieldAlert, label: 'Quản trị' },
    driver: { icon: Mic, label: 'Tài xế' },
  }[user.role]
  const RoleIcon = roleBadge.icon

  return (
    <StageShell
      identity={identityLine(user)}
      onSignOut={() => {
        signOut()
        setCallOpening(null)
        setLoginTab(staff ? 'staff' : 'customer')
        setEntryScreen(initialScreen)
      }}
      role={
        <span className="flex h-[30px] items-center gap-1.5 rounded-lg bg-[#1f7e7e] px-3 text-[12px] font-bold whitespace-nowrap text-white">
          <RoleIcon size={13} /> {roleBadge.label}
        </span>
      }
    >
      {user.role === 'customer' &&
        (callOpening === null ? (
          <CustomerHomeScreen onStartCall={(utterance) => setCallOpening(utterance ?? '')} />
        ) : (
          <CustomerConsole
            initialUtterance={callOpening}
            onEnded={() => setCallOpening(null)}
          />
        ))}
      {user.role === 'operator' && <OperatorConsole />}
      {user.role === 'admin' && <AdminConsole />}
      {user.role === 'driver' && (
        <main className="relative z-10 flex w-full flex-1 items-center justify-center px-4 py-10">
          <p className="max-w-md rounded-2xl border border-[#d3e9e9] bg-white p-6 text-center text-[0.95rem] font-semibold text-[#456669]">
            Ứng dụng tài xế nằm ngoài phạm vi MVP (AGENTS.md). Tài khoản này chưa có màn hình nào
            để vào.
          </p>
        </main>
      )}
    </StageShell>
  )
}
