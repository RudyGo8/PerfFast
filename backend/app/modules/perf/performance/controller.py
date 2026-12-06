"""P8 组织绩效汇总 · 结果详情 / 校验 / 冻结 / 历史版本路由。

路由前缀：`/perf/performance/*`。权限沿用汇总页已有的
`module_perf:review:query` / `module_perf:review:calibrate` / `module_perf:review:archive`，
不新增权限码；COO/CEO 的业务角色限制仍由服务层实时校验。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.modules.perf.review.schema import SummaryCeoReviewSchema, SummaryCooReviewSchema, SummaryPeriodSchema

from .schema import (
    PerformanceConfirmResultSchema,
    PerformanceDetailSchema,
    PerformanceFreezeSchema,
    PerformanceSnapshotListSchema,
    PeriodOverviewSchema,
    SnapshotDetailSchema,
    ValidationReportSchema,
)
from .service import PerformanceService

PerformanceRouter = APIRouter(route_class=OperationLogRoute, prefix="/performance", tags=["绩效·组织绩效汇总"])


@PerformanceRouter.get("/periods", summary="查询历史周期概览", response_model=ResponseSchema[list[PeriodOverviewSchema]])
async def get_performance_periods_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """一次返回所有周期的汇总进度与最近冻结版本，供历史周期切换。"""
    result = await PerformanceService(auth, db).periods()
    return SuccessResponse(data=result, msg="查询历史周期概览成功")


@PerformanceRouter.get("/validate", summary="校验绩效结果", response_model=ResponseSchema[ValidationReportSchema])
async def validate_performance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str, Query(min_length=1, max_length=20, description="周期编码")],
) -> JSONResponse:
    """只读校验：规则、权重、评价完整性、赋分区间、调整原因、归档快照等。"""
    result = await PerformanceService(auth, db).validation(period_code=period_code)
    return SuccessResponse(data=result, msg="校验绩效结果成功")


@PerformanceRouter.get("/history", summary="查询绩效历史版本", response_model=ResponseSchema[PerformanceSnapshotListSchema])
async def get_performance_history_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str, Query(min_length=1, max_length=20, description="周期编码")],
    dept_id: Annotated[int | None, Query(ge=1, description="部门ID；为空取整周期")] = None,
) -> JSONResponse:
    result = await PerformanceService(auth, db).history(period_code=period_code, dept_id=dept_id)
    return SuccessResponse(data=result, msg="查询绩效历史版本成功")


@PerformanceRouter.get("/history/{id}", summary="查看冻结快照", response_model=ResponseSchema[SnapshotDetailSchema])
async def get_performance_snapshot_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="快照ID", ge=1)],
) -> JSONResponse:
    result = await PerformanceService(auth, db).snapshot_detail(id=id)
    return SuccessResponse(data=result, msg="查看冻结快照成功")


@PerformanceRouter.post("/coo-review", summary="COO 核定并冻结", response_model=ResponseSchema[PerformanceConfirmResultSchema])
async def coo_review_performance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:calibrate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryCooReviewSchema, Body(description="COO 核定参数")],
) -> JSONResponse:
    result = await PerformanceService(auth, db).coo_review(period_code=data.period_code, remark=data.remark)
    return SuccessResponse(data=result, msg="COO 核定成功")


@PerformanceRouter.post("/ceo-review", summary="CEO 核定并冻结", response_model=ResponseSchema[PerformanceConfirmResultSchema])
async def ceo_review_performance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:archive"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryCeoReviewSchema, Body(description="CEO 核定参数")],
) -> JSONResponse:
    result = await PerformanceService(auth, db).ceo_review(data)
    return SuccessResponse(data=result, msg="CEO 核定成功")


@PerformanceRouter.post("/archive", summary="归档绩效结果并冻结快照", response_model=ResponseSchema[PerformanceConfirmResultSchema])
async def archive_performance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:archive"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryPeriodSchema, Body(description="归档参数")],
) -> JSONResponse:
    result = await PerformanceService(auth, db).archive(period_code=data.period_code)
    return SuccessResponse(data=result, msg="归档绩效结果成功")


@PerformanceRouter.post("/{id}/freeze", summary="冻结单个部门绩效结果", response_model=ResponseSchema[PerformanceConfirmResultSchema])
async def freeze_performance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:calibrate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="汇总记录ID", ge=1)],
    data: Annotated[PerformanceFreezeSchema, Body(description="冻结参数")],
) -> JSONResponse:
    result = await PerformanceService(auth, db).freeze(id=id, note=data.note)
    return SuccessResponse(data=result, msg="冻结绩效结果成功")


@PerformanceRouter.get("/{id}", summary="查询部门绩效详情", response_model=ResponseSchema[PerformanceDetailSchema])
async def get_performance_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="汇总记录ID", ge=1)],
) -> JSONResponse:
    result = await PerformanceService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询部门绩效详情成功")
