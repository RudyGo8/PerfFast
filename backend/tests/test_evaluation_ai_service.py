"""P8 评价 AI 服务的纯函数测试：上下文、哈希、差异与作用域。"""

from decimal import Decimal
from types import SimpleNamespace

from app.modules.perf.demand.demand_schema import DemandEvidenceItemSchema
from app.modules.perf.evaluation_ai.schema import EvaluationEvidenceRow
from app.modules.perf.evaluation_ai.service import EvaluationAiService
from app.modules.perf.review.schema import (
    EvaluationDeptResultSchema,
    EvaluationResultItemSchema,
    EvaluationScoreReviewSchema,
    SelfEvalGroupSchema,
    SelfEvalListOutSchema,
    SelfEvalOutSchema,
)


def _service(identity=None):
    auth = SimpleNamespace(
        user=SimpleNamespace(id=1, username="tester", name="测试人"),
        identity=identity or {"kind": "role", "role_code": "president_office_ops", "dept_id": None},
    )
    return EvaluationAiService(auth, None)


def _self(**overrides) -> SelfEvalOutSchema:
    values = {
        "period_id": 2,
        "dept_id": 10,
        "dept_name": "AI创新中心",
        "contract_target_id": 101,
        "index_library_uuid": "u1",
        "index_name": "研发交付率",
        "index_category": "业务指标",
        "annual_target": "95%",
        "weight": Decimal("40"),
        "cap_score": Decimal("110"),
        "actual_value": "90%",
        "self_score": Decimal("85"),
        "completion_description": "实际完成 90%",
        "updated_time": "2026-12-01T10:00:00",
        "evidence": [
            DemandEvidenceItemSchema(
                demand_id=7,
                period_id=2,
                period_code="26H2",
                demand_content="研发交付率数据",
                status="completed",
                provider_dept_id=10,
                relation="both",
                supporting_indexes=[
                    {"index_id": 1, "index_uuid": "u1", "index_name": "研发交付率"}
                ],
            )
        ],
    }
    values.update(overrides)
    return SelfEvalOutSchema(**values)


def _dept_item(**overrides) -> EvaluationResultItemSchema:
    values = {
        "contract_target_id": 101,
        "index_library_uuid": "u1",
        "index_name": "研发交付率",
        "index_type": "业务指标",
        "annual_target": "95%",
        "weight": Decimal("40"),
        "cap_score": Decimal("110"),
        "actual_value": "90%",
        "self_score": Decimal("85"),
        "review_score": Decimal("80"),
        "review_adjust_score": Decimal("2"),
        "review_final_score": Decimal("82"),
        "review_weighted_score": Decimal("32.8"),
        "review_comment": "口径调整",
    }
    values.update(overrides)
    return EvaluationResultItemSchema(**values)


def _loaded():
    dept = EvaluationDeptResultSchema(
        dept_id=10,
        dept_name="AI创新中心",
        self_eval_status="approved",
        items=[_dept_item()],
        total_weight=Decimal("100"),
        self_weighted_score=Decimal("85"),
        initial_weighted_score=Decimal("80"),
        final_score=Decimal("82"),
        score_review=EvaluationScoreReviewSchema(
            id=1, status="finalized", review_stage="finalized",
            total_score=Decimal("82"), no_team_score=Decimal("82"), final_score=Decimal("82"),
        ),
    )
    self_list = SelfEvalListOutSchema(
        dept_id=10,
        dept_name="AI创新中心",
        period_code="26H2",
        overall_status="approved",
        can_submit=True,
        groups=[SelfEvalGroupSchema(category="业务指标", items=[_self()])],
    )
    evidence_row = EvaluationEvidenceRow(
        contract_target_id=101,
        index_library_uuid="u1",
        index_name="研发交付率",
        annual_target="95%",
        actual_value="90%",
        weight="40",
        period_code="26H2",
        dept_name="AI创新中心",
        match_status="confirmed",
        evidence=[{"demand_id": 7, "status": "completed"}],
    )
    return {
        "period_code": "26H2",
        "period_id": 2,
        "dept_id": 10,
        "self_list": self_list,
        "self_items": [_self()],
        "evaluation": SimpleNamespace(period_id=2),
        "dept": dept,
        "index_meta": {"u1": {"attribute": "权重指标", "status": 0}},
        "matches": {101: ("confirmed", [{"demand_id": 7}])},
        "evidence_rows": [evidence_row],
        "quality": [],
        "content_hash": "h" * 64,
    }


def test_scope_and_context_summary_come_from_evaluation_result():
    service = _service()
    loaded = _loaded()
    scope = service._scope(loaded)
    assert scope.dept_id == 10 and scope.contract_id is None
    assert scope.self_eval_status == "approved"
    items = service._context_items(loaded)
    assert items[0].review_final_score == Decimal("82")
    assert items[0].evidence_count == 1
    assert items[0].confirmed_evidence_count == 1
    assert items[0].index_attribute == "权重指标"
    summary = service._context_summary(loaded, items)
    assert summary["item_count"] == 1
    assert summary["weight_total"] == "100"
    assert summary["missing_actual"] == 0


def test_content_hash_changes_with_identity_and_data():
    service = _service()
    loaded = _loaded()
    first = service._content_hash(
        "26H2", 10, loaded["dept"], loaded["self_items"], loaded["index_meta"]
    )
    other = _service({"kind": "role", "role_code": "emt", "dept_id": None})._content_hash(
        "26H2", 10, loaded["dept"], loaded["self_items"], loaded["index_meta"]
    )
    changed = service._content_hash(
        "26H2", 10, loaded["dept"],
        [_self(actual_value="91%")], loaded["index_meta"],
    )
    visible = service._content_hash(
        "26H2", 10, loaded["dept"], loaded["self_items"], loaded["index_meta"],
        {"self_evaluation": {"actualValue": "edit"}},
    )
    hidden = service._content_hash(
        "26H2", 10, loaded["dept"], loaded["self_items"], loaded["index_meta"],
        {"self_evaluation": {"actualValue": "hidden"}},
    )
    assert len(first) == 64
    assert other != first
    assert changed != first
    assert visible != hidden


def test_diff_items_expose_formula_and_evidence_refs():
    service = _service()
    loaded = _loaded()
    rows = service._diff_items(loaded)
    assert len(rows) == 1
    row = rows[0]
    assert row.self_score == "85" and row.initial_score == "80"
    assert row.adjust_score == "2" and row.final_score == "82"
    assert row.self_vs_initial == "-5"
    assert row.initial_vs_final == "2"
    assert row.evidence_refs == [7]
    assert "80 + 2" in row.formula


def test_no_dept_still_produces_scope_for_placeholder_rows():
    service = _service()
    loaded = _loaded()
    loaded["dept"] = None
    scope = service._scope(loaded)
    assert scope.dept_id == 10
    assert scope.dept_name == "AI创新中心"
    assert scope.self_eval_status == "approved"
    assert service._context_items(loaded)[0].review_final_score is None
