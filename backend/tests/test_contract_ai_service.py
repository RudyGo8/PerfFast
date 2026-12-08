"""P7 合约 AI 纯函数测试：内容哈希、结构/权重统计与简报重点核查。"""

from decimal import Decimal
from types import SimpleNamespace

from app.modules.perf.contract_ai.rules import RULE_VERSION
from app.modules.perf.contract_ai.schema import ContractAiTargetIn
from app.modules.perf.contract_ai.service import ContractAiService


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
