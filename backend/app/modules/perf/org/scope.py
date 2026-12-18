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
跨周期解析（不带周期筛选的列表）先批量预热各周期的可用性与映射授权，再逐周期复用同一套合并逻辑。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final

from app.common.enums import RET
from app.core.admin import has_admin_privilege, is_admin
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    ALL_ROLES,
    FULL_INDEX_WRITE_ROLES,
    FULL_SCOPE_ROLES,
    MODULE_CONTRACT,
    PERIOD_MAPPED_ROLES,
    RESTRICTED_INDEX_WRITE_ROLES,
    ROLE_CONTRACT_PARTY_A,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_HRBP,
    ROLE_STRATEGY_ADMIN,
    ROLE_SUPER_ADMIN,
)
from app.modules.perf.org.model import (
    DeptProfileModel,
    EditorAuthModel,
    UserRoleDeptModel,
)
from app.modules.perf.org_mapping.model import (
    PeriodOrgMappingModel,
    PeriodRoleGrantModel,
)
from app.modules.perf.org_mapping.schema import STRICT_PERIOD_CODE
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel
from sqlalchemy import and_, event, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

# 身份类型：dept=按部门切换的被考核人/编制人身份；role=职能角色；admin=管理员身份。
IDENTITY_KIND_DEPT: Final = "dept"
IDENTITY_KIND_ROLE: Final = "role"
IDENTITY_KIND_ADMIN: Final = "admin"

# 同一角色在多个部门任职时，必须按部门分别切换身份（其余职能角色按角色聚合）。
DEPT_SCOPED_IDENTITY_ROLES: Final = frozenset({ROLE_DEPT_HEAD, ROLE_EDITOR})

# 有业务部门授予、需要按部门解析的角色。其余业务角色没有部门归属（如数据提供人按本人承接取数）。
DEPT_GRANTED_ROLES: Final = frozenset(
    {ROLE_DEPT_HEAD, ROLE_EMT, ROLE_HRBP, ROLE_CONTRACT_PARTY_A, ROLE_EDITOR}
)


def _full_scope(role_code: str | None, module: str | None) -> bool:
    """角色在该模块是否不限部门。

    战略管理要核验**全量部门**的战略指标（目标制定权限矩阵），但它没有部门授予，
    也不该因此拿到数据需求等其他模块的全量范围，所以只在合约模块内按全量处理。
    """
    if role_code in FULL_SCOPE_ROLES:
        return True
    return role_code == ROLE_STRATEGY_ADMIN and module == MODULE_CONTRACT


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
        if (
            kind not in (IDENTITY_KIND_DEPT, IDENTITY_KIND_ROLE, IDENTITY_KIND_ADMIN)
            or not isinstance(role_code, str)
            or not role_code
        ):
            return None
        if dept_id is not None and (
            not isinstance(dept_id, int) or isinstance(dept_id, bool) or dept_id < 1
        ):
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


def _identity_cache_key(auth: AuthSchema) -> tuple[str | frozenset[str] | None, ...]:
    """身份指纹：区分「未切换」「结构非法」「具体身份」三种状态，避免互相命中。"""
    raw = getattr(auth, "identity", None)
    if raw is None:
        return ("none", auth.allowed_role_codes)
    identity = EffectiveIdentity.parse(raw)
    if identity is None:
        return ("invalid",)
    return (identity.kind, identity.role_code, str(identity.dept_id))


@dataclass(frozen=True)
class GrantedRole:
    id: int
    code: str
    duty: str | None


async def _active_roles(auth: AuthSchema, db: AsyncSession) -> dict[str, GrantedRole]:
    if not auth.user or not auth.user.id:
        return {}
    cache = _scope_cache(db)
    key = ("roles", auth.user.id)
    if key not in cache:
        stmt = (
            select(RoleModel.id, RoleModel.code, RoleModel.duty_code)
            .join(RoleModel.users)
            .where(
                UserModel.id == auth.user.id,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
        )
        cache[key] = {
            code: GrantedRole(role_id, code, duty)
            for role_id, code, duty in await db.execute(stmt)
        }
    roles = cache[key]
    if auth.allowed_role_codes is None:
        return roles
    return {
        code: role for code, role in roles.items() if code in auth.allowed_role_codes
    }


async def _is_admin(auth: AuthSchema, db: AsyncSession) -> bool:
    """`is_admin` 的请求级缓存：同一请求内账号资格不变，范围解析不必每次都查角色表。"""
    cache = _scope_cache(db)
    key = (
        "is_admin",
        auth.user.id if auth.user else None,
        bool(auth.is_admin),
        bool(auth.user.is_superuser),
    )
    if key not in cache:
        cache[key] = await is_admin(auth, db)
    return cache[key]


def _role_codes(roles: Iterable[GrantedRole]) -> set[str]:
    codes: set[str] = set()
    for role in roles:
        if role.code not in ALL_ROLES:
            codes.add(role.code)
        if role.duty:
            codes.add(role.duty)
    return codes


def _identity_role(
    roles: dict[str, GrantedRole], identity: EffectiveIdentity
) -> GrantedRole | None:
    role = roles.get(identity.role_code)
    if role is None or role.duty is None:
        return None
    expected = (
        IDENTITY_KIND_DEPT
        if role.duty in DEPT_SCOPED_IDENTITY_ROLES
        else IDENTITY_KIND_ROLE
    )
    return role if identity.kind == expected else None


async def get_user_role_codes(auth: AuthSchema, db: AsyncSession) -> set[str]:
    """返回实际角色编码和其已配置的业务职责，按当前会话身份裁剪。

    已确认当前周期映射时，周期责任角色还要求本人在该周期仍有责任授权：
    责任人被替换后即使残留 `sys_user_roles` 绑定，也不再具备动作级权限。
    """
    roles = await _active_roles(auth, db)
    if not _identity_present(auth):
        codes = _role_codes(roles.values())
    else:
        identity = EffectiveIdentity.parse(auth.identity)
        selected = _identity_role(roles, identity) if identity else None
        codes = _role_codes(
            role for role in roles.values() if role.duty is None or role == selected
        )
    return codes - await _unmapped_period_role_codes(auth, db, roles)


async def business_roles(auth: AuthSchema, db: AsyncSession) -> list[GrantedRole]:
    """Active business role assignments eligible for this operation."""
    return [
        role
        for role in (await _active_roles(auth, db)).values()
        if role.duty is not None
    ]


async def department_authorization(
    auth: AuthSchema,
    db: AsyncSession,
    dept_id: int,
    period_id: int | None,
    module: str | None = None,
) -> AuthSchema:
    """Restrict the role/field policy to roles that cover this specific department."""
    if (
        auth.identity is not None
        or auth.role_permissions is None
        or has_admin_privilege(auth)
    ):
        return auth
    roles = await _department_roles(auth, db, dept_id, period_id, module)
    return auth.model_copy(
        update={"allowed_role_codes": frozenset(role.code for role in roles)}
    )


async def roles_for_department(
    auth: AuthSchema,
    db: AsyncSession,
    dept_id: int,
    period_id: int | None,
    module: str | None = None,
) -> set[str]:
    """Roles whose own scope contains the target department in the requested period."""
    if auth.identity is not None:
        scoped = await resolve_effective_scope(auth, db, module, period_id)
        return (
            await get_user_role_codes(auth, db)
            if scoped.dept_ids is None or dept_id in scoped.dept_ids
            else set()
        )
    return _role_codes(await _department_roles(auth, db, dept_id, period_id, module))


async def _department_roles(
    auth: AuthSchema,
    db: AsyncSession,
    dept_id: int,
    period_id: int | None,
    module: str | None,
) -> list[GrantedRole]:
    if period_id is not None and not await period_accessible(auth, db, period_id):
        return []
    matched = []
    for role in await business_roles(auth, db):
        duty = role.duty
        if duty is None:
            continue
        if _full_scope(duty, module) or (
            duty in DEPT_GRANTED_ROLES
            and dept_id
            in await role_dept_grants(
                auth, db, duty, module, period_id, selected_role_code=role.code
            )
        ):
            matched.append(role)
    return matched


async def _unmapped_period_role_codes(
    auth: AuthSchema,
    db: AsyncSession,
    roles: dict[str, GrantedRole],
) -> set[str]:
    """当前周期已确认映射时，返回本人已无责任授权的周期角色编码。"""
    if not auth.user or not auth.user.id:
        return set()
    if not any(role.duty in PERIOD_MAPPED_ROLES for role in roles.values()):
        # 本人没有任何周期责任角色：无论映射是否确认都不会有编码被剔除，
        # 直接跳过周期与授权查询（运营/战略管理等职能角色每次请求少 3 次往返）。
        return set()
    period_id = await _current_period_id(db)
    if period_id is None:
        return set()
    mapped_active, grants_by_user = await _period_grants(db, period_id)
    if not mapped_active:
        return set()
    held = {
        role_id
        for role_id, dept_ids in grants_by_user.get(auth.user.id, {}).items()
        if dept_ids
    }
    dropped: set[str] = set()
    for role in roles.values():
        if role.duty in PERIOD_MAPPED_ROLES and role.id not in held:
            dropped.update((role.code, role.duty))
    return dropped


async def _current_period_id(db: AsyncSession) -> int | None:
    """当前启用的考核周期ID；没有当前周期时不猜测。"""
    cache = _scope_cache(db)
    key = ("current_period",)
    if key not in cache:
        cache[key] = await db.scalar(
            select(PeriodModel.id)
            .where(
                PeriodModel.is_current.is_(True),
                PeriodModel.status == 0,
                PeriodModel.is_deleted.is_(False),
            )
            .order_by(PeriodModel.id)
            .limit(1)
        )
    return cache[key]


async def _period_grants(
    db: AsyncSession, period_id: int
) -> tuple[bool, dict[int, dict[int, set[int]]]]:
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
    confirmed = await db.scalar(
        select(PeriodOrgMappingModel.period_id)
        .where(PeriodOrgMappingModel.period_id == period_id)
        .limit(1)
    )
    if confirmed is None:
        code = await db.scalar(
            select(PeriodModel.period_code).where(PeriodModel.id == period_id)
        )
        result: tuple[bool, dict[int, dict[int, set[int]]]] = (
            (code or "").strip().upper() == STRICT_PERIOD_CODE,
            {},
        )
    else:
        rows = (
            await db.execute(
                select(
                    PeriodRoleGrantModel.user_id,
                    RoleModel.id,
                    PeriodRoleGrantModel.dept_id,
                )
                .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                .where(
                    PeriodRoleGrantModel.period_id == period_id,
                    RoleModel.duty_code.in_(PERIOD_MAPPED_ROLES),
                    RoleModel.status == 0,
                    RoleModel.is_deleted.is_(False),
                )
            )
        ).all()
        grants: dict[int, dict[int, set[int]]] = {}
        for user_id, role_id, dept_id in rows:
            grants.setdefault(user_id, {}).setdefault(role_id, set()).add(dept_id)
        result = (True, grants)
    cache[key] = result
    return result


async def _warm_periods(db: AsyncSession, period_ids: list[int]) -> None:
    """批量预热多个周期的可用性与映射授权：跨周期解析时每个周期不再各查一遍。"""
    cache = _scope_cache(db)
    missing_access = [
        period_id
        for period_id in period_ids
        if ("period_access", period_id) not in cache
    ]
    missing = [
        period_id
        for period_id in period_ids
        if ("period_grants", period_id) not in cache
    ]
    if not missing_access and not missing:
        return
    rows = (
        await db.execute(
            select(PeriodModel.id, PeriodModel.period_code, PeriodModel.status).where(
                PeriodModel.id.in_(missing_access or missing),
                PeriodModel.is_deleted.is_(False),
            )
        )
    ).all()
    codes = {row.id: row.period_code for row in rows}
    for row in rows:
        cache[("period_access", row.id)] = row.status == 0
    if not missing:
        return
    confirmed = set(
        await db.scalars(
            select(PeriodOrgMappingModel.period_id).where(
                PeriodOrgMappingModel.period_id.in_(missing)
            )
        )
    )
    grants: dict[int, dict[int, dict[int, set[int]]]] = {}
    if confirmed:
        grant_rows = (
            await db.execute(
                select(
                    PeriodRoleGrantModel.period_id,
                    PeriodRoleGrantModel.user_id,
                    RoleModel.id,
                    PeriodRoleGrantModel.dept_id,
                )
                .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                .where(
                    PeriodRoleGrantModel.period_id.in_(confirmed),
                    RoleModel.duty_code.in_(PERIOD_MAPPED_ROLES),
                    RoleModel.status == 0,
                    RoleModel.is_deleted.is_(False),
                )
            )
        ).all()
        for period_id, user_id, role_id, dept_id in grant_rows:
            grants.setdefault(period_id, {}).setdefault(user_id, {}).setdefault(
                role_id, set()
            ).add(dept_id)
    for period_id in missing:
        if period_id in confirmed:
            cache[("period_grants", period_id)] = (True, grants.get(period_id, {}))
        else:
            code = codes.get(period_id)
            cache[("period_grants", period_id)] = (
                (code or "").strip().upper() == STRICT_PERIOD_CODE,
                {},
            )


async def _explicit_role_depts(
    db: AsyncSession, user_id: int, role_ids: list[int]
) -> dict[int, set[int]]:
    """本人显式的角色-部门授予；与周期、模块无关，按（用户, 角色集合）缓存。"""
    cache = _scope_cache(db)
    key = ("explicit_depts", user_id, frozenset(role_ids))
    cached = cache.get(key)
    if cached is None:
        rows = await db.execute(
            select(UserRoleDeptModel.role_id, UserRoleDeptModel.dept_id).where(
                UserRoleDeptModel.user_id == user_id,
                UserRoleDeptModel.role_id.in_(role_ids),
                UserRoleDeptModel.is_deleted.is_(False),
            )
        )
        explicit: dict[int, set[int]] = {}
        for role_id, dept_id in rows:
            explicit.setdefault(role_id, set()).add(dept_id)
        cached = {
            role_id: frozenset(dept_ids) for role_id, dept_ids in explicit.items()
        }
        cache[key] = cached
    return {role_id: set(dept_ids) for role_id, dept_ids in cached.items()}


async def _legacy_head_depts(db: AsyncSession, user_id: int) -> set[int]:
    """本人作为部门负责人的部门（历史口径）；按用户缓存。"""
    cache = _scope_cache(db)
    key = ("legacy_head_depts", user_id)
    if key not in cache:
        cache[key] = frozenset(
            await db.scalars(
                select(DeptProfileModel.dept_id).where(
                    DeptProfileModel.head_id == user_id,
                    DeptProfileModel.is_deleted.is_(False),
                )
            )
        )
    return set(cache[key])


async def _active_dept_ids(db: AsyncSession, dept_ids: set[int]) -> set[int]:
    """其中仍启用的部门；按部门集合缓存，跨周期解析时相同集合只查一次。"""
    if not dept_ids:
        return set()
    cache = _scope_cache(db)
    key = ("active_depts", frozenset(dept_ids))
    if key not in cache:
        cache[key] = frozenset(
            await db.scalars(
                select(DeptModel.id).where(
                    DeptModel.id.in_(dept_ids),
                    DeptModel.status == 0,
                    DeptModel.is_deleted.is_(False),
                )
            )
        )
    return set(cache[key])


async def editor_dept_ids(
    auth: AuthSchema,
    db: AsyncSession,
    module: str | None,
    period_id: int | None = None,
) -> set[int]:
    """当前用户在指定模块上被授权的部门集合（唯一读取入口）。

    周期口径与 `role_dept_grants_map` 保持一致：未指定周期时，周期专属授权不能扩大权限；
    指定周期时「全局授权 + 该周期授权」合并。季度监控等业务模块直接复用本函数，
    不再各自拼 `EditorAuthModel` 查询。
    """
    if not auth.user or not auth.user.id:
        return set()
    cache = _scope_cache(db)
    key = ("editor_depts", auth.user.id, module, period_id)
    if key in cache:
        return set(cache[key])

    period_filter = (
        EditorAuthModel.period_id.is_(None)
        if period_id is None
        else or_(
            EditorAuthModel.period_id.is_(None), EditorAuthModel.period_id == period_id
        )
    )
    dept_ids = set(
        await db.scalars(
            select(EditorAuthModel.dept_id).where(
                EditorAuthModel.user_id == auth.user.id,
                EditorAuthModel.status == 0,
                EditorAuthModel.is_deleted.is_(False),
                period_filter,
                *(() if module is None else (EditorAuthModel.module == module,)),
            )
        )
    )
    dept_ids &= await _active_dept_ids(db, dept_ids)
    cache[key] = frozenset(dept_ids)
    return dept_ids


async def role_dept_grants_map(
    auth: AuthSchema,
    db: AsyncSession,
    role_codes: Iterable[str],
    module: str | None = None,
    period_id: int | None = None,
    *,
    selected_role_code: str | None = None,
) -> dict[str, set[int]]:
    """解析职责对应的部门；切换身份时仅统计所选角色的授予。"""
    if not auth.user or not auth.user.id:
        return {}
    duties = set(role_codes) & DEPT_GRANTED_ROLES
    if not duties:
        return {}
    cache = _scope_cache(db)
    key = (
        "grants",
        auth.user.id,
        frozenset(duties),
        module,
        period_id,
        selected_role_code,
        auth.allowed_role_codes,
    )
    if key in cache:
        return {duty: set(ids) for duty, ids in cache[key].items()}

    roles = [
        role
        for role in (await _active_roles(auth, db)).values()
        if role.duty in duties
        and (selected_role_code is None or role.code == selected_role_code)
    ]
    result: dict[str, set[int]] = {duty: set() for duty in duties}
    if not roles:
        return result

    # 未指定周期时按当前周期解析责任角色：责任人调整后管理页与业务页同步收敛，
    # 只有未确认映射的周期才回落到全局授予。编制人授权仍按原口径，不随此默认放宽。
    mapping_period_id = (
        period_id if period_id is not None else await _current_period_id(db)
    )
    mapped_active, grants_by_user = (
        await _period_grants(db, mapping_period_id)
        if mapping_period_id is not None
        else (False, {})
    )
    mapped = grants_by_user.get(auth.user.id, {})
    direct = [
        role
        for role in roles
        if not (mapped_active and role.duty in PERIOD_MAPPED_ROLES)
    ]

    explicit = (
        await _explicit_role_depts(db, auth.user.id, [role.id for role in direct])
        if direct
        else {}
    )

    legacy_heads: set[int] = set()
    if any(role.code == ROLE_DEPT_HEAD for role in direct):
        legacy_heads = await _legacy_head_depts(db, auth.user.id)

    editors: set[int] = set()
    if any(role.duty == ROLE_EDITOR for role in direct):
        editors = await editor_dept_ids(auth, db, module, period_id)

    for role in roles:
        if role.duty is None:
            continue
        if mapped_active and role.duty in PERIOD_MAPPED_ROLES:
            ids = mapped.get(role.id, set())
        elif role.code == ROLE_DEPT_HEAD:
            ids = legacy_heads | explicit.get(role.id, set())
        elif role.duty == ROLE_EDITOR:
            ids = (
                editors
                if role.code == ROLE_EDITOR or role.id not in explicit
                else editors & explicit[role.id]
            )
        else:
            ids = explicit.get(role.id, set())
        result[role.duty].update(ids)

    granted_ids = set().union(*result.values())
    active_ids = await _active_dept_ids(db, granted_ids)
    for ids in result.values():
        ids.intersection_update(active_ids)
    cache[key] = {duty: frozenset(ids) for duty, ids in result.items()}
    return result


async def role_dept_grants(
    auth: AuthSchema,
    db: AsyncSession,
    role_code: str,
    module: str | None = None,
    period_id: int | None = None,
    *,
    selected_role_code: str | None = None,
) -> set[int]:
    grants = await role_dept_grants_map(
        auth, db, (role_code,), module, period_id, selected_role_code=selected_role_code
    )
    return grants.get(role_code, set())


async def _identity_scope(
    auth: AuthSchema,
    db: AsyncSession,
    roles: dict[str, GrantedRole],
    identity: EffectiveIdentity,
    module: str | None,
    period_id: int | None,
) -> EffectiveScope:
    selected = _identity_role(roles, identity)
    if identity.kind == IDENTITY_KIND_ADMIN:
        if await _is_admin(auth, db):
            return EffectiveScope(frozenset({ROLE_SUPER_ADMIN}), None, True, identity)
        return EffectiveScope(frozenset(), [], False, identity)

    if not selected or not selected.duty:
        # 角色已被收回或职责已变更，拒绝使用其他角色授予的数据范围。
        return EffectiveScope(frozenset(), [], False, identity)

    active_codes = frozenset(_role_codes([selected]))
    if _full_scope(selected.duty, module):
        return EffectiveScope(active_codes, None, False, identity)

    dept_ids = await role_dept_grants(
        auth, db, selected.duty, module, period_id, selected_role_code=selected.code
    )
    if identity.kind == IDENTITY_KIND_DEPT:
        return EffectiveScope(
            active_codes,
            [identity.dept_id] if identity.dept_id in dept_ids else [],
            False,
            identity,
        )
    return EffectiveScope(active_codes, sorted(dept_ids), False, identity)


async def period_accessible(auth: AuthSchema, db: AsyncSession, period_id: int) -> bool:
    """周期是否可用：周期存在且未停用/删除。

    26H2 的 31 个部门、124 条责任授权只是导入验收基线，**不是**系统容量，也不是任何角色的
    访问条件；能看到多少数据由 `resolve_effective_scope` 按当前身份与责任部门解析。
    责任人是否仍有授权由 `_period_grants` / `_unmapped_period_role_codes` 判断。
    """
    cache = _scope_cache(db)
    key = ("period_access", period_id)
    if key not in cache:
        cache[key] = (
            await db.scalar(
                select(PeriodModel.id).where(
                    PeriodModel.id == period_id,
                    PeriodModel.status == 0,
                    PeriodModel.is_deleted.is_(False),
                )
            )
            is not None
        )
    return cache[key]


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
    if period_id is not None and not await period_accessible(auth, db, period_id):
        return EffectiveScope(frozenset(), [], False, None)

    cache = _scope_cache(db)
    # 同一个 user_id 可能以不同 AuthSchema 出现（超管标记不同），缓存键必须带上超管标记
    cache_key = (
        "scope",
        auth.user.id,
        bool(auth.user.is_superuser),
        _identity_cache_key(auth),
        module or "",
        period_id or 0,
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    roles = await _active_roles(auth, db)
    role_codes = _role_codes(roles.values())

    if _identity_present(auth):
        identity = EffectiveIdentity.parse(auth.identity)
        if identity is None:
            result = EffectiveScope(frozenset(), [], False, None)
        else:
            result = await _identity_scope(auth, db, roles, identity, module, period_id)
    elif auth.allowed_role_codes is None and await _is_admin(auth, db):
        result = EffectiveScope(frozenset(role_codes), None, True, None)
    elif any(_full_scope(code, module) for code in role_codes):
        result = EffectiveScope(
            frozenset(role_codes), None, bool(auth.user.is_superuser), None
        )
    else:
        grants = await role_dept_grants_map(auth, db, role_codes, module, period_id)
        ids: set[int] = set()
        for dept_ids in grants.values():
            ids.update(dept_ids)
        result = EffectiveScope(frozenset(role_codes), sorted(ids), False, None)

    cache[cache_key] = result
    return result


def writable_index_types(role_codes: Iterable[str]) -> frozenset[str] | None:
    """当前身份的受限指标写范围；`None` 表示不限（被考核人/编制人/运营）。

    财务只能维护财务指标，人力BP 只能维护团队管理指标；多角色时取并集。
    两个受限角色都没有时返回空集合，由调用方的角色门禁决定是否允许写。
    """
    codes = set(role_codes)
    if codes & FULL_INDEX_WRITE_ROLES:
        return None
    allowed: set[str] = set()
    for code in codes:
        allowed.update(RESTRICTED_INDEX_WRITE_ROLES.get(code, ()))
    return frozenset(allowed)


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


async def period_dept_scope_filter(
    auth: AuthSchema,
    db: AsyncSession,
    period_column,
    dept_column,
    module: str | None = None,
    period_id: int | None = None,
):
    """Apply each period's own department grants when a query spans several periods."""
    if period_id is not None:
        scope = await resolve_scope_dept_ids(auth, db, module, period_id)
        return true() if scope is None else dept_column.in_(scope)
    # 全量角色（运营/COO/CEO/财务/管理员）与周期无关，直接放行，避免按周期逐个解析。
    if await resolve_scope_dept_ids(auth, db, module, None) is None:
        return true()
    periods = list(
        await db.scalars(
            select(PeriodModel.id).where(PeriodModel.is_deleted.is_(False))
        )
    )
    await _warm_periods(db, periods)
    filters = []
    for pid in periods:
        scope = await resolve_scope_dept_ids(auth, db, module, pid)
        if scope is None:
            filters.append(period_column == pid)
        elif scope:
            filters.append(and_(period_column == pid, dept_column.in_(scope)))
    return or_(false(), *filters)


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
    "editor_dept_ids",
    "get_user_role_codes",
    "resolve_effective_scope",
    "resolve_scope_dept_ids",
    "role_dept_grants",
    "role_dept_grants_map",
    "writable_index_types",
]
