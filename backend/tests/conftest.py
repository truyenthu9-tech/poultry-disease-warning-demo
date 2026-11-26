"""Fixture dùng chung cho toàn bộ test (backend/tests/conftest.py).

Cách hoạt động:
- Test chạy trên database riêng đọc từ TEST_DATABASE_URL, không đụng tới dữ liệu thật.
- Đầu phiên test, database test được tạo nếu chưa có, làm sạch schema rồi chạy alembic upgrade head,
  nên migration cũng được kiểm tra luôn (kiểu ENUM của Postgres chỉ do migration tạo).
- Mỗi test dùng một kết nối mới và dữ liệu được xóa sạch sau khi test xong.
- Client gọi thẳng vào app FastAPI qua httpx, và get_db được thay bằng session của DB test.
- Nếu không kết nối được PostgreSQL thì các test cần DB sẽ được bỏ qua, test thuần Python vẫn chạy.
"""
import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.main import app
from app.models import User, UserRole  # import đủ model để Base.metadata có mọi bảng

ADMIN = {"email": "admin@example.com", "password": "admin12345", "full_name": "Admin Test"}
USER = {"email": "user@example.com", "password": "user12345", "full_name": "User Test"}

_db_state: dict[str, Any] = {"ready": False, "error": None}


BACKEND_DIR = Path(__file__).resolve().parents[1]


async def _reset_database() -> None:
    """Tạo DB test nếu chưa có rồi làm sạch schema public."""
    url = make_url(settings.TEST_DATABASE_URL)
    test_db = url.database

    admin_engine = create_async_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    try:
        async with admin_engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": test_db}
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{test_db}"'))
    finally:
        await admin_engine.dispose()

    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
    finally:
        await engine.dispose()


def _prepare_database() -> None:
    asyncio.run(_reset_database())
    # alembic/env.py đọc DATABASE_URL, nên trỏ nó sang DB test cho tiến trình con
    env = {**os.environ, "DATABASE_URL": settings.TEST_DATABASE_URL}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade head lỗi:\n{result.stderr[-1500:]}")


@pytest.fixture(scope="session")
def database_ready() -> bool:
    """Chuẩn bị DB test đúng một lần cho cả phiên. Hàm đồng bộ nên không vướng event loop."""
    if not _db_state["ready"] and _db_state["error"] is None:
        try:
            _prepare_database()
            _db_state["ready"] = True
        except Exception as exc:  # không có PostgreSQL hoặc sai TEST_DATABASE_URL
            _db_state["error"] = exc
    if _db_state["error"] is not None:
        pytest.skip(f"Không kết nối được database test: {_db_state['error']}")
    return True


@pytest_asyncio.fixture
async def db_engine(database_ready: bool):
    engine = create_async_engine(settings.TEST_DATABASE_URL, poolclass=NullPool)
    yield engine
    # Xóa sạch dữ liệu sau mỗi test để các test độc lập với nhau
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncIterator[AsyncSession]:
    """Session nối vào DB test, dùng để tạo hoặc kiểm tra dữ liệu trực tiếp."""
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as session:
        yield session


@pytest_asyncio.fixture
async def client(db_engine) -> AsyncIterator[httpx.AsyncClient]:
    """Client gọi thẳng vào app, mọi request dùng DB test."""
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


async def _create_user(db: AsyncSession, data: dict[str, str], role: UserRole) -> User:
    user = User(
        email=data["email"],
        full_name=data["full_name"],
        password=hash_password(data["password"]),
        role=role,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def get_token(client: httpx.AsyncClient, email: str, password: str) -> str:
    """Đăng nhập và trả về access token."""
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession) -> User:
    return await _create_user(db_session, ADMIN, UserRole.ADMIN)


@pytest_asyncio.fixture
async def normal_user(db_session: AsyncSession) -> User:
    return await _create_user(db_session, USER, UserRole.USER)


@pytest_asyncio.fixture
async def auth_headers(client: httpx.AsyncClient, admin_user: User) -> dict[str, str]:
    """Header Authorization của admin."""
    token = await get_token(client, ADMIN["email"], ADMIN["password"])
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def user_headers(client: httpx.AsyncClient, normal_user: User) -> dict[str, str]:
    """Header Authorization của người dùng thường."""
    token = await get_token(client, USER["email"], USER["password"])
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def farm() -> dict[str, Any]:
    """Payload tạo trang trại theo schema hiện tại (POST /api/v1/farms)."""
    return {
        "name": "Trại gà thử nghiệm",
        "owner_name": "Nguyễn Văn A",
        "phone": "0912345678",
        "email": "chutrai@example.com",
        "address": "Thôn Trại Mới, Xã Tân Hòa",
        "province": "Hà Nội",
        "district": "Phú Xuyên",
        "poultry_type": "chicken",
        "capacity": 1000,
        "location": {"latitude": 20.73, "longitude": 105.91},
    }


@pytest.fixture
def outbreak() -> dict[str, Any]:
    """Payload tạo ổ dịch theo schema hiện tại (POST /api/v1/outbreaks)."""
    return {
        "virus_type": "H5N1",
        "province": "Hà Nội",
        "district": "Phú Xuyên",
        "cases_count": 100,
        "severity": "high",
        "status": "active",
        "radius_km": 5,
        "location": {"latitude": 20.74, "longitude": 105.91},
    }


__all__ = [
    "client", "db_session", "db_engine", "admin_user", "normal_user",
    "auth_headers", "user_headers", "farm", "outbreak", "get_token",
]
