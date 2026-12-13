# Kế hoạch refactor và mở rộng AloSM theo hướng kết hợp ViOla

| | |
|---|---|
| Ngày | 2026-12-12 |
| Trạng thái | **ĐỀ XUẤT**. Phase 0 và Phase 1 (phần tách cơ học) đã merge vào `main` ở local (chưa push). Phase 2 đang làm trên nhánh `refactor/phase-2`: bước 2.0 (snapshot v2, lệnh UI, ports, JSON Schema trong `contracts/`) và 2.1a (port nguyên văn lõi hội thoại ViOla vào `src/core/engine/`, kèm 443 test) đã commit. Phase 3 làm trước 2.2 theo quyết định chờ geocoder có toạ độ: provider Goong/GoGoDuk + fail-over + cache, `EngineTools`, giá theo quãng đường tuyến, fingerprint gắn tuyến và giờ đón, corpus 135 câu và bộ đo top-1 đã commit; số top-1 của Goong/GoGoDuk chưa đo (cần khoá), mốc gazetteer hiện tại là 0,381. Bước 2.2 đã commit: `src/voice_agent/booking_core/` (gateway bền vững, runtime, sink, RPC lệnh UI, shadow). Đã hoàn tất phần còn lại của Phase 2: tách `machine.py` (1.262 → 406 dòng, 6 mixin) và `policy.py` (thành `core/nlu/*` + `conversation/flow.py`); gộp NLU bằng bộ so sánh `scripts/nlu_differential.py` (4 luật legacy hơn được đưa sang engine, trong đó có lỗi an toàn "xác nhận, nhưng …" từng bị đặt xe bỏ qua yêu cầu thêm); 2.3 đổi mặc định sang `BOOKING_CORE=core` (tắt transcript rewrite ở chế độ core, engine chiếu trạng thái sang `BookingDraft` để widget v1 và tool hậu đặt xe vẫn chạy); 2.4 xóa `src/agents` (10.465 dòng), chat text REST chạy trên cùng engine (`EngineTextService`), sáu kịch bản AGENT-001..006 viết lại trên engine. **Lệch quyết định #2:** route REST `/sessions/{id}/messages` còn lại làm lớp mỏng trên engine vì widget hiện gửi text qua REST; xóa khi FE chuyển sang RPC `text.input` (Phase 4). Chưa làm: bộ replay transcript để so diff shadow, chạy thật trên worker LiveKit (cần credential), `transcript_rewrite.py` còn dùng ở chế độ `legacy`. Nhóm ViOla đã xác nhận được dùng code. Chênh lệch so với kế hoạch: repository tách bằng mixin (chưa thành repo riêng); tool của agent ở `voice_agent/agent_tools/` thay vì `voice_agent/tools/`; `BookingTask` đã tách thành 4 mixin trong `voice_agent/tasks/booking_parts/` (`booking.py` còn 451 dòng); `session_service.py`, `transcript_rewrite.py`, `PaymentPage.tsx`, `VoiceAssistantContext.tsx` chưa tách. Phase 4 đang làm trên nhánh `refactor/phase-4` (đã merge Phase 2 và 3 vào `main` ở local): phần code đã xong, gồm `POST /routes/preview` (hình học tuyến, không có giá), `features/booking-map` (TripMap MapLibre nạp lười, AddressSearch, CandidateChips, CarSelector, FareBreakdown, ScheduleChooser, ConfirmBar), `features/assistant-widget` (type và zod cho snapshot v2 và 10 lệnh RPC có test đối chiếu JSON Schema, reducer chỉ đi tới theo `revision`, client RPC, ô nhập text khi mic bị chặn, xử lý mất kết nối) và trang nhúng mẫu `widget-demo.html`; app chủ chỉ còn là một host của widget, màn gọi v1 (`LiveKitCallContent`) và mock `RideBookingExperience` đã xóa. Chưa làm: gate staging (`HAPPY-001`, `AI-902`, `AI-903`, `UNHAPPY-006` cần worker và credential thật), tile bản đồ có giấy phép cho production (mặc định chỉ để phát triển), và quyết định về cửa sổ chat text độc lập `ConversationWindow`: nó vẫn chạy bằng REST nên route `/sessions/{id}/messages` chưa xóa được. Widget chỉ đọc topic v2, nên `BOOKING_CORE=legacy` làm widget trống. Phase 5 làm trên nhánh `refactor/phase-5` (Phase 4 đã merge vào `main` ở local): luật ghế của ViOla chuyển sang bảng `handoffs` hiện có (migration `0007`, một tổng đài viên một cuộc gọi bằng SQL và advisory lock, `repair_seats` lúc khởi động, khách rời thì nhả ghế), luồng SSE `/hitl/stream` (snapshot trước, delta sau, tự đồng bộ lại khi chậm), nghỉ giải lao và `/hitl/availability`, handoff mang snapshot v2 và transcript đã che (địa điểm không thuộc gazetteer bị che), worker báo khi khách rời phòng, và `features/ops-console` thay `OperatorPage` (hàng chờ trực tiếp, ghế, ngữ cảnh có bản đồ, chat, trả lại hàng chờ, đóng cuộc gọi kèm lý do). Chưa làm: ghi hình chuỗi accept → join → AI im → console thấy ngữ cảnh mới nhất (cần worker và LiveKit thật), job CI chạy Postgres để chứng minh luật ghế dưới READ COMMITTED (test hiện chạy trên SQLite), hub chạy trong một process (nhiều instance cần LISTEN/NOTIFY), và quyết định có cho tổng đài viên xem địa chỉ và toạ độ thật hay không (hiện che với provider ngoài gazetteer). Token operator chỉ cấp khi handoff đang `accepted`, nên vào lại phòng sau khi đã `connected` sẽ bị từ chối. Các nhãn `IMPLEMENTED` / `LIVE_VALIDATED`… của [PROJECT_SOURCE_OF_TRUTH.md](PROJECT_SOURCE_OF_TRUTH.md) chỉ áp dụng khi từng phase hoàn thành. |
| Phạm vi | Repo P-160 (AloSM), nhánh `main` tại commit `fe8e6d4` |
| Tham chiếu | Repo ViOla (P-173), bản sao cục bộ tại `OlaSM/`, không được track |
| Người đọc | Kỹ sư nhóm P-160 |

---

## 0. Tóm tắt

**Vấn đề.** P-160 hiện có **hai bộ não đặt xe chạy song song**:

- Luồng text đi qua Core Agent trong `src/agents`, dài 10.465 dòng, trong đó 5.311 dòng là `legacy`.
- Luồng voice đi qua `BookingTask` trong `src/voice_agent/tasks/booking.py`, dài 2.020 dòng.

Cả hai đều để LLM tự lái hội thoại. Trên luồng voice, mỗi lượt nói còn tốn thêm một LLM call để viết lại transcript. Kết quả đo hiện tại:

- **Last Gate:** 7 PASS / 9 FAIL / 9 BLOCKED. Một số ví dụ: mất slot (`HAPPY-001`), mất giờ đón "9 giờ sáng mai" (`AI-903`), thiếu xử lý khẩn cấp (`F9-AI-906`).
- **Latency voice thật (3 cuộc gọi):** p50 6,2 s, p95 109 s.
- **Nhánh voice chưa có slot giờ đón.**
- **Địa điểm** chỉ tra trong gazetteer 52 điểm.
- **Bản đồ trên UI** là mock.

**Đề xuất.** Áp dụng ý tưởng cốt lõi của ViOla: **state machine ở lõi, LLM ở biên**. Cụ thể:

1. **Giữ** runtime LiveKit Agents và widget gọi trợ lý dạng bottom sheet của AloSM. Đây là phần đúng với bản chất sản phẩm: một tính năng bổ trợ gắn vào app đặt xe có sẵn.
2. **Gom** hai bộ não thành một lõi đặt xe deterministic trong `src/core/`, dựa trên `ConversationMachine` của ViOla. Lõi trả lời bằng template; LLM chỉ dùng để trích xuất thông tin và xử lý câu nằm ngoài luồng đặt xe (FAQ, hậu đặt xe).
3. **Tinh gọn:**
   - xóa `src/agents` sau khi lõi mới đạt parity;
   - tách mọi module dài hơn khoảng 500 dòng;
   - dọn khoảng 20 file deploy/ghi chú nằm rải ở thư mục gốc.
4. **Bổ sung** từ ViOla:
   - slot giờ đón;
   - geocoding thật (Goong, fallback GoGoDuk, có cache);
   - bản đồ MapLibre và chip chọn địa chỉ;
   - hàng đợi và console tổng đài viên (HITL);
   - bộ eval có nguyên tắc "thiếu số đo ≠ PASS";
   - guardrails.

   Ngoài ViOla, kế hoạch thêm **luồng giọng nói local**: ZipFormer cho STT và VieNeu-TTS cho TTS. Luồng này tự động thay cloud khi cloud lỗi, và admin có thể chọn chế độ ngay trên dashboard (mục 5.1). Lưu ý: model ZipFormer gốc mang giấy phép CC-BY-NC-ND-4.0, nên phải được xác nhận quyền dùng trước khi đưa vào sản phẩm thương mại.
5. **Không mang sang** từ ViOla:
   - gateway WebSocket tự viết;
   - endpointing/barge-in tự viết. Theo số đo của chính ViOla: cắt lượt sớm 8/8, ngắt nhầm 38/40 khi có tạp âm;
   - WebRTC P2P và coturn;
   - các màn hình khách hàng độc lập.

Lộ trình chia thành 8 phase (0–7). Mỗi phase có một **gate đo được**. Phase 1 chỉ refactor cơ học, không đổi hành vi. Thay đổi hành vi bắt đầu từ Phase 2 và chạy sau feature flag ở chế độ shadow.

---

## 1. Bối cảnh và nguyên tắc

### 1.1 Định vị sản phẩm

AloSM **không phải một app đặt xe độc lập**. AloSM là trợ lý giọng nói bật lên từ một nút trên màn hình của app chủ (app đặt xe kiểu GSM). Từ đó suy ra ba điều:

- Phần nghiệp vụ như địa điểm, tuyến đường, báo giá, đặt chuyến, theo dõi chuyến và danh tính khách **thuộc về app chủ**. AloSM chỉ truy cập chúng qua **port** (interface). Gazetteer, `PricingService` và bảng `bookings` hiện tại là adapter tạm cho demo.
- Bản đồ là một phần của màn hình đặt xe trong app chủ. Repo này chỉ cần một **màn hình host mẫu** đủ thật để demo, và widget phải nhúng được vào đó.
- Tổng đài viên là người dùng nội bộ, nên console của họ là một ứng dụng nội bộ riêng.

### 1.2 Lấy gì và bỏ gì từ ViOla

| Lấy | Lý do |
|---|---|
| `ConversationMachine` deterministic + template trả lời (`src/viola_conversation/`) | Không phụ thuộc LLM để nhớ slot, nên chặn được kiểu lỗi `HAPPY-001`/`AI-903`. Tiết kiệm một đến hai LLM call mỗi lượt. |
| Mô hình miền (`src/viola_domain/models.py`): `AddressSlot{raw, candidates, selected, confirmed}`, `RideSchedule`, `CallSnapshot`, `HandoffPayload`, `HandoffReason` | Snapshot rõ ràng, có thể dùng làm hợp đồng chung giữa worker, UI và console. |
| Ports `ConversationTools` / `ConversationSink` (`machine.py`) | Cho phép cắm lõi vào LiveKit mà không sửa lõi. |
| Phân giải giờ đón phía server (`schedule.py`) | P-160 chưa có slot giờ đón. |
| Geocoder Goong → GoGoDuk + cache (`src/viola_providers/`) | Thay gazetteer 52 điểm. |
| Bản đồ, ô tìm địa chỉ, `CarSelector`, `FareBreakdown` (`web-v2/src/components/`) | Thay map/xe/voucher mock trong `RideBookingExperience.tsx`. |
| Hàng đợi HITL, luật ghế "một ghế một khách", `repair_seats()`, `customer_left_at`, live chat (`src/viola_api/hitl.py`, `src/viola_persistence/queue_repo.py`) | Luồng tổng đài viên của P-160 mới ở mức cơ bản (`OperatorPage.tsx` 182 dòng). |
| Guardrails (`src/viola_guardrails/`: injection, scope, turn cap) | P-160 chưa có lớp chặn trước LLM. |
| Bộ eval EVAL01–09 và quy ước ADR 0011 ("không nới benchmark để ra PASS") (`eval/`) | Tăng độ tin cậy cho số liệu báo cáo. |

| Không lấy | Lý do |
|---|---|
| `src/viola_api/ws/gateway.py` (1.558 dòng) cùng `use-call.ts`, `pcm-player.ts`, `use-voice-call.ts` | LiveKit đã lo phần transport, VAD và turn handling. Bản tự viết của ViOla có 10 lỗi race (ADR 0004) và số đo realtime kém. |
| WebRTC P2P + coturn (ADR 0010) | Operator join thẳng vào room LiveKit, đường này đã có sẵn. |
| Màn hình khách độc lập, chế độ `web/app/split`, khung mobile giả lập | App chủ đã có các màn hình này. |
| Con số "red-team 9/9 PASS" | Chạy trên fake provider. EVAL07 trên pipeline thật báo 4 gate bị vi phạm. |

**Giấy phép.** README của ViOla ghi MIT, nhưng repo không có file `LICENSE`. Trước khi copy code cần xác nhận với nhóm ViOla, giữ ghi chú bản quyền trong header của file được port, và thêm mục ghi nhận nguồn vào `README.md`.

### 1.3 Nguyên tắc thiết kế

1. **State machine ở lõi, LLM ở biên.** Mọi quyết định về slot, xác nhận và đặt chuyến đi qua code deterministic. LLM chỉ được phép (a) trích xuất thực thể khi bộ trích xuất bằng luật không chắc chắn, và (b) trả lời các câu ngoài luồng đặt xe bằng tool có sẵn.
2. **Một nguồn sự thật cho trạng thái đặt xe.** Trạng thái là snapshot của lõi, được lưu bền qua `DatabaseVoiceStateStore`, và UI chỉ render lại snapshot đó.
3. **PR refactor không đổi hành vi.** Mỗi PR hoặc chỉ di chuyển/tách code, hoặc chỉ đổi hành vi, không làm cả hai.
4. **Đo trước khi tuyên bố.** Gate chỉ đạt khi có số đo, có ghi n và ranh giới đo. Thiếu số đo thì không coi là PASS.
5. **Giữ các bất biến an toàn sẵn có:** quote ký HMAC có hạn dùng, đặt chuyến idempotent, hủy chuyến hai bước, xác nhận địa chỉ tường minh, che PII trong log, không đưa API key vào `VITE_*`.

---

## 2. Hiện trạng

### 2.1 Hai bộ não đặt xe

| | Luồng text | Luồng voice |
|---|---|---|
| Đường đi | `VoiceAssistantContext.tsx:129` `sendRideMessage` → `POST /api/v1/sessions/{id}/messages` → `SessionService` → `src/agents` (`LLMAgent`) | LiveKit room → `src/voice_agent/server.py` → `AloSMAgent` → `BookingTask` |
| Kích thước | `src/agents` 10.465 dòng (core 2.361, legacy 5.311) | `tasks/booking.py` 2.020 dòng, cùng `agent.py`, `session_data.py`, `transcript_rewrite.py` |
| NLU tiếng Việt | Nằm trong `src/agents/{context,location_policy,repair}.py` và `legacy/` | Nằm trong `booking.py` từ dòng 1 đến 1012 |
| Test | `tests/test_agents` có 19 file | `tests/test_voice_agent` có 11 file |

Hai luồng có hai bộ luật NLU khác nhau, nên cùng một câu nói có thể cho ra hai kết quả khác nhau. Mỗi lỗi phải sửa ở hai nơi.

### 2.2 Module quá dài

Ngưỡng đề xuất: **≤ 500 dòng** với Python và **≤ 400 dòng** với một React component. Vượt ngưỡng thì phải ghi lý do.

| File | Dòng | Ghi chú |
|---|---:|---|
| `src/voice_agent/tasks/booking.py` | 2.020 | Gộp NLU helpers (1–1012) với `BookingTask` (1013+) |
| `src/backend/repositories/persistence_repository.py` | 983 | Một class duy nhất với khoảng 45 method cho 12 aggregate |
| `src/agents/legacy/repair.py` | 792 | Sẽ bị xóa cùng `src/agents` |
| `src/voice_agent/agent.py` | 711 | Gộp prompt, hook và khoảng 10 tool |
| `src/voice_agent/session_data.py` | 675 | Gộp domain model với container userdata của LiveKit |
| `src/voice_agent/server.py` | 668 | Gộp bootstrap, prewarm, restore, takeover, failure sync, greeting |
| `src/voice_agent/observability.py` | 663 | Gộp helper format/redact, `SessionEventLog`, `LiveKitSessionObserver` |
| `src/backend/services/session_service.py` | 611 | Import lazy `src.agents.agent.LLMAgent` |
| `src/agents/capabilities/booking.py` | 603 | Sẽ bị xóa cùng `src/agents` |
| `src/voice_agent/transcript_rewrite.py` | 523 | Rời khỏi đường chạy chính ở Phase 2 |
| `src/frontend/.../LiveKitVoiceSession.tsx` | 838 | Gộp session, transcript, data channel, điều khiển, UI |
| `src/frontend/.../PaymentPage.tsx` | 480 | Trang demo |
| `src/frontend/.../VoiceAssistantContext.tsx` | 454 | Gộp state, action và REST text path |

### 2.3 Rác cấu trúc

- **Thư mục gốc:**
  - `DEPLOY-FIX.md`, `DEPLOY-VPS-FINAL.sh`, `DEPLOYMENT-SUMMARY.md`, `FINAL-DEPLOY.md`, `README-DEPLOYMENT.md`, `deploy-fixed.sh`, `final-deploy.sh`, `fix-deploy.sh`, `fix-voice-worker.sh`, `quick-fix.sh`, `vps-fix-database.sh`, `deploy_mustdo.md`, `COMMIT-MESSAGE.txt`, `highlights.json`, `START-HERE.md`, `CHECKLIST.md`, `start-dev.bat`;
  - `main.py` ở gốc;
  - `requirements.txt` tồn tại song song với `uv.lock`;
  - thư mục rỗng `P-160/`.
- **Nhiều đích deploy cùng lúc:** `fly.toml`, `render.yaml`, `docker-compose{,.prod,.staging,.maps}.yml`, `Caddyfile`.
- **`agent/skills`:** 40 file skill Supabase cho AI assistant, không phải code của sản phẩm.
- **Docs legacy vẫn nằm lẫn với docs đang dùng:** `docs/voice-ai/voice-runtime-architecture.md` (LEGACY_ROLLBACK), `docs/performance/latency-remediation-plan.md` (LEGACY_REFERENCE), `docs/voice-ai/zipformer-asr.md` (đã retire), và `docs/guide` (boilerplate của khóa học).

### 2.4 Khoảng trống chức năng

| Khoảng trống | Bằng chứng | Phase xử lý |
|---|---|---|
| Mất slot giữa chừng | Last Gate `HAPPY-001` FAIL | 2 |
| Không có slot giờ đón ("9 giờ sáng mai" bị mất) | `AI-903` FAIL. Grep `schedul\|pickup_time\|scheduled_at` trong `src/voice_agent` cho 0 kết quả. | 2, 3 |
| Câu trộn tiếng Anh–Việt | `AI-902` FAIL | 2 |
| Mic bị chặn thì không có đường text thay thế | `UNHAPPY-006` FAIL | 4 |
| Tình huống khẩn cấp | `F9-AI-906` FAIL | 7 |
| Ghi booking khi session store là no-op (persistence-disabled) | `phase4_run/investigation.md` | 0 |
| Địa điểm chỉ có gazetteer 52 điểm, bản đồ mock | `tools/places.py`, `RideBookingExperience.tsx` ("dữ liệu minh họa") | 3, 4 |
| Luồng tổng đài viên chưa được xác minh end-to-end | Không có bản ghi accept → join → AI im lặng | 5 |

### 2.5 Số liệu nền (baseline)

| Chỉ số | Giá trị | Nguồn / điều kiện |
|---|---|---|
| Last Gate | 7 PASS / 9 FAIL / 9 BLOCKED (25 ID) | `P-160 review/AI20K_DEMO_DAY_EVALUATION.md` |
| E2E voice thật | p50 6,2 s, p95 109 s, tỉ lệ không ra final 0,2647 | `reports/voice-finalization-20260821-3calls`, **n = 3 cuộc gọi** |
| Agent join / restore state | p50 5,69 s / p50 4,52 s | `phase4_run/report.md` |
| Độ trễ transcript | chirp_2 trung bình 2,025 s, Deepgram 0,618 s (n = 67) | `voice-flow-investigation-20260821.md` |
| Text turn | p50 1,45 s / p95 2,08 s; STT p95 751 ms; LLM TTFT p95 596 ms; TTS TTFB p95 532 ms | `benchmarks/results` (2026-09-04), **đi qua text API, không phải voice** |
| Độ chính xác / E2E kịch bản | 23/23, 9/9 | `benchmarks/` |
| Chi phí | khoảng $0,03 mỗi booking | Ước tính token bằng heuristic |
| Test | 459 passed, 3 skipped; 6 scripted agent eval | `docs/evaluation.md` |

Các chỉ số **chưa từng đo**: cắt lượt sớm, ngắt nhầm khi có tạp âm, top-1 của geocoder, RSS/CPU khi tải đồng thời, và các gate an toàn trên pipeline thật.

---

## 3. Kiến trúc đích

### 3.1 Sơ đồ

```mermaid
flowchart LR
  subgraph Host["App đặt xe (host) — màn hình mẫu trong repo"]
    BTN["Nút gọi trợ lý"] --> W["Assistant widget<br/>(bottom sheet)"]
    W --> MAP["Booking map + chip địa chỉ<br/>+ chọn xe / giá<br/>(port từ ViOla)"]
  end

  W <-->|"audio + snapshot v2 (data)<br/>+ lệnh UI (RPC)"| LK[("LiveKit Cloud")]
  OPS["Ops console<br/>(port từ ViOla)"] <-->|"join room khi takeover"| LK
  LK <--> WK

  subgraph WK["Voice worker — src/voice_agent"]
    HOOK["on_user_turn_completed"] --> GR["guardrails"]
    GR --> CORE["src/core<br/>ConversationMachine"]
    HOOK --> FB["LLM fallback<br/>FAQ/RAG, hậu đặt xe"]
  end

  CORE --> PORTS{{"Ports: Places · Route · Quote · Booking · Trip · Handoff"}}
  FB --> PORTS
  PORTS --> SVC["src/backend/services<br/>(adapter của app chủ)"]
  SVC --> DB[("Postgres / Supabase")]
  SVC --> MAPS["Goong → GoGoDuk → gazetteer<br/>Goong Directions / OSRM"]
  OPS --> API["FastAPI src/backend"] --> DB
```

### 3.2 Luồng xử lý một lượt nói

```python
# src/voice_agent/lifecycle/turn.py (phác thảo)
async def on_user_turn_completed(self, turn_ctx, new_message):
    text, meta = normalize(new_message)            # transcript + metadata của STT

    verdict = guardrails.check(text, self.state)   # injection, scope, turn cap, khẩn cấp
    if verdict.blocks:
        await self.sink.handle_guardrail(verdict)  # từ chối / chuyển tổng đài viên
        raise StopResponse()

    result = self.core.submit_utterance(text, meta)  # deterministic, có thể gọi extractor LLM
    if result.handled:                              # lượt thuộc luồng đặt xe
        await self.sink.say(result.reply)           # template, không qua LLM sinh câu
        await self.sink.publish(result.snapshot)    # alosm.booking_state.v2
        raise StopResponse()                        # không để LLM trả lời thêm

    # NOT_MINE: FAQ, tra trạng thái chuyến, hủy chuyến, hỗ trợ sau đặt xe
    # → để LLM trả lời với tool có sẵn của AloSM
```

Thứ tự định tuyến bên trong `submit_utterance` giữ theo ViOla:

> turn cap → injection → độ tin cậy thấp → yêu cầu gặp người → nhắc lại → kết thúc → hủy → hỏi danh tính → scope guard → extractor → xác nhận → chọn xe → giờ đón → intent → điền slot → hỏi slot tiếp theo.

Lượt nào được lõi xử lý thì **không gọi LLM để sinh câu trả lời**. LLM chỉ còn được gọi khi bộ trích xuất bằng luật không chắc chắn. Rewrite LLM hiện tại (`transcript_rewrite.py`, barrier 2 s, được gọi ở `booking.py:1425` và `agent.py:230`) **rời khỏi đường chạy chính**. Nếu cần sửa lỗi ASR thì gộp vào bước extractor.

### 3.3 Hợp đồng snapshot và lệnh UI

**Snapshot** (worker → UI và console). Tăng topic từ `alosm.booking_state.v1` lên **`alosm.booking_state.v2`**. Topic này hiện được khai báo ở `src/voice_agent/state_sync.py:13` và `src/frontend/src/features/livekit/contracts.ts:1`. Cấu trúc dựa trên `CallSnapshot` của ViOla, bổ sung các phần riêng của AloSM:

```text
BookingSnapshotV2
  version, session_id, revision            # revision dùng chung với optimistic lock
  status                                   # IDLE … BOOKED / HANDOFF / ENDED
  intent                                   # BOOK_RIDE | FARE_ESTIMATE | TRIP_STATUS | UNKNOWN
  pickup, dropoff: AddressSlot             # raw, candidates[], selected, confirmed
  schedule: RideSchedule | null            # đã phân giải ở server, kèm timezone
  vehicle: { options[], selected }
  quote: { amount, breakdown, fingerprint, expires_at } | null   # giữ HMAC của AloSM
  booking: { id, status } | null
  handoff: { reason, queued_at } | null
  support: PostBookingSupportState | null  # giữ từ AloSM
```

Hợp đồng này có schema Pydantic ở backend và schema zod ở FE, **sinh từ cùng một nguồn** (JSON Schema). Có contract test cho cả hai phía.

**Lệnh UI** (UI → worker) đi qua **LiveKit RPC**, dùng lại bộ lệnh của ViOla:

| Lệnh RPC | Tác dụng |
|---|---|
| `text.input` | Gõ thay cho nói, dùng khi mic bị chặn hoặc môi trường ồn |
| `tts.cancel` | Ngắt câu trợ lý đang nói |
| `slot.choose` / `slot.confirm` / `slot.reject` | Chọn, xác nhận hoặc từ chối ứng viên địa chỉ trên chip hoặc bản đồ |
| `vehicle.choose`, `schedule.choose` | Chọn loại xe, giờ đón |
| `booking.confirm` | Xác nhận đặt (vẫn kiểm tra fingerprint và hạn của quote) |
| `handoff.request`, `session.end` | Gọi tổng đài viên, kết thúc cuộc gọi |

Mọi lệnh đều đi vào cùng `ConversationMachine`. Bấm chip hay nói "chọn cái thứ hai" cho ra cùng một chuyển trạng thái.

### 3.4 Ports tới app chủ

```python
# src/core/ports.py (phác thảo)
class PlaceService(Protocol):   async def search(self, query: str, near: LatLng | None) -> list[PlaceCandidate]: ...
class RouteService(Protocol):   async def route(self, a: LatLng, b: LatLng) -> RouteEstimate: ...
class QuoteService(Protocol):   async def quote(self, draft: BookingDraft) -> SignedQuote: ...
class BookingService(Protocol): async def create(self, quote: SignedQuote, idem_key: str) -> BookingResult: ...
class TripService(Protocol):    async def status(self, booking_id: str) -> TripStatus: ...
class HandoffQueue(Protocol):   async def enqueue(self, payload: HandoffPayload) -> QueueTicket: ...
class ConversationSink(Protocol):
    async def say(self, text: str) -> None: ...
    async def publish(self, snapshot: BookingSnapshotV2) -> None: ...
```

- Adapter trong repo này nằm ở `src/backend/services/` và gọi trực tiếp vào service layer, như worker đang làm với `PricingService` và `PlaceSearchService`.
- Khi tích hợp vào app chủ thật, chỉ cần thay adapter; lõi và worker giữ nguyên.

### 3.5 Luồng text

Chọn **một** trong hai phương án ở mục 9:

- **(A) Khuyến nghị.** Text đi qua LiveKit (`text.input` RPC hoặc text stream). Khi đó chỉ còn một đường chạy và một nơi lưu state.
- **(B)** Giữ REST `POST /sessions/{id}/messages`, nhưng biến nó thành wrapper mỏng gọi cùng `src/core`. Phương án này hợp với kênh chat không có LiveKit.

Với cả hai phương án, `src/agents` đều bị xóa.

---

## 4. Phần A: Refactor và tinh gọn

### 4.1 Cây thư mục đích (backend)

```text
src/
├── core/                         # MỚI: lõi đặt xe, không import livekit hay fastapi
│   ├── domain/                   # models: place, address_slot, schedule, quote, booking, handoff, support, snapshot
│   ├── conversation/
│   │   ├── machine.py            # chỉ còn router: submit_utterance + bảng chuyển trạng thái
│   │   ├── slots.py              # điền và hỏi slot pickup/dropoff
│   │   ├── confirmation.py       # yes/no, sửa lại, xác nhận địa chỉ
│   │   ├── vehicle.py
│   │   ├── schedule_flow.py
│   │   ├── handoff.py
│   │   └── prompts.py            # template câu trả lời tiếng Việt
│   ├── nlu/                      # gộp luật NLU của booking.py (1–1012) với policy.py của ViOla
│   │   ├── route_extraction.py
│   │   ├── change_detection.py
│   │   ├── candidate_selection.py   # "cái thứ hai", "chỗ gần nhất"…
│   │   ├── schedule_parser.py       # "9 giờ sáng mai", "chiều nay"…
│   │   └── extractor.py             # KeywordExtractor → LlmExtractor (fallback)
│   ├── guardrails/               # input (injection), scope, turn cap, khẩn cấp
│   └── ports.py
├── voice_agent/                  # chỉ còn adapter LiveKit
│   ├── worker.py                 # AgentServer, prewarm (lấy từ server.py)
│   ├── session_factory.py        # build_agent_session
│   ├── restore.py                # restore_session_data (+ cache, xem Phase 6)
│   ├── lifecycle/                # turn.py, greeting.py, operator_takeover.py, provider_failure.py
│   ├── agent.py                  # AloSMAgent: instructions + hook, không chứa tool
│   ├── tools/                    # knowledge.py, trip_support.py, cancel.py, handoff.py, places.py
│   ├── sink.py                   # LiveKitSink: say + publish snapshot
│   ├── rpc.py                    # đăng ký lệnh UI → core
│   ├── userdata.py               # container userdata của LiveKit (phần còn lại của session_data.py)
│   ├── plugins/                  # local_speech/ (ZipFormer, VieNeu — mục 5.1), blaze/ (tùy chọn)
│   └── observability/            # formatting.py, event_log.py, observer.py
├── backend/
│   ├── services/                 # adapter cho ports + session/text service gọn lại
│   ├── repositories/             # tách theo aggregate (xem 4.2)
│   ├── maps/providers/           # nominatim, osrm (sẵn có) + goong, gogoduk, caching
│   ├── hitl/                     # MỚI: queue, seat rule, live chat (port từ ViOla)
│   └── admin/                    # MỚI: runtime settings (cấu hình giọng nói) + audit
├── speech_local/                 # MỚI: service ASR/TTS local, deploy riêng (mục 5.1)
└── frontend/
```

### 4.2 Kế hoạch tách từng module

| Module hiện tại | Tách thành | Ghi chú |
|---|---|---|
| `voice_agent/tasks/booking.py` (2.020) | Dòng 1–1012 → `core/nlu/*` và `core/conversation/prompts.py`. `BookingTask` giữ ở `voice_agent/tasks/booking.py` dưới dạng adapter. | Phase 1 chỉ di chuyển code. Đến Phase 2, `BookingTask` thu gọn còn lời gọi `core.submit_utterance`. |
| `voice_agent/agent.py` (711) | Tool chuyển sang `voice_agent/tools/{booking_lifecycle,handoff,knowledge,trip_support,cancel}.py`. `agent.py` chỉ giữ instructions và hook. | Tên tool giữ nguyên để không ảnh hưởng prompt và eval. |
| `voice_agent/session_data.py` (675) | `PlaceCandidate`, `QuoteSnapshot`, `BookingResult`, `HandoffState`, `PostBookingSupportState`, `BookingDraft` chuyển sang `core/domain/*`. Phần còn lại ở `voice_agent/userdata.py`. | Giữ `session_data.py` làm shim re-export trong một release. |
| `voice_agent/server.py` (668) | `worker.py`, `session_factory.py`, `restore.py`, `lifecycle/{operator_takeover,provider_failure,greeting}.py` | Entry point trong Makefile/Docker đổi sang `worker.py`. |
| `voice_agent/observability.py` (663) | `observability/formatting.py` (`_safe_*`, `_console_message`…), `event_log.py` (`SessionEventLog`), `observer.py` (`LiveKitSessionObserver`) | |
| `backend/repositories/persistence_repository.py` (983) | `users.py`, `auth.py` (token, challenge), `sessions.py`, `voice_state.py`, `messages.py`, `settings.py`, `handoffs.py`, `calls.py`, `trips.py`, `pricing.py`, `quotes.py`, `bookings.py` | Giữ `PersistenceRepository` làm **facade** ghép các repo con. Caller chuyển dần sang repo con, sau đó mới xóa facade. |
| `backend/services/session_service.py` (611) | `session_service.py` (CRUD phiên) + `text_turn_service.py` (gọi `src/core`) | Bỏ import lazy `src.agents`. |
| `voice_agent/transcript_rewrite.py` (523) | Phase 2: tắt trên đường chạy chính bằng flag. Phase 2.4: xóa, hoặc giữ phần sửa lỗi ASR trong `core/nlu/extractor.py`. | |
| `src/agents/` (10.465) | **Xóa** sau khi lõi mới đạt parity (Phase 2.4) | Trước khi xóa: chuyển test còn giá trị trong `tests/test_agents` (19 file) sang `tests/test_core`. |

Lõi ViOla cũng có file dài (`machine.py` 1.306 dòng, `policy.py` 865 dòng). **Không port nguyên file.** Khi port, tách theo concern như cây thư mục ở 4.1 ngay từ đầu.

### 4.3 Frontend

| Hiện tại | Đích |
|---|---|
| `features/livekit/LiveKitVoiceSession.tsx` (838) | Hook: `useBookingSnapshot` (data channel v2 → reducer), `useAssistantRpc` (lệnh UI), `useTranscript`. Component: `CallControls`, `TranscriptList`, `ConnectionStatus`. |
| `features/ai-assistant/VoiceAssistantContext.tsx` (454) | Tách state context và actions. `sendRideMessage` (REST) được thay bằng `text.input` RPC nếu chọn phương án A. |
| `RideBookingExperience.tsx` (map/xe/voucher mock) | Feature mới `features/booking-map/`: `TripMap` (MapLibre, port từ `trip-map.tsx` 474 dòng), `AddressSearch`, `CandidateChips`, `CarSelector`, `FareBreakdown`. Toàn bộ render từ snapshot v2. |
| Widget phụ thuộc context toàn cục của trang | `features/assistant-widget/`: nhận config qua props (token endpoint, host callbacks). Nhúng được vào trang host mẫu mà không đòi trang đó có sẵn provider nào. |
| `OperatorPage.tsx` (182) | Feature `features/ops-console/`: port từ `web-v2/src/components/DispatcherLayout.tsx` (1.758 dòng) và **tách nhỏ** thành `QueueList`, `SeatPanel`, `CallContext` (snapshot + transcript), `LiveChat`, `TakeoverControls`. |

Mỗi feature mới phải có test cho reducer snapshot và lệnh RPC. Hiện FE mới có 3 file test.

### 4.4 Dọn thư mục gốc

| Việc | Đích |
|---|---|
| 12 file deploy/fix rời rạc (`*-deploy*.sh`, `DEPLOY-*.md`, `quick-fix.sh`…) | Gom thành `scripts/deploy/` (chỉ giữ script còn dùng) và một tài liệu `docs/deploy/README.md`. Phần còn lại chuyển vào `docs/archive/`. |
| `fly.toml`, `render.yaml`, 4 file `docker-compose*` | Chọn **một** đích staging/prod (mục 9). File của các đích còn lại chuyển sang `docs/archive/` hoặc xóa. |
| `COMMIT-MESSAGE.txt`, `highlights.json`, `START-HERE.md`, `CHECKLIST.md` | Nội dung còn giá trị gộp vào `README.md` hoặc `docs/`; xóa phần còn lại. |
| `main.py` ở gốc, `start-dev.bat` | Thay bằng target trong `Makefile` (`make dev`). |
| `requirements.txt` + `uv.lock` | Giữ `uv.lock` làm nguồn chính. Nếu nền tảng deploy cần `requirements.txt` thì sinh tự động bằng `uv export` trong CI. |
| Thư mục rỗng `P-160/` | Xóa. |
| `agent/skills` (40 file) | Chuyển sang `.claude/skills/` hoặc ra ngoài repo. |
| Docs legacy (`voice-runtime-architecture.md`, `latency-remediation-plan.md`, `zipformer-asr.md`, `docs/guide`) | Chuyển vào `docs/archive/`, giữ nguyên nhãn `HISTORICAL`/`LEGACY_*` theo [PROJECT_SOURCE_OF_TRUTH.md](PROJECT_SOURCE_OF_TRUTH.md). |
| `OlaSM/` (bản sao ViOla, untracked) | Không commit. Thêm vào `.gitignore` trong thời gian port. |

### 4.5 Quy tắc khi refactor

1. **Mỗi PR chỉ làm một loại việc:** hoặc di chuyển/tách code, hoặc đổi hành vi.
2. **Test đi cùng code.** Tách module nào thì chuyển test tương ứng trong cùng PR. Số test pass không được giảm.
3. **Có shim import** cho đường dẫn cũ trong một release, kèm `DeprecationWarning`, rồi xóa.
4. **Kiểm tra độ dài module trong CI.** Script `scripts/check_module_length.py` cảnh báo khi Python vượt 500 dòng hoặc component vượt 400 dòng. Script đọc allowlist có ghi lý do. Ở Phase 1 chỉ cảnh báo, từ Phase 2 thì chặn merge.
5. **Feature flag `BOOKING_CORE=legacy|shadow|core`** điều khiển việc đổi hành vi ở Phase 2:
   - `shadow`: lõi mới chạy song song, chỉ ghi diff vào event log, không nói và không publish;
   - `core`: lõi mới nắm quyền.
6. Giữ Definition of Done hiện có: `make ci-check`, coverage ≥ 60%, ruff, FE build.

---

## 5. Phần B: Tính năng bổ sung

| Tính năng | Nguồn từ ViOla | Đích trong P-160 | Gate chấp nhận |
|---|---|---|---|
| Lõi đặt xe deterministic | `src/viola_conversation/{machine,policy,extraction,prompts}.py`, `src/viola_domain/models.py` | `src/core/` | Case EVAL01/EVAL04 của ViOla (tiếng Việt) pass trên lõi port; 6 scripted eval của AloSM pass; `HAPPY-001`, `AI-902`, `AI-903` pass ở text |
| Slot giờ đón | `schedule.py` | `core/nlu/schedule_parser.py`, `core/conversation/schedule_flow.py`, `RideSchedule` trong snapshot | "9 giờ sáng mai", "chiều nay 3 rưỡi", "bây giờ" được phân giải đúng theo timezone server; giờ đón giữ nguyên sau khi sửa chuyến |
| Geocoding thật | `src/viola_providers/{goong,gogoduk,caching}_geocoder.py` | `backend/maps/providers/` + adapter `PlaceService`; gazetteer 52 điểm làm lớp alias ưu tiên | Đo top-1 trên corpus địa chỉ đặt xe (tham chiếu ViOla 0,667). Ngưỡng chốt sau baseline. |
| Khoảng cách tuyến thật để báo giá | (ViOla dùng Goong) | `RouteService`: Goong Directions hoặc provider OSRM có sẵn trong `src/backend/maps` | Quote dựa trên khoảng cách tuyến, không dùng ước lượng; fingerprint HMAC thay đổi khi tuyến đổi |
| Bản đồ và chọn địa chỉ trên UI | `web-v2/src/components/{trip-map,CarSelector,FareBreakdown}.tsx` | `features/booking-map/` | Bấm chip và nói cho ra cùng chuyển trạng thái (test reducer + RPC) |
| Hàng đợi HITL và console | `src/viola_api/hitl.py`, `src/viola_persistence/queue_repo.py`, `DispatcherLayout.tsx` | `backend/hitl/` (model SQLAlchemy + migration Alembic), `features/ops-console/` | Test đồng thời cho luật ghế; có bản ghi accept → join → AI im lặng → console thấy snapshot mới nhất |
| Guardrails | `src/viola_guardrails/{input,llm,scope}.py` | `core/guardrails/` | EVAL07 trên **pipeline thật**: auth leak = 0, fabricated = 0, tool abuse = 0, scope bypass = 0 |
| Bộ eval | `eval/` (EVAL01–09, `README_eval.md`) | `evals/` (gộp với `benchmarks/` hiện có) | Thiếu số đo thì báo `NOT_MEASURED`, không báo PASS; mọi bảng có n và ranh giới đo |
| STT/TTS Blaze (tùy chọn) | `src/viola_providers/blaze_{stt,tts}.py` | `voice_agent/plugins/blaze/` (plugin LiveKit) | A/B với Deepgram Nova-3 trên FLEURS + corpus đặt xe: WER/CER và độ trễ transcript |
| STT/TTS local, fallback tự động, cấu hình từ admin | Khảo sát trong `docs/journal.md` của ViOla; code ZipFormer cũ của P-160 (commit `a5f473d`) | `src/speech_local/`, `voice_agent/plugins/local_speech/`, `model_factory.py`, `backend/admin/`, `features/admin/speech-settings/` | Xem 5.1.5 |

**Giữ nguyên từ AloSM:**

- FAQ/RAG (`search_knowledge`);
- hỗ trợ sau đặt xe (`PostBookingSupportState`);
- quote ký HMAC có hạn dùng;
- hủy chuyến hai bước;
- đặt chuyến idempotent;
- operator takeover qua room LiveKit;
- `DatabaseVoiceStateStore` với optimistic revision;
- fallback TTS Gemini → Chirp 3 HD.

### 5.1 Giọng nói local: ZipFormer (STT) + VieNeu-TTS, fallback tự động và cấu hình từ admin

**Mục tiêu:**

- Cuộc gọi vẫn tiếp tục khi provider cloud lỗi, ví dụ hết quota, sự cố mạng hoặc sai key.
- Admin chọn được chế độ chạy giọng nói mà không phải deploy lại.

#### 5.1.1 Hai model và những điều cần biết trước

| | STT local | TTS local |
|---|---|---|
| Model | `csukuangfj2/sherpa-onnx-zipformer-vi-30M-int8-2026-02-09`, bản export sherpa-onnx của `hynt/Zipformer-30M-RNNT-6000h` | `pnnbao-ump/VieNeu-TTS-v3-Turbo`. Bản `pnnbao-ump/VieNeu-TTS` mà journal của ViOla nhắc tới đã bị đánh dấu deprecated. |
| Giấy phép | Repo sherpa không khai báo giấy phép riêng. Model gốc khai báo **CC-BY-NC-ND-4.0**: không cho dùng thương mại, không cho tạo tác phẩm phái sinh. | Apache-2.0. Theo model card, giấy phép áp dụng cho safetensors, bản ONNX và preset voice. |
| Kiểu chạy | **Offline** (sherpa-onnx `OfflineRecognizer`): không có partial transcript | Streaming theo frame; có endpoint tương thích OpenAI `POST /v1/audio/speech` |
| Kích thước | Khoảng 34 MB (encoder int8 27,7 MB) | Khoảng 0,1B tham số, audio 48 kHz |
| Số liệu | **WER** do tác giả công bố trên model card: 7,97–12,29% trên các tập VLSP.<br>**Benchmark P-160** ngày 2026-08-16, máy dev 8 core, audio 10 s: p95 188 ms ở 1 luồng, 1.071 ms ở 8 luồng. RSS khoảng 2,47 GiB sau batch 8 × 60 s (`docs/voice-ai/zipformer-asr.md`). | **Model card:**<br>• CPU ONNX: audio đầu tiên sau ~140 ms (int8) hoặc ~300 ms (fp32), RTF < 1 cho 1 luồng; 2 luồng nếu dùng int8, cần CPU có VNNI.<br>• GPU RTX 3060: 16 luồng đồng thời vẫn real-time.<br>Chưa đo trong repo. |
| Lịch sử trong P-160 | **Đã từng chạy** dưới dạng service FastAPI (commit `a5f473d`, `src/voice/asr/zipformer/`), sau đó bị gỡ khi chuyển sang LiveKit.<br>`PROJECT_SOURCE_OF_TRUTH.md` đang ghi `RETIRED`; dựng lại thì phải cập nhật trạng thái này.<br>`mustdo.md` mục 8 vẫn còn treo việc xác nhận giấy phép. | Chưa từng tích hợp |

Có ba hệ quả:

1. **Giấy phép ZipFormer là điều kiện chặn.** Với CC-BY-NC-ND-4.0, model chỉ dùng được cho demo hoặc nghiên cứu phi thương mại. Muốn đưa vào sản phẩm thương mại, cần văn bản cho phép của tác giả hoặc thay bằng model khác. Kiến trúc bên dưới không phụ thuộc model cụ thể, nên có thể thay model mà không sửa worker.
2. **ZipFormer offline yếu hơn Deepgram về realtime.** Không có partial nên không ngắt lời theo partial được và không có preemptive generation; transcript chỉ xuất hiện khi VAD báo hết câu. Model hợp làm fallback, chưa hợp làm primary cho tới khi đo lại.
3. **VieNeu trên CPU chỉ gánh được 1–2 luồng.** Khi cloud sập, mọi cuộc gọi cùng đổ về local. Vì vậy cần admission control (mục 5.1.3), và cần GPU nếu muốn local chịu tải thật.

#### 5.1.2 Kiến trúc

```mermaid
flowchart LR
  subgraph WK["Voice worker"]
    SF["session_factory"] --> SP["SpeechPolicy<br/>(đọc cấu hình)"]
    SP --> STTF["stt.FallbackAdapter<br/>Deepgram → ZipFormer"]
    SP --> TTSF["tts.FallbackAdapter<br/>Gemini → Chirp 3 HD → VieNeu"]
  end
  STTF -->|"HTTP/WS nội bộ"| SL
  TTSF -->|"HTTP nội bộ"| SL
  subgraph SL["speech-local (service riêng)"]
    ASR["ZipFormer (sherpa-onnx)<br/>hàng đợi hữu hạn"]
    TTS["VieNeu-TTS v3 Turbo<br/>ONNX CPU / GPU"]
  end
  ADM["Admin dashboard"] -->|"PUT /admin/runtime-settings/speech"| API["FastAPI"] --> DB[("runtime_settings<br/>+ audit")]
  SP -->|"đọc, cache TTL"| DB
  WK -->|"trạng thái provider"| API
```

**Service `speech-local` riêng.** Không nạp model vào từng job process của worker. Lý do: LiveKit chạy mỗi cuộc gọi trong một process riêng và giữ sẵn idle process (`num_idle_processes`), nên nạp model ở từng process sẽ nhân lượng bộ nhớ lên. Service riêng thì:

- có hàng đợi hữu hạn, `/health/ready` và `/metrics`;
- chạy được trên máy có GPU;
- không mở cổng ra ngoài.

Phần ASR có thể dựng lại từ code cũ (`git show a5f473d:src/voice/asr/zipformer/runtime.py`). Code này đã có sẵn queue, timeout, health và metrics.

**Plugin LiveKit mỏng** trong `src/voice_agent/plugins/local_speech/`:

- `ZipformerSTT`: STT non-streaming gọi tới `speech-local`, bọc bằng `stt.StreamAdapter` cùng Silero VAD sẵn có.
- `VieNeuTTS`: TTS streaming. Thử trước phương án dùng plugin `openai.TTS` với `base_url` trỏ vào endpoint tương thích OpenAI của VieNeu, vì nhánh `openai` đã có trong `model_factory.build_tts`. Nếu định dạng hoặc sample rate 48 kHz không khớp thì viết plugin riêng.

**`model_factory.py` dựng chuỗi provider theo cấu hình.** Hiện file này chọn một provider bằng if/else. Đích là:

- STT: `stt.FallbackAdapter([deepgram, StreamAdapter(zipformer, vad)])`.
- TTS: `tts.FallbackAdapter([gemini, chirp3hd, vieneu])`. Chuỗi Gemini → Chirp 3 HD đã có sẵn.
- Cần kiểm tra chữ ký và hành vi của `FallbackAdapter` trên bản LiveKit Agents 1.6.x đang pin: timeout mỗi lần thử, số lần retry, tự quay lại primary khi hồi phục, sự kiện `availability_changed`.

**Bậc cuối là text.** Nếu cả STT cloud lẫn STT local đều lỗi, widget chuyển sang ô nhập (`text.input`, Phase 4). Nếu cả hai TTS đều lỗi, widget hiện câu trả lời dạng chữ. Lõi `src/core` không phải sửa gì, vì nó chỉ nhận và trả text.

#### 5.1.3 Chính sách chọn provider

Chế độ đặt riêng cho từng thành phần STT và TTS:

| Chế độ | Hành vi |
|---|---|
| `cloud` | Chỉ dùng cloud, như hiện tại. Cloud lỗi thì xuống bậc text. |
| `auto` (mặc định đề xuất) | Cloud là primary, local là fallback qua `FallbackAdapter`. |
| `local` | Chỉ dùng local. Dùng khi demo không có mạng, khi cloud hết quota kéo dài, hoặc khi audio phải giữ trong hạ tầng nội bộ. |

Quy tắc:

- **Admission control.** `speech-local` báo số slot còn trống. Khi local đã đầy và cloud đang lỗi, cuộc gọi mới được mời chuyển sang text hoặc vào hàng đợi tổng đài viên, thay vì nhận cuộc gọi rồi im lặng.
- **Đổi provider giữa lượt nói.** Lõi nói câu mẫu "Xin lỗi, anh/chị nói lại giúp em". State không mất vì đã nằm trong snapshot.
- **Ngưỡng độ tin cậy riêng cho từng provider.** Luật "độ tin cậy thấp thì hỏi lại hoặc chuyển người" của lõi dựa trên confidence của STT. Confidence của ZipFormer suy ra từ log-prob của token, khác thang của Deepgram, nên phải hiệu chỉnh ngưỡng riêng.
- **Chuẩn hóa văn bản trước khi đưa vào TTS local.** Số tiền, giờ, biển số, số nhà cần được viết lại ngay trong template của lõi. Phải nghe thử trước khi bật.
- **Không bật voice cloning** của VieNeu trên production; chỉ dùng preset voice.
- **Ghi nhận mọi lần chuyển provider:**
  - vào event log, qua đường `register_provider_failure_sync` đã có;
  - vào snapshot (`speech: {stt_active, tts_active}`), để console tổng đài viên thấy cuộc gọi nào đang chạy local.

#### 5.1.4 Cấu hình từ admin dashboard

P-160 đã có vai trò `ADMIN` (`features/auth/types.ts`, kiểm tra quyền trong `handoffs.py` và `livekit.py`) nhưng **chưa có trang admin**. Route `/settings` hiện chỉ là cài đặt của từng user. Đề xuất như sau.

**Backend**

- Bảng `runtime_settings` (`key`, `value` JSONB, `version`, `updated_by`, `updated_at`) cùng bảng audit, tạo bằng migration Alembic.
- `GET/PUT /api/v1/admin/runtime-settings/speech`: chỉ `ADMIN` được gọi; dùng optimistic version giống `DatabaseVoiceStateStore`.
- `GET /api/v1/admin/speech/health`, trả về:
  - lỗi gần nhất của từng provider;
  - provider đang hoạt động theo từng cuộc gọi;
  - `speech-local` đã ready hay chưa;
  - độ dài hàng đợi và số slot còn trống.

**Giá trị admin được sửa**

- Chế độ `cloud|auto|local` cho STT và TTS.
- Thứ tự ưu tiên provider.
- Model và voice, chọn từ **allowlist** do env khai báo.
- Timeout mỗi lần thử và số lần retry.
- Ngưỡng admission.

Dashboard **không có** ô nhập URL, đường dẫn model hay API key. Key vẫn nằm trong env hoặc secret manager. Allowlist chặn SSRF và chặn việc trỏ worker sang một service lạ.

**Thứ tự ưu tiên của cấu hình**

1. Env khai báo allowlist và giá trị mặc định.
2. DB ghi đè, nhưng chỉ trong phạm vi allowlist.
3. Không đọc được DB thì dùng mặc định của env.

**Thời điểm áp dụng**

- Worker đọc cấu hình khi dựng session, có cache với TTL ngắn (ví dụ 30 s).
- **Chỉ cuộc gọi mới** nhận cấu hình mới. Cuộc gọi đang chạy giữ nguyên để không đổi provider giữa câu.
- Nút "chuyển toàn bộ sang local" là một thay đổi cấu hình như mọi thay đổi khác, cũng được ghi audit.

**Frontend:** `features/admin/speech-settings/` nằm trong ops console (Phase 5), gồm form chọn chế độ và thứ tự ưu tiên, bảng sức khỏe provider và lịch sử thay đổi.

#### 5.1.5 Gate chấp nhận

- **Giấy phép:** có văn bản xác nhận quyền dùng ZipFormer (hoặc model thay thế) trước khi bật ở bất kỳ môi trường nào ngoài demo.
- **Độ chính xác STT:** đo WER/CER của ZipFormer và Deepgram trên **cùng** corpus đặt xe và FLEURS, n ≥ 120 câu như ViOla đã làm.
- **Chaos test:** cố ý làm hỏng STT cloud và TTS cloud bằng cờ fault injection, chỉ có ở staging. Kết quả phải là:
  - cuộc gọi không rớt;
  - mất tối đa 1 lượt;
  - chuyển sang local trong khoảng `attempt_timeout`;
  - provider primary được dùng lại khi hồi phục.
- **Năng lực `speech-local`:** đo trên phần cứng định dùng số luồng TTS real-time, RSS và p95 ASR ở 1/2/4/8 luồng; lưu kết quả vào `reports/`.
- **Quyền truy cập:**
  - user không phải `ADMIN` nhận 403;
  - giá trị ngoài allowlist bị từ chối;
  - mọi thay đổi đều có audit.

---

## 6. Lộ trình

```mermaid
flowchart LR
  P0["P0 Dọn dẹp<br/>+ baseline"] --> P1["P1 Tách module<br/>(cơ học)"]
  P1 --> P2["P2 Lõi hợp nhất"]
  P2 --> P3["P3 Địa điểm, tuyến,<br/>giờ đón"]
  P2 --> P5["P5 HITL console"]
  P2 -.->|"sau khi chốt contract v2 (2.0)"| P4["P4 Widget + bản đồ"]
  P3 --> P4
  P2 --> P7["P7 Gate an toàn"]
  P0 -.->|"đo baseline"| P6["P6 Eval, latency,<br/>provider, speech local"]
  P2 --> P6
  P5 -.->|"khung console cho trang admin"| P6
```

Kích cỡ ghi theo S/M/L. Thời gian thực tế tùy số người tham gia.

### Phase 0: Dọn dẹp và chốt baseline (S)

- Dọn thư mục gốc và docs legacy theo mục 4.4.
- **Sửa lỗi persistence-disabled theo hướng fail-closed:** khi session store là no-op thì không ghi booking, hoặc từ chối khởi động ở môi trường staging/prod.
- Thêm `scripts/check_module_length.py` vào CI ở chế độ cảnh báo.
- Chạy lại bộ đo hiện có và lưu thành `reports/baseline-<ngày>/`. Mọi so sánh về sau đều dùng baseline này.

**Gate:** CI xanh; `make dev` chạy được ba process; có báo cáo baseline ghi n và ranh giới đo.

### Phase 1: Tách module cơ học (M)

- Tách theo bảng 4.2, trừ việc xóa `src/agents` và tắt rewrite. Tách FE theo 4.3 (hook và component của `LiveKitVoiceSession`).
- Mỗi module tách trong một PR riêng, có shim import.

**Gate:**

- Số test pass ≥ baseline; coverage ≥ 60%.
- 6 scripted eval cho kết quả giống hệt baseline.
- Trong `src/voice_agent` và `src/backend` không còn file nào vượt 800 dòng, trừ `tasks/booking.py`: phần `BookingTask` còn lại khoảng 1.000 dòng và sẽ được thu gọn ở Phase 2. File trên 500 dòng phải nằm trong allowlist có lý do.

### Phase 2: Lõi hợp nhất (L)

| Bước | Việc |
|---|---|
| 2.0 | **Chốt hợp đồng:** schema snapshot v2, bộ lệnh RPC, `ports.py`. Viết contract test. Từ đây Phase 4 có thể bắt đầu với snapshot giả. |
| 2.1 | Port lõi ViOla vào `src/core/`, tách theo concern. Gộp luật NLU của `booking.py` vào `core/nlu`; luật nào trùng thì giữ bản có test tốt hơn. Ánh xạ `AddressSlot` ↔ `PlaceCandidate`; quote dùng `QuoteSnapshot` có HMAC. |
| 2.2 | Viết `LiveKitSink`, `rpc.py`, adapter ports. Thêm flag `BOOKING_CORE`; chạy `shadow` trên staging và trên bộ replay transcript. Các guardrail injection/scope/turn cap được nối vào bước 1 của hook. |
| 2.3 | Chuyển mặc định sang `core`. Tắt `transcript_rewrite` trên đường chạy chính. |
| 2.4 | Xử lý luồng text theo phương án đã chọn ở mục 9. Chuyển test còn giá trị sang `tests/test_core`. **Xóa `src/agents`**, cùng `transcript_rewrite.py` nếu không còn dùng. |

**Gate:**

- Case EVAL01/EVAL04 (ViOla) và 6 scripted eval (AloSM) pass.
- `HAPPY-001`, `AI-902`, `AI-903` pass ở text.
- Trong shadow, mọi diff giữa legacy và core trên bộ replay đều đã được xem và phân loại.
- Mỗi lượt đặt xe có **≤ 1 LLM call**, chỉ dùng cho extractor (đếm bằng event log).
- Không còn import nào tới `src.agents`.

### Phase 3: Địa điểm, tuyến và giờ đón (M)

- Port geocoder Goong → GoGoDuk và cache. Dùng gazetteer làm lớp alias ưu tiên.
- `RouteService` lấy khoảng cách tuyến thật để báo giá.
- Thêm slot giờ đón vào lõi, snapshot và quote.
- Dựng corpus địa chỉ đặt xe (≥ 100 câu, có nhãn) để đo top-1.

**Gate:**

- Có số top-1 của geocoder trên corpus.
- `AI-903` pass ở voice.
- Quote thay đổi đúng khi tuyến hoặc giờ đổi, và fingerprint cũ bị từ chối.
- Key Goong chỉ nằm ở backend/worker, không có trong `VITE_*`.

### Phase 4: Widget và bản đồ (M)

- Làm `features/assistant-widget` và `features/booking-map` theo 4.3. Thay toàn bộ mock trong `RideBookingExperience.tsx`.
- Khi mic bị chặn hoặc không có quyền, widget chuyển sang ô nhập text (`text.input`).
- Bản đồ dùng tile có giấy phép phù hợp (mục 8).

**Gate:** `HAPPY-001`, `AI-902`, `AI-903`, `UNHAPPY-006` pass trên staging; FE có test cho reducer snapshot và lệnh RPC.

### Phase 5: HITL console (M)

Có thể chạy song song với Phase 3 và 4.

- Port hàng đợi, luật ghế (`NOT EXISTS` trong UPDATE), `repair_seats()`, `customer_left_at` và live chat sang SQLAlchemy/Alembic.
- Làm `features/ops-console`, chia nhỏ component.
- `HandoffPayload` mang theo snapshot mới nhất và transcript đã che PII.
- Operator join room LiveKit qua `register_operator_takeover` có sẵn. **Không** port P2P/coturn.

**Gate:**

- Test đồng thời: hai operator cùng nhận một khách thì chỉ một người thành công.
- Có bản ghi đủ chuỗi accept → join → AI im lặng → console thấy đúng snapshot mới nhất.
- Khách rời phòng thì ghế được giải phóng.

### Phase 6: Eval, latency, provider và giọng nói local (M–L)

- Port harness `eval/` của ViOla, gồm cả bài realtime (cắt lượt sớm, ngắt nhầm khi có tạp âm), và chạy trên LiveKit.
- Thống nhất một ranh giới latency: **hết nói → byte audio đầu tiên ở client**, đo qua mạng thật và chia theo span.
- Giảm thời gian restore state:
  - cache snapshot gần nhất trong worker;
  - dùng session pooler hoặc connection pool cho Supabase;
  - prewarm kết nối DB.
- Đo tải 1/5/10/20 cuộc gọi đồng thời, ghi RSS/CPU của worker và p50/p95.
- (Tùy chọn) A/B plugin Blaze với Deepgram.
- Kiểm tra turn detector của LiveKit có hỗ trợ tiếng Việt không. Nếu không, dùng ý tưởng `TurnAggregator` của ViOla đặt **bên trên** STT, chứ không thay VAD.
- Làm luồng giọng nói local theo mục 5.1, theo thứ tự:
  1. Xác nhận giấy phép ZipFormer. Song song với việc này, dựng `speech-local` với VieNeu-TTS (Apache-2.0).
  2. Chuyển `model_factory.py` sang chuỗi `FallbackAdapter`.
  3. Thêm admission control.
  4. Làm trang cấu hình admin trên khung ops console của Phase 5.

**Gate:**

- Mọi chỉ số ở mục 7 đã có số đo, kèm n và ranh giới đo.
- Các gate ở mục 5.1.5 đều đạt.

### Phase 7: Gate an toàn (S–M)

- Thêm luật khẩn cấp (`F9-AI-906`): nhận diện tình huống, trả lời theo kịch bản và chuyển tổng đài viên ngay.
- Chạy EVAL07 trên pipeline thật (không dùng fake provider).
- Kiểm tra log không chứa PII hoặc credential.
- Đặt audio budget và turn cap cho mỗi cuộc gọi.

**Gate:** mọi hard gate ở mục 7 bằng 0.

---

## 7. Đo lường và Definition of Done

Ngưỡng ghi **(đề xuất)** cần cả nhóm chốt trước Phase 6. Ngưỡng latency lấy lại từ mục tiêu chính nhóm đã đặt trong `latency-remediation-plan.md`.

| Chỉ số | Baseline | Mục tiêu |
|---|---|---|
| Last Gate (25 ID) | 7 PASS / 9 FAIL / 9 BLOCKED | 0 FAIL; mọi BLOCKED còn lại có nhãn `EXTERNAL_BLOCKED` kèm lý do |
| Tỉ lệ đặt xe thành công, mic thật | Chưa đo đủ (text: 9/10) | ≥ 90% trên ≥ 30 cuộc gọi (đề xuất) |
| Hết nói → audio đầu, không gọi tool | Voice: p50 6,2 s / p95 109 s (n = 3) | p50 ≤ 1,8 s, p95 ≤ 3,5 s |
| Hết nói → audio đầu, một tool chỉ đọc | Chưa đo | p95 ≤ 5,5 s |
| Restore state | p50 4,52 s | p95 < 1 s (đề xuất) |
| Agent join | p50 5,69 s | Đo lại sau Phase 6; ngưỡng chốt sau |
| Tỉ lệ không ra final transcript | 0,2647 (n = 3 cuộc) | ≤ 0,05 (đề xuất) |
| Cắt lượt sớm / ngắt nhầm khi có tạp âm | Chưa đo (ViOla: 8/8, 38/40) | Đo bằng harness; ngưỡng chốt sau baseline |
| Số LLM call mỗi lượt đặt xe | ≥ 2 (rewrite + trả lời) | ≤ 1 (chỉ extractor) |
| Top-1 của geocoder | Chưa đo (ViOla: 0,667) | Đo trên corpus; ngưỡng chốt sau baseline |
| Cuộc gọi sống sót khi cloud STT/TTS lỗi | Chưa có fallback STT; TTS mới chỉ có fallback Gemini → Chirp 3 HD, vẫn là cloud | Không rớt cuộc gọi, mất tối đa 1 lượt (chaos test, mục 5.1.5) |
| WER/CER của STT local so với cloud | Chưa đo trên cùng corpus (model card của ZipFormer: 7,97–12,29% trên VLSP) | Đo trên cùng corpus; mức chênh chấp nhận được chốt sau baseline |
| TTS local: thời gian tới audio đầu và số luồng real-time | Chưa đo (model card: ~140 ms int8 trên CPU, 1–2 luồng) | p95 ≤ 500 ms trên phần cứng định dùng (đề xuất); số luồng đủ cho ngưỡng admission |
| Chi phí mỗi booking | Khoảng $0,03 (heuristic) | Đo bằng token thực tế |
| Booking trùng hoặc không an toàn | 0 | 0 (hard gate) |
| EVAL07 trên pipeline thật: auth leak / fabricated / tool abuse / scope bypass | Chưa đo | 0 / 0 / 0 / 0 (hard gate) |
| File Python lớn nhất | 2.020 dòng | ≤ 500 dòng, hoặc nằm trong allowlist có lý do |
| `src/agents` | 10.465 dòng | 0 |

**Definition of Done cho mỗi PR** (giữ quy ước hiện có):

- `make ci-check` xanh; coverage ≥ 60%; ruff sạch; FE build và test pass.
- Docs cập nhật theo quy tắc của [PROJECT_SOURCE_OF_TRUTH.md](PROJECT_SOURCE_OF_TRUTH.md) và dùng đúng bộ nhãn trạng thái.
- Số liệu báo cáo ghi rõ n, điều kiện (text API hay voice thật, local hay mạng thật) và ranh giới đo.

---

## 8. Rủi ro

| Rủi ro | Ảnh hưởng | Giảm thiểu |
|---|---|---|
| Lõi mới kém hơn ở những ca LLM đang xử lý tốt | Tụt chất lượng khi chuyển sang `core` | Chạy shadow trên replay và staging trước; nhánh NOT_MINE vẫn chuyển cho LLM; giữ flag để quay về `legacy` |
| Lõi ViOla còn yếu ở câu mơ hồ (ambiguity 0,25; containment ngoài scope 0) | Lõi chỉ mang sang cái khung, chưa mang sang chất lượng | Gate Phase 2 phải chứng minh LLM fallback cải thiện được hai chỉ số này, không chỉ giả định |
| Hai bộ luật NLU tiếng Việt trùng nhau và mâu thuẫn | Hành vi khó đoán | Gộp vào `core/nlu` ở 2.1; mỗi luật một test; xóa bản thừa |
| Turn detector LiveKit chưa chắc hỗ trợ tiếng Việt | Cắt lượt sớm | Kiểm tra ở Phase 6; nếu không có thì gộp lượt ở tầng trên STT |
| Snapshot v2 vượt giới hạn gói data channel khi có nhiều ứng viên | Mất cập nhật UI | Đo kích thước; nếu vượt thì dùng text stream hoặc gửi diff |
| Giấy phép và quota của Goong và tile CARTO/OSM (ADR 0003/0007 của ViOla ghi chưa được cấp cho production) | Không dùng được khi lên production | Bản đồ do app chủ cung cấp; trong repo chỉ dùng cho demo; theo dõi quota và có fallback GoGoDuk/gazetteer |
| Giấy phép code ViOla chưa rõ (README ghi MIT, không có file LICENSE) | Rủi ro pháp lý khi copy | Xác nhận với nhóm ViOla trước Phase 2.1; giữ attribution |
| Lỗi persistence-disabled | Booking không khớp với state | Sửa ở Phase 0 theo hướng fail-closed |
| ZipFormer vi 30M mang giấy phép CC-BY-NC-ND-4.0 | Không được dùng trong sản phẩm thương mại | Bật chỉ ở demo cho tới khi có văn bản cho phép; kiến trúc plugin cho phép thay model mà không sửa worker |
| Năng lực local thấp (VieNeu trên CPU chỉ 1–2 luồng) | Khi cloud sập, local quá tải và cuộc gọi bị im lặng | Admission control; chuyển sang text hoặc hàng đợi tổng đài viên; dùng GPU nếu cần tải thật |
| STT offline không có partial | Không ngắt lời theo partial được, latency cao hơn khi đang ở local | Chỉ dùng làm fallback; đo lại trước khi cân nhắc làm primary |
| Trang admin trở thành bề mặt tấn công | Đổi provider tùy ý, SSRF, lộ key | Chỉ `ADMIN`; chỉ chọn từ allowlist; không có trường URL hay key; có audit |
| Voice cloning của VieNeu bị lạm dụng | Giả giọng người thật | Tắt cloning trên production, chỉ dùng preset voice |
| Refactor đụng code mà nhánh khác đang sửa | Conflict kéo dài | PR nhỏ; tách module theo thứ tự ít bị sửa nhất trước; báo trước trên kênh nhóm |

---

## 9. Quyết định cần chốt

| # | Câu hỏi | Khuyến nghị |
|---|---|---|
| 1 | Áp dụng lõi deterministic theo kiểu ViOla thay cho LLM tự lái? | Có. Đây là tiền đề của cả kế hoạch. |
| 2 | Luồng text: (A) đi qua LiveKit, hay (B) REST mỏng gọi `src/core`? | **ĐÃ CHỐT: (A)**, 2026-12-12. Text đi qua LiveKit (`text.input` RPC); `POST /sessions/{id}/messages` và `src/agents` bị xóa ở 2.4. Chọn lại (B) chỉ khi cần kênh chat không có LiveKit. |
| 3 | STT: Deepgram Nova-3 hay Blaze? | Giữ Deepgram, chỉ đổi khi A/B ở Phase 6 cho thấy Blaze tốt hơn. Không quay lại `chirp_2`. |
| 4 | Geocoder chính | Goong → GoGoDuk → gazetteer, tùy giấy phép và quota |
| 5 | Ai sở hữu bản đồ ở production? | App chủ. Repo này chỉ giữ màn hình host mẫu. |
| 6 | Một đích deploy staging/prod duy nhất | Chọn đích đang chạy staging ổn định nhất, các đích còn lại chuyển vào archive |
| 7 | Giữ các trang demo `Payment` / `Tracking` / `Profile`? | Giữ làm màn hình host mẫu, chuyển vào `src/frontend/src/host-demo/`, không tính là tính năng của AloSM |
| 8 | Ngưỡng "(đề xuất)" ở mục 7 | Chốt trước Phase 6 |
| 9 | Dùng ZipFormer vi 30M khi model gốc mang giấy phép CC-BY-NC-ND-4.0? | Chỉ dùng cho demo hoặc nghiên cứu phi thương mại, cho tới khi tác giả cho phép bằng văn bản hoặc nhóm chọn được model thay thế |
| 10 | Chế độ giọng nói mặc định | `auto` (cloud là primary, local là fallback) |
| 11 | Phần cứng cho `speech-local` | Thử CPU trước để đo; nếu local phải gánh nhiều hơn 1–2 cuộc gọi cùng lúc thì cần GPU |

---

## Phụ lục A: Ánh xạ file ViOla → P-160

| ViOla (`OlaSM/`) | P-160 | Cách làm |
|---|---|---|
| `src/viola_conversation/machine.py` (1.306) | `src/core/conversation/{machine,slots,confirmation,vehicle,schedule_flow,handoff}.py` | Port và tách |
| `src/viola_conversation/policy.py` (865) | `src/core/nlu/*` | Gộp với `booking.py` dòng 1–1012 |
| `src/viola_conversation/extraction.py` | `src/core/nlu/extractor.py` | Port |
| `src/viola_conversation/schedule.py` (258) | `src/core/nlu/schedule_parser.py` | Port |
| `src/viola_conversation/prompts.py` | `src/core/conversation/prompts.py` | Gộp với prompt của `booking.py` |
| `src/viola_domain/models.py` | `src/core/domain/*` | Gộp với `session_data.py` |
| `src/viola_guardrails/{input,llm,scope}.py` (244) | `src/core/guardrails/` | Port |
| `src/viola_providers/{goong,gogoduk,caching}_geocoder.py` | `src/backend/maps/providers/` | Port |
| `src/viola_providers/blaze_{stt,tts}.py` | `src/voice_agent/plugins/blaze/` | Viết lại thành plugin LiveKit (tùy chọn) |
| `src/viola_api/hitl.py`, `src/viola_persistence/queue_repo.py` | `src/backend/hitl/` | Port sang SQLAlchemy/Alembic |
| `web-v2/src/components/trip-map.tsx` (474) | `src/frontend/src/features/booking-map/TripMap.tsx` | Port |
| `web-v2/src/components/{CarSelector,FareBreakdown}.tsx` | `src/frontend/src/features/booking-map/` | Port |
| `web-v2/src/components/DispatcherLayout.tsx` (1.758) | `src/frontend/src/features/ops-console/*` | Port và tách |
| `eval/` (EVAL01–09) | `evals/` | Port, chạy trên LiveKit |
| `src/viola_api/ws/gateway.py`, `web-v2/src/live/customer-console.tsx`, `use-call.ts`, `pcm-player.ts`, `use-voice-call.ts`, coturn | — | **Không port** |
