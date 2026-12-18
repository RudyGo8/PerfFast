"""AI Agent 运行时接口：会话、流式对话与持久任务。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.locale import localize
from app.core.router_class import OperationLogRoute

from .schema import (
    AgentChatRequestSchema,
    AgentChatResponseSchema,
    AgentSessionCreateSchema,
    AgentSessionOutSchema,
    AgentSessionUpdateSchema,
    AgentSuggestionListOutSchema,
    AgentSuggestionRequestSchema,
    AgentTaskCreateSchema,
    AgentTaskOutSchema,
)
from .service import AgentChatService, AgentSessionService, AgentTaskService
from .suggestions import build_suggestions

AgentRouter = APIRouter(route_class=OperationLogRoute, prefix="/agent", tags=["AI Agent"])

QUERY_PERMISSION = "module_ai:agent:query"
TASK_PERMISSION = "module_ai:agent:task"


@AgentRouter.post("/session/create", summary="创建 Agent 会话", response_model=ResponseSchema[AgentSessionOutSchema])
async def create_session_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AgentSessionCreateSchema, Body(description="会话参数")],
) -> JSONResponse:
    result = await AgentSessionService(auth, db).create(data)
    return SuccessResponse(data=result, msg=localize("创建会话成功", "Conversation created"))


@AgentRouter.get("/session/list", summary="查询 Agent 会话列表", response_model=ResponseSchema[PageResultSchema[AgentSessionOutSchema]])
async def get_session_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    status: Annotated[int | None, Query(description="0进行中 1已归档")] = None,
) -> JSONResponse:
    result = await AgentSessionService(auth, db).page(page, status=status)
    return SuccessResponse(data=result, msg=localize("查询会话列表成功", "Conversations loaded"))


@AgentRouter.get("/session/detail/{session_id}", summary="获取 Agent 会话详情", response_model=ResponseSchema[AgentSessionOutSchema])
async def get_session_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(description="会话标识")],
) -> JSONResponse:
    result = await AgentSessionService(auth, db).detail(session_id)
    return SuccessResponse(data=result, msg=localize("获取会话详情成功", "Conversation loaded"))


@AgentRouter.put("/session/update/{session_id}", summary="重命名或归档 Agent 会话", response_model=ResponseSchema[AgentSessionOutSchema])
async def update_session_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(description="会话标识")],
    data: Annotated[AgentSessionUpdateSchema, Body(description="更新参数")],
) -> JSONResponse:
    result = await AgentSessionService(auth, db).update(session_id, data)
    return SuccessResponse(data=result, msg=localize("更新会话成功", "Conversation updated"))


@AgentRouter.delete("/session/delete", summary="删除 Agent 会话", response_model=ResponseSchema[None])
async def delete_session_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_ids: Annotated[list[str], Body(description="会话标识列表")],
) -> JSONResponse:
    service = AgentSessionService(auth, db)
    for session_id in session_ids:
        await service.delete(session_id)
    return SuccessResponse(data=None, msg=localize("删除会话成功", "Conversation deleted"))


@AgentRouter.post("/suggestions", summary="获取当前页面快捷提问", response_model=ResponseSchema[AgentSuggestionListOutSchema])
async def get_suggestions_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    data: Annotated[AgentSuggestionRequestSchema, Body(description="页面上下文")],
) -> JSONResponse:
    # 纯规则计算：不查库、不调用模型，按当前身份权限过滤。
    items = build_suggestions(auth, data.page_context)
    return SuccessResponse(data=AgentSuggestionListOutSchema(items=items), msg=localize("获取快捷提问成功", "Suggestions loaded"))


@AgentRouter.post("/chat", summary="Agent 非流式对话", response_model=ResponseSchema[AgentChatResponseSchema])
async def chat_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AgentChatRequestSchema, Body(description="对话参数")],
) -> JSONResponse:
    result = await AgentChatService(auth, db).chat(data.session_id, data.message, data.page_context)
    return SuccessResponse(data=result, msg=localize("对话完成", "Reply complete"))


@AgentRouter.post("/chat/stream", summary="Agent 流式对话（SSE）")
async def stream_chat_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY_PERMISSION]))],
    data: Annotated[AgentChatRequestSchema, Body(description="对话参数")],
) -> StreamingResponse:
    # 流式请求不使用 db_getter：长连接不能持有请求事务与连接。
    service = AgentChatService(auth)
    await service.prepare(data.session_id)
    stream = service.stream(data.session_id, data.message, data.page_context)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@AgentRouter.post("/task/create", summary="创建持久 Agent 任务", response_model=ResponseSchema[AgentTaskOutSchema])
async def create_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([TASK_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AgentTaskCreateSchema, Body(description="任务参数")],
) -> JSONResponse:
    result = await AgentTaskService(auth, db).create(data)
    return SuccessResponse(data=result, msg=localize("创建任务成功", "Task created"))


@AgentRouter.get("/task/list", summary="查询持久 Agent 任务", response_model=ResponseSchema[list[AgentTaskOutSchema]])
async def get_task_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([TASK_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    limit: Annotated[int, Query(ge=1, le=200, description="返回条数")] = 50,
) -> JSONResponse:
    result = await AgentTaskService(auth, db).list(limit=limit)
    return SuccessResponse(data=result, msg=localize("查询任务列表成功", "Tasks loaded"))


@AgentRouter.get("/task/detail/{task_id}", summary="获取持久 Agent 任务", response_model=ResponseSchema[AgentTaskOutSchema])
async def get_task_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([TASK_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    task_id: Annotated[str, Path(description="任务标识")],
) -> JSONResponse:
    result = await AgentTaskService(auth, db).detail(task_id)
    return SuccessResponse(data=result, msg=localize("获取任务详情成功", "Task loaded"))


@AgentRouter.post("/task/cancel/{task_id}", summary="取消持久 Agent 任务", response_model=ResponseSchema[AgentTaskOutSchema])
async def cancel_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([TASK_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    task_id: Annotated[str, Path(description="任务标识")],
) -> JSONResponse:
    result = await AgentTaskService(auth, db).cancel(task_id)
    return SuccessResponse(data=result, msg=localize("取消任务成功", "Task canceled"))


@AgentRouter.post("/task/resume/{task_id}", summary="恢复持久 Agent 任务", response_model=ResponseSchema[AgentTaskOutSchema])
async def resume_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([TASK_PERMISSION]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    task_id: Annotated[str, Path(description="任务标识")],
) -> JSONResponse:
    result = await AgentTaskService(auth, db).resume(task_id)
    return SuccessResponse(data=result, msg=localize("恢复任务成功", "Task resumed"))
