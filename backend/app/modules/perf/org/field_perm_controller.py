"""绩效业务 · 字段权限接口。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .field_perm_schema import (
    FieldPermissionInitOutSchema,
    FieldPermissionObjectSchema,
    FieldPermissionOutSchema,
    FieldPermissionSaveSchema,
)
from .field_perm_service import FieldPermService

PerfFieldPermRouter = APIRouter(route_class=OperationLogRoute, prefix="/field-perm", tags=["绩效·字段权限"])


@PerfFieldPermRouter.get("/objects", summary="查询字段权限对象元数据", response_model=ResponseSchema[list[FieldPermissionObjectSchema]])
async def get_field_permission_objects_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:field_perm:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """返回 5 个业务对象 / 32 个字段的只读元数据。"""
    result_list = FieldPermService(auth, db).get_objects()
    return SuccessResponse(data=result_list, msg="获取字段权限对象成功")


@PerfFieldPermRouter.get("/list", summary="按对象查询字段权限", response_model=ResponseSchema[list[FieldPermissionOutSchema]])
async def get_field_permission_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:field_perm:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    object_code: Annotated[str, Query(min_length=1, description="业务对象编码")],
) -> JSONResponse:
    """返回指定对象下的全部配置行。"""
    result_list: list[FieldPermissionOutSchema] = await FieldPermService(auth, db).get_list(object_code=object_code)
    return SuccessResponse(data=result_list, msg="查询字段权限成功")


@PerfFieldPermRouter.put("/save", summary="全量覆盖字段权限", response_model=ResponseSchema[list[FieldPermissionOutSchema]])
async def save_field_permission_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:field_perm:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[FieldPermissionSaveSchema, Body(description="按对象的完整配置集合（显式全量覆盖）")],
) -> JSONResponse:
    """先删该对象全部配置，再插入入参（同一请求事务）。"""
    result_list: list[FieldPermissionOutSchema] = await FieldPermService(auth, db).save(data=data)
    return SuccessResponse(data=result_list, msg="保存字段权限成功")


@PerfFieldPermRouter.post("/init", summary="生成字段权限默认基线", response_model=ResponseSchema[FieldPermissionInitOutSchema])
async def init_field_permission_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:field_perm:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """幂等生成「全部字段 × 8 角色 = edit」的默认基线，已存在的跳过。"""
    result_dict: FieldPermissionInitOutSchema = await FieldPermService(auth, db).init_defaults()
    return SuccessResponse(data=result_dict, msg="生成字段权限默认基线成功")
