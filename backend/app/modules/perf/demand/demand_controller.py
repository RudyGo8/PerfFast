"""数据需求（数据合集）· 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/demand` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .demand_schema import (
    DataDemandCreateSchema,
    DataDemandOutSchema,
    DataDemandQueryParam,
    DataDemandStatusSchema,
    DataDemandUpdateSchema,
)
from .demand_service import DataDemandService

DemandRouter = APIRouter(route_class=OperationLogRoute, prefix="/demand", tags=["绩效·数据合集"])


@DemandRouter.get("/list", summary="查询数据需求列表", response_model=ResponseSchema[PageResultSchema[DataDemandOutSchema]])
async def get_demand_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[DataDemandQueryParam, Query(description="数据需求查询条件")],
) -> JSONResponse:
    result: PageResultSchema[DataDemandOutSchema] = await DataDemandService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result, msg="查询数据需求列表成功")


@DemandRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="新建数据需求", response_model=ResponseSchema[DataDemandOutSchema])
async def create_demand_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DataDemandCreateSchema, Body(description="数据需求创建参数")],
) -> JSONResponse:
    result: DataDemandOutSchema = await DataDemandService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新建数据需求成功")


@DemandRouter.put("/update/{id}", summary="修改数据需求", response_model=ResponseSchema[DataDemandOutSchema])
async def update_demand_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="数据需求ID", ge=1)],
    data: Annotated[DataDemandUpdateSchema, Body(description="数据需求修改参数")],
) -> JSONResponse:
    result: DataDemandOutSchema = await DataDemandService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改数据需求成功")


@DemandRouter.patch("/status/{id}", summary="数据需求状态流转", response_model=ResponseSchema[DataDemandOutSchema])
async def change_demand_status_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:status"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="数据需求ID", ge=1)],
    data: Annotated[DataDemandStatusSchema, Body(description="目标状态")],
) -> JSONResponse:
    result: DataDemandOutSchema = await DataDemandService(auth, db).change_status(id=id, data=data)
    return SuccessResponse(data=result, msg="数据需求状态流转成功")
