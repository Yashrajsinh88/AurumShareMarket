from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import MetaData, Table, create_engine, inspect, select


def _migration(name: str) -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / name
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_alert_migration_preserves_ids_status_and_null_identity(tmp_path: Path) -> None:
    original = _migration("20260821_0010_phase10_alert_center.py")
    hardened = _migration("20261210_0011_alert_delivery_integrity.py")
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    ids = [uuid4(), uuid4()]
    reference = uuid4()
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            original.upgrade()
            table = Table("alert_events", MetaData(), autoload_with=connection)
            for alert_id in ids:
                connection.execute(
                    table.insert().values(
                        id=alert_id.hex,
                        source_type="NEWS",
                        reference_id=reference.hex,
                        instrument=None,
                        alert_type="NEWS_IMPACT",
                        severity="HIGH",
                        title="Legacy alert",
                        message="Evidence",
                        triggered_at=datetime(2026, 8, 1, tzinfo=UTC),
                        status="ACKNOWLEDGED",
                        payload={},
                    )
                )
            hardened.upgrade()
        upgraded = Table("alert_events", MetaData(), autoload_with=connection)
        rows = connection.execute(select(upgraded)).mappings().all()
        assert {row["id"] for row in rows} == {item.hex for item in ids}
        assert all(row["status"] == "ACKNOWLEDGED" for row in rows)
        assert len({row["dedup_key"] for row in rows}) == 2
        constraints = inspect(connection).get_unique_constraints("alert_events")
        assert any(item["column_names"] == ["dedup_key"] for item in constraints)
        # Downgrade must preserve data; archive the duplicate explicitly in this test.
        connection.execute(upgraded.delete().where(upgraded.c.id == ids[1].hex))
        with Operations.context(MigrationContext.configure(connection)):
            hardened.downgrade()
        assert "dedup_key" not in {
            column["name"] for column in inspect(connection).get_columns("alert_events")
        }
    engine.dispose()
