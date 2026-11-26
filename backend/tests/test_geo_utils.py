"""Test app/utils/geo.py - nơi DUY NHẤT chuyển đổi (lat, lon) <-> Geometry. Không cần database."""
import re
from pathlib import Path

import pytest
from geoalchemy2 import WKTElement
from geoalchemy2.elements import WKBElement
from geoalchemy2.shape import to_shape

from app.utils import geo
from app.utils.geo import geometry_to_location, location_to_geometry

APP_DIR = Path(__file__).resolve().parents[1] / "app"

PLACES = [
    pytest.param(21.0285, 105.8542, id="Hà Nội"),
    pytest.param(22.8233, 104.9784, id="Hà Giang"),
    pytest.param(9.1769, 105.1500, id="Cà Mau"),
    pytest.param(-33.8688, 151.2093, id="Sydney (nam bán cầu)"),
    pytest.param(37.7749, -122.4194, id="San Francisco (tây bán cầu)"),
    pytest.param(0.0, 0.0, id="gốc toạ độ"),
]


class TestLocationToGeometry:
    def test_returns_wkb_element_with_srid_4326(self):
        geom = location_to_geometry(21.0285, 105.8542)
        assert isinstance(geom, WKBElement)
        assert geom.srid == 4326

    def test_point_order_is_longitude_then_latitude(self):
        """Thứ tự bắt buộc của Point là (lon, lat): x = kinh độ, y = vĩ độ."""
        point = to_shape(location_to_geometry(lat=21.0285, lon=105.8542))
        assert point.x == pytest.approx(105.8542)
        assert point.y == pytest.approx(21.0285)

    def test_swapping_arguments_gives_a_different_point(self):
        a = to_shape(location_to_geometry(21.0, 105.0))
        b = to_shape(location_to_geometry(105.0 / 2, 21.0))
        assert (a.x, a.y) == (105.0, 21.0)
        assert (b.x, b.y) == (21.0, 52.5)

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [(90, 180), (-90, -180), (90, -180), (-90, 180), (0, 0)],
        ids=["đông bắc", "tây nam", "tây bắc", "đông nam", "gốc"],
    )
    def test_boundary_values_are_valid(self, lat, lon):
        point = to_shape(location_to_geometry(lat, lon))
        assert (point.x, point.y) == (lon, lat)

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (90.0001, 0),
            (-90.0001, 0),
            (0, 180.0001),
            (0, -180.0001),
            (float("nan"), 0),
            (0, float("nan")),
            (float("inf"), 0),
            (0, float("-inf")),
        ],
        ids=["lat>90", "lat<-90", "lon>180", "lon<-180", "lat nan", "lon nan", "lat inf", "lon -inf"],
    )
    def test_out_of_range_raises_value_error(self, lat, lon):
        with pytest.raises(ValueError):
            location_to_geometry(lat, lon)


class TestGeometryToLocation:
    def test_returns_latitude_longitude_dict(self):
        geom = location_to_geometry(21.0285, 105.8542)
        assert geometry_to_location(geom) == {"latitude": 21.0285, "longitude": 105.8542}

    def test_none_returns_none(self):
        assert geometry_to_location(None) is None

    def test_accepts_wkt_element(self):
        geom = WKTElement("POINT(105.85 21.03)", srid=4326)
        assert geometry_to_location(geom) == {"latitude": 21.03, "longitude": 105.85}

    def test_result_has_exactly_two_keys(self):
        result = geometry_to_location(location_to_geometry(10, 20))
        assert set(result) == {"latitude", "longitude"}


class TestRoundTrip:
    @pytest.mark.parametrize(("lat", "lon"), PLACES)
    def test_roundtrip_is_lossless(self, lat, lon):
        result = geometry_to_location(location_to_geometry(lat, lon))
        assert result == {"latitude": lat, "longitude": lon}

    def test_high_precision_survives(self):
        lat, lon = 21.028511234567, 105.804817654321
        result = geometry_to_location(location_to_geometry(lat, lon))
        assert result["latitude"] == pytest.approx(lat, abs=1e-12)
        assert result["longitude"] == pytest.approx(lon, abs=1e-12)


class TestSingleConversionPoint:
    """SPEC mục 4: mọi nơi khác trong code phải gọi hai hàm này, không tự tạo WKT/Point thủ công."""

    def test_module_exports_exactly_the_two_helpers(self):
        assert set(geo.__all__) == {"location_to_geometry", "geometry_to_location"}

    @pytest.mark.parametrize(
        "pattern",
        [
            r"POINT\s*\(",
            r"WKTElement",
            r"ST_GeomFromText",
            r"ST_GeogFromText",
            r"\bfrom_shape\b",
            r"\bto_shape\b",
            r"\bshapely\b",
        ],
    )
    def test_no_manual_geometry_construction_outside_geo_module(self, pattern):
        offenders = []
        for path in APP_DIR.rglob("*.py"):
            if path == APP_DIR / "utils" / "geo.py":
                continue
            if re.search(pattern, path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(APP_DIR)))
        assert offenders == [], f"Tự tạo/đọc geometry ngoài utils/geo.py: {offenders}"
