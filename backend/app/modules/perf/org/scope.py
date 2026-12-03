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

请求级复用：角色码、周期授权、角色部门授予与最终范围都缓存在请求会话的 `info` 上，
同一请求内多次解析只查一次库；缓存不跨请求，权限变更在下一个请求立即生效。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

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


_SCOPE_CACHE_KEY: Final = "perf_scope_cache"


def _scope_cache(db: AsyncSession) -> dict[tuple[Any, ...], Any]:
    """请求级缓存：挂在请求会话的 `info` 上，随会话销毁。

    同一个 HTTP 请求内，角色码 / 周期授权 / 部门授予 / 最终范围会被多处重复解析
    （工作台一次请求就要解析 4~5 遍）。缓存键包含用户与身份指纹，因此不会跨用户、
    跨身份复用；也不跨请求，下一次请求必然重新查库，权限变更即时生效。
    """
    cache = db.info.get(_SCOPE_CACHE_KEY)
    if cache is None:
        cache = {}
        db.info[_SCOPE_CACHE_KEY] = cache
    return cache


@event.listens_for(Session, "after_flush")
def _invalidate_scope_cache(session: Session, flush_context: object) -> None:
    """同一请求内先写后读必须看到最新授予：任何 flush 之后丢弃请求级范围缓存。"""
    session.info.pop(_SCOPE_CACHE_KEY, None)


def _identity_cache_key(auth: AuthSchema) -> tuple[str, ...]:
    """身份指纹：区分「未切换」「结构非法」「具体身份」三种状态，避免互相命中。"""
    raw = getattr(auth, "identity", None)
    if raw is None:
        return ("none",)
    identity = EffectiveIdentity.parse(raw)
    if identity is None:
        return ("invalid",)
    return (identity.kind, identity.role_code, str(identity.dept_id))


async def _all_role_codes(auth: AuthSchema, db: AsyncSession) -> set[str]:
    """用户被授予的全部角色码（不做身份裁剪）。"""
    if not auth.user or not auth.user.id:
        return set()
    cache = _scope_cache(db)
    key = ("role_codes", auth.user.id)
    cached = cache.get(key)
    if cached is not None:
        return set(cached)
    stmt = (
        select(RoleModel.code).join(RoleModel.users).where(UserModel.id == auth.user.id, UserModel.status == 0, UserModel.is_deleted.is_(False), RoleModel.status == 0, RoleModel.is_deleted.is_(False))
    )
    rows = (await db.execute(stmt)).scalars().all()
    codes = frozenset(str(code) for code in rows if code)
    cache[key] = codes
    return set(codes)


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
    cache = _scope_cache(db)
    key = ("period_grants", period_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    confirmed = await db.scalar(select(PeriodOrgMappingModel.period_id).where(PeriodOrgMappingModel.period_id == period_id).limit(1))
    if confirmed is None:
        result: tuple[bool, dict[int, dict[str, set[int]]]] = (False, {})
    else:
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
        result = (True, grants)
    cache[key] = result
    return result


async def role_dept_grants_map(
    auth: AuthSchema,
    db: AsyncSession,
    role_codes: Iterable[str],
    module: str | None = None,
    period_id: int | None = None,
) -> dict[str, set[int]]:
    """批量解析多个业务角色的部门授予，每类来源最多一条查询。

    与逐个角色调用 `role_dept_grants` 结果一致：周期映射优先；部门负责人取
    `biz_dept_profile.head_id`；编制人取 `biz_editor_auth`（按模块）；其余角色取
    `biz_user_role_dept`。返回的字典覆盖所有请求的角色（无授予则为空集合）。
    """
    if not auth.user or not auth.user.id:
        return {}
    codes = {code for code in role_codes if code in DEPT_GRANTED_ROLES}
    if not codes:
        return {}
    cache = _scope_cache(db)
    key = ("grants", auth.user.id, frozenset(codes), module or "", period_id or 0)
    cached = cache.get(key)
    if cached is not None:
        return {code: set(dept_ids) for code, dept_ids in cached.items()}

    mapped_active, grants_by_user = (False, {})
    if period_id is not None:
        mapped_active, grants_by_user = await _period_grants(db, period_id)
    mapped = grants_by_user.get(auth.user.id, {})

    result: dict[str, set[int]] = {code: set() for code in codes}
    direct: list[str] = []
    for code in codes:
        if code in PERIOD_MAPPED_ROLES and mapped_active:
            result[code] = set(mapped.get(code, set()))
        else:
            direct.append(code)

    if ROLE_DEPT_HEAD in direct:
        rows = await db.execute(select(DeptProfileModel.dept_id).where(DeptProfileModel.head_id == auth.user.id))
        result[ROLE_DEPT_HEAD] = set(rows.scalars().all())
    if ROLE_EDITOR in direct:
        stmt = select(EditorAuthModel.dept_id).where(
            EditorAuthModel.user_id == auth.user.id,
            EditorAuthModel.status == 0,
        )
        if module:
            stmt = stmt.where(EditorAuthModel.module == module)
        result[ROLE_EDITOR] = set((await db.execute(stmt)).scalars().all())
    others = [code for code in direct if code not in (ROLE_DEPT_HEAD, ROLE_EDITOR)]
    if others:
        rows = (
            await db.execute(
                select(RoleModel.code, UserRoleDeptModel.dept_id)
                .join(RoleModel, RoleModel.id == UserRoleDeptModel.role_id)
                .where(UserRoleDeptModel.user_id == auth.user.id, RoleModel.code.in_(others))
            )
        ).all()
        for role_code, dept_id in rows:
            result.setdefault(str(role_code), set()).add(dept_id)

    cache[key] = {code: frozenset(dept_ids) for code, dept_ids in result.items()}
    return {code: set(dept_ids) for code, dept_ids in result.items()}


async def role_dept_grants(
    auth: AuthSchema,
    db: AsyncSession,
    role_code: str,
    module: str | None = None,
    period_id: int | None = None,
) -> set[int]:
    """单个业务角色在指定周期/模块下的部门授予（身份列表与范围解析共用同一口径）。"""
    return (await role_dept_grants_map(auth, db, (role_code,), module, period_id)).get(role_code, set())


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

    cache = _scope_cache(db)
    # 同一个 user_id 可能以不同 AuthSchema 出现（超管标记不同），缓存键必须带上超管标记
    cache_key = ("scope", auth.user.id, bool(auth.user.is_superuser), _identity_cache_key(auth), module or "", period_id or 0)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    role_codes = await _all_role_codes(auth, db)

    if _identity_present(auth):
        identity = EffectiveIdentity.parse(auth.identity)
        if identity is None:
            result = EffectiveScope(frozenset(role_codes), [], False, None)
        else:
            result = await _identity_scope(auth, db, role_codes, identity, module, period_id)
    elif auth.user.is_superuser:
        result = EffectiveScope(frozenset(role_codes), None, True, None)
    elif role_codes & FULL_SCOPE_ROLES:
        result = EffectiveScope(frozenset(role_codes), None, ROLE_SYSTEM_ADMIN in role_codes, None)
    else:
        grants = await role_dept_grants_map(auth, db, role_codes, module, period_id)
        ids: set[int] = set()
        for dept_ids in grants.values():
            ids.update(dept_ids)
        result = EffectiveScope(frozenset(role_codes), sorted(ids), False, None)

    cache[cache_key] = result
    return result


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
    "role_dept_grants_map",
]
