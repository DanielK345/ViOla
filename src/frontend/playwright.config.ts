import { defineConfig, devices } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'

/**
 * Realtime-chat E2E (docs/PLAN.md Phase 2, P2.11(b)).
 *
 * Two real servers, not mocks: the gateway with every provider on `fake`
 * (STT/TTS/LLM/geocoder — see `src/viola_api/config.py` defaults, no
 * credentials needed) and no `DATABASE_URL` (in-memory stores, same
 * trade-off `CallStateStore`'s own docstring names), plus the actual Vite
 * dev server in `http` mode. A mocked-socket test proves the client's own
 * state machine; it cannot prove two browsers actually exchange a message
 * through the real backend, which is what P2.11(b) exists to prove.
 *
 * The venv path is hardcoded rather than relying on `python` resolving on
 * PATH — this repo's own scripts (`scripts/setup_hooks.ps1`, `Makefile`)
 * already assume the Windows dev environment; the backend has no reason to
 * behave differently here.
 */
const repoRoot = path.resolve(import.meta.dirname, '..')
const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe')

// Fail fast, not fifteen minutes into a confusing timeout: without this, a
// missing `.env.local` leaves the app silently on its `fake`/offline default
// (the "Mô phỏng" badge), and every subsequent step fails somewhere
// unrelated-looking instead of here, at the one place that actually knows
// what's wrong.
const envLocalPath = path.join(import.meta.dirname, '.env.local')
if (!existsSync(envLocalPath) || !/^VITE_API_MODE=http\s*$/m.test(readFileSync(envLocalPath, 'utf8'))) {
  throw new Error(
    'web-v2/.env.local must set VITE_API_MODE=http for this E2E suite to run against ' +
      'the real gateway instead of the offline fake client. Create it (see ' +
      '.env.example) with at least:\n\n  VITE_API_MODE=http\n\n' +
      "It's gitignored on purpose — this is a one-time local setup step, not something to commit.",
  )
}

export default defineConfig({
  testDir: './e2e',
  // Three real browser contexts, each a genuine OTP/login + WebSocket round
  // trip against the real gateway (not mocked) — measured 13-30s just for
  // steps 1-4 on this machine. 30s (Playwright's default) cut the test off
  // mid-run before it reached step 5; this has real headroom instead of
  // being tuned to exactly what one run happened to need.
  timeout: 120_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:5175',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        // headless: false here does NOT mean a visible window — it means
        // "let `--headless=old` in launchOptions.args below be the only
        // thing controlling headlessness" (Playwright's own `headless: true`
        // injects `--headless=new`, and a second/conflicting `--headless=*`
        // from us is not reliably guaranteed to win over its own).
        //
        // Three things were tried and ruled out or combined to get here,
        // each diagnosed directly rather than guessed (a temporary
        // `getUserMedia()` trace in `use-voice-call.ts`, removed once this
        // was confirmed):
        //  1. Headed (`headless: false` alone, no `--headless=old`): three
        //     contexts each open a real OS window, and whichever last took
        //     focus stole it from the others — an unfocused window left
        //     `getUserMedia()` pending forever, neither resolving nor
        //     rejecting.
        //  2. New headless (plain `headless: true`) rejected outright with
        //     `NotSupportedError`, regardless of constraints (even bare
        //     `{ audio: true }`) and regardless of a permission grant — new
        //     headless's audio service does not support this fake device at
        //     all, not a permission gap.
        //  3. Old headless (`--headless=old`) got past that, but then
        //     rejected with `NotAllowedError` instead — `--use-fake-ui-for-
        //     media-permissions` alone does not reliably auto-grant the mic
        //     prompt here. The context-level `permissions: ['microphone']`
        //     grant in voice-call.spec.ts's `browser.newContext()` calls
        //     (Playwright's own CDP-level override, not a Chromium flag) is
        //     what closes that last gap.
        headless: false,
        //
        // Phase 3 voice-call E2E (P3.16 layer 3) needs a real
        // `getUserMedia()` to succeed and produce audio-carrying tracks.
        // Set on the project's own `use`, not the top-level one: the
        // project spreads `devices['Desktop Chrome']` into its own `use`
        // block, and that block does not reliably inherit `launchOptions`
        // from the top-level `use` in this Playwright version — found by
        // tracing why `getUserMedia()` kept rejecting even with the
        // top-level flag set. Inert unless a test actually calls
        // `getUserMedia`, so the existing realtime-chat spec (text-only,
        // never touches the mic in a way its assertions depend on) is
        // unaffected.
        launchOptions: {
          args: [
            '--headless=old',
            '--use-fake-device-for-media-stream',
            '--use-fake-ui-for-media-permissions',
          ],
        },
      },
    },
  ],
  webServer: [
    {
      command: `"${venvPython}" -m uvicorn viola_api.main:app --port 8000`,
      cwd: repoRoot,
      port: 8000,
      // Explicitly blank, overriding whatever the repo root's own `.env`
      // sets (found the hard way: it points at a local Postgres with
      // pre-existing, partially-seeded rows from other manual testing — one
      // had a `HandoffPayload` missing required fields, which crashed
      // *every* operator's queue listing, not just this test's). `Settings`
      // reads `os.environ` first and `.env` only as a fallback, so an actual
      // env var here reliably wins — unlike Vite's `import.meta.env`, this
      // is a plain Python process reading `os.environ` directly.
      //
      // Phase 3 voice call: `TURN_SHARED_SECRET`/`TURN_EXTERNAL_IP` are
      // test-only fixed strings, never the deployment's real values — this
      // suite never starts coturn and never needs a reachable TURN server
      // (two Playwright contexts on localhost negotiate host/srflx
      // candidates directly; nothing here exercises real relay). They only
      // need to be non-empty so `GET /voice/turn-credentials` returns 200
      // instead of 503 "TURN chưa được cấu hình."
      env: {
        DATABASE_URL: '',
        TURN_SHARED_SECRET: 'e2e-test-only-not-a-real-secret',
        TURN_EXTERNAL_IP: '127.0.0.1',
      },
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
      stdout: 'pipe',
      stderr: 'pipe',
    },
    {
      // `VITE_API_MODE=http` comes from `web-v2/.env.local` (gitignored, per
      // the project's own README setup instructions — `cp .env.example
      // .env.local`), not from `env:` here. Vite's dev server does not merge
      // an ambient process env var into `import.meta.env` reliably through
      // the `npm run dev` → `vite` process chain; passing it that way here
      // silently left the app on its `fake` default (confirmed by the "Mô
      // phỏng" badge showing up even with `env` set). `.env.local` is the
      // one mechanism Vite documents and the one this repo's other
      // instructions already assume a developer has set up locally.
      command: 'npm run dev',
      cwd: import.meta.dirname,
      port: 5175,
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
      stdout: 'pipe',
      stderr: 'pipe',
    },
  ],
})
