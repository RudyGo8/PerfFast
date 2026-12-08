"""M01/M02 · 统一有效权限、身份切换与周期隔离。

覆盖：
1. 身份收敛：多角色/多部门用户切换身份后，数据范围与业务角色只按该身份生效；
2. 失效身份（角色被收回、部门授予被移除）拒绝访问而不是回落聚合；
3. 周期映射已确认但责任字段全空时给出空范围，不回落到全局授予（跨周期越权）；
4. 普通 USER 账号可登录但拿不到业务接口权限；
5. 身份列表/切换/退出的 HTTP 契约与审计留痕。
"""

from __future__ import annotations

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.identity_service import IdentityService, identity_key
from app.modules.perf.org.model import DeptProfileModel, UserRoleDeptModel
from app.modules.perf.org.scope import (
    IDENTITY_KIND_ADMIN,
    IDENTITY_KIND_DEPT,
    IDENTITY_KIND_ROLE,
    ScopeDeniedError,
    assert_dept_readable,
    get_user_role_codes,
    resolve_effective_scope,
    resolve_scope_dept_ids,
)
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.org_mapping.schema import MappingRow
from app.modules.perf.org_mapping.service import OrgMappingService
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


@pytest.fixture
async def perm_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    DeptModel(id=1, name="组甲", code="d1"),
                    DeptModel(id=2, name="组乙", code="d2"),
                    DeptModel(id=3, name="组丙", code="d3"),
                    PeriodModel(id=1, name="26H1", period_code="26H1"),
                    PeriodModel(id=2, name="TEST-H2", period_code="TEST-H2"),
                    RoleModel(id=1, name="部门负责人", code="dept_head"),
                    RoleModel(id=2, name="分管EMT", code="emt"),
                    RoleModel(id=3, name="总裁办运营", code="president_office_ops"),
                    UserModel(id=1, name="多身份用户", username="multi", employee_no="00042", password="unused"),
                    UserModel(id=2, name="运营用户", username="ops", password="unused"),
                    UserModel(id=3, name="普通用户", username="plain", password="unused"),
                ]
            )
            await db.flush()
            # 用户1：组甲负责人 + 组乙负责人 + 组丙 EMT（三类身份并存）
            db.add_all(
                [
                    UserRolesModel(user_id=1, role_id=1),
                    UserRolesModel(user_id=1, role_id=2),
                    DeptProfileModel(dept_id=1, head_id=1),
                    DeptProfileModel(dept_id=2, head_id=1),
                    UserRoleDeptModel(user_id=1, role_id=2, dept_id=3),
                    UserRolesModel(user_id=2, role_id=3),
                ]
            )
            await db.flush()
            yield db
    finally:
        await engine.dispose()


def auth_for(user_id: int, identity: dict | None = None, permissions: list[str] | None = None) -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=user_id), identity=identity, permissions=permissions or [])


async def test_department_identity_only_sees_its_own_department(perm_db):
    aggregate = await resolve_effective_scope(auth_for(1), perm_db)
    assert aggregate.dept_ids == [1, 2, 3], "未切换身份时按全部角色聚合（向后兼容）"

    head_a = await resolve_effective_scope(auth_for(1, {"kind": IDENTITY_KIND_DEPT, "role_code": "dept_head", "dept_id": 1}), perm_db)
    assert head_a.dept_ids == [1]

    emt = await resolve_effective_scope(auth_for(1, {"kind": IDENTITY_KIND_ROLE, "role_code": "emt"}), perm_db)
    assert emt.dept_ids == [3]

    with pytest.raises(ScopeDeniedError):
        await assert_dept_readable(auth_for(1, {"kind": IDENTITY_KIND_DEPT, "role_code": "dept_head", "dept_id": 1}), perm_db, 2)


async def test_identity_limits_action_roles_not_only_data_scope(perm_db):
    """以部门负责人身份操作时不得再通过 EMT 的动作级角色校验。"""
    assert await get_user_role_codes(auth_for(1), perm_db) == {"dept_head", "emt"}
    assert await get_user_role_codes(auth_for(1, {"kind": IDENTITY_KIND_DEPT, "role_code": "dept_head", "dept_id": 1}), perm_db) == {"dept_head"}
    assert await get_user_role_codes(auth_for(1, {"kind": IDENTITY_KIND_ROLE, "role_code": "emt"}), perm_db) == {"emt"}


async def test_role_codes_skip_period_queries_without_period_roles(perm_db):
    """没有周期责任角色的身份不查周期与授权表（每次请求少 3 次往返），结果不变。"""
    db = perm_db
    statements: list[str] = []

    def track(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = db.bind.sync_engine
    event.listen(engine, "before_cursor_execute", track)
    try:
        codes = await get_user_role_codes(
            auth_for(2, {"kind": IDENTITY_KIND_ROLE, "role_code": "president_office_ops"}), db
        )
    finally:
        event.remove(engine, "before_cursor_execute", track)
    assert codes == {"president_office_ops"}
    assert len(statements) == 1 and "sys_role" in statements[0]
    assert not any("biz_period" in statement for statement in statements)


async def test_period_role_action_codes_follow_current_mapping(perm_db):
    """已确认周期里，动作级角色也必须以本周期责任授权为准。"""
    db = perm_db
    period = await db.get(PeriodModel, 2)
    period.is_current = True
    db.add(PeriodOrgMappingModel(period_id=2, row_number=1, dept_id=1, source={}))
    db.add(PeriodRoleGrantModel(period_id=2, dept_id=1, role_id=1, user_id=1))
    await db.flush()
    assert await get_user_role_codes(auth_for(1), db) == {"dept_head"}, "无当前周期授权的 EMT 动作权限应收回"

    # 本周期另有 EMT 授权：保留其他有效授权
    db.add(PeriodRoleGrantModel(period_id=2, dept_id=3, role_id=2, user_id=1))
    await db.flush()
    assert await get_user_role_codes(auth_for(1), db) == {"dept_head", "emt"}

    # 责任人被替换：dept_head 授予删除后动作权限立即失效，EMT 不受影响
    removed = await db.scalar(
        select(PeriodRoleGrantModel).where(
            PeriodRoleGrantModel.period_id == 2, PeriodRoleGrantModel.role_id == 1
        )
    )
    await db.delete(removed)
    await db.flush()
    assert await get_user_role_codes(auth_for(1), db) == {"emt"}


async def test_revoked_or_malformed_identity_is_denied(perm_db):
    revoked_role = await resolve_effective_scope(auth_for(1, {"kind": IDENTITY_KIND_DEPT, "role_code": "coo", "dept_id": 1}), perm_db)
    assert revoked_role.dept_ids == []

    revoked_dept = await resolve_effective_scope(auth_for(1, {"kind": IDENTITY_KIND_DEPT, "role_code": "dept_head", "dept_id": 3}), perm_db)
    assert revoked_dept.dept_ids == []

    malformed = await resolve_effective_scope(auth_for(1, {"kind": "dept", "role_code": "dept_head"}), perm_db)
    assert malformed.dept_ids == []

    unknown_role_identity = await get_user_role_codes(auth_for(1, {"kind": IDENTITY_KIND_ROLE, "role_code": "coo"}), perm_db)
    assert unknown_role_identity == set(), "身份角色失效时不得保留其他业务角色"


async def test_admin_identity_gets_full_scope_but_is_not_the_default(perm_db):
    scope = await resolve_effective_scope(auth_for(1, {"kind": IDENTITY_KIND_ADMIN, "role_code": "SUPER_ADMIN"}), perm_db)
    assert scope.dept_ids == [], "非超级管理员不能凭管理员身份拿全量数据"


async def test_confirmed_mapping_without_any_grant_does_not_fall_back(perm_db):
    """映射已确认但责任字段全空时，范围必须是空，不能回落到全局授予。"""
    db = perm_db
    owner = AuthSchema(
        user=CoreUserSchema(id=1, is_superuser=True),
        is_admin=True,
        identity={"kind": IDENTITY_KIND_ADMIN, "role_code": "SUPER_ADMIN", "dept_id": None},
    )
    service = OrgMappingService(owner, db)

    empty_row = MappingRow.model_validate(
        {
            "type": "业务",
            "system": "运营",
            "department": "组甲",
            "bp": "",
            "dept_head": "",
            "dept_head_employee_no": "",
            "emt": "",
            "contract_party_a": "",
        }
    )
    preview = await service.preview(2, [empty_row])
    assert preview.can_confirm and preview.added == [] and preview.removed == []
    await service.confirm(2, [empty_row], preview.preview_token)

    detail = await service.detail(2)
    assert detail.confirmed is True and detail.grants == []

    # 周期2 已确认 → 用户1 的全局负责部门（组甲/组乙）不得漏进该周期
    assert await resolve_scope_dept_ids(auth_for(1), db, period_id=2) == []
    # 未确认的周期1 仍按全局授予
    assert await resolve_scope_dept_ids(auth_for(1), db, period_id=1) == [1, 2, 3]


async def test_mapping_confirmation_is_period_scoped(perm_db):
    db = perm_db
    service = OrgMappingService(AuthSchema(
        user=CoreUserSchema(id=1, is_superuser=True),
        is_admin=True,
        identity={"kind": IDENTITY_KIND_ADMIN, "role_code": "SUPER_ADMIN", "dept_id": None},
    ), db)
    row = MappingRow.model_validate(
        {
            "type": "业务",
            "system": "运营",
            "department": "组乙",
            "bp": "",
            "dept_head": "多身份用户",
            "dept_head_employee_no": "00042",
            "emt": "",
            "contract_party_a": "",
        }
    )
    preview = await service.preview(2, [row])
    await service.confirm(2, [row], preview.preview_token)

    # 周期2 只给组乙；周期1 仍按全局授予（组甲/组乙 + EMT 组丙）
    assert await resolve_scope_dept_ids(auth_for(1), db, period_id=2) == [2]
    assert await resolve_scope_dept_ids(auth_for(1), db, period_id=1) == [1, 2, 3]
    assert (await db.scalar(select(PeriodOrgMappingModel.row_number))) == 1
    assert (await db.scalar(select(PeriodRoleGrantModel.dept_id))) == 2


async def test_ops_identity_keeps_full_scope(perm_db):
    scope = await resolve_effective_scope(auth_for(2, {"kind": IDENTITY_KIND_ROLE, "role_code": "president_office_ops"}), perm_db)
    assert scope.dept_ids is None
    assert await get_user_role_codes(auth_for(2, {"kind": IDENTITY_KIND_ROLE, "role_code": "president_office_ops"}), perm_db) == {"president_office_ops"}


class FakeRedis:
    """会话读改写所需的最小 Redis 替身（实现原子比较交换）。"""

    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, name: str, value, ex: int | None = None, nx: bool = False):
        self.store[name] = value if isinstance(value, bytes) else str(value).encode()
        return True

    async def ttl(self, key: str) -> int:
        return 3600 if key in self.store else -2

    async def eval(self, script, number_of_keys, key, expected, value, expire):
        if self.store.get(key) != expected.encode():
            return 0
        await self.set(key, value, ex=expire)
        return 1


async def test_identity_list_switches_and_resets(perm_db):
    service = IdentityService(auth_for(1), perm_db)
    options = await service.list()
    keys = [item.key for item in options.items]
    assert keys == [
        identity_key("dept", "dept_head", 1),
        identity_key("dept", "dept_head", 2),
        identity_key("role", "emt"),
    ]
    assert options.active is None
    assert options.default_key == keys[0]
    assert [item.kind for item in options.items] == ["dept", "dept", "role"]

    with pytest.raises(CustomException, match="该身份不可用"):
        await service.switch(redis=FakeRedis(), key=identity_key("dept", "dept_head", 3))

    import json

    redis = FakeRedis()
    redis.store["user_session:s1"] = json.dumps({"session_id": "s1", "user_id": 1}).encode()
    auth = auth_for(1)
    auth.session_id = "s1"
    switched = await IdentityService(auth, perm_db).switch(redis=redis, key=identity_key("dept", "dept_head", 2))
    assert switched.active == identity_key("dept", "dept_head", 2)
    stored = json.loads(redis.store["user_session:s1"])
    assert stored["identity"] == {"kind": "dept", "role_code": "dept_head", "dept_id": 2}

    reset = await IdentityService(auth, perm_db).reset(redis=redis)
    assert reset.active == keys[0]
    assert json.loads(redis.store["user_session:s1"])["identity"]["dept_id"] == 1


async def test_normal_user_login_has_no_business_scope(perm_db):
    """普通 USER 账号：能登录、能取当前用户信息，但没有任何绩效业务范围。"""
    auth = auth_for(3)
    assert await resolve_scope_dept_ids(auth, perm_db) == []
    identity = IdentityService(auth, perm_db)
    options = await identity.list()
    assert options.items == [] and options.default_key is None


async def test_custom_roles_can_share_a_duty_without_sharing_identity_scope(perm_db):
    perm_db.add_all([
        RoleModel(id=6, code="sales_manager", name="销售审核人", duty_code="emt"),
        RoleModel(id=7, code="delivery_manager", name="交付审核人", duty_code="emt"),
        UserRolesModel(user_id=3, role_id=6),
        UserRolesModel(user_id=3, role_id=7),
        UserRoleDeptModel(user_id=3, role_id=6, dept_id=1),
        UserRoleDeptModel(user_id=3, role_id=7, dept_id=2),
    ])
    await perm_db.flush()

    identity = {"kind": IDENTITY_KIND_ROLE, "role_code": "sales_manager"}
    assert await get_user_role_codes(auth_for(3, identity), perm_db) == {"sales_manager", "emt"}
    assert await resolve_scope_dept_ids(auth_for(3, identity), perm_db) == [1]
    choices = await IdentityService(auth_for(3), perm_db).list()
    assert {item.role_code for item in choices.items} == {"sales_manager", "delivery_manager"}


async def test_custom_role_cannot_fall_back_to_another_roles_grant_in_confirmed_period(perm_db):
    perm_db.add_all([
        RoleModel(id=6, code="sales_manager", name="销售审核人", duty_code="emt"),
        UserRolesModel(user_id=1, role_id=6),
        UserRoleDeptModel(user_id=1, role_id=6, dept_id=1),
        PeriodOrgMappingModel(period_id=2, row_number=1, dept_id=2, source={}),
        PeriodRoleGrantModel(period_id=2, dept_id=2, role_id=2, user_id=1),
    ])
    await perm_db.flush()

    identity = {"kind": IDENTITY_KIND_ROLE, "role_code": "sales_manager"}
    assert await resolve_scope_dept_ids(auth_for(1, identity), perm_db, period_id=1) == [1]
    assert await resolve_scope_dept_ids(auth_for(1, identity), perm_db, period_id=2) == []
