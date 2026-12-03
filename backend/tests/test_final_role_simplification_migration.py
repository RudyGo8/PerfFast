"""最终角色精简迁移：删除冗余角色、停用冗余账号，保留周期责任与历史数据。"""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.perf.org.model import FieldPermissionModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

MIGRATION = Path(__file__).resolve().parents[1] / "app" / "alembic" / "versions" / "2026_12_03_final_role_simplification.py"


def load_migration():
    spec = importlib.util.spec_from_file_location("final_role_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def old_roles_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all([
                MenuModel(id=1, name="用户查询", type=3, permission="module_system:user:query"),
                DeptModel(id=1, name="部门一", code="D1"),
                PeriodModel(id=1, period_code="TEST-H2", name="测试周期", is_current=True),
                RoleModel(id=1, name="超级管理员", code="SUPER_ADMIN"),
                RoleModel(id=2, name="管理员", code="ADMIN", data_scope=3),
                RoleModel(id=3, name="普通用户", code="USER"),
                RoleModel(id=4, name="部门负责人", code="dept_head"),
                RoleModel(id=5, name="系统管理员", code="system_admin"),
                UserModel(id=1, username="super", name="超级管理员", password="unused", is_superuser=True),
                UserModel(id=2, username="admin", name="管理员", password="unused", is_superuser=True),
                UserModel(id=3, username="user", name="普通用户", password="unused"),
                UserModel(id=4, username="head", name="负责人", password="unused"),
                UserRolesModel(user_id=1, role_id=1),
                UserRolesModel(user_id=2, role_id=2),
                UserRolesModel(user_id=3, role_id=3),
                UserRolesModel(user_id=4, role_id=4),
                UserRolesModel(user_id=4, role_id=5),
                RoleMenusModel(role_id=2, menu_id=1),
                RoleMenusModel(role_id=4, menu_id=1),
                FieldPermissionModel(object_code="contract_target", field_code="weight", target_type="role", target_value="system_admin"),
                FieldPermissionModel(object_code="contract_target", field_code="weight", target_type="role", target_value="dept_head"),
                PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={}),
                PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=4, user_id=4),
            ])
            await db.flush()

            module = load_migration()
            monkeypatch.setattr(module, "op", type("Op", (), {"get_bind": staticmethod(lambda: db.sync_session)})())
            yield db, module
    finally:
        await engine.dispose()


async def role_states(db):
    rows = (await db.execute(select(RoleModel.id, RoleModel.code, RoleModel.name, RoleModel.is_deleted, RoleModel.status))).all()
    return {code: (name, deleted, status) for _id, code, name, deleted, status in rows}


async def test_upgrade_removes_redundant_roles_and_disables_accounts(old_roles_db):
    db, module = old_roles_db
    await db.run_sync(lambda _: module.upgrade())

    roles = await role_states(db)
    assert roles["SUPER_ADMIN"] == ("管理员", False, 0)
    for code in ("ADMIN", "USER", "system_admin"):
        assert roles[code][1:] == (True, 1), code
    assert roles["dept_head"][1:] == (False, 0)

    users = {
        username: (is_superuser, status)
        for username, is_superuser, status in (
            await db.execute(select(UserModel.username, UserModel.is_superuser, UserModel.status))
        ).all()
    }
    assert users["super"] == (True, 0), "超级管理员与密码保持不变"
    assert users["admin"] == (False, 1), "原管理员不得提升为超级管理员"
    assert users["user"] == (False, 1)

    assert set((await db.execute(select(UserRolesModel.user_id, UserRolesModel.role_id))).all()) == {(1, 1), (4, 4)}
    assert set((await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all()) == {(4, 1)}
    assert await db.scalar(
        select(func.count()).select_from(FieldPermissionModel).where(FieldPermissionModel.target_value == "system_admin")
    ) == 0
    assert await db.scalar(
        select(func.count()).select_from(FieldPermissionModel).where(FieldPermissionModel.target_value == "dept_head")
    ) == 1

    # 周期责任关系与部门数据不受影响
    assert await db.scalar(select(func.count()).select_from(PeriodOrgMappingModel)) == 1
    assert await db.scalar(select(func.count()).select_from(PeriodRoleGrantModel)) == 1
    assert await db.scalar(select(func.count()).select_from(DeptModel)) == 1


async def test_upgrade_is_idempotent(old_roles_db):
    db, module = old_roles_db
    await db.run_sync(lambda _: module.upgrade())
    first = (await role_states(db), await db.scalar(select(func.count()).select_from(UserRolesModel)))
    await db.run_sync(lambda _: module.upgrade())
    second = (await role_states(db), await db.scalar(select(func.count()).select_from(UserRolesModel)))
    assert first == second
