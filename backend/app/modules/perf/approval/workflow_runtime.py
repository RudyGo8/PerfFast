"""P2.2 公共工作流运行引擎。

持久化执行模型（借鉴 Flowable 执行树 / SpiffWorkflow task tree，但保持轻量）：
- `biz_approval_node` 的每一行是一次节点激活（令牌），`branch_key` 保存并行分支路径；
- `biz_workflow_task` 保存节点下每个候选人的待办，ANY/ALL/SINGLE 由任务集合驱动；
- 所有推进都在数据库行锁内完成，自动节点在同一事务内连续执行，人工节点落库后返回；
- 并行 JOIN 以“同一 split 的预期分支全部到达”为完成条件，只推进一次；
- 版本在启动时绑定 `definition_version_id`，运行使用 `definition_snapshot`，不受后续发布影响。

安全边界：
- 人员解析与权限校验必须由调用方注入；生产环境缺失时直接拒绝执行；
- SERVICE 节点只能调用注册表中的受控处理器，定义文件不包含可执行代码。
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from .interfaces import (
    BusinessAdapter,
    PermissionChecker,
    PersonRef,
    PersonResolver,
    ServiceHandler,
    TaskSnapshot,
    WorkflowContext,
)
from .model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)
from .runtime_schema import (
    WorkflowRuntimeInstanceOutSchema,
    WorkflowRuntimeNodeOutSchema,
    WorkflowRuntimeTaskOutSchema,
)
from .workflow_constants import (
    ACTION_APPROVE,
    ACTION_ARCHIVE,
    ACTION_CANCEL,
    ACTION_COMMENT,
    ACTION_CONFIRM,
    ACTION_EDIT,
    ACTION_REJECT,
    ACTION_RESUBMIT,
    ACTION_SIGN,
    ACTION_SUBMIT,
    ACTION_WITHDRAW,
    APPROVE_ALL,
    APPROVE_ANY,
    APPROVE_SINGLE,
    DEFINITION_ENABLED,
    EVENT_CC_SENT,
    EVENT_INSTANCE_FINISHED,
    EVENT_INSTANCE_STARTED,
    EVENT_INSTANCE_TERMINATED,
    EVENT_NODE_COMPLETED,
    EVENT_SERVICE_COMPLETED,
    EVENT_TASK_COMPLETED,
    EVENT_TASK_CREATED,
    INSTANCE_APPROVED,
    INSTANCE_PENDING,
    INSTANCE_REJECTED,
    INSTANCE_TERMINATED,
    INSTANCE_WITHDRAWN,
    NODE_APPROVAL,
    NODE_CC,
    NODE_CONDITION,
    NODE_CONFIRM,
    NODE_END,
    NODE_FILL,
    NODE_JOIN,
    NODE_PARALLEL,
    NODE_SERVICE,
    NODE_SIGN,
    NODE_START,
    NODE_STATUS_APPROVED,
    NODE_STATUS_CANCELLED,
    NODE_STATUS_PENDING,
    NODE_STATUS_REJECTED,
    NODE_STATUS_SKIPPED,
    NODE_STATUS_WAITING,
    OUTBOX_PENDING,
    REJECT_PREVIOUS,
    REJECT_START,
    REJECT_SUBMITTER,
    TASK_APPROVED,
    TASK_CANCELLED,
    TASK_PENDING,
    TASK_REJECTED,
    TASK_SKIPPED,
    VERSION_PUBLISHED,
)
from .workflow_identity import WorkflowPermissionChecker, WorkflowPersonResolver
from .workflow_registry import workflow_adapters, workflow_services
from .workflow_schema import (
    WorkflowConditionGroupSchema,
    WorkflowConditionSchema,
    WorkflowDefinitionDocument,
    WorkflowNodeSchema,
)
from .workflow_validation import validate_definition

# 任务动作白名单：转办/加签等未实现动作必须显式拒绝，不能默认按通过处理。
TASK_ACTIONS = frozenset(
    {
        ACTION_APPROVE,
        ACTION_SUBMIT,
        ACTION_CONFIRM,
        ACTION_SIGN,
        ACTION_REJECT,
        ACTION_COMMENT,
        ACTION_EDIT,
    }
)


@dataclass(frozen=True, slots=True)
class _Token:
    """一次待激活的节点令牌。"""

    node_key: str
    branch_key: str = ""
    parent_node_id: int | None = None


async def build_workflow_context(
    db: AsyncSession,
    adapter: BusinessAdapter,
    instance: ApprovalInstanceModel,
    variables: Mapping[str, Any] | None = None,
) -> WorkflowContext:
    """由业务适配器构建可信上下文；流程变量不能覆盖权限相关字段。

    待办中心等只读消费者复用同一函数，保证读取与执行使用同一身份口径。
    """
    context = await adapter.build_context(db, instance.id)
    if (
        (instance.dept_id is not None and instance.dept_id != context.dept_id)
        or (instance.period_id is not None and instance.period_id != context.period_id)
    ):
        raise CustomException(msg="流程周期或责任部门与业务对象不一致", code=RET.FORBIDDEN.code)
    stored = instance.payload_snapshot or {}
    merged = dict(stored.get("variables") or {})
    if variables:
        merged.update(variables)
    # 权限参数只由业务适配器提供，流程变量不能覆盖或补充。
    merged.pop("module", None)
    merged.pop("field_object", None)
    merged.update(context.variables)
    submitter = context.submitter
    if submitter.user_id != instance.submitter_id:
        submitter = PersonRef(user_id=instance.submitter_id)

    return replace(
        context,
        submitter=submitter,
        variables=merged,
        biz_type=context.biz_type or instance.biz_type,
        biz_id=context.biz_id or instance.biz_id,
    )


class WorkflowRuntimeEngine:
    """持久化工作流运行引擎。

    依赖通过构造器注入；生产环境必须同时提供 resolver 与 checker，否则拒绝任何执行。
    默认使用与流程定义管理共享的服务注册表，显式注入的 services 仅用于当前引擎。
    """

    def __init__(
        self,
        *,
        resolver: PersonResolver | None = None,
        checker: PermissionChecker | None = None,
        adapters: Mapping[str, BusinessAdapter] | None = None,
        services: Mapping[str, ServiceHandler] | None = None,
    ) -> None:
        self.resolver = resolver
        self.checker = checker
        # 未显式传入时直接引用全局注册表，业务模块注册一次即可被请求级引擎复用。
        self.adapters = workflow_adapters if adapters is None else dict(adapters)
        self.services = workflow_services if services is None else dict(services)

    @classmethod
    def for_auth(
        cls,
        auth: AuthSchema,
        *,
        adapters: Mapping[str, BusinessAdapter] | None = None,
        services: Mapping[str, ServiceHandler] | None = None,
    ) -> WorkflowRuntimeEngine:
        """使用当前请求的会话身份构造运行引擎。"""
        resolver = WorkflowPersonResolver()
        return cls(
            resolver=resolver,
            checker=WorkflowPermissionChecker(auth, resolver),
            adapters=adapters,
            services=services,
        )

    def register_adapter(self, adapter: BusinessAdapter) -> None:
        self.adapters[adapter.biz_type] = adapter

    def register_service(self, key: str, handler: ServiceHandler) -> None:
        self.services[key] = handler

    # ------------------------------------------------------------------ #
    # 公共入口
    # ------------------------------------------------------------------ #
    async def can_act_on_task(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        task: WorkflowTaskModel,
        operator: PersonRef,
        action: str,
    ) -> bool:
        """供业务页面按执行时的节点规则判断是否显示操作。"""
        self._require_dependencies()
        assert self.checker is not None
        if action not in ((node.operation_whitelist or {}).get("operations") or []):
            return False
        context = await self._build_context(db, self._adapter(instance.biz_type), instance, None)
        return await self.checker.check_task(
            db, task=self._task_snapshot(task, node), operator=operator, action=action, context=context
        )

    async def start(
        self,
        db: AsyncSession,
        *,
        definition_code: str,
        biz_type: str,
        biz_id: int,
        submitter: PersonRef,
        biz_title: str | None = None,
        period_id: int | None = None,
        dept_id: int | None = None,
        variables: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        round_no: int = 1,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """按启用定义的最新发布版本启动实例，并自动推进到首个等待节点。

        `round_no` 供同一业务单据在上一实例已通过后重新发起审批时指定，
        与 `(biz_type, biz_id, round)` 唯一键配合保留上一轮实例历史。
        """
        self._require_dependencies()
        adapter = self._adapter(biz_type)
        request_hash = self._request_hash(
            action=ACTION_SUBMIT,
            operator=submitter,
            extra={
                "definition_code": definition_code,
                "biz_type": biz_type,
                "biz_id": biz_id,
                "biz_title": biz_title,
                "period_id": period_id,
                "dept_id": dept_id,
                "variables": variables,
                "round_no": round_no,
            },
        )
        if idempotency_key:
            replayed = await self._idempotent_replay(
                db, key=idempotency_key, operator=submitter, action=ACTION_SUBMIT, request_hash=request_hash
            )
            if replayed is not None:
                return replayed

        definition, version, document = await self._resolve_definition(db, definition_code)
        if definition.biz_type != biz_type:
            raise CustomException(msg="流程定义与业务类型不一致", code=RET.PARAMERR.code)
        validation = validate_definition(document, registered_services=self.services.keys())
        if not validation.publishable:
            first = validation.issues[0]
            raise CustomException(msg=f"流程定义不可运行：{first.message}", code=RET.CONFLICT.code)
        self._validate_checksum(version, document)
        merged_variables = self._validate_variables(document, variables)

        now = datetime.now(UTC)
        instance = ApprovalInstanceModel(
            biz_type=biz_type,
            biz_id=biz_id,
            biz_title=biz_title,
            definition_id=definition.id,
            definition_version_id=version.id,
            period_id=period_id,
            dept_id=dept_id,
            definition_snapshot=version.definition_json,
            active_key=self._active_key(biz_type, biz_id),
            active_node_keys=[],
            status=INSTANCE_PENDING,
            current_seq=0,
            total_nodes=len(document.nodes),
            round=round_no,
            submitter_id=submitter.user_id,
            submitted_at=now,
            resubmit_policy=document.settings.resubmit_policy,
            version=0,
            created_id=submitter.user_id,
            updated_id=submitter.user_id,
        )
        db.add(instance)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="该业务对象已有进行中的流程", code=RET.CONFLICT.code) from exc

        context = await self._build_context(db, adapter, instance, merged_variables)
        # 请求未显式传入时，以业务适配器提供的周期/责任部门为准并落库。
        if instance.dept_id is None:
            instance.dept_id = context.dept_id
        if instance.period_id is None:
            instance.period_id = context.period_id
        await self._assert_instance_permission(
            db, action=ACTION_SUBMIT, operator=submitter, context=context
        )
        await adapter.validate_submit(db, context)
        snapshot = await adapter.snapshot(db, context)
        instance.payload_snapshot = {"business": snapshot, "variables": dict(merged_variables)}

        await self._emit(
            db,
            event_type=EVENT_INSTANCE_STARTED,
            instance=instance,
            payload={"instance_id": instance.id, "round": instance.round},
            dedup_key=f"instance:{instance.id}:started:{instance.round}",
        )
        start_node = next(node for node in document.nodes if node.type == NODE_START)
        await self._run_tokens(
            db,
            instance=instance,
            document=document,
            tokens=[_Token(start_node.key)],
            context=context,
            operator=submitter,
        )
        await self._write_log(
            db,
            instance=instance,
            action=ACTION_SUBMIT,
            operator=submitter,
            node_code=None,
            from_status=None,
            to_status=instance.status,
            comment=None,
            idempotency_key=idempotency_key,
            detail={"request_hash": request_hash},
        )
        await db.flush()
        return await self.detail(db, instance.id)

    async def act(
        self,
        db: AsyncSession,
        *,
        task_id: int,
        operator: PersonRef,
        action: str,
        comment: str | None = None,
        payload: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """处理待办任务，支持 SINGLE/ANY/ALL 与驳回。

        锁顺序固定为 实例 → 运行节点 → 任务；取得实例锁后再读取任务状态，
        保证 ANY 并发审批、ALL 并发审批与撤回互相串行，不会重复流转。
        """
        self._require_dependencies()
        peek = await self._load_task(db, task_id)
        instance = await self._lock_instance(db, peek.instance_id)
        request_hash = self._request_hash(
            action=action,
            operator=operator,
            task_id=task_id,
            extra={"comment": comment, "payload": payload},
        )
        if idempotency_key:
            replayed = await self._idempotent_replay(
                db, key=idempotency_key, operator=operator, action=action, request_hash=request_hash, task_id=task_id
            )
            if replayed is not None:
                return replayed
        if instance.status != INSTANCE_PENDING:
            raise CustomException(msg="流程已结束，无法继续处理", code=RET.CONFLICT.code)
        if action not in TASK_ACTIONS:
            raise CustomException(msg=f"暂不支持的节点操作：{action}", code=RET.FORBIDDEN.code)
        node = await self._load_node(db, peek.node_id, for_update=True)
        task = await self._load_task(db, task_id, for_update=True)
        if task.node_id != node.id:
            raise CustomException(msg="任务与节点不一致", code=RET.CONFLICT.code)
        if task.status != TASK_PENDING:
            raise CustomException(msg="该任务已处理，请勿重复提交", code=RET.CONFLICT.code)
        if task.round != instance.round:
            raise CustomException(msg="任务属于历史轮次，无法处理", code=RET.CONFLICT.code)
        document = await self._document(instance)
        node_def = self._node_def(document, node.node_key)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)

        await self._assert_task_permission(
            db, task=self._task_snapshot(task, node), operator=operator, action=action, context=context
        )
        allowed = (node.operation_whitelist or {}).get("operations") or []
        if action not in allowed:
            raise CustomException(msg=f"节点不允许操作：{action}", code=RET.FORBIDDEN.code)
        await adapter.validate_action(db, context=context, node=node_def, action=action, payload=payload)

        if action in {ACTION_COMMENT, ACTION_EDIT}:
            await self._write_log(
                db,
                instance=instance,
                action=action,
                operator=operator,
                node_code=node.node_key,
                node_id=node.id,
                task_id=task.id,
                round=instance.round,
                from_status=node.status,
                to_status=node.status,
                comment=comment,
                idempotency_key=idempotency_key,
                detail={"request_hash": request_hash},
            )
            await db.flush()
            return await self.detail(db, instance.id)

        now = datetime.now(UTC)
        task_status = TASK_REJECTED if action == ACTION_REJECT else TASK_APPROVED
        result = await db.execute(
            update(WorkflowTaskModel)
            .where(WorkflowTaskModel.id == task.id, WorkflowTaskModel.status == TASK_PENDING)
            .values(
                status=task_status,
                action=action,
                comment=comment,
                acted_at=now,
                version=task.version + 1,
                updated_id=operator.user_id,
            )
            .execution_options(synchronize_session="evaluate")
        )
        if result.rowcount != 1:
            raise CustomException(msg="该任务已处理，请勿重复提交", code=RET.CONFLICT.code)

        await self._emit(
            db,
            event_type=EVENT_TASK_COMPLETED,
            instance=instance,
            payload={"task_id": task.id, "node_id": node.id, "action": action, "operator_id": operator.user_id},
            dedup_key=f"task:{task.id}:{action}:{instance.round}",
        )

        if action == ACTION_REJECT:
            await self._reject_instance(
                db, instance=instance, node=node, node_def=node_def, document=document,
                context=context, operator=operator, comment=comment,
            )
        else:
            await self._complete_task_node(
                db,
                instance=instance,
                node=node,
                node_def=node_def,
                document=document,
                context=context,
                operator=operator,
                action=action,
                comment=comment,
            )
        await self._write_log(
            db,
            instance=instance,
            action=action,
            operator=operator,
            node_code=node.node_key,
            node_id=node.id,
            task_id=task.id,
            round=node.round,
            from_status=INSTANCE_PENDING,
            to_status=instance.status,
            comment=comment,
            idempotency_key=idempotency_key,
            detail={"request_hash": request_hash},
        )
        await self._refresh_active(instance, db)
        await self._maybe_finish(instance, db)
        await db.flush()
        return await self.detail(db, instance.id)

    async def resubmit(
        self,
        db: AsyncSession,
        *,
        instance_id: int,
        operator: PersonRef,
        idempotency_key: str | None = None,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """驳回后开启新一轮，保留上一轮全部节点/任务历史。

        驳回目标位于并行区域时，自动上提到最外层并行网关，恢复该区域全部分支，
        避免以孤立分支重提导致 JOIN 永远无法汇聚。
        """
        self._require_dependencies()
        instance = await self._lock_instance(db, instance_id)
        request_hash = self._request_hash(action=ACTION_RESUBMIT, operator=operator, instance_id=instance_id)
        if idempotency_key:
            replayed = await self._idempotent_replay(
                db, key=idempotency_key, operator=operator, action=ACTION_RESUBMIT, request_hash=request_hash
            )
            if replayed is not None:
                return replayed
        if instance.archived_at is not None:
            raise CustomException(msg="已归档流程不能重新提交", code=RET.CONFLICT.code)
        if instance.status != INSTANCE_REJECTED:
            raise CustomException(msg="仅已驳回的流程可重新提交", code=RET.CONFLICT.code)
        if instance.resubmit_policy != "allow":
            raise CustomException(msg="该流程驳回后不允许重新提交", code=RET.CONFLICT.code)
        document = await self._document(instance)
        max_rounds = document.settings.max_rounds
        if max_rounds is not None and instance.round >= max_rounds:
            raise CustomException(msg=f"已达到最大执行轮次：{max_rounds}", code=RET.CONFLICT.code)
        if instance.submitter_id != operator.user_id:
            raise CustomException(msg="仅提交人可重新提交", code=RET.FORBIDDEN.code)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        await self._assert_instance_permission(db, action=ACTION_RESUBMIT, operator=operator, context=context)
        await adapter.validate_submit(db, context)

        instance.round += 1
        instance.status = INSTANCE_PENDING
        instance.completed_at = None
        instance.active_key = self._active_key(instance.biz_type, instance.biz_id)
        instance.active_node_keys = []
        instance.updated_id = operator.user_id
        instance.version += 1
        try:
            await db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="该业务对象已有进行中的流程", code=RET.CONFLICT.code) from exc

        target = self._resubmit_target(document, instance.reject_target, instance.current_node_key)
        await self._run_tokens(
            db,
            instance=instance,
            document=document,
            tokens=[_Token(target)],
            context=context,
            operator=operator,
        )
        await self._write_log(
            db,
            instance=instance,
            action=ACTION_RESUBMIT,
            operator=operator,
            node_code=None,
            from_status=INSTANCE_REJECTED,
            to_status=instance.status,
            comment=None,
            idempotency_key=idempotency_key,
            detail={"request_hash": request_hash},
        )
        await self._emit(
            db,
            event_type=EVENT_INSTANCE_STARTED,
            instance=instance,
            payload={"instance_id": instance.id, "round": instance.round, "resubmit": True},
            dedup_key=f"instance:{instance.id}:started:{instance.round}",
        )
        await db.flush()
        return await self.detail(db, instance.id)

    async def withdraw(
        self,
        db: AsyncSession,
        *,
        instance_id: int,
        operator: PersonRef,
        comment: str | None = None,
        idempotency_key: str | None = None,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """提交人撤回尚未产生任何处理结果的本轮流程。"""
        self._require_dependencies()
        instance = await self._lock_instance(db, instance_id)
        request_hash = self._request_hash(
            action=ACTION_WITHDRAW, operator=operator, instance_id=instance_id, extra={"comment": comment}
        )
        if idempotency_key:
            replayed = await self._idempotent_replay(
                db, key=idempotency_key, operator=operator, action=ACTION_WITHDRAW, request_hash=request_hash
            )
            if replayed is not None:
                return replayed
        if instance.status != INSTANCE_PENDING:
            raise CustomException(msg="流程已结束，无法撤回", code=RET.CONFLICT.code)
        if instance.submitter_id != operator.user_id:
            raise CustomException(msg="仅提交人可撤回", code=RET.FORBIDDEN.code)
        acted = (
            await db.execute(
                select(func.count())
                .select_from(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.status.in_((TASK_APPROVED, TASK_REJECTED)),
                )
            )
        ).scalar() or 0
        if acted:
            raise CustomException(msg="审批已推进，无法撤回", code=RET.CONFLICT.code)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        await self._assert_instance_permission(db, action=ACTION_WITHDRAW, operator=operator, context=context)
        await self._cancel_active(db, instance, operator, status=NODE_STATUS_CANCELLED, task_status=TASK_CANCELLED)
        await self._terminate_instance(
            db,
            instance=instance,
            operator=operator,
            status=INSTANCE_WITHDRAWN,
            context=context,
            reason=comment,
        )
        await self._write_log(
            db,
            instance=instance,
            action=ACTION_WITHDRAW,
            operator=operator,
            node_code=None,
            from_status=INSTANCE_PENDING,
            to_status=INSTANCE_WITHDRAWN,
            comment=comment,
            idempotency_key=idempotency_key,
            detail={"request_hash": request_hash},
        )
        await db.flush()
        return await self.detail(db, instance.id)

    async def cancel(
        self,
        db: AsyncSession,
        *,
        instance_id: int,
        operator: PersonRef,
        reason: str | None = None,
        idempotency_key: str | None = None,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """业务方取消未完成实例（终态 terminated）。"""
        self._require_dependencies()
        instance = await self._lock_instance(db, instance_id)
        request_hash = self._request_hash(
            action=ACTION_CANCEL, operator=operator, instance_id=instance_id, extra={"reason": reason}
        )
        if idempotency_key:
            replayed = await self._idempotent_replay(
                db, key=idempotency_key, operator=operator, action=ACTION_CANCEL, request_hash=request_hash
            )
            if replayed is not None:
                return replayed
        if instance.status != INSTANCE_PENDING:
            raise CustomException(msg="流程已结束，无法取消", code=RET.CONFLICT.code)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        await self._assert_instance_permission(db, action=ACTION_CANCEL, operator=operator, context=context)
        await self._cancel_active(db, instance, operator, status=NODE_STATUS_CANCELLED, task_status=TASK_CANCELLED)
        await self._terminate_instance(
            db,
            instance=instance,
            operator=operator,
            status=INSTANCE_TERMINATED,
            context=context,
            reason=reason,
        )
        await self._write_log(
            db,
            instance=instance,
            action=ACTION_CANCEL,
            operator=operator,
            node_code=None,
            from_status=INSTANCE_PENDING,
            to_status=INSTANCE_TERMINATED,
            comment=reason,
            idempotency_key=idempotency_key,
            detail={"request_hash": request_hash},
        )
        await db.flush()
        return await self.detail(db, instance.id)

    async def terminate(
        self,
        db: AsyncSession,
        *,
        instance_id: int,
        operator: PersonRef,
        reason: str,
    ) -> WorkflowRuntimeInstanceOutSchema:
        """强制终止（与取消同语义，保留 reason）。"""
        return await self.cancel(db, instance_id=instance_id, operator=operator, reason=reason)

    async def get_definition(self, db: AsyncSession, definition_code: str) -> WorkflowDefinitionDocument | None:
        """读取当前启用定义的最新发布文档。"""
        try:
            _, _, document = await self._resolve_definition(db, definition_code)
        except CustomException:
            return None
        return document

    async def archive(self, db: AsyncSession, *, instance_id: int, operator: PersonRef) -> WorkflowRuntimeInstanceOutSchema:
        """仅终态实例可归档；归档不改变审批历史。"""
        self._require_dependencies()
        instance = await self._lock_instance(db, instance_id)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        await self._assert_instance_permission(db, action=ACTION_ARCHIVE, operator=operator, context=context)
        if instance.status not in {INSTANCE_APPROVED, INSTANCE_REJECTED, INSTANCE_WITHDRAWN, INSTANCE_TERMINATED}:
            raise CustomException(msg="仅终态流程可归档", code=RET.CONFLICT.code)
        if instance.archived_at is None:
            instance.archived_at = datetime.now(UTC)
            instance.archived_id = operator.user_id
            instance.updated_id = operator.user_id
            await db.flush()
        return await self.detail(db, instance.id)

    async def resume(self, db: AsyncSession, *, instance_id: int) -> WorkflowRuntimeInstanceOutSchema:
        """恢复未完成实例：重查持久化状态并推进遗留的自动节点/JOIN。"""
        self._require_dependencies()
        instance = await self._lock_instance(db, instance_id)
        if instance.status != INSTANCE_PENDING:
            return await self.detail(db, instance.id)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        document = await self._document(instance)
        waiting = (
            await db.execute(
                select(ApprovalNodeModel).where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.status.in_((NODE_STATUS_WAITING, NODE_STATUS_PENDING)),
                )
            )
        ).scalars().all()
        tokens = [
            _Token(node.node_key or "", node.branch_key, node.parent_node_id)
            for node in waiting
            if node.node_type in {NODE_START, NODE_END, NODE_CONDITION, NODE_PARALLEL, NODE_JOIN, NODE_CC, NODE_SERVICE}
        ]
        if tokens:
            await self._run_tokens(db, instance=instance, document=document, tokens=tokens, context=context, operator=None)
        await self._refresh_active(instance, db)
        await self._maybe_finish(instance, db)
        await db.flush()
        return await self.detail(db, instance.id)

    async def detail(self, db: AsyncSession, instance_id: int) -> WorkflowRuntimeInstanceOutSchema:
        """实例运行详情（节点 + 任务，不含定义全文）。"""
        instance = await self._load_instance(db, instance_id)
        nodes = (
            await db.execute(
                select(ApprovalNodeModel)
                .where(ApprovalNodeModel.instance_id == instance.id)
                .order_by(ApprovalNodeModel.id.asc())
            )
        ).scalars().all()
        tasks = (
            await db.execute(
                select(WorkflowTaskModel)
                .where(WorkflowTaskModel.instance_id == instance.id)
                .order_by(WorkflowTaskModel.id.asc())
            )
        ).scalars().all()
        active = instance.active_node_keys
        if isinstance(active, dict):
            active = active.get("keys", [])
        return WorkflowRuntimeInstanceOutSchema(
            id=instance.id,
            uuid=instance.uuid,
            created_time=instance.created_time,
            updated_time=instance.updated_time,
            is_deleted=instance.is_deleted,
            deleted_time=instance.deleted_time,
            biz_type=instance.biz_type,
            biz_id=instance.biz_id,
            biz_title=instance.biz_title,
            definition_id=instance.definition_id,
            definition_version_id=instance.definition_version_id,
            period_id=instance.period_id,
            dept_id=instance.dept_id,
            status=instance.status,
            round=instance.round,
            current_node_key=instance.current_node_key,
            active_node_keys=list(active or []),
            reject_target=instance.reject_target,
            submitted_at=instance.submitted_at,
            completed_at=instance.completed_at,
            archived_at=instance.archived_at,
            nodes=[WorkflowRuntimeNodeOutSchema.model_validate(node) for node in nodes],
            tasks=[WorkflowRuntimeTaskOutSchema.model_validate(task) for task in tasks],
        )

    # ------------------------------------------------------------------ #
    # 节点执行
    # ------------------------------------------------------------------ #
    async def _run_tokens(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        document: WorkflowDefinitionDocument,
        tokens: Sequence[_Token],
        context: WorkflowContext,
        operator: PersonRef | None,
    ) -> None:
        nodes = {node.key: node for node in document.nodes}
        queue: deque[_Token] = deque(tokens)
        guard = 0
        while queue:
            guard += 1
            if guard > len(document.nodes) * 50 + 100:
                raise CustomException(msg="流程推进次数异常，可能存在环", code=RET.SERVERERR.code)
            token = queue.popleft()
            node_def = nodes.get(token.node_key)
            if node_def is None:
                raise CustomException(msg=f"流程节点不存在：{token.node_key}", code=RET.SERVERERR.code)
            existing = await self._find_node(db, instance.id, node_def.key, token.branch_key, instance.round)
            if existing is not None and existing.status in {
                NODE_STATUS_APPROVED,
                NODE_STATUS_REJECTED,
                NODE_STATUS_SKIPPED,
                NODE_STATUS_CANCELLED,
            }:
                continue
            node = existing or await self._create_node(
                db,
                instance=instance,
                node_def=node_def,
                branch_key=token.branch_key,
                parent_node_id=token.parent_node_id,
                operator=operator,
            )
            if (
                existing is not None
                and node_def.type in {NODE_FILL, NODE_CONFIRM, NODE_APPROVAL, NODE_SIGN}
                and node.status in {NODE_STATUS_PENDING, NODE_STATUS_WAITING}
            ):
                continue
            if node_def.type == NODE_JOIN:
                await self._handle_join(
                    db,
                    instance=instance,
                    document=document,
                    node_def=node_def,
                    node=node,
                    token=token,
                    context=context,
                    operator=operator,
                    queue=queue,
                )
                continue
            await self._execute_node(
                db,
                instance=instance,
                document=document,
                node_def=node_def,
                node=node,
                context=context,
                operator=operator,
                queue=queue,
                parent_node_id=token.parent_node_id,
            )
        await self._refresh_active(instance, db)
        await self._maybe_finish(instance, db)

    async def _maybe_finish(self, instance: ApprovalInstanceModel, db: AsyncSession) -> None:
        if instance.status != INSTANCE_PENDING:
            return
        active = (
            await db.execute(
                select(func.count())
                .select_from(ApprovalNodeModel)
                .where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.status.in_((NODE_STATUS_WAITING, NODE_STATUS_PENDING)),
                )
            )
        ).scalar() or 0
        if active:
            return
        pending = (
            await db.execute(
                select(func.count())
                .select_from(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.status == TASK_PENDING,
                )
            )
        ).scalar() or 0
        if pending:
            return
        ended = (
            await db.execute(
                select(func.count())
                .select_from(ApprovalNodeModel)
                .where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.node_type == NODE_END,
                    ApprovalNodeModel.status == NODE_STATUS_APPROVED,
                )
            )
        ).scalar() or 0
        if not ended:
            raise CustomException(msg="流程未到达 END 节点，拒绝置为通过", code=RET.SERVERERR.code)
        await self._finish_approved(instance, db)

    async def _execute_node(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        document: WorkflowDefinitionDocument,
        node_def: WorkflowNodeSchema,
        node: ApprovalNodeModel,
        context: WorkflowContext,
        operator: PersonRef | None,
        queue: deque[_Token],
        parent_node_id: int | None,
    ) -> None:
        adapter = self._adapter(instance.biz_type)
        if node.status == NODE_STATUS_WAITING:
            node.status = NODE_STATUS_PENDING
            node.entered_at = node.entered_at or datetime.now(UTC)
            await db.flush()
        await adapter.on_node_enter(db, context, node_def)

        if node_def.type == NODE_START:
            await self._complete_node(db, instance, node, node_def, context, operator)
            self._queue_next(queue, document, node_def, node.branch_key, parent_node_id)
        elif node_def.type == NODE_END:
            await self._complete_node(db, instance, node, node_def, context, operator)
        elif node_def.type == NODE_PARALLEL:
            await self._complete_node(db, instance, node, node_def, context, operator)
            for edge in self._outgoing(document, node_def.key):
                child_branch = f"{node.branch_key}/{edge.key}" if node.branch_key else edge.key
                queue.append(_Token(edge.target, child_branch, node.id))
        elif node_def.type == NODE_CONDITION:
            edge = self._select_condition(document, node_def, context)
            await self._complete_node(
                db, instance, node, node_def, context, operator, detail={"edge": edge.key}
            )
            if edge is not None:
                queue.append(_Token(edge.target, node.branch_key, parent_node_id))
        elif node_def.type == NODE_CC:
            recipients = await self._resolve_handlers(db, node_def, context)
            if not recipients:
                raise CustomException(msg=f"CC 节点 {node_def.key} 未解析到抄送人", code=RET.SERVERERR.code)
            await self._complete_node(
                db,
                instance,
                node,
                node_def,
                context,
                operator,
                detail={"recipients": [person.user_id for person in recipients]},
            )
            await self._emit(
                db,
                event_type=EVENT_CC_SENT,
                instance=instance,
                payload={
                    "node_id": node.id,
                    "node_key": node_def.key,
                    "recipients": [
                        {"user_id": person.user_id, "name": person.name, "role": person.role_code}
                        for person in recipients
                    ],
                },
                dedup_key=f"cc:{node.id}",
            )
            self._queue_next(queue, document, node_def, node.branch_key, parent_node_id)
        elif node_def.type == NODE_SERVICE:
            service_key = str(node_def.config.get("service") or "")
            handler = self.services.get(service_key)
            if handler is None:
                raise CustomException(msg=f"未注册的流程服务：{service_key}", code=RET.SERVERERR.code)
            result = await handler.execute(
                db,
                context=context,
                node=node_def,
                payload=node_def.config.get("params"),
                idempotency_key=f"service:{node.id}",
            )
            await self._complete_node(
                db, instance, node, node_def, context, operator, detail={"service": service_key, "result": result}
            )
            await self._emit(
                db,
                event_type=EVENT_SERVICE_COMPLETED,
                instance=instance,
                payload={"node_id": node.id, "service": service_key, "result": result},
                dedup_key=f"service:{node.id}",
            )
            self._queue_next(queue, document, node_def, node.branch_key, parent_node_id)
        else:
            await self._activate_human(
                db, instance, node, node_def, context, operator, queue, parent_node_id
            )

    async def _activate_human(
        self,
        db: AsyncSession,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        node_def: WorkflowNodeSchema,
        context: WorkflowContext,
        operator: PersonRef | None,
        queue: deque[_Token],
        parent_node_id: int | None,
    ) -> None:
        candidates = await self._resolve_handlers(db, node_def, context)
        if not candidates:
            raise CustomException(msg=f"节点 {node_def.key} 未解析到处理人，拒绝执行", code=RET.SERVERERR.code)
        if node_def.skip_duplicate and node_def.type == NODE_APPROVAL:
            acted = await self._previous_actors(db, instance)
            remaining = [person for person in candidates if person.user_id not in acted]
            if not remaining and candidates and all(
                person.user_id == instance.submitter_id for person in candidates
            ):
                # 没有其他审批人时保留发起人本人：必须显式审批并留痕，绝不静默跳过。
                remaining = candidates
            candidates = remaining
        if not candidates:
            node.comment = "重复身份，跳过审批"
            await self._complete_node(
                db, instance, node, node_def, context, operator, status=NODE_STATUS_SKIPPED
            )
            self._queue_next(queue, await self._document(instance), node_def, node.branch_key, parent_node_id)
            return
        mode = node_def.approve_mode or APPROVE_ANY
        if node_def.type == NODE_SIGN and node_def.skip_duplicate:
            raise CustomException(msg="签署节点不允许重复身份跳过", code=RET.SERVERERR.code)
        if mode == APPROVE_SINGLE and len(candidates) > 1:
            raise CustomException(msg=f"节点 {node_def.key} 为单人节点但解析到多个处理人", code=RET.SERVERERR.code)
        node.status = NODE_STATUS_PENDING
        node.approve_mode = mode
        node.handler_snapshot = {
            "rule": node_def.handler.model_dump(mode="json") if node_def.handler else None,
            "candidates": [
                {"user_id": person.user_id, "name": person.name, "role_code": person.role_code}
                for person in candidates
            ],
        }
        node.operation_whitelist = {"operations": list(node_def.operations)}
        node.entered_at = node.entered_at or datetime.now(UTC)
        for person in candidates:
            await self._create_task(db, instance, node, person)
        await db.flush()
        await self._refresh_active(instance, db)

    async def _handle_join(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        document: WorkflowDefinitionDocument,
        node_def: WorkflowNodeSchema,
        node: ApprovalNodeModel,
        token: _Token,
        context: WorkflowContext,
        operator: PersonRef | None,
        queue: deque[_Token],
    ) -> None:
        parent_path = token.branch_key.rsplit("/", 1)[0] if "/" in token.branch_key else ""
        split_key = self._matching_parallel(document, node_def.key)
        split_row = (
            await db.execute(
                select(ApprovalNodeModel).where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.node_key == split_key,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.branch_key == parent_path,
                )
            )
        ).scalars().first()
        if split_row is None:
            raise CustomException(msg=f"JOIN {node_def.key} 找不到对应并行网关", code=RET.SERVERERR.code)
        node.status = NODE_STATUS_WAITING
        node.parent_node_id = node.parent_node_id or split_row.id
        node.entered_at = node.entered_at or datetime.now(UTC)
        await db.flush()

        expected = [
            f"{parent_path}/{edge.key}" if parent_path else edge.key
            for edge in self._outgoing(document, split_key)
        ]
        arrivals = (
            await db.execute(
                select(ApprovalNodeModel).where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.node_key == node_def.key,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.branch_key.in_(expected),
                )
            )
        ).scalars().all()
        arrived = {row.branch_key for row in arrivals if row.status in {NODE_STATUS_WAITING, NODE_STATUS_APPROVED}}
        if len(arrived) < len(expected):
            await self._refresh_active(instance, db)
            return

        now = datetime.now(UTC)
        for row in arrivals:
            if row.status == NODE_STATUS_WAITING:
                row.status = NODE_STATUS_APPROVED
                row.completed_at = now
                row.acted_at = now
                row.updated_id = operator.user_id if operator else row.updated_id
        await db.flush()
        await self._emit(
            db,
            event_type=EVENT_NODE_COMPLETED,
            instance=instance,
            payload={"node_id": node.id, "node_key": node_def.key, "branch_key": parent_path},
            dedup_key=f"node:{node.id}:completed",
        )
        adapter = self._adapter(instance.biz_type)
        await adapter.on_node_complete(db, context, node_def)
        for edge in self._outgoing(document, node_def.key):
            queue.append(_Token(edge.target, parent_path, split_row.parent_node_id))
        await self._refresh_active(instance, db)

    # ------------------------------------------------------------------ #
    # 任务完成/驳回
    # ------------------------------------------------------------------ #
    async def _complete_task_node(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        node_def: WorkflowNodeSchema,
        document: WorkflowDefinitionDocument,
        context: WorkflowContext,
        operator: PersonRef,
        action: str,
        comment: str | None,
    ) -> None:
        mode = node.approve_mode or APPROVE_ANY
        if mode == APPROVE_ALL:
            remaining = (
                await db.execute(
                    select(func.count())
                    .select_from(WorkflowTaskModel)
                    .where(
                        WorkflowTaskModel.node_id == node.id,
                        WorkflowTaskModel.round == instance.round,
                        WorkflowTaskModel.status == TASK_PENDING,
                    )
                )
            ).scalar() or 0
            if remaining:
                await self._refresh_active(instance, db)
                return
        else:
            await db.execute(
                update(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.node_id == node.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.status == TASK_PENDING,
                )
                .values(status=TASK_SKIPPED, action="skipped", updated_id=operator.user_id)
                .execution_options(synchronize_session="evaluate")
            )
        await self._complete_node(db, instance, node, node_def, context, operator, detail={"action": action})
        await self._queue_next_for_completed(
            db, instance, document, node_def, node.branch_key
        )

    async def _queue_next_for_completed(
        self,
        db: AsyncSession,
        instance: ApprovalInstanceModel,
        document: WorkflowDefinitionDocument,
        node_def: WorkflowNodeSchema,
        branch_key: str,
    ) -> None:
        queue: deque[_Token] = deque()
        parent_id = None
        if node_def.type in {NODE_PARALLEL, NODE_JOIN}:
            node = await self._find_node(db, instance.id, node_def.key, branch_key, instance.round)
            parent_id = node.parent_node_id if node else None
        self._queue_next(queue, document, node_def, branch_key, parent_id)
        if queue:
            adapter = self._adapter(instance.biz_type)
            context = await self._build_context(db, adapter, instance, None)
            await self._run_tokens(
                db, instance=instance, document=document, tokens=list(queue), context=context, operator=None
            )

    async def _activate_return_node(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        document: WorkflowDefinitionDocument,
        target: str,
        context: WorkflowContext,
        operator: PersonRef,
    ) -> None:
        """锁定实例后开启新轮次，保留原轮次节点与任务，直接生成退回节点的待办。"""
        limit = document.settings.max_rounds
        if limit is not None and instance.round >= limit:
            raise CustomException(msg=f"已达到最大执行轮次：{limit}", code=RET.CONFLICT.code)
        instance.round += 1
        instance.reject_target = target
        instance.updated_id = operator.user_id
        instance.version += 1
        await db.flush()
        await self._run_tokens(
            db, instance=instance, document=document, tokens=[_Token(target)], context=context, operator=operator
        )

    async def _reject_instance(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        node_def: WorkflowNodeSchema,
        document: WorkflowDefinitionDocument,
        context: WorkflowContext,
        operator: PersonRef,
        comment: str | None,
    ) -> None:
        now = datetime.now(UTC)
        node.status = NODE_STATUS_REJECTED
        node.completed_at = now
        node.acted_at = now
        node.comment = comment
        node.updated_id = operator.user_id
        await self._cancel_active(db, instance, operator, status=NODE_STATUS_CANCELLED, task_status=TASK_CANCELLED)
        adapter = self._adapter(instance.biz_type)
        # 仅业务明确允许的节点对直接退回。其余驳回仍终止本轮，等待原提交人重提。
        if node.reject_to and (node.node_key, node.reject_to) in getattr(adapter, "direct_return_edges", ()):
            await adapter.on_reject(db, context=context, node=node_def, reason=comment)
            await self._activate_return_node(
                db, instance=instance, document=document, target=node.reject_to, context=context, operator=operator
            )
            return

        instance.status = INSTANCE_REJECTED
        instance.completed_at = now
        instance.active_key = None
        instance.active_node_keys = []
        instance.reject_target = node.reject_to or REJECT_START
        instance.current_node_key = node.node_key
        instance.updated_id = operator.user_id
        instance.version += 1
        await db.flush()
        await adapter.on_reject(db, context=context, node=node_def, reason=comment)
        await adapter.on_terminal(db, context, INSTANCE_REJECTED)
        await self._emit(
            db,
            event_type=EVENT_INSTANCE_FINISHED,
            instance=instance,
            payload={"instance_id": instance.id, "status": INSTANCE_REJECTED, "round": instance.round},
            dedup_key=f"instance:{instance.id}:finished:{instance.round}",
        )

    async def _terminate_instance(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        operator: PersonRef,
        status: str,
        context: WorkflowContext,
        reason: str | None,
    ) -> None:
        now = datetime.now(UTC)
        instance.status = status
        instance.completed_at = now
        instance.active_key = None
        instance.active_node_keys = []
        instance.current_node_key = None
        instance.updated_id = operator.user_id
        instance.version += 1
        await db.flush()
        adapter = self._adapter(instance.biz_type)
        await adapter.on_cancel(db, context=context, reason=reason)
        await adapter.on_terminal(db, context, status)
        await self._emit(
            db,
            event_type=EVENT_INSTANCE_TERMINATED,
            instance=instance,
            payload={"instance_id": instance.id, "status": status, "reason": reason},
            dedup_key=f"instance:{instance.id}:terminated:{instance.round}",
        )

    async def _cancel_active(
        self,
        db: AsyncSession,
        instance: ApprovalInstanceModel,
        operator: PersonRef,
        *,
        status: str,
        task_status: str,
    ) -> None:
        # 与 act 保持同一锁顺序：实例锁内先节点、后任务。
        await db.execute(
            update(ApprovalNodeModel)
            .where(
                ApprovalNodeModel.instance_id == instance.id,
                ApprovalNodeModel.round == instance.round,
                ApprovalNodeModel.status.in_((NODE_STATUS_WAITING, NODE_STATUS_PENDING)),
            )
            .values(status=status, completed_at=datetime.now(UTC), updated_id=operator.user_id)
            .execution_options(synchronize_session="evaluate")
        )
        await db.execute(
            update(WorkflowTaskModel)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status == TASK_PENDING,
            )
            .values(status=task_status, updated_id=operator.user_id)
            .execution_options(synchronize_session="evaluate")
        )
        instance.active_node_keys = []

    # ------------------------------------------------------------------ #
    # 状态/持久化辅助
    # ------------------------------------------------------------------ #
    async def _create_node(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        node_def: WorkflowNodeSchema,
        branch_key: str,
        parent_node_id: int | None,
        operator: PersonRef | None,
    ) -> ApprovalNodeModel:
        node = ApprovalNodeModel(
            instance_id=instance.id,
            seq=await self._next_seq(db, instance.id),
            node_code=node_def.key[:50],
            node_key=node_def.key,
            node_type=node_def.type,
            branch_key=branch_key,
            parent_node_id=parent_node_id,
            node_name=node_def.name,
            approve_mode=node_def.approve_mode,
            status=NODE_STATUS_PENDING,
            round=instance.round,
            reject_to=node_def.reject_to,
            entered_at=datetime.now(UTC),
            created_id=operator.user_id if operator else instance.submitter_id,
            updated_id=operator.user_id if operator else instance.submitter_id,
        )
        db.add(node)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="节点已激活，请勿重复执行", code=RET.CONFLICT.code) from exc
        return node

    async def _create_task(
        self,
        db: AsyncSession,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        person: PersonRef,
    ) -> WorkflowTaskModel:
        if person.user_id is not None:
            candidate_key = f"user:{person.user_id}"
        elif person.role_code:
            candidate_key = f"role:{person.role_code}"
        else:
            raise CustomException(msg="处理人解析结果缺少用户或角色", code=RET.SERVERERR.code)
        task = WorkflowTaskModel(
            instance_id=instance.id,
            node_id=node.id,
            candidate_key=candidate_key[:128],
            assignee_id=person.user_id,
            assignee_name=person.name,
            assignee_role=person.role_code,
            status=TASK_PENDING,
            round=instance.round,
            snapshot={
                "node_key": node.node_key,
                "user_id": person.user_id,
                "name": person.name,
                "role_code": person.role_code,
                "dept_id": person.dept_id,
            },
            version=0,
            created_id=instance.submitter_id,
            updated_id=instance.submitter_id,
        )
        db.add(task)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="任务已生成，请勿重复执行", code=RET.CONFLICT.code) from exc
        await self._emit(
            db,
            event_type=EVENT_TASK_CREATED,
            instance=instance,
            payload={"task_id": task.id, "node_id": node.id, "recipient_id": task.assignee_id},
            dedup_key=f"task:{task.id}:created",
        )
        return task

    async def _complete_node(
        self,
        db: AsyncSession,
        instance: ApprovalInstanceModel,
        node: ApprovalNodeModel,
        node_def: WorkflowNodeSchema,
        context: WorkflowContext,
        operator: PersonRef | None,
        *,
        detail: dict[str, Any] | None = None,
        status: str = NODE_STATUS_APPROVED,
    ) -> None:
        now = datetime.now(UTC)
        node.status = status
        node.completed_at = now
        node.acted_at = node.acted_at or now
        node.updated_id = operator.user_id if operator else node.updated_id
        await db.flush()
        adapter = self._adapter(instance.biz_type)
        await adapter.on_node_complete(db, context, node_def)
        await self._emit(
            db,
            event_type=EVENT_NODE_COMPLETED,
            instance=instance,
            payload={"node_id": node.id, "node_key": node_def.key, "branch_key": node.branch_key, "detail": detail},
            dedup_key=f"node:{node.id}:completed",
        )
        await self._refresh_active(instance, db)

    def _queue_next(
        self,
        queue: deque[_Token],
        document: WorkflowDefinitionDocument,
        node_def: WorkflowNodeSchema,
        branch_key: str,
        parent_node_id: int | None,
    ) -> None:
        if node_def.type in {NODE_END, NODE_JOIN, NODE_PARALLEL, NODE_CONDITION}:
            return
        outgoing = self._outgoing(document, node_def.key)
        if node_def.type in {NODE_APPROVAL, NODE_FILL, NODE_CONFIRM, NODE_SIGN, NODE_CC, NODE_SERVICE, NODE_START}:
            for edge in outgoing:
                queue.append(_Token(edge.target, branch_key, parent_node_id))

    def _select_condition(
        self, document: WorkflowDefinitionDocument, node_def: WorkflowNodeSchema, context: WorkflowContext
    ):
        edges = sorted(self._outgoing(document, node_def.key), key=lambda item: (item.priority, item.key))
        default = None
        for edge in edges:
            if edge.is_default:
                default = edge
                continue
            if self._evaluate(edge.condition, context):
                return edge
        return default

    def _evaluate(self, condition: Any, context: WorkflowContext) -> bool:
        if condition is None:
            return False
        if isinstance(condition, WorkflowConditionGroupSchema):
            if condition.logic == "all":
                return all(self._evaluate(child, context) for child in condition.conditions)
            return any(self._evaluate(child, context) for child in condition.conditions)
        assert isinstance(condition, WorkflowConditionSchema)
        value = self._context_value(context, condition.field)
        expected = condition.value
        op = condition.op
        if op == "exists":
            return value is not None
        if op == "empty":
            return value in (None, "", [], {})
        if op == "eq":
            return value == expected
        if op == "ne":
            return value != expected
        if op == "in":
            return value in (expected or [])
        if op == "not_in":
            return value not in (expected or [])
        if value is None:
            return False
        try:
            if op == "gt":
                return value > expected
            if op == "gte":
                return value >= expected
            if op == "lt":
                return value < expected
            if op == "lte":
                return value <= expected
        except TypeError:
            return False
        return False

    @staticmethod
    def _context_value(context: WorkflowContext, field: str) -> Any:
        if field.startswith("vars."):
            return context.variables.get(field.split(".", 1)[1])
        if field.startswith("context."):
            name = field.split(".", 1)[1]
            return {
                "period_id": context.period_id,
                "dept_id": context.dept_id,
                "biz_type": context.biz_type,
                "biz_id": context.biz_id,
                "submitter_id": context.submitter.user_id,
                "initiator_id": context.submitter.user_id,
                "initiator_role": context.submitter.role_code,
                "initiator_dept_id": context.submitter.dept_id,
                "business_creator_id": context.business_creator.user_id if context.business_creator else None,
                "business_owner_id": context.business_owner.user_id if context.business_owner else None,
                "previous_assignee_id": context.previous_assignee.user_id if context.previous_assignee else None,
            }.get(name)
        return None

    async def _resolve_handlers(
        self, db: AsyncSession, node_def: WorkflowNodeSchema, context: WorkflowContext
    ) -> list[PersonRef]:
        if self.resolver is None or node_def.handler is None:
            raise CustomException(msg="未配置人员解析器，拒绝执行", code=RET.SERVERERR.code)
        people = await self.resolver.resolve(db, node_def.handler, context)
        seen: set[object] = set()
        result: list[PersonRef] = []
        for person in people:
            key: object = f"user:{person.user_id}" if person.user_id is not None else f"role:{person.role_code}"
            if key not in seen and (person.user_id is not None or person.role_code):
                seen.add(key)
                result.append(person)
        return result

    async def _previous_actors(self, db: AsyncSession, instance: ApprovalInstanceModel) -> set[int | None]:
        rows = (
            await db.execute(
                select(WorkflowTaskModel.assignee_id).where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.status == TASK_APPROVED,
                )
            )
        ).scalars().all()
        acted = set(rows)
        acted.add(instance.submitter_id)
        return acted

    async def _build_context(
        self,
        db: AsyncSession,
        adapter: BusinessAdapter,
        instance: ApprovalInstanceModel,
        variables: Mapping[str, Any] | None,
    ) -> WorkflowContext:
        return await build_workflow_context(db, adapter, instance, variables)

    async def _document(self, instance: ApprovalInstanceModel) -> WorkflowDefinitionDocument:
        raw = instance.definition_snapshot
        if raw is None:
            raise CustomException(msg="流程实例缺少定义快照", code=RET.SERVERERR.code)
        return WorkflowDefinitionDocument.model_validate(raw)

    async def _resolve_definition(
        self, db: AsyncSession, code: str
    ) -> tuple[WorkflowDefinitionModel, WorkflowVersionModel, WorkflowDefinitionDocument]:
        definition = (
            await db.execute(
                select(WorkflowDefinitionModel)
                .where(
                    WorkflowDefinitionModel.code == code,
                    WorkflowDefinitionModel.status == DEFINITION_ENABLED,
                    WorkflowDefinitionModel.is_deleted.is_(False),
                )
                .with_for_update()
            )
        ).scalars().first()
        if definition is None:
            raise CustomException(msg=f"流程定义未启用：{code}", code=RET.CONFLICT.code)
        version = (
            await db.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.version_slot == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        if version is None:
            raise CustomException(msg=f"流程定义没有已发布版本：{code}", code=RET.CONFLICT.code)
        return definition, version, WorkflowDefinitionDocument.model_validate(version.definition_json)

    def _validate_checksum(self, version: WorkflowVersionModel, document: WorkflowDefinitionDocument) -> None:
        if not version.checksum:
            return
        canonical = json.dumps(document.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if hashlib.sha256(canonical.encode()).hexdigest() != version.checksum:
            raise CustomException(msg="流程版本校验失败，定义可能被篡改", code=RET.CONFLICT.code)

    def _validate_variables(
        self, document: WorkflowDefinitionDocument, variables: Mapping[str, Any] | None
    ) -> dict[str, Any]:
        provided = dict(variables or {})
        declared = {variable.name for variable in document.variables}
        unknown = sorted(set(provided) - declared)
        if unknown:
            raise CustomException(msg=f"未声明的流程变量：{', '.join(unknown)}", code=RET.PARAMERR.code)
        result = {variable.name: variable.default for variable in document.variables}
        result.update({key: value for key, value in provided.items() if value is not None})
        for variable in document.variables:
            if variable.required and result.get(variable.name) is None:
                raise CustomException(msg=f"缺少流程变量：{variable.name}", code=RET.PARAMERR.code)
            value = result.get(variable.name)
            if value is None:
                continue
            if variable.type in {"number", "integer"} and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                raise CustomException(msg=f"流程变量类型错误：{variable.name}", code=RET.PARAMERR.code)
            if variable.type == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
                raise CustomException(msg=f"流程变量类型错误：{variable.name}", code=RET.PARAMERR.code)
            if variable.type == "boolean" and not isinstance(value, bool):
                raise CustomException(msg=f"流程变量类型错误：{variable.name}", code=RET.PARAMERR.code)
            if variable.type == "enum" and variable.enum_values and value not in variable.enum_values:
                raise CustomException(msg=f"流程变量取值非法：{variable.name}", code=RET.PARAMERR.code)
        return result

    async def _refresh_active(self, instance: ApprovalInstanceModel, db: AsyncSession) -> None:
        rows = (
            await db.execute(
                select(ApprovalNodeModel.node_key)
                .where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.round == instance.round,
                    ApprovalNodeModel.status.in_((NODE_STATUS_WAITING, NODE_STATUS_PENDING)),
                )
                .order_by(ApprovalNodeModel.id.asc())
            )
        ).scalars().all()
        instance.active_node_keys = list(dict.fromkeys(key for key in rows if key))
        active = instance.active_node_keys
        if active:
            instance.current_node_key = active[-1]
        instance.current_seq = (
            await db.execute(
                select(func.max(ApprovalNodeModel.seq)).where(ApprovalNodeModel.instance_id == instance.id)
            )
        ).scalar() or instance.current_seq

    async def _finish_approved(self, instance: ApprovalInstanceModel, db: AsyncSession) -> None:
        if instance.status != INSTANCE_PENDING:
            return
        now = datetime.now(UTC)
        instance.status = INSTANCE_APPROVED
        instance.completed_at = now
        instance.active_key = None
        instance.active_node_keys = []
        instance.current_node_key = None
        instance.version += 1
        await db.flush()
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        await adapter.on_terminal(db, context, INSTANCE_APPROVED)
        await self._emit(
            db,
            event_type=EVENT_INSTANCE_FINISHED,
            instance=instance,
            payload={"instance_id": instance.id, "status": INSTANCE_APPROVED, "round": instance.round},
            dedup_key=f"instance:{instance.id}:finished:{instance.round}",
        )

    async def _write_log(
        self,
        db: AsyncSession,
        *,
        instance: ApprovalInstanceModel,
        action: str,
        operator: PersonRef,
        node_code: str | None,
        from_status: str | None,
        to_status: str | None,
        comment: str | None = None,
        node_id: int | None = None,
        task_id: int | None = None,
        round: int | None = None,
        idempotency_key: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        db.add(
            ApprovalLogModel(
                instance_id=instance.id,
                node_id=node_id,
                task_id=task_id,
                round=round or instance.round,
                node_code=node_code,
                action=action,
                operator_id=operator.user_id,
                operator_name=operator.name,
                comment=comment,
                from_status=from_status,
                to_status=to_status,
                detail=detail,
                idempotency_key=idempotency_key,
                created_id=operator.user_id,
                updated_id=operator.user_id,
            )
        )
        try:
            await db.flush()
        except IntegrityError:
            # 幂等键并发重复：唯一约束兜底，调用方事务整体回滚。
            raise CustomException(msg="重复请求，请刷新后重试", code=RET.CONFLICT.code)

    async def _emit(
        self,
        db: AsyncSession,
        *,
        event_type: str,
        instance: ApprovalInstanceModel,
        payload: dict[str, Any],
        dedup_key: str,
    ) -> None:
        exists = (
            await db.execute(
                select(WorkflowOutboxModel.id).where(WorkflowOutboxModel.dedup_key == dedup_key)
            )
        ).scalar()
        if exists:
            return
        db.add(
            WorkflowOutboxModel(
                aggregate_type="instance",
                aggregate_id=str(instance.id),
                event_type=event_type,
                payload=payload,
                dedup_key=dedup_key,
                status=OUTBOX_PENDING,
                attempts=0,
                available_at=datetime.now(UTC),
                version=0,
                created_id=instance.submitter_id,
                updated_id=instance.submitter_id,
            )
        )
        await db.flush()

    async def _idempotent_replay(
        self,
        db: AsyncSession,
        *,
        key: str,
        operator: PersonRef,
        action: str,
        request_hash: str,
        task_id: int | None = None,
    ) -> WorkflowRuntimeInstanceOutSchema | None:
        """命中幂等键时先校验绑定关系与访问资格，再返回首次结果。

        幂等记录绑定操作人、动作、任务/实例与请求摘要；任一不符即视为他人复用幂等键，
        直接拒绝，禁止借幂等键读取流程详情。命中后仍按当前生效身份重新校验访问资格。
        """
        log = (
            await db.execute(
                select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key == key)
            )
        ).scalars().first()
        if log is None:
            return None
        stored = log.detail if isinstance(log.detail, dict) else {}
        if (
            log.is_deleted
            or log.operator_id != operator.user_id
            or log.action != action
            or log.task_id != task_id
            or stored.get("request_hash") != request_hash
        ):
            raise CustomException(msg="幂等键已被其他请求使用", code=RET.CONFLICT.code)
        instance = await self._load_instance(db, log.instance_id)
        adapter = self._adapter(instance.biz_type)
        context = await self._build_context(db, adapter, instance, None)
        if task_id is not None:
            task = await self._load_task(db, task_id)
            node = await self._load_node(db, task.node_id)
            if task.instance_id != instance.id or node.id != log.node_id or task.round != log.round:
                raise CustomException(msg="无权处理该任务", code=RET.FORBIDDEN.code)
            await self._assert_task_permission(
                db, task=self._task_snapshot(task, node), operator=operator, action=action, context=context, replay=True
            )
        else:
            await self._assert_instance_permission(db, action=action, operator=operator, context=context)
        return await self.detail(db, instance.id)

    @staticmethod
    def _request_hash(
        *,
        action: str,
        operator: PersonRef,
        task_id: int | None = None,
        instance_id: int | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> str:
        material: dict[str, Any] = {
            "action": action,
            "operator_id": operator.user_id,
            "task_id": task_id,
            "instance_id": instance_id,
        }
        if extra:
            material["request"] = extra
        canonical = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode()).hexdigest()

    def _resolve_reject_target(
        self, document: WorkflowDefinitionDocument, target: str | None, rejected_key: str | None
    ) -> str:
        if target and target not in {REJECT_PREVIOUS, REJECT_START, REJECT_SUBMITTER}:
            if any(node.key == target for node in document.nodes):
                return target
        if target == REJECT_PREVIOUS and rejected_key:
            incoming = [edge.source for edge in document.edges if edge.target == rejected_key]
            if len(incoming) == 1 and incoming[0] != rejected_key:
                return incoming[0]
        return next(node.key for node in document.nodes if node.type == NODE_START)

    def _resubmit_target(
        self, document: WorkflowDefinitionDocument, target: str | None, rejected_key: str | None
    ) -> str:
        """重提入口：驳回目标若在并行区域内，逐层上提到最外层并行网关。"""
        resolved = self._resolve_reject_target(document, target, rejected_key)
        while True:
            split = self._enclosing_parallel(document, resolved)
            if split is None or split == resolved:
                return resolved
            resolved = split

    async def _next_seq(self, db: AsyncSession, instance_id: int) -> int:
        value = (
            await db.execute(select(func.max(ApprovalNodeModel.seq)).where(ApprovalNodeModel.instance_id == instance_id))
        ).scalar() or 0
        return int(value) + 1

    async def _find_node(
        self, db: AsyncSession, instance_id: int, node_key: str, branch_key: str, round_no: int
    ) -> ApprovalNodeModel | None:
        return (
            await db.execute(
                select(ApprovalNodeModel).where(
                    ApprovalNodeModel.instance_id == instance_id,
                    ApprovalNodeModel.node_key == node_key,
                    ApprovalNodeModel.branch_key == branch_key,
                    ApprovalNodeModel.round == round_no,
                )
            )
        ).scalars().first()

    async def _load_node(self, db: AsyncSession, node_id: int, *, for_update: bool = False) -> ApprovalNodeModel:
        stmt = select(ApprovalNodeModel).where(ApprovalNodeModel.id == node_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        node = (await db.execute(stmt)).scalars().first()
        if node is None:
            raise CustomException(msg="运行节点不存在", code=RET.NOT_FOUND.code)
        return node

    async def _load_task(self, db: AsyncSession, task_id: int, *, for_update: bool = False) -> WorkflowTaskModel:
        stmt = select(WorkflowTaskModel).where(WorkflowTaskModel.id == task_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        task = (await db.execute(stmt)).scalars().first()
        if task is None:
            raise CustomException(msg="任务不存在", code=RET.NOT_FOUND.code)
        return task

    async def _lock_instance(self, db: AsyncSession, instance_id: int) -> ApprovalInstanceModel:
        stmt = (
            select(ApprovalInstanceModel)
            .where(ApprovalInstanceModel.id == instance_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        instance = (await db.execute(stmt)).scalars().first()
        if instance is None:
            raise CustomException(msg="流程实例不存在", code=RET.NOT_FOUND.code)
        return instance

    async def _load_instance(self, db: AsyncSession, instance_id: int) -> ApprovalInstanceModel:
        instance = await db.get(ApprovalInstanceModel, instance_id)
        if instance is None:
            raise CustomException(msg="流程实例不存在", code=RET.NOT_FOUND.code)
        return instance

    def _adapter(self, biz_type: str) -> BusinessAdapter:
        adapter = self.adapters.get(biz_type)
        if adapter is None:
            raise CustomException(msg=f"未配置业务适配器：{biz_type}", code=RET.SERVERERR.code)
        return adapter

    def _require_dependencies(self) -> None:
        if self.resolver is None or self.checker is None:
            raise CustomException(
                msg="生产环境未注入人员解析器或权限校验器，拒绝执行流程",
                code=RET.SERVERERR.code,
            )

    @staticmethod
    def _task_snapshot(task: WorkflowTaskModel, node: ApprovalNodeModel) -> TaskSnapshot:
        return TaskSnapshot(
            task_id=task.id,
            node_key=node.node_key or "",
            candidate_key=task.candidate_key,
            assignee_id=task.assignee_id,
            assignee_name=task.assignee_name,
            assignee_role=task.assignee_role,
            round=task.round,
        )

    async def _assert_task_permission(
        self,
        db: AsyncSession,
        *,
        task: TaskSnapshot,
        operator: PersonRef,
        action: str,
        context: WorkflowContext,
        replay: bool = False,
    ) -> None:
        assert self.checker is not None
        allowed = await self.checker.check_task(
            db, task=task, operator=operator, action=action, context=context, replay=replay
        )
        if not allowed:
            raise CustomException(msg="无权处理该任务", code=RET.FORBIDDEN.code)

    async def _assert_instance_permission(
        self, db: AsyncSession, *, action: str, operator: PersonRef, context: WorkflowContext
    ) -> None:
        assert self.checker is not None
        allowed = await self.checker.check_instance(
            db, operator=operator, action=action, context=context
        )
        if not allowed:
            raise CustomException(msg="无权执行该流程操作", code=RET.FORBIDDEN.code)

    def _node_def(self, document: WorkflowDefinitionDocument, node_key: str | None) -> WorkflowNodeSchema:
        for node in document.nodes:
            if node.key == node_key:
                return node
        raise CustomException(msg=f"流程节点不存在：{node_key}", code=RET.SERVERERR.code)

    @staticmethod
    def _outgoing(document: WorkflowDefinitionDocument, node_key: str) -> list:
        return [edge for edge in document.edges if edge.source == node_key]

    @staticmethod
    def _active_key(biz_type: str, biz_id: int) -> str:
        return f"{biz_type}:{biz_id}"

    def _reachable(
        self, document: WorkflowDefinitionDocument, source: str, target: str, blocked: str | None = None
    ) -> bool:
        if source == blocked:
            return False
        adjacency: dict[str, list[str]] = defaultdict(list)
        for edge in document.edges:
            adjacency[edge.source].append(edge.target)
        stack, seen = [source], set()
        while stack:
            key = stack.pop()
            if key == target:
                return True
            if key in seen or key == blocked:
                continue
            seen.add(key)
            stack.extend(adjacency[key])
        return False

    def _matching_parallel(self, document: WorkflowDefinitionDocument, join_key: str) -> str:
        starts = [node.key for node in document.nodes if node.type == NODE_START]
        if len(starts) != 1:
            raise CustomException(msg="流程定义缺少唯一 START", code=RET.SERVERERR.code)

        candidates = [
            node.key
            for node in document.nodes
            if node.type == NODE_PARALLEL
            and self._reachable(document, node.key, join_key)
            and not self._reachable(document, starts[0], join_key, blocked=node.key)
        ]
        if not candidates:
            raise CustomException(msg=f"JOIN {join_key} 未找到并行网关", code=RET.SERVERERR.code)
        nearest = [
            key
            for key in candidates
            if not any(other != key and self._reachable(document, key, other) for other in candidates)
        ]
        if len(nearest) != 1:
            raise CustomException(msg=f"JOIN {join_key} 并行网关匹配不唯一", code=RET.SERVERERR.code)
        return nearest[0]

    def _enclosing_parallel(self, document: WorkflowDefinitionDocument, node_key: str) -> str | None:
        """返回包住节点的最内层并行网关（split 可到达节点且节点可到达配对 JOIN）。"""
        candidates: list[str] = []
        for join in document.nodes:
            if join.type != NODE_JOIN:
                continue
            try:
                split = self._matching_parallel(document, join.key)
            except CustomException:
                continue
            if split == node_key:
                continue
            if self._reachable(document, split, node_key) and self._reachable(document, node_key, join.key):
                candidates.append(split)
        if not candidates:
            return None
        innermost = [
            key
            for key in candidates
            if not any(
                other != key and self._reachable(document, key, other) for other in candidates
            )
        ]
        return sorted(innermost or candidates)[0]


__all__ = ["WorkflowRuntimeEngine", "build_workflow_context"]
