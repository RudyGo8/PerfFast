"""绩效业务 · 编辑者授权服务。

落库模型：一个部门 × 一个辅助编辑者 × 一个模块 × 一个周期 = 一行 `biz_editor_auth`；
页面按「部门 × 辅助编辑者 × 周期」聚合成一条授权（`_group_rows`）。状态 0 生效 / 1 手动停用 /
2 调岗或离职自动失效，既有权限判断只认 0，后两者一律按无权限处理。

安全底线：
- 授权人仅可授出本人已有权限：自定义权限范围必须是授权人可编辑指标类型的子集；
  「同被考核人编辑权限」在授权人没有任何可编辑权限时同样拒绝；
- 辅助编辑者只拿到编辑权，审批与签约资格仍由各业务模块按角色校验，本模块不授予；
- 辅助编辑者账号停用或离职后，授权在下次读取时自动失效并留痕。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    ALL_EDITOR_MODULES,
    AUDIT_MODULE_PERMISSION,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_UPDATE,
    AUTH_MODE_CUSTOM,
    AUTH_MODE_INHERIT,
    AUTH_STATUS_ACTIVE,
    AUTH_STATUS_DISABLED,
    AUTH_STATUS_REVOKED,
    INDEX_TYPE_BUSINESS,
    INDEX_TYPE_FINANCE,
    INDEX_TYPE_STRATEGY,
    INDEX_TYPE_TEAM,
    LEGACY_MODULE_ALIAS,
)
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids, writable_index_types
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .editor_auth_schema import (
    EditorAuthCheckOutSchema,
    EditorAuthCreateResultSchema,
    EditorAuthCreateSchema,
    EditorAuthGrantOutSchema,
    EditorAuthHistoryOutSchema,
    EditorAuthOptionsOutSchema,
    EditorAuthPeriodOption,
    EditorAuthStatsOutSchema,
    EditorAuthStatusSchema,
    EditorAuthUpdateSchema,
)

TARGET_TYPE_EDITOR_AUTH = "editor_auth"
SYSTEM_OPERATOR_NAME = "系统组织同步"
PERM_OPTIONS = (INDEX_TYPE_BUSINESS, INDEX_TYPE_STRATEGY, INDEX_TYPE_FINANCE, INDEX_TYPE_TEAM)
STATUS_LABELS = {0: "生效", 1: "停用", 2: "调岗/离职自动失效"}


def _snapshot(row: EditorAuthModel) -> dict:
    """行级快照（审计 before/after 用）。"""
    return {
        "dept_id": row.dept_id,
        "user_id": row.user_id,
        "module": row.module,
        "period_id": row.period_id,
        "mode": row.mode,
        "custom_perms": list(row.custom_perms or []),
        "status": row.status,
    }


def _group_rows(rows: Sequence) -> list[EditorAuthGrantOutSchema]:
    """把授权行按「部门 × 辅助编辑者 × 周期 × 状态」聚合成页面展示的一条授权。"""
    groups: dict[tuple, EditorAuthGrantOutSchema] = {}
    for row, dept_name, head_name, user_name, username, period_name, granted_by_name in rows:
        key = (row.dept_id, row.user_id, row.period_id, row.status)
        grant = groups.get(key)
        if grant is None:
            grant = EditorAuthGrantOutSchema(
                ids=[],
                dept_id=row.dept_id,
                dept_name=dept_name or "",
                assessed_name=head_name,
                user_id=row.user_id,
                user_name=user_name or "",
                username=username or "",
                period_id=row.period_id,
                period_name=period_name,
                modules=[],
                mode=row.mode,
                custom_perms=list(row.custom_perms or []),
                status=row.status,
                granted_by_name=granted_by_name,
                updated_time=row.updated_time,
            )
            groups[key] = grant
        grant.ids.append(row.id)
        if row.module not in grant.modules:
            grant.modules.append(row.module)
    return list(groups.values())


class EditorAuthService:
    """编辑者授权服务：列表、统计、新增、编辑、状态切换、留痕与自动失效。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def get_grants(
        self,
        dept_id: int | None = None,
        module: str | None = None,
        mode: str | None = None,
        status: int | None = None,
        keyword: str | None = None,
        page_no: int = 1,
        page_size: int = 10,
    ) -> PageResultSchema[EditorAuthGrantOutSchema]:
        """授权列表（分页单位是一条聚合授权）。"""
        await self._auto_revoke()
        groups = _group_rows(await self._load_rows(dept_id))
        if module:
            groups = [grant for grant in groups if module in grant.modules]
        if mode:
            groups = [grant for grant in groups if grant.mode == mode]
        if status is not None:
            groups = [grant for grant in groups if grant.status == status]
        if keyword:
            needle = keyword.strip().lower()
            groups = [
                grant
                for grant in groups
                if needle in f"{grant.dept_name} {grant.assessed_name or ''} {grant.user_name} {grant.username}".lower()
            ]
        return PageResultSchema[EditorAuthGrantOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=len(groups),
            has_next=page_no * page_size < len(groups),
            items=groups[(page_no - 1) * page_size : page_no * page_size],
        )

    async def stats(self) -> EditorAuthStatsOutSchema:
        """统计卡片：按当前身份可见范围统计，不随列表筛选变化。"""
        await self._auto_revoke()
        groups = _group_rows(await self._load_rows())
        active = [grant for grant in groups if grant.status == AUTH_STATUS_ACTIVE]
        return EditorAuthStatsOutSchema(
            active=len(active),
            assistants=len({grant.user_id for grant in active}),
            disabled=sum(1 for grant in groups if grant.status == AUTH_STATUS_DISABLED),
            revoked=sum(1 for grant in groups if grant.status == AUTH_STATUS_REVOKED),
        )

    async def options(self) -> EditorAuthOptionsOutSchema:
        """授权弹窗的可选项：全部权限类型 + 授权人本人可转授的范围。"""
        own = await self._own_perms()
        return EditorAuthOptionsOutSchema(
            perm_options=list(PERM_OPTIONS),
            own_perms=list(PERM_OPTIONS) if own is None else [perm for perm in PERM_OPTIONS if perm in own],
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
        await self._ensure_period(data.period_id)
        modules = self._normalize_modules(data.modules)
        for module in modules:
            await self._assert_dept_in_scope(dept.id, module=module, period_id=data.period_id)
        users = await self._load_users(data.user_ids)
        perms = await self._normalize_perms(data.mode, data.custom_perms)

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
                    row = EditorAuthModel(
                        dept_id=dept.id,
                        user_id=user.id,
                        module=module,
                        period_id=data.period_id,
                        mode=data.mode,
                        custom_perms=perms,
                        granted_by_id=operator_id,
                        status=AUTH_STATUS_ACTIVE,
                        created_id=operator_id,
                        updated_id=operator_id,
                    )
                    self.db.add(row)
                    await self.db.flush()
                    await self._audit(
                        row,
                        AUDIT_TYPE_CREATE,
                        f"创建授权：{dept.name} - {user.name}（{module}）",
                        before=None,
                        target_name=f"{dept.name} - {user.name}",
                    )
                    result.created += 1
                elif row.status != AUTH_STATUS_ACTIVE or row.is_deleted:
                    # 已停用/失效过的授予：重新授权即恢复启用
                    before = _snapshot(row)
                    row.status = AUTH_STATUS_ACTIVE
                    row.is_deleted = False
                    row.deleted_time = None
                    row.deleted_id = None
                    row.mode = data.mode
                    row.custom_perms = perms
                    row.granted_by_id = operator_id
                    row.updated_id = operator_id
                    await self._audit(
                        row,
                        AUDIT_TYPE_UPDATE,
                        f"重新启用授权：{dept.name} - {user.name}（{module}）",
                        before=before,
                        target_name=f"{dept.name} - {user.name}",
                    )
                    result.activated += 1
                else:
                    result.skipped += 1
        await self.db.flush()
        return result

    async def update(self, data: EditorAuthUpdateSchema) -> EditorAuthGrantOutSchema:
        """编辑授权：整体替换该辅助编辑者在该部门、周期的模块集合、授权方式与状态。"""
        dept = await self._get_dept(data.dept_id)
        user = await self._get_user(data.user_id)
        await self._ensure_period(data.period_id)
        modules = self._normalize_modules(data.modules)
        for module in modules:
            await self._assert_dept_in_scope(dept.id, module=module, period_id=data.period_id)
        perms = await self._normalize_perms(data.mode, data.custom_perms)

        rows = (
            await self.db.scalars(
                select(EditorAuthModel)
                .where(
                    EditorAuthModel.dept_id == dept.id,
                    EditorAuthModel.user_id == user.id,
                    EditorAuthModel.period_id == data.period_id,
                    EditorAuthModel.is_deleted.is_(False),
                )
                .order_by(EditorAuthModel.id)
                .with_for_update()
            )
        ).all()
        by_module = {row.module: row for row in rows}
        operator_id = self.auth.user.id

        for module in modules:
            row = by_module.get(module)
            if row is None:
                row = EditorAuthModel(
                    dept_id=dept.id,
                    user_id=user.id,
                    module=module,
                    period_id=data.period_id,
                    mode=data.mode,
                    custom_perms=perms,
                    granted_by_id=operator_id,
                    status=data.status,
                    created_id=operator_id,
                    updated_id=operator_id,
                )
                self.db.add(row)
                await self.db.flush()
                await self._audit(
                    row,
                    AUDIT_TYPE_CREATE,
                    f"新增授权模块：{dept.name} - {user.name}（{module}）",
                    before=None,
                    target_name=f"{dept.name} - {user.name}",
                )
                continue
            before = _snapshot(row)
            row.status = data.status
            row.mode = data.mode
            row.custom_perms = perms
            row.updated_id = operator_id
            if _snapshot(row) != before:
                await self._audit(
                    row,
                    AUDIT_TYPE_UPDATE,
                    f"更新授权：{dept.name} - {user.name}（{module}）",
                    before=before,
                    target_name=f"{dept.name} - {user.name}",
                )
        for row in rows:
            if row.module not in modules and row.status == AUTH_STATUS_ACTIVE:
                before = _snapshot(row)
                row.status = AUTH_STATUS_DISABLED
                row.updated_id = operator_id
                await self._audit(
                    row,
                    AUDIT_TYPE_UPDATE,
                    f"移除授权模块：{dept.name} - {user.name}（{row.module}）",
                    before=before,
                    target_name=f"{dept.name} - {user.name}",
                )
        await self.db.flush()

        grants = [
            grant
            for grant in _group_rows(await self._load_rows(dept.id))
            if grant.user_id == user.id and grant.period_id == data.period_id
        ]
        return next((grant for grant in grants if grant.status == data.status), grants[0])

    async def set_status(self, data: EditorAuthStatusSchema) -> int:
        """批量切换授权状态（停用 / 重新启用 / 调岗失效），逐条留痕。"""
        ids = sorted(set(data.ids))
        rows = (
            await self.db.scalars(
                select(EditorAuthModel)
                .where(EditorAuthModel.id.in_(ids), EditorAuthModel.is_deleted.is_(False))
                .order_by(EditorAuthModel.id)
                .with_for_update()
            )
        ).all()
        if len(rows) != len(ids):
            raise CustomException(msg="授权不存在", code=RET.NOT_FOUND.code)
        for row in rows:
            await self._assert_dept_in_scope(row.dept_id, module=row.module, period_id=row.period_id)
        for row in rows:
            before = _snapshot(row)
            previous = row.status
            row.status = data.status
            row.updated_id = self.auth.user.id
            summary = f"授权状态：{STATUS_LABELS.get(previous, previous)} → {STATUS_LABELS.get(data.status, data.status)}"
            if data.reason:
                summary += f"（{data.reason}）"
            await self._audit(row, AUDIT_TYPE_UPDATE, summary, before=before)
        await self.db.flush()
        return len(rows)

    async def history(self, dept_id: int, user_id: int, period_id: int | None) -> list[EditorAuthHistoryOutSchema]:
        """某条授权（部门 × 辅助编辑者 × 周期）的变更与失效留痕。"""
        await self._assert_dept_in_scope(dept_id, module=None, period_id=period_id)
        ids = (
            await self.db.scalars(
                select(EditorAuthModel.id).where(
                    EditorAuthModel.dept_id == dept_id,
                    EditorAuthModel.user_id == user_id,
                    EditorAuthModel.period_id == period_id,
                )
            )
        ).all()
        if not ids:
            return []
        logs = (
            await self.db.scalars(
                select(AuditLogModel)
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_PERMISSION,
                    AuditLogModel.target_type == TARGET_TYPE_EDITOR_AUTH,
                    AuditLogModel.target_id.in_([str(row_id) for row_id in ids]),
                )
                .order_by(AuditLogModel.id.desc())
            )
        ).all()
        return [
            EditorAuthHistoryOutSchema(
                id=log.id,
                operation_type=log.operation_type,
                operator_name=log.operator_name or "",
                operated_at=log.operated_time,
                summary=log.change_summary,
            )
            for log in logs
        ]

    async def check_invalid(self) -> EditorAuthCheckOutSchema:
        """调岗/离职校验：辅助编辑者账号停用或离职的授权立即失效。"""
        return EditorAuthCheckOutSchema(revoked=await self._auto_revoke())

    # ── 内部方法 ──────────────────────────────────────────────────────

    async def _load_rows(self, dept_id: int | None = None) -> list:
        """授权行 + 展示所需名称；非管理员按「周期 + 模块」解析出的部门范围过滤。"""
        approver = aliased(UserModel)
        statement = (
            select(
                EditorAuthModel,
                DeptModel.name,
                DeptProfileModel.head_name,
                UserModel.name,
                UserModel.username,
                PeriodModel.name,
                approver.name,
            )
            .join(DeptModel, DeptModel.id == EditorAuthModel.dept_id)
            .join(UserModel, UserModel.id == EditorAuthModel.user_id)
            .outerjoin(DeptProfileModel, DeptProfileModel.dept_id == EditorAuthModel.dept_id)
            .outerjoin(PeriodModel, PeriodModel.id == EditorAuthModel.period_id)
            .outerjoin(approver, approver.id == EditorAuthModel.granted_by_id)
            .where(EditorAuthModel.is_deleted.is_(False), DeptModel.is_deleted.is_(False))
            .order_by(DeptModel.name, UserModel.name, EditorAuthModel.module, EditorAuthModel.id)
        )
        if dept_id is not None:
            statement = statement.where(EditorAuthModel.dept_id == dept_id)
        if not has_admin_privilege(self.auth):
            pairs = (
                statement.with_only_columns(EditorAuthModel.period_id, EditorAuthModel.module)
                .order_by(None)
                .distinct()
            )
            scoped_records = []
            for period_id, module in (await self.db.execute(pairs)).all():
                scope = await resolve_scope_dept_ids(self.auth, self.db, module=module, period_id=period_id)
                if scope is not None and not scope:
                    continue
                condition = and_(EditorAuthModel.period_id == period_id, EditorAuthModel.module == module)
                if scope is not None:
                    condition = and_(condition, EditorAuthModel.dept_id.in_(scope))
                scoped_records.append(condition)
            if not scoped_records:
                return []
            statement = statement.where(or_(*scoped_records))
        return list((await self.db.execute(statement)).all())

    async def _auto_revoke(self) -> int:
        """辅助编辑者账号已停用或离职：生效中的授权自动置为失效并留痕（幂等）。"""
        rows = (
            await self.db.execute(
                select(EditorAuthModel, DeptModel.name, UserModel.name)
                .join(UserModel, UserModel.id == EditorAuthModel.user_id)
                .join(DeptModel, DeptModel.id == EditorAuthModel.dept_id)
                .where(
                    EditorAuthModel.status == AUTH_STATUS_ACTIVE,
                    EditorAuthModel.is_deleted.is_(False),
                    or_(UserModel.status != 0, UserModel.is_deleted.is_(True)),
                )
                .with_for_update()
            )
        ).all()
        for row, dept_name, user_name in rows:
            before = _snapshot(row)
            row.status = AUTH_STATUS_REVOKED
            row.updated_id = None
            await record_audit_log(
                self.db,
                operator_id=None,
                operator_name=SYSTEM_OPERATOR_NAME,
                operation_module=AUDIT_MODULE_PERMISSION,
                operation_type=AUDIT_TYPE_UPDATE,
                target_type=TARGET_TYPE_EDITOR_AUTH,
                target_id=row.id,
                target_name=f"{dept_name} - {user_name}",
                change_summary=f"检测到辅助编辑者 {user_name} 已停用或离职，系统自动失效授权。",
                before_data=before,
                after_data=_snapshot(row),
            )
        if rows:
            await self.db.flush()
        return len(rows)

    async def _audit(
        self, row: EditorAuthModel, operation_type: str, summary: str, *, before: dict | None, target_name: str = ""
    ) -> None:
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_PERMISSION,
            operation_type=operation_type,
            target_type=TARGET_TYPE_EDITOR_AUTH,
            target_id=row.id,
            target_name=target_name or f"{row.dept_id}-{row.user_id}",
            change_summary=summary,
            before_data=before,
            after_data=_snapshot(row),
        )

    async def _own_perms(self) -> frozenset[str] | None:
        """授权人本人可转授的权限范围；`None` 表示不限。"""
        if has_admin_privilege(self.auth):
            return None
        own = writable_index_types(await get_user_role_codes(self.auth, self.db))
        return None if own is None else frozenset(perm for perm in PERM_OPTIONS if perm in own)

    async def _normalize_perms(self, mode: str, custom_perms: list[str]) -> list[str]:
        """校验授权方式与权限范围：自定义范围必须是授权人已有权限的子集。"""
        own = await self._own_perms()
        if own is not None and not own:
            raise CustomException(msg="当前身份没有可转授的编辑权限", code=RET.FORBIDDEN.code)
        if mode == AUTH_MODE_INHERIT:
            return []
        if mode != AUTH_MODE_CUSTOM:
            raise CustomException(msg=f"不支持的授权方式：{mode}", code=RET.PARAMERR.code)
        if not custom_perms:
            raise CustomException(msg="自定义权限模式下请至少勾选 1 项可编辑权限", code=RET.PARAMERR.code)
        unknown = [perm for perm in custom_perms if perm not in PERM_OPTIONS]
        if unknown:
            raise CustomException(msg=f"不支持的权限类型：{unknown}", code=RET.PARAMERR.code)
        if own is not None and not set(custom_perms) <= own:
            raise CustomException(msg="超出当前授权人已有权限，禁止转授", code=RET.FORBIDDEN.code)
        return list(dict.fromkeys(custom_perms))

    async def _get_dept(self, dept_id: int) -> DeptModel:
        """加载部门，不存在返回 404。"""
        dept = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False)).with_for_update()
        )
        if dept is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
        return dept

    async def _get_user(self, user_id: int) -> UserModel:
        """加载辅助编辑者，要求是在职有效账号。"""
        user = await self.db.scalar(
            select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted.is_(False), UserModel.status == 0)
        )
        if user is None:
            raise CustomException(msg="所选辅助编辑者不存在或已停用", code=RET.NOT_FOUND.code)
        return user

    async def _load_users(self, user_ids: list[int]) -> Sequence[UserModel]:
        """加载辅助编辑者并校验存在性。"""
        unique_ids = sorted(set(user_ids))
        users = (
            (
                await self.db.execute(
                    select(UserModel).where(
                        UserModel.id.in_(unique_ids), UserModel.is_deleted.is_(False), UserModel.status == 0
                    )
                )
            )
            .scalars()
            .all()
        )
        missing = sorted(set(unique_ids) - {user.id for user in users})
        if missing:
            raise CustomException(msg=f"辅助编辑者不存在或已停用: {missing}", code=RET.NOT_FOUND.code)
        return users

    async def _ensure_period(self, period_id: int | None) -> None:
        """指定周期时校验周期存在且启用。"""
        if period_id is None:
            return
        period = await self.db.scalar(
            select(PeriodModel.id)
            .where(PeriodModel.id == period_id, PeriodModel.status == 0, PeriodModel.is_deleted.is_(False))
            .with_for_update(read=True)
        )
        if period is None:
            raise CustomException(msg="考核周期不存在或已停用", code=RET.NOT_FOUND.code)

    async def _assert_dept_in_scope(self, dept_id: int, *, module: str | None, period_id: int | None) -> None:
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
