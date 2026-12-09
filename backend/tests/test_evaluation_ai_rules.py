"""P8.3 评价 RulePack 测试：阻断边界、评分复算、特殊指标与版本。"""

from decimal import Decimal

from app.modules.perf.evaluation_ai.rules import (
    RULE_VERSION,
    EvaluationRuleContext,
    evaluate,
    reconcile_scores,
    summarize,
)
from app.modules.perf.review.schema import (
    EvaluationDeptResultSchema,
    EvaluationResultItemSchema,
    EvaluationScoreReviewSchema,
    SelfEvalOutSchema,
)


def _item(**overrides) -> EvaluationResultItemSchema:
    values = {
        "contract_target_id": 101,
        "index_library_uuid": "u1",
        "index_name": "研发交付率",
        "index_type": "业务指标",
        "annual_target": "95%",
        "weight": Decimal("100"),
        "cap_score": Decimal("110"),
        "actual_value": "96%",
        "progress_grade": "completed",
        "self_score": Decimal("100"),
        "completion_description": "实际完成 96%，达到目标",
        "review_score": Decimal("96"),
        "review_adjust_score": Decimal("0"),
        "review_final_score": Decimal("96"),
        "review_weighted_score": Decimal("96"),
        "review_comment": "",
    }
    values.update(overrides)
    return EvaluationResultItemSchema(**values)


def _review(**overrides) -> EvaluationScoreReviewSchema:
    values = {
        "id": 1,
        "status": "finalized",
        "review_stage": "finalized",
        "total_score": Decimal("96"),
        "no_team_score": Decimal("96"),
        "final_score": Decimal("96"),
        "emt_adjust": Decimal("0"),
        "team_adjust": Decimal("0"),
        "ai_adjust": Decimal("0"),
        "ceo_adjust": Decimal("0"),
    }
    values.update(overrides)
    return EvaluationScoreReviewSchema(**values)


def _dept(**overrides) -> EvaluationDeptResultSchema:
    values = {
        "dept_id": 10,
        "dept_name": "AI创新中心",
        "self_eval_status": "approved",
        "items": [_item()],
        "total_weight": Decimal("100"),
        "self_weighted_score": Decimal("100"),
        "initial_weighted_score": Decimal("96"),
        "no_team_score": Decimal("96"),
        "final_score": Decimal("96"),
        "score_review": _review(),
    }
    values.update(overrides)
    return EvaluationDeptResultSchema(**values)


def _self(**overrides) -> SelfEvalOutSchema:
    values = {
        "period_id": 2,
        "dept_id": 10,
        "contract_target_id": 101,
        "index_library_uuid": "u1",
        "index_name": "研发交付率",
        "annual_target": "95%",
        "weight": Decimal("100"),
        "actual_value": "96%",
        "completion_description": "实际完成 96%，达到目标",
    }
    values.update(overrides)
    return SelfEvalOutSchema(**values)


def _ctx(**overrides) -> EvaluationRuleContext:
    values = {
        "period_code": "26H2",
        "dept": _dept(),
        "self_items": [_self()],
        "index_meta": {"u1": {"attribute": "", "status": 0, "name": "研发交付率"}},
        "matches": {101: ("confirmed", [{"demand_id": 7}])},
        "quality": [],
    }
    values.update(overrides)
    return EvaluationRuleContext(**values)


def test_healthy_evaluation_passes_and_versions_are_fixed():
    rules = evaluate(_ctx())
    assert all(rule.version == RULE_VERSION for rule in rules)
    assert not [rule for rule in rules if rule.blocking and rule.status == "fail"]
    assert summarize(rules)["status"] == "pass"


def test_missing_completion_description_blocks_like_existing_submit_validation():
    dept = _dept(items=[_item(completion_description="")])
    rules = evaluate(_ctx(dept=dept, self_items=[_self(completion_description="")]))
    rule = next(item for item in rules if item.code == "eval-completion")
    assert rule.status == "fail" and rule.blocking is True
    assert "eval-completion" in {item.code for item in rules if item.blocking and item.status == "fail"}


def test_score_over_cap_blocks_like_existing_initial_review_validation():
    dept = _dept(items=[_item(review_final_score=Decimal("120"), cap_score=Decimal("110"), review_weighted_score=Decimal("120"))])
    rules = evaluate(_ctx(dept=dept))
    rule = next(item for item in rules if item.code == "eval-cap")
    assert rule.status == "fail" and rule.blocking is True


def test_adjustment_without_reason_blocks_and_reconcile_reports_mismatch():
    dept = _dept(
        items=[_item(review_adjust_score=Decimal("2"), review_final_score=Decimal("98"), review_weighted_score=Decimal("98"), review_comment="")],
        initial_weighted_score=Decimal("96"),
        final_score=Decimal("98"),
        score_review=_review(total_score=Decimal("95"), final_score=Decimal("97")),
    )
    rules = evaluate(_ctx(dept=dept))
    adjust = next(item for item in rules if item.code == "eval-adjust-reason")
    reconcile = next(item for item in rules if item.code == "eval-score-reconcile")
    assert adjust.status == "fail" and adjust.blocking is True
    assert reconcile.status == "fail" and reconcile.blocking is False


def test_special_attribute_is_unassessed_and_never_computed():
    dept = _dept(items=[_item(index_name="安全事故数", index_library_uuid="u2")])
    rules = evaluate(
        _ctx(
            dept=dept,
            index_meta={"u2": {"attribute": "底限型指标", "status": 0}},
            matches={101: ("confirmed", [{"demand_id": 7}])},
        )
    )
    rule = next(item for item in rules if item.code == "eval-special-attribute")
    assert rule.status == "unassessed"
    assert "没有经业务确认" in "；".join(rule.facts)
    assert rule.blocking is False


def test_missing_evaluation_returns_single_fail_not_fake_pass():
    rules = evaluate(_ctx(dept=None))
    assert len(rules) == 1
    assert rules[0].code == "eval-present" and rules[0].status == "fail"


def test_reconcile_uses_existing_normalized_formula():
    dept = _dept(
        items=[
            _item(contract_target_id=101, review_score=Decimal("80"), review_adjust_score=Decimal("0"), review_final_score=Decimal("80"), weight=Decimal("40")),
            _item(contract_target_id=102, index_name="客户满意度", review_score=Decimal("90"), review_adjust_score=Decimal("10"), review_final_score=Decimal("100"), weight=Decimal("60")),
        ],
        total_weight=Decimal("100"),
        initial_weighted_score=Decimal("86"),
        final_score=Decimal("92"),
        score_review=_review(total_score=Decimal("92"), final_score=Decimal("92")),
    )
    result = reconcile_scores(dept)
    assert result["available"] is True
    assert result["computed_initial"] == Decimal("86.00")
    assert result["computed_total"] == Decimal("92.00")
    assert result["initial_match"] is True and result["total_match"] is True
    assert result["final_match"] is True


def test_evidence_and_unit_warnings_are_not_blocking():
    dept = _dept(items=[_item(annual_target="95%", actual_value="96 个")])
    rules = evaluate(_ctx(dept=dept, matches={}))
    evidence = next(item for item in rules if item.code == "eval-evidence")
    unit = next(item for item in rules if item.code == "eval-unit")
    assert evidence.status == "warn" and evidence.blocking is False
    assert unit.status == "warn" and unit.blocking is False
