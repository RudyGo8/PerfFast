"""经营合约审批的 P2 业务适配器。

流程结构完全由 P2 定义与运行时负责；本适配器只做三件事：
1. 把已落库的合约翻译成可信 `WorkflowContext`（发起人 = 乙方/被考核人，责任部门/周期取合约）；
2. 在节点进入/驳回/终态时把流程状态投影回 `biz_contract.approval_status`，
   前端、待办中心与评价模块仍按原有字段读取，不再维护第二套审批推进逻辑；
3. 提交前的业务校验（状态、乙方、目标完整性）。

审批意见、初审调整与时间轴仍由 `ContractService` 在调用引擎的同一事务内写入，
适配器不复制这些业务规则。
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
from app.modules.perf.approval.model import ApprovalInstanceModel, WorkflowTaskModel
from app.modules.perf.approval.workflow_constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    INSTANCE_APPROVED,
    INSTANCE_WITHDRAWN,
    TASK_APPROVED,
)
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.approval.workflow_schema import WorkflowNodeSchema
from app.modules.perf.constants import ROLE_DEPT_HEAD

from .model import ContractModel, ContractTargetModel
from .workflow import (
    CONTRACT_BIZ_TYPE,
    CONTRACT_NODE_STATUS,
    STATUS_CEO_APPROVED,
    STATUS_DRAFT,
    STATUS_REJECTED,
)

PENDING_STATUSES = frozenset(CONTRACT_NODE_STATUS.values())


class ContractWorkflowAdapter:
    """经营合约审批适配器（固定四级链路由 P2 流程定义表达）。"""

    biz_type = CONTRACT_BIZ_TYPE

    async def build_context(self, db: AsyncSession, instance_id: int) -> WorkflowContext:
        instance = await db.get(ApprovalInstanceModel, instance_id)
        if instance is None or instance.is_deleted or instance.biz_type != self.biz_type:
            raise CustomException(msg="流程实例与经营合约不匹配", code=RET.CONFLICT.code)
        contract = await _load_contract(db, instance.biz_id)
        previous = await db.scalar(
            select(WorkflowTaskModel)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status == TASK_APPROVED,
                WorkflowTaskModel.assignee_id.is_not(None),
                WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(WorkflowTaskModel.acted_at.desc(), WorkflowTaskModel.id.desc())
            .limit(1)
        )
        return WorkflowContext(
            biz_type=self.biz_type,
            biz_id=contract.id,
            biz_title=f"{contract.dept_name} 经营合约目标审批",
            period_id=contract.period_id,
            dept_id=contract.dept_id,
            submitter=PersonRef(
                user_id=contract.party_b_id,
                name=contract.party_b_name,
                role_code=ROLE_DEPT_HEAD,
                dept_id=contract.dept_id,
            ),
            previous_assignee=(PersonRef(user_id=previous.assignee_id, name=previous.assignee_name) if previous is not None else None),
            variables={
                "contract_uuid": contract.uuid,
                "submit_count": contract.submit_count,
                "field_object": "contract_target",
            },
        )

    async def validate_submit(self, db: AsyncSession, context: WorkflowContext) -> None:
        contract = await _context_contract(db, context)
        if contract.approval_status not in {STATUS_DRAFT, STATUS_REJECTED}:
            raise CustomException(msg="仅草稿或已驳回的经营合约可提交审批", code=RET.CONFLICT.code)
        if not contract.party_b_id:
            raise CustomException(msg="经营合约缺少被考核人（乙方），无法提交审批", code=RET.CONFLICT.code)
        if contract.party_b_id != context.submitter.user_id:
            raise CustomException(msg="流程发起人与合约乙方不一致", code=RET.FORBIDDEN.code)
        target_count = await db.scalar(
            select(ContractTargetModel.id)
            .where(
                ContractTargetModel.contract_id == contract.id,
                ContractTargetModel.is_deleted.is_(False),  # noqa: E712
            )
            .limit(1)
        )
        if target_count is None:
            raise CustomException(msg="经营合约至少需要 1 个指标才能提交", code=RET.PARAMERR.code)

    async def validate_action(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        action: str,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        contract = await _context_contract(db, context)
        if contract.approval_status not in PENDING_STATUSES:
            raise CustomException(msg="合约审批状态已变化，请刷新后重试", code=RET.CONFLICT.code)
        if action not in {ACTION_APPROVE, ACTION_REJECT}:
            raise CustomException(msg=f"经营合约审批不支持节点操作：{action}", code=RET.FORBIDDEN.code)

    async def snapshot(self, db: AsyncSession, context: WorkflowContext) -> dict[str, object]:
        contract = await _context_contract(db, context)
        return {
            "contract_id": contract.id,
            "contract_uuid": contract.uuid,
            "period_id": contract.period_id,
            "dept_id": contract.dept_id,
            "dept_name": contract.dept_name,
            "owner_name": contract.owner_name,
            "party_b_id": contract.party_b_id,
            "party_b_name": contract.party_b_name,
            "approval_status": contract.approval_status,
            "submit_count": contract.submit_count,
        }

    async def on_node_enter(self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema) -> None:
        status = CONTRACT_NODE_STATUS.get(node.key)
        if status is None:
            return
        contract = await _context_contract(db, context)
        contract.approval_status = status
        await db.flush()

    async def on_node_complete(self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema) -> None:
        # 审批时间轴与初审调整由 ContractService 在引擎调用的同一事务内写入
        return

    async def on_reject(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        reason: str | None = None,
    ) -> None:
        contract = await _context_contract(db, context)
        if contract.approval_status == STATUS_CEO_APPROVED:
            return
        contract.approval_status = STATUS_REJECTED
        contract.reject_reason = reason
        await db.flush()

    async def on_cancel(self, db: AsyncSession, *, context: WorkflowContext, reason: str | None = None) -> None:
        contract = await _context_contract(db, context)
        if contract.approval_status == STATUS_CEO_APPROVED:
            return
        contract.approval_status = STATUS_DRAFT
        contract.reject_reason = None
        await db.flush()

    async def on_terminal(self, db: AsyncSession, context: WorkflowContext, status: str) -> None:
        contract = await _context_contract(db, context)
        if status == INSTANCE_APPROVED:
            contract.approval_status = STATUS_CEO_APPROVED
            contract.sign_status = "sign_initiated"
        elif status == INSTANCE_WITHDRAWN and contract.approval_status != STATUS_CEO_APPROVED:
            contract.approval_status = STATUS_DRAFT
            contract.reject_reason = None
        await db.flush()


async def _load_contract(db: AsyncSession, contract_id: int) -> ContractModel:
    contract = await db.scalar(
        select(ContractModel).where(
            ContractModel.id == contract_id,
            ContractModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if contract is None:
        raise CustomException(msg="经营合约不存在或已删除", code=RET.NOT_FOUND.code)
    return contract


async def _context_contract(db: AsyncSession, context: WorkflowContext) -> ContractModel:
    return await _load_contract(db, context.biz_id)


workflow_adapters[ContractWorkflowAdapter.biz_type] = ContractWorkflowAdapter()
