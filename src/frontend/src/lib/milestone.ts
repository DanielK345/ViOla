import { isSlotReady } from './booking-guard'
import type { CallSnapshot } from './types'

/**
 * The four milestones the approved design shows as a progress spine.
 *
 * The prototype carried a literal `stage: 0 | 1 | 2 | 3` in local state and
 * advanced it on click. There is no such field on the wire and there must not
 * be one: the gateway owns the conversation state (`CallStatus`), and a client
 * that kept its own step counter would eventually disagree with what the agent
 * just said out loud.
 *
 * So the spine is *derived*, never stored. Everything here is a pure function
 * of one published snapshot.
 */
export type Milestone = 0 | 1 | 2 | 3

export const MILESTONE_TITLES = ['Xác định điểm', 'Chọn xe', 'Xác nhận cước', 'Đón xe'] as const

/**
 * `COLLECTING_SCHEDULE` has no milestone of its own.
 *
 * The design was drawn before scheduled rides existed, and adding a fifth step
 * to a four-step spine for a question that is usually one turn long would make
 * every ordinary call look longer than it is. The pickup time is asked inside
 * milestone 3, next to the fare it belongs with.
 */
export function milestoneOf(snapshot: CallSnapshot): Milestone {
  // Terminal first: a completed call is at the last milestone regardless of
  // which slots are still half-filled in the snapshot it finished with.
  if (snapshot.status === 'COMPLETED' || snapshot.tripReference !== null) return 3

  const pickupReady = isSlotReady(snapshot.pickup)
  const destinationReady = isSlotReady(snapshot.destination)
  if (!pickupReady || !destinationReady) return 0

  if (!snapshot.vehicleId) return 1
  return 2
}

/** True once the customer can no longer change what this milestone decided. */
export function isMilestoneDone(snapshot: CallSnapshot, index: Milestone): boolean {
  return index < milestoneOf(snapshot)
}

/**
 * The one-line heading above the working area.
 *
 * Separate from `CALL_STATUS_LABEL`, which names the machine state in the
 * chrome. This names the *task* — what the customer is being asked to do —
 * and the two deliberately do not always agree: the status can say
 * "Đang xử lý" while the task is still "Xác nhận cước phí".
 */
export const MILESTONE_HEADING: Record<Milestone, { title: string; hint: string }> = {
  0: {
    title: 'Xác định điểm đón và điểm đến',
    hint: 'Xác nhận bằng giọng nói, hoặc bấm sửa nếu AloSM nghe chưa đúng',
  },
  1: {
    title: 'Chọn loại xe',
    hint: 'Nói “xe bốn chỗ” hoặc “xe bảy chỗ” để chuyển tiếp',
  },
  2: {
    title: 'Xác nhận cước phí',
    hint: 'Nói “xác nhận đặt xe” để điều phối tài xế',
  },
  3: {
    title: 'Đã đặt xe xong',
    hint: 'Chuyến đi đã được ghi nhận',
  },
}
