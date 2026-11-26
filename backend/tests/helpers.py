"""Hàm và hằng số dùng chung cho test (không phải fixture)."""
from __future__ import annotations

import math
from typing import Any

from app.core.security import create_access_token
from app.models.enums import (
    AlertStatus,
    OutbreakStatus,
    PoultryType,
    RiskLevel,
    Severity,
    UserRole,
)

# Tên kiểu ENUM trong Postgres -> enum Python tương ứng (khớp migration ae01c4d0b231)
ENUM_TYPES: dict[str, type] = {
    "user_role": UserRole,
    "poultry_type": PoultryType,
    "outbreak_status": OutbreakStatus,
    "severity_level": Severity,
    "risk_level": RiskLevel,
    "alert_status": AlertStatus,
}

# Tâm ổ dịch dùng trong test (gần Đông Anh, Hà Nội)
CENTER_LAT = 21.1700
CENTER_LON = 105.8480


def offset_km(
    lat: float, lon: float, *, north_km: float = 0.0, east_km: float = 0.0
) -> tuple[float, float]:
    """Dịch một điểm theo hướng bắc/đông (km), dùng công thức độ dài 1 độ trên WGS84."""
    phi = math.radians(lat)
    m_per_deg_lat = 111132.92 - 559.82 * math.cos(2 * phi) + 1.175 * math.cos(4 * phi)
    m_per_deg_lon = (
        111412.84 * math.cos(phi) - 93.5 * math.cos(3 * phi) + 0.118 * math.cos(5 * phi)
    )
    return lat + north_km * 1000.0 / m_per_deg_lat, lon + east_km * 1000.0 / m_per_deg_lon


def point_at(north_km: float = 0.0, east_km: float = 0.0) -> dict[str, float]:
    """Toạ độ cách tâm ổ dịch (CENTER) north_km về phía bắc, east_km về phía đông.

    Trả về dict {"lat", "lon"} để truyền thẳng vào fixture make_farm / make_outbreak.
    """
    lat, lon = offset_km(CENTER_LAT, CENTER_LON, north_km=north_km, east_km=east_km)
    return {"lat": lat, "lon": lon}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Khoảng cách đại cầu (km) làm đối chứng độc lập với PostGIS."""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def farm_payload(_drop: tuple[str, ...] = (), **overrides: Any) -> dict[str, Any]:
    """JSON hợp lệ để POST /farms. `_drop` liệt kê trường cần bỏ đi."""
    data: dict[str, Any] = {
        "name": "Trại gà Đông Anh",
        "owner_name": "Nguyễn Văn An",
        "phone": "0912345678",
        "province": "Hà Nội",
        "district": "Đông Anh",
        "poultry_type": "chicken",
        "capacity": 1000,
        "location": {"latitude": 21.137, "longitude": 105.848},
    }
    data.update(overrides)
    for key in _drop:
        data.pop(key, None)
    return data


def outbreak_payload(_drop: tuple[str, ...] = (), **overrides: Any) -> dict[str, Any]:
    """JSON hợp lệ để POST /outbreaks. `_drop` liệt kê trường cần bỏ đi."""
    data: dict[str, Any] = {
        "virus_type": "H5N1",
        "province": "Hà Nội",
        "district": "Đông Anh",
        "cases_count": 100,
        "status": "active",
        "severity": "high",
        "location": {"latitude": CENTER_LAT, "longitude": CENTER_LON},
    }
    data.update(overrides)
    for key in _drop:
        data.pop(key, None)
    return data


def user_payload(_drop: tuple[str, ...] = (), **overrides: Any) -> dict[str, Any]:
    """JSON hợp lệ để POST /auth/register."""
    data: dict[str, Any] = {
        "email": "nguoidung@example.com",
        "full_name": "Nguyễn Thị Hoa",
        "password": "matkhau123",
    }
    data.update(overrides)
    for key in _drop:
        data.pop(key, None)
    return data


def auth_header(user_id: Any, role: str = "user") -> dict[str, str]:
    """Header Authorization: Bearer <JWT hợp lệ> cho user_id."""
    return {"Authorization": f"Bearer {create_access_token(str(user_id), role)}"}
