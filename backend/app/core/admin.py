"""管理员账号资格与当前生效管理员身份的统一判定。

业务服务不要直接读 ``auth.user.is_superuser``：账号资格与身份生效是两件事。

- 账号资格：``is_superuser`` 标记，或持有生效的 ``SUPER_ADMIN`` 角色（:func:`is_admin_account`）。
- 当前身份：会话里的绩效身份是否为 ``admin``（:func:`is_admin_identity`）。
- 管理员全权：账号有资格且管理员身份生效（:func:`has_admin_privilege`）；管理员切到业务身份后
  必须按该身份的权限与数据范围收敛，不得再凭 ``is_superuser`` 直接放行。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.base_schema import AuthSchema


def _is_active_super_admin_role(role: Any) -> bool:
    from app.modules.perf.constants import ROLE_SUPER_ADMIN

    return (
        getattr(role, "code", None) == ROLE_SUPER_ADMIN
        and getattr(role, "status", 1) == 0
        and not getattr(role, "is_deleted", False)
    )


def is_admin_account(user: Any) -> bool:
    """账号资格：``is_superuser`` 标记或持有生效的 ``SUPER_ADMIN`` 角色。

    调用方须已加载 ``user.roles``（``get_current_user`` 与用户查询都会预加载）；
    未加载角色时退化为只看标记，需要查库兜底时用 :func:`is_admin`。
    """
    if getattr(user, "is_superuser", False):
        return True
    return any(_is_active_super_admin_role(role) for role in (getattr(user, "roles", None) or []))


async def is_admin(auth: AuthSchema, db: AsyncSession) -> bool:
    """账号资格（含查库兜底），用于未预加载角色的内部调用。"""
    if auth.is_admin or is_admin_account(auth.user):
        return True
    if not auth.user or not auth.user.id:
        return False

    from app.modules.perf.constants import ROLE_SUPER_ADMIN
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserRolesModel

    return bool(
        await db.scalar(
            select(RoleModel.id)
            .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
            .where(
                UserRolesModel.user_id == auth.user.id,
                RoleModel.code == ROLE_SUPER_ADMIN,
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
            .limit(1)
        )
    )


def is_admin_auth(auth: AuthSchema) -> bool:
    """账号资格（优先用认证上下文已算好的 `is_admin`，回退到用户标记/已加载角色）。"""
    return bool(auth.is_admin or is_admin_account(auth.user))


def is_admin_identity(auth: AuthSchema) -> bool:
    """当前会话身份是否为管理员身份；切换到业务身份后为 False。"""
    identity = auth.identity if isinstance(auth.identity, dict) else None
    return bool(identity and identity.get("kind") == "admin")


def has_admin_privilege(auth: AuthSchema) -> bool:
    """管理员全权：账号有资格，且当前身份未切换或就是管理员身份。

    HTTP 会话的身份一定由 ``get_current_user`` 初始化；``identity is None`` 只出现在
    内部调用/测试等无会话上下文，按账号资格放行。显式业务身份（包括 ``kind: none``）
    一律收敛，不允许再凭 ``is_superuser`` 放行。
    """
    if not is_admin_auth(auth):
        return False
    identity = auth.identity if isinstance(auth.identity, dict) else None
    if identity is None:
        return True
    return identity.get("kind") == "admin"
