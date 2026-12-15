# Triển khai ViOla lên AWS

Tài liệu này hướng dẫn đưa ứng dụng lên **một máy EC2** chạy Docker Compose, triển khai tự động từ GitHub Actions
qua AWS Systems Manager (SSM). Đây là mô hình đơn giản nhất phù hợp demo và staging; giới hạn của nó nằm ở [mục 11](#11-giới-hạn-và-việc-chưa-kiểm-chứng).

> **Trạng thái kiểm chứng:** hai image đã build thành công ở máy phát triển và chạy thử cùng nhau (Caddy chuyển `/api`, `/health`, `/ready` tới backend,
> SPA fallback, header bảo mật, worker có lệnh `start`); Caddyfile và file compose đã qua `caddy validate` và `docker compose config`.
> **Chưa có lần triển khai nào lên tài khoản AWS thật** trong tài liệu này, nên các lệnh AWS CLI ở mục 3–8 chưa được chạy thử.
> Hãy đọc kỹ giá trị placeholder (`<...>`) trước khi chạy.

## 1. Kiến trúc triển khai

```text
                      Internet
                         │  80 / 443
                 ┌───────▼────────────────────────────── EC2 (Amazon Linux 2023) ──┐
                 │  web (Caddy)                                                    │
                 │   ├─ /            → frontend tĩnh (SPA React, build sẵn)       │
                 │   └─ /api /health → backend:8000                               │
                 │  backend (FastAPI)      voice-worker (LiveKit agent, cổng 8081)│
                 └───────┬───────────────────────┬─────────────────────────────────┘
                         │                       │ kết nối ra (wss/https)
              PostgreSQL (Supabase hoặc RDS)     ├─ LiveKit Cloud   (audio, snapshot, RPC)
                                                 ├─ Blaze           (STT/TTS tiếng Việt)
                                                 ├─ Groq            (LLM)
                                                 └─ Goong / GoGoDuk (địa chỉ, tuyến đường)
```

- Chỉ cổng **80 và 443** mở ra ngoài. Backend (8000) và worker (8081) chỉ nằm trong mạng Docker.
- Audio của khách **không** đi qua máy này: trình duyệt nối thẳng tới LiveKit Cloud; worker nối ra LiveKit Cloud theo chiều đi ra.
- Caddy tự xin và gia hạn chứng chỉ HTTPS (Let's Encrypt) cho tên miền bạn trỏ về máy.
- Image được build trong GitHub Actions và đẩy lên GHCR; máy EC2 chỉ kéo image và chạy, không build.
- Cấu hình và bí mật nằm ở **SSM Parameter Store** (SecureString), không nằm trong repo hay trong image.

## 2. Các file liên quan

| File | Vai trò |
|---|---|
| `Docker/Dockerfile` | Image backend và worker (cùng một image, khác lệnh chạy). Cài phụ thuộc theo `uv.lock`, chạy bằng user không phải root |
| `Docker/web.Dockerfile`, `Docker/Caddyfile` | Image web: build frontend rồi đưa vào Caddy; Caddy chuyển `/api` tới backend, bật SSE không đệm |
| `Docker/docker-compose.staging.yml` | Stack trên máy: `backend`, `voice-worker`, `web` |
| `Docker/*.dockerignore` | Loại file thừa khỏi từng image (backend không chứa frontend, tests, docs) |
| `scripts/deploy-staging.sh` | Chạy trên EC2: lấy cấu hình từ SSM, kéo image, chạy migration, khởi động stack, kiểm tra health |
| `scripts/aws-bootstrap-ec2.sh` | Chạy một lần trên máy mới: cài Docker, Compose, swap |
| `scripts/aws-put-ssm-params.sh` | Chạy trên máy bạn: nạp cấu hình từ file `.env` local lên SSM |
| `.github/workflows/deploy-staging.yml` | Build và đẩy image, rồi gọi SSM để triển khai |

Các file `Docker/docker-compose.yml`, `docker-compose.prod.yml`, `docker-compose.maps.yml`, `FINAL-DEPLOY.md`, `final-deploy.sh` và `render.yaml`
là của đợt triển khai trước. Chúng còn cấu hình Deepgram/ElevenLabs và đường dẫn đã không còn, **không dùng** cho quy trình này.

## 3. Chuẩn bị tài khoản và dịch vụ ngoài

| Việc | Ghi chú |
|---|---|
| Tài khoản AWS và AWS CLI v2 | Đã `aws configure` hoặc đăng nhập SSO trên máy bạn |
| **LiveKit Cloud** | Lấy `LIVEKIT_URL` (`wss://…livekit.cloud`), `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` |
| **Blaze** | `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN`, `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` do nhà cung cấp cấp |
| **Groq** | `GROQ_API_KEY` |
| **Goong**, GoGoDuk (khuyến nghị) | Không có key thì địa chỉ không có tọa độ và trợ lý **không đặt được xe** |
| **PostgreSQL** | Supabase hoặc RDS, xem [mục 5](#5-cơ-sở-dữ-liệu) |
| Tên miền | Một bản ghi A trỏ về Elastic IP. Cuộc gọi giọng nói cần HTTPS vì trình duyệt chỉ cho dùng micro trên HTTPS |
| GHCR | Hai token: một để GitHub Actions **đẩy** image (`write:packages`, lưu thành secret `GHCR_TOKEN`); một để EC2 **kéo** image (`read:packages`, lưu ở SSM) |

Giấy phép Goong và GoGoDuk cho môi trường production chưa được cấp; chỉ dùng cho demo cho đến khi có xác nhận.

## 4. Tạo máy EC2

Cấu hình đề xuất cho demo: **`t3.small`** (2 vCPU, 2 GiB RAM) trở lên, đĩa **gp3 20–30 GiB**, Amazon Linux 2023.
Con số này là ước lượng, **chưa được đo** với tải đồng thời thật. Image backend khoảng 440 MB và image web khoảng 95 MB trên đĩa (đo khi build local), cộng thêm các lớp Docker và log, nên 20 GiB là đủ cho vài lần deploy.

```bash
REGION=ap-southeast-1

# Security group: chỉ mở 80 và 443. Không mở 22; dùng SSM Session Manager để vào máy.
SG_ID=$(aws ec2 create-security-group --region $REGION --group-name alosm-staging \
  --description "ViOla staging" --query GroupId --output text)
aws ec2 authorize-security-group-ingress --region $REGION --group-id $SG_ID --protocol tcp --port 80  --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --region $REGION --group-id $SG_ID --protocol tcp --port 443 --cidr 0.0.0.0/0
```

**Vai trò IAM cho máy (instance profile).** Gắn chính sách `AmazonSSMManagedInstanceCore` (để SSM điều khiển được máy) và thêm chính sách
cho phép đọc cấu hình:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["ssm:GetParameter", "ssm:GetParametersByPath"],
    "Resource": "arn:aws:ssm:ap-southeast-1:<ACCOUNT_ID>:parameter/alosm/staging/*"
  }]
}
```

Với khóa KMS mặc định `aws/ssm` không cần thêm quyền KMS; nếu dùng khóa riêng, cấp thêm `kms:Decrypt` cho khóa đó.

**Tạo máy** từ AMI Amazon Linux 2023, gắn security group và instance profile ở trên, rồi dán nội dung
[`scripts/aws-bootstrap-ec2.sh`](../scripts/aws-bootstrap-ec2.sh) vào ô **User data** (hoặc chạy nó qua Session Manager).
Script cài Docker, Compose plugin (kiểm checksum), giới hạn dung lượng log container và tạo swap 2 GiB.

Sau đó cấp **Elastic IP** cho máy và trỏ bản ghi DNS (A) của tên miền về địa chỉ đó. Ghi lại **Instance ID** (`i-…`).

## 5. Cơ sở dữ liệu

Chọn một trong hai:

- **Supabase (đơn giản nhất).** Lấy hai chuỗi kết nối: một cho ứng dụng và một **trực tiếp hoặc session pooler** cho Alembic
  (không dùng transaction pooler cho migration).
- **RDS PostgreSQL.** Tạo trong cùng VPC, security group của RDS chỉ cho phép cổng 5432 từ security group của máy EC2.
  Bật sao lưu tự động.

Định dạng chuỗi kết nối:

| Biến | Dạng |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<mật khẩu>@<host>:5432/<db>` |
| `DATABASE_URL_MIGRATIONS` | `postgresql+psycopg2://<user>:<mật khẩu>@<host>:5432/<db>` |

Migration chạy tự động trong mỗi lần deploy (`alembic upgrade head`, mục 8). Với database đã có sẵn từ các đợt trước, đọc
[`migrations/README.md`](../migrations/README.md) về bảng đối chiếu revision cũ trước khi chạy lần đầu.

## 6. Nạp cấu hình lên SSM Parameter Store

Tạo một file local (ví dụ `staging.env`, **không commit**; đặt ngoài repo hoặc dùng tên đã được `.gitignore`) rồi nạp lên SSM:

```bash
scripts/aws-put-ssm-params.sh ./staging.env /alosm/staging/app
```

Mỗi dòng `TÊN=giá trị` trở thành một tham số SecureString `/alosm/staging/app/TÊN`. Giá trị rỗng bị bỏ qua.

**Biến bắt buộc** (`deploy-staging.sh` dừng và nêu tên biến nếu thiếu):

| Biến | Giá trị |
|---|---|
| `DATABASE_URL`, `DATABASE_URL_MIGRATIONS` | Xem mục 5 |
| `QUOTE_SIGNING_KEY`, `FIELD_ENCRYPTION_KEY` | Chuỗi ngẫu nhiên từ 32 ký tự: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Từ LiveKit Cloud |
| `BLAZE_API_BASE_URL`, `BLAZE_API_TOKEN` | Từ Blaze |
| `GROQ_API_KEY` | Từ Groq |

**Nên có:**

| Biến | Giá trị |
|---|---|
| `APP_ENV` | `development`. Giá trị `production` hiện **cố ý bị chặn** bởi `production_readiness_errors()` cho đến khi hoàn tất gate PostgreSQL và nhiều instance |
| `CORS_ORIGINS` | `https://<tên miền của bạn>` (frontend và API cùng origin nên thực tế ít dùng) |
| `BLAZE_TTS_MODEL`, `BLAZE_SPEAKER_ID` | Từ Blaze |
| `GEOCODING_PROVIDER`, `ROUTING_PROVIDER` | `goong,gogoduk` và `goong`. Máy này không có Nominatim/OSRM nên đừng để mặc định |
| `GOONG_API_KEY`, `GOGODUK_API_KEY` | Từ nhà cung cấp |
| `BOOKING_CORE` | `core` (mặc định) |
| `LANGFUSE_ENABLED` và 2 khóa | Tùy chọn |

Token để máy EC2 kéo image từ GHCR (quyền `read:packages`):

```bash
aws ssm put-parameter --region ap-southeast-1 --name /alosm/staging/ghcr/token \
  --type SecureString --value "<GHCR_READ_TOKEN>" --overwrite
```

## 7. Cấu hình GitHub

**7.1. Vai trò IAM cho GitHub Actions (OIDC), không dùng access key dài hạn.**

Tạo identity provider `token.actions.githubusercontent.com` (audience `sts.amazonaws.com`) nếu tài khoản chưa có, rồi tạo vai trò
với trust policy giới hạn theo repo của bạn:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
      "StringLike":   { "token.actions.githubusercontent.com:sub": "repo:<ORG>/<REPO>:*" }
    }
  }]
}
```

Quyền của vai trò chỉ cần đủ để chạy lệnh trên **một** máy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ssm:SendCommand",
      "Resource": [
        "arn:aws:ec2:ap-southeast-1:<ACCOUNT_ID>:instance/<INSTANCE_ID>",
        "arn:aws:ssm:ap-southeast-1::document/AWS-RunShellScript"
      ]
    },
    { "Effect": "Allow", "Action": ["ssm:GetCommandInvocation"], "Resource": "*" }
  ]
}
```

**7.2. Sửa các giá trị đầu file** [`.github/workflows/deploy-staging.yml`](../.github/workflows/deploy-staging.yml):

| Biến | Giá trị |
|---|---|
| `AWS_REGION` | Vùng của máy |
| `AWS_ROLE_ARN` | ARN vai trò ở 7.1 |
| `EC2_INSTANCE_ID` | Instance ID ở mục 4 |
| `IMAGE_NAME` | `ghcr.io/<org>/<repo>` (chữ thường) |
| `PUBLIC_HOSTNAME` | Tên miền công khai |
| `GHCR_USERNAME` | Tài khoản GitHub sở hữu token đọc image |

**7.3. Secret và variable của repo:**

| Loại | Tên | Ý nghĩa |
|---|---|---|
| Secret | `GHCR_TOKEN` | Token có `write:packages` để đẩy image (workflow `ci.yml` truyền vào) |
| Variable | `VITE_GOONG_MAPTILES_KEY` | Key bản đồ **công khai**, giới hạn theo referrer (tên miền của bạn) trong dashboard Goong. Nó nằm trong bundle của trình duyệt nên đừng dùng key REST ở đây |

Workflow chạy trên runner `ubuntu-latest` do GitHub cung cấp, không cần đăng ký runner riêng. (Nhãn `[cohort3, self-hosted]` cũ
thuộc tổ chức khác; repo không có runner nào mang nhãn đó nên job nằm chờ cho tới khi GitHub tự hủy sau 24 giờ.)

## 8. Triển khai

Triển khai chạy khi `ci.yml` gọi `deploy-staging.yml` (sau khi các bước kiểm tra qua). Mỗi lần chạy:

1. Build và đẩy hai image lên GHCR: backend (`<sha>`, `development`) và web (`web-<sha>`, `web-development`).
2. Đăng nhập AWS bằng OIDC, gửi lệnh qua SSM tới máy: ghi file compose và script lên `/opt/alosm`, rồi chạy `deploy-staging.sh`.
3. `deploy-staging.sh` lấy cấu hình từ SSM, kéo image, chạy `alembic upgrade head`, khởi động stack và chờ `/health` của backend.

Lỗi migration dừng deploy trước khi đổi code, nên stack cũ vẫn chạy.

**Kiểm tra sau deploy** (thay tên miền của bạn):

```bash
curl https://<tên miền>/health
curl https://<tên miền>/ready
curl https://<tên miền>/api/v1/status      # livekit_configured phải là true
```

Mở `https://<tên miền>` bằng trình duyệt, đăng nhập và thử một cuộc gọi. Tạo tài khoản khách và tổng đài viên theo
[`docs/SETUP.md`](SETUP.md#8-tài-khoản-và-vai-trò); lệnh seed tổng đài viên chạy trong container:

```bash
docker compose -f /opt/alosm/docker-compose.staging.yml exec backend python -m scripts.seed_demo_operator
```

## 9. Vận hành

Vào máy bằng Session Manager (không cần mở cổng 22):

```bash
aws ssm start-session --region ap-southeast-1 --target <INSTANCE_ID>
```

| Việc | Lệnh (trên máy) |
|---|---|
| Xem trạng thái | `docker compose -f /opt/alosm/docker-compose.staging.yml ps` |
| Log worker (cuộc gọi voice) | `docker compose -f /opt/alosm/docker-compose.staging.yml logs -f --tail 200 voice-worker` |
| Log backend / Caddy | thay `voice-worker` bằng `backend` hoặc `web` |
| Khởi động lại một dịch vụ | `docker compose -f /opt/alosm/docker-compose.staging.yml restart voice-worker` |
| Dọn image cũ | `docker image prune -af --filter "until=168h"` |

**Rollback:** triển khai lại một commit cũ bằng cách chạy lại workflow ở commit đó, hoặc trên máy:

```bash
sudo -i
IMAGE_NAME=ghcr.io/<org>/<repo> IMAGE_TAG=<sha cũ> PUBLIC_HOSTNAME=<tên miền> GHCR_USERNAME=<user> \
  bash /opt/alosm/deploy-staging.sh
```

Lưu ý: rollback code **không** hoàn tác migration đã chạy. Hãy xem migration có tương thích ngược trước khi lùi.

**Đổi cấu hình** (ví dụ xoay key): cập nhật tham số trên SSM rồi chạy lại deploy; script ghi lại `.env.production` và tạo lại container.

## 10. Danh sách kiểm tra bảo mật

- [ ] Security group chỉ mở 80 và 443; không có 22; cổng 8000 và 8081 không mở.
- [ ] Không có access key AWS dài hạn trong GitHub; chỉ dùng vai trò OIDC giới hạn theo repo và theo một máy.
- [ ] Mọi bí mật nằm ở SSM (SecureString); `.env.production` trên máy có quyền `600`, thuộc root.
- [ ] Khóa LangSmith từng nằm trong lịch sử Git của repo đã được **thu hồi** trên LangSmith.
- [ ] Key `VITE_GOONG_MAPTILES_KEY` được giới hạn theo referrer. Không có biến `VITE_*` nào khác chứa key.
- [ ] Security group của RDS chỉ nhận cổng 5432 từ máy EC2; có sao lưu tự động.
- [ ] Token GHCR của EC2 chỉ có quyền đọc.
- [ ] Tài khoản mẫu (`seed_demo_operator`) đã đổi mật khẩu hoặc bị xóa trước khi mở cho người ngoài.

## 11. Giới hạn và việc chưa kiểm chứng

**Giới hạn thiết kế (một máy, một worker):**

- Hàng chờ tổng đài (SSE hub) và bộ giới hạn tốc độ chạy trong bộ nhớ của từng tiến trình, nên **chỉ chạy một instance backend**.
  Hub cũng không nhận yêu cầu chuyển tổng đài do worker tạo ra vì đó là hai tiến trình khác nhau; console tổng đài chỉ thấy mục mới khi
  SSE nối lại hoặc qua polling dự phòng khoảng 5 giây. Lỗi này đã biết và chưa sửa.
- Chưa có cân bằng tải hay tự mở rộng. Nhiều cuộc gọi đồng thời cần thêm worker và một cơ chế chia sẻ trạng thái, việc chưa làm.
- `APP_ENV=production` chưa được bật (xem mục 6).
- `pyproject.toml` còn các phụ thuộc có vẻ không thuộc runtime (ví dụ `aider-chat`, `celery`, `matplotlib`, cả `pytest` và `ruff`). Chưa kiểm tra việc dùng chúng;
  dọn bớt sẽ giảm thời gian build và kéo image.

**Chưa kiểm chứng ở môi trường thật:**

- Chưa có lần triển khai nào lên AWS với các file này; quyền IAM, SSM và OIDC ở trên chưa được thử.
- Healthcheck của `voice-worker` dựa trên việc worker ở chế độ `start` trả lời ở cổng 8081; cần xác nhận trên worker chạy thật.
- Chưa đo bộ nhớ, CPU và độ trễ trên `t3.small`; con số kích thước máy chỉ là đề xuất.
- Chưa kiểm tra luồng đầy đủ khách gọi, đặt xe, chuyển tổng đài trên máy này vì cần khóa dịch vụ thật.
