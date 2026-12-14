# Kiến trúc hệ thống ViOla

Tài liệu này mô tả kiến trúc **hiện hành** của ViOla: các tiến trình, đường đi của một lượt thoại,
luồng chuyển tổng đài viên (HITL), ranh giới giữa lõi đặt xe và hạ tầng, và vòng đời trạng thái đặt xe.
Bản tóm tắt nằm ở [README](../README.md); mã nguồn là nơi xác nhận cuối cùng.

<p align="center">
  <img src="ViOla_architecture.png" alt="Sơ đồ kiến trúc ứng dụng ViOla" width="100%" />
</p>

> **Về tên gọi.** ViOla là tên sản phẩm. Các định danh kỹ thuật trong code giữ tiền tố `alosm`
> (worker `alosm-voice`, lớp `AloSMAgent`, topic `alosm.booking_state.v2`). Các sơ đồ mermaid bên dưới dùng
> đúng các định danh đó; ảnh phía trên vẽ theo tên sản phẩm.

## 1. Toàn cảnh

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

## 2. Một lượt thoại đặt xe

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

## 3. Chuyển cho tổng đài viên (HITL)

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

## 4. Lõi dùng chung và các adapter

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

## 5. Vòng đời trạng thái đặt xe (snapshot v2)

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
