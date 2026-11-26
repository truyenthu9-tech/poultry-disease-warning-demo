"""Test cơ sở đánh giá nguy cơ, xác nhận ổ dịch và nhập dữ liệu từ nguồn bên ngoài."""
import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.alert import Alert
from app.models.enums import RiskLevel, Severity
from app.models.outbreak import Outbreak
from app.services import crawler_service
from app.services.crawler_service import FeedError, fetch_feed, parse_feed_payload, run_import
from app.services.risk_service import ADVISORY_NOTICE, assess_risk, distance_risk

API = "/api/v1"
FEED_URL = "https://feed.example.test/outbreaks.json"
ORDER = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]


def report(external_id="HN-001", **kw):
    data = {
        "external_id": external_id, "virus_type": "H5N1", "province": "Hà Nội", "district": "Đông Anh",
        "latitude": 20.74, "longitude": 105.91, "cases_count": 50,
        "reported_date": "2026-11-10T08:00:00+07:00", "source_url": "https://feed.example.test/HN-001",
    }
    data.update(kw)
    return data


def mock_client(payload=None, *, status=200, content=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if content is not None:
            return httpx.Response(status, content=content)
        return httpx.Response(status, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# --------------------------------------------------------------------------- #
# Đánh giá nguy cơ
# --------------------------------------------------------------------------- #
class TestAssessRisk:
    @pytest.mark.parametrize("severity", list(Severity))
    @pytest.mark.parametrize("distance", [0.1, 0.9, 1.5, 2.9, 3.5, 4.9, 6.0, 20.0])
    def test_severity_never_lowers_risk(self, distance, severity):
        final = assess_risk(distance, severity).level
        assert ORDER.index(final) >= ORDER.index(distance_risk(distance))

    @pytest.mark.parametrize(
        ("severity", "expected"),
        [
            (Severity.LOW, RiskLevel.LOW),
            (Severity.MEDIUM, RiskLevel.LOW),
            (Severity.HIGH, RiskLevel.MEDIUM),
            (Severity.CRITICAL, RiskLevel.HIGH),
        ],
    )
    def test_severity_sets_a_floor_for_far_farms(self, severity, expected):
        assert assess_risk(20.0, severity).level == expected

    def test_close_farm_is_critical_even_for_low_severity(self):
        assert assess_risk(0.5, Severity.LOW).level == RiskLevel.CRITICAL

    def test_basis_explains_factors_and_limits(self):
        basis = assess_risk(2.0, Severity.HIGH).basis
        assert "2.00 km" in basis and "Cao" in basis
        assert "Chưa xét" in basis  # nói rõ những yếu tố chưa được xét

    def test_notice_says_it_is_not_an_official_directive(self):
        assert "không phải" in ADVISORY_NOTICE and "thú y" in ADVISORY_NOTICE


# --------------------------------------------------------------------------- #
# Đọc và kiểm tra nguồn dữ liệu
# --------------------------------------------------------------------------- #
class TestParseFeed:
    def test_valid_reports_and_invalid_ones_are_counted_not_fatal(self):
        reports, invalid, errors = parse_feed_payload(
            [report("A"), report("B", latitude=999), report("C", virus_type=""), {"x": 1}]
        )
        assert [r.external_id for r in reports] == ["A"]
        assert invalid == 3 and len(errors) == 3

    def test_accepts_items_wrapper(self):
        reports, invalid, _ = parse_feed_payload({"items": [report()]})
        assert len(reports) == 1 and invalid == 0

    @pytest.mark.parametrize("payload", [{"foo": 1}, "text", 42, None])
    def test_rejects_wrong_shape(self, payload):
        with pytest.raises(FeedError):
            parse_feed_payload(payload)

    def test_naive_date_is_treated_as_utc(self):
        [r], _, _ = parse_feed_payload([report(reported_date="2026-11-10T08:00:00")])
        assert r.reported_date.tzinfo is not None

    def test_non_http_source_url_is_rejected(self):
        _, invalid, _ = parse_feed_payload([report(source_url="javascript:alert(1)")])
        assert invalid == 1


class TestFetchFeed:
    async def test_success(self):
        async with mock_client([report()]) as client:
            reports, invalid, _ = await fetch_feed(FEED_URL, client=client)
        assert len(reports) == 1 and invalid == 0

    async def test_http_error_becomes_feed_error_without_leaking_url(self):
        async with mock_client([], status=500) as client:
            with pytest.raises(FeedError) as exc:
                await fetch_feed(FEED_URL + "?token=bi-mat", client=client)
        assert "bi-mat" not in str(exc.value)

    async def test_non_json_becomes_feed_error(self):
        async with mock_client(content=b"<html>khong phai json</html>") as client:
            with pytest.raises(FeedError):
                await fetch_feed(FEED_URL, client=client)

    async def test_oversized_response_is_rejected(self, monkeypatch):
        monkeypatch.setattr(settings, "OUTBREAK_FEED_MAX_BYTES", 10)
        async with mock_client([report()]) as client:
            with pytest.raises(FeedError):
                await fetch_feed(FEED_URL, client=client)


class TestCollect:
    async def test_no_source_configured_returns_nothing(self, monkeypatch):
        monkeypatch.setattr(settings, "OUTBREAK_FEED_URLS", "")
        assert await crawler_service.crawl_outbreaks() == []
        result = await crawler_service.collect_reports()
        assert result.sources == 0 and result.reports == []

    async def test_failing_source_does_not_block_the_others(self, monkeypatch):
        monkeypatch.setattr(settings, "OUTBREAK_FEED_URLS", "https://a.example.test/x,https://b.example.test/y")

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "a.example.test":
                return httpx.Response(500)
            return httpx.Response(200, json=[report("B-1")])

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await crawler_service.collect_reports(client)
        assert [(s, r.external_id) for s, r in result.reports] == [("feed:b.example.test", "B-1")]
        assert len(result.errors) == 1 and result.errors[0].startswith("feed:a.example.test")


# --------------------------------------------------------------------------- #
# Nhập vào DB, xác nhận và tạo cảnh báo
# --------------------------------------------------------------------------- #
async def _import(db_session, monkeypatch, items):
    monkeypatch.setattr(settings, "OUTBREAK_FEED_URLS", FEED_URL)
    async with mock_client(items) as client:
        return await run_import(db_session, client)


async def test_import_creates_unverified_outbreaks_and_is_idempotent(db_session, monkeypatch):
    summary = await _import(db_session, monkeypatch, [report("A"), report("B"), report("X", latitude=999)])
    assert (summary["sources_configured"], summary["fetched"], summary["created"]) == (1, 2, 2)
    assert summary["invalid"] == 1 and summary["duplicates"] == 0

    rows = (await db_session.execute(select(Outbreak))).scalars().all()
    assert len(rows) == 2
    assert all(o.verified is False and o.verified_at is None for o in rows)
    assert {o.source for o in rows} == {"feed:feed.example.test"}
    assert all(o.severity == Severity.MEDIUM for o in rows)  # cán bộ chỉnh khi xác nhận

    again = await _import(db_session, monkeypatch, [report("A"), report("B"), report("C")])
    assert (again["created"], again["duplicates"]) == (1, 2)


async def test_import_never_creates_alerts(client, auth_headers, db_session, monkeypatch, farm):
    assert (await client.post(f"{API}/farms", json=farm, headers=auth_headers)).status_code == 201
    await _import(db_session, monkeypatch, [report("A")])
    assert (await db_session.execute(select(Alert))).scalars().all() == []
    assert (await client.get(f"{API}/alerts", headers=auth_headers)).json() == []


async def test_unverified_outbreak_cannot_generate_alerts_until_verified(
    client, auth_headers, db_session, monkeypatch, farm
):
    assert (await client.post(f"{API}/farms", json=farm, headers=auth_headers)).status_code == 201
    await _import(db_session, monkeypatch, [report("A")])
    outbreak_id = (await client.get(f"{API}/outbreaks", params={"verified": "false"}, headers=auth_headers)).json()[0]["id"]

    r = await client.post(f"{API}/alerts/outbreaks/{outbreak_id}/generate", headers=auth_headers)
    assert r.status_code == 409

    r = await client.post(f"{API}/outbreaks/{outbreak_id}/verify", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["verified"] is True and body["verified_at"] is not None

    r = await client.post(f"{API}/alerts/outbreaks/{outbreak_id}/generate", headers=auth_headers)
    assert r.status_code == 201 and len(r.json()) == 1
    alert = r.json()[0]
    assert alert["risk_basis"] and "Kết luận" in alert["risk_basis"]


async def test_manual_alert_for_unverified_outbreak_is_rejected(
    client, auth_headers, db_session, monkeypatch, farm
):
    farm_id = (await client.post(f"{API}/farms", json=farm, headers=auth_headers)).json()["id"]
    await _import(db_session, monkeypatch, [report("A")])
    outbreak_id = (await client.get(f"{API}/outbreaks", headers=auth_headers)).json()[0]["id"]
    r = await client.post(
        f"{API}/alerts",
        json={"outbreak_id": outbreak_id, "farm_id": farm_id, "risk_level": "high", "message": "Thử nghiệm"},
        headers=auth_headers,
    )
    assert r.status_code == 409


async def test_manual_outbreak_is_verified_and_manual_alert_has_basis(client, auth_headers, farm, outbreak):
    farm_id = (await client.post(f"{API}/farms", json=farm, headers=auth_headers)).json()["id"]
    created = (await client.post(f"{API}/outbreaks", json=outbreak, headers=auth_headers)).json()
    assert created["verified"] is True and created["source"] == "manual" and created["verified_at"]

    r = await client.post(
        f"{API}/alerts",
        json={"outbreak_id": created["id"], "farm_id": farm_id, "risk_level": "high", "message": "Cảnh báo tay"},
        headers=auth_headers,
    )
    assert r.status_code == 201 and "thủ công" in r.json()["risk_basis"]


async def test_severity_raises_alert_level_for_far_farm(client, auth_headers, farm, outbreak):
    # Trang trại cách ổ dịch khoảng 6,7 km nên theo khoảng cách chỉ là mức thấp
    far = {**farm, "location": {"latitude": 20.80, "longitude": 105.91}}
    await client.post(f"{API}/farms", json=far, headers=auth_headers)
    o = (await client.post(f"{API}/outbreaks", json={**outbreak, "radius_km": 10, "severity": "critical"},
                           headers=auth_headers)).json()
    [alert] = (await client.post(f"{API}/alerts/outbreaks/{o['id']}/generate", headers=auth_headers)).json()
    assert alert["distance_km"] > 5
    assert alert["risk_level"] == "high"  # ổ dịch nghiêm trọng thì không xếp thấp


async def test_import_and_verify_require_staff(client, user_headers, auth_headers, outbreak):
    assert (await client.post(f"{API}/outbreaks/import", headers=user_headers)).status_code == 403
    created = (await client.post(f"{API}/outbreaks", json=outbreak, headers=auth_headers)).json()
    assert (await client.post(f"{API}/outbreaks/{created['id']}/verify", headers=user_headers)).status_code == 403
    assert (await client.post(f"{API}/outbreaks/import")).status_code == 401


async def test_import_endpoint_without_sources_reports_zero(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "OUTBREAK_FEED_URLS", "")
    r = await client.post(f"{API}/outbreaks/import", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"sources_configured": 0, "fetched": 0, "created": 0, "duplicates": 0,
                        "invalid": 0, "errors": []}
