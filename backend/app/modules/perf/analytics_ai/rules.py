"""P9.1 绩效风险诊断 RulePack ``performance-analysis/v1``。

边界：
- 只输出辅助结论，``blocking`` 恒为 False，不改变任何正式评分或审批结果；
- 复用 ``PerformanceService.validation`` 的既有异常规则，不复制业务口径；
- 未取得业务确认的阈值（差异、下降幅度）标 ``parameter_source=auxiliary``，只作提示；
- 红黑榜、底限型指标没有正式算法，一律 ``unassessed``，不排名、不扣分、不否决。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.modules.perf.analytics_ai.schema import AnalyticsRuleResult

RULE_VERSION = "performance-analysis/v1"
SCENARIO = "绩效分析"

ZERO = Decimal("0")


@dataclass
class RuleContext:
    """规则输入：全部为已计算好的确定性事实，规则本身不再查询数据库。"""

    period_code: str
    today: date
    period_end: date | None = None
    counts: dict[str, int] = field(default_factory=dict)
    rule_configured: bool = False
    anomalies: list[dict[str, Any]] = field(default_factory=list)
    achievement: dict[str, Any] = field(default_factory=dict)
    coverage: dict[str, int] = field(default_factory=dict)
    quality: dict[str, int] = field(default_factory=dict)
    self_review_diffs: list[tuple[str, Decimal]] = field(default_factory=list)
    trend_direction: str = "unknown"
    trend_change: str | None = None
    trend_comparable: bool = False
    trend_reason: str = ""
    previous_period: str = ""
    strategy_unlinked: int = 0
    strategy_completion_rate: str | None = None
    special_attributes: list[tuple[str, str]] = field(default_factory=list)
    difference_threshold: Decimal = Decimal("5")
    decline_threshold: Decimal = Decimal("2")


def _result(
    code: str,
    name: str,
    status: str,
    *,
    object_: str = "",
    facts: list[str],
    suggestion: str = "",
    severity: str = "info",
    parameter_source: str = "none",
    location: str = "",
) -> AnalyticsRuleResult:
    return AnalyticsRuleResult(
        code=code,
        name=name,
        version=RULE_VERSION,
        scenario=SCENARIO,
        object=object_,
        status=status,  # type: ignore[arg-type]
        blocking=False,
        facts=facts,
        location=location,
        suggestion=suggestion,
        severity=severity,  # type: ignore[arg-type]
        parameter_source=parameter_source,  # type: ignore[arg-type]
    )


def evaluate(ctx: RuleContext) -> list[AnalyticsRuleResult]:
    """按固定顺序输出规则结论；同一编码只输出一条，事实聚合。"""
    results: list[AnalyticsRuleResult] = []
    effective = int(ctx.counts.get("effective", 0))
    pending = int(ctx.counts.get("pending", 0))
    missing = int(ctx.counts.get("missing", 0))
    draft = int(ctx.counts.get("draft", 0))
    total = int(ctx.counts.get("total", 0))

    results.append(
        _result(
            "perf-result-present",
            "存在已生效绩效结果",
            "pass" if effective else "fail",
            facts=[f"已生效 {effective} 个部门，待评价 {pending} 个、缺失 {missing} 个、草稿/规则未配置 {draft} 个"],
            suggestion="未评价部门不参与均值、达成率与排名；需要正式结论时先完成评价流程",
            severity="info" if effective else "fail",
            parameter_source="business",
        )
    )
    if missing:
        results.append(
            _result(
                "perf-status-missing",
                "部门未发起评价",
                "warn",
                object_=f"{missing} 个部门",
                facts=[f"{ctx.period_code} 有 {missing} 个部门没有评价结果"],
                suggestion="核对评价排期与责任人；缺失不计 0 分",
                severity="warn",
                parameter_source="business",
            )
        )
    if pending:
        results.append(
            _result(
                "perf-status-pending",
                "评价流程未完成",
                "warn",
                object_=f"{pending} 个部门",
                facts=[f"{ctx.period_code} 有 {pending} 个部门评价未完成"],
                suggestion="跟进自评/初审/得分评审节点，未完成前不纳入正式统计",
                severity="warn",
                parameter_source="business",
            )
        )
    if not ctx.rule_configured:
        results.append(
            _result(
                "perf-rule-config",
                "汇总计算规则未配置",
                "warn",
                facts=["本周期未配置综合权重/加速/封顶/PBC 规则，派生系数为空"],
                suggestion="由业务确认口径后在绩效汇总规则中配置；分析不臆造系数",
                severity="warn",
                parameter_source="business",
            )
        )

    # 既有汇总校验规则：按编码聚合，作为风险明细而不是重复实现。
    by_code: dict[str, list[str]] = {}
    severity_by_code: dict[str, str] = {}
    for anomaly in ctx.anomalies:
        code = str(anomaly.get("code") or "")
        if not code:
            continue
        by_code.setdefault(code, []).append(
            f"{anomaly.get('dept_name') or '未命名部门'}：{anomaly.get('message') or ''}"
        )
        severity_by_code[code] = anomaly.get("severity") or "warning"
    for code, facts in by_code.items():
        warn = severity_by_code.get(code) == "warning"
        results.append(
            _result(
                f"perf-anomaly:{code}",
                "汇总结果校验异常",
                "warn" if warn else "fail",
                object_=f"{len(facts)} 条",
                facts=facts[:10],
                suggestion="按校验提示人工核对；分析结果不改变汇总分数",
                severity="warn" if warn else "fail",
                parameter_source="business",
                location=f"PerformanceService.validation:{ctx.period_code}",
            )
        )

    achievement = ctx.achievement or {}
    if int(achievement.get("below", 0)):
        results.append(
            _result(
                "perf-target-miss",
                "指标数值未达目标",
                "warn",
                object_=f"{achievement.get('below')} 项",
                facts=[
                    f"可比指标 {achievement.get('achieved', 0) + achievement.get('below', 0)} 项，"
                    f"实际值低于目标 {achievement.get('below', 0)} 项，达成率 {achievement.get('achievement_rate') or '—'}%",
                    "数值比较未包含指标方向口径（成本/逆向指标需人工确认）",
                ],
                suggestion="按指标口径人工复核未达项，不用 0 补齐缺失数据",
                severity="warn",
                parameter_source="business",
            )
        )
    if int(achievement.get("uncomparable", 0)):
        results.append(
            _result(
                "perf-achievement-unassessed",
                "部分指标无法自动比较",
                "unassessed",
                object_=f"{achievement.get('uncomparable')} 项",
                facts=["目标/实际为多值、区间、单位冲突或目标为 0，未强行计算达成率"],
                suggestion="统一单位与单一完成值后再比较",
                severity="info",
                parameter_source="none",
            )
        )

    if ctx.trend_direction == "down" and ctx.trend_comparable:
        change = ctx.trend_change
        declined = change is not None and Decimal(str(change)) <= -ctx.decline_threshold
        results.append(
            _result(
                "perf-score-decline",
                "绩效得分较上期下降",
                "warn" if declined else "info",
                object_=ctx.previous_period or "上一可比周期",
                facts=[
                    f"最终得分变化 {change}（上期 {ctx.previous_period or '—'}）",
                    f"下降提示阈值 {ctx.decline_threshold} 分（辅助分析参数，非正式判定）",
                ],
                suggestion="核对指标完成情况与评价口径变化；分析不改变正式结果",
                severity="warn" if declined else "info",
                parameter_source="auxiliary",
            )
        )
    if not ctx.trend_comparable and ctx.trend_reason:
        results.append(
            _result(
                "perf-trend-uncomparable",
                "历史趋势不可比",
                "warn",
                facts=[ctx.trend_reason],
                suggestion="补齐历史周期或统一统计口径后再做趋势判断",
                severity="warn",
                parameter_source="business",
            )
        )

    if ctx.period_end is not None and ctx.period_end < ctx.today and (pending or missing):
        results.append(
            _result(
                "perf-progress-lag",
                "评价进度滞后",
                "warn",
                facts=[
                    f"周期已于 {ctx.period_end.isoformat()} 结束，仍有 {pending} 个待评价、{missing} 个未发起评价"
                ],
                suggestion="按排期跟进评价责任人；滞后不影响已生效结果的结构",
                severity="warn",
                parameter_source="business",
            )
        )

    coverage = ctx.coverage or {}
    if int(coverage.get("none", 0)):
        results.append(
            _result(
                "perf-evidence-gap",
                "指标缺少数据证据",
                "warn",
                object_=f"{coverage.get('none')} 项",
                facts=[
                    f"共 {coverage.get('indicators', 0)} 项指标，已确认证据 {coverage.get('confirmed', 0)} 项、"
                    f"待确认 {coverage.get('pending', 0)} 项、无证据 {coverage.get('none', 0)} 项"
                ],
                suggestion="补充数据需求或确认既有证据；候选匹配不自动成为正式证据",
                severity="warn",
                parameter_source="business",
            )
        )

    quality = ctx.quality or {}
    if int(quality.get("fail", 0)) or int(quality.get("warn", 0)):
        results.append(
            _result(
                "perf-data-quality",
                "数据质量存在缺口",
                "fail" if int(quality.get("fail", 0)) else "warn",
                facts=[
                    f"质量规则：冲突/失败 {quality.get('fail', 0)} 项、提示 {quality.get('warn', 0)} 项、"
                    f"未评估 {quality.get('unassessed', 0)} 项"
                ],
                suggestion="按数据质量明细逐项核对；分析不自动清洗正式数据",
                severity="fail" if int(quality.get("fail", 0)) else "warn",
                parameter_source="business",
            )
        )

    for dept_name, diff in ctx.self_review_diffs:
        if abs(diff) >= ctx.difference_threshold:
            results.append(
                _result(
                    "perf-self-review-diff",
                    "自评与最终评价差异较大",
                    "warn",
                    object_=dept_name,
                    facts=[
                        f"自评加权与评审最终分差异 {diff} 分",
                        f"提示阈值 {ctx.difference_threshold} 分（辅助分析参数，非正式判定）",
                    ],
                    suggestion="核对评分依据与校准记录；不修改任何评分",
                    severity="warn",
                    parameter_source="auxiliary",
                )
            )

    if ctx.strategy_unlinked:
        results.append(
            _result(
                "perf-strategy-unlinked",
                "战略目标缺少关联指标",
                "warn",
                object_=f"{ctx.strategy_unlinked} 项一级策略",
                facts=[
                    f"战略跟踪完成率 {ctx.strategy_completion_rate or '—'}%",
                    f"{ctx.strategy_unlinked} 项一级策略未关联指标库指标",
                ],
                suggestion="在战略管理中补充指标关联，便于绩效结果与战略目标对齐",
                severity="warn",
                parameter_source="business",
            )
        )

    if ctx.special_attributes:
        names = "；".join(f"{name}（{attr}）" for name, attr in ctx.special_attributes[:10])
        results.append(
            _result(
                "perf-special-attribute",
                "红黑榜/底限型指标无正式算法",
                "unassessed",
                object_=f"{len(ctx.special_attributes)} 项",
                facts=[f"存在特殊属性指标：{names}", "当前系统只有属性标签与人工字段，没有排名/扣分/否决算法"],
                suggestion="由业务确认判定与计分规则后再启用自动分析",
                severity="info",
                parameter_source="business",
            )
        )
    results.append(
        _result(
            "perf-rank-unassessed",
            "红黑榜排名",
            "unassessed",
            facts=["系统未定义红黑榜排名算法，P9 不计算排名或否决结果"],
            suggestion="保留现有人工填写与审批机制",
            severity="info",
            parameter_source="business",
        )
    )
    if not total:
        results.append(
            _result(
                "perf-scope-empty",
                "分析范围为空",
                "warn",
                facts=["当前身份在该周期没有可见部门，未生成任何统计"],
                suggestion="核对周期、部门授权与筛选条件",
                severity="warn",
                parameter_source="business",
            )
        )
    return results


def summarize(results: list[AnalyticsRuleResult]) -> dict[str, int]:
    summary = {"pass": 0, "warn": 0, "fail": 0, "unassessed": 0}
    for item in results:
        summary[item.status] = summary.get(item.status, 0) + 1
    return summary


def key_checks(results: list[AnalyticsRuleResult], limit: int = 8) -> list[str]:
    """报告与页面共用的「重点核查」：失败优先，其次提示，未评估最后。"""
    order = {"fail": 0, "warn": 1, "unassessed": 2, "pass": 3}
    ranked = sorted(results, key=lambda item: order.get(item.status, 9))
    checks = []
    for item in ranked:
        if item.status == "pass":
            continue
        checks.append(f"{item.name}：{'；'.join(item.facts[:2])}"[:300])
        if len(checks) >= limit:
            break
    return checks


def anomalies_from_validation(report: Any) -> list[dict[str, str]]:
    """把 ``ValidationReportSchema`` 转成规则输入的轻量字典。"""
    return [
        {
            "code": item.code,
            "severity": item.severity,
            "message": item.message,
            "dept_id": item.dept_id,
            "dept_name": item.dept_name,
        }
        for item in getattr(report, "items", [])
    ]


def period_end_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None
