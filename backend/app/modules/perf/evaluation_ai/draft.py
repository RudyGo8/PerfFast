"""P8.2 智能自评的确定性草稿生成。

只陈述真实目标值、实际值、差异、达成率与证据引用；不做原因归因，不编造完成值，
不给出未经业务确认的进度档位。LLM 只允许在 ``semantic=True`` 时润色文字，
且输入仍是这些确定性事实。
"""

from __future__ import annotations

from decimal import Decimal

from app.modules.perf.evaluation_ai.evidence import Measure, parse_measure
from app.modules.perf.review.schema import SelfEvalOutSchema

Q2 = Decimal("0.01")


def _rate(target: Measure, actual: Measure) -> tuple[Decimal | None, str]:
    if not target.parseable or not actual.parseable:
        return None, "目标值或实际值不是单一数值，未计算达成率"
    if target.value is None or actual.value is None:
        return None, "数值无法解析，未计算达成率"
    if target.value == 0:
        return None, "目标值为 0，达成率未定义"
    if target.unit and actual.unit and target.unit != actual.unit:
        return None, "目标与实际单位不一致，未计算达成率（需先换算）"
    return (actual.value / target.value * Decimal("100")).quantize(Q2), ""


def build_suggestion(
    item: SelfEvalOutSchema,
    match_status: str,
    evidence: list[dict],
) -> dict:
    """单指标确定性建议；返回字段与 ``EvaluationSelfDraftItem`` 对齐。"""
    target = parse_measure(item.annual_target)
    actual = parse_measure(item.actual_value)
    rate, rate_reason = _rate(target, actual)
    checks: list[str] = []
    missing: list[str] = []

    if not (item.actual_value or "").strip():
        missing.append("实际完成值")
    if not (item.annual_target or "").strip():
        missing.append("目标值")
    if match_status == "none":
        missing.append("数据证据")
    if rate_reason:
        checks.append(rate_reason)
    else:
        checks.append("按目标值与实际值直接比较；未识别正向/逆向指标口径，达成率仅作核对线索")

    difference: Decimal | None = None
    if target.parseable and actual.parseable and target.value is not None and actual.value is not None:
        if (not target.unit and not actual.unit) or target.unit == actual.unit:
            difference = actual.value - target.value
        else:
            checks.append("目标与实际单位不一致，未计算差值")

    evidence_ids = [int(row["demand_id"]) for row in evidence]
    if match_status == "confirmed":
        evidence_text = f"已匹配 {len(evidence_ids)} 条已确认数据证据。"
    elif match_status == "pending":
        evidence_text = f"有 {len(evidence_ids)} 条数据证据待确认，未作为正式评分依据。"
    elif match_status == "conflict":
        evidence_text = "数据证据与周期/部门存在冲突，需先核对。"
    else:
        evidence_text = "未匹配到数据证据，需补充或人工说明来源。"

    if not (item.actual_value or "").strip():
        proposed = (
            "实际完成值尚未填报，无法形成完成情况说明；请补充实际数据后再生成。"
            f"{evidence_text}"
        )
    else:
        rate_text = f"达成率约 {rate}%（按目标值直接比较）。" if rate is not None else f"{rate_reason}。"
        target_text = item.annual_target or "未提供"
        proposed = (
            f"实际完成值：{item.actual_value}；目标值：{target_text}。"
            f"{rate_text}{evidence_text}"
            "本说明由系统按真实数据生成，未包含未经证实的原因分析。"
        )

    if rate is not None and rate < Decimal("100"):
        plan = "目标尚未达成，请补充未达成原因、影响及改进措施（待核查）。"
    elif rate is not None:
        plan = "目标已达成，请补充后续巩固措施或下一周期计划。"
    else:
        plan = "请补充目标值与实际完成值后，再填写下季度改进计划。"

    return {
        "contract_target_id": item.contract_target_id,
        "index_name": item.index_name,
        "annual_target": item.annual_target or "",
        "actual_value": item.actual_value or "",
        "unit": actual.unit or target.unit,
        "weight": str(item.weight or "0"),
        "current_description": item.completion_description or "",
        "proposed_description": proposed,
        "proposed_plan": plan,
        "achievement_rate": str(rate) if rate is not None else None,
        "difference": str(difference) if difference is not None else None,
        "evidence_refs": evidence_ids,
        "evidence_status": match_status,
        "missing": missing,
        "checks": checks,
        "source": "deterministic",
        "narrative": "",
    }


def summarize(items: list[dict]) -> dict:
    return {
        "total": len(items),
        "generated": sum(1 for item in items if item.get("actual_value")),
        "missing_actual": sum(1 for item in items if "实际完成值" in (item.get("missing") or [])),
        "missing_target": sum(1 for item in items if "目标值" in (item.get("missing") or [])),
        "missing_evidence": sum(1 for item in items if "数据证据" in (item.get("missing") or [])),
        "pending_evidence": sum(1 for item in items if item.get("evidence_status") == "pending"),
        "conflict_evidence": sum(1 for item in items if item.get("evidence_status") == "conflict"),
    }
