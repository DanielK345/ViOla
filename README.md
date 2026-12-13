<div align="center">

<h1>🚖 AloSM — Trợ lý đặt xe bằng giọng nói</h1>

<h3>Trợ lý AI đặt xe qua giọng nói và text, nhúng vào app đặt xe</h3>

<p>Hội thoại tự nhiên · Địa chỉ và báo giá theo tuyến thật · Xác nhận an toàn · Chuyển tổng đài viên</p>

<p>
  <img alt="React 19" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=white&labelColor=3a3a3a">
  <img alt="TypeScript 5" src="https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white&labelColor=3a3a3a">
  <img alt="Vite 8" src="https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white&labelColor=3a3a3a">
  <img alt="Tailwind CSS 4" src="https://img.shields.io/badge/Tailwind-4-06B6D4?logo=tailwindcss&logoColor=white&labelColor=3a3a3a">
  <img alt="MapLibre 6" src="https://img.shields.io/badge/MapLibre-6-396CB2?logo=maplibre&logoColor=white&labelColor=3a3a3a">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white&labelColor=3a3a3a">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white&labelColor=3a3a3a">
  <img alt="LiveKit Agents 1.6" src="https://img.shields.io/badge/LiveKit_Agents-1.6-2E6BE6?logo=livekit&logoColor=white&labelColor=3a3a3a">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-Alembic-4169E1?logo=postgresql&logoColor=white&labelColor=3a3a3a">
  <img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white&labelColor=3a3a3a">
</p>

<p>
  <a href="#giới-thiệu">Giới thiệu</a> ·
  <a href="#1-kiến-trúc">Kiến trúc</a> ·
  <a href="#2-khởi-động-ứng-dụng">Khởi động</a> ·
  <a href="#3-biến-môi-trường-chính">Biến môi trường</a> ·
  <a href="#4-kiểm-tra-chất-lượng">Kiểm tra</a> ·
  <a href="#5-cấu-trúc-thư-mục">Cấu trúc</a> ·
  <a href="docs/README.md">Tài liệu</a>
</p>

</div>

---

## Giới thiệu

Trợ lý đặt xe bằng **giọng nói hoặc text**, thiết kế như một tính năng bổ trợ nhúng vào app đặt xe.
Khách nói (hoặc gõ) điểm đón, điểm đến, loại xe, giờ đón; trợ lý hỏi lại phần còn thiếu, báo giá theo
tuyến đo được và chỉ đặt xe sau khi khách xác nhận. Khi trợ lý không xử lý được, cuộc gọi chuyển cho
tổng đài viên (HITL).

Đọc tiếp: [docs/README.md](docs/README.md) · [docs/LIVEKIT_TEAM_SETUP.md](docs/LIVEKIT_TEAM_SETUP.md) ·
[docs/PROJECT_SOURCE_OF_TRUTH.md](docs/PROJECT_SOURCE_OF_TRUTH.md) ·
[docs/PROJECT_SYSTEM_SPECIFICATION.md](docs/PROJECT_SYSTEM_SPECIFICATION.md)

## 1. Kiến trúc

### 1.1 Toàn cảnh

Ba tiến trình chạy cùng nhau: **frontend** (trình duyệt), **backend FastAPI** và **voice worker**.
Backend và worker là hai process riêng, dùng chung một database. Audio, snapshot đặt xe và lệnh UI đi
qua LiveKit; mọi thứ còn lại đi qua REST `/api/v1`.

```mermaid
flowchart LR
    subgraph FE["Trình duyệt: frontend React, cổng 5175"]
        CUS["Màn khách: gọi, bản đồ, chọn xe, xác nhận"]
        OPS["Màn tổng đài viên: hàng chờ, nhận cuộc gọi, chat"]
        ADM["Màn admin"]
    end

    LK["LiveKit Cloud: Room, audio WebRTC, data topic, RPC"]

    subgraph BE["Backend FastAPI, cổng 8000"]
        API["REST /api/v1: auth, sessions, places, routes, quotes, bookings, handoffs, livekit, admin"]
        HUB["HITL hub + SSE /hitl/stream"]
        TXT["EngineTextService: chat text qua REST"]
        MAPS["Lớp maps: Goong, GoGoDuk, Nominatim, OSRM, cache"]
    end

    subgraph WK["Voice worker alosm-voice"]
        AG["AloSMAgent: VAD, STT, TTS, tool phụ trợ"]
        BC["booking_core: runtime, sink, RPC"]
        ENG["src/core/engine: ConversationMachine, policy, guardrails"]
        TL["EngineTools: địa điểm, tuyến, giá, đặt xe, handoff"]
    end

    DB[("PostgreSQL hoặc SQLite dev")]
    BLAZE["Blaze: STT + TTS realtime"]
    GROQ["Groq: LLM"]
    GEO["Goong / GoGoDuk: geocoding và tuyến"]

    CUS -->|"REST: đăng nhập, phiên, token"| API
    CUS <-->|"mic, giọng AI, snapshot v2, lệnh RPC"| LK
    OPS -->|"REST + SSE"| API
    OPS --> HUB
    OPS <-->|"operator-token, vào phòng"| LK
    ADM -->|"REST"| API

    LK <--> AG
    AG --> BC --> ENG --> TL
    AG -->|"STT, TTS"| BLAZE
    AG -->|"câu ngoài luồng đặt xe"| GROQ
    TL --> MAPS
    API --> MAPS
    MAPS --> GEO
    TXT --> ENG
    API --> TXT
    TL --> DB
    API --> DB
```

### 1.2 Một lượt thoại đặt xe

Lõi hội thoại (`ConversationMachine`) quyết định bước tiếp theo và trả lời bằng câu mẫu. LLM của agent
chỉ chạy khi lõi không nhận lượt đó (câu ngoài luồng đặt xe). Mọi lệnh bấm trên UI cũng là lệnh có kiểu
mà server kiểm tra lại; trình duyệt không tự quyết định gì về cuộc đặt xe.

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    participant W as Frontend (use-livekit-call)
    participant B as Backend
    participant L as LiveKit
    participant A as Worker: AloSMAgent
    participant E as Engine (ConversationMachine)
    participant T as EngineTools
    participant S as Blaze STT/TTS

    K->>W: Bấm gọi
    W->>B: POST /sessions, POST /livekit/token
    B-->>W: token + tên agent alosm-voice
    W->>L: Vào room, bật mic
    L->>A: Dispatch agent vào room
    A-->>W: Lời chào + snapshot v2

    K->>L: Nói "xe 4 chỗ từ VinUni tới Hồ Gươm"
    L->>A: Audio
    A->>S: Audio PCM 16 kHz
    S-->>A: Transcript final
    A->>E: Lượt thoại (đã chuẩn hóa độ tin cậy)
    E->>T: Tìm địa điểm, tính tuyến, báo giá
    T-->>E: Ứng viên có tọa độ, giá theo tuyến
    E-->>A: Câu trả lời + trạng thái mới
    A->>S: Văn bản cần đọc
    S-->>A: Audio PCM 24 kHz
    A-->>W: Giọng AI + snapshot v2 (bản đồ, giá, xe)

    K->>W: Bấm "Xác nhận"
    W->>A: RPC booking.confirm kèm fingerprint báo giá
    A->>E: Xác nhận
    E->>T: Tạo booking (idempotency key)
    T->>B: Ghi quote + booking vào database
    A-->>W: Snapshot v2 trạng thái BOOKED
```

Báo giá có `fingerprint` gắn với địa chỉ, tuyến, xe, số tiền và giờ đón. Đổi bất kỳ thứ nào thì xác nhận
cũ bị từ chối. Router lỗi thì không có báo giá, thay vì báo số không ai đo.

### 1.3 Chuyển cho tổng đài viên (HITL)

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    participant A as Worker
    participant DB as Database
    participant H as Backend (hub + SSE)
    actor O as Tổng đài viên
    participant L as LiveKit

    K->>A: "Cho tôi gặp người thật"
    A->>DB: Tạo handoff pending (kèm snapshot + transcript đã che PII)
    A-->>K: "Đã chuyển yêu cầu tới tổng đài viên"
    O->>H: Mở console, SSE /hitl/stream
    H-->>O: Snapshot hàng chờ
    O->>H: POST /handoffs/{id}/accept (giữ ghế theo luật ghế)
    O->>H: POST /livekit/operator-token
    H-->>O: Token vào đúng room của khách
    O->>L: Vào room
    Note over A,L: Agent tắt audio vào/ra, AI im lặng
    O-->>K: Nói chuyện, xem ngữ cảnh đặt xe, đặt xe thay khách
    O->>H: POST /handoffs/{id}/resolve (lý do + ghi chú)
```

Giới hạn đã biết: worker và backend là hai process, mà hub SSE nằm trong process backend, nên handoff
do worker tạo chưa được đẩy realtime tới console; console chỉ thấy mục mới khi SSE nối lại hoặc khi
polling dự phòng chạy.

### 1.4 Lõi dùng chung và các adapter

`src/core` không import LiveKit, FastAPI hay SQLAlchemy (có test chặn). Mọi thứ bên ngoài đi qua các
port; mỗi nơi chạy lõi (worker voice, chat text REST) tự cắm adapter của mình.

```mermaid
flowchart TB
    subgraph CORE["src/core (thuần Python, không phụ thuộc hạ tầng)"]
        direction TB
        ENG["engine: ConversationMachine, policy, extraction, guardrails, schedule"]
        DOM["domain: snapshot v2, trạng thái, địa chỉ, xe, giờ đón"]
        CMD["commands: 10 lệnh UI có kiểu"]
        PORTS["ports: Place, Route, Quote, Booking, Trip, HandoffQueue, ConversationSink"]
    end

    subgraph VOICE["src/voice_agent"]
        RT["booking_core: runtime + LiveKitSink + RPC"]
        BLZ["blaze: BlazeSTT, BlazeTTS"]
        MF["model_factory: STT, LLM, TTS theo cấu hình"]
    end

    subgraph BACK["src/backend"]
        GW["engine_tools + engine_gateway"]
        TXS["engine_text_service"]
        SVC["place, pricing, quote, booking, handoff services"]
    end

    ENG --> DOM
    ENG --> PORTS
    CMD --> DOM
    RT -->|"cắm sink + RPC"| ENG
    TXS -->|"cắm sink text"| ENG
    GW -->|"hiện thực port"| PORTS
    GW --> SVC
    RT --> GW
    MF --> BLZ
```

### 1.5 Vòng đời trạng thái đặt xe (snapshot v2)

Trạng thái được suy ra thuần túy từ dữ liệu cuộc gọi và là thứ duy nhất frontend dùng để vẽ giao diện
(topic `alosm.booking_state.v2`; topic v1 vẫn được phát song song cho tới khi bỏ).

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> COLLECTING: khách nêu điểm đón / điểm đến
    COLLECTING --> QUOTED: đủ địa chỉ, xe, giờ đón và có báo giá
    QUOTED --> AWAITING_CONFIRMATION: đọc lại chuyến, chờ xác nhận
    AWAITING_CONFIRMATION --> COLLECTING: khách sửa thông tin
    AWAITING_CONFIRMATION --> BOOKED: xác nhận đúng fingerprint
    COLLECTING --> HANDOFF: yêu cầu người thật / không nghe rõ nhiều lần
    QUOTED --> HANDOFF
    AWAITING_CONFIRMATION --> HANDOFF
    BOOKED --> ENDED
    HANDOFF --> ENDED
    COLLECTING --> ENDED: khách hủy
```

Sơ đồ rút gọn từ `snapshot_from_draft` / `snapshot_from_call`; mã nguồn là nơi xác nhận cuối cùng.

## 2. Khởi động ứng dụng

### 2.1 Yêu cầu

- Python 3.12 và [uv](https://docs.astral.sh/uv/)
- Node.js 22 trở lên và npm
- FFmpeg/FFprobe (chỉ cần cho các script đo ASR)
- `make` là tùy chọn. Windows không có sẵn `make`, nên mọi bước bên dưới đều có lệnh đầy đủ.

### 2.2 Cài đặt (một lần)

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

### 2.3 Chọn một profile

| Profile | Cần gì | Chạy được gì | Không chạy được |
|---|---|---|---|
| **A. Smoke, không key** | Không | Backend, đăng nhập, REST API, Swagger, frontend mở được | Cuộc gọi của khách (luôn đi qua LiveKit) |
| **B. Dev với database** | SQLite (mặc định) hoặc Postgres | Dữ liệu lưu qua restart, đăng ký tài khoản, operator | Voice |
| **C. Đầy đủ voice** | LiveKit, Blaze, Groq, (Goong), Postgres nên dùng | Toàn bộ luồng gọi, bản đồ, tổng đài | |

Ở chế độ `http` (mặc định), màn gọi của khách luôn kết nối LiveKit. Muốn xem cuộc gọi, bạn cần profile C.

### 2.4 Profile A: smoke không key

Đặt trong `.env`:

```env
APP_ENV=test
AGENT_LLM_ENABLED=false
```

`APP_ENV=test` dùng adapter in-memory (mất dữ liệu khi restart) và có sẵn tài khoản khách
`0901234567` / `Password123!`. Không cần chạy migration.

### 2.5 Profile B: dev có database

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
  Chi tiết và bảng đối chiếu: [migrations/README.md](migrations/README.md).

### 2.6 Profile C: đầy đủ voice

Điền các biến sau vào `.env` (tên đầy đủ và giá trị mặc định có trong `.env.example`):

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
LLM `livekit` / `openai`, TTS `google` / `openai` / `livekit`. Điền khối cấu hình tương ứng trong
`.env.example`.

### 2.7 Chạy ba tiến trình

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

### 2.8 Tài khoản và vai trò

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

### 2.9 Chạy thử một cuộc đặt xe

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

## 3. Biến môi trường chính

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
| `AGENT_LLM_ENABLED` | Chat text dùng LLM | Mặc định bật trong `.env.example`; đặt `false` khi smoke |
| `VITE_API_MODE` | Frontend | `http` (mặc định) hoặc `fake` (prototype offline) |
| `VITE_GOONG_MAPTILES_KEY` | Bản đồ production | Key công khai, giới hạn referrer |
| `VITE_MAP_TILE_URL` | Bản đồ | Trống = OpenStreetMap, chỉ để phát triển |

Tile công cộng của OSM và CARTO không được cấp phép cho production; dùng tile của app chủ hoặc Goong.
Hướng dẫn database: [docs/verification/database.md](docs/verification/database.md).

`APP_ENV=production` hiện cố ý **không** sẵn sàng: `production_readiness_errors()` luôn trả
`DURABLE_SERVICE_PERSISTENCE_REQUIRED` cho tới khi migration live, kiểm chứng PostgreSQL, role tối thiểu
quyền và gate nhiều instance hoàn tất. Không có biến môi trường nào bỏ qua được gate này.

## 4. Kiểm tra chất lượng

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
  [eval_cases/](eval_cases/README.md). Đo geocoder: `python scripts/eval_geocoding.py` (cần key thật).

## 5. Cấu trúc thư mục

| Thư mục | Nội dung |
|---|---|
| `src/core/` | Lõi đặt xe thuần Python: engine, snapshot v2, lệnh UI, ports, NLU |
| `src/voice_agent/` | LiveKit worker: agent, `booking_core`, `blaze`, `model_factory`, lifecycle, tools, speech settings |
| `src/backend/` | FastAPI: routes, services, repositories, `maps`, `hitl`, adapter của engine |
| `src/frontend/` | Frontend: màn khách, tổng đài viên, admin; Vite + React 19 + MapLibre |
| `migrations/` | Alembic, chuỗi tuyến tính `0001` đến `0009` |
| `contracts/` | JSON Schema sinh từ model snapshot và lệnh UI |
| `data/gazetteer/` | Địa điểm Hà Nội, alias ASR và landmark |
| `datasets/`, `benchmarks/` | Corpus địa chỉ 135 câu và bộ đo |
| `eval_cases/` | Eval hội thoại tái lập và bằng chứng JSON |
| `Docker/` | Dockerfile và các file compose |
| `docs/` | Kiến trúc, runtime contract, vận hành; tài liệu cũ ở `docs/archive/` |
