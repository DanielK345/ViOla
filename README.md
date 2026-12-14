<div align="center">

<h1>🚖 ViOla — Trợ lý đặt xe bằng giọng nói</h1>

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
  <a href="#vấn-đề">Vấn đề</a> ·
  <a href="#giải-pháp">Giải pháp</a> ·
  <a href="#kiến-trúc-hệ-thống">Kiến trúc</a> ·
  <a href="#giao-diện">Giao diện</a> ·
  <a href="#cài-đặt">Cài đặt</a> ·
  <a href="#metrics">Metrics</a> ·
  <a href="#tài-liệu">Tài liệu</a>
</p>

</div>

---

> **ViOla** là trợ lý đặt xe bằng giọng nói (hoặc text) cho tiếng Việt, thiết kế như một **tính năng bổ trợ nhúng vào app đặt xe**.
> Khách nói tự nhiên điểm đón, điểm đến, loại xe, giờ đón; ViOla hỏi lại phần còn thiếu, báo giá theo tuyến đo được và
> **chỉ đặt xe sau khi khách xác nhận**. Khi hội thoại không thể tiếp tục một cách an toàn, ViOla gợi ý và chuyển cuộc gọi, cùng ngữ cảnh,
> cho tổng đài viên.

![Màn hình cuộc gọi của khách: báo giá, bản đồ tuyến đường và nút xác nhận đặt xe](docs/screenshots/man-04c-cuoc-goi-san-sang-dat-xe.png)

---

## Vấn đề

Đặt xe bằng app vẫn là một chuỗi thao tác trên màn hình: gõ địa chỉ, chọn điểm trên bản đồ, chọn xe, xác nhận.
Với một nhóm khách, chuỗi đó là rào cản:

- **Người lớn tuổi và người không rành smartphone.** Việt Nam có 11,41 triệu người từ 60 tuổi trở lên (11,86% dân số, Tổng điều tra 2019);
  khảo sát LSAHV 2020 trên 6.050 người cao tuổi ở 10 tỉnh ghi nhận chỉ 12,7% có khả năng truy cập Internet.
- **Người đang lái xe hoặc bận tay.** Họ cần nói một câu thay vì gõ.
- **Tổng đài quá tải.** Những người không dùng app vẫn gọi điện. Tổng đài viên phải lặp đi lặp lại các cuộc gọi cơ bản
  (đặt xe, hỏi giá), trong khi ca phức tạp phải xếp chung hàng với ca dễ.

Một trợ lý giọng nói đặt xe cũng có những rủi ro riêng mà một app bấm nút không có:

- **Nghe sai địa chỉ rồi đặt luôn.** Nhận dạng tiếng nói sai một phụ âm là khách bị đón nhầm chỗ.
- **Đặt xe khi chưa ai xác nhận**, hoặc đặt trùng vì khách lặp lại câu.
- **Máy tự chuyển tổng đài** mỗi khi gặp khó, làm khách mất quyền chọn và đẩy ca dễ sang người thật.
- **Khách chen ngang, ngập ngừng, sửa lời** ("à không, đón ở…") và máy không theo kịp.

## Giải pháp

ViOla là một trợ lý hoạt động 24/7, xử lý trọn quy trình đặt xe và biết lúc nào nên nhường cho người thật:

| Vấn đề | Cách ViOla giải quyết |
|---|---|
| Nghe sai rồi đặt | **Lõi hội thoại là máy trạng thái xác định** (`src/core`), không phải LLM. Máy luôn **đọc lại địa chỉ để khách xác nhận tường minh** và không tự chọn. LLM chỉ dùng để trích xuất thông tin và trả lời câu ngoài luồng đặt xe |
| Đặt khi chưa xác nhận, đặt trùng | Chỉ tạo booking sau khi khách xác nhận **đúng báo giá đang hiển thị** (`fingerprint` gắn với địa chỉ, tuyến, xe, số tiền, giờ đón). Đổi bất kỳ thứ gì thì xác nhận cũ bị từ chối. Lệnh tạo booking có idempotency key |
| Báo giá không có căn cứ | Giá tính từ **quãng đường tuyến đo được** (Goong/GoGoDuk/OSRM). Router lỗi thì không có báo giá, thay vì báo một con số không ai đo |
| Chuyển tổng đài cưỡng chế | **Chỉ gợi ý** chuyển tổng đài khi cùng một yêu cầu lỗi quá 2 lần; khách trả lời bằng lời hoặc nút "Chuyển / Thử lại". Khách có thể **quay lại trợ lý** khi chưa có tổng đài viên nhận. Chỉ chuyển ngay khi khách yêu cầu gặp người, công cụ hỏng hoặc nghi ngờ tiêm lệnh |
| Tổng đài viên phải hỏi lại từ đầu | Handoff mang theo **snapshot đặt xe và transcript đã che thông tin cá nhân**. Tổng đài viên thấy đúng địa chỉ, bản đồ, giá, và có thể chốt đơn thay khách |
| Khách chen ngang, sửa lời | Nghe liên tục, ngắt tiếng nói khi khách chen vào (barge-in); tách điểm đón, điểm đến, loại xe, giờ đón khỏi câu có ngập ngừng; sửa đúng ô khi khách đổi 1, 2 hoặc cả 3 thông tin |
| Micro bị chặn, nhiễu, hoặc khách không nói được | Cùng một luồng đặt xe bằng text, và cùng bộ nút trên màn hình |
| Khó nhúng vào app sẵn có | Widget nhận cấu hình qua props, không import gì từ app chủ; mọi trạng thái đi qua hai hợp đồng có kiểu (snapshot v2 và lệnh UI) có JSON Schema |

**Bất biến thiết kế:** trình duyệt chỉ là mic, loa và bàn phím. Client không bao giờ gửi lên một địa chỉ "đã chọn", một cờ "đã xác nhận"
hay một lệnh đặt xe tự chế. Server kiểm tra lại tất cả.

## Target User

- **Primary:** hành khách gọi xe, ưu tiên người lớn tuổi, người không rành smartphone, người đang di chuyển hoặc bận rộn.
- **Secondary:**
  - **Tổng đài viên**: nhận các ca phức tạp do ViOla chuyển tới, kèm toàn bộ ngữ cảnh.
  - **Quản trị / vận hành**: giảm tải đường dây, theo dõi chất lượng, và cấu hình nhà cung cấp giọng nói.
- **Đối tác tích hợp:** các app đặt xe muốn thêm một nút gọi trợ lý giọng nói (widget nhúng) mà không phải xây lại luồng đặt xe.

---

## Kiến trúc hệ thống

![Kiến trúc hệ thống ViOla](docs/ViOla_architecture.png)

Chi tiết từng thành phần và luồng xử lý: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Giao diện

### Khách hàng

| | |
|:---:|:---:|
| ![Màn hình chính](docs/screenshots/man-01-landing.png) | ![Trang chủ khách hàng](docs/screenshots/man-03-trang-chu-khach-hang.png) |
| **Màn hình chính** | **Trang chủ khách hàng** |
| ![Cuộc gọi vừa kết nối](docs/screenshots/man-04a-cuoc-goi-vua-ket-noi.png) | ![Địa chỉ mơ hồ](docs/screenshots/man-04b-cuoc-goi-dia-chi-mo-ho.png) |
| **Cuộc gọi vừa kết nối** | **Địa chỉ mơ hồ: chọn bằng lời hoặc nút** |
| ![Báo giá và bản đồ tuyến](docs/screenshots/man-04c-cuoc-goi-san-sang-dat-xe.png) | ![Đặt xe thành công](docs/screenshots/man-05-dat-xe-thanh-cong.png) |
| **Báo giá và bản đồ tuyến đường** | **Đặt xe thành công** |

### Tổng đài viên

| | |
|:---:|:---:|
| ![Khách chờ tổng đài viên](docs/screenshots/man-04d-cuoc-goi-chuyen-tong-dai.png) | ![Hàng chờ tổng đài viên](docs/screenshots/man-06-hang-cho-tong-dai.png) |
| **Khách chờ tổng đài viên** | **Hàng chờ của tổng đài viên** |
| ![Tiếp nhận cuộc gọi](docs/screenshots/man-07a-tiep-nhan-cuoc-goi.png) | ![Lịch sử cuộc gọi](docs/screenshots/man-08-lich-su-cuoc-goi.png) |
| **Tiếp nhận: phiếu, transcript, bản đồ** | **Lịch sử cuộc gọi** |

Các ảnh khác nằm trong [`docs/screenshots/`](docs/screenshots/).

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19 · Vite 8 · TypeScript 5 (strict) · Tailwind CSS 4 · MapLibre GL 6 · `livekit-client` |
| Realtime voice | LiveKit Cloud (WebRTC, data topic, RPC) · LiveKit Agents 1.6 (Python worker) |
| Backend | FastAPI · Python 3.12 · Pydantic v2 · SQLAlchemy + Alembic · REST `/api/v1` + SSE |
| Conversation core | Máy trạng thái xác định `src/core` (engine, NLU, guardrails, snapshot v2, lệnh UI có kiểu) |
| Providers | **Blaze** STT/TTS (tiếng Việt, streaming) · **Groq** LLM (endpoint tương thích OpenAI) · **Goong** + **GoGoDuk** geocoding và tuyến, Nominatim/OSRM tự dựng làm dự phòng |
| Persistence | PostgreSQL (khuyến nghị Supabase) · SQLite cho dev · 9 migration tuyến tính |
| Quan sát | Langfuse (tùy chọn) · log sự kiện LiveKit dạng JSONL (opt-in) |
| Hạ tầng | Docker Compose · GitHub Actions CI · deploy staging qua GHCR và AWS SSM |

---

## Cấu trúc thư mục

```text
P-160/
├── src/
│   ├── core/              # Lõi đặt xe thuần Python: engine, NLU, snapshot v2, lệnh UI, ports
│   ├── voice_agent/       # LiveKit worker: agent, booking_core, blaze, model_factory, lifecycle
│   ├── backend/           # FastAPI: routes, services, repositories, maps, hitl, adapter của engine
│   └── frontend/          # React: màn khách, tổng đài viên, admin
├── migrations/            # Alembic, chuỗi tuyến tính 0001 → 0009
├── contracts/             # JSON Schema sinh từ model snapshot và lệnh UI
├── data/gazetteer/        # Địa điểm Hà Nội, alias ASR và landmark
├── benchmarks/            # Bộ đo; corpus địa chỉ Hà Nội 135 câu ở benchmarks/geocoding/
├── eval_cases/            # Eval hội thoại tái lập và bằng chứng JSON
├── tests/                 # Unit, contract, integration (backend, worker, core)
├── scripts/               # Seed, kiểm tra hợp đồng, độ dài module, đo geocoding
├── Docker/                # Dockerfile và các file compose
├── docs/                  # Kiến trúc, setup, sản phẩm, ảnh giao diện, slide
├── Makefile
├── pyproject.toml
└── .env.example
```

---

## Cài đặt

> Hướng dẫn đầy đủ (PostgreSQL, migration, tài khoản, debug cuộc gọi, kiểm tra chất lượng): **[docs/SETUP.md](docs/SETUP.md)**.

### Yêu cầu

- **Python 3.12** và [**uv**](https://docs.astral.sh/uv/)
- **Node.js 22+** và npm
- **Git**
- `make` là tùy chọn (Windows không có sẵn); mọi bước đều có lệnh đầy đủ bên dưới.
- Để chạy giọng nói thật: tài khoản **LiveKit**, **Blaze**, **Groq** và (khuyến nghị) **Goong**.

### 1. Clone và cài phụ thuộc

```bash
git clone <repository-url>
cd P-160

uv sync                          # backend + worker
cp .env.example .env             # PowerShell: Copy-Item .env.example .env

cd src/frontend
npm ci
cp .env.example .env.local       # PowerShell: Copy-Item .env.example .env.local
cd ../..
```

Không commit `.env` hay `.env.local`. Không đặt key hay secret vào biến `VITE_*` vì chúng nằm trong bundle của trình duyệt
(ngoại lệ duy nhất: `VITE_GOONG_MAPTILES_KEY`, một key bản đồ công khai, phải giới hạn theo referrer).

### 2. Chọn một profile

| Profile | Cần gì | Chạy được gì |
|---|---|---|
| **A. Smoke, không key** | Không | Backend, đăng nhập, REST API, Swagger, frontend mở được. Chưa gọi được (cuộc gọi luôn đi qua LiveKit) |
| **B. Dev có database** | SQLite (mặc định) hoặc PostgreSQL | Dữ liệu lưu qua restart, đăng ký tài khoản, tổng đài viên |
| **C. Đầy đủ voice** | LiveKit, Blaze, Groq, (Goong) | Toàn bộ luồng gọi, bản đồ, chuyển tổng đài viên |

Profile A: đặt `APP_ENV=test` và `AGENT_LLM_ENABLED=false` trong `.env`.
Profile C: điền thêm các biến ở mục [Environment Variables](#environment-variables); chi tiết từng profile nằm ở [docs/SETUP.md](docs/SETUP.md).

### 3. Chạy ba tiến trình

Mở ba terminal, đều bắt đầu từ thư mục gốc. Chỉ chạy **một** worker.

| # | Tiến trình | Lệnh | Địa chỉ |
|---|---|---|---|
| 1 | Backend | `uv run --python 3.12 uvicorn src.main:app --reload --host 0.0.0.0 --port 8000` | http://localhost:8000 (Swagger: `/docs`) |
| 2 | Voice worker | `uv run --python 3.12 python -m src.voice_agent.server dev --log-level INFO` | Kết nối ra LiveKit, không có cổng |
| 3 | Frontend | `cd src/frontend && npm run dev` | http://127.0.0.1:5175 |

Lối tắt nếu có `make`: `make livekit-backend`, `make livekit-worker`, `make livekit-frontend`. Trên Windows, `start-dev.bat` mở sẵn cửa sổ backend và frontend.

Kiểm tra nhanh:

```bash
curl http://localhost:8000/health          # {"status":"ok",...}
curl http://localhost:8000/ready           # database, cấu hình, nhà cung cấp maps
curl http://localhost:8000/api/v1/status   # engine, livekit_configured, tên agent
```

`livekit_configured` phải là `true` trước khi thử cuộc gọi.

### 4. Tài khoản và thử một cuộc đặt xe

Frontend không có màn đăng ký; tạo tài khoản khách qua `POST /api/v1/auth/register`, và tổng đài viên bằng
`uv run python -m scripts.seed_demo_operator` (xem [docs/SETUP.md](docs/SETUP.md#8-tài-khoản-và-vai-trò)).
Sau đó đăng nhập, cho phép microphone, bấm gọi và nói hoặc gõ:
*"Cho tôi xe 4 chỗ từ VinUni tới Hồ Gươm"*, chọn ứng viên khi trợ lý hỏi, rồi bấm xác nhận.
Để thử tổng đài: đăng nhập tài khoản tổng đài viên ở cửa sổ khác, rồi nói *"Cho tôi gặp người thật"*.

### Kiểm tra chất lượng

```bash
make ci-check        # cùng các gate như CI; nếu không có make, xem docs/SETUP.md mục 11
```

---

## Environment Variables

**Không commit `.env` hoặc credential thật.** Danh sách đầy đủ và giá trị mẫu nằm trong [`.env.example`](.env.example);
các biến còn lại có mặc định trong `src/backend/config.py` và `src/voice_agent/config.py`.

### Backend và worker

| Nhóm | Biến |
|---|---|
| Ứng dụng | `APP_ENV`, `CORS_ORIGINS` |
| Database | `DATABASE_URL`, `DATABASE_URL_MIGRATIONS` |
| Bảo mật | `QUOTE_SIGNING_KEY`, `FIELD_ENCRYPTION_KEY` (mỗi cái tối thiểu 32 ký tự) |
| LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` |
| Chọn provider giọng nói | `LIVEKIT_STT_PROVIDER`, `LIVEKIT_TTS_PROVIDER`, `LIVEKIT_LLM_PROVIDER` (mặc định `blaze`, `blaze`, `groq`) |
| Blaze | `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN`, `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` |
| LLM | `GROQ_API_KEY` |
| Lõi đặt xe | `BOOKING_CORE` (`core` mặc định, `shadow`, `legacy`) |
| Địa chỉ và tuyến | `GEOCODING_PROVIDER`, `ROUTING_PROVIDER`, `GOONG_API_KEY`, `GOGODUK_API_KEY` |
| Quan sát (tùy chọn) | `LANGFUSE_ENABLED`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` |

### Frontend (`src/frontend`)

| Biến | Vai trò |
|---|---|
| `VITE_API_MODE` | `http` (mặc định) hoặc `fake` (prototype offline) |
| `VITE_API_BASE_URL`, `VITE_WS_BASE_URL` | Chỉ cần khi không dùng proxy của Vite |
| `VITE_GOONG_MAPTILES_KEY` | Key bản đồ công khai, giới hạn theo referrer |
| `VITE_MAX_RECOGNITION_FAILURES`, `VITE_MAX_ADDRESS_CLARIFICATIONS` | Ngưỡng hiển thị phía giao diện |

Tile công cộng của OSM và CARTO không được cấp phép cho production; dùng tile của app chủ hoặc của nhà cung cấp có giấy phép.
`APP_ENV=production` hiện cố ý **chưa** sẵn sàng: `production_readiness_errors()` trả lỗi cho tới khi migration live, kiểm chứng PostgreSQL
và gate nhiều instance hoàn tất.

---

## Metrics

Quy ước: **một chỉ số chưa đo không phải là một chỉ số đạt.** Mỗi con số dưới đây ghi nguồn và cỡ mẫu; số đo ở các điều kiện khác nhau không được gộp lại.

### 1. Chất lượng mã nguồn (đo trên repo này, 2026-12-14)

| Chỉ số | Giá trị | Ghi chú |
|---|---:|---|
| Test backend | **1476 pass**, 3 skip | 2 test chỉ fail trên máy Windows (dấu phân cách đường dẫn, độ phân giải đồng hồ) |
| Coverage backend | **80,96%** | Ngưỡng của CI: 60% |
| Test frontend | **383 pass** | `tsc`, oxlint và build đều pass |
| Kịch bản hội thoại tái lập | **6/6 pass** | `eval_cases/engine_workflow_evals.py`: đặt xe trọn luồng, đổi điểm đón, đổi điểm đến, đổi loại xe, câu ngoài phạm vi, chuyển tổng đài viên |
| Hợp đồng snapshot/lệnh | khớp JSON Schema | `scripts/export_contract_schemas.py --check` |

### 2. Evaluation 

| Chỉ số | Giá trị | Mẫu |
|---|---:|---|
| Đặt xe thành công trọn luồng | **90,9%** (mục tiêu >80%) | 11 kịch bản đặt xe |
| Số lượt hội thoại trung bình tới khi đặt | **6,4** (trần 8) | |
| Độ trễ từ lúc khách nói xong tới byte audio đầu tiên | p50 1.328 ms · **p95 1.485 ms** | 41 lượt |
| Nhận dạng tiếng Việt (Blaze STT) | **WER 6,6%** · CER 4,3% | 120 mẫu giọng |
| Geocoder (Goong) | top-1 0,667 · recall@5 0,679 | |
| HITL | precision **1,000** · recall 0,300 · F1 0,462 | 20 |
| Đặt xe khi chưa xác nhận · đặt trùng · lộ thông tin cá nhân | **0 · 0 · 0** | |
| Barge-in | chưa đo | 0 |

---

## Tài liệu

| Tài liệu | Nội dung |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Kiến trúc hệ thống: toàn cảnh, một lượt thoại, HITL, lõi và adapter, vòng đời trạng thái |
| [`docs/SETUP.md`](docs/SETUP.md) | Cài đặt chi tiết: profile, PostgreSQL và migration, tài khoản, debug, kiểm tra chất lượng |
| [`docs/PRODUCT_BRIEF.md`](docs/PRODUCT_BRIEF.md) | Product brief / yêu cầu sản phẩm: bối cảnh, vấn đề, phạm vi |
| [`docs/ViOlaSlides.pdf`](docs/ViOlaSlides.pdf) | Slide demo |
| [`docs/video-demo.md`](docs/video-demo.md) | Kịch bản video demo |
| [`docs/FIX_Dec_14_2026.md`](docs/FIX_Dec_14_2026.md) | Nhật ký các lỗi luồng đặt xe đã sửa (12 lỗi), kèm test và phần chưa kiểm chứng |
| [`docs/evaluation.md`](docs/evaluation.md) | Báo cáo evaluation |
| [`docs/TASKS_NEED_REAL_KEYS.md`](docs/TASKS_NEED_REAL_KEYS.md) | Việc cần khóa API thật, theo thứ tự làm |
| [`docs/PROJECT_SOURCE_OF_TRUTH.md`](docs/PROJECT_SOURCE_OF_TRUTH.md) | Trạng thái runtime và các điểm chặn bên ngoài |
| [`docs/screenshots/`](docs/screenshots/) | Ảnh chụp màn hình giao diện |
| [`docs/journal.md`](docs/journal.md), [`docs/worklog.md`](docs/worklog.md) | Nhật ký phát triển và worklog |
| [`migrations/README.md`](migrations/README.md) | Chuỗi migration và bảng đối chiếu id cũ |
| [`eval_cases/README.md`](eval_cases/README.md) | Eval hội thoại tái lập |

---

## Contributions

| Thành viên | Mã số | Vai trò / Đóng góp |
|---|---|---|
| Phạm Khắc Duy | 2A202601757 | Tech lead, AI engineer (Agent + Voice) |
| Nguyễn Hồng Yến | 2A202601065 | AI engineer (Backend + Data) |
| Nguyễn Phúc Hưng | 2A202601115 | Frontend, UI/UX, BA |
| Nguyễn Đức Nam Khánh | 2A202601103 | AI engineer (Voice, Benchmarking, QA) |

---

## License

Phát hành theo giấy phép **MIT**. Xem [LICENSE](LICENSE).
