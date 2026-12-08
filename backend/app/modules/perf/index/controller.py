"""指标域 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件声明 `/index` 段。
"""

import urllib.parse
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, StreamResponse, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.utils.common_util import bytes2file_response

from .change_service import IndexChangeService
from .library_service import IndexLibraryService
from .pending_service import PendingIndexService
from .schema import (
    IndexApproveSchema,
    IndexChangeOutSchema,
    IndexChangeQueryParam,
    IndexChangeStatsSchema,
    IndexContractRefSchema,
    IndexCreateSchema,
    IndexDeleteSchema,
    IndexDuplicateOutSchema,
    IndexMetaOutSchema,
    IndexOutSchema,
    IndexQueryParam,
    IndexRejectSchema,
    IndexResubmitSchema,
    IndexUpdateSchema,
    IndexVersionOutSchema,
    IndexWithdrawSchema,
    PendingIndexCreateSchema,
    PendingIndexOutSchema,
    PendingIndexQueryParam,
    PendingIndexStatisticsSchema,
    PendingIndexSubmitSchema,
    PendingIndexUpdateSchema,
)

PerfIndexRouter = APIRouter(route_class=OperationLogRoute, prefix="/index", tags=["绩效·指标管理"])


# ============================ 指标库 ============================
@PerfIndexRouter.get("/list", summary="查询指标库列表", response_model=ResponseSchema[PageResultSchema[IndexOutSchema]])
async def get_index_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[IndexQueryParam, Query(description="指标查询条件")],
) -> JSONResponse:
    result: PageResultSchema[IndexOutSchema] = await IndexLibraryService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询指标库列表成功")


@PerfIndexRouter.post("/export", summary="导出指标台账")
async def export_index_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:export"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[IndexQueryParam, Query(description="指标查询条件")],
) -> StreamingResponse:
    content: bytes = await IndexLibraryService(auth, db).export_list(search=search)
    return StreamResponse(
        data=bytes2file_response(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename={urllib.parse.quote('指标台账.xlsx')}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@PerfIndexRouter.get("/meta", summary="查询指标筛选项", response_model=ResponseSchema[IndexMetaOutSchema])
async def get_index_meta_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: IndexMetaOutSchema = await IndexLibraryService(auth, db).meta()
    return SuccessResponse(data=result, msg="查询指标筛选项成功")


@PerfIndexRouter.get("/duplicate", summary="指标名称查重", response_model=ResponseSchema[IndexDuplicateOutSchema])
async def check_index_duplicate_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query", "module_perf:index:add", "module_perf:index:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    name: Annotated[str, Query(min_length=1, max_length=500, description="指标名称")],
) -> JSONResponse:
    result: IndexDuplicateOutSchema = await IndexLibraryService(auth, db).check_duplicate(name=name)
    return SuccessResponse(data=result, msg="指标查重成功")


@PerfIndexRouter.get("/detail/{id}", summary="查询指标详情", response_model=ResponseSchema[IndexOutSchema])
async def get_index_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="指标ID", ge=1)],
) -> JSONResponse:
    result: IndexOutSchema = await IndexLibraryService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询指标详情成功")


@PerfIndexRouter.get("/versions/{id}", summary="查询指标版本历史", response_model=ResponseSchema[list[IndexVersionOutSchema]])
async def get_index_versions_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="指标ID", ge=1)],
) -> JSONResponse:
    result: list[IndexVersionOutSchema] = await IndexLibraryService(auth, db).versions(id=id)
    return SuccessResponse(data=result, msg="查询指标版本成功")


@PerfIndexRouter.get("/contract-refs/{id}", summary="查询指标近两期经营合约引用", response_model=ResponseSchema[list[IndexContractRefSchema]])
async def get_index_contract_refs_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="指标ID", ge=1)],
) -> JSONResponse:
    result: list[IndexContractRefSchema] = await IndexLibraryService(auth, db).contract_refs(id=id)
    return SuccessResponse(data=result, msg="查询指标合约引用成功")


@PerfIndexRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="提交指标新增申请", response_model=ResponseSchema[IndexChangeOutSchema])
async def create_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexCreateSchema, Body(description="指标新增申请参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexLibraryService(auth, db).create_application(data=data)
    return SuccessResponse(data=result, msg="指标新增申请已提交审批")


@PerfIndexRouter.put("/update/{id}", summary="提交指标修改申请", response_model=ResponseSchema[IndexChangeOutSchema])
async def update_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="指标ID", ge=1)],
    data: Annotated[IndexUpdateSchema, Body(description="指标修改申请参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexLibraryService(auth, db).update_application(id=id, data=data)
    return SuccessResponse(data=result, msg="指标修改申请已提交审批")


@PerfIndexRouter.delete("/delete", summary="提交指标废弃申请", response_model=ResponseSchema[dict])
async def delete_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexDeleteSchema, Body(description="指标废弃申请参数")],
) -> JSONResponse:
    change_nos: list[str] = await IndexLibraryService(auth, db).delete_applications(ids=data.ids, reason=data.reason)
    return SuccessResponse(
        data={"count": len(change_nos), "change_nos": change_nos},
        msg=f"已提交 {len(change_nos)} 条指标废弃申请",
    )


# ============================ 指标变更审批 ============================
@PerfIndexRouter.get("/change/list", summary="查询指标变更审批列表", response_model=ResponseSchema[PageResultSchema[IndexChangeOutSchema]])
async def get_index_change_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:review"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[IndexChangeQueryParam, Query(description="变更审批查询条件")],
) -> JSONResponse:
    result: PageResultSchema[IndexChangeOutSchema] = await IndexChangeService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询指标变更审批列表成功")


@PerfIndexRouter.get("/change/stats", summary="查询指标审批中心统计", response_model=ResponseSchema[IndexChangeStatsSchema])
async def get_index_change_stats_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:review"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: IndexChangeStatsSchema = await IndexChangeService(auth, db).stats()
    return SuccessResponse(data=result, msg="查询指标审批统计成功")


@PerfIndexRouter.get("/change/detail/{id}", summary="查询指标变更审批详情", response_model=ResponseSchema[IndexChangeOutSchema])
async def get_index_change_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:review"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="审批单ID", ge=1)],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexChangeService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询指标变更审批详情成功")


@PerfIndexRouter.post("/change/approve", summary="指标变更审批通过", response_model=ResponseSchema[IndexChangeOutSchema])
async def approve_index_change_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:approve", "module_perf:index:review"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexApproveSchema, Body(description="审批通过参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexChangeService(auth, db).approve(
        id=data.id,
        round_no=data.round,
        legacy_only="module_perf:index:approve" not in auth.permissions,
        comment=data.comment,
    )
    return SuccessResponse(data=result, msg="审批通过成功")


@PerfIndexRouter.post("/change/reject", summary="指标变更审批驳回", response_model=ResponseSchema[IndexChangeOutSchema])
async def reject_index_change_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:approve", "module_perf:index:review"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexRejectSchema, Body(description="审批驳回参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexChangeService(auth, db).reject(
        id=data.id, round_no=data.round, reason=data.reason,
        legacy_only="module_perf:index:approve" not in auth.permissions,
    )
    return SuccessResponse(data=result, msg="审批驳回成功")


@PerfIndexRouter.post(
    "/change/resubmit",
    summary="指标变更审批重新提交",
    response_model=ResponseSchema[IndexChangeOutSchema],
)
async def resubmit_index_change_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexResubmitSchema, Body(description="重新提交参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexChangeService(auth, db).resubmit(id=data.id)
    return SuccessResponse(data=result, msg="重新提交成功")


@PerfIndexRouter.post(
    "/change/withdraw",
    summary="撤回指标审批申请",
    response_model=ResponseSchema[IndexChangeOutSchema],
)
async def withdraw_index_change_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[IndexWithdrawSchema, Body(description="撤回参数")],
) -> JSONResponse:
    result: IndexChangeOutSchema = await IndexChangeService(auth, db).withdraw(
        id=data.id, reason=data.reason
    )
    return SuccessResponse(data=result, msg="撤回成功")


# ============================ 待确认指标库 ============================
@PerfIndexRouter.get("/pending/list", summary="查询待确认指标列表", response_model=ResponseSchema[PageResultSchema[PendingIndexOutSchema]])
async def get_pending_index_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:pending"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[PendingIndexQueryParam, Query(description="待确认指标查询条件")],
) -> JSONResponse:
    result: PageResultSchema[PendingIndexOutSchema] = await PendingIndexService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询待确认指标列表成功")


@PerfIndexRouter.get("/pending/statistics", summary="待确认指标统计卡", response_model=ResponseSchema[PendingIndexStatisticsSchema])
async def get_pending_index_statistics_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:pending"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: PendingIndexStatisticsSchema = await PendingIndexService(auth, db).statistics()
    return SuccessResponse(data=result, msg="查询待确认指标统计成功")


@PerfIndexRouter.post("/pending/create", status_code=status.HTTP_201_CREATED, summary="新建待确认指标", response_model=ResponseSchema[PendingIndexOutSchema])
async def create_pending_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:pending_add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[PendingIndexCreateSchema, Body(description="待确认指标创建参数")],
) -> JSONResponse:
    result: PendingIndexOutSchema = await PendingIndexService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新建待确认指标成功")


@PerfIndexRouter.put("/pending/update/{id}", summary="修改待确认指标", response_model=ResponseSchema[PendingIndexOutSchema])
async def update_pending_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:pending_edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="候选ID", ge=1)],
    data: Annotated[PendingIndexUpdateSchema, Body(description="待确认指标修改参数")],
) -> JSONResponse:
    result: PendingIndexOutSchema = await PendingIndexService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改待确认指标成功")


@PerfIndexRouter.delete("/pending/delete", summary="删除待确认指标", response_model=ResponseSchema[dict])
async def delete_pending_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:pending_delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    ids: Annotated[list[int], Body(description="候选ID列表")],
) -> JSONResponse:
    count: int = await PendingIndexService(auth, db).delete(ids=ids)
    return SuccessResponse(data={"count": count}, msg=f"已删除 {count} 条待确认指标")


@PerfIndexRouter.post("/pending/submit", summary="发起收录审批", response_model=ResponseSchema[PendingIndexOutSchema])
async def submit_pending_index_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:index:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[PendingIndexSubmitSchema, Body(description="收录审批参数")],
) -> JSONResponse:
    result: PendingIndexOutSchema = await PendingIndexService(auth, db).submit(data=data)
    return SuccessResponse(data=result, msg="已发起收录审批")
