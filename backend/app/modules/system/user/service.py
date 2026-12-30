from collections.abc import Sequence
from typing import Any

from fastapi import UploadFile
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.common.enums import RET
from app.config.setting import settings
from app.core.admin import has_admin_privilege, is_admin_auth
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.dept.crud import DeptCRUD
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.menu.schema import MenuOutSchema, MenuTreeOutSchema
from app.modules.system.position.crud import PositionCRUD
from app.modules.system.role.model import RoleModel
from app.modules.system.role.service import SYSTEM_ADMIN_ROLE_CODES, RoleService, lock_admin_roles
from app.utils.common_util import search_to_dict, traversal_to_tree
from app.utils.excel_util import ExcelUtil
from app.utils.password_util import PwdUtil

from .crud import UserCRUD
from .model import UserModel, UserRolesModel
from .schema import (
    CurrentUserOutSchema,
    CurrentUserUpdateSchema,
    PermissionPreviewSchema,
    PermissionSourceSchema,
    ResetPasswordSchema,
    UserChangePasswordSchema,
    UserCreateSchema,
    UserDeptBriefSchema,
    UserForgetPasswordSchema,
    UserOutSchema,
    UserQueryParam,
    UserRegisterSchema,
    UserRoleBriefSchema,
    UserUpdateSchema,
)

# 用户管理列表/详情预加载
_USER_PRELOAD = ["dept", "roles", "positions"]


class UserService:
    """用户管理服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def _fill_user_relations(item: UserOutSchema, user: UserModel) -> None:
        """填充列表/详情共用的关联字段；系统角色含管理员，供「角色」列直接展示。"""
        item.dept_name = user.dept.name if user.dept else None
        item.role_ids = [r.id for r in user.roles]
        system_roles = [r for r in user.roles if r.duty_code is None]
        item.system_role_ids = [r.id for r in system_roles]
        item.system_roles = [UserRoleBriefSchema(code=r.code, name=r.name or r.code) for r in system_roles]
        item.position_ids = [p.id for p in user.positions]

    async def detail(self, id: int) -> UserOutSchema:
        user = await UserCRUD(self.auth, self.db).get_or_404(id=id, preload=_USER_PRELOAD)
        result = UserOutSchema.model_validate(user)
        self._fill_user_relations(result, user)
        await self._fill_effective_authorization([result])
        return result

    async def permission_preview(
        self, id: int, period_id: int | None, business_auth: AuthSchema,
    ) -> PermissionPreviewSchema:
        """按目标账号的默认聚合会话解析，调用人仅用于校验两侧可见范围。"""
        from app.core.admin import is_admin_account
        from app.core.base_schema import CoreUserSchema
        from app.modules.perf.constants import FULL_SCOPE_ROLES, ROLE_STRATEGY_ADMIN
        from app.modules.perf.org.scope import resolve_effective_scope, role_dept_grants_map
        from app.modules.perf.org.user_service import PerfUserService
        from app.modules.perf.org_mapping.crud import current_period, period_confirmed, responsible_grants
        from app.modules.system.auth.service import LoginService

        user = await UserCRUD(self.auth, self.db).get_or_404(
            id=id, preload=[selectinload(UserModel.roles).selectinload(RoleModel.menus)]
        )
        await PerfUserService(business_auth, self.db).assert_users_visible([user], period_id)
        if period_id is None:
            period = await current_period(self.db)
            period_id = period.id if period else None
        result = PermissionPreviewSchema(enabled=user.status == 0, period_id=period_id)
        if not result.enabled:
            return result

        target = AuthSchema(user=CoreUserSchema.model_validate(user), is_admin=is_admin_account(user))
        result.admin = has_admin_privilege(target)
        target.permissions, target.menu_ids = LoginService._collect_permissions(user)
        roles = [role for role in user.roles if role.status == 0 and not role.is_deleted]
        sources: dict[int, list[str]] = {}
        menu_ids = set(target.menu_ids)
        result.actions = {code: [] for code in target.permissions}
        for role in roles:
            for menu in role.menus:
                if menu.id in menu_ids:
                    sources.setdefault(menu.id, []).append(role.name)
                    if menu.permission in result.actions:
                        names = result.actions[menu.permission]
                        if role.name not in names:
                            names.append(role.name)
        for menu in await UserService(target, self.db).menus():
            if menu.type != 3:
                result.menus.append(PermissionSourceSchema(
                    id=menu.id, name=menu.title or menu.name, roles=sources.get(menu.id, []),
                ))
            if result.admin and menu.permission:
                result.actions.setdefault(menu.permission, [])

        if period_id is not None:
            result.mapped = await period_confirmed(self.db, period_id)
            grants = await responsible_grants(self.db, [id], period_id)
            for dept_id, name, _, role_name in grants.get(id, []):
                result.responsibilities.append(UserDeptBriefSchema(id=dept_id, name=name, roles=[role_name]))

        scope = await resolve_effective_scope(target, self.db, period_id=period_id)
        if scope.dept_ids is None:
            result.unrestricted_by = [role.name for role in roles if role.duty_code in FULL_SCOPE_ROLES]
        else:
            result.contract_unrestricted_by = [role.name for role in roles if role.duty_code == ROLE_STRATEGY_ADMIN]
            if scope.dept_ids:
                by_duty = await role_dept_grants_map(target, self.db, scope.role_codes, period_id=period_id)
                rows = await self.db.execute(
                    select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(scope.dept_ids)).order_by(DeptModel.name)
                )
                for dept_id, name in rows:
                    names = [role.name for role in roles if dept_id in by_duty.get(role.duty_code, set())]
                    result.departments.append(UserDeptBriefSchema(id=dept_id, name=name, roles=names))
        return result

    async def get_list(
        self,
        search: UserQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> list[UserOutSchema]:
        user_list = await UserCRUD(self.auth, self.db).get_list(search=search_to_dict(search), order_by=order_by, preload=_USER_PRELOAD)
        result = [UserOutSchema.model_validate(user) for user in user_list]
        for user, item in zip(user_list, result, strict=True):
            self._fill_user_relations(item, user)
        await self._fill_effective_authorization(result)
        return result

    async def _user_list_auth(self) -> AuthSchema:
        """仅运营的只读账号列表使用其全组织范围，其他接口仍按原系统数据权限过滤。"""
        from app.core.permission import Permission
        from app.modules.perf.constants import ROLE_PRESIDENT_OFFICE_OPS
        from app.modules.perf.org.scope import get_user_role_codes

        permission = "module_system:user:query"
        if self.auth.is_admin or permission not in self.auth.permissions:
            return self.auth
        auth = self.auth
        if auth.role_permissions is not None:
            auth = auth.model_copy(update={"allowed_role_codes": auth.roles_granting(permission)})
        if ROLE_PRESIDENT_OFFICE_OPS in await get_user_role_codes(auth, self.db):
            return self.auth.model_copy(update={"data_scopes": {Permission.DATA_SCOPE_ALL}})
        return self.auth

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: UserQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[UserOutSchema]:
        offset = (page_no - 1) * page_size
        page_result = await UserCRUD(await self._user_list_auth(), self.db).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "asc"}],
            search=search_to_dict(search),
            preload=_USER_PRELOAD,
        )
        items: list[UserOutSchema] = []
        for user in page_result.items:
            item = UserOutSchema.model_validate(user)
            self._fill_user_relations(item, user)
            items.append(item)
        await self._fill_effective_authorization(items)
        page_result.items = items
        return page_result  # type: ignore[return-value]

    async def standard_role_options(self) -> list[dict[str, int | str]]:
        """用户管理「角色」筛选选项：实际启用的标准角色。"""
        return await UserCRUD(self.auth, self.db).standard_role_options()

    async def responsible_dept_options(self) -> list[dict[str, int | str]]:
        """用户管理「责任部门」筛选选项：当前考核周期人员映射中的实际考核部门。"""
        return await UserCRUD(self.auth, self.db).responsible_dept_options()

    async def _fill_effective_authorization(self, items: list[UserOutSchema]) -> None:
        """填充有效业务角色与当前周期责任部门（只读，供列表和详情展示）。"""
        if not items:
            return
        from app.modules.perf.org_mapping.crud import current_period, effective_roles, responsible_grants

        period = await current_period(self.db)
        period_id = period.id if period else None
        user_ids = [item.id for item in items]
        roles = await effective_roles(self.db, user_ids, period_id)
        grants = await responsible_grants(self.db, user_ids, period_id)
        for item in items:
            item.business_roles = [UserRoleBriefSchema(code=code, name=name) for code, name in roles.get(item.id, [])]
            departments: dict[int, UserDeptBriefSchema] = {}
            for dept_id, dept_name, _role_code, role_name in grants.get(item.id, []):
                department = departments.setdefault(dept_id, UserDeptBriefSchema(id=dept_id, name=dept_name))
                if role_name not in department.roles:
                    department.roles.append(role_name)
            item.responsible_depts = list(departments.values())

    async def create(self, data: UserCreateSchema) -> UserOutSchema:
        if data.is_superuser:
            raise CustomException(msg="不允许创建超级管理员")
        if await UserCRUD(self.auth, self.db).get(username=data.username):
            raise CustomException(msg="已存在相同用户名称的账号")

        if data.dept_id and not await DeptCRUD(self.auth, self.db).get(id=data.dept_id):
            raise CustomException(msg="该数据不存在")

        if data.employee_no is not None:
            await self._validate_employee_number_change(data.employee_no)
        if data.password:
            data.password = await PwdUtil.ahash_password(password=data.password)

        create_data = data.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})
        new_user = await UserCRUD(self.auth, self.db).create(data=create_data)
        if data.role_ids:
            await self._set_user_roles(user_ids=[new_user.id], role_ids=data.role_ids)
        await self._set_user_positions(user_ids=[new_user.id], position_ids=data.position_ids or [])
        return await self.detail(id=new_user.id)

    async def update(self, id: int, data: UserUpdateSchema) -> UserOutSchema:
        if data.username:
            if exist_user := await UserCRUD(self.auth, self.db).get(username=data.username):
                if exist_user.id != id:
                    raise CustomException(msg="更新失败，账号已存在")

        if data.mobile:
            if exist_mobile := await UserCRUD(self.auth, self.db).get(mobile=data.mobile):
                if exist_mobile.id != id:
                    raise CustomException(msg="该数据已存在")
        if data.email:
            if exist_email := await UserCRUD(self.auth, self.db).get(email=data.email):
                if exist_email.id != id:
                    raise CustomException(msg="该数据已存在")

        if data.dept_id:
            dept = await DeptCRUD(self.auth, self.db).get(id=data.dept_id)
            if not dept:
                raise CustomException(msg="该数据不存在")
            if dept.status == 1:
                raise CustomException(msg="部门已被禁用")

        user = (await self._lock_users([id]))[0]
        update_data = data.model_dump(exclude_unset=True, exclude_none=True, exclude={"role_ids", "position_ids", "status", "password"})
        if "employee_no" in data.model_fields_set:
            if data.employee_no != user.employee_no:
                await self._validate_employee_number_change(data.employee_no, user_id=id)
            update_data["employee_no"] = data.employee_no
        if data.password:
            update_data["password"] = await PwdUtil.ahash_password(data.password)
            user.auth_revision += 1
        await UserCRUD(self.auth, self.db).update(id=id, data=update_data)
        if data.role_ids is not None:
            await self._set_user_roles(user_ids=[id], role_ids=data.role_ids)
        if data.position_ids is not None:
            await self._set_user_positions(user_ids=[id], position_ids=data.position_ids, clear_when_empty=True)
        if data.status is not None and data.status != user.status:
            await self._apply_status([user], data.status)

        return await self.detail(id=id)

    async def _validate_employee_number_change(self, employee_no: str | None, user_id: int | None = None) -> None:
        if not is_admin_auth(self.auth):
            raise CustomException(msg="仅超级管理员可修改工号", code=RET.FORBIDDEN.code)
        if employee_no is None:
            return

        existing = await self.db.scalar(select(UserModel.id).where(UserModel.employee_no == employee_no))
        if existing is not None and existing != user_id:
            raise CustomException(msg="工号已关联其他账号", code=RET.CONFLICT.code)

    async def delete(self, ids: list[int]) -> None:
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")
        users = await self._lock_users(ids)
        if any(user.id == self.auth.user.id for user in users):
            raise CustomException(msg="不能删除当前登录用户", code=RET.FORBIDDEN.code)
        await self._protect_last_admin(users)
        # Soft deletion keeps both authorization relations available for historical audits.
        await UserCRUD(self.auth, self.db).delete(ids=ids)

    async def _lock_users(self, user_ids: list[int], *, target_in_scope: bool = True, business: bool = False) -> Sequence[UserModel]:
        """Serialize account mutations across system roles, business grants, and status changes."""
        if not user_ids:
            raise CustomException(msg="用户ID列表不能为空")
        if target_in_scope:
            await self._load_users(user_ids, preload=[])
        await lock_admin_roles(self.db)
        users = (await self.db.scalars(
            select(UserModel)
            .where(UserModel.id.in_(user_ids), UserModel.is_deleted.is_(False))
            .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
            .order_by(UserModel.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )).all()
        if len(users) != len(set(user_ids)):
            raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
        for user in users:
            if user.is_superuser and (not is_admin_auth(self.auth) or user.id != self.auth.user.id):
                raise CustomException(msg="不能修改超级管理员账号", code=RET.FORBIDDEN.code)
            roles = [role for role in user.roles if not business or role.duty_code is None]
            await RoleService(self.auth, self.db).assert_delegation(roles)
            if business and not is_admin_auth(self.auth) and any(role.code in SYSTEM_ADMIN_ROLE_CODES for role in user.roles):
                raise CustomException(msg="不能修改系统管理账号", code=RET.FORBIDDEN.code)
        return users

    async def _protect_last_admin(self, users: Sequence[UserModel]) -> None:
        affected = [
            user.id for user in users if user.status == 0
            and (user.is_superuser or any(role.code in SYSTEM_ADMIN_ROLE_CODES and role.status == 0 and not role.is_deleted for role in user.roles))
        ]
        if not affected:
            return
        active_admin_role = exists(
            select(UserRolesModel.user_id)
            .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
            .where(UserRolesModel.user_id == UserModel.id, RoleModel.code.in_(SYSTEM_ADMIN_ROLE_CODES), RoleModel.status == 0, RoleModel.is_deleted.is_(False))
        )
        other = await self.db.scalar(
            select(UserModel.id).where(
                UserModel.id.not_in(affected), UserModel.status == 0, UserModel.is_deleted.is_(False),
                UserModel.is_superuser.is_(True) | active_admin_role,
            ).limit(1)
        )
        if other is None:
            raise CustomException(msg="必须保留最后一个有效系统管理账号", code=RET.FORBIDDEN.code)

    async def _load_users(self, user_ids: list[int], preload: list[str]) -> Sequence[UserModel]:
        """加载用户并校验存在性。"""
        if not user_ids:
            raise CustomException(msg="用户ID列表不能为空")
        users = await UserCRUD(self.auth, self.db).get_list(search={"id": ("in", user_ids)}, preload=preload)
        if len(users) != len(set(user_ids)):
            missing = sorted(set(user_ids) - {u.id for u in users})
            raise CustomException(msg=f"用户不存在: {missing}")
        return users

    async def _set_user_roles(self, user_ids: list[int], role_ids: list[int]) -> None:
        users = await self._lock_users(user_ids)
        if any(user.is_superuser or user.id == self.auth.user.id for user in users):
            raise CustomException(msg="不能修改自己的角色或超级管理员的角色", code=RET.FORBIDDEN.code)
        roles = (await self.db.scalars(
            select(RoleModel).where(RoleModel.id.in_(role_ids), RoleModel.is_deleted.is_(False))
            .options(selectinload(RoleModel.menus))
        )).all()
        if len(roles) != len(set(role_ids)):
            raise CustomException(msg="部分角色不存在", code=RET.FORBIDDEN.code)
        inactive_ids = {role.id for role in roles if role.status != 0}
        if any(not inactive_ids.issubset({role.id for role in user.roles}) for user in users):
            raise CustomException(msg="不能新增停用角色", code=RET.FORBIDDEN.code)
        if any(role.duty_code is not None for role in roles):
            raise CustomException(msg="绩效角色须通过业务身份授权入口配置", code=RET.FORBIDDEN.code)
        await RoleService(self.auth, self.db).assert_delegation(roles)
        for user in users:
            business_roles = [role for role in user.roles if role.duty_code is not None]
            if not any(role.code in SYSTEM_ADMIN_ROLE_CODES and role.status == 0 and not role.is_deleted for role in [*roles, *business_roles]):
                await self._protect_last_admin([user])
            before = sorted(role.id for role in user.roles if role.duty_code is None)
            user.roles = [*roles, *business_roles]
            after = sorted(role.id for role in roles)
            if before != after:
                from app.modules.perf.audit.audit_service import record_audit_log
                from app.modules.perf.constants import AUDIT_MODULE_PERMISSION, AUDIT_TYPE_UPDATE

                await record_audit_log(
                    self.db, operator_id=self.auth.user.id, operator_name=self.auth.user.name or "",
                    operation_module=AUDIT_MODULE_PERMISSION, operation_type=AUDIT_TYPE_UPDATE,
                    target_type="user", target_id=user.id, change_summary="系统角色授权",
                    before_data={"role_ids": before}, after_data={"role_ids": after},
                )
        await self.db.flush()

    async def _set_user_positions(self, user_ids: list[int], position_ids: list[int], clear_when_empty: bool = False) -> None:
        """替换用户岗位关联：service 校验岗位存在性与启用状态，CRUD 仅负责持久化。"""
        if not position_ids:
            if clear_when_empty:
                users = await self._load_users(user_ids, preload=["positions"])
                await UserCRUD(self.auth, self.db).set_user_positions(user_objs=users, position_objs=[])
            return
        users = await self._load_users(user_ids, preload=["positions"])
        positions = await PositionCRUD(self.auth, self.db).get_list(search={"id": ("in", position_ids)})
        missing = set(position_ids) - {p.id for p in positions}
        if missing:
            raise CustomException(msg=f"岗位不存在: {sorted(missing)}")
        if any(position.status != 0 for position in positions):
            raise CustomException(msg="部分岗位已被禁用")
        await UserCRUD(self.auth, self.db).set_user_positions(user_objs=users, position_objs=positions)

    async def current_info(self, check_data_scope: bool = True) -> CurrentUserOutSchema:
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        if not check_data_scope:
            # 轻量模式：只刷新菜单/权限，不加载用户嵌套数据
            menus_raw = await self._load_menus()
            menu_tree = [MenuTreeOutSchema(**item) for item in traversal_to_tree([menu.model_dump(mode="json") for menu in menus_raw])]
            return CurrentUserOutSchema(menus=menu_tree)

        # 当前用户信息必须绕开 BaseCRUD 的数据权限过滤：`Permission` 按「创建人部门」裁剪，
        # 业务角色用户（dept_head/emt/…）没有系统角色 data_scope，会被裁成「本人创建的数据」，
        # 连自己的账号都查不到（登录后取用户信息 400）。这里按本人 ID 直取，不存在越权面。
        user = (
            await self.db.execute(
                select(UserModel)
                .options(
                    # 响应模型会同步读取用户、角色和角色部门的审计人关联。
                    joinedload(UserModel.created_by),
                    joinedload(UserModel.updated_by),
                    joinedload(UserModel.deleted_by),
                    joinedload(UserModel.dept),
                    selectinload(UserModel.positions),
                    selectinload(UserModel.roles).options(
                        joinedload(RoleModel.created_by),
                        joinedload(RoleModel.updated_by),
                        joinedload(RoleModel.deleted_by),
                        selectinload(RoleModel.menus),
                        selectinload(RoleModel.depts).options(
                            joinedload(DeptModel.created_by),
                            joinedload(DeptModel.updated_by),
                            joinedload(DeptModel.deleted_by),
                        ),
                    ),
                )
                .where(UserModel.id == user_id, UserModel.is_deleted == False)  # noqa: E712
            )
        ).scalars().first()
        if user is None:
            raise CustomException(msg="该数据不存在")
        user_dict = CurrentUserOutSchema.model_validate(user)
        if user.dept:
            user_dict.dept_name = user.dept.name
        user_dict.is_superuser = user.is_superuser
        # 管理员全权只在管理员身份生效时成立；切到业务身份后与普通账号一样按该身份收敛。
        user_dict.is_admin = is_admin_auth(self.auth)
        user_dict.admin_privilege = has_admin_privilege(self.auth)
        identity_role = self.auth.identity.get("role_code", "") if self.auth.identity is not None else None
        if not user_dict.admin_privilege and user_dict.roles:
            user_dict.roles = [
                role for role in user_dict.roles
                if role.status == 0 and (identity_role is None or role.duty_code is None or role.code == identity_role)
            ]
            authorized_menus = set(self.auth.menu_ids)
            for role in user_dict.roles:
                role.menus = [menu for menu in role.menus or [] if menu.id in authorized_menus]

        menu_tree = [MenuTreeOutSchema(**item) for item in traversal_to_tree([menu.model_dump(mode="json") for menu in await self._load_menus()])]
        user_dict.menus = menu_tree
        return user_dict

    async def menus(self) -> list[MenuOutSchema]:
        """当前用户可访问的菜单（扁平列表，含目录与按钮）；导航与引导复用同一权限口径。"""
        return await self._load_menus()

    async def _load_menus(self) -> list[MenuOutSchema]:
        """加载当前用户的菜单列表（不含树形转换）。

        直接查 `sys_menu`，不走 BaseCRUD：后者会叠加「创建人部门」数据权限，
        业务角色用户（dept_head/emt/…）没有系统角色 data_scope，菜单会被裁成空。
        可见范围已由 `auth.menu_ids`（角色授权菜单）限定，不需要再加创建人过滤。
        """
        conditions = [
            MenuModel.type.in_([1, 2, 3, 4]),
            MenuModel.status == 0,
            MenuModel.scope == "web",
            MenuModel.is_deleted == False,  # noqa: E712
        ]
        if not has_admin_privilege(self.auth):
            menu_ids = set(self.auth.menu_ids)
            if not menu_ids:
                return []
            conditions.append(MenuModel.id.in_(menu_ids))
        menus = (
            await self.db.execute(select(MenuModel).where(*conditions).order_by(MenuModel.order.asc()))
        ).scalars().all()
        return [MenuOutSchema.model_validate(menu) for menu in menus]

    async def update_current_info(self, data: CurrentUserUpdateSchema) -> UserOutSchema:
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        if data.mobile:
            if exist_mobile := await UserCRUD(self.auth, self.db).get(mobile=data.mobile):
                if exist_mobile.id != user_id:
                    raise CustomException(msg="该数据已存在")
        if data.email:
            if exist_email := await UserCRUD(self.auth, self.db).get(email=data.email):
                if exist_email.id != user_id:
                    raise CustomException(msg="该数据已存在")

        user_update_data = UserUpdateSchema(**data.model_dump())
        await UserCRUD(self.auth, self.db).update(id=user_id, data=user_update_data)
        return await self.detail(id=user_id)

    async def set_available(self, data: BatchSetAvailable, *, target_in_scope: bool = True) -> None:
        users = await self._lock_users(data.ids, target_in_scope=target_in_scope)
        await self._apply_status(users, data.status)

    async def _apply_status(self, users: Sequence[UserModel], status: int) -> None:
        changed = [user for user in users if user.status != status]
        if any(user.is_superuser or user.id == self.auth.user.id for user in changed):
            raise CustomException(msg="不能启停当前账号或超级管理员", code=RET.FORBIDDEN.code)
        if status == 1:
            await self._protect_last_admin(changed)
        for user in changed:
            user.status = status
            user.auth_revision += 1
            user.updated_id = self.auth.user.id
        await self.db.flush()

    async def change_password(self, data: UserChangePasswordSchema) -> UserOutSchema:
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        user = await UserCRUD(self.auth, self.db).get_or_404(id=user_id)
        if not await PwdUtil.averify_password(plain_password=data.old_password, password_hash=user.password):
            raise CustomException(msg="原密码输入错误")

        new_password_hash = await PwdUtil.ahash_password(password=data.new_password)
        await UserCRUD(self.auth, self.db).change_password(id=user_id, password_hash=new_password_hash)
        return await self.detail(id=user_id)

    async def reset_password(self, data: ResetPasswordSchema) -> UserOutSchema:
        user = (await self._lock_users([data.id]))[0]
        if user.is_superuser:
            raise CustomException(msg="超级管理员密码不能重置")

        new_password_hash = await PwdUtil.ahash_password(password=data.password)
        user.auth_revision += 1
        await UserCRUD(self.auth, self.db).change_password(id=data.id, password_hash=new_password_hash)
        return await self.detail(id=data.id)

    async def forget_password(self, data: UserForgetPasswordSchema) -> None:
        """接受忘记密码申请，但不根据用户名直接改密。

        未登录调用方不得设置新密码。管理员请使用 reset_password。
        无论账号是否存在、是否停用、是否超管，均不返回可区分信息（防用户枚举）。
        """
        user = await UserCRUD(self.auth, self.db).get(username=data.username)
        if user is not None and user.status == 0 and not user.is_superuser:
            logger.info("password reset requested for username={}", data.username)
        return None

    async def register(self, data: UserRegisterSchema) -> UserOutSchema:
        """用户注册"""
        exists_user = await UserCRUD(self.auth, self.db).get(username=data.username)
        if exists_user:
            raise CustomException(msg="已存在相同用户名称的账号")

        create_data = UserCreateSchema(
            username=data.username,
            password=await PwdUtil.ahash_password(password=data.password),
            name=data.name or data.username,
            status=0,
        )
        create_data_dict = create_data.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})
        new_user = await UserCRUD(self.auth, self.db).create(data=create_data_dict)
        if not new_user:
            raise CustomException(msg="注册失败")
        # 注册时 auth 无用户，created_id/updated_id 未设置，补充为自身ID
        await UserCRUD(self.auth, self.db).set([new_user.id], created_id=new_user.id, updated_id=new_user.id)
        logger.info(f"新用户注册成功: {data.username}")
        return await self.detail(id=new_user.id)

    @staticmethod
    def _import_gender(value: Any) -> str:
        """导入模板使用中文性别，落库统一为 0/1/2。"""
        if value is None:
            return "1"
        raw = str(value).strip()
        return {"男": "0", "女": "1", "未知": "2"}.get(raw, raw)


    async def batch_import(self, file: UploadFile, update_support: bool = False) -> str:
        header_dict = {
            "部门编号": "dept_id",
            "账号": "username",
            "昵称": "name",
            "邮箱": "email",
            "手机号": "mobile",
            "性别": "gender",
            "状态": "status",
        }

        try:
            contents = await file.read()
            await file.close()
            try:
                rows = await ExcelUtil.aread_excel_to_dicts(contents)
            except CustomException:
                raise
            except Exception as exc:
                raise CustomException(msg="导入文件格式错误，请使用下载的模板") from exc

            if not rows:
                raise CustomException(msg="导入文件为空")

            missing_headers = [h for h in header_dict if h not in rows[0]]
            if missing_headers:
                raise CustomException(msg=f"导入文件缺少必要的列: {', '.join(missing_headers)}")

            # 将中文字段名映射为英文字段
            mapped_rows = []
            for row in rows:
                mapped_rows.append({en: row.get(ch) for ch, en in header_dict.items()})

            required_fields = ["username", "name", "dept_id"]
            errors = []
            for field in required_fields:
                missing_count = sum(1 for r in mapped_rows if r.get(field) is None)
                if missing_count:
                    errors.append(f"字段'{field}'有{missing_count}行缺少数据")

            if errors:
                raise CustomException(msg="\n".join(errors))

            success_count = 0
            error_msgs = []

            for i, row in enumerate(mapped_rows, start=2):
                count_delta, err = await self._process_import_row(i, row, update_support)
                if err:
                    error_msgs.append(err)
                else:
                    success_count += count_delta

            result = f"成功导入 {success_count} 条数据"
            if error_msgs:
                result += "\n错误信息:\n" + "\n".join(error_msgs)
            return result

        except CustomException:
            # 业务异常原样透传（导入文件为空 / 缺少必要列 / 单行数据不合法等属客户端可修正，保留 400）
            raise
        except Exception as e:
            logger.error(f"批量导入用户失败: {e!s}")
            raise

    async def _process_import_row(
        self,
        row_num: int,
        row: dict,
        update_support: bool,
    ) -> tuple[int, str | None]:
        """处理单行导入数据

        验证字段合法性，执行创建或更新操作。

        参数:
        - row_num (int): Excel 行号（用于错误提示）
        - row (dict): 经过字段映射后的用户数据行
        - update_support (bool): 是否支持更新已存在用户

        返回:
        - tuple[int, str | None]: (成功计数增量, 错误信息或 None)
        """
        try:
            username = (str(row["username"]) if row["username"] is not None else "").strip()
            name = (str(row["name"]) if row["name"] is not None else "").strip()
            if not username:
                return 0, f"第{row_num}行: 账号不能为空"
            if not name:
                return 0, f"第{row_num}行: 昵称不能为空"

            dept_id = int(row["dept_id"])
            dept = await DeptCRUD(self.auth, self.db).get(id=dept_id)
            if not dept:
                return 0, f"第{row_num}行: 部门ID {dept_id} 不存在"

            user_data = {
                "username": username,
                "name": name,
                "email": str(row["email"]).strip() if row.get("email") is not None else None,
                "mobile": str(row["mobile"]).strip() if row.get("mobile") is not None else None,
                "gender": self._import_gender(row.get("gender")),
                "status": 0 if str(row["status"]).strip() == "正常" else 1,
                "dept_id": dept_id,
                "password": await PwdUtil.ahash_password(password=settings.PASSWORD_IMPORT_DEFAULT),
            }

            exists_user = await UserCRUD(self.auth, self.db).get(username=user_data["username"])
            if exists_user:
                if exists_user.is_superuser:
                    return 0, f"第{row_num}行: 超级管理员不允许修改"
                if update_support:
                    user_update_data = UserUpdateSchema(**{key: value for key, value in user_data.items() if key != "password"})
                    await self.update(id=exists_user.id, data=user_update_data)
                    return 1, None
                else:
                    return 0, f"第{row_num}行: 用户 {user_data['username']} 已存在"
            else:
                user_create_schema = UserCreateSchema(**user_data)
                new_user = await UserCRUD(self.auth, self.db).create(
                    data=user_create_schema.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})  # type: ignore[arg-type]
                )
                await self._set_user_positions(user_ids=[new_user.id], position_ids=user_create_schema.position_ids or [])
                return 1, None

        except Exception as e:
            return 0, f"第{row_num}行: 异常{e!s}"

    @staticmethod
    def get_import_template() -> bytes:
        header_list = [
            "部门编号",
            "账号",
            "昵称",
            "邮箱",
            "手机号",
            "性别",
            "状态",
        ]
        selector_header_list = ["性别", "状态"]
        option_list = [
            {"性别": ["男", "女", "未知"]},
            {"状态": ["正常", "停用"]},
        ]
        return ExcelUtil.get_excel_template(
            header_list=header_list,
            selector_header_list=selector_header_list,
            option_list=option_list,
        )

    @staticmethod
    async def export_list(user_list: list[dict[str, Any]]) -> bytes:
        if not user_list:
            raise CustomException(msg="没有数据可导出")

        mapping_dict = {
            "id": "用户编号",
            "avatar": "头像",
            "username": "用户名称",
            "name": "用户昵称",
            "dept_name": "部门",
            "email": "邮箱",
            "mobile": "手机号",
            "gender": "性别",
            "status": "状态",
            "is_superuser": "是否超级管理员",
            "last_login": "最后登录时间",
            "description": "备注",
            "created_time": "创建时间",
            "updated_time": "更新时间",
            "updated_id": "更新者ID",
        }

        data = user_list.copy()
        for item in data:
            item["status"] = "启用" if item.get("status") == 0 else "停用"
            gender = item.get("gender")
            item["gender"] = "男" if gender == "1" else ("女" if gender == "2" else "未知")
            item["is_superuser"] = "是" if item.get("is_superuser") else "否"
            item["creator"] = item.get("created_by", {}).get("name", "未知") if isinstance(item.get("created_by"), dict) else "未知"

        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping_dict)
