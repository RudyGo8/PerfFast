"""数据中心 · 路由。

路径前缀由 `app/api/v1/routers.py` 的 `/perf` 拼接，本文件只声明 `/data-center` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    DataCenterStatusOutSchema,
    DataSourceCreateSchema,
    DataSourceOutSchema,
    DataSourceQueryParam,
    DataSourceUpdateSchema,
    DataSourceValidationOutSchema,
    QualityHandleSchema,
    QualityIssueOutSchema,
    QualityIssueQueryParam,
    QualityScanOutSchema,
    QualityScanSchema,
    QualitySummaryOutSchema,
    SnapshotCreateSchema,
    SnapshotOutSchema,
    SnapshotQueryParam,
    SyncRequestSchema,
)
from .service import DataCenterService

DataCenterRouter = APIRouter(route_class=OperationLogRoute, prefix="/data-center", tags=["绩效·数据中心"])

SyncQueryAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_sync:query"]))]
SyncRunAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_sync:run"]))]
SnapshotQueryAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_snapshot:query"]))]
SnapshotCreateAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_snapshot:create"]))]
QualityQueryAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_quality:query"]))]
QualityHandleAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_quality:handle"]))]
SourceQueryAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_source:query"]))]
SourceConfigAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:data_source:config"]))]


@DataCenterRouter.get("/status", summary="数据中心总览", response_model=ResponseSchema[DataCenterStatusOutSchema])
async def get_data_center_status_controller(
    auth: SyncQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await DataCenterService(auth, db).status()
    return SuccessResponse(data=result, msg="查询数据中心状态成功")


@DataCenterRouter.get(
    "/sync/history",
    summary="同步/快照批次列表",
    response_model=ResponseSchema[PageResultSchema[SnapshotOutSchema]],
)
async def get_sync_history_controller(
    auth: SyncQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[SnapshotQueryParam, Query(description="批次查询条件")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).snapshot_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询同步批次成功")


@DataCenterRouter.post("/sync", summary="发起数据域同步", response_model=ResponseSchema[SnapshotOutSchema])
async def sync_data_domain_controller(
    auth: SyncRunAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SyncRequestSchema, Body(description="数据域同步参数")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).sync(data.domain)
    return SuccessResponse(data=result, msg="数据域同步完成")


@DataCenterRouter.get("/snapshots", summary="快照列表", response_model=ResponseSchema[PageResultSchema[SnapshotOutSchema]])
async def get_snapshot_list_controller(
    auth: SnapshotQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[SnapshotQueryParam, Query(description="快照查询条件")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).snapshot_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询快照列表成功")


@DataCenterRouter.get(
    "/snapshots/{snapshot_id}",
    summary="快照详情",
    response_model=ResponseSchema[SnapshotOutSchema],
)
async def get_snapshot_detail_controller(
    auth: SnapshotQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    snapshot_id: Annotated[int, Path(description="快照ID", ge=1)],
) -> JSONResponse:
    result = await DataCenterService(auth, db).snapshot_detail(snapshot_id)
    return SuccessResponse(data=result, msg="查询快照详情成功")


@DataCenterRouter.post("/snapshots", summary="手工生成快照", response_model=ResponseSchema[SnapshotOutSchema])
async def create_snapshot_controller(
    auth: SnapshotCreateAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SnapshotCreateSchema, Body(description="快照生成参数")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).capture(data.domain)
    return SuccessResponse(data=result, msg="生成快照成功")


@DataCenterRouter.get("/quality/summary", summary="数据质量总览", response_model=ResponseSchema[QualitySummaryOutSchema])
async def get_quality_summary_controller(
    auth: QualityQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await DataCenterService(auth, db).quality_summary()
    return SuccessResponse(data=result, msg="查询数据质量总览成功")


@DataCenterRouter.get(
    "/quality/issues",
    summary="质量问题列表",
    response_model=ResponseSchema[PageResultSchema[QualityIssueOutSchema]],
)
async def get_quality_issue_list_controller(
    auth: QualityQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[QualityIssueQueryParam, Query(description="质量问题查询条件")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).quality_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询质量问题成功")


@DataCenterRouter.post("/quality/scan", summary="执行数据质量扫描", response_model=ResponseSchema[QualityScanOutSchema])
async def scan_quality_controller(
    auth: QualityHandleAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[QualityScanSchema | None, Body(description="扫描参数；为空表示全量")] = None,
) -> JSONResponse:
    result = await DataCenterService(auth, db).scan(data or QualityScanSchema())
    return SuccessResponse(data=result, msg="数据质量扫描完成")


@DataCenterRouter.post(
    "/quality/issues/{issue_id}/resolve",
    summary="解决质量问题",
    response_model=ResponseSchema[QualityIssueOutSchema],
)
async def resolve_quality_issue_controller(
    auth: QualityHandleAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    issue_id: Annotated[int, Path(description="问题ID", ge=1)],
    data: Annotated[QualityHandleSchema, Body(description="处理备注")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).handle_issue(issue_id, "resolved", data)
    return SuccessResponse(data=result, msg="质量问题已解决")


@DataCenterRouter.post(
    "/quality/issues/{issue_id}/ignore",
    summary="忽略质量问题",
    response_model=ResponseSchema[QualityIssueOutSchema],
)
async def ignore_quality_issue_controller(
    auth: QualityHandleAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    issue_id: Annotated[int, Path(description="问题ID", ge=1)],
    data: Annotated[QualityHandleSchema, Body(description="处理备注")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).handle_issue(issue_id, "ignored", data)
    return SuccessResponse(data=result, msg="质量问题已忽略")


@DataCenterRouter.get("/sources", summary="数据源列表", response_model=ResponseSchema[PageResultSchema[DataSourceOutSchema]])
async def get_source_list_controller(
    auth: SourceQueryAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[DataSourceQueryParam, Query(description="数据源查询条件")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).source_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询数据源成功")


@DataCenterRouter.post("/sources", summary="新增外部数据源", response_model=ResponseSchema[DataSourceOutSchema])
async def create_source_controller(
    auth: SourceConfigAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DataSourceCreateSchema, Body(description="数据源新增参数")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).source_create(data)
    return SuccessResponse(data=result, msg="新增数据源成功")


@DataCenterRouter.put("/sources/{source_id}", summary="修改数据源", response_model=ResponseSchema[DataSourceOutSchema])
async def update_source_controller(
    auth: SourceConfigAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    source_id: Annotated[int, Path(description="数据源ID", ge=1)],
    data: Annotated[DataSourceUpdateSchema, Body(description="数据源修改参数")],
) -> JSONResponse:
    result = await DataCenterService(auth, db).source_update(source_id, data)
    return SuccessResponse(data=result, msg="修改数据源成功")


@DataCenterRouter.delete("/sources/{source_id}", summary="删除外部数据源", response_model=ResponseSchema)
async def delete_source_controller(
    auth: SourceConfigAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    source_id: Annotated[int, Path(description="数据源ID", ge=1)],
) -> JSONResponse:
    await DataCenterService(auth, db).source_delete(source_id)
    return SuccessResponse(msg="删除数据源成功")


@DataCenterRouter.post(
    "/sources/{source_id}/validate",
    summary="校验数据源",
    response_model=ResponseSchema[DataSourceValidationOutSchema],
)
async def validate_source_controller(
    auth: SourceConfigAuth,
    db: Annotated[AsyncSession, Depends(db_getter)],
    source_id: Annotated[int, Path(description="数据源ID", ge=1)],
) -> JSONResponse:
    result = await DataCenterService(auth, db).source_validate(source_id)
    return SuccessResponse(data=result, msg="数据源校验完成")
