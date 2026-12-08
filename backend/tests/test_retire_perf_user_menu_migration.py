"""菜单迁移：显示系统管理「用户管理」，隐藏已下线的绩效「用户管理」。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "app" / "alembic" / "versions" / "2026_12_20_retire_perf_user_menu.py"
SEED = ROOT / "sql" / "sys_menu.json"


def _load():
    spec = importlib.util.spec_from_file_location("retire_perf_user_menu", MIGRATION)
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
        sa.Column("route_name", sa.String(100)),
        sa.Column("hidden", sa.Boolean, nullable=False),
        sa.Column("order", sa.Integer, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("is_deleted", sa.Boolean, nullable=False),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO sys_menu (id, route_name, hidden, \"order\", description, is_deleted) VALUES "
                "(1, 'User', 1, 12, '初始化数据', 0),"
                "(2, 'ModulePerfUser', 0, 1, '业务管理入口，原路径保持兼容', 0),"
                "(3, 'Role', 0, 2, NULL, 0),"
                "(4, 'ModulePerfUser', 0, 1, '已软删除的旧记录', 1)"
            )
        )
    try:
        yield engine
    finally:
        engine.dispose()


def _run(module, engine, action: str) -> dict[int, tuple]:
    with engine.begin() as connection:
        module.op = SimpleNamespace(get_bind=lambda: connection)
        getattr(module, action)()
    with engine.connect() as connection:
        return {
            row.id: (row.hidden, row.order, row.description)
            for row in connection.execute(
                sa.text("SELECT id, hidden, \"order\", description FROM sys_menu")
            )
        }


def test_seed_matches_migration_target_state():
    module = _load()

    def find(nodes, route_name):
        for menu in nodes:
            if menu.get("route_name") == route_name:
                return menu
            if found := find(menu.get("children") or [], route_name):
                return found
        return None

    roots = json.loads(SEED.read_text(encoding="utf-8"))
    system_user = find(roots, "User")
    perf_user = find(roots, "ModulePerfUser")
    assert (system_user["hidden"], system_user["order"]) == (False, 1)
    assert perf_user["hidden"] is True
    assert perf_user["description"] == module.RETIRED_DESCRIPTION


def test_upgrade_swaps_visibility_and_leaves_other_rows_untouched(db):
    module = _load()

    rows = _run(module, db, "upgrade")

    assert rows[1] == (False, 1, "初始化数据")
    assert rows[2] == (True, 1, module.RETIRED_DESCRIPTION)
    assert rows[3] == (False, 2, None)
    assert rows[4] == (False, 1, "已软删除的旧记录")


def test_upgrade_is_idempotent(db):
    module = _load()
    first = _run(module, db, "upgrade")

    assert _run(module, db, "upgrade") == first


def test_downgrade_restores_previous_visibility(db):
    module = _load()
    before = _run(module, db, "downgrade")

    assert before[1] == (True, 12, "初始化数据")
    assert before[2] == (False, 1, "业务管理入口，原路径保持兼容")

    _run(module, db, "upgrade")
    assert _run(module, db, "downgrade") == before


def test_empty_database_is_a_no_op(db):
    module = _load()
    with db.begin() as connection:
        connection.execute(sa.text("DELETE FROM sys_menu"))

    assert _run(module, db, "upgrade") == {}
