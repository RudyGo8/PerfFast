"""绩效指标 AI：推荐与质量检查（只读，不提交审批）。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    IndexDraftOut,
    IndexDraftRequest,
    IndexDuplicateCheckOut,
    IndexDuplicateCheckRequest,
    IndexQualityCheckRequest,
    IndexQualityOut,
    IndexRecommendOut,
    IndexRecommendRequest,
)
from .service import IndexAdvisorService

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
