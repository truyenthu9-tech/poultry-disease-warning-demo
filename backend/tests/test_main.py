"""Test app FastAPI: health, root, OpenAPI, danh sách route, CORS, lifespan. Không cần database."""
import pytest

from app.core.config import settings

EXPECTED_ROUTES = {
    "/api/v1/auth/register": {"post"},
    "/api/v1/auth/login": {"post"},
    "/api/v1/auth/me": {"get", "put"},
    "/api/v1/farms": {"get", "post"},
    "/api/v1/farms/{farm_id}": {"get", "put", "delete"},
    "/api/v1/outbreaks": {"get", "post"},
    "/api/v1/outbreaks/{outbreak_id}": {"get", "put", "delete"},
    "/api/v1/outbreaks/{outbreak_id}/nearby-farms": {"get"},
    "/api/v1/alerts": {"get", "post"},
    "/api/v1/alerts/{alert_id}": {"get", "put", "delete"},
    "/api/v1/alerts/{alert_id}/acknowledge": {"patch"},
    "/api/v1/alerts/outbreaks/{outbreak_id}/generate": {"post"},
    "/api/v1/geo/farms/around": {"post"},
    "/health": {"get"},
    "/": {"get"},
}


class TestBasicEndpoints:
    async def test_health(self, app_client):
        r = await app_client.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "healthy", "service": settings.PROJECT_NAME, "version": settings.VERSION}

    async def test_root_points_to_docs(self, app_client):
        r = await app_client.get("/")
        assert r.status_code == 200
        body = r.json()
        assert body["name"] == settings.PROJECT_NAME
        assert body["docs_url"] == "/api/v1/docs" and body["redoc_url"] == "/api/v1/redoc"

    async def test_unknown_path_returns_404(self, app_client):
        assert (await app_client.get("/khong-ton-tai")).status_code == 404


class TestOpenApi:
    async def test_swagger_ui_is_served(self, app_client):
        r = await app_client.get("/api/v1/docs")
        assert r.status_code == 200 and "swagger" in r.text.lower()

    async def test_redoc_is_served(self, app_client):
        assert (await app_client.get("/api/v1/redoc")).status_code == 200

    async def test_openapi_json_metadata(self, app_client):
        r = await app_client.get("/api/v1/openapi.json")
        assert r.status_code == 200
        info = r.json()["info"]
        assert info["title"] == settings.PROJECT_NAME and info["version"] == settings.VERSION

    async def test_every_expected_route_and_method_is_registered(self, app_client):
        paths = (await app_client.get("/api/v1/openapi.json")).json()["paths"]
        missing = {p: sorted(m - set(paths.get(p, {}))) for p, m in EXPECTED_ROUTES.items()
                   if not m <= set(paths.get(p, {}))}
        assert missing == {}

    async def test_list_endpoints_document_pagination_limits(self, app_client):
        paths = (await app_client.get("/api/v1/openapi.json")).json()["paths"]
        for path in ("/api/v1/farms", "/api/v1/outbreaks", "/api/v1/alerts"):
            params = {p["name"]: p["schema"] for p in paths[path]["get"]["parameters"]}
            assert params["page"]["minimum"] == 1
            assert params["page_size"]["minimum"] == 1 and params["page_size"]["maximum"] == 100
            assert params["page_size"]["default"] == 20


class TestCors:
    async def test_allowed_origin_preflight(self, app_client):
        origin = settings.cors_origin_list[0]
        r = await app_client.options("/api/v1/farms", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == origin

    async def test_simple_request_gets_cors_header(self, app_client):
        origin = settings.cors_origin_list[0]
        r = await app_client.get("/health", headers={"Origin": origin})
        assert r.headers["access-control-allow-origin"] == origin

    async def test_disallowed_origin_gets_no_cors_header(self, app_client):
        r = await app_client.get("/health", headers={"Origin": "http://evil.example"})
        assert "access-control-allow-origin" not in r.headers


class TestLifespan:
    async def test_startup_calls_init_db_and_shutdown_closes_engine(self, monkeypatch):
        import app.main as main

        calls = []

        async def fake_init():
            calls.append("init")

        async def fake_close():
            calls.append("close")

        monkeypatch.setattr(main, "init_db", fake_init)
        monkeypatch.setattr(main, "close_db", fake_close)
        async with main.lifespan(main.app):
            assert calls == ["init"]
        assert calls == ["init", "close"]

    async def test_app_still_starts_when_database_is_down(self, monkeypatch):
        import app.main as main

        closed = []

        async def broken_init():
            raise ConnectionRefusedError("db down")

        async def fake_close():
            closed.append(True)

        monkeypatch.setattr(main, "init_db", broken_init)
        monkeypatch.setattr(main, "close_db", fake_close)
        async with main.lifespan(main.app):
            pass  # không ném lỗi: vẫn cho xem /docs khi DB chưa sẵn sàng
        assert closed == [True]
