"""周期名册与有效授权的只读查询。

用户管理、角色管理、身份列表共用同一口径，避免三处各写一套判断：

- 周期责任角色（`PERIOD_MAPPED_ROLES`）的有效授权以当前周期
  `biz_period_role_grant` 为准；该周期未确认映射时回落到 `sys_user_roles`。
- 其余业务角色以 `sys_user_roles` 为准。
- 只有启用账号、启用部门、启用角色的授予才算有效。
"""

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.constants import PERIOD_MAPPED_ROLES
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

from .model import PeriodOrgMappingModel, PeriodRoleGrantModel


async def current_period(db: AsyncSession) -> PeriodModel | None:
    """当前启用的考核周期；没有则返回 None（调用方不得猜测周期编码）。"""
    return await db.scalar(
        select(PeriodModel)
        .where(
            PeriodModel.is_current.is_(True),
            PeriodModel.status == 0,
            PeriodModel.is_deleted.is_(False),
        )
        .order_by(PeriodModel.id)
        .limit(1)
    )


async def period_confirmed(db: AsyncSession, period_id: int) -> bool:
    """该周期是否已有确认过的映射行；无行即未确认，责任角色回落到普通授予。"""
    return await db.scalar(
        select(PeriodOrgMappingModel.period_id).where(PeriodOrgMappingModel.period_id == period_id).limit(1)
    ) is not None


async def effective_roles(
    db: AsyncSession, user_ids: list[int], period_id: int | None,
) -> dict[int, list[tuple[str, str]]]:
    """返回 `{用户ID: [(角色编码, 角色名称)]}`，周期责任角色只认映射授权。"""
    if not user_ids:
        return {}
    bindings = (
        await db.execute(
            select(UserRolesModel.user_id, RoleModel.code, RoleModel.name, RoleModel.duty_code)
            .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
            .where(
                UserRolesModel.user_id.in_(user_ids),
                RoleModel.duty_code.is_not(None),
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
            )
        )
    ).all()
    mapped_active = period_id is not None and await period_confirmed(db, period_id)
    result: dict[int, dict[str, str]] = defaultdict(dict)
    for user_id, code, name, duty in bindings:
        if mapped_active and duty in PERIOD_MAPPED_ROLES:
            continue
        result[user_id][code] = name
    if mapped_active:
        grants = (
            await db.execute(
                select(PeriodRoleGrantModel.user_id, RoleModel.code, RoleModel.name)
                .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
                .join(DeptModel, DeptModel.id == PeriodRoleGrantModel.dept_id)
                .where(
                    PeriodRoleGrantModel.period_id == period_id,
                    PeriodRoleGrantModel.user_id.in_(user_ids),
                    UserModel.is_deleted.is_(False),
                    UserModel.status == 0,
                    DeptModel.is_deleted.is_(False),
                    DeptModel.status == 0,
                    RoleModel.is_deleted.is_(False),
                    RoleModel.status == 0,
                )
            )
        ).all()
        for user_id, code, name in grants:
            result[user_id][code] = name
    return {user_id: sorted(roles.items()) for user_id, roles in result.items()}


async def responsible_grants(
    db: AsyncSession, user_ids: list[int], period_id: int | None,
) -> dict[int, list[tuple[int, str, str, str]]]:
    """返回 `{用户ID: [(部门ID, 部门名称, 角色编码, 角色名称)]}`，只统计已确认的周期映射。"""
    if not user_ids or period_id is None or not await period_confirmed(db, period_id):
        return {}
    rows = (
        await db.execute(
            select(
                PeriodRoleGrantModel.user_id,
                DeptModel.id,
                DeptModel.name,
                RoleModel.code,
                RoleModel.name,
            )
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(DeptModel, DeptModel.id == PeriodRoleGrantModel.dept_id)
            .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .where(
                PeriodRoleGrantModel.period_id == period_id,
                PeriodRoleGrantModel.user_id.in_(user_ids),
                RoleModel.duty_code.in_(PERIOD_MAPPED_ROLES),
                UserModel.is_deleted.is_(False),
                UserModel.status == 0,
                DeptModel.is_deleted.is_(False),
                DeptModel.status == 0,
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
            )
            .order_by(DeptModel.name, RoleModel.order, RoleModel.id)
        )
    ).all()
    result: dict[int, list[tuple[int, str, str, str]]] = defaultdict(list)
    for user_id, dept_id, dept_name, role_code, role_name in rows:
        result[user_id].append((dept_id, dept_name, role_code, role_name))
    return result


async def role_holder_counts(
    db: AsyncSession, roles: list[RoleModel], period_id: int | None,
) -> dict[int, int]:
    """按实际有效授权统计角色持有人数（启用角色、启用账号、启用部门）。"""
    if not roles:
        return {}
    role_ids = [role.id for role in roles]
    active_bindings = dict(
        (
            await db.execute(
                select(UserRolesModel.role_id, func.count(func.distinct(UserRolesModel.user_id)))
                .join(UserModel, UserModel.id == UserRolesModel.user_id)
                .where(
                    UserRolesModel.role_id.in_(role_ids),
                    UserModel.is_deleted.is_(False),
                    UserModel.status == 0,
                )
                .group_by(UserRolesModel.role_id)
            )
        ).all()
    )
    period_role_ids = [role.id for role in roles if role.duty_code in PERIOD_MAPPED_ROLES]
    mapped_active = bool(period_role_ids) and period_id is not None and await period_confirmed(db, period_id)
    period_bindings: dict[int, int] = {}
    if mapped_active:
        period_bindings = dict(
            (
                await db.execute(
                    select(PeriodRoleGrantModel.role_id, func.count(func.distinct(PeriodRoleGrantModel.user_id)))
                    .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
                    .join(DeptModel, DeptModel.id == PeriodRoleGrantModel.dept_id)
                    .where(
                        PeriodRoleGrantModel.period_id == period_id,
                        PeriodRoleGrantModel.role_id.in_(period_role_ids),
                        UserModel.is_deleted.is_(False),
                        UserModel.status == 0,
                        DeptModel.is_deleted.is_(False),
                        DeptModel.status == 0,
                    )
                    .group_by(PeriodRoleGrantModel.role_id)
                )
            ).all()
        )
    counts = {}
    for role in roles:
        if role.status != 0 or role.is_deleted:
            counts[role.id] = 0
        elif mapped_active and role.duty_code in PERIOD_MAPPED_ROLES:
            counts[role.id] = period_bindings.get(role.id, 0)
        else:
            counts[role.id] = active_bindings.get(role.id, 0)
    return counts
