"""P8 智评工具与产物测试：只读声明、Agent 归属、Artifact 与路由。"""

from app.modules.ai.harness.agents import AGENT_REGISTRY
from app.modules.ai.harness.evidence import EXTRACTORS
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY
from app.modules.perf.ai_tools import evaluation as evaluation_tools
from app.modules.perf.ai_tools import register_perf_tools

EVALUATION_TOOLS = {
    "perf_evaluation_context",
    "perf_evaluation_evidence",
    "perf_evaluation_self_draft",
    "perf_evaluation_review",
    "perf_evaluation_diff",
    "perf_evaluation_brief",
}


def _payload(data: dict) -> dict:
    return {"status": "ok", "data": data, "facts": [], "warnings": []}


def test_evaluation_tools_are_registered_read_only_with_review_permission():
    register_perf_tools()
    for name in EVALUATION_TOOLS:
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read"
        assert spec.required_permissions == frozenset({"module_perf:review:query"})
        assert name in EXTRACTORS


def test_evaluation_agent_owns_new_tools_and_skill():
    register_perf_tools()
    agent = AGENT_REGISTRY.get("evaluation")
    assert agent is not None
    assert EVALUATION_TOOLS.issubset(agent.tools)
    assert {"performance-review", "evaluation-governance"}.issubset(agent.skills)


def test_review_artifact_builds_checklist_and_table():
    artifacts = evaluation_tools._review_artifact(
        _payload(
            {
                "rules": [
                    {"code": "eval-completion", "name": "完成情况说明", "status": "fail", "blocking": True, "facts": ["缺少说明"], "object": "指标A"},
                    {"code": "eval-evidence", "name": "数据证据覆盖", "status": "warn", "blocking": False, "facts": ["无证据"], "object": "指标A"},
                ]
            }
        )
    )
    assert [artifact.type for artifact in artifacts] == ["checklist", "table"]
    assert [item["severity"] for item in artifacts[0].data["items"]] == ["block", "warn"]
    assert artifacts[1].data["total_count"] == 2


def test_evidence_artifact_contains_match_and_quality():
    artifacts = evaluation_tools._evidence_artifact(
        _payload(
            {
                "rows": [
                    {"index_name": "研发交付率", "match_status": "confirmed", "evidence": [{"demand_id": 7}], "missing_fields": []},
                ],
                "quality": [
                    {"code": "data-source-untraceable", "name": "数据来源不可追溯", "status": "warn", "facts": ["无来源"]},
                ],
            }
        )
    )
    assert [artifact.type for artifact in artifacts] == ["table", "checklist"]
    assert artifacts[0].data["rows"][0]["match_status"] == "confirmed"
    assert artifacts[1].data["items"][0]["severity"] == "warn"


def test_draft_artifact_lists_proposed_fields():
    artifacts = evaluation_tools._draft_artifact(
        _payload(
            {
                "items": [
                    {
                        "index_name": "研发交付率",
                        "actual_value": "90%",
                        "achievement_rate": "94.74",
                        "proposed_description": "实际完成值：90%；目标值：95%",
                        "missing": [],
                    }
                ]
            }
        )
    )
    assert len(artifacts) == 1
    assert artifacts[0].type == "table"
    assert artifacts[0].data["rows"][0]["achievement_rate"] == "94.74"


def test_diff_and_brief_artifacts_handle_empty_data():
    assert evaluation_tools._diff_artifact(_payload({"items": []})) == []
    assert evaluation_tools._brief_artifact(_payload({}))[0].type == "brief"


def test_evaluation_ai_routes_are_registered(test_client):
    paths = test_client.app.openapi()["paths"]
    for path in (
        "/perf/evaluation/ai/context",
        "/perf/evaluation/ai/evidence",
        "/perf/evaluation/ai/self-draft",
        "/perf/evaluation/ai/self-draft/batch",
        "/perf/evaluation/ai/review",
        "/perf/evaluation/ai/diff",
        "/perf/evaluation/ai/brief",
    ):
        assert path in paths, path
