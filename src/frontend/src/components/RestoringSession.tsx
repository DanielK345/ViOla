import { StageShell } from './StageShell'

/**
 * Held for the length of one `GET /api/v1/auth/me`.
 *
 * v2 has no router, so there is no route guard to pause — `App.tsx` picks the
 * console straight from `user.role`, and a reload arrives with `user === null`
 * for exactly as long as the gateway takes to answer. Drawing the landing
 * screen in that gap is what told the customer they had been signed out.
 *
 * Deliberately quiet: a spinner that flashes for 30ms reads as a glitch, so
 * this keeps the stage on screen and only says what is happening for anyone
 * whose connection makes the wait long enough to notice.
 */
export function RestoringSession() {
  return (
    <StageShell>
      <main
        className="relative z-10 flex w-full flex-1 items-center justify-center px-4 py-4"
        role="status"
        aria-live="polite"
      >
        <p className="text-[0.9rem] font-semibold text-[#7fe0e0]/70">Đang khôi phục phiên…</p>
      </main>
    </StageShell>
  )
}
