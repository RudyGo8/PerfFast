"""P8.2 自评草稿测试：只用真实事实，缺失数据不编造。"""

from decimal import Decimal

from app.modules.perf.evaluation_ai.draft import build_suggestion, summarize
from app.modules.perf.review.schema import SelfEvalOutSchema


def _self(**overrides) -> SelfEvalOutSchema:
    values = {
        "period_id": 2,
        "dept_id": 10,
        "contract_target_id": 101,
        "index_name": "研发交付率",
        "annual_target": "95%",
        "weight": Decimal("40"),
        "actual_value": "90%",
        "completion_description": "",
    }
    values.update(overrides)
    return SelfEvalOutSchema(**values)


def test_draft_uses_real_target_and_actual_without_reason_invention():
    item = build_suggestion(
        _self(),
        "confirmed",
        [{"demand_id": 7}, {"demand_id": 8}],
    )
    assert item["achievement_rate"] == "94.74"
    assert item["difference"] == "-5"
    assert "实际完成值：90%；目标值：95%" in item["proposed_description"]
    assert "94.74%" in item["proposed_description"]
    assert "2 条已确认数据证据" in item["proposed_description"]
    assert "未包含未经证实的原因分析" in item["proposed_description"]
    assert "待核查" in item["proposed_plan"]
    assert item["source"] == "deterministic"


def test_missing_actual_does_not_claim_completion():
    item = build_suggestion(_self(actual_value=""), "none", [])
    assert "实际完成值" in item["missing"]
    assert "数据证据" in item["missing"]
    assert "尚未填报" in item["proposed_description"]
    assert item["achievement_rate"] is None
    assert "未匹配到数据证据" in item["proposed_description"]


def test_zero_target_has_undefined_rate():
    item = build_suggestion(_self(annual_target="0", actual_value="0"), "confirmed", [{"demand_id": 7}])
    assert item["achievement_rate"] is None
    assert any("目标值为 0" in check for check in item["checks"])


def test_unit_mismatch_does_not_compute_rate_or_difference():
    item = build_suggestion(_self(annual_target="95%", actual_value="90 个"), "confirmed", [{"demand_id": 7}])
    assert item["achievement_rate"] is None
    assert item["difference"] is None
    assert any("单位不一致" in check for check in item["checks"])


def test_pending_evidence_is_not_described_as_confirmed():
    item = build_suggestion(_self(), "pending", [{"demand_id": 7}])
    assert "待确认" in item["proposed_description"]
    assert item["evidence_status"] == "pending"


def test_summary_counts_missing_and_pending():
    items = [
        build_suggestion(_self(), "confirmed", [{"demand_id": 7}]),
        build_suggestion(
            _self(contract_target_id=102, index_name="客户满意度", actual_value=""),
            "pending",
            [{"demand_id": 8}],
        ),
    ]
    summary = summarize(items)
    assert summary["total"] == 2
    assert summary["missing_actual"] == 1
    assert summary["pending_evidence"] == 1
