/**
 * Sự thật kỹ thuật của ViOla, trích từ code thật trong `src` và
 * `.env.example` — không phải số minh hoạ.
 *
 * Mỗi mục mang một `src` là đường dẫn:dòng để đối chiếu. Màn Kỹ thuật của
 * admin render từ đúng file này, nên khi backend đổi thì sửa một chỗ.
 *
 * Mô-típ của cả mục Kỹ thuật là khả đạt (`reach`): một hằng số có trong
 * config, một enum có trong model, một slot provider có trong registry — đều
 * chưa nói được là nó có *chạy* hay không dưới cấu hình đang chạy. Đó chính là
 * câu mà một màn kỹ thuật phải trả lời.
 */

/** live = đang chạy · inert = có code nhưng nhánh không chạy với cấu hình hiện tại · absent = chưa hiện thực */
export type Reach = 'live' | 'inert' | 'absent';

export interface ReachNote {
  reach: Reach;
  /** Vì sao ở trạng thái đó — luôn dẫn được về code. */
  why?: string;
  src?: string;
}

/* ------------------------------------------------------------------ */
/* 1 · Tổng quan hệ thống — 4 span đo thật trong metrics.py            */
/* ------------------------------------------------------------------ */

export interface LatencySpan extends ReachNote {
  name: string;
  what: string;
}

/**
 * `metrics.py` chỉ ghi 4 span. Hai bất biến của module, chép nguyên ý:
 * (1) percentile luôn đi kèm `count`; (2) span không xảy ra thì vắng mặt,
 * không phải 0 — báo `0 ms` sẽ đọc thành «tức thì» thay vì «không áp dụng».
 */
export const LATENCY_SPANS: LatencySpan[] = [
  {
    name: 'turn.silence',
    what: 'Từ lúc khách ngừng nói tới lúc endpointing chốt lượt',
    reach: 'live',
    src: 'src/voice_agent/observability/observer.py',
  },
  {
    name: 'turn.commit',
    what: 'Từ lúc chốt lượt tới lúc máy trạng thái nhận lệnh',
    reach: 'live',
    src: 'src/voice_agent/observability/observer.py',
  },
  {
    name: 'tts.first_byte',
    what: 'Từ lúc yêu cầu tổng hợp tới byte âm thanh đầu tiên',
    reach: 'live',
    src: 'src/voice_agent/observability/observer.py',
  },
  {
    name: 'turn.speech_to_audio',
    what: 'Từ lời khách tới âm thanh trả lời — chỉ có khi server phát audio',
    reach: 'inert',
    why: 'TTS_STREAM_AUDIO=false: client tự đọc transcript bằng giọng trình duyệt nên không có frame audio nào để đo. Span vắng mặt, không phải 0 ms.',
    src: 'src/voice_agent/observability/observer.py',
  },
];

/**
 * KPI độ trễ chủ lực của PRD, và chỗ trớ trêu: span đo **đúng** đại lượng đó lại
 * là span duy nhất đang không ghi được.
 */
export const LATENCY_TARGET = {
  value: '≤ 2,5 giây ở p95',
  what: 'Sau khi khách nói xong → ViOla bắt đầu nói',
  src: 'docs/specs/01-prd.md:84',
  /** Span đo đúng KPI này. Đang inert vì TTS_STREAM_AUDIO=false. */
  exactSpan: 'turn.speech_to_audio',
  /** Đo được hôm nay, cộng lại là xấp xỉ gần nhất. */
  proxySpans: ['turn.commit', 'tts.first_byte'],
  /**
   * Đã chốt 2026-08-23. Trước đó `config.py`, `machine.py`, test và ADR 0006
   * đều trích «the PRD allows 800 ms end to end» — con số đó không hề có trong
   * PRD (grep «800» ra rỗng); nó là ngân sách **một chặng** LLM trong
   * `06-voice-pipeline.md` §7, bảng chặng cộng lại đúng 2,5 giây.
   */
  resolved:
    'Chốt một ngưỡng: **2,5 giây ở p95** cho toàn tuyến, đo bằng `turn.speech_to_audio`. 0,8 giây là ngân sách riêng chặng LLM, không phải end-to-end.',
};

export const METRIC_INVARIANTS = [
  'Percentile luôn báo kèm `count`. Một «p95» trên 4 lượt là thống kê thứ tự của 4 số, không phải p95 — người đọc không thấy `count` thì không biết mình đang xem cái nào.',
  'Span chưa từng xảy ra thì vắng mặt, không phải 0. Báo `0 ms` sẽ đọc thành «tức thì» thay vì «không áp dụng».',
  'Percentile lấy theo nearest-rank, không nội suy — mọi con số trả về là một độ trễ đã thực sự xảy ra.',
  'Trần 512 mẫu mỗi span. Vượt trần thì `dropped` khác 0, nghĩa là percentile đang mô tả `count` lượt đầu chứ không phải cả cuộc gọi.',
];

/* ------------------------------------------------------------------ */
/* 2 · Kết quả cuộc gọi — phễu 3 bậc, đếm được từ GET /calls           */
/* ------------------------------------------------------------------ */

export interface CallOutcomeFact {
  name: string;
  vi: string;
  what: string;
  tone: 'ok' | 'handoff' | 'fail';
}

/**
 * `CallOutcome` (`models.py:117`) có đúng 3 giá trị, và chúng được **lưu thật**:
 * `calls.outcome` với `CHECK` constraint liệt kê đủ ba
 * (`migrations/001_init.sql:62`). `GET /calls?outcome=` filter sẵn ở server, kèm
 * `from`/`to` theo ngày — nên đây là phễu duy nhất dựng được mà không cần thêm gì
 * ở backend.
 *
 * Đối lập: phễu theo 13 trạng thái là KHÔNG dựng được — không bảng nào lưu lịch
 * sử chuyển trạng thái. Xem `conversation-states.md`.
 */
export const CALL_OUTCOMES: CallOutcomeFact[] = [
  {
    name: 'AI_COMPLETED',
    vi: 'ViOla làm trọn',
    what: 'Đặt xe xong mà không cần người thật can thiệp',
    tone: 'ok',
  },
  {
    name: 'HITL_COMPLETED',
    vi: 'Chuyển người thật',
    what: 'Tổng đài viên nhận và xử lý xong — phân tích lý do ở bảng dưới',
    tone: 'handoff',
  },
  {
    name: 'FAILED',
    vi: 'Thất bại',
    what: 'Không đặt được xe, cũng không chuyển giao thành công',
    tone: 'fail',
  },
];

export const OUTCOME_SOURCE = 'calls.outcome · GET /calls';

/* ------------------------------------------------------------------ */
/* 3 · Chuyển tổng đài — 7 lý do, và cái nào thật sự phát ra được      */
/* ------------------------------------------------------------------ */

export interface HandoffReasonFact extends ReachNote {
  name: string;
  vi: string;
  /** Số lời gọi `_escalate(...)` tìm thấy trong `src/`. */
  callSites: number;
}

/**
 * `alosm_domain/models.py:94` khai báo 7 lý do. Đếm lời gọi `_escalate(...)`
 * trong `src/` cho ra 6 — `LOW_STT_CONFIDENCE` không nơi nào phát ra.
 */
export const HANDOFF_REASONS: HandoffReasonFact[] = [
  {
    name: 'CUSTOMER_REQUESTED',
    vi: 'Khách chủ động xin gặp người thật',
    callSites: 1,
    reach: 'live',
    src: 'src/core/engine/conversation/machine.py',
  },
  {
    name: 'ADDRESS_DISAMBIGUATION_EXHAUSTED',
    vi: 'Hỏi lại địa chỉ hết lượt vẫn chưa rõ',
    callSites: 2,
    reach: 'live',
    src: 'machine.py:330 · :428',
  },
  {
    name: 'TOOL_FAILURE',
    vi: 'Tool đặt xe / tra cứu lỗi',
    callSites: 2,
    reach: 'live',
    src: 'machine.py:376 · :411',
  },
  {
    name: 'UNSUPPORTED_REQUEST',
    vi: 'Yêu cầu ngoài phạm vi MVP',
    callSites: 1,
    reach: 'live',
    src: 'machine.py:517',
  },
  {
    name: 'LOW_INTENT_CONFIDENCE',
    vi: 'LLM không chắc về ý định',
    callSites: 1,
    reach: 'live',
    why: 'Điểm tin cậy này do LLM trích xuất sinh ra, không phải STT — nên không phụ thuộc nhà cung cấp STT.',
    src: 'machine.py:669',
  },
  {
    name: 'REPEATED_RECOGNITION_FAILURE',
    vi: 'Nghe không rõ nhiều lần liên tiếp',
    callSites: 1,
    reach: 'inert',
    why: 'Nhánh nằm sau điều kiện `confidence is not None`. Blaze STT trả `confidence=None`, nên bộ đếm `recognition_failures` không bao giờ tăng và lý do này không phát ra được với nhà cung cấp STT hiện có.',
    src: 'machine.py:467 · blaze_stt.py:161',
  },
  {
    name: 'LOW_STT_CONFIDENCE',
    vi: 'Điểm tin cậy STT dưới ngưỡng',
    callSites: 0,
    reach: 'absent',
    why: 'Khai báo trong enum nhưng không có lời gọi `_escalate` nào trong toàn bộ `src/`. ADR 0002 để đây là quyết định sản phẩm còn mở: nếu API không trả confidence thì đường thoát này cần một trigger khác — «raise it before CP6 rather than fabricating a score».',
    src: 'models.py:95 · docs/decisions/0002-…md:93',
  },
];

export const HANDOFF_PAYLOAD =
  'Gói chuyển giao phải mang: transcript, các slot đã thu, danh sách địa chỉ ứng viên, ý định, lý do thất bại, và một bản tóm tắt ngắn.';

/* ------------------------------------------------------------------ */
/* 4 · Nhà cung cấp — 6 slot, 4 cấu hình được, 2 chưa có adapter       */
/* ------------------------------------------------------------------ */

export interface ProviderSlot extends ReachNote {
  slot: string;
  envVar: string | null;
  /** Chỉ nhà cung cấp thật. `fake` là test double trong `alosm_providers/fakes.py`,
   *  không phải một lựa chọn vận hành — nên không xuất hiện ở đây. */
  options: string[];
  /** Hai trục tách nhau: `reach` nói adapter có tồn tại trong code hay không,
   *  `configured` nói `.env` đã trỏ vào một nhà cung cấp thật hay chưa. Một
   *  adapter đã viết xong nhưng chưa ai bật thì reach=live, configured=false. */
  configured: boolean;
  note: string;
}

/** `src/voice_agent/speech/providers.py:build_providers` — danh sách hợp lệ lấy từ chính các câu lệnh kiểm tra. */
export const PROVIDER_SLOTS: ProviderSlot[] = [
  {
    slot: 'STT',
    envVar: 'STT_PROVIDER',
    options: ['blaze'],
    configured: false,
    note: 'Adapter đã có. Blaze dùng model `stt-stream-1.5` khi BLAZE_STT_MODEL để trống.',
    reach: 'live',
    src: 'registry.py:93',
  },
  {
    slot: 'TTS',
    envVar: 'TTS_PROVIDER',
    options: ['blaze'],
    configured: false,
    note: 'Adapter đã có. Cần thêm BLAZE_SPEAKER_ID. TTS_STREAM_AUDIO=false thì server không phát frame audio.',
    reach: 'live',
    src: 'registry.py:95',
  },
  {
    slot: 'LLM',
    envVar: 'LLM_PROVIDER',
    options: ['openai', 'groq'],
    configured: false,
    note: 'openai và groq cùng nói chat-completions nên dùng chung một adapter; endpoint mặc định suy từ tên provider.',
    reach: 'live',
    src: 'registry.py:97',
  },
  {
    slot: 'Geocoder',
    envVar: 'GEOCODER_PROVIDER',
    options: ['gogoduk', 'goong'],
    configured: false,
    note: 'Chọn `goong` thực ra dựng chuỗi hai vendor: Goong là chính, Gogoduk là dự phòng. GEOCODER_MAX_CONCURRENCY=4 vì một cuộc gọi thật đã bị 429 khi giải hai địa chỉ song song.',
    reach: 'live',
    src: 'registry.py:100 · :103',
  },
  {
    slot: 'Cước phí',
    envVar: null,
    options: [],
    configured: false,
    note: 'Không có biến môi trường và chưa có adapter nào cho nhà cung cấp thật.',
    reach: 'absent',
    src: 'registry.py:152',
  },
  {
    slot: 'Đặt xe',
    envVar: null,
    options: [],
    configured: false,
    note: 'Không có biến môi trường và chưa có adapter nào cho nhà cung cấp thật.',
    reach: 'absent',
    src: 'registry.py:153',
  },
];

export const PROVIDER_INVARIANT =
  'Tên provider không hợp lệ làm sập lúc khởi động chứ không im lặng thay bằng bản mô phỏng — hệ thống không bao giờ được chạy mô phỏng trong khi tuyên bố đang dùng nhà cung cấp thật.';

/* ------------------------------------------------------------------ */
/* 5 · Ngưỡng — 14 biến môi trường thật, kèm ràng buộc                 */
/* ------------------------------------------------------------------ */

export interface ThresholdFact extends ReachNote {
  env: string;
  value: string;
  bound: string;
  group: 'Chốt lượt nói' | 'Cắt lời' | 'Kết nối lại' | 'Socket' | 'Địa chỉ' | 'Chuyển tổng đài';
  note: string;
}

/** Giá trị lấy từ `Settings` trong `src/backend/config.py`; tên biến lấy từ `.env.example`. */
export const THRESHOLDS: ThresholdFact[] = [
  {
    env: 'ENDPOINTING_SILENCE_SECONDS', value: '0.6', bound: '> 0', group: 'Chốt lượt nói',
    note: 'Im lặng bao lâu thì coi câu đã xong.', reach: 'live', src: 'config.py:57',
  },
  {
    env: 'ENDPOINTING_INCOMPLETE_SILENCE_SECONDS', value: '1.1', bound: '> 0', group: 'Chốt lượt nói',
    note: 'Chờ lâu hơn khi câu nghe còn dở dang.', reach: 'live', src: 'config.py:58',
  },
  {
    env: 'ENDPOINTING_MAX_HOLD_SECONDS', value: '2.5', bound: '> 0 · ≥ SILENCE', group: 'Chốt lượt nói',
    note: 'Trần chờ. Nhỏ hơn SILENCE thì sập ngay lúc khởi động, không phải giữa cuộc gọi.',
    reach: 'live', src: 'config.py:59 · validator config.py:119',
  },
  {
    env: 'BARGE_IN_MIN_CHARACTERS', value: '2', bound: '≥ 1', group: 'Cắt lời',
    note: 'ViOla dừng ngay ở giả thuyết đầu tiên chứ không chờ transcript chốt, nên cần độ dài tối thiểu để ho hay tiếng tivi không cắt lời.',
    reach: 'live', src: 'config.py:69',
  },
  {
    env: 'FALSE_INTERRUPTION_SECONDS', value: '1.5', bound: '≥ 0', group: 'Cắt lời',
    note: 'Cắt lời mà trong cửa sổ này không thành lượt nào thì câu bị cắt được đọc lại. Đặt 0 để không bao giờ đọc lại.',
    reach: 'live', src: 'config.py:70',
  },
  {
    env: 'STT_RECONNECT_MAX_ATTEMPTS', value: '3', bound: '0–10', group: 'Kết nối lại',
    note: 'Số lần thử lại kênh nhận dạng.', reach: 'live', src: 'config.py:71',
  },
  {
    env: 'STT_RECONNECT_BASE_SECONDS', value: '0.25', bound: '0–10', group: 'Kết nối lại',
    note: 'Bước lùi cơ sở giữa các lần thử.', reach: 'live', src: 'config.py:72',
  },
  {
    env: 'WS_IDLE_TIMEOUT_SECONDS', value: '45.0', bound: '> 0', group: 'Socket',
    note: 'Cả hai client nhịp tim mỗi 15s, nên im quá mức này nghĩa là peer đã đi — laptop ngủ hoặc điện thoại mất sóng, cả hai đều không gửi TCP close.',
    reach: 'live', src: 'config.py:83',
  },
  {
    env: 'MAX_ADDRESS_CLARIFICATIONS', value: '3', bound: '≥ 1', group: 'Địa chỉ',
    note: 'Hỏi lại địa chỉ bao nhiêu lần trước khi chuyển người thật.', reach: 'live', src: 'config.py:45',
  },
  {
    env: 'GEOCODER_MAX_CONCURRENCY', value: '4', bound: '≥ 1', group: 'Địa chỉ',
    note: 'Vendor không công bố rate limit, nhưng một cuộc gọi thật đã nhận 429 khi giải hai địa chỉ song song (mỗi bên 5 ứng viên).',
    reach: 'live', src: 'config.py:107',
  },
  {
    env: 'THINKING_FILLER_SECONDS', value: '0.4', bound: '≥ 0', group: 'Địa chỉ',
    note: 'Tra địa chỉ chạy lâu hơn mức này thì nói cho khách biết là đang tra. Một cuộc gọi đo được đã mất 6.566 ms trong hai lượt tra mà khách không nghe gì.',
    reach: 'live', src: 'config.py:52',
  },
  {
    env: 'INTENT_CONFIDENCE_THRESHOLD', value: '0.80', bound: '0–1', group: 'Chuyển tổng đài',
    note: 'Dưới ngưỡng và quá số lần thử thì phát LOW_INTENT_CONFIDENCE. Điểm này do LLM trích xuất sinh ra.',
    reach: 'live', src: 'config.py:43 · machine.py:656',
  },
  {
    env: 'MAX_RECOGNITION_FAILURES', value: '3', bound: '≥ 1', group: 'Chuyển tổng đài',
    note: 'Dùng ở hai chỗ: đếm lần nghe không rõ và đếm lượt hỏi lại ý định.',
    reach: 'live', src: 'config.py:44 · machine.py:470 · :668',
  },
];

export const THRESHOLD_INVARIANT =
  'Ngưỡng và tên provider đều đi qua biến môi trường: chúng là đầu vào để tinh chỉnh dựa trên đo đạc, không phải hằng số ai đó sửa trong mã nguồn. Chỉ `.env.example` được commit.';

export const REACH_LABEL: Record<Reach, string> = {
  live: 'Đang chạy',
  inert: 'Không tác dụng',
  absent: 'Chưa hiện thực',
};
