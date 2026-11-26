"""Test cấu hình (core/config.py) và các file cấu hình dự án theo SPEC mục 1. Không cần database."""
from pathlib import Path

import pytest

from app.core.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent


@pytest.fixture
def clean_env(monkeypatch):
    """Xoá mọi biến môi trường của Settings để kiểm tra giá trị mặc định."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    return monkeypatch


class TestSettings:
    def test_defaults(self, clean_env):
        s = Settings(_env_file=None)
        assert s.API_V1_STR == "/api/v1"
        assert s.DEFAULT_ALERT_RADIUS_KM == 5.0
        assert s.JWT_ALGORITHM == "HS256"
        assert s.JWT_TOKEN_EXPIRE_MINUTES == 60
        assert s.DATABASE_URL.startswith("postgresql+asyncpg://")
        assert s.TEST_DATABASE_URL.startswith("postgresql+asyncpg://")

    def test_test_database_is_separate_from_main_database_by_default(self, clean_env):
        s = Settings(_env_file=None)
        assert s.TEST_DATABASE_URL != s.DATABASE_URL

    def test_risk_thresholds_default_and_ordering(self, clean_env):
        s = Settings(_env_file=None)
        assert (s.RISK_CRITICAL_KM, s.RISK_HIGH_KM, s.RISK_MEDIUM_KM) == (1.0, 3.0, 5.0)
        assert s.RISK_CRITICAL_KM < s.RISK_HIGH_KM < s.RISK_MEDIUM_KM

    def test_env_variable_overrides_default(self, clean_env):
        clean_env.setenv("DEFAULT_ALERT_RADIUS_KM", "7.5")
        clean_env.setenv("RISK_CRITICAL_KM", "0.5")
        s = Settings(_env_file=None)
        assert s.DEFAULT_ALERT_RADIUS_KM == 7.5
        assert s.RISK_CRITICAL_KM == 0.5

    def test_unknown_env_variables_are_ignored(self, clean_env):
        clean_env.setenv("SOMETHING_UNRELATED", "x")
        Settings(_env_file=None)  # không ném lỗi (extra="ignore")


class TestCorsOrigins:
    def test_default_origins_are_the_vite_dev_server(self, clean_env):
        assert Settings(_env_file=None).cors_origin_list == [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]

    def test_whitespace_and_empty_items_are_cleaned(self, clean_env):
        clean_env.setenv("BACKEND_CORS_ORIGINS", " http://a.test , http://b.test ,, ")
        s = Settings(_env_file=None)
        assert s.BACKEND_CORS_ORIGINS == "http://a.test,http://b.test"
        assert s.cors_origin_list == ["http://a.test", "http://b.test"]

    def test_empty_value_gives_empty_list(self, clean_env):
        clean_env.setenv("BACKEND_CORS_ORIGINS", "")
        assert Settings(_env_file=None).cors_origin_list == []


class TestProjectFiles:
    """SPEC mục 1: docker-compose.yml, .env.example."""

    def test_env_example_declares_required_variables(self):
        path = ROOT_DIR / ".env.example"
        if not path.exists():
            pytest.skip(".env.example không có trong cây thư mục này")
        keys = {
            line.split("=", 1)[0].strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if "=" in line and not line.lstrip().startswith("#")
        }
        required = {
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_DB",
            "POSTGRES_TEST_DB",
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "DEFAULT_ALERT_RADIUS_KM",
        }
        assert required <= keys, f"Thiếu biến trong .env.example: {sorted(required - keys)}"

    def test_env_example_uses_asyncpg_and_5km_default(self):
        path = ROOT_DIR / ".env.example"
        if not path.exists():
            pytest.skip(".env.example không có trong cây thư mục này")
        content = path.read_text(encoding="utf-8")
        assert "postgresql+asyncpg://" in content
        assert "DEFAULT_ALERT_RADIUS_KM=5" in content

    def test_docker_compose_has_db_with_healthcheck_and_backend_waiting_for_it(self):
        path = ROOT_DIR / "docker-compose.yml"
        if not path.exists():
            pytest.skip("docker-compose.yml không có trong cây thư mục này")
        content = path.read_text(encoding="utf-8")
        assert "postgis/postgis:15-3.3" in content
        assert "pg_isready" in content
        assert "service_healthy" in content
        assert "alembic upgrade head" in content
        assert "uvicorn" in content
        assert "volumes:" in content

    def test_pytest_ini_uses_asyncio_auto_mode(self):
        content = (BACKEND_DIR / "pytest.ini").read_text(encoding="utf-8")
        assert "asyncio_mode = auto" in content
