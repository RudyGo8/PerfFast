"""指标审批流程初始化：四个场景定义可直接发布，且符合业务定稿的审批链。"""

from __future__ import annotations

from app.modules.perf.approval.workflow_constants import NODE_CC
from app.modules.perf.approval.workflow_validation import validate_definition
from scripts.workflow_templates import build_index_documents

APPROVER_ID = 201
CC_ID = 202


def _nodes(scene: str) -> dict:
    return {node.key: node for node in build_index_documents(APPROVER_ID, CC_ID)[scene].nodes}


def test_all_scene_documents_are_publishable() -> None:
    documents = build_index_documents(APPROVER_ID, CC_ID)
    assert set(documents) == {"create", "update", "delete", "inclusion"}
    for scene, document in documents.items():
        result = validate_definition(document)
        assert result.publishable, (scene, [issue.model_dump() for issue in result.issues])


def test_create_flow_has_identity_branch_skip_and_cc() -> None:
    nodes = _nodes("create")
    assert nodes["ops_review"].handler.role_codes == ["president_office_ops"]
    assert nodes["designated_review"].handler.mode == "USER"
    assert nodes["designated_review"].handler.user_ids == [APPROVER_ID]
    assert nodes["designated_review"].approve_mode == "ANY"
    assert nodes["ops_review"].skip_duplicate and nodes["designated_review"].skip_duplicate
    assert nodes["cc_kong"].type == NODE_CC
    assert nodes["cc_kong"].handler.user_ids == [CC_ID]


def test_change_flow_reviews_creator_then_ops_and_ccs_both_paths() -> None:
    nodes = _nodes("update")
    assert nodes["creator_review"].handler.mode == "BIZ_CREATOR"
    assert nodes["creator_review"].skip_duplicate
    assert nodes["ops_review"].skip_duplicate
    assert nodes["designated_review"].handler.user_ids == [APPROVER_ID]
    assert nodes["cc_kong"].handler.user_ids == [CC_ID]
    assert nodes["cc_creator"].handler.mode == "BIZ_CREATOR"


def test_inclusion_flow_has_any_approver_and_cc() -> None:
    nodes = _nodes("inclusion")
    assert set(nodes) == {"start", "inclusion_review", "cc_kong", "end"}
    assert nodes["inclusion_review"].handler.mode == "USER"
    assert nodes["inclusion_review"].handler.user_ids == [APPROVER_ID, CC_ID]
    assert nodes["inclusion_review"].approve_mode == "ANY"
    assert nodes["inclusion_review"].reject_to == "start"
    assert nodes["inclusion_review"].skip_duplicate
    assert nodes["cc_kong"].type == NODE_CC
    assert nodes["cc_kong"].handler.user_ids == [CC_ID]
