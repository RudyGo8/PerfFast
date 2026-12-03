"""P2.1 公共工作流协议：定义校验与最新版 PDF 三类流程的可表达性。

覆盖：
1. 合约目标制定（填写 → 初审/EMT/COO/CEO → 甲乙方签署）；
2. 指标新增（提出人 → 分管 EMT → 总裁办，任一通过）与指标变更（运营 → EMT → COO）；
3. 考核流程（自评填写 → EMT 校准 → COO 校准 → CEO 确认）；
4. 结构化条件、并行/汇聚协议、驳回目标、SERVICE 注册校验与越权/歧义拒绝。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.perf.approval.workflow_schema import (
    WorkflowDefinitionDocument,
    WorkflowValidationResultSchema,
)
from app.modules.perf.approval.workflow_validation import validate_definition


def node(key: str, node_type: str, name: str, **kwargs) -> dict:
    return {"key": key, "type": node_type, "name": name, **kwargs}


def edge(key: str, source: str, target: str, **kwargs) -> dict:
    return {"key": key, "source": source, "target": target, **kwargs}


def flow(nodes: list[dict], edges: list[dict], **kwargs) -> WorkflowDefinitionDocument:
    return WorkflowDefinitionDocument.model_validate({"nodes": nodes, "edges": edges, **kwargs})


def contract_flow() -> WorkflowDefinitionDocument:
    """最新版 PDF：目标制定四轮线性审批 + 甲乙方签署。"""
    nodes = [
        node("start", "START", "开始"),
        node(
            "fill",
            "FILL",
            "目标填写",
            handler={"mode": "SUBMITTER"},
            operations=["edit", "submit"],
            fields=["weight", "scoreCeiling"],
        ),
        node(
            "ops_review",
            "APPROVAL",
            "总裁办初审",
            handler={"mode": "ROLE", "role_codes": ["president_office_ops"]},
            approve_mode="ANY",
            reject_to="fill",
            operations=["approve", "reject"],
            fields=["weight", "scoreCeiling"],
        ),
        node(
            "emt_review",
            "APPROVAL",
            "分管EMT审批",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
            approve_mode="ANY",
            reject_to="fill",
            operations=["approve", "reject"],
        ),
        node(
            "coo_review",
            "APPROVAL",
            "COO审批",
            handler={"mode": "ROLE", "role_codes": ["coo"]},
            approve_mode="SINGLE",
            reject_to="fill",
            operations=["approve", "reject"],
        ),
        node(
            "ceo_review",
            "APPROVAL",
            "CEO审批",
            handler={"mode": "ROLE", "role_codes": ["ceo"]},
            approve_mode="SINGLE",
            reject_to="fill",
            operations=["approve", "reject"],
        ),
        node(
            "sign_b",
            "SIGN",
            "乙方签约",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
            approve_mode="SINGLE",
            reject_to="fill",
            operations=["sign", "reject"],
            config={"sign_party": "party_b"},
        ),
        node(
            "sign_a",
            "SIGN",
            "甲方签约",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["contract_party_a"]},
            approve_mode="SINGLE",
            operations=["sign", "reject"],
            config={"sign_party": "party_a"},
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "fill"),
        edge("e2", "fill", "ops_review"),
        edge("e3", "ops_review", "emt_review"),
        edge("e4", "emt_review", "coo_review"),
        edge("e5", "coo_review", "ceo_review"),
        edge("e6", "ceo_review", "sign_b"),
        edge("e7", "sign_b", "sign_a"),
        edge("e8", "sign_a", "end"),
    ]
    return flow(nodes, edges, settings={"resubmit_policy": "allow", "max_rounds": 10})


def index_add_flow() -> WorkflowDefinitionDocument:
    """最新版 PDF：提出人 → 分管 EMT → 总裁办（klk/glw 并行，任一通过即可）。"""
    nodes = [
        node("start", "START", "开始"),
        node("apply", "FILL", "指标申请", handler={"mode": "SUBMITTER"}, operations=["edit", "submit"]),
        node(
            "emt",
            "APPROVAL",
            "分管EMT审批",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
            approve_mode="ANY",
            reject_to="apply",
            operations=["approve", "reject"],
        ),
        node(
            "ops",
            "APPROVAL",
            "总裁办审批",
            handler={"mode": "ROLE", "role_codes": ["president_office_ops"]},
            approve_mode="ANY",
            reject_to="apply",
            operations=["approve", "reject"],
        ),
        node("end", "END", "入库"),
    ]
    edges = [
        edge("e1", "start", "apply"),
        edge("e2", "apply", "emt"),
        edge("e3", "emt", "ops"),
        edge("e4", "ops", "end"),
    ]
    return flow(nodes, edges)


def index_change_flow() -> WorkflowDefinitionDocument:
    """最新版 PDF：指标变更三轮 运营 → 分管 EMT → COO。"""
    nodes = [
        node("start", "START", "开始"),
        node("apply", "FILL", "变更申请", handler={"mode": "SUBMITTER"}, operations=["edit", "submit"]),
        node(
            "ops",
            "APPROVAL",
            "总裁办运营审批",
            handler={"mode": "ROLE", "role_codes": ["president_office_ops"]},
            approve_mode="SINGLE",
            reject_to="apply",
            operations=["approve", "reject"],
        ),
        node(
            "emt",
            "APPROVAL",
            "分管EMT审批",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
            approve_mode="ANY",
            reject_to="apply",
            operations=["approve", "reject"],
        ),
        node(
            "coo",
            "APPROVAL",
            "COO审批",
            handler={"mode": "ROLE", "role_codes": ["coo"]},
            approve_mode="SINGLE",
            reject_to="apply",
            operations=["approve", "reject"],
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "apply"),
        edge("e2", "apply", "ops"),
        edge("e3", "ops", "emt"),
        edge("e4", "emt", "coo"),
        edge("e5", "coo", "end"),
    ]
    return flow(nodes, edges)


def review_flow() -> WorkflowDefinitionDocument:
    """考核流程：自评填写 → EMT 校准 → COO 校准 → CEO 确认。"""
    nodes = [
        node("start", "START", "开始"),
        node(
            "self_eval",
            "FILL",
            "指标自评",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
            operations=["edit", "submit"],
        ),
        node(
            "emt_calibrate",
            "APPROVAL",
            "EMT校准",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
            approve_mode="ANY",
            reject_to="self_eval",
            operations=["approve", "reject"],
        ),
        node(
            "coo_calibrate",
            "APPROVAL",
            "COO校准",
            handler={"mode": "ROLE", "role_codes": ["coo"]},
            approve_mode="SINGLE",
            reject_to="self_eval",
            operations=["approve", "reject"],
        ),
        node(
            "ceo_confirm",
            "CONFIRM",
            "CEO确认",
            handler={"mode": "ROLE", "role_codes": ["ceo"]},
            reject_to="self_eval",
            operations=["confirm", "reject"],
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "self_eval"),
        edge("e2", "self_eval", "emt_calibrate"),
        edge("e3", "emt_calibrate", "coo_calibrate"),
        edge("e4", "coo_calibrate", "ceo_confirm"),
        edge("e5", "ceo_confirm", "end"),
    ]
    return flow(nodes, edges)


def assert_publishable(document: WorkflowDefinitionDocument, registered: tuple[str, ...] = ()) -> None:
    result = validate_definition(document, registered_services=registered)
    assert result.publishable, [issue.model_dump() for issue in result.issues]


@pytest.mark.parametrize(
    "builder",
    [contract_flow, index_add_flow, index_change_flow, review_flow],
)
def test_latest_pdf_flows_are_publishable(builder) -> None:
    """协议必须能表达最新版 PDF 的指标、合约编制与考核流程。"""
    assert_publishable(builder())


def test_contract_flow_keeps_any_and_all_modes() -> None:
    """或签/会签是结构化字段，不依赖代码。"""
    document = contract_flow()
    modes = {node.key: node.approve_mode for node in document.nodes}
    assert modes["ops_review"] == "ANY"
    assert modes["ceo_review"] == "SINGLE"
    assert modes["sign_b"] == "SINGLE"


def test_condition_flow_uses_declared_variable() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("fill", "FILL", "填写", handler={"mode": "SUBMITTER"}, operations=["edit", "submit"]),
        node("branch", "CONDITION", "金额判断"),
        node(
            "ceo",
            "APPROVAL",
            "CEO审批",
            handler={"mode": "ROLE", "role_codes": ["ceo"]},
            approve_mode="ANY",
            reject_to="fill",
            operations=["approve", "reject"],
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "fill"),
        edge("e2", "fill", "branch"),
        edge(
            "e3",
            "branch",
            "ceo",
            condition={"logic": "all", "conditions": [{"field": "vars.amount", "op": "gt", "value": 100000}]},
        ),
        edge("e4", "branch", "end", is_default=True),
        edge("e5", "ceo", "end"),
    ]
    document = flow(nodes, edges, variables=[{"name": "amount", "type": "number"}])
    assert_publishable(document)


def test_parallel_join_protocol() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("split", "PARALLEL", "并行"),
        node(
            "a",
            "APPROVAL",
            "A审批",
            handler={"mode": "ROLE", "role_codes": ["emt"]},
            approve_mode="ANY",
            operations=["approve", "reject"],
        ),
        node(
            "b",
            "APPROVAL",
            "B审批",
            handler={"mode": "ROLE", "role_codes": ["coo"]},
            approve_mode="ANY",
            operations=["approve", "reject"],
        ),
        node("join", "JOIN", "汇聚"),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "split"),
        edge("e2", "split", "a"),
        edge("e3", "split", "b"),
        edge("e4", "a", "join"),
        edge("e5", "b", "join"),
        edge("e6", "join", "end"),
    ]
    assert_publishable(flow(nodes, edges))


def test_invalid_definitions_report_structural_errors() -> None:
    duplicate = flow(
        [node("start", "START", "开始"), node("start", "END", "重复")],
        [edge("e1", "start", "start")],
    )
    result = validate_definition(duplicate)
    assert {issue.code for issue in result.errors} >= {"NODE_DUPLICATE", "EDGE_SELF_LOOP"}

    missing_start = flow([node("end", "END", "结束")], [])
    assert "START_COUNT" in {issue.code for issue in validate_definition(missing_start).errors}

    unreachable = flow(
        [node("start", "START", "开始"), node("end", "END", "结束"), node("orphan", "END", "孤立")],
        [edge("e1", "start", "end")],
    )
    result = validate_definition(unreachable)
    assert "UNREACHABLE_NODE" in {issue.code for issue in result.errors}
    assert "END_INCOMING" in {issue.code for issue in result.errors}


def test_cycle_is_rejected_even_if_linear_types_are_used() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("a", "APPROVAL", "A", handler={"mode": "ROLE", "role_codes": ["emt"]}, approve_mode="ANY",
             operations=["approve", "reject"]),
        node("b", "APPROVAL", "B", handler={"mode": "ROLE", "role_codes": ["coo"]}, approve_mode="ANY",
             operations=["approve", "reject"]),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "a"),
        edge("e2", "a", "b"),
        edge("e3", "b", "a"),
        edge("e4", "b", "end"),
    ]
    result = validate_definition(flow(nodes, edges))
    assert "GRAPH_CYCLE" in {issue.code for issue in result.errors}


def test_condition_rules_are_structured_and_safe() -> None:
    with pytest.raises(ValidationError):
        flow(
            [node("start", "START", "开始")],
            [edge("e1", "start", "start", condition={"logic": "all", "conditions": [
                {"field": "vars.amount; __import__('os')", "op": "eq", "value": 1}
            ]})],
        )


def test_unregistered_service_blocks_publish_until_registered() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("service", "SERVICE", "落库", config={"service": "index.apply"}),
        node("end", "END", "结束"),
    ]
    edges = [edge("e1", "start", "service"), edge("e2", "service", "end")]
    document = flow(nodes, edges)
    assert "UNREGISTERED_SERVICE" in {issue.code for issue in validate_definition(document).warnings}
    assert_publishable(document, registered=("index.apply",))


def test_reject_target_must_be_upstream() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("a", "APPROVAL", "A", handler={"mode": "ROLE", "role_codes": ["emt"]}, approve_mode="ANY",
             reject_to="c", operations=["approve", "reject"]),
        node("b", "APPROVAL", "B", handler={"mode": "ROLE", "role_codes": ["coo"]}, approve_mode="ANY",
             operations=["approve", "reject"]),
        node("c", "END", "结束"),
    ]
    edges = [edge("e1", "start", "a"), edge("e2", "a", "b"), edge("e3", "b", "c")]
    result = validate_definition(flow(nodes, edges))
    assert "REJECT_TARGET_NOT_UPSTREAM" in {issue.code for issue in result.errors}


def test_unknown_role_and_relation_are_errors() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("a", "APPROVAL", "A", handler={"mode": "ROLE", "role_codes": ["not_a_role"]},
             approve_mode="ANY", operations=["approve", "reject"]),
        node("b", "APPROVAL", "B", handler={"mode": "RELATION", "relation": "not_a_relation"},
             approve_mode="ANY", operations=["approve", "reject"]),
        node("c", "APPROVAL", "C", handler={"mode": "PERIOD_ROLE", "role_codes": ["coo"]},
             approve_mode="ANY", operations=["approve", "reject"]),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "a"), edge("e2", "a", "b"), edge("e3", "b", "c"), edge("e4", "c", "end"),
    ]
    result = validate_definition(flow(nodes, edges))
    codes = {issue.code for issue in result.issues}
    assert "ROLE_UNKNOWN" in codes
    assert "RELATION_UNKNOWN" in codes
    assert "PERIOD_ROLE_UNSUPPORTED" in codes


def test_empty_document_is_an_error_but_can_be_a_draft() -> None:
    """结构可以为空（草稿），但空文档不可发布。"""
    document = WorkflowDefinitionDocument()
    result = validate_definition(document)
    assert "NO_NODES" in {issue.code for issue in result.errors}
    assert isinstance(result, WorkflowValidationResultSchema)
    assert not result.publishable


def test_condition_node_requires_one_default_edge() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("branch", "CONDITION", "分支"),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "branch"),
        edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
            {"field": "context.dept_id", "op": "exists"}
        ]}),
        edge("e3", "branch", "end", condition={"logic": "all", "conditions": [
            {"field": "context.period_id", "op": "exists"}
        ]}),
    ]
    result = validate_definition(flow(nodes, edges))
    assert "CONDITION_DEFAULT" in {issue.code for issue in result.errors}

    # 非条件节点不能发出条件边
    normal_nodes = [
        node("start", "START", "开始"),
        node("fill", "FILL", "填写", handler={"mode": "SUBMITTER"}, operations=["edit", "submit"]),
        node("end", "END", "结束"),
    ]
    normal_edges = [
        edge("e1", "start", "fill"),
        edge("e2", "fill", "end", condition={"logic": "all", "conditions": [
            {"field": "context.dept_id", "op": "exists"}
        ]}),
    ]
    normal_codes = {issue.code for issue in validate_definition(flow(normal_nodes, normal_edges)).errors}
    assert "CONDITION_ON_NORMAL_NODE" in normal_codes


def test_approval_requires_handler_and_mode() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("review", "APPROVAL", "审批"),
        node("end", "END", "结束"),
    ]
    edges = [edge("e1", "start", "review"), edge("e2", "review", "end")]
    codes = {issue.code for issue in validate_definition(flow(nodes, edges)).errors}
    assert {"HANDLER_MISSING", "APPROVE_MODE_MISSING"} <= codes


def test_undeclared_variable_is_a_warning() -> None:
    nodes = [
        node("start", "START", "开始"),
        node("branch", "CONDITION", "分支"),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "branch"),
        edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
            {"field": "vars.unknown", "op": "eq", "value": "x"}
        ]}),
        edge("e3", "branch", "end", is_default=True),
    ]
    result = validate_definition(flow(nodes, edges))
    assert "UNDECLARED_VARIABLE" in {issue.code for issue in result.warnings}
    assert not result.publishable
