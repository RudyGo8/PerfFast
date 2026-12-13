"""AI Agent 运行时增量测试：会话隔离、身份校验、澄清持久化、SSE、Trace 与任务 API。"""

import asyncio
import json
from decimal import Decimal

import pytest
from anyio import CancelScope
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy import select

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.modules.ai.agent import tools as agent_tools  # noqa: F401  注册 RAG 工具
from app.modules.ai.agent.runner import AgentRunner
from app.modules.ai.agent.schema import AgentSessionCreateSchema
from app.modules.ai.agent.service import AgentChatService, AgentSessionService
from app.modules.ai.harness.evidence import Fact, register_evidence_extractor
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.planning import Plan, Step
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec
from app.modules.system.user.model import UserModel

ADMIN_IDENTITY = {"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None}

_PROVENANCE = [{"domain": "demo", "batch_id": "b1", "source_system": "db", "snapshot_at": "2026-12-06T10:00:00Z"}]


@register_evidence_extractor("echo_agent")
def _echo_fact(payload: dict):
    data = payload.get("data") or {}
    yield Fact(metric="value", subject=data.get("subject", "A1"), value=Decimal(str(data.get("value", 1))), unit="件", period="2026-11", required_domains=["demo"], path="data.value")


# ─────────────────────────── 替身 ───────────────────────────


class _Structured:
    def __init__(self, parsed, include_raw=False):
        self.parsed = parsed
        self.include_raw = include_raw

    async def ainvoke(self, messages, **kwargs):
        return {"parsed": self.parsed, "raw": None, "parsing_error": None} if self.include_raw else self.parsed


class _FakeModel:
    model_name = "fake-model"

    def __init__(self, *, answer: str = "结论", structured=None, chunks: list[str] | None = None):
        self.answer = answer
        self.structured = structured
        self.chunks = chunks or [answer]

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return _Structured(self.structured, include_raw=kwargs.get("include_raw", False))

    async def ainvoke(self, messages, **kwargs):
        return AIMessage(content=self.answer)

    async def astream(self, messages, **kwargs):
        for index, part in enumerate(self.chunks):
            usage = {"total_tokens": 7, "input_tokens": 4, "output_tokens": 3} if index == len(self.chunks) - 1 else None
            yield AIMessageChunk(content=part, usage_metadata=usage)


def _gateway() -> ToolGateway:
    async def echo(subject: str = "A1") -> dict:
        return {"status": "ok", "scope": {}, "data": {"subject": subject, "value": 10}, "provenance": _PROVENANCE}

    registry = ToolRegistry()
    registry.register(ToolSpec(name="echo_agent", tool=echo, description="echo"))
    return ToolGateway(registry)


def _plan_provider(decision, allowed):
    return Plan(steps=[Step(step_id="s1", tool="echo_agent")])


def _auth(user_id: int, identity: dict | None = None, *, admin: bool = True) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, username="tester", is_superuser=admin),
        is_admin=admin,
        permissions=["*:*:*"] if admin else ["module_ai:agent:query"],
        identity=dict(ADMIN_IDENTITY if identity is None else identity),
    )


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _enable_harness(monkeypatch):
    """计划工作流受总开关约束；运行时测试显式开启。

    同时关闭操作日志：后台日志任务与请求事务在 SQLite 上会互相等待写入锁，
    与运行时行为无关，只会让接口用例空等 busy_timeout。
    """
    monkeypatch.setattr(settings, "AI_HARNESS_ENABLE", True)
    monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", [])


@pytest.fixture
def super_id(test_client) -> int:
    async def query():
        async with async_db_session() as db, db.begin():
            return await db.scalar(select(UserModel.id).where(UserModel.username == "super"))

    return _run(query())


async def _create_session(auth: AuthSchema, identity: dict | None = None) -> str:
    async with async_db_session() as db, db.begin():
        result = await AgentSessionService(auth, db).create(AgentSessionCreateSchema(title="", page_context={"page": "test"}))
        return result.session_id


def _runner(auth: AuthSchema, db, *, router=None, model=None, answer="结论", chunks=None, structured=None):
    return AgentRunner(
        auth,
        db,
        model=model or _FakeModel(answer=answer, chunks=chunks, structured=structured),
        model_name="fake-model",
        gateway=_gateway(),
        intent_router=router or IntentRouter().add_rule("execute", lambda t, h, c: True, lambda t, h, c: IntentDecision(intent="execute", entities=["A1"])),
        system_prompt="测试提示词",
        plan_provider=_plan_provider,
        allowed_tools={"echo_agent"},
    )


# ─────────────────────────── 会话与隔离 ───────────────────────────


def test_session_api_crud(test_client, auth_headers):
    created = test_client.post("/ai/agent/session/create", headers=auth_headers, json={"title": "接口会话"})
    assert created.status_code == 200, created.text
    session = created.json()["data"]
    # 默认登录按当前角色授权，只有显式切换旧版身份才产生单角色快照。
    assert session["title"] == "接口会话" and session["identity"] == {}

    detail = test_client.get(f"/ai/agent/session/detail/{session['session_id']}", headers=auth_headers)
    assert detail.status_code == 200 and detail.json()["data"]["messages"] == []

    updated = test_client.put(
        f"/ai/agent/session/update/{session['session_id']}", headers=auth_headers, json={"title": "改名"}
    )
    assert updated.status_code == 200 and updated.json()["data"]["title"] == "改名"

    listed = test_client.get("/ai/agent/session/list", headers=auth_headers)
    assert listed.status_code == 200 and any(item["session_id"] == session["session_id"] for item in listed.json()["data"]["items"])

    deleted = test_client.request("DELETE", "/ai/agent/session/delete", headers=auth_headers, json=[session["session_id"]])
    assert deleted.status_code == 200, deleted.text
    assert test_client.get(f"/ai/agent/session/detail/{session['session_id']}", headers=auth_headers).status_code == 404


def test_session_is_isolated_by_owner(test_client, super_id):
    owner = _auth(super_id)
    other = _auth(super_id + 1000, {"kind": "role", "role_code": "other", "dept_id": None})

    async def scenario():
        session_id = await _create_session(owner)
        async with async_db_session() as db, db.begin():
            with pytest.raises(CustomException) as exc:
                await AgentSessionService(other, db).detail(session_id)
            return exc.value.code

    assert _run(scenario()) == 404


def test_identity_change_rejects_turn(test_client, super_id):
    admin_auth = _auth(super_id)
    business_auth = _auth(super_id, {"kind": "role", "role_code": "hrbp", "dept_id": 2})

    async def scenario():
        session_id = await _create_session(admin_auth)
        async with async_db_session() as db, db.begin():
            runner = _runner(business_auth, db)
            with pytest.raises(CustomException) as exc:
                await AgentChatService(business_auth, db, runner=runner).chat(session_id, "查 A1")
            return exc.value.code

    assert _run(scenario()) == 409


# ─────────────────────────── 一轮对话、Trace 与澄清 ───────────────────────────


def test_turn_persists_messages_and_trace(test_client, super_id):
    auth = _auth(super_id)

    async def scenario():
        session_id = await _create_session(auth)
        async with async_db_session() as db, db.begin():
            result = await AgentChatService(auth, db, runner=_runner(auth, db)).chat(session_id, "查 A1", {})
        async with async_db_session() as db, db.begin():
            detail = await AgentSessionService(auth, db).detail(session_id)
        return result, detail

    result, detail = _run(scenario())
    assert result["answer"] == "结论"
    assert result["verification"] and result["verification"][0]["verification_status"] == "verified"
    assert detail.message_count == 2
    assert [item.role for item in detail.messages] == ["user", "assistant"]
    trace = detail.messages[1].extra["trace"]
    assert trace["model"] == "fake-model" and trace["duration_ms"] >= 0
    assert trace["token_usage"]["total_tokens"] >= 0
    # 高级详情需要真实上限与已用量，不能只下发一个无法解释的用量数字。
    assert trace["budget"]["max_models"] >= 1
    assert trace["budget"]["used"]["models"] >= 1
    assert trace["execution_level"] in {"L0", "L1", "L2", "L3"}
    assert trace["steps"] and any(step["type"] == "tool" for step in trace["steps"])
    assert detail.messages[1].extra["plan"] and detail.messages[1].extra["evidence"]


def test_clarification_persists_and_feeds_next_turn(test_client, super_id):
    auth = _auth(super_id)
    captured: dict = {}

    def clarify_match(text, history, context):
        return "缺" in text

    def capture(text, history, context):
        captured.update(context)
        return False

    router_clarify = IntentRouter().add_rule("clarify", clarify_match, lambda t, h, c: IntentDecision(intent="clarify", missing_fields=["entity"]))
    router_next = (
        IntentRouter()
        .add_rule("capture", capture, lambda t, h, c: None)
        .add_rule("execute", lambda t, h, c: True, lambda t, h, c: IntentDecision(intent="execute", entities=["A1"]))
    )

    async def scenario():
        session_id = await _create_session(auth)
        async with async_db_session() as db, db.begin():
            first = await AgentChatService(auth, db, runner=_runner(auth, db, router=router_clarify, model=_FakeModel(answer="请补充对象"))).chat(session_id, "缺一个对象", {})
        async with async_db_session() as db, db.begin():
            second = await AgentChatService(auth, db, runner=_runner(auth, db, router=router_next, structured={"intent": "execute", "entities": ["A1"]})).chat(session_id, "查 A1", {})
        async with async_db_session() as db, db.begin():
            detail = await AgentSessionService(auth, db).detail(session_id)
        return first, second, detail

    first, second, detail = _run(scenario())
    assert "请补充" in first["answer"]
    assert captured["pending"]["missing_fields"] == ["entity"]
    assert second["answer"] == "结论"
    assert "pending" not in (detail.context or {})


# ─────────────────────────── SSE 协议 ───────────────────────────


def test_sse_protocol_emits_content_steps_tools_and_evidence(test_client, super_id):
    auth = _auth(super_id)

    async def scenario():
        session_id = await _create_session(auth)
        async with async_db_session() as db, db.begin():
            # 不传请求数据库会话：流式路径必须使用短事务自行管理连接。
            service = AgentChatService(auth, None, runner=_runner(auth, db, chunks=["结", "论"]))
            frames = [frame async for frame in service.stream(session_id, "查 A1", {})]
        async with async_db_session() as db, db.begin():
            detail = await AgentSessionService(auth, db).detail(session_id)
        return frames, detail

    frames, detail = _run(scenario())
    assert frames[-1].startswith("data: [DONE]")
    events = [json.loads(frame.removeprefix("data: ").strip()) for frame in frames[:-1]]
    types = [event["type"] for event in events]
    # 受理事件必须最先到达，且早于任何模型调用。
    assert types[0] == "accepted"
    for expected in ("stage", "intent", "plan", "tool", "step", "artifact", "content", "evidence", "done"):
        assert expected in types, expected
    assert [event["stage"] for event in events if event["type"] == "stage"][:2] == ["intent", "intent"]
    assert {event["artifact"]["type"] for event in events if event["type"] == "artifact"} >= {"metric_cards", "table"}
    content = "".join(event["content"] for event in events if event["type"] == "content")
    assert content == "结论"
    assert detail.message_count == 2 and detail.messages[1].content == "结论"
    assert detail.messages[1].extra["artifacts"]
    assert detail.messages[1].extra["trace"]["stages"] == [e for e in events if e["type"] == "stage"]


def test_disconnect_releases_session_lock(test_client, super_id):
    from app.modules.ai.agent.lock import AgentSessionLock

    auth = _auth(super_id)

    async def scenario():
        session_id = await _create_session(auth)
        service = AgentChatService(auth, None, runner=_runner(auth, None, chunks=["x"]))
        stream = service.stream(session_id, "查 A1", {})
        assert "accepted" in await anext(stream)
        with CancelScope() as scope:
            scope.cancel()
            await stream.aclose()
        lock = AgentSessionLock()
        token = await lock.acquire(session_id, super_id)
        assert token
        await lock.release(session_id, token)

    _run(scenario())


def test_stream_rejects_concurrent_turn_on_same_session(test_client, super_id):
    """同一会话已有执行持锁时，第二个请求直接返回繁忙，不再覆盖上下文。"""
    from app.modules.ai.agent.lock import AgentSessionLock

    auth = _auth(super_id)

    async def scenario():
        session_id = await _create_session(auth)
        token = await AgentSessionLock().acquire(session_id, super_id)
        try:
            service = AgentChatService(auth, None, runner=_runner(auth, None, chunks=["x"]))
            return [frame async for frame in service.stream(session_id, "查 A1", {})]
        finally:
            await AgentSessionLock().release(session_id, token)

    frames = _run(scenario())
    events = [json.loads(frame.removeprefix("data: ").strip()) for frame in frames[:-1]]
    assert events[0]["type"] == "error"
    assert "正在回答" in events[0]["content"]


def test_greeting_skips_intent_model_call(test_client, super_id):
    """寒暄走规则快路径：本轮只发生一次回答模型调用。"""
    calls = {"answer": 0}

    class _GreetingModel(_FakeModel):
        def with_structured_output(self, schema, **kwargs):
            raise AssertionError("寒暄不应触发意图模型调用")

        async def ainvoke(self, messages, **kwargs):
            calls["answer"] += 1
            return AIMessage(content="你好，我是智汇")

    auth = _auth(super_id)
    from app.modules.ai.agent.rules import build_intent_router

    async def scenario():
        session_id = await _create_session(auth)
        async with async_db_session() as db, db.begin():
            service = AgentChatService(auth, db, runner=_runner(auth, db, model=_GreetingModel(), router=build_intent_router()))
            return await service.chat(session_id, "你好", {})

    result = _run(scenario())
    assert result["answer"] == "你好，我是智汇"
    assert calls["answer"] == 1


# ─────────────────────────── 任务 API 与 RAG ───────────────────────────


def test_task_api_create_cancel_resume(test_client, auth_headers):
    session = test_client.post("/ai/agent/session/create", headers=auth_headers, json={"title": "任务会话"}).json()["data"]
    created = test_client.post(
        "/ai/agent/task/create",
        headers=auth_headers,
        json={"session_id": session["session_id"], "message": "后台分析", "request_key": "req-1"},
    )
    assert created.status_code == 200, created.text
    task = created.json()["data"]
    assert task["status"] == "queued" and task["session_id"] == session["session_id"]

    listed = test_client.get("/ai/agent/task/list", headers=auth_headers)
    assert listed.status_code == 200 and any(item["task_id"] == task["task_id"] for item in listed.json()["data"])

    cancelled = test_client.post(f"/ai/agent/task/cancel/{task['task_id']}", headers=auth_headers)
    assert cancelled.status_code == 200 and cancelled.json()["data"]["status"] == "cancelled"
    resumed = test_client.post(f"/ai/agent/task/resume/{task['task_id']}", headers=auth_headers)
    assert resumed.status_code == 409


def test_stream_endpoint_returns_sse(test_client, auth_headers, monkeypatch):
    """HTTP 层验证 SSE：控制器 → Service → Runner → 工作流 → 帧。"""

    class _RouteModel(_FakeModel):
        def with_structured_output(self, schema, **kwargs):
            parsed = (
                {"intent": "execute", "entities": ["A1"]}
                if schema.__name__ == "IntentDecision"
                else {"steps": [{"step_id": "s1", "tool": "echo_agent"}]}
            )
            return _Structured(parsed, include_raw=kwargs.get("include_raw", False))

    async def fake_models(db):
        from app.modules.ai.harness.middleware import ModelTarget

        return {"default": ModelTarget("fake-model", "fake", None, "", lambda: _RouteModel(chunks=["答", "案"]), 30, "global_default")}

    async def fake_prompt(db):
        return "测试提示词", ""

    monkeypatch.setattr("app.modules.ai.agent.service.load_chat_models", fake_models)
    monkeypatch.setattr("app.modules.ai.agent.service.load_system_prompt", fake_prompt)
    monkeypatch.setattr("app.modules.ai.agent.runner.tool_gateway", _gateway())

    session = test_client.post("/ai/agent/session/create", headers=auth_headers, json={"title": "SSE"}).json()["data"]
    with test_client.stream(
        "POST",
        "/ai/agent/chat/stream",
        headers=auth_headers,
        json={"session_id": session["session_id"], "message": "查 A1"},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        frames = [line for line in response.iter_lines() if line]
    assert frames[-1] == "data: [DONE]"
    events = [json.loads(frame.removeprefix("data: ")) for frame in frames[:-1]]
    assert any(event["type"] == "content" and event["content"] == "答" for event in events)
    assert events[-1]["type"] == "done"
    followup = test_client.post(
        "/ai/agent/chat/stream", headers=auth_headers,
        json={"session_id": session["session_id"], "message": "再查 A1"},
    )
    frames = [json.loads(line[6:]) for line in followup.text.splitlines() if line.startswith("data: {")]
    assert frames[-1]["type"] == "done"
    assert "".join(item["content"] for item in frames if item["type"] == "content") == "答案"


def test_rag_tool_reports_unavailable_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "VECTOR_STORE_ENABLE", False)
    result = _run(agent_tools.search_knowledge("测试", top_k=3))
    assert result["status"] == "unavailable"
