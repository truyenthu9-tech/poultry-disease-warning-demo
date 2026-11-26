"""GeoJSON sau 1/7/2025 từ tinhthanhpho.com (CC BY 4.0)."""
import asyncio
import re
import unicodedata
from typing import Mapping

import httpx
from fastapi import HTTPException
from shapely.geometry import Point, shape

SOURCE = "https://tinhthanhpho.com/data"
OUTSIDE_COMMUNE = "Vị trí được chọn nằm ngoài địa giới hành chính của xã/phường đã chọn."
OUTSIDE_PROVINCE = "Vị trí được chọn nằm ngoài địa giới hành chính của tỉnh/thành phố đã chọn."
_collections = {}
_locks = {}


def _normalized(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).casefold().split())


async def _collection(province_code: str | None = None):
    key = province_code or "provinces"
    async with _locks.setdefault(key, asyncio.Lock()):
        if key not in _collections:
            filename = f"wards-{province_code}" if province_code else "provinces"
            try:
                async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
                    response = await client.get(f"{SOURCE}/{filename}.geojson")
                    response.raise_for_status()
                features = response.json()["features"]
                if not isinstance(features, list) or not features:
                    raise ValueError("Empty feature collection")
                by_name = {}
                codes = set()
                for feature in features:
                    properties = feature["properties"]
                    code = properties["code"]
                    name = _normalized(properties["name"])
                    geometry = feature["geometry"]
                    if (
                        feature["type"] != "Feature"
                        or not re.fullmatch(r"[0-9]{5}" if province_code else r"[0-9]{2}", code)
                        or code in codes or name in by_name
                        or geometry["type"] not in {"Polygon", "MultiPolygon"}
                        or not geometry["coordinates"]
                    ):
                        raise ValueError("Invalid boundary feature")
                    codes.add(code)
                    by_name[name] = feature
                if not province_code and len(codes) != 34:
                    raise ValueError("Unexpected province count")
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                raise HTTPException(503, "Không tải được dữ liệu địa giới hành chính. Vui lòng thử lại.") from exc
            _collections[key] = by_name
        return _collections[key]


async def get_boundaries(province: str, commune: str | None):
    provinces = await _collection()
    province_feature = provinces.get(_normalized(province or ""))
    if province_feature is None:
        raise HTTPException(422, "Tỉnh/thành phố chưa được xác định trong danh mục địa giới hiện hành.")

    features = [province_feature]
    if commune:
        wards = await _collection(province_feature["properties"]["code"])
        ward_feature = wards.get(_normalized(commune))
        if ward_feature is None:
            raise HTTPException(422, "Xã/phường không thuộc tỉnh/thành phố đã chọn.")
        features.append(ward_feature)
    return {"type": "FeatureCollection", "features": features}


async def validate_location(province: str, commune: str | None, location: Mapping | None):
    if location is None:
        raise HTTPException(422, "Vui lòng chọn tọa độ để xác thực địa giới hành chính.")
    boundaries = await get_boundaries(province, commune)
    if not covers_location(boundaries, location):
        raise HTTPException(422, OUTSIDE_COMMUNE if commune else OUTSIDE_PROVINCE)


def covers_location(boundaries, location: Mapping) -> bool:
    point = Point(location["longitude"], location["latitude"])
    return all(shape(feature["geometry"]).covers(point) for feature in boundaries["features"])
