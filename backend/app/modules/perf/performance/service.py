"""P8 组织绩效汇总 · 详情 / 校验 / 冻结快照 / 历史版本服务。

设计参考（只借鉴结构，不引入依赖）：
- ERPNext `Appraisal.calculate_total`：权重合计必须为 100%，加权得分 = 得分 × 权重 / 100；
  此处只做「口径校验」，不改变既有汇总计算；
- Frappe `Version`：每次冻结独立存一条 JSON 快照；OpenMetadata `entityHistory`：版本按新→旧展示；
- Frappe `reportview`：列表/统计共用同一组筛选条件，分页与计数同口径；
- Apache Superset `QueryContext`：报表定义（规则）与结果上下文（快照）分开保存，结果可重放。

边界：评价结果统一通过 P7 的 `contract-evaluation/v1` 契约取数（`ReviewService.evaluation_result`），
本模块不直接读评价表；合约信息只读 P5 表用于展示与关联校验。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import AUDIT_TYPE_UPDATE, OBJECT_PERF_SUMMARY
from app.modules.perf.contract.contract_service import SIGN_BOTH
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.contract.workflow import STATUS_CEO_APPROVED
from app.modules.perf.org.field_perm_service import effective_field_permissions
from app.modules.perf.org.scope import period_accessible
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, PerfSummaryRuleModel
from app.modules.perf.review.schema import (
    EVALUATION_RESULT_CONTRACT_VERSION,
    EvaluationDeptResultSchema,
    SummaryCeoReviewSchema,
    SummaryItemSchema,
)
from app.modules.perf.review.service import (
    EVALUATED_SUMMARY_STATUSES,
    HUNDRED,
    SUMMARY_CALC_ROLES,
    SUMMARY_VIEW_ROLES,
    ZERO,
    ReviewService,
    SummaryService,
    _jsonable,
    quantize,
    to_decimal,
)

from .model import PerfSummarySnapshotModel
from .schema import (
    EvaluationContractSchema,
    EvaluationContractTargetSchema,
    PerformanceAnomalySchema,
    PerformanceConfirmResultSchema,
    PerformanceDetailSchema,
    PerformanceSnapshotListSchema,
    PeriodOverviewSchema,
    SnapshotBriefSchema,
    SnapshotDetailSchema,
    ValidationItemSchema,
    ValidationReportSchema,
)

# 快照类型：与汇总状态机一一对应，历史页按类型展示
SNAPSHOT_MANUAL = "manual"
SNAPSHOT_COO = "coo_reviewed"
SNAPSHOT_CEO = "ceo_reviewed"
SNAPSHOT_ARCHIVED = "archived"

# 异常编码（前端按编码适配展示，不依赖中文文案）
ANOMALY_RULE_MISSING = "RULE_MISSING"
ANOMALY_NOT_EVALUATED = "NOT_EVALUATED"
ANOMALY_PENDING_EVALUATION = "PENDING_EVALUATION"
ANOMALY_EVALUATION_NOT_FINALIZED = "EVALUATION_NOT_FINALIZED"
ANOMALY_PRESENTATION_MISSING = "PRESENTATION_MISSING"
ANOMALY_CONTRACT_MISSING = "CONTRACT_MISSING"
ANOMALY_CONTRACT_NOT_SIGNED = "CONTRACT_NOT_SIGNED"
ANOMALY_WEIGHT_SUM_INVALID = "WEIGHT_SUM_INVALID"
ANOMALY_INDICATOR_WEIGHT_INVALID = "INDICATOR_WEIGHT_INVALID"
ANOMALY_PBC_MISSING = "PBC_MISSING"
ANOMALY_FINAL_OUT_OF_RANGE = "FINAL_OUT_OF_RANGE"
ANOMALY_ADJUST_REASON_MISSING = "ADJUST_REASON_MISSING"
ANOMALY_STALE_RESULT = "STALE_RESULT"
ANOMALY_ARCHIVE_WITHOUT_SNAPSHOT = "ARCHIVE_WITHOUT_SNAPSHOT"
ANOMALY_ARCHIVE_UNCONFIRMED = "ARCHIVE_UNCONFIRMED"
ANOMALY_RANK_DUPLICATE = "RANK_DUPLICATE"


def _ts(value: datetime | None) -> float | None:
    """跨 SQLite/PostgreSQL 的时间比较：naive 时间按 UTC 解释。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.timestamp()


def _parse_org_range(value: str | None) -> tuple[Decimal, Decimal] | None:
    """解析「0.8-1.3」形式的赋分区间；非法格式返回 None（不臆造上下限）。"""
    parts = (value or "").split("-")
    if len(parts) != 2:
        return None
    try:
        low, high = Decimal(parts[0].strip()), Decimal(parts[1].strip())
    except ArithmeticError:
        return None
    return (low, high) if low <= high else None


def _checksum(payload: dict[str, Any]) -> str:
    """规范化 JSON 的 SHA-256，用于校验快照内容未被改写。"""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _row_dict(row: PerfSummaryModel) -> dict[str, Any]:
    """汇总行 → 列名到值的字典（快照不依赖 ORM 后续字段增减）。"""
    return {column.name: _jsonable(getattr(row, column.name)) for column in row.__table__.columns}


def _rule_dict(rule: PerfSummaryRuleModel | None) -> dict[str, Any] | None:
    if rule is None:
        return None
    return {column.name: _jsonable(getattr(rule, column.name)) for column in rule.__table__.columns}


class PerformanceService:
    """组织绩效汇总结果服务：详情、校验、确认、冻结、历史。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        # 复用既有汇总服务：角色校验、规则读取、派生口径只有一份实现
        self.summary = SummaryService(auth, db)

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    @property
    def _user_name(self) -> str:
        return (self.auth.user.name or "") if self.auth.user else ""

    async def _ensure_view(self) -> None:
        await self.summary._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效汇总")

    # ==================== 周期概览（历史周期查询） ====================

    async def periods(self) -> list[PeriodOverviewSchema]:
        """一次查询返回所有周期的汇总进度，供历史周期切换。"""
        await self._ensure_view()
        periods = [
            period
            for period in (
                await self.db.execute(
                    select(PeriodModel)
                    .where(PeriodModel.is_deleted.is_(False), PeriodModel.status == 0)
                    .order_by(PeriodModel.start_date.desc().nullslast(), PeriodModel.id.desc())
                )
            ).scalars().all()
            # 历史周期只展示真实考核周期；合约测试生成的 T+哈希 周期不进业务页面
            if "测试" not in (period.name or "") and not period.period_code.startswith("T")
        ]
        if not periods:
            return []

        period_ids = [period.id for period in periods]
        count_rows = (
            await self.db.execute(
                select(
                    PerfSummaryModel.period_id,
                    PerfSummaryModel.status,
                    func.count().label("count"),
                    func.max(PerfSummaryModel.updated_time).label("updated_time"),
                )
                .where(PerfSummaryModel.period_id.in_(period_ids), PerfSummaryModel.is_deleted.is_(False))
                .group_by(PerfSummaryModel.period_id, PerfSummaryModel.status)
            )
        ).all()
        stats: dict[int, dict[str, Any]] = {}
        for period_id, status, count, updated_time in count_rows:
            item = stats.setdefault(period_id, {"statuses": {}, "updated_time": None})
            item["statuses"][status] = int(count)
            if updated_time is not None and (item["updated_time"] is None or _ts(updated_time) > _ts(item["updated_time"])):
                item["updated_time"] = updated_time

        version_rows = (
            await self.db.execute(
                select(
                    PerfSummarySnapshotModel.period_id,
                    func.max(PerfSummarySnapshotModel.version).label("latest_version"),
                )
                .where(
                    PerfSummarySnapshotModel.period_id.in_(period_ids),
                    PerfSummarySnapshotModel.is_deleted.is_(False),
                )
                .group_by(PerfSummarySnapshotModel.period_id)
            )
        ).all()
        versions = {period_id: int(version) for period_id, version in version_rows if version is not None}

        # 规则是否配置：周期规则优先，缺失回落全局默认规则；权重合计为 0 视为未配置
        rules = (
            await self.db.execute(
                select(PerfSummaryRuleModel).where(PerfSummaryRuleModel.is_deleted.is_(False))
            )
        ).scalars().all()
        rule_by_period = {rule.period_id: rule for rule in rules}
        global_rule = rule_by_period.get(None)

        result: list[PeriodOverviewSchema] = []
        for period in periods:
            item = stats.get(period.id, {"statuses": {}, "updated_time": None})
            statuses: dict[str, int] = item["statuses"]
            rule = rule_by_period.get(period.id) or global_rule
            total = sum(statuses.values())
            result.append(
                PeriodOverviewSchema(
                    period_id=period.id,
                    period_code=period.period_code,
                    period_name=period.name or period.period_code,
                    start_date=period.start_date,
                    end_date=period.end_date,
                    is_current=bool(period.is_current),
                    total_count=total,
                    evaluated_count=sum(count for status, count in statuses.items() if status in EVALUATED_SUMMARY_STATUSES),
                    archived_count=statuses.get("archived", 0),
                    pending_count=statuses.get("not_evaluated", 0) + statuses.get("pending_evaluation", 0),
                    latest_version=versions.get(period.id),
                    last_updated=item["updated_time"],
                    rule_configured=rule is not None and _weights_sum(rule) > ZERO,
                )
            )
        return result

    # ==================== 批量取数 ====================

    async def _contract_map(self, period_id: int) -> dict[int, ContractModel]:
        rows = (
            await self.db.execute(
                select(ContractModel)
                .where(ContractModel.period_id == period_id, ContractModel.is_deleted.is_(False))
                .order_by(ContractModel.id.desc())
            )
        ).scalars().all()
        result: dict[int, ContractModel] = {}
        for row in rows:
            result.setdefault(row.dept_id, row)
        return result

    async def _evaluation_map(self, period_code: str) -> dict[int, EvaluationDeptResultSchema]:
        """P7 `contract-evaluation/v1` 按部门索引；P8 不直接读评价表。"""
        result = await ReviewService(self.auth, self.db).evaluation_result(period_code=period_code)
        return {item.dept_id: item for item in result.depts}

    async def _targets_by_contract(self, contract_ids: Iterable[int]) -> dict[int, list[ContractTargetModel]]:
        ids = list({contract_id for contract_id in contract_ids if contract_id})
        if not ids:
            return {}
        rows = (
            await self.db.execute(
                select(ContractTargetModel)
                .where(ContractTargetModel.contract_id.in_(ids), ContractTargetModel.is_deleted.is_(False))
                .order_by(ContractTargetModel.seq.asc(), ContractTargetModel.id.asc())
            )
        ).scalars().all()
        result: dict[int, list[ContractTargetModel]] = {}
        for row in rows:
            result.setdefault(row.contract_id, []).append(row)
        return result

    async def _archived_depts(self, period_id: int) -> set[int]:
        rows = (
            await self.db.execute(
                select(PerfSummarySnapshotModel.dept_id)
                .where(
                    PerfSummarySnapshotModel.period_id == period_id,
                    PerfSummarySnapshotModel.kind == SNAPSHOT_ARCHIVED,
                    PerfSummarySnapshotModel.is_deleted.is_(False),
                )
                .distinct()
            )
        ).scalars().all()
        return set(rows)

    # ==================== 合约 / 评价输出 ====================

    @staticmethod
    def _contract_out(contract: ContractModel | None, targets: Sequence[ContractTargetModel]) -> EvaluationContractSchema | None:
        if contract is None:
            return None
        return EvaluationContractSchema(
            id=contract.id,
            uuid=contract.uuid,
            version_no=contract.version_no,
            dept_id=contract.dept_id,
            dept_name=contract.dept_name,
            owner_name=contract.owner_name,
            emt_name=contract.emt_name,
            party_a_name=contract.party_a_name,
            approval_status=contract.approval_status,
            sign_status=contract.sign_status,
            signed_time=contract.signed_time,
            target_count=len(targets),
            total_weight=quantize(sum((to_decimal(target.weight) for target in targets), ZERO)),
        )

    @staticmethod
    def _target_out(target: ContractTargetModel) -> EvaluationContractTargetSchema:
        return EvaluationContractTargetSchema(
            id=target.id,
            seq=target.seq,
            index_name=target.index_name or "",
            index_type=target.index_type or "",
            weight=target.weight,
            cap_score=target.cap_score,
            source=target.source or "",
            index_library_uuid=target.index_library_uuid,
            strategy_name=target.strategy_name,
        )

    # ==================== 结果校验 ====================

    def _anomalies(
        self,
        row: PerfSummaryModel,
        *,
        rule: PerfSummaryRuleModel | None,
        evaluation: EvaluationDeptResultSchema | None,
        contract: ContractModel | None,
        has_archived_snapshot: bool,
        rank_duplicate: bool = False,
    ) -> list[PerformanceAnomalySchema]:
        """单行校验：只提示问题，不改变任何结果。"""
        items: list[PerformanceAnomalySchema] = []

        def add(code: str, severity: str, message: str, field: str | None = None) -> None:
            items.append(PerformanceAnomalySchema(code=code, severity=severity, message=message, field=field))

        score = evaluation.score_review if evaluation is not None else None
        presentation = evaluation.presentation if evaluation is not None else None
        evaluated = row.status in EVALUATED_SUMMARY_STATUSES
        if row.status == "rule_missing":
            add(ANOMALY_RULE_MISSING, "warning", "计算规则未配置，拉平/加速/封顶/PBC 均为空", "rule")
        elif row.status == "not_evaluated":
            add(ANOMALY_NOT_EVALUATED, "warning", "部门尚未发起评价，不计入正式结果", "status")
        elif row.status == "pending_evaluation":
            add(ANOMALY_PENDING_EVALUATION, "warning", "评价流程未完成，不计入正式结果", "status")

        if evaluated:
            if score is None or score.status != "finalized":
                add(ANOMALY_EVALUATION_NOT_FINALIZED, "error", "汇总已计分但得分评审尚未完成，结果可能过期", "contract_final_score")
            if presentation is None:
                add(ANOMALY_PRESENTATION_MISSING, "warning", "未录入述职打分，三维得分按 0 参与计算", "goal_score")
            if evaluation is None or evaluation.contract is None:
                add(ANOMALY_CONTRACT_MISSING, "warning", "评价契约未返回签约快照版本，无法追溯指标明细", "contract_id")
            elif contract is not None and (
                contract.approval_status != STATUS_CEO_APPROVED or contract.sign_status != SIGN_BOTH
            ):
                add(ANOMALY_CONTRACT_NOT_SIGNED, "warning", "合约未完成审批/双方签署，评价依据不完整", "contract_id")

            if rule is not None and not _weight_matches(_weights_sum(rule)):
                add(ANOMALY_WEIGHT_SUM_INVALID, "error", f"综合得分权重合计为 {_weights_sum(rule)}%，不等于 100%", "rule")
            if rule is not None and row.pbc_grade is None:
                add(ANOMALY_PBC_MISSING, "warning", "规则已配置但未产生 PBC 结果", "pbc_grade")
            if evaluation is not None and evaluation.items:
                indicator_weight = sum((to_decimal(item.weight) for item in evaluation.items), ZERO)
                if not _weight_matches(indicator_weight):
                    add(ANOMALY_INDICATOR_WEIGHT_INVALID, "warning", f"评价指标权重合计为 {indicator_weight}%，不等于 100%", "evaluation.items")

            range_value = _parse_org_range(row.org_score_range)
            if range_value is not None and row.final_score is not None:
                low, high = range_value
                if not (low <= to_decimal(row.final_score) <= high):
                    add(
                        ANOMALY_FINAL_OUT_OF_RANGE,
                        "warning",
                        f"最终得分 {row.final_score} 超出赋分区间 {row.org_score_range}",
                        "final_score",
                    )

            records = row.adjustment_records or {}
            adjust_fields = {
                "emtAdjust": row.emt_adjust,
                "teamAdjust": row.team_adjust,
                "aiAdjust": row.ai_adjust,
                "ceoAdjust": row.ceo_adjust,
            }
            for key, value in adjust_fields.items():
                if to_decimal(value) == ZERO:
                    continue
                record = records.get(key) if isinstance(records, dict) else None
                if not isinstance(record, dict) or not str(record.get("reason") or "").strip():
                    add(ANOMALY_ADJUST_REASON_MISSING, "warning", f"{key} 有调整值但未填写原因", key)
                    break

            if (
                evaluation is not None
                and _ts(evaluation.updated_at) is not None
                and _ts(row.updated_time) is not None
                and _ts(evaluation.updated_at) > _ts(row.updated_time)
            ):
                add(ANOMALY_STALE_RESULT, "warning", "评价结果晚于汇总重算时间，建议重新计算", "updated_at")

        if row.status == "archived":
            records = row.adjustment_records if isinstance(row.adjustment_records, dict) else {}
            if not has_archived_snapshot:
                add(ANOMALY_ARCHIVE_WITHOUT_SNAPSHOT, "error", "已归档但缺少归档快照，无法按版本回看", "snapshot_version")
            if records.get("archiveSource") != "calibrated" and not (row.coo_reviewed_at and row.ceo_reviewed_at):
                add(ANOMALY_ARCHIVE_UNCONFIRMED, "error", "已归档但 COO/CEO 核定记录不完整", "status")
        if rank_duplicate:
            add(ANOMALY_RANK_DUPLICATE, "warning", "同组织类型存在重复排名", "rank")
        return items

    def _group_context(
        self,
        rows: Sequence[PerfSummaryModel],
        contracts: dict[int, ContractModel],
        evaluations: dict[int, EvaluationDeptResultSchema],
        archived_depts: set[int],
        rule: PerfSummaryRuleModel | None,
    ) -> dict[str, Any]:
        """批量校验上下文：重复排名按组一次性算好，避免逐行查询。"""
        rank_keys = {(row.org_type, row.rank) for row in rows if row.rank is not None}
        duplicate_ranks = {key for key in rank_keys if sum(1 for row in rows if (row.org_type, row.rank) == key) > 1}
        return {
            "rows": rows,
            "contracts": contracts,
            "evaluations": evaluations,
            "archived_depts": archived_depts,
            "rule": rule,
            "duplicate_ranks": duplicate_ranks,
        }

    async def validation(self, period_code: str) -> ValidationReportSchema:
        """整周期结果校验（列表/快照共用同一套异常规则）。"""
        await self._ensure_view()
        period = await self.summary._get_period(period_code)
        rows = (
            await self.db.execute(
                select(PerfSummaryModel)
                .where(PerfSummaryModel.period_id == period.id, PerfSummaryModel.is_deleted.is_(False))
                .order_by(PerfSummaryModel.org_type.asc(), PerfSummaryModel.rank.asc().nullslast())
            )
        ).scalars().all()
        rule = await self.summary._load_rule(period.id)
        context = self._group_context(
            rows,
            await self._contract_map(period.id),
            await self._evaluation_map(period.period_code),
            await self._archived_depts(period.id),
            rule,
        )
        items: list[ValidationItemSchema] = []
        error_count = warning_count = 0
        for row in rows:
            anomalies = self._anomalies(
                row,
                rule=rule,
                evaluation=context["evaluations"].get(row.dept_id),
                contract=context["contracts"].get(row.dept_id),
                has_archived_snapshot=row.dept_id in context["archived_depts"],
                rank_duplicate=(row.org_type, row.rank) in context["duplicate_ranks"] if row.rank is not None else False,
            )
            for anomaly in anomalies:
                items.append(
                    ValidationItemSchema(
                        **anomaly.model_dump(),
                        dept_id=row.dept_id,
                        dept_name=row.dept_name,
                    )
                )
                if anomaly.severity == "error":
                    error_count += 1
                else:
                    warning_count += 1
        items.sort(key=lambda item: (item.severity != "error", item.dept_id or 0, item.code))
        return ValidationReportSchema(
            period_code=period.period_code,
            checked_count=len(rows),
            error_count=error_count,
            warning_count=warning_count,
            items=items,
        )

    # ==================== 详情 ====================

    async def detail(self, id: int) -> PerformanceDetailSchema:
        """部门绩效详情：汇总结果 + 合约/评价稳定关联 + 校验 + 版本。"""
        await self._ensure_view()
        row, period_code = await self.summary._get_summary_row(id)
        rule = await self.summary._load_rule(row.period_id)
        contract_map = await self._contract_map(row.period_id)
        contract = contract_map.get(row.dept_id)
        if row.contract_id:
            linked = await self.db.get(ContractModel, row.contract_id)
            if linked is not None and not linked.is_deleted:
                contract = linked
        targets = (await self._targets_by_contract([contract.id])).get(contract.id, []) if contract is not None else []
        evaluation = (await self._evaluation_map(period_code)).get(row.dept_id)

        versions = await self._history_rows(row.period_id, dept_id=row.dept_id)
        group_rows = (
            await self.db.execute(
                select(PerfSummaryModel.id, PerfSummaryModel.rank)
                .where(
                    PerfSummaryModel.period_id == row.period_id,
                    PerfSummaryModel.org_type == row.org_type,
                    PerfSummaryModel.is_deleted.is_(False),
                )
            )
        ).all()
        rank_duplicate = row.rank is not None and sum(1 for _id, rank in group_rows if rank == row.rank) > 1
        anomalies = self._anomalies(
            row,
            rule=rule,
            evaluation=evaluation,
            contract=contract,
            has_archived_snapshot=any(item.kind == SNAPSHOT_ARCHIVED for item in versions),
            rank_duplicate=rank_duplicate,
        )

        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        restricted = any(levels.get(code) == "hidden" for code in ("compositeScore", "finalScore", "ranking"))
        summary_out: SummaryItemSchema = self.summary._summary_out(row, period_code, None, levels)
        return PerformanceDetailSchema(
            summary=summary_out,
            contract=self._contract_out(contract, targets),
            contract_targets=[self._target_out(target) for target in targets],
            evaluation=None if restricted else evaluation,
            anomalies=anomalies,
            versions=versions,
            rule_configured=rule is not None and _weights_sum(rule) > ZERO,
            restricted=restricted,
        )

    # ==================== 历史版本 ====================

    async def _history_rows(self, period_id: int, *, dept_id: int | None = None) -> list[SnapshotBriefSchema]:
        stmt = select(PerfSummarySnapshotModel).where(
            PerfSummarySnapshotModel.period_id == period_id,
            PerfSummarySnapshotModel.is_deleted.is_(False),
        )
        if dept_id is not None:
            stmt = stmt.where(PerfSummarySnapshotModel.dept_id == dept_id)
        rows = (
            await self.db.execute(
                stmt.order_by(PerfSummarySnapshotModel.version.desc(), PerfSummarySnapshotModel.id.desc())
            )
        ).scalars().all()
        period = await self.db.get(PeriodModel, period_id)
        period_code = period.period_code if period is not None else ""
        return [
            SnapshotBriefSchema(
                id=row.id,
                period_id=row.period_id,
                period_code=period_code,
                dept_id=row.dept_id,
                version=row.version,
                kind=row.kind,
                status=row.status,
                row_count=1,
                checksum=row.checksum,
                note=row.note,
                operator_name=row.operator_name,
                frozen_at=row.frozen_at,
            )
            for row in rows
        ]

    async def history(self, period_code: str, dept_id: int | None = None) -> PerformanceSnapshotListSchema:
        """历史版本列表：按版本聚合成一条（一次核定会冻结全周期部门）。"""
        await self._ensure_view()
        period = await self.summary._get_period(period_code)
        stmt = select(PerfSummarySnapshotModel).where(
            PerfSummarySnapshotModel.period_id == period.id,
            PerfSummarySnapshotModel.is_deleted.is_(False),
        )
        if dept_id is not None:
            stmt = stmt.where(PerfSummarySnapshotModel.dept_id == dept_id)
        rows = (
            await self.db.execute(
                stmt.order_by(PerfSummarySnapshotModel.version.desc(), PerfSummarySnapshotModel.id.desc())
            )
        ).scalars().all()
        versions: dict[int, list[PerfSummarySnapshotModel]] = {}
        for row in rows:
            versions.setdefault(row.version, []).append(row)
        items = [
            SnapshotBriefSchema(
                id=group[0].id,
                period_id=period.id,
                period_code=period.period_code,
                dept_id=dept_id or 0,
                version=version,
                kind=group[0].kind,
                status=group[0].status,
                row_count=len(group),
                checksum=group[0].checksum,
                note=group[0].note,
                operator_name=group[0].operator_name,
                frozen_at=group[0].frozen_at,
            )
            for version, group in versions.items()
        ]
        return PerformanceSnapshotListSchema(period_code=period.period_code, versions=items)

    async def snapshot_detail(self, id: int) -> SnapshotDetailSchema:
        """按快照 ID 读取完整冻结内容（归档后即使上游变化也按快照展示）。"""
        await self._ensure_view()
        row = await self.db.get(PerfSummarySnapshotModel, id)
        if row is None or row.is_deleted:
            raise CustomException(msg="绩效快照不存在", code=RET.NOT_FOUND.code)
        if not await period_accessible(self.auth, self.db, row.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        period = await self.db.get(PeriodModel, row.period_id)
        payload = row.snapshot or {}
        anomalies = [
            PerformanceAnomalySchema(**item)
            for item in payload.get("anomalies", [])
            if isinstance(item, dict) and item.get("code")
        ]
        return SnapshotDetailSchema(
            id=row.id,
            uuid=row.uuid,
            period_id=row.period_id,
            period_code=period.period_code if period is not None else "",
            dept_id=row.dept_id,
            version=row.version,
            kind=row.kind,
            status=row.status,
            row_count=1,
            checksum=row.checksum,
            note=row.note,
            operator_name=row.operator_name,
            frozen_at=row.frozen_at,
            summary=payload.get("summary", {}),
            evaluation=payload.get("evaluation") or {},
            anomalies=anomalies,
        )

    # ==================== 冻结 / 核定 / 归档 ====================

    async def _write_snapshots(
        self,
        period_id: int,
        rows: Sequence[PerfSummaryModel],
        *,
        kind: str,
        note: str = "",
    ) -> int | None:
        """把当前结果冻结为下一个版本；同一周期内版本号串行递增。"""
        if not rows:
            return None
        # 锁周期行，保证并发的 COO/CEO 核定不会拿到同一个版本号
        await self.db.execute(select(PeriodModel.id).where(PeriodModel.id == period_id).with_for_update())
        latest = (
            await self.db.execute(
                select(func.max(PerfSummarySnapshotModel.version)).where(
                    PerfSummarySnapshotModel.period_id == period_id,
                    PerfSummarySnapshotModel.is_deleted.is_(False),
                )
            )
        ).scalar() or 0
        version = int(latest) + 1
        period = await self.db.get(PeriodModel, period_id)
        rule = await self.summary._load_rule(period_id)
        contracts = await self._contract_map(period_id)
        evaluations = await self._evaluation_map(period.period_code) if period is not None else {}
        archived_depts = await self._archived_depts(period_id)
        targets_map = await self._targets_by_contract(contract.id for contract in contracts.values())
        frozen_at = datetime.now(UTC)

        for row in rows:
            # 先落本行版本号再取快照内容：冻结内容里的 snapshot_version 必须指向本次版本，
            # 否则按快照回看时摘要里的版本号会落后一版。
            row.snapshot_version = version
            contract = contracts.get(row.dept_id)
            if row.contract_id:
                linked = await self.db.get(ContractModel, row.contract_id)
                if linked is not None and not linked.is_deleted:
                    contract = linked
            targets = targets_map.get(contract.id, []) if contract is not None else []
            evaluation = evaluations.get(row.dept_id)
            anomalies = self._anomalies(
                row,
                rule=rule,
                evaluation=evaluation,
                contract=contract,
                has_archived_snapshot=row.dept_id in archived_depts or kind == SNAPSHOT_ARCHIVED,
            )
            payload = {
                "contract_version": EVALUATION_RESULT_CONTRACT_VERSION,
                "frozen_at": frozen_at.isoformat(),
                "kind": kind,
                "version": version,
                "period": (
                    {"id": period.id, "period_code": period.period_code, "period_name": period.name}
                    if period is not None
                    else None
                ),
                "summary": _row_dict(row),
                "contract": _jsonable(self._contract_out(contract, targets).model_dump()) if contract is not None else None,
                "contract_targets": [_jsonable(target.model_dump()) for target in (self._target_out(item) for item in targets)],
                "evaluation": (
                    _jsonable({"contract_version": EVALUATION_RESULT_CONTRACT_VERSION, **evaluation.model_dump(mode="json")})
                    if evaluation is not None
                    else None
                ),
                "rule": _rule_dict(rule),
                "anomalies": [_jsonable(item.model_dump()) for item in anomalies],
            }
            self.db.add(
                PerfSummarySnapshotModel(
                    period_id=period_id,
                    dept_id=row.dept_id,
                    summary_id=row.id,
                    version=version,
                    kind=kind,
                    status=row.status,
                    snapshot=payload,
                    checksum=_checksum(payload),
                    note=note or None,
                    operator_id=self._user_id,
                    operator_name=self._user_name,
                    frozen_at=frozen_at,
                    created_id=self._user_id,
                    updated_id=self._user_id,
                )
            )
        await self.db.flush()
        return version

    async def freeze(self, id: int, note: str = "") -> PerformanceConfirmResultSchema:
        """人工冻结单个部门当前结果（不改状态，只留版本）。"""
        await self.summary._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限冻结绩效结果")
        row, period_code = await self.summary._get_summary_row(id)
        if row.status == "archived":
            raise CustomException(msg="已归档结果无需再次冻结", code=RET.PARAMERR.code)
        if row.status in ("not_evaluated", "pending_evaluation"):
            raise CustomException(msg="未/待评价部门不能冻结为正式结果", code=RET.PARAMERR.code)
        version = await self._write_snapshots(row.period_id, [row], kind=SNAPSHOT_MANUAL, note=note)
        await self.summary._audit(
            AUDIT_TYPE_UPDATE,
            "perf_summary",
            row.id,
            row.dept_name,
            f"冻结 {row.dept_name} 绩效结果（V{version}）",
            after_data={"version": version, "note": note},
        )
        return PerformanceConfirmResultSchema(period_code=period_code, count=1, version=version)

    async def coo_review(self, period_code: str, remark: str = "") -> PerformanceConfirmResultSchema:
        """COO 核定 + 冻结快照（与 CEO 核定并行）。"""
        rows = await self.summary.mark_coo_reviewed(period_code, remark)
        version = await self._write_snapshots(rows[0].period_id, rows, kind=SNAPSHOT_COO, note=remark)
        if all(row.coo_reviewed_at and row.ceo_reviewed_at for row in rows):
            version = (await self.archive(period_code, auto=True)).version
        return PerformanceConfirmResultSchema(period_code=period_code, count=len(rows), version=version)

    async def ceo_review(self, data: SummaryCeoReviewSchema) -> PerformanceConfirmResultSchema:
        """CEO 最终核定 + 冻结快照（可先于 COO 完成）。"""
        rows = await self.summary.mark_ceo_reviewed(data)
        version = await self._write_snapshots(rows[0].period_id, rows, kind=SNAPSHOT_CEO, note=data.remark)
        if all(row.coo_reviewed_at and row.ceo_reviewed_at for row in rows):
            version = (await self.archive(data.period_code, auto=True)).version
        return PerformanceConfirmResultSchema(period_code=data.period_code, count=len(rows), version=version)

    async def archive(self, period_code: str, *, auto: bool = False) -> PerformanceConfirmResultSchema:
        """归档：COO/CEO 双方核定后落归档快照，之后任何入口只读。"""
        rows = await self.summary.mark_archived(period_code, auto=auto)
        version = await self._write_snapshots(rows[0].period_id, rows, kind=SNAPSHOT_ARCHIVED, note="归档") if rows else None
        return PerformanceConfirmResultSchema(period_code=period_code, count=len(rows), version=version)


def _weights_sum(rule: PerfSummaryRuleModel) -> Decimal:
    """四项综合权重合计（为空按 0）。"""
    return sum(
        (to_decimal(rule.contract_weight), to_decimal(rule.goal_weight), to_decimal(rule.team_weight), to_decimal(rule.ai_weight)),
        ZERO,
    )


def _weight_matches(total: Decimal) -> bool:
    """权重合计是否等于 100%（允许 0.01 的录入精度，不对历史小数做更严格推断）。"""
    return abs(total - HUNDRED) <= Decimal("0.01")
