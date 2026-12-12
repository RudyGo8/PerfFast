"""指标自评初审接入公共工作流（图 3.1.2 指标初审与校准）。

流程只表达「总裁办运营初审 → EMT 校准」两个审批节点，业务规则仍由 `ReviewService` 负责：
发起时由自评提交写状态，节点动作由初审/得分评审入口在同一事务内调用引擎，
终态与驳回后的业务副作用沿用原有实现，不复制打分、加权与字段权限逻辑。

COO 校准不在本流程内：按流程图 3.1.2 只到 EMT 校准，COO 终批归 3.1.3 的汇总流程。
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
from app.modules.perf.approval.model import ApprovalInstanceModel, WorkflowTaskModel
from app.modules.perf.approval.workflow_constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    INSTANCE_PENDING,
    INSTANCE_REJECTED,
    NODE_APPROVAL,
    TASK_PENDING,
)
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import WorkflowNodeSchema
from app.modules.perf.constants import ROLE_DEPT_HEAD

from .model import SelfEvalModel

REVIEW_INITIAL_BIZ_TYPE = "initial_review"
REVIEW_INITIAL_DEFINITION_CODE = "review_initial"
# 自评批次没有独立业务表：biz_id 用「周期 + 部门」编码，保证 (biz_type, biz_id, round) 唯一
BATCH_DEPT_FACTOR = 100_000


def batch_biz_id(period_id: int, dept_id: int) -> int:
    return period_id * BATCH_DEPT_FACTOR + dept_id


def parse_batch_biz_id(biz_id: int) -> tuple[int, int]:
    return divmod(int(biz_id), BATCH_DEPT_FACTOR)


# ==================== 请求级桥接 ====================


async def pending_review_instance(
    db: AsyncSession, period_id: int, dept_id: int
) -> ApprovalInstanceModel | None:
    return (
        await db.execute(
            select(ApprovalInstanceModel)
            .where(
                ApprovalInstanceModel.biz_type == REVIEW_INITIAL_BIZ_TYPE,
                ApprovalInstanceModel.biz_id == batch_biz_id(period_id, dept_id),
                ApprovalInstanceModel.status == INSTANCE_PENDING,
                ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(ApprovalInstanceModel.id.desc())
            .limit(1)
        )
    ).scalars().first()


async def _latest_review_instance(
    db: AsyncSession, period_id: int, dept_id: int
) -> ApprovalInstanceModel | None:
    return (
        await db.execute(
            select(ApprovalInstanceModel)
            .where(
                ApprovalInstanceModel.biz_type == REVIEW_INITIAL_BIZ_TYPE,
                ApprovalInstanceModel.biz_id == batch_biz_id(period_id, dept_id),
                ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(ApprovalInstanceModel.id.desc())
            .limit(1)
        )
    ).scalars().first()


async def start_review_initial(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    period_id: int,
    dept_id: int,
    dept_name: str,
    submit_count: int,
) -> None:
    """自评提交后启动初审流程；同一批次同一提交轮次幂等。"""
    engine = WorkflowRuntimeEngine.for_auth(auth)
    await engine.start(
        db,
        definition_code=REVIEW_INITIAL_DEFINITION_CODE,
        biz_type=REVIEW_INITIAL_BIZ_TYPE,
        biz_id=batch_biz_id(period_id, dept_id),
        submitter=PersonRef(
            user_id=auth.user.id if auth.user else None,
            name=auth.user.name if auth.user else None,
            role_code=ROLE_DEPT_HEAD,
            dept_id=dept_id,
        ),
        biz_title=f"{dept_name} 指标自评初审",
        period_id=period_id,
        dept_id=dept_id,
        variables={"submit_count": submit_count, "field_object": "score_review"},
        idempotency_key=f"review-initial:{period_id}:{dept_id}:submit:{submit_count}",
    )


async def ensure_review_instance(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    period_id: int,
    dept_id: int,
    dept_name: str,
) -> None:
    """历史数据兜底：批次已提交但还没有流程实例时先补建，避免审批入口直接不可用。"""
    if await pending_review_instance(db, period_id, dept_id) is not None:
        return
    rows = await _batch_rows(db, period_id, dept_id)
    submitted = [row for row in rows if row.status == "submitted"]
    if not rows or len(submitted) != len(rows):
        raise CustomException(msg="该批次没有进行中的初审流程", code=RET.CONFLICT.code)
    submit_count = max(row.submit_count for row in rows)
    latest = await _latest_review_instance(db, period_id, dept_id)
    if latest is not None and latest.status == INSTANCE_REJECTED:
        # 驳回后重新提交：沿用同一实例开启下一轮，保留上一轮节点/任务历史。
        engine = WorkflowRuntimeEngine.for_auth(auth)
        await engine.resubmit(
            db,
            instance_id=latest.id,
            operator=PersonRef(
                user_id=auth.user.id if auth.user else None,
                name=auth.user.name if auth.user else None,
                role_code=ROLE_DEPT_HEAD,
                dept_id=dept_id,
            ),
            idempotency_key=f"review-initial:{period_id}:{dept_id}:resubmit:{submit_count}",
        )
        return
    await start_review_initial(
        db,
        auth,
        period_id=period_id,
        dept_id=dept_id,
        dept_name=dept_name,
        submit_count=submit_count,
    )


async def act_review_initial(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    period_id: int,
    dept_id: int,
    action: str,
    comment: str | None = None,
) -> None:
    """按当前用户的待办推进流程；没有待办时明确拒绝，不按权限标识放行。"""
    if action not in {ACTION_APPROVE, ACTION_REJECT}:
        raise CustomException(msg="不支持的审批动作", code=RET.BAD_REQUEST.code)
    instance = await pending_review_instance(db, period_id, dept_id)
    if instance is None:
        raise CustomException(msg="该批次没有进行中的初审流程", code=RET.CONFLICT.code)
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
        if task.assignee_id is not None and task.assignee_id != (auth.user.id if auth.user else None):
            continue
        try:
            await engine.act(
                db,
                task_id=task.id,
                operator=PersonRef(
                    user_id=auth.user.id if auth.user else None,
                    name=auth.user.name if auth.user else None,
                    dept_id=dept_id,
                ),
                action=action,
                comment=comment,
                idempotency_key=f"review-initial:{instance.id}:{task.id}:{action}",
            )
        except CustomException as exc:
            if exc.code == RET.FORBIDDEN.code:
                continue
            raise
        return
    raise CustomException(msg="您没有该批次当前节点的待办", code=RET.FORBIDDEN.code)


async def has_review_task(
    db: AsyncSession, *, period_id: int, dept_id: int, user_id: int | None
) -> bool:
    """当前用户在在途初审流程里是否有待办；业务入口据此决定是否推进流程。"""
    instance = await pending_review_instance(db, period_id, dept_id)
    if instance is None or user_id is None:
        return False
    return (
        await db.scalar(
            select(WorkflowTaskModel.id)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status == TASK_PENDING,
                WorkflowTaskModel.assignee_id == user_id,
                WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
            )
            .limit(1)
        )
        is not None
    )


# ==================== 业务适配器 ====================


class ReviewInitialWorkflowAdapter:
    """初审流程适配器：只翻译上下文与校验状态，审批副作用仍由业务服务写入。"""

    biz_type = REVIEW_INITIAL_BIZ_TYPE

    async def build_context(self, db: AsyncSession, instance_id: int) -> WorkflowContext:
        instance = await db.get(ApprovalInstanceModel, instance_id)
        if instance is None or instance.is_deleted or instance.biz_type != self.biz_type:
            raise CustomException(msg="流程实例与指标自评不匹配", code=RET.CONFLICT.code)
        period_id, dept_id = parse_batch_biz_id(instance.biz_id)
        rows = await _batch_rows(db, period_id, dept_id)
        if not rows:
            raise CustomException(msg="未找到该批次的自评记录", code=RET.NOT_FOUND.code)
        previous = (
            await db.execute(
                select(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.assignee_id.is_not(None),
                    WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowTaskModel.acted_at.desc(), WorkflowTaskModel.id.desc())
                .limit(1)
            )
        ).scalars().first()
        return WorkflowContext(
            biz_type=self.biz_type,
            biz_id=instance.biz_id,
            biz_title=f"{rows[0].dept_name} 指标自评初审",
            period_id=period_id,
            dept_id=dept_id,
            submitter=PersonRef(
                user_id=rows[0].updated_id or rows[0].created_id,
                role_code=ROLE_DEPT_HEAD,
                dept_id=dept_id,
            ),
            previous_assignee=(
                PersonRef(user_id=previous.assignee_id, name=previous.assignee_name)
                if previous is not None
                else None
            ),
            variables={"field_object": "score_review", "item_count": len(rows)},
        )

    async def validate_submit(self, db: AsyncSession, context: WorkflowContext) -> None:
        rows = await _batch_rows(db, context.period_id or 0, context.dept_id or 0)
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)
        if any(row.status != "submitted" for row in rows):
            raise CustomException(msg="仅全部已提交的自评批次可发起初审", code=RET.CONFLICT.code)

    async def validate_action(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        action: str,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        if node.type != NODE_APPROVAL:
            return
        rows = await _batch_rows(db, context.period_id or 0, context.dept_id or 0)
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)
        if action == ACTION_APPROVE and node.key == "ops_initial_review":
            return
        if action == ACTION_APPROVE and node.key == "emt_calibration":
            return
        if action == ACTION_REJECT:
            return
        raise CustomException(msg="该节点不支持此操作", code=RET.BAD_REQUEST.code)

    async def snapshot(self, db: AsyncSession, context: WorkflowContext) -> dict[str, object]:
        rows = await _batch_rows(db, context.period_id or 0, context.dept_id or 0)
        return {
            "dept_id": context.dept_id,
            "period_id": context.period_id,
            "item_count": len(rows),
            "index_names": [row.index_name for row in rows],
        }

    # 评价节点没有额外副作用：状态与得分由 ReviewService 在调用引擎的同一事务内写入。
    async def on_node_enter(self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema) -> None:
        return

    async def on_node_complete(self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema) -> None:
        return

    async def on_reject(
        self,
        db: AsyncSession,
        *,
        context: WorkflowContext,
        node: WorkflowNodeSchema,
        reason: str | None = None,
    ) -> None:
        return

    async def on_cancel(self, db: AsyncSession, *, context: WorkflowContext, reason: str | None = None) -> None:
        return

    async def on_terminal(self, db: AsyncSession, context: WorkflowContext, status: str) -> None:
        return


async def _batch_rows(db: AsyncSession, period_id: int, dept_id: int) -> list[SelfEvalModel]:
    return list(
        (
            await db.execute(
                select(SelfEvalModel)
                .where(
                    SelfEvalModel.period_id == period_id,
                    SelfEvalModel.dept_id == dept_id,
                    SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
            )
        ).scalars().all()
    )


workflow_adapters.setdefault(REVIEW_INITIAL_BIZ_TYPE, ReviewInitialWorkflowAdapter())

__all__ = [
    "REVIEW_INITIAL_BIZ_TYPE",
    "REVIEW_INITIAL_DEFINITION_CODE",
    "ReviewInitialWorkflowAdapter",
    "act_review_initial",
    "ensure_review_instance",
    "has_review_task",
    "batch_biz_id",
    "parse_batch_biz_id",
    "pending_review_instance",
    "start_review_initial",
]
