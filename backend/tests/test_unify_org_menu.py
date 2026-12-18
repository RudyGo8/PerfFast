"""考核组织仅保留一个路由，系统部门与绩效部门权限保持独立。"""

import json
from importlib import import_module
from pathlib import Path

import sqlalchemy as sa

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel

migration = import_module("app.alembic.versions.2026_12_27_unify_org_menu")
menu = MenuModel.__table__
link = RoleMenusModel.__table__


def test_org_seed_has_one_entry_and_distinct_permissions():
    roots = json.loads((Path(__file__).parents[1] / "sql/sys_menu.json").read_text())
    ops = next(row for row in roots if row["route_name"] == "ModulePerfOps")
    dept = next(row for row in ops["children"] if row["route_name"] == "Dept")
    assert dept["route_path"] == "dept" and dept["permission"] is None
    assert "ModulePerfOrg" not in str(roots) and "/ops/org" not in str(roots)
    permissions = [row["permission"] for row in dept["children"]]
    assert permissions.count("module_system:dept:query") == 1
    for action in ("query", "add", "edit", "delete"):
        assert permissions.count(f"module_perf:dept:{action}") == 1


def test_merge_keeps_role_permissions_and_handles_preseeded_buttons(monkeypatch):
    engine = sa.create_engine("sqlite://")
    MappedBase.metadata.create_all(engine)
    with engine.begin() as db:
        monkeypatch.setattr(migration.op, "get_bind", lambda: db)
        for key, route, parent, permission, name in [
            (1, "System", None, None, "系统管理"),
            (2, "ModulePerfOps", None, None, "运营管理"),
            (3, "Dept", 2, "module_system:dept:query", "考核组织"),
            (4, None, 3, "module_system:dept:query", "查询"),
            (5, "ModulePerfOrg", 1, "module_perf:dept:query", "组织架构"),
            (6, None, 5, "module_perf:dept:edit", "修改"),
            (7, None, 3, "module_perf:dept:query", "绩效部门查询"),
            (8, "ModulePerfFeishu", 1, "module_perf:feishu:query", "飞书组织树"),
        ]:
            db.execute(menu.insert().values(
                id=key, route_name=route, parent_id=parent, permission=permission, name=name, type=2 if route else 3,
            ))
        for role_id, menu_id in [(10, 3), (20, 5), (20, 6), (30, 7), (40, 8)]:
            db.execute(link.insert().values(role_id=role_id, menu_id=menu_id))

        def permissions():
            return set(db.execute(
                sa.select(link.c.role_id, menu.c.permission).join(menu, menu.c.id == link.c.menu_id)
                .where(menu.c.is_deleted.is_(False), menu.c.permission.is_not(None))
            ))

        before = permissions()
        for action in (migration.upgrade, migration.upgrade, migration.downgrade, migration.upgrade):
            action()
            assert permissions() == before
        rows = {row.id: row for row in db.execute(sa.select(menu).where(menu.c.is_deleted.is_(False)))}
        assert rows[5].type == 3 and rows[5].route_name is None
        assert rows[5].parent_id == rows[6].parent_id == 3
        assert rows[8].parent_id == 1 and 7 not in rows
        assert set(db.scalars(sa.select(link.c.role_id).where(link.c.menu_id == 3))) == {10, 20, 30}
        assert set(db.scalars(sa.select(link.c.role_id).where(link.c.menu_id == 2))) == {10, 20, 30}
