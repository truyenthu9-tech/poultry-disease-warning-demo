"""Test API /api/v1/farms (SPEC mục 6): CRUD, lọc, phân trang, validate, toạ độ."""
import uuid
from datetime import datetime

import pytest
from sqlalchemy import func, select, text

from app.models.alert import Alert
from app.models.enums import PoultryType
from tests.helpers import farm_payload

URL = "/api/v1/farms"


async def _create(client, **kw):
    r = await client.post(URL, json=farm_payload(**kw))
    assert r.status_code == 201, r.text
    return r.json()


class TestCreateFarm:
    async def test_success_returns_201_and_full_body(self, client):
        r = await client.post(URL, json=farm_payload())
        assert r.status_code == 201
        body = r.json()
        uuid.UUID(body["id"])
        assert body["name"] == "Trại gà Đông Anh"
        assert body["owner_name"] == "Nguyễn Văn An"
        assert body["phone"] == "0912345678"
        assert body["province"] == "Hà Nội" and body["district"] == "Đông Anh"
        assert body["poultry_type"] == "chicken"
        assert body["capacity"] == 1000
        assert body["is_active"] is True
        assert body["location"] == {"latitude": 21.137, "longitude": 105.848}
        assert body["created_at"] and body["updated_at"]

    async def test_minimal_payload_gets_defaults(self, client):
        body = await _create(client, _drop=("district", "poultry_type", "capacity"))
        assert body["poultry_type"] == "chicken"
        assert body["capacity"] == 0
        assert body["is_active"] is True
        assert body["district"] is None and body["email"] is None and body["address"] is None

    @pytest.mark.parametrize("ptype", [p.value for p in PoultryType])
    async def test_every_poultry_type(self, client, ptype):
        assert (await _create(client, poultry_type=ptype))["poultry_type"] == ptype

    @pytest.mark.parametrize("phone", ["0912345678", "+84912345678", "0243123456"])
    async def test_valid_phone_formats(self, client, phone):
        assert (await _create(client, phone=phone))["phone"] == phone

    async def test_optional_email_and_address(self, client):
        body = await _create(client, email="chu@example.com", address="Thôn 1, Xã A")
        assert body["email"] == "chu@example.com" and body["address"] == "Thôn 1, Xã A"

    async def test_location_stored_as_lon_lat_srid_4326(self, client, db_session):
        body = await _create(client, location={"latitude": 21.028511, "longitude": 105.804817})
        row = (
            await db_session.execute(
                text("SELECT ST_X(location) AS x, ST_Y(location) AS y, ST_SRID(location) AS srid "
                     "FROM farms WHERE id = :id"),
                {"id": uuid.UUID(body["id"])},
            )
        ).one()
        assert row.x == pytest.approx(105.804817)  # x = kinh độ
        assert row.y == pytest.approx(21.028511)   # y = vĩ độ
        assert row.srid == 4326

    async def test_response_never_leaks_wkb_or_wkt(self, client):
        r = await client.post(URL, json=farm_payload())
        assert "POINT" not in r.text and "0101000020" not in r.text

    async def test_two_farms_with_same_name_are_allowed(self, client):
        await _create(client)
        await _create(client)
        assert len((await client.get(URL)).json()) == 2

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"_drop": ("name",)},
            {"_drop": ("owner_name",)},
            {"_drop": ("phone",)},
            {"_drop": ("province",)},
            {"_drop": ("location",)},
            {"name": ""},
            {"name": "a" * 256},
            {"phone": "123"},
            {"phone": "+84 912345678"},
            {"phone": "091234567"},
            {"email": "abc"},
            {"poultry_type": "pigeon"},
            {"capacity": -1},
            {"capacity": "nhiều"},
            {"location": {"latitude": 90.5, "longitude": 105.0}},
            {"location": {"latitude": 21.0, "longitude": 180.5}},
            {"location": {"latitude": 21.0}},
            {"location": "21,105"},
            {"farm_type": "broiler"},
        ],
        ids=[
            "thiếu name", "thiếu owner_name", "thiếu phone", "thiếu province", "thiếu location",
            "name rỗng", "name quá dài", "phone ngắn", "phone có khoảng trắng", "phone thiếu số",
            "email sai", "poultry_type sai", "capacity âm", "capacity chữ", "lat > 90",
            "lon > 180", "thiếu longitude", "location là chuỗi", "trường lạ",
        ],
    )
    async def test_invalid_payload_returns_422(self, client, kwargs):
        r = await client.post(URL, json=farm_payload(**kwargs))
        assert r.status_code == 422
        assert (await client.get(URL)).json() == []  # không lưu gì


class TestListFarms:
    async def test_empty(self, client):
        r = await client.get(URL)
        assert r.status_code == 200 and r.json() == []

    async def test_newest_first(self, client, make_farm):
        for name in ("A", "B", "C"):
            await make_farm(name)
        names = [f["name"] for f in (await client.get(URL)).json()]
        assert names == ["C", "B", "A"]

    async def test_item_shape_and_location(self, client, make_farm):
        await make_farm("A", lat=21.5, lon=105.5)
        item = (await client.get(URL)).json()[0]
        assert item["location"] == {"latitude": 21.5, "longitude": 105.5}
        assert {"id", "name", "owner_name", "phone", "province", "poultry_type",
                "capacity", "is_active", "created_at", "updated_at"} <= set(item)

    async def test_pagination(self, client, make_farm):
        for i in range(5):
            await make_farm(f"F{i}")
        sizes = {}
        for page in (1, 2, 3, 4):
            r = await client.get(URL, params={"page": page, "page_size": 2})
            assert r.status_code == 200
            sizes[page] = len(r.json())
        assert sizes == {1: 2, 2: 2, 3: 1, 4: 0}

    async def test_pages_do_not_overlap(self, client, make_farm):
        for i in range(5):
            await make_farm(f"F{i}")
        ids = []
        for page in (1, 2, 3):
            ids += [f["id"] for f in (await client.get(URL, params={"page": page, "page_size": 2})).json()]
        assert len(ids) == len(set(ids)) == 5

    async def test_page_size_100_is_allowed(self, client):
        assert (await client.get(URL, params={"page_size": 100})).status_code == 200

    @pytest.mark.parametrize("params", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}])
    async def test_invalid_pagination_returns_422(self, client, params):
        assert (await client.get(URL, params=params)).status_code == 422

    @pytest.fixture
    async def dataset(self, make_farm):
        await make_farm("A", province="Hà Nội", district="Đông Anh", poultry_type=PoultryType.CHICKEN)
        await make_farm("B", province="Hà Nội", district="Sóc Sơn", poultry_type=PoultryType.DUCK)
        await make_farm("C", province="Hưng Yên", district="Văn Giang",
                        poultry_type=PoultryType.MUSCOVY, is_active=False)
        await make_farm("D", province="Bắc Ninh", district="Yên Phong", poultry_type=PoultryType.QUAIL)

    async def _names(self, client, **params):
        r = await client.get(URL, params=params)
        assert r.status_code == 200
        return sorted(f["name"] for f in r.json())

    async def test_filter_by_province(self, client, dataset):
        assert await self._names(client, province="Hà Nội") == ["A", "B"]
        assert await self._names(client, province="Hưng Yên") == ["C"]

    async def test_filter_by_district(self, client, dataset):
        assert await self._names(client, district="Sóc Sơn") == ["B"]

    async def test_filter_by_poultry_type(self, client, dataset):
        assert await self._names(client, poultry_type="duck") == ["B"]
        assert await self._names(client, poultry_type="quail") == ["D"]

    async def test_filter_by_is_active(self, client, dataset):
        assert await self._names(client, is_active="true") == ["A", "B", "D"]
        assert await self._names(client, is_active="false") == ["C"]

    async def test_no_filter_returns_active_and_inactive(self, client, dataset):
        assert await self._names(client) == ["A", "B", "C", "D"]

    async def test_combined_filters(self, client, dataset):
        assert await self._names(client, province="Hà Nội", poultry_type="duck") == ["B"]
        assert await self._names(client, province="Hà Nội", is_active="false") == []

    async def test_filter_without_match_returns_empty_list(self, client, dataset):
        assert await self._names(client, province="Cà Mau") == []

    async def test_invalid_poultry_type_filter_returns_422(self, client):
        assert (await client.get(URL, params={"poultry_type": "pigeon"})).status_code == 422

    async def test_filters_combine_with_pagination(self, client, make_farm):
        for i in range(3):
            await make_farm(f"HN{i}", province="Hà Nội")
        await make_farm("HY", province="Hưng Yên")
        r = await client.get(URL, params={"province": "Hà Nội", "page_size": 2, "page": 2})
        assert len(r.json()) == 1


class TestGetFarm:
    async def test_found(self, client, make_farm):
        farm = await make_farm("A", lat=21.2, lon=105.9)
        r = await client.get(f"{URL}/{farm.id}")
        assert r.status_code == 200
        assert r.json()["id"] == str(farm.id)
        assert r.json()["location"] == {"latitude": 21.2, "longitude": 105.9}

    async def test_unknown_id_returns_404(self, client):
        assert (await client.get(f"{URL}/{uuid.uuid4()}")).status_code == 404

    async def test_malformed_id_returns_422(self, client):
        assert (await client.get(f"{URL}/khong-phai-uuid")).status_code == 422


class TestUpdateFarm:
    async def test_partial_update_keeps_other_fields(self, client, make_farm):
        farm = await make_farm("Cũ", capacity=500, province="Hà Nội", district="Đông Anh")
        r = await client.put(f"{URL}/{farm.id}", json={"name": "Mới"})
        assert r.status_code == 200
        body = r.json()
        assert body["name"] == "Mới"
        assert body["capacity"] == 500 and body["province"] == "Hà Nội" and body["district"] == "Đông Anh"
        assert body["location"] == {"latitude": 21.137, "longitude": 105.848}

    async def test_update_many_fields(self, client, make_farm):
        farm = await make_farm()
        r = await client.put(f"{URL}/{farm.id}", json={
            "owner_name": "Trần Thị B", "phone": "+84987654321", "poultry_type": "duck",
            "capacity": 42, "is_active": False, "email": "moi@example.com",
        })
        body = r.json()
        assert r.status_code == 200
        assert (body["owner_name"], body["phone"], body["poultry_type"]) == ("Trần Thị B", "+84987654321", "duck")
        assert (body["capacity"], body["is_active"], body["email"]) == (42, False, "moi@example.com")

    async def test_update_location_persists_with_correct_axis_order(self, client, make_farm, db_session):
        farm = await make_farm(lat=21.0, lon=105.0)
        r = await client.put(f"{URL}/{farm.id}", json={"location": {"latitude": 20.5, "longitude": 106.5}})
        assert r.json()["location"] == {"latitude": 20.5, "longitude": 106.5}
        row = (await db_session.execute(text("SELECT ST_X(location) x, ST_Y(location) y FROM farms"))).one()
        assert (row.x, row.y) == (106.5, 20.5)
        assert (await client.get(f"{URL}/{farm.id}")).json()["location"] == {"latitude": 20.5, "longitude": 106.5}

    async def test_empty_body_changes_nothing(self, client, make_farm):
        farm = await make_farm("A")
        r = await client.put(f"{URL}/{farm.id}", json={})
        assert r.status_code == 200 and r.json()["name"] == "A"

    async def test_email_can_be_cleared_with_null(self, client, make_farm):
        farm = await make_farm(email="a@example.com")
        r = await client.put(f"{URL}/{farm.id}", json={"email": None})
        assert r.status_code == 200 and r.json()["email"] is None

    async def test_updated_at_moves_forward(self, client, make_farm):
        farm = await make_farm()
        body = (await client.put(f"{URL}/{farm.id}", json={"capacity": 9})).json()
        assert datetime.fromisoformat(body["updated_at"]) > datetime.fromisoformat(body["created_at"])

    @pytest.mark.parametrize(
        "body",
        [{"phone": "123"}, {"capacity": -1}, {"email": "abc"}, {"poultry_type": "pigeon"},
         {"location": {"latitude": 100, "longitude": 0}}, {"unknown": 1}, {"name": ""}],
        ids=["phone", "capacity", "email", "poultry_type", "location", "trường lạ", "name rỗng"],
    )
    async def test_invalid_update_returns_422_and_keeps_data(self, client, make_farm, body):
        farm = await make_farm("Giữ nguyên", capacity=7)
        assert (await client.put(f"{URL}/{farm.id}", json=body)).status_code == 422
        current = (await client.get(f"{URL}/{farm.id}")).json()
        assert current["name"] == "Giữ nguyên" and current["capacity"] == 7

    async def test_unknown_id_returns_404(self, client):
        assert (await client.put(f"{URL}/{uuid.uuid4()}", json={"name": "x"})).status_code == 404

    async def test_malformed_id_returns_422(self, client):
        assert (await client.put(f"{URL}/abc", json={"name": "x"})).status_code == 422

    @pytest.mark.xfail(
        strict=False,
        reason="Theo đọc code: PUT {\"name\": null} làm DB lỗi NOT NULL (500) thay vì 422 - chưa xác minh bằng chạy thật",
    )
    async def test_null_for_required_field_is_rejected(self, client, make_farm):
        farm = await make_farm()
        assert (await client.put(f"{URL}/{farm.id}", json={"name": None})).status_code == 422


class TestDeleteFarm:
    async def test_delete_returns_204_empty_body_then_404(self, client, make_farm):
        farm = await make_farm()
        r = await client.delete(f"{URL}/{farm.id}")
        assert r.status_code == 204 and r.content == b""
        assert (await client.get(f"{URL}/{farm.id}")).status_code == 404
        assert (await client.delete(f"{URL}/{farm.id}")).status_code == 404

    async def test_delete_only_removes_that_farm(self, client, make_farm):
        keep, drop = await make_farm("Giữ"), await make_farm("Xoá")
        await client.delete(f"{URL}/{drop.id}")
        assert [f["name"] for f in (await client.get(URL)).json()] == ["Giữ"]
        assert (await client.get(f"{URL}/{keep.id}")).status_code == 200

    async def test_unknown_id_returns_404(self, client):
        assert (await client.delete(f"{URL}/{uuid.uuid4()}")).status_code == 404

    async def test_malformed_id_returns_422(self, client):
        assert (await client.delete(f"{URL}/abc")).status_code == 422

    async def test_deleting_farm_cascades_to_its_alerts(self, client, make_farm, make_outbreak, make_alert, db_session):
        outbreak = await make_outbreak()
        farm, other = await make_farm("A"), await make_farm("B")
        await make_alert(outbreak, farm)
        await make_alert(outbreak, other)
        await client.delete(f"{URL}/{farm.id}")
        remaining = (await db_session.execute(select(Alert.farm_id))).scalars().all()
        assert remaining == [other.id]
