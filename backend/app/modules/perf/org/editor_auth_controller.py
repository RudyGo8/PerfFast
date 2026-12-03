"""绩效业务 · 编制授权接口。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .editor_auth_schema import (
    EditorAuthCreateResultSchema,
    EditorAuthCreateSchema,
    EditorAuthDeleteSchema,
    EditorAuthDeptOutSchema,
    EditorAuthPeriodOption,
    EditorAuthRowOutSchema,
)
from .editor_auth_service import EditorAuthService

PerfEditorAuthRouter = APIRouter(route_class=OperationLogRoute, prefix="/editor-auth", tags=["绩效·编制授权"])


@PerfEditorAuthRouter.get(
    "/list",
    summary="查询编制授权",
    response_model=ResponseSchema[PageResultSchema[EditorAuthDeptOutSchema] | PageResultSchema[EditorAuthRowOutSchema]],
)
async def get_editor_auth_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    dept_id: Annotated[int | None, Query(ge=1, description="按部门过滤")] = None,
    flat: Annotated[bool, Query(description="按授权记录分页")] = False,
) -> JSONResponse:
    """管理页查询授权记录；旧客户端保留部门分组。"""
    service = EditorAuthService(auth, db)
    get_page = service.get_rows if flat else service.get_list
    page_data = await get_page(dept_id=dept_id, page_no=page.page_no, page_size=page.page_size)
    return SuccessResponse(data=page_data, msg="查询编制授权成功")


@PerfEditorAuthRouter.get("/periods", summary="查询可授权的考核周期", response_model=ResponseSchema[list[EditorAuthPeriodOption]])
async def get_editor_auth_periods_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    periods = await EditorAuthService(auth, db).available_periods()
    return SuccessResponse(data=periods)


@PerfEditorAuthRouter.post(
    "/create",
    status_code=status.HTTP_201_CREATED,
    summary="新增编制授权",
    response_model=ResponseSchema[EditorAuthCreateResultSchema],
)
async def create_editor_auth_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EditorAuthCreateSchema, Body(description="授权参数")],
) -> JSONResponse:
    """把部门 × 编辑人 × 模块展开成授权行；已启用的组合幂等跳过。"""
    result_dict: EditorAuthCreateResultSchema = await EditorAuthService(auth, db).create(data=data)
    return SuccessResponse(data=result_dict, msg="新增编制授权成功")


@PerfEditorAuthRouter.delete("/delete", summary="撤销编制授权", response_model=ResponseSchema[None])
async def delete_editor_auth_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EditorAuthDeleteSchema, Body(description="撤销授权参数（记录ID 或部门+用户+模块）")],
) -> JSONResponse:
    """按记录 ID 批量撤销，或按部门、用户、模块及周期定位。"""
    await EditorAuthService(auth, db).delete(data=data)
    return SuccessResponse(msg="撤销编制授权成功")
