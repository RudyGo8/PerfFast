"""P9.1 统一分析上下文：一次加载周期、汇总、评价、数据需求与指标元数据。

统计口径：
- **已生效**只包含 ``EVALUATED_SUMMARY_STATUSES``（已按规则算出结果）；
- **待评价 / 草稿 / 缺失**单独计数，绝不与已生效数据混合参与均值、达成率或排名；
- 所有查询都先经 ``SummaryService`` 的角色校验与 ``resolve_scope_dept_ids`` 数据范围过滤；
- 得分字段按 ``OBJECT_PERF_SUMMARY`` 字段权限判断，受限时只输出计数，不输出分数。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import OBJECT_PERF_SUMMARY
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.demand.demand_schema import DataDemandOutSchema, DataDemandQueryParam
from app.modules.perf.demand.demand_service import DataDemandService
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.field_perm_service import effective_field_permissions
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, SelfEvalModel
from app.modules.perf.review.schema import EvaluationDeptResultSchema, EvaluationResultItemSchema
from app.modules.perf.review.service import (
    EVALUATED_SUMMARY_STATUSES,
    SUMMARY_VIEW_ROLES,
    ReviewService,
    SummaryService,
    _jsonable,
)
from app.modules.system.dept.model import DeptModel

from .schema import AnalyticsCountsOut

ZERO_STATUSES = frozenset({"not_evaluated"})
DRAFT_STATUSES = frozenset({"rule_missing"})
# 分析只读取这些状态；其余状态按缺口展示，不参与统计。
ANALYTICS_STATUS_SCOPE: tuple[str, ...] = (
    *sorted(EVALUATED_SUMMARY_STATUSES),
    "pending_evaluation",
    "rule_missing",
    "not_evaluated",
)
DEMAND_PAGE_SIZE = 500


def _ts(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


@dataclass
class AnalysisContext:
    """一次分析所需的真实数据；所有派生结果都只从这里取数。"""

    auth: AuthSchema
    db: AsyncSession
    period: PeriodModel
    rows: list[PerfSummaryModel]
    evaluations: dict[int, EvaluationDeptResultSchema]
    levels: dict[str, str]
    rule: Any | None
    dept_id: int | None
    org_type: str
    dept_name: str
    warnings: list[str] = field(default_factory=list)
    _demands: list[DataDemandOutSchema] | None = None
    _targets: dict[int, list[ContractTargetModel]] | None = None
    _index_meta: dict[str, dict[str, Any]] | None = None
    _index_by_name: dict[str, dict[str, Any]] | None = None
    cache: dict[str, Any] = field(default_factory=dict)

    # ---------- 状态分层 ----------

    @property
    def effective_rows(self) -> list[PerfSummaryModel]:
        return [row for row in self.rows if row.status in EVALUATED_SUMMARY_STATUSES]

    @property
    def pending_rows(self) -> list[PerfSummaryModel]:
        return [row for row in self.rows if row.status == "pending_evaluation"]

    @property
    def draft_rows(self) -> list[PerfSummaryModel]:
        return [row for row in self.rows if row.status in DRAFT_STATUSES]

    @property
    def missing_rows(self) -> list[PerfSummaryModel]:
        return [row for row in self.rows if row.status in ZERO_STATUSES]

    @property
    def field_restricted(self) -> bool:
        return any(
            self.levels.get(code) == "hidden"
            for code in ("compositeScore", "finalScore", "ranking")
        )

    # ---------- 评价明细 ----------

    def items(self, dept_id: int | None = None) -> list[EvaluationResultItemSchema]:
        result: list[EvaluationResultItemSchema] = []
        for current_dept, evaluation in self.evaluations.items():
            if dept_id is not None and current_dept != dept_id:
                continue
            result.extend(evaluation.items)
        return result

    def items_with_dept(self) -> list[tuple[int, str, EvaluationResultItemSchema]]:
        """(部门ID, 部门名, 指标行)，供跨部门达成率与贡献分析。"""
        result: list[tuple[int, str, EvaluationResultItemSchema]] = []
        for dept_id, evaluation in self.evaluations.items():
            for item in evaluation.items:
                result.append((dept_id, evaluation.dept_name or "", item))
        return result

    # ---------- 懒加载：需求 / 合约指标 / 指标元数据 ----------

    async def demands(self) -> list[DataDemandOutSchema]:
        if self._demands is None:
            result = await DataDemandService(self.auth, self.db).page(
                1,
                DEMAND_PAGE_SIZE,
                DataDemandQueryParam(period_code=self.period.period_code),
            )
            self._demands = list(result.items)
            if result.total > len(self._demands):
                self.warnings.append(
                    f"数据需求超过单次分析上限（{DEMAND_PAGE_SIZE} 条），覆盖分析仅包含前 {DEMAND_PAGE_SIZE} 条"
                )
        return self._demands

    async def targets_by_dept(self) -> dict[int, list[ContractTargetModel]]:
        """按部门取当前周期合约指标：覆盖分析以合约指标为准，不依赖是否已自评。"""
        if self._targets is None:
            scope = await resolve_scope_dept_ids(self.auth, self.db, period_id=self.period.id)
            stmt = (
                select(ContractModel.id, ContractModel.dept_id, ContractTargetModel)
                .join(ContractTargetModel, ContractTargetModel.contract_id == ContractModel.id)
                .where(
                    ContractModel.period_id == self.period.id,
                    ContractModel.is_deleted.is_(False),
                    ContractTargetModel.is_deleted.is_(False),
                )
                .order_by(ContractModel.dept_id.asc(), ContractTargetModel.seq.asc(), ContractTargetModel.id.asc())
            )
            if scope is not None:
                stmt = stmt.where(ContractModel.dept_id.in_(scope))
            grouped: dict[int, list[ContractTargetModel]] = {}
            latest_contract: dict[int, int] = {}
            for contract_id, dept_id, target in (await self.db.execute(stmt)).all():
                # 同部门存在多份合约时只取最新一份，与汇总详情的合约口径一致
                current = latest_contract.get(dept_id)
                if current is None or contract_id > current:
                    latest_contract[dept_id] = contract_id
                grouped.setdefault(dept_id, []).append(target)
            self._targets = {
                dept_id: [target for target in targets if target.contract_id == latest_contract[dept_id]]
                for dept_id, targets in grouped.items()
            }
        return self._targets

    async def index_meta(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """按指标 UUID / 名称加载属性、取数源、分类与版本；只读。"""
        if self._index_meta is not None and self._index_by_name is not None:
            return self._index_meta, self._index_by_name
        uuids = {
            item.index_library_uuid
            for _dept, _name, item in self.items_with_dept()
            if item.index_library_uuid
        }
        for targets in (await self.targets_by_dept()).values():
            uuids.update(target.index_library_uuid for target in targets if target.index_library_uuid)
        meta: dict[str, dict[str, Any]] = {}
        by_name: dict[str, dict[str, Any]] = {}
        if uuids:
            rows = (
                await self.db.execute(
                    select(IndexLibraryModel).where(
                        IndexLibraryModel.uuid.in_(uuids), IndexLibraryModel.is_deleted.is_(False)
                    )
                )
            ).scalars().all()
            for row in rows:
                payload = _index_payload(row)
                meta[row.uuid] = payload
                by_name.setdefault(row.name, payload)
        self._index_meta, self._index_by_name = meta, by_name
        return meta, by_name

    async def dept_names(self) -> dict[int, str]:
        ids = {row.dept_id for row in self.rows} | set((await self.targets_by_dept()).keys())
        if not ids:
            return {}
        return dict(
            (
                await self.db.execute(
                    select(DeptModel.id, DeptModel.name).where(
                        DeptModel.id.in_(ids), DeptModel.is_deleted.is_(False)
                    )
                )
            ).all()
        )

    async def self_eval_draft_count(self) -> int:
        """草稿自评行数量：只用于缺口说明，不进入得分统计。"""
        stmt = select(func.count()).select_from(SelfEvalModel).where(
            SelfEvalModel.period_id == self.period.id,
            SelfEvalModel.is_deleted.is_(False),
            SelfEvalModel.status.in_(("draft", "rejected")),
        )
        scope = await resolve_scope_dept_ids(self.auth, self.db, period_id=self.period.id)
        if scope is not None:
            stmt = stmt.where(SelfEvalModel.dept_id.in_(scope))
        if self.dept_id is not None:
            stmt = stmt.where(SelfEvalModel.dept_id == self.dept_id)
        return int(await self.db.scalar(stmt) or 0)

    # ---------- 版本 ----------

    def data_version(self) -> str:
        """数据快照摘要：身份/范围之外的业务数据版本，用于缓存键与报告溯源。"""
        payload = {
            "period": self.period.id,
            "rows": [
                [
                    row.dept_id,
                    row.status,
                    str(row.comprehensive_score),
                    str(row.final_score),
                    _ts(row.updated_time),
                    row.snapshot_version,
                ]
                for row in self.rows
            ],
            "evaluations": [
                [dept_id, _ts(item.updated_at)]
                for dept_id, item in sorted(self.evaluations.items())
            ],
            "rule": [getattr(self.rule, "id", None), _ts(getattr(self.rule, "updated_time", None))],
        }
        canonical = json.dumps(_jsonable(payload), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _index_payload(row: IndexLibraryModel) -> dict[str, Any]:
    return {
        "index_id": row.id,
        "index_uuid": row.uuid,
        "index_name": row.name,
        "code": row.code or "",
        "index_type": row.index_type or "",
        "category": row.category or "",
        "attribute": row.attribute or "",
        "definition": row.definition or "",
        "target_ref": row.target_ref or "",
        "history": row.history or "",
        "version": row.version,
        "status": row.status,
        "source_dept_id": row.source_dept_id,
        "owner_dept_name": row.owner_dept_name or "",
        "unit": guess_unit(row.definition or row.target_ref or ""),
    }


def guess_unit(text: str) -> str:
    """指标定义/目标参考里出现单位时回填；没有就不猜。"""
    for unit in ("万元", "亿元", "小时", "分钟", "GB", "个", "项", "人", "天", "次", "分", "件", "台", "套", "份", "元", "%"):
        if unit in (text or ""):
            return unit
    return ""


async def load_summary_rows(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    period_id: int,
    dept_id: int | None = None,
    org_type: str | None = None,
) -> list[PerfSummaryModel]:
    """当前身份可见的绩效汇总行；概览与工作台评价完成率共用这一口径。"""
    scope = await resolve_scope_dept_ids(auth, db, period_id=period_id)
    stmt = select(PerfSummaryModel).where(
        PerfSummaryModel.period_id == period_id,
        PerfSummaryModel.is_deleted.is_(False),
    )
    if scope is not None:
        stmt = stmt.where(PerfSummaryModel.dept_id.in_(scope))
    if dept_id is not None:
        if scope is not None and dept_id not in scope:
            raise CustomException(msg="无权查看该部门的绩效数据", code=RET.FORBIDDEN.code)
        stmt = stmt.where(PerfSummaryModel.dept_id == dept_id)
    if org_type:
        stmt = stmt.where(PerfSummaryModel.org_type == org_type)
    return list((await db.execute(stmt.order_by(PerfSummaryModel.dept_id.asc()))).scalars().all())


def status_counts(rows: list[PerfSummaryModel]) -> AnalyticsCountsOut:
    """汇总行 → 状态分层计数；概览与工作台共用，避免两处各算一遍。"""
    return AnalyticsCountsOut(
        total=len(rows),
        effective=sum(row.status in EVALUATED_SUMMARY_STATUSES for row in rows),
        pending=sum(row.status == "pending_evaluation" for row in rows),
        draft=sum(row.status in DRAFT_STATUSES for row in rows),
        missing=sum(row.status in ZERO_STATUSES for row in rows),
    )


async def load_context(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    period_code: str | None = None,
    dept_id: int | None = None,
    org_type: str | None = None,
    require_summary_roles: bool = True,
) -> AnalysisContext:
    """加载并校验分析上下文；角色与数据范围全部复用汇总服务口径。

    ``require_summary_roles=False`` 只给数据治理（质量/覆盖/需求建议）使用：
    这些能力读取指标、需求与评价明细，但不输出汇总分数，因此不要求绩效汇总角色。
    """
    summary = SummaryService(auth, db)
    if require_summary_roles:
        await summary._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效分析")
    period = await summary._get_period(period_code)

    rows = await load_summary_rows(
        auth, db, period_id=period.id, dept_id=dept_id, org_type=org_type
    )

    warnings: list[str] = []
    if dept_id is not None and not rows:
        # 部门在授权范围内但本期还没有汇总行：仍然给出「缺失」结论，而不是 404。
        exists = await db.scalar(
            select(DeptModel.id).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        )
        if exists is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
    if org_type and not rows:
        warnings.append(f"组织类型「{org_type}」在 {period.period_code} 没有汇总记录")

    review = ReviewService(auth, db)
    evaluation_result = await review.evaluation_result(period.period_code, dept_id=dept_id)
    evaluations = {item.dept_id: item for item in evaluation_result.depts}
    if org_type:
        evaluations = {
            key: item for key, item in evaluations.items() if item.org_type == org_type
        }

    levels = await effective_field_permissions(db, auth, OBJECT_PERF_SUMMARY)
    rule = await summary._load_rule(period.id)
    dept_name = ""
    if dept_id is not None:
        dept_name = next((item.dept_name for item in evaluations.values()), "") or (
            rows[0].dept_name if rows else ""
        )
    return AnalysisContext(
        auth=auth,
        db=db,
        period=period,
        rows=rows,
        evaluations=evaluations,
        levels=levels,
        rule=rule,
        dept_id=dept_id,
        org_type=org_type or "",
        dept_name=dept_name,
        warnings=warnings,
    )


async def load_period_series(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    period: PeriodModel,
    dept_id: int | None,
    limit: int,
) -> list[PeriodModel]:
    """取当前周期及之前可比的考核周期（默认按结束日期倒序），排除测试周期。"""
    stmt = select(PeriodModel).where(
        PeriodModel.is_deleted.is_(False),
        PeriodModel.status == 0,
    )
    if period.end_date is not None:
        stmt = stmt.where(
            (PeriodModel.end_date <= period.end_date) | (PeriodModel.end_date.is_(None))
        )
    rows = list(
        (await db.execute(stmt.order_by(PeriodModel.end_date.desc().nullslast(), PeriodModel.id.desc())))
        .scalars()
        .all()
    )
    result: list[PeriodModel] = []
    for item in rows:
        if "测试" in (item.name or "") or item.period_code.startswith("T"):
            continue
        if item.id == period.id:
            result.insert(0, item)
        else:
            result.append(item)
        if len(result) >= limit:
            break
    if not any(item.id == period.id for item in result):
        result.insert(0, period)
    return result


__all__ = [
    "ANALYTICS_STATUS_SCOPE",
    "AnalysisContext",
    "guess_unit",
    "load_context",
    "load_period_series",
]
