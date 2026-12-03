"""P2.1 公共工作流协议：按最新版需求 PDF 第 3～7、9～12 页校准。

覆盖：
1. 指标新增/变更/废弃的发起身份条件分支、指标创建人审批、抄送、指定人员或签；
2. 经营合约编制：财务/BP/乙方三路并行协同、JOIN 汇聚、乙方确认提交、EMT/运营审批；
3. CEO 与 COO 并行会签；
4. 并行/汇聚配对、条件优先级与默认分支、重复审批跳过、CC 处理人等协议约束。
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


def approval(key: str, name: str, handler: dict, **kwargs) -> dict:
    return node(
        key,
        "APPROVAL",
        name,
        handler=handler,
        approve_mode=kwargs.pop("approve_mode", "ANY"),
        operations=["approve", "reject"],
        **kwargs,
    )


def fill(key: str, name: str, handler: dict, **kwargs) -> dict:
    return node(key, "FILL", name, handler=handler, operations=["edit", "submit"], **kwargs)


def index_add_flow() -> WorkflowDefinitionDocument:
    """指标新增：指标协同发起 → 运营审批；运营发起 → 高莉雯等指定人员或签；抄送孔令琨/高莉雯。"""
    nodes = [
        node("start", "START", "开始"),
        fill("apply", "指标新增申请", {"mode": "SUBMITTER"}),
        node("branch", "CONDITION", "发起身份判断"),
        approval(
            "ops_self",
            "高莉雯或签",
            {"mode": "USER", "user_ids": [201, 202]},
            skip_duplicate=True,
            reject_to="apply",
        ),
        approval(
            "ops_review",
            "总裁办运营审批",
            {"mode": "ROLE", "role_codes": ["president_office_ops"]},
            skip_duplicate=True,
            reject_to="apply",
        ),
        node(
            "cc",
            "CC",
            "抄送孔令琨/高莉雯",
            handler={"mode": "USER", "user_ids": [201, 202]},
            operations=["cc"],
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "apply"),
        edge("e2", "apply", "branch"),
        edge(
            "e3",
            "branch",
            "ops_self",
            condition={"logic": "all", "conditions": [
                {"field": "context.initiator_role", "op": "eq", "value": "president_office_ops"}
            ]},
            priority=10,
        ),
        edge("e4", "branch", "ops_review", is_default=True, priority=999),
        edge("e5", "ops_self", "cc"),
        edge("e6", "ops_review", "cc"),
        edge("e7", "cc", "end"),
    ]
    return flow(nodes, edges)


def index_change_flow() -> WorkflowDefinitionDocument:
    """指标变更/废弃：指标创建人审批 → 运营审批；运营发起 → 指定人员审批；抄送指标创建人。"""
    nodes = [
        node("start", "START", "开始"),
        fill("apply", "指标变更/废弃申请", {"mode": "SUBMITTER"}),
        node("branch", "CONDITION", "发起身份判断"),
        approval(
            "creator_review",
            "指标创建人审批",
            {"mode": "BIZ_CREATOR"},
            skip_duplicate=True,
            reject_to="apply",
        ),
        approval(
            "ops_review",
            "总裁办运营审批",
            {"mode": "ROLE", "role_codes": ["president_office_ops"]},
            skip_duplicate=True,
            reject_to="apply",
        ),
        approval(
            "designated_review",
            "指定人员审批",
            {"mode": "USER", "user_ids": [201]},
            approve_mode="SINGLE",
            skip_duplicate=True,
            reject_to="apply",
        ),
        node(
            "cc",
            "CC",
            "抄送指标创建人",
            handler={"mode": "BIZ_CREATOR"},
            operations=["cc"],
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "apply"),
        edge("e2", "apply", "branch"),
        edge(
            "e3",
            "branch",
            "designated_review",
            condition={"logic": "all", "conditions": [
                {"field": "context.initiator_role", "op": "eq", "value": "president_office_ops"}
            ]},
            priority=10,
        ),
        edge("e4", "branch", "creator_review", is_default=True, priority=999),
        edge("e5", "creator_review", "ops_review"),
        edge("e6", "ops_review", "cc"),
        edge("e7", "designated_review", "cc"),
        edge("e8", "cc", "end"),
    ]
    return flow(nodes, edges)


def index_deprecate_flow() -> WorkflowDefinitionDocument:
    """指标废弃与变更共用同一条身份分支/创建人审批/抄送流程。"""
    return index_change_flow()


def contract_prepare_flow() -> WorkflowDefinitionDocument:
    """合约编制：财务/BP/乙方三路并行录入 → JOIN → 乙方核对并提交 → EMT → 运营。"""
    nodes = [
        node("start", "START", "开始"),
        node("split_input", "PARALLEL", "三路并行录入"),
        fill("finance", "财务指标录入", {"mode": "ROLE", "role_codes": ["finance"]}),
        fill("hrbp", "团队管理指标录入", {"mode": "RELATION", "relation": "hrbp"}),
        fill(
            "party_b_fill",
            "乙方录入业务/战略指标",
            {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
            fields=["weight"],
        ),
        node("join_input", "JOIN", "汇总录入"),
        node(
            "party_b_confirm",
            "CONFIRM",
            "乙方核对全部指标及权重",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
            reject_to="party_b_fill",
            operations=["confirm", "reject"],
        ),
        fill(
            "party_b_submit",
            "乙方确认提交",
            {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
        ),
        approval(
            "emt_review",
            "EMT审批",
            {"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
            reject_to="party_b_submit",
        ),
        approval(
            "ops_review",
            "运营审批",
            {"mode": "ROLE", "role_codes": ["president_office_ops"]},
            reject_to="party_b_submit",
        ),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "split_input"),
        edge("e2", "split_input", "finance"),
        edge("e3", "split_input", "hrbp"),
        edge("e4", "split_input", "party_b_fill"),
        edge("e5", "finance", "join_input"),
        edge("e6", "hrbp", "join_input"),
        edge("e7", "party_b_fill", "join_input"),
        edge("e8", "join_input", "party_b_confirm"),
        edge("e9", "party_b_confirm", "party_b_submit"),
        edge("e10", "party_b_submit", "emt_review"),
        edge("e11", "emt_review", "ops_review"),
        edge("e12", "ops_review", "end"),
    ]
    return flow(nodes, edges)


def contract_assessment_flow() -> WorkflowDefinitionDocument:
    """合约考核：财务/BP/乙方并行录入完成情况 → JOIN → 乙方核对提交 → COO/CEO 并行会签。"""
    nodes = [
        node("start", "START", "开始"),
        node("split", "PARALLEL", "三路并行录入完成情况"),
        fill("finance", "财务录入", {"mode": "ROLE", "role_codes": ["finance"]}),
        fill("hrbp", "BP录入", {"mode": "RELATION", "relation": "hrbp"}),
        fill(
            "party_b_fill",
            "乙方录入",
            {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
        ),
        node("join", "JOIN", "汇总完成情况"),
        node(
            "confirm",
            "CONFIRM",
            "乙方核对",
            handler={"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
            reject_to="party_b_fill",
            operations=["confirm", "reject"],
        ),
        fill("submit", "乙方提交审批", {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]}),
        node("split_sign", "PARALLEL", "COO/CEO并行会签"),
        approval(
            "coo_review",
            "COO会签",
            {"mode": "ROLE", "role_codes": ["coo"]},
            reject_to="party_b_fill",
        ),
        approval(
            "ceo_review",
            "CEO会签",
            {"mode": "ROLE", "role_codes": ["ceo"]},
            reject_to="party_b_fill",
        ),
        node("join_sign", "JOIN", "会签汇聚"),
        node("end", "END", "结束"),
    ]
    edges = [
        edge("e1", "start", "split"),
        edge("e2", "split", "finance"),
        edge("e3", "split", "hrbp"),
        edge("e4", "split", "party_b_fill"),
        edge("e5", "finance", "join"),
        edge("e6", "hrbp", "join"),
        edge("e7", "party_b_fill", "join"),
        edge("e8", "join", "confirm"),
        edge("e9", "confirm", "submit"),
        edge("e10", "submit", "split_sign"),
        edge("e11", "split_sign", "coo_review"),
        edge("e12", "split_sign", "ceo_review"),
        edge("e13", "coo_review", "join_sign"),
        edge("e14", "ceo_review", "join_sign"),
        edge("e15", "join_sign", "end"),
    ]
    return flow(nodes, edges)


def assert_publishable(document: WorkflowDefinitionDocument, registered: tuple[str, ...] = ()) -> None:
    result = validate_definition(document, registered_services=registered)
    assert result.publishable, [issue.model_dump() for issue in result.issues]


@pytest.mark.parametrize(
    "builder",
    [index_add_flow, index_change_flow, index_deprecate_flow, contract_prepare_flow, contract_assessment_flow],
)
def test_latest_pdf_flows_are_publishable(builder) -> None:
    assert_publishable(builder())


def test_index_add_flow_identity_branch_any_sign_and_cc() -> None:
    document = index_add_flow()
    assert_publishable(document)
    nodes = {item.key: item for item in document.nodes}
    assert nodes["branch"].type == "CONDITION"
    assert nodes["ops_self"].handler is not None
    assert nodes["ops_self"].handler.mode == "USER"
    assert nodes["ops_self"].approve_mode == "ANY"
    assert nodes["ops_self"].skip_duplicate is True
    assert nodes["cc"].type == "CC"
    assert nodes["cc"].handler is not None
    result = validate_definition(document)
    assert "CC_HANDLER_MISSING" not in {issue.code for issue in result.errors}
    assert "HANDLER_UNEXPECTED" not in {issue.code for issue in result.errors}


def test_index_change_flow_creator_approval_and_cc() -> None:
    document = index_change_flow()
    assert_publishable(document)
    nodes = {item.key: item for item in document.nodes}
    assert nodes["creator_review"].handler is not None
    assert nodes["creator_review"].handler.mode == "BIZ_CREATOR"
    assert nodes["ops_review"].skip_duplicate is True
    assert nodes["cc"].handler is not None
    assert nodes["cc"].handler.mode == "BIZ_CREATOR"


def test_contract_prepare_parallel_finance_bp_party_b() -> None:
    document = contract_prepare_flow()
    assert_publishable(document)
    nodes = {item.key: item for item in document.nodes}
    assert nodes["finance"].handler is not None
    assert nodes["finance"].handler.mode == "ROLE"
    assert nodes["hrbp"].handler is not None
    assert nodes["hrbp"].handler.mode == "RELATION"
    assert nodes["party_b_confirm"].type == "CONFIRM"
    # 合约编制只包含三路录入 + 一个 JOIN，COO/CEO 会签属于考核流程
    assert sum(1 for item in document.nodes if item.type == "PARALLEL") == 1
    assert sum(1 for item in document.nodes if item.type == "JOIN") == 1
    assert "coo_review" not in nodes
    assert "ceo_review" not in nodes


def test_contract_assessment_parallel_coo_ceo_join() -> None:
    document = contract_assessment_flow()
    assert_publishable(document)
    nodes = {item.key: item for item in document.nodes}
    assert nodes["coo_review"].approve_mode == "ANY"
    assert nodes["ceo_review"].approve_mode == "ANY"
    assert sum(1 for item in document.nodes if item.type == "PARALLEL") == 2
    assert sum(1 for item in document.nodes if item.type == "JOIN") == 2


def test_business_owner_and_previous_assignee_modes() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("owner", "业务责任人确认", {"mode": "BUSINESS_OWNER"}),
            approval("previous", "上一节点处理人复核", {"mode": "PREVIOUS_ASSIGNEE"}),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "owner"),
            edge("e2", "owner", "previous"),
            edge("e3", "previous", "end"),
        ],
    )
    assert_publishable(document)


def test_condition_flow_uses_declared_variable_and_priorities() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            fill("fill", "填写", {"mode": "SUBMITTER"}),
            node("branch", "CONDITION", "金额判断"),
            approval("ceo", "CEO审批", {"mode": "ROLE", "role_codes": ["ceo"]}, reject_to="fill"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "fill"),
            edge("e2", "fill", "branch"),
            edge(
                "e3",
                "branch",
                "ceo",
                condition={"logic": "all", "conditions": [{"field": "vars.amount", "op": "gt", "value": 100000}]},
                priority=10,
            ),
            edge("e4", "branch", "end", is_default=True, priority=999),
            edge("e5", "ceo", "end"),
        ],
        variables=[{"name": "amount", "type": "number"}],
    )
    assert_publishable(document)


def test_condition_priority_and_default_semantics() -> None:
    base_nodes = [
        node("start", "START", "开始"),
        node("branch", "CONDITION", "分支"),
        node("end", "END", "结束"),
    ]
    duplicate = flow(
        base_nodes,
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
                {"field": "context.dept_id", "op": "exists"}
            ]}, priority=10),
            edge("e3", "branch", "end", is_default=True, priority=10),
        ],
    )
    codes = {issue.code for issue in validate_definition(duplicate).errors}
    assert {"CONDITION_PRIORITY_DUPLICATE", "DEFAULT_PRIORITY"} <= codes

    default_first = flow(
        base_nodes,
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
                {"field": "context.dept_id", "op": "exists"}
            ]}, priority=100),
            edge("e3", "branch", "end", is_default=True, priority=0),
        ],
    )
    assert "DEFAULT_PRIORITY" in {issue.code for issue in validate_definition(default_first).errors}


def test_cc_missing_handler_reports_only_cc_error() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("cc", "CC", "抄送", operations=["cc"]),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "cc"), edge("e2", "cc", "end")],
    )
    codes = {issue.code for issue in validate_definition(document).errors}
    assert "CC_HANDLER_MISSING" in codes
    assert "HANDLER_UNEXPECTED" not in codes


def test_skip_duplicate_only_for_explicit_approval_nodes() -> None:
    bad = flow(
        [
            node("start", "START", "开始"),
            node("fill", "FILL", "填写", handler={"mode": "SUBMITTER"}, operations=["edit", "submit"],
                 skip_duplicate=True),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "fill"), edge("e2", "fill", "end")],
    )
    assert "SKIP_DUPLICATE_UNSUPPORTED" in {issue.code for issue in validate_definition(bad).errors}
    assert_publishable(index_add_flow())

    sign = flow(
        [
            node("start", "START", "开始"),
            node(
                "sign",
                "SIGN",
                "签署",
                handler={"mode": "SUBMITTER"},
                approve_mode="SINGLE",
                skip_duplicate=True,
                operations=["sign", "reject"],
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "sign"), edge("e2", "sign", "end")],
    )
    assert "SKIP_DUPLICATE_UNSUPPORTED" in {issue.code for issue in validate_definition(sign).errors}


def test_parallel_requires_matching_join() -> None:
    without_join = flow(
        [
            node("start", "START", "开始"),
            node("split", "PARALLEL", "并行"),
            approval("a", "A", {"mode": "ROLE", "role_codes": ["emt"]}, reject_to="start"),
            approval("b", "B", {"mode": "ROLE", "role_codes": ["coo"]}, reject_to="start"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "split"),
            edge("e2", "split", "a"),
            edge("e3", "split", "b"),
            edge("e4", "a", "end"),
            edge("e5", "b", "end"),
        ],
    )
    assert "PARALLEL_WITHOUT_JOIN" in {issue.code for issue in validate_definition(without_join).errors}

    without_parallel = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "分支"),
            approval("a", "A", {"mode": "ROLE", "role_codes": ["emt"]}, reject_to="start"),
            approval("b", "B", {"mode": "ROLE", "role_codes": ["coo"]}, reject_to="start"),
            node("join", "JOIN", "汇聚"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "a", condition={"logic": "all", "conditions": [
                {"field": "context.dept_id", "op": "exists"}
            ]}, priority=10),
            edge("e3", "branch", "b", is_default=True, priority=999),
            edge("e4", "a", "join"),
            edge("e5", "b", "join"),
            edge("e6", "join", "end"),
        ],
    )
    assert "JOIN_WITHOUT_PARALLEL" in {issue.code for issue in validate_definition(without_parallel).errors}


def test_parallel_branch_cannot_bypass_join() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("split", "PARALLEL", "并行"),
            node("branch", "CONDITION", "分支"),
            approval("b", "B", {"mode": "ROLE", "role_codes": ["coo"]}, reject_to="start"),
            node("join", "JOIN", "汇聚"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "split"),
            edge("e2", "split", "branch"),
            edge("e3", "split", "b"),
            edge("e4", "branch", "join", condition={"logic": "all", "conditions": [
                {"field": "context.dept_id", "op": "exists"}
            ]}, priority=10),
            edge("e5", "branch", "end", is_default=True, priority=999),
            edge("e6", "b", "join"),
            edge("e7", "join", "end"),
        ],
    )
    assert "PARALLEL_BRANCH_BYPASS_JOIN" in {issue.code for issue in validate_definition(document).errors}


def test_identity_condition_only_uses_known_context() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "分支"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
                {"field": "context.initiator_role", "op": "eq", "value": "president_office_ops"}
            ]}, priority=10),
            edge("e3", "branch", "end", is_default=True, priority=999),
        ],
    )
    assert not validate_definition(document).errors

    unknown = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "分支"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
                {"field": "context.role", "op": "eq", "value": "x"}
            ]}, priority=10),
            edge("e3", "branch", "end", is_default=True, priority=999),
        ],
    )
    assert "UNKNOWN_CONTEXT_FIELD" in {issue.code for issue in validate_definition(unknown).errors}


def test_unknown_roles_relations_and_services() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("a", "A", {"mode": "ROLE", "role_codes": ["not_a_role"]}),
            approval("b", "B", {"mode": "RELATION", "relation": "not_a_relation"}),
            approval("c", "C", {"mode": "PERIOD_ROLE", "role_codes": ["coo"]}),
            node("service", "SERVICE", "落库", config={"service": "index.apply"}),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "a"),
            edge("e2", "a", "b"),
            edge("e3", "b", "c"),
            edge("e4", "c", "service"),
            edge("e5", "service", "end"),
        ],
    )
    result = validate_definition(document)
    codes = {issue.code for issue in result.issues}
    assert "ROLE_UNKNOWN" in codes
    assert "RELATION_UNKNOWN" in codes
    assert "PERIOD_ROLE_UNSUPPORTED" in codes
    assert "UNREGISTERED_SERVICE" in codes
    assert not result.publishable

    service_only = flow(
        [
            node("start", "START", "开始"),
            node("service", "SERVICE", "落库", config={"service": "index.apply"}),
            node("end", "END", "结束"),
        ],
        [edge("s1", "start", "service"), edge("s2", "service", "end")],
    )
    assert_publishable(service_only, registered=("index.apply",))


def test_reject_target_must_be_upstream() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("a", "A", {"mode": "ROLE", "role_codes": ["emt"]}, reject_to="c"),
            approval("b", "B", {"mode": "ROLE", "role_codes": ["coo"]}),
            node("c", "END", "结束"),
        ],
        [edge("e1", "start", "a"), edge("e2", "a", "b"), edge("e3", "b", "c")],
    )
    assert "REJECT_TARGET_NOT_UPSTREAM" in {issue.code for issue in validate_definition(document).errors}


def test_reject_previous_requires_unique_incoming() -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "分支"),
            approval("a", "A", {"mode": "ROLE", "role_codes": ["emt"]}),
            approval("b", "B", {"mode": "ROLE", "role_codes": ["coo"]}),
            approval("c", "C", {"mode": "ROLE", "role_codes": ["hrbp"]}, reject_to="previous"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "a", condition={"logic": "all", "conditions": [
                {"field": "context.dept_id", "op": "eq", "value": 1}
            ]}, priority=10),
            edge("e3", "branch", "b", is_default=True, priority=999),
            edge("e4", "a", "c"),
            edge("e5", "b", "c"),
            edge("e6", "c", "end"),
        ],
    )
    assert "REJECT_PREVIOUS_AMBIGUOUS" in {issue.code for issue in validate_definition(document).errors}


def test_condition_fields_reject_code_injection() -> None:
    with pytest.raises(ValidationError):
        flow(
            [node("start", "START", "开始")],
            [edge("e1", "start", "start", condition={"logic": "all", "conditions": [
                {"field": "vars.amount; __import__('os')", "op": "eq", "value": 1}
            ]})],
        )


def test_empty_document_is_an_error_but_can_be_a_draft() -> None:
    result = validate_definition(WorkflowDefinitionDocument())
    assert "NO_NODES" in {issue.code for issue in result.errors}
    assert isinstance(result, WorkflowValidationResultSchema)
    assert not result.publishable
