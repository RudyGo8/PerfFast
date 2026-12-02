"""业务数据范围解析器（M02 冻结接口）。

与 FastStack 自带的 `core/permission.py` **刻意独立**：后者按「创建人所在部门」过滤，
而绩效业务的数据归属是业务表上的 `dept_id`（合约属于哪个部门、指标由哪个部门承接），
两者语义不同，混用会直接导致越权或漏数据。

对外只暴露三个入口，其他分支不得自行拼部门集合或另写角色判断：

- `resolve_effective_scope`：唯一解析入口，返回角色码、可见部门与是否管理员三态。
- `resolve_scope_dept_ids`：兼容壳，等价于 `resolve_effective_scope(...).dept_ids`。
- `get_user_role_codes`：当前生效身份下的业务角色码（供服务层做动作级校验）。

授予来源统一在这里合并：`biz_dept_profile.head_id`（部门负责人）、
`biz_user_role_dept`（EMT / 人力BP / 签约甲方）、`biz_editor_auth`（编制人，按模块）、
`biz_period_role_grant`（人员映射按周期确认的责任角色）。

周期隔离：`biz_period_org_mapping` 有该周期的人员映射行，即视为该周期已确认映射，
四个责任角色的部门范围**只**取映射授予；本人无行就是空范围，绝不回落到全局授予。
映射已确认但全员责任字段为空时同样给出空范围（空授权不等于未确认）。
"""

from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    FULL_SCOPE_ROLES,
    PERIOD_MAPPED_ROLES,
    ROLE_CONTRACT_PARTY_A,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_HRBP,
    ROLE_SYSTEM_ADMIN,
)
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel, UserRoleDeptModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel

# 身份类型：dept=按部门切换的被考核人/编制人身份；role=职能角色；admin=管理员身份。
IDENTITY_KIND_DEPT: Final = "dept"
IDENTITY_KIND_ROLE: Final = "role"
IDENTITY_KIND_ADMIN: Final = "admin"

# 同一角色在多个部门任职时，必须按部门分别切换身份（其余职能角色按角色聚合）。
DEPT_SCOPED_IDENTITY_ROLES: Final = frozenset({ROLE_DEPT_HEAD, ROLE_EDITOR})

# 有业务部门授予、需要按部门解析的角色。其余业务角色没有部门归属（如数据提供人按本人承接取数）。
DEPT_GRANTED_ROLES: Final = frozenset({ROLE_DEPT_HEAD, ROLE_EMT, ROLE_HRBP, ROLE_CONTRACT_PARTY_A, ROLE_EDITOR})


class ScopeDeniedError(CustomException):
    """无数据权限。

    必须继承 `CustomException` 而不是内置 `PermissionError`：全局只注册了 CustomException
    的处理器，裸 `PermissionError` 会落到兜底的 `Exception` 处理器并返回 500，把「越权」
    误报成「服务器故障」。统一 403 且与「资源不存在」同文案，避免泄露存在性。
    """

    def __init__(self, msg: str = "无权访问该数据") -> None:
        super().__init__(msg=msg, code=RET.FORBIDDEN.code)


@dataclass(frozen=True)
class EffectiveIdentity:
    """当前生效的绩效身份；序列化后原样存进 Redis 会话的 `identity` 字段。"""

    kind: str
    role_code: str
    dept_id: int | None = None

    @classmethod
    def parse(cls, raw: Any) -> "EffectiveIdentity | None":
        """解析会话里的身份字典；结构不合法返回 None（调用方按「身份失效」处理，不回落）。"""
        if not isinstance(raw, dict):
            return None
        kind = raw.get("kind")
        role_code = raw.get("role_code")
        dept_id = raw.get("dept_id")
        if kind not in (IDENTITY_KIND_DEPT, IDENTITY_KIND_ROLE, IDENTITY_KIND_ADMIN) or not isinstance(role_code, str) or not role_code:
            return None
        if dept_id is not None and (not isinstance(dept_id, int) or isinstance(dept_id, bool) or dept_id < 1):
            return None
        if kind == IDENTITY_KIND_DEPT and dept_id is None:
            return None
        return cls(kind=kind, role_code=role_code, dept_id=dept_id)

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "role_code": self.role_code, "dept_id": self.dept_id}


@dataclass(frozen=True)
class EffectiveScope:
    """一次解析的完整结果。`dept_ids is None` 表示不限制部门。"""

    role_codes: frozenset[str]
    dept_ids: list[int] | None
    is_admin: bool
    identity: EffectiveIdentity | None = None


def _identity_present(auth: AuthSchema) -> bool:
    """会话是否携带身份字段（哪怕结构非法，也算「已切换」，不能回落到聚合角色）。"""
    return getattr(auth, "identity", None) is not None


async def _all_role_codes(auth: AuthSchema, db: AsyncSession) -> set[str]:
    """用户被授予的全部角色码（不做身份裁剪）。"""
    if not auth.user or not auth.user.id:
        return set()
    stmt = (
        select(RoleModel.code).join(RoleModel.users).where(UserModel.id == auth.user.id, UserModel.status == 0, UserModel.is_deleted.is_(False), RoleModel.status == 0, RoleModel.is_deleted.is_(False))
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {str(code) for code in rows if code}


async def get_user_role_codes(auth: AuthSchema, db: AsyncSession) -> set[str]:
    """当前生效身份下的业务角色码集合。

    切换身份后只保留该业务角色：服务层的动作级角色校验（审批、签署、初审…）随之收敛，
    避免「以部门负责人身份操作 EMT 审批」。系统角色（USER/ADMIN 等）始终保留。
    未切换身份时返回全部角色，保持存量行为。
    """
    codes = await _all_role_codes(auth, db)
    if not _identity_present(auth):
        return codes
    identity = EffectiveIdentity.parse(auth.identity)
    if identity is None:
        return {code for code in codes if code not in settings.BUSINESS_ROLE_CODES}
    if identity.kind == IDENTITY_KIND_ADMIN:
        return codes
    return {code for code in codes if code not in settings.BUSINESS_ROLE_CODES or code == identity.role_code}


async def _period_grants(db: AsyncSession, period_id: int) -> tuple[bool, dict[int, dict[str, set[int]]]]:
    """读取某周期的人员映射授权。

    返回 `(该周期是否已确认过映射, {用户ID: {角色码: 部门集合}})`。
    第一个值以 `biz_period_org_mapping` 是否存在该周期行为准，而不是以授权行是否为空为准——
    映射确认后若所有责任字段为空，授权集合本来就该是空的，此时回落到全局授予会直接造成跨周期越权。
    """
    confirmed = await db.scalar(select(PeriodOrgMappingModel.period_id).where(PeriodOrgMappingModel.period_id == period_id).limit(1))
    if confirmed is None:
        return False, {}
    rows = (
        await db.execute(
            select(PeriodRoleGrantModel.user_id, RoleModel.code, PeriodRoleGrantModel.dept_id)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .where(
                PeriodRoleGrantModel.period_id == period_id,
                RoleModel.code.in_(PERIOD_MAPPED_ROLES),
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
        )
    ).all()
    grants: dict[int, dict[str, set[int]]] = {}
    for user_id, role_code, dept_id in rows:
        grants.setdefault(user_id, {}).setdefault(str(role_code), set()).add(dept_id)
    return True, grants


async def _role_dept_scope(
    auth: AuthSchema,
    db: AsyncSession,
    role_code: str,
    *,
    mapped_active: bool,
    mapped: dict[str, set[int]],
    module: str | None,
) -> set[int]:
    """单个业务角色的部门授予（已按周期映射归一）。"""
    if role_code not in DEPT_GRANTED_ROLES:
        return set()
    if role_code in PERIOD_MAPPED_ROLES and mapped_active:
        return set(mapped.get(role_code, set()))

    if role_code == ROLE_DEPT_HEAD:
        stmt = select(DeptProfileModel.dept_id).where(DeptProfileModel.head_id == auth.user.id)
        return set((await db.execute(stmt)).scalars().all())

    if role_code == ROLE_EDITOR:
        # 编制人按模块授权，不随周期映射变化
        stmt = select(EditorAuthModel.dept_id).where(
            EditorAuthModel.user_id == auth.user.id,
            EditorAuthModel.status == 0,
        )
        if module:
            stmt = stmt.where(EditorAuthModel.module == module)
        return set((await db.execute(stmt)).scalars().all())

    stmt = select(UserRoleDeptModel.dept_id).where(
        UserRoleDeptModel.user_id == auth.user.id,
        UserRoleDeptModel.role_id.in_(select(RoleModel.id).where(RoleModel.code == role_code)),
    )
    return set((await db.execute(stmt)).scalars().all())


async def role_dept_grants(
    auth: AuthSchema,
    db: AsyncSession,
    role_code: str,
    module: str | None = None,
    period_id: int | None = None,
) -> set[int]:
    """单个业务角色在指定周期/模块下的部门授予（身份列表与范围解析共用同一口径）。"""
    if not auth.user or not auth.user.id:
        return set()
    mapped_active, grants_by_user = (False, {})
    if period_id is not None:
        mapped_active, grants_by_user = await _period_grants(db, period_id)
    return await _role_dept_scope(
        auth,
        db,
        role_code,
        mapped_active=mapped_active,
        mapped=grants_by_user.get(auth.user.id, {}),
        module=module,
    )


async def _identity_scope(
    auth: AuthSchema,
    db: AsyncSession,
    role_codes: set[str],
    identity: EffectiveIdentity,
    module: str | None,
    period_id: int | None,
) -> EffectiveScope:
    """按当前身份收敛范围；身份失效时返回空范围而不是回落。"""
    if identity.kind == IDENTITY_KIND_ADMIN:
        if auth.user.is_superuser or identity.role_code in role_codes:
            return EffectiveScope(frozenset(role_codes), None, True, identity)
        return EffectiveScope(frozenset(role_codes), [], False, identity)

    if identity.role_code not in role_codes:
        # 角色已被收回：身份失效，拒绝而不是借用其他角色的授予
        return EffectiveScope(frozenset(role_codes), [], False, identity)

    active_roles = frozenset({identity.role_code})
    if identity.role_code in FULL_SCOPE_ROLES:
        return EffectiveScope(active_roles, None, identity.role_code == ROLE_SYSTEM_ADMIN, identity)

    dept_ids = await role_dept_grants(auth, db, identity.role_code, module, period_id)

    if identity.kind == IDENTITY_KIND_DEPT:
        if identity.dept_id not in dept_ids:
            return EffectiveScope(active_roles, [], False, identity)
        return EffectiveScope(active_roles, [identity.dept_id], False, identity)

    return EffectiveScope(active_roles, sorted(dept_ids), False, identity)


async def resolve_effective_scope(
    auth: AuthSchema,
    db: AsyncSession,
    module: str | None = None,
    period_id: int | None = None,
) -> EffectiveScope:
    """冻结接口：解析当前用户的角色、可见部门与管理员标记。

    参数:
    - module: 编制授权的模块码；传入时只统计该模块的授权部门，不传则统计全部授权。
    - period_id: 考核周期；传入且该周期已确认人员映射时，四个责任角色的部门范围以映射为准。

    `dept_ids is None` 表示不限制；`[]` 表示无任何可访问部门。
    """
    if not auth.user or not auth.user.id:
        return EffectiveScope(frozenset(), [], False, None)

    role_codes = await _all_role_codes(auth, db)

    if _identity_present(auth):
        identity = EffectiveIdentity.parse(auth.identity)
        if identity is None:
            return EffectiveScope(frozenset(role_codes), [], False, None)
        return await _identity_scope(auth, db, role_codes, identity, module, period_id)

    if auth.user.is_superuser:
        return EffectiveScope(frozenset(role_codes), None, True, None)

    if role_codes & FULL_SCOPE_ROLES:
        return EffectiveScope(frozenset(role_codes), None, ROLE_SYSTEM_ADMIN in role_codes, None)

    mapped_active, grants_by_user = (False, {})
    if period_id is not None:
        mapped_active, grants_by_user = await _period_grants(db, period_id)
    mapped = grants_by_user.get(auth.user.id, {})

    ids: set[int] = set()
    for role_code in role_codes:
        ids.update(
            await _role_dept_scope(
                auth,
                db,
                role_code,
                mapped_active=mapped_active,
                mapped=mapped,
                module=module,
            )
        )

    return EffectiveScope(frozenset(role_codes), sorted(ids), False, None)


async def resolve_scope_dept_ids(
    auth: AuthSchema,
    db: AsyncSession,
    module: str | None = None,
    period_id: int | None = None,
) -> list[int] | None:
    """兼容壳：只取 `resolve_effective_scope` 的部门部分。"""
    return (await resolve_effective_scope(auth, db, module, period_id)).dept_ids


async def assert_dept_readable(
    auth: AuthSchema,
    db: AsyncSession,
    dept_id: int | None,
    module: str | None = None,
    period_id: int | None = None,
) -> None:
    """校验指定部门是否在当前用户的数据范围内，否则抛 `ScopeDeniedError`。

    记录不存在与无权限返回同一错误，避免泄露资源存在性。
    """
    scope = await resolve_scope_dept_ids(auth, db, module, period_id)
    if scope is None:
        return
    if dept_id is None or dept_id not in scope:
        raise ScopeDeniedError("无权访问该数据")


def apply_dept_scope(query, column, scope: list[int] | None):
    """把部门范围套用到查询上；`scope is None` 时不加条件。"""
    if scope is None:
        return query
    return query.where(column.in_(scope))


__all__: Final = [
    "DEPT_SCOPED_IDENTITY_ROLES",
    "IDENTITY_KIND_ADMIN",
    "IDENTITY_KIND_DEPT",
    "IDENTITY_KIND_ROLE",
    "EffectiveIdentity",
    "EffectiveScope",
    "ScopeDeniedError",
    "apply_dept_scope",
    "assert_dept_readable",
    "get_user_role_codes",
    "resolve_effective_scope",
    "resolve_scope_dept_ids",
    "role_dept_grants",
]
