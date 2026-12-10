"""绩效指标 AI：推荐与质量检查（只读，不提交审批）。"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.modules.ai.harness.contracts import Principal
from app.modules.ai.harness.tasks import TaskStore

from .batch import batch_from_task, enqueue_health_batch, register_health_batch_runner
from .health import IndexHealthService, batch_result, resolve_scope_ids
from .schema import (
    IndexContextOut,
    IndexDraftFromDocumentOut,
    IndexDraftFromDocumentRequest,
    IndexDraftOut,
    IndexDraftRequest,
    IndexDuplicateCheckOut,
    IndexDuplicateCheckRequest,
    IndexHealthBatchOut,
    IndexHealthBatchRequest,
    IndexHealthOut,
    IndexHealthRequest,
    IndexQualityCheckRequest,
    IndexQualityOut,
    IndexRecommendOut,
    IndexRecommendRequest,
    IndexSimilarRequest,
)
from .service import IndexAdvisorService, recommend_weights

PerfIndexAiRouter = APIRouter(route_class=OperationLogRoute, prefix="/index/ai", tags=["绩效指标 AI"])

READ_PERMISSIONS = ["module_perf:index:query", "module_perf:index:add"]


@PerfIndexAiRouter.post(
    "/recommend",
    summary="基于部门/战略/历史合约的指标推荐",
    response_model=ResponseSchema[IndexRecommendOut],
)
async def recommend_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexRecommendRequest, Body(description="推荐条件")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).recommend(data)
    return SuccessResponse(data=result, msg="指标推荐完成")


@PerfIndexAiRouter.post(
    "/context",
    summary="推荐上下文（部门/战略/历史/档案/记忆/制度条款）",
    response_model=ResponseSchema[IndexContextOut],
)
async def recommend_context_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexRecommendRequest, Body(description="上下文条件")],
) -> JSONResponse:
    context = await IndexAdvisorService(auth, db).context(data)
    return SuccessResponse(
        data=IndexContextOut(
            context=context.as_dict(),
            weights=recommend_weights(),
            generated_at=datetime.now(UTC).isoformat(),
        ),
        msg="推荐上下文已生成",
    )


@PerfIndexAiRouter.post(
    "/draft/from-document",
    summary="从业务资料提取指标候选并查重",
    response_model=ResponseSchema[IndexDraftFromDocumentOut],
)
async def draft_from_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexDraftFromDocumentRequest, Body(description="资料与查重条件")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).draft_from_document(data)
    return SuccessResponse(data=result, msg="资料解析完成")


@PerfIndexAiRouter.post(
    "/draft",
    summary="AI 辅助填写：自然语言生成新增指标草稿",
    response_model=ResponseSchema[IndexDraftOut],
)
async def generate_index_draft_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexDraftRequest, Body(description="自然语言业务描述")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).generate_draft(data)
    return SuccessResponse(data=result, msg="AI 草稿生成完成")


@PerfIndexAiRouter.post(
    "/duplicates",
    summary="AI 语义查重：名称+定义+公式混合检索",
    response_model=ResponseSchema[IndexDuplicateCheckOut],
)
async def check_index_duplicates_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexDuplicateCheckRequest, Body(description="待查重指标")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).duplicates(data)
    return SuccessResponse(data=result, msg="指标查重完成")


@PerfIndexAiRouter.post(
    "/check",
    summary="指标质量检查（规则 + LLM + 查重）",
    response_model=ResponseSchema[IndexQualityOut],
)
async def check_index_quality_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexQualityCheckRequest, Body(description="指标草稿")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).check(data)
    return SuccessResponse(data=result, msg="指标质量检查完成")


@PerfIndexAiRouter.post(
    "/similar",
    summary="指标详情：按需计算相似指标（排除自身）",
    response_model=ResponseSchema[IndexDuplicateCheckOut],
)
async def similar_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexSimilarRequest, Body(description="指标ID")],
) -> JSONResponse:
    result = await IndexAdvisorService(auth, db).similar(data)
    return SuccessResponse(data=result, msg="相似指标计算完成")


@PerfIndexAiRouter.post(
    "/health",
    summary="指标健康度诊断（固定规则，无模型调用）",
    response_model=ResponseSchema[list[IndexHealthOut]],
)
async def index_health_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexHealthRequest, Body(description="指标ID列表")],
) -> JSONResponse:
    items = await IndexHealthService(auth, db).diagnose(data.index_ids)
    return SuccessResponse(data=items, msg="健康度诊断完成")


@PerfIndexAiRouter.post(
    "/health/batch",
    summary="批量健康度诊断：小批量同步返回，大批量进入持久任务队列",
    response_model=ResponseSchema[IndexHealthBatchOut],
)
async def index_health_batch_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexHealthBatchRequest, Body(description="诊断范围")],
) -> JSONResponse:
    index_ids, truncated = await resolve_scope_ids(
        auth,
        db,
        index_ids=data.index_ids,
        dept_id=data.dept_id,
        category=data.category,
        index_type=data.index_type,
        status=data.status,
        keyword=data.keyword,
        limit=data.limit,
    )
    if not index_ids:
        return SuccessResponse(data=batch_result([], {"total": 0}), msg="没有符合条件的指标")
    if (
        len(index_ids) <= settings.INDEX_HEALTH_BATCH_INLINE_MAX
        or not settings.AI_HARNESS_ENABLE
        or not settings.AI_AGENT_WORKER_ENABLE
        or settings.DATABASE_TYPE != "postgres"
    ):
        items, summary = await IndexHealthService(auth, db).diagnose_many(index_ids)
        found = {item.index_id for item in items}
        failed = [{"index_id": index_id, "error": "指标不存在或已删除"} for index_id in index_ids if index_id not in found]
        return SuccessResponse(
            data=batch_result(items, summary, failed=failed, truncated=truncated),
            msg="批量诊断完成",
        )

    register_health_batch_runner()
    task = await enqueue_health_batch(
        principal=Principal.from_auth(auth), index_ids=index_ids, truncated=truncated
    )
    return SuccessResponse(
        data=IndexHealthBatchOut(
            status="queued",
            task_id=task.task_id,
            total=len(index_ids),
            truncated=truncated,
            summary={"queued": len(index_ids)},
        ),
        msg="批量诊断已进入队列",
    )


@PerfIndexAiRouter.get(
    "/health/batch/{task_id}",
    summary="查询批量诊断进度与结果",
    response_model=ResponseSchema[IndexHealthBatchOut],
)
async def index_health_batch_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(description="批量诊断任务ID")],
) -> JSONResponse:
    task = await TaskStore().get(task_id, int(auth.user.id))
    if task is None:
        return SuccessResponse(data=IndexHealthBatchOut(status="failed", task_id=task_id, summary={"error": "任务不存在"}), msg="任务不存在")
    return SuccessResponse(data=batch_from_task(task), msg="查询成功")


@PerfIndexAiRouter.post(
    "/health/batch/{task_id}/cancel",
    summary="取消批量诊断任务",
    response_model=ResponseSchema[IndexHealthBatchOut],
)
async def index_health_batch_cancel_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(description="批量诊断任务ID")],
) -> JSONResponse:
    store = TaskStore()
    cancelled = await store.cancel(task_id, int(auth.user.id))
    task = await store.get(task_id, int(auth.user.id))
    if task is None:
        return SuccessResponse(data=IndexHealthBatchOut(status="failed", task_id=task_id, summary={"error": "任务不存在"}), msg="任务不存在")
    return SuccessResponse(
        data=batch_from_task(task),
        msg="已取消" if cancelled else "任务已结束，无需取消",
    )


@PerfIndexAiRouter.post(
    "/health/batch/{task_id}/retry",
    summary="重试失败的批量诊断任务",
    response_model=ResponseSchema[IndexHealthBatchOut],
)
async def index_health_batch_retry_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(description="批量诊断任务ID")],
) -> JSONResponse:
    store = TaskStore()
    resumed = await store.resume(task_id, int(auth.user.id))
    task = await store.get(task_id, int(auth.user.id))
    if task is None:
        return SuccessResponse(data=IndexHealthBatchOut(status="failed", task_id=task_id, summary={"error": "任务不存在"}), msg="任务不存在")
    if not resumed:
        return SuccessResponse(data=batch_from_task(task), msg="任务当前状态不可重试")
    return SuccessResponse(data=batch_from_task(task), msg="已重新排队")
