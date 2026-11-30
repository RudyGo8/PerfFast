from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, asc, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.common.enums import RET
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel, FeishuDeptModel
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel
from app.utils.common_util import get_child_id_map, get_child_recursion, traversal_to_tree

from .dept_schema import (
    DeptCreateSchema,
    DeptOutSchema,
    DeptQueryParam,
    DeptUpdateSchema,
)


class DeptService:
    """绩效部门管理服务

    在基座 `sys_dept` 之上叠加 `biz_dept_profile` 业务属性（部门类型、体系、负责人/甲方/BP、飞书部门映射），
    两张表的写入由 `db_getter` 的请求级事务保证同时生效。

    数据范围走 `resolve_scope_dept_ids`，不使用基座 `sys_role.data_scope`（语义与绩效业务不一致）。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def detail(self, id: int) -> DeptOutSchema:
        """查询部门详情"""
        # 先校验数据范围：超出范围的部门与不存在的部门对受限用户返回同一错误，避免泄露存在性
        await self._assert_visible(dept_id=id)
        return await self._to_out(dept_id=id)

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: DeptQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[DeptOutSchema]:
        """分页查询部门列表"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        stmt = self._base_stmt(search=search, scope=scope)

        total = await self.db.scalar(stmt.with_only_columns(func.count(DeptModel.id)).order_by(None)) or 0
        offset = (page_no - 1) * page_size
        rows = (await self.db.execute(stmt.order_by(*self._parse_order(order_by)).offset(offset).limit(page_size))).all()

        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=await self._rows_to_out(rows=rows),
        )

    async def tree(
        self,
        search: DeptQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        """查询部门树（含业务画像）"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        rows = (await self.db.execute(self._base_stmt(search=search, scope=scope).order_by(*self._parse_order(order_by)))).all()
        nodes = [item.model_dump() for item in await self._rows_to_out(rows=rows)]
        return traversal_to_tree(nodes)

    async def create(self, data: DeptCreateSchema) -> DeptOutSchema:
        """创建部门，同时写入业务画像"""
        await self._ensure_parent(parent_id=data.parent_id)
        await self._ensure_name_available(name=data.name, parent_id=data.parent_id)
        await self._ensure_code_available(code=data.code)
        head_name = await self._resolve_person_name(user_id=data.head_id, label="部门负责人")
        party_a_name = await self._resolve_person_name(user_id=data.party_a_id, label="甲方")
        bp_name = await self._resolve_person_name(user_id=data.bp_id, label="BP")
        await self._ensure_feishu_dept(feishu_dept_id=data.feishu_dept_id)

        user_id = self.auth.user.id
        dept = DeptModel(
            name=data.name,
            order=data.order,
            code=data.code,
            parent_id=data.parent_id,
            status=data.status,
            description=data.description,
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(dept)
        await self.db.flush()

        self.db.add(
            DeptProfileModel(
                dept_id=dept.id,
                dept_type=data.dept_type,
                system_name=data.system_name,
                head_id=data.head_id,
                head_name=head_name,
                party_a_id=data.party_a_id,
                party_a_name=party_a_name,
                bp_id=data.bp_id,
                bp_name=bp_name or None,
                feishu_dept_id=data.feishu_dept_id,
                created_id=user_id,
                updated_id=user_id,
            )
        )
        await self.db.flush()
        return await self._to_out(dept_id=dept.id)

    async def update(self, id: int, data: DeptUpdateSchema) -> DeptOutSchema:
        """修改部门及其业务画像"""
        dept = await self._get_dept(id=id, msg="更新失败，该部门不存在")
        await self._ensure_parent(parent_id=data.parent_id, self_id=id)
        await self._ensure_name_available(name=data.name, parent_id=data.parent_id, exclude_id=id)
        await self._ensure_code_available(code=data.code, exclude_id=id)
        head_name = await self._resolve_person_name(user_id=data.head_id, label="部门负责人")
        party_a_name = await self._resolve_person_name(user_id=data.party_a_id, label="甲方")
        bp_name = await self._resolve_person_name(user_id=data.bp_id, label="BP")
        await self._ensure_feishu_dept(feishu_dept_id=data.feishu_dept_id)

        user_id = self.auth.user.id
        dept.name = data.name
        dept.order = data.order
        dept.code = data.code
        dept.parent_id = data.parent_id
        dept.status = data.status
        dept.description = data.description
        dept.updated_id = user_id

        profile = await self.db.scalar(select(DeptProfileModel).where(DeptProfileModel.dept_id == id))
        if profile is None:
            profile = DeptProfileModel(dept_id=id, created_id=user_id, updated_id=user_id)
            self.db.add(profile)
        profile.dept_type = data.dept_type
        profile.system_name = data.system_name
        profile.head_id = data.head_id
        profile.head_name = head_name
        profile.party_a_id = data.party_a_id
        profile.party_a_name = party_a_name
        profile.bp_id = data.bp_id
        profile.bp_name = bp_name or None
        profile.feishu_dept_id = data.feishu_dept_id
        profile.is_deleted = False
        profile.deleted_time = None
        profile.deleted_id = None
        profile.updated_id = user_id

        await self.db.flush()
        return await self._to_out(dept_id=id)

    async def delete(self, ids: list[int]) -> None:
        """逻辑删除部门

        删除前置校验：存在子部门或关联用户时拒绝，避免产生孤儿节点与失效的用户部门归属。
        """
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")

        dept_ids = list(set(ids))
        exist_ids = (
            await self.db.scalars(select(DeptModel.id).where(DeptModel.id.in_(dept_ids), DeptModel.is_deleted == False))  # noqa: E712
        ).all()
        if len(exist_ids) != len(dept_ids):
            raise CustomException(msg="删除失败，部门不存在", code=RET.NOT_FOUND.code)

        child_count = await self.db.scalar(
            select(func.count(DeptModel.id)).where(DeptModel.parent_id.in_(dept_ids), DeptModel.is_deleted == False)  # noqa: E712
        )
        if child_count:
            raise CustomException(msg="删除失败，存在子部门，请先删除或移动子部门")

        user_count = await self.db.scalar(
            select(func.count(UserModel.id)).where(UserModel.dept_id.in_(dept_ids), UserModel.is_deleted == False)  # noqa: E712
        )
        if user_count:
            raise CustomException(msg="删除失败，部门下存在关联用户，请先调整用户所属部门")

        now = datetime.now(UTC)
        deleted_id = self.auth.user.id
        await self.db.execute(update(DeptModel).where(DeptModel.id.in_(dept_ids)).values(is_deleted=True, deleted_time=now, deleted_id=deleted_id))
        await self.db.execute(
            update(DeptProfileModel)
            .where(DeptProfileModel.dept_id.in_(dept_ids), DeptProfileModel.is_deleted == False)  # noqa: E712
            .values(is_deleted=True, deleted_time=now, deleted_id=deleted_id)
        )
        await self.db.flush()

    async def set_available(self, data: BatchSetAvailable) -> None:
        """批量启停部门（仅更新选中节点，不级联子部门）"""
        dept_ids = list(set(data.ids))
        if not dept_ids:
            raise CustomException(msg="批量修改失败，请选择部门")

        exist_ids = (
            await self.db.scalars(select(DeptModel.id).where(DeptModel.id.in_(dept_ids), DeptModel.is_deleted == False))  # noqa: E712
        ).all()
        if len(exist_ids) != len(dept_ids):
            raise CustomException(msg="批量修改失败，部门不存在", code=RET.NOT_FOUND.code)

        await self.db.execute(
            update(DeptModel)
            .where(DeptModel.id.in_(dept_ids), DeptModel.is_deleted == False)  # noqa: E712
            .values(status=data.status, updated_id=self.auth.user.id)
        )
        await self.db.flush()

    # ── 内部方法 ──────────────────────────────────────────────────────

    async def _assert_visible(self, dept_id: int) -> None:
        """校验部门在当前用户数据范围内，无权限与不存在返回同一提示"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        if scope is not None and dept_id not in scope:
            raise CustomException(msg="无权访问该部门", code=RET.FORBIDDEN.code)

    async def _get_dept(self, id: int, msg: str = "该部门不存在") -> DeptModel:
        """按 ID 取未删除的部门，不存在抛 404"""
        dept = await self.db.scalar(select(DeptModel).where(DeptModel.id == id, DeptModel.is_deleted == False))  # noqa: E712
        if dept is None:
            raise CustomException(msg=msg, code=RET.NOT_FOUND.code)
        return dept

    async def _parent_name_map(self, depts: list[DeptModel]) -> dict[int, str]:
        """批量取父部门名称，供列表/树回显"""
        parent_ids = {dept.parent_id for dept in depts if dept.parent_id}
        if not parent_ids:
            return {}
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(parent_ids), DeptModel.is_deleted == False)  # noqa: E712
            )
        ).all()
        return {row.id: row.name for row in rows}

    async def _rows_to_out(self, rows: list[Any]) -> list[DeptOutSchema]:
        """把 (`sys_dept`, `biz_dept_profile`) 行批量组装为响应对象"""
        depts = [dept for dept, _ in rows]
        parent_names = await self._parent_name_map(depts=depts)
        return [
            DeptOutSchema.from_models(
                dept=dept,
                profile=profile,
                parent_name=parent_names.get(dept.parent_id) if dept.parent_id else None,
            )
            for dept, profile in rows
        ]

    async def _to_out(self, dept_id: int) -> DeptOutSchema:
        """按 ID 组装单个部门响应对象（不做数据范围校验）"""
        row = (await self.db.execute(self._base_stmt(search=None, scope=None).where(DeptModel.id == dept_id))).first()
        if row is None:
            raise CustomException(msg="该部门不存在", code=RET.NOT_FOUND.code)
        return (await self._rows_to_out(rows=[row]))[0]

    def _base_stmt(self, search: DeptQueryParam | None, scope: list[int] | None) -> Any:
        """构造部门与业务画像的左连接查询，并套用查询条件与数据范围"""
        stmt = (
            select(DeptModel, DeptProfileModel)
            .outerjoin(
                DeptProfileModel,
                and_(DeptProfileModel.dept_id == DeptModel.id, DeptProfileModel.is_deleted == False),  # noqa: E712
            )
            .options(joinedload(DeptModel.created_by), joinedload(DeptModel.updated_by))
            .where(DeptModel.is_deleted == False, *self._search_conditions(search=search))  # noqa: E712
        )
        if scope is not None:
            stmt = stmt.where(DeptModel.id.in_(scope))
        return stmt

    @staticmethod
    def _search_conditions(search: DeptQueryParam | None) -> list[Any]:
        """查询参数转 WHERE 条件"""
        if search is None:
            return []

        conditions: list[Any] = []
        if search.name:
            conditions.append(DeptModel.name.like(f"%{search.name.strip()}%"))
        if search.status is not None:
            conditions.append(DeptModel.status == search.status)
        if search.dept_type:
            conditions.append(DeptProfileModel.dept_type == search.dept_type)
        if search.system_name:
            conditions.append(DeptProfileModel.system_name == search.system_name)
        if search.parent_id is not None:
            conditions.append(DeptModel.parent_id == search.parent_id)
        return conditions

    @staticmethod
    def _parse_order(order_by: list[dict[str, str]] | None) -> list[Any]:
        """解析排序参数；仅接受 `sys_dept` 列，非法字段忽略，兜底按显示顺序+ID 升序"""
        columns: list[Any] = []
        for item in order_by or []:
            for field, direction in item.items():
                if field not in DeptModel.__table__.columns:
                    continue
                column = getattr(DeptModel, field)
                columns.append(desc(column) if str(direction).lower() == "desc" else asc(column))
        if not columns:
            return [DeptModel.order.asc(), DeptModel.id.asc()]
        # 追加主键作为稳定排序，避免同序值在分页/树中顺序漂移
        return [*columns, DeptModel.id.asc()]

    async def _ensure_parent(self, parent_id: int | None, self_id: int | None = None) -> None:
        """校验父部门存在，且不会形成自引用或环"""
        if parent_id is None:
            return

        parent = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == parent_id, DeptModel.is_deleted == False)  # noqa: E712
        )
        if parent is None:
            raise CustomException(msg="父部门不存在")
        if self_id is None:
            return
        if parent_id == self_id:
            raise CustomException(msg="上级部门不能是当前部门自身")

        # 用全量父子关系判断新父级是否落在当前部门的后代集合中，避免树出现环
        depts = (await self.db.scalars(select(DeptModel).where(DeptModel.is_deleted == False))).all()  # noqa: E712
        if parent_id in get_child_recursion(id=self_id, id_map=get_child_id_map(model_list=depts)):
            raise CustomException(msg="上级部门不能是当前部门的下级")

    async def _ensure_name_available(self, name: str, parent_id: int | None, exclude_id: int | None = None) -> None:
        """校验同一父级下部门名不重复

        旧系统按 `dept_name + status` 全局查重，会产生「不同父级不能同名」的误判；
        新系统按父级查重，只有在同一层级下才拒绝重名。
        """
        conditions = [DeptModel.name == name, DeptModel.is_deleted == False]  # noqa: E712
        conditions.append(DeptModel.parent_id.is_(None) if parent_id is None else DeptModel.parent_id == parent_id)
        if exclude_id is not None:
            conditions.append(DeptModel.id != exclude_id)

        exist_id = await self.db.scalar(select(DeptModel.id).where(*conditions).limit(1))
        if exist_id is not None:
            raise CustomException(msg="同一父级下已存在同名部门")

    async def _ensure_code_available(self, code: str, exclude_id: int | None = None) -> None:
        """校验部门编码全局唯一

        `sys_dept.code` 的唯一约束不区分软删除，这里同样不按 `is_deleted` 过滤，
        避免提交到数据库时才暴露唯一键冲突。
        """
        conditions = [DeptModel.code == code]
        if exclude_id is not None:
            conditions.append(DeptModel.id != exclude_id)

        exist_id = await self.db.scalar(select(DeptModel.id).where(*conditions).limit(1))
        if exist_id is not None:
            raise CustomException(msg="部门编码已存在")

    async def _resolve_person_name(self, user_id: int | None, label: str) -> str:
        """按用户 ID 取姓名快照；未指定人员时返回空串"""
        if user_id is None:
            return ""

        user = await self.db.scalar(
            select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted == False)  # noqa: E712
        )
        if user is None:
            raise CustomException(msg=f"所选{label}不存在")
        return user.name

    async def _ensure_feishu_dept(self, feishu_dept_id: int | None) -> None:
        """校验飞书部门镜像存在（只读镜像，不允许写入不存在的映射）"""
        if feishu_dept_id is None:
            return

        exist_id = await self.db.scalar(
            select(FeishuDeptModel.id).where(
                FeishuDeptModel.id == feishu_dept_id,
                FeishuDeptModel.is_deleted == False,  # noqa: E712
            )
        )
        if exist_id is None:
            raise CustomException(msg="所选飞书部门不存在")
