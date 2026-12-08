"""P6 指标健康度与治理建议测试：规则口径、未评估语义、引用安全检查与产物。

不依赖数据库：只覆盖确定性规则与评分；真实数据链路见 test_ai_p6_integration.py。
"""

from app.config.setting import settings
from app.modules.perf.ai_tools import metric
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index_ai import health
from app.modules.perf.index_ai.terms import expand, overlap


def _row(**overrides) -> IndexLibraryModel:
    values = {
        "name": "采购降成本达成率",
        "index_type": "业务指标",
        "category": "通用业务",
        "definition": "采购降本金额 = 预算金额 − 实际采购金额，按季度统计口径计算。",
        "target_ref": "年度降本目标 500 万元，季度达成率 ≥ 100%",
        "attribute": "权重指标",
        "source_dept_id": 3,
        "status": 0,
        "version": 1,
    }
    values.update(overrides)
    return IndexLibraryModel(**values)


def _facts(**overrides) -> dict:
    values = {
        "usage_count": 2,
        "contract_refs": 0,
        "strategy_refs": 1,
        "demand_refs": 1,
        "version_count": 1,
        "in_flight": 0,
        "duplicate_names": 0,
    }
    values.update(overrides)
    return values


# ─────────────────────────── 词项 ───────────────────────────


def test_expand_adds_synonyms_without_dropping_original():
    expanded = expand("采购效率")
    assert expanded.startswith("采购效率")
    assert "供应商" in expanded


def test_overlap_ignores_high_frequency_terms():
    assert overlap("数据指标管理", "采购降成本达成率") == 0.0
    assert overlap("采购降本", "采购降成本达成率") > 0


# ─────────────────────────── 评分 ───────────────────────────


def test_dimension_status_prefers_fail_then_warn():
    assert health._status_of([health._rule("a", "A", "pass", ""), health._rule("b", "B", "warn", "")]) == "warn"
    assert health._status_of([health._rule("a", "A", "warn", ""), health._rule("b", "B", "fail", "")]) == "fail"
    assert health._status_of([health._rule("a", "A", "unassessed", "")]) == "unassessed"
    assert health._status_of([health._rule("a", "A", "pass", ""), health._rule("b", "B", "unassessed", "")]) == "pass"


def test_dimension_score_uses_configured_penalties_and_skips_unassessed():
    rules = [
        health._rule("a", "A", "fail", ""),
        health._rule("b", "B", "warn", ""),
        health._rule("c", "C", "pass", ""),
        health._rule("d", "D", "unassessed", ""),
    ]
    expected = 100 - settings.INDEX_HEALTH_FAIL_PENALTY - settings.INDEX_HEALTH_WARN_PENALTY
    assert health._score_of(rules) == expected
    assert health._score_of([health._rule("x", "X", "unassessed", "")]) is None


def test_grade_thresholds_are_stable():
    assert health._grade(None) == "unassessed"
    assert health._grade(90) == "good"
    assert health._grade(75) == "fair"
    assert health._grade(55) == "poor"
    assert health._grade(10) == "risk"


# ─────────────────────────── 维度规则 ───────────────────────────


def test_healthy_index_has_all_dimensions_assessed_without_unassessed_noise():
    dimensions = health.IndexHealthService(None, None)._dimensions(_row(), _facts(), semantic_high=None)
    assert [dimension.code for dimension in dimensions] == [code for code, _, _ in health.DIMENSIONS]
    labels = {dimension.code: dimension for dimension in dimensions}
    assert labels["completeness"].status == "pass"
    # 主数据没有单位字段，维度内必须如实标为未评估，而不是按 0 分处理。
    unit_rule = next(rule for rule in labels["standardization"].rules if rule.code == "unit")
    assert unit_rule.status == "unassessed"
    # 批量路径未计算语义相似度：重复性只在语义规则上未评估，精确重名仍已评估。
    semantic_rule = next(rule for rule in labels["duplication"].rules if rule.code == "semantic_duplicate")
    assert semantic_rule.status == "unassessed"
    assert labels["duplication"].score is not None


def test_missing_definition_fails_completeness_and_suggests_completion():
    row = _row(definition=None)
    service = health.IndexHealthService(None, None)
    dimensions = service._dimensions(row, _facts(usage_count=0, strategy_refs=0, demand_refs=0), semantic_high=None)
    completeness = next(dimension for dimension in dimensions if dimension.code == "completeness")
    assert completeness.status == "fail"
    suggestions = service._suggestions(row, _facts(usage_count=0, strategy_refs=0, demand_refs=0), dimensions, 40)
    assert "complete_definition" in {item.action for item in suggestions}


def test_semantic_duplicate_marks_fail_when_above_high_threshold():
    dimensions = health.IndexHealthService(None, None)._dimensions(
        _row(), _facts(), semantic_high=settings.INDEX_SEMANTIC_HIGH_THRESHOLD + 0.05
    )
    duplication = next(dimension for dimension in dimensions if dimension.code == "duplication")
    assert duplication.status == "fail"
    assert duplication.rules[-1].status == "fail"


# ─────────────────────────── 治理建议与引用安全 ───────────────────────────


def test_unused_index_without_references_suggests_deprecate():
    row = _row()
    facts = _facts(usage_count=0, strategy_refs=0, demand_refs=0)
    service = health.IndexHealthService(None, None)
    dimensions = service._dimensions(row, facts, semantic_high=None)
    suggestions = service._suggestions(row, facts, dimensions, 60)
    assert [item.action for item in suggestions] == ["deprecate"]
    assert suggestions[0].safe is True


def test_contract_reference_blocks_unconditional_deprecate():
    row = _row()
    facts = _facts(usage_count=0, contract_refs=2, strategy_refs=0, demand_refs=0)
    service = health.IndexHealthService(None, None)
    dimensions = service._dimensions(row, facts, semantic_high=None)
    suggestions = service._suggestions(row, facts, dimensions, 60)
    assert [item.action for item in suggestions] == ["review"]
    assert suggestions[0].safe is False
    assert any("合约" in item for item in suggestions[0].blocked_by)


def test_in_flight_and_changed_versions_block_deprecate():
    row = _row()
    facts = _facts(usage_count=0, strategy_refs=0, demand_refs=0, in_flight=1, version_count=3)
    service = health.IndexHealthService(None, None)
    dimensions = service._dimensions(row, facts, semantic_high=None)
    suggestions = service._suggestions(row, facts, dimensions, 60)
    blocked = suggestions[0].blocked_by
    assert suggestions[0].safe is False
    assert any("在途审批" in item for item in blocked)
    assert any("历史版本" in item for item in blocked)


def test_used_index_is_kept():
    row = _row()
    service = health.IndexHealthService(None, None)
    dimensions = service._dimensions(row, _facts(), semantic_high=None)
    suggestions = service._suggestions(row, _facts(), dimensions, 95)
    assert suggestions[0].action == "keep"


# ─────────────────────────── 工具与产物 ───────────────────────────


def test_health_tool_is_registered_read_only():
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY

    metric.register_metric_tools()
    spec = TOOL_REGISTRY.get("perf_metric_health")
    assert spec is not None
    assert spec.side_effect == "read"
    assert spec.requires_approval is False
    assert spec.required_permissions == frozenset({"module_perf:index:query"})


def test_health_artifact_builds_checklist_and_suggestions():
    payload = {
        "status": "ok",
        "data": {
            "dimensions": [
                {
                    "code": "completeness",
                    "label": "完整性",
                    "issues": [
                        {"code": "definition", "label": "指标定义与公式", "status": "fail", "detail": "缺少定义"},
                        {"code": "target_ref", "label": "目标参考", "status": "warn", "detail": "未填写目标"},
                    ],
                }
            ],
            "suggestions": [
                {"label": "补充定义", "reason": "缺少定义", "blocked_by": []},
                {"label": "人工复核", "reason": "存在在途审批", "blocked_by": ["在途审批 1 张"]},
            ],
        },
    }
    artifacts = metric._health_artifact(payload)
    assert [item.type for item in artifacts] == ["checklist", "table"]
    assert [row["severity"] for row in artifacts[0].data["items"]] == ["block", "warn"]
    assert artifacts[1].data["rows"][1]["blocked_by"] == "在途审批 1 张"


def test_health_artifact_skips_failed_payload():
    assert metric._health_artifact({"status": "error"}) == []


def test_dimension_weights_follow_configuration(monkeypatch):
    monkeypatch.setattr(settings, "INDEX_HEALTH_WEIGHTS", "completeness=0.5,standardization=0.5,relation=bad")
    weights = health.dimension_weights()
    assert weights["completeness"] == 0.5
    assert weights["standardization"] == 0.5
    # 非法值不生效，缺失维度回落到代码内默认权重。
    assert weights["relation"] == 0.1
