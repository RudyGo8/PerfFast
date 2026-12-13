"""P7 合约 AI 纯函数测试：内容哈希、结构/权重统计与简报重点核查。"""

import asyncio
from decimal import Decimal
from types import SimpleNamespace

from app.modules.perf.contract_ai.rules import RULE_VERSION
from app.modules.perf.contract_ai.schema import ContractAiRecommendItem, ContractAiTargetIn
from app.modules.perf.contract_ai.service import ContractAiService
from app.modules.perf.index_ai.schema import IndexDraftFields


def _detail(**overrides):
    values = {
        "id": 1,
        "dept_id": 10,
        "period_id": 2,
        "version_no": 0,
        "dept_name": "AI创新中心",
        "period_code": "26H1",
        "approval_status": "draft",
        "weight_total": "100",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _target(**overrides) -> ContractAiTargetIn:
    values = {
        "seq": 1,
        "source": "library",
        "index_name": "指标A",
        "index_type": "业务指标",
        "measure_dimension": "口径",
        "annual_target": "100",
        "weight": "100",
        "cap_score": "100",
        "index_library_uuid": "u1",
        "index_snapshot": {"version": "v1"},
    }
    values.update(overrides)
    return ContractAiTargetIn(**values)


def test_content_hash_is_stable_and_changes_with_content():
    rows = [_target()]
    libraries = {"u1": {"status": 0, "deleted": False, "name": "指标A", "index_type": "业务指标",
                        "version": "v1", "dept_names": ["AI创新中心"]}}
    identity = {"user_id": 1, "kind": "role", "role_code": "president_office_ops", "dept_id": None}
    first = ContractAiService._content_hash(_detail(), rows, libraries, {"7"}, identity)
    second = ContractAiService._content_hash(_detail(), rows, libraries, {"7"}, identity)
    assert first == second and len(first) == 64
    changed = ContractAiService._content_hash(_detail(), [_target(weight="90")], libraries, {"7"}, identity)
    assert changed != first
    reordered = ContractAiService._content_hash(_detail(), rows, libraries, {"8"}, identity)
    assert reordered != first
    other_identity = {**identity, "role_code": "emt"}
    assert ContractAiService._content_hash(_detail(), rows, libraries, {"7"}, other_identity) != first


def test_rule_targets_keep_invalid_weight_error():
    rows = [_target(weight="abc")]
    target = ContractAiService._rule_targets(rows)[0]
    assert target.weight is None
    assert "权重必须是数字" in target.weight_error


def test_structure_and_weights_use_real_decimal_sums():
    rows = [
        _target(seq=1, index_name="A", index_type="业务指标", weight="60"),
        _target(seq=2, index_name="B", index_type="团队管理指标", weight="40"),
    ]
    structure = ContractAiService._structure(rows)
    assert structure["count"] == 2
    assert {item["key"]: item["count"] for item in structure["by_type"]} == {"业务指标": 1, "团队管理指标": 1}
    weights = ContractAiService._weights(rows, _detail())
    assert weights["total"] == "100"
    assert weights["team_total"] == "40"
    assert weights["top"][0]["index_name"] == "A"
    assert Decimal(weights["total"]) == Decimal("100")


def test_strategy_summary_reports_missing_strategy_links():
    rows = [_target(source="strategy", strategy_level2_id="7"), _target(source="manual")]
    summary = ContractAiService._strategy_summary(rows, [{"id": 8, "index_name": "战略X"}])
    assert summary["available"] == 1
    assert summary["linked"] == 1
    assert summary["missing"] == ["指标A"]
    assert summary["coverage"] == 0.5


def test_version_diff_reports_unavailable_without_versions():
    assert ContractAiService._version_diff([], _detail())["available"] is False
    version = SimpleNamespace(version_no=2, diff={"targets": {"added": []}}, reason="调整")
    out = ContractAiService._version_diff([version], _detail(version_no=2))
    assert out["available"] is True
    assert out["version_no"] == 2


def test_key_checks_surface_blocking_and_history_changes():
    rules = [
        SimpleNamespace(code="x", name="权重合计", status="fail", blocking=True, version=RULE_VERSION,
                        scenario="经营合约提交", facts=[], suggestion="", location=""),
        SimpleNamespace(code="y", name="重复指标", status="warn", blocking=False, version=RULE_VERSION,
                        scenario="经营合约提交", facts=[], suggestion="", location=""),
    ]
    review = SimpleNamespace(rules=rules)
    checks = ContractAiService._key_checks(
        review,
        {"available": True, "version_no": 2, "diff": {"x": 1}},
        {"available": True, "period_code": "25H2", "removed": ["旧指标"], "added": [], "changed": []},
        {"linked": 1, "missing": ["战略行"]},
    )
    text = "；".join(checks)
    assert "强制阻断" in text and "权重合计" in text
    assert "提示" in text and "重复指标" in text
    assert "旧指标" in text
    assert "战略承接行" in text


def test_weight_total_ignores_baseline_and_rank_attributes():
    rows = [
        _target(seq=1, weight="60", attribute="权重指标"),
        _target(seq=2, weight="40", attribute="权重指标"),
        _target(seq=3, weight="0", attribute="底限型指标"),
        _target(seq=4, weight="0", attribute="红黑榜"),
    ]
    assert ContractAiService._weight_total(rows) == Decimal("100")


def test_fill_fields_validate_type_source_and_target():
    draft = IndexDraftFields(
        name="AI工具落地成果数",
        index_type="战略指标",
        category="效率",
        attribute="其它属性",
        definition="统计各部门 AI 工具落地并通过验收的成果数量",
        target_ref="",
        measure_dimension="按季度累计",
        source_dept_name="不存在的部门",
    )
    fields, warnings = ContractAiService._fill_fields(
        draft,
        allowed_types=["业务指标", "财务指标"],
        source_depts=["AI创新中心", "运营管理部"],
    )
    assert fields.index_type == "业务指标"
    assert fields.attribute == "权重指标"
    assert fields.data_source_dept == ""
    assert fields.annual_target == ""
    assert "按季度累计" in fields.measure_dimension
    assert any("指标类型" in item for item in warnings)
    assert any("取数源" in item for item in warnings)
    assert any("目标值" in item for item in warnings)


def test_fill_fields_keep_real_source_and_suggested_target():
    draft = IndexDraftFields(
        name="交付及时率",
        index_type="业务指标",
        category="交付",
        attribute="权重指标",
        definition="按合同约定时间交付的订单占比",
        target_ref="≥95%",
        measure_dimension="",
        source_dept_name="运营管理部",
    )
    fields, warnings = ContractAiService._fill_fields(
        draft,
        allowed_types=["业务指标"],
        source_depts=["运营管理部"],
    )
    assert fields.data_source_dept == "运营管理部"
    assert fields.annual_target == "≥95%"
    assert fields.measure_dimension == "按合同约定时间交付的订单占比"
    assert warnings == []


def _recommendation(index_id: int, name: str, **overrides) -> ContractAiRecommendItem:
    values = {
        "index_id": index_id,
        "name": name,
        "index_type": "业务指标",
        "category": "交付",
        "reason": "规则理由",
    }
    values.update(overrides)
    return ContractAiRecommendItem(**values)


def test_apply_rerank_orders_known_candidates_and_keeps_fillers():
    items = [_recommendation(1, "A"), _recommendation(2, "B"), _recommendation(3, "C")]
    ranked = {2: ("AI理由B", "风险B"), 99: ("未知候选", ""), 1: ("AI理由A", "")}
    out = ContractAiService._apply_rerank(items, ranked, 2)
    assert [item.index_id for item in out] == [2, 1]
    assert out[0].reason == "AI理由B" and out[0].risks == ["风险B"]
    assert out[1].reason == "AI理由A"
    # 规则顺序未被 AI 覆盖的候选仍可补位
    assert [item.index_id for item in ContractAiService._apply_rerank(items, {2: ("B", "")}, 3)] == [2, 1, 3]


def test_ai_rerank_uses_structured_output_and_ignores_unknown_ids(monkeypatch):
    from app.modules.perf.contract_ai import service as module

    async def fake_load(db):
        return object(), "test-model"

    async def fake_release(db):
        return None

    async def fake_budgeted(*args, **kwargs):
        return module._ContractRerank(
            items=[
                module._RerankItem(index_id=2, reason="更贴合部门职责", risk="口径未定"),
                module._RerankItem(index_id=99, reason="不存在的候选"),
            ]
        )

    monkeypatch.setattr(module, "load_chat_model", fake_load)
    monkeypatch.setattr(module, "release_db_session", fake_release)
    monkeypatch.setattr(module, "budgeted_call", fake_budgeted)
    service = ContractAiService.__new__(ContractAiService)
    service.db = None
    ranked, model, warnings = asyncio.run(
        service._ai_rerank(
            scope=SimpleNamespace(dept_name="运营部", period_code="26H2"),
            rows=[],
            items=[_recommendation(1, "A"), _recommendation(2, "B")],
            profiles=[],
            strategies=[],
            draft_categories=[],
        )
    )
    assert list(ranked) == [2]
    assert ranked[2] == ("更贴合部门职责", "口径未定")
    assert model == "test-model" and warnings == []


def test_ai_rerank_degrades_when_model_unavailable(monkeypatch):
    from app.modules.perf.contract_ai import service as module

    async def fake_load(db):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(module, "load_chat_model", fake_load)
    service = ContractAiService.__new__(ContractAiService)
    service.db = None
    ranked, model, warnings = asyncio.run(
        service._ai_rerank(
            scope=SimpleNamespace(dept_name="运营部", period_code="26H2"),
            rows=[],
            items=[_recommendation(1, "A"), _recommendation(2, "B")],
            profiles=[],
            strategies=[],
            draft_categories=[],
        )
    )
    assert ranked == {} and model == ""
    assert warnings and "AI 精排" in warnings[0]


def test_advisor_filters_before_ranking_and_respects_empty_draft(monkeypatch):
    from unittest.mock import AsyncMock

    from app.modules.perf.contract_ai.schema import ContractAiDraftRequest
    from app.modules.perf.index_ai.schema import IndexRecommendation
    from app.modules.perf.index_ai.service import IndexAdvisorService

    sheet = SimpleNamespace(contract=_detail(), targets=[], can_edit=True, can_submit=True,
                            index_write_types=["业务指标", "团队管理指标"], field_permissions={})
    service = ContractAiService.__new__(ContractAiService)
    service.db = service.auth = None
    service._sheet = AsyncMock(return_value=sheet)
    service._history = service._strategies = service._draft_categories = AsyncMock(return_value=[])
    service._ai_rerank = AsyncMock(return_value=({}, "", []))
    items = [
        IndexRecommendation(id=1, name="指标 A", index_type="业务指标"),
        IndexRecommendation(id=2, name="指标B", index_type="团队管理指标"),
        IndexRecommendation(id=3, name="指标C", index_type="财务指标"),
        IndexRecommendation(id=4, name="指标D", index_type="业务指标", attribute="无效"),
        IndexRecommendation(id=5, name="指标E", index_type="业务指标", definition="数量"),
    ]

    async def recommend(self, data, *, candidate_filter, use_llm):
        assert data.include_memory and data.include_dept_profile and data.semantic
        return SimpleNamespace(context={}, recommendations=list(filter(candidate_filter, items)))

    monkeypatch.setattr(IndexAdvisorService, "recommend", recommend)

    def ids(rows):
        result = asyncio.run(service.recommend(ContractAiDraftRequest(targets=rows)))
        return [item.index_id for item in result.items]

    assert ids([_target(index_type="团队管理指标", weight="10")]) == [5]
    assert ids([_target(weight="100")]) == []
    assert ids([_target(weight="30", index_library_id="5")]) == [2]
    sheet.targets = [_target()]
    assert ids([]) == [1, 2, 5]
    sheet.index_write_types = None
    sheet.field_permissions = {"indexName": "edit", "indexType": "edit", "measureDim": "read"}
    assert ids([]) == [1, 2, 3]
    sheet.contract.approval_status = "pending"
    assert ids([]) == []


def test_advisor_draft_rejects_unwritable_type_and_submitted_contract():
    from unittest.mock import AsyncMock

    import pytest

    from app.modules.perf.contract_ai.schema import ContractAiDraftFillRequest
    from app.modules.perf.contract_ai.service import CustomException

    service = ContractAiService.__new__(ContractAiService)
    sheet = SimpleNamespace(contract=_detail(), targets=[], can_edit=True, can_submit=True,
                            index_write_types=["财务指标"], field_permissions={})
    service._sheet = AsyncMock(return_value=sheet)
    request = ContractAiDraftFillRequest(description="交付周期", allowed_types=["业务指标"])
    for types, editable, status in [(["财务指标"], True, "draft"), ([], True, "draft"),
                                    (None, True, "draft"), (["业务指标"], False, "draft"),
                                    (["业务指标"], True, "pending")]:
        sheet.index_write_types, sheet.can_edit, sheet.contract.approval_status = types, editable, status
        with pytest.raises(CustomException):
            asyncio.run(service.fill_draft(request))
