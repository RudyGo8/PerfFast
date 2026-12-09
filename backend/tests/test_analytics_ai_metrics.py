"""P9.1 确定性统计单元测试：零分母、负基期、缺失、单位与精度边界。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.modules.perf.analytics_ai import metrics
from app.modules.perf.analytics_ai.rules import RuleContext, evaluate, key_checks, summarize


def _item(**kwargs):
    base = {
        "index_name": "指标A",
        "index_type": "业务指标",
        "index_library_uuid": "u-a",
        "weight": Decimal("60"),
        "annual_target": "100",
        "actual_value": "90",
        "progress_grade": "completed",
        "self_score": Decimal("90"),
        "review_final_score": Decimal("85"),
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_growth_handles_missing_zero_and_negative_base():
    assert metrics.growth(None, Decimal("10"))["comparable"] is False
    assert metrics.growth(Decimal("10"), None)["reason"] == "期初或期末数据缺失，不计算变化"
    zero = metrics.growth(Decimal("10"), Decimal("0"))
    assert zero["change"] == "10.00" and zero["rate"] is None and zero["comparable"] is False
    negative = metrics.growth(Decimal("-10"), Decimal("-20"))
    assert negative["change"] == "10.00"
    assert negative["rate"] is None
    assert "负值" in negative["reason"]
    normal = metrics.growth(Decimal("110"), Decimal("100"))
    assert normal["rate"] == "10.00" and normal["comparable"] is True


def test_score_stats_and_distribution_do_not_impute_zero():
    stats = metrics.score_stats([Decimal("80"), None, Decimal("90"), ""])
    assert stats["count"] == 2
    assert stats["average"] == "85.00"
    assert stats["median"] == "85.00"
    empty = metrics.score_stats([])
    assert empty["average"] is None and empty["count"] == 0
    buckets = metrics.bucket_distribution([Decimal("59.99"), Decimal("60"), Decimal("101")])
    assert [row["count"] for row in buckets] == [1, 1, 0, 0, 0, 1]
    assert buckets[0]["percent"] == "33.33"


def test_achievement_numeric_only_when_comparable():
    achieved = metrics.achievement_row(_item(actual_value="110"))
    assert achieved["status"] == "achieved"
    assert achieved["achievement_rate"] == "110.00"
    below = metrics.achievement_row(_item(actual_value="90"))
    assert below["status"] == "below"
    missing = metrics.achievement_row(_item(actual_value=""))
    assert missing["status"] == "missing"
    unit_conflict = metrics.achievement_row(_item(annual_target="90%", actual_value="90 万元"))
    assert unit_conflict["status"] == "uncomparable"
    assert "单位" in unit_conflict["reason"]
    zero_target = metrics.achievement_row(_item(annual_target="0", actual_value="10"))
    assert zero_target["status"] == "uncomparable"
    multi = metrics.achievement_row(_item(annual_target="100-120", actual_value="110"))
    assert multi["status"] == "uncomparable"
    unitless = metrics.achievement_row(_item(annual_target="100", actual_value="100"))
    assert unitless["status"] == "achieved"
    assert "未标单位" in unitless["reason"]


def test_achievement_summary_rate_uses_comparable_items_only():
    rows = [
        metrics.achievement_row(_item(actual_value="110")),
        metrics.achievement_row(_item(actual_value="90")),
        metrics.achievement_row(_item(actual_value="")),
        metrics.achievement_row(_item(annual_target="90%", actual_value="90")),
    ]
    summary = metrics.achievement_summary(rows)
    assert summary == {
        "total": 4,
        "achieved": 1,
        "below": 1,
        "missing_actual": 1,
        "uncomparable": 1,
        "achievement_rate": "50.00",
    }


def test_self_vs_final_contribution_sums_to_total_delta():
    items = [
        _item(index_library_uuid="u-a", weight=Decimal("60"), self_score=Decimal("90"), review_final_score=Decimal("85")),
        _item(index_library_uuid="u-b", weight=Decimal("40"), self_score=Decimal("100"), review_final_score=Decimal("95")),
    ]
    result = metrics.contribution_self_vs_final(items)
    assert result["total_delta"] == "-5.00"
    assert result["rows"][0]["weighted_delta"] == "-3.00"
    assert result["rows"][0]["share"] == "60.00"
    assert result["rows"][1]["share"] == "40.00"
    assert sum(Decimal(row["weighted_delta"]) for row in result["rows"]) == Decimal("-5.00")


def test_benchmark_contribution_excludes_items_without_benchmark():
    items = [_item(index_library_uuid="u-a"), _item(index_library_uuid="u-b")]
    benchmark = {"u-a": Decimal("80")}
    result = metrics.contribution_benchmark(items, benchmark)
    assert result["total_delta"] == "+3.00"  # (85-80) × 60% = 3
    assert result["uncomparable"] == 1
    assert result["rows"][1]["classification"] == "uncomparable"


def test_weight_change_effect_and_volatility():
    current = [_item(index_library_uuid="u-a", weight=Decimal("60"), review_final_score=Decimal("85"))]
    previous = [_item(index_library_uuid="u-a", weight=Decimal("50"), review_final_score=Decimal("85"))]
    result = metrics.weight_change_rows(current, previous)
    assert result["rows"][0]["weight_effect"] == "+8.50"
    assert result["total_delta"] == "+8.50"
    assert metrics.volatility([Decimal("80"), Decimal("82")])["comparable"] is False
    volatile = metrics.volatility([Decimal("90"), Decimal("80"), Decimal("85")])
    assert volatile["comparable"] is True
    assert volatile["declines"] == 1


def test_rulepack_reports_unassessed_and_never_blocks():
    ctx = RuleContext(
        period_code="26H1",
        today=__import__("datetime").date(2026, 7, 1),
        period_end=__import__("datetime").date(2026, 6, 30),
        counts={"total": 3, "effective": 1, "pending": 1, "draft": 0, "missing": 1},
        rule_configured=False,
        achievement={"total": 2, "achieved": 1, "below": 1, "missing_actual": 0, "uncomparable": 0, "achievement_rate": "50.00"},
        coverage={"indicators": 2, "confirmed": 1, "pending": 0, "none": 1},
        quality={"fail": 1, "warn": 2, "unassessed": 3},
        self_review_diffs=[("研发部", Decimal("5.00"))],
        trend_direction="down",
        trend_change="-2.50",
        trend_comparable=True,
        previous_period="25H2",
        strategy_unlinked=1,
        special_attributes=[("客户满意度", "红黑榜")],
    )
    results = evaluate(ctx)
    codes = {item.code: item for item in results}
    assert codes["perf-target-miss"].status == "warn"
    assert codes["perf-score-decline"].status == "warn"
    assert codes["perf-score-decline"].parameter_source == "auxiliary"
    assert codes["perf-self-review-diff"].status == "warn"
    assert codes["perf-special-attribute"].status == "unassessed"
    assert codes["perf-rank-unassessed"].status == "unassessed"
    assert codes["perf-strategy-unlinked"].status == "warn"
    assert all(item.blocking is False for item in results)
    assert summarize(results)["fail"] >= 1
    assert key_checks(results)
