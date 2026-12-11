"""持久任务执行器：复用统一 Runner 执行规划工作流，并回写会话消息。

身份由 Harness worker 重新加载权限；任务里的业务身份快照只用于确定数据范围，
恢复前已在任务 API 校验过与当前身份一致。
"""

import asyncio
from functools import partial

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.agent.crud import utcnow
from app.modules.ai.agent.lock import AgentSessionLock, release_safely
from app.modules.ai.agent.model import AiAgentMessageModel, AiAgentSessionModel
from app.modules.ai.agent.model_runtime import chat_route, load_chat_models, load_system_prompt
from app.modules.ai.agent.rules import build_intent_router
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import tool_gateway
from app.modules.ai.harness.worker import run_worker_loop

_worker_task: asyncio.Task | None = None
_stop_event: asyncio.Event | None = None


def _history(rows) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    for row in rows:
        if row.role == "user":
            messages.append(HumanMessage(content=row.content))
        elif row.role == "assistant" and row.content:
            messages.append(AIMessage(content=row.content))
    return messages


def _task_auth(ctx) -> AuthSchema:
    """把 worker 重新加载的执行身份还原成业务 Service 需要的 AuthSchema。"""
    identity = dict((ctx.resolved_scope or {}).get("identity") or {})
    return AuthSchema(
        user=CoreUserSchema(
            id=ctx.principal.user_id,
            username=ctx.principal.username,
            is_superuser=ctx.principal.is_superuser,
            dept_id=identity.get("dept_id"),
        ),
        is_admin=ctx.principal.is_superuser,
        permissions=list(ctx.principal.permissions),
        menu_ids=list(ctx.principal.menu_ids),
        identity=identity,
    )


async def run_agent_task(task, ctx, checkpointer, generation) -> dict:
    """Harness worker 注入的 runner：加载模型/提示词并执行计划工作流。"""
    async with async_db_session() as db:
        models = await load_chat_models(db)
        system_prompt, _ = await load_system_prompt(db)
        session = await db.scalar(
            select(AiAgentSessionModel).where(
                AiAgentSessionModel.session_id == task.session_id,
                AiAgentSessionModel.owner_id == task.owner_id,
                AiAgentSessionModel.is_deleted.is_(False),
            )
        )
        history = []
        if session is not None:
            rows = (
                await db.scalars(
                    select(AiAgentMessageModel)
                    .where(
                        AiAgentMessageModel.session_id == task.session_id,
                        AiAgentMessageModel.owner_id == task.owner_id,
                        AiAgentMessageModel.is_deleted.is_(False),
                    )
                    .order_by(AiAgentMessageModel.id.desc())
                    .limit(settings.AI_AGENT_MAX_HISTORY_MESSAGES)
                )
            ).all()
            history = _history(list(reversed(rows)))
    ctx.allowed_tools = frozenset(tool_gateway.registry.authorized_names(ctx.principal))
    ctx.stream_answer = False
    # 与交互式对话共用同一把会话锁：同一会话不允许任务与提问同时写入。
    lock_token = await AgentSessionLock().acquire(task.session_id, task.owner_id)
    if lock_token is None:
        raise RuntimeError("会话正在执行其他请求，本次任务稍后重试")
    auth = _task_auth(ctx)

    async def _memory(question: str, _ctx):
        from app.modules.ai.memory.retrieval import MemoryRetriever

        return await MemoryRetriever(auth).retrieve(question)

    try:
        result = await run_planned_agent(
            task.prompt,
            model_router=partial(chat_route, models, None),
            gateway=tool_gateway,
            scope=dict(task.resolved_scope or {}),
            history=history,
            intent_router=build_intent_router(),
            system_prompt=system_prompt,
            checkpointer=checkpointer,
            thread_id=f"{task.thread_id}-{generation}",
            memory_provider=_memory,
        )
        if session is not None:
            await _persist_result(task, result)
            # 候选提取放在消息落库提交之后，避免长事务与 SQLite 写锁相互等待。
            from app.modules.ai.memory.service import extract_turn_memories

            await extract_turn_memories(auth, session_id=task.session_id, message=task.prompt, message_id=None)
        return result
    finally:
        await release_safely(task.session_id, lock_token)


async def _persist_result(task, result: dict) -> None:
    async with async_db_session() as db:
        session = await db.scalar(
            select(AiAgentSessionModel).where(
                AiAgentSessionModel.session_id == task.session_id,
                AiAgentSessionModel.owner_id == task.owner_id,
                AiAgentSessionModel.is_deleted.is_(False),
            )
        )
        if session is None:
            return
        db.add(
            AiAgentMessageModel(
                session_id=task.session_id,
                owner_id=task.owner_id,
                role="assistant",
                content=result.get("answer") or "",
                extra={
                    "trace": result.get("trace") or {},
                    "plan": result.get("plan") or [],
                    "artifacts": result.get("artifacts") or [],
                    "evidence": result.get("evidence") or [],
                    "verification": result.get("verification") or [],
                    "outcome": result.get("outcome") or "",
                    "source": "task",
                },
            )
        )
        context = dict(session.context or {})
        intent = (result.get("trace") or {}).get("intent") or {}
        if intent.get("intent") == "clarify":
            context["pending"] = {
                "question": task.prompt,
                "missing_fields": intent.get("missing_fields") or [],
                "entities": intent.get("entities") or [],
            }
        else:
            context.pop("pending", None)
        context["last_intent"] = intent.get("intent")
        session.context = context
        session.last_active_time = utcnow()
        await db.commit()


async def start_agent_worker() -> None:
    """AI_HARNESS_ENABLE 时启动常驻任务 worker；重复调用只启动一次。"""
    global _worker_task, _stop_event
    if not settings.AI_HARNESS_ENABLE or not settings.AI_AGENT_WORKER_ENABLE:
        return
    if _worker_task is not None and not _worker_task.done():
        return
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(run_worker_loop(_stop_event, runner=run_agent_task))
    logger.info("Agent 持久任务 worker 已启动")


async def stop_agent_worker() -> None:
    global _worker_task, _stop_event
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        try:
            await asyncio.wait_for(_worker_task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            _worker_task.cancel()
    _worker_task = None
    _stop_event = None
