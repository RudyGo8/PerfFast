"""经营合约审批接入 P2 公共工作流：审批链的版本化模板与发布守卫。

业务确认依据：docs/flows/2.1.2 经营合约目标审批子流程——乙方提交审批 → 分管 EMT 审批
→ 总裁办运营审批 → COO 审批 → 审批完成；EMT/运营驳回退回乙方，COO 驳回退回运营。

该链路是业务确认的固定规则，未经业务确认不得作为生产模板发布，也不允许在流程
设计器里自由改写后直接发布：

- `contract_workflow_document()` 生成上述链路的版本化模板；
- `contract_chain_issues()` 是注册到 P2 的发布前校验器，审批链与已确认规则不一致时
  只能保存为草稿，`WorkflowDefinitionService.publish` 直接拒绝；
- `require_contract_workflow()` 在提交/推进前再次校验，运行期也不接受偏离模板的流程。

分层与 Flowable / SpiffWorkflow 一致：流程定义（spec）发布后不可变，运行实例引用
定义快照，任务状态与历史独立于定义；业务确认发生在发布环节，而不是运行期临时改规则。
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_constants import (
    APPROVE_ANY,
    DEFINITION_ENABLED,
    NODE_APPROVAL,
    NODE_END,
    NODE_START,
    OP_APPROVE,
    OP_REJECT,
    VERSION_PUBLISHED,
)
from app.modules.perf.approval.workflow_registry import workflow_document_validators
from app.modules.perf.approval.workflow_schema import (
    WorkflowDefinitionDocument,
    WorkflowDefinitionSettingsSchema,
    WorkflowEdgeSchema,
    WorkflowHandlerRuleSchema,
    WorkflowNodeSchema,
)
from app.modules.perf.constants import ROLE_COO, ROLE_EMT, ROLE_PRESIDENT_OFFICE_OPS

CONTRACT_BIZ_TYPE: Final = "contract"
CONTRACT_WORKFLOW_CODE: Final = "contract_approval"
CONTRACT_WORKFLOW_NAME: Final = "经营合约目标审批"
# 生产模板的发布依据：定义描述、脚本备注与异常信息统一引用该条款，便于审计追溯。
CONTRACT_APPROVAL_BASIS: Final = "依据 docs/flows/2.1.2 经营合约目标审批子流程：乙方提交 → 分管EMT → 总裁办运营 → 运营提交COO → COO；EMT/运营驳回退回乙方，COO 驳回退回运营提交"

# 合约审批状态：由流程节点进入事件投影到 biz_contract.approval_status，
# 前端、待办中心、评价模块继续按这一列读取（签名常量保留在 contract_service）。
# `STATUS_CEO_APPROVED` 是「合约审批通过」的终态值，绩效/仪表盘/待办按该语义引用；
# 审批链改为 COO 终审后仍沿用此值，避免改动历史数据与下游判断。
STATUS_DRAFT: Final = "draft"
STATUS_PENDING_REVIEW: Final = "pending_review"
STATUS_PENDING_EMT: Final = "pending_emt"
STATUS_PENDING_COO: Final = "pending_coo"
STATUS_PENDING_CEO: Final = "pending_ceo"
STATUS_CEO_APPROVED: Final = "ceo_approved"
STATUS_REJECTED: Final = "rejected"

NODE_OPS_REVIEW: Final = "ops_review"
NODE_COO_SUBMIT: Final = "coo_submit"
NODE_EMT_REVIEW: Final = "emt_review"
NODE_COO_REVIEW: Final = "coo_review"
NODE_START_KEY: Final = "start"
NODE_END_KEY: Final = "end"

# 工作流节点 → 合约审批状态（前端/待办/详情继续读 biz_contract.approval_status）
# 「运营提交COO审批」仍属于运营阶段，沿用 pending_review，避免新增状态影响下游统计。
CONTRACT_NODE_STATUS: Final[dict[str, str]] = {
    NODE_OPS_REVIEW: STATUS_PENDING_REVIEW,
    NODE_COO_SUBMIT: STATUS_PENDING_REVIEW,
    NODE_EMT_REVIEW: STATUS_PENDING_EMT,
    NODE_COO_REVIEW: STATUS_PENDING_COO,
}

# 已确认的审批链：(节点 key, 处理人模式, 角色码, 驳回目标, 节点名称)
# 依据 docs/flows/2.1.2 经营合约目标审批子流程：乙方提交 → 分管EMT → 总裁办运营 → COO。
# 驳回按图分三路：EMT/运营驳回退回乙方，COO 驳回退回运营。
CONTRACT_APPROVAL_CHAIN: Final = (
    (NODE_EMT_REVIEW, "PERIOD_ROLE", (ROLE_EMT,), NODE_START_KEY, "分管EMT审批"),
    (NODE_OPS_REVIEW, "ROLE", (ROLE_PRESIDENT_OFFICE_OPS,), NODE_START_KEY, "总裁办运营审批"),
    (NODE_COO_SUBMIT, "ROLE", (ROLE_PRESIDENT_OFFICE_OPS,), NODE_START_KEY, "运营提交COO审批"),
    (NODE_COO_REVIEW, "ROLE", (ROLE_COO,), NODE_COO_SUBMIT, "COO审批"),
)
CONTRACT_APPROVAL_ORDER: Final = (NODE_START_KEY, *(item[0] for item in CONTRACT_APPROVAL_CHAIN), NODE_END_KEY)


def contract_workflow_document() -> WorkflowDefinitionDocument:
    """生成已确认的审批链模板（任何偏离此结构的版本不可发布）。"""
    nodes = [
        WorkflowNodeSchema(key=NODE_START_KEY, type=NODE_START, name="发起审批"),
        *[
            WorkflowNodeSchema(
                key=key,
                type=NODE_APPROVAL,
                name=name,
                handler=WorkflowHandlerRuleSchema(mode=mode, role_codes=list(roles)),
                approve_mode=APPROVE_ANY,
                operations=[OP_APPROVE, OP_REJECT],
                reject_to=reject_to,
            )
            for key, mode, roles, reject_to, name in CONTRACT_APPROVAL_CHAIN
        ],
        WorkflowNodeSchema(key=NODE_END_KEY, type=NODE_END, name="审批完成"),
    ]
    edges = [
        WorkflowEdgeSchema(
            key=f"e_{source}_{target}",
            source=source,
            target=target,
        )
        for source, target in zip(CONTRACT_APPROVAL_ORDER, CONTRACT_APPROVAL_ORDER[1:], strict=False)
    ]
    return WorkflowDefinitionDocument(
        nodes=nodes,
        edges=edges,
        settings=WorkflowDefinitionSettingsSchema(resubmit_policy="allow"),
    )


def contract_chain_issues(document: WorkflowDefinitionDocument) -> list[str]:
    """校验流程文档是否仍等于已确认的审批链；返回阻断发布的问题列表。"""
    issues: list[str] = []
    nodes = {node.key: node for node in document.nodes}
    starts = [node.key for node in document.nodes if node.type == NODE_START]
    ends = [node.key for node in document.nodes if node.type == NODE_END]
    if len(starts) != 1 or len(ends) != 1:
        return ["审批链必须有且仅有一个开始和一个结束节点"]

    order: list[str] = []
    current: str | None = starts[0]
    while current is not None and current not in order:
        order.append(current)
        outgoing = [edge for edge in document.edges if edge.source == current]
        if len(outgoing) != 1:
            issues.append(f"节点 {current} 必须恰好有一条出边，审批链不允许分支")
            break
        current = outgoing[0].target
        node = nodes.get(current)
        if node is None:
            issues.append(f"连线指向不存在的节点：{current}")
            break
        if node.type == NODE_END:
            order.append(current)
            break
    if tuple(order) != CONTRACT_APPROVAL_ORDER:
        issues.append("审批链顺序必须为：分管EMT审批 → 总裁办运营审批 → 运营提交COO审批 → COO审批")

    approvals = [node for node in document.nodes if node.type == NODE_APPROVAL]
    if len(approvals) != len(CONTRACT_APPROVAL_CHAIN):
        issues.append(f"审批节点必须为 {len(CONTRACT_APPROVAL_CHAIN)} 个，当前 {len(approvals)} 个")

    for key, mode, roles, reject_to, _ in CONTRACT_APPROVAL_CHAIN:
        node = nodes.get(key)
        if node is None or node.type != NODE_APPROVAL:
            issues.append(f"缺少审批节点：{key}")
            continue
        handler = node.handler
        if handler is None or handler.mode != mode or tuple(handler.role_codes) != roles:
            issues.append(f"节点 {key} 的处理人必须为 {mode} {list(roles)}")
        if node.approve_mode != APPROVE_ANY:
            issues.append(f"节点 {key} 必须为或签（ANY）")
        if not {OP_APPROVE, OP_REJECT} <= set(node.operations):
            issues.append(f"节点 {key} 必须同时允许通过和驳回")
        if node.reject_to != reject_to:
            issues.append(f"节点 {key} 驳回后必须退回 {reject_to}")

    if document.settings.resubmit_policy != "allow":
        issues.append("驳回后必须允许被考核人重新提交")
    return issues


async def require_contract_workflow(
    db: AsyncSession,
) -> tuple[WorkflowDefinitionModel, WorkflowVersionModel, WorkflowDefinitionDocument]:
    """提交/推进前取得当前已发布的合约审批流程；缺失或偏离已确认链路时拒绝运行。"""
    definition = (
        (
            await db.execute(
                select(WorkflowDefinitionModel).where(
                    WorkflowDefinitionModel.code == CONTRACT_WORKFLOW_CODE,
                    WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .first()
    )
    if definition is None or definition.status != DEFINITION_ENABLED:
        raise CustomException(
            msg=f"经营合约审批流程未启用（编码 {CONTRACT_WORKFLOW_CODE}），请联系流程管理员",
            code=RET.CONFLICT.code,
        )
    version = (
        (
            await db.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.version_slot == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .first()
    )
    if version is None:
        raise CustomException(
            msg="经营合约审批流程尚未发布可运行版本",
            code=RET.CONFLICT.code,
        )
    document = WorkflowDefinitionDocument.model_validate(version.definition_json)
    issues = contract_chain_issues(document)
    if issues:
        raise CustomException(
            msg=f"经营合约审批流程与已确认的四级审批链不一致，禁止运行：{issues[0]}",
            code=RET.CONFLICT.code,
        )
    return definition, version, document


workflow_document_validators[CONTRACT_BIZ_TYPE] = contract_chain_issues
