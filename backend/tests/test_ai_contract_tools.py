"""P7 智约工具与产物测试：只读声明、Agent 归属、Artifact 与证据提取器。"""

from app.modules.ai.harness.agents import AGENT_REGISTRY
from app.modules.ai.harness.evidence import EXTRACTORS
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY
from app.modules.perf.ai_tools import contract as contract_tools
from app.modules.perf.ai_tools import register_perf_tools

CONTRACT_TOOLS = {
    "perf_contract_context",
    "perf_contract_review",
    "perf_contract_brief",
    "perf_contract_compare",
}


def _payload(data: dict) -> dict:
    return {"status": "ok", "data": data, "facts": [], "warnings": []}


def test_contract_tools_are_registered_read_only_with_contract_permission():
    register_perf_tools()
    for name in CONTRACT_TOOLS:
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read"
        assert spec.required_permissions == frozenset({"module_perf:contract:query"})
        assert name in EXTRACTORS


def test_contract_agent_owns_new_tools_and_skill():
    register_perf_tools()
    agent = AGENT_REGISTRY.get("contract")
    assert agent is not None
    assert CONTRACT_TOOLS.issubset(agent.tools)
    assert {"contract-analysis", "contract-governance"}.issubset(agent.skills)


def test_review_artifact_builds_checklist_and_table():
    artifacts = contract_tools._review_artifact(
        _payload(
            {
                "rule_version": "contract-review/v1",
                "rules": [
                    {
                        "code": "weight-total",
                        "name": "权重合计",
                        "status": "fail",
                        "blocking": True,
                        "facts": ["指标权重合计必须等于 100"],
                        "object": "合约",
                    },
                    {
                        "code": "duplicate-name",
                        "name": "重复指标",
                        "status": "warn",
                        "blocking": False,
                        "facts": ["同名 2 行"],
                        "object": "指标A",
                    },
                ],
            }
        )
    )
    assert [artifact.type for artifact in artifacts] == ["checklist", "table"]
    severities = [item["severity"] for item in artifacts[0].data["items"]]
    assert severities == ["block", "warn"]
    assert artifacts[1].data["total_count"] == 2


def test_brief_artifact_contains_sections_and_key_checks():
    artifacts = contract_tools._brief_artifact(
        _payload(
            {
                "basic_info": {"dept_name": "AI创新中心", "period_code": "26H1", "approval_status": "pending_review", "version_no": 0},
                "structure": {"count": 2, "by_type": [{"key": "业务指标", "count": 2}]},
                "weights": {"total": "100", "team_total": "0"},
                "strategy": {"available": 3, "linked": 1},
                "review": {"summary": {"status": "warn"}},
                "key_checks": ["有 1 项提示需人工判断"],
            }
        )
    )
    assert len(artifacts) == 1 and artifacts[0].type == "brief"
    sections = artifacts[0].data["sections"]
    assert [section["title"] for section in sections] == ["合约信息", "指标结构", "权重结构", "战略承接", "审查结论", "重点核查"]
    assert "AI创新中心" in sections[0]["content"]


def test_compare_artifact_lists_added_removed_changed():
    artifacts = contract_tools._compare_artifact(
        _payload(
            {
                "history_compare": {
                    "available": True,
                    "period_code": "25H2",
                    "added": ["新指标"],
                    "removed": ["旧指标"],
                    "changed": [{"index_name": "指标A", "weight": {"from": "10", "to": "20"}, "target": {"from": "90", "to": "95"}}],
                }
            }
        )
    )
    assert len(artifacts) == 1
    rows = artifacts[0].data["rows"]
    assert {row["change"] for row in rows} == {"新增", "移除", "变更"}
    assert artifacts[0].data["total_count"] == 3


def test_context_artifact_handles_empty_targets():
    assert contract_tools._context_artifact(_payload({"current_targets": []})) == []


def test_contract_ai_routes_are_registered(test_client):
    paths = test_client.app.openapi()["paths"]
    for path in (
        "/perf/contract/ai/context",
        "/perf/contract/ai/recommend",
        "/perf/contract/ai/analyze",
        "/perf/contract/ai/review",
        "/perf/contract/ai/brief",
        "/perf/contract/ai/documents",
    ):
        assert path in paths, path
