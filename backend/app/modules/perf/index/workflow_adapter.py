"""指标业务接入公共工作流：BusinessAdapter 与请求级引擎桥接。

只负责把已落库的指标申请翻译成流程上下文、校验业务状态，并在引擎终态复用
`IndexChangeService` 的既有幂等落地能力；不复制查重、编号、版本或指标库逻辑。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    WorkflowDefinitionModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)
from app.modules.perf.approval.workflow_constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    INSTANCE_APPROVED,
    INSTANCE_PENDING,
    NODE_APPROVAL,
    NODE_START,
    TASK_APPROVED,
    TASK_PENDING,
    TASK_REJECTED,
)
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument, WorkflowNodeSchema
from app.modules.perf.period.model import PeriodModel
from app.modules.system.user.model import UserModel

from .change_service import IndexChangeService, append_history, validate_required_fields
from .constants import (
    CHANGE_CREATE,
    STATUS_APPROVED,
    STATUS_PENDING_WORKFLOW,
    STATUS_REJECTED,
    STATUS_WITHDRAWN,
)
from .model import IndexChangeModel

INDEX_BIZ_TYPE = "index_change"


# ==================== 请求级引擎桥接 ====================
async def enabled_index_workflow(db: AsyncSession) -> tuple[WorkflowDefinitionModel, WorkflowVersionModel] | None:
    """返回唯一启用的指标新增流程；未配置时返回 None，由旧三轮流程兜底。

    多个启用定义会让审批规则变得不可预期，直接拒绝而不是任选其一。
    """
    definitions = (
        await db.execute(
            select(WorkflowDefinitionModel)
            .where(
                WorkflowDefinitionModel.biz_type == INDEX_BIZ_TYPE,
                WorkflowDefinitionModel.status == "enabled",
                WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(WorkflowDefinitionModel.id)
        )
    ).scalars().all()
    if not definitions:
        return None
    if len(definitions) > 1:
        raise CustomException(msg="存在多个启用的指标审批流程，请先停用多余流程", code=RET.CONFLICT.code)
    definition = definitions[0]
    version = await db.scalar(
        select(WorkflowVersionModel)
        .where(
            WorkflowVersionModel.definition_id == definition.id,
            WorkflowVersionModel.status == "published",
            WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
        )
        .order_by(WorkflowVersionModel.version_no.desc())
        .limit(1)
    )
    if version is None:
        raise CustomException(msg="指标审批流程尚未发布可运行版本", code=RET.CONFLICT.code)
    return definition, version


def approval_round_count(version: WorkflowVersionModel) -> int:
    """流程中的审批节点数，仅用于申请单进度展示。"""
    document = WorkflowDefinitionDocument.model_validate(version.definition_json or {})
    rounds = [node for node in document.nodes if node.type == NODE_APPROVAL]
    return max(1, len(rounds))


async def current_period_id(db: AsyncSession) -> int | None:
    return await db.scalar(
        select(PeriodModel.id)
        .where(
            PeriodModel.is_current.is_(True),
            PeriodModel.status == 0,
            PeriodModel.is_deleted.is_(False),  # noqa: E712
        )
        .order_by(PeriodModel.id)
        .limit(1)
    )


async def workflow_instance_for_change(
    db: AsyncSession, change_id: int, *, pending_only: bool = False
) -> ApprovalInstanceModel | None:
    statement = select(ApprovalInstanceModel).where(
        ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
        ApprovalInstanceModel.biz_id == change_id,
        ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
    )
    if pending_only:
        statement = statement.where(ApprovalInstanceModel.status == INSTANCE_PENDING)
    return (
        await db.execute(statement.order_by(ApprovalInstanceModel.id.desc()).limit(1))
    ).scalars().first()


async def start_index_change_workflow(
    db: AsyncSession,
    auth: AuthSchema,
    change: IndexChangeModel,
    *,
    definition_code: str,
    dept_id: int | None,
    period_id: int | None,
) -> None:
    """在业务事务内启动公共流程；异常由调用方整体回滚。"""
    engine = WorkflowRuntimeEngine.for_auth(auth)
    await engine.start(
        db,
        definition_code=definition_code,
        biz_type=INDEX_BIZ_TYPE,
        biz_id=change.id,
        submitter=_submitter(change),
        biz_title=f"指标新增审批：{change.index_name or '未命名指标'}",
        period_id=period_id,
        dept_id=dept_id,
        idempotency_key=f"index-change:{change.id}:submit",
    )


async def act_index_change(
    db: AsyncSession,
    auth: AuthSchema,
    change: IndexChangeModel,
    action: str,
    *,
    comment: str | None = None,
) -> None:
    """按当前用户的待办推进引擎；没有待办时明确拒绝，不按权限标识放行。"""
    instance = await workflow_instance_for_change(db, change.id, pending_only=True)
    if instance is None:
        raise CustomException(msg="该申请没有进行中的审批流程", code=RET.CONFLICT.code)
    tasks = (
        await db.execute(
            select(WorkflowTaskModel)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status == TASK_PENDING,
                WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(WorkflowTaskModel.assignee_id.is_(None), WorkflowTaskModel.id)
        )
    ).scalars().all()
    engine = WorkflowRuntimeEngine.for_auth(auth)
    for task in tasks:
        if task.assignee_id is not None and task.assignee_id != auth.user.id:
            continue
        try:
            await engine.act(
                db,
                task_id=task.id,
                operator=_operator(auth),
                action=action,
                comment=comment,
                idempotency_key=f"index-change:{change.id}:act:{task.id}:{action}",
            )
        except CustomException as exc:
            if exc.code == RET.FORBIDDEN.code:
                continue
            raise
        return
    raise CustomException(msg="您没有该申请当前节点的待办", code=RET.FORBIDDEN.code)


async def resubmit_index_change(db: AsyncSession, auth: AuthSchema, change: IndexChangeModel) -> int:
    """驳回后由申请人重提；沿用同一实例，保留上一轮节点与任务历史。"""
    instance = await workflow_instance_for_change(db, change.id)
    if instance is None:
        raise CustomException(msg="该申请未接入公共流程，无法重提", code=RET.CONFLICT.code)
    if change.applicant_id != auth.user.id:
        raise CustomException(msg="仅申请人可重新提交", code=RET.FORBIDDEN.code)
    if change.status != STATUS_REJECTED:
        raise CustomException(msg="仅已驳回的申请可重新提交", code=RET.CONFLICT.code)
    change.status = STATUS_PENDING_WORKFLOW
    change.submit_count += 1
    change.updated_id = auth.user.id
    append_history(
        change,
        "resubmit",
        operator_id=auth.user.id,
        operator_name=auth.user.name,
        from_status=STATUS_REJECTED,
    )
    await db.flush()

    engine = WorkflowRuntimeEngine.for_auth(auth)
    result = await engine.resubmit(
        db,
        instance_id=instance.id,
        operator=_operator(auth),
        idempotency_key=f"index-change:{change.id}:resubmit:{instance.round}",
    )
    change.current_round = result.round
    return result.round


# ==================== BusinessAdapter ====================
class IndexChangeWorkflowAdapter:
    """指标新增申请的业务适配器。"""

    biz_type = INDEX_BIZ_TYPE

    async def build_context(self, db: AsyncSession, instance_id: int) -> WorkflowContext:
        instance = await db.get(ApprovalInstanceModel, instance_id)
        if instance is None or instance.is_deleted or instance.biz_type != self.biz_type:
            raise CustomException(msg="流程实例与指标业务不匹配", code=RET.CONFLICT.code)
        change = await _load_change(db, instance.biz_id)
        if change.change_type != CHANGE_CREATE:
            raise CustomException(msg="指标审批流程仅接入新增申请", code=RET.CONFLICT.code)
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
        roles = change.applicant_role_names or []
        return WorkflowContext(
            biz_type=self.biz_type,
            biz_id=change.id,
            biz_title=f"指标新增审批：{change.index_name or '未命名指标'}",
            period_id=instance.period_id,
            dept_id=instance.dept_id,
            submitter=PersonRef(
                user_id=change.applicant_id,
                name=change.applicant_name,
                role_code=roles[0] if roles else None,
                dept_id=instance.dept_id,
            ),
            business_creator=PersonRef(
                user_id=change.applicant_id,
                name=change.applicant_name,
                dept_id=instance.dept_id,
            ),
            business_owner=None,
            previous_assignee=(
                PersonRef(user_id=previous.assignee_id, name=previous.assignee_name)
                if previous is not None
                else None
            ),
            variables={"change_no": change.change_no, "index_type": change.after_data.get("indexType")}
            if isinstance(change.after_data, dict)
            else {"change_no": change.change_no},
        )

    async def validate_submit(self, db: AsyncSession, context: WorkflowContext) -> None:
        change = await _context_change(db, context)
        if change.change_type != CHANGE_CREATE or change.is_pending_inclusion:
            raise CustomException(msg="当前申请类型未接入公共流程", code=RET.CONFLICT.code)
        if change.status != STATUS_PENDING_WORKFLOW:
            raise CustomException(msg="申请状态不允许提交审批", code=RET.CONFLICT.code)
        if change.applicant_id != context.submitter.user_id:
            raise CustomException(msg="流程发起人与申请人不一致", code=RET.FORBIDDEN.code)
        validate_required_fields(change.after_data or {})

    async def validate_action(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        action: str,
        payload: Mapping[str, Any] | None = None,
    ) -> None:
        change = await _context_change(db, context)
        if change.change_type != CHANGE_CREATE or change.is_pending_inclusion:
            raise CustomException(msg="当前申请类型未接入公共流程", code=RET.CONFLICT.code)
        if change.status != STATUS_PENDING_WORKFLOW:
            raise CustomException(msg="申请状态已变化，请刷新后重试", code=RET.CONFLICT.code)
        if action not in {ACTION_APPROVE, ACTION_REJECT}:
            raise CustomException(msg=f"指标审批不支持节点操作：{action}", code=RET.FORBIDDEN.code)

    async def snapshot(self, db: AsyncSession, context: WorkflowContext) -> dict[str, Any]:
        change = await _context_change(db, context)
        return {
            "change_id": change.id,
            "change_no": change.change_no,
            "change_type": change.change_type,
            "index_name": change.index_name,
            "after_data": change.after_data,
        }

    async def on_node_enter(self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema) -> None:
        if node.type != NODE_START:
            return
        change = await _context_change(db, context)
        change.current_round = await _instance_round(db, context)
        await db.flush()

    async def on_node_complete(
        self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema
    ) -> None:
        # 轮次与节点明细由公共流程实例承载，业务表不复制一份节点状态。
        return

    async def on_reject(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        reason: str | None = None,
    ) -> None:
        change = await _context_change(db, context)
        if change.status in {STATUS_APPROVED, STATUS_REJECTED, STATUS_WITHDRAWN}:
            return
        instance = await workflow_instance_for_change(db, change.id)
        operator = await _terminal_operator(db, change, instance)
        change.status = STATUS_REJECTED
        change.updated_id = operator.id
        append_history(
            change,
            "reject",
            operator_id=operator.id,
            operator_name=operator.name,
            from_status=STATUS_PENDING_WORKFLOW,
            reason=reason,
        )
        await db.flush()

    async def on_cancel(
        self, db: AsyncSession, *, context: WorkflowContext, reason: str | None = None
    ) -> None:
        change = await _context_change(db, context)
        if change.status in {STATUS_APPROVED, STATUS_WITHDRAWN}:
            return
        instance = await workflow_instance_for_change(db, change.id)
        operator = await _terminal_operator(db, change, instance)
        change.status = STATUS_WITHDRAWN
        change.updated_id = operator.id
        append_history(
            change,
            "withdraw",
            operator_id=operator.id,
            operator_name=operator.name,
            from_status=STATUS_PENDING_WORKFLOW,
            reason=reason,
        )
        await db.flush()

    async def on_terminal(self, db: AsyncSession, context: WorkflowContext, status: str) -> None:
        if status != INSTANCE_APPROVED:
            return
        change = await _context_change(db, context)
        if change.status == STATUS_APPROVED:
            return
        instance = await workflow_instance_for_change(db, change.id)
        operator = await _terminal_operator(db, change, instance)
        change.status = STATUS_APPROVED
        change.updated_id = operator.id
        append_history(
            change,
            "approve",
            operator_id=operator.id,
            operator_name=operator.name,
            from_status=STATUS_PENDING_WORKFLOW,
        )
        service = IndexChangeService(AuthSchema(user=operator), db)
        await service.land_approved(change, operator=operator, require_rounds=False)
        change.current_round = change.total_rounds
        await db.flush()


# ==================== 内部辅助 ====================
async def _load_change(db: AsyncSession, change_id: int) -> IndexChangeModel:
    change = await db.scalar(
        select(IndexChangeModel).where(
            IndexChangeModel.id == change_id,
            IndexChangeModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if change is None:
        raise CustomException(msg="指标申请不存在或已删除", code=RET.NOT_FOUND.code)
    return change


async def _context_change(db: AsyncSession, context: WorkflowContext) -> IndexChangeModel:
    return await _load_change(db, context.biz_id)


async def _instance_round(db: AsyncSession, context: WorkflowContext) -> int:
    instance = await workflow_instance_for_change(db, context.biz_id)
    return instance.round if instance is not None else 1


async def _terminal_operator(
    db: AsyncSession,
    change: IndexChangeModel,
    instance: ApprovalInstanceModel | None,
) -> CoreUserSchema:
    """终态操作人取引擎本轮最近一次已处理任务；没有任务时回退到申请人。"""
    if instance is not None:
        task = await db.scalar(
            select(WorkflowTaskModel)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status.in_((TASK_APPROVED, TASK_REJECTED)),
                WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(WorkflowTaskModel.acted_at.desc(), WorkflowTaskModel.id.desc())
            .limit(1)
        )
        operator_id = (task.updated_id or task.assignee_id) if task is not None else instance.updated_id
        if operator_id:
            user = await db.get(UserModel, operator_id)
            if user is not None:
                return CoreUserSchema(id=user.id, name=user.name)
        log = await db.scalar(
            select(ApprovalLogModel)
            .where(
                ApprovalLogModel.instance_id == instance.id,
                ApprovalLogModel.action.in_((ACTION_APPROVE, ACTION_REJECT)),
                ApprovalLogModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(ApprovalLogModel.id.desc())
            .limit(1)
        )
        if log is not None and log.operator_id:
            return CoreUserSchema(id=log.operator_id, name=log.operator_name)
    return CoreUserSchema(id=change.applicant_id or 0, name=change.applicant_name)


def _submitter(change: IndexChangeModel) -> PersonRef:
    roles = change.applicant_role_names or []
    return PersonRef(
        user_id=change.applicant_id,
        name=change.applicant_name,
        role_code=roles[0] if roles else None,
    )


def _operator(auth: AuthSchema) -> PersonRef:
    identity = auth.identity or {}
    return PersonRef(
        user_id=auth.user.id,
        name=auth.user.name,
        role_code=identity.get("role_code"),
        dept_id=identity.get("dept_id"),
    )


workflow_adapters[IndexChangeWorkflowAdapter.biz_type] = IndexChangeWorkflowAdapter()

__all__ = [
    "INDEX_BIZ_TYPE",
    "IndexChangeWorkflowAdapter",
    "act_index_change",
    "approval_round_count",
    "current_period_id",
    "enabled_index_workflow",
    "resubmit_index_change",
    "start_index_change_workflow",
    "workflow_instance_for_change",
]
