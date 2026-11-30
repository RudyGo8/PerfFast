"""经营合约评价 · 三个口径函数的针对性单测。

依据妙搭 `review.service.ts` 逐字复刻：
- `trimmedAverage`：空→0；≤2 个取算术平均；≥3 去掉一个最高分与一个最低分后平均。
- `calculateWeightedScore`：`Σ((baseScore + adjustScore) × weight) / 100`；权重合计 0 返回 0。
- `scoreToGrade`：≥105/≥95/≥80/≥60/≥30/>0 七档阈值。
"""

from decimal import Decimal

import pytest

from app.modules.perf.review.schema import ScoreIndicatorDetailSchema
from app.modules.perf.review.service import (
    calculate_weighted_score,
    progress_grade_score,
    score_to_grade,
    trimmed_average,
)


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([], Decimal("0")),
        ([88], Decimal("88")),
        ([80, 90], Decimal("85")),  # ≤2 个：算术平均，不去极值
        ([10, 20, 100], Decimal("20")),  # 3 个：去掉 10 与 100
        ([1, 2, 3, 4, 100], Decimal("3")),  # 5 个：去掉 1 与 100
        ([100, 1, 2, 3, 4], Decimal("3")),  # 顺序无关
        ([70, 70, 70, 70], Decimal("70")),  # 全同分
        ([10, 20, 30, 40, 50, 60], Decimal("35")),  # 去掉 10 与 60
    ],
)
def test_trimmed_average(scores: list[int], expected: Decimal) -> None:
    assert trimmed_average(scores) == expected


def test_trimmed_average_decimal_input() -> None:
    assert trimmed_average([Decimal("88.5"), Decimal("90.5"), Decimal("70")]) == Decimal("88.5")


def _indicator(base: str, adjust: str, weight: str) -> ScoreIndicatorDetailSchema:
    return ScoreIndicatorDetailSchema(name="x", weight=Decimal(weight), base_score=Decimal(base), adjust_score=Decimal(adjust))


def test_calculate_weighted_score_uses_percent_denominator() -> None:
    indicators = [_indicator("60", "0", "30"), _indicator("80", "0", "40"), _indicator("100", "0", "30")]
    # (60×30 + 80×40 + 100×30) / 100 = 80
    assert calculate_weighted_score(indicators) == Decimal("80")


def test_calculate_weighted_score_with_adjustments() -> None:
    indicators = [_indicator("60", "2", "30"), _indicator("80", "-5", "40"), _indicator("100", "10", "30")]
    # (62×30 + 75×40 + 110×30) / 100 = 81.6
    assert calculate_weighted_score(indicators) == Decimal("81.6")


def test_calculate_weighted_score_total_weight_zero() -> None:
    assert calculate_weighted_score([_indicator("80", "5", "0")]) == Decimal("0")
    assert calculate_weighted_score([]) == Decimal("0")


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        ("0", "not_started"),
        ("0.01", "planning"),
        ("29.99", "planning"),
        ("30", "mid_execution"),
        ("59.99", "mid_execution"),
        ("60", "steady_progress"),
        ("79.99", "steady_progress"),
        ("80", "final_stage"),
        ("94.99", "final_stage"),
        ("95", "completed"),
        ("104.99", "completed"),
        ("105", "exceeded"),
        ("120", "exceeded"),
    ],
)
def test_score_to_grade_thresholds(score: str, expected: str) -> None:
    assert score_to_grade(Decimal(score)) == expected


def test_progress_grade_score_mapping() -> None:
    # 自评档位换算分（与战略的 15/35/60 不是一套）
    assert progress_grade_score("not_started") == Decimal("0")
    assert progress_grade_score("planning") == Decimal("15")
    assert progress_grade_score("mid_execution") == Decimal("40")
    assert progress_grade_score("steady_progress") == Decimal("65")
    assert progress_grade_score("final_stage") == Decimal("85")
    assert progress_grade_score("completed") == Decimal("100")
    assert progress_grade_score("exceeded") == Decimal("110")
    assert progress_grade_score("unknown") == Decimal("0")
