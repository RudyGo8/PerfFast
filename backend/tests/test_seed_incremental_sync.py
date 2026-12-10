"""存量库种子增量同步：按业务键补齐缺失记录，不覆盖已有数据。"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel
from app.scripts.initialize import InitializeData


@pytest.fixture
async def empty_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            yield db
    finally:
        await engine.dispose()


async def sync_seeds(db):
    """只跑种子同步（不含迁移与 V5 指标发布）。"""
    await InitializeData()._InitializeData__init_data(db)


async def test_empty_database_loads_full_seed(empty_db):
    await sync_seeds(empty_db)

    roles = set(await empty_db.scalars(select(RoleModel.code)))
    assert len(roles) == 13
    assert {"editor", "coo", "ceo", "president_office_ops", "data_provider", "hrbp"} <= roles
    menus = (await empty_db.execute(select(MenuModel.id))).all()
    # 268 为 P9 前基线；1207 指标中心新增 1 条、P10.2 新增 3 条记忆权限按钮。
    assert len(menus) == 272
    legacy = await empty_db.scalar(select(MenuModel.id).where(MenuModel.route_name == "ModulePerfSystem"))
    assert legacy is None, "遗留空目录 /perf-system 已从种子移除，不应再被导入"


async def test_existing_database_gets_missing_records_only(empty_db):
    # 存量库：旧编码 FZBJZ、管理员改过的角色名称、缺少的种子角色、已有的自定义账号
    empty_db.add_all(
        [
            RoleModel(id=22, name="辅助编辑者（已改名）", code="FZBJZ", duty_code=None, system_scope_enabled=True),
            UserModel(id=1, username="ou_existing", name="既有账号", password="hashed-password", status=0),
        ]
    )
    await empty_db.flush()

    await sync_seeds(empty_db)

    role = (await empty_db.execute(select(RoleModel).where(RoleModel.code == "editor"))).scalar_one()
    assert role.id == 22  # 原地改名，保留角色 ID 与历史绑定
    assert role.duty_code == "editor"
    assert role.name == "辅助编辑者（已改名）"  # 管理员改过的名称不被种子覆盖
    roles = set(await empty_db.scalars(select(RoleModel.code)))
    assert len(roles) == 13

    user = (await empty_db.execute(select(UserModel).where(UserModel.username == "ou_existing"))).scalar_one()
    assert user.password == "hashed-password"  # 既有账号密码不重置
    users = (await empty_db.execute(select(UserModel.id))).all()
    assert len(users) == 4  # 既有账号 + super/admin/user


async def test_second_sync_is_idempotent(empty_db):
    await sync_seeds(empty_db)
    roles_before = (await empty_db.execute(select(RoleModel.id, RoleModel.code))).all()
    users_before = (await empty_db.execute(select(UserModel.id, UserModel.username))).all()

    await sync_seeds(empty_db)

    assert (await empty_db.execute(select(RoleModel.id, RoleModel.code))).all() == roles_before
    assert (await empty_db.execute(select(UserModel.id, UserModel.username))).all() == users_before
