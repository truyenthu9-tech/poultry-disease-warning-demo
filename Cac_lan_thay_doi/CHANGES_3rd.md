# Các file đã sửa, đợt 3

Đường dẫn tính từ thư mục gốc dự án poultry-disease-warning. Giải nén file zip ngay trong thư mục gốc dự án để chép đè vào đúng vị trí. Bản này chỉ gồm các file của đợt 3. Sau khi chép, chạy `alembic upgrade head` để áp dụng migration mới `c4d8a1f7b9e2` (Docker Compose tự chạy lệnh này khi khởi động backend). Migration chỉ thêm cột và ràng buộc, dữ liệu đang có được giữ nguyên, ổ dịch cũ được coi là đã xác nhận.

## Vấn đề 1: giới hạn quyền xem và xác nhận cảnh báo theo người dùng, trang trại

| Việc đã làm | File |
| --- | --- |
| Thêm khái niệm trang trại thuộc về tài khoản: cột `farms.owner_user_id` | `backend/app/models/farm.py`, `backend/alembic/versions/c4d8a1f7b9e2_farm_owner_outbreak_source.py` MỚI |
| Liệt kê, xem chi tiết, xác nhận cảnh báo chỉ cho phép với cảnh báo của trang trại thuộc tài khoản mình. Admin và cán bộ thú y thấy tất cả. Cảnh báo của trang trại khác trả 404 | `backend/app/api/v1/endpoints/alerts.py` |
| Gán chủ trại bằng email tài khoản khi tạo hoặc sửa trang trại, thêm lọc `mine=true` | `backend/app/schemas/farm.py`, `backend/app/api/v1/endpoints/farms.py` |
| Chủ trại thấy thông tin liên hệ của trang trại mình, tài khoản sở hữu chỉ nhân viên thấy | `backend/app/api/privacy.py` |
| Dữ liệu mẫu gán trang trại "Trại gà Đông Anh" cho tài khoản người dùng mẫu | `backend/app/db/seed_data.py` |
| Giao diện: báo người dùng thường chỉ thấy cảnh báo của mình, ô nhập email tài khoản chủ trại | `frontend/src/pages/Alerts.jsx`, `frontend/src/App.jsx`, `frontend/src/pages/Farms.jsx` |
| Test mới cho phân quyền theo trang trại | `backend/tests/test_alert_access.py` MỚI |

## Vấn đề 2: cơ sở của cảnh báo và crawler

| Việc đã làm | File |
| --- | --- |
| Mức nguy cơ xét thêm mức độ ổ dịch (chỉ nâng, không hạ), ghi lại cơ sở đánh giá, thêm câu lưu ý cảnh báo chỉ mang tính tham khảo | `backend/app/services/risk_service.py` MỚI, `backend/app/services/alert_service.py` |
| Lưu cơ sở đánh giá trong cảnh báo (`risk_basis`) | `backend/app/models/alert.py`, `backend/app/schemas/alert.py` |
| Ổ dịch có nguồn gốc và trạng thái xác nhận. Cán bộ nhập tay là đã xác nhận. Ổ dịch chưa xác nhận không tạo được cảnh báo (API trả 409) | `backend/app/models/outbreak.py`, `backend/app/schemas/outbreak.py`, `backend/app/api/v1/endpoints/outbreaks.py`, `backend/app/api/v1/endpoints/alerts.py` |
| Thêm API xác nhận ổ dịch `POST /outbreaks/{id}/verify` và nhập từ nguồn `POST /outbreaks/import` | `backend/app/api/v1/endpoints/outbreaks.py` |
| Viết lại crawler: đọc nguồn JSON do người vận hành cấu hình, kiểm tra từng bản ghi, bỏ qua trùng, nhập vào ở trạng thái chưa xác nhận, không tự tạo cảnh báo. Chưa cấu hình nguồn thì không làm gì | `backend/app/services/crawler_service.py` |
| Cấu hình nguồn dữ liệu và chu kỳ nhập tự động (mặc định tắt) | `backend/app/core/config.py`, `backend/app/main.py`, `.env.example`, `docker-compose.yml` |
| Email cảnh báo ghi cơ sở đánh giá và lưu ý chỉ mang tính tham khảo | `backend/app/services/notification_service.py` |
| Giao diện: hiện cơ sở đánh giá và lưu ý trên thẻ cảnh báo, cột Nguồn và Xác nhận, nút Xác nhận và Nhập từ nguồn dữ liệu | `frontend/src/components/AlertCard.jsx`, `frontend/src/pages/Outbreaks.jsx`, `frontend/src/services/outbreakService.js`, `frontend/src/utils/labels.js` |
| Test mới cho mức nguy cơ, đọc nguồn dữ liệu, nhập, xác nhận | `backend/tests/test_risk_and_import.py` MỚI |

## Tài liệu và test cũ

| Việc đã làm | File |
| --- | --- |
| Cập nhật phân quyền, cách dùng, API, biến môi trường, thêm mục nguồn dữ liệu và giới hạn của hệ thống cảnh báo | `README.md` |
| Cập nhật revision head của migration | `backend/tests/test_migrations.py` |

## Chưa kiểm chứng

- Chưa chạy test và chưa chạy ứng dụng với PostgreSQL và PostGIS. Môi trường soạn thảo không có database và không cài được thư viện. Đã kiểm tra: cú pháp mọi file Python và JSX, các import trỏ đúng tên, logic `risk_service.py` bằng script riêng. Hãy chạy `pytest tests/test_alert_access.py tests/test_risk_and_import.py tests/test_security.py` trước khi dùng.
- Chưa nối với nguồn dữ liệu dịch bệnh thật nào. Cần người vận hành chọn nguồn tin cậy và đặt `OUTBREAK_FEED_URLS`.
- Các ngưỡng khoảng cách 1, 3, 5 km và quy tắc nâng mức theo mức độ ổ dịch là giá trị mặc định, cần cơ quan thú y có thẩm quyền rà soát.
- `backend/tests/test_alerts.py` và các test cũ khác vẫn viết theo model cũ (xem README). `test_alerts.py` còn giả định mức nguy cơ chỉ theo khoảng cách, chưa sửa trong đợt này.
