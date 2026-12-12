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
    DataDemandAssignSchema,
    DataDemandCreateSchema,
    DataDemandOutSchema,
    DataDemandQueryParam,
    DataDemandStatusSchema,
    DataDemandUpdateSchema,
    DemandEvidenceSchema,
    DemandHistorySchema,
    DemandProgressSchema,
    DwTableCreateSchema,
    DwTableOutSchema,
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
    data: Annotated[DataDemandStatusSchema, Body(description="目标状态与可选运营反馈")],
) -> JSONResponse:
    result: DataDemandOutSchema = await DataDemandService(auth, db).change_status(id=id, data=data)
    return SuccessResponse(data=result, msg="数据需求状态流转成功")


@DemandRouter.post("/assign/{id}", summary="分配数据需求", response_model=ResponseSchema[DataDemandOutSchema])
async def assign_demand_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:status"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="数据需求ID", ge=1)],
    data: Annotated[DataDemandAssignSchema, Body(description="承接部门/负责人/截止时间")],
) -> JSONResponse:
    result: DataDemandOutSchema = await DataDemandService(auth, db).assign(id=id, data=data)
    return SuccessResponse(data=result, msg="分配数据需求成功")


@DemandRouter.get("/progress", summary="查询数据需求进度", response_model=ResponseSchema[DemandProgressSchema])
async def get_demand_progress_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[DataDemandQueryParam, Query(description="与列表相同的筛选条件；周期为空取当前周期")],
) -> JSONResponse:
    result: DemandProgressSchema = await DataDemandService(auth, db).progress(search=search)
    return SuccessResponse(data=result, msg="查询数据需求进度成功")


@DemandRouter.get("/history/{id}", summary="查询数据需求历史记录", response_model=ResponseSchema[list[DemandHistorySchema]])
async def get_demand_history_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="数据需求ID", ge=1)],
) -> JSONResponse:
    result: list[DemandHistorySchema] = await DataDemandService(auth, db).history(id=id)
    return SuccessResponse(data=result, msg="查询数据需求历史记录成功")


@DemandRouter.get("/evidence", summary="P7 数据合集证据包", response_model=ResponseSchema[DemandEvidenceSchema])
async def get_demand_evidence_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str, Query(min_length=1, max_length=20, description="周期编码（必填）")],
    dept_id: Annotated[int | None, Query(ge=1, description="部门ID（按承接或应用部门过滤）")] = None,
    index_uuid: Annotated[str | None, Query(max_length=64, description="指标库UUID")] = None,
    index_id: Annotated[int | None, Query(ge=1, description="指标库ID")] = None,
    index_name: Annotated[str | None, Query(max_length=500, description="指标名称（手工指标兜底匹配）")] = None,
) -> JSONResponse:
    """P7 稳定接口契约（`data-collection-evidence/v1`）：只读返回可引用的数据合集证据。"""
    result: DemandEvidenceSchema = await DataDemandService(auth, db).evidence(
        period_code=period_code, dept_id=dept_id, index_uuid=index_uuid, index_id=index_id, index_name=index_name,
    )
    return SuccessResponse(data=result, msg="查询数据合集证据成功")


@DemandRouter.delete("/delete/{id}", summary="删除数据单据", response_model=ResponseSchema[None])
async def delete_demand_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="数据需求ID", ge=1)],
) -> JSONResponse:
    """运营删除误建单据（逻辑删除并留痕）。"""
    await DataDemandService(auth, db).delete(id=id)
    return SuccessResponse(msg="删除数据单据成功")


@DemandRouter.get("/dw-tables", summary="查询数仓表目录", response_model=ResponseSchema[list[DwTableOutSchema]])
async def get_dw_table_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: list[DwTableOutSchema] = await DataDemandService(auth, db).dw_tables()
    return SuccessResponse(data=result, msg="查询数仓表目录成功")


@DemandRouter.post(
    "/dw-tables", status_code=status.HTTP_201_CREATED, summary="新增数仓表目录", response_model=ResponseSchema[DwTableOutSchema]
)
async def create_dw_table_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DwTableCreateSchema, Body(description="数仓表目录参数")],
) -> JSONResponse:
    result: DwTableOutSchema = await DataDemandService(auth, db).dw_table_create(data=data)
    return SuccessResponse(data=result, msg="新增数仓表目录成功")


@DemandRouter.delete("/dw-tables/{id}", summary="移除数仓表目录", response_model=ResponseSchema[None])
async def delete_dw_table_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:demand:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="目录条目ID", ge=1)],
) -> JSONResponse:
    await DataDemandService(auth, db).dw_table_delete(id=id)
    return SuccessResponse(msg="移除数仓表目录成功")
