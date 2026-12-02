"""业务数据范围解析器。

与 FastStack 自带的 `core/permission.py` **刻意独立**：后者按「创建人所在部门」过滤，
而绩效业务的数据归属是业务表上的 `dept_id`（合约属于哪个部门、指标由哪个部门承接），
两者语义不同，混用会直接导致越权或漏数据。

唯一入口是 `resolve_scope_dept_ids`，返回三态：
- `None`：不限制（全局可见）
- `[]`  ：无任何可访问部门
- `[...]`：限定在这些部门内

授予来源统一在这里合并，业务服务不得自行拼部门集合：
`biz_dept_profile.head_id`（部门负责人）、`biz_user_role_dept`（EMT / 人力BP / 签约甲方）、
`biz_editor_auth`（编制人，按模块）、`biz_period_role_grant`（人员映射按周期确认的责任角色）。
传入 `period_id` 且该周期已确认映射时，映射覆盖前两类来源，见 `PERIOD_MAPPED_ROLES`。
"""

from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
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
)
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel, UserRoleDeptModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel


class ScopeDeniedError(CustomException):
    """无数据权限。

    必须继承 `CustomException` 而不是内置 `PermissionError`：全局只注册了 CustomException
    的处理器，裸 `PermissionError` 会落到兜底的 `Exception` 处理器并返回 500，把「越权」
    误报成「服务器故障」。统一 403 且与「资源不存在」同文案，避免泄露存在性。
    """

    def __init__(self, msg: str = "无权访问该数据") -> None:
        super().__init__(msg=msg, code=RET.FORBIDDEN.code)


async def get_user_role_codes(auth: AuthSchema, db: AsyncSession) -> set[str]:
    """取当前用户的业务角色码集合（仅 `sys_user_roles` 中已授权的）。"""
    if not auth.user or not auth.user.id:
        return set()
    stmt = (
        select(RoleModel.code)
        .join(RoleModel.users)
        .where(UserModel.id == auth.user.id, UserModel.status == 0, UserModel.is_deleted.is_(False), RoleModel.status == 0, RoleModel.is_deleted.is_(False))
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {str(code) for code in rows if code}


async def _period_grants(db: AsyncSession, period_id: int, user_id: int) -> tuple[bool, dict[str, set[int]]]:
    """读取某周期已确认的人员映射授权。

    返回 `(该周期是否已有确认映射, {角色码: 本人被授予的部门})`。
    第一个值为 False 时表示该周期尚未确认过映射，调用方回落到全局授予（保持存量行为）；
    为 True 而本人无行时，表示本人在该周期不担任任何责任角色，范围就是空——不能回落，
    否则换岗前的旧授予会继续生效，形成跨周期越权。
    """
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
    if not rows:
        return False, {}
    mine: dict[str, set[int]] = {}
    for grantee_id, role_code, dept_id in rows:
        if grantee_id == user_id:
            mine.setdefault(str(role_code), set()).add(dept_id)
    return True, mine


async def _role_dept_grants(auth: AuthSchema, db: AsyncSession, role_code: str) -> set[int]:
    """`biz_user_role_dept` 中授予本人某角色的部门（管理员在绩效身份页维护）。"""
    stmt = select(UserRoleDeptModel.dept_id).where(
        UserRoleDeptModel.user_id == auth.user.id,
        UserRoleDeptModel.role_id.in_(select(RoleModel.id).where(RoleModel.code == role_code)),
    )
    return set((await db.execute(stmt)).scalars().all())


async def resolve_scope_dept_ids(
    auth: AuthSchema,
    db: AsyncSession,
    module: str | None = None,
    period_id: int | None = None,
) -> list[int] | None:
    """解析当前用户可访问的部门 ID 集合。

    参数:
    - module: 编制授权的模块码；传入时只统计该模块的授权部门，不传则统计全部授权。
    - period_id: 考核周期；传入且该周期已确认人员映射时，四个责任角色的部门范围以映射为准。

    返回:
    - None 表示不限制；空列表表示无权限；否则为部门 ID 列表。
    """
    if not auth.user or not auth.user.id:
        return []
    if auth.user.is_superuser:
        return None

    role_codes = await get_user_role_codes(auth, db)
    if role_codes & FULL_SCOPE_ROLES:
        return None

    mapped_active, mapped = (False, {})
    if period_id is not None:
        mapped_active, mapped = await _period_grants(db, period_id, auth.user.id)

    ids: set[int] = set()

    # 部门负责人：未确认映射的周期按 biz_dept_profile.head_id；已确认的周期以映射为准
    if ROLE_DEPT_HEAD in role_codes:
        if mapped_active:
            ids.update(mapped.get(ROLE_DEPT_HEAD, set()))
        else:
            stmt = select(DeptProfileModel.dept_id).where(DeptProfileModel.head_id == auth.user.id)
            ids.update((await db.execute(stmt)).scalars().all())

    # 分管 EMT / 人力BP / 签约甲方：管辖部门由角色授予表承载（旧 system 用 contracts.emt_open_id，
    # 但源库该列全空，唯一有数据的是角色授予表）。按 role_id 精确过滤，避免把别的角色的部门授予算进来。
    for role_code in (ROLE_EMT, ROLE_HRBP, ROLE_CONTRACT_PARTY_A):
        if role_code not in role_codes:
            continue
        ids.update(mapped.get(role_code, set()) if mapped_active else await _role_dept_grants(auth, db, role_code))

    # 编制人：biz_editor_auth 中授予本人且启用的部门。按模块授权，不随周期映射变化。
    if ROLE_EDITOR in role_codes:
        stmt = select(EditorAuthModel.dept_id).where(
            EditorAuthModel.user_id == auth.user.id,
            EditorAuthModel.status == 0,
        )
        if module:
            stmt = stmt.where(EditorAuthModel.module == module)
        ids.update((await db.execute(stmt)).scalars().all())

    return sorted(ids)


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
    "ScopeDeniedError",
    "apply_dept_scope",
    "assert_dept_readable",
    "get_user_role_codes",
    "resolve_scope_dept_ids",
]
