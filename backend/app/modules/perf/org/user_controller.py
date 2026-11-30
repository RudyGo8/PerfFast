"""绩效业务 · 用户与角色接口。

路由前缀由域前缀 `/perf` + 本文件 router 前缀组成，最终为 `/perf/user/*` 与 `/perf/role/*`。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .user_schema import (
    PerfRoleOutSchema,
    PerfUserDetailOutSchema,
    PerfUserOutSchema,
    PerfUserQueryParam,
    UserRoleGrantSaveSchema,
    UserRoleGrantSchema,
)
from .user_service import PerfUserService

PerfUserRouter = APIRouter(route_class=OperationLogRoute, prefix="/user", tags=["绩效·用户与角色"])
PerfRoleRouter = APIRouter(route_class=OperationLogRoute, prefix="/role", tags=["绩效·角色"])


@PerfUserRouter.get("/list", summary="查询绩效用户", response_model=ResponseSchema[PageResultSchema[PerfUserOutSchema]])
async def get_perf_user_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:user:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[PerfUserQueryParam, Query()],
) -> JSONResponse:
    """分页查询用户，按当前用户的业务数据范围限定部门。"""
    result_dict: PageResultSchema[PerfUserOutSchema] = await PerfUserService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result_dict, msg="查询用户成功")


@PerfUserRouter.get("/detail/{id}", summary="查询绩效用户详情", response_model=ResponseSchema[PerfUserDetailOutSchema])
async def get_perf_user_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:user:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="用户ID", ge=1)],
) -> JSONResponse:
    """用户详情，含全局授予与带部门作用域的角色授予明细。"""
    result_dict: PerfUserDetailOutSchema = await PerfUserService(auth, db).detail(id=id)
    return SuccessResponse(data=result_dict, msg="获取用户详情成功")


@PerfUserRouter.get("/roles/{id}", summary="查询用户角色授予", response_model=ResponseSchema[list[UserRoleGrantSchema]])
async def get_perf_user_roles_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:user:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="用户ID", ge=1)],
) -> JSONResponse:
    """返回 `[{role_code, dept_ids}]`，已合并全局授予与带部门授予。"""
    result_list: list[UserRoleGrantSchema] = await PerfUserService(auth, db).get_role_grants(id=id)
    return SuccessResponse(data=result_list, msg="查询用户角色成功")


@PerfUserRouter.put("/roles/{id}", summary="全量替换用户角色授予", response_model=ResponseSchema[list[UserRoleGrantSchema]])
async def set_perf_user_roles_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:user:assign"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="用户ID", ge=1)],
    data: Annotated[list[UserRoleGrantSaveSchema], Body(description="角色授予列表（显式全量替换，空列表表示清空）")],
) -> JSONResponse:
    """显式全量替换：先删旧授予，再按入参重建（同一请求事务）。"""
    result_list: list[UserRoleGrantSchema] = await PerfUserService(auth, db).set_role_grants(id=id, data=data)
    return SuccessResponse(data=result_list, msg="设置用户角色成功")


@PerfUserRouter.patch("/status", summary="批量启用/停用用户", response_model=ResponseSchema[None])
async def set_perf_user_status_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:user:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[BatchSetAvailable, Body(description="用户ID列表与目标状态")],
) -> JSONResponse:
    """批量启停；停用时同事务删除该用户的业务角色授予。"""
    await PerfUserService(auth, db).set_status(data=data)
    return SuccessResponse(msg="批量修改用户状态成功")


@PerfRoleRouter.get("/list", summary="查询业务角色", response_model=ResponseSchema[list[PerfRoleOutSchema]])
async def get_perf_role_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:role:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """只读返回 8 个业务角色。"""
    result_list: list[PerfRoleOutSchema] = await PerfUserService(auth, db).get_role_list()
    return SuccessResponse(data=result_list, msg="查询业务角色成功")
