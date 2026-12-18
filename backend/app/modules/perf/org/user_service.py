"""绩效业务 · 用户与角色服务。

与 `system/user` 的区别：
- 账号身份（`sys_user`）仍由系统模块维护，本服务只做**业务角色授予**；
- 列表按业务数据范围 `resolve_scope_dept_ids` 过滤，而不是 FastStack 原生的创建人部门过滤；
- 角色授予 = `sys_user_roles`（去重后的角色）+ `biz_user_role_dept`（角色生效的部门作用域）。
"""

from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_PERMISSION,
    AUDIT_TYPE_UPDATE,
    PERIOD_MAPPED_ROLES,
    ROLE_SUPER_ADMIN,
)
from app.modules.perf.org.model import UserRoleDeptModel
from app.modules.perf.org.scope import period_accessible, resolve_scope_dept_ids
from app.modules.perf.org_mapping.crud import current_period, effective_roles, responsible_grants
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.role.service import RoleService
from app.modules.system.user.model import UserModel, UserRolesModel
from app.modules.system.user.service import UserService

from .user_schema import (
    PerfRoleOutSchema,
    PerfUserDetailOutSchema,
    PerfUserOutSchema,
    PerfUserQueryParam,
    PeriodResponsibilitySchema,
    UserRoleGrantSaveSchema,
    UserRoleGrantSchema,
)

# 列表排序白名单：`order_by` 来自前端，不能直接 getattr 任意模型属性
_USER_ORDER_COLUMNS: dict[str, ColumnElement] = {
    "id": UserModel.id,
    "name": UserModel.name,
    "username": UserModel.username,
    "dept_id": UserModel.dept_id,
    "status": UserModel.status,
}


class PerfUserService:
    """绩效用户与角色服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: PerfUserQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[PerfUserOutSchema]:
        """分页查询用户，部门范围由业务数据权限限定。"""
        offset = (page_no - 1) * page_size
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        if scope is not None and not scope:
            return PageResultSchema[PerfUserOutSchema](page_no=page_no, page_size=page_size, total=0, has_next=False, items=[])

        conditions: list[ColumnElement] = [UserModel.is_deleted == False]  # noqa: E712
        if scope is not None:
            conditions.append(UserModel.dept_id.in_(scope))
        if search is not None:
            if search.username:
                conditions.append(UserModel.username.like(f"%{search.username}%"))
            if search.name:
                conditions.append(UserModel.name.like(f"%{search.name}%"))
            if search.dept_id is not None:
                conditions.append(UserModel.dept_id == search.dept_id)
            if search.status is not None:
                conditions.append(UserModel.status == search.status)

        total = (await self.db.execute(select(func.count()).select_from(UserModel).where(*conditions))).scalar() or 0
        stmt = select(UserModel).options(joinedload(UserModel.dept), selectinload(UserModel.roles)).where(*conditions).order_by(*self._parse_order(order_by)).offset(offset).limit(page_size)
        users = (await self.db.execute(stmt)).scalars().all()

        items = [self._to_list_item(user) for user in users]
        period = await current_period(self.db)
        await self._fill_effective_roles(items, period.id if period else None)
        return PageResultSchema[PerfUserOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=items,
        )

    async def detail(self, id: int, period_id: int | None = None) -> PerfUserDetailOutSchema:
        """用户详情：基本信息 + 可编辑角色授予 + 只读周期责任授权。"""
        user = await self._get_user_or_404(id, with_relations=True)
        await self.assert_users_visible([user], period_id)
        item = self._to_list_item(user)
        if period_id is None:
            period = await current_period(self.db)
            period_id = period.id if period else None
        await self._fill_effective_roles([item], period_id)
        return PerfUserDetailOutSchema(
            **item.model_dump(),
            role_grants=await self._load_role_grants(id),
            period_responsibilities=await self._period_responsibilities(id, period_id),
        )

    async def _fill_effective_roles(self, items: list[PerfUserOutSchema], period_id: int | None) -> None:
        """列表与详情共用的有效业务角色，按指定周期解析。"""
        if not items:
            return
        roles = await effective_roles(self.db, [item.id for item in items], period_id)
        for item in items:
            item.role_codes = [code for code, _name in roles.get(item.id, [])]

    async def _period_responsibilities(self, user_id: int, period_id: int | None) -> list[PeriodResponsibilitySchema]:
        grants = await responsible_grants(self.db, [user_id], period_id)
        return [
            PeriodResponsibilitySchema(role_code=role_code, role_name=role_name, dept_id=dept_id, dept_name=dept_name)
            for dept_id, dept_name, role_code, role_name in grants.get(user_id, [])
        ]

    async def get_role_grants(self, id: int) -> list[UserRoleGrantSchema]:
        """查询用户当前业务角色授予。"""
        user = await self._get_user_or_404(id)
        await self.assert_users_visible([user])
        return await self._load_role_grants(id)

    async def set_role_grants(self, id: int, data: list[UserRoleGrantSaveSchema]) -> list[UserRoleGrantSchema]:
        """显式全量替换用户业务角色授予。

        事务边界由 `db_getter` 的请求级事务提供（与 system 模块一致）：删除旧授予、
        重建 `sys_user_roles` 与 `biz_user_role_dept` 全部落在同一事务内。
        只重建可编辑的非周期责任角色；系统角色绑定与周期责任角色绑定保持不变，
        周期责任关系只能通过考核组织人员映射确认。
        """
        coordinator = UserService(self.auth, self.db)
        user = (await coordinator._lock_users([id], target_in_scope=False, business=True))[0]
        await self.assert_users_visible([user])
        if user.is_superuser or id == self.auth.user.id:
            raise CustomException(msg="不能修改自己的角色或超级管理员的角色", code=RET.FORBIDDEN.code)
        before = await self._load_role_grants(id)

        # 同一角色重复出现时合并部门，避免撞唯一键
        merged: dict[str, set[int]] = {}
        for item in data:
            merged.setdefault(item.role_code, set()).update(item.dept_ids)
        period_roles = sorted(set(merged) & PERIOD_MAPPED_ROLES)
        if period_roles:
            raise CustomException(
                msg=f"周期责任角色（{', '.join(period_roles)}）只能通过考核组织人员映射维护",
                code=RET.FORBIDDEN.code,
            )

        roles: Sequence[RoleModel] = []
        role_id_by_code: dict[str, int] = {}
        if merged:
            roles = (
                (await self.db.execute(select(RoleModel).where(RoleModel.code.in_(list(merged)), RoleModel.duty_code.is_not(None), RoleModel.is_deleted.is_(False), RoleModel.status == 0).options(selectinload(RoleModel.menus))))  # noqa: E712
                .scalars()
                .all()
            )
            if any(role.duty_code in PERIOD_MAPPED_ROLES for role in roles):
                raise CustomException(msg="周期责任角色只能通过考核组织人员映射维护", code=RET.FORBIDDEN.code)
            role_id_by_code = {role.code: role.id for role in roles}
            missing_roles = sorted(set(merged) - set(role_id_by_code))
            if missing_roles:
                raise CustomException(msg=f"角色不存在: {', '.join(missing_roles)}")

        dept_ids = sorted({dept_id for scoped in merged.values() for dept_id in scoped})
        if dept_ids:
            existing_depts = (await self.db.execute(select(DeptModel.id).where(DeptModel.id.in_(dept_ids), DeptModel.is_deleted.is_(False), DeptModel.status == 0).order_by(DeptModel.id).with_for_update())).scalars().all()  # noqa: E712
            missing_depts = sorted(set(dept_ids) - set(existing_depts))
            if missing_depts:
                raise CustomException(msg=f"部门不存在: {missing_depts}")

        # Full replacement is safe only when the caller can manage every affected grant.
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        if not has_admin_privilege(self.auth):
            existing_codes = {item.role_code for item in before}
            affected_roles = [*roles, *(role for role in user.roles if role.code in existing_codes)]
            await RoleService(self.auth, self.db).assert_delegation(affected_roles)
            if scope is not None and (
                any(not values or not values.issubset(scope) for values in merged.values())
                or any(not item.dept_ids or not set(item.dept_ids).issubset(scope) for item in before)
            ):
                raise CustomException(msg="超出部门授权范围", code=RET.FORBIDDEN.code)
        if not any(
            role.code == ROLE_SUPER_ADMIN and role.status == 0 and not role.is_deleted for role in user.roles
        ):
            await coordinator._protect_last_admin([user])

        # 删除旧的可编辑业务角色绑定与部门作用域：系统角色与周期责任角色绑定都不在此处重建
        business_role_ids = select(RoleModel.id).where(
            RoleModel.duty_code.is_not(None), RoleModel.duty_code.not_in(PERIOD_MAPPED_ROLES)
        )
        await self.db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == id, UserRolesModel.role_id.in_(business_role_ids)))
        await self.db.execute(delete(UserRoleDeptModel).where(UserRoleDeptModel.user_id == id, UserRoleDeptModel.role_id.in_(business_role_ids)))

        operator_id = self.auth.user.id
        for role_code, scoped_dept_ids in merged.items():
            role_id = role_id_by_code[role_code]
            self.db.add(UserRolesModel(user_id=id, role_id=role_id))
            for dept_id in sorted(scoped_dept_ids):
                self.db.add(UserRoleDeptModel(user_id=id, role_id=role_id, dept_id=dept_id, created_id=operator_id, updated_id=operator_id))
        await self.db.flush()
        updated = await self._load_role_grants(id)
        await self._record_authorization(id, "业务角色授权", {"grants": [item.model_dump() for item in before]}, {"grants": [item.model_dump() for item in updated]})
        return updated

    async def set_status(self, data: BatchSetAvailable) -> None:
        """停用账号，保留原有角色与部门授权。"""
        coordinator = UserService(self.auth, self.db)
        users = await coordinator._lock_users(data.ids, target_in_scope=False, business=True)
        await self.assert_users_visible(users)
        for user in users:
            await RoleService(self.auth, self.db).assert_delegation(user.roles)
        changes = [(user.id, user.status) for user in users if user.status != data.status]
        await coordinator._apply_status(users, data.status)
        for user_id, before in changes:
            await self._record_authorization(user_id, "账号状态", {"status": before}, {"status": data.status})

    async def _record_authorization(self, user_id: int, description: str, before: dict, after: dict) -> None:
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id, operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_PERMISSION, operation_type=AUDIT_TYPE_UPDATE, target_type="user",
            target_id=user_id, change_summary=description, before_data=before, after_data=after,
        )

    async def get_role_list(self) -> list[PerfRoleOutSchema]:
        """返回已配置绩效职责的角色；周期责任角色标记为只读。"""
        roles = (
            (
                await self.db.execute(
                    select(RoleModel)
                    .where(RoleModel.duty_code.is_not(None), RoleModel.is_deleted == False)  # noqa: E712
                    .order_by(RoleModel.order.asc(), RoleModel.id.asc())
                )
            )
            .scalars()
            .all()
        )
        return [
            PerfRoleOutSchema.model_validate(role).model_copy(
                update={"period_managed": role.duty_code in PERIOD_MAPPED_ROLES}
            )
            for role in roles
        ]

    async def _get_user_or_404(self, id: int, with_relations: bool = False) -> UserModel:
        """加载用户；不存在返回 404（不泄露存在性由调用方的数据范围校验保证）。

        `populate_existing` 保证同一会话内刚改过角色授予后再次读取时，
        已加载的 `roles` 集合会被刷新，而不是返回身份映射里的旧值。
        """
        stmt = (
            select(UserModel)
            .where(UserModel.id == id, UserModel.is_deleted == False)  # noqa: E712
            .execution_options(populate_existing=True)
        )
        if with_relations:
            stmt = stmt.options(joinedload(UserModel.dept), selectinload(UserModel.roles))
        user = (await self.db.execute(stmt)).scalars().first()
        if user is None:
            raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
        return user

    async def assert_users_visible(self, users: Sequence[UserModel], period_id: int | None = None) -> None:
        """校验用户所属部门在当前业务数据范围内，越权统一返回 403 且不区分资源是否存在。"""
        # 指定周期只允许进一步收窄原有用户查询范围。
        periods = (None, period_id) if period_id is not None else (None,)
        for selected in periods:
            if selected is not None and not await period_accessible(self.auth, self.db, selected):
                raise CustomException(msg="考核周期不存在或已停用")
            scope = await resolve_scope_dept_ids(self.auth, self.db, period_id=selected)
            if scope is not None and any(user.dept_id is None or user.dept_id not in scope for user in users):
                raise CustomException(msg="无权访问该数据", code=RET.FORBIDDEN.code)

    async def _load_role_grants(self, user_id: int) -> list[UserRoleGrantSchema]:
        """把 `sys_user_roles` 与 `biz_user_role_dept` 合并为 `[{role_code, dept_ids}]`。"""
        role_rows = (
            await self.db.execute(
                select(RoleModel.id, RoleModel.code)
                .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
                .where(
                    UserRolesModel.user_id == user_id,
                    RoleModel.duty_code.is_not(None),
                    RoleModel.duty_code.not_in(PERIOD_MAPPED_ROLES),
                )
            )
        ).all()
        role_id_by_code = {code: role_id for role_id, code in role_rows}

        dept_rows = (await self.db.execute(select(UserRoleDeptModel.role_id, UserRoleDeptModel.dept_id).where(UserRoleDeptModel.user_id == user_id))).all()
        dept_ids_by_role: dict[int, list[int]] = {}
        for role_id, dept_id in dept_rows:
            dept_ids_by_role.setdefault(role_id, []).append(dept_id)

        return [UserRoleGrantSchema(role_code=role_code, dept_ids=sorted(dept_ids_by_role.get(role_id, []))) for role_code, role_id in sorted(role_id_by_code.items())]

    @staticmethod
    def _to_list_item(user: UserModel) -> PerfUserOutSchema:
        """ORM → 列表响应；调用前必须已预加载 dept / roles。"""
        return PerfUserOutSchema(
            id=user.id,
            name=user.name,
            username=user.username,
            dept_id=user.dept_id,
            dept_name=user.dept.name if user.dept else None,
            status=user.status,
            role_codes=sorted({role.code for role in user.roles if role.duty_code is not None}),
        )

    @staticmethod
    def _parse_order(order_by: list[dict[str, str]] | None) -> list[ColumnElement]:
        """把前端 order_by 转为排序子句，未知字段忽略，默认按 id 升序。"""
        clauses: list[ColumnElement] = []
        for item in order_by or []:
            for field, direction in item.items():
                column = _USER_ORDER_COLUMNS.get(field)
                if column is None:
                    continue
                clauses.append(column.desc() if str(direction).lower() == "desc" else column.asc())
        return clauses or [UserModel.id.asc()]
