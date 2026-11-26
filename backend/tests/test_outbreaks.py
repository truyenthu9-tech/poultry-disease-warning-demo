"""Test API /api/v1/outbreaks (SPEC mục 6): CRUD, lọc, phân trang, validate."""
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, text

from app.core.config import settings
from app.models.alert import Alert
from app.models.enums import OutbreakStatus
from tests.helpers import CENTER_LAT, CENTER_LON, outbreak_payload

URL = "/api/v1/outbreaks"


async def _create(client, **kw):
    r = await client.post(URL, json=outbreak_payload(**kw))
    assert r.status_code == 201, r.text
    return r.json()


class TestCreateOutbreak:
    async def test_success_returns_201_and_full_body(self, client):
        r = await client.post(URL, json=outbreak_payload())
        assert r.status_code == 201
        body = r.json()
        uuid.UUID(body["id"])
        assert body["virus_type"] == "H5N1"
        assert body["province"] == "Hà Nội" and body["district"] == "Đông Anh"
        assert body["cases_count"] == 100
        assert body["status"] == "active" and body["severity"] == "high"
        assert body["location"] == {"latitude": CENTER_LAT, "longitude": CENTER_LON}
        assert body["reported_date"] and body["created_at"] and body["updated_at"]

    async def test_defaults(self, client):
        body = await _create(client, _drop=("cases_count", "status", "severity"))
        assert body["cases_count"] == 0
        assert body["status"] == "active"
        assert body["severity"] == "medium"

    async def test_radius_defaults_to_configured_value(self, client):
        assert (await _create(client))["radius_km"] == settings.DEFAULT_ALERT_RADIUS_KM

    async def test_custom_radius(self, client):
        assert (await _create(client, radius_km=12.5))["radius_km"] == 12.5

    async def test_reported_date_is_honoured(self, client):
        body = await _create(client, reported_date="2026-03-01T08:00:00+07:00")
        assert datetime.fromisoformat(body["reported_date"]) == datetime(2026, 3, 1, 1, 0, tzinfo=timezone.utc)

    async def test_reported_date_defaults_to_now(self, client):
        before = datetime.now(timezone.utc)
        body = await _create(client)
        reported = datetime.fromisoformat(body["reported_date"])
        assert abs((reported - before).total_seconds()) < 60

    @pytest.mark.parametrize("status", [s.value for s in OutbreakStatus])
    async def test_every_status(self, client, status):
        assert (await _create(client, status=status))["status"] == status

    @pytest.mark.parametrize("severity", ["low", "medium", "high", "critical"])
    async def test_every_severity(self, client, severity):
        assert (await _create(client, severity=severity))["severity"] == severity

    async def test_location_stored_as_lon_lat(self, client, db_session):
        body = await _create(client, location={"latitude": 21.17, "longitude": 105.85})
        row = (
            await db_session.execute(
                text("SELECT ST_X(location) x, ST_Y(location) y, ST_SRID(location) s FROM outbreaks WHERE id=:id"),
                {"id": uuid.UUID(body["id"])},
            )
        ).one()
        assert (row.x, row.y, row.s) == (105.85, 21.17, 4326)

    async def test_response_never_leaks_wkb_or_wkt(self, client):
        r = await client.post(URL, json=outbreak_payload())
        assert "POINT" not in r.text and "0101000020" not in r.text

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"_drop": ("virus_type",)},
            {"_drop": ("province",)},
            {"_drop": ("location",)},
            {"virus_type": ""},
            {"cases_count": -1},
            {"status": "unknown"},
            {"severity": "extreme"},
            {"radius_km": 0},
            {"radius_km": -3},
            {"radius_km": 501},
            {"reported_date": "hôm qua"},
            {"location": {"latitude": 91, "longitude": 105}},
            {"location": {"latitude": 21, "longitude": 181}},
            {"disease": "newcastle"},
        ],
        ids=[
            "thiếu virus_type", "thiếu province", "thiếu location", "virus_type rỗng", "cases âm",
            "status sai", "severity sai", "radius 0", "radius âm", "radius > 500", "ngày sai",
            "lat > 90", "lon > 180", "trường lạ",
        ],
    )
    async def test_invalid_payload_returns_422(self, client, kwargs):
        assert (await client.post(URL, json=outbreak_payload(**kwargs))).status_code == 422
        assert (await client.get(URL)).json() == []


class TestListOutbreaks:
    async def test_empty(self, client):
        r = await client.get(URL)
        assert r.status_code == 200 and r.json() == []

    async def test_ordered_by_reported_date_desc(self, client, make_outbreak):
        for year, virus in ((2024, "old"), (2026, "new"), (2025, "mid")):
            await make_outbreak(virus_type=virus, reported_date=datetime(year, 1, 1, tzinfo=timezone.utc))
        assert [o["virus_type"] for o in (await client.get(URL)).json()] == ["new", "mid", "old"]

    async def test_pagination(self, client, make_outbreak):
        for _ in range(5):
            await make_outbreak()
        sizes = [len((await client.get(URL, params={"page": p, "page_size": 2})).json()) for p in (1, 2, 3, 4)]
        assert sizes == [2, 2, 1, 0]

    @pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}])
    async def test_invalid_pagination_returns_422(self, client, params):
        assert (await client.get(URL, params=params)).status_code == 422

    @pytest.fixture
    async def dataset(self, make_outbreak):
        await make_outbreak(virus_type="H5N1", province="Hà Nội", status=OutbreakStatus.ACTIVE)
        await make_outbreak(virus_type="H5N6", province="Bắc Ninh", status=OutbreakStatus.CONTAINED)
        await make_outbreak(virus_type="H5N1", province="Hưng Yên", status=OutbreakStatus.CLOSED)

    async def _provinces(self, client, **params):
        r = await client.get(URL, params=params)
        assert r.status_code == 200
        return sorted(o["province"] for o in r.json())

    async def test_filter_by_status(self, client, dataset):
        assert await self._provinces(client, status="active") == ["Hà Nội"]
        assert await self._provinces(client, status="contained") == ["Bắc Ninh"]
        assert await self._provinces(client, status="closed") == ["Hưng Yên"]

    async def test_filter_by_virus_type(self, client, dataset):
        assert await self._provinces(client, virus_type="H5N1") == ["Hà Nội", "Hưng Yên"]
        assert await self._provinces(client, virus_type="H5N6") == ["Bắc Ninh"]

    async def test_filter_by_province(self, client, dataset):
        assert await self._provinces(client, province="Bắc Ninh") == ["Bắc Ninh"]

    async def test_combined_filters(self, client, dataset):
        assert await self._provinces(client, virus_type="H5N1", status="closed") == ["Hưng Yên"]
        assert await self._provinces(client, virus_type="H5N6", status="active") == []

    async def test_no_match_returns_empty_list(self, client, dataset):
        assert await self._provinces(client, province="Cà Mau") == []

    async def test_invalid_status_filter_returns_422(self, client):
        assert (await client.get(URL, params={"status": "unknown"})).status_code == 422


class TestGetOutbreak:
    async def test_found(self, client, make_outbreak):
        outbreak = await make_outbreak(virus_type="H5N6")
        r = await client.get(f"{URL}/{outbreak.id}")
        assert r.status_code == 200
        assert r.json()["id"] == str(outbreak.id) and r.json()["virus_type"] == "H5N6"

    async def test_unknown_id_returns_404(self, client):
        assert (await client.get(f"{URL}/{uuid.uuid4()}")).status_code == 404

    async def test_malformed_id_returns_422(self, client):
        assert (await client.get(f"{URL}/abc")).status_code == 422


class TestUpdateOutbreak:
    async def test_update_status_severity_cases_radius(self, client, make_outbreak):
        outbreak = await make_outbreak()
        r = await client.put(f"{URL}/{outbreak.id}", json={
            "status": "contained", "severity": "low", "cases_count": 5, "radius_km": 12.5,
        })
        body = r.json()
        assert r.status_code == 200
        assert (body["status"], body["severity"], body["cases_count"], body["radius_km"]) == ("contained", "low", 5, 12.5)
        assert body["virus_type"] == "H5N1"  # trường không gửi được giữ nguyên

    async def test_update_location(self, client, make_outbreak, db_session):
        outbreak = await make_outbreak()
        r = await client.put(f"{URL}/{outbreak.id}", json={"location": {"latitude": 20.9, "longitude": 106.1}})
        assert r.json()["location"] == {"latitude": 20.9, "longitude": 106.1}
        row = (await db_session.execute(text("SELECT ST_X(location) x, ST_Y(location) y FROM outbreaks"))).one()
        assert (row.x, row.y) == (106.1, 20.9)

    async def test_empty_body_changes_nothing(self, client, make_outbreak):
        outbreak = await make_outbreak(virus_type="H5N6")
        r = await client.put(f"{URL}/{outbreak.id}", json={})
        assert r.status_code == 200 and r.json()["virus_type"] == "H5N6"

    @pytest.mark.parametrize(
        "body",
        [{"status": "unknown"}, {"severity": "extreme"}, {"cases_count": -1}, {"radius_km": 0},
         {"radius_km": 501}, {"location": {"latitude": 95, "longitude": 0}}, {"unknown": 1}],
        ids=["status", "severity", "cases", "radius 0", "radius 501", "location", "trường lạ"],
    )
    async def test_invalid_update_returns_422(self, client, make_outbreak, body):
        outbreak = await make_outbreak()
        assert (await client.put(f"{URL}/{outbreak.id}", json=body)).status_code == 422
        assert (await client.get(f"{URL}/{outbreak.id}")).json()["status"] == "active"

    async def test_unknown_id_returns_404(self, client):
        assert (await client.put(f"{URL}/{uuid.uuid4()}", json={"cases_count": 1})).status_code == 404

    async def test_malformed_id_returns_422(self, client):
        assert (await client.put(f"{URL}/abc", json={"cases_count": 1})).status_code == 422


class TestDeleteOutbreak:
    async def test_delete_returns_204_then_404(self, client, make_outbreak):
        outbreak = await make_outbreak()
        r = await client.delete(f"{URL}/{outbreak.id}")
        assert r.status_code == 204 and r.content == b""
        assert (await client.get(f"{URL}/{outbreak.id}")).status_code == 404
        assert (await client.delete(f"{URL}/{outbreak.id}")).status_code == 404

    async def test_unknown_and_malformed_id(self, client):
        assert (await client.delete(f"{URL}/{uuid.uuid4()}")).status_code == 404
        assert (await client.delete(f"{URL}/abc")).status_code == 422

    async def test_deleting_outbreak_cascades_to_alerts_but_keeps_farms(
        self, client, make_farm, make_outbreak, make_alert, db_session
    ):
        outbreak, other = await make_outbreak(), await make_outbreak(virus_type="H5N6")
        farm = await make_farm()
        await make_alert(outbreak, farm)
        await make_alert(other, farm)
        await client.delete(f"{URL}/{outbreak.id}")
        assert (await db_session.execute(select(Alert.outbreak_id))).scalars().all() == [other.id]
        assert (await client.get(f"/api/v1/farms/{farm.id}")).status_code == 200
