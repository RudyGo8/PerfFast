"""已确认的标准业务流程模板（部署初始化与测试共用）。

模板只描述业务已确认的审批链；具体人员一律由部署脚本按用户名在目标库解析，
模板本身不持有任何数据库 ID。指标流程业务口径（高莉雯 2026-12-04 流程图）：
- 新增：指标协同/被考核人发起 → 总裁办运营审批；总裁办运营自己发起 → 指定人员审批；抄送固定人员。
- 变更/废弃：指标创建人审批 → 总裁办运营审批；总裁办运营自己发起 → 指定人员审批；
  通过后统一抄送固定人员，运营发起同时抄送指标创建人。
- 收录：总裁办运营发起 → 高莉雯或孔令琨审批（或签）→ 抄送孔令琨；驳回退回发起人。
- 审批节点开启重复身份跳过：本轮已审批人不会再次成为审批人；只剩发起人本人时保留显式审批。
"""

from __future__ import annotations

from typing import Final

from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.contract.workflow import CONTRACT_WORKFLOW_CODE
from app.modules.perf.index.constants import (
    WORKFLOW_SCENE_CREATE,
    WORKFLOW_SCENE_DELETE,
    WORKFLOW_SCENE_INCLUSION,
    WORKFLOW_SCENE_UPDATE,
)

OPS_ROLE: Final = "president_office_ops"

# 指定审批人与固定抄送人的稳定业务标识（与飞书账号/用户名一致，跨环境不变）。
INDEX_APPROVER_USERNAME: Final = "1687"
INDEX_APPROVER_NAME: Final = "高莉雯"
INDEX_CC_USERNAME: Final = "959"
INDEX_CC_NAME: Final = "孔令琨"

SCENE_NAMES: Final = {
    WORKFLOW_SCENE_CREATE: "指标新增审批",
    WORKFLOW_SCENE_UPDATE: "指标变更审批",
    WORKFLOW_SCENE_DELETE: "指标废弃审批",
    WORKFLOW_SCENE_INCLUSION: "待确认指标收录审批",
}

INDEX_DEFINITION_DESCRIPTION: Final = "按业务定稿的指标审批流程初始化"

REVIEW_DEFINITION_CODE: Final = "review_initial"
REVIEW_DEFINITION_NAME: Final = "指标自评初审与校准"
REVIEW_BIZ_TYPE: Final = "initial_review"
REVIEW_DEFINITION_DESCRIPTION: Final = "图 3.1.2：乙方提交自评 → 总裁办运营初审 → EMT 校准（COO 见 3.1.3 汇总流程）"
STANDARD_CODES: Final = (CONTRACT_WORKFLOW_CODE, *(f"index_{scene}" for scene in SCENE_NAMES), REVIEW_DEFINITION_CODE)


def _node(key: str, node_type: str, name: str, **kwargs: object) -> dict:
    return {"key": key, "type": node_type, "name": name, **kwargs}


def _edge(key: str, source: str, target: str, **kwargs: object) -> dict:
    return {"key": key, "source": source, "target": target, **kwargs}


def _approval(key: str, name: str, handler: dict, *, mode: str = "ANY", skip_duplicate: bool = True) -> dict:
    return _node(
        key,
        "APPROVAL",
        name,
        handler=handler,
        approve_mode=mode,
        skip_duplicate=skip_duplicate,
        reject_to="start",
        operations=["approve", "reject"],
    )


def _cc(key: str, name: str, handler: dict) -> dict:
    return _node(key, "CC", name, handler=handler, operations=["cc"])


def _ops_branch(designated: dict, normal: dict) -> list[dict]:
    """发起人是总裁办运营时走指定人员审批，否则走常规路径。"""
    return [
        _edge(
            "branch_designated",
            "branch",
            designated["key"],
            condition={
                "logic": "all",
                "conditions": [{"field": "context.initiator_role", "op": "eq", "value": OPS_ROLE}],
            },
            priority=10,
        ),
        _edge("branch_normal", "branch", normal["key"], is_default=True, priority=999),
    ]


def build_index_documents(approver_id: int, cc_id: int) -> dict[str, WorkflowDefinitionDocument]:
    """四个场景的流程文档；审批人/抄送人 ID 由部署脚本按用户名解析后传入。"""
    start = _node("start", "START", "开始")
    branch = _node("branch", "CONDITION", "发起身份判断")
    end = _node("end", "END", "结束")
    designated = _approval("designated_review", f"{INDEX_APPROVER_NAME}审批", {"mode": "USER", "user_ids": [approver_id]})
    ops_review = _approval("ops_review", "总裁办运营审批", {"mode": "ROLE", "role_codes": [OPS_ROLE]})

    cc_kong = _cc("cc_kong", f"抄送{INDEX_CC_NAME}", {"mode": "USER", "user_ids": [cc_id]})
    create_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, branch, designated, ops_review, cc_kong, end],
            "edges": [
                _edge("e1", "start", "branch"),
                *_ops_branch(designated, ops_review),
                _edge("e5", "ops_review", "cc_kong"),
                _edge("e6", "designated_review", "cc_kong"),
                _edge("e7", "cc_kong", "end"),
            ],
        }
    )

    creator_review = _approval("creator_review", "指标创建人审批", {"mode": "BIZ_CREATOR"})
    cc_creator = _cc("cc_creator", "抄送指标创建人", {"mode": "BIZ_CREATOR"})
    change_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, branch, creator_review, ops_review, designated, cc_kong, cc_creator, end],
            "edges": [
                _edge("e1", "start", "branch"),
                *_ops_branch(designated, creator_review),
                _edge("e5", "creator_review", "ops_review"),
                _edge("e6", "ops_review", "cc_kong"),
                _edge("e7", "designated_review", "cc_creator"),
                _edge("e8", "cc_kong", "end"),
                _edge("e9", "cc_creator", "cc_kong"),
            ],
        }
    )

    # 收录：运营发起后由高莉雯或孔令琨或签，通过后抄送孔令琨；不再区分发起身份。
    inclusion_review = _approval(
        "inclusion_review",
        "指标收录审批",
        {"mode": "USER", "user_ids": [approver_id, cc_id]},
    )
    inclusion_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, inclusion_review, cc_kong, end],
            "edges": [
                _edge("e1", "start", "inclusion_review"),
                _edge("e2", "inclusion_review", "cc_kong"),
                _edge("e3", "cc_kong", "end"),
            ],
        }
    )

    return {
        WORKFLOW_SCENE_CREATE: create_doc,
        WORKFLOW_SCENE_UPDATE: change_doc,
        WORKFLOW_SCENE_DELETE: change_doc,
        WORKFLOW_SCENE_INCLUSION: inclusion_doc,
    }


def review_initial_document() -> dict:
    """图 3.1.2：总裁办运营初审 → EMT 校准；驳回回到发起人重新自评。"""
    return {
        "schema_version": "1.0",
        "variables": [
            {"name": "submit_count", "type": "number"},
            {"name": "field_object", "type": "string"},
            {"name": "item_count", "type": "number"},
        ],
        "nodes": [
            _node("start", "START", "发起初审"),
            _approval(
                "ops_initial_review",
                "总裁办运营初审",
                {"mode": "ROLE", "relation": None, "user_ids": [], "role_codes": [OPS_ROLE]},
                skip_duplicate=False,
            ),
            _approval(
                "emt_calibration",
                "EMT校准",
                {"mode": "PERIOD_ROLE", "relation": None, "user_ids": [], "role_codes": ["emt"]},
                skip_duplicate=False,
            ),
            _node("end", "END", "结束"),
        ],
        "edges": [
            _edge("e_start_ops", "start", "ops_initial_review"),
            _edge("e_ops_emt", "ops_initial_review", "emt_calibration"),
            _edge("e_emt_end", "emt_calibration", "end"),
        ],
        "settings": {"resubmit_policy": "allow"},
    }
