from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalNodeModel
from app.modules.perf.constants import ALL_ROLES, FULL_SCOPE_ROLES, ROLE_SUPER_ADMIN, TARGET_TYPE_ROLE
from app.modules.perf.org.model import FieldPermissionModel, UserRoleDeptModel
from app.modules.perf.org_mapping.crud import current_period, role_holder_counts
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.system.menu.crud import MenuCRUD
from app.modules.system.menu.model import MenuModel
from app.modules.system.user.model import UserRolesModel
from app.utils.common_util import search_to_dict
from app.utils.excel_util import ExcelUtil

from .crud import RoleCRUD
from .model import RoleDeptsModel, RoleMenusModel, RoleModel
from .schema import (
    RoleCreateSchema,
    RoleOutSchema,
    RolePermissionSettingSchema,
    RoleQueryParam,
    RoleUpdateSchema,
)

_ROLE_PRELOAD = ["menus", "depts"]
SYSTEM_ADMIN_ROLE_CODES = frozenset({ROLE_SUPER_ADMIN})
_PROTECTED_ROLE_CODES = SYSTEM_ADMIN_ROLE_CODES
_PROTECTED_ROLE_CODES_FOLDED = frozenset(code.casefold() for code in _PROTECTED_ROLE_CODES)
_FIXED_ROLE_CODES = _PROTECTED_ROLE_CODES | frozenset(ALL_ROLES)
_RESERVED_ROLE_CODES = frozenset(code.casefold() for code in _FIXED_ROLE_CODES)


def is_admin_account(user: Any) -> bool:
    """管理员判定唯一入口：`is_superuser` 标记，或持有生效的 `SUPER_ADMIN` 角色。

    调用方须已加载 `user.roles`（`get_current_user` 与用户查询都会预加载）；
    未加载角色时退化为只看标记，不在这里额外查库。
    """
    if getattr(user, "is_superuser", False):
        return True
    for role in getattr(user, "roles", None) or []:
        if (
            getattr(role, "code", None) in SYSTEM_ADMIN_ROLE_CODES
            and getattr(role, "status", 1) == 0
            and not getattr(role, "is_deleted", False)
        ):
            return True
    return False


async def lock_admin_roles(db: AsyncSession) -> None:
    """串行化可能改变管理账号可用性的操作。调用方必须先锁角色，再锁用户。"""
    await db.execute(select(RoleModel.id).where(RoleModel.code.in_(SYSTEM_ADMIN_ROLE_CODES)).order_by(RoleModel.id).with_for_update())


class RoleService:
    """角色管理服务

    提供角色 CRUD、权限配置、数据权限范围设置、批量启/禁用、Excel 导出等业务能力。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def detail(self, id: int) -> RoleOutSchema:
        """获取角色详情

        参数:
        - id (int): 角色ID

        返回:
        - RoleOutSchema: 角色详情响应模型
        """
        obj = await RoleCRUD(self.auth, self.db).get_or_404(id=id, preload=_ROLE_PRELOAD)
        result = RoleOutSchema.model_validate(obj)
        await self._fill_holder_counts([result])
        return result

    async def get_options(self) -> list[dict[str, Any]]:
        """获取角色下拉选项，委托给 RoleCRUD"""
        return await RoleCRUD(self.auth, self.db).get_options()

    async def get_list(
        self,
        search: RoleQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> list[RoleOutSchema]:
        """获取角色列表

        参数:
        - search (RoleQueryParam | None): 查询参数模型
        - order_by (list[dict[str, str]] | None): 排序参数列表

        返回:
        - list[RoleOutSchema]: 角色响应模型列表
        """
        role_list = await RoleCRUD(self.auth, self.db).get_list(search=search_to_dict(search), order_by=order_by, preload=_ROLE_PRELOAD)
        result = [RoleOutSchema.model_validate(role) for role in role_list]
        await self._fill_holder_counts(result)
        return result

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: RoleQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[RoleOutSchema]:
        """分页查询角色（数据库 OFFSET/LIMIT）。

        参数:
        - page_no (int): 页码（从 1 开始）
        - page_size (int): 每页条数
        - search (RoleQueryParam | None): 查询条件
        - order_by (list[dict[str, str]] | None): 排序字段列表

        返回:
        - dict: 分页结果（结构由 ``CRUD.page`` 返回约定）
        """
        offset = (page_no - 1) * page_size
        page_result = await RoleCRUD(self.auth, self.db).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "asc"}],
            search=search_to_dict(search),
            out_schema=RoleOutSchema,
            preload=_ROLE_PRELOAD,
        )
        await self._fill_holder_counts(page_result.items)
        return page_result

    async def create(self, data: RoleCreateSchema) -> RoleOutSchema:
        """
        创建角色

        参数:
        - data (RoleCreateSchema): 创建角色模型

        返回:
        - RoleOutSchema: 新创建的角色响应模型
        """
        await lock_admin_roles(self.db)
        duty = self._fixed_duty(data.code)
        if duty is None:
            self._check_new_code(data.code)
        elif not await self._is_superuser():
            # 绩效职责由角色编码固定给出，放开创建等于允许自建同义角色绕过固定身份。
            raise CustomException(msg="仅系统管理员可以创建绩效角色", code=RET.FORBIDDEN.code)
        if duty is not None and (data.system_scope_enabled or data.data_scope != 1):
            raise CustomException(msg="绩效角色不配置通用数据范围", code=RET.PARAMERR.code)
        scope_enabled = duty is None
        if scope_enabled:
            await self._check_data_scope(data.data_scope)
        data = data.model_copy(update={"system_scope_enabled": scope_enabled})

        crud = RoleCRUD(self.auth, self.db)
        if await crud.get(name=data.name):
            raise CustomException(msg="创建失败，该数据已存在")
        existing = await crud.get(code=data.code, include_deleted=True, preload=_ROLE_PRELOAD)
        if existing is None:
            new_role = await crud.create(data=data)
            return await self.detail(id=new_role.id)
        if not existing.is_deleted:
            raise CustomException(msg="创建失败，编码已存在")

        await self.assert_delegation([existing])
        await self._ensure_role_unused([existing])
        await crud.set_role_menus_crud(role_objs=[existing], menu_objs=[])
        # 保留编码的原主键，重新新增时按新角色处理并由管理员重新授权。
        existing.name = data.name
        existing.duty_code = duty
        existing.system_scope_enabled = scope_enabled
        existing.order = 999 if data.order is None else data.order
        existing.data_scope = 1 if data.data_scope is None else data.data_scope
        existing.status = data.status
        existing.description = data.description
        existing.is_deleted = False
        existing.deleted_time = None
        existing.deleted_id = None
        existing.updated_id = self.auth.user.id or None
        await self.db.flush()
        return await self.detail(id=existing.id)

    async def update(self, id: int, data: RoleUpdateSchema) -> RoleOutSchema:
        """更新角色

        参数:
        - id (int): 角色ID
        - data (RoleUpdateSchema): 更新角色模型

        返回:
        - RoleOutSchema: 更新后的角色响应模型
        """
        role = (await self._load_roles([id]))[0]
        await self.assert_delegation([role])
        if role.code != data.code:
            if role.code.casefold() in _RESERVED_ROLE_CODES or await self._has_code_references([role.code]):
                raise CustomException(msg="固定或已被业务引用的角色编码不能修改", code=RET.CONFLICT.code)
            self._check_new_code(data.code)

        effective_status = data.status if "status" in data.model_fields_set else role.status
        await self._check_status([role], effective_status)
        changes = data.model_dump(exclude_unset=True)
        if role.duty_code is not None and (
            ("system_scope_enabled" in changes and bool(data.system_scope_enabled) != role.system_scope_enabled)
            or ("data_scope" in changes and data.data_scope != role.data_scope)
        ):
            raise CustomException(msg="绩效角色不配置通用数据范围", code=RET.PARAMERR.code)
        scope_enabled = data.system_scope_enabled if data.system_scope_enabled is not None else role.system_scope_enabled
        if scope_enabled != role.system_scope_enabled and role.code.casefold() in _PROTECTED_ROLE_CODES_FOLDED:
            raise CustomException(msg="系统固定角色的数据范围配置不能修改", code=RET.CONFLICT.code)
        if "data_scope" in changes and data.data_scope is None:
            raise CustomException(msg="数据范围不能为空", code=RET.PARAMERR.code)
        if scope_enabled and ("data_scope" in changes or not role.system_scope_enabled):
            await self._check_data_scope(changes.get("data_scope", role.data_scope))
        if data.system_scope_enabled is None:
            changes.pop("system_scope_enabled", None)
        exist_role = await RoleCRUD(self.auth, self.db).get(name=data.name)
        if exist_role and exist_role.id != id:
            raise CustomException(msg="更新失败，名称已存在")
        exist_code = await RoleCRUD(self.auth, self.db).get(code=data.code)
        if exist_code and exist_code.id != id:
            raise CustomException(msg="更新失败，角色编码已存在")
        await RoleCRUD(self.auth, self.db).update(id=id, data=changes)
        return await self.detail(id=id)

    async def delete(self, ids: list[int]) -> None:
        """删除角色

        参数:
        - ids (list[int]): 角色ID列表

        返回:
        - None
        """
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")

        roles = await self._load_roles(ids)
        await self.assert_delegation(roles)
        if any(role.code.casefold() in _PROTECTED_ROLE_CODES_FOLDED for role in roles):
            raise CustomException(msg="系统固定角色不能删除", code=RET.CONFLICT.code)
        await self._ensure_role_unused(roles)
        await RoleCRUD(self.auth, self.db).delete(ids=ids)

    async def _ensure_role_unused(self, roles: Sequence[RoleModel]) -> None:
        ids = [role.id for role in roles]
        columns = (UserRolesModel.role_id, UserRoleDeptModel.role_id, RoleDeptsModel.role_id, PeriodRoleGrantModel.role_id)
        references = select(or_(*(select(column).where(column.in_(ids)).exists() for column in columns)))
        if await self.db.scalar(references) or await self._has_code_references([role.code for role in roles]):
            raise CustomException(msg="角色仍被用户或绩效业务引用，请先解除关联，再删除角色", code=RET.CONFLICT.code)

    async def set_permission(self, data: RolePermissionSettingSchema) -> None:
        """在同一个事务内更新菜单和角色已启用的系统数据权限。"""
        roles = await self._load_roles(data.role_ids)
        system_roles = [role for role in roles if role.system_scope_enabled]
        if data.dept_ids:
            raise CustomException(msg="部门业务授权请在绩效身份中设置", code=RET.PARAMERR.code)
        menus = [] if not data.menu_ids else await MenuCRUD(self.auth, self.db).get_list(search={"id": ("in", data.menu_ids)})
        if len(menus) != len(set(data.menu_ids)):
            missing = sorted(set(data.menu_ids) - {menu.id for menu in menus})
            raise CustomException(msg=f"菜单不存在: {missing}")
        await self.assert_delegation(roles, incoming_menu_ids=set(data.menu_ids))
        if system_roles:
            await self._check_data_scope(data.data_scope)

        crud = RoleCRUD(self.auth, self.db)
        await crud.set_role_menus_crud(role_objs=roles, menu_objs=menus)
        if system_roles:
            await crud.set(ids=[role.id for role in system_roles], data_scope=data.data_scope)
            await crud.set_role_depts_crud(role_objs=system_roles, dept_objs=[])

    async def set_available(self, data: BatchSetAvailable) -> None:
        roles = await self._load_roles(data.ids)
        await self.assert_delegation(roles)
        await self._check_status(roles, data.status)
        await RoleCRUD(self.auth, self.db).set(ids=data.ids, status=data.status)

    async def assert_delegation(self, roles: Sequence[RoleModel], incoming_menu_ids: set[int] | None = None) -> None:
        """验证调用者对目标角色及现有、拟授菜单的授权资格，roles 须加载 menus。"""
        if self.auth.user.is_superuser:
            return

        if any(
            role.code in SYSTEM_ADMIN_ROLE_CODES
            or (role.duty_code in FULL_SCOPE_ROLES and role.code != role.duty_code)
            for role in roles
        ):
            raise CustomException(msg="仅超级管理员可以管理管理员角色或包含高级绩效职责的自定义角色", code=RET.FORBIDDEN.code)
        held_menus = await self.db.scalars(
            select(MenuModel.id)
            .join(RoleMenusModel, RoleMenusModel.menu_id == MenuModel.id)
            .join(RoleModel, RoleModel.id == RoleMenusModel.role_id)
            .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
            .where(
                UserRolesModel.user_id == self.auth.user.id,
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
                MenuModel.is_deleted.is_(False),
                MenuModel.status == 0,
            )
        )
        permitted_ids = set(held_menus) & set(self.auth.menu_ids)
        existing_ids = {menu.id for role in roles for menu in role.menus if not menu.is_deleted}
        if (existing_ids | (incoming_menu_ids or set())) - permitted_ids:
            raise CustomException(msg="目标角色菜单超出当前账号的授权范围", code=RET.FORBIDDEN.code)
        await self._check_data_scope(max((role.data_scope for role in roles if role.system_scope_enabled), default=1))

    async def _load_roles(self, role_ids: list[int]) -> Sequence[RoleModel]:
        if not role_ids:
            raise CustomException(msg="角色ID列表不能为空")
        await lock_admin_roles(self.db)
        roles = await RoleCRUD(self.auth, self.db).get_for_update(ids=role_ids, preload=_ROLE_PRELOAD)
        missing = sorted(set(role_ids) - {role.id for role in roles})
        if missing:
            raise CustomException(msg=f"角色不存在: {missing}", code=RET.NOT_FOUND.code)
        return roles

    async def _is_superuser(self) -> bool:
        """超级管理员本人，或显式持有 `SUPER_ADMIN` 角色，才能配置绩效职责与状态。"""
        if self.auth.user and self.auth.user.is_superuser:
            return True
        if not self.auth.user or not self.auth.user.id:
            return False
        return bool(
            await self.db.scalar(
                select(
                    select(UserRolesModel.user_id)
                    .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
                    .where(
                        UserRolesModel.user_id == self.auth.user.id,
                        RoleModel.code == ROLE_SUPER_ADMIN,
                        RoleModel.is_deleted.is_(False),
                        RoleModel.status == 0,
                    )
                    .exists()
                )
            )
        )

    async def _check_data_scope(self, data_scope: int | None) -> None:
        if self.auth.user.is_superuser or data_scope in (None, 1):
            return
        scope = await self.db.scalar(
            select(func.max(RoleModel.data_scope))
            .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
            .where(
                UserRolesModel.user_id == self.auth.user.id,
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
                RoleModel.system_scope_enabled.is_(True),
            )
        )
        if data_scope > (scope or 1):
            raise CustomException(msg="角色数据范围超出当前账号的授权范围", code=RET.FORBIDDEN.code)

    @staticmethod
    def _check_new_code(code: str) -> None:
        if code.casefold() in _RESERVED_ROLE_CODES:
            raise CustomException(msg="不能使用系统或绩效内置角色编码", code=RET.CONFLICT.code)

    @staticmethod
    def _fixed_duty(code: str) -> str | None:
        """绩效职责与角色编码固定关联：12 个标准绩效角色 duty_code == code，其余为 None。"""
        return code if code in ALL_ROLES else None

    async def _check_status(self, roles: Sequence[RoleModel], status: int) -> None:
        changed = [role for role in roles if role.status != status]
        if status != 0 and any(role.code in SYSTEM_ADMIN_ROLE_CODES for role in changed):
            raise CustomException(msg="管理员角色不能停用", code=RET.CONFLICT.code)
        if any(role.duty_code is not None for role in changed) and not await self._is_superuser():
            raise CustomException(msg="仅系统管理员可以修改绩效角色状态", code=RET.FORBIDDEN.code)
        if status != 0 and changed:
            await self._assert_no_period_grants([role.id for role in changed], "该角色仍承担周期责任授权，不能停用")

    async def _assert_no_period_grants(self, role_ids: list[int], message: str) -> None:
        """仍被已确认周期引用的角色不能通过普通编辑操作失效，避免破坏有效周期授权。"""
        if not role_ids:
            return
        linked = await self.db.scalar(
            select(PeriodRoleGrantModel.role_id)
            .join(PeriodModel, PeriodModel.id == PeriodRoleGrantModel.period_id)
            .where(
                PeriodRoleGrantModel.role_id.in_(role_ids),
                PeriodModel.is_deleted.is_(False),
                PeriodModel.status == 0,
            )
            .limit(1)
        )
        if linked is not None:
            raise CustomException(msg=message, code=RET.CONFLICT.code)

    async def _fill_holder_counts(self, items: Sequence[RoleOutSchema]) -> None:
        """按实际有效授权填充持有人数（周期责任角色以当前周期映射为准）。"""
        if not items:
            return
        period = await current_period(self.db)
        roles = list(
            await self.db.scalars(select(RoleModel).where(RoleModel.id.in_([item.id for item in items])))
        )
        counts = await role_holder_counts(self.db, roles, period.id if period else None)
        for item in items:
            item.holder_count = counts.get(item.id, 0)

    async def _has_code_references(self, codes: list[str]) -> bool:
        return bool(
            await self.db.scalar(
                select(
                    or_(
                        select(FieldPermissionModel.id)
                        .where(
                            FieldPermissionModel.target_type == TARGET_TYPE_ROLE,
                            FieldPermissionModel.target_value.in_(codes),
                        )
                        .exists(),
                        select(ApprovalNodeModel.id).where(ApprovalNodeModel.approver_role.in_(codes)).exists(),
                        select(ScheduleModel.id).where(ScheduleModel.owner_role.in_(codes)).exists(),
                    )
                )
            )
        )

    @staticmethod
    async def export_list(role_list: list[dict[str, Any]]) -> bytes:
        """导出角色列表

        参数:
        - role_list (list[dict[str, Any]]): 角色详情字典列表

        返回:
        - bytes: Excel文件字节流
        """
        # 字段映射配置
        mapping_dict = {
            "id": "角色编号",
            "name": "角色名称",
            "order": "显示顺序",
            "data_scope": "数据权限",
            "status": "状态",
            "description": "备注",
            "created_time": "创建时间",
            "updated_time": "更新时间",
            "created_id": "创建者ID",
            "updated_id": "更新者ID",
        }

        # 数据权限映射
        data_scope_map = {
            1: "仅本人数据权限",
            2: "本部门及以下数据权限",
            3: "全部数据权限",
        }

        # 处理数据
        data = role_list.copy()
        for item in data:
            item["status"] = "启用" if item.get("status") == 0 else "停用"
            item["data_scope"] = data_scope_map.get(item.get("data_scope", 1), "")

        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping_dict)
