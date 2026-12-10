"""个人与部门档案接口。

权限沿用合约编制域（``module_perf:contract:query`` 读、``module_perf:contract:edit`` 写）：
档案只在编制/审核场景使用，新增一套权限串会与现有角色授权脱节。
档案内容的作用域隔离在服务层判定，不靠接口权限代替。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    ProfileAttachSchema,
    ProfileCreateSchema,
    ProfileOutSchema,
    ProfileQueryParam,
    ProfileUpdateSchema,
)
from .service import ProfileService

ProfileRouter = APIRouter(route_class=OperationLogRoute, prefix="/profile", tags=["个人与部门档案"])

READ_PERMISSIONS = ["module_perf:contract:query"]
WRITE_PERMISSIONS = ["module_perf:contract:edit"]


@ProfileRouter.get("/list", summary="档案清单", response_model=ResponseSchema[PageResultSchema[ProfileOutSchema]])
async def list_profiles_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ProfileQueryParam, Depends()],
) -> JSONResponse:
    result = await ProfileService(auth, db).page(page.page_no, page.page_size, search)
    return SuccessResponse(data=result, msg="获取档案列表成功")


@ProfileRouter.get("/detail/{profile_id}", summary="档案详情", response_model=ResponseSchema[ProfileOutSchema])
async def get_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(READ_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    row = await ProfileService(auth, db).get(profile_id)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="获取档案成功")


@ProfileRouter.post("/create", summary="登记档案", response_model=ResponseSchema[ProfileOutSchema])
async def create_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ProfileCreateSchema, Body(description="档案内容")],
) -> JSONResponse:
    row = await ProfileService(auth, db).create(data)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="档案已登记")


@ProfileRouter.put("/{profile_id}", summary="编辑档案（版本 +1）", response_model=ResponseSchema[ProfileOutSchema])
async def update_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
    data: Annotated[ProfileUpdateSchema, Body(description="待更新内容")],
) -> JSONResponse:
    row = await ProfileService(auth, db).update(profile_id, data)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="档案已更新")


@ProfileRouter.post("/{profile_id}/archive", summary="失效档案", response_model=ResponseSchema[ProfileOutSchema])
async def archive_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    row = await ProfileService(auth, db).archive(profile_id)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="档案已失效")


@ProfileRouter.delete("/{profile_id}", summary="删除档案", response_model=ResponseSchema)
async def delete_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    await ProfileService(auth, db).delete(profile_id)
    return SuccessResponse(data={"profile_id": profile_id}, msg="档案已删除")


@ProfileRouter.post("/{profile_id}/attach", summary="挂接附件", response_model=ResponseSchema[ProfileOutSchema])
async def attach_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
    data: Annotated[ProfileAttachSchema, Body(description="知识库文档")],
) -> JSONResponse:
    row = await ProfileService(auth, db).attach(profile_id, data.document_id)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="附件已挂接")


@ProfileRouter.post("/{profile_id}/detach", summary="移除附件", response_model=ResponseSchema[ProfileOutSchema])
async def detach_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(WRITE_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    profile_id: Annotated[str, Path(min_length=8, max_length=64)],
    data: Annotated[ProfileAttachSchema, Body(description="知识库文档")],
) -> JSONResponse:
    row = await ProfileService(auth, db).detach(profile_id, data.document_id)
    return SuccessResponse(data=ProfileOutSchema.model_validate(row), msg="附件已移除")
