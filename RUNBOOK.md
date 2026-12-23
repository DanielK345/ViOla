# Chạy AloSM trên máy phát triển

Chạy các lệnh từ thư mục gốc repo. Dùng **một backend**, **tối đa một worker** và mở từng giao diện ở terminal riêng. Cả ba giao diện dùng chung API và database.

| Mục tiêu | Cần chuẩn bị |
|---|---|
| Đăng nhập và mở ba màn hình | `make env`, backend và tài khoản dev. Chưa cần key dịch vụ |
| Tìm địa chỉ, tính tuyến và báo giá với cấu hình mẫu | Thêm `GOONG_API_KEY` |
| Gọi và trao đổi bằng chữ trong phòng LiveKit | Thêm LiveKit, Groq và chạy worker. Giữ key bản đồ để đặt xe |
| Nghe và nói qua Blaze | Thêm bốn biến Blaze ở mục 1 |
| Hiển thị nền bản đồ Goong | Thêm key Maptiles công khai |

## 1. Chuẩn bị một lần

Cài Git, GNU Make, uv, Python 3.12, Node.js 22.12+ hoặc 24 và npm. Nếu chọn cách chạy Docker, bật Docker Desktop hoặc Docker Engine có Compose v2 trở lên. Trên Windows dùng PowerShell và kiểm tra `make --version`.

```sh
make help
make env
```

`make env` tạo `.env` cạnh Makefile từ [mẫu](.env.example), sinh hai khóa ứng dụng và ba mật khẩu riêng. Nếu file đã tồn tại, lệnh giữ nguyên file. Khi đó đối chiếu với mẫu và bổ sung biến còn thiếu. Không commit `.env` hoặc gửi nội dung file vào log.

### Điền thông tin trong .env

| Biến | Giá trị cần đặt |
|---|---|
| `APP_ENV`, `DATABASE_URL` | Giữ `development` và `sqlite:///./data/app.db`. Backend tự tạo bảng khi khởi động. `test` dùng bộ nhớ và không hỗ trợ seed này |
| `APP_PORT` | Mặc định `8000`. Nếu bận, dùng `8010` hoặc một cổng trống. Backend local, cổng host Docker và proxy Vite cùng đọc biến này |
| `QUOTE_SIGNING_KEY`, `FIELD_ENCRYPTION_KEY` | Hai chuỗi bí mật riêng, mỗi chuỗi ít nhất 32 ký tự. Giữ ổn định khi dùng lại database |
| `DEMO_USER_PASSWORD`, `DEMO_OPERATOR_PASSWORD`, `DEMO_ADMIN_PASSWORD` | Mật khẩu cho ba tài khoản tại mục 3, mỗi mật khẩu 8–128 ký tự. Chỉ dùng với database dev |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | URL `wss://…`, API key và secret của **cùng một project** mà backend và worker dùng |
| `GROQ_API_KEY` | Key cho `LIVEKIT_LLM_PROVIDER=groq`. Giữ `BOOKING_CORE=core`. `AGENT_LLM_ENABLED=false` không bỏ kiểm tra key LLM của worker |
| `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN` | URL dịch vụ và token do Blaze cấp, dùng chung cho nhận dạng và tổng hợp giọng nói |
| `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` | Mã model TTS và mã giọng được cấp cho tài khoản Blaze |
| `GEOCODING_PROVIDER`, `ROUTING_PROVIDER`, `GOONG_API_KEY` | Mẫu chọn `goong` cho cả hai. Điền REST key có quyền tìm địa chỉ và tính tuyến **trước khi bắt đầu luồng đặt xe** |
| `VITE_GOONG_MAPTILES_KEY` | Key Maptiles công khai dành cho trình duyệt. Giới hạn referrer cho các địa chỉ ở mục 3. Giữ REST key và mọi secret ở phía server |

Vite lấy key bản đồ công khai từ `.env` gốc. Không cần tạo `src/frontend/.env.local`. Nếu máy đã có file này, kiểm tra `VITE_API_MODE=http`, `VITE_API_BASE_URL=/api/v1` và bỏ `VITE_WS_BASE_URL` để WebSocket đi qua proxy. Key Maptiles riêng trong file frontend được ưu tiên nếu có giá trị.

Worker đọc cấu hình giọng nói admin theo cuộc gọi và mặc định ưu tiên Blaze. Khi thiếu thông tin của một provider, worker bỏ qua provider đó. Nếu không có STT, dùng ô nhập chữ. Nếu không có TTS, phản hồi ở dạng chữ. Giữ `SPEECH_LOCAL_ENABLED=false` khi chưa triển khai client và dịch vụ ZipFormer/VieNeu. Hai biến `LIVEKIT_STT_PROVIDER` và `LIVEKIT_TTS_PROVIDER` vẫn dùng cho đánh giá độc lập.

## 2. Khởi động backend và tạo tài khoản

Chọn **A hoặc B**. Hai cách có database SQLite riêng. Nếu đổi cách chạy, seed lại trong môi trường mới.

### A. Docker Compose cho backend và worker

Frontend chạy bằng Vite trên máy. Cài phụ thuộc frontend một lần và khởi động API.

```sh
make frontend-install
make docker-up
make docker-seed
```

Khi đã điền key cho cuộc gọi, chạy `make docker-voice` để bật cả API và worker. Có thể dùng lệnh này ngay từ đầu thay cho `make docker-up`, sau đó chạy `make docker-seed`.

Nếu chạy Docker Compose trực tiếp, dùng hai lệnh đầu để thử đăng nhập. Lệnh cuối bật thêm worker khi đã có key.

```sh
docker compose --env-file .env -f Docker/docker-compose.yml up -d --build --wait backend
docker compose --env-file .env -f Docker/docker-compose.yml exec -T backend python -m scripts.seed_dev
docker compose --env-file .env -f Docker/docker-compose.yml --profile voice up -d --build --wait
```

- Xem trạng thái bằng `docker compose --env-file .env -f Docker/docker-compose.yml --profile voice ps`.
- `make docker-logs` theo dõi log. Nhấn Ctrl+C để ngừng xem.
- `make docker-down` dừng stack và giữ volume `app-data`. Muốn chuyển từ profile voice về API đơn lẻ, chạy `make docker-down` rồi `make docker-up`.
- Trong container, API luôn nghe cổng 8000. Trên máy dùng `APP_PORT`. Khi đổi `.env`, chạy lại lệnh khởi động đúng profile để Compose cập nhật container.

### B. Chạy trực tiếp bằng uv

```sh
make install
make backend
```

`make install` cài cả môi trường Python và gói npm. Đợi backend báo `Application startup complete`. Mở terminal khác ở thư mục gốc.

```sh
make seed
make worker
```

Có thể bỏ qua `make worker` khi chỉ thử đăng nhập. Dữ liệu SQLite nằm ở `data/app.db`. Không cần chạy Alembic cho SQLite mới. Xem [hướng dẫn PostgreSQL](docs/SETUP.md#5-profile-b-dev-có-database) nếu dùng database từ xa. Chỉ chạy seed với database development riêng.

## 3. Mở ba màn hình

Chạy mỗi lệnh trong một terminal rồi mở URL tương ứng. Đăng nhập bằng **số điện thoại** và **giá trị mật khẩu** trong `.env`.

| Vai trò | Lệnh | URL | Điện thoại | Biến chứa mật khẩu |
|---|---|---|---|---|
| Khách hàng | `make frontend-user` | [127.0.0.1:5175](http://127.0.0.1:5175) | `0900000000` | `DEMO_USER_PASSWORD` |
| Tổng đài viên | `make frontend-operator` | [127.0.0.1:5176](http://127.0.0.1:5176) | `0900000001` | `DEMO_OPERATOR_PASSWORD` |
| Quản trị | `make frontend-admin` | [127.0.0.1:5177](http://127.0.0.1:5177) | `0900000002` | `DEMO_ADMIN_PASSWORD` |

Cổng chỉ chọn form ban đầu. Backend xác thực và trả vai trò quyết định giao diện. Đăng nhập tài khoản khách tại cổng 5177 vẫn vào màn khách. `make frontend` mở trang chào chung, mặc định dùng cùng cổng 5175 với `frontend-user`.

Seed chỉ tạo tài khoản còn thiếu. Chạy lại giữ nguyên mật khẩu cũ và từ chối đổi vai trò nếu trùng số. Sửa biến mật khẩu trong `.env` sau khi seed sẽ không đặt lại mật khẩu đã lưu.

## 4. Kiểm tra và xử lý lỗi

Mở các đường dẫn sau khi `make frontend-user` đang chạy. Các URL đi qua proxy nên vẫn đúng khi đổi `APP_PORT`.

- [Health](http://127.0.0.1:5175/health) phải trả `status=ok` và `env=development`.
- [Ready](http://127.0.0.1:5175/ready) phải trả `status=ready` và `checks.database=ok`.
- [Trạng thái agent](http://127.0.0.1:5175/api/v1/status) cần `livekit_configured=true` trước khi gọi. Cờ này kiểm tra cấu hình LiveKit và LLM. Xem log worker `speech.chain_selected` và `speech.provider_skipped` để biết STT/TTS nào dùng được.
- Khi đủ key, đăng nhập khách và tổng đài viên. Cho phép micro, bắt đầu cuộc gọi và thử “Đặt xe từ VinUni đến Hồ Gươm”. Yêu cầu gặp tổng đài viên để kiểm tra hàng chờ. Dùng dữ liệu thử nghiệm.

| Triệu chứng | Cách kiểm tra |
|---|---|
| `port is already allocated` hoặc `EADDRINUSE` | Đổi `APP_PORT` nếu cổng API bận và khởi động lại backend cùng các Vite server. Với cổng giao diện, kiểm tra terminal đang chạy vai trò đó |
| Vite trả 502 hoặc `ECONNREFUSED` | Kiểm tra `http://127.0.0.1:<APP_PORT>/ready` trực tiếp. Khởi động lại Vite sau khi sửa `.env` |
| Không đăng nhập được | Kiểm tra đã chạy đúng `make seed` hoặc `make docker-seed`, đúng số và mật khẩu ban đầu. Tài khoản do `seed-demo-operator` cũ tạo vẫn giữ mật khẩu cũ |
| Có giao diện nhưng cuộc gọi không vào phòng | Kiểm tra worker đã đăng ký cùng project, tên agent khớp và các biến LiveKit/Groq có giá trị. Chỉ chạy một worker |
| Lỗi `GOONG_API_KEY is not configured` hoặc không ra giá | Điền REST key và kiểm tra quyền của cả hai API bản đồ. Key Maptiles chỉ dùng để vẽ nền |
| Chạy local sau khi sửa biến môi trường | Dừng tiến trình liên quan bằng Ctrl+C rồi chạy lại. Biến đã export trong shell có thể ghi đè `.env` |

## 5. Kiểm tra mã nguồn

Sau `make install`, chạy `make check` để kiểm tra Ruff, pytest, lint frontend, Vitest và build TypeScript/Vite. Chạy riêng bằng `make lint`, `make test`, `make frontend-check`. Dùng `make module-length` để kiểm tra giới hạn số dòng và `make migration-check` để xem đầu chuỗi Alembic.
