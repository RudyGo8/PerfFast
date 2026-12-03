"""Role and department management tests against the ORM associations."""

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, BatchSetAvailable, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel, FieldPermissionModel, UserRoleDeptModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.dept.schema import DeptCreateSchema, DeptUpdateSchema
from app.modules.system.dept.service import DeptService
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.role.schema import RoleCreateSchema, RolePermissionSettingSchema, RoleUpdateSchema
from app.modules.system.role.service import RoleService
from app.modules.system.user.model import UserModel, UserRolesModel


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def super_auth():
    return AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))


async def test_fixed_business_role_cannot_be_renamed(db, super_auth):
    db.add(RoleModel(id=2, name="分管 EMT", code="emt"))
    await db.flush()
    with pytest.raises(CustomException, match="角色编码"):
        await RoleService(super_auth, db).update(2, RoleUpdateSchema(name="分管 EMT", code="other"))
    assert (await db.get(RoleModel, 2)).code == "emt"


async def test_period_role_holder_count_and_disable_protection(db, super_auth):
    """周期责任角色持有人数按映射授权统计，且不能被普通编辑操作停用。"""
    db.add_all([
        PeriodModel(id=1, period_code="TEST-H2", name="测试周期", is_current=True),
        UserModel(id=1, username="root", name="Root", password="unused", is_superuser=True),
        UserModel(id=2, username="head", name="Head", password="unused"),
        DeptModel(id=1, name="部门一", code="D1"),
        RoleModel(id=1, name="部门负责人", code="dept_head"),
        UserRolesModel(user_id=2, role_id=1),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=1, user_id=2),
    ])
    await db.flush()
    service = RoleService(super_auth, db)

    detail = await service.detail(1)
    assert detail.role_type == "period"
    assert detail.holder_count == 1

    with pytest.raises(CustomException, match="周期责任授权"):
        await service.set_available(BatchSetAvailable(ids=[1], status=1))
    assert (await db.get(RoleModel, 1)).status == 0


async def test_superuser_can_create_edit_delete_and_recreate_unused_business_role(db, super_auth):
    service = RoleService(super_auth, db)
    data = RoleCreateSchema(name="人力 BP", code="hrbp")
    created = await service.create(data)
    assert created.category == "business"
    updated = await service.update(created.id, RoleUpdateSchema(name="人力伙伴", code="hrbp"))
    assert updated.name == "人力伙伴"

    menu = MenuModel(name="旧菜单", permission="module_perf:dept:query")
    db.add(menu)
    await db.flush()
    db.add(RoleMenusModel(role_id=created.id, menu_id=menu.id))
    await db.flush()
    await service.delete([created.id])
    assert await db.scalar(select(RoleModel.is_deleted).where(RoleModel.id == created.id)) is True

    restored = await service.create(data)
    assert restored.id == created.id
    assert restored.name == data.name
    assert restored.menus == []


async def test_delegated_admin_can_delete_unused_business_role_and_create_custom_role(db):
    db.add_all([
        UserModel(id=1, username="operator", name="管理员", password="unused"),
        RoleModel(id=1, name="管理员", code="ADMIN", data_scope=3),
        RoleModel(id=2, name="人力 BP", code="hrbp"),
    ])
    await db.flush()
    db.add(UserRolesModel(user_id=1, role_id=1))
    await db.flush()
    service = RoleService(AuthSchema(user=CoreUserSchema(id=1)), db)

    role = await service.create(RoleCreateSchema(name="自定义角色", code="custom_role"))
    assert role.category == "system"
    await service.delete([2])
    assert await db.scalar(select(RoleModel.is_deleted).where(RoleModel.id == 2)) is True
    recreated = await service.create(RoleCreateSchema(name="人力 BP", code="hrbp"))
    assert recreated.id == 2
    modified = await service.update(2, RoleUpdateSchema(name="人力合作伙伴", code="hrbp", status=1))
    assert (modified.name, modified.status) == ("人力合作伙伴", 1)


async def test_non_admin_cannot_create_builtin_business_role(db):
    service = RoleService(AuthSchema(user=CoreUserSchema(id=1)), db)
    with pytest.raises(CustomException, match="仅系统管理员"):
        await service.create(RoleCreateSchema(name="分管 EMT", code="emt"))


async def test_cannot_delete_business_role_referenced_by_period_grant(db, super_auth):
    db.add_all([
        RoleModel(id=2, name="人力 BP", code="hrbp"),
        DeptModel(id=2, name="业务部", code="D2"),
        UserModel(id=1, username="owner", name="负责人", password="unused"),
        PeriodModel(id=1, period_code="26H2", name="2026年下半年"),
        PeriodRoleGrantModel(period_id=1, dept_id=2, role_id=2, user_id=1),
    ])
    await db.flush()
    with pytest.raises(CustomException, match="角色.*引用"):
        await RoleService(super_auth, db).delete([2])
    assert await db.scalar(select(RoleModel.is_deleted).where(RoleModel.id == 2)) is False


async def test_cannot_delete_role_referenced_by_field_permission(db, super_auth):
    db.add(RoleModel(id=2, name="校对", code="proofreader"))
    db.add(FieldPermissionModel(object_code="contract", field_code="score", target_type="role", target_value="proofreader"))
    await db.flush()
    with pytest.raises(CustomException, match="角色.*引用"):
        await RoleService(super_auth, db).delete([2])
    assert not (await db.get(RoleModel, 2)).is_deleted


async def test_last_admin_role_cannot_be_disabled(db, super_auth):
    db.add(RoleModel(id=2, name="管理员", code="ADMIN"))
    await db.flush()
    with pytest.raises(CustomException, match="管理员角色"):
        await RoleService(super_auth, db).set_available(BatchSetAvailable(ids=[2], status=1))
    assert (await db.get(RoleModel, 2)).status == 0


async def test_non_superuser_cannot_delegate_unheld_menu_or_scope(db):
    db.add_all(
        [
            UserModel(id=1, username="operator", name="操作员", password="unused"),
            RoleModel(id=1, name="角色管理员", code="role_manager", data_scope=1),
            RoleModel(id=2, name="目标", code="destination", created_id=1),
            MenuModel(id=1, name="角色授权", permission="module_system:role:permission"),
            MenuModel(id=2, name="菜单修改", permission="module_system:menu:update"),
        ]
    )
    await db.flush()
    db.add(UserRolesModel(user_id=1, role_id=1))
    db.add(RoleMenusModel(role_id=1, menu_id=1))
    await db.flush()
    service = RoleService(AuthSchema(user=CoreUserSchema(id=1), permissions=["module_system:role:permission"], menu_ids=[1]), db)

    with pytest.raises(CustomException, match="授权范围"):
        await service.set_permission(RolePermissionSettingSchema(role_ids=[2], menu_ids=[2], data_scope=1))
    with pytest.raises(CustomException, match="数据范围"):
        await service.set_permission(RolePermissionSettingSchema(role_ids=[2], menu_ids=[1], data_scope=3))
    assert list(await db.scalars(select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == 2))) == []


async def test_department_keeps_historical_business_profile(db, super_auth):
    db.add(DeptModel(id=2, name="被考核部门", code="D2"))
    db.add(DeptProfileModel(dept_id=2, is_deleted=True))
    await db.flush()
    with pytest.raises(CustomException, match="被考核部门.*部门画像"):
        await DeptService(super_auth, db).delete([2])
    assert not (await db.get(DeptModel, 2)).is_deleted


async def test_department_keeps_role_department_grant(db, super_auth):
    db.add(DeptModel(id=2, name="授权部门", code="D2"))
    db.add(UserRoleDeptModel(user_id=1, role_id=2, dept_id=2))
    await db.flush()
    with pytest.raises(CustomException, match="授权部门」还有角色关联，请先解除关联，再删除部门"):
        await DeptService(super_auth, db).delete([2])
    assert not (await db.get(DeptModel, 2)).is_deleted


async def test_batch_delete_identifies_each_blocked_department(db, super_auth):
    db.add_all([
        DeptModel(id=2, name="历史部门", code="D2"),
        DeptModel(id=3, name="空部门", code="D3"),
        DeptModel(id=4, name="测试部门", code="D4"),
    ])
    db.add_all([
        UserModel(id=1, username="owner", name="负责人", password="unused", dept_id=2),
        PeriodModel(id=1, period_code="26H2", name="2026年下半年"),
        RoleModel(id=2, name="部门负责人", code="dept_head"),
        DeptProfileModel(dept_id=2),
        DeptProfileModel(dept_id=4),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=2, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=2, role_id=2, user_id=1),
    ])
    await db.flush()

    with pytest.raises(CustomException) as error:
        await DeptService(super_auth, db).delete([2, 3, 4])

    assert error.value.status_code == 409
    assert "历史部门」还有角色关联，请先解除关联，再删除部门" in error.value.msg
    assert "还被用户、周期人员映射引用" in error.value.msg
    assert "测试部门" not in error.value.msg
    assert "空部门" not in error.value.msg
    assert await db.scalar(select(DeptModel.is_deleted).where(DeptModel.id == 3)) is False
    assert await db.scalar(select(DeptProfileModel.is_deleted).where(DeptProfileModel.dept_id == 4)) is False


async def test_delete_departments_also_soft_deletes_their_unassigned_profiles(db, super_auth):
    db.add_all([
        DeptModel(id=2, name="测试部门甲", code="D2", status=1),
        DeptModel(id=3, name="测试部门乙", code="D3"),
        DeptProfileModel(dept_id=2, dept_type="经营体"),
        DeptProfileModel(dept_id=3),
    ])
    await db.flush()

    await DeptService(super_auth, db).delete([2, 3])

    assert list(await db.scalars(select(DeptModel.is_deleted).order_by(DeptModel.id))) == [True, True]
    profiles = (await db.execute(select(DeptProfileModel.is_deleted, DeptProfileModel.deleted_id, DeptProfileModel.dept_type).order_by(DeptProfileModel.dept_id))).all()
    assert profiles == [(True, 1, "经营体"), (True, 1, "")]


async def test_department_profile_with_assigned_head_still_blocks_deletion(db, super_auth):
    db.add_all([
        DeptModel(id=2, name="有负责人部门", code="D2"),
        UserModel(id=1, username="owner", name="负责人", password="unused"),
        DeptProfileModel(dept_id=2, head_id=1),
    ])
    await db.flush()

    with pytest.raises(CustomException, match="有负责人部门.*还有角色关联"):
        await DeptService(super_auth, db).delete([2])

    assert await db.scalar(select(DeptProfileModel.is_deleted).where(DeptProfileModel.dept_id == 2)) is False


async def test_department_reads_preserve_legacy_codes(db, super_auth):
    code = "D-00000000-0000-0000-0000-000000000001"
    db.add(DeptModel(id=2, name="历史部门", code=code))
    await db.flush()
    service = DeptService(super_auth, db)

    assert (await service.detail(2)).code == code
    assert (await service.tree())[0]["code"] == code


@pytest.mark.parametrize("schema", [DeptCreateSchema, DeptUpdateSchema])
def test_department_writes_still_require_valid_codes(schema):
    with pytest.raises(ValidationError, match="编码需以字母开头"):
        schema(name="测试部门", code="D-INVALID")


async def test_custom_role_combines_duty_with_system_scope(db, super_auth):
    service = RoleService(super_auth, db)
    role = await service.create(RoleCreateSchema(
        name="合作方签约", code="deal_signer", duty_code="contract_party_a",
        system_scope_enabled=True, data_scope=2,
    ))
    assert role.duty_code == "contract_party_a"
    assert role.system_scope_enabled is True
    assert role.data_scope == 2
    assert role.category == "business"

    await service.set_permission(RolePermissionSettingSchema(role_ids=[role.id], data_scope=3))
    role = await service.update(role.id, RoleUpdateSchema(name="合作方签约人", code="deal_signer"))
    assert (role.duty_code, role.system_scope_enabled, role.data_scope) == ("contract_party_a", True, 3)


async def test_legacy_role_defaults_preserve_distinct_scope(db):
    business = RoleModel(name="旧编制人", code="editor")
    custom = RoleModel(name="旧编辑员", code="assistant_editor")
    db.add_all([business, custom])
    await db.flush()
    assert (business.duty_code, business.system_scope_enabled) == ("editor", False)
    assert (custom.duty_code, custom.system_scope_enabled) == (None, True)


async def test_assigned_role_cannot_change_its_duty(db, super_auth):
    role = RoleModel(name="辅助", code="custom_assist", duty_code="editor")
    user = UserModel(username="helper", name="协作者", password="unused")
    db.add_all([role, user])
    await db.flush()
    db.add(UserRolesModel(user_id=user.id, role_id=role.id))
    await db.flush()
    with pytest.raises(CustomException, match="仍被用户或绩效业务引用"):
        await RoleService(super_auth, db).update(
            role.id, RoleUpdateSchema(name=role.name, code=role.code, duty_code="dept_head")
        )


async def test_cannot_alias_system_admin_duty(db, super_auth):
    with pytest.raises(CustomException, match="系统管理员职责"):
        await RoleService(super_auth, db).create(
            RoleCreateSchema(name="辅助管理", code="helper_admin", duty_code="system_admin")
        )
