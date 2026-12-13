"""P9 智析 / 智数只读工具。

- 统计与规则全部走 ``AnalyticsAiService`` / ``DataAiService``，工具内零模型调用；
- 简单问题走确定性工具，复杂跨域问题由智汇 Supervisor 委派；
- 事实进入 Evidence、结构化输出进入 Artifact，数值可逐项回溯到查询与数据快照。
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.artifact import Artifact, register_artifact_extractor
from app.modules.ai.harness.evidence import EXTRACTORS, register_evidence_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.analytics_ai.schema import (
    AnalyticsAiQuery,
    AnalyticsReportRequest,
    DataQueryRequest,
)
from app.modules.perf.analytics_ai.service import AnalyticsAiService, DataAiService

from .context import error_payload, fact, ok_payload, resolve_scope, tool_auth
from .context import facts_extractor as _facts_extractor

PERF_DOMAIN = frozenset({"perf"})
OVERVIEW_TOOL = "perf_analytics_overview"
TREND_TOOL = "perf_analytics_trend"
CONTRIBUTION_TOOL = "perf_analytics_contribution"
RISK_TOOL = "perf_analytics_risks"
REPORT_TOOL = "perf_analytics_report"
QUALITY_TOOL = "perf_data_quality"
COVERAGE_TOOL = "perf_data_coverage"
DEMAND_TOOL = "perf_data_demand_suggest"
QUERY_TOOL = "perf_data_query"
DEFINITION_TOOL = "perf_data_definition"


class AnalyticsToolInput(BaseModel):
    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；缺省用当前周期")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID；缺省为授权范围内全部")
    org_type: str | None = Field(default=None, max_length=50, description="组织类型筛选（可选）")


class AnalyticsReportInput(AnalyticsToolInput):
    report_type: str = Field(
        default="org", description="报告类型：dept/org/quarter/risk/management"
    )
    semantic: bool = Field(default=False, description="是否润色核心结论；默认关闭")


class DataQueryToolInput(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="自然语言业务问题")
    period_code: str | None = Field(default=None, max_length=20, description="考核周期；缺省用当前周期")
    dept_id: int | None = Field(default=None, ge=1, description="部门；趋势/贡献问题需要")
    limit: int = Field(default=20, ge=1, le=200, description="返回行数上限")


class DefinitionToolInput(BaseModel):
    keyword: str = Field(min_length=1, max_length=200, description="指标名称或口径关键词")
    period_code: str | None = Field(default=None, max_length=20, description="用于展示当期评分规则")


def _query(data: AnalyticsToolInput, scope: dict[str, Any]) -> AnalyticsAiQuery:
    return AnalyticsAiQuery(
        period_code=data.period_code or scope.get("period_code"),
        dept_id=data.dept_id or scope.get("dept_id"),
        org_type=data.org_type,
    )


async def _overview(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await AnalyticsAiService(tool_auth(), db).overview(_query(data, scope))
        counts = result.counts
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_perf_summary,biz_review_self_eval",
            facts=[
                fact("已生效部门数", result.scope.period_code, counts.effective, "个", result.scope.period_code),
                fact("待评价部门数", result.scope.period_code, counts.pending, "个", result.scope.period_code),
                fact("综合得分均值", result.scope.period_code, result.scores.comprehensive.average or "—", "分", result.scope.period_code),
                fact("指标达成率", result.scope.period_code, result.achievement.achievement_rate or "—", "%", result.scope.period_code),
                fact("缺少数据证据指标", result.scope.period_code, next((gap.count for gap in result.gaps if gap.code == "evidence_missing"), 0), "项", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=(
                f"{result.scope.period_code} 已生效 {counts.effective} 个部门、待评价 {counts.pending} 个、"
                f"缺失 {counts.missing} 个；综合得分均值 {result.scores.comprehensive.average or '—'} 分。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={OVERVIEW_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _trend(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await AnalyticsAiService(tool_auth(), db).trend(_query(data, scope))
        series = result.series[0] if result.series else None
        latest = next((point for point in reversed(series.points) if point.evaluated), None) if series else None
        facts = []
        if latest is not None:
            facts = [
                fact("最新周期综合得分", latest.period_code, latest.comprehensive_score or "—", "分", latest.period_code),
                fact("环比变化", latest.period_code, latest.change or "—", "分", latest.period_code),
                fact("同比增长率", latest.period_code, (result.yoy.growth_rate if result.yoy else None) or "—", "%", latest.period_code),
            ]
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_perf_summary",
            facts=facts,
            warnings=result.warnings,
            answer=(
                f"最近 {len(series.points) if series else 0} 个周期；"
                f"最新已生效周期 {latest.period_code if latest else '—'} 综合得分 "
                f"{latest.comprehensive_score if latest else '—'}。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={TREND_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _contribution(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await AnalyticsAiService(tool_auth(), db).contribution(_query(data, scope))
        top = result.rows[0] if result.rows else None
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_review_self_eval,biz_score_review",
            facts=[
                fact("差异合计", result.scope.dept_name or result.scope.period_code, result.total_delta or "—", "分", result.scope.period_code),
                fact("影响最大指标", top.index_name if top else "—", top.weighted_delta if top else "—", "分", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=(
                f"按「{result.method}」分解，合计 {result.total_delta}；"
                + (f"影响最大的是「{top.index_name}」（{top.weighted_delta}）。" if top else "没有可分解的指标。")
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={CONTRIBUTION_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


def _risk_answer(result) -> str:
    """风险答复：重点核查项逐条列出，再给前两条可执行建议；全部来自规则包，不调用模型。"""
    checks = [check for check in result.key_checks[:5] if check]
    lines = [f"- {check}" for check in checks] or ["未发现规则层面的风险项。"]
    suggestions = list(
        dict.fromkeys(
            item.suggestion.strip()
            for item in result.results
            if item.status in {"fail", "warn"} and item.suggestion.strip()
        )
    )[:2]
    if suggestions:
        lines.extend(["", "建议：" + "；".join(suggestions)])
    return "\n".join(lines)


async def _risks(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await AnalyticsAiService(tool_auth(), db).risks(_query(data, scope))
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_perf_summary,biz_review_self_eval,biz_data_demand",
            facts=[
                fact("高风险规则数", result.scope.period_code, result.summary.get("fail", 0), "项", result.scope.period_code),
                fact("提示规则数", result.scope.period_code, result.summary.get("warn", 0), "项", result.scope.period_code),
                fact("未评估规则数", result.scope.period_code, result.summary.get("unassessed", 0), "项", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=_risk_answer(result),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={RISK_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _report(**kwargs) -> dict:
    try:
        data = AnalyticsReportInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await AnalyticsAiService(tool_auth(), db).report(
                AnalyticsReportRequest(
                    period_code=data.period_code or scope.get("period_code"),
                    dept_id=data.dept_id or scope.get("dept_id"),
                    org_type=data.org_type,
                    report_type=data.report_type if data.report_type in ("dept", "org", "quarter", "risk", "management") else "org",
                    semantic=False,
                )
            )
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_perf_summary,biz_review_self_eval,biz_data_demand",
            facts=[
                fact("报告小节数", result.title, len(result.sections), "节", result.scope.period_code),
                fact("重点核查事项", result.title, len(result.key_checks), "项", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=result.sections[0].content[:500] if result.sections else "报告已生成。",
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={REPORT_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _quality(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await DataAiService(tool_auth(), db).quality(_query(data, scope))
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_perf_summary,biz_review_self_eval,biz_data_demand,biz_index_library",
            facts=[
                fact("数据质量问题", result.scope.period_code, result.summary.get("findings", 0), "项", result.scope.period_code),
                fact("高风险问题", result.scope.period_code, result.summary.get("fail", 0), "项", result.scope.period_code),
                fact("提示问题", result.scope.period_code, result.summary.get("warn", 0), "项", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer="；".join(
                f"{item.name} {item.findings} 项" for item in result.dimensions if item.findings
            ) or "六维检查未发现需要处理的问题。",
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={QUALITY_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _coverage(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await DataAiService(tool_auth(), db).coverage(_query(data, scope))
        summary = result.summary
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_contract_target,biz_data_demand,biz_review_self_eval",
            facts=[
                fact("指标总数", result.scope.period_code, summary.get("indicators", 0), "项", result.scope.period_code),
                fact("已确认证据指标", result.scope.period_code, summary.get("confirmed", 0), "项", result.scope.period_code),
                fact("缺少证据指标", result.scope.period_code, summary.get("none", 0), "项", result.scope.period_code),
                fact("逾期数据需求", result.scope.period_code, summary.get("demand_overdue", 0), "条", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=(
                f"共 {summary.get('indicators', 0)} 项指标：已确认证据 {summary.get('confirmed', 0)} 项、"
                f"待确认 {summary.get('pending', 0)} 项、无证据 {summary.get('none', 0)} 项。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={COVERAGE_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _demand(**kwargs) -> dict:
    try:
        data = AnalyticsToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await DataAiService(tool_auth(), db).demand_suggestions(_query(data, scope))
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_data_demand,biz_contract_target,biz_index_library",
            facts=[
                fact("数据需求草稿", result.scope.period_code, len(result.drafts), "条", result.scope.period_code),
                fact("逾期/待处理需求", result.scope.period_code, len(result.reminders), "条", result.scope.period_code),
                fact("需求检查提示", result.scope.period_code, len(result.checks), "项", result.scope.period_code),
            ],
            warnings=result.warnings,
            answer=(
                f"已生成 {len(result.drafts)} 条数据需求草稿建议、{len(result.reminders)} 条逾期/待处理提醒；"
                "草稿只作建议，仍走原有保存与提交流程。"
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={DEMAND_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _data_query(**kwargs) -> dict:
    try:
        data = DataQueryToolInput(**kwargs)
        scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
        async with async_db_session() as db:
            result = await DataAiService(tool_auth(), db).query(
                DataQueryRequest(
                    question=data.question,
                    period_code=data.period_code or scope.get("period_code"),
                    dept_id=data.dept_id or scope.get("dept_id"),
                    limit=data.limit,
                )
            )
        status = result.status
        if status == "forbidden":
            return {
                "status": "error",
                "error_type": "permission_denied",
                "error": result.answer,
                "data": result.model_dump(mode="json"),
                "facts": [],
                "provenance": [],
            }
        facts = [
            fact(item.get("metric", ""), result.plan.topic, item.get("value", ""), item.get("unit", ""), result.plan.period_code)
            for item in result.facts
        ]
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table={
                "overdue_demands": "biz_data_demand",
                "missing_evidence": "biz_contract_target,biz_data_demand",
                "metric_definition": "biz_index_library",
            }.get(result.plan.topic, "biz_perf_summary,biz_review_self_eval"),
            facts=facts,
            warnings=result.warnings,
            answer=result.answer or ("查询未命中受控主题" if status == "unsupported" else ""),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={QUERY_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _definition(**kwargs) -> dict:
    try:
        data = DefinitionToolInput(**kwargs)
        scope = resolve_scope(period_code=data.period_code)
        async with async_db_session() as db:
            result = await DataAiService(tool_auth(), db).definition(data.keyword, data.period_code or scope.get("period_code"))
        return ok_payload(
            scope,
            result.model_dump(mode="json"),
            source_table="biz_index_library,biz_perf_summary_rule",
            facts=[
                fact("指标版本", result.selected.name if result.selected else result.keyword, result.selected.version if result.selected else "—", "版", result.keyword),
                fact("指标状态", result.selected.name if result.selected else result.keyword, "启用" if result.selected and result.selected.status == 0 else "未匹配", "", result.keyword),
            ],
            warnings=result.warnings,
            answer=(
                f"指标「{result.selected.name}」：{result.definition or '指标库未维护定义'}"
                if result.selected
                else (result.warnings[0] if result.warnings else f"指标库没有匹配「{result.keyword}」的指标。")
            ),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={DEFINITION_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


def _severity(status: str) -> str:
    return {"fail": "block", "warn": "warn", "unassessed": "info", "pass": "info"}.get(status, "info")


def _table(title: str, columns: list[tuple[str, str]], rows: list[dict], total: int) -> Artifact:
    return Artifact.build(
        artifact_type="table",
        title=title,
        status="verified",
        data={
            "columns": [{"key": key, "label": label} for key, label in columns[:12]],
            "rows": [
                {key: str(row.get(key, ""))[:200] for key, _label in columns[:12]}
                for row in rows[:50]
            ],
            "total_count": max(total, len(rows[:50])),
        },
    )


@register_artifact_extractor(OVERVIEW_TOOL)
def _overview_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    counts = data.get("counts") or {}
    scores = (data.get("scores") or {}).get("comprehensive") or {}
    achievement = data.get("achievement") or {}
    items = [
        {"label": "已生效部门", "value": str(counts.get("effective", 0)), "unit": "个"},
        {"label": "待评价", "value": str(counts.get("pending", 0)), "unit": "个"},
        {"label": "综合得分均值", "value": scores.get("average") or "—", "unit": "分"},
        {"label": "指标达成率", "value": achievement.get("achievement_rate") or "—", "unit": "%"},
    ]
    artifacts = [
        Artifact.build(artifact_type="metric_cards", title="绩效概览", status="verified", data={"items": items})
    ]
    distribution = data.get("score_distribution") or []
    if distribution:
        artifacts.append(
            Artifact.build(
                artifact_type="bar_chart",
                title="综合得分分布",
                status="verified",
                data={
                    "categories": [row["name"] for row in distribution],
                    "series": [{"name": "部门数", "values": [float(row["count"]) for row in distribution]}],
                },
            )
        )
    gaps = [gap for gap in (data.get("gaps") or []) if gap.get("count")]
    if gaps:
        artifacts.append(
            Artifact.build(
                artifact_type="checklist",
                title="数据缺口",
                status="verified",
                data={
                    "items": [
                        {
                            "code": str(gap.get("code", ""))[:64],
                            "severity": "warn",
                            "message": f"{gap.get('name')}：{gap.get('count')}（{gap.get('detail')}）"[:500],
                        }
                        for gap in gaps[:20]
                    ]
                },
            )
        )
    return artifacts


@register_artifact_extractor(TREND_TOOL)
def _trend_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    series = (data.get("series") or [{}])[0]
    points = [point for point in (series.get("points") or []) if point.get("comprehensive_score") is not None]
    if len(points) < 2:
        return []
    return [
        Artifact.build(
            artifact_type="line_chart",
            title="综合得分趋势",
            status="verified",
            data={
                "categories": [point["period_code"] for point in points],
                "series": [
                    {
                        "name": "综合得分",
                        "values": [float(point["comprehensive_score"]) for point in points],
                    }
                ],
            },
        )
    ]


@register_artifact_extractor(CONTRIBUTION_TOOL)
def _contribution_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    rows = (payload.get("data") or {}).get("rows") or []
    if not rows:
        return []
    return [
        _table(
            "指标贡献分解",
            [
                ("index_name", "指标"),
                ("weight", "权重"),
                ("delta", "差值"),
                ("weighted_delta", "加权贡献"),
                ("share", "占比%"),
            ],
            rows,
            len(rows),
        )
    ]


@register_artifact_extractor(RISK_TOOL)
def _risk_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    results = (payload.get("data") or {}).get("results") or []
    items = [result for result in results if result.get("status") != "pass"]
    if not items:
        return []
    return [
        Artifact.build(
            artifact_type="checklist",
            title="绩效风险诊断",
            status="verified",
            data={
                "items": [
                    {
                        "code": str(item.get("code", ""))[:64],
                        "severity": _severity(item.get("status", "")),
                        "message": f"{item.get('name')}：{'；'.join(item.get('facts') or [])}"[:500],
                    }
                    for item in items[:50]
                ]
            },
        )
    ]


@register_artifact_extractor(REPORT_TOOL)
def _report_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    sections = data.get("sections") or []
    artifacts: list[Artifact] = []
    if sections:
        artifacts.append(
            Artifact.build(
                artifact_type="brief",
                title=str(data.get("title") or "绩效分析报告")[:128],
                status="verified",
                data={
                    "sections": [
                        {
                            "title": str(section.get("title") or "")[:64],
                            "content": (
                                section.get("content")
                                or "；".join(f"{item.get('label')} {item.get('value')}" for item in (section.get("items") or []))
                            )[:4000],
                        }
                        for section in sections[:12]
                    ]
                },
            )
        )
    for chart in (data.get("charts") or [])[:4]:
        categories = chart.get("categories") or []
        series = chart.get("series") or []
        if not categories or not series:
            continue
        values: list[float] = []
        try:
            values = [float(value) for value in series[0].get("data") or []]
        except (TypeError, ValueError):
            continue
        if len(values) != len(categories):
            continue
        artifacts.append(
            Artifact.build(
                artifact_type="bar_chart" if chart.get("chart_type") in ("bar", "pie") else "line_chart",
                title=str(chart.get("title") or "图表")[:128],
                status="verified",
                data={
                    "categories": [str(item)[:32] for item in categories[:120]],
                    "series": [{"name": str(series[0].get("name") or "数值")[:64], "values": values[:120]}],
                },
            )
        )
    for table in (data.get("tables") or [])[:4]:
        columns = table.get("columns") or []
        rows = table.get("rows") or []
        if not columns or not rows:
            continue
        try:
            artifacts.append(
                _table(
                    str(table.get("title") or "表格")[:128],
                    [(column.get("key", ""), column.get("label", "")) for column in columns],
                    rows,
                    len(rows),
                )
            )
        except Exception:  # noqa: BLE001 - 报告表格不合法时跳过，不阻断其他产物
            continue
    return artifacts


@register_artifact_extractor(QUALITY_TOOL)
def _quality_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    dimensions = data.get("dimensions") or []
    findings = data.get("findings") or []
    artifacts = [
        _table(
            "数据质量六维",
            [("code", "维度"), ("name", "名称"), ("status", "状态"), ("findings", "问题数")],
            dimensions,
            len(dimensions),
        )
    ] if dimensions else []
    if findings:
        artifacts.append(
            Artifact.build(
                artifact_type="checklist",
                title="数据质量问题",
                status="verified",
                data={
                    "items": [
                        {
                            "code": str(item.get("code", ""))[:64],
                            "severity": "block" if item.get("severity") == "high" else "warn" if item.get("severity") in ("medium", "low") else "info",
                            "message": f"{item.get('name')}：{item.get('detail')}"[:500],
                        }
                        for item in findings[:50]
                    ]
                },
            )
        )
    return artifacts


@register_artifact_extractor(COVERAGE_TOOL)
def _coverage_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    rows = data.get("rows") or []
    if not rows:
        return []
    return [
        _table(
            "证据覆盖",
            [("dept_name", "部门"), ("index_name", "指标"), ("demand_status", "证据状态"), ("match_method", "匹配方式")],
            rows,
            len(rows),
        )
    ]


@register_artifact_extractor(DEMAND_TOOL)
def _demand_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    drafts = data.get("drafts") or []
    reminders = data.get("reminders") or []
    artifacts: list[Artifact] = []
    if drafts:
        artifacts.append(
            _table(
                "数据需求草稿建议",
                [
                    ("index_name", "指标"),
                    ("provider_dept_name", "承接部门"),
                    ("requires_manual_selection", "需人工选择"),
                    ("demand_content", "需求内容"),
                ],
                drafts,
                len(drafts),
            )
        )
    if reminders:
        artifacts.append(
            Artifact.build(
                artifact_type="checklist",
                title="数据需求提醒",
                status="verified",
                data={
                    "items": [
                        {
                            "code": f"demand-{item.get('kind')}",
                            "severity": "block" if item.get("kind") == "overdue" else "warn",
                            "message": f"#{item.get('demand_id')} {item.get('demand_content')}（{item.get('status')}）"[:500],
                        }
                        for item in reminders[:50]
                    ]
                },
            )
        )
    return artifacts


@register_artifact_extractor(QUERY_TOOL)
def _query_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    rows = data.get("rows") or []
    columns = data.get("columns") or []
    if not rows or not columns:
        return []
    return [
        _table(
            "查询结果",
            [(column.get("key", ""), column.get("label", "")) for column in columns],
            rows,
            len(rows),
        )
    ]


@register_artifact_extractor(DEFINITION_TOOL)
def _definition_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    if not data.get("selected"):
        return []
    sections = [
        {"title": "指标定义", "content": (data.get("definition") or "指标库未维护定义")[:4000]},
        {"title": "取数来源", "content": (data.get("source_dept_name") or "未维护")[:4000]},
        {"title": "评分规则", "content": "；".join(f"{key}={value}" for key, value in (data.get("scoring_rule") or {}).items())[:4000] or "未配置"},
        {"title": "口径说明", "content": (data.get("policy_note") or "")[:4000]},
    ]
    return [
        Artifact.build(
            artifact_type="brief",
            title=f"指标口径：{data.get('selected', {}).get('name', '')}"[:128],
            status="verified",
            data={"sections": sections},
        )
    ]


_DEFS: tuple[tuple[str, type, Any, str, list[str], frozenset[str], frozenset[str]], ...] = (
    (
        OVERVIEW_TOOL,
        AnalyticsToolInput,
        _overview,
        "只读查询绩效分析概览：部门/组织统计、得分与等级分布、指标达成、评价进度、数据缺口与战略完成情况；不改变评分。",
        ["绩效", "分析", "概览", "只读"],
        frozenset({"module_perf:review:query"}),
        frozenset(),
    ),
    (
        TREND_TOOL,
        AnalyticsToolInput,
        _trend,
        "只读分析同比/环比、季度趋势、部门对比与自评/初审/最终差异；缺失周期不补 0，不可比数据明确标注。",
        ["绩效", "分析", "趋势", "对比", "只读"],
        frozenset({"module_perf:review:query"}),
        frozenset(),
    ),
    (
        CONTRIBUTION_TOOL,
        AnalyticsToolInput,
        _contribution,
        "只读分解指标对得分差异的贡献：逐项差值×权重÷100，区分数学分解与待核查假设；不做因果推断。",
        ["绩效", "分析", "贡献", "差异", "只读"],
        frozenset({"module_perf:review:query"}),
        frozenset(),
    ),
    (
        RISK_TOOL,
        AnalyticsToolInput,
        _risks,
        "按 RulePack performance-analysis/v1 做绩效风险诊断：未达标、连续下降、进度滞后、证据缺口、自评差异；只提示不判定。",
        ["绩效", "分析", "风险", "规则", "只读"],
        frozenset({"module_perf:review:query"}),
        frozenset(),
    ),
    (
        REPORT_TOOL,
        AnalyticsReportInput,
        _report,
        "生成确定性绩效分析报告：核心结论、概览、趋势、差异、风险、待核查、建议与数据来源；默认不调用模型。",
        ["绩效", "分析", "报告", "只读"],
        frozenset({"module_perf:review:query"}),
        frozenset(),
    ),
    (
        QUALITY_TOOL,
        AnalyticsToolInput,
        _quality,
        "数据中心视角的数据质量诊断：完整性/唯一性/一致性/时效性/有效性/可追溯性；复用现有规则，只读不清洗。",
        ["数据", "质量", "诊断", "只读"],
        frozenset({"module_perf:data_quality:query"}),
        frozenset(),
    ),
    (
        COVERAGE_TOOL,
        AnalyticsToolInput,
        _coverage,
        "指标与数据需求/证据的覆盖分析：已确认、待确认、无证据、重复关联与部门缺口；候选匹配不自动成为正式证据。",
        ["数据", "证据", "覆盖", "只读"],
        frozenset({"module_perf:data_quality:query"}),
        frozenset(),
    ),
    (
        DEMAND_TOOL,
        AnalyticsToolInput,
        _demand,
        "按缺少证据的指标生成数据需求草稿建议与重复/逾期提醒；只返回建议，不创建需求、不编造责任人。",
        ["数据", "需求", "草稿", "只读"],
        frozenset({"module_perf:demand:query"}),
        frozenset(),
    ),
    (
        QUERY_TOOL,
        DataQueryToolInput,
        _data_query,
        "自然语言受控查询：部门绩效、未达标指标、未完成评价、逾期需求、缺证据指标、部门趋势、贡献分解、指标口径；不执行任意 SQL。",
        ["数据", "查询", "自然语言", "只读"],
        frozenset(),
        frozenset({"module_perf:review:query", "module_perf:demand:query", "module_perf:index:query", "module_perf:data_quality:query"}),
    ),
    (
        DEFINITION_TOOL,
        DefinitionToolInput,
        _definition,
        "统计口径问答：指标定义、计算口径、取数来源、版本与当期评分规则；制度原文需知识库检索，未入库不虚构。",
        ["数据", "口径", "指标", "只读"],
        frozenset({"module_perf:index:query"}),
        frozenset(),
    ),
)

TOOL_NAMES = tuple(item[0] for item in _DEFS)


def register_analytics_tools() -> None:
    """注册智析/智数工具与产物提取器；重复调用保持幂等。"""
    for name, schema, coroutine, description, tags, permissions, any_permissions in _DEFS:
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
                required_permissions=permissions,
                any_permissions=any_permissions,
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                evidence_domains=PERF_DOMAIN,
            )
        )
    for name in TOOL_NAMES:
        if name not in EXTRACTORS:
            register_evidence_extractor(name)(_facts_extractor)


__all__ = ["TOOL_NAMES", "register_analytics_tools"]
