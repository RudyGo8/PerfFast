"""业务审计 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/audit` 段。
"""

import urllib.parse
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, StreamResponse, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.utils.common_util import bytes2file_response

from .audit_schema import AuditLogOutSchema, AuditLogQueryParam
from .audit_service import AuditLogService

PerfAuditRouter = APIRouter(route_class=OperationLogRoute, prefix="/audit", tags=["绩效·审计中心"])


@PerfAuditRouter.get("/list", summary="查询业务审计日志", response_model=ResponseSchema[PageResultSchema[AuditLogOutSchema]])
async def get_audit_log_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:audit:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[AuditLogQueryParam, Query(description="审计查询条件")],
) -> JSONResponse:
    result: PageResultSchema[AuditLogOutSchema] = await AuditLogService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result, msg="查询业务审计日志成功")


@PerfAuditRouter.post("/export", summary="导出业务审计日志")
async def export_audit_log_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:audit:export"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[AuditLogQueryParam, Query(description="审计查询条件")],
) -> StreamingResponse:
    content: bytes = await AuditLogService(auth, db).export_list(search=search)
    return StreamResponse(
        data=bytes2file_response(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename={urllib.parse.quote('业务审计日志.xlsx')}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
