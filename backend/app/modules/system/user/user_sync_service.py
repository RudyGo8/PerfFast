"""人员主数据同步服务（数仓 → sys_user）。

设计要点：
- 数仓只负责提供人员主数据快照；飞书负责登录认证；本地保存账号、角色与权限。
- 身份主键为 `(feishu_tenant_key, feishu_user_id)`，`feishu_open_id` 为应用级缓存，由登录自愈。
- 同步默认预演（dry_run=True），真实写入由 CLI / 定时任务显式触发；
  `USER_SYNC_ENABLED` 默认关闭，新员工自动建号默认关闭且受显式范围限制。
- 数仓没有可靠增量更新时间字段，增量同步同样读取全量快照做差异计算，且绝不因快照缺少记录而停用账号。
"""

from __future__ import annotations

import secrets
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.role.service import SYSTEM_ADMIN_ROLE_CODES
from app.utils.password_util import PwdUtil

from .model import UserModel, UserSyncLogModel
from .user_sync_source import (
    MySqlWarehouseSource,
    WarehouseDepartment,
    WarehouseSource,
    WarehouseUser,
    fetch_with_retry,
)

BATCH_SIZE = 200
ISSUE_LIMIT = 200
USER_SYNC_LOCK_KEY = "perffast:user_sync:lock"
USER_SYNC_LOCK_TTL = 900


def resolve_sync_tenant_key(explicit: str | None = None) -> str:
    """解析数仓人员归属的飞书租户标识：显式配置优先，其次唯一可信租户。"""
    raw = (explicit or settings.USER_SYNC_TENANT_KEY or "").strip()
    if raw:
        return raw
    whitelist = sorted({str(item).strip() for item in settings.FEISHU_TENANT_WHITELIST if str(item).strip()})
    if len(whitelist) == 1:
        return whitelist[0]
    if not whitelist:
        raise CustomException(msg="人员同步未配置飞书租户标识（USER_SYNC_TENANT_KEY / FEISHU_TENANT_WHITELIST）")
    raise CustomException(msg="存在多个可信租户，请显式配置 USER_SYNC_TENANT_KEY")


@dataclass
class SyncReport:
    """一次同步任务的执行结果（同时用于审计落库与 CLI 输出）。"""

    task_no: str
    trigger: str
    mode: str
    dry_run: bool
    status: str = "success"
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None
    duration_ms: int = 0
    scanned_count: int = 0
    created_count: int = 0
    updated_count: int = 0
    unchanged_count: int = 0
    deactivated_count: int = 0
    skipped_count: int = 0
    conflict_count: int = 0
    failed_count: int = 0
    error: str | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)
    review_grants: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_no": self.task_no,
            "trigger": self.trigger,
            "mode": self.mode,
            "dry_run": self.dry_run,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "duration_ms": self.duration_ms,
            "scanned_count": self.scanned_count,
            "created_count": self.created_count,
            "updated_count": self.updated_count,
            "unchanged_count": self.unchanged_count,
            "deactivated_count": self.deactivated_count,
            "skipped_count": self.skipped_count,
            "conflict_count": self.conflict_count,
            "failed_count": self.failed_count,
            "error": self.error,
            "issues": self.issues,
            "review_grants": self.review_grants,
            "details": self.details,
        }


@dataclass
class _SyncPlan:
    creates: list[dict[str, Any]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    updated_count: int = 0
    deactivated_count: int = 0
    unchanged_count: int = 0
    skipped_count: int = 0
    conflict_count: int = 0
    skip_reasons: Counter = field(default_factory=Counter)
    issues: list[dict[str, Any]] = field(default_factory=list)
    review_grants: list[dict[str, Any]] = field(default_factory=list)
    dept_unresolved: int = 0


class UserSyncService:
    """人员主数据同步 Service（管理端 / CLI / Worker 的统一入口）。"""

    def __init__(
        self,
        source: WarehouseSource | None = None,
        *,
        session_factory: Callable[[], Any] | None = None,
        tenant_key: str | None = None,
    ) -> None:
        self.source = source or MySqlWarehouseSource()
        self._session_factory = session_factory or async_db_session
        self._tenant_key = tenant_key

    # ------------------------------------------------------------------ #
    # 对外入口
    # ------------------------------------------------------------------ #
    async def sync(
        self,
        *,
        mode: str = "incremental",
        employee_nos: list[str] | None = None,
        dry_run: bool = True,
        trigger: str = "manual",
    ) -> SyncReport:
        """执行一次同步。

        mode:
        - full：全量对账（读取全量快照，允许按显式离职状态停用）
        - incremental：增量差异（同样读取全量快照；不因缺少记录停用）
        - single / batch：按指定工号逐个/批量同步（需传 employee_nos）
        """
        if mode not in {"full", "incremental", "single", "batch"}:
            raise CustomException(msg=f"不支持的同步模式：{mode}")
        selected = [str(item).strip() for item in (employee_nos or []) if str(item).strip()]
        if mode == "single" and len(selected) != 1:
            raise CustomException(msg="单人同步必须且只能指定一个工号")
        if mode == "batch" and not selected:
            raise CustomException(msg="批量同步必须指定至少一个工号")

        started = datetime.now(UTC)
        report = SyncReport(
            task_no=f"US{started:%Y%m%d%H%M%S}{secrets.token_hex(3)}",
            trigger=trigger,
            mode=mode,
            dry_run=dry_run,
            started_at=started,
        )
        await self._start_log(report)
        try:
            report.status = await self._run(report, mode=mode, selected=selected)
        except CustomException as exc:
            report.status = "failed"
            report.error = exc.msg
            logger.warning("人员同步失败: task={} error={}", report.task_no, exc.msg)
        except Exception as exc:  # noqa: BLE001 - 后台任务必须收敛为失败记录，不吞掉日志
            report.status = "failed"
            report.error = "人员同步执行异常，请查看服务日志"
            logger.exception("人员同步执行异常: task={} error={}", report.task_no, type(exc).__name__)
        finally:
            report.finished_at = datetime.now(UTC)
            report.duration_ms = int((report.finished_at - started).total_seconds() * 1000)
            report.details = self._report_details(report)
            await self._finish_log(report)
        return report

    async def sync_single(self, employee_no: str, *, dry_run: bool = True, trigger: str = "manual") -> SyncReport:
        """单人同步便捷入口（供后续管理端「单人同步」按钮调用）。"""
        return await self.sync(mode="single", employee_nos=[employee_no], dry_run=dry_run, trigger=trigger)

    async def list_runs(self, limit: int = 20) -> list[UserSyncLogModel]:
        """最近同步批次（供后续管理端同步记录页调用）。"""
        async with self._session_factory() as db:
            return list(
                (await db.scalars(select(UserSyncLogModel).order_by(UserSyncLogModel.id.desc()).limit(max(1, min(limit, 200))))).all()
            )

    # ------------------------------------------------------------------ #
    # 主流程
    # ------------------------------------------------------------------ #
    async def _run(self, report: SyncReport, *, mode: str, selected: list[str]) -> str:
        tenant_key = self._resolve_tenant_key()
        scoped = mode in {"single", "batch"}
        users = await fetch_with_retry(self.source.fetch_users, selected if scoped else None)
        departments = await fetch_with_retry(self.source.fetch_departments)

        if mode in {"full", "incremental"} and not users:
            report.error = "数仓返回空人员数据，已阻止同步"
            return "blocked"

        async with self._session_factory() as db:
            local = await self._load_local_context(db, tenant_key=tenant_key, warehouse_users=users)
            dept_resolver = await build_dept_resolver(db, departments)

        plan = self._build_plan(
            report,
            mode=mode,
            selected=selected,
            tenant_key=tenant_key,
            warehouse_users=users,
            local=local,
            dept_resolver=dept_resolver,
        )

        # 数据保护：仅完整快照模式启用阈值保护；单人/批量是显式操作。
        if not scoped:
            managed_active = sum(1 for user in local.managed_users if user.employment_status == "active")
            ratio = max(0.0, float(settings.USER_SYNC_MAX_DEACTIVATE_RATIO))
            if managed_active and len(users) < managed_active * (1 - ratio):
                report.error = f"数仓人员数量异常下降（本次 {len(users)}，本地在职受管 {managed_active}），已阻止同步"
                return "blocked"
            if managed_active and plan.deactivated_count > managed_active * ratio:
                report.error = f"拟停用人数 {plan.deactivated_count} 超过保护阈值（在职受管 {managed_active} × {ratio}），已阻止同步"
                return "blocked"

        report.scanned_count = len(users) if scoped else max(len(users), len(local.managed_users) if mode == "full" else len(users))
        report.created_count = len(plan.creates)
        report.updated_count = plan.updated_count
        report.unchanged_count = plan.unchanged_count
        report.deactivated_count = plan.deactivated_count
        report.skipped_count = plan.skipped_count
        report.conflict_count = plan.conflict_count
        report.issues = plan.issues
        report.review_grants = plan.review_grants
        report.details = {"skip_reasons": dict(plan.skip_reasons), "dept_unresolved": plan.dept_unresolved}
        async with self._session_factory() as db:
            report.review_grants = await self._collect_review_grants(db, plan)

        if report.dry_run:
            return "success"

        await self._apply(report, plan, started_at=report.started_at)
        return report.status

    # ------------------------------------------------------------------ #
    # 数仓拉取与配置
    # ------------------------------------------------------------------ #
    def _resolve_tenant_key(self) -> str:
        return resolve_sync_tenant_key(self._tenant_key)

    # ------------------------------------------------------------------ #
    # 本地上下文与部门映射
    # ------------------------------------------------------------------ #
    async def _load_local_context(
        self, db: AsyncSession, *, tenant_key: str, warehouse_users: list[WarehouseUser]
    ) -> _LocalContext:
        users: dict[int, UserModel] = {}
        jobs = sorted({row.job_number for row in warehouse_users if row.job_number})
        uids = sorted({row.user_id for row in warehouse_users if row.user_id})
        base_stmt = select(UserModel).options(selectinload(UserModel.roles))

        for chunk in self._chunks(jobs):
            rows = (await db.scalars(base_stmt.where(or_(UserModel.employee_no.in_(chunk), UserModel.username.in_(chunk))))).all()
            for row in rows:
                users[row.id] = row
        for chunk in self._chunks(uids):
            rows = (await db.scalars(base_stmt.where(UserModel.feishu_user_id.in_(chunk)))).all()
            for row in rows:
                users[row.id] = row

        managed_rows = (await db.scalars(base_stmt.where(UserModel.feishu_tenant_key == tenant_key))).all()
        for row in managed_rows:
            users[row.id] = row

        managed_users = [row for row in users.values() if not row.is_deleted and row.feishu_tenant_key == tenant_key]
        return _LocalContext.from_users(list(users.values()), managed_users=managed_users)

    # ------------------------------------------------------------------ #
    # 差异计划
    # ------------------------------------------------------------------ #
    def _build_plan(
        self,
        report: SyncReport,
        *,
        mode: str,
        selected: list[str],
        tenant_key: str,
        warehouse_users: list[WarehouseUser],
        local: _LocalContext,
        dept_resolver: DeptResolver,
    ) -> _SyncPlan:
        scoped = mode in {"single", "batch"}
        plan = _SyncPlan()
        active_status = str(settings.USER_SYNC_ACTIVE_STAFF_STATUS).strip()
        resigned_status = str(settings.USER_SYNC_RESIGNED_STAFF_STATUS).strip()
        auto_create = bool(settings.USER_SYNC_AUTO_CREATE)
        scope_depts = {str(item).strip() for item in settings.USER_SYNC_SCOPE_DEPARTMENT_IDS if str(item).strip()}
        scope_jobs = {str(item).strip() for item in settings.USER_SYNC_SCOPE_EMPLOYEE_NOS if str(item).strip()}
        now = report.started_at
        selected_set = set(selected)

        job_counts = Counter(row.job_number for row in warehouse_users if row.job_number)
        uid_counts = Counter(row.user_id for row in warehouse_users if row.user_id)
        seen_local_ids: set[int] = set()

        for row in warehouse_users:
            if selected_set and row.job_number not in selected_set:
                continue
            if not row.user_id or not row.job_number or not row.name:
                self._skip(plan, "skipped", "missing_identity_fields", row=row)
                continue
            if job_counts[row.job_number] > 1:
                self._skip(plan, "conflict", "duplicate_job_number", row=row)
                continue
            if uid_counts[row.user_id] > 1:
                self._skip(plan, "conflict", "duplicate_user_id", row=row)
                continue
            if row.staff_status not in {active_status, resigned_status}:
                self._skip(plan, "skipped", "unknown_staff_status", row=row)
                continue
            is_active = row.staff_status == active_status

            local_user = local.by_employee_no.get(row.job_number) or local.by_identity.get((tenant_key, row.user_id))
            if local_user is None:
                if not is_active:
                    self._skip(plan, "skipped", "resigned_not_created", row=row)
                    continue
                if not auto_create:
                    self._skip(plan, "skipped", "create_disabled", row=row)
                    continue
                in_scope = row.job_number in scope_jobs or (row.depart_id or "") in scope_depts
                if not in_scope:
                    self._skip(plan, "skipped", "not_in_scope", row=row)
                    continue
                if local.by_username.get(row.job_number) is not None:
                    self._skip(plan, "conflict", "username_conflict", row=row)
                    continue
                identity_owner = local.by_identity.get((tenant_key, row.user_id))
                if identity_owner is not None:
                    self._skip(plan, "conflict", "identity_conflict", row=row)
                    continue
                dept_id, unresolved = dept_resolver.resolve(row.depart_id)
                if unresolved:
                    plan.dept_unresolved += 1
                plan.creates.append(
                    {
                        "username": row.job_number,
                        "name": row.name[:32],
                        "employee_no": row.job_number,
                        "feishu_tenant_key": tenant_key,
                        "feishu_user_id": row.user_id,
                        "dept_id": dept_id,
                        "last_sync_at": now,
                    }
                )
                continue

            seen_local_ids.add(local_user.id)
            if local_user.is_deleted:
                self._skip(plan, "conflict", "account_deleted", row=row, local_user=local_user)
                continue
            if self._is_protected(local_user):
                self._skip(plan, "skipped", "protected_account", row=row, local_user=local_user)
                continue
            # 未建立稳定身份的本地账号若与数仓姓名不一致（疑似测试/复用账号），不自动绑定或改名。
            if local_user.name != row.name and not (local_user.feishu_tenant_key and local_user.feishu_user_id):
                self._skip(plan, "conflict", "name_mismatch", row=row, local_user=local_user)
                continue
            if local_user.feishu_tenant_key and local_user.feishu_tenant_key != tenant_key:
                self._skip(plan, "conflict", "tenant_conflict", row=row, local_user=local_user)
                continue
            if local_user.feishu_user_id and local_user.feishu_user_id != row.user_id:
                self._skip(plan, "conflict", "user_id_conflict", row=row, local_user=local_user)
                continue
            if local_user.employee_no and local_user.employee_no != row.job_number:
                self._skip(plan, "conflict", "employee_no_conflict", row=row, local_user=local_user)
                continue
            identity_owner = local.by_identity.get((tenant_key, row.user_id))
            if identity_owner is not None and identity_owner.id != local_user.id:
                self._skip(plan, "conflict", "identity_conflict", row=row, local_user=local_user)
                continue

            values: dict[str, Any] = {}
            if not local_user.feishu_tenant_key:
                values["feishu_tenant_key"] = tenant_key
            if not local_user.feishu_user_id:
                values["feishu_user_id"] = row.user_id
            if not local_user.employee_no:
                values["employee_no"] = row.job_number
            if row.name and local_user.name != row.name:
                if len(row.name) <= 32:
                    values["name"] = row.name
                else:
                    self._skip(plan, "conflict", "name_too_long", row=row, local_user=local_user)
                    continue

            new_dept_id, unresolved = dept_resolver.resolve(row.depart_id)
            if unresolved:
                plan.dept_unresolved += 1
            elif new_dept_id is not None and local_user.dept_id != new_dept_id:
                values["dept_id"] = new_dept_id

            deactivate = False
            if is_active:
                if local_user.employment_status == "resigned":
                    if local_user.roles or local_user.is_superuser:
                        self._skip(plan, "skipped", "rehire_review_required", row=row, local_user=local_user)
                        continue
                    values["employment_status"] = "active"
            elif local_user.employment_status != "resigned":
                values["employment_status"] = "resigned"
                deactivate = True

            if not values:
                plan.unchanged_count += 1
                continue
            values["last_sync_at"] = now
            if deactivate:
                values["auth_revision"] = UserModel.auth_revision + 1
                plan.deactivated_count += 1
            elif "employment_status" in values and values["employment_status"] == "resigned":
                plan.deactivated_count += 1
            else:
                plan.updated_count += 1
            plan.updates.append(
                {
                    "user_id": local_user.id,
                    "employee_no": row.job_number,
                    "name": row.name,
                    "values": values,
                    "deactivate": deactivate,
                    "old_dept_id": local_user.dept_id,
                    "new_dept_id": values.get("dept_id", local_user.dept_id),
                }
            )

        if scoped:
            seen_jobs = {row.job_number for row in warehouse_users if row.job_number}
            for job in selected:
                if job not in seen_jobs:
                    plan.skipped_count += 1
                    plan.skip_reasons["not_found"] += 1
                    if len(plan.issues) < ISSUE_LIMIT:
                        plan.issues.append({"kind": "skipped", "reason": "not_found", "employee_no": job, "name": "", "local_user_id": None})

        if mode == "full":
            for user in local.managed_users:
                if user.id in seen_local_ids or user.is_deleted:
                    continue
                if self._is_protected(user):
                    self._skip(plan, "skipped", "protected_account", user=user)
                    continue
                # 不因快照缺失直接停用，仅出具异常清单供人工复核。
                self._skip(plan, "skipped", "warehouse_missing", user=user)
        return plan

    async def _collect_review_grants(self, db: AsyncSession, plan: _SyncPlan) -> list[dict[str, Any]]:
        changed = [item for item in plan.updates if item.get("old_dept_id") and item.get("new_dept_id") != item.get("old_dept_id")]
        if not changed:
            return []
        from app.modules.perf.org.model import EditorAuthModel, UserRoleDeptModel
        from app.modules.perf.org_mapping.model import PeriodRoleGrantModel

        new_dept_by_user = {item["user_id"]: item["new_dept_id"] for item in changed}
        reviews: list[dict[str, Any]] = []

        role_rows = (
            await db.execute(
                select(
                    UserRoleDeptModel.user_id,
                    UserRoleDeptModel.dept_id,
                    DeptModel.name.label("dept_name"),
                    RoleModel.code,
                    RoleModel.name.label("role_name"),
                )
                .join(DeptModel, DeptModel.id == UserRoleDeptModel.dept_id)
                .join(RoleModel, RoleModel.id == UserRoleDeptModel.role_id)
                .where(UserRoleDeptModel.user_id.in_(new_dept_by_user))
            )
        ).all()
        for user_id, dept_id, dept_name, role_code, role_name in role_rows:
            if new_dept_by_user.get(user_id) == dept_id:
                continue
            reviews.append(
                {
                    "type": "role_dept_grant",
                    "user_id": user_id,
                    "dept_id": dept_id,
                    "dept_name": dept_name,
                    "role_code": role_code,
                    "role_name": role_name,
                    "new_dept_id": new_dept_by_user.get(user_id),
                }
            )

        period_rows = (
            await db.execute(
                select(
                    PeriodRoleGrantModel.user_id,
                    PeriodRoleGrantModel.dept_id,
                    DeptModel.name.label("dept_name"),
                    RoleModel.code,
                    RoleModel.name.label("role_name"),
                )
                .join(DeptModel, DeptModel.id == PeriodRoleGrantModel.dept_id)
                .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                .where(PeriodRoleGrantModel.user_id.in_(new_dept_by_user))
            )
        ).all()
        for user_id, dept_id, dept_name, role_code, role_name in period_rows:
            if new_dept_by_user.get(user_id) == dept_id:
                continue
            reviews.append(
                {
                    "type": "period_role_grant",
                    "user_id": user_id,
                    "dept_id": dept_id,
                    "dept_name": dept_name,
                    "role_code": role_code,
                    "role_name": role_name,
                    "new_dept_id": new_dept_by_user.get(user_id),
                }
            )

        editor_rows = (
            await db.execute(
                select(EditorAuthModel.user_id, EditorAuthModel.dept_id, DeptModel.name, EditorAuthModel.module).join(
                    DeptModel, DeptModel.id == EditorAuthModel.dept_id
                ).where(EditorAuthModel.user_id.in_(new_dept_by_user), EditorAuthModel.status == 0)
            )
        ).all()
        for user_id, dept_id, dept_name, module in editor_rows:
            if new_dept_by_user.get(user_id) == dept_id:
                continue
            reviews.append(
                {
                    "type": "editor_auth",
                    "user_id": user_id,
                    "dept_id": dept_id,
                    "dept_name": dept_name,
                    "module": module,
                    "new_dept_id": new_dept_by_user.get(user_id),
                }
            )
        return reviews

    # ------------------------------------------------------------------ #
    # 写入与保护
    # ------------------------------------------------------------------ #
    async def _apply(self, report: SyncReport, plan: _SyncPlan, *, started_at: datetime) -> None:
        try:
            async with self._session_factory() as db:
                async with db.begin():
                    update_ids = [item["user_id"] for item in plan.updates]
                    for chunk in self._chunks(update_ids):
                        await db.execute(select(UserModel.id).where(UserModel.id.in_(chunk)).with_for_update())
                    for spec in plan.creates:
                        password = await PwdUtil.ahash_password(password=secrets.token_urlsafe(32))
                        try:
                            async with db.begin_nested():
                                db.add(
                                    UserModel(
                                        username=spec["username"],
                                        password=password,
                                        name=spec["name"],
                                        employee_no=spec["employee_no"],
                                        feishu_tenant_key=spec["feishu_tenant_key"],
                                        feishu_user_id=spec["feishu_user_id"],
                                        employment_status="active",
                                        dept_id=spec["dept_id"],
                                        status=0,
                                        is_superuser=False,
                                        last_sync_at=started_at,
                                    )
                                )
                                await db.flush()
                        except IntegrityError:
                            report.created_count -= 1
                            report.conflict_count += 1
                            report.issues.append(
                                {"kind": "conflict", "reason": "unique_conflict", "employee_no": spec["employee_no"], "name": spec["name"]}
                            )
                    for item in plan.updates:
                        try:
                            async with db.begin_nested():
                                await db.execute(update(UserModel).where(UserModel.id == item["user_id"]).values(**item["values"]))
                        except IntegrityError:
                            if item["deactivate"]:
                                report.deactivated_count -= 1
                            else:
                                report.updated_count -= 1
                            report.conflict_count += 1
                            report.issues.append(
                                {"kind": "conflict", "reason": "unique_conflict", "employee_no": item["employee_no"], "name": item["name"]}
                            )
            report.status = "success"
        except Exception as exc:  # noqa: BLE001 - 整批失败回滚并留痕
            report.status = "failed"
            report.created_count = 0
            report.updated_count = 0
            report.deactivated_count = 0
            report.failed_count = max(1, len(plan.creates) + len(plan.updates))
            report.error = "人员同步写入失败，已回滚"
            logger.exception("人员同步写入失败: task={} error={}", report.task_no, type(exc).__name__)

    def _is_protected(self, user: UserModel) -> bool:
        if user.is_superuser or user.username == "super":
            return True
        return any(
            role.code in SYSTEM_ADMIN_ROLE_CODES and role.status == 0 and not role.is_deleted for role in (user.roles or [])
        )

    # ------------------------------------------------------------------ #
    # 审计日志与工具
    # ------------------------------------------------------------------ #
    async def _start_log(self, report: SyncReport) -> None:
        if report.dry_run:
            return
        try:
            async with self._session_factory() as db:
                async with db.begin():
                    db.add(
                        UserSyncLogModel(
                            task_no=report.task_no,
                            trigger=report.trigger,
                            mode=report.mode,
                            status="running",
                            dry_run=False,
                            started_at=report.started_at,
                            finished_at=None,
                            duration_ms=0,
                            scanned_count=0,
                            created_count=0,
                            updated_count=0,
                            unchanged_count=0,
                            deactivated_count=0,
                            skipped_count=0,
                            conflict_count=0,
                            failed_count=0,
                        )
                    )
        except Exception as exc:  # noqa: BLE001 - 审计写入失败不阻断同步
            logger.warning("人员同步日志创建失败: task={} error={}", report.task_no, type(exc).__name__)

    async def _finish_log(self, report: SyncReport) -> None:
        if report.dry_run:
            return
        try:
            async with self._session_factory() as db:
                async with db.begin():
                    row = await db.scalar(select(UserSyncLogModel).where(UserSyncLogModel.task_no == report.task_no))
                    if row is None:
                        return
                    row.status = report.status
                    row.finished_at = report.finished_at
                    row.duration_ms = report.duration_ms
                    row.scanned_count = report.scanned_count
                    row.created_count = report.created_count
                    row.updated_count = report.updated_count
                    row.unchanged_count = report.unchanged_count
                    row.deactivated_count = report.deactivated_count
                    row.skipped_count = report.skipped_count
                    row.conflict_count = report.conflict_count
                    row.failed_count = report.failed_count
                    row.error = report.error
                    row.details = report.details or None
        except Exception as exc:  # noqa: BLE001 - 审计写入失败不影响已完成的同步结果
            logger.warning("人员同步日志更新失败: task={} error={}", report.task_no, type(exc).__name__)

    @staticmethod
    def _report_details(report: SyncReport) -> dict[str, Any]:
        base = dict(report.details)
        base["skip_reasons"] = base.get("skip_reasons", {})
        issues = report.issues
        base["issues"] = issues[:ISSUE_LIMIT]
        base["issues_truncated"] = len(issues) > ISSUE_LIMIT
        base["review_grants"] = report.review_grants[:ISSUE_LIMIT]
        return base

    @staticmethod
    def _chunks(items: list[Any], size: int = BATCH_SIZE) -> list[list[Any]]:
        return [items[index : index + size] for index in range(0, len(items), size)]

    @staticmethod
    def _skip(
        plan: _SyncPlan,
        kind: str,
        reason: str,
        *,
        row: WarehouseUser | None = None,
        user: UserModel | None = None,
        local_user: UserModel | None = None
    ) -> None:
        target = user or local_user
        if kind == "conflict":
            plan.conflict_count += 1
        else:
            plan.skipped_count += 1
        plan.skip_reasons[reason] += 1
        if len(plan.issues) < ISSUE_LIMIT:
            plan.issues.append(
                {
                    "kind": kind,
                    "reason": reason,
                    "employee_no": row.job_number if row else (target.employee_no if target else ""),
                    "name": row.name if row else (target.name if target else ""),
                    "local_user_id": target.id if target else None,
                }
            )


class DeptResolver:
    """按显式飞书部门绑定优先、否则按数仓部门树向上精确名称匹配到本地评估部门。"""

    def __init__(self, *, departments: dict[str, WarehouseDepartment], name_to_id: dict[str, int], explicit_map: dict[str, int]) -> None:
        self.departments = departments
        self.name_to_id = name_to_id
        self.explicit_map = explicit_map

    def resolve(self, depart_id: str | None) -> tuple[int | None, bool]:
        if not depart_id:
            return None, True
        current: str | None = depart_id
        seen: set[str] = set()
        while current and current not in seen and len(seen) < 32:
            seen.add(current)
            if current in self.explicit_map:
                return self.explicit_map[current], False
            dept = self.departments.get(current)
            if dept is None:
                return None, True
            if dept.name in self.name_to_id:
                return self.name_to_id[dept.name], False
            current = dept.parent_id
        return None, True


async def build_dept_resolver(db: AsyncSession, departments: list[WarehouseDepartment]) -> DeptResolver:
    """构建部门解析器：显式飞书部门绑定优先，其次按数仓部门树向上精确名称匹配本地评估部门。"""
    from app.modules.perf.org.model import DeptProfileModel, FeishuDeptModel

    dept_rows = (await db.execute(select(DeptModel.id, DeptModel.name).where(DeptModel.is_deleted.is_(False), DeptModel.status == 0))).all()
    name_counts = Counter(str(name).strip() for _id, name in dept_rows)
    name_to_id = {str(name).strip(): int(dept_id) for dept_id, name in dept_rows if name_counts[str(name).strip()] == 1}

    explicit_rows = (
        await db.execute(
            select(FeishuDeptModel.open_department_id, DeptProfileModel.dept_id)
            .select_from(DeptProfileModel)
            .join(FeishuDeptModel, FeishuDeptModel.id == DeptProfileModel.feishu_dept_id)
            .where(DeptProfileModel.is_deleted.is_(False))
        )
    ).all()
    explicit_map = {str(open_id): int(dept_id) for open_id, dept_id in explicit_rows if open_id and dept_id}
    return DeptResolver(departments={item.department_id: item for item in departments}, name_to_id=name_to_id, explicit_map=explicit_map)


@dataclass
class _LocalContext:
    by_employee_no: dict[str, UserModel]
    by_identity: dict[tuple[str, str], UserModel]
    by_username: dict[str, UserModel]
    managed_users: list[UserModel]

    @classmethod
    def from_users(cls, users: list[UserModel], *, managed_users: list[UserModel]) -> _LocalContext:
        by_employee_no: dict[str, UserModel] = {}
        by_identity: dict[tuple[str, str], UserModel] = {}
        by_username: dict[str, UserModel] = {}
        for user in users:
            if user.employee_no:
                by_employee_no.setdefault(user.employee_no, user)
            if user.feishu_tenant_key and user.feishu_user_id:
                by_identity.setdefault((user.feishu_tenant_key, user.feishu_user_id), user)
            by_username.setdefault(user.username, user)
        return cls(
            by_employee_no=by_employee_no,
            by_identity=by_identity,
            by_username=by_username,
            managed_users=managed_users,
        )


# ---------------------------------------------------------------------- #
# 定时任务入口（复用现有 APScheduler，多实例通过 Redis 锁互斥）
# ---------------------------------------------------------------------- #
async def run_user_sync_with_lock(
    service: UserSyncService,
    *,
    mode: str = "incremental",
    employee_nos: list[str] | None = None,
    dry_run: bool = False,
    trigger: str = "scheduler",
    redis: Any = None,
) -> SyncReport | None:
    """带分布式互斥锁执行同步；未拿到锁返回 None（说明其他实例正在执行）。"""
    if redis is None:
        try:
            from app.core.ap_scheduler import SchedulerUtil

            redis = SchedulerUtil.redis_instance
        except Exception:  # noqa: BLE001 - 独立调用（CLI/测试）允许无 Redis
            redis = None
    if redis is None:
        return await service.sync(mode=mode, employee_nos=employee_nos, dry_run=dry_run, trigger=trigger)

    from app.core.redis_crud import RedisCURD

    acquired, token = await RedisCURD(redis).lock(USER_SYNC_LOCK_KEY, expire=USER_SYNC_LOCK_TTL)
    if not acquired:
        logger.info("人员主数据同步任务正在其他实例执行，本次跳过: mode={}", mode)
        return None
    try:
        return await service.sync(mode=mode, employee_nos=employee_nos, dry_run=dry_run, trigger=trigger)
    finally:
        await RedisCURD(redis).unlock(USER_SYNC_LOCK_KEY, token)


async def run_scheduled_user_sync(
    mode: str = "incremental",
    *,
    redis: Any = None,
    service: UserSyncService | None = None,
) -> SyncReport | None:
    """定时任务入口：带分布式锁执行真实同步。"""
    return await run_user_sync_with_lock(service or UserSyncService(), mode=mode, dry_run=False, trigger="scheduler", redis=redis)


def register_user_sync_jobs() -> None:
    """按配置向现有调度器注册人员同步任务；默认关闭，不额外建设调度系统。"""
    if not settings.USER_SYNC_ENABLED:
        return
    from apscheduler.triggers.cron import CronTrigger

    from app.core.ap_scheduler import scheduler

    timezone = ZoneInfo(settings.USER_SYNC_TIMEZONE or "Asia/Shanghai")
    try:
        scheduler.add_job(
            run_scheduled_user_sync,
            trigger=CronTrigger.from_crontab(settings.USER_SYNC_INCREMENTAL_CRON, timezone=timezone),
            kwargs={"mode": "incremental"},
            id="user-sync-incremental",
            name="人员主数据增量同步",
            jobstore="memory",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        scheduler.add_job(
            run_scheduled_user_sync,
            trigger=CronTrigger.from_crontab(settings.USER_SYNC_FULL_CRON, timezone=timezone),
            kwargs={"mode": "full"},
            id="user-sync-full",
            name="人员主数据全量对账",
            jobstore="memory",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
    except Exception as exc:  # noqa: BLE001 - 配置错误只告警，不阻断应用启动
        logger.error("人员主数据同步定时任务注册失败: {}", type(exc).__name__)
