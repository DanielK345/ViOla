# Việc cần key / dịch vụ thật (làm tuần tự)

> File cục bộ, **không commit** (cùng nhóm với `HAVEDONES.md` và `REFACTOR_VIOLA_INTEGRATION_PLAN.md`).
> Mọi thứ dưới đây là việc mà test tự động và fake provider không chứng minh được.
> Làm theo thứ tự: bước sau dùng kết quả của bước trước.

Chạy lệnh từ thư mục gốc repo. Không đặt key vào biến `VITE_*` (trừ Maptiles key ở bước 5).

## 0. Trước khi gắn key (không cần key)

- [ ] **Thu hồi (xoay) LangSmith key cũ trên LangSmith.** Giá trị đã bị xóa khỏi `.env.example`, nhưng vẫn còn trong lịch sử Git từ bản gốc. Code hiện không còn dùng LangSmith.
- [ ] Tạo `.env` từ `.env.example`, `src/frontend/.env.local` từ `src/frontend/.env.example`.

## 1. Postgres / Supabase

| Cần | Biến |
|---|---|
| Chuỗi kết nối Postgres | `DATABASE_URL` |

- [ ] `uv run alembic upgrade head` — đích là Postgres thật. SQLite không chạy được migration gốc `9e9b6f420a9a` (ALTER constraint), nên migration `0008`–`0011` mới chỉ được review tĩnh, chưa chạy thật.
- [ ] Kiểm tra head duy nhất là `0011_voice_call_metadata` (`uv run alembic heads`).
- [ ] `make seed-demo-operator` để có tài khoản tổng đài viên.
- [ ] Job CI chạy Postgres cho luật ghế HITL (hiện chỉ test trên SQLite, chưa chứng minh hành vi READ COMMITTED).

## 2. LiveKit

| Cần | Biến |
|---|---|
| URL, API key, secret của project LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` |

- [ ] Chạy `make livekit-backend`, `make livekit-worker`, `make livekit-frontend` (hoặc `start-dev.bat`).
- [ ] Worker đăng ký được agent tên `alosm-voice`; khách vào phòng và agent tự join.
- [ ] Xác nhận token route chỉ cấp khi session gắn với đăng nhập (`/auth/me` trả `session_id`).

## 3. Pipeline giọng nói: Blaze STT + Blaze TTS + Groq LLM (giống ViOla)

Mặc định của worker nay là `LIVEKIT_STT_PROVIDER=blaze`, `LIVEKIT_TTS_PROVIDER=blaze`, `LIVEKIT_LLM_PROVIDER=groq`.
Thiếu biến nào thì `configuration_errors()` nêu đúng tên biến đó trước khi worker nhận cuộc gọi.

| Thành phần | Biến cần điền |
|---|---|
| Blaze STT/TTS | `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN`, `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` (`BLAZE_STT_MODEL=stt-stream-1.5`, `BLAZE_STT_LANGUAGE=vi` đã có sẵn) |
| Groq LLM | `GROQ_API_KEY` (model mặc định `llama-3.3-70b-versatile`, đổi bằng `LIVEKIT_LLM_MODEL`) |

Lấy giá trị Blaze từ tài khoản đã dùng cho ViOla (`BLAZE_*` trong `.env` của họ). Không đặt vào biến `VITE_*`.

- [ ] Gọi một cuộc đặt xe hoàn chỉnh với `BOOKING_CORE=core` (mặc định). Quan sát: agent chào bằng giọng Blaze, nghe đúng tiếng Việt, đọc đúng địa chỉ, nói lại báo giá.
- [ ] **Blaze STT:** xem log có `partial` rồi `final`; nói chen lúc agent đang nói (barge-in) thì agent dừng.
- [ ] **Blaze TTS:** đo thời gian từ khi gửi câu đến byte audio đầu. Mỗi câu mở một WebSocket mới và đi qua 4 bước bắt tay (ViOla đo `tts.connect` và `tts.request` tách riêng); nếu chậm, cân nhắc bắt tay sớm hoặc dùng lại kết nối.
- [ ] **Groq LLM:** xác nhận model còn tồn tại trên tài khoản Groq và gọi được tool. Hai tham số chưa kiểm chứng với Groq thật: `parallel_tool_calls=false` và tắt strict tool schema (`_strict_tool_schema=False`, cách plugin LiveKit dùng cho các provider tương thích OpenAI). Nếu Groq từ chối, báo lỗi 400 sẽ nằm trong log của worker.
- [ ] **Độ tin cậy STT:** Blaze không trả confidence. Worker coi `0.0` là "không biết" (không phải 0%), nên không tự chuyển tổng đài vì "nghe không rõ". Kiểm lại bằng cách nói nhỏ/ồn: agent phải hỏi lại, không chuyển người ngay.
- [ ] **Giới hạn đồng thời của Blaze:** tài liệu của họ không nêu. Mở 3–5 cuộc gọi cùng lúc, theo dõi lỗi kết nối.
- [ ] Đo: thời gian từ mở cuộc gọi đến lời chào đầu; từ hết nói đến byte audio đầu (p50/p95). Ghi số vào `reports/`.
- [ ] **Kiểm thứ tự `session.say` và `StopResponse`** khi engine tự trả lời (chưa từng chạy trên worker thật).
- [ ] Thử `BOOKING_CORE=shadow` rồi `legacy` để xác nhận quay lui được.
- [ ] Muốn quay về stack cũ để so sánh: đặt `LIVEKIT_STT_PROVIDER=livekit` (Deepgram), `LIVEKIT_TTS_PROVIDER=google`, `LIVEKIT_LLM_PROVIDER=openai` kèm các biến của từng bên.

## 4. Geocoding và định tuyến

| Cần | Biến |
|---|---|
| Goong REST key (backend) | `GOONG_API_KEY` |
| GoGoDuk key | `GOGODUK_API_KEY` |

- [ ] Đặt provider geocoding/routing sang `goong` / `gogoduk` (mặc định vẫn là nominatim/osrm). Backend sẽ từ chối khởi động production nếu thiếu key của provider đã chọn (`production_readiness_errors`).
- [ ] Đo top-1 trên corpus 135 câu:
  `python scripts/eval_geocoding.py --chain goong,gogoduk --alias`
  Mốc gazetteer offline: 0,381 (84 ca `single_target`); mốc ViOla với Goong: 0,667.
- [ ] Xác nhận giấy phép Goong/GoGoDuk cho production (ADR của ViOla ghi chưa được cấp).
- [ ] Kiểm: báo giá đổi khi tuyến hoặc giờ đón đổi; `booking.confirm` với fingerprint cũ bị từ chối (`QUOTE_STALE`).

## 5. Bản đồ phía trình duyệt

| Cần | Biến |
|---|---|
| **Maptiles key** của Goong, giới hạn theo referrer (khác `GOONG_API_KEY`) | `VITE_GOONG_MAPTILES_KEY` (trong `src/frontend/.env.local`) |
| Hoặc tile của app chủ | `VITE_MAP_TILE_URL`, `VITE_MAP_ATTRIBUTION` |

- [ ] Đặt giới hạn referrer cho Maptiles key trong dashboard Goong **trước khi** build.
- [ ] Không bao giờ đặt `GOONG_API_KEY` vào `VITE_*`.
- [ ] Tile mặc định (OSM/CARTO) chỉ để dev, không được cấp phép cho production.
- [ ] **Quyết định đang chờ:** test `tests/test_backend/test_maps_provider_config.py::test_map_keys_never_reach_the_browser_bundle_configuration` đang fail vì chặn mọi biến `VITE_*GOONG*`, kể cả `VITE_GOONG_MAPTILES_KEY`. Cần quyết định có cho phép đúng tên biến đó (key công khai, có giới hạn referrer) không, rồi sửa test cho khớp. Mình chưa sửa vì đây là một chốt chặn bảo mật.

## 6. Luồng tổng đài viên (HITL)

- [ ] Hai trình duyệt (hoặc một cửa sổ ẩn danh): một màn khách và một màn tổng đài viên, đăng nhập hai tài khoản khác nhau.
- [ ] Quay chuỗi: khách bấm chuyển người → hàng chờ hiện → tổng đài viên nhận → vào phòng LiveKit → AI im → console thấy snapshot và transcript mới nhất.
- [ ] Tổng đài viên: chat, báo giá, đặt xe thay khách (idempotency), đóng cuộc gọi với các lý do `BOOKED`, `ANSWERED`, `NO_RIDE_NEEDED`, `CUSTOMER_LEFT`, `OTHER`.
- [ ] Khách rời phòng giữa chừng: ghế được nhả.
- [ ] **Rớt kết nối của tổng đài viên:** token vẫn cấp khi handoff `accepted` hoặc `connected` (đã có test). Thử thật: ngắt mạng của tổng đài viên giữa cuộc gọi rồi bấm vào lại.
- [ ] Hub SSE chạy trong một process; muốn nhiều instance cần LISTEN/NOTIFY.

## 7. Phase 6 (giọng nói local và admin)

Chỉ làm khi nhánh `refactor-n-upgrade` / `refactor/phase-6` được đưa vào `main`.

- [ ] Giấy phép ZipFormer (model gốc CC-BY-NC-ND-4.0): xin phép tác giả hoặc đổi model trước khi dùng ngoài demo.
- [ ] Tải model ZipFormer và VieNeu-TTS-v3-Turbo, dựng service `speech-local` (chưa viết).
- [ ] A/B Deepgram với ZipFormer trên FLEURS và corpus đặt xe (WER/CER, latency).
- [ ] Chaos test: tắt key cloud giữa cuộc gọi, kiểm fallback `auto` sang local, và bậc cuối là text.
- [ ] Tải đồng thời 1/5/10/20 cuộc gọi: RSS, CPU, p50/p95.
- [ ] Langfuse (`LANGFUSE_*`) nếu muốn trace.

## 8. Việc test thủ công trên giao diện ViOla

- [ ] Gọi bằng mic thật trên Chrome và Safari; từ chối quyền mic và kiểm tra ô nhập text thay thế.
- [ ] Mất mạng giữa cuộc gọi: widget nối lại đúng một lần, không đặt xe lặp.
- [ ] Hủy `tts.cancel` khi khách chen ngang.
- [ ] Đặt xe có giờ đón `LATER`: hook đã có lệnh có kiểu `schedule.choose` (`kind: scheduled`, giờ +07:00), nhưng chưa có ô chọn giờ nào trên giao diện khách gọi nó; hiện lời nói vẫn đi qua parser của engine. Kiểm giờ nói 'tám giờ sáng mai' ra đúng giờ.
- [ ] Lỗi dịch vụ (STT/TTS/LLM) hiện trên màn khách khi tắt key giữa cuộc gọi, và mất khi lượt sau thành công.
- [ ] Khi tổng đài viên vào phòng, màn khách chuyển sang trạng thái đã được nhận ngay (không phải chờ poll 2 giây).
