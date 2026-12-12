"""绩效业务 · 编辑者授权接口。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .editor_auth_schema import (
    EditorAuthCheckOutSchema,
    EditorAuthCreateResultSchema,
    EditorAuthCreateSchema,
    EditorAuthGrantOutSchema,
    EditorAuthHistoryOutSchema,
    EditorAuthOptionsOutSchema,
    EditorAuthPeriodOption,
    EditorAuthStatsOutSchema,
    EditorAuthStatusSchema,
    EditorAuthUpdateSchema,
)
from .editor_auth_service import EditorAuthService

PerfEditorAuthRouter = APIRouter(route_class=OperationLogRoute, prefix="/editor-auth", tags=["绩效·编辑者授权"])


@PerfEditorAuthRouter.get("/list", summary="查询编辑者授权", response_model=ResponseSchema[PageResultSchema[EditorAuthGrantOutSchema]])
async def get_editor_auth_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    dept_id: Annotated[int | None, Query(ge=1, description="按部门过滤")] = None,
    module: Annotated[str | None, Query(max_length=50, description="按授权模块过滤")] = None,
    mode: Annotated[str | None, Query(max_length=20, description="按授权方式过滤（custom/inherit）")] = None,
    status: Annotated[int | None, Query(ge=0, le=2, description="按授权状态过滤")] = None,
    keyword: Annotated[str | None, Query(max_length=100, description="部门/被考核人/辅助编辑者姓名或账号")] = None,
) -> JSONResponse:
    page_data = await EditorAuthService(auth, db).get_grants(
        dept_id=dept_id,
        module=module,
        mode=mode,
        status=status,
        keyword=keyword,
        page_no=page.page_no,
        page_size=page.page_size,
    )
    return SuccessResponse(data=page_data, msg="查询编辑者授权成功")


@PerfEditorAuthRouter.get("/stats", summary="查询授权统计", response_model=ResponseSchema[EditorAuthStatsOutSchema])
async def get_editor_auth_stats_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await EditorAuthService(auth, db).stats()
    return SuccessResponse(data=result, msg="查询授权统计成功")


@PerfEditorAuthRouter.get("/periods", summary="查询可授权的考核周期", response_model=ResponseSchema[list[EditorAuthPeriodOption]])
async def get_editor_auth_periods_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    periods = await EditorAuthService(auth, db).available_periods()
    return SuccessResponse(data=periods)


@PerfEditorAuthRouter.get("/options", summary="查询授权可选项", response_model=ResponseSchema[EditorAuthOptionsOutSchema])
async def get_editor_auth_options_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await EditorAuthService(auth, db).options()
    return SuccessResponse(data=result, msg="查询授权可选项成功")


@PerfEditorAuthRouter.get("/history", summary="查询授权留痕", response_model=ResponseSchema[list[EditorAuthHistoryOutSchema]])
async def get_editor_auth_history_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    dept_id: Annotated[int, Query(ge=1, description="授权部门ID")],
    user_id: Annotated[int, Query(ge=1, description="辅助编辑者用户ID")],
    period_id: Annotated[int | None, Query(ge=1, description="考核周期ID；空表示所有周期")] = None,
) -> JSONResponse:
    result = await EditorAuthService(auth, db).history(dept_id=dept_id, user_id=user_id, period_id=period_id)
    return SuccessResponse(data=result, msg="查询授权留痕成功")


@PerfEditorAuthRouter.post(
    "/create",
    status_code=status.HTTP_201_CREATED,
    summary="新增编辑者授权",
    response_model=ResponseSchema[EditorAuthCreateResultSchema],
)
async def create_editor_auth_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:add"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EditorAuthCreateSchema, Body(description="授权参数")],
) -> JSONResponse:
    """把部门 × 辅助编辑者 × 模块展开成授权行；已生效的组合幂等跳过。"""
    result = await EditorAuthService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新增编辑者授权成功")


@PerfEditorAuthRouter.put("/update", summary="编辑编辑者授权", response_model=ResponseSchema[EditorAuthGrantOutSchema])
async def update_editor_auth_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EditorAuthUpdateSchema, Body(description="授权编辑参数")],
) -> JSONResponse:
    result = await EditorAuthService(auth, db).update(data=data)
    return SuccessResponse(data=result, msg="编辑编辑者授权成功")


@PerfEditorAuthRouter.patch("/status", summary="切换授权状态", response_model=ResponseSchema[int])
async def set_editor_auth_status_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[EditorAuthStatusSchema, Body(description="目标状态与说明")],
) -> JSONResponse:
    count = await EditorAuthService(auth, db).set_status(data=data)
    return SuccessResponse(data=count, msg="切换授权状态成功")


@PerfEditorAuthRouter.post("/check-invalid", summary="调岗/离职校验", response_model=ResponseSchema[EditorAuthCheckOutSchema])
async def check_editor_auth_invalid_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:editor_auth:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """辅助编辑者账号停用或离职的授权立即失效；返回本次失效条数。"""
    result = await EditorAuthService(auth, db).check_invalid()
    return SuccessResponse(data=result, msg="校验完成")
