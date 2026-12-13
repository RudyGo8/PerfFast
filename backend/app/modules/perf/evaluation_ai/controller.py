"""P8 智评路由：上下文、证据质量、自评草稿、RulePack、差异与审核简报。

权限统一沿用 ``module_perf:review:query``（只读）；所有数据范围由
``ReviewService`` 在服务层判定，本层不另写一套口径。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute
from app.modules.ai.harness.contracts import Principal
from app.modules.ai.harness.tasks import TaskStore

from .schema import (
    EvaluationAiContextOut,
    EvaluationAiQuery,
    EvaluationBriefOut,
    EvaluationBriefRequest,
    EvaluationEvidenceOut,
    EvaluationInitialOpinionOut,
    EvaluationInitialOpinionRequest,
    EvaluationReviewOut,
    EvaluationReviewRequest,
    EvaluationScoreDiffOut,
    EvaluationSelfBatchRequest,
    EvaluationSelfDraftOut,
    EvaluationSelfDraftRequest,
)
from .service import EvaluationAiService
from .task import (
    KIND_BRIEF,
    KIND_SELF_BATCH,
    batch_from_task,
    brief_from_task,
    cancel_task,
    enqueue_brief,
    enqueue_self_batch,
    register_evaluation_ai_runners,
    retry_batch,
    retry_brief,
)

EvaluationAiRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/evaluation/ai", tags=["经营合约评价 AI"]
)

READ_PERMISSIONS = ["module_perf:review:query"]


def _principal(auth: AuthSchema) -> Principal:
    return Principal.from_auth(auth)


async def _task_or_404(auth: AuthSchema, task_id: str):
    task = await TaskStore().get(task_id, auth.user.id or 0)
    if task is None:
        raise CustomException(msg="任务不存在或无权访问", code=RET.NOT_FOUND.code)
    return task


def _worker_ready() -> bool:
    return (
        settings.AI_HARNESS_ENABLE
        and settings.AI_AGENT_WORKER_ENABLE
        and settings.DATABASE_TYPE == "postgres"
    )


# ==================== 上下文 / 证据 ====================


@EvaluationAiRouter.post(
    "/context",
    summary="评价上下文（合同/自评/初审/述职/证据摘要）",
    response_model=ResponseSchema[EvaluationAiContextOut],
)
async def evaluation_ai_context_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationAiQuery, Body(description="周期与部门")],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).context(data)
    return SuccessResponse(data=result, msg="评价上下文查询完成")


@EvaluationAiRouter.post(
    "/evidence",
    summary="数据证据匹配与质量校验（确定性）",
    response_model=ResponseSchema[EvaluationEvidenceOut],
)
async def evaluation_ai_evidence_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationAiQuery, Body(description="周期与部门")],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).evidence(data)
    return SuccessResponse(data=result, msg="数据证据匹配完成")


# ==================== 智能自评 ====================


@EvaluationAiRouter.post(
    "/self-draft",
    summary="智能自评草稿（确定性事实，可选模型润色）",
    response_model=ResponseSchema[EvaluationSelfDraftOut],
)
async def evaluation_ai_self_draft_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationSelfDraftRequest, Body(description="周期、部门与指标范围")],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).self_draft(data)
    return SuccessResponse(data=result, msg="自评草稿生成完成")


@EvaluationAiRouter.post(
    "/self-draft/batch",
    summary="批量自评草稿（可选持久任务）",
    response_model=ResponseSchema[EvaluationSelfDraftOut],
)
async def evaluation_ai_self_batch_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationSelfBatchRequest, Body(description="批量自评参数")],
) -> JSONResponse:
    use_async = (
        data.async_mode
        and _worker_ready()
        and (
            not data.target_ids
            or len(data.target_ids) > max(0, settings.EVALUATION_AI_BATCH_INLINE_MAX)
        )
    )
    if use_async:
        task = await enqueue_self_batch(
            _principal(auth),
            data.period_code,
            data.dept_id,
            target_ids=data.target_ids,
            semantic=data.semantic,
        )
        return SuccessResponse(data=batch_from_task(task), msg="批量自评已提交后台生成")
    result = await EvaluationAiService(auth, db).batch_self_draft(data)
    return SuccessResponse(data=result, msg="批量自评生成完成")


@EvaluationAiRouter.get(
    "/self-draft/tasks/{task_id}",
    summary="查询批量自评任务",
    response_model=ResponseSchema[EvaluationSelfDraftOut],
)
async def evaluation_ai_self_batch_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_SELF_BATCH:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=batch_from_task(task), msg="查询批量自评任务成功")


@EvaluationAiRouter.post(
    "/self-draft/tasks/{task_id}/cancel",
    summary="取消批量自评任务",
    response_model=ResponseSchema[dict],
)
async def evaluation_ai_self_batch_cancel_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_SELF_BATCH:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(
        data={"cancelled": await cancel_task(_principal(auth), task_id)}, msg="取消请求已提交"
    )


@EvaluationAiRouter.post(
    "/self-draft/tasks/{task_id}/retry",
    summary="重试批量自评任务",
    response_model=ResponseSchema[EvaluationSelfDraftOut],
)
async def evaluation_ai_self_batch_retry_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_SELF_BATCH:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(
        data=batch_from_task(await retry_batch(_principal(auth), task)), msg="已重新提交"
    )


@EvaluationAiRouter.post(
    "/initial-opinion",
    summary="初审意见草稿（确定性核查 + 快模型改写，不保存）",
    response_model=ResponseSchema[EvaluationInitialOpinionOut],
)
async def evaluation_ai_initial_opinion_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[
        EvaluationInitialOpinionRequest, Body(description="周期、部门与页面当前初审分")
    ],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).initial_opinion(data)
    return SuccessResponse(data=result, msg="初审意见生成完成")


# ==================== RulePack / 差异 ====================


@EvaluationAiRouter.post(
    "/review",
    summary="评价 RulePack 审查（可选 AI 语义补充）",
    response_model=ResponseSchema[EvaluationReviewOut],
)
async def evaluation_ai_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationReviewRequest, Body(description="周期、部门与语义开关")],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).review(data)
    return SuccessResponse(data=result, msg="评价审查完成")


@EvaluationAiRouter.post(
    "/diff",
    summary="评分差异分析（自评/初审/最终/人工与系统复算）",
    response_model=ResponseSchema[EvaluationScoreDiffOut],
)
async def evaluation_ai_diff_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationAiQuery, Body(description="周期与部门")],
) -> JSONResponse:
    result = await EvaluationAiService(auth, db).diff(data)
    return SuccessResponse(data=result, msg="评分差异分析完成")


# ==================== 审核简报 ====================


@EvaluationAiRouter.post(
    "/brief",
    summary="评价审核简报（版本绑定缓存）",
    response_model=ResponseSchema[EvaluationBriefOut],
)
async def evaluation_ai_brief_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EvaluationBriefRequest, Body(description="周期、部门、语义与异步开关")],
) -> JSONResponse:
    use_async = data.async_mode and data.semantic and _worker_ready()
    if use_async:
        task = await enqueue_brief(
            _principal(auth),
            data.period_code,
            data.dept_id,
            semantic=data.semantic,
            refresh=data.refresh,
        )
        return SuccessResponse(data=brief_from_task(task), msg="审核简报已提交后台生成")
    result = await EvaluationAiService(auth, db).brief(data)
    return SuccessResponse(data=result, msg="审核简报生成完成")


@EvaluationAiRouter.get(
    "/brief/tasks/{task_id}",
    summary="查询审核简报任务",
    response_model=ResponseSchema[EvaluationBriefOut],
)
async def evaluation_ai_brief_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=brief_from_task(task), msg="查询审核简报任务成功")


@EvaluationAiRouter.post(
    "/brief/tasks/{task_id}/cancel",
    summary="取消审核简报任务",
    response_model=ResponseSchema[dict],
)
async def evaluation_ai_brief_cancel_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(
        data={"cancelled": await cancel_task(_principal(auth), task_id)}, msg="取消请求已提交"
    )


@EvaluationAiRouter.post(
    "/brief/tasks/{task_id}/retry",
    summary="重试审核简报任务",
    response_model=ResponseSchema[EvaluationBriefOut],
)
async def evaluation_ai_brief_retry_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(
        data=brief_from_task(await retry_brief(_principal(auth), task)), msg="已重新提交"
    )


__all__ = ["EvaluationAiRouter", "register_evaluation_ai_runners"]
