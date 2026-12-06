"""绩效业务 · 编制人授权服务。

模型：一个部门 × 一个编辑人 × 一个模块 × 一个周期 = 一行 `biz_editor_auth`；
撤销用 `status=1` 表示（不物理删除），重新授权时自动恢复启用。
旧数据的 `target_setting` 模块码通过 `constants.LEGACY_MODULE_ALIAS` 归一到 `contract`。
"""

from collections.abc import Sequence

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import ALL_EDITOR_MODULES, LEGACY_MODULE_ALIAS
from app.modules.perf.org.model import EditorAuthModel
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .editor_auth_schema import (
    EditorAuthCreateResultSchema,
    EditorAuthCreateSchema,
    EditorAuthDeleteSchema,
    EditorAuthDeptOutSchema,
    EditorAuthPeriodOption,
    EditorAuthRowOutSchema,
    EditorAuthUserSchema,
)


class EditorAuthService:
    """编制人授权服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def get_list(
        self, dept_id: int | None = None, page_no: int = 1, page_size: int = 10
    ) -> PageResultSchema[EditorAuthDeptOutSchema]:
        """按部门聚合返回启用中的授权：`{dept_id, dept_name, modules: {module: [user...]}}`。

        分页单位是**部门分组**（一页 N 个部门），不是授权行；部门数很小，分组后再切片即可。
        """
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        if scope is not None and not scope:
            return PageResultSchema[EditorAuthDeptOutSchema](page_no=page_no, page_size=page_size, total=0, items=[])

        stmt = (
            select(
                EditorAuthModel.dept_id,
                DeptModel.name,
                EditorAuthModel.module,
                UserModel.id,
                UserModel.name,
                UserModel.username,
            )
            .join(DeptModel, DeptModel.id == EditorAuthModel.dept_id)
            .join(UserModel, UserModel.id == EditorAuthModel.user_id)
            .where(
                EditorAuthModel.status == 0,
                EditorAuthModel.period_id.is_(None),
                EditorAuthModel.is_deleted == False,  # noqa: E712
                DeptModel.is_deleted == False,  # noqa: E712
                UserModel.is_deleted == False,  # noqa: E712
            )
            .order_by(DeptModel.name.asc(), EditorAuthModel.module.asc(), UserModel.name.asc())
        )
        if dept_id is not None:
            stmt = stmt.where(EditorAuthModel.dept_id == dept_id)
        if scope is not None:
            stmt = stmt.where(EditorAuthModel.dept_id.in_(scope))

        grouped: dict[int, EditorAuthDeptOutSchema] = {}
        for row_dept_id, dept_name, module, user_id, user_name, username in (await self.db.execute(stmt)).all():
            group = grouped.get(row_dept_id)
            if group is None:
                group = EditorAuthDeptOutSchema(dept_id=row_dept_id, dept_name=dept_name, modules={})
                grouped[row_dept_id] = group
            group.modules.setdefault(module, []).append(EditorAuthUserSchema(id=user_id, name=user_name, username=username))
        groups = list(grouped.values())
        return PageResultSchema[EditorAuthDeptOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=len(groups),
            has_next=page_no * page_size < len(groups),
            items=groups[(page_no - 1) * page_size : page_no * page_size],
        )

    async def get_rows(
        self, dept_id: int | None = None, page_no: int = 1, page_size: int = 10
    ) -> PageResultSchema[EditorAuthRowOutSchema]:
        """管理页按授权行分页；每条记录按其模块与周期校验部门范围。"""
        approver = aliased(UserModel)
        statement = (
            select(
                EditorAuthModel.id,
                EditorAuthModel.dept_id,
                DeptModel.name.label("dept_name"),
                EditorAuthModel.user_id,
                UserModel.name.label("user_name"),
                EditorAuthModel.module,
                EditorAuthModel.period_id,
                PeriodModel.name.label("period_name"),
                EditorAuthModel.status,
                approver.name.label("granted_by_name"),
                EditorAuthModel.created_time,
            )
            .join(DeptModel, DeptModel.id == EditorAuthModel.dept_id)
            .join(UserModel, UserModel.id == EditorAuthModel.user_id)
            .outerjoin(PeriodModel, PeriodModel.id == EditorAuthModel.period_id)
            .outerjoin(approver, approver.id == EditorAuthModel.granted_by_id)
            .where(
                EditorAuthModel.status == 0,
                EditorAuthModel.is_deleted.is_(False),
                DeptModel.is_deleted.is_(False),
                UserModel.is_deleted.is_(False),
            )
        )
        if dept_id is not None:
            statement = statement.where(EditorAuthModel.dept_id == dept_id)
        if not has_admin_privilege(self.auth):
            scoped_records = []
            pairs = statement.with_only_columns(EditorAuthModel.period_id, EditorAuthModel.module).distinct()
            for period_id, module in await self.db.execute(pairs):
                scope = await resolve_scope_dept_ids(self.auth, self.db, module=module, period_id=period_id)
                if scope is not None and not scope:
                    continue
                condition = and_(EditorAuthModel.period_id == period_id, EditorAuthModel.module == module)
                if scope is not None:
                    condition = and_(condition, EditorAuthModel.dept_id.in_(scope))
                scoped_records.append(condition)
            if not scoped_records:
                return PageResultSchema[EditorAuthRowOutSchema](page_no=page_no, page_size=page_size, total=0, items=[])
            statement = statement.where(or_(*scoped_records))
        total = (await self.db.scalar(select(func.count()).select_from(statement.subquery()))) or 0
        statement = (
            statement.order_by(DeptModel.name, UserModel.name, EditorAuthModel.module, EditorAuthModel.id)
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(statement)).mappings()
        return PageResultSchema[EditorAuthRowOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[EditorAuthRowOutSchema.model_validate(row) for row in rows],
        )

    async def available_periods(self) -> list[EditorAuthPeriodOption]:
        rows = await self.db.execute(
            select(PeriodModel.id, PeriodModel.name)
            .where(PeriodModel.status == 0, PeriodModel.is_deleted.is_(False))
            .order_by(PeriodModel.is_current.desc(), PeriodModel.start_date.desc(), PeriodModel.id.desc())
        )
        return [EditorAuthPeriodOption(id=id, name=name) for id, name in rows]

    async def create(self, data: EditorAuthCreateSchema) -> EditorAuthCreateResultSchema:
        """展开授权，按部门串行化写入并跳过相同的有效记录。"""
        dept = await self._get_dept(data.dept_id)
        if data.period_id is not None:
            period = await self.db.scalar(
                select(PeriodModel.id)
                .where(PeriodModel.id == data.period_id, PeriodModel.status == 0, PeriodModel.is_deleted.is_(False))
                .with_for_update(read=True)
            )
            if period is None:
                raise CustomException(msg="考核周期不存在或已停用", code=RET.NOT_FOUND.code)
        modules = self._normalize_modules(data.modules)
        for module in modules:
            await self._assert_dept_in_scope(dept.id, module=module, period_id=data.period_id)
        users = await self._load_users(data.user_ids)

        existing_rows = (
            (
                await self.db.execute(
                    select(EditorAuthModel).where(
                        EditorAuthModel.dept_id == dept.id,
                        EditorAuthModel.user_id.in_([user.id for user in users]),
                        EditorAuthModel.module.in_(modules),
                        EditorAuthModel.period_id == data.period_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        existing = {(row.user_id, row.module): row for row in existing_rows}

        operator_id = self.auth.user.id
        result = EditorAuthCreateResultSchema()
        for user in users:
            for module in modules:
                row = existing.get((user.id, module))
                if row is None:
                    self.db.add(
                        EditorAuthModel(
                            dept_id=dept.id,
                            user_id=user.id,
                            module=module,
                            period_id=data.period_id,
                            granted_by_id=operator_id,
                            status=0,
                            created_id=operator_id,
                            updated_id=operator_id,
                        )
                    )
                    result.created += 1
                elif row.status != 0 or row.is_deleted:
                    # 已撤销过的授予：重新授权即恢复启用
                    row.status = 0
                    row.is_deleted = False
                    row.deleted_time = None
                    row.deleted_id = None
                    row.granted_by_id = operator_id
                    row.updated_id = operator_id
                    result.activated += 1
                else:
                    result.skipped += 1
        await self.db.flush()
        return result

    async def delete(self, data: EditorAuthDeleteSchema) -> None:
        """撤销指定授权，批量操作须先校验全部记录。"""
        statement = select(EditorAuthModel).where(EditorAuthModel.is_deleted.is_(False), EditorAuthModel.status == 0)
        ids = set(data.ids or ([data.id] if data.id is not None else []))
        if ids:
            statement = statement.where(EditorAuthModel.id.in_(ids))
        else:
            statement = statement.where(
                EditorAuthModel.dept_id == data.dept_id,
                EditorAuthModel.user_id == data.user_id,
                EditorAuthModel.module == self._normalize_module(data.module or ""),
                EditorAuthModel.period_id == data.period_id,
            )
        rows = (await self.db.scalars(statement.order_by(EditorAuthModel.id).with_for_update())).all()
        if len(rows) != (len(ids) or 1):
            raise CustomException(msg="授权不存在", code=RET.NOT_FOUND.code)
        for row in rows:
            await self._assert_dept_in_scope(row.dept_id, module=row.module, period_id=row.period_id)
        for row in rows:
            row.status = 1
            row.updated_id = self.auth.user.id
        await self.db.flush()

    async def _get_dept(self, dept_id: int) -> DeptModel:
        """加载部门，不存在返回 404。"""
        dept = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False)).with_for_update()
        )
        if dept is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
        return dept

    async def _load_users(self, user_ids: list[int]) -> Sequence[UserModel]:
        """加载编辑人并校验存在性。"""
        unique_ids = sorted(set(user_ids))
        users = (
            (await self.db.execute(select(UserModel).where(UserModel.id.in_(unique_ids), UserModel.is_deleted == False)))  # noqa: E712
            .scalars()
            .all()
        )
        missing = sorted(set(unique_ids) - {user.id for user in users})
        if missing:
            raise CustomException(msg=f"用户不存在: {missing}")
        return users

    async def _assert_dept_in_scope(self, dept_id: int, *, module: str, period_id: int | None) -> None:
        """校验部门在当前模块、周期的业务数据范围内。"""
        scope = await resolve_scope_dept_ids(self.auth, self.db, module=module, period_id=period_id)
        if scope is not None and dept_id not in scope:
            raise CustomException(msg="无权访问该数据", code=RET.FORBIDDEN.code)

    @classmethod
    def _normalize_modules(cls, modules: list[str]) -> list[str]:
        """归一模块码并去重（`target_setting` → `contract`）。"""
        return list(dict.fromkeys(cls._normalize_module(module) for module in modules))

    @staticmethod
    def _normalize_module(module: str) -> str:
        """归一单个模块码，非法值直接拒绝。"""
        code = LEGACY_MODULE_ALIAS.get(module, module)
        if code not in ALL_EDITOR_MODULES:
            raise CustomException(msg=f"不支持的模块编码: {module}")
        return code
