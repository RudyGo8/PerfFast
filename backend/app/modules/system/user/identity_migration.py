"""历史人员飞书身份迁移服务（独立、幂等、默认只读预演）。

把数仓租户级 user_id 与飞书租户标识写入 `sys_user`，用于替换按应用级 open_id 的登录绑定：
- 按 employee_no 与数仓精确对账；本机旧账号缺失 employee_no 时，仅允许用纯数字 `username == job_number`
  这一精确历史约定补工号（不使用姓名模糊匹配）。
- 只写白名单字段：`feishu_tenant_key` / `feishu_user_id` / `feishu_open_id`（可选核验）/ `employee_no`（缺失回填）。
- 不修改密码、角色、管理员标识与任何业务权限；冲突/停用/删除/缺失记录跳过并生成异常清单。
"""

from __future__ import annotations

import json
import os
import re
import secrets
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.system.role.service import SYSTEM_ADMIN_ROLE_CODES

from .model import UserModel
from .user_sync_service import DeptResolver, build_dept_resolver, resolve_sync_tenant_key
from .user_sync_source import MySqlWarehouseSource, WarehouseDepartment, WarehouseSource, WarehouseUser, fetch_with_retry

MIGRATION_FIELDS = ("feishu_tenant_key", "feishu_user_id", "feishu_open_id", "employee_no")
_NUMERIC_USERNAME = re.compile(r"^[0-9]+$")


@dataclass
class _MigrationPlan:
    scanned: int = 0
    matched: int = 0
    unchanged: int = 0
    pending: int = 0
    skipped: int = 0
    conflicts: int = 0
    by_match: Counter = field(default_factory=Counter)
    diffs: list[dict[str, Any]] = field(default_factory=list)
    exceptions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    role_candidates: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class IdentityMigrationReport:
    mode: str
    tenant_key: str
    status: str = "ok"
    error: str | None = None
    scanned_users: int = 0
    matched: int = 0
    unchanged: int = 0
    pending: int = 0
    applied: int = 0
    skipped: int = 0
    conflicts: int = 0
    by_match: dict[str, int] = field(default_factory=dict)
    diffs: list[dict[str, Any]] = field(default_factory=list)
    exceptions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    role_review: list[dict[str, Any]] = field(default_factory=list)
    backup_file: str | None = None
    consistency: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "tenant_key": self.tenant_key,
            "status": self.status,
            "error": self.error,
            "scanned_users": self.scanned_users,
            "matched": self.matched,
            "unchanged": self.unchanged,
            "pending": self.pending,
            "applied": self.applied,
            "skipped": self.skipped,
            "conflicts": self.conflicts,
            "by_match": dict(self.by_match),
            "diffs": self.diffs,
            "exceptions": self.exceptions,
            "warnings": self.warnings,
            "role_review": self.role_review,
            "backup_file": self.backup_file,
            "consistency": self.consistency,
        }


def _mask(value: str | None) -> str | None:
    if not value:
        return value
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}****{value[-4:]}"


def _public_changes(changes: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    public: dict[str, dict[str, Any]] = {}
    for field_name, pair in changes.items():
        if field_name == "feishu_open_id":
            public[field_name] = {"old": _mask(pair["old"]), "new": _mask(pair["new"])}
        else:
            public[field_name] = {"old": pair["old"], "new": pair["new"]}
    return public


class IdentityMigrationService:
    """历史人员身份迁移 Service（供迁移脚本与测试统一调用）。"""

    def __init__(
        self,
        source: WarehouseSource | None = None,
        *,
        session_factory: Callable[[], Any] | None = None,
        tenant_key: str | None = None,
        open_id_resolver: Callable[[str], Awaitable[str]] | None = None,
    ) -> None:
        self.source = source or MySqlWarehouseSource()
        self._session_factory = session_factory or async_db_session
        self._tenant_key = tenant_key
        self._open_id_resolver = open_id_resolver
        self._open_id_cache: dict[str, str | None] = {}

    async def run(self, *, apply: bool = False, backup_file: str | None = None) -> IdentityMigrationReport:
        tenant_key = resolve_sync_tenant_key(self._tenant_key)
        report = IdentityMigrationReport(mode="apply" if apply else "dry-run", tenant_key=tenant_key)
        try:
            users_all, warehouse_users, departments = await self._load_inputs()
            plan = await self._build_plan(users_all, warehouse_users, departments, tenant_key)
            map_report(report, plan)
            async with self._session_factory() as db:
                dept_resolver = await build_dept_resolver(db, departments)
                report.role_review = await self._build_role_review(db, plan.role_candidates, dept_resolver)
            if apply:
                await self._apply(plan, report, backup_file=backup_file)
                users_after = await self._load_local_users()
                post_plan = await self._build_plan(users_after, warehouse_users, departments, tenant_key)
                report.consistency = {
                    "pending_after": post_plan.pending,
                    "applied": post_plan.pending == 0,
                    "conflicts_after": post_plan.conflicts,
                    "unchanged_after": post_plan.unchanged,
                }
                if post_plan.pending:
                    report.status = "warning"
        except Exception as exc:  # noqa: BLE001 - 脚本入口统一转失败报告
            report.status = "failed"
            report.error = getattr(exc, "msg", None) or str(exc) if isinstance(exc, RuntimeError) else "身份迁移执行失败，请查看服务日志"
            logger.exception("历史人员飞书身份迁移失败: error={}", type(exc).__name__)
        return report

    async def dry_run(self) -> IdentityMigrationReport:
        return await self.run(apply=False)

    async def _load_local_users(self) -> list[UserModel]:
        async with self._session_factory() as db:
            return list(
                (
                    await db.scalars(
                        select(UserModel).options(selectinload(UserModel.roles)).order_by(UserModel.id)
                    )
                ).all()
            )

    async def _load_inputs(self) -> tuple[list[UserModel], list[WarehouseUser], list[WarehouseDepartment]]:
        users = await self._load_local_users()
        warehouse_users = await fetch_with_retry(self.source.fetch_users, None)
        departments = await fetch_with_retry(self.source.fetch_departments)
        if not warehouse_users:
            raise RuntimeError("数仓返回空人员数据，已阻止迁移")
        return users, warehouse_users, departments

    async def _build_plan(
        self,
        local_users: list[UserModel],
        warehouse_users: list[WarehouseUser],
        departments: list[WarehouseDepartment],
        tenant_key: str,
    ) -> _MigrationPlan:
        plan = _MigrationPlan()
        active_status = str(settings.USER_SYNC_ACTIVE_STAFF_STATUS).strip()
        resigned_status = str(settings.USER_SYNC_RESIGNED_STAFF_STATUS).strip()
        dept_by_id = {item.department_id: item for item in departments}

        job_counts = Counter(row.job_number for row in warehouse_users if row.job_number)
        uid_counts = Counter(row.user_id for row in warehouse_users if row.user_id)
        by_job = {row.job_number: row for row in warehouse_users if row.job_number and job_counts[row.job_number] == 1}
        identity_owner = {
            (user.feishu_tenant_key, user.feishu_user_id): user
            for user in local_users
            if user.feishu_tenant_key and user.feishu_user_id
        }
        open_id_owner = {user.feishu_open_id: user for user in local_users if user.feishu_open_id}

        for user in local_users:
            legacy_username = user.username if _NUMERIC_USERNAME.fullmatch(user.username or "") else ""
            if not user.employee_no and not legacy_username:
                continue
            plan.scanned += 1

            if user.is_deleted:
                self._exception(plan, "conflict", "account_deleted", user)
                continue
            if user.status != 0:
                self._exception(plan, "skipped", "account_disabled", user)
                continue
            if self._is_protected(user):
                self._exception(plan, "skipped", "protected_admin", user)
                continue

            if user.employee_no:
                job = user.employee_no
                match_by = "employee_no"
            else:
                job = legacy_username
                match_by = "legacy_username"
            if job_counts.get(job, 0) > 1:
                self._exception(plan, "conflict", "duplicate_warehouse_job_number", user, job=job)
                continue
            row = by_job.get(job)
            if row is None:
                self._exception(plan, "skipped", "not_in_warehouse", user, job=job)
                continue
            if not row.user_id:
                self._exception(plan, "conflict", "missing_warehouse_user_id", user, job=job)
                continue
            if uid_counts[row.user_id] > 1:
                self._exception(plan, "conflict", "duplicate_warehouse_user_id", user, job=job)
                continue
            if row.staff_status == resigned_status:
                self._exception(plan, "skipped", "warehouse_resigned", user, job=job)
                continue
            if row.staff_status != active_status:
                self._exception(plan, "skipped", "unknown_staff_status", user, job=job)
                continue
            # 工号唯一性冲突/历史账号复用：姓名不一致时不做身份绑定，交人工复核。
            if (user.name or "").strip() != row.name.strip():
                self._exception(plan, "conflict", "name_mismatch", user, job=job)
                continue

            conflict_reason: str | None = None
            if user.feishu_tenant_key and user.feishu_tenant_key != tenant_key:
                conflict_reason = "tenant_conflict"
            elif user.feishu_user_id and user.feishu_user_id != row.user_id:
                conflict_reason = "user_id_conflict"
            else:
                owner = identity_owner.get((tenant_key, row.user_id))
                if owner is not None and owner.id != user.id:
                    conflict_reason = "identity_owner_conflict"
            if conflict_reason:
                self._exception(plan, "conflict", conflict_reason, user, job=job)
                continue

            changes: dict[str, dict[str, Any]] = {}
            if user.feishu_tenant_key != tenant_key:
                changes["feishu_tenant_key"] = {"old": user.feishu_tenant_key, "new": tenant_key}
            if user.feishu_user_id != row.user_id:
                changes["feishu_user_id"] = {"old": user.feishu_user_id, "new": row.user_id}
            if not user.employee_no:
                changes["employee_no"] = {"old": None, "new": row.job_number}

            if self._open_id_resolver is not None:
                resolved = await self._resolve_open_id(row.user_id, plan, user)
                if resolved is not None:
                    holder = open_id_owner.get(resolved)
                    if holder is not None and holder.id != user.id:
                        self._exception(plan, "conflict", "open_id_conflict", user, job=job)
                        continue
                    if user.feishu_open_id != resolved:
                        changes["feishu_open_id"] = {"old": user.feishu_open_id, "new": resolved}

            plan.matched += 1
            plan.by_match[match_by] += 1
            if not changes:
                plan.unchanged += 1
            else:
                plan.pending += 1
                plan.diffs.append(
                    {
                        "user_id": user.id,
                        "username": user.username,
                        "name": user.name,
                        "employee_no": user.employee_no,
                        "job_number": row.job_number,
                        "match_by": match_by,
                        "changes": changes,
                        "original": {name: getattr(user, name, None) for name in MIGRATION_FIELDS},
                    }
                )
            plan.role_candidates.append(
                {
                    "user": user,
                    "row": row,
                    "title": row.title,
                    "warehouse_department": dept_by_id[row.depart_id].name if row.depart_id and row.depart_id in dept_by_id else None,
                }
            )
        return plan

    async def _resolve_open_id(self, user_id: str, plan: _MigrationPlan, user: UserModel) -> str | None:
        assert self._open_id_resolver is not None
        if user_id not in self._open_id_cache:
            try:
                self._open_id_cache[user_id] = await self._open_id_resolver(user_id)
            except Exception as exc:  # noqa: BLE001 - 外部核验失败不阻断身份迁移
                self._open_id_cache[user_id] = None
                plan.warnings.append(
                    {"kind": "warning", "reason": "open_id_unverified", "user_id": user.id, "error": type(exc).__name__}
                )
        return self._open_id_cache[user_id]

    async def _build_role_review(
        self,
        db: AsyncSession,
        candidates: list[dict[str, Any]],
        resolver: DeptResolver,
    ) -> list[dict[str, Any]]:
        roleless = [
            item
            for item in candidates
            if not any(role.status == 0 and not role.is_deleted for role in (item["user"].roles or []))
        ]
        if not roleless:
            return []

        from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
        from app.modules.perf.period.model import PeriodModel
        from app.modules.system.role.model import RoleModel

        period_id = await db.scalar(
            select(PeriodModel.id).where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False)).limit(1)
        )
        grants_by_dept: dict[int, list[dict[str, str]]] = defaultdict(list)
        if period_id is not None:
            dept_ids = {
                resolved
                for item in roleless
                for resolved, _ in [resolver.resolve(item["row"].depart_id)]
                if resolved is not None
            }
            if dept_ids:
                rows = (
                    await db.execute(
                        select(PeriodRoleGrantModel.dept_id, RoleModel.code, RoleModel.name, UserModel.name)
                        .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                        .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
                        .where(PeriodRoleGrantModel.period_id == period_id, PeriodRoleGrantModel.dept_id.in_(dept_ids))
                    )
                ).all()
                for dept_id, role_code, role_name, holder_name in rows:
                    grants_by_dept[int(dept_id)].append(
                        {"role_code": role_code, "role_name": role_name, "holder_name": holder_name}
                    )

        review: list[dict[str, Any]] = []
        for item in roleless:
            user: UserModel = item["user"]
            row: WarehouseUser = item["row"]
            mapped_dept_id, _ = resolver.resolve(row.depart_id)
            grants = grants_by_dept.get(mapped_dept_id, []) if mapped_dept_id else []
            holders = "、".join(f"{grant['role_name']}:{grant['holder_name']}" for grant in grants) or "无映射责任角色"
            review.append(
                {
                    "user_id": user.id,
                    "username": user.username,
                    "employee_no": user.employee_no,
                    "name": user.name,
                    "title": item.get("title"),
                    "warehouse_department": item.get("warehouse_department"),
                    "mapped_dept_id": mapped_dept_id,
                    "existing_role_codes": [],
                    "responsibility_grants": grants,
                    "recommendation": "不自动授予业务角色；如仅需登录使用基础账号可保持无角色，如需协同编辑由管理员显式授予并限定部门/周期",
                    "basis": f"未出现在当前周期人员映射中；所属部门现有责任角色：{holders}",
                }
            )
        return review

    async def _apply(self, plan: _MigrationPlan, report: IdentityMigrationReport, *, backup_file: str | None) -> None:
        if not plan.diffs:
            report.consistency = {"pending_after": 0, "conflicts_after": plan.conflicts, "unchanged_after": plan.unchanged}
            return
        backup_path = self._write_backup(plan, backup_file)
        report.backup_file = str(backup_path)

        applied = 0
        user_ids = [item["user_id"] for item in plan.diffs]
        async with self._session_factory() as db:
            async with db.begin():
                locked = {
                    row.id: row
                    for row in (
                        await db.scalars(select(UserModel).where(UserModel.id.in_(user_ids)).with_for_update())
                    ).all()
                }
                for item in plan.diffs:
                    current = locked.get(item["user_id"])
                    if current is None:
                        report.exceptions.append({"kind": "conflict", "reason": "local_user_missing", "user_id": item["user_id"]})
                        report.conflicts += 1
                        continue
                    stale = any(getattr(current, name, None) != pair["old"] for name, pair in item["changes"].items())
                    if stale:
                        report.exceptions.append({"kind": "conflict", "reason": "stale_before_apply", "user_id": item["user_id"]})
                        report.conflicts += 1
                        continue
                    values = {name: pair["new"] for name, pair in item["changes"].items() if name in MIGRATION_FIELDS}
                    try:
                        async with db.begin_nested():
                            await db.execute(update(UserModel).where(UserModel.id == item["user_id"]).values(**values))
                    except IntegrityError:
                        report.exceptions.append({"kind": "conflict", "reason": "unique_conflict", "user_id": item["user_id"]})
                        report.conflicts += 1
                        continue
                    applied += 1
        report.applied = applied

    def _write_backup(self, plan: _MigrationPlan, backup_file: str | None) -> Path:
        path = Path(backup_file) if backup_file else Path(f"/tmp/perffast_identity_migration_backup_{datetime.now(UTC):%Y%m%d%H%M%S}_{secrets.token_hex(2)}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        for item in plan.diffs:
            rows.append(
                {
                    "user_id": item["user_id"],
                    "username": item["username"],
                    "name": item["name"],
                    **item["original"],
                }
            )
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"created_at": datetime.now(UTC).isoformat(), "tenant_key": self._tenant_key, "rows": rows}, handle, ensure_ascii=False, indent=2)
        return path

    def _is_protected(self, user: UserModel) -> bool:
        if user.is_superuser or user.username == "super":
            return True
        return any(
            role.code in SYSTEM_ADMIN_ROLE_CODES and role.status == 0 and not role.is_deleted for role in (user.roles or [])
        )

    @staticmethod
    def _exception(plan: _MigrationPlan, kind: str, reason: str, user: UserModel, *, job: str | None = None) -> None:
        if kind == "conflict":
            plan.conflicts += 1
        else:
            plan.skipped += 1
        plan.exceptions.append(
            {
                "kind": kind,
                "reason": reason,
                "user_id": user.id,
                "username": user.username,
                "name": user.name,
                "employee_no": user.employee_no or job,
            }
        )


def map_report(report: IdentityMigrationReport, plan: _MigrationPlan) -> None:
    """把内部迁移计划映射为对外报告（open_id 等敏感值脱敏展示）。"""
    report.scanned_users = plan.scanned
    report.matched = plan.matched
    report.unchanged = plan.unchanged
    report.pending = plan.pending
    report.skipped = plan.skipped
    report.conflicts = plan.conflicts
    report.by_match = dict(plan.by_match)
    report.exceptions = list(plan.exceptions)
    report.warnings = list(plan.warnings)
    report.diffs = [
        {
            "user_id": item["user_id"],
            "username": item["username"],
            "name": item["name"],
            "employee_no": item["employee_no"],
            "job_number": item["job_number"],
            "match_by": item["match_by"],
            "changes": _public_changes(item["changes"]),
        }
        for item in plan.diffs
    ]
