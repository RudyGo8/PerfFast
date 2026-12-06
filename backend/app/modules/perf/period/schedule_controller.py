"""考核排期 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/schedule` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schedule_schema import (
    ScheduleCreateSchema,
    ScheduleOutSchema,
    ScheduleProgressSchema,
    ScheduleQueryParam,
    ScheduleReorderSchema,
    ScheduleStatusSchema,
    ScheduleUpdateSchema,
)
from .schedule_service import ScheduleService

ScheduleRouter = APIRouter(route_class=OperationLogRoute, prefix="/schedule", tags=["考核排期"])


@ScheduleRouter.get("/list", summary="查询排期任务", response_model=ResponseSchema[PageResultSchema[ScheduleOutSchema]])
async def get_schedule_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ScheduleQueryParam, Query(description="排期查询条件")],
) -> JSONResponse:
    result: PageResultSchema[ScheduleOutSchema] = await ScheduleService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result, msg="查询排期任务成功")


@ScheduleRouter.post(
    "/create", status_code=status.HTTP_201_CREATED, summary="新建排期任务", response_model=ResponseSchema[ScheduleOutSchema]
)
async def create_schedule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ScheduleCreateSchema, Body(description="排期任务创建参数")],
) -> JSONResponse:
    result: ScheduleOutSchema = await ScheduleService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新建排期任务成功")


@ScheduleRouter.put("/update/{id}", summary="修改排期任务", response_model=ResponseSchema[ScheduleOutSchema])
async def update_schedule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="排期任务ID", ge=1)],
    data: Annotated[ScheduleUpdateSchema, Body(description="排期任务修改参数")],
) -> JSONResponse:
    result: ScheduleOutSchema = await ScheduleService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改排期任务成功")


@ScheduleRouter.patch("/reorder", summary="批量重排排期任务", response_model=ResponseSchema[None])
async def reorder_schedule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ScheduleReorderSchema, Body(description="按目标顺序排列的任务ID数组")],
) -> JSONResponse:
    await ScheduleService(auth, db).reorder(ids=data.ids)
    return SuccessResponse(msg="排期任务重排成功")


@ScheduleRouter.patch("/status/{id}", summary="更新排期任务状态", response_model=ResponseSchema[ScheduleOutSchema])
async def set_schedule_status_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="排期任务ID", ge=1)],
    data: Annotated[ScheduleStatusSchema, Body(description="任务状态")],
) -> JSONResponse:
    result: ScheduleOutSchema = await ScheduleService(auth, db).set_status(id=id, data=data)
    return SuccessResponse(data=result, msg="更新排期任务状态成功")


@ScheduleRouter.get("/progress/{period_id}", summary="查询排期进度", response_model=ResponseSchema[ScheduleProgressSchema])
async def get_schedule_progress_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_id: Annotated[int, Path(description="考核周期ID", ge=1)],
) -> JSONResponse:
    result: ScheduleProgressSchema = await ScheduleService(auth, db).progress(period_id=period_id)
    return SuccessResponse(data=result, msg="查询排期进度成功")


@ScheduleRouter.delete("/delete/{id}", summary="删除排期任务", response_model=ResponseSchema[None])
async def delete_schedule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="排期任务ID", ge=1)],
) -> JSONResponse:
    await ScheduleService(auth, db).delete(id=id)
    return SuccessResponse(msg="删除排期任务成功")
