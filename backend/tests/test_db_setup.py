"""Test init_db (SPEC mục 2) và seed data (SPEC mục 8) trên database test."""
import pytest
from sqlalchemy import func, select, text

from app.core.security import verify_password
from app.db import seed_data
from app.db.init_db import init_db
from app.db.seed_data import FARMS, OUTBREAKS, USERS, seed
from app.models.alert import Alert
from app.models.enums import OutbreakStatus, UserRole
from app.models.farm import Farm
from app.models.outbreak import Outbreak
from app.models.user import User
from app.schemas.farm import FarmCreate
from app.services.alert_service import compute_risk_level
from app.services.spatial_service import find_farms_within_radius
from app.utils.geo import geometry_to_location


async def count(session, model):
    return (await session.execute(select(func.count()).select_from(model))).scalar_one()


class TestInitDb:
    async def test_creates_postgis_extension_and_is_idempotent(self, engine, monkeypatch):
        monkeypatch.setattr("app.db.init_db.engine", engine)
        await init_db()
        await init_db()  # chạy lần hai không lỗi (IF NOT EXISTS)
        async with engine.connect() as conn:
            name = (await conn.execute(text("SELECT extname FROM pg_extension WHERE extname='postgis'"))).scalar()
        assert name == "postgis"


class TestSeedStaticData:
    """Kiểm tra dữ liệu mẫu khai báo trong code (không cần DB)."""

    def test_counts_match_spec(self):
        assert len(FARMS) == 5 and len(OUTBREAKS) == 3

    def test_farm_names_and_provinces_match_spec(self):
        assert [f["district"] for f in FARMS] == ["Đông Anh", "Sóc Sơn", "Gia Lâm", "Văn Giang", "Yên Phong"]
        assert sorted({f["province"] for f in FARMS}) == ["Bắc Ninh", "Hà Nội", "Hưng Yên"]
        assert sum(f["province"] == "Hà Nội" for f in FARMS) == 3

    def test_outbreaks_cover_all_statuses(self):
        assert {o["status"] for o in OUTBREAKS} == set(OutbreakStatus)

    def test_names_are_unique_keys_for_idempotency(self):
        assert len({f["name"] for f in FARMS}) == len(FARMS)
        assert len({(o["virus_type"], o["province"], o["district"]) for o in OUTBREAKS}) == len(OUTBREAKS)

    def test_every_seed_farm_passes_api_validation(self):
        for f in FARMS:
            FarmCreate(
                name=f["name"], owner_name=f["owner_name"], phone=f["phone"], province=f["province"],
                district=f["district"], poultry_type=f["poultry_type"], capacity=f["capacity"],
                location={"latitude": f["lat"], "longitude": f["lon"]},
            )

    def test_seed_coordinates_are_in_northern_vietnam(self):
        for item in FARMS + OUTBREAKS:
            assert 20.0 <= item["lat"] <= 22.0 and 105.0 <= item["lon"] <= 106.5

    def test_module_is_runnable_with_python_dash_m(self):
        assert callable(seed_data.main)


class TestSeedInDatabase:
    async def test_seed_inserts_expected_rows(self, db_session):
        await seed(db_session)
        assert await count(db_session, Farm) == 5
        assert await count(db_session, Outbreak) == 3
        assert await count(db_session, User) == len(USERS)

    async def test_seed_is_idempotent(self, db_session):
        await seed(db_session)
        await seed(db_session)
        await seed(db_session)
        assert (await count(db_session, Farm), await count(db_session, Outbreak), await count(db_session, User)) == (5, 3, len(USERS))

    async def test_seed_does_not_overwrite_existing_rows(self, db_session):
        await seed(db_session)
        farm = (await db_session.execute(select(Farm).where(Farm.name == FARMS[0]["name"]))).scalar_one()
        farm.capacity = 123
        await db_session.commit()
        await seed(db_session)
        await db_session.refresh(farm)
        assert farm.capacity == 123

    async def test_seeded_statuses(self, db_session):
        await seed(db_session)
        statuses = (await db_session.execute(select(Outbreak.status))).scalars().all()
        assert sorted(s.value for s in statuses) == ["active", "closed", "contained"]

    async def test_seeded_coordinates_use_lon_lat_order(self, db_session):
        await seed(db_session)
        farm = (await db_session.execute(select(Farm).where(Farm.name == "Trại gà Đông Anh"))).scalar_one()
        assert geometry_to_location(farm.location) == {"latitude": 21.1370, "longitude": 105.8480}

    async def test_seed_users_can_authenticate(self, db_session):
        await seed(db_session)
        for email, _name, password, role in USERS:
            user = (await db_session.execute(select(User).where(User.email == email))).scalar_one()
            assert user.role == role and user.password != password
            assert verify_password(password, user.password)

    async def test_seed_contains_an_admin(self, db_session):
        await seed(db_session)
        roles = (await db_session.execute(select(User.role))).scalars().all()
        assert UserRole.ADMIN in roles

    async def test_seed_admin_can_log_in_through_api(self, client, db_session):
        await seed(db_session)
        email, _n, password, _r = next(u for u in USERS if u[3] == UserRole.ADMIN)
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200 and r.json()["user"]["role"] == "admin"

    async def test_seed_phone_numbers_are_valid_vietnamese_format(self, db_session):
        await seed(db_session)
        phones = (await db_session.execute(select(Farm.phone))).scalars().all()
        assert all(p.startswith("0") and len(p) == 10 and p.isdigit() for p in phones)


class TestSeedMakesAlertsMeaningful:
    """SPEC mục 8: ít nhất một trại trong 5 km của ổ dịch ACTIVE và ít nhất một trại ngoài."""

    async def _active_outbreak(self, db_session):
        await seed(db_session)
        return (await db_session.execute(select(Outbreak).where(Outbreak.status == OutbreakStatus.ACTIVE))).scalar_one()

    async def test_some_farms_inside_and_some_outside_active_outbreak(self, db_session):
        outbreak = await self._active_outbreak(db_session)
        loc = geometry_to_location(outbreak.location)
        inside = await find_farms_within_radius(db_session, loc["latitude"], loc["longitude"], 5.0)
        assert 1 <= len(inside) < 5
        assert "Trại gà Đông Anh" in [f.name for f, _ in inside]

    async def test_generate_alerts_for_seeded_active_outbreak(self, client, db_session):
        outbreak = await self._active_outbreak(db_session)
        r = await client.post(f"/api/v1/alerts/outbreaks/{outbreak.id}/generate")
        assert r.status_code == 201
        alerts = r.json()
        assert len(alerts) == 1
        assert alerts[0]["distance_km"] == pytest.approx(3.65, abs=0.05)
        assert alerts[0]["risk_level"] == compute_risk_level(alerts[0]["distance_km"]).value == "medium"
        assert alerts[0]["status"] == "sent"

    @pytest.mark.parametrize("status", [OutbreakStatus.CONTAINED, OutbreakStatus.CLOSED])
    async def test_no_alerts_for_seeded_inactive_outbreaks(self, client, db_session, status):
        await seed(db_session)
        outbreak = (await db_session.execute(select(Outbreak).where(Outbreak.status == status))).scalar_one()
        r = await client.post(f"/api/v1/alerts/outbreaks/{outbreak.id}/generate")
        assert r.status_code == 201 and r.json() == []
        assert await count(db_session, Alert) == 0
