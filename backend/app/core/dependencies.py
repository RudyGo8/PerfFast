import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Request
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.enums import RET, RedisInitKeyConfig
from app.config.setting import settings
from app.core.admin import is_admin_identity
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session, mark_request_session, release_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.core.security import OAuth2Schema, decode_access_token


async def db_getter() -> AsyncGenerator[AsyncSession, None]:
    """数据库会话 — 请求级生命周期管理。

    一个 HTTP 请求内所有 SQL 默认共享同一个事务：要么全成功，要么全失败。
    读操作也走这个事务（牺牲一点 MVCC 隔离换取读已写一致性）。

    长耗时 AI 接口可在等待外部服务前调用 ``release_db_session`` 归还连接，
    会话仍可继续使用，下一次查询自动开启新事务；因此这里不使用
    ``session.begin()`` 上下文（它会禁止关闭后复用）。
    """
    async with async_db_session() as session:
        mark_request_session(session)
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        else:
            if session.in_transaction():
                await session.commit()


async def redis_getter(request: Request) -> Redis:
    """获取Redis连接

    参数:
    - request (Request): 请求对象

    返回:
    - Redis: Redis连接
    """
    return request.app.state.redis


async def get_current_user(
    db: AsyncSession = Depends(db_getter),
    redis: Redis = Depends(redis_getter),
    token: str = Depends(OAuth2Schema),
) -> AuthSchema:
    """获取当前用户"""
    auth = await _authenticate(token, db, redis)
    # 认证只读：立即归还连接，业务查询会自动开启新事务。
    # 这样 SSE 等长连接在模型生成期间也不会占住连接池。
    await release_db_session(db)
    return auth


async def _authenticate(
    token: str,
    db: AsyncSession,
    redis: Redis,
) -> AuthSchema:
    """核心认证逻辑（HTTP 与 WebSocket 共享）"""
    if not token:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 处理Bearer token（兼容无空格/无前缀输入，避免 IndexError）
    if token.startswith("Bearer"):
        token = token[len("Bearer") :].strip()
        if not token:
            raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 滑动模式下跳过 JWT exp 校验，由 Redis session TTL 决定实际有效期
    payload = decode_access_token(token, verify_exp=not settings.TOKEN_SLIDING_EXPIRE)
    if not payload or payload.is_refresh:
        raise CustomException(msg="非法凭证", code=RET.INVALID_CREDENTIALS.code)

    session_id = payload.sub
    if not session_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
    raw = await RedisCURD(redis).get(session_key)
    if not raw:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)
    user_info = json.loads(raw)

    # 校验 session 数据完整性
    if not user_info.get("session_id"):
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 滑动过期续期：以 USER_SESSION 为存活判据与续期主体，且受绝对上限约束
    if settings.TOKEN_SLIDING_EXPIRE:
        crud = RedisCURD(redis)
        session_ttl = await crud.ttl(key=session_key)
        if session_ttl == -1:
            # 历史数据无 TTL：补设兜底过期，防止永不过期的会话
            await crud.expire(key=session_key, expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS)
        elif session_ttl > 0 and session_ttl < settings.REFRESH_TOKEN_EXPIRE_SECONDS // 2:
            created_at = user_info.get("created_at")
            expired = False
            if created_at:
                try:
                    age = (datetime.now(UTC) - datetime.fromisoformat(str(created_at))).total_seconds()
                    expired = age >= settings.SESSION_MAX_LIFETIME_SECONDS
                except ValueError:
                    expired = True
            else:
                # 存量会话无 created_at：补写当前时间作为兜底起点，不误杀在线用户
                user_info["created_at"] = datetime.now(UTC).isoformat()
                await crud.set(
                    key=session_key,
                    value=json.dumps(user_info, ensure_ascii=False, default=str),
                    expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS,
                )
            if expired:
                await crud.delete(session_key)
                raise CustomException(msg="会话超过最大存活时长，请重新登录", code=RET.UNAUTHORIZED.code)
            # 续期必须落在存活判据（USER_SESSION）上，否则续期无效、判据形同虚设
            await crud.expire(key=session_key, expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS)
            await crud.expire(
                key=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
                expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS,
            )

    username = user_info.get("user_name")
    if not username:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    user_status = user_info.get("user_status", 0)
    user_id = user_info.get("user_id")

    if user_status == 1:
        raise CustomException(msg="用户已被停用", code=RET.UNAUTHORIZED.code)

    if not user_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 每请求查库校验用户仍存在且未删除：token 只证明签发时身份，不证明现在。
    # 同时预加载角色和菜单关联，用于实时刷新权限（避免修改权限后需重新登录）。
    from app.modules.system.role.model import RoleModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）
    from app.modules.system.user.model import UserModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）

    user_obj = (
        (
            await db.execute(
                select(UserModel)
                .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
                .where(UserModel.id == user_id, UserModel.is_deleted == False)  # noqa: E712
            )
        )
        .scalars()
        .first()
    )
    if not user_obj:
        raise CustomException(msg="用户不存在", code=RET.UNAUTHORIZED.code)

    from app.modules.system.auth.service import LoginService

    if not LoginService.session_is_active(user_obj, user_info):
        raise CustomException(msg="会话已失效，请重新登录", code=RET.UNAUTHORIZED.code)
    user = CoreUserSchema.model_validate(user_obj)

    from app.core.admin import is_admin_account
    from app.modules.perf.org.identity_service import IdentityService
    from app.modules.perf.org.scope import EffectiveIdentity

    # 管理员身份只在没有业务身份时补位为默认；有业务身份的管理员仍需显式切换。
    auth = AuthSchema(user=user, session_id=session_id, is_admin=is_admin_account(user_obj))

    raw_identity = user_info.get("identity")
    service = IdentityService(auth, db)
    missing_identity = "identity" not in user_info
    # 会话里是 `{"kind": "none"}` 说明登录时还没有业务身份；角色可能是登录后才授予的，
    # 不在这里补算，账号会一直停在「无」（业务菜单只剩工作台），直到重新登录。
    # 管理员与普通账号同一口径；解析后仍无业务身份时不重写会话，避免无角色账号每请求写一次 Redis。
    unidentified = isinstance(raw_identity, dict) and raw_identity.get("kind") == "none"
    if missing_identity or unidentified:
        default_identity = await service.default_identity()
        if missing_identity or default_identity.get("kind") != "none":
            try:
                raw_identity = await service._update_session_identity(
                    redis, default_identity, initialize=missing_identity,
                )
            except CustomException as exc:
                # 并发请求可能已抢先写入同一会话；本次请求按解析出的默认身份继续
                if exc.code != RET.CONFLICT.code:
                    raise
                raw_identity = default_identity
    auth.identity = raw_identity if isinstance(raw_identity, dict) else {}
    identity = EffectiveIdentity.parse(auth.identity)
    # 只校验当前身份是否仍授予，不构建完整身份列表（认证链路的每请求开销）
    active = bool(identity) and await service.is_active(identity)
    auth.permissions, auth.menu_ids = LoginService._collect_permissions(
        user_obj, identity_role_code=identity.role_code if active and identity else "",
    )
    # 数据权限范围直接取本次已加载的角色，避免每个 Permission 查询再重复查一次角色表；
    # 角色仍来自本次请求的数据库读取，权限变更的实时性不变。
    raw_identity_dict = auth.identity if isinstance(auth.identity, dict) else None
    identity_role_code = (
        raw_identity_dict.get("role_code") if raw_identity_dict is not None else None
    )
    auth.data_scopes = {
        int(role.data_scope)
        for role in user_obj.roles
        if role.status == 0
        and not role.is_deleted
        and bool(role.system_scope_enabled)
        and (
            raw_identity_dict is None
            or role.duty_code is None
            or role.code == identity_role_code
        )
    }
    if not active:
        auth.permissions = [perm for perm in auth.permissions if not perm.startswith("module_perf:") or perm == "module_perf:dashboard:query"]
    return auth


# 未选择身份时管理员仍可进入的绩效入口（工作台）；其余 module_perf 权限必须身份生效后才放开。
_UNIDENTIFIED_ADMIN_PERMISSIONS = frozenset({"module_perf:dashboard:query"})


def _requires_business_permission(permissions: list[str]) -> bool:
    return any(
        perm.startswith("module_perf:") and perm not in _UNIDENTIFIED_ADMIN_PERMISSIONS
        for perm in permissions
    )


class AuthPermission:
    """权限验证类"""

    def __init__(
        self,
        permissions: list[str] | None = None,
    ) -> None:
        """初始化权限验证

        参数:
        - permissions (list[str] | None): 权限标识列表。
        """
        self.permissions = permissions or []

    async def __call__(self, auth: AuthSchema = Depends(get_current_user)) -> AuthSchema:
        """调用权限验证

        参数:
        - auth (AuthSchema): 认证信息对象。

        返回:
        - AuthSchema: 已认证的权限信息对象。
        """
        user = auth.user
        if user.id is None:
            return auth

        if auth.is_admin and (
            is_admin_identity(auth) or not _requires_business_permission(self.permissions)
        ):
            # 管理员全权只在管理员身份显式生效后放开；未生效时仅保留非绩效域与工作台入口。
            return auth

        if not self.permissions:
            return auth

        if "*" in self.permissions or "*:*:*" in self.permissions:
            return auth

        user_permissions = set[Any](auth.permissions)

        if not user_permissions:
            raise CustomException(msg="无权限操作", code=RET.FORBIDDEN.code)

        if not any(perm in user_permissions for perm in self.permissions):
            logger.error(f"用户缺少任何所需的权限: {self.permissions}")
            raise CustomException(msg="无权限操作", code=RET.NO_PERMISSION.code)

        return auth
