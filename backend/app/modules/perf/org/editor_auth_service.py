"""绩效业务 · 编制人授权服务。

模型：一个部门 × 一个编辑人 × 一个模块 = 一行 `biz_editor_auth`；
撤销用 `status=1` 表示（不物理删除），重新授权时自动恢复启用。
旧数据的 `target_setting` 模块码通过 `constants.LEGACY_MODULE_ALIAS` 归一到 `contract`。
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import ALL_EDITOR_MODULES, LEGACY_MODULE_ALIAS
from app.modules.perf.org.model import EditorAuthModel
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .editor_auth_schema import (
    EditorAuthCreateResultSchema,
    EditorAuthCreateSchema,
    EditorAuthDeleteSchema,
    EditorAuthDeptOutSchema,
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

    async def create(self, data: EditorAuthCreateSchema) -> EditorAuthCreateResultSchema:
        """把 `{dept_id, user_ids, modules}` 展开成行；已启用的 (dept, user, module) 幂等跳过。"""
        dept = await self._get_dept(data.dept_id)
        await self._assert_dept_in_scope(dept.id)
        modules = self._normalize_modules(data.modules)
        users = await self._load_users(data.user_ids)

        existing_rows = (
            (
                await self.db.execute(
                    select(EditorAuthModel).where(
                        EditorAuthModel.dept_id == dept.id,
                        EditorAuthModel.user_id.in_([user.id for user in users]),
                        EditorAuthModel.module.in_(modules),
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
                    row.updated_id = operator_id
                    result.activated += 1
                else:
                    result.skipped += 1
        await self.db.flush()
        return result

    async def delete(self, data: EditorAuthDeleteSchema) -> None:
        """撤销授权：按记录ID或 (dept_id, user_id, module) 定位，置为停用。"""
        stmt = select(EditorAuthModel).where(EditorAuthModel.is_deleted == False)  # noqa: E712
        if data.id is not None:
            stmt = stmt.where(EditorAuthModel.id == data.id)
        else:
            stmt = stmt.where(
                EditorAuthModel.dept_id == data.dept_id,
                EditorAuthModel.user_id == data.user_id,
                EditorAuthModel.module == self._normalize_module(data.module or ""),
            )
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None or row.status != 0:
            raise CustomException(msg="授权不存在", code=RET.NOT_FOUND.code)
        await self._assert_dept_in_scope(row.dept_id)
        row.status = 1
        row.updated_id = self.auth.user.id
        await self.db.flush()

    async def _get_dept(self, dept_id: int) -> DeptModel:
        """加载部门，不存在返回 404。"""
        dept = (
            (await self.db.execute(select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted == False)))  # noqa: E712
            .scalars()
            .first()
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

    async def _assert_dept_in_scope(self, dept_id: int) -> None:
        """校验部门在当前业务数据范围内，越权统一返回 403。"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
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
