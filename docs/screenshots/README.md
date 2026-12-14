# Ảnh màn hình frontend ViOla

16 ảnh chụp thật từ `web` đang chạy (`npm run dev`, `VITE_API_MODE=fake`), Chrome
1440×900 @2x, locale `vi-VN`. Toàn bộ dữ liệu trong ảnh sinh ra bằng cách bấm qua UI thật:
đăng nhập OTP → gọi → chuẩn hoá & xác nhận địa chỉ → đặt xe → chuyển tổng đài → chốt đơn thủ
công → xem nhật ký.

## 8 màn theo wireframe

| Ảnh | Màn | Trạng thái |
|---|---|---|
| `man-01-landing.png` | 1 | Landing, chọn vai trò |
| `man-02-dang-nhap-khach-hang.png` | 2 | Tab khách hàng, nhập SĐT |
| `man-02b-dang-nhap-tong-dai.png` | 2 | Tab tổng đài viên |
| `man-02c-dang-nhap-nhap-otp.png` | 2 | Đã gửi OTP, đang nhập mã |
| `man-03-trang-chu-khach-hang.png` | 3 | Trang chủ khách, chưa có chuyến |
| `man-03b-trang-chu-co-chuyen-di.png` | 3 | Trang chủ khách, đã có chuyến vừa đặt |
| `man-04-cuoc-goi-vua-ket-noi.png` | 4 | Cuộc gọi vừa kết nối, ViOla chào |
| `man-04b-cuoc-goi-dia-chi-mo-ho.png` | 4 | Điểm đón đã chuẩn hoá, điểm đến còn 2 ứng viên |
| `man-04c-cuoc-goi-san-sang-dat-xe.png` | 4 | Hai địa chỉ đã xác nhận, có báo giá, mở nút đặt xe |
| `man-04d-cuoc-goi-chuyen-tong-dai.png` | 4 | Khách yêu cầu gặp người thật → HANDOFF_PENDING |
| `man-05-dat-xe-thanh-cong.png` | 5 | Đặt xe thành công, chi tiết chuyến |
| `man-06-hang-cho-tong-dai.png` | 6 | Hàng chờ HITL, 1 cuộc đang chờ |
| `man-07-tiep-nhan-cuoc-goi.png` | 7 | Vừa tiếp nhận: tóm tắt, transcript, slot chờ xác nhận |
| `man-07b-tiep-nhan-du-dieu-kien-dat-xe.png` | 7 | Đã chọn & tick xác nhận cả hai địa chỉ, mở nút đặt xe |
| `man-08-lich-su-cuoc-goi.png` | 8 | Lịch sử cuộc gọi + bộ lọc |
| `man-08b-lich-su-chi-tiet-transcript.png` | 8 | Chi tiết một cuộc gọi, transcript đã ẩn PII |

## Lưu ý khi đọc ảnh

- Chrome headless không có giọng nói `vi-VN`, nên khi chụp `speechSynthesis` được thay bằng
  bản mô phỏng phát xong sau 120 ms. Máy trạng thái hội thoại và đường barge-in vẫn là code
  thật; chỉ thời lượng phát tiếng là giả.
- Micro dùng thiết bị giả của Chrome (`--use-fake-device-for-media-stream`), nên nhãn
  "Đã dừng lời thoại để nghe anh/chị nói" có thể xuất hiện — đó là barge-in thật kích hoạt bởi
  tín hiệu giả.
- Ở `man-07*`, thanh "Đang tiếp nhận" đáng lẽ nền tối chữ trắng nhưng hiện ra trắng-trên-trắng:
  `Card` đã có `bg-surface`, class `bg-ink` truyền thêm vào không thắng vì `.bg-surface` nằm sau
  `.bg-ink` trong CSS sinh ra. Ảnh phản ánh đúng hiện trạng, chưa sửa.
