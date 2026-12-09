"""P8 评价批量自评与审核简报的持久任务接入。

复用 P2 ``TaskStore``/worker，框架只按 ``resolved_scope['kind']`` 分发；执行时用短会话，
不长期占用数据库连接。任务只产生建议与简报，不写正式评分、不推进审批。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.core.database import async_db_session
from app.modules.ai.harness.contracts import RunContext
from app.modules.ai.harness.tasks import TaskStore
from app.modules.ai.harness.worker import TASK_RUNNERS, register_task_runner
from app.modules.perf.ai_tools.context import tool_auth

from .schema import EvaluationSelfDraftOut, EvaluationSelfDraftRequest
from .service import EvaluationAiService

KIND_SELF_BATCH = "evaluation_self_batch"
KIND_BRIEF = "evaluation_ai_brief"


class EvaluationSelfBatchRunner:
    """批量自评草稿：只读评价与证据，逐项生成确定性建议。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation: int) -> dict[str, Any]:
        if not ctx.principal.allows({"module_perf:review:query"}):
            raise PermissionError("当前身份无权生成评价自评草稿")
        scope = dict(task.resolved_scope or {})
        period_code = str(scope.get("period_code") or "")
        dept_id = int(scope.get("dept_id") or 0)
        if not period_code or dept_id <= 0:
            raise ValueError("批量自评任务缺少周期或部门")
        async with async_db_session() as db:
            result = await EvaluationAiService(tool_auth(), db).batch_self_draft(
                EvaluationSelfDraftRequest(
                    period_code=period_code,
                    dept_id=dept_id,
                    target_ids=[int(item) for item in (scope.get("target_ids") or [])],
                    semantic=bool(scope.get("semantic")),
                )
            )
        return result.model_dump(mode="json")


class EvaluationBriefRunner:
    """评价审核简报（可选 AI 风险分析）；结果按版本写入缓存。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation: int) -> dict[str, Any]:
        if not ctx.principal.allows({"module_perf:review:query"}):
            raise PermissionError("当前身份无权生成评价审核简报")
        scope = dict(task.resolved_scope or {})
        period_code = str(scope.get("period_code") or "")
        dept_id = int(scope.get("dept_id") or 0)
        if not period_code or dept_id <= 0:
            raise ValueError("审核简报任务缺少周期或部门")
        async with async_db_session() as db:
            return await EvaluationAiService(tool_auth(), db).brief_by_dept(
                period_code,
                dept_id,
                semantic=bool(scope.get("semantic")),
                refresh=bool(scope.get("refresh")),
            )


def register_evaluation_ai_runners() -> None:
    """启动时登记；重复调用保持幂等。"""
    for kind, runner in (
        (KIND_SELF_BATCH, EvaluationSelfBatchRunner()),
        (KIND_BRIEF, EvaluationBriefRunner()),
    ):
        if kind not in TASK_RUNNERS:
            register_task_runner(kind, runner)


async def enqueue_self_batch(
    principal,
    period_code: str,
    dept_id: int,
    *,
    target_ids: list[int],
    semantic: bool,
) -> Any:
    return await TaskStore().create(
        principal,
        session_id=f"evaluation-batch:{principal.user_id}",
        request_key=f"{period_code}:{dept_id}:{uuid4().hex}",
        prompt="[evaluation-self-batch]",
        resolved_scope={
            "kind": KIND_SELF_BATCH,
            "period_code": period_code,
            "dept_id": dept_id,
            "target_ids": target_ids,
            "semantic": semantic,
        },
    )


async def enqueue_brief(
    principal, period_code: str, dept_id: int, *, semantic: bool, refresh: bool
) -> Any:
    return await TaskStore().create(
        principal,
        session_id=f"evaluation-brief:{principal.user_id}",
        request_key=f"{period_code}:{dept_id}:{uuid4().hex}",
        prompt="[evaluation-ai-brief]",
        resolved_scope={
            "kind": KIND_BRIEF,
            "period_code": period_code,
            "dept_id": dept_id,
            "semantic": semantic,
            "refresh": refresh,
        },
    )


_STATUS = {
    "completed": "completed",
    "queued": "queued",
    "running": "running",
    "failed": "failed",
    "cancelled": "cancelled",
}


def _status(task) -> str:
    return _STATUS.get(task.status, "failed")


def batch_from_task(task) -> EvaluationSelfDraftOut:
    status = _status(task)
    if status == "completed" and isinstance(task.result, dict):
        out = EvaluationSelfDraftOut.model_validate(task.result)
        out.task_id = task.task_id
        out.status = "completed"
        return out
    scope = dict(task.resolved_scope or {})
    return EvaluationSelfDraftOut(
        scope={
            "period_code": str(scope.get("period_code") or ""),
            "dept_id": int(scope.get("dept_id") or 0),
        },
        status=status,
        task_id=task.task_id,
        error=(task.error or "") if status in {"failed", "cancelled"} else "",
    )


def brief_from_task(task):
    from .schema import EvaluationBriefOut

    status = _status(task)
    if status == "completed" and isinstance(task.result, dict):
        out = EvaluationBriefOut.model_validate(task.result)
        out.task_id = task.task_id
        out.status = "completed"
        return out
    scope = dict(task.resolved_scope or {})
    return EvaluationBriefOut(
        period_code=str(scope.get("period_code") or ""),
        dept_id=int(scope.get("dept_id") or 0),
        status=status,
        task_id=task.task_id,
        error=(task.error or "") if status in {"failed", "cancelled"} else "",
    )


async def cancel_task(principal, task_id: str) -> bool:
    return await TaskStore().cancel(task_id, principal.user_id)


async def retry_batch(principal, task) -> Any:
    scope = dict(task.resolved_scope or {})
    if scope.get("kind") != KIND_SELF_BATCH:
        raise ValueError("该任务不支持重试")
    await TaskStore().cancel(task.task_id, principal.user_id)
    return await enqueue_self_batch(
        principal,
        str(scope.get("period_code") or ""),
        int(scope.get("dept_id") or 0),
        target_ids=[int(item) for item in (scope.get("target_ids") or [])],
        semantic=bool(scope.get("semantic")),
    )


async def retry_brief(principal, task) -> Any:
    scope = dict(task.resolved_scope or {})
    if scope.get("kind") != KIND_BRIEF:
        raise ValueError("该任务不支持重试")
    await TaskStore().cancel(task.task_id, principal.user_id)
    return await enqueue_brief(
        principal,
        str(scope.get("period_code") or ""),
        int(scope.get("dept_id") or 0),
        semantic=bool(scope.get("semantic")),
        refresh=True,
    )
