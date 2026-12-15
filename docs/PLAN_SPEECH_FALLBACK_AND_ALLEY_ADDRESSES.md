# Kế hoạch: giọng nói đa provider (cloud ↔ local) và địa chỉ hẻm có dấu "/"

> Ngày khảo sát: 2026-12-15. Trạng thái: **đề xuất, chưa sửa code**.
> Người đọc: coding agent hoặc lập trình viên sẽ thực hiện. Mỗi task ghi rõ file, hàm, hành vi mong muốn, test và điều kiện xong.

Doc gồm hai phần độc lập, làm phần nào trước cũng được:

- **Phần A.** STT và TTS chạy nhiều provider. Blaze cloud là chính. Khi Blaze hỏng hoặc chưa có key, cuộc gọi tự chuyển sang ZipFormer (STT) và VieNeu-TTS chạy local. Admin chọn chế độ trên dashboard.
- **Phần B.** Địa chỉ dài trong ngõ/hẻm có dấu "/" (khách đọc "xẹt", "xuyệt", "trên"): STT nghe ra sao, engine gửi gì cho geocoder, TTS đọc lại ra sao, và chỗ nào phải sửa.

## 0. Quy ước khi thực hiện

- Không sửa hay commit gì trong `OlaSM/`. Đó là repo tham khảo.
- Stage theo đường dẫn cụ thể, không dùng `git add -A`, `git add .` hay `git commit -a`.
- Không đưa key hay token vào code, log, doc hay biến `VITE_*`.
- Lệnh kiểm tra trước khi coi một task là xong (chạy ở thư mục gốc repo):

```bash
uv run ruff check src tests scripts eval_cases
uv run python scripts/check_module_length.py --strict
uv run pytest tests -q
cd src/frontend && npm run lint && npm run test && npm run build   # khi có sửa frontend
uv run python scripts/export_contract_schemas.py --check           # khi đổi contract snapshot/RPC
```

- File mới trong `src/` nên dưới 500 dòng. Vượt thì tách module, hoặc thêm vào `scripts/module_length_allowlist.txt` kèm lý do.

---

## Phần A. Giọng nói đa provider

### A1. Hiện trạng (đã đọc code)

| Thành phần | Hiện trạng | File |
|---|---|---|
| Chọn provider | Một provider cho mỗi thành phần, chọn bằng env `LIVEKIT_STT_PROVIDER` / `LIVEKIT_TTS_PROVIDER` (mặc định `blaze`). Không có fallback, trừ chuỗi Google TTS → Google TTS. | `src/voice_agent/model_factory.py` (`build_stt`, `build_tts`) |
| Thiếu key Blaze | `configuration_errors()` trả `BLAZE_*_REQUIRED` khi provider là `blaze`. **Worker từ chối khởi động**, không chuyển sang provider khác. | `src/voice_agent/config.py` (`configuration_errors`, `blaze_errors`) |
| Khởi tạo STT | STT được dựng một lần cho mỗi job process trong `prepare_process` (prewarm), không theo từng cuộc gọi. | `src/voice_agent/server.py` (`_PREWARMED_STT_KEY`) |
| Cấu hình admin (backend) | **Đã có:** bảng `runtime_settings` + audit, `SpeechSettings` (`stt_mode`/`tts_mode` = `cloud|auto|local`, thứ tự provider, timeout, retry, voice local, ngưỡng admission), allowlist theo env `SPEECH_*`, và các route `GET/PUT /api/v1/admin/runtime-settings/speech`, `GET .../history`, `GET /api/v1/admin/speech/health`. | `src/voice_agent/speech/settings.py`, `src/voice_agent/speech/health.py`, `src/backend/services/speech_settings_service.py`, `src/backend/api/routes/admin.py` |
| Danh mục provider trong settings | Chỉ gồm `livekit-inference`, `google-stt`, `zipformer`, `google-gemini-tts`, `google-chirp3hd`, `vieneu`. **Không có Blaze**, dù Blaze đang là mặc định của worker. Thứ tự mặc định cũng trỏ vào Deepgram và Google. | `settings.py` (`PROVIDERS`, `SpeechSettings`) |
| Worker đọc cấu hình admin | **Chưa.** Không file nào trong `src/voice_agent` gọi `resolve_chain` hay `SpeechSettingsService`. Đổi cấu hình trên dashboard hiện không có tác dụng. | (grep `resolve_chain`) |
| Plugin local | **Chưa có.** Không có client ZipFormer hay VieNeu trong `src/voice_agent`. ZipFormer từng chạy dạng service FastAPI trong commit `a5f473d` (`src/voice/asr/zipformer/*`, `scripts/prepare_zipformer_model.py`, `scripts/benchmark_zipformer.py`), sau đó bị gỡ. | `git show a5f473d:<path>` |
| Giao diện admin | **Trang admin đã có** (`AdminConsole` → `AdminLayout`, 8 tab), kể cả tab "Nhà cung cấp" (`tech_providers`, component `TechProviders` trong `AdminTechViews.tsx`). Nhưng tab này **chỉ đọc và là dữ liệu viết cứng**: hằng `PROVIDER_SLOTS` trong `src/frontend/src/techFacts.ts` liệt kê `STT_PROVIDER` / `TTS_PROVIDER` / `GEOCODER_PROVIDER` (các biến **không tồn tại** ở repo này; biến thật là `LIVEKIT_STT_PROVIDER`…), luôn ghi `configured: false` ("Chưa bật") và trỏ tới file `registry.py` không có ở đây. Không có form sửa, và `http-client.ts` không có hàm nào gọi `/admin/runtime-settings/speech` hay `/admin/speech/health`. Vậy: **có trang, nhưng chưa có cấu hình thật và nội dung hiện tại sai với repo này.** | `src/frontend/src/components/AdminLayout.tsx`, `src/frontend/src/components/AdminTechViews.tsx`, `src/frontend/src/techFacts.ts`, `src/frontend/src/api/http-client.ts` |
| Bậc cuối khi mất giọng nói | Widget đã có ô nhập text (`text.input`) khi mic bị chặn. Lõi `src/core` chỉ nhận và trả text, nên không phụ thuộc provider giọng nói. | `src/frontend/src/voice/*`, `src/voice_agent/booking_core/rpc.py` |

**LiveKit Agents đang cài là 1.6.8.** Mình đã đọc mã nguồn của bản này:

- `stt.FallbackAdapter(stt, *, vad=None, attempt_timeout=10.0, max_retry_per_stt=1, retry_interval=5)`: nếu một STT trong danh sách không streaming, **bắt buộc truyền `vad`**, và adapter tự bọc STT đó bằng `stt.StreamAdapter`. Khi có thay đổi, adapter phát sự kiện `stt_availability_changed`. Adapter tự thử lại provider đã hỏng ở nền (`_try_recovery`) và quay lại provider đó khi nó hồi phục.
- `tts.FallbackAdapter(tts, *, max_retry_per_tts=2, sample_rate=None)`: mọi TTS phải có cùng số kênh. Nếu không truyền `sample_rate`, adapter lấy sample rate lớn nhất trong danh sách và tự resample các TTS còn lại. Khi có thay đổi, adapter phát `tts_availability_changed`.
- Blaze STT: streaming, có interim, 16 kHz (`src/voice_agent/blaze/stt.py`). Blaze TTS: không streaming, 24 kHz, `normalization="basic"` (`src/voice_agent/blaze/tts.py`).

### A2. Hai model local: thông tin đã kiểm chứng

#### ZipFormer STT

- **Model:** `hynt/Zipformer-30M-RNNT-6000h`. Bản đóng gói sherpa-onnx là `csukuangfj2/sherpa-onnx-zipformer-vi-30M-int8-2026-02-09`, gồm `encoder.int8.onnx` 27,7 MB, `decoder.onnx` 5,17 MB, `joiner.int8.onnx` 1,03 MB, `tokens.txt` và `bpe.model`. Tổng khoảng 34 MB.
- **Giấy phép: `cc-by-nc-nd-4.0`** (theo model card). Không được dùng thương mại, không được tạo tác phẩm phái sinh. **Đây là điều kiện chặn** để dùng ngoài demo hoặc nghiên cứu (xem A7).
- **WER do tác giả công bố:** VLSP2020-T1 12,29%; VLSP2023 public/private 10,40% / 11,10%; VLSP2025 public/private 7,97% / 8,10%; GigaSpeech2 7,56%.
- **Kiểu chạy: offline transducer.** Không có partial transcript. Một dự án bên thứ ba (phostt) cũng mô tả model này là offline và phải tự bọc thêm để giả lập streaming.

Mình đã chạy thật trên máy dev ngày 2026-12-15 (sherpa-onnx 2.0.4, `OfflineRecognizer.from_transducer`, `num_threads=2`, `sample_rate=16000`, `feature_dim=80`, `greedy_search`):

- 3 file mẫu 16 kHz mono (dài 1,6 / 2,4 / 3,7 s) giải mã mất 48 / 48 / 116 ms.
- **Văn bản xuất ra viết HOA toàn bộ, không có dấu câu, số được đọc thành chữ.** Ví dụ: `TÁM MƯƠI LĂM NGHÌN ĐỒNG`, không phải `85.000 đồng`. Vocab (`tokens.txt`) có token `0`–`9` và `/`, nhưng các token số dạng chữ (`▁HAI`, `▁TRĂM`, `▁MỘT`, `▁MƯƠI`) nằm ở hạng đầu. Hệ quả: **cần lớp chuyển số chữ thành số (ITN)** trước khi gửi geocoder (Phần B).
- `from_transducer` của bản này có các tham số `hotwords_file`, `hotwords_score`, `modeling_unit`, `bpe_vocab`, `rule_fsts`, `rule_fars`.
- **Hotwords** (theo tài liệu sherpa-onnx) chỉ chạy với `decoding_method="modified_beam_search"`. Cần `bpe.vocab` (export từ `bpe.model` bằng `script/export_bpe_vocab.py` của sherpa-onnx), mỗi dòng một cụm, điểm riêng ghi cuối dòng dạng ` :3.5`. Dùng được cho cả model offline.
- **Benchmark cũ của repo** (2026-08-16, `docs/voice-ai/zipformer-benchmark.json`): audio 10 s cho p95 188 / 278 / 518 / 1.071 ms ở 1 / 2 / 4 / 8 luồng. RSS khoảng 150–160 MB khi khởi động, khoảng 2,47 GiB sau batch 8 × 60 s.

#### VieNeu-TTS v3 Turbo

- **Model:** `pnnbao-ump/VieNeu-TTS-v3-Turbo`, code ở `pnnbao97/VieNeu-TTS`. **Apache-2.0.**
- **Output:** 48 kHz mono. Khi stream, mỗi chunk là PCM `s16le` 48 kHz.
- **Runtime:** máy không có GPU dùng ONNX Runtime và không import PyTorch. Máy có CUDA thì tự chuyển sang PyTorch. Bản int8 trên CPU (`Vieneu(precision="int8")`) cần CPU hỗ trợ VNNI.
- **Số liệu do tác giả công bố** (RTX 3060 / Core i5 thế hệ 12, 6 luồng ONNX):
  - GPU: 1 luồng ra audio đầu tiên sau khoảng 115 ms, RTF 0,49; 16 luồng khoảng 185 ms; 32 luồng khoảng 450 ms.
  - CPU fp32: 260–400 ms, RTF khoảng 0,6, chạy được 1 luồng.
  - CPU int8: 140–195 ms, RTF 0,35, chạy được 2 luồng.
- **Server chính thức:**
  - Lệnh chạy: `uv run python -m apps.openai_speech`, hoặc `docker compose -f docker/docker-compose.yml --profile api-cpu|api-gpu up`.
  - Cổng 8000.
  - Endpoint: `POST /v1/audio/speech`, `GET /v1/models`, `GET /v1/voices`, `POST /v1/voices` (clone giọng), `GET /health`.
  - Request: `model="vieneu-v3-turbo"`, `voice`, `input`, `response_format` là `pcm` hoặc `wav`. Body trả về dạng chunked hoặc SSE.
  - Giới hạn luồng bằng `VIENEU_MAX_STREAMS` (mặc định 16 trên GPU, 1 trên CPU). Vượt quá thì trả `429`.
- **SDK Python:** gói `vieneu` (`from vieneu import Vieneu; Vieneu().infer(text, voice=...)`). Mình đã resolve dependency: 81 gói, **không có torch**.
- **Giọng preset:** HF card và README liệt kê khác nhau (23 và 25 giọng, mặc định cũng khác). SDK chạy thật trả về các giọng như `Adam bựa`, `Trúc Ly`, `Thiện Minh`, `Mai Anh`, `Hải Đăng`, `Thùy Dung`, `Ngọc Huyền`, `Quang Sơn`, `Ngọc Trân`… kèm vùng miền (Bắc / Trung / Nam). **Lấy danh sách lúc chạy** (`GET /v1/voices` hoặc `list_preset_voices()`), không hardcode.

Mình cũng đã chạy thật trên máy dev ngày 2026-12-15 (CPU AMD 8 nhân, SDK `vieneu`, cấu hình mặc định, không stream):

- Lần đầu nạp mất 200,6 s, chủ yếu do tải model từ HF. **Phải đóng model sẵn vào image hoặc volume.**
- Câu dài 1,9–3,6 s tổng hợp mất 1,19–2,24 s (RTF 0,57–0,81). Con số này là thời gian sinh toàn câu, không phải thời gian ra audio đầu tiên.
- Câu `Điểm đón là 12/3 ngõ 45 Nguyễn Trãi.` được đọc thành "mười hai **trên** ba … bốn mươi lăm" (dùng ZipFormer nghe lại để xác định). `85.000 đồng` được đọc thành "tám mươi lăm nghìn đồng".

### A3. Kiến trúc đích

```mermaid
flowchart LR
  subgraph WK["voice-worker (mỗi cuộc gọi)"]
    RS["SpeechSettingsService.get(use_cache)"] --> CH["build_stt_chain / build_tts_chain"]
    CH --> SA["stt.FallbackAdapter<br/>blaze-stt → zipformer"]
    CH --> TA["tts.FallbackAdapter<br/>blaze-tts → vieneu"]
  end
  SA -->|"WS (cloud)"| BZ["Blaze"]
  TA -->|"WS (cloud)"| BZ
  SA -->|"HTTP nội bộ"| ASR["asr-local<br/>(sherpa-onnx ZipFormer)"]
  TA -->|"HTTP nội bộ, chunked PCM 48 kHz"| VN["vieneu<br/>(server chính thức)"]
  ADM["Admin dashboard"] -->|"PUT /admin/runtime-settings/speech"| API["backend"] --> DB[("runtime_settings")]
  RS --> DB
```

Năm quyết định chính:

1. **Model local chạy thành service riêng, không nạp vào job process của worker.** LiveKit tạo một process cho mỗi cuộc gọi và giữ sẵn process rảnh (`LIVEKIT_NUM_IDLE_PROCESSES`). Nạp ZipFormer (khoảng 150 MB RSS) hay VieNeu vào từng process sẽ nhân bộ nhớ lên theo số process. Service riêng thì có hàng đợi hữu hạn, có health/metrics, và đặt được lên máy có GPU.
2. **Mỗi cuộc gọi dựng chuỗi provider từ cấu hình hiệu lực**, gồm env allowlist và giá trị trong DB. Bỏ prewarm STT theo process; vẫn giữ prewarm VAD. Client Blaze và client HTTP dựng rất nhanh. Cuộc gọi đang chạy không đổi provider khi admin sửa cấu hình.
3. **Provider chưa cấu hình được** (thiếu key, thiếu URL, local đang tắt) **bị bỏ khỏi chuỗi, kèm log cảnh báo**. Worker không từ chối khởi động. Nhờ vậy "chưa có key Blaze" tự rơi xuống local. Worker chỉ báo lỗi khởi động khi **không còn provider nào** cho cả STT lẫn TTS, đồng thời chế độ text cũng không dùng được.
4. **Dùng `FallbackAdapter` có sẵn của LiveKit, không tự viết vòng thử lại.** Adapter đã có timeout cho từng lần thử, retry, và tự quay về provider chính khi nó hồi phục.
5. **Bậc cuối là text.** Không còn STT nào dùng được thì widget dùng ô nhập chữ. Không còn TTS nào thì câu trả lời chỉ hiện dạng chữ. Lõi không cần sửa.

### A4. Danh sách task (theo thứ tự)

#### S1. Danh mục provider và giá trị mặc định

**File:** `src/voice_agent/speech/settings.py`

- Thêm vào `PROVIDERS`:
  - `ProviderInfo(id="blaze-stt", component="stt", kind="cloud", label="Blaze STT")`
  - `ProviderInfo(id="blaze-tts", component="tts", kind="cloud", label="Blaze TTS")`
  - Có thể thêm `elevenlabs-stt` cho đủ với `config.py`.
- Đổi mặc định của `SpeechSettings`: `stt_order = ["blaze-stt", "zipformer"]`, `tts_order = ["blaze-tts", "vieneu"]`. Giữ `stt_mode = tts_mode = "auto"`.
- Đổi `local_tts_voices` mặc định thành một giọng có thật trong danh sách VieNeu, ví dụ `("Mai Anh",)`. Hiện giá trị này đã là `Mai Anh`; giữ nguyên nhưng ghi chú rằng phải khớp với `GET /v1/voices` của server.
- Thêm vào `SpeechAllowlist`: `local_tts_model: str = "vieneu-v3-turbo"`, `local_stt_health_path: str = "/health/ready"`, `local_tts_health_path: str = "/health"`. Sửa `admin.py::speech_health` để dùng hai path này, thay cho hằng số đang viết cứng.
- **Tương thích ngược:** cấu hình đã lưu trong DB mà không có `blaze-*` vẫn hợp lệ (`_decode` không đổi). Viết test cho trường hợp này.

**Test:** `tests/test_voice_agent/speech/test_settings.py` (thêm mới hoặc mở rộng)

- `resolve_chain(["blaze-stt","zipformer"], "auto")` giữ đúng thứ tự.
- Chế độ `"local"` chỉ giữ `zipformer`; chế độ `"cloud"` chỉ giữ `blaze-stt`.
- `local_enabled=False` thì `zipformer` không có trong `providers_for("stt")`, và `validate_speech_settings` từ chối thứ tự có `zipformer`.

#### S2. Builder theo từng provider

**File mới:** `src/voice_agent/speech/providers.py` (dưới 300 dòng)

```python
class ProviderNotConfigured(Exception):
    """Provider bị bỏ khỏi chuỗi. ``reason`` là mã ngắn, không chứa secret (vd. "BLAZE_API_TOKEN_MISSING")."""
    def __init__(self, provider_id: str, reason: str) -> None: ...

def build_stt_provider(provider_id: str, settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings) -> stt.STT: ...
def build_tts_provider(provider_id: str, settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings) -> tts.TTS: ...
```

- `blaze-stt` / `blaze-tts`: dùng lại phần khởi tạo trong `model_factory.build_stt/build_tts`. Nếu `settings.blaze_errors(...)` không rỗng thì raise `ProviderNotConfigured(id, mã lỗi đầu tiên)`.
- `zipformer`: `allow.local_enabled and allow.local_stt_url` phải đúng, nếu không thì raise. Trả về `ZipformerSTT(base_url=allow.local_stt_url, ...)` (S5).
- `vieneu`: tương tự với `local_tts_url`. Trả về `VieNeuTTS(base_url=..., model=allow.local_tts_model, voice=speech.local_tts_voice)` (S6).
- Các id cloud cũ (`livekit-inference`, `google-*`) gọi lại các nhánh tương ứng trong `model_factory.py`.

#### S3. Dựng chuỗi provider

**File:** `src/voice_agent/model_factory.py`. Thêm hai hàm, giữ nguyên `build_stt`/`build_tts` cho eval.

```python
def build_stt_chain(settings, allow, speech, *, vad) -> tuple[stt.STT | None, list[str]]:
    """Trả về (stt hoặc None, danh sách id thực sự dùng). Không raise khi một provider thiếu cấu hình."""
def build_tts_chain(settings, allow, speech) -> tuple[tts.TTS | None, list[str]]:
```

Hành vi:

1. `chain = resolve_chain(speech.stt_order, speech.stt_mode)` (tương tự cho TTS).
2. Thử build từng id. Gặp `ProviderNotConfigured` thì ghi log `speech.provider_skipped component=stt id=<id> reason=<reason>`, không in giá trị key.
3. Không còn provider nào thì trả `(None, [])`. Còn 1 thì trả chính nó. Còn từ 2 trở lên thì:
   - `stt.FallbackAdapter(list, vad=vad, attempt_timeout=speech.attempt_timeout_seconds, max_retry_per_stt=speech.max_retries, retry_interval=5)`. Bắt buộc truyền `vad` vì ZipFormer không streaming.
   - `tts.FallbackAdapter(list, max_retry_per_tts=speech.max_retries)`. Để `sample_rate=None`, tức 48 kHz theo VieNeu; Blaze 24 kHz sẽ được resample lên. Nếu đo thấy CPU tăng đáng kể thì đặt `sample_rate=24000`.
4. **Admission cho local:** trước khi đưa `zipformer` hoặc `vieneu` vào chuỗi, gọi `probe_local_service(url, path=..., timeout=0.5)`. Nếu `ready=False`, hoặc `free_slots` không phải `None` và nhỏ hơn `speech.admission_min_free_slots`, thì bỏ provider đó với reason `LOCAL_NOT_READY` / `LOCAL_FULL`. Vì có bước gọi mạng này, hàm phải là `async`. Đổi chữ ký thành `async def`.

**Test:** `tests/test_voice_agent/test_model_factory_chain.py`

- Thiếu `BLAZE_API_TOKEN` và local bật thì chỉ còn `zipformer` / `vieneu`. Không có `FallbackAdapter`, và log có `provider_skipped`.
- Đủ key và local bật thì trả `FallbackAdapter`, đúng thứ tự.
- Cả hai đều không dùng được thì trả `(None, [])`.
- Local báo `free_slots=0` thì bị bỏ. Dùng fake `probe_local_service`.

#### S4. Worker đọc cấu hình cho từng cuộc gọi và không chết khi thiếu key

**File:** `src/voice_agent/config.py`

- Trong `configuration_errors()`, bỏ `blaze_errors(...)` và các lỗi `*_REQUIRED_FOR_*` của STT/TTS. Chuyển chúng sang hàm mới `speech_configuration_report() -> dict[str, list[str]]`, chỉ dùng để log và hiển thị trên health. **Giữ nguyên** các lỗi của LiveKit và LLM (`GROQ_API_KEY_REQUIRED_FOR_GROQ_LLM`).
- Sửa các test trong `tests/test_voice_agent/test_config.py` đang mong đợi `BLAZE_*_REQUIRED` từ `configuration_errors()`.

**File:** `src/voice_agent/server.py` và `src/voice_agent/session_factory.py`

- Bỏ `proc.userdata[_PREWARMED_STT_KEY] = build_stt(...)` trong `prepare_process`. Giữ VAD prewarm.
- Ở entrypoint, trước khi dựng session, đọc cấu hình:
  1. `effective = await SpeechSettingsService(allowlist=SpeechAllowlist()).get(use_cache=True)`. Hàm này không bao giờ raise; nếu DB lỗi thì dùng mặc định.
  2. `stt_model, stt_ids = await build_stt_chain(...)` và `tts_model, tts_ids = await build_tts_chain(...)`.
  3. Truyền vào `session_factory.build_session(..., stt_model=..., tts_model=...)`. Thêm tham số `tts_model` (hiện chỉ có `stt_model`).
  4. Ghi log `speech.chain_selected stt=<ids> tts=<ids> version=<effective.version> source=<effective.source>`.
- **Cần kiểm chứng:** `AgentSession` của LiveKit 1.6.8 có chạy được với `stt=None` hoặc `tts=None` hay không. Nếu được thì đó là chế độ chỉ có text. Nếu không thì bỏ audio input/output qua `RoomInputOptions` / `RoomOutputOptions` (đọc mã nguồn của bản đang pin để xác định). Dù theo cách nào, snapshot phải báo cho widget biết (S8).
- `SessionConnectOptions(tts_conn_options=...)` hiện lấy `livekit_tts_timeout_seconds` / `max_retries` từ env. Khi đã có `FallbackAdapter`, đặt `max_retry=0` ở cấp session để không retry hai tầng. Thời gian chờ mỗi lần thử do adapter quyết định.

#### S5. Service `asr-local` và plugin `ZipformerSTT`

**Service:** dựng lại từ commit `a5f473d`.

- `git show a5f473d:src/voice/asr/zipformer/runtime.py` (và `audio.py`, `config.py`, `errors.py`, `metrics.py`, `provider.py`), `src/backend/api/routes/asr.py`, `scripts/prepare_zipformer_model.py` (tải artifact sherpa-onnx đã ghim kèm SHA-256 `da8b6379…`), `scripts/benchmark_zipformer.py`.
- Đặt thành app riêng ở `services/asr_local/` (FastAPI). Không gộp vào backend chính, để backend không phải cài sherpa-onnx.
- **API phải khớp với `probe_local_service`:**
  - `POST /v1/audio/transcriptions` (multipart `file`, WAV 16 kHz mono) → `{"text": str, "duration_s": float, "rtf": float, "request_id": str}`.
  - `GET /health/live` → 200.
  - `GET /health/ready` → `{"ready": bool, "free_slots": int, "queue_depth": int}`. Trả 503 khi chưa warmup xong.
  - `GET /metrics` (Prometheus).
- **Cấu hình khuyến nghị cho máy CPU:** `ASR_NUM_THREADS=2`, `ASR_MAX_CONCURRENCY=2`, `ASR_QUEUE_SIZE=8`, `decoding_method=greedy_search`. Hàng đợi đầy thì trả `429`. Chạy decode trong thread pool, không chạy trên event loop.
- Hotwords: xem B5. Để sau cờ `ASR_HOTWORDS_FILE`; khi có file thì đổi sang `modified_beam_search`.
- **Docker:** `Docker/asr-local.Dockerfile`. Tải và kiểm checksum artifact ngay lúc build, đặt model ở `/opt/models`. Healthcheck dùng `/health/ready`.
- Không mở cổng ra ngoài. Trong `Docker/docker-compose.staging.yml`, thêm service `asr-local` vào mạng nội bộ và đặt `SPEECH_LOCAL_STT_URL=http://asr-local:8000`.

**Plugin:** `src/voice_agent/speech/zipformer_stt.py`

```python
class ZipformerSTT(stt.STT):
    capabilities = STTCapabilities(streaming=False, interim_results=False, offline_recognize=True)
    async def _recognize_impl(self, buffer, *, language, conn_options) -> stt.SpeechEvent: ...
```

- Gộp các frame (`rtc.combine_audio_frames`), resample về 16 kHz mono int16, đóng thành WAV trong bộ nhớ, rồi POST với `timeout=conn_options.timeout`.
- Map lỗi: `429` / `503` / timeout / lỗi kết nối → `APIStatusError` / `APIConnectionError`, có `retryable=True`. `400` → `retryable=False`.
- Kết quả trả về là `SpeechEvent(type=FINAL_TRANSCRIPT, alternatives=[SpeechData(language="vi", text=<text>, confidence=0.0)])`.
  - `text` lấy từ service, **đổi sang chữ thường rồi viết hoa chữ cái đầu**, vì transcript hiện trên widget và console tổng đài.
  - `confidence=0.0` nghĩa là "không biết". Agent đã coi 0,0 là không biết (cùng cách xử lý Blaze), nên không kích hoạt luật độ tin cậy thấp. Chỉ trả confidence thật khi đã hiệu chỉnh trên corpus (A6).
- Không có partial nên ngắt lời chỉ dựa vào VAD. Mặc định hiện tại đã đúng như vậy (`livekit_interruption_mode="vad"`, `livekit_turn_detection="vad"`). Không cần đổi.

**Test:** server giả `aiohttp` (giống `tests/test_voice_agent/test_blaze.py`).

- 200 → transcript đúng, chữ thường.
- 429 → lỗi có `retryable=True`.
- Timeout → `APIConnectionError`.
- Dùng trong `stt.FallbackAdapter([fake_failing_stt, ZipformerSTT], vad=fake_vad)`: provider đầu lỗi thì transcript đến từ ZipFormer.

#### S6. Service `vieneu` và plugin `VieNeuTTS`

**Service:** dùng server chính thức của VieNeu, không tự viết lại.

- Thêm `Docker/docker-compose.speech-local.yml` với service `vieneu`. Build từ repo `pnnbao97/VieNeu-TTS`, **ghim theo commit hoặc tag**, profile `api-cpu` hoặc `api-gpu`. Đặt `VIENEU_MAX_STREAMS` khớp phần cứng (CPU fp32: 1; CPU int8 có VNNI: 2; GPU: đo rồi mới đặt). **Kiểm tra tên image hoặc tag thật** trước khi dùng, vì các nguồn ghi khác nhau (`pnnbao97/vieneu-tts:serve` và `pnnbao/vieneu-tts:latest`).
- Mount volume chứa model đã tải sẵn, hoặc tải ngay lúc build. Không được tải lúc nhận cuộc gọi: lần đầu mất khoảng 200 s.
- Tắt clone giọng ở production: không định tuyến tới `POST /v1/voices`, và chỉ cho phép giọng nằm trong `SPEECH_LOCAL_TTS_VOICES`.

**Plugin:** `src/voice_agent/speech/vieneu_tts.py`. Viết theo khung của `src/voice_agent/blaze/tts.py`.

- **Không dùng `openai.TTS` của plugin LiveKit.** Plugin đó coi PCM là 24 kHz như OpenAI, trong khi VieNeu trả 48 kHz, nên âm thanh sẽ sai tốc độ và cao độ. Nếu muốn thử thì phải đọc mã plugin 1.5.0 đang pin để kiểm chứng trước.
- `capabilities=TTSCapabilities(streaming=False)`, `sample_rate=48000`, `num_channels=1`.
- `ChunkedStream._run`: gọi `POST {base_url}/v1/audio/speech` với JSON `{"model", "voice", "input", "response_format": "pcm"}`. Đọc body theo từng chunk (`resp.content.iter_chunked`) rồi đẩy thẳng vào `output_emitter`, khai báo `mime_type="audio/pcm"` và `sample_rate=48000`. Như vậy audio bắt đầu phát trước khi câu tổng hợp xong.
- Map `429` / `503` / timeout thành lỗi retryable để `FallbackAdapter` chuyển provider.
- **Bắt buộc kiểm tra:** có giữ được thứ tự khi đọc chunk lẻ byte hay không. Một mẫu `s16le` dài 2 byte, chunk có thể bị cắt giữa mẫu; phải giữ byte dư lại cho chunk sau.

**Test:** server giả trả PCM 48 kHz chunked, trong đó có chunk độ dài lẻ.

- Tổng số mẫu đúng.
- 429 → retryable.
- Trong `tts.FallbackAdapter([failing, VieNeuTTS])` thì audio đến từ VieNeu.

#### S7. Trang cấu hình trên admin dashboard

**File frontend:**

- `src/frontend/src/lib/types.ts`: thêm type `SpeechSettings`, `SpeechCatalog`, `SpeechHealth`, khớp với response của `admin.py`.
- `src/frontend/src/api/http-client.ts` (và `api/fake/fake-client.ts`): `getSpeechSettings()`, `updateSpeechSettings(settings, expectedVersion)`, `getSpeechSettingsHistory()`, `getSpeechHealth()`.
- **Dùng lại tab "Nhà cung cấp" đang có, không thêm tab mới.** Trong `src/frontend/src/components/AdminLayout.tsx`, dòng `{activeTab === 'tech_providers' && <TechProviders />}` (khoảng dòng 780) đổi thành component mới `src/frontend/src/components/AdminSpeechSettings.tsx`. Không viết thêm vào `AdminLayout.tsx` vì file này đã 786 dòng.
- `TechProviders` và `PROVIDER_SLOTS` / `PROVIDER_INVARIANT` trong `techFacts.ts` đang hiển thị biến môi trường và đường dẫn nguồn không có ở repo này (xem bảng A1). Khi thay tab, **xóa hoặc viết lại** các hằng đó cho khớp: biến thật là `LIVEKIT_STT_PROVIDER`, `LIVEKIT_TTS_PROVIDER`, `LIVEKIT_LLM_PROVIDER`; geocoder là `GEOCODING_PROVIDER`; trạng thái "đã cấu hình" phải lấy từ `GET /admin/speech/health` chứ không viết cứng `false`. Giữ các hàng LLM, geocoder và cước phí dạng chỉ đọc nếu muốn, nhưng số liệu phải đúng. Nếu có test cho `techFacts` thì sửa theo.

**Nội dung trang:**

- Với từng thành phần STT và TTS:
  - nút chọn chế độ `cloud` / `auto` / `local`;
  - danh sách thứ tự provider có nút lên/xuống, chỉ gồm provider có trong `catalog.providers`;
  - ô chọn giọng local, lấy từ `catalog.local_tts_voices`.
- Ô số: `attempt_timeout_seconds` (tối đa `catalog.max_attempt_timeout_seconds`), `max_retries`, `admission_min_free_slots`.
- Nút Lưu gửi `PUT` với `expected_version`.
  - `409`: báo "Cấu hình đã bị người khác sửa" và nạp lại.
  - `422`: hiện `detail`.
- Khung sức khỏe: `local_enabled`, trạng thái `stt_local` / `tts_local` (`ready`, `free_slots`, `queue_depth`, `detail`). Tự làm mới mỗi 10 s khi tab đang mở.
- Bảng lịch sử: thời điểm, người sửa, giá trị cũ và mới.
- **Không có** ô nhập URL, key hay đường dẫn model. Allowlist đã chặn ở backend; frontend cũng không hiển thị các ô này.

**Test (vitest):**

- Render với dữ liệu giả.
- Lưu thành công thì version tăng.
- 409 hiện thông báo và gọi lại `getSpeechSettings`.
- Không render provider nằm ngoài catalog.

#### S8. Ghi nhận chuyển provider

**File:** `src/voice_agent/server.py` (hoặc module lifecycle tương ứng)

- Nếu STT hoặc TTS là `FallbackAdapter`, đăng ký `.on("stt_availability_changed", ...)` / `.on("tts_availability_changed", ...)`. Trong handler:
  - ghi log `speech.provider_availability component=… provider=<label> available=<bool>`;
  - ghi event log qua `src/voice_agent/lifecycle/provider_failure.py::register_provider_failure_sync` khi provider mất khả dụng.
- **Tùy chọn** (đổi contract nên làm sau): thêm `speech: {stt_active: str | None, tts_active: str | None}` vào snapshot v2 (`src/core/...` và schema; chạy `export_contract_schemas.py`). Mục đích là để widget biết khi nào chuyển sang ô nhập chữ và console tổng đài biết cuộc gọi nào đang chạy local. Nếu làm, cập nhật type ở frontend và test contract.

### A5. Thiết lập để hai model chạy hiệu quả trên ViOla

| Hạng mục | ZipFormer (`asr-local`) | VieNeu (`vieneu`) |
|---|---|---|
| Phần cứng tối thiểu | 2 vCPU, 1 GiB RAM cho 2 luồng (RSS khoảng 150–200 MB lúc nghỉ, tăng khi audio dài) | CPU: 4–6 vCPU, chỉ 1 luồng real-time (fp32) hoặc 2 luồng (int8, cần VNNI). Muốn local gánh tải thật khi cloud sập: **GPU** (RTX 3060 chạy được khoảng 16 luồng theo tác giả). |
| Giữ model nóng | Warmup một lần khi khởi động; `/health/ready` chỉ trả 200 sau đó | Nạp model khi container khởi động; model nằm sẵn trong image hoặc volume |
| Đồng thời | `ASR_MAX_CONCURRENCY=2`, hàng đợi 8, đầy trả 429 | `VIENEU_MAX_STREAMS` theo phần cứng, vượt trả 429 |
| Độ trễ cần đo | p95 thời gian giải mã một câu 2–6 s ở 1/2/4 luồng trên máy production | Thời gian ra audio đầu tiên và RTF ở 1/2 luồng; đo qua HTTP, không chỉ qua SDK |
| Chất lượng | Bật hotwords cho tên đường, tên tòa nhà khi có corpus (B5). Không dùng confidence cho tới khi hiệu chỉnh | Chọn một giọng Bắc và một giọng Nam theo vùng phục vụ; nghe thử bộ câu mẫu (giá, giờ, địa chỉ có "/", biển số) trước khi bật |
| Đặt chỗ | Cùng máy với worker (mạng nội bộ) hoặc máy riêng; không mở cổng ra Internet | Như bên trái; nếu dùng GPU thì nên tách máy |

**Gợi ý vận hành cho bản demo một máy EC2** (theo `docs/DEPLOY_AWS.md`):

- `t3.small` không đủ cho VieNeu. Cần ít nhất `c6i.xlarge` (4 vCPU) cho 1 luồng VieNeu cộng `asr-local`, hoặc một máy GPU `g4dn.xlarge` riêng cho VieNeu. **Chưa đo, phải benchmark trước khi chốt.**
- Nếu chỉ cần chứng minh fallback hoạt động, chạy `auto` với `VIENEU_MAX_STREAMS=1`, `admission_min_free_slots=1`. Cuộc gọi thứ hai khi cloud sập sẽ được mời chuyển sang text.

### A6. Gate chấp nhận Phần A

- **Chaos test (staging):** đặt sai `BLAZE_API_TOKEN` rồi gọi thử.
  - Cuộc gọi không rớt.
  - Log có `provider_skipped` hoặc `provider_availability available=false`.
  - Khách nghe giọng VieNeu và được ZipFormer nghe.
  - Trả lại token đúng thì cuộc gọi mới dùng lại Blaze.
- **Không có key Blaze từ đầu:** worker khởi động được khi local bật. Worker báo lỗi rõ ràng khi local tắt và không còn provider nào.
- **Admin:** đổi `stt_mode` sang `local` trên dashboard thì cuộc gọi kế tiếp dùng ZipFormer, còn cuộc gọi đang chạy giữ nguyên. User không phải admin nhận 403. Mọi lần sửa đều có trong lịch sử.
- **Độ chính xác:** đo WER/CER của ZipFormer và Blaze trên **cùng** bộ câu đặt xe thu âm thật (từ 120 câu, có địa chỉ hẻm), lưu kết quả vào `reports/`.
- **Năng lực:** đo p95 ASR và thời gian ra audio đầu tiên của TTS ở 1/2/4 luồng trên phần cứng định dùng, lưu vào `reports/`.

### A7. Rủi ro và việc cần quyết

- **Giấy phép ZipFormer `cc-by-nc-nd-4.0`:** chỉ dùng cho demo hoặc nghiên cứu phi thương mại. Muốn dùng thương mại phải có văn bản cho phép của tác giả, hoặc thay model. Kiến trúc ở trên không phụ thuộc model, vì `asr-local` chỉ là một HTTP API.
- **VieNeu trên CPU chỉ chạy được 1–2 luồng.** Khi Blaze sập, mọi cuộc gọi cùng đổ về local. Admission (S3, bước 4) cùng bậc text là bắt buộc, không phải tùy chọn.
- **Đổi provider giữa câu:** `FallbackAdapter` chuyển ở lần thử kế tiếp, nên có thể mất 1 lượt. Lõi đã có câu "anh/chị nói lại giúp em", và state không mất.

---

## Phần B. Địa chỉ trong hẻm có dấu "/"

### B1. Câu trả lời ngắn

**Chưa nhận diện tốt.**

- STT nghe ra chữ (mình thử với ZipFormer), nhưng **engine gửi nguyên văn "xẹt", "xuyệt", "trên" và số đọc bằng chữ cho geocoder**.
- Không có bước nào đổi "mười hai xẹt ba" thành `12/3`.
- Corpus geocoding (`benchmarks/geocoding/hanoi_corpus.json`, 135 câu) **không có câu nào** có dấu "/", ngõ, ngách hay hẻm. Vì vậy chất lượng geocoder với loại địa chỉ này chưa từng được đo.

### B2. Bằng chứng

**(1) Trích xuất địa chỉ** (`src/core/nlu/address_extraction.py::extract_addresses`), chạy thật trên code hiện tại:

| Câu nói | Phần địa chỉ lấy ra (sẽ gửi geocoder) |
|---|---|
| `đặt xe từ 12/3 ngõ 45 Nguyễn Trãi đến Times City` | `12/3 ngõ 45 Nguyễn Trãi` ✅ |
| `đặt xe từ số 12 xẹt 3 ngõ 45 Nguyễn Trãi đến Times City` | `số 12 xẹt 3 ngõ 45 Nguyễn Trãi` ❌ còn "xẹt" |
| `đặt xe từ mười hai xẹt ba ngõ bốn lăm Nguyễn Trãi …` | `mười hai xẹt ba ngõ bốn lăm Nguyễn Trãi` ❌ số đọc bằng chữ |
| `đi từ 123 xuyệt 4 Lê Văn Sỹ quận 3 …` | `123 xuyệt 4 Lê Văn Sỹ quận 3` ❌ |
| `đón tôi ở hẻm 123 trên 4 Lê Văn Sỹ, đi Bến Thành` | `hẻm 123 trên 4 Lê Văn Sỹ` ❌ |
| `đến số tám ngách mười hai xẹt ba tư ngõ năm sáu Láng Hạ` | nguyên văn ❌ |
| `đi từ 12 gạch chéo 3 Phố Huế đến Hồ Gươm` | `12 gạch chéo 3 Phố Huế` ❌ |
| Câu viết HOA kiểu ZipFormer: `ỜM ĐẶT XE TỪ SỐ MƯỜI HAI XẸT BA … ĐẾN TIMES CITY NHÉ` | `SỐ MƯỜI HAI XẸT BA NGÕ BỐN MƯƠI LĂM NGUYỄN TRÃI` / `TIMES CITY`. Tách điểm đón và điểm đến **đúng**, chỉ thiếu bước chuyển số. |

Phần tách câu (từ … đến …, điểm đón là …) đã chạy đúng, kể cả với chữ HOA. Lỗi nằm ở **bước sau**, tức là không có lớp chuẩn hóa địa chỉ nói.

**(2) Đường đi tới geocoder:** `SlotsMixin._lookup(raw)` (`src/core/engine/conversation/parts/slots.py`) → `EngineTools.search_address` (`src/backend/services/engine_tools.py`) → alias gazetteer → `GoongGeocodingProvider.search` (`src/backend/maps/providers/goong.py`), gửi `address=<raw>` lên `/v2/geocode`. Không có bước chuẩn hóa nào trên đường này. `FallbackGeocodingProvider` (`composite.py`) chỉ chuyển sang GoGoDuk khi Goong **lỗi**, không chuyển khi Goong trả kết quả sai hoặc rỗng.

**(3) STT, thử với ZipFormer** (audio do VieNeu tổng hợp, một giọng, không nhiễu; đây là phép thử gần đúng, **không thay được ghi âm thật qua điện thoại**):

| Câu đưa vào TTS | ZipFormer nghe ra |
|---|---|
| `số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi` | `SỐ MƯỜI HAI XẸT BA NGÕ BỐN MƯƠI LĂM NGUYỄN TRÃI` |
| `một trăm hai mươi ba xuyệt bốn Lê Văn Sỹ` | `MỘT TRĂM HAI MƯƠI BA SUYỆT BỐN LÊ VĂN SĨ` ("xuyệt" thành "SUYỆT", "Sỹ" thành "SĨ") |
| `hẻm hai lăm trên bảy trên ba Nguyễn Văn Cừ` | `HẺM HAI LĂM TRÊN BẢY TRÊN BA NGUYỄN VĂN CỬ` ("Cừ" thành "CỬ") |
| `Điểm đến là số 8 ngách 12/34 ngõ 56 Láng Hạ.` | `… SỐ TÁM NGÁCH MƯỜI HAI TRÊN BA MƯƠI BỐN NGÓ SÁU LÁNG HẠ` ("ngõ" thành "NGÓ", "năm sáu" bị mất) |
| `Điểm đón là 123/4 Lê Văn Sỹ, quận 3.` | `ĐIỂM ĐÓ LÀ MỘT TRĂM HAI MƯƠI BA TRÊN BỐN LÊ VĂN SĨ QUẬN BA` ("đón" thành "ĐÓ", nên nhãn "điểm đón là" không khớp) |

Kết luận:

- ZipFormer nghe được "xẹt" và "trên".
- "xuyệt" có thể ra "suyệt". Dấu hỏi/ngã trong tên riêng có thể sai (Sỹ/Sĩ, Cừ/Cử).
- Số luôn ra dạng chữ.
- **Blaze STT xuất định dạng nào (chữ hay số, có "/" hay không) thì chưa biết**, cần key để thử (B7).

**(4) TTS đọc lại:**

- `read_back` (`src/core/engine/conversation/flow.py`) đọc `display_address` của geocoder, ví dụ `12/3 Ngõ 45 Nguyễn Trãi`.
- VieNeu đọc "12/3" thành "mười hai trên ba". Mình đã kiểm tra, đọc như vậy là đúng.
- **Blaze TTS đọc "12/3" ra sao thì chưa biết.** Có thể đọc thành ngày ("mười hai tháng ba") hoặc phân số ("mười hai phần ba").
- `tts_text.py` hiện chỉ chuẩn hóa tiền tệ.
- Ngoài ra, `schedule.py` dòng 132 nói giờ đón dạng `"{giờ} ngày 12/03"`. Đây là ngày, nên không được đổi thành "trên".

### B3. Task B-ITN: chuẩn hóa địa chỉ nói (ưu tiên cao nhất)

> **Trạng thái: đã làm** (2026-12-15): `src/core/nlu/spoken_address.py`, nối vào `SlotsMixin._lookup`, test ở `tests/test_core/nlu/test_spoken_address.py` và `tests/test_core/engine/test_spoken_address_lookup.py`. Khác doc ở hai chỗ: số đứng ngay trước chữ "tháng" không bị đổi (tránh làm hỏng tên đường như "Ba Tháng Hai"), và "một nghìn hai" được để nguyên vì mơ hồ giữa 1.200 và 1.002.

**File mới:** `src/core/nlu/spoken_address.py`. Thuần Python, không gọi mạng; đặt trong `src/core` vì `tests/test_core/test_import_boundaries.py` cấm import framework.

```python
def normalize_spoken_address(text: str) -> str:
    """Đổi số đọc bằng chữ thành chữ số và các từ ngăn cách thành "/", chỉ trong ngữ cảnh địa chỉ.
    Phần còn lại của câu giữ nguyên (kể cả chữ HOA)."""
```

**Quy tắc** (so khớp không phân biệt hoa thường, giữ dấu tiếng Việt; tách theo khoảng trắng và dấu phẩy):

1. **Từ số:**
   - `không`=0, `một`=1, `hai`=2, `ba`=3, `bốn`=4, `năm`=5, `sáu`=6, `bảy`/`bẩy`=7, `tám`=8, `chín`=9, `mười`=10.
   - `mốt`=1, `tư`=4, `lăm`/`nhăm`=5 chỉ hợp lệ ở hàng đơn vị sau hàng chục.
   - `linh`/`lẻ` là hàng chục bằng 0.
   - Hệ số: `mươi`/`chục`, `trăm`, `nghìn`/`ngàn`.
2. **Đọc một cụm số liên tiếp:**
   - **Có hệ số** thì đọc theo cách đếm chuẩn: `một trăm hai mươi ba`=123, `một trăm linh năm`=105, `bốn mươi lăm`=45, `mười hai`=12, `hai nghìn`=2000.
   - **Dạng rút gọn hai từ không có hệ số:** chữ số 2–9 theo sau là `mốt`/`tư`/`lăm`/`nhăm` hoặc một chữ số → số có hai chữ số. Ví dụ `hai lăm`=25, `ba tư`=34, `bốn lăm`=45, `hai mốt`=21, `năm sáu`=56.
   - **Đọc từng chữ số** (từ 3 từ trở lên, không có hệ số và không có `mốt`/`lăm`/`tư`): ghép các chữ số lại, ví dụ `một hai ba`=123.
3. **Từ ngăn cách** đứng **giữa hai số** (sau khi đã đổi) thì thành `/`: `xẹt`, `xẹc`, `sẹt`, `sẹc`, `xét`, `xuyệt`, `suyệt`, `xuyệc`, `trên`, `gạch chéo`, `gạch`, `slash`. Ví dụ `25 trên 7 trên 3` → `25/7/3`. Từ "trên" không đứng giữa hai số (như "trên đường Láng") thì giữ nguyên.
4. **Khi nào đổi chữ thành số.** Chỉ đổi trong một trong ba trường hợp sau, để tránh làm hỏng tên riêng:
   - (a) cụm số dính với từ ngăn cách ở quy tắc 3;
   - (b) cụm số đứng ngay sau từ đánh dấu `số`, `nhà`, `ngõ`, `ngách`, `hẻm`, `kiệt`, `tổ`, `khu`, `lô`, `km`;
   - (c) cụm số đứng ngay sau `quận`, `phường` **và** sau cụm số là hết câu, dấu phẩy, từ ngăn cách, hoặc một trong các từ `quận`, `phường`, `thành phố`, `tp`, `tỉnh`, `hà nội`, `sài gòn`, `hồ chí minh`, `hcm`, `đà nẵng`.
5. **Tên riêng tuyệt đối không đổi**, vì chúng bắt đầu bằng từ số: `Hai Bà Trưng`, `Ba Đình`, `Ba Vì`, `Ba La`, `Ba Tri`, `Năm Căn`, `Bảy Hiền`, `Ba Tháng Hai`, `Ba Mươi Tháng Tư`, `Mười Tám Thôn`… Giữ danh sách này trong `data/gazetteer/` hoặc một hằng số có test; mỗi lần thấy tên mới bị đổi nhầm thì thêm vào. Quy tắc 4c đã chặn phần lớn trường hợp, vì `quận hai bà trưng` không có hết câu hay dấu phẩy ngay sau `hai`.
6. **Không đổi số đã viết bằng chữ số**, chỉ gom khoảng trắng quanh "/": `12 / 3` → `12/3`.

**Bảng test bắt buộc** (`tests/test_core/nlu/test_spoken_address.py`, dùng `pytest.mark.parametrize`):

| Vào | Ra |
|---|---|
| `số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi` | `số 12/3 ngõ 45 Nguyễn Trãi` |
| `SỐ MƯỜI HAI XẸT BA NGÕ BỐN MƯƠI LĂM NGUYỄN TRÃI` | `SỐ 12/3 NGÕ 45 NGUYỄN TRÃI` |
| `một trăm hai mươi ba suyệt bốn Lê Văn Sĩ quận ba` | `123/4 Lê Văn Sĩ quận 3` |
| `hẻm hai lăm trên bảy trên ba Nguyễn Văn Cừ` | `hẻm 25/7/3 Nguyễn Văn Cừ` |
| `số tám ngách mười hai xẹt ba tư ngõ năm sáu Láng Hạ` | `số 8 ngách 12/34 ngõ 56 Láng Hạ` |
| `12 gạch chéo 3 Phố Huế` | `12/3 Phố Huế` |
| `123 xuyệt 4 Lê Văn Sỹ quận 3` | `123/4 Lê Văn Sỹ quận 3` |
| `số một trăm linh năm Trần Duy Hưng` | `số 105 Trần Duy Hưng` |
| `nhà một hai ba Nguyễn Trãi` | `nhà 123 Nguyễn Trãi` |
| `phường mười hai, quận gò vấp` | `phường 12, quận gò vấp` |
| `quận Hai Bà Trưng` | `quận Hai Bà Trưng` (không đổi) |
| `Ba Đình` / `Ba La Hà Đông` / `Năm Căn` | không đổi |
| `trên đường Láng` | không đổi |
| `Times City` / `Hồ Gươm` | không đổi |
| `12/3 ngõ 45 Nguyễn Trãi` | không đổi |

**Gọi ở đâu.** Chỉ ở **một** chỗ, để mọi đường vào (voice và REST text) đều đi qua:

- Trong `SlotsMixin._lookup(self, raw)` (`src/core/engine/conversation/parts/slots.py`), đổi thành `SearchAddressInput(query=normalize_spoken_address(raw))`.
- `AddressSlot.raw` vẫn giữ nguyên lời khách nói (`_apply_lookup` không đổi), để transcript và console tổng đài thấy đúng câu khách nói.
- Ghi log debug `address.normalized raw_len=… changed=<bool>`. Không log toàn bộ địa chỉ ở mức INFO.
- **Kiểm tra lại:** `extraction.py::_slot_holding` và `flow.py::_already_said` so khớp theo `normalize_query`. Chúng không bị ảnh hưởng, vì ITN chỉ chạy trên query gửi geocoder.

**Test tích hợp:** trong `tests/test_core/engine/`, dùng fake tools ghi lại `SearchAddressInput.query`. Sau câu `đặt xe từ số mười hai xẹt ba ngõ bốn lăm Nguyễn Trãi đến Times City`, query điểm đón phải là `số 12/3 ngõ 45 Nguyễn Trãi`.

### B4. Task B-TTS: đọc lại địa chỉ có "/" cho rõ, độc lập với TTS

> **Trạng thái: đã làm** (2026-12-15): `address_slash_tts_transform` trong `src/voice_agent/tts_text.py`, đăng ký trước transform tiền tệ ở `session_factory.py`; câu báo giờ đón nói "ngày 24 tháng 8" (`schedule.py::_display`). Test: `tests/test_voice_agent/test_tts_text.py`, `tests/test_core/engine/test_schedule.py::TestDayReadBack`. Transform giữ lại phần số bị cắt giữa hai chunk và nhớ 6 ký tự đã nói để vẫn thấy chữ "ngày " khi chunk bị cắt ngay sau nó.

- **`src/voice_agent/tts_text.py`:** thêm `address_slash_tts_transform`, theo cùng khung streaming-safe như `vietnamese_currency_tts_transform`: giữ lại phần cuối chunk còn dang dở dạng `\d+/?` cho tới chunk sau.
  - Quy tắc: `(?<!ngày )\b(\d+)/(\d+)(?:/(\d+))*\b` → nối các số bằng `" trên "`. Ví dụ `12/3` → `12 trên 3`, `25/7/3` → `25 trên 7 trên 3`.
  - **Không** đổi khi ngay trước là chữ `ngày` (ngày tháng).
- **`src/voice_agent/session_factory.py`:** thêm transform này vào `tts_text_transforms`, **trước** `vietnamese_currency_tts_transform`. Transform chỉ tác động lên audio; transcript vẫn hiện `12/3`.
- **`src/core/engine/conversation/schedule.py` dòng 132:** đổi `ngày {day:02d}/{month:02d}` thành `ngày {day} tháng {month}`, để TTS nào cũng đọc đúng ngày. Sửa test liên quan trong `tests/test_core`.
- **Test:**
  - `"Điểm đón là 12/3 ngõ 45"` → `"Điểm đón là 12 trên 3 ngõ 45"`;
  - `"lúc 08:00 ngày 12/03"` → không đổi;
  - chuỗi bị cắt giữa `12/` và `3` qua hai chunk vẫn ra đúng.

### B5. Task B-STT: tăng độ chính xác nghe địa chỉ (ưu tiên trung bình)

- **ZipFormer hotwords.** Xuất `bpe.vocab` từ `bpe.model` (`script/export_bpe_vocab.py` của sherpa-onnx). Dựng file hotwords **viết HOA**, gồm `XẸT`, `XUYỆT`, `NGÕ`, `NGÁCH`, `HẺM`, `KIỆT`, cộng tên đường và tòa nhà trong `data/gazetteer/`. Bật `decoding_method="modified_beam_search"`, `hotwords_file=…`, `hotwords_score=1.5` (điểm khởi đầu; phải điều chỉnh trên corpus), `modeling_unit="bpe"`, `bpe_vocab=…`. Đo WER/CER trước và sau trên bộ thu âm thật; chỉ bật nếu tốt hơn. Đo cả độ trễ, vì beam search chậm hơn greedy.
- **Sửa mờ tên riêng sau STT:** commit `a5f473d` có `src/voice/asr/biasing.py`, sửa tên địa danh theo gazetteer, so khớp theo từng từ ở cùng vị trí. Nếu Phần B vẫn còn sai sau khi có ITN và hotwords, hãy dựng lại module này sau `normalize_spoken_address`. Không làm trước khi có số liệu.
- **Lỗi "điểm đó là" (nhãn "điểm đón" bị nghe sai):** mở rộng regex `_PLACE_LABEL` trong `address_extraction.py` để nhận `điểm đó là` **chỉ khi** phía sau là một địa chỉ (có số hoặc từ đánh dấu ở quy tắc 4b). Viết test để chắc chắn "điểm đó là đúng rồi" không bị hiểu thành địa chỉ.

### B6. Task B-GEO: kiểm tra geocoder và độ chính xác số nhà

- **Corpus:** thêm ít nhất 20 câu vào `benchmarks/geocoding/hanoi_corpus.json`, dùng đúng schema hiện có (`id`, `query`, `area`, `category`, `difficulty`, `expected_behavior`, `canonical_target`, `accepted_aliases`, `must_not_auto_select`, `notes`, `tags`). Gắn `tags: ["alley", "slash"]`, gồm:
  - dạng chữ số (`12/3 ngõ 45 Nguyễn Trãi`);
  - dạng nói sau ITN;
  - ngõ, ngách, hẻm;
  - một vài hẻm ở TP.HCM nếu vùng phục vụ có.
  `canonical_target` phải là địa chỉ có thật và đã kiểm tra trên bản đồ. **Không bịa.**
- **Chạy đo khi có key:** `python scripts/eval_geocoding.py --chain goong,gogoduk --alias`. Ghi top-1 riêng cho tag `slash`.
- **Kiểm tra số nhà (heuristic, làm sau khi có số liệu):**
  - Nếu query có số nhà (`^\s*(số\s+)?\d+(/\d+)*`) mà `display_address` của ứng viên được chọn không chứa số đó, thì ứng viên chỉ khớp tới mức đường hoặc ngõ.
  - Khi đó `read_back` nói rõ, ví dụ "Em tìm thấy ngõ 45 Nguyễn Trãi nhưng chưa thấy số 12/3; anh/chị xác nhận điểm đón ở đầu ngõ được không ạ?", thay vì đọc như thể đã đúng số nhà.
  - Viết hàm thuần `house_number_matched(query, candidate) -> bool` trong `src/core/engine/conversation/flow.py` hoặc một module mới, kèm test.

### B7. Việc cần key thật (thêm vào `docs/TASKS_NEED_REAL_KEYS.md`)

1. **Blaze STT:** đọc 10 câu địa chỉ có "xẹt", "xuyệt", "trên" và ghi lại transcript nguyên văn. Mục đích là biết Blaze xuất số bằng chữ hay chữ số, và có tự xuất "/" không. ITN ở B3 phải xử lý được cả hai dạng; nếu Blaze ra dạng khác thì bổ sung test.
2. **Blaze TTS:** nghe `"Điểm đón là 12/3 ngõ 45 Nguyễn Trãi"` khi chưa và đã bật transform B4.
3. **Goong / GoGoDuk:** chạy corpus có tag `slash` (B6) và ghi top-1.

---

## Thứ tự thực hiện đề xuất

| # | Task | Phụ thuộc | Cần key / phần cứng |
|---|---|---|---|
| 1 | B3 (ITN địa chỉ) | không | Không |
| 2 | B4 (đọc "/" và ngày tháng) | không | Không (nghe thử cần key Blaze) |
| 3 | S1, S2, S3, S4 (chuỗi provider, không chết khi thiếu key) | không | Không (test bằng fake) |
| 4 | S5 (`asr-local` + `ZipformerSTT`) | S2 | Không (model miễn phí, tải được) |
| 5 | S6 (`vieneu` + `VieNeuTTS`) | S2 | Không với CPU; GPU nếu muốn chịu tải |
| 6 | S7 (trang admin), S8 (ghi nhận chuyển provider) | S1, S4 | Không |
| 7 | B6 (corpus), B5 (hotwords) | B3, S5 | Cần key Goong để đo; cần thu âm thật |
| 8 | A6 gate, B7 | tất cả | Cần key Blaze, Goong; giấy phép ZipFormer |

## Phụ lục: cách tái hiện các thử nghiệm trong doc

Mọi thứ chạy trong môi trường tạm qua `uv run --no-project --with …`, không cài vào `.venv` của repo:

```bash
# ZipFormer: tải gói sherpa-onnx (~34 MB) rồi giải mã
B=https://huggingface.co/csukuangfj2/sherpa-onnx-zipformer-vi-30M-int8-2026-02-09/resolve/main
for f in encoder.int8.onnx decoder.onnx joiner.int8.onnx tokens.txt bpe.model test_wavs/0.wav; do curl -sSL -o "$f" "$B/$f"; done
uv run --no-project --python 3.12 --with sherpa-onnx --with numpy python -c "
import sherpa_onnx, wave, numpy as np
r = sherpa_onnx.OfflineRecognizer.from_transducer(encoder='encoder.int8.onnx', decoder='decoder.onnx',
    joiner='joiner.int8.onnx', tokens='tokens.txt', num_threads=2, sample_rate=16000, feature_dim=80,
    decoding_method='greedy_search')
w = wave.open('0.wav'); x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
s = r.create_stream(); s.accept_waveform(16000, x); r.decode_stream(s); print(s.result.text)"

# VieNeu: lần đầu tải model từ Hugging Face (đặt HF_HOME vào thư mục tạm để không làm bẩn cache người dùng)
HF_HOME=./hf_home uv run --no-project --python 3.12 --with vieneu python -c "
from vieneu import Vieneu; v = Vieneu(); print(v.list_preset_voices()); a = v.infer('Điểm đón là 12/3 ngõ 45 Nguyễn Trãi.')"
```

## Nguồn

- Model card ZipFormer: <https://huggingface.co/hynt/Zipformer-30M-RNNT-6000h>
- Gói sherpa-onnx: <https://huggingface.co/csukuangfj2/sherpa-onnx-zipformer-vi-30M-int8-2026-02-09>
- Hotwords trong sherpa-onnx: <https://k2-fsa.github.io/sherpa/onnx/hotwords/index.html>
- VieNeu-TTS v3 Turbo: <https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo>
- README VieNeu-TTS: <https://github.com/pnnbao97/VieNeu-TTS>
- phostt (mô tả ZipFormer-vi là offline): <https://docs.rs/crate/phostt/0.4.0>
- Mã nguồn `livekit-agents` 1.6.8 đã cài (`livekit/agents/stt/fallback_adapter.py`, `livekit/agents/tts/fallback_adapter.py`)
- Code ZipFormer cũ trong repo: commit `a5f473d`
