"""考核周期 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/period` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .period_schema import PeriodCreateSchema, PeriodOutSchema, PeriodQueryParam, PeriodUpdateSchema
from .period_service import PeriodService

PeriodRouter = APIRouter(route_class=OperationLogRoute, prefix="/period", tags=["考核周期"])


@PeriodRouter.get("/list", summary="查询考核周期列表", response_model=ResponseSchema[PageResultSchema[PeriodOutSchema]])
async def get_period_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:period:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[PeriodQueryParam, Query(description="周期查询条件")],
) -> JSONResponse:
    result: PageResultSchema[PeriodOutSchema] = await PeriodService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result, msg="查询考核周期列表成功")


@PeriodRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="新建考核周期", response_model=ResponseSchema[PeriodOutSchema])
async def create_period_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:period:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[PeriodCreateSchema, Body(description="周期创建参数")],
) -> JSONResponse:
    result: PeriodOutSchema = await PeriodService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新建考核周期成功")


@PeriodRouter.put("/update/{id}", summary="修改考核周期", response_model=ResponseSchema[PeriodOutSchema])
async def update_period_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:period:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="周期ID", ge=1)],
    data: Annotated[PeriodUpdateSchema, Body(description="周期修改参数")],
) -> JSONResponse:
    result: PeriodOutSchema = await PeriodService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改考核周期成功")


@PeriodRouter.patch("/current/{id}", summary="设为当前周期", response_model=ResponseSchema[PeriodOutSchema])
async def set_current_period_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:period:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="周期ID", ge=1)],
) -> JSONResponse:
    result: PeriodOutSchema = await PeriodService(auth, db).set_current(id=id)
    return SuccessResponse(data=result, msg="设置当前周期成功")
