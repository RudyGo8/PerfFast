"""Authorization invariants shared by both account management entry points."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_role_dept_safety import db, super_auth  # noqa: F401, F811

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.auth.service import LoginService
from app.modules.system.user.model import UserModel
from app.modules.system.user.schema import UserCreateSchema, UserUpdateSchema
from app.modules.system.user.service import UserService
from app.utils.password_util import PwdUtil


@pytest.mark.parametrize("username", ["1687", "0008", "8"])
async def test_create_numeric_account_preserves_username(db, super_auth, username):  # noqa: F811
    service = UserService(super_auth, db)
    user = await service.create(UserCreateSchema(username=username, name="数字账号", password="123456"))

    assert user.username == username
    stored = await db.get(UserModel, user.id)
    assert stored.password != "123456"
    assert PwdUtil.verify_password("123456", stored.password)
    with pytest.raises(CustomException, match="已存在相同用户名称的账号"):
        await service.create(UserCreateSchema(username=username, name="重复账号"))


@pytest.mark.asyncio
async def test_user_details_do_not_replace_roles(monkeypatch):
    crud = AsyncMock()
    monkeypatch.setattr("app.modules.system.user.service.UserCRUD", lambda *_: crud)
    service = UserService(AuthSchema(), AsyncMock())
    service._lock_users = AsyncMock(return_value=[SimpleNamespace(id=32, status=0)])
    service.detail = AsyncMock()
    service._set_user_roles = AsyncMock()
    service._set_user_positions = AsyncMock()

    await service.update(32, UserUpdateSchema(name="New name"))

    service._set_user_roles.assert_not_awaited()
    service._set_user_positions.assert_not_awaited()


def test_session_remains_revoked_after_reactivation():
    user = SimpleNamespace(status=0, auth_revision=1)
    assert not LoginService.session_is_active(user, {})
    assert not LoginService.session_is_active(user, {"auth_revision": 0})
    assert LoginService.session_is_active(user, {"auth_revision": 1})
    user.status = 1
    assert not LoginService.session_is_active(user, {"auth_revision": 1})


@pytest.mark.asyncio
async def test_system_and_business_grants_survive_each_other_and_account_disable(db, super_auth):  # noqa: F811
    from sqlalchemy import select

    from app.core.base_schema import BatchSetAvailable
    from app.modules.perf.org.model import UserRoleDeptModel
    from app.modules.perf.org.user_schema import UserRoleGrantSaveSchema
    from app.modules.perf.org.user_service import PerfUserService
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel, UserRolesModel

    db.add_all([
        UserModel(id=1, username="root_test", name="Root", password="unused", is_superuser=True),
        UserModel(id=32, username="employee", name="Old name", password="unused", dept_id=8),
        DeptModel(id=8, name="Dept", code="D8"),
        RoleModel(id=1, name="Admin role", code="SUPER_ADMIN"),
        RoleModel(id=2, name="Editor", code="editor"),
        RoleModel(id=3, name="Department head", code="dept_head"),
    ])
    await db.flush()
    db.add_all([UserRolesModel(user_id=32, role_id=1), UserRolesModel(user_id=32, role_id=2),
                UserRolesModel(user_id=32, role_id=3),
                UserRoleDeptModel(user_id=32, role_id=2, dept_id=8)])
    await db.flush()
    native = UserService(super_auth, db)
    perf = PerfUserService(super_auth, db)

    async def role_ids():
        return set(await db.scalars(select(UserRolesModel.role_id).where(UserRolesModel.user_id == 32)))

    detail = await native.update(32, UserUpdateSchema(name="Renamed", employee_no=" ００１２ "))
    assert detail.system_role_ids == [1]
    assert detail.employee_no == "0012"
    assert detail.username == "employee"
    with pytest.raises(CustomException, match="工号已关联其他账号"):
        await native._validate_employee_number_change("0012")
    ordinary = UserService(AuthSchema(user=CoreUserSchema(id=32)), db)
    with pytest.raises(CustomException, match="仅超级管理员"):
        await ordinary._validate_employee_number_change("9999", user_id=32)
    assert await role_ids() == {1, 2, 3}
    await native.update(32, UserUpdateSchema(role_ids=[]))
    from app.modules.perf.audit.model import AuditLogModel

    audit = await db.scalar(select(AuditLogModel).where(AuditLogModel.change_summary == "系统角色授权"))
    assert (audit.operator_id, audit.target_id) == (1, "32")
    assert audit.before_data == {"role_ids": [1]}
    assert audit.after_data == {"role_ids": []}
    assert await role_ids() == {2, 3}
    assert (await perf.get_role_grants(32))[0].dept_ids == [8]

    await native.update(32, UserUpdateSchema(role_ids=[1]))
    await perf.set_role_grants(32, [UserRoleGrantSaveSchema(role_code="editor", dept_ids=[8])])
    assert await role_ids() == {1, 2, 3}
    assert (await perf.get_role_grants(32))[0].dept_ids == [8]

    # 周期责任角色由组织架构人员映射维护，用户管理不能授予或收回
    with pytest.raises(CustomException, match="考核组织人员映射"):
        await perf.set_role_grants(32, [UserRoleGrantSaveSchema(role_code="dept_head", dept_ids=[8])])
    db.add(RoleModel(id=4, name="周期别名", code="custom_head", duty_code="dept_head"))
    await db.flush()
    with pytest.raises(CustomException, match="考核组织人员映射"):
        await perf.set_role_grants(32, [UserRoleGrantSaveSchema(role_code="custom_head", dept_ids=[8])])
    assert await role_ids() == {1, 2, 3}

    await perf.set_status(BatchSetAvailable(ids=[32], status=1))
    row = await db.get(UserModel, 32)
    assert row.status == 1 and row.auth_revision == 1
    assert await role_ids() == {1, 2, 3}
    assert (await perf.get_role_grants(32))[0].dept_ids == [8]
    await native.set_available(BatchSetAvailable(ids=[32], status=0))
    assert row.status == 0 and row.auth_revision == 2


def test_role_menu_permissions_are_collected_without_a_default_user_role():
    leaf = SimpleNamespace(id=1, status=0, is_deleted=False, permission="module_system:user:update")
    user = SimpleNamespace(
        is_superuser=False,
        roles=[SimpleNamespace(code="sales_manager", status=0, is_deleted=False, duty_code=None, menus=[leaf])],
    )
    assert LoginService._collect_permissions(user) == (["module_system:user:update"], [1])


@pytest.mark.asyncio
async def test_roster_scope_uses_current_period_and_system_accounts(db, super_auth):  # noqa: F811
    from sqlalchemy import select

    from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.crud import UserCRUD
    from app.modules.system.user.model import UserModel, UserRolesModel

    db.add_all([
        UserModel(id=1, username="root", name="Root", password="unused", is_superuser=True),
        UserModel(id=2, username="head", name="Head", password="unused"),
        UserModel(id=3, username="other", name="Other", password="unused"),
        PeriodModel(id=1, period_code="TEST-H1", name="测试周期", is_current=True),
        RoleModel(id=1, name="管理员", code="SUPER_ADMIN"),
        RoleModel(id=2, name="部门负责人", code="dept_head"),
        DeptModel(id=1, name="部门一", code="D1"),
        UserRolesModel(user_id=1, role_id=1),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=2, user_id=2),
    ])
    await db.flush()
    crud = UserCRUD(super_auth, db)

    async def visible_ids(**kwargs) -> set[int]:
        conditions = await crud._build_conditions(**kwargs)
        return set(await db.scalars(select(UserModel.id).where(*conditions)))

    assert await visible_ids() == {1, 2, 3}, "通用查询（登录/详情/改密）不得受名册过滤影响"
    assert await visible_ids(roster_scope="current") == {1, 2}, "列表页显式要求时=当前周期责任人员+系统账号"
    assert await visible_ids(roster_scope="all") == {1, 2, 3}, "切换后可查询其他保留账号"

    # 登录、详情等按用户名/ID 的直接查询不受名册限制
    assert (await crud.get(username="other")).id == 3
    assert (await crud.get_or_404(id=3)).id == 3


@pytest.mark.asyncio
async def test_user_list_filters_role_and_responsible_dept_separately(db, super_auth):  # noqa: F811
    """角色、所属部门、责任部门是三条独立筛选：所属部门只看 sys_user.dept_id，责任部门只看周期映射。"""
    from sqlalchemy import select

    from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.crud import UserCRUD
    from app.modules.system.user.model import UserModel, UserRolesModel

    db.add_all([
        UserModel(id=1, username="root", name="Root", password="unused", is_superuser=True),
        UserModel(id=2, username="head_a", name="Head A", password="unused", dept_id=1, employee_no="00001"),
        UserModel(id=3, username="head_b", name="Head B", password="unused", dept_id=2, employee_no="00002"),
        PeriodModel(id=1, period_code="TEST-FILTER", name="测试周期", is_current=True),
        RoleModel(id=1, name="管理员", code="SUPER_ADMIN"),
        RoleModel(id=2, name="部门负责人", code="dept_head", duty_code="dept_head"),
        RoleModel(id=3, name="总裁", code="ceo", duty_code="ceo", status=1),
        DeptModel(id=1, name="部门一", code="D1"),
        DeptModel(id=2, name="部门二", code="D2"),
        DeptModel(id=3, name="部门三", code="D3"),
        UserRolesModel(user_id=1, role_id=1),
        UserRolesModel(user_id=2, role_id=2),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=2, user_id=2),
        # user3 只有周期映射授权、没有 sys_user_roles 绑定：角色筛选也应按有效授权命中
        PeriodRoleGrantModel(period_id=1, dept_id=2, role_id=2, user_id=3),
    ])
    await db.flush()
    crud = UserCRUD(super_auth, db)

    async def visible_ids(**kwargs) -> set[int]:
        conditions = await crud._build_conditions(**kwargs)
        return set(await db.scalars(select(UserModel.id).where(*conditions)))

    assert await visible_ids(role_id=1) == {1}
    assert await visible_ids(role_id=2) == {2, 3}, "角色筛选=绑定角色 + 当前周期映射授权"
    assert await visible_ids(employee_no="00002") == {3}
    assert await visible_ids(dept_id=2) == {3}, "所属部门只按 sys_user.dept_id"
    assert await visible_ids(responsible_dept_id=1) == {2}, "责任部门只按当前周期映射授权"
    assert await visible_ids(responsible_dept_id=2) == {3}
    assert await visible_ids(responsible_dept_id=3) == set(), "未映射部门不得由所属部门兜底"
    assert await visible_ids(dept_id=1, responsible_dept_id=2) == set(), "两个部门筛选独立组合"

    # 关键词覆盖姓名、账号、工号三个字段，并与其它条件下拉组合
    assert await visible_ids(keyword="00002") == {3}
    assert await visible_ids(keyword="head_a") == {2}
    assert await visible_ids(keyword="Head") == {2, 3}
    assert await visible_ids(keyword="Head", responsible_dept_id=1) == {2}
    assert await visible_ids(keyword="没人") == set()

    # 筛选选项：角色只取启用的标准角色，责任部门只取当前周期映射里的部门
    assert await crud.standard_role_options() == [
        {"value": 1, "label": "管理员"},
        {"value": 2, "label": "部门负责人"},
    ]
    assert await crud.responsible_dept_options() == [{"value": 1, "label": "部门一"}]


@pytest.mark.asyncio
async def test_disable_and_delete_user_keep_confirmed_period_grants(db, super_auth):  # noqa: F811
    """停用/删除账号不得删除已确认的周期映射与责任授权。"""
    from sqlalchemy import func, select

    from app.core.base_schema import BatchSetAvailable
    from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel

    db.add_all([
        PeriodModel(id=1, period_code="TEST-H2", name="测试周期", is_current=True),
        UserModel(id=1, username="root", name="Root", password="unused", is_superuser=True),
        UserModel(id=2, username="head", name="Head", password="unused"),
        UserModel(id=3, username="bp", name="Bp", password="unused"),
        DeptModel(id=1, name="部门一", code="D1"),
        RoleModel(id=1, name="部门负责人", code="dept_head"),
        RoleModel(id=2, name="人力BP", code="hrbp"),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=1, user_id=2),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=2, user_id=3),
    ])
    await db.flush()

    async def counts() -> tuple[int, int]:
        grants = await db.scalar(select(func.count()).select_from(PeriodRoleGrantModel))
        rows = await db.scalar(select(func.count()).select_from(PeriodOrgMappingModel))
        return grants, rows

    service = UserService(super_auth, db)
    await service.set_available(BatchSetAvailable(ids=[2], status=1))
    assert await counts() == (2, 1)
    await service.delete([3])
    assert await counts() == (2, 1)
    assert (await db.get(UserModel, 3)).is_deleted is True


def test_user_management_list_keeps_roster_scope_param(test_client, auth_headers):
    response = test_client.get(
        "/system/user/list",
        headers=auth_headers,
        params={"roster_scope": "all", "page_size": 100},
    )
    assert response.status_code == 200, response.text
    assert {item["username"] for item in response.json()["data"]["items"]} == {"super", "admin", "user"}
    assert response.json()["data"]["total"] == 3


async def test_permission_preview_uses_saved_access_and_selected_period(db, super_auth):  # noqa: F811
    from app.modules.perf.org.user_service import PerfUserService
    from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.menu.model import MenuModel
    from app.modules.system.role.model import RoleMenusModel, RoleModel
    from app.modules.system.user.model import UserRolesModel

    user = UserModel(id=2, username="head", name="Head", password="unused", dept_id=1)
    db.add_all([
        user, DeptModel(id=1, name="Sales", code="sales"),
        PeriodModel(id=1, period_code="A", name="A", is_current=True),
        PeriodModel(id=2, period_code="B", name="B"),
        RoleModel(id=1, name="Head", code="dept_head"),
        RoleModel(id=2, name="Inactive", code="inactive", status=1),
        UserRolesModel(user_id=2, role_id=1), UserRolesModel(user_id=2, role_id=2),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={}),
        PeriodOrgMappingModel(period_id=2, row_number=1, dept_id=1, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=1, user_id=2),
        MenuModel(id=1, name="Page", type=2, route_name="Page", route_path="page", component_path="page/index"),
        MenuModel(id=2, name="Action", type=3, permission="module_perf:index:query"),
        MenuModel(id=3, name="Inactive", status=1, permission="module_perf:index:edit"),
        MenuModel(id=4, name="Hidden from user"),
        RoleMenusModel(role_id=1, menu_id=1), RoleMenusModel(role_id=1, menu_id=2),
        RoleMenusModel(role_id=1, menu_id=3), RoleMenusModel(role_id=2, menu_id=4),
    ])
    await db.flush()
    service = UserService(super_auth, db)
    perf = PerfUserService(super_auth, db)
    current = await service.permission_preview(2, None, super_auth)
    assert current.period_id == 1 and current.mapped
    assert [(menu.id, menu.roles) for menu in current.menus] == [(1, ["Head"])]
    assert current.actions == {"module_perf:index:query": ["Head"]}
    assert current.departments == current.responsibilities
    assert current.departments[0].name == "Sales"
    assert (await perf.detail(2)).period_responsibilities[0].dept_id == 1
    other = await service.permission_preview(2, 2, super_auth)
    assert other.departments == other.responsibilities == []
    assert (await perf.detail(2, 2)).period_responsibilities == []
    with pytest.raises(CustomException, match="无权访问"):
        await service.permission_preview(2, 1, AuthSchema(user=CoreUserSchema(id=99)))
    with pytest.raises(CustomException, match="考核周期"):
        await service.permission_preview(2, 99, super_auth)
    scoped = AuthSchema(user=CoreUserSchema(id=2))
    with pytest.raises(CustomException, match="无权访问"):
        await service.permission_preview(2, 2, scoped)
    with pytest.raises(CustomException, match="无权访问"):
        await PerfUserService(scoped, db).detail(2, 2)
    user.status = 1
    await db.flush()
    disabled = await service.permission_preview(2, 1, super_auth)
    assert not disabled.enabled and not disabled.menus and not disabled.actions and not disabled.departments


async def test_ops_user_listing_respects_roster_and_does_not_expand_writes(db):  # noqa: F811
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.crud import UserCRUD
    from app.modules.system.user.model import UserRolesModel
    from app.modules.system.user.schema import UserQueryParam

    ops = "president_office_ops"
    permission = "module_system:user:query"
    db.add_all([
        PeriodModel(id=1, period_code="TEST-H1", name="当前周期", is_current=True),
        RoleModel(id=1, code=ops, duty_code=ops, name="运营", system_scope_enabled=False),
        UserModel(id=1, username="ops", name="运营", password="unused"),
        UserModel(id=2, username="target", name="李准", password="unused"),
        UserRolesModel(user_id=1, role_id=1),
    ])
    await db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=1), permissions=[permission], data_scopes=set(),
                      role_permissions={ops: frozenset({permission})})
    service = UserService(auth, db)
    assert (await service.page(1, 10, UserQueryParam(roster_scope="current"))).total == 0
    assert (await service.page(1, 10, UserQueryParam(roster_scope="all"))).total == 2
    result = await service.page(1, 10, UserQueryParam(roster_scope="all", keyword="李准"))
    assert [item.id for item in result.items] == [2]
    assert auth.data_scopes == set() and not auth.is_admin
    assert await UserCRUD(auth, db).get(id=2) is None
    other = auth.model_copy(update={"role_permissions": {"other": frozenset({permission})}})
    assert (await UserService(other, db).page(1, 10, UserQueryParam(roster_scope="all"))).total == 0
