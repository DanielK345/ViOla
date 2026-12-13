# Migrations

Chuỗi Alembic tuyến tính, đánh số theo thứ tự, tên file trùng revision id (tối đa 32 ký tự):

| # | Revision | Nội dung |
|---|---|---|
| 0001 | `0001_initial` | users, auth, ride_sessions, bookings, trips, handoffs, calls |
| 0002 | `0002_handoff_operations` | trường vận hành của handoff |
| 0003 | `0003_durable_persistence` | lưu bền, báo giá có chữ ký, idempotency, outbox |
| 0004 | `0004_maps_places_routes` | places, route_snapshots |
| 0005 | `0005_livekit_voice_state` | trạng thái bền của voice agent |
| 0006 | `0006_route_quotes` | gắn báo giá với route snapshot |
| 0007 | `0007_livekit_handoff_room` | phòng LiveKit và ngữ cảnh handoff |
| 0008 | `0008_viola_alignment` | luật ghế, giờ đón, lịch sử cuộc gọi, transcript, voice_calls (theo ViOla 006–011) |
| 0009 | `0009_runtime_settings` | cấu hình runtime và audit |

Chạy bằng URL trực tiếp (`DATABASE_URL_MIGRATIONS`), không qua Supabase transaction pooler.

## Database đã chạy chuỗi cũ

`migrations/env.py` tự đổi id trong `alembic_version` (xem `src/backend/db/legacy_revisions.py`):

| Id cũ | Id mới |
|---|---|
| `9e9b6f420a9a` | `0003_durable_persistence` |
| `acc88dbc1e83` | `0006_route_quotes` |
| `0006_livekit_handoff_context` | `0007_livekit_handoff_room` |
| `0011_voice_call_metadata` | `0009_runtime_settings` |

Các id trung gian đã bị gộp (`fc877ccd583a`, `0007_handoff_seat_rules`, `0008_runtime_settings`,
`0009_scheduled_booking_schedule`, `0010_call_resolution_records`) không đổi được an toàn:
`alembic` dừng và nói rõ. Các id đó chưa từng được phát hành ngoài nhánh phát triển; tạo lại database dev
hoặc nâng bằng bản cũ trước.

## So với ViOla

ViOla dùng SQL thuần `001`–`011` với schema riêng (`users` tách `customers/drivers/operators/admins`).
P-160 giữ schema của mình và chỉ có dữ liệu mà các tính năng chung cần:

| ViOla | P-160 |
|---|---|
| `006` `trips.schedule_json` | `bookings.schedule_json` (0008) |
| `007` `handoff_events.outcome_json` | `handoffs.outcome_json` (0008) |
| `008`, `009` `resolution_reason/note`, `handled_by` | `calls`, `handoffs` (0008), thêm `BOOKED/ANSWERED/ESCALATED` cũ |
| `010` `customer_left_at` | `handoffs.customer_left_at` (0008) |
| `011` `voice_calls` | `voice_calls` (0008, trạng thái rộng hơn) |
| `call_transcripts` | `call_transcripts` (0008) |

Chưa có: `003` quản lý người dùng (bảng `drivers`, `admins`, `availability`, `shift_status`, `phone_blind_idx`)
và `004` quan hệ `calls/trips` với người dùng (`customer_user_id`, `driver_user_id`). Cần khi làm trang quản trị người dùng.
