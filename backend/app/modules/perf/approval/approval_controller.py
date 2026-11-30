"""公共审批 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/approval` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .approval_schema import (
    ApprovalActionSchema,
    ApprovalInstanceOutSchema,
    ApprovalQueryParam,
    ApprovalRejectSchema,
    ApprovalResubmitSchema,
    ApprovalSubmitSchema,
    ApprovalTodoOutSchema,
    ApprovalWithdrawSchema,
)
from .approval_service import ApprovalService

ApprovalRouter = APIRouter(route_class=OperationLogRoute, prefix="/approval", tags=["公共审批"])


@ApprovalRouter.get("/todo", summary="我的待办", response_model=ResponseSchema[list[ApprovalTodoOutSchema]])
async def get_approval_todo_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[ApprovalQueryParam, Query(description="待办查询条件")],
) -> JSONResponse:
    result: list[ApprovalTodoOutSchema] = await ApprovalService(auth, db).todo(search=search)
    return SuccessResponse(data=result, msg="查询我的待办成功")


@ApprovalRouter.get("/instance/{id}", summary="审批实例详情", response_model=ResponseSchema[ApprovalInstanceOutSchema])
async def get_approval_instance_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="审批实例ID", ge=1)],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询审批实例详情成功")


@ApprovalRouter.post(
    "/submit", status_code=status.HTTP_201_CREATED, summary="提交审批", response_model=ResponseSchema[ApprovalInstanceOutSchema]
)
async def submit_approval_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ApprovalSubmitSchema, Body(description="审批提交参数")],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).submit(data=data)
    return SuccessResponse(data=result, msg="提交审批成功")


@ApprovalRouter.post("/approve", summary="审批通过", response_model=ResponseSchema[ApprovalInstanceOutSchema])
async def approve_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:approve"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ApprovalActionSchema, Body(description="审批通过参数")],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).approve(data=data)
    return SuccessResponse(data=result, msg="审批通过成功")


@ApprovalRouter.post("/reject", summary="审批驳回", response_model=ResponseSchema[ApprovalInstanceOutSchema])
async def reject_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:approve"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ApprovalRejectSchema, Body(description="审批驳回参数")],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).reject(data=data)
    return SuccessResponse(data=result, msg="审批驳回成功")


@ApprovalRouter.post("/resubmit", summary="驳回后重新提交", response_model=ResponseSchema[ApprovalInstanceOutSchema])
async def resubmit_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ApprovalResubmitSchema, Body(description="重新提交参数")],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).resubmit(data=data)
    return SuccessResponse(data=result, msg="重新提交审批成功")


@ApprovalRouter.post("/withdraw", summary="撤回审批", response_model=ResponseSchema[ApprovalInstanceOutSchema])
async def withdraw_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:approval:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ApprovalWithdrawSchema, Body(description="撤回参数")],
) -> JSONResponse:
    result: ApprovalInstanceOutSchema = await ApprovalService(auth, db).withdraw(data=data)
    return SuccessResponse(data=result, msg="撤回审批成功")
