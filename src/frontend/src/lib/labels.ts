import type {
  CallOutcome,
  CallStatus,
  HandoffReason,
  Intent,
  QueueStatus,
  ResolutionReason,
} from './types'

/** Customer-facing copy is Vietnamese; identifiers stay English (AGENTS.md). */

export const HANDOFF_REASON_LABEL: Record<HandoffReason, string> = {
  LOW_STT_CONFIDENCE: 'Nhận dạng giọng nói độ tin cậy thấp',
  LOW_INTENT_CONFIDENCE: 'Không chắc chắn về yêu cầu của khách',
  REPEATED_RECOGNITION_FAILURE: 'Nghe không rõ nhiều lần',
  ADDRESS_DISAMBIGUATION_EXHAUSTED: 'Không xác định được địa chỉ',
  TOOL_FAILURE: 'Hệ thống nghiệp vụ gặp lỗi',
  UNSUPPORTED_REQUEST: 'Yêu cầu ngoài phạm vi tự động',
  CUSTOMER_REQUESTED: 'Khách yêu cầu gặp người thật',
  // The two the machine escalates on its own guardrails. They were
  // missing here, so exactly the tickets an operator most needs
  // explained arrived with an `undefined` reason.
  SUSPECTED_INJECTION: 'Nghi ngờ can thiệp câu lệnh',
  TURN_LIMIT_EXCEEDED: 'Vượt giới hạn lượt hội thoại',
}

export const CALL_STATUS_LABEL: Record<CallStatus, string> = {
  IDLE: 'Chưa bắt đầu',
  CONNECTING: 'Đang kết nối',
  GREETING: 'Đang chào khách',
  COLLECTING_INTENT: 'Đang nghe yêu cầu',
  COLLECTING_PICKUP: 'Đang hỏi điểm đón',
  CONFIRMING_PICKUP: 'Chờ xác nhận điểm đón',
  COLLECTING_DESTINATION: 'Đang hỏi điểm đến',
  CONFIRMING_DESTINATION: 'Chờ xác nhận điểm đến',
  COLLECTING_SCHEDULE: 'Đang hỏi giờ đón',
  READY_TO_BOOK: 'Sẵn sàng đặt xe',
  EXECUTING_TOOL: 'Đang xử lý',
  COMPLETED: 'Đã hoàn tất',
  HANDOFF_PENDING: 'Đang chuyển tổng đài viên',
  HUMAN_ACTIVE: 'Tổng đài viên đang xử lý',
  FAILED: 'Cuộc gọi thất bại',
}

export const INTENT_LABEL: Record<Intent, string> = {
  BOOK_RIDE: 'Đặt xe',
  FARE_ESTIMATE: 'Hỏi giá cước',
  TRIP_STATUS: 'Tra cứu chuyến',
  UNKNOWN: 'Chưa xác định',
}

export const QUEUE_STATUS_LABEL: Record<QueueStatus, string> = {
  WAITING: 'Đang chờ',
  ACCEPTED: 'Đã tiếp nhận',
  RESOLVED: 'Đã xử lý',
  ABANDONED: 'Khách rời máy',
}

/**
 * Why the operator closed the handoff — not why the agent gave up.
 *
 * `HANDOFF_REASON_LABEL` above answers the other question, and history shows
 * both: a call escalated for a tool failure can still end with the caller
 * hanging up.
 */
export const RESOLUTION_REASON_LABEL: Record<ResolutionReason, string> = {
  CUSTOMER_LEFT: 'Khách ngắt máy',
  NO_RIDE_NEEDED: 'Kết thúc, không đặt xe',
  OTHER: 'Lý do khác',
}

export const CALL_OUTCOME_LABEL: Record<CallOutcome, string> = {
  AI_COMPLETED: 'AI xử lý xong',
  HITL_COMPLETED: 'Tổng đài viên xử lý',
  FAILED: 'Thất bại',
}

export const TRANSCRIPT_ROLE_LABEL: Record<string, string> = {
  agent: 'ViOla',
  customer: 'Khách',
  operator: 'Tổng đài viên',
  system: 'Hệ thống',
}
