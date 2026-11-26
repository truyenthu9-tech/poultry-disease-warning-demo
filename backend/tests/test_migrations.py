"""Test Alembic migration khởi tạo (SPEC mục 2): ENUM Postgres, bảng, chỉ mục GiST, ràng buộc."""
import asyncio
import importlib.util
import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models import Base
from tests.conftest import resolve_test_database_url
from tests.helpers import ENUM_TYPES

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_FILE = BACKEND_DIR / "alembic" / "versions" / "ae01c4d0b231_init.py"
TABLES = {"users", "farms", "outbreaks", "alerts"}


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def load_migration():
    spec = importlib.util.spec_from_file_location("init_migration", MIGRATION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestMigrationDefinition:
    """Không cần database."""

    def test_single_head_and_initial_revision(self):
        script = ScriptDirectory.from_config(alembic_config())
        assert script.get_heads() == ["c4d8a1f7b9e2"]
        assert load_migration().down_revision is None

    def test_enum_labels_match_python_enums(self):
        migration = load_migration()
        in_migration = {e.name: list(e.enums) for e in migration.ALL_ENUMS}
        in_code = {name: [m.value for m in cls] for name, cls in ENUM_TYPES.items()}
        assert in_migration == in_code

    def test_models_use_exactly_the_migrated_enum_types(self):
        used = {}
        for table in Base.metadata.tables.values():
            for column in table.columns:
                if isinstance(column.type, sa.Enum):
                    used[column.type.name] = list(column.type.enums)
        assert used == {name: [m.value for m in cls] for name, cls in ENUM_TYPES.items()}

    def test_models_define_the_four_tables(self):
        assert set(Base.metadata.tables) == TABLES

    def test_geometry_columns_declare_gist_index(self):
        for table in ("farms", "outbreaks"):
            assert Base.metadata.tables[table].c.location.type.spatial_index is True

    def test_models_declare_unique_alert_constraint(self):
        names = {c.name for c in Base.metadata.tables["alerts"].constraints}
        assert "uq_alert_outbreak_farm" in names


def _run(coro):
    return asyncio.run(coro)


async def _admin_execute(url, statement):
    engine = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(sa.text(statement))
    finally:
        await engine.dispose()


async def _snapshot(url):
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            q = lambda sql: conn.execute(sa.text(sql))  # noqa: E731
            tables = {r[0] for r in await q(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public'")}
            enums = {r[0]: list(r[1]) for r in await q(
                "SELECT t.typname, array_agg(e.enumlabel::text ORDER BY e.enumsortorder) "
                "FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid GROUP BY t.typname")}
            indexes = {r[0]: r[1] for r in await q(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public'")}
            columns = {}
            for table, column, nullable in await q(
                "SELECT table_name, column_name, is_nullable FROM information_schema.columns "
                "WHERE table_schema='public'"):
                columns.setdefault(table, {})[column] = nullable == "YES"
            fks = {r[0]: r[1] for r in await q(
                "SELECT conname, confdeltype::text FROM pg_constraint WHERE contype='f'")}
            uniques = {r[0] for r in await q("SELECT conname FROM pg_constraint WHERE contype='u'")}
            postgis = (await q("SELECT 1 FROM pg_extension WHERE extname='postgis'")).scalar()
        return {"tables": tables, "enums": enums, "indexes": indexes, "columns": columns,
                "fks": fks, "uniques": uniques, "postgis": postgis}
    finally:
        await engine.dispose()


@pytest.mark.migration
def test_alembic_upgrade_and_downgrade_on_scratch_database(monkeypatch):
    """Chạy `alembic upgrade head` rồi `downgrade base` trên database tạm, không đụng DB thật/test."""
    test_url = make_url(resolve_test_database_url())
    scratch_name = f"{test_url.database}_migration"
    assert re.fullmatch(r"[A-Za-z0-9_]+", scratch_name)
    scratch_url = test_url.set(database=scratch_name)

    try:
        _run(_admin_execute(test_url, f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)'))
        _run(_admin_execute(test_url, f'CREATE DATABASE "{scratch_name}"'))
    except OSError as exc:
        pytest.skip(f"Không kết nối được PostgreSQL: {exc}")

    monkeypatch.setattr(settings, "DATABASE_URL", scratch_url.render_as_string(hide_password=False))
    try:
        command.upgrade(alembic_config(), "head")
        up = _run(_snapshot(scratch_url))

        assert up["postgis"] == 1
        assert TABLES <= up["tables"] and "alembic_version" in up["tables"]
        for name, cls in ENUM_TYPES.items():
            assert up["enums"].get(name) == [m.value for m in cls], f"enum {name} sai"

        # cột & nullable của DB sau migration phải khớp model (phát hiện lệch migration/model)
        for table in TABLES:
            expected = {c.name: c.nullable for c in Base.metadata.tables[table].columns}
            assert up["columns"][table] == expected, f"bảng {table} lệch model"

        for name in ("idx_farms_location", "idx_farms_location_geog", "idx_outbreaks_location"):
            assert name in up["indexes"] and "gist" in up["indexes"][name].lower(), f"thiếu GiST {name}"
        assert "geography" in up["indexes"]["idx_farms_location_geog"].lower()
        assert "uq_alert_outbreak_farm" in up["uniques"]
        cascade = [rule for name, rule in up["fks"].items() if name.startswith("alerts_")]
        assert len(cascade) == 2 and set(cascade) == {"c"}  # ON DELETE CASCADE cho cả hai FK

        command.downgrade(alembic_config(), "base")
        down = _run(_snapshot(scratch_url))
        assert TABLES.isdisjoint(down["tables"])
        assert set(ENUM_TYPES).isdisjoint(down["enums"]), "downgrade phải xoá cả ENUM"
    finally:
        _run(_admin_execute(test_url, f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)'))
