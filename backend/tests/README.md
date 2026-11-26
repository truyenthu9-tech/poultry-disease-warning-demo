# Test backend

Vị trí: `backend/tests/`. Chạy từ thư mục `backend/`.

## Chạy

```bash
# Cần PostgreSQL + PostGIS (vd: docker compose up -d db từ thư mục gốc dự án)
pytest                          # toàn bộ
pytest -m "not db"              # chỉ test thuần Python, không cần database
pytest tests/test_alerts.py -v  # một file
pytest --cov=app --cov-report=term-missing
```

Database test là DB riêng: `TEST_DATABASE_URL` (nếu không đặt thì lấy `DATABASE_URL` + hậu tố `_test`).
conftest tự tạo database nếu chưa có, dựng lại schema từ model và xoá sạch dữ liệu trước mỗi test.
Từ chối chạy nếu `TEST_DATABASE_URL` trùng `DATABASE_URL`.
Không kết nối được PostgreSQL -> test cần DB bị SKIP kèm lý do; đặt `REQUIRE_DB=1` để thành lỗi (CI).

Trong Docker: `docker compose exec backend pytest`.

## Các file

| File | Nội dung | Cần DB |
|---|---|---|
| `conftest.py` | engine/session/client, factory `make_farm/make_outbreak/make_alert/make_user` | - |
| `helpers.py` | payload mẫu, `point_at`/`offset_km` (dựng toạ độ cách tâm N km), `haversine_km` | - |
| `test_geo_utils.py` | `location_to_geometry` / `geometry_to_location`, thứ tự lon/lat, không tự tạo WKT ngoài `utils/geo.py` | không |
| `test_config.py` | Settings, CORS, `.env.example`, `docker-compose.yml` | không |
| `test_security.py` | băm mật khẩu, JWT | không |
| `test_schemas.py` | Pydantic schemas, phone VN, ORM -> JSON location | không |
| `test_notification_service.py` | `Notifier`, `ConsoleNotifier` | không |
| `test_main.py` | health, OpenAPI, danh sách route, CORS, lifespan | không |
| `test_farms.py` | CRUD, lọc, phân trang, validate, cascade | có |
| `test_outbreaks.py` | CRUD, lọc, phân trang, validate, cascade | có |
| `test_spatial.py` | ST_DWithin/ST_Distance trên geography, `/geo/farms/around`, `nearby-farms` | có |
| `test_alerts.py` | ngưỡng risk, ràng buộc DB, `alert_service`, `/alerts/*`, luồng đầu-cuối | có |
| `test_auth.py` | register, login, `/me`, chặn leo thang quyền | có |
| `test_db_setup.py` | `init_db`, seed idempotent, seed -> cảnh báo có ý nghĩa | có |
| `test_migrations.py` | alembic upgrade/downgrade trên DB tạm (`@pytest.mark.migration`) | một phần |
