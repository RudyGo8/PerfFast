"""P9 智析/智数工具：只读声明、权限、Agent 归属与 Artifact 契约。"""

from __future__ import annotations

from app.modules.ai.harness.agents import AGENT_REGISTRY
from app.modules.ai.harness.evidence import EXTRACTORS
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY
from app.modules.perf.ai_tools import analytics as analytics_tools
from app.modules.perf.ai_tools import register_perf_tools

ANALYTICS_TOOLS = {
    "perf_analytics_overview": frozenset({"module_perf:review:query"}),
    "perf_analytics_trend": frozenset({"module_perf:review:query"}),
    "perf_analytics_contribution": frozenset({"module_perf:review:query"}),
    "perf_analytics_risks": frozenset({"module_perf:review:query"}),
    "perf_analytics_report": frozenset({"module_perf:review:query"}),
}
DATA_TOOLS = {
    "perf_data_quality": frozenset({"module_perf:data_quality:query"}),
    "perf_data_coverage": frozenset({"module_perf:data_quality:query"}),
    "perf_data_demand_suggest": frozenset({"module_perf:demand:query"}),
    "perf_data_definition": frozenset({"module_perf:index:query"}),
}


def _payload(data: dict) -> dict:
    return {"status": "ok", "data": data, "facts": [], "warnings": []}


def test_analytics_tools_registered_read_only_with_permissions():
    register_perf_tools()
    for name, permissions in ANALYTICS_TOOLS.items():
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read"
        assert spec.required_permissions == permissions
        assert spec.any_permissions == frozenset()
        assert name in EXTRACTORS
    for name, permissions in DATA_TOOLS.items():
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read"
        assert spec.required_permissions == permissions
        assert name in EXTRACTORS


def test_query_tool_uses_any_permission_and_service_side_topic_check():
    register_perf_tools()
    spec = TOOL_REGISTRY.get("perf_data_query")
    assert spec is not None
    assert spec.side_effect == "read"
    assert spec.required_permissions == frozenset()
    assert spec.any_permissions == frozenset(
        {
            "module_perf:review:query",
            "module_perf:demand:query",
            "module_perf:index:query",
            "module_perf:data_quality:query",
        }
    )


def test_agents_own_new_tools_and_skills():
    register_perf_tools()
    analytics = AGENT_REGISTRY.get("analytics")
    assert analytics is not None
    assert set(ANALYTICS_TOOLS).issubset(analytics.tools)
    assert analytics.skills == frozenset({"strategy-analysis", "performance-analysis"})
    data = AGENT_REGISTRY.get("data")
    assert data is not None
    assert set(DATA_TOOLS).issubset(data.tools)
    assert "perf_data_query" in data.tools
    assert "data-governance" in data.skills


def test_tool_ownership_is_exclusive():
    register_perf_tools()
    owners: dict[str, str] = {}
    for name, spec in AGENT_REGISTRY.all().items():
        for tool in spec.tools:
            assert tool not in owners, f"{tool} 同时属于 {owners[tool]} 与 {name}"
            owners[tool] = name
    assert owners["perf_analytics_overview"] == "analytics"
    assert owners["perf_data_quality"] == "data"


def test_overview_artifact_builds_cards_chart_and_gaps():
    artifacts = analytics_tools._overview_artifact(
        _payload(
            {
                "counts": {"effective": 3, "pending": 1},
                "scores": {"comprehensive": {"average": "85.25"}},
                "achievement": {"achievement_rate": "66.67"},
                "score_distribution": [
                    {"name": "80-90", "count": 2},
                    {"name": "90-100", "count": 1},
                ],
                "gaps": [{"code": "evidence_missing", "name": "缺少数据证据指标", "count": 2, "detail": "无证据"}],
            }
        )
    )
    assert [artifact.type for artifact in artifacts] == ["metric_cards", "bar_chart", "checklist"]
    assert artifacts[0].data["items"][0]["value"] == "3"
    assert artifacts[1].data["categories"] == ["80-90", "90-100"]
    assert artifacts[2].data["items"][0]["severity"] == "warn"


def test_trend_artifact_requires_two_points():
    payload = _payload({"series": [{"points": [
        {"period_code": "26H1", "comprehensive_score": "85.00"},
        {"period_code": "26H2", "comprehensive_score": None},
    ]}]})
    assert analytics_tools._trend_artifact(payload) == []
    payload = _payload({"series": [{"points": [
        {"period_code": "25H2", "comprehensive_score": "85.00"},
        {"period_code": "26H1", "comprehensive_score": "88.50"},
    ]}]})
    artifacts = analytics_tools._trend_artifact(payload)
    assert artifacts[0].type == "line_chart"
    assert artifacts[0].data["series"][0]["values"] == [85.0, 88.5]


def test_risk_and_report_artifacts_use_verified_payloads():
    risk = analytics_tools._risk_artifact(
        _payload(
            {
                "results": [
                    {"code": "perf-target-miss", "name": "指标数值未达目标", "status": "warn", "facts": ["2 项低于目标"]},
                    {"code": "perf-result-present", "name": "存在已生效绩效结果", "status": "pass", "facts": []},
                ]
            }
        )
    )
    assert [artifact.type for artifact in risk] == ["checklist"]
    assert risk[0].data["items"] == [
        {"code": "perf-target-miss", "severity": "warn", "message": "指标数值未达目标：2 项低于目标", "evidence_ids": []}
    ]

    report = analytics_tools._report_artifact(
        _payload(
            {
                "title": "组织绩效汇总报告",
                "sections": [{"title": "核心结论", "content": "已生效 2 个部门。", "items": []}],
                "charts": [{"title": "综合得分分布", "chart_type": "bar", "categories": ["80-90"], "series": [{"name": "部门数", "data": ["2"]}]}],
                "tables": [
                    {
                        "title": "部门得分对比",
                        "columns": [{"key": "dept_name", "label": "部门"}, {"key": "final_score", "label": "最终分"}],
                        "rows": [{"dept_name": "研发部", "final_score": "1.0500"}],
                    }
                ],
            }
        )
    )
    assert [artifact.type for artifact in report] == ["brief", "bar_chart", "table"]
    assert report[0].title == "组织绩效汇总报告"
    assert report[2].data["rows"][0]["dept_name"] == "研发部"


def test_quality_coverage_demand_and_query_artifacts():
    quality = analytics_tools._quality_artifact(
        _payload(
            {
                "dimensions": [{"code": "completeness", "name": "完整性", "status": "warn", "findings": 2}],
                "findings": [{"code": "data-evidence-missing", "name": "数据证据缺失", "severity": "medium", "detail": "无证据"}],
            }
        )
    )
    assert [artifact.type for artifact in quality] == ["table", "checklist"]
    assert quality[1].data["items"][0]["severity"] == "warn"

    coverage = analytics_tools._coverage_artifact(
        _payload({"rows": [{"dept_name": "财务部", "index_name": "预算执行率", "demand_status": "none", "match_method": "none"}]})
    )
    assert coverage[0].type == "table"
    assert coverage[0].data["total_count"] == 1

    demand = analytics_tools._demand_artifact(
        _payload(
            {
                "drafts": [{"index_name": "预算执行率", "provider_dept_name": "", "requires_manual_selection": True, "demand_content": "提供实际值"}],
                "reminders": [{"demand_id": 2, "demand_content": "市场占有率", "status": "updating", "kind": "overdue"}],
            }
        )
    )
    assert [artifact.type for artifact in demand] == ["table", "checklist"]
    assert demand[1].data["items"][0]["severity"] == "block"

    query = analytics_tools._query_artifact(
        _payload(
            {
                "columns": [{"key": "部门", "label": "部门"}, {"key": "综合得分", "label": "综合得分"}],
                "rows": [{"部门": "研发部", "综合得分": "88.50"}],
            }
        )
    )
    assert query[0].type == "table"
    assert query[0].data["columns"][0]["key"] == "部门"

    definition = analytics_tools._definition_artifact(
        _payload(
            {
                "selected": {"name": "研发交付率"},
                "definition": "实际交付数/计划交付数×100%",
                "source_dept_name": "市场部",
                "scoring_rule": {"contract_weight": "70"},
                "policy_note": "制度原文需知识库检索",
            }
        )
    )
    assert definition[0].type == "brief"
    assert definition[0].data["sections"][0]["title"] == "指标定义"
