import type { CallSnapshot } from './types'

/**
 * The words the call screen puts around the conversation.
 *
 * Kept out of the components for one reason: they are policy, not decoration.
 * A suggested phrase that the state machine will refuse teaches the customer
 * that saying things does not work — worse than offering nothing. So the list
 * is derived from the published state and every entry corresponds to a
 * transition the server will actually accept
 * (`docs/specs/03-conversation-flow.md`).
 */

export interface QuickSay {
  text: string
  alt?: boolean
}

/**
 * Always available: HITL on explicit request is an invariant, not a state.
 *
 * Safe to offer even while an address is being collected, and that is not an
 * accident of wording: `detect_handoff_request` runs in `ConversationMachine`
 * *before* the extractor (`machine.py:513`), and this exact phrase normalises
 * onto `"gap tong dai vien"` in `_HANDOFF_REQUESTS`. It escalates; it is never
 * read as a place.
 */
const ASK_FOR_HUMAN: QuickSay = { text: 'Cho tôi gặp tổng đài viên', alt: true }

/**
 * Asking ViOla to say the question again.
 *
 * Safe for the same reason as the escalation, and only since the gateway
 * learned to answer it: `detect_repeat_request` runs before the extractor
 * (`machine.py`), matches this phrase, and re-says the last line without
 * touching a slot. Before that guard existed this chip set the pickup to
 * «Ban nhạc Lai Anh Thuận», and it was removed. It is back because the
 * backend changed, not because the risk was re-judged.
 *
 * `tests/unit/test_repeat_contract.py` reads this exact string out of this
 * file and asserts the Python detector still matches it — the two live in
 * different languages, so the link has to be a test rather than a comment.
 */
const ASK_TO_REPEAT: QuickSay = { text: 'Nhắc lại giúp tôi', alt: true }

/**
 * «Tiếp tục gọi» in `EndCallDialog`, said back to the gateway.
 *
 * When the hang-up question came from the customer's own voice, the server is
 * holding `endRequest: 'PENDING'` and waiting for an answer. Closing the
 * dialog locally would leave it waiting, and the next thing said — an address,
 * most likely — would be read as the answer to it.
 *
 * There is no `end.decline` command: the machine already resolves this from a
 * plain utterance, so the button takes the route a quick-say chip takes. That
 * holds only while `detect_affirmation` reads this exact string as a denial,
 * which is what `tests/unit/test_repeat_contract.py` asserts.
 */
export const DECLINE_END_CALL = 'Không'

/**
 * While ViOla is asking for an address, **every** utterance is a candidate
 * address.
 *
 * `_pending_lookups` sends the whole turn to the geocoder in
 * `COLLECTING_PICKUP` / `COLLECTING_DESTINATION`, filtered only by
 * `address_or_none` — which by design refuses a phrase solely when *every*
 * word is a preposition, "so a real address is never thrown away"
 * (`policy.py:146`). Anything else reaches the geocoder, and a geocoder asked
 * for a place always finds one.
 *
 * This list shipped with «Nhắc lại giúp tôi» on it. Pressing it in that state
 * geocoded the request itself and set the pickup to **«Ban nhạc Lai Anh
 * Thuận»** — a band. The chip did not merely fail; it invented an address the
 * customer never said, which is the exact thing AGENTS.md forbids.
 *
 * So the rule is now explicit: in an address state, a chip may only carry a
 * phrase the machine intercepts before the extractor. Today that is the
 * handoff request and nothing else. `call-copy.test.ts` enforces it.
 */
const INTERCEPTED_BEFORE_GEOCODING: readonly string[] = [
  ASK_FOR_HUMAN.text,
  ASK_TO_REPEAT.text,
]

export const ADDRESS_COLLECTING_STATES = [
  'COLLECTING_PICKUP',
  'COLLECTING_DESTINATION',
] as const satisfies readonly CallSnapshot['status'][]

export function isAddressCollecting(snapshot: CallSnapshot): boolean {
  return (ADDRESS_COLLECTING_STATES as readonly string[]).includes(snapshot.status)
}

/** Exposed for the test that guards the rule above. */
export function isInterceptedBeforeGeocoding(text: string): boolean {
  return INTERCEPTED_BEFORE_GEOCODING.includes(text)
}

export function quickSaysFor(snapshot: CallSnapshot): QuickSay[] {
  const base = ((): QuickSay[] => {
    switch (snapshot.status) {
      case 'COLLECTING_INTENT':
      case 'GREETING':
        return [
          { text: 'Tôi muốn đặt xe' },
          { text: 'Cho hỏi giá cước', alt: true },
        ]

      case 'CONFIRMING_PICKUP':
      case 'CONFIRMING_DESTINATION':
        // The readback is a yes/no question, and the invariant is that only an
        // explicit yes counts. Both answers are offered so "no" is as easy to
        // give as "yes" — a screen that only shows the happy answer nudges.
        return [{ text: 'Đúng rồi' }, { text: 'Không phải, sửa lại' }]

      case 'COLLECTING_PICKUP':
      case 'COLLECTING_DESTINATION':
        // No canned address — that would put words in the customer's mouth.
        // Only the two phrases the gateway intercepts before the extractor;
        // anything else here would be geocoded. The lead line below asks for
        // an address in words rather than offering one to press.
        return [ASK_TO_REPEAT]

      case 'COLLECTING_SCHEDULE':
        return [{ text: 'Đi luôn bây giờ' }, { text: 'Đặt trước cho 8 giờ sáng mai', alt: true }]

      case 'READY_TO_BOOK':
        return [{ text: 'Xác nhận đặt xe' }, { text: 'Đổi loại xe', alt: true }]

      case 'COMPLETED':
        return [{ text: 'Cảm ơn, kết thúc', alt: true }]

      case 'HANDOFF_PENDING':
      case 'HUMAN_ACTIVE':
      case 'CONNECTING':
      case 'EXECUTING_TOOL':
      case 'FAILED':
      case 'IDLE':
        return []

      default:
        return []
    }
  })()

  // Once a human is involved, or the call is over, "gặp tổng đài viên" is
  // either redundant or meaningless.
  const humanIrrelevant =
    snapshot.status === 'HANDOFF_PENDING' ||
    snapshot.status === 'HUMAN_ACTIVE' ||
    snapshot.status === 'COMPLETED' ||
    snapshot.status === 'CONNECTING'

  return humanIrrelevant ? base : [...base, ASK_FOR_HUMAN]
}

/**
 * Who currently holds the turn, in the customer's words.
 *
 * `speaking` and `listening` are device facts the snapshot does not carry:
 * whether audio is playing, and whether the microphone is open.
 */
export function statusLead(
  snapshot: CallSnapshot,
  { speaking, listening }: { speaking: boolean; listening: boolean },
): string {
  if (snapshot.status === 'CONNECTING') return 'Đang kết nối tới ViOla'
  if (snapshot.status === 'HANDOFF_PENDING') return 'Đang chuyển tới tổng đài viên'
  if (snapshot.status === 'HUMAN_ACTIVE') return 'Tổng đài viên đang trực tiếp hỗ trợ'
  if (snapshot.status === 'FAILED') return 'Cuộc gọi đã dừng'
  if (snapshot.status === 'COMPLETED') return 'Cuộc gọi đã hoàn tất'
  if (speaking) return 'ViOla đang nói'
  if (snapshot.status === 'EXECUTING_TOOL') return 'ViOla đang xử lý'
  if (listening) return 'ViOla đang nghe anh/chị'
  return 'Micro đang tắt — bật để nói'
}

/**
 * The line above the chips.
 *
 * In an address state there are no chips worth pressing, so this carries the
 * instruction the chips used to imply. Guidance, not a phrase to send: nothing
 * here is clickable, so nothing here can reach the geocoder.
 */
export function quickSayLead(snapshot: CallSnapshot): string {
  if (isAddressCollecting(snapshot)) {
    return snapshot.status === 'COLLECTING_PICKUP'
      ? 'Anh/chị đọc điểm đón — số nhà, tên toà nhà hoặc tên đường:'
      : 'Anh/chị đọc điểm đến — số nhà, tên toà nhà hoặc tên đường:'
  }
  return 'Anh/chị chỉ cần nói:'
}
