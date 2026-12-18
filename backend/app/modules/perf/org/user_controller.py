"""绩效业务 · 用户与角色接口。

路由前缀由域前缀 `/perf` + 本文件 router 前缀组成，最终为 `/perf/user/*` 与 `/perf/role/*`。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter, get_current_user, redis_getter
from app.core.router_class import OperationLogRoute

from .identity_schema import IdentityListOutSchema, IdentitySwitchSchema
from .identity_service import IdentityService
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
    period_id: Annotated[int | None, Query(ge=1)] = None,
) -> JSONResponse:
    """用户详情，含全局授予与带部门作用域的角色授予明细。"""
    result_dict: PerfUserDetailOutSchema = await PerfUserService(auth, db).detail(id=id, period_id=period_id)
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
    """批量启停；保留业务角色授予，旧会话失效。"""
    await PerfUserService(auth, db).set_status(data=data)
    return SuccessResponse(msg="批量修改用户状态成功")


@PerfUserRouter.get("/identity/options", summary="查询可切换的绩效身份", response_model=ResponseSchema[IdentityListOutSchema])
async def get_identity_options_controller(
    auth: Annotated[AuthSchema, Security(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_id: Annotated[int | None, Query(description="考核周期；传入时部门身份按该周期映射计算")] = None,
) -> JSONResponse:
    """当前用户的身份列表与生效身份；任何已登录用户都可查看自己的身份。"""
    result: IdentityListOutSchema = await IdentityService(auth, db).list(period_id=period_id)
    return SuccessResponse(data=result, msg="查询身份成功")


@PerfUserRouter.post("/identity/switch", summary="切换绩效身份", response_model=ResponseSchema[IdentityListOutSchema])
async def switch_identity_controller(
    auth: Annotated[AuthSchema, Security(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    data: Annotated[IdentitySwitchSchema, Body(description="目标身份键")],
) -> JSONResponse:
    """只能切换到本人当前拥有的身份；切换后数据范围与按钮权限即时收敛。"""
    result: IdentityListOutSchema = await IdentityService(auth, db).switch(redis=redis, key=data.key)
    return SuccessResponse(data=result, msg="切换身份成功")


@PerfUserRouter.delete("/identity", summary="恢复默认绩效身份", response_model=ResponseSchema[IdentityListOutSchema])
async def reset_identity_controller(
    auth: Annotated[AuthSchema, Security(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
) -> JSONResponse:
    """恢复服务端默认身份。"""
    result: IdentityListOutSchema = await IdentityService(auth, db).reset(redis=redis)
    return SuccessResponse(data=result, msg="已恢复默认绩效身份")


@PerfRoleRouter.get("/list", summary="查询业务角色", response_model=ResponseSchema[list[PerfRoleOutSchema]])
async def get_perf_role_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:role:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """只读返回 8 个业务角色。"""
    result_list: list[PerfRoleOutSchema] = await PerfUserService(auth, db).get_role_list()
    return SuccessResponse(data=result_list, msg="查询业务角色成功")
