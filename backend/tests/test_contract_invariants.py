"""经营合约纯逻辑不变式（不碰数据库，默认测试集可直接运行）。"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.perf.contract.contract_schema import ContractSignedOutSchema
from app.modules.perf.contract.contract_service import ContractService, _excess_score
from app.modules.perf.contract.model import ContractTargetModel


def _target(index_name: str | None, annual_target: str | None) -> ContractTargetModel:
    return ContractTargetModel(index_name=index_name, annual_target=annual_target)


def test_weight_total_requires_complete_and_exact() -> None:
    ContractService._check_weight_total([Decimal("60"), Decimal("40")], require_complete=True)
    ContractService._check_weight_total([Decimal("60"), None], require_complete=False)
    ContractService._check_weight_total([None, None], require_complete=False)

    with pytest.raises(CustomException):
        ContractService._check_weight_total([Decimal("60"), None], require_complete=True)
    with pytest.raises(CustomException) as over:
        ContractService._check_weight_total([Decimal("60"), Decimal("45")], require_complete=True)
    assert "100" in over.value.msg
    # 容差内（99.995）视为 100
    ContractService._check_weight_total([Decimal("59.995"), Decimal("40")], require_complete=True)


def test_submit_requires_target_value() -> None:
    ContractService._check_targets_ready([_target("指标A", "100%")])
    for empty in ("", "—", "-", None):
        with pytest.raises(CustomException) as exc:
            ContractService._check_targets_ready([_target("指标A", empty)])
        assert exc.value.code == RET.PARAMERR.code and "年度目标值" in exc.value.msg
    with pytest.raises(CustomException) as missing_name:
        ContractService._check_targets_ready([_target("  ", "100%")])
    assert "指标名称" in missing_name.value.msg


def test_section_submit_requires_target_value_only() -> None:
    """段位提交只校验本段目标值：权重由乙方统筹，财务可以先交。"""
    finance = _target("财务指标A", "1.8 亿元")
    finance.index_type = "财务指标"
    finance.weight = None
    ContractService._check_section_ready([finance], "finance")

    finance.annual_target = "—"
    with pytest.raises(CustomException) as empty:
        ContractService._check_section_ready([finance], "finance")
    assert empty.value.code == RET.PARAMERR.code and "目标值" in empty.value.msg

    # 本期没有该段指标时不允许提交，避免把空段点成「已完成」
    with pytest.raises(CustomException) as missing:
        ContractService._check_section_ready([finance], "hrbp")
    assert "团队管理指标" in missing.value.msg


def test_excess_score_formula() -> None:
    assert _excess_score(Decimal("10"), Decimal("130")) == Decimal("3.00")
    assert _excess_score(Decimal("5"), Decimal("100")) == Decimal("0.00")
    assert _excess_score(None, Decimal("120")) is None


def test_signed_snapshot_payload_round_trip() -> None:
    """冻结快照与读取契约同构：直接由快照 JSON 还原出参模型。"""
    payload = {
        "contract_id": 1,
        "contract_uuid": "c-uuid",
        "period_id": 3,
        "period_code": "26H2",
        "dept_id": 13,
        "dept_name": "品牌管理中心",
        "dept_type": "经营体",
        "owner_name": "王鑫",
        "party_a_id": 4,
        "party_a_name": "李准",
        "party_b_id": 27,
        "party_b_name": "王鑫",
        "signed_time": "2026-12-05 10:00:00",
        "frozen_time": "2026-12-05 10:00:00",
        "version_no": 1,
        "targets": [
            {
                "id": 9,
                "uuid": "t-uuid",
                "seq": 1,
                "source": "manual",
                "index_name": "指标A",
                "index_type": "业务指标",
                "weight": "100",
                "cap_score": "100",
                "excess_score": "0.00",
                "review_opinion": "初审：口径已确认",
            }
        ],
    }
    out = ContractSignedOutSchema.model_validate(payload)
    assert out.version_no == 1
    assert out.targets[0].uuid == "t-uuid" and out.targets[0].id == 9
    assert out.targets[0].weight == "100"
    assert out.targets[0].review_opinion == "初审：口径已确认"


def test_contract_chain_template_is_the_confirmed_chain() -> None:
    """审批链按 docs/flows/2.1.2：EMT → 运营 → 运营提交COO → COO；COO 驳回退回运营提交。"""
    from app.modules.perf.approval.workflow_schema import WorkflowHandlerRuleSchema
    from app.modules.perf.contract.workflow import (
        contract_chain_issues,
        contract_workflow_document,
    )

    document = contract_workflow_document()
    assert contract_chain_issues(document) == []
    assert [node.key for node in document.nodes] == [
        "start",
        "emt_review",
        "ops_review",
        "coo_submit",
        "coo_review",
        "end",
    ]
    reject_targets = {node.key: node.reject_to for node in document.nodes if node.type == "APPROVAL"}
    assert reject_targets == {
        "emt_review": "start",
        "ops_review": "start",
        "coo_submit": "start",
        "coo_review": "coo_submit",
    }

    tampered = document.model_copy(
        update={"nodes": [node.model_copy(update={"handler": WorkflowHandlerRuleSchema(mode="ROLE", role_codes=["coo"])}) if node.key == "emt_review" else node for node in document.nodes]}
    )
    issues = contract_chain_issues(tampered)
    assert issues and "处理人" in issues[0]

    without_coo = document.model_copy(update={"nodes": [node for node in document.nodes if node.key != "coo_review"]})
    issues = contract_chain_issues(without_coo)
    assert issues
