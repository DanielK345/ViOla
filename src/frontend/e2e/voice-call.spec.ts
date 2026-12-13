import { test, expect, type Page } from '@playwright/test'

/**
 * End-to-end proof for docs/PLAN.md Phase 3, P3.16 layer 3: two/three
 * independent browser contexts, fake media devices
 * (`playwright.config.ts`'s `--use-fake-device-for-media-stream
 * --use-fake-ui-for-media-permissions`), driving the real UI against the
 * real gateway — not a mocked socket or a mocked `RTCPeerConnection`
 * (`use-voice-call.test.ts` already proves the hook's own state machine and
 * signaling with both mocked; this is the only thing in the repo that
 * proves the two sides actually negotiate a real `RTCPeerConnection` with
 * each other over the wire, against the real backend from
 * docs/TASKS.md Phase 3 Task B).
 *
 * What this file does NOT prove, and must never be cited as proving: real
 * NAT traversal, real TURN relay, or that audio is actually audible. Both
 * browser contexts run on one machine on localhost — there is no NAT to
 * traverse and no reason ICE would ever need TURN here, so `getIceServers()`
 * succeeding and negotiation reaching `connected` only proves the signaling
 * protocol and `RTCPeerConnection` wiring are correct. The two-machine,
 * two-network manual test (P3.16 layer 4) is what proves TURN fallback and
 * real audio — this file is not a substitute for it and does not attempt to
 * be. That layer remains `INFRA_DEPLOYMENT_REQUIRED`.
 */

const CUSTOMER_PHONE = '0912345678'
const MASKED_PHONE = '0912***678'
const DEMO_OTP = '123456'
const OPERATOR_PASSWORD = 'viola-demo'

function composerOn(page: Page) {
  return page.getByLabel('Ô nhập câu trả lời')
}

function operatorComposerOn(page: Page) {
  return page.getByLabel('Ô nhắn cho khách hàng')
}

async function loginCustomer(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Bắt đầu đặt xe' }).click()
  await page.getByPlaceholder('09xx xxx xxx').fill(CUSTOMER_PHONE)
  await page.getByRole('button', { name: 'Gửi mã OTP' }).click()
  await page.getByPlaceholder('______').fill(DEMO_OTP)
  await page.getByRole('button', { name: 'Xác nhận & tiếp tục' }).click()
  await page.getByRole('button', { name: 'Bắt đầu cuộc gọi đặt xe' }).click()
  await expect(composerOn(page)).toBeVisible()
}

async function loginOperator(page: Page, employeeId: string) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Đăng nhập nội bộ' }).click()
  await page.getByPlaceholder('nv001').fill(employeeId)
  await page.locator('input[type="password"]').fill(OPERATOR_PASSWORD)
  await page.getByRole('button', { name: 'Đăng nhập' }).click()
}

/** Real WebRTC negotiation result, read from the DOM — not this app's own
 * derived state. `VoiceCallPanel` always renders a hidden `<audio>` element
 * bound to `voiceCall.remoteStream`; a live audio track on it is direct
 * evidence the peer connection actually carries a remote track, independent
 * of whether this app's own state-mapping code has a bug. */
async function hasLiveRemoteAudio(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const audio = document.querySelector('audio')
    const stream = audio?.srcObject as MediaStream | null
    return Boolean(stream && stream.getAudioTracks().some((track) => track.readyState === 'live'))
  })
}

test.describe('Voice call, WebRTC P2P + TURN fallback (Phase 3)', () => {
  test('customer and operator negotiate a real call end to end, with assignment gating, mute relay, reconnect, resolve, and text chat unaffected', async ({
    browser,
  }) => {
    // `--use-fake-ui-for-media-permissions` (playwright.config.ts) alone
    // does not reliably auto-grant the mic prompt under headless Chromium
    // (confirmed directly: `getUserMedia()` rejected with `NotAllowedError`
    // without this) — granting it here, through Playwright's own CDP-level
    // permission override, is what actually lets a fake-device stream
    // through.
    const contextOptions = { permissions: ['microphone'] }
    const customerCtx = await browser.newContext(contextOptions)
    const operatorCtx = await browser.newContext(contextOptions)
    const otherOperatorCtx = await browser.newContext(contextOptions)
    const customer = await customerCtx.newPage()
    const operator = await operatorCtx.newPage()
    const otherOperator = await otherOperatorCtx.newPage()

    // ── Setup: identical to realtime-chat.spec.ts through "connected" — a
    //      voice call is a layer on top of the same accepted handoff, not a
    //      separate flow with its own setup path. ──────────────────────────
    await loginCustomer(customer)
    await loginOperator(operator, 'nv-voice')
    await loginOperator(otherOperator, 'nv-voice-other')

    await composerOn(customer).fill('/transfer')
    await composerOn(customer).press('Enter')

    await expect(operator.getByText(MASKED_PHONE).first()).toBeVisible()
    await operator.getByRole('button', { name: 'Tiếp nhận' }).click()

    await expect(customer.getByText('Tổng đài viên đang trực tiếp hỗ trợ')).toBeVisible()
    await expect(operator.getByText('Trò chuyện trực tiếp')).toBeVisible()

    // ── Assignment gating: an operator who never accepted this row gets no
    //      call control at all — never mind whether a request would be
    //      refused server-side, the button must not even render. ──────────
    await expect(otherOperator.getByText(MASKED_PHONE).first()).toBeVisible()
    await otherOperator.getByText(MASKED_PHONE).first().click()
    await expect(otherOperator.getByLabel('Bắt đầu gọi thoại')).not.toBeVisible()

    // ── 1. Customer starts the call. TURN credentials are requested with
    //      the queue entry id (item 4), never in a cached/global shape —
    //      but not by this click alone: the caller only builds its peer
    //      connection (and so only fetches TURN credentials) once it
    //      receives `voice.accept` back (`use-voice-call.ts` — the offerer
    //      role is fixed to whoever invited, but the offer itself, and the
    //      ICE server lookup that precedes it, waits for the other side to
    //      pick up). The listener is armed here so it cannot miss the
    //      request once the operator accepts below, but it is only awaited
    //      after that click — awaiting it right here would wait forever for
    //      a request nothing has triggered yet. ─────────────────────────────
    const turnRequest = customer.waitForRequest(
      (request) => request.url().includes('/voice/turn-credentials'),
      { timeout: 20_000 },
    )
    await customer.getByLabel('Bắt đầu gọi thoại').click()

    // ── 2. Operator sees the incoming call and accepts — this is what
    //      actually triggers the caller's TURN credential fetch (above). ──
    await expect(operator.getByLabel('Cuộc gọi đến')).toBeVisible()
    await operator.getByLabel('Chấp nhận cuộc gọi').click()

    const turnReq = await turnRequest
    expect(turnReq.url()).toMatch(/queueEntryId=HO-/)

    // ── 3. Both sides reach `connected` — the UI only shows this text once
    //      `RTCPeerConnection.oniceconnectionstatechange` has actually
    //      reported `connected`/`completed` (`use-voice-call.ts`), and a
    //      real remote audio track has actually arrived — two independent
    //      pieces of evidence, not one. ────────────────────────────────────
    await expect(customer.getByText('Đang trong cuộc gọi')).toBeVisible({ timeout: 20_000 })
    await expect(operator.getByText('Đang trong cuộc gọi')).toBeVisible({ timeout: 20_000 })
    await expect.poll(() => hasLiveRemoteAudio(customer), { timeout: 10_000 }).toBe(true)
    await expect.poll(() => hasLiveRemoteAudio(operator), { timeout: 10_000 }).toBe(true)

    // ── 4. Mute is local and relayed — the other side's UI reflects it. ──
    await customer.getByLabel('Tắt tiếng').click()
    await expect(operator.getByText('Đầu bên kia đang tắt tiếng.')).toBeVisible()
    await customer.getByLabel('Bật tiếng').click()
    await expect(operator.getByText('Đầu bên kia đang tắt tiếng.')).not.toBeVisible()

    // ── 5. Text chat keeps working during an active voice call — the
    //      parallel fallback the product decision requires is not disabled
    //      by a call being in progress. ───────────────────────────────────
    const duringCallMessage = 'Nhắn được trong lúc đang gọi'
    await composerOn(customer).fill(duringCallMessage)
    await composerOn(customer).press('Enter')
    await expect(
      operator.getByLabel('Trò chuyện trực tiếp với tổng đài viên').getByText(duringCallMessage),
    ).toBeVisible()

    // ── 6. Transient network drop, not a reload: the signaling socket must
    //      reconnect on its own (same `config.reconnect*` backoff every
    //      other socket in this codebase uses). Proven by exercising the
    //      channel afterward, not by asserting an exact intermediate UI
    //      state — a real drop's effect on an active `RTCPeerConnection`'s
    //      already-established UDP path is not guaranteed to be visible the
    //      same way a WebSocket's is, so what actually matters here is that
    //      the call did not end and signaling still works, not that a
    //      "reconnecting" label was caught mid-flight. ─────────────────────
    await customerCtx.setOffline(true)
    await customerCtx.setOffline(false)
    await expect(customer.getByText('Đang trong cuộc gọi')).toBeVisible({ timeout: 20_000 })
    await operator.getByLabel('Tắt tiếng').click()
    await expect(customer.getByText('Đầu bên kia đang tắt tiếng.')).toBeVisible({
      timeout: 10_000,
    })
    await operator.getByLabel('Bật tiếng').click()
    await expect(customer.getByText('Đầu bên kia đang tắt tiếng.')).not.toBeVisible()

    // ── 7. Hangup cleanup: both sides leave `connected`, and the remote
    //      audio element is actually released, not just hidden — item 8's
    //      "no lingering audio" requirement checked at the DOM level. ──────
    await operator.getByLabel('Kết thúc cuộc gọi thoại').click()
    await expect(operator.getByText('Đang trong cuộc gọi')).not.toBeVisible()
    await expect(customer.getByText('Đang trong cuộc gọi')).not.toBeVisible()
    await expect.poll(() => hasLiveRemoteAudio(customer)).toBe(false)
    await expect.poll(() => hasLiveRemoteAudio(operator)).toBe(false)

    // ── 8. `ended` is re-enterable, not stuck (P3.8) — a second call must
    //      work without any page reload. ──────────────────────────────────
    await customer.getByLabel('Bắt đầu gọi thoại').click()
    await expect(operator.getByLabel('Cuộc gọi đến')).toBeVisible()
    await operator.getByLabel('Chấp nhận cuộc gọi').click()
    await expect(customer.getByText('Đang trong cuộc gọi')).toBeVisible({ timeout: 20_000 })
    await expect(operator.getByText('Đang trong cuộc gọi')).toBeVisible({ timeout: 20_000 })

    // ── 9. Resolve while a call is active closes it on both sides — and
    //      leaves no further signaling surface in the UI at all (the panel
    //      itself stops rendering once `voiceCallAvailable` goes false),
    //      which is what "không thể signaling sau resolved" means from the
    //      UI's side; the server's own authorization re-check on
    //      `/ws/voice` is Task B's contract test to prove, not this one's. ─
    await operator.getByLabel('Đánh dấu cuộc trò chuyện đã xử lý').click()
    await expect(customer.getByText('Đang trong cuộc gọi')).not.toBeVisible({ timeout: 20_000 })
    await expect(operator.getByLabel('Bắt đầu gọi thoại')).not.toBeVisible()
    await expect(customer.getByLabel('Bắt đầu gọi thoại')).not.toBeVisible()
  })
})
