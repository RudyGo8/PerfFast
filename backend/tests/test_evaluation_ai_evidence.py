"""P8.1 数据证据匹配与质量规则测试：优先级、冲突与未评估口径。"""

from decimal import Decimal

import pytest

from app.modules.perf.demand.demand_schema import DemandEvidenceItemSchema
from app.modules.perf.evaluation_ai.evidence import (
    match_evidence,
    merge_quality,
    parse_measure,
    quality_for_item,
    summarize_quality,
)
from app.modules.perf.review.schema import SelfEvalOutSchema


def _self(**overrides) -> SelfEvalOutSchema:
    values = {
        "period_id": 2,
        "dept_id": 10,
        "dept_name": "AI创新中心",
        "contract_target_id": 101,
        "index_library_uuid": "u1",
        "index_name": "研发交付率",
        "index_category": "业务指标",
        "annual_target": "≥95%",
        "weight": Decimal("40"),
        "cap_score": Decimal("110"),
        "actual_value": "96%",
        "progress_grade": "completed",
        "self_score": Decimal("100"),
        "completion_description": "实际完成 96%，达到目标",
    }
    values.update(overrides)
    return SelfEvalOutSchema(**values)


def _evidence(**overrides) -> DemandEvidenceItemSchema:
    values = {
        "demand_id": 7,
        "period_id": 2,
        "period_code": "26H2",
        "demand_content": "研发交付率数据合集",
        "status": "completed",
        "provider_dept_id": 10,
        "provider_dept_name": "AI创新中心",
        "relation": "both",
        "data_source": "项目管理系统",
        "supporting_indexes": [{"index_id": 1, "index_uuid": "u1", "index_name": "研发交付率"}],
    }
    values.update(overrides)
    return DemandEvidenceItemSchema(**values)


@pytest.mark.parametrize(
    ("raw", "value", "unit", "parseable"),
    [
        ("≥95%", Decimal("95"), "%", True),
        ("完成 3 个项目", Decimal("3"), "个", True),
        ("1,200 万元", Decimal("1200"), "万", True),
        ("费用率 98%", Decimal("98"), "%", True),
        ("0", Decimal("0"), "", True),
        ("100-120", None, "", False),
        ("3/4", None, "", False),
        ("", None, "", False),
    ],
)
def test_parse_measure_never_guesses(raw, value, unit, parseable):
    measure = parse_measure(raw)
    assert measure.parseable is parseable
    assert measure.value == value
    assert measure.unit == unit


def test_stable_id_completed_same_period_is_confirmed():
    status, basis, rows = match_evidence(_self(evidence=[_evidence()]), "26H2")
    assert status == "confirmed"
    assert rows[0]["match_method"] == "stable_id"
    assert rows[0]["demand_id"] == 7
    assert any("UUID 精确匹配" in item for item in basis)


def test_name_only_pending_status_is_not_confirmed():
    item = _self(index_library_uuid=None)
    status, _basis, rows = match_evidence(
        item.model_copy(update={"evidence": [_evidence(status="updating")]}), "26H2"
    )
    assert status == "pending"
    assert rows[0]["match_method"] == "name_snapshot"


def test_content_only_hit_is_candidate_not_formal_evidence():
    item = _self(index_library_uuid=None)
    evidence = _evidence(
        supporting_indexes=[],
        demand_content="研发交付率相关数据，供参考",
    )
    status, _basis, rows = match_evidence(
        item.model_copy(update={"evidence": [evidence]}), "26H2"
    )
    assert status == "pending"
    assert rows[0]["match_method"] == "content_overlap"


def test_period_mismatch_is_conflict():
    item = _self()
    evidence = _evidence(period_id=3, period_code="26H1")
    status, _basis, rows = match_evidence(
        item.model_copy(update={"evidence": [evidence]}), "26H2"
    )
    assert status == "conflict"
    assert any("周期" in basis for basis in rows[0]["match_basis"])


def test_department_mismatch_is_conflict():
    item = _self()
    evidence = _evidence(provider_dept_id=99, relation="provider")
    status, _basis, rows = match_evidence(
        item.model_copy(update={"evidence": [evidence]}), "26H2"
    )
    assert status == "conflict"
    assert any("部门" in basis for basis in rows[0]["match_basis"])


def test_no_supporting_reference_is_none():
    item = _self(index_library_uuid=None)
    evidence = _evidence(supporting_indexes=[], demand_content="其他数据")
    status, basis, rows = match_evidence(
        item.model_copy(update={"evidence": [evidence]}), "26H2"
    )
    assert status == "none" and rows == [] and basis == []


def test_quality_flags_missing_actual_and_evidence():
    item = _self(actual_value="", completion_description="")
    results = quality_for_item(item, "none", [], period_code="26H2")
    codes = {rule.code for rule in results}
    assert {"data-actual-missing", "data-evidence-missing"} <= codes
    assert all(rule.blocking is False for rule in results)
    assert any(rule.status == "unassessed" for rule in results)


def test_quality_flags_unit_conflict_and_untraceable_source():
    item = _self(annual_target="95%", actual_value="96 个")
    results = quality_for_item(item, "confirmed", [
        {
            "demand_id": 7,
            "data_source": "",
            "attachments": [],
            "data_links": [],
            "update_note": "",
            "supporting_indexes": [{"index_name": "研发交付率"}],
            "period_code": "26H2",
            "locator": "biz_data_demand#7",
        }
    ], period_code="26H2")
    codes = {rule.code for rule in results}
    assert "data-unit-conflict" in codes
    assert "data-source-untraceable" in codes


def test_merge_quality_takes_worst_status_and_keeps_facts():
    first = quality_for_item(_self(actual_value=""), "none", [], period_code="26H2")
    second = quality_for_item(
        _self(contract_target_id=102, index_name="客户满意度", annual_target="90%", actual_value="91%"),
        "confirmed",
        [{"demand_id": 8, "status": "completed", "period_code": "26H2", "locator": "x"}],
        period_code="26H2",
    )
    merged = merge_quality([*first, *second])
    summary = summarize_quality(merged)
    assert summary["warn"] >= 1
    missing = next(rule for rule in merged if rule.code == "data-actual-missing")
    assert any("实际完成值为空" in fact for fact in missing.facts)
