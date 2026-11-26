"""Forward geocoding with explicitly enabled providers."""
import asyncio
import re
import unicodedata
from collections import OrderedDict, deque
from time import monotonic
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.schemas.common import Location
from app.services.administrative_boundaries import covers_location, get_boundaries


class GeocodingQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    address: str = Field(max_length=250)
    hamlet: str = Field(default="", max_length=150)
    commune: str = Field(min_length=1, max_length=100)
    province: str = Field(min_length=1, max_length=100)


class GeocodingResult(BaseModel):
    location: Location
    label: str
    match: Literal["house_number", "approximate"]
    provider: str


_cache = OrderedDict()
_requests = deque()
_daily = deque()
_last_requests = OrderedDict()


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


def _place_name(value: str) -> str:
    return re.sub(r"^(?:duong|pho|thon|ap|ban|khu pho|to dan pho|xa|phuong|dac khu|tinh|thanh pho) ", "", _normalize(value))


def _includes(text: str, name: str) -> bool:
    return bool(name) and f" {name} " in f" {text} "


def _consume(quota: deque, now: float, seconds: int, limit: int) -> None:
    while quota and now - quota[0] >= seconds:
        quota.popleft()
    if len(quota) >= limit:
        raise HTTPException(429, "Đã đạt giới hạn tìm vị trí. Vui lòng thử lại sau.")
    quota.append(now)


async def _geoapify(query: str):
    now = monotonic()
    _consume(_requests, now, 1, 4)
    _consume(_daily, now, 86400, 3000)
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
            response = await client.get(
                "https://api-eu.geoapify.com/v1/geocode/search",
                params={
                    "text": query, "filter": "countrycode:vn", "lang": "vi", "limit": 10,
                    "format": "json", "apiKey": settings.GEOAPIFY_API_KEY.get_secret_value(),
                },
            )
            if response.status_code == 429:
                raise HTTPException(429, "Dịch vụ tìm vị trí đang giới hạn yêu cầu. Vui lòng thử lại sau.")
            response.raise_for_status()
            results = response.json()["results"]
            if not isinstance(results, list):
                raise ValueError("Invalid geocoding response")
            return results
    except httpx.TimeoutException:
        raise HTTPException(504, "Dịch vụ tìm vị trí phản hồi quá lâu. Vui lòng thử lại.") from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise HTTPException(502, "Không kết nối được dịch vụ tìm vị trí. Vui lòng thử lại.") from None


PROVIDERS = {"geoapify": _geoapify}


def _choose(results, query, boundaries, provider):
    detail = _normalize(query.address)
    hamlet = _place_name(query.hamlet)
    localities = {_place_name(query.commune), _place_name(query.province)}
    number = re.match(r"^(?:so )?([0-9]+[a-z]?(?:[/-][0-9]+[a-z]?)*)\b", query.address.lower().replace("số ", "so "))
    house_number = _normalize(number[1]) if number else None
    approximate = None
    for record in results:
        if not isinstance(record, dict) or record.get("country_code") != "vn":
            continue
        street = _place_name(str(record.get("street") or ""))
        kind = record.get("result_type")
        if not isinstance(kind, str):
            continue
        street_match = _includes(detail, street)
        locality = _place_name(str(record.get("name") or record.get("address_line1") or record.get(kind) or ""))
        locality_match = locality and locality not in localities and locality in {hamlet, _place_name(query.address)}
        rank = record.get("rank")
        exact = (
            kind in {"building", "amenity"} and street_match and house_number
            and _normalize(str(record.get("housenumber") or "")) == house_number
            and isinstance(rank, dict) and rank.get("match_type") in {"full_match", "match_by_building"}
        )
        nearby = (
            (kind == "street" and street_match)
            or (kind in {"suburb", "district", "locality", "village", "hamlet"} and locality_match)
        )
        if not (exact or nearby) or not isinstance(record.get("formatted"), str):
            continue
        try:
            point = Location(latitude=record["lat"], longitude=record["lon"])
        except (KeyError, ValueError):
            continue
        if not covers_location(boundaries, point.model_dump()):
            continue
        result = GeocodingResult(
            location=point, label=record["formatted"], provider=provider,
            match="house_number" if exact else "approximate",
        )
        if exact:
            return result
        if approximate is None:
            approximate = result
    return approximate


async def geocode(query: GeocodingQuery, user_id) -> GeocodingResult | None:
    if not (query.address or query.hamlet):
        raise HTTPException(422, "Nhập địa chỉ chi tiết hoặc tên thôn/tổ dân phố để tìm.")
    provider = settings.GEOCODING_PROVIDER
    search = PROVIDERS.get(provider)
    if search is None or (provider == "geoapify" and not settings.GEOAPIFY_API_KEY.get_secret_value()):
        raise HTTPException(503, "Máy chủ chưa bật dịch vụ tìm vị trí theo địa chỉ.")

    now = monotonic()
    if now - _last_requests.get(user_id, float("-inf")) < 2:
        raise HTTPException(429, "Vui lòng đợi vài giây trước khi tìm lại.")
    _last_requests[user_id] = now
    _last_requests.move_to_end(user_id)
    if len(_last_requests) > 2048:
        _last_requests.popitem(last=False)

    cache_key = (provider, query.address, query.hamlet, query.commune, query.province)
    cached = _cache.get(cache_key)
    if cached and now < cached[0]:
        _cache.move_to_end(cache_key)
        return cached[1]

    boundaries = await get_boundaries(query.province, query.commune)
    locality = f"{query.commune}, {query.province}, Việt Nam"
    detail = ", ".join(filter(None, (query.address, query.hamlet, locality)))
    road = re.search(r"(?:^|[\s,])((?:đường|phố)\s+[^,]+)", query.address, re.IGNORECASE)
    fallback = road[1] if road else re.sub(r"^(?:số\s+)?\d+[a-z]?(?:[/\-]\d+[a-z]?)*[\s,]+", "", query.address, flags=re.IGNORECASE)
    fallbacks = dict.fromkeys(filter(None, (fallback if fallback != query.address else "", query.hamlet)))
    searches = dict.fromkeys([detail, *(f"{candidate}, {locality}" for candidate in fallbacks)])
    result = None
    timeout_error = None
    try:
        async with asyncio.timeout(16):
            for search_text in searches:
                try:
                    records = await search(search_text)
                except HTTPException as exc:
                    if exc.status_code != 504:
                        raise
                    timeout_error = exc
                    continue
                result = _choose(records, query, boundaries, provider)
                if result is not None:
                    break
    except TimeoutError:
        raise HTTPException(504, "Dịch vụ tìm vị trí phản hồi quá lâu. Vui lòng thử lại.") from None
    if result is None and timeout_error is not None:
        raise timeout_error

    _cache[cache_key] = (monotonic() + 900, result)
    _cache.move_to_end(cache_key)
    if len(_cache) > 512:
        _cache.popitem(last=False)
    return result
