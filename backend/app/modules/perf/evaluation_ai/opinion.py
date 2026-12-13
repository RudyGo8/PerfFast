"""初审意见草稿：只汇总确定性核查事实，供运营复核后修改采用。

不新增评分规则，也不判断通过/驳回：数字全部来自已有得分、证据匹配与 RulePack；
模型只负责改写措辞，输入输出都以本模块的草稿为边界。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

INITIAL_OPINION_FOOTER = "以上为 AI 辅助意见，请复核后修改。"
INITIAL_OPINION_MAX = 1600
EVIDENCE_KEYS = ("confirmed", "pending", "conflict", "none")
EVIDENCE_LABELS = {
    "confirmed": "已确认",
    "pending": "待确认",
    "conflict": "冲突",
    "none": "无证据",
}


def _number(value: Any) -> str:
    return "" if value is None else str(value)


def _text(value: Any, limit: int = 200) -> str:
    return str(value or "").strip()[:limit]


def build_initial_opinion(
    loaded: dict[str, Any], rules: list[Any]
) -> tuple[str, list[str], dict[str, Any]]:
    """返回 (确定性草稿, 事实依据, JSON 安全的模型输入事实)。"""
    dept = loaded.get("dept")
    self_list = loaded.get("self_list")
    items = list(dept.items) if dept is not None else list(loaded.get("self_items") or [])
    dept_name = (dept.dept_name if dept is not None else getattr(self_list, "dept_name", "")) or ""
    period_code = str(loaded.get("period_code") or "")

    evidence = Counter(
        str(getattr(row, "match_status", "") or "none")
        for row in (loaded.get("evidence_rows") or [])
    )
    evidence_counts = {key: evidence.get(key, 0) for key in EVIDENCE_KEYS}
    missing_actual = sum(1 for item in items if not _text(item.actual_value))
    scored_count = sum(
        1 for item in items if getattr(item, "review_score", None) is not None
    )
    issues = [
        {
            "name": _text(rule.name, 80),
            "status": str(rule.status),
            "facts": [_text(fact) for fact in (rule.facts or [])[:3]],
            "suggestion": _text(rule.suggestion, 300),
        }
        for rule in rules
        if getattr(rule, "status", "") in {"fail", "warn"}
    ]

    facts = {
        "dept_name": dept_name,
        "period_code": period_code,
        "item_count": len(items),
        "weight_total": _number(getattr(dept, "total_weight", None)) or "0",
        "self_weighted_score": _number(getattr(dept, "self_weighted_score", None)),
        "initial_weighted_score": _number(getattr(dept, "initial_weighted_score", None)),
        "evidence": evidence_counts,
        "missing_actual": missing_actual,
        "scored_count": scored_count,
        "issues": issues,
    }

    lines = [
        f"{dept_name or '本部门'} {period_code} 初审核查："
        f"合约指标 {len(items)} 条，权重合计 {facts['weight_total']}%。"
    ]
    if dept is not None:
        lines.append(
            f"自评加权 {facts['self_weighted_score'] or '—'} 分，"
            f"初审加权 {facts['initial_weighted_score'] or '—'} 分；"
            f"已填初审分 {scored_count}/{len(items)} 项。"
        )
    if scored_count < len(items):
        lines.append(f"仍有 {len(items) - scored_count} 项指标未填初审得分，需先补齐后再提交。")
    lines.append(
        "数据证据："
        + "、".join(f"{EVIDENCE_LABELS[key]} {evidence_counts[key]} 项" for key in EVIDENCE_KEYS)
        + "。"
    )
    if missing_actual:
        lines.append(f"仍有 {missing_actual} 项指标缺少自评完成值，需先核对。")

    fails = [issue for issue in issues if issue["status"] == "fail"]
    warns = [issue for issue in issues if issue["status"] == "warn"]
    if fails:
        lines.append(
            "【核查阻断】"
            + "；".join(
                f"{issue['name']}（{issue['facts'][0] if issue['facts'] else '触发阻断'}）"
                for issue in fails[:5]
            )
            + "。"
        )
    if warns:
        lines.append("【核查提示】" + "；".join(issue["name"] for issue in warns[:6]) + "。")
    if not fails and not warns:
        lines.append("【核查结论】规则核查未发现阻断或提示项。")
    lines.append("请结合佐证材料复核各指标得分，确认无误后按流程提交校准。")
    lines.append(INITIAL_OPINION_FOOTER)

    basis = [
        f"指标 {len(items)} 条、权重合计 {facts['weight_total']}%",
        f"已填初审分 {scored_count}/{len(items)} 项",
        f"证据已确认 {evidence_counts['confirmed']} 项、待确认 {evidence_counts['pending']} 项、"
        f"冲突 {evidence_counts['conflict']} 项、无证据 {evidence_counts['none']} 项",
    ]
    if fails:
        basis.append(f"规则阻断 {len(fails)} 项")
    if warns:
        basis.append(f"规则提示 {len(warns)} 项")
    return "\n".join(lines)[:INITIAL_OPINION_MAX], basis, facts
