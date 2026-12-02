"""角色菜单授权播种：业务键解析、父级补齐、按角色粒度且不覆盖手工授权。"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.scripts.initialize import InitializeData


@pytest.fixture
async def seed_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    RoleModel(id=1, name="部门负责人", code="dept_head"),
                    RoleModel(id=2, name="人力BP", code="hrbp"),
                    MenuModel(id=1, name="绩效", type=1, parent_id=None),
                    MenuModel(id=2, name="合约", type=2, parent_id=1, permission="module_perf:contract:query"),
                    MenuModel(id=3, name="签约", type=3, parent_id=2, permission="module_perf:contract:sign"),
                ]
            )
            await db.flush()
            yield db
    finally:
        await engine.dispose()


@pytest.fixture
def only_base_seed(monkeypatch, tmp_path):
    """只喂 sys_role_menus.json，perf 种子文件指向空目录，隔离真实种子内容。"""
    monkeypatch.setattr("app.scripts.initialize.SCRIPT_DIR", tmp_path)

    def install(grants):
        monkeypatch.setattr(InitializeData, "_InitializeData__load_json", staticmethod(lambda name: grants))

    return install


async def pairs(db):
    return set((await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all())


async def test_grants_resolve_by_business_key_and_complete_parents(seed_db):
    granted, unknown = await InitializeData.resolve_role_menu_grants(seed_db, [{"role_code": "hrbp", "permission": "module_perf:contract:sign"}])
    # 页面与父级目录必须一并授予，否则前端菜单树挂不上叶子
    assert granted == {2: {1, 2, 3}}
    assert unknown == set()


async def test_wildcard_grants_expand_by_prefix(seed_db):
    granted, _ = await InitializeData.resolve_role_menu_grants(seed_db, [{"role_code": "hrbp", "permission": "module_perf:contract:*"}])
    assert granted == {2: {1, 2, 3}}


async def test_unknown_role_or_permission_is_reported_not_silently_bound(seed_db):
    granted, unknown = await InitializeData.resolve_role_menu_grants(
        seed_db,
        [{"role_code": "ghost", "permission": "module_perf:contract:sign"}, {"role_code": "hrbp", "permission": "module_perf:ghost:query"}],
    )
    assert granted == {}
    assert unknown == {"ghost", "module_perf:ghost:query"}


async def test_sync_seeds_zero_grant_roles_and_is_idempotent(seed_db, only_base_seed):
    only_base_seed([{"role_code": "hrbp", "permission": "module_perf:contract:query"}])

    await InitializeData.sync_role_menus(seed_db)
    assert await pairs(seed_db) == {(2, 1), (2, 2)}

    await InitializeData.sync_role_menus(seed_db)
    assert await pairs(seed_db) == {(2, 1), (2, 2)}


async def test_sync_never_regrants_a_role_the_admin_configured(seed_db, only_base_seed):
    """dept_head 已有授权（管理员刻意只留目录），启动不得把种子里的权限重新授予。"""
    seed_db.add(RoleMenusModel(role_id=1, menu_id=1))
    await seed_db.flush()
    only_base_seed([{"role_code": "dept_head", "permission": "module_perf:contract:sign"}])

    await InitializeData.sync_role_menus(seed_db)
    assert await pairs(seed_db) == {(1, 1)}
