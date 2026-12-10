"""绩效身份列表与切换（M01/M02 身份切换契约）。

一个用户可能同时是多个部门的被考核人、多个职能角色，甚至管理员。切换身份后：

- 数据范围只按该身份解析（`scope.resolve_effective_scope`），不再把其他角色的部门并进来；
- 按钮/菜单权限只按该业务角色裁剪（`LoginService._collect_permissions`），系统角色基础入口保留；
- 当前身份存进 Redis 会话的 `identity` 字段，随会话过期，网页刷新不丢；
- 切换动作写业务审计（`switch_identity`），管理员可追溯实际操作身份。

身份的唯一键是 `kind:role_code:dept_id`。被考核人（部门负责人）与编制人按部门分别成身份，
其余职能角色按角色聚合成一个身份；管理员身份单独一条，始终排在最后。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.enums import RET, RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.redis_crud import RedisCURD
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_PERMISSION,
    AUDIT_TYPE_SWITCH_IDENTITY,
    ROLE_DEPT_HEAD,
    ROLE_SUPER_ADMIN,
)
from app.modules.perf.org.scope import (
    DEPT_SCOPED_IDENTITY_ROLES,
    IDENTITY_KIND_ADMIN,
    IDENTITY_KIND_DEPT,
    IDENTITY_KIND_ROLE,
    EffectiveIdentity,
    is_admin,
    role_dept_grants,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel

from .identity_schema import IdentityListOutSchema, IdentityOutSchema


@dataclass(frozen=True)
class _GrantedRole:
    code: str
    name: str
    duty: str


def identity_key(kind: str, role_code: str, dept_id: int | None = None) -> str:
    """身份唯一键；与前端展示、会话存储共用同一口径。"""
    return f"{kind}:{role_code}:{dept_id or 0}"


class IdentityService:
    """身份列表与切换。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def list(self, period_id: int | None = None) -> IdentityListOutSchema:
        """列出当前用户可切换的身份，并给出当前生效身份。"""
        if not self.auth.user or not self.auth.user.id:
            raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

        if period_id is None:
            period_id = await self.db.scalar(
                select(PeriodModel.id).where(
                    PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False), PeriodModel.status == 0
                ).order_by(PeriodModel.id).limit(1)
            )
        items = await self._build_items(period_id)
        keys = {item.key for item in items}

        active: str | None = None
        stale = False
        if self.auth.identity and self.auth.identity.get("kind") != "none":
            identity = EffectiveIdentity.parse(self.auth.identity)
            candidate = identity_key(identity.kind, identity.role_code, identity.dept_id) if identity else None
            if candidate in keys:
                active = candidate
            else:
                stale = True

        if self.auth.identity is None and len(items) == 1:
            active = items[0].key

        return IdentityListOutSchema(
            items=items,
            active=active,
            default_key=self._default_key(items),
            stale=stale,
        )

    async def is_active(self, identity: EffectiveIdentity) -> bool:
        """轻量校验会话身份是否仍可用（认证链路每次请求调用）。

        与 `list()` 的 `stale` 判定同口径，但只校验当前身份所需的最小集合：
        管理员身份 0 次查询；角色身份 1 次角色查询；部门身份再加一次部门授予查询。
        不构建完整身份列表，避免每次请求都统计所有角色的部门与部门名。
        """
        if identity.kind == IDENTITY_KIND_ADMIN:
            return await is_admin(self.auth, self.db)
        roles = {role.code: role for role in await self._granted_roles()}
        role = roles.get(identity.role_code)
        if role is None:
            return False
        # 与 list() 的生成规则一致：部门型职责只生成 dept 身份，其余职责只生成 role 身份
        expected_kind = (
            IDENTITY_KIND_DEPT if role.duty in DEPT_SCOPED_IDENTITY_ROLES else IDENTITY_KIND_ROLE
        )
        if identity.kind != expected_kind:
            return False
        if identity.kind == IDENTITY_KIND_ROLE:
            return True
        if identity.dept_id is None:
            return False
        granted = await role_dept_grants(
            self.auth, self.db, role.duty, selected_role_code=role.code
        )
        return identity.dept_id in granted

    async def default_identity(self) -> dict[str, Any]:
        options = await self.list()
        target = next((item for item in options.items if item.key == options.default_key), None)
        if target is None:
            return {"kind": "none"}
        return EffectiveIdentity(target.kind, target.role_code, target.dept_id).as_dict()

    async def task_authorizations(self, permission: str) -> list[AuthSchema]:
        """各业务身份单独授权，不修改会话或合并角色权限。"""
        from app.modules.system.auth.service import LoginService

        options = await self.list()
        if not options.items:
            return []
        user = await self.db.scalar(
            select(UserModel)
            .where(UserModel.id == self.auth.user.id, UserModel.status == 0, UserModel.is_deleted.is_(False))
            .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
        )
        if user is None:
            return []
        contexts = []
        for item in sorted(options.items, key=lambda candidate: candidate.key != options.active):
            if item.kind == IDENTITY_KIND_ADMIN:
                continue
            permissions, menu_ids = LoginService._collect_permissions(user, identity_role_code=item.role_code)
            if permission not in permissions:
                continue
            data_scopes = {
                int(role.data_scope) for role in user.roles
                if role.status == 0 and not role.is_deleted and role.system_scope_enabled
                and (role.duty_code is None or role.code == item.role_code)
            }
            contexts.append(self.auth.model_copy(update={
                "identity": EffectiveIdentity(item.kind, item.role_code, item.dept_id).as_dict(),
                "permissions": permissions, "menu_ids": menu_ids, "data_scopes": data_scopes,
                "role_permissions": None, "allowed_role_codes": None,
            }))
        return contexts

    async def switch(self, redis: Redis, key: str) -> IdentityListOutSchema:
        """校验并写入会话；身份不在当前列表内直接拒绝，不做任何猜测。"""
        options = await self.list()
        target = next((item for item in options.items if item.key == key), None)
        if target is None:
            raise CustomException(msg="该身份不可用，请重新选择", code=RET.FORBIDDEN.code)

        previous = self.auth.identity
        identity = {
            "kind": target.kind,
            "role_code": target.role_code,
            "dept_id": target.dept_id,
        }
        await self._update_session_identity(redis, identity)
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_PERMISSION,
            operation_type=AUDIT_TYPE_SWITCH_IDENTITY,
            target_type="user_identity",
            target_id=self.auth.user.id,
            target_name=target.label,
            change_summary=f"切换绩效身份：{target.label}",
            before_data={"identity": previous},
            after_data={"identity": identity},
        )
        self.auth.identity = identity
        return await self.list()

    async def reset(self, redis: Redis) -> IdentityListOutSchema:
        """切回服务端默认身份。"""
        previous = self.auth.identity
        identity = None
        await self._update_session_identity(redis, identity)
        if previous != identity:
            await record_audit_log(
                self.db,
                operator_id=self.auth.user.id,
                operator_name=self.auth.user.name or "",
                operation_module=AUDIT_MODULE_PERMISSION,
                operation_type=AUDIT_TYPE_SWITCH_IDENTITY,
                target_type="user_identity",
                target_id=self.auth.user.id,
                change_summary="恢复默认绩效身份",
                before_data={"identity": previous},
                after_data={"identity": identity},
            )
        self.auth.identity = identity
        return await self.list()

    async def _update_session_identity(
        self, redis: Redis, identity: dict[str, Any] | None,
    ) -> None:
        """读-改-写会话；用 compare_and_set 避免覆盖并发更新或复活已登出的会话。"""
        if not self.auth.session_id:
            raise CustomException(msg="会话已失效，请重新登录", code=RET.UNAUTHORIZED.code)
        session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{self.auth.session_id}"
        crud = RedisCURD(redis)
        raw = await crud.get(session_key)
        if raw is None:
            raise CustomException(msg="会话已失效，请重新登录", code=RET.UNAUTHORIZED.code)
        original = raw.decode() if isinstance(raw, bytes) else str(raw)
        session = json.loads(original)
        session.pop("identity", None)
        session.pop("legacy_identity_override", None)
        if identity is not None:
            session["identity"] = identity
            session["legacy_identity_override"] = True
        ttl = await crud.ttl(session_key)
        expire = ttl if isinstance(ttl, int) and ttl > 0 else settings.REFRESH_TOKEN_EXPIRE_SECONDS
        updated = json.dumps(session, ensure_ascii=False, default=str)
        written = await crud.compare_and_set(session_key, original, updated, expire)
        if not written:
            raise CustomException(msg="身份切换失败，请重试", code=RET.CONFLICT.code)

    async def _build_items(self, period_id: int | None) -> list[IdentityOutSchema]:
        roles = await self._granted_roles()
        grants = {
            role.code: await role_dept_grants(
                self.auth, self.db, role.duty, period_id=period_id, selected_role_code=role.code
            )
            for role in roles if role.duty in DEPT_SCOPED_IDENTITY_ROLES
        }
        dept_names = await self._dept_names({dept_id for dept_ids in grants.values() for dept_id in dept_ids})
        items: list[IdentityOutSchema] = []

        for role in roles:
            if role.duty in DEPT_SCOPED_IDENTITY_ROLES:
                dept_ids = sorted(grants.get(role.code, set()))
                for dept_id in dept_ids:
                    dept_name = dept_names.get(dept_id, "")
                    items.append(
                        IdentityOutSchema(
                            key=identity_key(IDENTITY_KIND_DEPT, role.code, dept_id),
                            kind=IDENTITY_KIND_DEPT,
                            role_code=role.code,
                            role_name=role.name,
                            dept_id=dept_id,
                            dept_name=dept_name,
                            label=f"{role.name}·{dept_name}" if dept_name else f"{role.name}·部门{dept_id}",
                        )
                    )
                continue
            items.append(
                IdentityOutSchema(
                    key=identity_key(IDENTITY_KIND_ROLE, role.code),
                    kind=IDENTITY_KIND_ROLE,
                    role_code=role.code,
                    role_name=role.name,
                    label=role.name,
                )
            )

        admin = await self._admin_item()
        if admin is not None:
            items.append(admin)
        return items

    async def _admin_item(self) -> IdentityOutSchema | None:
        """管理员身份只属于管理员账号（`is_superuser` 或 `SUPER_ADMIN` 角色），仅在无业务身份时作为默认。"""
        if not await is_admin(self.auth, self.db):
            return None
        return IdentityOutSchema(
            key=identity_key(IDENTITY_KIND_ADMIN, ROLE_SUPER_ADMIN),
            kind=IDENTITY_KIND_ADMIN,
            role_code=ROLE_SUPER_ADMIN,
            role_name="系统管理员",
            label="系统管理员（全部数据）",
        )

    async def _granted_roles(self) -> list[_GrantedRole]:
        rows = (
            await self.db.execute(
                select(RoleModel.code, RoleModel.name, RoleModel.duty_code)
                .join(RoleModel.users)
                .where(
                    UserModel.id == self.auth.user.id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),
                    RoleModel.status == 0,
                    RoleModel.is_deleted.is_(False),
                    RoleModel.duty_code.is_not(None),
                )
                .order_by(RoleModel.order.asc(), RoleModel.id.asc())
            )
        ).all()
        return [_GrantedRole(code=code, name=name or code, duty=duty) for code, name, duty in rows if duty is not None]

    async def _dept_names(self, dept_ids: set[int]) -> dict[int, str]:
        """只取当前身份列表实际用到的部门名，避免整表加载。"""
        if not dept_ids:
            return {}
        rows = (await self.db.execute(select(DeptModel.id, DeptModel.name).where(DeptModel.is_deleted.is_(False), DeptModel.id.in_(dept_ids)))).all()
        return {int(dept_id): str(name or "") for dept_id, name in rows}

    @staticmethod
    def _default_key(items: list[IdentityOutSchema]) -> str | None:
        """默认身份：优先被考核人，其次职能角色；没有任何业务身份时才由管理员身份补位。

        管理员身份只是兜底（搭建§五.1）：有业务身份的管理员仍默认进入业务身份，
        需要全量数据时显式切换；纯管理员没有可切换项，不补位会一直拿不到业务入口。
        """
        business = next(
            (item.key for item in items if item.role_code == ROLE_DEPT_HEAD),
            None,
        ) or next((item.key for item in items if item.kind != IDENTITY_KIND_ADMIN), None)
        return business or next((item.key for item in items if item.kind == IDENTITY_KIND_ADMIN), None)
