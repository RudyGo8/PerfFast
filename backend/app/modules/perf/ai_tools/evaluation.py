"""经营合约评价智能辅助工具（智评）。

约束：
- 全部只读：不保存自评、不改评分、不提交/审批/复核；
- 复用 ``EvaluationAiService``（内部再复用 ``ReviewService`` 与现有评分口径函数）；
- 工具内不调用模型：自评草稿、审查、差异与简报只跑确定性规则/统计；
- 事实与 Artifact 由服务端确定性构建，数值可逐项复算。
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.common.enums import RET
from app.config.setting import settings
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.harness.artifact import Artifact, register_artifact_extractor
from app.modules.ai.harness.evidence import EXTRACTORS, Fact, register_evidence_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.evaluation_ai.schema import (
    EvaluationAiQuery,
    EvaluationBriefRequest,
    EvaluationReviewRequest,
    EvaluationSelfDraftRequest,
)
from app.modules.perf.evaluation_ai.service import EvaluationAiService

from .context import error_payload, fact, ok_payload, resolve_scope, tool_auth

PERF_DOMAIN = frozenset({"perf"})
_CONTEXT_TOOL = "perf_evaluation_context"
_EVIDENCE_TOOL = "perf_evaluation_evidence"
_DRAFT_TOOL = "perf_evaluation_self_draft"
_REVIEW_TOOL = "perf_evaluation_review"
_DIFF_TOOL = "perf_evaluation_diff"
_BRIEF_TOOL = "perf_evaluation_brief"


class EvaluationQueryInput(BaseModel):
    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；缺省用页面上下文")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID；缺省用页面/身份部门")


class EvaluationDraftInput(EvaluationQueryInput):
    contract_target_ids: list[int] = Field(
        default_factory=list, max_length=200, description="只生成这些合约指标明细；空表示范围内全部"
    )


def _query(data: EvaluationQueryInput) -> tuple[dict, EvaluationAiQuery]:
    scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
    if not scope["period_code"] or not scope["dept_id"]:
        raise CustomException(
            msg="需要明确考核周期与部门（可先在评价页面选择，或在问题中给出）",
            code=RET.PARAMERR.code,
        )
    return scope, EvaluationAiQuery(
        period_code=str(scope["period_code"]), dept_id=int(scope["dept_id"])
    )


async def _context(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).context(query)
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_score_review",
            facts=[
                fact("评价指标条数", result.scope.dept_name, result.summary.get("item_count", 0), "条"),
                fact("权重合计", result.scope.dept_name, result.summary.get("weight_total", "0"), "%"),
                fact("已有证据指标", result.scope.dept_name, result.summary.get("evidence_items", 0), "条"),
                fact("未填实际值指标", result.scope.dept_name, result.summary.get("missing_actual", 0), "条"),
            ],
            warnings=result.warnings,
            answer=(
                f"{result.scope.dept_name or '当前部门'} {result.scope.period_code}："
                f"{result.summary.get('item_count', 0)} 项指标，权重合计 {result.summary.get('weight_total', '0')}%，"
                f"自评状态 {result.scope.self_eval_status or '未知'}。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_CONTEXT_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _evidence(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).evidence(query)
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_data_demand,biz_review_self_eval",
            facts=[
                fact("已确认证据指标", result.scope.dept_name, result.summary.get("confirmed", 0), "条"),
                fact("待确认证据指标", result.scope.dept_name, result.summary.get("pending", 0), "条"),
                fact("冲突证据指标", result.scope.dept_name, result.summary.get("conflict", 0), "条"),
                fact("无证据指标", result.scope.dept_name, result.summary.get("none", 0), "条"),
            ],
            warnings=result.warnings,
            answer=(
                f"证据匹配：已确认 {result.summary.get('confirmed', 0)} 项、待确认 "
                f"{result.summary.get('pending', 0)} 项、冲突 {result.summary.get('conflict', 0)} 项、"
                f"无证据 {result.summary.get('none', 0)} 项。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_EVIDENCE_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _draft(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        data = EvaluationDraftInput(**kwargs)
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).self_draft(
                EvaluationSelfDraftRequest(
                    period_code=query.period_code,
                    dept_id=query.dept_id,
                    target_ids=data.contract_target_ids,
                    semantic=False,
                )
            )
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_data_demand",
            facts=[
                fact("生成建议指标", result.scope.dept_name, result.summary.get("total", 0), "条"),
                fact("缺少实际值", result.scope.dept_name, result.summary.get("missing_actual", 0), "条"),
                fact("缺少证据", result.scope.dept_name, result.summary.get("missing_evidence", 0), "条"),
            ],
            warnings=result.warnings,
            answer=(
                f"已生成 {result.summary.get('total', 0)} 条自评草稿建议；"
                f"缺少实际值 {result.summary.get('missing_actual', 0)} 条、缺少证据 "
                f"{result.summary.get('missing_evidence', 0)} 条。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_DRAFT_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _review(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).review(
                EvaluationReviewRequest(
                    period_code=query.period_code, dept_id=query.dept_id, semantic=False
                ),
                persist=False,
            )
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_score_review,biz_data_demand",
            facts=[
                fact("强制阻断规则数", result.dept_id, len(result.blocking), "项"),
                fact("提示规则数", result.dept_id, result.summary.get("warn", 0), "项"),
                fact("审查规则总数", result.dept_id, result.summary.get("total", 0), "项"),
            ],
            warnings=result.warnings,
            answer=(
                f"评价 RulePack {result.rule_version}：{result.summary.get('pass', 0)} 项通过，"
                f"{result.summary.get('warn', 0)} 项提示，{len(result.blocking)} 项强制阻断。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_REVIEW_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _diff(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).diff(query)
        totals = result.totals
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_score_review",
            facts=[
                fact("自评加权得分", result.scope.dept_name, totals.get("self_weighted_score", ""), "分"),
                fact("初审加权得分", result.scope.dept_name, totals.get("initial_weighted_score", ""), "分"),
                fact("最终得分", result.scope.dept_name, totals.get("final_score", ""), "分"),
                fact("人工与系统复算差异", result.scope.dept_name, totals.get("manual_vs_system", ""), "分"),
            ],
            warnings=result.warnings,
            answer=(
                f"自评加权 {totals.get('self_weighted_score', '—')}，初审加权 "
                f"{totals.get('initial_weighted_score', '—')}，最终 {totals.get('final_score', '—')}。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_DIFF_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _brief(**kwargs) -> dict:
    try:
        scope, query = _query(EvaluationQueryInput(**kwargs))
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).brief(
                EvaluationBriefRequest(
                    period_code=query.period_code, dept_id=query.dept_id, semantic=False
                ),
                persist=False,
            )
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_score_review,biz_data_demand",
            facts=[
                fact("评价指标条数", result.basic_info.get("dept_name", ""), result.structure.get("count", 0), "条"),
                fact("已确认证据指标", result.basic_info.get("dept_name", ""), result.evidence.get("confirmed", 0), "条"),
                fact("强制阻断规则数", result.basic_info.get("dept_name", ""), len(result.review.get("blocking") or []), "项"),
            ],
            warnings=result.warnings,
            answer="；".join(result.key_checks[:5]) or "评价简报已生成，未发现强制阻断项。",
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_BRIEF_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


def _facts_extractor(payload: dict):
    for item in payload.get("facts") or []:
        if isinstance(item, dict):
            yield Fact.model_validate(item)


def _severity(status: str) -> str:
    return {"fail": "block", "warn": "warn", "pass": "info", "unassessed": "info"}.get(
        status, "info"
    )


@register_artifact_extractor(_CONTEXT_TOOL)
def _context_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    return [
        Artifact.build(
            artifact_type="table",
            title="评价指标上下文",
            status="verified",
            data={
                "columns": [
                    {"key": "index_name", "label": "指标"},
                    {"key": "weight", "label": "权重"},
                    {"key": "annual_target", "label": "目标值"},
                    {"key": "actual_value", "label": "实际值"},
                    {"key": "review_final_score", "label": "最终单项分"},
                    {"key": "evidence_count", "label": "证据数"},
                ],
                "rows": [
                    {
                        "index_name": str(item.get("index_name") or "")[:200],
                        "weight": str(item.get("weight") or ""),
                        "annual_target": str(item.get("annual_target") or "")[:100],
                        "actual_value": str(item.get("actual_value") or "")[:100],
                        "review_final_score": str(item.get("review_final_score") or ""),
                        "evidence_count": str(item.get("evidence_count") or 0),
                    }
                    for item in items[:50]
                ],
                "total_count": len(items),
            },
        )
    ]


@register_artifact_extractor(_EVIDENCE_TOOL)
def _evidence_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    rows = data.get("rows") or []
    quality = data.get("quality") or []
    artifacts: list[Artifact] = []
    if rows:
        artifacts.append(
            Artifact.build(
                artifact_type="table",
                title="数据证据匹配",
                status="verified",
                data={
                    "columns": [
                        {"key": "index_name", "label": "指标"},
                        {"key": "match_status", "label": "匹配"},
                        {"key": "evidence", "label": "证据数"},
                        {"key": "missing_fields", "label": "缺失项"},
                    ],
                    "rows": [
                        {
                            "index_name": str(row.get("index_name") or "")[:200],
                            "match_status": row.get("match_status") or "none",
                            "evidence": str(len(row.get("evidence") or [])),
                            "missing_fields": "、".join(row.get("missing_fields") or []),
                        }
                        for row in rows[:50]
                    ],
                    "total_count": len(rows),
                },
            )
        )
    if quality:
        artifacts.append(
            Artifact.build(
                artifact_type="checklist",
                title="数据质量校验",
                status="verified",
                data={
                    "items": [
                        {
                            "code": rule.get("code", ""),
                            "severity": _severity(rule.get("status", "")),
                            "message": f"{rule.get('name', '')}：{'；'.join(rule.get('facts') or [])}"[:500],
                        }
                        for rule in quality[:50]
                    ]
                },
            )
        )
    return artifacts


@register_artifact_extractor(_DRAFT_TOOL)
def _draft_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    return [
        Artifact.build(
            artifact_type="table",
            title="智能自评草稿",
            status="verified",
            data={
                "columns": [
                    {"key": "index_name", "label": "指标"},
                    {"key": "actual_value", "label": "实际值"},
                    {"key": "achievement_rate", "label": "达成率"},
                    {"key": "proposed_description", "label": "建议说明"},
                    {"key": "missing", "label": "待补充"},
                ],
                "rows": [
                    {
                        "index_name": str(item.get("index_name") or "")[:200],
                        "actual_value": str(item.get("actual_value") or "")[:100],
                        "achievement_rate": str(item.get("achievement_rate") or "—"),
                        "proposed_description": str(item.get("proposed_description") or "")[:300],
                        "missing": "、".join(item.get("missing") or []),
                    }
                    for item in items[:50]
                ],
                "total_count": len(items),
            },
        )
    ]


@register_artifact_extractor(_REVIEW_TOOL)
def _review_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    rules = (payload.get("data") or {}).get("rules") or []
    if not rules:
        return []
    return [
        Artifact.build(
            artifact_type="checklist",
            title="评价规则审查",
            status="verified",
            data={
                "items": [
                    {
                        "code": rule.get("code", ""),
                        "severity": _severity(rule.get("status", "")),
                        "message": f"{rule.get('name', '')}：{'；'.join(rule.get('facts') or [])}"[:500],
                    }
                    for rule in rules[:50]
                ]
            },
        ),
        Artifact.build(
            artifact_type="table",
            title="评价规则明细",
            status="verified",
            data={
                "columns": [
                    {"key": "code", "label": "规则"},
                    {"key": "status", "label": "结果"},
                    {"key": "blocking", "label": "阻断"},
                    {"key": "object", "label": "对象"},
                ],
                "rows": [
                    {
                        "code": str(rule.get("code") or "")[:64],
                        "status": str(rule.get("status") or ""),
                        "blocking": "是" if rule.get("blocking") else "否",
                        "object": str(rule.get("object") or "")[:100],
                    }
                    for rule in rules[:50]
                ],
                "total_count": len(rules),
            },
        ),
    ]


@register_artifact_extractor(_DIFF_TOOL)
def _diff_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    return [
        Artifact.build(
            artifact_type="table",
            title="评分差异",
            status="verified",
            data={
                "columns": [
                    {"key": "index_name", "label": "指标"},
                    {"key": "weight", "label": "权重"},
                    {"key": "self_score", "label": "自评"},
                    {"key": "initial_score", "label": "初审"},
                    {"key": "final_score", "label": "最终"},
                    {"key": "initial_vs_final", "label": "初审→最终"},
                ],
                "rows": [
                    {
                        "index_name": str(item.get("index_name") or "")[:200],
                        "weight": str(item.get("weight") or ""),
                        "self_score": str(item.get("self_score") or ""),
                        "initial_score": str(item.get("initial_score") or ""),
                        "final_score": str(item.get("final_score") or ""),
                        "initial_vs_final": str(item.get("initial_vs_final") or ""),
                    }
                    for item in items[:50]
                ],
                "total_count": len(items),
            },
        )
    ]


@register_artifact_extractor(_BRIEF_TOOL)
def _brief_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    basic = data.get("basic_info") or {}
    structure = data.get("structure") or {}
    scores = data.get("scores") or {}
    evidence = data.get("evidence") or {}
    sections = [
        ("评价信息", f"{basic.get('dept_name', '')} {basic.get('period_code', '')}，"
                     f"自评 {basic.get('self_eval_status', '')}，得分评审 {basic.get('score_review_status', '')}"),
        ("指标结构", f"共 {structure.get('count', 0)} 条，权重合计 {structure.get('weight_total', '')}%"),
        ("得分", f"自评加权 {scores.get('self_weighted_score', '')}，初审加权 "
                 f"{scores.get('initial_weighted_score', '')}，最终 {scores.get('final_score', '')}"),
        ("证据覆盖", f"已确认 {evidence.get('confirmed', 0)} 项、待确认 {evidence.get('pending', 0)} 项、"
                     f"无证据 {evidence.get('none', 0)} 项"),
        ("审查结论", f"规则状态 {data.get('review', {}).get('summary', {}).get('status', '')}"),
        ("重点核查", "；".join(data.get("key_checks") or []) or "无"),
    ]
    return [
        Artifact.build(
            artifact_type="brief",
            title="评价审核简报",
            status="verified",
            data={"sections": [{"title": title[:64], "content": content[:4000]} for title, content in sections]},
        )
    ]


_DEFS = (
    (
        _CONTEXT_TOOL,
        EvaluationQueryInput,
        _context,
        "查询部门评价上下文：合约版本、自评/初审/述职状态、指标目标与实际值、证据摘要；只读。",
        ["评价", "上下文", "自评", "只读"],
    ),
    (
        _EVIDENCE_TOOL,
        EvaluationQueryInput,
        _evidence,
        "匹配评价指标与数据合集证据并做确定性质量校验：已确认/待确认/冲突/无证据；名称命中只作候选。",
        ["评价", "证据", "质量", "只读"],
    ),
    (
        _DRAFT_TOOL,
        EvaluationDraftInput,
        _draft,
        "按真实目标值、实际值与证据生成自评说明草稿；不编造完成值与原因，采纳仍由人工在前端确认。",
        ["评价", "自评", "草稿", "只读"],
    ),
    (
        _REVIEW_TOOL,
        EvaluationQueryInput,
        _review,
        "按版本化 RulePack 审查评价：字段完整性、评分一致性、证据质量、权重与上限；只读，不审批。",
        ["评价", "审查", "规则", "只读"],
    ),
    (
        _DIFF_TOOL,
        EvaluationQueryInput,
        _diff,
        "分析自评/初审/最终/人工与系统复算差异，并对比同部门历史评价；数值由现有计算链复算。",
        ["评价", "差异", "核算", "只读"],
    ),
    (
        _BRIEF_TOOL,
        EvaluationQueryInput,
        _brief,
        "生成评价审核简报：基本信息、权重/得分、证据覆盖、差异、规则结果与重点核查；不调用模型。",
        ["评价", "审核", "简报", "只读"],
    ),
)


def register_evaluation_tools() -> None:
    """注册智评工具；重复调用保持幂等。"""
    for name, schema, coroutine, description, tags in _DEFS:
        if TOOL_REGISTRY.get(name) is not None:
            continue
        tool = StructuredTool.from_function(
            coroutine=coroutine, name=name, description=description, args_schema=schema
        )
        TOOL_REGISTRY.register(
            ToolSpec(
                name=name,
                tool=tool,
                description=description,
                tags=list(tags),
                required_permissions=frozenset({"module_perf:review:query"}),
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                evidence_domains=PERF_DOMAIN,
            )
        )
    for name, *_ in _DEFS:
        if name not in EXTRACTORS:
            register_evidence_extractor(name)(_facts_extractor)
