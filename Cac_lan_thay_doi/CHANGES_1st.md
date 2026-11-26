# Các file đã sửa

Đường dẫn tính từ thư mục gốc dự án poultry-disease-warning. Giải nén file zip rồi chép đè vào đúng vị trí tương ứng. Sau khi chép xong, vào thư mục frontend chạy `npm install` để cài Leaflet.

## Bản đồ và lỗi đăng nhập, đăng ký ở frontend

| File | Việc đã làm |
| --- | --- |
| frontend/src/components/MapView.jsx | MỚI. Component bản đồ Leaflet: chấm xanh là trang trại, chấm đỏ cùng vòng tròn bán kính là ổ dịch, có popup chi tiết và chọn tọa độ bằng cách bấm lên bản đồ |
| frontend/src/pages/MapPage.jsx | MỚI. Trang Bản đồ, có ô bật tắt trang trại và ổ dịch |
| frontend/src/components/Navbar.jsx | Sau khi đăng nhập ẩn Đăng nhập và Đăng ký, chỉ hiện các trang chức năng, tên người dùng và Đăng xuất. Thêm mục Bản đồ |
| frontend/src/App.jsx | Đã đăng nhập thì không vào lại trang đăng nhập hay đăng ký, tải lại trang vẫn ở Tổng quan. Thêm route map |
| frontend/src/pages/Farms.jsx | Thêm ô Email nhận cảnh báo, cột Email trong bảng, bản đồ chọn vị trí trong form |
| frontend/src/pages/Outbreaks.jsx | Thêm bản đồ chọn vị trí trong form và bản đồ tổng hợp ổ dịch phía trên bảng |
| frontend/src/App.css | Thêm style cho bản đồ, chú thích và tên người dùng |
| frontend/package.json | Thêm leaflet 1.9.4 và react-leaflet 4.2.1 |
| frontend/package-lock.json | Cập nhật theo hai gói trên |

## Email ở backend

| File | Việc đã làm |
| --- | --- |
| backend/app/services/notification_service.py | Viết EmailNotifier gửi qua SMTP, CompositeNotifier gộp nhiều kênh, hàm get_default_notifier. Trang trại không có email thì bỏ qua, lỗi SMTP thì cảnh báo được đánh dấu Gửi lỗi |
| backend/app/services/alert_service.py | Dùng get_default_notifier thay cho ConsoleNotifier cố định |
| backend/app/core/config.py | Thêm các biến EMAIL_ENABLED và SMTP_* |
| .env.example | Thêm mẫu cấu hình email |
| docker-compose.yml | Truyền các biến email vào container backend |

## Test và tài liệu

| File | Việc đã làm |
| --- | --- |
| backend/tests/conftest.py | Viết lại cho khớp code async hiện tại, xem phần giải thích trong câu trả lời |
| README.md | Viết lại theo đúng dự án thực tế |
