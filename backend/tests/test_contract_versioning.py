"""经营合约版本差异口径（纯函数，不依赖数据库）。

对齐 Frappe `Version` 的 changed/row_changed 与 OpenMetadata `changeDescription`：
- 首个版本没有前序版本，差异为空；
- 头部合计（指标数/权重/赋分上限/团队管理权重）按快照目标行现算；
- 目标行以 `uuid` 为稳定键，缺 uuid 时退化到主键/序号。
"""

from app.modules.perf.contract.contract_service import ContractService


def _snapshot(*targets: dict) -> dict:
    return {"version_no": 1, "dept_name": "室内BU", "period_code": "26H2", "targets": list(targets)}


def _target(uuid: str, seq: int, name: str, weight: str, cap: str = "100", index_type: str = "业务指标") -> dict:
    return {
        "uuid": uuid,
        "id": seq,
        "seq": seq,
        "index_name": name,
        "index_type": index_type,
        "weight": weight,
        "cap_score": cap,
    }


def test_diff_builder_returns_structured_payload() -> None:
    diff = ContractService._version_diff({}, _snapshot())
    assert diff["previousVersion"] is None
    assert diff["targetsAdded"] == [] and diff["targetsUpdated"] == []


def test_target_added_removed_and_updated_are_classified() -> None:
    previous = _snapshot(
        _target("u1", 1, "指标A", "50"),
        _target("u2", 2, "指标B", "50"),
    )
    current = _snapshot(
        _target("u1", 1, "指标A", "60", cap="110"),
        _target("u3", 2, "指标C", "40"),
    )
    diff = ContractService._version_diff(previous, current)
    assert [item["uuid"] for item in diff["targetsAdded"]] == ["u3"]
    assert [item["uuid"] for item in diff["targetsRemoved"]] == ["u2"]
    updated = {item["uuid"]: {change["name"]: change for change in item["changes"]} for item in diff["targetsUpdated"]}
    assert updated["u1"]["weight"] == {"name": "weight", "oldValue": "50", "newValue": "60"}
    assert updated["u1"]["cap_score"] == {"name": "cap_score", "oldValue": "100", "newValue": "110"}
    assert diff["previousVersion"] == 1


def test_header_totals_are_computed_from_targets() -> None:
    previous = _snapshot(_target("u1", 1, "指标A", "60"), _target("u2", 2, "团队", "10", index_type="团队管理指标"))
    current = _snapshot(_target("u1", 1, "指标A", "80"), _target("u2", 2, "团队", "20", index_type="团队管理指标"))
    diff = ContractService._version_diff(previous, current)
    fields = {item["name"]: item for item in diff["fieldsUpdated"]}
    assert fields["weight_total"]["oldValue"] == "70"
    assert fields["weight_total"]["newValue"] == "100"
    assert fields["team_weight_total"]["oldValue"] == "10"
    assert fields["team_weight_total"]["newValue"] == "20"


def test_target_key_falls_back_to_id_when_uuid_missing() -> None:
    previous = _snapshot({"id": 7, "seq": 1, "index_name": "历史指标", "weight": "50"})
    current = _snapshot({"id": 7, "seq": 1, "index_name": "历史指标", "weight": "60"})
    diff = ContractService._version_diff(previous, current)
    assert diff["targetsAdded"] == [] and diff["targetsRemoved"] == []
    assert diff["targetsUpdated"][0]["id"] == 7
