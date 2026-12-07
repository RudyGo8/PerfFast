"""菜单迁移：软删除遗留空目录 `/perf-system`，并在有子菜单时保持不动。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

MIGRATION = Path(__file__).resolve().parents[1] / "app" / "alembic" / "versions" / "2026_12_19_menu_legacy_cleanup.py"


def _load():
    spec = importlib.util.spec_from_file_location("menu_legacy_cleanup", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def db():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "sys_menu",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("parent_id", sa.Integer),
        sa.Column("route_name", sa.String(64)),
        sa.Column("is_deleted", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("deleted_time", sa.DateTime),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO sys_menu (id, parent_id, route_name, is_deleted, deleted_time) VALUES "
                "(1, NULL, 'System', 0, NULL),"
                "(18, NULL, 'ModulePerfSystem', 0, NULL),"
                "(25, 1, 'User', 0, NULL),"
                "(65, 1, 'ModulePerfUser', 0, NULL)"
            )
        )
    try:
        yield engine
    finally:
        engine.dispose()


def _run(module, engine, action):
    with engine.begin() as connection:
        module.op = SimpleNamespace(get_bind=lambda: connection)
        getattr(module, action)()
    with engine.connect() as connection:
        return {
            row.id: (row.route_name, row.is_deleted, row.deleted_time)
            for row in connection.execute(sa.text("SELECT id, route_name, is_deleted, deleted_time FROM sys_menu"))
        }


def test_soft_deletes_only_the_empty_legacy_directory(db):
    module = _load()

    rows = _run(module, db, "upgrade")

    assert rows[18] == ("ModulePerfSystem", True, rows[18][2])
    assert rows[18][2] is not None, "软删除必须记录删除时间"
    assert {1, 25, 65} <= {menu_id for menu_id, (_, deleted, _) in rows.items() if not deleted}


def test_upgrade_is_idempotent(db):
    module = _load()
    first = _run(module, db, "upgrade")

    assert _run(module, db, "upgrade") == first


def test_keeps_legacy_directory_that_still_has_children(db):
    """仍有子菜单说明菜单树不是预期状态，交给人工核对，不做猜测性删除。"""
    module = _load()
    with db.begin() as connection:
        connection.execute(sa.text("UPDATE sys_menu SET parent_id = 18 WHERE id = 65"))

    rows = _run(module, db, "upgrade")

    assert not rows[18][1]
    assert not rows[65][1]


def test_downgrade_restores_the_directory(db):
    module = _load()
    _run(module, db, "upgrade")

    rows = _run(module, db, "downgrade")

    assert rows[18][0] == "ModulePerfSystem"
    assert not rows[18][1]
    assert rows[18][2] is None


def test_empty_database_is_a_no_op(db):
    module = _load()
    with db.begin() as connection:
        connection.execute(sa.text("DELETE FROM sys_menu"))

    assert _run(module, db, "upgrade") == {}
