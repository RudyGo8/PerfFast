"""菜单迁移：考核组织/飞书组织树迁到当前种子父级，保留人工名称。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import asyncpg

MIGRATION = Path(__file__).resolve().parents[1] / "app" / "alembic" / "versions" / "2026_12_07_menu_org_move.py"


def _load():
    spec = importlib.util.spec_from_file_location("menu_org_move", MIGRATION)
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
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("title", sa.String(50)),
        sa.Column("route_name", sa.String(64)),
        sa.Column("is_deleted", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    sa.Table(
        "sys_role_menus",
        metadata,
        sa.Column("role_id", sa.Integer, primary_key=True),
        sa.Column("menu_id", sa.Integer, primary_key=True),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO sys_menu (id, parent_id, name, title, route_name, is_deleted) VALUES "
                "(1, NULL, '系统管理', '系统管理', 'System', 0),"
                "(17, NULL, '运营管理', '运营管理', 'ModulePerfOps', 0),"
                "(22, 1, '组织架构', '组织架构', 'Dept', 0),"
                "(261, NULL, '数据中心', '数据中心', 'ModulePerfDataCenter', 0),"
                "(68, 1, '飞书组织树', '飞书组织树', 'ModulePerfFeishu', 0)"
            )
        )
        connection.execute(sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (7, 22), (7, 68)"))
    try:
        yield engine
    finally:
        engine.dispose()


def _move(module, engine):
    with engine.begin() as connection:
        module.op = SimpleNamespace(get_bind=lambda: connection)
        module.upgrade()
    with engine.connect() as connection:
        rows = {
            row.route_name: row
            for row in connection.execute(
                sa.text("SELECT id, parent_id, name, title, route_name FROM sys_menu WHERE route_name IN ('Dept', 'ModulePerfFeishu')")
            )
        }
        grants = set(connection.execute(sa.text("SELECT role_id, menu_id FROM sys_role_menus")).tuples())
    return rows, grants


def test_moves_menus_and_grants_new_parent(db):
    module = _load()
    rows, grants = _move(module, db)

    assert rows["Dept"].parent_id == 17
    assert rows["Dept"].name == "考核组织" and rows["Dept"].title == "考核组织"
    assert rows["ModulePerfFeishu"].parent_id == 261
    # 持有子菜单的角色必须同时拿到新父级，否则菜单树挂不上
    assert (7, 17) in grants and (7, 261) in grants

    rows, grants = _move(module, db)
    assert rows["Dept"].parent_id == 17
    assert len(grants) == 4  # 幂等：不重复插入授权


def test_keeps_manual_menu_name(db):
    module = _load()
    with db.begin() as connection:
        connection.execute(sa.text("UPDATE sys_menu SET name = '自定义组织', title = '自定义组织' WHERE id = 22"))

    rows, _ = _move(module, db)

    assert rows["Dept"].parent_id == 17
    assert rows["Dept"].name == "自定义组织" and rows["Dept"].title == "自定义组织"


def test_parent_grant_binds_integer_ids_for_asyncpg():
    compiled = _load().GRANT_PARENT.compile(dialect=asyncpg.dialect())

    assert isinstance(compiled.binds["parent_id"].type, sa.Integer)
    assert isinstance(compiled.binds["child_id"].type, sa.Integer)
