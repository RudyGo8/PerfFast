"""AI Agent 应用服务：会话 CRUD、一轮对话编排与持久任务入口。

隔离规则：所有查询带 owner；每轮执行前校验当前业务身份与会话快照一致；
同一会话同一时刻只允许一轮执行，避免历史与澄清状态被并发覆盖。
"""

import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

from anyio import CancelScope
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.locale import localize
from app.modules.ai.agent.crud import AgentMessageCRUD, AgentSessionCRUD, utcnow
from app.modules.ai.agent.lock import AgentSessionLock, release_safely
from app.modules.ai.agent.model import AiAgentMessageModel, AiAgentSessionModel
from app.modules.ai.agent.model_runtime import load_chat_models, load_system_prompt
from app.modules.ai.agent.runner import (
    AgentRunner,
    assert_session_identity,
    history_messages,
    identity_key,
    resolve_authorized_scope,
)
from app.modules.ai.agent.schema import (
    AgentMessageOutSchema,
    AgentSessionCreateSchema,
    AgentSessionOutSchema,
    AgentSessionUpdateSchema,
    AgentTaskCreateSchema,
)
from app.modules.ai.harness.contracts import Principal
from app.modules.ai.harness.tasks import TaskStore, serialize_task
from app.modules.ai.memory.service import extract_turn_memories

# 流式对话并发上限：模型调用长尾不定，超出名额先排队，超时明确返回繁忙。
_capacity = asyncio.Semaphore(settings.AI_AGENT_MAX_CONCURRENCY)


def _error_frame(message: str) -> str:
    return "data: " + json.dumps({"type": "error", "content": message}, ensure_ascii=False) + "\n\n"


class AgentSessionService:
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self.crud = AgentSessionCRUD(auth, db)
        self.messages = AgentMessageCRUD(auth, db)

    def _message_out(self, row: AiAgentMessageModel) -> AgentMessageOutSchema:
        return AgentMessageOutSchema(
            id=row.id,
            uuid=row.uuid,
            created_time=row.created_time,
            updated_time=row.updated_time,
            is_deleted=row.is_deleted,
            session_id=row.session_id,
            role=row.role,
            content=row.content,
            extra=row.extra or {},
        )

    async def _out(self, row: AiAgentSessionModel, *, with_messages: bool = False) -> AgentSessionOutSchema:
        messages = await self.messages.list(row.session_id) if with_messages else []
        return AgentSessionOutSchema(
            id=row.id,
            uuid=row.uuid,
            created_time=row.created_time,
            updated_time=row.updated_time,
            is_deleted=row.is_deleted,
            session_id=row.session_id,
            title=row.title,
            identity=row.identity or {},
            page_context=row.page_context or {},
            context=row.context or {},
            status=row.status,
            last_active_time=row.last_active_time,
            message_count=await self.crud.message_count(row.session_id),
            messages=[self._message_out(item) for item in messages],
        )

    async def _get(self, session_id: str) -> AiAgentSessionModel:
        row = await self.crud.get(session_id)
        if row is None:
            raise CustomException(msg=localize("会话不存在", "Conversation not found."), code=RET.NOT_FOUND.code)
        return row

    async def create(self, data: AgentSessionCreateSchema) -> AgentSessionOutSchema:
        row = await self.crud.create(
            session_id=str(uuid4()),
            title=data.title,
            identity=dict(self.auth.identity or {}),
            page_context=dict(data.page_context),
            context={},
        )
        return await self._out(row)

    async def page(self, page: PaginationQueryParam, *, status: int | None = None) -> PageResultSchema[AgentSessionOutSchema]:
        rows, total = await self.crud.page(
            status=status,
            offset=(page.page_no - 1) * page.page_size,
            limit=page.page_size,
        )
        items = [await self._out(row) for row in rows]
        return PageResultSchema(
            page_no=page.page_no,
            page_size=page.page_size,
            total=total,
            has_next=page.page_no * page.page_size < total,
            items=items,
        )

    async def detail(self, session_id: str) -> AgentSessionOutSchema:
        return await self._out(await self._get(session_id), with_messages=True)

    async def update(self, session_id: str, data: AgentSessionUpdateSchema) -> AgentSessionOutSchema:
        row = await self._get(session_id)
        values = data.model_dump(exclude_unset=True, exclude_none=True)
        if values:
            await self.crud.update(row, **values)
        return await self._out(row)

    async def delete(self, session_id: str) -> None:
        row = await self._get(session_id)
        await self.crud.delete(row)

    async def add_turn_messages(self, session: AiAgentSessionModel, message: str) -> None:
        """先落用户消息，执行失败时也能看到本轮请求。"""
        await self.messages.add(session_id=session.session_id, role="user", content=message)
        if not session.title:
            session.title = message[:40]
        session.last_active_time = utcnow()

    async def finish_turn(self, session: AiAgentSessionModel, message: str, result: dict) -> None:
        extra = {
            "trace": result.get("trace") or {},
            "plan": result.get("plan") or [],
            "artifacts": result.get("artifacts") or [],
            "evidence": result.get("evidence") or [],
            "verification": result.get("verification") or [],
            "outcome": result.get("outcome") or "",
        }
        if result.get("error"):
            extra["error"] = result["error"]
        await self.messages.add(
            session_id=session.session_id,
            role="assistant",
            content=result.get("answer") or "",
            extra=extra,
        )
        context = dict(session.context or {})
        intent = (result.get("trace") or {}).get("intent") or {}
        if intent.get("intent") == "clarify":
            context["pending"] = {
                "question": message,
                "missing_fields": intent.get("missing_fields") or [],
                "entities": intent.get("entities") or [],
            }
        else:
            context.pop("pending", None)
        context["last_intent"] = intent.get("intent")
        session.context = context
        session.last_active_time = utcnow()


class AgentChatService:
    """非流式对话使用请求事务；流式对话改用短事务，避免 SSE 长连接占住连接。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession | None = None, *, runner: AgentRunner | None = None) -> None:
        self.auth = auth
        self.db = db
        self.sessions = AgentSessionService(auth, db) if db is not None else None
        self.runner = runner or AgentRunner(auth, db)

    def _check(self, session) -> None:
        assert_session_identity(session, self.auth)
        if session.status == 1:
            raise CustomException(msg=localize("会话已归档，不能继续对话", "This conversation has been archived. Start a new one."), code=RET.CONFLICT.code)

    @staticmethod
    def scene_mismatch(session, page_context: dict | None) -> bool:
        """会话只在创建它的入口继续：跨入口读取会继承别人的聊天记录。

        历史会话没有 scene 字段时按当前入口沿用，不阻塞存量数据；
        归属与数据权限仍由 ``_check`` 按登录会话校验。
        """
        stored = str((session.page_context or {}).get("scene") or "")
        incoming = str((page_context or {}).get("scene") or "")
        return bool(stored and incoming and stored != incoming)

    async def prepare(self, session_id: str):
        """流式响应返回前先校验会话归属与身份；使用短会话，不占用请求事务。"""
        async with async_db_session() as db:
            session = await AgentSessionService(self.auth, db)._get(session_id)
            self._check(session)
            return session

    async def _add_user_message(self, session_id: str, message: str) -> None:
        async with async_db_session() as db, db.begin():
            service = AgentSessionService(self.auth, db)
            await service.add_turn_messages(await service._get(session_id), message)

    async def _finish_stream(self, session_id: str, message: str, result: dict) -> None:
        async with async_db_session() as db, db.begin():
            service = AgentSessionService(self.auth, db)
            await service.finish_turn(await service._get(session_id), message, result)
        # 提交后再做候选提取：失败不影响本轮答复，也不会延长消息写入事务。
        await extract_turn_memories(self.auth, session_id=session_id, message=message, message_id=None)

    async def chat(self, session_id: str, message: str, page_context: dict | None = None) -> dict:
        if self.sessions is None:
            raise RuntimeError("非流式对话需要请求数据库会话")
        session = await self.sessions._get(session_id)
        self._check(session)
        if self.scene_mismatch(session, page_context):
            raise CustomException(msg=localize("该会话属于其他 AI 入口，请在对应入口继续对话", "Please continue this conversation where you started it."), code=RET.CONFLICT.code)
        # 调用方自持事务（如测试）时复用同一连接，避免另开连接写同一行导致锁等待。
        managed = bool(self.db.info.get("request_managed"))
        lock_db = None if managed else self.db
        token = await AgentSessionLock().acquire(session.session_id, int(session.owner_id), db=lock_db)
        if token is None:
            raise CustomException(msg=localize("此会话正在回答，请稍后重试", "A reply is in progress. Please try again shortly."), code=RET.CONFLICT.code)
        try:
            history = await self.runner.history(session)
            await self.sessions.add_turn_messages(session, message)
            # 请求会话：先落用户消息并归还连接，等待模型期间不占用连接池。
            # 调用方自持事务（如测试）时保持原语义，不提交也不释放。
            if managed:
                await self.db.commit()
            result = await self.runner.run_turn(session, message, page_context=page_context, history=history)
            if managed:
                # run_turn 归还连接时会话已分离，重新加载后写入本轮结果。
                session = await self.sessions._get(session.session_id)
            await self.sessions.finish_turn(session, message, result)
            if managed:
                await self.db.commit()
                # 只在事务已提交、连接归还后提取候选，避免与请求事务争用同一行/同一连接。
                await extract_turn_memories(self.auth, session_id=session.session_id, message=message, message_id=None)
            return result
        finally:
            await release_safely(session.session_id, token, db=lock_db)

    async def stream(self, session_id: str, message: str, page_context: dict | None = None):
        """逐帧产出 SSE；每段落库使用独立的短事务，流式期间不持有数据库连接。"""
        try:
            await asyncio.wait_for(_capacity.acquire(), settings.AI_AGENT_QUEUE_TIMEOUT_SECONDS)
        except TimeoutError:
            yield _error_frame(localize("服务繁忙，请稍后重试。", "The service is busy. Please try again shortly."))
            yield "data: [DONE]\n\n"
            return
        try:
            async with async_db_session() as db:
                session = await AgentSessionService(self.auth, db)._get(session_id)
                self._check(session)
                if self.scene_mismatch(session, page_context):
                    yield _error_frame(localize("该会话属于其他 AI 入口，请在对应入口继续对话", "Please continue this conversation where you started it."))
                    yield "data: [DONE]\n\n"
                    return
                history = await AgentMessageCRUD(self.auth, db).history(
                    session_id, settings.AI_AGENT_MAX_HISTORY_MESSAGES
                )
                snapshot = SimpleNamespace(
                    session_id=session.session_id,
                    identity=dict(session.identity or {}),
                    page_context=dict(session.page_context or {}),
                    context=dict(session.context or {}),
                )
                owner_id = int(session.owner_id)
                # 流式执行随后会归连接；授权范围必须现在解析，缺项判定与工具缺省都依赖它。
                authorized_scope = await resolve_authorized_scope(self.auth, db)
            lock_token = await AgentSessionLock().acquire(session_id, owner_id)
            if lock_token is None:
                yield _error_frame(localize("此会话正在回答，请稍后重试。", "A reply is in progress. Please try again shortly."))
                yield "data: [DONE]\n\n"
                return
            try:
                # 受理事件必须在任何模型配置读取与模型调用之前下发。
                yield f'data: {json.dumps({"type": "accepted", "session_id": session_id}, ensure_ascii=False)}\n\n'
                runner = self.runner
                if runner.model is None and runner.models is None:
                    # 模型与提示词装载放到受理之后，首事件不受配置查询拖累。
                    async with async_db_session() as db:
                        models = await load_chat_models(db)
                        system_prompt, prompt_code = await load_system_prompt(db)
                    runner = AgentRunner(
                        self.auth,
                        None,
                        models=models,
                        gateway=runner.gateway,
                        intent_router=runner.intent_router,
                        system_prompt=system_prompt,
                        prompt_code=prompt_code,
                        plan_provider=runner.plan_provider,
                        allowed_tools=runner.allowed_tools,
                        agents=runner.agents,
                        authorized_scope=authorized_scope,
                    )
                await self._add_user_message(session_id, message)

                async def persist(result: dict) -> None:
                    await self._finish_stream(session_id, message, result)

                async for frame in runner.stream_turn(
                    snapshot, message, page_context=page_context, history=history_messages(history), on_result=persist
                ):
                    yield frame
            finally:
                # 客户端断开时 Starlette 会取消整个响应作用域，清理事务必须能完成。
                with CancelScope(shield=True):
                    await release_safely(session_id, lock_token)
        finally:
            _capacity.release()


class AgentTaskService:
    """持久任务入口；任务本身由 TaskStore 管理，这里只做身份与归属校验。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self.sessions = AgentSessionService(auth, db)
        self.store = TaskStore()

    @property
    def owner_id(self) -> int:
        return int(self.auth.user.id)

    async def _get(self, task_id: str):
        task = await self.store.get(task_id, self.owner_id)
        if task is None:
            raise CustomException(msg=localize("任务不存在", "Task not found."), code=RET.NOT_FOUND.code)
        return task

    async def create(self, data: AgentTaskCreateSchema) -> dict:
        session = await self.sessions._get(data.session_id)
        assert_session_identity(session, self.auth)
        principal = Principal.from_auth(self.auth)
        scope = {
            "identity": dict(session.identity or {}),
            "page_context": dict(data.page_context or session.page_context or {}),
            "session_id": session.session_id,
        }
        task = await self.store.create(
            principal,
            session.session_id,
            data.request_key or str(uuid4()),
            data.message,
            scope,
        )
        # 任务请求同样进入会话历史，完成后由 worker 回写助手消息。
        await self.sessions.add_turn_messages(session, data.message)
        return serialize_task(task)

    async def list(self, limit: int = 50) -> list[dict]:
        rows = await self.store.list(self.owner_id, limit=limit)
        return [serialize_task(row) for row in rows]

    async def detail(self, task_id: str) -> dict:
        return serialize_task(await self._get(task_id))

    async def cancel(self, task_id: str) -> dict:
        await self._get(task_id)
        if not await self.store.cancel(task_id, self.owner_id):
            raise CustomException(msg=localize("任务已结束，不能取消", "This task has ended and cannot be canceled."), code=RET.CONFLICT.code)
        return serialize_task(await self._get(task_id))

    async def resume(self, task_id: str) -> dict:
        task = await self._get(task_id)
        identity = (task.resolved_scope or {}).get("identity")
        if identity_key(identity) != identity_key(self.auth.identity):
            raise CustomException(msg=localize("任务身份已变更，不能恢复", "The task identity changed. It cannot be resumed."), code=RET.CONFLICT.code)
        if not await self.store.resume(task_id, self.owner_id):
            raise CustomException(msg=localize("任务当前状态不可恢复", "This task cannot be resumed in its current state."), code=RET.CONFLICT.code)
        return serialize_task(await self._get(task_id))
