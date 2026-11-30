"""绩效业务 · 战略域路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/strategy` 段。
权限码统一 `module_perf:strategy:<query|edit>`；本域没有新增/删除入口（旧系统战略数据只读，
季度跟踪与支撑度走编辑权限）。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .strategy_schema import (
    StrategyOutSchema,
    StrategyStatsOutSchema,
    StrategySupportOutSchema,
    StrategySupportQueryParam,
    StrategySupportSaveSchema,
    StrategyTrackingOutSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveResultSchema,
    StrategyTrackingSaveSchema,
    StrategyTreeQueryParam,
)
from .strategy_service import StrategyService

PerfStrategyRouter = APIRouter(route_class=OperationLogRoute, prefix="/strategy", tags=["绩效·战略管理"])


@PerfStrategyRouter.get("/tree", summary="查询战略三级树", response_model=ResponseSchema[list[StrategyOutSchema]])
async def get_strategy_tree_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyTreeQueryParam, Query(description="战略树筛选条件")],
) -> JSONResponse:
    result: list[StrategyOutSchema] = await StrategyService(auth, db).tree(query=search)
    return SuccessResponse(data=result, msg="查询战略树成功")


@PerfStrategyRouter.get("/stats", summary="查询战略地图统计", response_model=ResponseSchema[StrategyStatsOutSchema])
async def get_strategy_stats_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: StrategyStatsOutSchema = await StrategyService(auth, db).stats()
    return SuccessResponse(data=result, msg="查询战略统计成功")


@PerfStrategyRouter.get("/tracking/periods", summary="查询季度跟踪周期列表", response_model=ResponseSchema[list[str]])
async def get_tracking_periods_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: list[str] = await StrategyService(auth, db).tracking_periods()
    return SuccessResponse(data=result, msg="查询跟踪周期成功")


@PerfStrategyRouter.get("/tracking", summary="查询季度跟踪列表", response_model=ResponseSchema[PageResultSchema[StrategyTrackingOutSchema]])
async def get_tracking_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[StrategyTrackingQueryParam, Query(description="季度跟踪筛选条件")],
) -> JSONResponse:
    result: PageResultSchema[StrategyTrackingOutSchema] = await StrategyService(auth, db).tracking_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询季度跟踪列表成功")


@PerfStrategyRouter.post("/tracking/save", summary="批量保存季度跟踪", response_model=ResponseSchema[StrategyTrackingSaveResultSchema])
async def save_tracking_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyTrackingSaveSchema, Body(description="季度跟踪记录列表")],
) -> JSONResponse:
    saved_count: int = await StrategyService(auth, db).tracking_save(data=data)
    result = StrategyTrackingSaveResultSchema(saved_count=saved_count)
    return SuccessResponse(data=result, msg="保存季度跟踪成功")


@PerfStrategyRouter.get("/support/list", summary="查询战略执行支撑度列表", response_model=ResponseSchema[PageResultSchema[StrategySupportOutSchema]])
async def get_support_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[StrategySupportQueryParam, Query(description="支撑度筛选条件")],
) -> JSONResponse:
    result: PageResultSchema[StrategySupportOutSchema] = await StrategyService(auth, db).support_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询战略支撑度列表成功")


@PerfStrategyRouter.post("/support/save", summary="录入或修改战略执行支撑度", response_model=ResponseSchema[StrategySupportOutSchema])
async def save_support_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:strategy:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategySupportSaveSchema, Body(description="支撑度评分")],
) -> JSONResponse:
    result: StrategySupportOutSchema = await StrategyService(auth, db).support_save(data=data)
    return SuccessResponse(data=result, msg="保存战略支撑度成功")
