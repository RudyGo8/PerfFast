"""战略仪表盘导出按钮权限：种子与迁移一致，迁移幂等。"""

import json
from importlib import import_module
from pathlib import Path

import sqlalchemy as sa

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel

migration = import_module("app.alembic.versions.2026_12_27_1200_strategy_dashboard_export_perm")
menu = MenuModel.__table__
link = RoleMenusModel.__table__
role = RoleModel.__table__
PERMISSION = "module_perf:strategy:export"
ROLE_CODES = {"ceo", "coo", "emt", "president_office_ops"}


def _find_route(nodes: list[dict], route_name: str) -> dict | None:
    for node in nodes:
        if node.get("route_name") == route_name:
            return node
        found = _find_route(node.get("children") or [], route_name)
        if found:
            return found
    return None


def test_export_permission_seed_matches_role_matrix():
    sql_dir = Path(__file__).parents[1] / "sql"
    roots = json.loads((sql_dir / "sys_menu.json").read_text(encoding="utf-8"))
    dashboard = _find_route(roots, "ModulePerfStrategyDashboard")
    assert dashboard is not None
    buttons = [child for child in dashboard["children"] if child["permission"] == PERMISSION]
    assert len(buttons) == 1 and buttons[0]["type"] == 3 and buttons[0]["name"] == "导出"

    payload = json.loads((sql_dir / "sys_role_menus_perf.json").read_text(encoding="utf-8"))
    granted = {g["role_code"] for g in payload["grants"] if g["permission"] == PERMISSION}
    assert granted == ROLE_CODES


def test_export_permission_migration_is_idempotent(monkeypatch):
    engine = sa.create_engine("sqlite://")
    MappedBase.metadata.create_all(engine)
    with engine.begin() as db:
        monkeypatch.setattr(migration.op, "get_bind", lambda: db)
        db.execute(
            menu.insert(),
            [{"id": 1, "route_name": "ModulePerfStrategyDashboard", "name": "仪表盘", "type": 2}],
        )
        db.execute(
            role.insert(),
            [{"id": idx, "code": code, "name": code} for idx, code in enumerate(sorted(ROLE_CODES), 1)] + [{"id": 99, "code": "data_provider", "name": "数据提供人"}],
        )

        def button_rows():
            return db.execute(sa.select(menu.c.id, menu.c.permission).where(menu.c.parent_id == 1)).all()

        migration.upgrade()
        migration.upgrade()
        assert [row.permission for row in button_rows()] == [PERMISSION]
        assert set(db.scalars(sa.select(link.c.role_id))) == {1, 2, 3, 4}

        migration.downgrade()
        assert button_rows() == []
        assert set(db.scalars(sa.select(link.c.role_id))) == set()
