# Hướng dẫn cài đặt chi tiết

Bản rút gọn nằm ở [README](../README.md#cài-đặt). Tài liệu này giữ đủ các profile chạy, cấu hình
PostgreSQL và migration, tài khoản, và cách debug cuộc gọi.

## 1. Yêu cầu

- Python 3.12 và [uv](https://docs.astral.sh/uv/)
- Node.js 22 trở lên và npm
- FFmpeg/FFprobe (chỉ cần cho các script đo ASR)
- `make` là tùy chọn. Windows không có sẵn `make`, nên mọi bước bên dưới đều có lệnh đầy đủ.

## 2. Cài đặt (một lần)

```bash
uv sync
cp .env.example .env            # PowerShell: Copy-Item .env.example .env
cd src/frontend
npm ci
cp .env.example .env.local      # PowerShell: Copy-Item .env.example .env.local
```

Không commit `.env` hay `.env.local`. Không đặt key hay secret vào biến `VITE_*` vì chúng nằm trong
bundle của trình duyệt. Ngoại lệ duy nhất là `VITE_GOONG_MAPTILES_KEY`, một key bản đồ công khai, và
phải giới hạn theo referrer trong dashboard Goong.

## 3. Chọn một profile

| Profile | Cần gì | Chạy được gì | Không chạy được |
|---|---|---|---|
| **A. Smoke, không key** | Không | Backend, đăng nhập, REST API, Swagger, frontend mở được | Cuộc gọi của khách (luôn đi qua LiveKit) |
| **B. Dev với database** | SQLite (mặc định) hoặc Postgres | Dữ liệu lưu qua restart, đăng ký tài khoản, operator | Voice |
| **C. Đầy đủ voice** | LiveKit, Blaze, Groq, (Goong), Postgres nên dùng | Toàn bộ luồng gọi, bản đồ, tổng đài | |

Ở chế độ `http` (mặc định), màn gọi của khách luôn kết nối LiveKit. Muốn xem cuộc gọi, bạn cần profile C.

## 4. Profile A: smoke không key

Đặt trong `.env`:

```env
APP_ENV=test
AGENT_LLM_ENABLED=false
```

`APP_ENV=test` dùng adapter in-memory (mất dữ liệu khi restart) và có sẵn tài khoản khách
`0901234567` / `Password123!`. Không cần chạy migration.

## 5. Profile B: dev có database

Với `APP_ENV=development`, backend tự tạo schema (`create_all`) khi khởi động. Mặc định dùng
`sqlite:///./data/app.db`, không cần cài gì thêm. Tài khoản demo không tự được seed: hãy tạo tài khoản
như mục 2.8.

Để dùng PostgreSQL (nên dùng khi kiểm chứng persistence thật, ví dụ Supabase), đặt hai URL riêng rồi
chạy migration:

```env
DATABASE_URL=postgresql://postgres.<PROJECT_REF>:<PASSWORD>@<POOLER_HOST>:5432/postgres
DATABASE_URL_MIGRATIONS=postgresql://postgres:<PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres
```

```bash
uv run alembic upgrade head     # đầu chuỗi hiện tại: 0009_runtime_settings
```

- Không chạy migration qua transaction pooler. Dùng direct hoặc session URL cho `DATABASE_URL_MIGRATIONS`.
- `alembic upgrade head` **không chạy được trên một SQLite mới** (migration `0003` thêm ràng buộc ngoài
  batch mode). Đây là giới hạn đã biết; với SQLite hãy để backend tự tạo schema như trên.
- Database đã chạy chuỗi migration cũ sẽ được tự đổi id trong `alembic_version` khi chạy lệnh trên.
  Chi tiết và bảng đối chiếu: [migrations/README.md](../migrations/README.md).

## 6. Profile C: đầy đủ voice

Điền các biến sau vào `.env` (`.env.example` chỉ liệt kê các biến cần đặt; phần còn lại có mặc định trong
`src/backend/config.py` và `src/voice_agent/config.py`):

| Nhóm | Biến | Ghi chú |
|---|---|---|
| LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Cùng một LiveKit project cho backend và worker |
| STT + TTS | `LIVEKIT_STT_PROVIDER=blaze`, `LIVEKIT_TTS_PROVIDER=blaze`, `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN`, `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` | Thông tin kết nối do nhà cung cấp Blaze cấp |
| LLM | `LIVEKIT_LLM_PROVIDER=groq`, `GROQ_API_KEY` | Mặc định model `llama-3.3-70b-versatile` qua endpoint tương thích OpenAI |
| Lõi đặt xe | `BOOKING_CORE=core` | `legacy` quay về `BookingTask` cũ; `shadow` chỉ ghi chênh lệch |
| Địa chỉ + tuyến | `GEOCODING_PROVIDER=goong,gogoduk,nominatim`, `ROUTING_PROVIDER=goong,osrm`, `GOONG_API_KEY`, `GOGODUK_API_KEY` | Mỗi danh sách là chuỗi fail-over, mục đầu ưu tiên. Mặc định (`nominatim`, `osrm`) trỏ tới `localhost:8088` và `localhost:5000`, tức là phải tự dựng bằng `Docker/docker-compose.maps.yml` sau khi import dữ liệu OSM (`scripts/maps/`). Không có provider nào chạy thì `/ready` báo `not_configured`, địa chỉ không có tọa độ và lõi sẽ không cho đặt xe |
| Bản đồ ở trình duyệt | `VITE_GOONG_MAPTILES_KEY` trong `src/frontend/.env.local` | Key công khai, giới hạn theo referrer |
| Bảo mật | `QUOTE_SIGNING_KEY`, `FIELD_ENCRYPTION_KEY` | Mỗi cái tối thiểu 32 ký tự; tạo bằng lệnh bên dưới |

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Có thể thay từng thành phần bằng provider khác: STT `livekit` (Deepgram) / `elevenlabs` / `google`,
LLM `livekit` / `openai`, TTS `google` / `openai` / `livekit`. Thêm thông tin xác thực của provider đó
(`OPENAI_API_KEY`, `ELEVEN_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_CLOUD_PROJECT`); các biến còn
lại của chúng nằm trong `src/voice_agent/config.py`.

## 7. Chạy ba tiến trình

Mở ba terminal, tất cả bắt đầu từ thư mục gốc của repo. Chỉ chạy **một** worker `alosm-voice`.

| # | Tiến trình | Lệnh | Địa chỉ |
|---|---|---|---|
| 1 | Backend | `uv run --python 3.12 uvicorn src.main:app --reload --host 0.0.0.0 --port 8000` | http://localhost:8000 (Swagger tại `/docs`) |
| 2 | Voice worker | `uv run --python 3.12 python -m src.voice_agent.server dev --log-level INFO` | Không có cổng; kết nối ra LiveKit |
| 3 | Frontend | `cd src/frontend && npm run dev` | http://127.0.0.1:5175 |

Lối tắt nếu có `make`: `make livekit-backend`, `make livekit-worker`, `make livekit-frontend`.
Trên Windows, `start-dev.bat` mở sẵn cửa sổ backend và frontend; worker vẫn phải chạy riêng.

Vite chuyển tiếp `/api`, `/health`, `/ready` và `/ws` sang `127.0.0.1:8000`, nên trình duyệt không gọi
chéo origin. Chỉ đặt `VITE_API_BASE_URL=http://localhost:8000` khi đã thêm origin đó vào `CORS_ORIGINS`.

Kiểm tra nhanh sau khi chạy:

```bash
curl http://localhost:8000/health            # {"status":"ok",...}
curl http://localhost:8000/ready             # database, cấu hình, nhà cung cấp maps
curl http://localhost:8000/api/v1/status     # engine, livekit_configured, livekit_agent_name
```

`livekit_configured` phải là `true` trước khi thử cuộc gọi. Worker khởi động đúng khi log hiện
`registered worker` với agent `alosm-voice`.

## 8. Tài khoản và vai trò

Frontend không có màn đăng ký; vai trò do server quyết định và quyết định màn hình nào hiện ra.

```bash
# Khách: đọc phiên bản điều khoản rồi đăng ký
curl http://localhost:8000/api/v1/policies/current          # lấy "catalog_version"
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"full_name":"Khach Demo","phone":"0912345678","password":"Password123!",
       "accepted_terms_version":"<catalog_version>","accepted_privacy_version":"<catalog_version>"}'

# Tổng đài viên (chỉ môi trường không phải production): 0900000001 / Operator123!
uv run python -m scripts.seed_demo_operator
```

Tài khoản `ADMIN` không có script seed và không đăng ký được qua API; đặt `role = 'ADMIN'` trực tiếp
trong bảng `users` của database dev. Admin dùng được API `/admin/runtime-settings/speech` và
`/admin/speech/health`.

## 9. Chạy thử một cuộc đặt xe

1. Đăng nhập bằng tài khoản khách ở http://127.0.0.1:5175, cho phép microphone.
2. Bấm gọi, rồi nói hoặc gõ: *"Cho tôi xe 4 chỗ từ VinUni tới Hồ Gươm"*. Chọn ứng viên cụ thể khi
   trợ lý hỏi (ví dụ *"Cổng chính VinUni"*, *"Bưu điện Hà Nội"*), rồi bấm xác nhận.
3. Để thử tổng đài: ở một cửa sổ khác đăng nhập tài khoản operator, rồi ở cuộc gọi của khách nói
   *"Cho tôi gặp người thật"*.

Nếu agent chưa vào phòng ở lần đầu (cold start), UI tự tạo lại đúng một cuộc gọi. Nếu vẫn lỗi, nút
**Tạo lại cuộc gọi** đóng session cũ và tạo call ID, room và dispatch mới.

Debug mất câu, ngắt giọng hay nhận sai địa điểm: chạy worker với log sự kiện LiveKit. Bản đầy đủ lưu
dạng JSONL ở `logs/livekit/`.

```bash
LIVEKIT_DEBUG_EVENT_LOG=true LIVEKIT_DEBUG_TRANSCRIPTS=true \
  uv run --python 3.12 python -m src.voice_agent.server dev --log-level INFO
```

Transcript mặc định không được lưu; chỉ bật cho phiên local đã được phép debug. Logger không ghi raw
audio, token, credential, tool arguments hay provider payload.

## 10. Biến môi trường chính

| Biến | Khi nào cần | Vai trò |
|---|---|---|
| `APP_ENV` | Luôn có | `development`, `test` hoặc `production` |
| `DATABASE_URL` | Luôn có | SQLite local hoặc PostgreSQL runtime URL |
| `DATABASE_URL_MIGRATIONS` | Postgres/Supabase | Connection riêng cho Alembic |
| `BOOKING_CORE` | Voice | `core` (mặc định), `shadow`, `legacy` |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Voice | Cùng một LiveKit project |
| `LIVEKIT_STT_PROVIDER`, `LIVEKIT_TTS_PROVIDER`, `LIVEKIT_LLM_PROVIDER` | Voice | Mặc định `blaze`, `blaze`, `groq` |
| `BLAZE_*`, `GROQ_API_KEY`, `GROQ_BASE_URL` | Voice | Chỉ nằm ở worker, không bao giờ để `VITE_` |
| `GOONG_API_KEY`, `GOGODUK_API_KEY` | Địa chỉ/tuyến thật | Chỉ ở backend và worker |
| `GEOCODING_PROVIDER`, `ROUTING_PROVIDER` | Maps | Chuỗi fail-over, ví dụ `goong,gogoduk,nominatim` và `goong,osrm` |
| `NOMINATIM_BASE_URL`, `OSRM_BASE_URL` | Maps tự dựng | Mặc định `http://localhost:8088` và `http://localhost:5000` |
| `GEOCODING_CACHE_TTL_SECONDS` | Maps | Thời gian nhớ kết quả tìm địa chỉ; `0` là tắt cache |
| `QUOTE_SIGNING_KEY` | Báo giá bền | Secret tối thiểu 32 ký tự |
| `FIELD_ENCRYPTION_KEY` | 2FA | Secret tối thiểu 32 ký tự |
| `AGENT_LLM_ENABLED` | Chat text dùng LLM | Mặc định bật; đặt `false` khi smoke (không có trong `.env.example`) |
| `VITE_API_MODE` | Frontend | `http` (mặc định) hoặc `fake` (prototype offline) |
| `VITE_GOONG_MAPTILES_KEY` | Bản đồ production | Key công khai, giới hạn referrer |

Tile công cộng của OSM và CARTO không được cấp phép cho production; dùng tile của app chủ hoặc Goong.
Hướng dẫn database: [docs/verification/database.md](verification/database.md).

`APP_ENV=production` hiện cố ý **không** sẵn sàng: `production_readiness_errors()` luôn trả
`DURABLE_SERVICE_PERSISTENCE_REQUIRED` cho tới khi migration live, kiểm chứng PostgreSQL, role tối thiểu
quyền và gate nhiều instance hoàn tất. Không có biến môi trường nào bỏ qua được gate này.

## 11. Kiểm tra chất lượng

```bash
make ci-check        # cùng các gate như CI
```

Nếu không có `make`, chạy tương đương:

```bash
uv run --python 3.12 ruff check src tests scripts eval_cases
uv run --python 3.12 python -m compileall -q src tests scripts eval_cases
uv run --python 3.12 python scripts/export_contract_schemas.py --check
uv run --python 3.12 python scripts/check_module_length.py --strict
uv run pytest -q --cov=src --cov-fail-under=60

cd src/frontend
npm run lint && npm run test && npm run build
```

- Backend phải đạt tối thiểu 60% line coverage. Frontend phải qua `tsc`, test và build.
- Đổi snapshot hoặc lệnh UI thì chạy `make contracts` (hoặc `python scripts/export_contract_schemas.py`)
  để sinh lại `contracts/*.schema.json`; test fail nếu schema lệch model.
- Hai test chỉ fail trên máy Windows do dấu phân cách đường dẫn và độ phân giải đồng hồ:
  `test_config` (`test_livekit_accepts_complete_native_pipeline_configuration`) và `test_observability`
  (`test_console_log_labels_asr_tool_and_tts_with_safe_fields`). CI Linux không bị ảnh hưởng.
- Eval hội thoại: `uv run python -m eval_cases.run_agent_workflow_evals`, kết quả ở
  [eval_cases/](../eval_cases/README.md). Đo geocoder: `python scripts/eval_geocoding.py` (cần key thật).
