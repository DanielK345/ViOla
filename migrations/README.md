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
| 0008 | `0008_ops_alignment` | luật ghế, giờ đón, lịch sử cuộc gọi, transcript, voice_calls |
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
| `0008_viola_alignment` | `0008_ops_alignment` |

Các id trung gian đã bị gộp (`fc877ccd583a`, `0007_handoff_seat_rules`, `0008_runtime_settings`,
`0009_scheduled_booking_schedule`, `0010_call_resolution_records`) không đổi được an toàn:
`alembic` dừng và nói rõ. Các id đó chưa từng được phát hành ngoài nhánh phát triển; tạo lại database dev
hoặc nâng bằng bản cũ trước.
