"""P9.1 智能绩效报告：把确定性统计组织成固定结构的报告。

报告中的数字全部来自 ``overview/trend/contribution/risks`` 的结果，
图表与表格由服务端确定性构建；模型只允许在 ``semantic=True`` 时对文字做一次润色，
不得新增数字、原因或结论。
"""

from __future__ import annotations

from typing import Any

from app.modules.perf.analytics_ai.schema import (
    AnalyticsContributionOut,
    AnalyticsOverviewOut,
    AnalyticsReportChart,
    AnalyticsReportOut,
    AnalyticsReportSection,
    AnalyticsReportTable,
    AnalyticsRiskOut,
    AnalyticsScopeOut,
    AnalyticsTrendOut,
)

REPORT_TITLES = {
    "dept": "部门绩效分析报告",
    "org": "组织绩效汇总报告",
    "quarter": "季度经营绩效报告",
    "risk": "重点指标风险简报",
    "management": "管理层绩效决策简报",
}

SECTION_TITLES = {
    "conclusion": "核心结论",
    "overview": "绩效概览",
    "strategy": "战略目标完成情况",
    "trend": "关键数据及趋势",
    "difference": "部门与指标差异",
    "risk": "重点风险及数据缺口",
    "checks": "待核查事项",
    "actions": "改进建议",
    "source": "数据来源及统计口径",
}


def _fmt(value: Any, unit: str = "") -> str:
    if value in (None, ""):
        return "—"
    return f"{value}{unit}"


def _overview_items(overview: AnalyticsOverviewOut) -> list[dict[str, str]]:
    counts = overview.counts
    scores = overview.scores.final
    comprehensive = overview.scores.comprehensive
    return [
        {"label": "分析部门数", "value": str(counts.total), "unit": "个"},
        {"label": "已生效结果", "value": str(counts.effective), "unit": "个"},
        {"label": "待评价", "value": str(counts.pending), "unit": "个"},
        {"label": "缺失/未发起", "value": str(counts.missing), "unit": "个"},
        {"label": "综合得分均值", "value": _fmt(comprehensive.average), "unit": "分"},
        {"label": "最终得分均值", "value": _fmt(scores.average), "unit": ""},
        {"label": "指标达成率", "value": _fmt(overview.achievement.achievement_rate), "unit": "%"},
        {"label": "无数据证据指标", "value": str(next((gap.count for gap in overview.gaps if gap.code == "evidence_missing"), 0)), "unit": "项"},
    ]


def _conclusion(overview: AnalyticsOverviewOut, risk: AnalyticsRiskOut) -> str:
    counts = overview.counts
    parts = [
        f"{overview.scope.period_code} 共 {counts.total} 个部门，已生效 {counts.effective} 个、"
        f"待评价 {counts.pending} 个、缺失 {counts.missing} 个。"
    ]
    if overview.scores.comprehensive.average is not None:
        parts.append(
            f"已生效部门综合得分均值 {overview.scores.comprehensive.average} 分"
            f"（最终得分均值 {_fmt(overview.scores.final.average)}）。"
        )
    if overview.achievement.achievement_rate is not None:
        parts.append(
            f"可比较指标 {overview.achievement.achieved + overview.achievement.below} 项，"
            f"达成率 {overview.achievement.achievement_rate}%。"
        )
    failed = [item for item in risk.results if item.status == "fail"]
    warned = [item for item in risk.results if item.status == "warn"]
    if failed:
        parts.append(f"存在 {len(failed)} 项高风险：{failed[0].name}。")
    elif warned:
        parts.append(f"存在 {len(warned)} 项待关注提示：{warned[0].name}。")
    else:
        parts.append("未发现规则层面的高风险项。")
    return "".join(parts)


def _trend_section(trend: AnalyticsTrendOut) -> tuple[str, list[dict[str, str]]]:
    series = trend.series[0] if trend.series else None
    if series is None or not series.points:
        return "当前范围内没有可比较的历史周期。", []
    points = [point for point in series.points if point.comprehensive_score is not None]
    if not points:
        return "历史周期没有已生效结果，无法形成趋势。", []
    first, last = points[0], points[-1]
    content = (
        f"从 {first.period_code} 到 {last.period_code}，"
        f"综合得分由 {first.comprehensive_score} 变为 {last.comprehensive_score}。"
    )
    if trend.qoq and trend.qoq.change is not None:
        content += f"环比变化 {trend.qoq.change}，增长率 {_fmt(trend.qoq.growth_rate)}%。"
    if trend.yoy and trend.yoy.change is not None:
        content += f"同比变化 {trend.yoy.change}，增长率 {_fmt(trend.yoy.growth_rate)}%。"
    if any(not point.comparable for point in series.points[1:]):
        content += "部分周期缺失或口径不一致，已标注为不可比，未补 0。"
    items = [
        {
            "label": point.period_code,
            "value": point.comprehensive_score or "—",
            "unit": f"（{point.reason or point.status}）" if point.reason else "",
        }
        for point in series.points
    ]
    return content, items


def _contribution_table(contribution: AnalyticsContributionOut) -> AnalyticsReportTable:
    columns = [
        {"key": "index_name", "label": "指标"},
        {"key": "weight", "label": "权重"},
        {"key": "delta", "label": "差值"},
        {"key": "weighted_delta", "label": "加权贡献"},
        {"key": "share", "label": "占比%"},
    ]
    rows = [
        {
            "index_name": row.index_name,
            "weight": row.weight,
            "delta": row.delta or "—",
            "weighted_delta": row.weighted_delta or "—",
            "share": row.share or "—",
        }
        for row in contribution.rows[:10]
    ]
    return AnalyticsReportTable(code="contribution", title="指标贡献分解", columns=columns, rows=rows)


def _dept_table(overview: AnalyticsOverviewOut, trend: AnalyticsTrendOut) -> AnalyticsReportTable:
    columns = [
        {"key": "dept_name", "label": "部门"},
        {"key": "self_weighted_score", "label": "自评加权"},
        {"key": "initial_weighted_score", "label": "初审加权"},
        {"key": "final_score", "label": "最终分"},
        {"key": "self_vs_final", "label": "自评→最终"},
        {"key": "rank", "label": "排名"},
    ]
    rows = [
        {
            "dept_name": row.dept_name,
            "self_weighted_score": row.self_weighted_score or "—",
            "initial_weighted_score": row.initial_weighted_score or "—",
            "final_score": row.final_score or "—",
            "self_vs_final": row.self_vs_final or "—",
            "rank": str(row.rank) if row.rank is not None else "—",
        }
        for row in trend.dept_comparison[:50]
    ]
    return AnalyticsReportTable(code="dept_compare", title="部门得分对比", columns=columns, rows=rows)


def _actions(overview: AnalyticsOverviewOut, risk: AnalyticsRiskOut) -> list[str]:
    actions: list[str] = []
    counts = overview.counts
    if counts.pending or counts.missing:
        actions.append(
            f"跟进 {counts.pending + counts.missing} 个未完成/未发起评价的部门，完成后重新查看分析"
        )
    evidence = next((gap.count for gap in overview.gaps if gap.code == "evidence_missing"), 0)
    if evidence:
        actions.append(f"为 {evidence} 项缺少数据证据的指标补充数据需求或确认既有证据")
    if overview.achievement.below:
        actions.append(f"复核 {overview.achievement.below} 项数值未达目标指标的口径、完成值与指标方向")
    quality = next((gap for gap in overview.gaps if gap.code == "quality_fail"), None)
    if quality and quality.count:
        actions.append(f"处理 {quality.count} 项数据质量冲突（周期/部门/单位/来源）")
    for item in risk.results:
        if item.code == "perf-self-review-diff" and item.status == "warn":
            actions.append("复核自评与最终评价差异较大的评分依据与校准记录")
            break
    if any(item.code == "perf-strategy-unlinked" for item in risk.results):
        actions.append("补充战略目标与指标库的关联，便于战略完成情况可追溯")
    if not actions:
        actions.append("本期未发现需要立即处理的风险；保持现有节奏并持续跟踪数据质量")
    return actions


def _risk_section(risk: AnalyticsRiskOut) -> tuple[str, list[dict[str, str]]]:
    non_pass = [item for item in risk.results if item.status in ("fail", "warn")]
    if not non_pass:
        return "规则层面未发现风险项。", []
    content = f"共 {len(non_pass)} 项风险/提示；其中失败 {sum(item.status == 'fail' for item in non_pass)} 项。"
    items = [
        {
            "label": item.name,
            "value": item.status,
            "unit": "；".join(item.facts[:2])[:200],
        }
        for item in non_pass[:10]
    ]
    return content, items


def build_report(
    *,
    scope: AnalyticsScopeOut,
    report_type: str,
    overview: AnalyticsOverviewOut,
    trend: AnalyticsTrendOut,
    contribution: AnalyticsContributionOut,
    risk: AnalyticsRiskOut,
    semantic: bool = False,
    cache: str = "bypass",
) -> AnalyticsReportOut:
    """按固定 8 段结构生成报告；不包含任何模型生成的事实。"""
    title = REPORT_TITLES.get(report_type, REPORT_TITLES["org"])
    if report_type == "dept" and scope.dept_name:
        title = f"{scope.dept_name}绩效分析报告"

    sections: list[AnalyticsReportSection] = []

    def add(code: str, content: str, items: list[dict[str, str]] | None = None, source: str = "") -> None:
        sections.append(
            AnalyticsReportSection(
                code=code,
                title=SECTION_TITLES[code],
                content=content,
                items=items or [],
                source=source,
            )
        )

    if report_type in ("dept", "org", "quarter", "management"):
        add("conclusion", _conclusion(overview, risk), source="规则结论与确定性统计")
        add(
            "overview",
            f"{scope.period_code} 已生效 {overview.counts.effective} 个部门；"
            f"综合得分均值 {_fmt(overview.scores.comprehensive.average)} 分。",
            _overview_items(overview),
            source="biz_perf_summary（仅已生效状态）",
        )
        if overview.strategy is not None:
            strategy = overview.strategy
            add(
                "strategy",
                f"战略跟踪（{strategy.period} {strategy.quarter}）：已填报 {strategy.reported} 项、"
                f"已完成 {strategy.completed} 项、风险 {strategy.at_risk} 项、未填报 {strategy.not_reported} 项；"
                f"完成率 {_fmt(strategy.completion_rate)}%。{strategy.note}",
                source="biz_strategy_l1_tracking",
            )

    if report_type in ("dept", "org", "quarter", "management"):
        content, items = _trend_section(trend)
        add("trend", content, items, source="biz_perf_summary（历史周期）")

    if report_type in ("dept", "org", "quarter", "management"):
        top = contribution.rows[0] if contribution.rows else None
        content = (
            f"贡献口径：{contribution.method}。合计 {_fmt(contribution.total_delta)}。"
            if top is None
            else f"贡献口径：{contribution.method}。合计 {_fmt(contribution.total_delta)}；"
            f"影响最大的是「{top.index_name}」（加权贡献 {top.weighted_delta}）。"
        )
        add("difference", content, source=contribution.benchmark)

    if report_type in ("dept", "org", "quarter", "risk", "management"):
        content, items = _risk_section(risk)
        for gap in overview.gaps:
            if gap.count:
                items.append({"label": gap.name, "value": str(gap.count), "unit": gap.detail})
        add("risk", content, items, source=f"RulePack {risk.rule_version}")

    if report_type in ("dept", "org", "quarter", "risk", "management"):
        checks = risk.key_checks or ["无需强制核查项"]
        add("checks", "以下事项需要人工核对，分析结果不替代正式判定。", [
            {"label": f"核查 {index + 1}", "value": text, "unit": ""}
            for index, text in enumerate(checks)
        ])

    if report_type in ("dept", "org", "quarter", "management"):
        actions = _actions(overview, risk)
        add("actions", "以下建议只针对已发现的数据与流程缺口，未推断经营原因。", [
            {"label": f"建议 {index + 1}", "value": text, "unit": ""}
            for index, text in enumerate(actions)
        ])

    add(
        "source",
        f"数据快照 {scope.data_version}；规则版本 {scope.rule_version}；"
        f"统计口径：仅已生效状态（{'/'.join(scope.status_scope)}），缺失与待评价不计 0。",
        [
            {"label": "绩效汇总", "value": "biz_perf_summary", "unit": "已生效状态"},
            {"label": "评价结果", "value": "contract-evaluation/v1", "unit": "自评/初审/最终"},
            {"label": "数据证据", "value": "data-collection-evidence/v1", "unit": "数据合集"},
            {"label": "生成时间", "value": scope.generated_at, "unit": ""},
        ],
    )

    charts: list[AnalyticsReportChart] = []
    if overview.score_distribution:
        charts.append(
            AnalyticsReportChart(
                code="score_distribution",
                title="综合得分分布",
                chart_type="bar",
                categories=[row.name for row in overview.score_distribution],
                series=[{"name": "部门数", "data": [str(row.count) for row in overview.score_distribution]}],
                unit="个",
            )
        )
    if overview.grade_distribution:
        charts.append(
            AnalyticsReportChart(
                code="grade_distribution",
                title="PBC 等级分布",
                chart_type="pie",
                categories=[row.name for row in overview.grade_distribution],
                series=[{"name": "部门数", "data": [str(row.count) for row in overview.grade_distribution]}],
                unit="个",
            )
        )
    series = trend.series[0] if trend.series else None
    if series and len([point for point in series.points if point.comprehensive_score]) >= 2:
        points = [point for point in series.points if point.comprehensive_score is not None]
        charts.append(
            AnalyticsReportChart(
                code="score_trend",
                title="综合得分趋势",
                chart_type="line",
                categories=[point.period_code for point in points],
                series=[{"name": "综合得分", "data": [point.comprehensive_score or "" for point in points]}],
                unit="分",
            )
        )

    tables = [_dept_table(overview, trend)]
    if contribution.rows:
        tables.append(_contribution_table(contribution))

    return AnalyticsReportOut(
        scope=scope,
        report_type=report_type,  # type: ignore[arg-type]
        title=title,
        sections=sections,
        charts=charts,
        tables=tables,
        sources=[
            {"name": "绩效汇总", "table": "biz_perf_summary", "filter": f"period={scope.period_code}"},
            {"name": "评价结果", "table": "contract-evaluation/v1", "filter": f"period={scope.period_code}"},
            {"name": "数据需求", "table": "data-collection-evidence/v1", "filter": f"period={scope.period_code}"},
        ],
        key_checks=risk.key_checks,
        semantic=semantic,
        cache=cache,  # type: ignore[arg-type]
        warnings=sorted({*overview.warnings, *trend.warnings, *contribution.warnings, *risk.warnings}),
    )


__all__ = ["REPORT_TITLES", "build_report"]
