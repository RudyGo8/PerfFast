"""指标业务接入公共工作流：BusinessAdapter 与请求级引擎桥接。

四类业务（新增 / 变更 / 废弃 / 待确认指标收录）共用同一张申请单和同一个适配器；
流程定义按业务场景匹配（编码前缀 `index_create|index_update|index_delete|index_inclusion`），
未配置对应场景时直接拒绝，不静默回退旧三轮审批。

适配器只把已落库的申请翻译成流程上下文、校验业务状态，并在终态复用
`IndexChangeService` 的既有幂等落地能力；不复制查重、编号、版本或指标库逻辑。
"""

from __future__ import annotations

from collections import deque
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
    ApprovalNodeModel,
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
    NODE_STATUS_SKIPPED,
    TASK_APPROVED,
    TASK_PENDING,
    TASK_REJECTED,
)
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument, WorkflowNodeSchema
from app.modules.perf.constants import ROLE_PRESIDENT_OFFICE_OPS
from app.modules.system.user.model import UserModel

from .change_service import (
    IndexChangeService,
    append_history,
    current_period_id,
    validate_required_fields,
)
from .constants import (
    CHANGE_CREATE,
    CHANGE_DELETE,
    CHANGE_UPDATE,
    INDEX_BIZ_TYPE,
    STATUS_APPROVED,
    STATUS_PENDING_WORKFLOW,
    STATUS_REJECTED,
    STATUS_WITHDRAWN,
    WORKFLOW_SCENE_CODE_PREFIX,
    WORKFLOW_SCENE_INCLUSION,
    WORKFLOW_SCENE_LABEL,
    WORKFLOW_SCENES,
)
from .model import IndexChangeModel


# ==================== 场景与定义匹配 ====================
def change_scene(change: IndexChangeModel) -> str:
    """申请单 → 流程场景；收录候选与普通新增/变更/废弃分开匹配定义。"""
    if change.is_pending_inclusion:
        return WORKFLOW_SCENE_INCLUSION
    if change.change_type not in {CHANGE_CREATE, CHANGE_UPDATE, CHANGE_DELETE}:
        raise CustomException(msg=f"未知变更类型：{change.change_type}", code=RET.BAD_REQUEST.code)
    return change.change_type


def definition_matches_scene(code: str | None, scene: str) -> bool:
    """流程编码必须带场景前缀，避免把新增流程误用于废弃或收录。"""
    prefix = WORKFLOW_SCENE_CODE_PREFIX.get(scene)
    if not prefix or not code:
        return False
    return code == prefix or code.startswith(f"{prefix}_")


async def enabled_index_workflow(
    db: AsyncSession, scene: str
) -> tuple[WorkflowDefinitionModel, WorkflowVersionModel] | None:
    """返回指定场景唯一启用的指标流程；未配置时返回 None，由调用方明确拒绝。

    多个启用定义会让审批规则不可预期，直接拒绝而不是任选其一。编码前缀是场景
    匹配的唯一依据，不按名称、说明或更新时间猜测。
    """
    if scene not in WORKFLOW_SCENES:
        raise CustomException(msg=f"未知指标流程场景：{scene}", code=RET.BAD_REQUEST.code)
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
    matched = [definition for definition in definitions if definition_matches_scene(definition.code, scene)]
    if not matched:
        return None
    if len(matched) > 1:
        raise CustomException(msg=f"存在多个启用的{WORKFLOW_SCENE_LABEL[scene]}流程，请先停用多余流程", code=RET.CONFLICT.code)
    definition = matched[0]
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
        raise CustomException(msg=f"{WORKFLOW_SCENE_LABEL[scene]}流程尚未发布可运行版本", code=RET.CONFLICT.code)
    return definition, version


async def require_index_workflow(
    db: AsyncSession, scene: str
) -> tuple[WorkflowDefinitionModel, WorkflowVersionModel]:
    """新申请必须命中场景流程；缺失时拒绝，禁止回退旧审批规则。"""
    workflow = await enabled_index_workflow(db, scene)
    if workflow is None:
        prefix = WORKFLOW_SCENE_CODE_PREFIX[scene]
        raise CustomException(
            msg=f"未配置启用的{WORKFLOW_SCENE_LABEL[scene]}流程（流程编码需为 {prefix} 或以 {prefix}_ 开头）",
            code=RET.CONFLICT.code,
        )
    return workflow


def _approval_stats(document: WorkflowDefinitionDocument) -> tuple[int, dict[str, int]]:
    """审批轮次展示口径：路径上最多经过几个审批节点，以及每个节点在最短路径上的序号。

    定义里的互斥分支（如「协同发起 → 运营审批」与「运营发起 → 高管委审批」）不会同时执行，
    不能把两条分支的审批节点相加当总轮次。
    """
    nodes = {node.key: node for node in document.nodes}
    edges: dict[str, list[str]] = {}
    for edge in document.edges:
        edges.setdefault(edge.source, []).append(edge.target)
    start = next((node.key for node in document.nodes if node.type == NODE_START), None)
    if start is None:
        return 1, {}

    # 最短路径上的审批序号：BFS 首次到达即最少审批节点数。
    orders: dict[str, int] = {}
    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        key, count = queue.popleft()
        if key in visited:
            continue
        visited.add(key)
        node = nodes[key]
        if node.type == NODE_APPROVAL:
            orders[key] = count + 1
        passed = count + (1 if node.type == NODE_APPROVAL else 0)
        for target in edges.get(key, []):
            queue.append((target, passed))

    # 任意路径上的最大审批节点数：按 DAG 记忆化，遇到环直接返回自身，避免递归不收敛。
    memo: dict[str, int] = {}

    def longest(key: str, trail: frozenset[str]) -> int:
        if key in memo:
            return memo[key]
        node = nodes[key]
        own = 1 if node.type == NODE_APPROVAL else 0
        targets = [target for target in edges.get(key, []) if target not in trail]
        if not targets:
            memo[key] = own
            return own
        memo[key] = own + max(longest(target, trail | {key}) for target in targets)
        return memo[key]

    return max(1, longest(start, frozenset())), orders


def approval_round_count(version: WorkflowVersionModel) -> int:
    """流程在一条执行路径上的审批轮次，仅用于申请单进度展示。"""
    document = WorkflowDefinitionDocument.model_validate(version.definition_json or {})
    return _approval_stats(document)[0]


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
    scene = change_scene(change)
    if not definition_matches_scene(definition_code, scene):
        raise CustomException(msg="流程定义与申请场景不一致", code=RET.CONFLICT.code)
    engine = WorkflowRuntimeEngine.for_auth(auth)
    await engine.start(
        db,
        definition_code=definition_code,
        biz_type=INDEX_BIZ_TYPE,
        biz_id=change.id,
        submitter=_submitter(change),
        biz_title=_biz_title(change),
        period_id=period_id,
        dept_id=dept_id,
        # 同一申请可能被不同管理人员反复提交，幂等键必须区分提交次数。
        idempotency_key=f"index-change:{change.id}:submit:{change.submit_count}",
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


async def resubmit_index_change(
    db: AsyncSession,
    auth: AuthSchema,
    change: IndexChangeModel,
    *,
    history_action: str = "resubmit",
) -> int:
    """驳回后由申请人在同一实例上重提；沿用同一实例，保留上一轮节点与任务历史。"""
    instance = await workflow_instance_for_change(db, change.id)
    if instance is None:
        raise CustomException(msg="该申请未接入公共流程，无法重提；请重新发起", code=RET.CONFLICT.code)
    if change.applicant_id != auth.user.id:
        raise CustomException(msg="仅申请人可重新提交", code=RET.FORBIDDEN.code)
    if change.status != STATUS_REJECTED:
        raise CustomException(msg="仅已驳回的申请可重新提交", code=RET.CONFLICT.code)
    change.status = STATUS_PENDING_WORKFLOW
    change.submit_count += 1
    change.current_round = 1
    change.updated_id = auth.user.id
    append_history(
        change,
        history_action,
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
        idempotency_key=f"index-change:{change.id}:resubmit:{instance.round + 1}:{change.submit_count}",
    )
    change.current_round = 1
    return result.round


async def withdraw_index_change(
    db: AsyncSession,
    auth: AuthSchema,
    change: IndexChangeModel,
    *,
    reason: str | None = None,
) -> None:
    """申请人撤回本轮尚未处理的申请；已有人审批时由引擎拒绝。"""
    instance = await workflow_instance_for_change(db, change.id, pending_only=True)
    if instance is None:
        raise CustomException(msg="该申请没有进行中的审批流程", code=RET.CONFLICT.code)
    if change.applicant_id != auth.user.id:
        raise CustomException(msg="仅申请人可撤回", code=RET.FORBIDDEN.code)
    engine = WorkflowRuntimeEngine.for_auth(auth)
    await engine.withdraw(
        db,
        instance_id=instance.id,
        operator=_operator(auth),
        comment=reason,
        idempotency_key=f"index-change:{change.id}:withdraw:{instance.round}",
    )


# ==================== BusinessAdapter ====================
class IndexChangeWorkflowAdapter:
    """指标申请的业务适配器：新增/变更/废弃/待确认收录共用。"""

    biz_type = INDEX_BIZ_TYPE

    async def build_context(self, db: AsyncSession, instance_id: int) -> WorkflowContext:
        instance = await db.get(ApprovalInstanceModel, instance_id)
        if instance is None or instance.is_deleted or instance.biz_type != self.biz_type:
            raise CustomException(msg="流程实例与指标业务不匹配", code=RET.CONFLICT.code)
        change = await _load_change(db, instance.biz_id)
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
        after = change.after_data if isinstance(change.after_data, dict) else {}
        # 运行中的实例以实例责任部门为准：P2.6 存量实例可能仍以取数源作为责任部门，
        # 强行改成新列会让在途流程无法继续。
        responsible_dept = instance.dept_id or change.responsible_dept_id
        return WorkflowContext(
            biz_type=self.biz_type,
            biz_id=change.id,
            biz_title=_biz_title(change),
            period_id=instance.period_id or change.period_id,
            dept_id=responsible_dept,
            submitter=PersonRef(
                user_id=change.applicant_id,
                name=change.applicant_name,
                role_code=_initiator_role_code(change),
                dept_id=responsible_dept,
            ),
            business_creator=PersonRef(
                user_id=change.index_creator_id or change.applicant_id,
                name=change.index_creator_name or change.applicant_name,
                dept_id=responsible_dept,
            ),
            business_owner=None,
            previous_assignee=(
                PersonRef(user_id=previous.assignee_id, name=previous.assignee_name)
                if previous is not None
                else None
            ),
            variables={
                "change_no": change.change_no,
                "change_type": change.change_type,
                "change_scene": change_scene(change),
                "index_type": after.get("indexType"),
                "is_pending_inclusion": change.is_pending_inclusion,
                "source_dept_id": after.get("dataSourceId"),
                "responsible_dept_id": responsible_dept,
            },
        )

    async def validate_submit(self, db: AsyncSession, context: WorkflowContext) -> None:
        change = await _context_change(db, context)
        if change.status != STATUS_PENDING_WORKFLOW:
            raise CustomException(msg="申请状态不允许提交审批", code=RET.CONFLICT.code)
        if change.applicant_id != context.submitter.user_id:
            raise CustomException(msg="流程发起人与申请人不一致", code=RET.FORBIDDEN.code)
        if change.change_type in {CHANGE_UPDATE, CHANGE_DELETE} and change.index_id is None:
            raise CustomException(msg="变更/废弃申请缺少指标关联", code=RET.CONFLICT.code)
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
            "change_scene": change_scene(change),
            "index_name": change.index_name,
            "index_id": change.index_id,
            "responsible_dept_id": change.responsible_dept_id,
            "responsible_dept_name": change.responsible_dept_name,
            "index_creator_id": change.index_creator_id,
            "index_creator_name": change.index_creator_name,
            "applicant_identity": change.applicant_identity,
            "after_data": change.after_data,
        }

    async def on_node_enter(
        self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema
    ) -> None:
        change = await _context_change(db, context)
        if node.type == NODE_START:
            change.current_round = 1
            await _sync_total_rounds(db, change, context)
        elif node.type == NODE_APPROVAL:
            change.current_round = await _approval_order(db, context, node.key)
        await db.flush()

    async def on_node_complete(
        self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema
    ) -> None:
        if node.type != NODE_APPROVAL:
            return
        runtime_node = await _runtime_node(db, context, node.key)
        if runtime_node is not None and runtime_node.status == NODE_STATUS_SKIPPED:
            # 重复身份跳过不是一次审批通过，不写审批历史。
            return
        change = await _context_change(db, context)
        operator = await _node_operator(db, context, node.key)
        append_history(
            change,
            "approve",
            operator_id=operator.id,
            operator_name=operator.name,
            from_status=STATUS_PENDING_WORKFLOW,
            detail={"nodeKey": node.key, "nodeName": node.name},
        )
        change.updated_id = operator.id
        await db.flush()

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
            detail={"nodeKey": node.key, "nodeName": node.name},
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
        entries = list(change.approval_history or [])
        if entries and entries[-1].get("action") == "approve":
            # 每个审批节点已写入操作人；终态把最后一条标成最终状态，不重复记一次审批。
            entries[-1] = {**entries[-1], "status": STATUS_APPROVED}
            change.approval_history = entries
        else:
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
def _biz_title(change: IndexChangeModel) -> str:
    scene = change_scene(change)
    return f"{WORKFLOW_SCENE_LABEL[scene]}：{change.index_name or '未命名指标'}"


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


async def _instance_for_context(db: AsyncSession, context: WorkflowContext) -> ApprovalInstanceModel | None:
    return await workflow_instance_for_change(db, context.biz_id)


async def _sync_total_rounds(db: AsyncSession, change: IndexChangeModel, context: WorkflowContext) -> None:
    """启动时按实例定义快照校准总轮次，避免创建时与发布版本不一致。"""
    instance = await _instance_for_context(db, context)
    if instance is None or not instance.definition_snapshot:
        return
    document = WorkflowDefinitionDocument.model_validate(instance.definition_snapshot)
    change.total_rounds = _approval_stats(document)[0]


async def _approval_order(db: AsyncSession, context: WorkflowContext, node_key: str) -> int:
    instance = await _instance_for_context(db, context)
    if instance is None or not instance.definition_snapshot:
        return 1
    document = WorkflowDefinitionDocument.model_validate(instance.definition_snapshot)
    return _approval_stats(document)[1].get(node_key, 1)


async def _runtime_node(
    db: AsyncSession, context: WorkflowContext, node_key: str
) -> ApprovalNodeModel | None:
    """当前实例本轮的实际运行节点；定义节点 key 在实例内可能重复，取最新一条。"""
    instance = await _instance_for_context(db, context)
    if instance is None:
        return None
    return await db.scalar(
        select(ApprovalNodeModel)
        .where(
            ApprovalNodeModel.instance_id == instance.id,
            ApprovalNodeModel.node_key == node_key,
            ApprovalNodeModel.round == instance.round,
            ApprovalNodeModel.is_deleted.is_(False),  # noqa: E712
        )
        .order_by(ApprovalNodeModel.id.desc())
        .limit(1)
    )


async def _node_operator(db: AsyncSession, context: WorkflowContext, node_key: str) -> CoreUserSchema:
    """当前节点实际完成人：以运行任务为准，不用上下文里的发起人。"""
    instance = await _instance_for_context(db, context)
    if instance is not None:
        runtime_node = await _runtime_node(db, context, node_key)
        if runtime_node is not None:
            task = await db.scalar(
                select(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.node_id == runtime_node.id,
                    WorkflowTaskModel.status.in_((TASK_APPROVED, TASK_REJECTED)),
                    WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowTaskModel.acted_at.desc().nullslast(), WorkflowTaskModel.id.desc())
                .limit(1)
            )
            operator_id = (task.updated_id or task.assignee_id) if task is not None else runtime_node.assignee_id
            if operator_id:
                user = await db.get(UserModel, operator_id)
                return CoreUserSchema(id=operator_id, name=(user.name if user is not None else None))
            log = await db.scalar(
                select(ApprovalLogModel)
                .where(
                    ApprovalLogModel.instance_id == instance.id,
                    ApprovalLogModel.node_id == runtime_node.id,
                    ApprovalLogModel.action == ACTION_APPROVE,
                    ApprovalLogModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ApprovalLogModel.id.desc())
                .limit(1)
            )
            if log is not None and log.operator_id:
                return CoreUserSchema(id=log.operator_id, name=log.operator_name)
    return CoreUserSchema(id=context.submitter.user_id or 0, name=context.submitter.name)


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


def _initiator_role_code(change: IndexChangeModel) -> str | None:
    """发起人业务角色：显式切换身份优先；聚合会话下从角色快照取主角色。

    浏览器会话默认不携带单一生效身份（`auth.identity` 为空），`applicant_identity`
    里的 `roleCode` 因此可能为空；角色快照里包含总裁办运营时按运营发起处理，
    否则取排序后的第一个角色，保证「发起身份判断」分支稳定。
    """
    identity = change.applicant_identity if isinstance(change.applicant_identity, dict) else {}
    role_code = identity.get("roleCode")
    if role_code:
        return str(role_code)
    roles = change.applicant_role_names or []
    if ROLE_PRESIDENT_OFFICE_OPS in roles:
        return ROLE_PRESIDENT_OFFICE_OPS
    return str(roles[0]) if roles else None


def _submitter(change: IndexChangeModel) -> PersonRef:
    return PersonRef(
        user_id=change.applicant_id,
        name=change.applicant_name,
        role_code=_initiator_role_code(change),
        dept_id=change.responsible_dept_id,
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
    "change_scene",
    "current_period_id",
    "definition_matches_scene",
    "enabled_index_workflow",
    "require_index_workflow",
    "resubmit_index_change",
    "start_index_change_workflow",
    "workflow_instance_for_change",
]
