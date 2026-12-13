import { test, expect, type Page } from '@playwright/test'

/**
 * End-to-end proof for docs/PLAN.md Phase 2, P2.11(b): two independent
 * browser contexts (no shared cookies/localStorage — a real "two browsers"
 * simulation, not two tabs of one session), driving the actual UI against
 * the real gateway (`playwright.config.ts` starts both), not a mocked
 * socket. A mocked-socket unit test (`use-call.test.tsx`,
 * `use-operator-chat.test.tsx`) proves each side's own state machine; this
 * is the only thing in the repo that proves the two sides actually agree
 * with each other over the wire.
 *
 * Auth tokens in this app are deliberately memory-only (never written to
 * `localStorage` — `api/session-token.ts`), so a literal page reload always
 * discards a session; there is no "resume as the same customer after F5"
 * capability in the client today, and this test does not pretend there is
 * one. What it verifies instead, honestly:
 *   - customer: a *transient* network drop (not a reload) mid-conversation
 *     — the socket reconnects on its own (ADR 0006) and no message is lost,
 *     because the React state never disappeared.
 *   - operator: a literal reload + re-login + reopening the same
 *     already-accepted row — a genuine fresh mount that has to ask the
 *     server for the transcript again (`chat.snapshot`), which is the
 *     stronger proof of the two.
 */

const CUSTOMER_PHONE = '0912345678'
// mask_phone: `${digits[:4]}***${digits[-3:]}` (src/viola_domain/pii.py) —
// computed the same way the server will, not guessed.
const MASKED_PHONE = '0912***678'
const DEMO_OTP = '123456'
const OPERATOR_PASSWORD = 'viola-demo'

function composerOn(page: Page) {
  // Not a placeholder-text locator on purpose: the same field's placeholder
  // changes across this exact test (`Nhập câu trả lời hoặc địa chỉ...` before
  // connect, `Nhắn cho tổng đài viên...` after, `Cuộc trò chuyện đã kết
  // thúc` once closed — WebLayout.tsx/AppLayout.tsx), so a placeholder
  // locator resolves to zero elements the moment `chat` connects. Found this
  // the hard way — see `aria-label="Ô nhập câu trả lời"` on the input itself.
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
  // The real gateway session must be open before a command sent here means
  // anything — `text.input`/`handoff.request` queue until the socket opens
  // (`call-socket.ts`), so this is a correctness wait, not a cosmetic one.
  await expect(composerOn(page)).toBeVisible()
}

async function loginOperator(page: Page, employeeId: string) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Đăng nhập nội bộ' }).click()
  await page.getByPlaceholder('nv001').fill(employeeId)
  await page.locator('input[type="password"]').fill(OPERATOR_PASSWORD)
  await page.getByRole('button', { name: 'Đăng nhập' }).click()
}

test.describe('Realtime two-way human chat (Phase 2)', () => {
  test('customer and operator exchange messages end to end, with reconnect and access control', async ({
    browser,
  }) => {
    const customerCtx = await browser.newContext()
    const operatorCtx = await browser.newContext()
    const otherOperatorCtx = await browser.newContext()
    const customer = await customerCtx.newPage()
    const operator = await operatorCtx.newPage()
    const otherOperator = await otherOperatorCtx.newPage()

    // ── Setup: two accounts, two browsers, no shared session state. ────────
    //
    // `operatorTagOf` (queue-view-model.ts, display-only seat tag — not the
    // authorization identity) extracts digits anywhere in the employee id and
    // keeps only the last three, e.g. "primary" and "other" both containing
    // no digits fall back to the whole string uppercased, but an id like
    // "nv-e2e-primary" contains a stray "2" (from "e2e") and collapses to
    // "#002" — identical to "nv-e2e-other"'s "#002". Digit-free ids side-step
    // that collision entirely, without depending on a display-only quirk.
    await loginCustomer(customer)
    await loginOperator(operator, 'nv-primary')
    await loginOperator(otherOperator, 'nv-second')

    // ── 1. Customer requests transfer → pending. ────────────────────────────
    await composerOn(customer).fill('/transfer')
    await composerOn(customer).press('Enter')

    // ── 2. Operator sees the request and accepts it by clicking "Tiếp nhận"
    //      — the actual accept affordance, not just any point on the row
    //      (opening a WAITING row *is* accepting it — DispatcherLayout.tsx's
    //      handleSelectCall — but the button is what a real operator uses,
    //      and it's a more precise wait target than the masked-phone text,
    //      which renders identically before and after accept). ─────────────
    await expect(operator.getByText(MASKED_PHONE).first()).toBeVisible()
    await operator.getByRole('button', { name: 'Tiếp nhận' }).click()

    // ── 3. Both sides move to connected. ────────────────────────────────────
    await expect(customer.getByText('Tổng đài viên đang trực tiếp hỗ trợ')).toBeVisible()
    await expect(operator.getByText('Trò chuyện trực tiếp')).toBeVisible()

    // ── 4. Access control: a second operator must not be able to open the
    //      same call. Opening a row someone else holds is a no-op in the UI
    //      (`processing_nv2` branch of handleSelectCall); the server's
    //      `require_operator_assignment` is the authoritative enforcement
    //      (tests/contract/test_ws_chat.py), this only confirms the UI never
    //      exposes a read/write surface for it.
    //
    //      The masked-phone text alone is not proof this operator's own
    //      queue view has caught up to "already accepted" — it renders the
    //      same regardless of status. Waiting for "Tiếp nhận" to disappear
    //      from *their* screen is: it only renders while their own `entries`
    //      still shows the row WAITING, so its absence is the real
    //      synchronization point, not a fixed delay. ───────────────────────
    await expect(otherOperator.getByText(MASKED_PHONE).first()).toBeVisible()
    await expect(otherOperator.getByRole('button', { name: 'Tiếp nhận' })).toHaveCount(0)
    await otherOperator.getByText(MASKED_PHONE).first().click()
    await expect(otherOperator.getByText('Trò chuyện trực tiếp')).not.toBeVisible()
    await expect(operatorComposerOn(otherOperator)).not.toBeVisible()

    // Scoped to the live-chat panel specifically, on both sides — not a
    // bare page-wide `getByText`. An operator message is also `lastAgentLineOf`
    // (call-view-model.ts already treats `role: 'operator'` like `role:
    // 'agent'` for the customer's single "what did ViOla/the operator just
    // say" speech bubble, predating this feature), so the same text
    // legitimately renders twice on the customer's screen — a real,
    // pre-existing UI behavior, not a bug to work around by relaxing the
    // assertion.
    const customerPanel = customer.getByLabel('Trò chuyện trực tiếp với tổng đài viên')
    const operatorPanel = operator.getByLabel('Trò chuyện trực tiếp với tổng đài viên')

    // ── 5. Customer sends, operator receives realtime. ──────────────────────
    const customerMessage = 'Chào tổng đài viên, tôi cần hỗ trợ đặt xe'
    await composerOn(customer).fill(customerMessage)
    await composerOn(customer).press('Enter')
    await expect(operatorPanel.getByText(customerMessage)).toBeVisible()

    // ── 6. Operator sends, customer receives realtime. ──────────────────────
    const operatorMessage = 'Chào anh/chị, tôi đã tiếp nhận rồi ạ'
    await operatorComposerOn(operator).fill(operatorMessage)
    await operatorComposerOn(operator).press('Enter')
    await expect(customerPanel.getByText(operatorMessage)).toBeVisible()

    // ── 7. Order and sender correctness on both sides — same two bubbles,
    //      same order, read from the panel each side actually renders. ─────
    await expect(customerPanel).toContainText(customerMessage)
    await expect(customerPanel).toContainText(operatorMessage)
    const customerPanelText = await customerPanel.innerText()
    expect(customerPanelText.indexOf(customerMessage)).toBeLessThan(
      customerPanelText.indexOf(operatorMessage),
    )

    await expect(operatorPanel).toContainText(customerMessage)
    await expect(operatorPanel).toContainText(operatorMessage)
    const operatorPanelText = await operatorPanel.innerText()
    expect(operatorPanelText.indexOf(customerMessage)).toBeLessThan(
      operatorPanelText.indexOf(operatorMessage),
    )

    // ── 8. Customer-side transient disconnect: the socket must reconnect on
    //      its own and no prior message may disappear (ADR 0006). Not a page
    //      reload — see the file-level comment on why that would test
    //      something this client cannot actually do yet. ────────────────────
    await customerCtx.setOffline(true)
    await customerCtx.setOffline(false)
    await expect(composerOn(customer)).toBeEditable({ timeout: 20_000 })
    await expect(customerPanel).toContainText(customerMessage)
    await expect(customerPanel).toContainText(operatorMessage)

    const postReconnectMessage = 'Vẫn nghe được không ạ?'
    await composerOn(customer).fill(postReconnectMessage)
    await composerOn(customer).press('Enter')
    await expect(operatorPanel.getByText(postReconnectMessage)).toBeVisible()

    // ── 9. Operator-side reconnect: a genuine fresh mount (reload + re-login
    //      + reopen the same, already-mine row) must reload the full,
    //      redacted transcript from the server — not from any leftover React
    //      state, which a reload destroys entirely. Same employee id as
    //      setup: the server's `require_operator_assignment` (and this
    //      row's `acceptedByOperatorId`) is keyed on identity, not just
    //      "some operator reopened it" — logging back in as anyone else
    //      would correctly be refused, which is not what this step is
    //      testing. ─────────────────────────────────────────────────────
    await operator.reload()
    await loginOperator(operator, 'nv-primary')
    await expect(operator.getByText(MASKED_PHONE).first()).toBeVisible()
    await operator.getByText(MASKED_PHONE).first().click()
    const reloadedPanel = operator.getByLabel('Trò chuyện trực tiếp với tổng đài viên')
    await expect(reloadedPanel).toContainText(customerMessage)
    await expect(reloadedPanel).toContainText(operatorMessage)
    await expect(reloadedPanel).toContainText(postReconnectMessage)

    // ── 10. Operator resolves → both sides close. This drives the real
    //      `pending → connected → resolved` path: the "Xử lý xong" button
    //      (`DispatcherLayout`'s `handleResolveConversation`) calls
    //      `onResolveCall`, which is wired to `POST /queue/{id}/resolve`
    //      with `RESOLVED` (not the "Ngắt máy" dialog's `ABANDONED`
    //      default). Matched by `aria-label`, not text — the label is
    //      static, unlike the button's own visible text which switches to
    //      "Đang xử lý…" while the request is in flight. ─────────────────
    await operator.getByLabel('Đánh dấu cuộc trò chuyện đã xử lý').click()

    await expect(customer.getByText('Cuộc trò chuyện đã kết thúc')).toBeVisible()

    // The operator's own convention for "done" is different from the
    // customer's: a resolved/abandoned entry leaves the live list
    // (`DispatcherLayout`'s `calls`), so `activeCall` — and with it the whole
    // ticket detail panel, including the chat section — unmounts rather than
    // showing a disabled composer. Both are valid proof of the same
    // requirement (nothing further can be sent); they just look different
    // because each side's screen was already designed differently before
    // this feature existed.
    await expect(operator.getByText('Trò chuyện trực tiếp')).not.toBeVisible()
    await expect(operatorComposerOn(operator)).not.toBeVisible()

    // ── 11. Neither side can send after close. ──────────────────────────────
    await expect(composerOn(customer)).toBeDisabled()
  })
})
