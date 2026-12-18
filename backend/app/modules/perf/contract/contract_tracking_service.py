"""经营合约 · 指标季度监控（设计 §4.5 第二条线）。

口径：
- 只针对已签约合约的指标行；目标快照优先读最新冻结版本，历史合约不会因指标库改名而变；
- 记录只追加：每次保存把当前值压入 `revisions`，主行只承载最新值；
- 季度结束后只读：季度末日期早于今天即锁定，服务端拒绝继续保存（不依赖前端置灰）；
- 数据范围走 `quarterly_tracking` 模块的部门授权（被考核人 / 编辑者授权 / 运营全量）。
"""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Final

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_CONTRACT,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_UPDATE,
    MODULE_QUARTERLY_TRACKING,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.org.scope import resolve_scope_dept_ids, roles_for_department
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .contract_schema import (
    ContractTrackingItemSchema,
    ContractTrackingOutSchema,
    ContractTrackingSaveSchema,
)
from .model import (
    ContractModel,
    ContractTargetModel,
    ContractTrackingModel,
    ContractVersionModel,
)

TRACKING_WRITE_ROLES: Final = frozenset(
    {ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_PRESIDENT_OFFICE_OPS}
)
QUARTER_PATTERN: Final = re.compile(r"^(\d{4})Q([1-4])$")


def _quarter_end(quarter: str) -> date | None:
    """`2026Q3` → 2026-09-30；无法解析返回 None。"""
    match = QUARTER_PATTERN.match(quarter)
    if match is None:
        return None
    year, index = int(match.group(1)), int(match.group(2))
    month = index * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def _quarter_options(period: PeriodModel) -> list[str]:
    """按周期起止日期列出覆盖的日历季度；历史周期没有日期时返回空列表。"""
    if period.start_date is None or period.end_date is None:
        return []
    options: list[str] = []
    year, month = period.start_date.year, period.start_date.month
    while True:
        index = (month - 1) // 3 + 1
        start = date(year, (index - 1) * 3 + 1, 1)
        if start > period.end_date:
            break
        end = _quarter_end(f"{year}Q{index}")
        if end is not None and end >= period.start_date:
            options.append(f"{year}Q{index}")
        month = index * 3 + 1
        if month > 12:
            year, month = year + 1, 1
    return options


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class ContractTrackingService:
    """季度监控查询与保存。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    @property
    def _user_name(self) -> str:
        return (self.auth.user.name or "") if self.auth.user else ""

    async def _period(self, period_code: str) -> PeriodModel:
        period = (
            (
                await self.db.execute(
                    select(PeriodModel).where(
                        PeriodModel.period_code == period_code,
                        PeriodModel.is_deleted.is_(False),
                    )
                )
            )
            .scalars()
            .first()
        )
        if period is None:
            raise CustomException(
                msg=f"考核周期不存在：{period_code}", code=RET.NOT_FOUND.code
            )
        return period

    async def _dept(self, dept_id: int) -> DeptModel:
        dept = await self.db.get(DeptModel, dept_id)
        if dept is None or dept.is_deleted:
            raise CustomException(msg="考核部门不存在", code=RET.NOT_FOUND.code)
        return dept

    async def _assert_scope(
        self, dept_id: int, period_id: int, msg: str = "无权操作该部门的季度监控"
    ) -> None:
        if has_admin_privilege(self.auth):
            return
        scope = await resolve_scope_dept_ids(
            self.auth, self.db, MODULE_QUARTERLY_TRACKING, period_id
        )
        if scope is not None and dept_id not in scope:
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)

    async def _assert_write_role(self, dept_id: int, period_id: int) -> None:
        if has_admin_privilege(self.auth):
            return
        codes = await roles_for_department(
            self.auth, self.db, dept_id, period_id, MODULE_QUARTERLY_TRACKING
        )
        if not codes & TRACKING_WRITE_ROLES:
            raise CustomException(
                msg="仅被考核人、授权编辑者或运营可填报季度监控",
                code=RET.FORBIDDEN.code,
            )

    @staticmethod
    def _locked(period: PeriodModel, quarter: str, today: date | None = None) -> bool:
        end = _quarter_end(quarter)
        if end is None:
            # 没有季度编码的历史周期按周期结束日期判定
            return bool(
                period.end_date
                and period.end_date < (today or datetime.now(UTC).date())
            )
        return end < (today or datetime.now(UTC).date())

    async def _signed_contract(self, dept_id: int, period_id: int) -> ContractModel:
        contract = (
            (
                await self.db.execute(
                    select(ContractModel).where(
                        ContractModel.dept_id == dept_id,
                        ContractModel.period_id == period_id,
                        ContractModel.sign_status == "both_signed",
                        ContractModel.is_deleted.is_(False),
                    )
                )
            )
            .scalars()
            .first()
        )
        if contract is None:
            raise CustomException(
                msg="合约尚未签署完成，暂不能填报季度监控", code=RET.CONFLICT.code
            )
        return contract

    async def _targets(self, contract: ContractModel) -> list[dict[str, Any]]:
        """已签约目标快照；没有冻结版本的历史合约回落实时目标行。"""
        version = (
            (
                await self.db.execute(
                    select(ContractVersionModel)
                    .where(
                        ContractVersionModel.contract_id == contract.id,
                        ContractVersionModel.is_deleted.is_(False),
                    )
                    .order_by(ContractVersionModel.version_no.desc())
                )
            )
            .scalars()
            .first()
        )
        if version is not None:
            rows = [
                {
                    "id": item.get("id"),
                    "index_name": item.get("index_name") or "",
                    "index_type": item.get("index_type") or "",
                    "annual_target": item.get("annual_target") or "",
                    "weight": (
                        _decimal_text(Decimal(str(item["weight"])))
                        if item.get("weight") not in (None, "")
                        else None
                    ),
                }
                for item in (version.snapshot.get("targets") or [])
                if isinstance(item, dict) and (item.get("index_name") or "").strip()
            ]
            return [row for row in rows if row["id"]]
        live = (
            (
                await self.db.execute(
                    select(ContractTargetModel)
                    .where(
                        ContractTargetModel.contract_id == contract.id,
                        ContractTargetModel.is_deleted.is_(False),
                        ContractTargetModel.index_name.is_not(None),
                        ContractTargetModel.index_name != "",
                    )
                    .order_by(
                        ContractTargetModel.seq.asc(), ContractTargetModel.id.asc()
                    )
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": row.id,
                "index_name": row.index_name or "",
                "index_type": row.index_type or "",
                "annual_target": row.annual_target or "",
                "weight": _decimal_text(row.weight),
            }
            for row in live
        ]

    async def list(
        self, period_code: str, dept_id: int, quarter: str | None = None
    ) -> ContractTrackingOutSchema:
        period = await self._period(period_code)
        dept = await self._dept(dept_id)
        await self._assert_scope(dept.id, period.id)
        contract = await self._signed_contract(dept.id, period.id)
        targets = await self._targets(contract)
        options = _quarter_options(period)
        selected = quarter or next(
            (item for item in options if not self._locked(period, item)), None
        )
        if selected is None:
            selected = options[-1] if options else period.period_code
        if options and selected not in options:
            raise CustomException(
                msg=f"季度不在当前周期内：{selected}", code=RET.PARAMERR.code
            )

        rows = (
            (
                await self.db.execute(
                    select(ContractTrackingModel).where(
                        ContractTrackingModel.period_id == period.id,
                        ContractTrackingModel.dept_id == dept.id,
                        ContractTrackingModel.quarter == selected,
                        ContractTrackingModel.is_deleted.is_(False),
                    )
                )
            )
            .scalars()
            .all()
        )
        by_target = {row.contract_target_id: row for row in rows}
        locked = self._locked(period, selected)
        items = [
            ContractTrackingItemSchema(
                contract_target_id=target["id"],
                index_name=target["index_name"],
                index_type=target["index_type"],
                annual_target=target["annual_target"],
                weight=target["weight"],
                quarter=selected,
                plan_content=(row.plan_content if row else ""),
                actual_progress=(row.actual_progress if row else ""),
                completion_rate=(row.completion_rate if row else None),
                status=(
                    "locked" if locked and row else (row.status if row else "empty")
                ),
                revision_count=len(row.revisions or []) if row else 0,
                updated_by_name=(
                    (row.revisions or [{}])[-1].get("operator_name") if row else None
                ),
                updated_time=row.updated_time if row else None,
            )
            for target in targets
            for row in [by_target.get(target["id"])]
        ]
        return ContractTrackingOutSchema(
            period_code=period.period_code,
            dept_id=dept.id,
            dept_name=dept.name,
            quarter=selected,
            quarter_options=options,
            locked=locked,
            items=items,
        )

    async def save(self, data: ContractTrackingSaveSchema) -> ContractTrackingOutSchema:
        period = await self._period(data.period_code)
        dept = await self._dept(data.dept_id)
        await self._assert_write_role(dept.id, period.id)
        await self._assert_scope(dept.id, period.id)
        options = _quarter_options(period)
        if options and data.quarter not in options:
            raise CustomException(
                msg=f"季度不在当前周期内：{data.quarter}", code=RET.PARAMERR.code
            )
        if self._locked(period, data.quarter):
            raise CustomException(
                msg="季度已结束，跟踪记录只读", code=RET.CONFLICT.code
            )
        contract = await self._signed_contract(dept.id, period.id)
        if contract.archived_at is not None:
            raise CustomException(
                msg="合约已归档，跟踪记录只读", code=RET.CONFLICT.code
            )
        targets = {target["id"]: target for target in await self._targets(contract)}
        unknown = [
            item.contract_target_id
            for item in data.items
            if item.contract_target_id not in targets
        ]
        if unknown:
            raise CustomException(
                msg=f"指标不属于该部门已签约合约：{'、'.join(str(item) for item in unknown)}",
                code=RET.PARAMERR.code,
            )

        existing = {
            row.contract_target_id: row
            for row in (
                await self.db.execute(
                    select(ContractTrackingModel).where(
                        ContractTrackingModel.period_id == period.id,
                        ContractTrackingModel.dept_id == dept.id,
                        ContractTrackingModel.quarter == data.quarter,
                        ContractTrackingModel.is_deleted.is_(False),
                    )
                )
            )
            .scalars()
            .all()
        }
        now = datetime.now(UTC)
        for item in data.items:
            row = existing.get(item.contract_target_id)
            if row is None:
                row = ContractTrackingModel(
                    period_id=period.id,
                    dept_id=dept.id,
                    contract_id=contract.id,
                    contract_target_id=item.contract_target_id,
                    index_name=targets[item.contract_target_id]["index_name"],
                    quarter=data.quarter,
                    revisions=[],
                    created_id=self._user_id,
                    updated_id=self._user_id,
                )
                self.db.add(row)
                existing[item.contract_target_id] = row
            row.plan_content = item.plan_content
            row.actual_progress = item.actual_progress
            row.completion_rate = item.completion_rate
            row.status = "submitted" if data.submit else "draft"
            row.submitted_at = now if data.submit else row.submitted_at
            row.updated_id = self._user_id
            row.revisions = [
                *(row.revisions or []),
                {
                    "operator_id": self._user_id,
                    "operator_name": self._user_name,
                    "operated_time": now.isoformat(),
                    "plan_content": item.plan_content,
                    "actual_progress": item.actual_progress,
                    "completion_rate": _decimal_text(item.completion_rate),
                    "submitted": data.submit,
                },
            ]
        await self.db.flush()
        await record_audit_log(
            self.db,
            operator_id=self._user_id,
            operator_name=self._user_name,
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_SUBMIT if data.submit else AUDIT_TYPE_UPDATE,
            target_type="contract_tracking",
            target_id=contract.id,
            target_name=f"{dept.name}-{period.period_code}",
            change_summary=f"{period.period_code} {data.quarter} 季度监控：{len(data.items)} 项指标"
            + ("（提交）" if data.submit else "（保存）"),
            after_data={
                "period_code": period.period_code,
                "dept_id": dept.id,
                "quarter": data.quarter,
                "items": [item.model_dump(mode="json") for item in data.items],
            },
        )
        return await self.list(
            period_code=period.period_code, dept_id=dept.id, quarter=data.quarter
        )


__all__ = ["ContractTrackingService", "_quarter_options"]
