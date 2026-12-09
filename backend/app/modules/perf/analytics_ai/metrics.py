"""P9.1 确定性统计：分布、趋势、达成、贡献与波动。

本模块只做数学运算，不访问数据库、不调用模型；输入全部来自
``contract-evaluation/v1`` 与绩效汇总表。所有除法都有零分母保护，
缺失值不补 0，不可比数据返回 ``comparable=False`` 并说明原因。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.modules.perf.evaluation_ai.evidence import Measure, parse_measure

ZERO = Decimal("0")
HUNDRED = Decimal("100")
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
GRADE_COMPLETE = frozenset({"completed", "exceeded"})


def dec(value: object, default: Decimal = ZERO) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def q(value: Decimal, places: Decimal = Q2) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def fmt(value: Decimal | None, places: Decimal = Q2) -> str | None:
    """十进制转稳定字符串；None 保持 None，不把缺失显示成 0。"""
    if value is None:
        return None
    return str(q(value, places))


def safe_rate(numerator: Decimal | None, denominator: Decimal | None) -> str | None:
    """百分率（保留 2 位）；分母为 0 或缺失时返回 None。"""
    if numerator is None or denominator is None or denominator == ZERO:
        return None
    return fmt(numerator * HUNDRED / denominator)


def distribution(values: Iterable[str], order: Sequence[str] | None = None) -> list[dict]:
    counts: dict[str, int] = {}
    for value in values:
        key = (value or "").strip() or "未分类"
        counts[key] = counts.get(key, 0) + 1
    total = sum(counts.values())
    keys = list(order or [])
    keys.extend(sorted(key for key in counts if key not in keys))
    return [
        {"name": key, "count": counts.get(key, 0), "percent": safe_rate(Decimal(counts.get(key, 0)), Decimal(total)) or "0.00"}
        for key in keys
    ]


def score_stats(values: Iterable[object]) -> dict:
    numbers = sorted(dec(value) for value in values if value is not None and value != "")
    if not numbers:
        return {"count": 0, "average": None, "median": None, "minimum": None, "maximum": None, "total": None}
    total = sum(numbers, ZERO)
    middle = len(numbers) // 2
    median = numbers[middle] if len(numbers) % 2 else (numbers[middle - 1] + numbers[middle]) / Decimal(2)
    return {
        "count": len(numbers),
        "average": fmt(total / Decimal(len(numbers))),
        "median": fmt(median),
        "minimum": fmt(numbers[0]),
        "maximum": fmt(numbers[-1]),
        "total": fmt(total),
    }


def bucket_distribution(values: Iterable[object]) -> list[dict]:
    """综合得分 0-100 分段，与绩效汇总统计口径一致。"""
    ranges = [
        ("<60", None, Decimal("60")),
        ("60-70", Decimal("60"), Decimal("70")),
        ("70-80", Decimal("70"), Decimal("80")),
        ("80-90", Decimal("80"), Decimal("90")),
        ("90-100", Decimal("90"), Decimal("100")),
        (">100", Decimal("100"), None),
    ]
    numbers = [dec(value) for value in values if value is not None and value != ""]
    total = len(numbers)
    result = []
    for label, lower, upper in ranges:
        count = sum(
            1
            for value in numbers
            if (lower is None or value >= lower) and (upper is None or value < upper)
        )
        result.append(
            {
                "name": label,
                "count": count,
                "percent": safe_rate(Decimal(count), Decimal(total)) or "0.00",
            }
        )
    return result


def growth(current: Decimal | None, previous: Decimal | None) -> dict:
    """同比/环比：只对两侧都有值且基期非零的数据计算；负基期不伪装成百分比。"""
    if current is None or previous is None:
        return {"change": None, "rate": None, "comparable": False, "reason": "期初或期末数据缺失，不计算变化"}
    change = current - previous
    if previous == ZERO:
        return {"change": fmt(change), "rate": None, "comparable": False, "reason": "基期为 0，增长率无定义"}
    if previous < ZERO:
        return {
            "change": fmt(change),
            "rate": None,
            "comparable": False,
            "reason": "基期为负值，增长率不具可比性，仅展示绝对变化",
        }
    return {"change": fmt(change), "rate": fmt(change * HUNDRED / abs(previous)), "comparable": True, "reason": ""}


def direction(values: Sequence[Decimal]) -> str:
    if len(values) < 2:
        return "unknown"
    change = values[-1] - values[0]
    if change > ZERO:
        return "up"
    if change < ZERO:
        return "down"
    return "flat"


def volatility(values: Sequence[Decimal]) -> dict:
    """总体标准差与连续下降次数；少于 3 个有效点不判定波动。"""
    numbers = [value for value in values if value is not None]
    if len(numbers) < 3:
        return {"comparable": False, "stdev": None, "declines": 0, "reason": "有效周期少于 3 个"}
    mean = sum(numbers, ZERO) / Decimal(len(numbers))
    variance = sum(((value - mean) ** 2 for value in numbers), ZERO) / Decimal(len(numbers))
    declines = sum(1 for left, right in zip(numbers, numbers[1:], strict=False) if right < left)
    return {
        "comparable": True,
        "stdev": fmt(variance.sqrt()),
        "declines": declines,
        "reason": "",
    }


def signed(value: Decimal | None) -> str:
    if value is None:
        return "—"
    text = fmt(value) or "0.00"
    return f"+{text}" if value > ZERO else text


# ==================== 达成情况 ====================


def _compare_units(target: Measure, actual: Measure) -> tuple[bool, str]:
    """单位一致才做数值比较；两侧都未标单位时按同口径处理并留提示。"""
    if target.unit and actual.unit:
        if target.unit != actual.unit:
            return False, f"目标单位 {target.unit} 与实际单位 {actual.unit} 不一致"
        return True, ""
    if target.unit and not actual.unit:
        return False, f"目标单位为 {target.unit}，实际值未标单位"
    if actual.unit and not target.unit:
        return False, f"实际值单位为 {actual.unit}，目标值未标单位"
    return True, "目标与实际均未标单位，按数值比较"


def achievement_row(
    item,
    *,
    dept_name: str = "",
) -> dict:
    """单指标达成判断：数值比较只作事实陈述，不推断指标方向。"""
    target = parse_measure(getattr(item, "annual_target", ""))
    actual = parse_measure(getattr(item, "actual_value", ""))
    grade = getattr(item, "progress_grade", "") or ""
    base = {
        "dept_name": dept_name,
        "index_name": getattr(item, "index_name", "") or "",
        "target": target.raw,
        "actual": actual.raw,
        "unit": target.unit or actual.unit,
        "achievement_rate": None,
        "status": "uncomparable",
        "reason": "",
        "grade": grade,
        "basis": "none",
    }
    if not (getattr(item, "actual_value", "") or "").strip():
        return {**base, "status": "missing", "reason": "未填写实际完成值"}
    if not target.parseable:
        return {**base, "status": "uncomparable", "reason": f"目标值无法解析：{target.reason}"}
    if not actual.parseable:
        return {**base, "status": "uncomparable", "reason": f"实际值无法解析：{actual.reason}"}
    same_unit, reason = _compare_units(target, actual)
    if not same_unit:
        return {**base, "status": "uncomparable", "reason": reason}
    if target.value == ZERO:
        return {**base, "status": "uncomparable", "reason": "目标值为 0，达成率无定义"}
    rate = actual.value * HUNDRED / target.value
    status = "achieved" if actual.value >= target.value else "below"
    return {
        **base,
        "achievement_rate": fmt(rate),
        "status": status,
        "reason": reason or "按数值比较（实际 ≥ 目标为达成，未含指标方向口径）",
        "basis": "numeric",
    }


def achievement_summary(rows: Sequence[dict]) -> dict:
    total = len(rows)
    achieved = sum(row["status"] == "achieved" for row in rows)
    below = sum(row["status"] == "below" for row in rows)
    missing = sum(row["status"] == "missing" for row in rows)
    uncomparable = sum(row["status"] == "uncomparable" for row in rows)
    comparable = achieved + below
    return {
        "total": total,
        "achieved": achieved,
        "below": below,
        "missing_actual": missing,
        "uncomparable": uncomparable,
        "achievement_rate": safe_rate(Decimal(achieved), Decimal(comparable)) if comparable else None,
    }


# ==================== 贡献分解 ====================


def _item_key(item) -> str:
    return (getattr(item, "index_library_uuid", None) or "").strip() or (
        getattr(item, "index_name", "") or ""
    ).strip()


def contribution_self_vs_final(items: Sequence[object], *, limit: int = 50) -> dict:
    """每项对「最终加权 − 自评加权」的贡献：delta × weight / 100，可逐项加总复算。"""
    rows: list[dict] = []
    total = ZERO
    for item in items:
        final = getattr(item, "review_final_score", None)
        self_score = getattr(item, "self_score", None)
        weight = dec(getattr(item, "weight", 0))
        if final is None or self_score is None or weight <= ZERO:
            continue
        delta = dec(final) - dec(self_score)
        weighted = delta * weight / HUNDRED
        total += weighted
        rows.append(
            {
                "index_name": getattr(item, "index_name", "") or "",
                "index_type": getattr(item, "index_type", "") or "",
                "weight": fmt(weight),
                "self_score": fmt(dec(self_score)),
                "review_score": fmt(dec(final)),
                "final_score": fmt(dec(final)),
                "benchmark_score": None,
                "delta": signed(delta),
                "weighted_delta": signed(weighted),
                "share": None,
                "_abs": abs(weighted),
                "delta_raw": delta,
                "classification": "decomposition",
                "source": "contract-evaluation/v1: self_score、review_final_score、weight",
            }
        )
    denominator = sum((row["_abs"] for row in rows), ZERO)
    for row in rows:
        row["share"] = safe_rate(row["_abs"], denominator) if denominator else None
        row.pop("_abs", None)
        row.pop("delta_raw", None)
    rows.sort(key=lambda row: abs(dec(row["weighted_delta"].replace("+", ""))) if row["weighted_delta"] not in (None, "—") else ZERO, reverse=True)
    return {
        "mode": "self_vs_final",
        "method": "逐项贡献 =（评审最终单项分 − 自评单项分）× 权重 ÷ 100；合计等于最终加权分与自评加权分之差",
        "denominator": "分母为各项贡献绝对值之和（用于占比），总差异另见 total_delta",
        "benchmark": "同一部门的自评结果（同权重，可直接加总）",
        "total_delta": signed(total),
        "rows": rows[:limit],
        "uncomparable": sum(
            1
            for item in items
            if getattr(item, "review_final_score", None) is None or getattr(item, "self_score", None) is None
        ),
    }


def _benchmark_scores(items_with_dept: Sequence[tuple[int, str, object]]) -> dict[str, Decimal]:
    buckets: dict[str, list[Decimal]] = {}
    for _dept_id, _dept_name, item in items_with_dept:
        final = getattr(item, "review_final_score", None)
        key = _item_key(item)
        if final is None or not key:
            continue
        buckets.setdefault(key, []).append(dec(final))
    return {key: sum(values, ZERO) / Decimal(len(values)) for key, values in buckets.items() if values}


def contribution_benchmark(
    items: Sequence[object],
    benchmark: dict[str, Decimal],
    *,
    limit: int = 50,
) -> dict:
    """部门 vs 授权范围基准：逐项差值按本部门权重汇总，缺失基准的项不参与加总。"""
    rows: list[dict] = []
    total = ZERO
    excluded = 0
    for item in items:
        final = getattr(item, "review_final_score", None)
        key = _item_key(item)
        weight = dec(getattr(item, "weight", 0))
        if final is None or not key or weight <= ZERO:
            excluded += 1
            continue
        base = benchmark.get(key)
        if base is None:
            excluded += 1
            rows.append(
                {
                    "index_name": getattr(item, "index_name", "") or "",
                    "index_type": getattr(item, "index_type", "") or "",
                    "weight": fmt(weight),
                    "self_score": fmt(dec(getattr(item, "self_score", 0))),
                    "review_score": fmt(dec(final)),
                    "final_score": fmt(dec(final)),
                    "benchmark_score": None,
                    "delta": None,
                    "weighted_delta": None,
                    "share": None,
                    "classification": "uncomparable",
                    "source": "同指标在本授权范围内没有其他部门的评审结果",
                }
            )
            continue
        delta = dec(final) - base
        weighted = delta * weight / HUNDRED
        total += weighted
        rows.append(
            {
                "index_name": getattr(item, "index_name", "") or "",
                "index_type": getattr(item, "index_type", "") or "",
                "weight": fmt(weight),
                "self_score": fmt(dec(getattr(item, "self_score", 0))),
                "review_score": fmt(dec(final)),
                "final_score": fmt(dec(final)),
                "benchmark_score": fmt(base),
                "delta": signed(delta),
                "weighted_delta": signed(weighted),
                "share": None,
                "classification": "decomposition",
                "source": "同指标各部门评审最终单项分的平均值",
            }
        )
    denominator = sum((abs(dec(row["weighted_delta"].replace("+", ""))) for row in rows if row["weighted_delta"]), ZERO)
    for row in rows:
        row["share"] = (
            safe_rate(abs(dec(row["weighted_delta"].replace("+", ""))), denominator)
            if row["weighted_delta"] and denominator
            else None
        )
    rows.sort(key=lambda row: abs(dec(row["weighted_delta"].replace("+", ""))) if row["weighted_delta"] else Decimal("-1"), reverse=True)
    return {
        "mode": "benchmark",
        "method": "逐项贡献 =（本部门评审最终单项分 − 同指标基准均分）× 本部门权重 ÷ 100",
        "denominator": "分母为各项贡献绝对值之和；没有基准均分的指标不计入合计",
        "benchmark": "授权范围内同指标各部门评审最终单项分的平均值（同权重口径）",
        "total_delta": signed(total),
        "rows": rows[:limit],
        "uncomparable": excluded,
    }


def weight_change_rows(
    items: Sequence[object],
    previous_items: Sequence[object],
    *,
    limit: int = 50,
) -> dict:
    """权重变化影响 = 最终单项分 ×（本期权重 − 上期权重）÷ 100；仅同指标可算。"""
    previous = {_item_key(item): item for item in previous_items if _item_key(item)}
    rows: list[dict] = []
    total = ZERO
    for item in items:
        key = _item_key(item)
        old = previous.get(key)
        final = getattr(item, "review_final_score", None)
        if old is None or final is None:
            continue
        weight = dec(getattr(item, "weight", 0))
        old_weight = dec(getattr(old, "weight", 0))
        change = weight - old_weight
        effect = dec(final) * change / HUNDRED
        total += effect
        rows.append(
            {
                "index_name": getattr(item, "index_name", "") or "",
                "index_type": getattr(item, "index_type", "") or "",
                "weight": fmt(weight),
                "self_score": fmt(dec(getattr(item, "self_score", 0))),
                "review_score": fmt(dec(final)),
                "final_score": fmt(dec(final)),
                "benchmark_score": None,
                "delta": None,
                "weighted_delta": signed(effect),
                "share": None,
                "previous_weight": fmt(old_weight),
                "weight_change": signed(change),
                "weight_effect": signed(effect),
                "classification": "decomposition",
                "source": "本期与上一可比周期的合约指标权重快照",
            }
        )
    denominator = sum((abs(dec(row["weighted_delta"].replace("+", ""))) for row in rows), ZERO)
    for row in rows:
        row["share"] = safe_rate(abs(dec(row["weighted_delta"].replace("+", ""))), denominator) if denominator else None
    rows.sort(key=lambda row: abs(dec(row["weighted_delta"].replace("+", ""))), reverse=True)
    return {
        "mode": "weight_change",
        "method": "权重影响 = 最终单项分 ×（本期权重 − 上期权重）÷ 100",
        "denominator": "分母为各指标权重影响绝对值之和",
        "benchmark": "同部门上一可比周期的指标权重",
        "total_delta": signed(total),
        "rows": rows[:limit],
        "uncomparable": max(0, len(items) - len(rows)),
    }


__all__ = [
    "GRADE_COMPLETE",
    "HUNDRED",
    "Q2",
    "Q4",
    "ZERO",
    "achievement_row",
    "achievement_summary",
    "bucket_distribution",
    "contribution_benchmark",
    "contribution_self_vs_final",
    "dec",
    "direction",
    "distribution",
    "fmt",
    "growth",
    "q",
    "safe_rate",
    "score_stats",
    "signed",
    "volatility",
    "weight_change_rows",
    "_benchmark_scores",
]
