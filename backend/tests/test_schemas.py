"""Test Pydantic schemas (SPEC mục 5). Không cần database."""
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models.alert import Alert
from app.models.enums import (
    AlertStatus,
    OutbreakStatus,
    PoultryType,
    RiskLevel,
    Severity,
    UserRole,
)
from app.models.farm import Farm
from app.models.outbreak import Outbreak
from app.models.user import User
from app.schemas import (
    AlertCreate,
    AlertResponse,
    AlertUpdate,
    FarmCreate,
    FarmResponse,
    FarmUpdate,
    Location,
    OutbreakCreate,
    OutbreakResponse,
    OutbreakUpdate,
    Page,
    PaginationParams,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from app.utils.geo import location_to_geometry

LOC = {"latitude": 21.0, "longitude": 105.8}
NOW = datetime(2026, 11, 18, 8, 0, tzinfo=timezone.utc)


def farm_kwargs(**kw):
    base = dict(name="Trại A", owner_name="Anh B", phone="0912345678", province="Hà Nội", location=LOC)
    base.update(kw)
    return base


def outbreak_kwargs(**kw):
    base = dict(virus_type="H5N1", province="Hà Nội", location=LOC)
    base.update(kw)
    return base


class TestLocation:
    @pytest.mark.parametrize("lat, lon", [(0, 0), (90, 180), (-90, -180), (21.03, 105.85)])
    def test_valid(self, lat, lon):
        loc = Location(latitude=lat, longitude=lon)
        assert (loc.latitude, loc.longitude) == (lat, lon)

    @pytest.mark.parametrize("lat, lon", [(90.1, 0), (-90.1, 0), (0, 180.1), (0, -180.1)])
    def test_out_of_range(self, lat, lon):
        with pytest.raises(ValidationError):
            Location(latitude=lat, longitude=lon)

    def test_both_fields_required(self):
        with pytest.raises(ValidationError):
            Location(latitude=1)
        with pytest.raises(ValidationError):
            Location(longitude=1)

    def test_non_numeric_rejected(self):
        with pytest.raises(ValidationError):
            Location(latitude="abc", longitude=1)


class TestFarmCreate:
    def test_minimal_valid_gets_defaults(self):
        farm = FarmCreate(**farm_kwargs())
        assert farm.poultry_type == PoultryType.CHICKEN
        assert farm.capacity == 0
        assert farm.is_active is True
        assert farm.email is None and farm.district is None and farm.address is None

    @pytest.mark.parametrize("phone", ["0912345678", "+84912345678", "0243123456"])
    def test_valid_vietnamese_phones(self, phone):
        assert FarmCreate(**farm_kwargs(phone=phone)).phone == phone

    @pytest.mark.parametrize(
        "phone",
        ["912345678", "091234567", "09123456789", "+8491234567", "+840912345678",
         "84912345678", "0912 345 678", "09123456ab", ""],
    )
    def test_invalid_phones(self, phone):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(phone=phone))

    @pytest.mark.parametrize("email", ["abc", "a@", "@b.com", "a b@c.com"])
    def test_invalid_email(self, email):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(email=email))

    def test_valid_email(self):
        assert FarmCreate(**farm_kwargs(email="chu@example.com")).email == "chu@example.com"

    @pytest.mark.parametrize("field", ["name", "owner_name", "phone", "province", "location"])
    def test_required_fields(self, field):
        data = farm_kwargs()
        data.pop(field)
        with pytest.raises(ValidationError):
            FarmCreate(**data)

    def test_empty_name_rejected(self):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(name=""))

    def test_name_length_limit(self):
        assert FarmCreate(**farm_kwargs(name="a" * 255))
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(name="a" * 256))

    def test_negative_capacity_rejected_zero_allowed(self):
        assert FarmCreate(**farm_kwargs(capacity=0)).capacity == 0
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(capacity=-1))

    def test_unknown_poultry_type_rejected(self):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(poultry_type="pigeon"))

    @pytest.mark.parametrize("ptype", list(PoultryType))
    def test_all_poultry_types_accepted(self, ptype):
        assert FarmCreate(**farm_kwargs(poultry_type=ptype.value)).poultry_type == ptype

    def test_extra_fields_forbidden(self):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(farm_type="broiler"))

    def test_location_out_of_range_rejected(self):
        with pytest.raises(ValidationError):
            FarmCreate(**farm_kwargs(location={"latitude": 91, "longitude": 0}))


class TestFarmUpdate:
    def test_all_fields_optional(self):
        assert FarmUpdate().model_dump(exclude_unset=True) == {}

    def test_partial_update_only_sets_given_fields(self):
        upd = FarmUpdate(name="Mới", capacity=5)
        assert upd.model_dump(exclude_unset=True) == {"name": "Mới", "capacity": 5}

    def test_validation_still_applies(self):
        with pytest.raises(ValidationError):
            FarmUpdate(phone="123")
        with pytest.raises(ValidationError):
            FarmUpdate(capacity=-5)
        with pytest.raises(ValidationError):
            FarmUpdate(location={"latitude": 100, "longitude": 0})

    def test_extra_fields_forbidden(self):
        with pytest.raises(ValidationError):
            FarmUpdate(id=str(uuid.uuid4()))


class TestOutbreakCreate:
    def test_defaults(self):
        o = OutbreakCreate(**outbreak_kwargs())
        assert o.status == OutbreakStatus.ACTIVE
        assert o.severity == Severity.MEDIUM
        assert o.cases_count == 0
        assert o.radius_km is None and o.reported_date is None

    @pytest.mark.parametrize("radius", [0, -1, 500.01, 1000])
    def test_invalid_radius(self, radius):
        with pytest.raises(ValidationError):
            OutbreakCreate(**outbreak_kwargs(radius_km=radius))

    @pytest.mark.parametrize("radius", [0.001, 5, 500])
    def test_valid_radius(self, radius):
        assert OutbreakCreate(**outbreak_kwargs(radius_km=radius)).radius_km == radius

    def test_negative_cases_rejected(self):
        with pytest.raises(ValidationError):
            OutbreakCreate(**outbreak_kwargs(cases_count=-1))

    @pytest.mark.parametrize("field, value", [("status", "unknown"), ("severity", "extreme")])
    def test_invalid_enum_values(self, field, value):
        with pytest.raises(ValidationError):
            OutbreakCreate(**outbreak_kwargs(**{field: value}))

    @pytest.mark.parametrize("field", ["virus_type", "province", "location"])
    def test_required_fields(self, field):
        data = outbreak_kwargs()
        data.pop(field)
        with pytest.raises(ValidationError):
            OutbreakCreate(**data)

    def test_empty_virus_type_rejected(self):
        with pytest.raises(ValidationError):
            OutbreakCreate(**outbreak_kwargs(virus_type=""))

    def test_extra_fields_forbidden(self):
        with pytest.raises(ValidationError):
            OutbreakCreate(**outbreak_kwargs(disease="newcastle"))

    def test_reported_date_is_parsed(self):
        o = OutbreakCreate(**outbreak_kwargs(reported_date="2026-03-01T08:00:00+07:00"))
        assert o.reported_date == datetime(2026, 3, 1, 1, 0, tzinfo=timezone.utc)


class TestOutbreakUpdate:
    def test_all_optional(self):
        assert OutbreakUpdate().model_dump(exclude_unset=True) == {}

    def test_validation_applies(self):
        with pytest.raises(ValidationError):
            OutbreakUpdate(radius_km=0)
        with pytest.raises(ValidationError):
            OutbreakUpdate(cases_count=-1)
        with pytest.raises(ValidationError):
            OutbreakUpdate(status="nope")


class TestAlertSchemas:
    def test_create_defaults(self):
        a = AlertCreate(outbreak_id=uuid.uuid4(), farm_id=uuid.uuid4(), message="Cảnh báo")
        assert a.risk_level == RiskLevel.MEDIUM

    def test_message_min_length(self):
        ids = dict(outbreak_id=uuid.uuid4(), farm_id=uuid.uuid4())
        assert AlertCreate(**ids, message="ab")
        with pytest.raises(ValidationError):
            AlertCreate(**ids, message="x")

    @pytest.mark.parametrize("bad", ["abc", "", 123])
    def test_ids_must_be_uuid(self, bad):
        with pytest.raises(ValidationError):
            AlertCreate(outbreak_id=bad, farm_id=uuid.uuid4(), message="Cảnh báo")

    def test_create_forbids_server_controlled_fields(self):
        base = dict(outbreak_id=uuid.uuid4(), farm_id=uuid.uuid4(), message="Cảnh báo")
        for extra in ({"status": "sent"}, {"distance_km": 1.0}, {"sent_at": NOW.isoformat()}):
            with pytest.raises(ValidationError):
                AlertCreate(**base, **extra)

    def test_update_all_optional_and_validated(self):
        assert AlertUpdate().model_dump(exclude_unset=True) == {}
        with pytest.raises(ValidationError):
            AlertUpdate(message="x")
        with pytest.raises(ValidationError):
            AlertUpdate(status="done")
        with pytest.raises(ValidationError):
            AlertUpdate(distance_km=3)


class TestUserSchemas:
    def data(self, **kw):
        base = dict(email="a@example.com", full_name="Nguyễn Văn A", password="matkhau123")
        base.update(kw)
        return base

    def test_default_role_is_user(self):
        assert UserCreate(**self.data()).role == UserRole.USER

    @pytest.mark.parametrize("role", list(UserRole))
    def test_known_roles_accepted(self, role):
        assert UserCreate(**self.data(role=role.value)).role == role

    def test_unknown_role_rejected(self):
        with pytest.raises(ValidationError):
            UserCreate(**self.data(role="farmer"))

    def test_password_length_bounds(self):
        assert UserCreate(**self.data(password="a" * 8))
        assert UserCreate(**self.data(password="a" * 128))
        with pytest.raises(ValidationError):
            UserCreate(**self.data(password="a" * 7))
        with pytest.raises(ValidationError):
            UserCreate(**self.data(password="a" * 129))

    def test_full_name_min_length(self):
        with pytest.raises(ValidationError):
            UserCreate(**self.data(full_name="A"))

    def test_invalid_email(self):
        with pytest.raises(ValidationError):
            UserCreate(**self.data(email="not-an-email"))

    def test_extra_fields_forbidden(self):
        with pytest.raises(ValidationError):
            UserCreate(**self.data(username="abc"))

    def test_user_update_forbids_role_change(self):
        assert UserUpdate(full_name="Tên Mới").full_name == "Tên Mới"
        with pytest.raises(ValidationError):
            UserUpdate(role="admin")
        with pytest.raises(ValidationError):
            UserUpdate(full_name="A")


class TestPagination:
    def test_defaults(self):
        p = PaginationParams()
        assert (p.page, p.page_size) == (1, 20)

    @pytest.mark.parametrize("page, size", [(1, 1), (5, 100)])
    def test_valid(self, page, size):
        p = PaginationParams(page=page, page_size=size)
        assert (p.page, p.page_size) == (page, size)

    @pytest.mark.parametrize("page, size", [(0, 20), (-1, 20), (1, 0), (1, 101)])
    def test_invalid(self, page, size):
        with pytest.raises(ValidationError):
            PaginationParams(page=page, page_size=size)

    def test_generic_page(self):
        page = Page[int](items=[1, 2, 3], total=10, page=2, page_size=3)
        assert page.model_dump() == {"items": [1, 2, 3], "total": 10, "page": 2, "page_size": 3}

    def test_page_validates_item_type(self):
        with pytest.raises(ValidationError):
            Page[int](items=["x"], total=1, page=1, page_size=1)


class TestOrmResponses:
    """ORMResponse: cột Geometry `location` phải ra JSON {"latitude","longitude"}, không lộ WKB."""

    def make_farm(self, location):
        return Farm(
            id=uuid.uuid4(), name="Trại A", owner_name="Anh B", phone="0912345678", email=None,
            address=None, province="Hà Nội", district=None, poultry_type=PoultryType.DUCK,
            capacity=10, is_active=True, location=location, created_at=NOW, updated_at=NOW,
        )

    def test_farm_response_converts_geometry(self):
        farm = self.make_farm(location_to_geometry(21.03, 105.85))
        resp = FarmResponse.model_validate(farm)
        assert resp.location == Location(latitude=21.03, longitude=105.85)
        assert resp.model_dump()["location"] == {"latitude": 21.03, "longitude": 105.85}
        assert resp.poultry_type == PoultryType.DUCK

    def test_farm_response_with_missing_location(self):
        assert FarmResponse.model_validate(self.make_farm(None)).location is None

    def test_farm_response_accepts_plain_dict(self):
        data = {
            "id": uuid.uuid4(), "name": "A", "owner_name": "B", "phone": "0912345678",
            "province": "Hà Nội", "poultry_type": "chicken", "capacity": 1, "is_active": True,
            "location": LOC, "created_at": NOW, "updated_at": NOW,
        }
        assert FarmResponse.model_validate(data).location.latitude == 21.0

    def test_response_json_has_no_wkb_or_wkt(self):
        farm = self.make_farm(location_to_geometry(21.03, 105.85))
        dumped = FarmResponse.model_validate(farm).model_dump_json()
        assert "POINT" not in dumped and "0101000020" not in dumped

    def test_outbreak_response_converts_geometry(self):
        outbreak = Outbreak(
            id=uuid.uuid4(), virus_type="H5N1", province="Hà Nội", district=None, address=None,
            location=location_to_geometry(21.17, 105.848), cases_count=3,
            status=OutbreakStatus.ACTIVE, severity=Severity.HIGH, radius_km=5.0,
            reported_date=NOW, created_at=NOW, updated_at=NOW,
        )
        resp = OutbreakResponse.model_validate(outbreak)
        assert resp.model_dump()["location"] == {"latitude": 21.17, "longitude": 105.848}
        assert resp.status == OutbreakStatus.ACTIVE

    def test_alert_response_from_orm(self):
        alert = Alert(
            id=uuid.uuid4(), outbreak_id=uuid.uuid4(), farm_id=uuid.uuid4(), distance_km=1.5,
            risk_level=RiskLevel.HIGH, message="m", status=AlertStatus.PENDING, sent_at=None,
            created_at=NOW, updated_at=NOW,
        )
        resp = AlertResponse.model_validate(alert)
        assert resp.risk_level == RiskLevel.HIGH and resp.sent_at is None

    def test_user_response_hides_password(self):
        user = User(id=uuid.uuid4(), email="a@example.com", password="HASH", full_name="Nguyễn A",
                    role=UserRole.ADMIN, is_active=True)
        resp = UserResponse.model_validate(user)
        assert "password" not in resp.model_dump()
        assert resp.role == UserRole.ADMIN
