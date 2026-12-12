"""经营合约智能编制与审查工具（智约）。

约束：
- 全部只读：不保存草稿、不提交、不审批、不签署；
- 复用 ``ContractAiService``（内部再复用 ``ContractService``），不复制合约查询与规则；
- 工具内不调用模型：审查与简报只跑确定性规则/统计，避免隐藏的 Token 与延迟；
- 所有数字来自真实业务查询，事实供证据册核验。
"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.artifact import Artifact, register_artifact_extractor
from app.modules.ai.harness.evidence import EXTRACTORS, register_evidence_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract_ai.schema import (
    ContractAiBriefRequest,
    ContractAiDraftRequest,
    ContractAiReviewRequest,
)
from app.modules.perf.contract_ai.service import ContractAiService

from .context import error_payload, fact, ok_payload, resolve_scope, tool_auth
from .context import facts_extractor as _facts_extractor

PERF_DOMAIN = frozenset({"perf"})
_CONTEXT_TOOL = "perf_contract_context"
_REVIEW_TOOL = "perf_contract_review"
_BRIEF_TOOL = "perf_contract_brief"
_COMPARE_TOOL = "perf_contract_compare"


class ContractContextInput(BaseModel):
    target_question: Literal["guide", "count"] | None = Field(default=None, description="当前目标制定页面的填写说明或指标数量")
    contract_id: int | None = Field(default=None, ge=1, description="合约ID；缺省按部门+周期读取草稿")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID；缺省用页面上下文或当前身份")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID；缺省用当前周期")


class ContractReviewInput(BaseModel):
    contract_id: int = Field(ge=1, description="合约ID")


class ContractBriefInput(BaseModel):
    contract_id: int = Field(ge=1, description="合约ID")


class ContractCompareInput(BaseModel):
    contract_id: int = Field(ge=1, description="合约ID")


async def _context(**kwargs) -> dict:
    data = ContractContextInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id, period_id=data.period_id)
    try:
        async with async_db_session() as db:
            if data.target_question:
                if not scope["dept_id"] or not scope["period_id"]:
                    return ok_payload(scope, {}, source_table="biz_contract", answer="请先选择考核周期和部门。")
                sheet = await ContractService(tool_auth(), db).target_sheet(None, scope["dept_id"], scope["period_id"])
                if data.target_question == "count":
                    return ok_payload(
                        scope, {"count": len(sheet.targets)}, source_table="biz_contract_target",
                        facts=[fact("已保存指标", sheet.dept.dept_name, len(sheet.targets), "项", sheet.period.period_code)],
                    )
                guide = "核对自动带入的战略指标，补充负责的指标，填写定义与公式、目标值和取数源。"
                if sheet.can_submit_section:
                    guide += "保存后提交给乙方汇总。"
                else:
                    guide += "由部门负责人核对总权重为 100%，保存草稿后提交审批。"
                if not sheet.can_edit:
                    guide = "当前合约只读。可编辑时，" + guide
                return ok_payload(scope, {}, source_table="biz_contract", answer=guide)
            result = await ContractAiService(tool_auth(), db).context(
                ContractAiDraftRequest(contract_id=data.contract_id, dept_id=scope["dept_id"], period_id=scope["period_id"])
            )
        payload = result.model_dump(mode="json")
        return ok_payload(
            scope,
            payload,
            source_table="biz_contract,biz_contract_target",
            facts=[
                fact("当前合约指标数", result.scope.dept_name, len(result.current_targets), "条"),
                fact("战略承接数量", result.scope.dept_name, len(result.strategies), "条"),
                fact("历史合约指标行", result.scope.dept_name, len(result.history), "行"),
            ],
            warnings=result.warnings,
            answer=(
                f"{result.scope.dept_name or '当前部门'} {result.scope.period_code or ''}："
                f"当前指标 {len(result.current_targets)} 条，战略承接 {len(result.strategies)} 条，"
                f"历史指标行 {len(result.history)} 条。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_CONTEXT_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _review(**kwargs) -> dict:
    data = ContractReviewInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            result = await ContractAiService(tool_auth(), db).review(
                ContractAiReviewRequest(contract_id=data.contract_id),
                persist=False,
            )
        payload = result.model_dump(mode="json")
        blocking = [rule for rule in result.rules if rule.blocking and rule.status == "fail"]
        warns = [rule for rule in result.rules if rule.status == "warn"]
        answer = (
            f"RulePack {result.rule_version}：{result.summary.get('pass', 0)} 项通过，"
            f"{len(warns)} 项提示，{len(blocking)} 项强制阻断。"
        )
        return ok_payload(
            scope,
            payload,
            source_table="biz_contract,biz_contract_target",
            facts=[
                fact("强制阻断规则数", str(data.contract_id), len(blocking), "项"),
                fact("提示规则数", str(data.contract_id), len(warns), "项"),
                fact("审查规则总数", str(data.contract_id), len(result.rules), "项"),
            ],
            warnings=result.warnings,
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_REVIEW_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _brief(**kwargs) -> dict:
    data = ContractBriefInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            result = await ContractAiService(tool_auth(), db).brief(
                ContractAiBriefRequest(contract_id=data.contract_id),
                persist=False,
            )
        payload = result.model_dump(mode="json")
        return ok_payload(
            scope,
            payload,
            source_table="biz_contract,biz_contract_target",
            facts=[
                fact("指标条数", str(data.contract_id), result.structure.get("count", 0), "条"),
                fact("权重合计", str(data.contract_id), result.weights.get("total") or "0", "%"),
                fact("团队管理指标权重", str(data.contract_id), result.weights.get("team_total") or "0", "%"),
            ],
            warnings=result.warnings,
            answer="；".join(result.key_checks[:5]),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_BRIEF_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _compare(**kwargs) -> dict:
    data = ContractCompareInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            payload = await ContractAiService(tool_auth(), db).compare(data.contract_id)
        history = payload.get("history_compare") or {}
        return ok_payload(
            scope,
            payload,
            source_table="biz_contract,biz_contract_target,biz_contract_version",
            facts=[
                fact("新增指标数", str(data.contract_id), len(history.get("added") or []), "条"),
                fact("移除指标数", str(data.contract_id), len(history.get("removed") or []), "条"),
                fact("变更指标数", str(data.contract_id), len(history.get("changed") or []), "条"),
            ],
            warnings=payload.get("warnings") or [],
            answer=(
                f"相比上一份已生效合约：新增 {len(history.get('added') or [])} 条、"
                f"移除 {len(history.get('removed') or [])} 条、变更 {len(history.get('changed') or [])} 条。"
                if history.get("available")
                else "没有可对比的历史已生效合约。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_COMPARE_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


@register_artifact_extractor(_CONTEXT_TOOL)
def _context_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("current_targets") or []
    if not items:
        return []
    return [
        Artifact.build(
            artifact_type="table",
            title="当前合约指标",
            status="verified",
            data={
                "columns": [
                    {"key": "index_name", "label": "指标"},
                    {"key": "index_type", "label": "类型"},
                    {"key": "weight", "label": "权重"},
                    {"key": "annual_target", "label": "目标值"},
                    {"key": "historical_usage", "label": "历史使用"},
                ],
                "rows": [
                    {
                        "index_name": str(item.get("index_name") or "")[:200],
                        "index_type": str(item.get("index_type") or ""),
                        "weight": str(item.get("weight") or ""),
                        "annual_target": str(item.get("annual_target") or ""),
                        "historical_usage": str(item.get("historical_usage") or 0),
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
    data = payload.get("data") or {}
    rules = data.get("rules") or []
    if not rules:
        return []
    severity = {"fail": "block", "warn": "warn", "pass": "info", "unassessed": "info"}
    artifacts = [
        Artifact.build(
            artifact_type="checklist",
            title="合约规则审查",
            status="verified",
            data={
                "items": [
                    {
                        "code": rule["code"],
                        "severity": severity.get(rule["status"], "info"),
                        "message": f"{rule['name']}：{'；'.join(rule.get('facts') or [rule.get('object') or rule['status']])}"[:500],
                    }
                    for rule in rules[:50]
                ]
            },
        )
    ]
    artifacts.append(
        Artifact.build(
            artifact_type="table",
            title="规则明细",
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
                        "code": rule["code"][:64],
                        "status": rule["status"],
                        "blocking": "是" if rule.get("blocking") else "否",
                        "object": str(rule.get("object") or "")[:100],
                    }
                    for rule in rules[:50]
                ],
                "total_count": len(rules),
            },
        )
    )
    return artifacts


@register_artifact_extractor(_BRIEF_TOOL)
def _brief_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    basic = data.get("basic_info") or {}
    structure = data.get("structure") or {}
    weights = data.get("weights") or {}
    strategy = data.get("strategy") or {}
    sections = [
        ("合约信息", f"{basic.get('dept_name', '')} {basic.get('period_code', '')}，状态 {basic.get('approval_status', '')}，"
                     f"版本 V{basic.get('version_no', 0)}"),
        ("指标结构", f"共 {structure.get('count', 0)} 条；" + "、".join(
            f"{item['key']} {item['count']} 条" for item in structure.get("by_type") or []
        )),
        ("权重结构", f"合计 {weights.get('total', '0')}%，团队管理指标 {weights.get('team_total', '0')}%"),
        ("战略承接", f"可用战略 {strategy.get('available', 0)} 条，已承接 {strategy.get('linked', 0)} 条"),
        ("审查结论", f"规则状态 {data.get('review', {}).get('summary', {}).get('status', '')}"),
        ("重点核查", "；".join(data.get("key_checks") or []) or "无"),
    ]
    return [
        Artifact.build(
            artifact_type="brief",
            title="合约审核简报",
            status="verified",
            data={"sections": [{"title": title[:64], "content": content[:4000]} for title, content in sections]},
        )
    ]


@register_artifact_extractor(_COMPARE_TOOL)
def _compare_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    history = (payload.get("data") or {}).get("history_compare") or {}
    rows = [
        {"change": "新增", "index_name": name, "detail": ""}
        for name in history.get("added") or []
    ]
    rows += [
        {"change": "移除", "index_name": name, "detail": ""}
        for name in history.get("removed") or []
    ]
    rows += [
        {
            "change": "变更",
            "index_name": str(item.get("index_name") or ""),
            "detail": f"权重 {item.get('weight', {}).get('from', '')}→{item.get('weight', {}).get('to', '')}；"
                      f"目标 {item.get('target', {}).get('from', '')}→{item.get('target', {}).get('to', '')}",
        }
        for item in history.get("changed") or []
    ]
    if not rows:
        return []
    return [
        Artifact.build(
            artifact_type="table",
            title="历史合约对比",
            status="verified",
            data={
                "columns": [
                    {"key": "change", "label": "变化"},
                    {"key": "index_name", "label": "指标"},
                    {"key": "detail", "label": "说明"},
                ],
                "rows": [{key: str(value)[:200] for key, value in row.items()} for row in rows[:50]],
                "total_count": len(rows),
            },
        )
    ]


_DEFS = (
    (
        _CONTEXT_TOOL,
        ContractContextInput,
        _context,
        "查询经营合约编制上下文：当前目标、部门战略承接、历史合约指标与使用次数；只读，不写草稿。",
        ["合约", "编制", "上下文", "只读"],
    ),
    (
        _REVIEW_TOOL,
        ContractReviewInput,
        _review,
        "按版本化 RulePack 对已保存合约做提交前审查：PASS/WARN/FAIL、强制阻断、事实与修复建议；不提交审批。",
        ["合约", "审查", "规则", "只读"],
    ),
    (
        _BRIEF_TOOL,
        ContractBriefInput,
        _brief,
        "生成审核简报：结构/权重/战略/版本差异/历史对比/规则结果与重点核查；确定性统计，不调用模型。",
        ["合约", "审核", "简报", "只读"],
    ),
    (
        _COMPARE_TOOL,
        ContractCompareInput,
        _compare,
        "对比合约版本与历史已生效合约，列新增/移除/变更指标；只读。",
        ["合约", "版本", "对比", "只读"],
    ),
)


def register_contract_tools() -> None:
    """注册智约工具；重复调用保持幂等。"""
    for name, schema, coroutine, description, tags in _DEFS:
        if TOOL_REGISTRY.get(name) is not None:
            continue
        tool = StructuredTool.from_function(coroutine=coroutine, name=name, description=description, args_schema=schema)
        TOOL_REGISTRY.register(
            ToolSpec(
                name=name,
                tool=tool,
                description=description,
                tags=list(tags),
                required_permissions=frozenset({"module_perf:contract:query"}),
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                evidence_domains=PERF_DOMAIN,
            )
        )
    for name, *_ in _DEFS:
        if name not in EXTRACTORS:
            register_evidence_extractor(name)(_facts_extractor)
