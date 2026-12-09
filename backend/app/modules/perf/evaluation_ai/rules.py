"""P8.3 评价场景 RulePack（``contract-evaluation-review/v1``）。

只复用现有评分链：``calculate_normalized_total`` / ``calculate_no_team_total`` /
``quantize`` 均直接取自 ``review.service``，不另写一套并行算法。强制阻断只对应
现有提交/初审通过/得分校正会拒绝的条件；其余一律提示或未评估。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.modules.perf.contract_ai.schema import ContractRuleResult
from app.modules.perf.evaluation_ai.evidence import parse_measure
from app.modules.perf.review.schema import (
    EvaluationDeptResultSchema,
    EvaluationResultItemSchema,
    SelfEvalOutSchema,
)
from app.modules.perf.review.service import calculate_normalized_total, quantize

RULE_VERSION = "contract-evaluation-review/v1"
SCENARIO = "经营合约评价审核"
ZERO = Decimal("0")
Q2 = Decimal("0.01")

SPECIAL_ATTRIBUTES = frozenset({"底限型指标", "红黑榜"})
SELF_EVAL_READY = frozenset({"submitted", "approved", "finalized"})


@dataclass
class EvaluationRuleContext:
    """规则求值所需的只读事实；由服务层一次性查询后传入。"""

    period_code: str
    dept: EvaluationDeptResultSchema | None
    self_items: list[SelfEvalOutSchema]
    index_meta: dict[str, dict[str, Any]]
    matches: dict[int, tuple[str, list[dict[str, Any]]]]
    quality: list[ContractRuleResult]

    def self_item(self, item: EvaluationResultItemSchema) -> SelfEvalOutSchema | None:
        target_id = item.contract_target_id
        for row in self.items:
            if target_id and row.contract_target_id == target_id:
                return row
        for row in self.items:
            if row.index_name and row.index_name == item.index_name:
                return row
        return None

    def match(self, item: EvaluationResultItemSchema) -> tuple[str, list[dict[str, Any]]]:
        if item.contract_target_id and item.contract_target_id in self.matches:
            return self.matches[item.contract_target_id]
        return "none", []

    def attribute(self, item: EvaluationResultItemSchema) -> str:
        meta = self.index_meta.get(item.index_library_uuid or "") or {}
        return str(meta.get("attribute") or "")


def _rule(
    code: str,
    name: str,
    status: str,
    *,
    object_: str = "",
    facts: list[str] | None = None,
    location: str = "",
    suggestion: str = "",
    blocking: bool = False,
) -> ContractRuleResult:
    return ContractRuleResult(
        code=code,
        name=name,
        version=RULE_VERSION,
        scenario=SCENARIO,
        object=object_,
        status=status,  # type: ignore[arg-type]
        blocking=blocking,
        facts=facts or [],
        location=location,
        suggestion=suggestion,
    )


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def reconcile_scores(dept: EvaluationDeptResultSchema) -> dict[str, Any]:
    """用现有口径函数复算加权分，返回事实与差异；缺数据时 available=False。"""
    items = dept.items
    initial_pairs = [
        (item.review_score, item.weight)
        for item in items
        if item.review_score is not None and item.weight is not None
    ]
    final_pairs = [
        (item.review_final_score, item.weight)
        for item in items
        if item.review_final_score is not None and item.weight is not None
    ]
    if not initial_pairs and not final_pairs:
        return {"available": False, "reason": "当前字段权限或评价阶段没有可复算的评分明细"}
    computed_initial = quantize(calculate_normalized_total(initial_pairs)) if initial_pairs else None
    computed_total = quantize(calculate_normalized_total(final_pairs)) if final_pairs else None
    review = dept.score_review
    adjustments = None
    if review is not None:
        values = [review.emt_adjust, review.team_adjust, review.ai_adjust, review.ceo_adjust]
        if all(value is not None for value in values):
            adjustments = sum((_decimal(value) or ZERO for value in values), ZERO)
    computed_final = (
        quantize(computed_total + adjustments)
        if computed_total is not None and adjustments is not None
        else None
    )
    def _same(left: Decimal | None, right: Decimal | None) -> bool | None:
        if left is None or right is None:
            return None
        return abs(left - right) <= Q2

    return {
        "available": True,
        "computed_initial": computed_initial,
        "stored_initial": dept.initial_weighted_score,
        "initial_match": _same(computed_initial, dept.initial_weighted_score),
        "computed_total": computed_total,
        "stored_total": review.total_score if review is not None else None,
        "total_match": _same(computed_total, review.total_score if review is not None else None),
        "adjustments": adjustments,
        "computed_final": computed_final,
        "stored_final": review.final_score if review is not None else dept.final_score,
        "final_match": _same(
            computed_final, review.final_score if review is not None else dept.final_score
        ),
    }


def evaluate(ctx: EvaluationRuleContext) -> list[ContractRuleResult]:
    """执行评价 RulePack；返回全部规则结论（含通过项，便于审计复算）。"""
    dept = ctx.dept
    if dept is None:
        return [
            _rule(
                "eval-present", "评价结果可读取", "fail",
                object_=f"{ctx.period_code}",
                facts=["未找到该部门的评价结果或当前身份无权查看"],
                suggestion="确认周期、部门与评价数据是否已产生",
            )
        ]

    items = dept.items
    results: list[ContractRuleResult] = []
    first = items[0].index_name if items else ""
    results.append(
        _rule(
            "eval-present", "评价结果可读取", "pass",
            object_=dept.dept_name,
            facts=[f"{ctx.period_code} · {len(items)} 项指标", f"自评状态 {dept.self_eval_status}"],
        )
    )
    results.append(
        _rule(
            "eval-items", "评价指标完整性", "pass" if items else "fail",
            object_=dept.dept_name,
            facts=[f"指标 {len(items)} 项"] if items else ["评价没有指标明细"],
            suggestion="" if items else "先确认合约指标与自评记录是否已生成",
        )
    )

    ready = dept.self_eval_status in SELF_EVAL_READY
    results.append(
        _rule(
            "eval-self-status", "自评提交状态",
            "pass" if ready else "warn",
            object_=dept.dept_name,
            facts=[f"自评整表状态：{dept.self_eval_status}"],
            suggestion="" if ready else "自评尚未提交/通过初审，当前结论只作草稿核对",
        )
    )

    missing_desc = [item.index_name for item in items if not (item.completion_description or "").strip()]
    results.append(
        _rule(
            "eval-completion", "完成情况说明", "fail" if missing_desc else "pass",
            object_=first, blocking=bool(missing_desc),
            facts=[f"缺少完成情况说明：{'、'.join(missing_desc)}"] if missing_desc else ["全部指标已填写完成情况说明"],
            location="、".join(missing_desc),
            suggestion="补齐完成情况说明后再提交（与现有提交校验同源）" if missing_desc else "",
        )
    )

    missing_actual = [item.index_name for item in items if not (item.actual_value or "").strip()]
    results.append(
        _rule(
            "eval-actual", "实际完成值完整性", "warn" if missing_actual else "pass",
            object_=first,
            facts=[f"未填实际值：{'、'.join(missing_actual)}"] if missing_actual else ["全部指标已填实际完成值"],
            location="、".join(missing_actual),
            suggestion="补充实际完成值；不得用 0 或推算值代替" if missing_actual else "",
        )
    )

    total_weight = dept.total_weight
    results.append(
        _rule(
            "eval-weight-total", "权重合计", "pass" if total_weight == Decimal("100") else "warn",
            object_=dept.dept_name,
            facts=[f"指标权重合计 {total_weight}"],
            suggestion="" if total_weight == Decimal("100") else "核对合约权重是否完整；本规则不替代合约提交校验",
        )
    )
    bad_weights = [
        item.index_name for item in items if item.weight is None or item.weight <= ZERO or item.weight > Decimal("100")
    ]
    results.append(
        _rule(
            "eval-weight-range", "权重范围", "warn" if bad_weights else "pass",
            object_=first,
            facts=[f"权重异常：{'、'.join(bad_weights)}"] if bad_weights else ["权重均在 0–100 之间"],
            location="、".join(bad_weights),
            suggestion="核对指标权重" if bad_weights else "",
        )
    )

    score_review = dept.score_review
    if score_review is None:
        results.append(
            _rule(
                "eval-initial-score", "初审评分完整性", "unassessed",
                object_=dept.dept_name,
                facts=["尚未生成得分评审记录"],
                suggestion="完成初审后再核对评分完整性",
            )
        )
        results.append(
            _rule(
                "eval-cap", "赋分上限", "unassessed",
                object_=dept.dept_name, facts=["尚无评分明细"],
            )
        )
    else:
        missing_initial = [item.index_name for item in items if item.review_score is None]
        results.append(
            _rule(
                "eval-initial-score", "初审评分完整性",
                "fail" if missing_initial else "pass",
                object_=first, blocking=bool(missing_initial),
                facts=[f"缺少初审评分：{'、'.join(missing_initial)}"] if missing_initial else ["全部指标已有初审评分"],
                location="、".join(missing_initial),
                suggestion="初审通过前必须为全部指标填写单项分（与现有校验同源）" if missing_initial else "",
            )
        )
        over_cap = [
            item.index_name
            for item in items
            if item.cap_score is not None
            and item.review_final_score is not None
            and item.review_final_score > item.cap_score
        ]
        results.append(
            _rule(
                "eval-cap", "赋分上限",
                "fail" if over_cap else "pass",
                object_=first, blocking=bool(over_cap),
                facts=[f"超过赋分上限：{'、'.join(over_cap)}"] if over_cap else ["最终单项分均未超过赋分上限"],
                location="、".join(over_cap),
                suggestion="按现有初审校验调整分数或申请上限调整" if over_cap else "",
            )
        )

    invalid_scores = [
        item.index_name
        for item in items
        for value in (item.review_score, item.review_adjust_score, item.review_final_score)
        if value is not None and (value < ZERO or value > Decimal("150"))
    ]
    scored = any(
        value is not None
        for item in items
        for value in (item.review_score, item.review_adjust_score, item.review_final_score)
    )
    results.append(
        _rule(
            "eval-score-range", "评分数值范围",
            "unassessed" if not scored else "fail" if invalid_scores else "pass",
            object_=first,
            facts=[f"异常分值：{'、'.join(dict.fromkeys(invalid_scores))}"] if invalid_scores else ["评分在 0–150 范围内"],
            location="、".join(dict.fromkeys(invalid_scores)),
            suggestion="核对评分录入" if invalid_scores else "",
        )
    )

    adjust_missing_reason = [
        item.index_name
        for item in items
        if item.review_adjust_score not in (None, ZERO)
        and not (item.review_comment or "").strip()
    ]
    results.append(
        _rule(
            "eval-adjust-reason", "逐项校正依据",
            "fail" if adjust_missing_reason else "pass",
            object_=first, blocking=bool(adjust_missing_reason),
            facts=[f"校正未填原因：{'、'.join(adjust_missing_reason)}"] if adjust_missing_reason else ["逐项校正均有原因或未校正"],
            location="、".join(adjust_missing_reason),
            suggestion="校正分数必须填写依据（与现有得分校正校验同源）" if adjust_missing_reason else "",
        )
    )

    reconcile = reconcile_scores(dept)
    if not reconcile["available"]:
        results.append(
            _rule(
                "eval-score-reconcile", "评分计算一致性", "unassessed",
                object_=dept.dept_name, facts=[reconcile["reason"]],
            )
        )
    else:
        facts = [
            f"初审加权：系统复算 {reconcile['computed_initial']} / 存储 {reconcile['stored_initial']}",
        ]
        mismatch = reconcile["initial_match"] is False
        if reconcile["computed_total"] is not None:
            facts.append(f"指标加权：系统复算 {reconcile['computed_total']} / 存储 {reconcile['stored_total']}")
            mismatch = mismatch or reconcile["total_match"] is False
        if reconcile["computed_final"] is not None:
            facts.append(f"最终分：系统复算 {reconcile['computed_final']} / 存储 {reconcile['stored_final']}")
            mismatch = mismatch or reconcile["final_match"] is False
        results.append(
            _rule(
                "eval-score-reconcile", "评分计算一致性", "fail" if mismatch else "pass",
                object_=dept.dept_name, facts=facts,
                suggestion="评分与现有计算链不一致，需人工核对后再审批" if mismatch else "",
            )
        )

    no_evidence = [
        item.index_name for item in items
        if ctx.match(item)[0] == "none"
    ]
    results.append(
        _rule(
            "eval-evidence", "数据证据覆盖",
            "warn" if no_evidence else "pass",
            object_=first,
            facts=[f"无匹配证据：{'、'.join(no_evidence)}"] if no_evidence else ["每项指标均匹配到数据证据"],
            location="、".join(no_evidence),
            suggestion="补充数据合集证据；没有证据的完成值只能作待核查" if no_evidence else "",
        )
    )

    quality_fail = [rule.code for rule in ctx.quality if rule.status == "fail"]
    quality_warn = [rule.code for rule in ctx.quality if rule.status == "warn"]
    results.append(
        _rule(
            "eval-evidence-quality", "数据质量校验",
            "fail" if quality_fail else "warn" if quality_warn else "pass",
            object_=dept.dept_name,
            facts=[
                f"阻断级数据问题：{'、'.join(quality_fail)}" if quality_fail else "",
                f"提示级数据问题：{'、'.join(quality_warn)}" if quality_warn else "",
            ] or ["数据质量规则未发现提示项"],
            suggestion="先处理数据证据的冲突/缺失后再审批" if quality_fail or quality_warn else "",
        )
    )

    special = [item for item in items if ctx.attribute(item) in SPECIAL_ATTRIBUTES]
    results.append(
        _rule(
            "eval-special-attribute", "红黑榜/底限型指标",
            "unassessed" if special else "pass",
            object_=first,
            facts=(
                [
                    f"{item.index_name}：属性 {ctx.attribute(item)}；系统仅有属性标签与人工加减分字段，"
                    "没有经业务确认的扣分/排名/否决算法"
                    for item in special
                ]
                if special
                else ["未发现红黑榜/底限型指标"]
            ),
            location="、".join(item.index_name for item in special),
            suggestion="保留人工填写与审批；业务确认计算条件、阈值、扣分与否决规则后再启用" if special else "",
        )
    )

    missing_index = [
        item.index_name for item in items
        if item.index_library_uuid and not ctx.index_meta.get(item.index_library_uuid)
    ]
    inactive_index = [
        item.index_name for item in items
        if (meta := ctx.index_meta.get(item.index_library_uuid or "")) and meta.get("status") != 0
    ]
    results.append(
        _rule(
            "eval-index-state", "指标库状态",
            "warn" if missing_index or inactive_index else "pass",
            object_=first,
            facts=[
                f"指标库找不到：{'、'.join(missing_index)}" if missing_index else "",
                f"指标已停用：{'、'.join(inactive_index)}" if inactive_index else "",
            ] or ["评价指标均在指标库且为启用状态"],
            location="、".join([*missing_index, *inactive_index]),
            suggestion="核对指标库引用；停用指标是否仍可评价需业务确认" if missing_index or inactive_index else "",
        )
    )

    unit_conflicts: list[str] = []
    percent_mismatch: list[str] = []
    for item in items:
        target = parse_measure(item.annual_target)
        actual = parse_measure(item.actual_value)
        if target.parseable and actual.parseable and target.unit and actual.unit and target.unit != actual.unit:
            unit_conflicts.append(f"{item.index_name}（目标 {target.unit} / 实际 {actual.unit}）")
        if target.parseable and actual.parseable and target.unit == "%" and actual.unit == "%":
            described = parse_measure(item.completion_description)
            if described.parseable and described.unit == "%" and abs(described.value - actual.value) > Q2:
                percent_mismatch.append(
                    f"{item.index_name}（实际 {actual.value}% / 说明 {described.value}%）"
                )
    results.append(
        _rule(
            "eval-unit", "目标与实际单位",
            "warn" if unit_conflicts else "pass",
            object_=first,
            facts=unit_conflicts or ["目标与实际单位一致或未提供单位"],
            location="、".join(unit_conflicts),
            suggestion="统一单位后重新比较" if unit_conflicts else "",
        )
    )
    results.append(
        _rule(
            "eval-description-value", "说明与实际值一致性",
            "warn" if percent_mismatch else "pass",
            object_=first,
            facts=percent_mismatch or ["完成说明未出现与实际值冲突的单一百分比"],
            location="、".join(percent_mismatch),
            suggestion="核对完成说明中的百分比" if percent_mismatch else "",
        )
    )

    self_score_value = _decimal(dept.self_weighted_score)
    initial_score_value = _decimal(dept.initial_weighted_score)
    self_initial_diff = (
        self_score_value - initial_score_value
        if self_score_value is not None and initial_score_value is not None
        else None
    )
    diff_available = any(item.review_score is not None for item in items)
    results.append(
        _rule(
            "eval-score-diff", "自评与初审差异", "pass" if diff_available else "unassessed",
            object_=dept.dept_name,
            facts=[
                f"自评加权 {dept.self_weighted_score}，初审加权 {dept.initial_weighted_score}，"
                f"差异 {quantize(self_initial_diff) if self_initial_diff is not None else '未评估'}"
            ],
            suggestion="差异仅作核对线索，不代表评分错误",
        )
    )
    return results


def summarize(results: Iterable[ContractRuleResult]) -> dict[str, Any]:
    rows = list(results)
    summary = {"total": len(rows), "pass": 0, "warn": 0, "fail": 0, "unassessed": 0, "blocking": 0}
    for rule in rows:
        summary[rule.status] = summary.get(rule.status, 0) + 1
        if rule.blocking and rule.status == "fail":
            summary["blocking"] += 1
    if summary["blocking"] or summary["fail"]:
        summary["status"] = "fail"
    elif summary["warn"]:
        summary["status"] = "warn"
    else:
        summary["status"] = "pass"
    return summary


def to_check(rule: ContractRuleResult) -> dict[str, Any]:
    """规则结果 → 前端/Artifact 通用检查项。"""
    return {
        "code": rule.code,
        "label": rule.name,
        "status": rule.status,
        "detail": "；".join(rule.facts),
        "basis": f"{rule.version} · {rule.scenario}",
        "suggestion": rule.suggestion,
        "location": rule.location,
        "blocking": rule.blocking,
    }
