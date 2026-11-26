# Các file đã sửa

Đường dẫn tính từ thư mục gốc dự án poultry-disease-warning. Giải nén rồi chép đè vào đúng vị trí. Bản này gộp cả hai đợt sửa nên chép đè toàn bộ là đủ. Sau khi chép, vào thư mục frontend chạy `npm install`, và điền `JWT_SECRET_KEY` trong `.env` trước khi chạy Docker Compose.

## Đợt 2: xử lý 4 rủi ro bảo mật

| Rủi ro | Cách xử lý | File |
| --- | --- | --- |
| API không cần đăng nhập | Mọi router trang trại, ổ dịch, cảnh báo, geo đều bắt buộc đăng nhập. Thao tác ghi và tạo cảnh báo cần vai trò admin hoặc vet_officer | `backend/app/api/deps.py`, `backend/app/api/v1/api.py`, `backend/app/api/v1/endpoints/farms.py`, `outbreaks.py`, `alerts.py`, `geo_farms.py` |
| Đăng ký tự chọn admin | Bỏ trường role khỏi đăng ký, gửi role bị từ chối 422. Thêm API cho admin xem tài khoản và đổi vai trò, không tự đổi vai trò mình | `backend/app/schemas/user.py`, `backend/app/api/v1/endpoints/auth.py` |
| Lộ thông tin cá nhân trang trại | Người dùng thường không thấy chủ trại, điện thoại, email, địa chỉ. Lọc ở backend cho cả danh sách, chi tiết, nearby-farms và geo | `backend/app/api/privacy.py` MỚI, `backend/app/schemas/farm.py` |
| Cấu hình mặc định yếu | Bỏ khóa JWT cố định, production bắt buộc khóa từ 32 ký tự, dev tự sinh khóa ngẫu nhiên. Seed không còn mật khẩu cố định. Health check kiểm tra DB và trả 503 khi lỗi. README không còn công bố mật khẩu | `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/db/seed_data.py`, `.env.example`, `docker-compose.yml`, `README.md` |
| Giao diện theo quyền | Ẩn nút thêm, xóa, tạo cảnh báo với người dùng thường, hiện dấu gạch ở trường bị ẩn | `frontend/src/App.jsx`, `frontend/src/pages/Farms.jsx`, `frontend/src/pages/Outbreaks.jsx`, `frontend/src/components/MapView.jsx` |
| Test mới | 7 test cho phân quyền, đăng ký, ẩn thông tin, đổi vai trò, health | `backend/tests/test_security.py` MỚI |

## Đợt 1: bản đồ, đăng nhập, Email, conftest, README

| File | Việc đã làm |
| --- | --- |
| `frontend/src/components/MapView.jsx` | MỚI. Component bản đồ Leaflet |
| `frontend/src/pages/MapPage.jsx` | MỚI. Trang Bản đồ |
| `frontend/src/components/Navbar.jsx` | Sau đăng nhập ẩn Đăng nhập và Đăng ký |
| `frontend/src/App.jsx` | Chặn vào lại trang đăng nhập, thêm route bản đồ |
| `frontend/src/pages/Farms.jsx`, `Outbreaks.jsx` | Ô email, bản đồ chọn vị trí |
| `frontend/src/App.css` | Style bản đồ |
| `frontend/package.json`, `package-lock.json` | Thêm leaflet, react-leaflet |
| `backend/app/services/notification_service.py` | EmailNotifier SMTP và CompositeNotifier |
| `backend/app/services/alert_service.py` | Dùng notifier mặc định |
| `backend/tests/conftest.py` | Viết lại cho khớp code async hiện tại |
