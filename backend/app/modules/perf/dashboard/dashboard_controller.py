"""绩效工作台 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接。本文件同时声明 `/dashboard`
与 `/todos` 两个入口，因此 router 不设 prefix。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .dashboard_schema import DashboardOutSchema, TodoListSchema
from .dashboard_service import DashboardService

# 变量名带 Perf 前缀：routers.py 已从 monitor 导入同名 DashboardRouter，避免遮蔽
PerfDashboardRouter = APIRouter(route_class=OperationLogRoute, tags=["绩效工作台"])


@PerfDashboardRouter.get("/dashboard", summary="获取工作台聚合数据", response_model=ResponseSchema[DashboardOutSchema])
async def get_dashboard_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:dashboard:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: DashboardOutSchema = await DashboardService(auth, db).get_dashboard()
    return SuccessResponse(data=result, msg="获取工作台数据成功")


@PerfDashboardRouter.get("/todos", summary="获取我的待办列表", response_model=ResponseSchema[TodoListSchema])
async def get_todos_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:dashboard:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    limit: Annotated[int, Query(ge=1, le=100, description="返回条数上限")] = 20,
) -> JSONResponse:
    result: TodoListSchema = await DashboardService(auth, db).get_todos(limit=limit)
    return SuccessResponse(data=result, msg="获取待办列表成功")
