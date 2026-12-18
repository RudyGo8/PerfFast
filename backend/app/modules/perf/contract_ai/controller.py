"""经营合约 AI 路由：编制顾问、RulePack 审查、审核简报与文档解析。

权限沿用现有 ``module_perf:contract:query`` / ``module_perf:contract:edit``；
所有数据范围由 ``ContractService`` 在服务层判定，本层不另写一套。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Path, Security, UploadFile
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

from .document import parse_document_async, save_upload
from .schema import (
    ContractAiAnalyzeOut,
    ContractAiBriefOut,
    ContractAiBriefRequest,
    ContractAiContextOut,
    ContractAiDraftFillOut,
    ContractAiDraftFillRequest,
    ContractAiDraftRequest,
    ContractAiRecommendOut,
    ContractAiReviewOut,
    ContractAiReviewRequest,
    ContractDocumentOut,
    ContractTranslationOut,
    ContractTranslationRequest,
)
from .service import ContractAiService
from .task import (
    KIND_BRIEF,
    KIND_DOCUMENT,
    brief_from_task,
    cancel_task,
    document_from_task,
    enqueue_brief,
    enqueue_document,
    find_document_task,
    register_contract_ai_runners,
    retry_brief,
    retry_document,
)

ContractAiRouter = APIRouter(route_class=OperationLogRoute, prefix="/contract/ai", tags=["经营合约 AI"])

READ_PERMISSIONS = ["module_perf:contract:query"]
EDIT_PERMISSIONS = ["module_perf:contract:edit"]


def _principal(auth: AuthSchema) -> Principal:
    return Principal.from_auth(auth)


async def _task_or_404(auth: AuthSchema, task_id: str):
    task = await TaskStore().get(task_id, auth.user.id or 0)
    if task is None:
        raise CustomException(msg="任务不存在或无权访问", code=RET.NOT_FOUND.code)
    return task


@ContractAiRouter.post("/context", summary="合约编制上下文（部门/战略/历史/当前目标）", response_model=ResponseSchema[ContractAiContextOut])
async def contract_ai_context_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiDraftRequest, Body(description="部门/周期与当前草稿")],
) -> JSONResponse:
    result = await ContractAiService(auth, db).context(data)
    return SuccessResponse(data=result, msg="合约上下文查询完成")


@ContractAiRouter.post("/recommend", summary="指标推荐（复用智标推荐，确定性打分）", response_model=ResponseSchema[ContractAiRecommendOut])
async def contract_ai_recommend_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiDraftRequest, Body(description="部门/周期与当前草稿")],
) -> JSONResponse:
    result = await ContractAiService(auth, db).recommend(data)
    return SuccessResponse(data=result, msg="指标推荐完成")


@ContractAiRouter.post("/draft", summary="自主新增指标的智能填充（单次模型调用）", response_model=ResponseSchema[ContractAiDraftFillOut])
async def contract_ai_draft_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(EDIT_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiDraftFillRequest, Body(description="考核意图、部门/周期与当前草稿")],
) -> JSONResponse:
    result = await ContractAiService(auth, db).fill_draft(data)
    return SuccessResponse(data=result, msg="智能填充完成")


@ContractAiRouter.post("/analyze", summary="草稿结构与规则检查（确定性）", response_model=ResponseSchema[ContractAiAnalyzeOut])
async def contract_ai_analyze_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiDraftRequest, Body(description="部门/周期与当前草稿")],
) -> JSONResponse:
    result = await ContractAiService(auth, db).analyze(data)
    return SuccessResponse(data=result, msg="合约检查完成")


@ContractAiRouter.post("/review", summary="RulePack 提交前审查（可选 AI 语义补充）", response_model=ResponseSchema[ContractAiReviewOut])
async def contract_ai_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiReviewRequest, Body(description="合约ID与可选语义审查")],
) -> JSONResponse:
    result = await ContractAiService(auth, db).review(data)
    return SuccessResponse(data=result, msg="合约审查完成")


@ContractAiRouter.post("/brief", summary="EMT/运营审核简报（版本绑定缓存）", response_model=ResponseSchema[ContractAiBriefOut])
async def contract_ai_brief_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractAiBriefRequest, Body(description="合约ID、是否语义分析与异步")],
) -> JSONResponse:
    use_async = (
        data.async_mode
        and data.semantic  # 确定性统计 30ms 内返回，无需排队；只有 AI 分析值得异步
        and settings.AI_HARNESS_ENABLE
        and settings.AI_AGENT_WORKER_ENABLE
        and settings.DATABASE_TYPE == "postgres"
    )
    if use_async:
        task = await enqueue_brief(
            _principal(auth),
            data.contract_id,
            semantic=data.semantic,
            refresh=data.refresh,
        )
        return SuccessResponse(data=brief_from_task(task), msg="审核简报已提交后台生成")
    result = await ContractAiService(auth, db).brief(data)
    return SuccessResponse(data=result, msg="审核简报生成完成")


@ContractAiRouter.get("/brief/tasks/{task_id}", summary="查询审核简报任务", response_model=ResponseSchema[ContractAiBriefOut])
async def contract_ai_brief_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=brief_from_task(task), msg="查询简报任务成功")


@ContractAiRouter.post("/brief/tasks/{task_id}/cancel", summary="取消审核简报任务", response_model=ResponseSchema[dict])
async def contract_ai_brief_cancel_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data={"cancelled": await cancel_task(_principal(auth), task_id)}, msg="取消请求已提交")


@ContractAiRouter.post("/brief/tasks/{task_id}/retry", summary="重试审核简报任务", response_model=ResponseSchema[ContractAiBriefOut])
async def contract_ai_brief_retry_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_BRIEF:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=brief_from_task(await retry_brief(_principal(auth), task)), msg="已重新提交")


@ContractAiRouter.post("/documents", summary="上传并解析合约文档（小文件同步、大文件异步）", response_model=ResponseSchema[ContractDocumentOut])
async def contract_ai_document_upload_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(EDIT_PERMISSIONS))],
    file: Annotated[UploadFile, File(description="PDF/DOCX/XLSX 合约文档")],
) -> JSONResponse:
    scope = await save_upload(file)
    principal = _principal(auth)
    existing = await find_document_task(principal, scope["file_hash"])
    if existing is not None:
        return SuccessResponse(data=document_from_task(existing), msg="复用已完成的解析结果")
    inline_limit = max(0, settings.CONTRACT_DOC_INLINE_MAX_MB) * 1024 * 1024
    can_inline = (
        scope["file_size"] <= inline_limit
        or not settings.AI_HARNESS_ENABLE
        or not settings.AI_AGENT_WORKER_ENABLE
        or settings.DATABASE_TYPE != "postgres"
    )
    if can_inline:
        document = await parse_document_async(
            scope["path"],
            file_name=scope["file_name"],
            file_hash=scope["file_hash"],
            file_size=scope["file_size"],
        )
        return SuccessResponse(data=document, msg="文档解析完成")
    task = await enqueue_document(principal, scope)
    return SuccessResponse(data=document_from_task(task), msg="文档已提交后台解析")


@ContractAiRouter.get("/documents/tasks/{task_id}", summary="查询文档解析任务", response_model=ResponseSchema[ContractDocumentOut])
async def contract_ai_document_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_DOCUMENT:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=document_from_task(task), msg="查询文档解析任务成功")


@ContractAiRouter.post("/documents/tasks/{task_id}/cancel", summary="取消文档解析任务", response_model=ResponseSchema[dict])
async def contract_ai_document_cancel_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_DOCUMENT:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data={"cancelled": await cancel_task(_principal(auth), task_id)}, msg="取消请求已提交")


@ContractAiRouter.post("/documents/tasks/{task_id}/retry", summary="重试文档解析任务", response_model=ResponseSchema[ContractDocumentOut])
async def contract_ai_document_retry_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    task = await _task_or_404(auth, task_id)
    if (task.resolved_scope or {}).get("kind") != KIND_DOCUMENT:
        raise CustomException(msg="任务类型不匹配", code=RET.PARAMERR.code)
    return SuccessResponse(data=document_from_task(await retry_document(_principal(auth), task)), msg="已重新提交")


# 启动登记入口：与 P6 批量诊断一致，由 app lifespan 调用。
__all__ = ["ContractAiRouter", "register_contract_ai_runners"]


@ContractAiRouter.post("/translate", summary="翻译已保存的合约字段", response_model=ResponseSchema[ContractTranslationOut])
async def contract_translation_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractTranslationRequest, Body()],
) -> JSONResponse:
    result = await ContractAiService(auth, db).translate(data)
    return SuccessResponse(data=result, msg="Translation ready")
