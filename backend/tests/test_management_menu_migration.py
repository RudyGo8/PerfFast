"""管理菜单整理数据迁移：在旧菜单树上验证 upgrade / downgrade / 幂等。

现网库多半已整理过，upgrade 在那里是空计划，证明不了迁移有效；这里用种子构造迁移前的
旧树（被移动的菜单仍挂在 ModulePerfSystem / ModulePerfOps 下）来跑真实往返。
"""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from scripts.sync_management_menus import MOVED, USER_REVOKE, menu_specs

MIGRATION = Path(__file__).resolve().parents[1] / "app" / "alembic" / "versions" / "2026_12_02_management_menu_tree.py"


def load_migration():
    spec = importlib.util.spec_from_file_location("mgmt_menu_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def old_tree_db(monkeypatch):
    """按种子构造迁移前状态：父级用 source_parent（旧位置），并预置待收回/待补齐的授权。"""
    # `/perf-system` 已从种子移除，迁移前的旧树用遗留规格补回
    specs = menu_specs(include_legacy_root=True)
    ids = {spec.key: index for index, spec in enumerate(specs, 1)}
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    MenuModel(
                        id=ids[spec.key],
                        parent_id=ids.get(spec.source_parent),
                        # 按钮 spec 只带 status，name 用权限码兜底（sys_menu.name 非空）
                        **{"name": spec.key[-1], **{k: v for k, v in spec.values.items() if v is not None}},
                    )
                    for spec in specs
                ]
            )
            db.add_all([RoleModel(id=7, name="普通用户", code="USER"), RoleModel(id=9, name="部门负责人", code="dept_head")])
            await db.flush()

            moved_menu = ids[("ModulePerfUser",)]
            db.add(RoleMenusModel(role_id=9, menu_id=moved_menu))
            for route, actions in USER_REVOKE.items():
                for action in actions:
                    key = (route, f"module_system:{route.lower()}:{action}")
                    if key in ids:
                        db.add(RoleMenusModel(role_id=7, menu_id=ids[key]))
            await db.flush()

            module = load_migration()
            monkeypatch.setattr(module, "op", type("Op", (), {"get_bind": staticmethod(lambda: db.sync_session)})())
            yield db, module, ids
    finally:
        await engine.dispose()


async def parents(db):
    rows = (await db.execute(select(MenuModel.id, MenuModel.parent_id))).all()
    return dict(rows)


async def grant_set(db):
    return set((await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all())


async def test_upgrade_moves_menus_under_system_and_fixes_grants(old_tree_db):
    db, module, ids = old_tree_db
    before = await parents(db)
    assert before[ids[("ModulePerfUser",)]] == ids[("ModulePerfSystem",)]

    await db.run_sync(lambda _: module.upgrade())

    after = await parents(db)
    for route, old_parent in MOVED.items():
        assert after[ids[(route,)]] != ids[old_parent], route
    assert after[ids[("ModulePerfUser",)]] == ids[("System",)]

    grants = await grant_set(db)
    assert (9, ids[("System",)]) in grants, "持有被移动菜单的角色必须同时拿到 System，否则前端挂不上"
    assert (7, ids[("User", "module_system:user:delete")]) not in grants, "USER 的系统管理按钮授权应被收回"


async def test_upgrade_is_idempotent(old_tree_db):
    db, module, _ = old_tree_db
    await db.run_sync(lambda _: module.upgrade())
    first_parents, first_grants = await parents(db), await grant_set(db)

    await db.run_sync(lambda _: module.upgrade())
    assert await parents(db) == first_parents
    assert await grant_set(db) == first_grants


async def test_downgrade_restores_original_parents_and_grants(old_tree_db):
    db, module, ids = old_tree_db
    before_parents, before_grants = await parents(db), await grant_set(db)

    await db.run_sync(lambda _: module.upgrade())
    await db.run_sync(lambda _: module.downgrade())

    assert await parents(db) == before_parents
    assert await grant_set(db) == before_grants
