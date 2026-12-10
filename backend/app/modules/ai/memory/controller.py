"""记忆治理接口：个人记忆管理 + 部门/组织级治理。

权限三段式：
- ``module_ai:memory:query`` 查看本人可见记忆；
- ``module_ai:memory:manage`` 登记候选、确认/撤销/修改/删除有权管理的记忆；
- ``module_ai:memory:govern`` 过期清理、语义重建与来源失效（部门/组织级治理）。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .retrieval import MemoryRetriever
from .schema import (
    MemoryCreateSchema,
    MemoryIdsSchema,
    MemoryOutSchema,
    MemoryQueryParam,
    MemoryRecallItem,
    MemoryRecallOut,
    MemoryStatsOut,
    MemoryUpdateSchema,
)
from .service import MemoryService

MemoryRouter = APIRouter(route_class=OperationLogRoute, prefix="/memory", tags=["AI 组织记忆"])

QUERY = "module_ai:memory:query"
MANAGE = "module_ai:memory:manage"
GOVERN = "module_ai:memory:govern"


class MemoryInvalidateSchema(BaseModel):
    object_type: str = Field(min_length=1, max_length=64, description="业务对象类型")
    object_id: str = Field(min_length=1, max_length=64, description="业务对象ID")
    reason: str = Field(default="", max_length=200, description="失效原因")


@MemoryRouter.get("/list", summary="查询可见记忆", response_model=ResponseSchema[PageResultSchema[MemoryOutSchema]])
async def list_memories_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[MemoryQueryParam, Depends()],
) -> JSONResponse:
    result = await MemoryService(auth, db).page(page.page_no, page.page_size, search)
    return SuccessResponse(data=result, msg="获取记忆列表成功")


@MemoryRouter.get("/detail/{memory_id}", summary="记忆详情", response_model=ResponseSchema[MemoryOutSchema])
async def detail_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    memory_id: Annotated[str, Path(description="记忆标识")],
) -> JSONResponse:
    result = await MemoryService(auth, db).get(memory_id)
    return SuccessResponse(data=result, msg="获取记忆成功")


@MemoryRouter.get("/recall", summary="只读召回已确认记忆", response_model=ResponseSchema[MemoryRecallOut])
async def recall_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    query: Annotated[str, Query(max_length=500, description="检索问题")],
    limit: Annotated[int, Query(ge=1, le=20, description="最多返回条数")] = 5,
) -> JSONResponse:
    """给个性化推荐等下游使用的只读召回：不注入会话、不计使用次数。"""
    pack = await MemoryRetriever(auth, db).retrieve(query, limit=limit, touch=False)
    scores = {item.memory_id: item.score for item in pack.trace.items}
    items = [
        MemoryRecallItem(
            memory_id=row.memory_id,
            title=row.title,
            content=row.content,
            kind=row.kind,
            scope=row.scope,
            trust_level=row.trust_level,
            version=row.version,
            score=scores.get(row.memory_id, 0.0),
            source_type=row.source_type,
        )
        for row in pack.items
    ]
    return SuccessResponse(data=MemoryRecallOut(items=items, trace=pack.trace), msg="召回成功")


@MemoryRouter.get("/stats", summary="记忆统计", response_model=ResponseSchema[MemoryStatsOut])
async def memory_stats_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await MemoryService(auth, db).stats()
    return SuccessResponse(data=result, msg="获取记忆统计成功")


@MemoryRouter.post("/candidate", summary="登记候选记忆", response_model=ResponseSchema[MemoryOutSchema])
async def create_candidate_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MemoryCreateSchema, Body(description="候选记忆")],
) -> JSONResponse:
    row = await MemoryService(auth, db).create_candidate(data)
    return SuccessResponse(data=MemoryOutSchema.model_validate(row), msg="已登记为候选记忆，确认后才会参与回答")


@MemoryRouter.post("/confirm", summary="确认记忆", response_model=ResponseSchema[list[MemoryOutSchema]])
async def confirm_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MemoryIdsSchema, Body(description="确认记忆")],
) -> JSONResponse:
    result = await MemoryService(auth, db).confirm(data.ids)
    return SuccessResponse(data=result, msg="确认记忆成功")


@MemoryRouter.post("/revoke", summary="撤销记忆", response_model=ResponseSchema[int])
async def revoke_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MemoryIdsSchema, Body(description="撤销记忆")],
) -> JSONResponse:
    result = await MemoryService(auth, db).revoke(data.ids, data.reason)
    return SuccessResponse(data=result, msg="撤销记忆成功")


@MemoryRouter.put("/update/{memory_id}", summary="纠正记忆内容", response_model=ResponseSchema[MemoryOutSchema])
async def update_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    memory_id: Annotated[str, Path(description="记忆标识")],
    data: Annotated[MemoryUpdateSchema, Body(description="更新内容")],
) -> JSONResponse:
    result = await MemoryService(auth, db).update(memory_id, data)
    return SuccessResponse(data=result, msg="更新记忆成功")


@MemoryRouter.delete("/delete", summary="删除记忆", response_model=ResponseSchema[int])
async def delete_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MemoryIdsSchema, Body(description="删除记忆")],
) -> JSONResponse:
    result = await MemoryService(auth, db).delete(data.ids)
    return SuccessResponse(data=result, msg="删除记忆成功")


@MemoryRouter.post("/expire", summary="到期记忆清理", response_model=ResponseSchema[int])
async def expire_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([GOVERN]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await MemoryService(auth, db).expire_due()
    return SuccessResponse(data=result, msg="到期记忆已清理")


@MemoryRouter.post("/reindex", summary="按需重建记忆向量", response_model=ResponseSchema[int])
async def reindex_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([GOVERN]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    limit: Annotated[int, Query(ge=1, le=200, description="单次重建条数")] = 50,
) -> JSONResponse:
    result = await MemoryRetriever(auth, db).reindex(limit=limit)
    return SuccessResponse(data=result, msg="记忆向量重建完成")


@MemoryRouter.post("/invalidate", summary="业务来源变更后失效记忆", response_model=ResponseSchema[int])
async def invalidate_memory_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([GOVERN]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MemoryInvalidateSchema, Body(description="失效对象")],
) -> JSONResponse:
    result = await MemoryService(auth, db).invalidate_source(
        object_type=data.object_type, object_id=data.object_id, reason=data.reason
    )
    return SuccessResponse(data=result, msg="关联记忆已置为待重新确认")
