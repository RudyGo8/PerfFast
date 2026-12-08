"""P5.5 智标工具测试：词项/匹配度、产物结构与只读边界。

不依赖数据库：只测确定性 helper 与产物构建；真实数据链路见 test_ai_p55_integration.py。
"""

from app.modules.perf.ai_tools import metric
from app.modules.perf.index_ai.terms import overlap, terms


def test_terms_split_chinese_bigrams_and_english_words():
    result = terms("采购效率 P2P cycle")
    assert "采购" in result and "效率" in result
    assert "p2p" in result and "cycle" in result


def test_overlap_is_bounded_and_zero_for_unrelated_text():
    assert overlap("采购效率", "采购效率") == 1.0
    assert overlap("采购效率", "库存周转") == 0.0
    partial = overlap("采购效率", "采购成本")
    assert 0 < partial < 1


def test_table_artifact_respects_declared_columns():
    artifact = metric._table(
        [{"code": "S001", "name": "采购效率", "extra": "x"}],
        [("code", "编号"), ("name", "名称")],
        "指标检索结果",
        1,
    )
    assert artifact.type == "table"
    assert artifact.data["rows"] == [{"code": "S001", "name": "采购效率"}]
    assert artifact.data["total_count"] == 1


def test_search_artifact_skips_empty_and_failed_payloads():
    assert metric._search_artifact({"status": "error"}) == []
    assert metric._search_artifact({"status": "ok", "data": {"items": []}}) == []
    artifacts = metric._search_artifact(
        {"status": "ok", "data": {"items": [{"id": 1, "code": "S1", "name": "采购效率", "index_type": "效率", "category": "采购", "score": 80}]}}
    )
    assert [item.type for item in artifacts] == ["table"]


def test_quality_artifact_maps_status_to_severity():
    artifacts = metric._quality_artifact(
        {
            "status": "ok",
            "data": {
                "issues": [
                    {"code": "definition", "label": "定义与公式", "status": "fail", "detail": "缺少定义"},
                    {"code": "dimension", "label": "衡量维度", "status": "warn", "detail": "未填写"},
                ]
            },
        }
    )
    assert [item.type for item in artifacts] == ["checklist"]
    assert [row["severity"] for row in artifacts[0].data["items"]] == ["block", "warn"]


def test_impact_artifact_lists_confirmed_relations_only():
    assert metric._impact_artifact({"status": "ok", "data": {"confirmed": []}}) == []
    artifacts = metric._impact_artifact(
        {
            "status": "ok",
            "data": {
                "confirmed": [
                    {"type": "战略", "count": 2, "relation": "strategy_l2.index_id 直接引用"},
                ]
            },
        }
    )
    assert artifacts[0].data["rows"][0]["type"] == "战略"


def test_metric_tools_are_read_only_and_registered():
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY

    metric.register_metric_tools()
    names = [
        "perf_metric_search",
        "perf_metric_duplicates",
        "perf_metric_recommend",
        "perf_metric_quality",
        "perf_metric_impact",
    ]
    for name in names:
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read", name
        assert spec.requires_approval is False, name
        assert spec.required_permissions == frozenset({"module_perf:index:query"}), name


def test_register_metric_tools_is_idempotent():
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY

    metric.register_metric_tools()
    metric.register_metric_tools()
    assert TOOL_REGISTRY.get("perf_metric_search") is not None
