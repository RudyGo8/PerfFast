from typing import Annotated

from fastapi import APIRouter, Body, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .feishu_schema import (
    FeishuDeptSyncItemSchema,
    FeishuDeptTreeOutSchema,
    FeishuSyncResultSchema,
    FeishuSyncStatusSchema,
)
from .feishu_service import FeishuDeptService

PerfFeishuDeptRouter = APIRouter(route_class=OperationLogRoute, prefix="/feishu-dept", tags=["绩效·飞书部门"])


@PerfFeishuDeptRouter.get("/tree", summary="查询飞书部门树", response_model=ResponseSchema[list[FeishuDeptTreeOutSchema]])
async def get_feishu_dept_tree_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:feishu:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result_dict_tree = await FeishuDeptService(auth, db).tree()
    return SuccessResponse(data=result_dict_tree, msg="查询飞书部门树成功")


@PerfFeishuDeptRouter.post("/sync", summary="同步飞书部门", response_model=ResponseSchema[FeishuSyncResultSchema])
async def sync_feishu_dept_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:feishu:sync"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[list[FeishuDeptSyncItemSchema] | None, Body(description="飞书部门数组（全量）")] = None,
) -> JSONResponse:
    # 由外部飞书集成任务推送全量数组；空数组交给 service 返回明确提示，避免 FastAPI 422 掩盖业务原因。
    result_dict: FeishuSyncResultSchema = await FeishuDeptService(auth, db).sync(items=data or [])
    return SuccessResponse(data=result_dict, msg="同步飞书部门成功")


@PerfFeishuDeptRouter.get("/sync/status", summary="查询飞书部门最近同步批次", response_model=ResponseSchema[FeishuSyncStatusSchema])
async def get_feishu_dept_sync_status_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:feishu:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result_dict: FeishuSyncStatusSchema = await FeishuDeptService(auth, db).sync_status()
    return SuccessResponse(data=result_dict, msg="查询飞书部门同步状态成功")
