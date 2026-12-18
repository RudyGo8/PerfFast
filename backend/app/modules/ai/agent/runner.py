"""统一 Agent Runner：一轮执行、SSE 事件与 Trace。

Runner 只负责「执行一轮」：加载模型与提示词、构造可信上下文、调用
``run_planned_agent``、把工作流事件转成可下发的协议帧。消息持久化由
``service`` 完成；持久任务由 ``worker`` 复用同一套执行入口。
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import partial
from time import perf_counter
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.database import release_db_session
from app.core.exceptions import CustomException
from app.core.locale import localize
from app.core.logger import logger
from app.modules.ai.agent import tools as _agent_tools  # noqa: F401  注册内置 RAG 工具
from app.modules.ai.agent.crud import AgentMessageCRUD
from app.modules.ai.agent.model_runtime import chat_route, load_chat_models, load_system_prompt
from app.modules.ai.agent.rules import build_intent_router
from app.modules.ai.harness.contracts import (
    Principal,
    RunContext,
    budget_configuration,
    configured_budget,
    current_run,
)
from app.modules.ai.harness.intent import IntentRouter
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import tool_gateway
from app.modules.ai.memory.retrieval import MemoryRetriever
from app.modules.perf.org.scope import resolve_scope_dept_ids

EventSink = Callable[[dict], Awaitable[None]]


async def resolve_authorized_scope(auth: AuthSchema, db) -> str | None:
    """本轮有效授权范围：global=全公司，limited=限定部门；无法解析时返回 None。"""
    if db is None:
        return None
    try:
        return "global" if await resolve_scope_dept_ids(auth, db) is None else "limited"
    except Exception as exc:  # noqa: BLE001 - 范围解析失败不影响本轮鉴权
        logger.warning(f"授权范围解析失败 错误类型={type(exc).__name__}")
        return None


def identity_key(identity: dict | None) -> tuple:
    """业务身份的可比较键；缺失时视为管理员/未选择身份的空身份。"""
    identity = identity or {}
    return (identity.get("kind") or "", identity.get("role_code") or "", identity.get("dept_id") or 0)


def assert_session_identity(session, auth: AuthSchema) -> None:
    """会话与当前请求的业务身份必须一致，避免切身份后读取他人数据。"""
    if identity_key(session.identity) != identity_key(auth.identity):
        raise CustomException(msg=localize("会话身份已变更，请新建会话后重试", "Your identity changed. Start a new conversation."), code=RET.CONFLICT.code)


def history_messages(rows) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    for row in rows:
        if row.role == "user":
            messages.append(HumanMessage(content=row.content))
        elif row.role == "assistant" and row.content:
            messages.append(AIMessage(content=row.content))
    return messages


class AgentRunner:
    """绑定当前请求身份与数据库会话的一轮执行器。"""

    def __init__(
        self,
        auth: AuthSchema,
        db,
        *,
        model=None,
        model_name: str = "",
        models: dict | None = None,
        gateway=None,
        intent_router: IntentRouter | None = None,
        system_prompt: str | None = None,
        prompt_code: str = "",
        plan_provider=None,
        allowed_tools: set[str] | None = None,
        agents=None,
        authorized_scope: str | None = None,
    ) -> None:
        self.auth = auth
        self.db = db
        self.model = model
        self.model_name = model_name
        self.models = models
        self.gateway = gateway or tool_gateway
        self.intent_router = intent_router or build_intent_router()
        self.system_prompt = system_prompt
        self.prompt_code = prompt_code
        self.plan_provider = plan_provider
        self.allowed_tools = allowed_tools
        self.agents = agents
        # 流式执行会在归还连接后才创建 Runner，授权范围需由调用方先解析并带入。
        self.authorized_scope = authorized_scope

    async def _resolve(self) -> None:
        if self.model is None and self.models is None:
            self.models = await load_chat_models(self.db)
        elif self.model is not None and not self.model_name:
            self.model_name = str(getattr(self.model, "model_name", "") or "custom")
        if self.system_prompt is None:
            self.system_prompt, self.prompt_code = await load_system_prompt(self.db)

    async def memory(self, question: str, _ctx):
        """本轮可用记忆：按当前身份检索，关键词优先；未启用时直接返回空包。"""
        return await MemoryRetriever(self.auth).retrieve(question)

    async def history(self, session) -> list[BaseMessage]:
        rows = await AgentMessageCRUD(self.auth, self.db).history(session.session_id, settings.AI_AGENT_MAX_HISTORY_MESSAGES)
        return history_messages(rows)

    async def run_turn(
        self,
        session,
        message: str,
        *,
        page_context: dict | None = None,
        emit: EventSink | None = None,
        history: list[BaseMessage] | None = None,
    ) -> dict:
        """执行一轮并返回结构化结果；异常收敛为安全错误信息，不向调用方抛堆栈。"""
        assert_session_identity(session, self.auth)
        await self._resolve()
        if history is None:
            history = await self.history(session)
        # 模型/提示词/历史已加载，后面的规划与生成只走外部服务；归还连接避免长期占用连接池。
        # 授权范围在归还连接前解析：None=未解析，global=全公司，limited=限定部门。
        authorized_scope = self.authorized_scope or await resolve_authorized_scope(self.auth, self.db)
        if self.db is not None:
            await release_db_session(self.db)
        principal = Principal.from_auth(self.auth)
        allowed = self.allowed_tools if self.allowed_tools is not None else set(self.gateway.registry.authorized_names(principal))
        # 范围优先级：本轮请求（页面最新筛选/用户显式指定）> 会话历史里记住的页面范围。
        # filters 逐键合并，请求缺失的键才回落到历史，避免旧筛选覆盖新选择。
        session_page = dict(session.page_context or {})
        request_page = {k: v for k, v in dict(page_context or {}).items() if v not in (None, "")}
        merged_page = {**session_page, **request_page}
        if "filters" in session_page or "filters" in request_page:
            merged_page["filters"] = {
                **dict(session_page.get("filters") or {}),
                **dict(request_page.get("filters") or {}),
            }
        scope = {
            # 聚合登录没有单角色身份。显式空字典属于无效身份，不能回退至聚合授权。
            "identity": None if self.auth.identity is None else dict(self.auth.identity),
            "allowed_role_codes": sorted(self.auth.allowed_role_codes) if self.auth.allowed_role_codes is not None else None,
            "page_context": merged_page,
            "session_id": session.session_id,
            "pending": dict((session.context or {}).get("pending") or {}),
            # 页面未指定部门时的有效授权范围：供缺项判定与工具缺省使用，不放大权限。
            **({"authorized_scope": authorized_scope} if authorized_scope else {}),
        }
        events: list[dict] = []

        async def sink(event: dict) -> None:
            # 回放仅保留执行事实与引用定位，避免缓存每个正文分片或检索原文。
            if event.get("type") == "evidence":
                fields = ("evidence_id", "chunk_id", "filename", "page_number", "verification_status")
                citations = [{key: item.get(key) for key in fields} for item in event.get("knowledge", [])]
                events.append({"type": "citations", "items": citations})
            elif event.get("type") in {"step", "tool", "stage"}:
                events.append(event)
            if emit is not None:
                await emit(event)

        context = RunContext(
            principal=principal,
            allowed_tools=frozenset(allowed),
            task_id=str(uuid4()),
            session_id=session.session_id,
            resolved_scope=scope,
            budget=configured_budget(),
            stream_answer=emit is not None,
            # 工作台洞察的降级回答只展示业务事实；证据编号与同步时点在证据清单里查看。
            compact_evidence=str(merged_page.get("scene") or "") == "workbench",
            emit=sink,
        )
        started = perf_counter()
        token = current_run.set(context)
        answer, error, result = "", None, {}
        try:
            result = await run_planned_agent(
                message,
                model=self.model,
                gateway=self.gateway,
                scope=scope,
                history=history,
                intent_router=self.intent_router,
                plan_provider=self.plan_provider,
                system_prompt=self.system_prompt,
                agents=self.agents,
                memory_provider=self.memory,
                model_router=partial(chat_route, self.models, self.model),
            )
            answer = result.get("answer", "")
        except CustomException as exc:
            error = exc.msg
            logger.warning(f"Agent 轮次被拒绝 session={session.session_id} code={exc.code}")
        except Exception as exc:
            error = localize("处理失败，请稍后重试。", "Request failed. Please try again shortly.")
            logger.warning(f"Agent 轮次执行失败 session={session.session_id} 错误类型={type(exc).__name__}")
        finally:
            current_run.reset(token)
        trace = self._trace(result, context, events, started, error)
        return {
            "session_id": session.session_id,
            "answer": answer,
            "plan": result.get("plan", []),
            "artifacts": result.get("artifacts", []),
            "evidence": result.get("evidence", []),
            "verification": result.get("verification", []),
            "outcome": result.get("outcome", ""),
            "trace": trace,
            "budget": result.get("budget", context.budget.snapshot()),
            "error": error,
        }

    def _trace(self, result: dict, context: RunContext, events: list[dict], started: float, error: str | None) -> dict:
        """可对外展示的执行事实：模型、用量、耗时、步骤、证据结论与异常。"""
        runtime_trace = dict(result.get("trace") or {})
        calls = context.budget.model_calls
        latest = next((call for call in reversed(calls) if call["status"] == "ok"), calls[-1] if calls else {})
        model = latest.get("model", "")
        measured = [call["total_tokens"] for call in calls if call["total_tokens"] is not None]
        trace = {
            **runtime_trace,
            "locale": context.locale,
            "model": model,
            "model_calls": list(calls),
            "model_fallback_reason": context.budget.model_fallback_reason,
            "execution_level": runtime_trace.get("execution_level") or context.execution_level,
            "prompt_code": self.prompt_code,
            "duration_ms": int((perf_counter() - started) * 1000),
            "token_usage": {"model": model, "total_tokens": sum(measured), "measured_calls": len(measured)},
            # 上限与已用一起下发：前端能在高级详情里展示真实预算约束，不用猜测。
            "budget": budget_configuration(context.budget),
            "stages": [event for event in events if event["type"] == "stage"],
            "citations": next((event["items"] for event in reversed(events) if event["type"] == "citations"), []),
            "steps": [event for event in events if event.get("type") in {"step", "tool"}],
            "verification": result.get("verification", []),
        }
        if error:
            trace["error"] = error
        return trace

    async def stream_turn(
        self,
        session,
        message: str,
        *,
        page_context: dict | None = None,
        on_result: Callable[[dict], Awaitable[None]] | None = None,
        history: list[BaseMessage] | None = None,
    ):
        """产出 SSE 数据帧；生产者在后台执行，消费端断开时取消本轮。"""
        queue: asyncio.Queue = asyncio.Queue(maxsize=settings.AI_AGENT_STREAM_QUEUE_SIZE)

        def _drop_progress() -> None:
            """队列满时先丢最旧的过程事件，保留最新的阶段状态与正文分片。"""
            kept, latest_progress = [], None
            while not queue.empty():
                item = queue.get_nowait()
                if item.get("type") in {"stage", "agent", "ping"}:
                    latest_progress = item
                else:
                    kept.append(item)
            for item in kept:
                queue.put_nowait(item)
            if latest_progress is not None and len(kept) < queue.maxsize:
                queue.put_nowait(latest_progress)

        async def sink(event: dict) -> None:
            if queue.full():
                _drop_progress()
            await queue.put(event)

        async def produce() -> None:
            try:
                result = await self.run_turn(session, message, page_context=page_context, emit=sink, history=history)
                if on_result is not None:
                    await on_result(result)
                if result.get("error"):
                    await queue.put({"type": "error", "content": result["error"]})
                await queue.put(
                    {
                        "type": "done",
                        "session_id": session.session_id,
                        "trace": result["trace"],
                        "budget": result["budget"],
                        "error": result.get("error"),
                    }
                )
            except Exception as exc:
                logger.warning(f"Agent 流式轮次失败 session={session.session_id} 错误类型={type(exc).__name__}")
                await queue.put({"type": "error", "content": localize("处理失败，请稍后重试。", "Request failed. Please try again shortly.")})
                await queue.put({"type": "done", "session_id": session.session_id, "error": "failed"})
            # 客户端取消时直接退出，避免在无人消费的满队列上等待结束标记。
            await queue.put(None)

        task = asyncio.create_task(produce())
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=settings.AI_AGENT_HEARTBEAT_SECONDS)
                except TimeoutError:
                    # 空闲心跳：模型首 Token 等待期间保持连接活跃，前端按未知事件忽略。
                    yield 'data: {"type": "ping"}\n\n'
                    continue
                if event is None:
                    break
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            if not task.done():
                task.cancel()
