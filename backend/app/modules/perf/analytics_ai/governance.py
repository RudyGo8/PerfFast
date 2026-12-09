"""P9.2 智数：证据覆盖、数据质量诊断与数据需求草稿建议。

复用边界：
- 证据匹配沿用 P8 ``data-collection-evidence/v1`` 与 ``quality_for_item``，不复制检查逻辑；
- 数据中心质量规则直接调用 ``data_center.quality_rules.QUALITY_RULES``，只读、不落库；
- 需求草稿只返回建议，不自动创建/保存；责任部门无法从现有组织数据解析时明确要求人工选择。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.modules.perf.analytics_ai.context import AnalysisContext
from app.modules.perf.analytics_ai.metrics import dec, fmt, safe_rate
from app.modules.perf.analytics_ai.schema import (
    AnalyticsRuleResult,
    CoverageDeptGapOut,
    CoverageDuplicateOut,
    CoverageOut,
    CoverageRowOut,
    DataQualityDimensionOut,
    DataQualityFindingOut,
    DataQualityOut,
    DemandDraftOut,
    DemandReminderOut,
    DemandSimilarOut,
    DemandSuggestionOut,
)
from app.modules.perf.data_center.quality_rules import QUALITY_RULES
from app.modules.perf.demand.demand_schema import DemandIndexRefSchema
from app.modules.perf.evaluation_ai.evidence import (
    QUALITY_VERSION,
    merge_quality,
    quality_for_item,
    summarize_quality,
)
from app.modules.system.dept.model import DeptModel

ZERO = Decimal("0")
RULE_SCENARIO = "数据治理"
RULE_VERSION = "data-governance/v1"
DUE_SOON_DAYS = 3
MAX_ROWS = 500
MAX_FINDINGS = 200
CONTENT_SIMILARITY = 0.6

DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("completeness", "完整性"),
    ("uniqueness", "唯一性"),
    ("consistency", "一致性"),
    ("timeliness", "时效性"),
    ("validity", "有效性"),
    ("traceability", "可追溯性"),
)

DIMENSION_BY_CODE: dict[str, str] = {
    "data-actual-missing": "completeness",
    "data-evidence-missing": "completeness",
    "data-unit-missing": "completeness",
    "index_missing_required": "completeness",
    "contract_missing_targets": "completeness",
    "feishu_member_count_missing": "completeness",
    "data-evidence-duplicate": "uniqueness",
    "index_duplicate_name": "uniqueness",
    "data-evidence-conflict": "consistency",
    "data-unit-conflict": "consistency",
    "data-period-conflict": "consistency",
    "data-index-version": "consistency",
    "contract_target_missing_index_ref": "consistency",
    "index_source_dept_invalid": "consistency",
    "summary_calibrated_without_review": "consistency",
    "demo_summary_leak": "consistency",
    "test_dept_leak": "consistency",
    "data-evidence-pending": "timeliness",
    "feishu_sync_stale": "timeliness",
    "summary_without_snapshot": "timeliness",
    "data-range-unassessed": "validity",
    "data-scope-unassessed": "validity",
    "data-source-untraceable": "traceability",
}

DIMENSION_CODES: dict[str, tuple[str, ...]] = {
    dimension: tuple(code for code, value in DIMENSION_BY_CODE.items() if value == dimension)
    for dimension, _label in DIMENSIONS
}


@dataclass
class DemandView:
    """需求行的分析视图；字段来自数据合集列表（已按字段权限裁剪）。"""

    demand_id: int
    content: str = ""
    status: str = ""
    is_overdue: bool = False
    provider_dept_id: int | None = None
    provider_dept_name: str = ""
    owner_name: str = ""
    data_source: str = ""
    deadline: datetime | None = None
    submitted_at: datetime | None = None
    update_note: str = ""
    attachments: list[Any] = field(default_factory=list)
    data_links: list[Any] = field(default_factory=list)
    supporting_indexes: list[Any] = field(default_factory=list)
    applied_dept_ids: set[int] = field(default_factory=set)
    period_code: str = ""


def demand_view(row: Any, period_code: str) -> DemandView:
    return DemandView(
        demand_id=row.id,
        content=row.demand_content or "",
        status=row.status or "",
        is_overdue=bool(row.is_overdue),
        provider_dept_id=row.provider_dept_id,
        provider_dept_name=row.provider_dept_name or "",
        owner_name=row.owner_name or "",
        data_source=row.data_source or "",
        deadline=row.deadline if isinstance(row.deadline, datetime) else None,
        submitted_at=row.submitted_at if isinstance(row.submitted_at, datetime) else None,
        update_note=row.update_note or "",
        attachments=list(row.attachments or []),
        data_links=list(row.data_links or []),
        supporting_indexes=list(row.supporting_indexes or []),
        applied_dept_ids={
            int(item.get("dept_id"))
            for item in (row.applied_depts or [])
            if isinstance(item, dict) and item.get("dept_id")
        },
        period_code=period_code,
    )


def _refs_match(target_uuid: str | None, target_name: str, refs: list[Any]) -> tuple[str, bool]:
    """稳定 UUID → 名称快照；返回 (匹配方式, 是否稳定匹配)。"""
    stable = bool(target_uuid) and any(
        getattr(ref, "index_uuid", None) == target_uuid for ref in refs
    )
    if stable:
        return "stable_id", True
    named = bool(target_name) and any(
        getattr(ref, "index_name", None) == target_name for ref in refs
    )
    if named:
        return "name_snapshot", False
    return "none", False


def _related(demand: DemandView, dept_id: int) -> bool:
    return demand.provider_dept_id == dept_id or dept_id in demand.applied_dept_ids


def _demand_missing_fields(demand: DemandView) -> list[str]:
    missing: list[str] = []
    if not demand.data_source:
        missing.append("数据来源")
    if not demand.provider_dept_id:
        missing.append("承接部门")
    if not demand.owner_name:
        missing.append("承接负责人")
    if demand.deadline is None:
        missing.append("截止时间")
    if not demand.supporting_indexes:
        missing.append("支撑指标")
    return missing


@dataclass
class TargetView:
    """覆盖分析的统一指标视图：合约指标优先，自评/手工指标补足。"""

    dept_id: int
    dept_name: str
    index_uuid: str | None
    index_name: str
    weight: str
    row: Any


async def _target_views(ctx: AnalysisContext) -> dict[int, list[TargetView]]:
    targets = await ctx.targets_by_dept()
    names = await ctx.dept_names()
    result: dict[int, list[TargetView]] = {}
    seen: set[tuple[int, str]] = set()
    for dept_id, rows in targets.items():
        if ctx.dept_id is not None and dept_id != ctx.dept_id:
            continue
        for target in rows:
            index_key = (target.index_library_uuid or target.index_name or "").strip()
            if not index_key:
                continue
            key = (dept_id, index_key)
            if key in seen:
                continue
            seen.add(key)
            result.setdefault(dept_id, []).append(
                TargetView(
                    dept_id=dept_id,
                    dept_name=names.get(dept_id, ""),
                    index_uuid=target.index_library_uuid,
                    index_name=target.index_name or "",
                    weight=fmt(dec(target.weight)) or "0",
                    row=target,
                )
            )
    # 没有合约指标、但已经自评的手工指标也要纳入覆盖分析
    for dept_id, dept_name, item in ctx.items_with_dept():
        if ctx.dept_id is not None and dept_id != ctx.dept_id:
            continue
        index_key = (item.index_library_uuid or item.index_name or "").strip()
        if not index_key:
            continue
        key = (dept_id, index_key)
        if key in seen:
            continue
        seen.add(key)
        result.setdefault(dept_id, []).append(
            TargetView(
                dept_id=dept_id,
                dept_name=dept_name or names.get(dept_id, ""),
                index_uuid=item.index_library_uuid,
                index_name=item.index_name or "",
                weight=fmt(dec(item.weight)) or "0",
                row=item,
            )
        )
    return result


async def build_coverage(ctx: AnalysisContext) -> CoverageOut:
    """指标 ↔ 数据需求的覆盖分析；只读，候选关联不自动成为正式证据。"""
    if "coverage" in ctx.cache:
        return ctx.cache["coverage"]
    demands = [demand_view(row, ctx.period.period_code) for row in await ctx.demands()]
    targets = await _target_views(ctx)
    warnings = list(ctx.warnings)
    rows: list[CoverageRowOut] = []
    duplicates: list[CoverageDuplicateOut] = []
    dept_gaps: list[CoverageDeptGapOut] = []
    for dept_id in sorted(targets):
        related = [demand for demand in demands if _related(demand, dept_id)]
        confirmed = pending = missing = 0
        for target in targets[dept_id][:MAX_ROWS]:
            matched: list[DemandView] = []
            method = "none"
            for demand in related:
                match, _stable = _refs_match(target.index_uuid, target.index_name, demand.supporting_indexes)
                if match == "none" and target.index_name and target.index_name in demand.content:
                    match = "content_overlap"
                if match == "none":
                    continue
                if match == "stable_id":
                    method = "stable_id"
                elif match == "name_snapshot" and method != "stable_id":
                    method = "name_snapshot"
                elif match == "content_overlap" and method == "none":
                    method = "content_overlap"
                matched.append(demand)
            if not matched:
                status, candidate = "none", False
                missing += 1
            else:
                completed = [d for d in matched if d.status == "completed" and not d.is_overdue]
                status = "confirmed" if completed else "pending"
                candidate = method == "content_overlap"
                if status == "confirmed":
                    confirmed += 1
                else:
                    pending += 1
            missing_fields: list[str] = []
            for demand in matched:
                for name in _demand_missing_fields(demand):
                    if name not in missing_fields:
                        missing_fields.append(name)
            rows.append(
                CoverageRowOut(
                    dept_id=dept_id,
                    dept_name=target.dept_name,
                    index_uuid=target.index_uuid,
                    index_name=target.index_name,
                    weight=target.weight,
                    demand_ids=sorted({d.demand_id for d in matched}),
                    demand_status=status,
                    match_method=method,
                    confirmed=status == "confirmed",
                    candidate=candidate,
                    missing_fields=missing_fields,
                )
            )
        total = confirmed + pending + missing
        dept_gaps.append(
            CoverageDeptGapOut(
                dept_id=dept_id,
                dept_name=targets[dept_id][0].dept_name,
                indicators=total,
                confirmed=confirmed,
                pending=pending,
                missing=missing,
                coverage_rate=safe_rate(Decimal(confirmed), Decimal(total)),
            )
        )
    grouped: dict[str, list[CoverageRowOut]] = {}
    for row in rows:
        grouped.setdefault((row.dept_id, row.index_uuid or row.index_name), []).append(row)
    for group in grouped.values():
        ids = sorted({demand_id for row in group for demand_id in row.demand_ids})
        if len(ids) > 1:
            duplicates.append(
                CoverageDuplicateOut(
                    index_name=group[0].index_name,
                    demand_ids=ids,
                    dept_names=sorted({row.dept_name for row in group if row.dept_name}),
                )
            )
    summary = {
        "indicators": len(rows),
        "confirmed": sum(row.demand_status == "confirmed" for row in rows),
        "pending": sum(row.demand_status == "pending" for row in rows),
        "none": sum(row.demand_status == "none" for row in rows),
        "demand_total": len(demands),
        "demand_completed": sum(demand.status == "completed" for demand in demands),
        "demand_overdue": sum(demand.is_overdue or demand.status == "overdue" for demand in demands),
        "departments": len(targets),
    }
    result = CoverageOut(
        scope=_scope(ctx),
        summary=summary,
        rows=rows[:MAX_ROWS],
        dept_gaps=dept_gaps,
        duplicates=duplicates[:MAX_FINDINGS],
        warnings=warnings,
    )
    ctx.cache["coverage"] = result
    ctx.cache["coverage_demands"] = demands
    ctx.cache["coverage_targets"] = targets
    return result


async def build_quality(ctx: AnalysisContext) -> DataQualityOut:
    """六维数据质量诊断：复用 P8 证据规则 + 数据中心既有规则，只读不落库。"""
    coverage = await build_coverage(ctx)
    demands: list[DemandView] = ctx.cache.get("coverage_demands") or [
        demand_view(row, ctx.period.period_code) for row in await ctx.demands()
    ]
    demands_by_id = {demand.demand_id: demand for demand in demands}
    findings: list[DataQualityFindingOut] = []
    rule_results = []
    coverage_index = {
        (row.dept_id, row.index_uuid or row.index_name): row for row in coverage.rows
    }

    for dept_id, dept_name, item in ctx.items_with_dept():
        matched_row = coverage_index.get(
            (dept_id, item.index_library_uuid or item.index_name)
        )
        evidence_rows: list[dict[str, Any]] = []
        status = "none"
        if matched_row is not None:
            status = matched_row.demand_status
            for demand_id in matched_row.demand_ids:
                demand = demands_by_id.get(demand_id)
                if demand is None:
                    continue
                evidence_rows.append(
                    {
                        "demand_id": demand.demand_id,
                        "data_source": demand.data_source,
                        "attachments": list(demand.attachments),
                        "data_links": list(demand.data_links),
                        "update_note": demand.update_note,
                        "supporting_indexes": [
                            ref.model_dump(mode="json") if hasattr(ref, "model_dump") else dict(ref)
                            for ref in demand.supporting_indexes
                        ],
                        "period_code": demand.period_code,
                        "locator": f"biz_data_demand#{demand.demand_id}（{ctx.period.period_code}）",
                    }
                )
        results = quality_for_item(
            _ItemView(
                index_name=item.index_name,
                annual_target=item.annual_target,
                actual_value=item.actual_value,
                period_id=ctx.period.id,
                dept_id=dept_id,
            ),
            status,
            evidence_rows,
            period_code=ctx.period.period_code,
        )
        rule_results.extend(results)
        for result in results:
            findings.append(
                DataQualityFindingOut(
                    code=result.code,
                    name=result.name,
                    dimension=DIMENSION_BY_CODE.get(result.code, ""),
                    severity=_severity(result.status),
                    object=f"{dept_name} / {result.object}",
                    detail="；".join(result.facts)[:500],
                    source=result.location or "contract-evaluation/v1",
                    suggestion=result.suggestion,
                )
            )

    merged = merge_quality(rule_results)
    seen_codes = {result.code for result in merged}
    for rule in QUALITY_RULES:
        try:
            hits = await rule.run(ctx.db)
        except Exception:  # noqa: BLE001 - 规则是只读巡检，失败不阻断其余维度
            continue
        seen_codes.add(rule.code)
        for hit in hits[:MAX_FINDINGS]:
            findings.append(
                DataQualityFindingOut(
                    code=rule.code,
                    name=rule.code,
                    dimension=DIMENSION_BY_CODE.get(rule.code, "consistency"),
                    severity={"high": "high", "medium": "medium", "low": "low"}.get(rule.severity, "info"),
                    object=f"{hit.target_type}#{hit.target_id} {hit.target_name or ''}".strip(),
                    detail=hit.detail[:500],
                    source="data_center.quality_rules",
                    suggestion="按数据中心质量问题处理流程人工核对；分析不自动清洗数据",
                )
            )

    # 需求侧时效：逾期/待承接属于时效性，不是数据值异常
    overdue = [demand for demand in demands if demand.is_overdue or demand.status == "overdue"]
    if overdue:
        findings.append(
            DataQualityFindingOut(
                code="demand-overdue",
                name="数据需求逾期",
                dimension="timeliness",
                severity="medium",
                object=f"{len(overdue)} 条",
                detail="；".join(
                    f"#{demand.demand_id} {demand.content[:60]}" for demand in overdue[:10]
                ),
                source="data-collection-evidence/v1",
                suggestion="由承接部门补充数据或调整截止时间；逾期数据不作为正式证据",
            )
        )

    dimensions = _dimensions(findings, seen_codes)
    summary = {
        "findings": len(findings),
        "fail": sum(item.severity in ("high",) for item in findings),
        "warn": sum(item.severity in ("medium", "low") for item in findings),
        "unassessed": sum(1 for item in merged if item.status == "unassessed"),
        "quality_pass": summarize_quality(merged).get("pass", 0),
    }
    return DataQualityOut(
        scope=_scope(ctx),
        rule_version=f"{QUALITY_VERSION}+data-center/v1",
        summary=summary,
        dimensions=dimensions,
        findings=sorted(findings, key=lambda item: _severity_order(item.severity))[:MAX_FINDINGS],
        warnings=list(dict.fromkeys(ctx.warnings)),
    )


@dataclass
class _ItemView:
    """``quality_for_item`` 需要的最小字段集；不构造完整自评响应。"""

    index_name: str
    annual_target: str
    actual_value: str
    period_id: int
    dept_id: int


def _severity(status: str) -> str:
    return {"fail": "high", "warn": "medium", "unassessed": "info", "pass": "info"}.get(status, "info")


def _severity_order(value: str) -> int:
    return {"high": 0, "medium": 1, "low": 2, "info": 3}.get(value, 9)


def _dimensions(findings: list[DataQualityFindingOut], seen_codes: set[str]) -> list[DataQualityDimensionOut]:
    """维度状态：有高风险=失败，有提示=关注；没有可执行规则=未评估。"""
    result: list[DataQualityDimensionOut] = []
    for code, name in DIMENSIONS:
        scoped = [item for item in findings if item.dimension == code]
        applied = [rule for rule in DIMENSION_CODES.get(code, ()) if rule in seen_codes]
        status = "pass"
        if any(item.severity == "high" for item in scoped):
            status = "fail"
        elif any(item.severity in ("medium", "low") for item in scoped):
            status = "warn"
        elif not applied:
            status = "unassessed"
        facts = [f"{item.code}：{item.object}"[:200] for item in scoped[:5]]
        if not scoped and status == "unassessed":
            facts = ["当前没有可自动执行的业务规则，未评估"]
        elif not scoped:
            facts = [f"已执行 {len(applied)} 条规则，未发现问题"]
        result.append(
            DataQualityDimensionOut(
                code=code,
                name=name,
                status=status,  # type: ignore[arg-type]
                findings=len(scoped),
                facts=facts,
            )
        )
    return result


def _scope(ctx: AnalysisContext):
    scope = ctx.cache.get("scope")
    if scope is None:
        raise RuntimeError("分析作用域未初始化")
    return scope


def _normalize(text: str) -> str:
    return re.sub(r"[\s，,。.;；:：、（）()\[\]【】]+", "", text or "")


def _similarity(left: str, right: str) -> float:
    """字符二元组 Jaccard；只用于候选推荐，不用于正式关联。"""
    left_norm, right_norm = _normalize(left), _normalize(right)
    if len(left_norm) < 2 or len(right_norm) < 2:
        return 0.0
    left_set = {left_norm[index : index + 2] for index in range(len(left_norm) - 1)}
    right_set = {right_norm[index : index + 2] for index in range(len(right_norm) - 1)}
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


async def build_demand_suggestions(ctx: AnalysisContext) -> DemandSuggestionOut:
    """按缺失证据的指标生成数据需求草稿；责任部门只从指标取数源解析，不编造人员。"""
    coverage = await build_coverage(ctx)
    targets = ctx.cache.get("coverage_targets") or {}
    demands: list[DemandView] = ctx.cache.get("coverage_demands") or [
        demand_view(row, ctx.period.period_code) for row in await ctx.demands()
    ]
    meta, _by_name = await ctx.index_meta()
    dept_names = await ctx.dept_names()
    unresolved = {
        item.get("source_dept_id")
        for item in meta.values()
        if item.get("source_dept_id") and item.get("source_dept_id") not in dept_names
    }
    if unresolved:
        dept_names.update(
            dict(
                (
                    await ctx.db.execute(
                        select(DeptModel.id, DeptModel.name).where(
                            DeptModel.id.in_(unresolved), DeptModel.is_deleted.is_(False)
                        )
                    )
                ).all()
            )
        )
    warnings: list[str] = list(ctx.warnings)
    drafts: list[DemandDraftOut] = []
    checks: list[AnalyticsRuleResult] = []
    now = datetime.now(UTC)

    missing_rows = [row for row in coverage.rows if row.demand_status == "none"]
    for row in missing_rows[:MAX_ROWS]:
        target = next(
            (
                item
                for item in targets.get(row.dept_id or 0, [])
                if (item.index_uuid or item.index_name) == (row.index_uuid or row.index_name)
            ),
            None,
        )
        index = meta.get(row.index_uuid or "", {}) if row.index_uuid else {}
        provider_id = index.get("source_dept_id")
        provider_name = dept_names.get(provider_id, "") if provider_id else ""
        draft = DemandDraftOut(
            index_uuid=row.index_uuid,
            index_id=index.get("index_id"),
            index_name=row.index_name,
            category=index.get("category", ""),
            demand_content=f"提供「{row.index_name}」{ctx.period.period_code} 的实际完成值及可追溯支撑数据",
            data_source="",
            provider_dept_id=provider_id,
            provider_dept_name=provider_name,
            requires_manual_selection=provider_id is None,
            supporting_indexes=[
                DemandIndexRefSchema(
                    index_id=index.get("index_id"),
                    index_uuid=row.index_uuid,
                    index_name=row.index_name,
                    index_code=index.get("code", ""),
                )
            ]
            if row.index_uuid or index.get("index_id")
            else [],
            reason=(
                f"{row.dept_name or '当前部门'}的「{row.index_name}」在 {ctx.period.period_code} 没有已确认数据证据"
                + ("" if provider_id else "；指标库未维护取数源，需人工选择承接部门")
            ),
        )
        for demand in demands:
            if row.dept_id is not None and not _related(demand, row.dept_id):
                continue
            same_index = any(
                getattr(ref, "index_uuid", None) == row.index_uuid
                or getattr(ref, "index_name", None) == row.index_name
                for ref in demand.supporting_indexes
            ) and bool(row.index_uuid or row.index_name)
            similar = _similarity(draft.demand_content, demand.content) >= CONTENT_SIMILARITY
            if same_index or similar:
                draft.similar_demands.append(
                    DemandSimilarOut(
                        demand_id=demand.demand_id,
                        demand_content=demand.content[:200],
                        status=demand.status,
                        reason="已关联同一指标" if same_index else "需求内容高度相似（候选）",
                    )
                )
        drafts.append(draft)
        if target is None and not row.index_uuid:
            warnings.append(f"「{row.index_name}」没有指标库 UUID，建议先在指标库建立稳定引用")

    reminders: list[DemandReminderOut] = []
    for demand in demands:
        if ctx.dept_id is not None and not _related(demand, ctx.dept_id):
            continue
        if demand.status == "completed":
            continue
        kind: str | None = None
        if demand.is_overdue or demand.status == "overdue":
            kind = "overdue"
        elif demand.status == "pending_takeover":
            kind = "pending_takeover"
        elif demand.deadline is not None:
            deadline = demand.deadline if demand.deadline.tzinfo else demand.deadline.replace(tzinfo=UTC)
            if deadline <= now + timedelta(days=DUE_SOON_DAYS):
                kind = "due_soon"
        if kind:
            reminders.append(
                DemandReminderOut(
                    demand_id=demand.demand_id,
                    demand_content=demand.content[:200],
                    provider_dept_name=demand.provider_dept_name,
                    owner_name=demand.owner_name,
                    deadline=demand.deadline.isoformat() if demand.deadline else "",
                    status=demand.status,
                    kind=kind,  # type: ignore[arg-type]
                )
            )

    checks.extend(_demand_checks(demands, ctx))
    return DemandSuggestionOut(
        scope=_scope(ctx),
        drafts=drafts,
        reminders=sorted(reminders, key=lambda item: (item.kind != "overdue", item.deadline))[:MAX_ROWS],
        checks=checks,
        warnings=list(dict.fromkeys(warnings)),
    )


def _check(
    code: str,
    name: str,
    status: str,
    *,
    object_: str,
    facts: list[str],
    suggestion: str,
) -> AnalyticsRuleResult:
    return AnalyticsRuleResult(
        code=code,
        name=name,
        version=RULE_VERSION,
        scenario=RULE_SCENARIO,
        object=object_,
        status=status,  # type: ignore[arg-type]
        blocking=False,
        facts=facts,
        location="biz_data_demand",
        suggestion=suggestion,
        severity="warn",
        parameter_source="business",
    )


def _demand_checks(demands: list[DemandView], ctx: AnalysisContext) -> list[AnalyticsRuleResult]:
    """数据需求自身的完整性检查：字段缺失、指标未关联、重复挂接。"""
    scoped = [
        demand
        for demand in demands
        if ctx.dept_id is None or _related(demand, ctx.dept_id)
    ]
    results: list[AnalyticsRuleResult] = []
    buckets = {
        "demand-provider-missing": [d for d in scoped if not d.provider_dept_id],
        "demand-owner-missing": [d for d in scoped if not d.owner_name],
        "demand-deadline-missing": [d for d in scoped if d.deadline is None],
        "demand-source-missing": [d for d in scoped if not d.data_source],
        "demand-index-unlinked": [d for d in scoped if not d.supporting_indexes],
    }
    names = {
        "demand-provider-missing": ("数据需求缺少承接部门", "warn", "由运营在数据合集中补齐承接部门"),
        "demand-owner-missing": ("数据需求缺少承接负责人", "warn", "指定承接负责人，避免无人填报"),
        "demand-deadline-missing": ("数据需求缺少截止时间", "warn", "补充截止时间以便逾期提醒"),
        "demand-source-missing": ("数据需求缺少数据来源", "warn", "补充系统/台账/手工统计等来源"),
        "demand-index-unlinked": ("数据需求未关联指标", "warn", "关联支撑指标后才能真正覆盖绩效指标"),
    }
    for code, rows in buckets.items():
        if not rows:
            continue
        name, status, suggestion = names[code]
        results.append(
            _check(
                code,
                name,
                status,
                object_=f"{len(rows)} 条",
                facts=[f"#{row.demand_id} {row.content[:80]}" for row in rows[:10]],
                suggestion=suggestion,
            )
        )
    grouped: dict[str, list[int]] = {}
    for demand in scoped:
        for ref in demand.supporting_indexes:
            key = getattr(ref, "index_uuid", None) or getattr(ref, "index_name", None)
            if key:
                grouped.setdefault(str(key), []).append(demand.demand_id)
    duplicated = {key: ids for key, ids in grouped.items() if len(set(ids)) > 1}
    if duplicated:
        results.append(
            _check(
                "demand-duplicate-index",
                "同一指标关联多个数据需求",
                "warn",
                object_=f"{len(duplicated)} 个指标",
                facts=[
                    f"{key}：#" + "、#".join(str(item) for item in sorted(set(ids)))
                    for key, ids in list(duplicated.items())[:10]
                ],
                suggestion="合并重复需求或明确主需求，避免多口径数据",
            )
        )
    return results


__all__ = [
    "DIMENSIONS",
    "RULE_VERSION",
    "build_coverage",
    "build_demand_suggestions",
    "build_quality",
    "demand_view",
]
