"""Test truy vấn không gian (SPEC mục 7): ST_DWithin / ST_Distance trên geography, đơn vị km."""
import math
import uuid

import pytest

from app.models.farm import Farm
from app.services.spatial_service import find_farms_within_radius
from tests.helpers import CENTER_LAT, CENTER_LON, haversine_km, point_at


class TestFindFarmsWithinRadius:
    async def test_returns_farm_entities_and_float_km(self, db_session, make_farm):
        await make_farm("A", **point_at(north_km=2.0))
        [(farm, dist)] = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        assert isinstance(farm, Farm) and farm.name == "A"
        assert isinstance(dist, float)

    async def test_inside_radius_sorted_nearest_first(self, db_session, make_farm):
        await make_farm("4km", **point_at(north_km=4.0))
        await make_farm("0.5km", **point_at(north_km=0.5))
        await make_farm("2km", **point_at(north_km=2.0))
        await make_farm("6km", **point_at(north_km=6.0))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        assert [f.name for f, _ in result] == ["0.5km", "2km", "4km"]
        assert [d for _, d in result] == pytest.approx([0.5, 2.0, 4.0], rel=0.01)

    async def test_distance_is_in_kilometres(self, db_session, make_farm):
        await make_farm("A", **point_at(north_km=2.0))
        [(_, dist)] = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        assert 1.9 < dist < 2.1  # không phải mét (2000) cũng không phải độ (0.018)

    async def test_radius_is_kilometres_not_degrees(self, db_session, make_farm):
        """Bán kính 5 tính theo độ sẽ phủ cả nghìn km; theo km thì trại 6 km phải bị loại."""
        await make_farm("6km", **point_at(north_km=6.0))
        assert await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0) == []
        assert len(await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 7.0)) == 1

    async def test_east_west_distance_uses_metres_not_degrees(self, db_session, make_farm):
        await make_farm("đông 4.5", **point_at(east_km=4.5))
        await make_farm("tây 4.5", **point_at(east_km=-4.5))
        await make_farm("đông 5.5", **point_at(east_km=5.5))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        assert sorted(f.name for f, _ in result) == ["tây 4.5", "đông 4.5"]
        assert [d for _, d in result] == pytest.approx([4.5, 4.5], rel=0.01)

    async def test_search_area_is_a_circle_not_a_bounding_box(self, db_session, make_farm):
        await make_farm("chéo 4.24", **point_at(north_km=3.0, east_km=3.0))
        await make_farm("chéo 5.66", **point_at(north_km=4.0, east_km=4.0))  # mỗi trục < 5 km
        names = [f.name for f, _ in await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)]
        assert names == ["chéo 4.24"]

    async def test_query_point_uses_lon_lat_order(self, db_session, make_farm):
        """Trại đặt đúng tại tâm phải tìm thấy với bán kính rất nhỏ (nếu đảo trục sẽ lệch hàng trăm km)."""
        await make_farm("A", lat=CENTER_LAT, lon=CENTER_LON)
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 0.5)
        assert [f.name for f, _ in result] == ["A"]

    async def test_coincident_point_has_zero_distance(self, db_session, make_farm):
        await make_farm("A", lat=CENTER_LAT, lon=CENTER_LON)
        [(_, dist)] = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 0.001)
        assert dist == pytest.approx(0.0, abs=1e-6)

    async def test_inactive_farms_excluded_by_default(self, db_session, make_farm):
        await make_farm("active", **point_at(north_km=1.0))
        await make_farm("inactive", is_active=False, **point_at(north_km=2.0))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        assert [f.name for f, _ in result] == ["active"]

    async def test_only_active_false_includes_inactive_farms(self, db_session, make_farm):
        await make_farm("active", **point_at(north_km=1.0))
        await make_farm("inactive", is_active=False, **point_at(north_km=2.0))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0, only_active=False)
        assert [f.name for f, _ in result] == ["active", "inactive"]

    async def test_farms_without_location_are_ignored(self, db_session, make_farm):
        await make_farm("không toạ độ", with_location=False)
        await make_farm("có toạ độ", **point_at(north_km=1.0))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 500.0, only_active=False)
        assert [f.name for f, _ in result] == ["có toạ độ"]

    async def test_empty_database(self, db_session):
        assert await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0) == []

    async def test_nothing_in_radius(self, db_session, make_farm):
        await make_farm("xa", **point_at(north_km=50.0))
        assert await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0) == []

    async def test_large_radius_includes_everything_nearest_first(self, db_session, make_farm):
        for km in (30, 10, 20):
            await make_farm(f"{km}km", **point_at(north_km=km))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 500.0)
        assert [f.name for f, _ in result] == ["10km", "20km", "30km"]

    async def test_long_distance_matches_independent_haversine(self, db_session, make_farm):
        """Hà Nội -> Hải Phòng (~89 km): bán kính 100 km thấy, 80 km không thấy."""
        hanoi, haiphong = (21.0285, 105.8542), (20.8449, 106.6881)
        await make_farm("Hải Phòng", lat=haiphong[0], lon=haiphong[1])
        expected = haversine_km(*hanoi, *haiphong)
        [(_, dist)] = await find_farms_within_radius(db_session, *hanoi, 100.0)
        assert dist == pytest.approx(expected, rel=0.01)
        assert await find_farms_within_radius(db_session, *hanoi, 80.0) == []

    async def test_many_farms_membership_and_order_match_geometry(self, db_session, make_farm):
        offsets = [(0.2, 0.3), (1.5, -1.0), (-2.0, 2.5), (3.0, 3.5), (-3.5, -3.0),
                   (4.0, 4.0), (0.0, -5.5), (7.0, 0.0), (-1.0, -1.0)]
        for i, (n, e) in enumerate(offsets):
            await make_farm(f"F{i}", **point_at(north_km=n, east_km=e))
        result = await find_farms_within_radius(db_session, CENTER_LAT, CENTER_LON, 5.0)
        expected = sorted(
            ((f"F{i}", math.hypot(n, e)) for i, (n, e) in enumerate(offsets) if math.hypot(n, e) < 5.0),
            key=lambda item: item[1],
        )
        assert [f.name for f, _ in result] == [name for name, _ in expected]
        assert [d for _, d in result] == pytest.approx([d for _, d in expected], rel=0.01)


class TestFarmsAroundEndpoint:
    URL = "/api/v1/geo/farms/around"

    @staticmethod
    def here():
        return {"latitude": CENTER_LAT, "longitude": CENTER_LON}

    async def test_returns_nearby_farms_with_distance_sorted(self, client, make_farm):
        await make_farm("xa", **point_at(north_km=4.0))
        await make_farm("gần", **point_at(north_km=1.0))
        await make_farm("ngoài", **point_at(north_km=9.0))
        r = await client.post(self.URL, json=self.here())
        assert r.status_code == 200
        body = r.json()
        assert [i["farm"]["name"] for i in body] == ["gần", "xa"]
        assert [i["distance_km"] for i in body] == pytest.approx([1.0, 4.0], rel=0.01)

    async def test_radius_query_param(self, client, make_farm):
        await make_farm("A", **point_at(north_km=8.0))
        assert (await client.post(self.URL, json=self.here())).json() == []
        r = await client.post(self.URL, json=self.here(), params={"radius_km": 10})
        assert len(r.json()) == 1

    async def test_response_item_shape(self, client, make_farm):
        await make_farm("A", **point_at(north_km=1.0))
        item = (await client.post(self.URL, json=self.here())).json()[0]
        assert set(item) == {"farm", "distance_km"}
        assert set(item["farm"]["location"]) == {"latitude", "longitude"}
        assert round(item["distance_km"], 3) == item["distance_km"]

    async def test_inactive_farms_excluded(self, client, make_farm):
        await make_farm("tắt", is_active=False, **point_at(north_km=1.0))
        assert (await client.post(self.URL, json=self.here())).json() == []

    async def test_empty_result(self, client):
        r = await client.post(self.URL, json=self.here())
        assert r.status_code == 200 and r.json() == []

    @pytest.mark.parametrize("body", [
        {"latitude": 91, "longitude": 0}, {"latitude": 0, "longitude": 181}, {"latitude": 1},
        {}, "abc",
    ])
    async def test_invalid_location_returns_422(self, client, body):
        assert (await client.post(self.URL, json=body)).status_code == 422

    @pytest.mark.parametrize("radius", [0, -1, 0.001, 501])
    async def test_invalid_radius_returns_422(self, client, radius):
        r = await client.post(self.URL, json=self.here(), params={"radius_km": radius})
        assert r.status_code == 422


class TestNearbyFarmsEndpoint:
    """GET /api/v1/outbreaks/{id}/nearby-farms?radius_km=5"""

    @staticmethod
    def url(outbreak, **query):
        qs = "&".join(f"{k}={v}" for k, v in query.items())
        return f"/api/v1/outbreaks/{outbreak.id}/nearby-farms" + (f"?{qs}" if qs else "")

    async def test_farms_in_radius_with_distance_sorted_near_to_far(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("4km", **point_at(north_km=4.0))
        await make_farm("1km", **point_at(north_km=1.0))
        await make_farm("2.5km", **point_at(east_km=2.5))
        await make_farm("8km", **point_at(north_km=8.0))
        r = await client.get(self.url(outbreak))
        assert r.status_code == 200
        body = r.json()
        assert [i["farm"]["name"] for i in body] == ["1km", "2.5km", "4km"]
        assert [i["distance_km"] for i in body] == pytest.approx([1.0, 2.5, 4.0], rel=0.01)

    async def test_custom_radius(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("1km", **point_at(north_km=1.0))
        await make_farm("8km", **point_at(north_km=8.0))
        assert len((await client.get(self.url(outbreak, radius_km=0.5))).json()) == 0
        assert len((await client.get(self.url(outbreak, radius_km=2))).json()) == 1
        assert len((await client.get(self.url(outbreak, radius_km=10))).json()) == 2

    async def test_maximum_radius_allowed(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("far", **point_at(north_km=300.0))
        assert len((await client.get(self.url(outbreak, radius_km=500))).json()) == 1

    async def test_item_shape_and_location(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        item = (await client.get(self.url(outbreak))).json()[0]
        assert set(item) == {"farm", "distance_km"}
        assert item["farm"]["name"] == "A"
        assert set(item["farm"]["location"]) == {"latitude", "longitude"}
        assert round(item["distance_km"], 3) == item["distance_km"]

    async def test_inactive_farms_excluded(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("tắt", is_active=False, **point_at(north_km=1.0))
        assert (await client.get(self.url(outbreak))).json() == []

    async def test_no_farms_returns_empty_list(self, client, make_outbreak):
        outbreak = await make_outbreak()
        r = await client.get(self.url(outbreak))
        assert r.status_code == 200 and r.json() == []

    async def test_outbreak_without_location_returns_empty_list(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak(with_location=False)
        await make_farm("A")
        r = await client.get(self.url(outbreak))
        assert r.status_code == 200 and r.json() == []

    async def test_follows_outbreak_location_after_it_is_moved(self, client, make_outbreak, make_farm):
        outbreak = await make_outbreak()
        await make_farm("gần tâm cũ", **point_at(north_km=1.0))
        far = point_at(north_km=60.0)
        await client.put(f"/api/v1/outbreaks/{outbreak.id}",
                         json={"location": {"latitude": far["lat"], "longitude": far["lon"]}})
        assert (await client.get(self.url(outbreak))).json() == []

    async def test_unknown_outbreak_returns_404(self, client):
        assert (await client.get(f"/api/v1/outbreaks/{uuid.uuid4()}/nearby-farms")).status_code == 404

    async def test_malformed_outbreak_id_returns_422(self, client):
        assert (await client.get("/api/v1/outbreaks/abc/nearby-farms")).status_code == 422

    @pytest.mark.parametrize("radius", [0, -1, 501, "abc"])
    async def test_invalid_radius_returns_422(self, client, make_outbreak, radius):
        outbreak = await make_outbreak()
        assert (await client.get(self.url(outbreak, radius_km=radius))).status_code == 422
