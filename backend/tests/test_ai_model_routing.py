"""用途路由、调用预算、降级与供应商协议回归。"""

import asyncio
from functools import partial

import httpx
import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from app.modules.ai.agent.model_runtime import ModelConnection, chat_route, thinking_options
from app.modules.ai.harness.contracts import Budget, BudgetExceeded, Principal, RunContext, current_run
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.middleware import ModelRoute, ModelTarget, budgeted_call, budgeted_stream
from app.modules.ai.harness.planning import Plan, Step
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec


class FakeModel:
    def __init__(self, fault=None, *, partial_output=False):
        self.fault = fault
        self.partial_output = partial_output
        self.calls = 0

    def bind(self, **kwargs):
        return self

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        if self.fault == "timeout":
            await asyncio.sleep(1)
        elif self.fault:
            raise httpx.HTTPStatusError(
                "provider", request=httpx.Request("POST", "https://model.invalid"), response=httpx.Response(self.fault),
            )
        return AIMessage(content="可核验的回答", usage_metadata={"input_tokens": 5, "output_tokens": 3, "total_tokens": 8})

    async def astream(self, messages):
        if self.partial_output:
            yield AIMessageChunk(content="已发送")
        answer = await self.ainvoke(messages)
        yield AIMessageChunk(content=answer.content, usage_metadata=answer.usage_metadata)


def target(name, model):
    return ModelTarget(name, "fake", None, name, lambda: model, 0.03, "binding")


@pytest.fixture
def run_context():
    run = RunContext(
        principal=Principal(user_id=1, username="tester", is_superuser=True),
        allowed_tools=frozenset({"read", "detail", "other"}),
    )
    token = current_run.set(run)
    try:
        yield run
    finally:
        current_run.reset(token)


@pytest.mark.parametrize("fault,reason", [(429, "http_429"), (502, "http_502"), ("timeout", "timeout")])
async def test_fallback_is_once_and_uses_same_budget(run_context, fault, reason):
    primary, spare = FakeModel(fault), FakeModel()
    route = ModelRoute(target("primary", primary), "fast", "intent_classification", target("spare", spare))
    messages = [HumanMessage(content="question")]
    first = await budgeted_call(route, messages)
    second = await budgeted_call(route, messages)
    assert first.content == second.content
    assert (primary.calls, spare.calls) == (1, 2)
    assert run_context.budget.snapshot()["models"] == 3
    calls = run_context.budget.model_calls
    assert [call["model"] for call in calls] == ["primary", "spare", "spare"]
    assert calls[0]["error"] == reason and calls[0]["total_tokens"] is None
    assert {call["fallback_reason"] for call in calls[1:]} == {reason}
    assert [call["total_tokens"] for call in calls[1:]] == [8, 8]
    assert all(call["duration_ms"] >= 0 for call in calls)


async def test_model_fallback_does_not_overrun_budget_or_retry_a_partial_stream(run_context):
    messages = [HumanMessage(content="question")]
    primary, spare = FakeModel(502, partial_output=True), FakeModel()
    route = ModelRoute(target("primary", primary), "main", "L3_main_answer", target("spare", spare))
    with pytest.raises(httpx.HTTPStatusError):
        async for chunk in budgeted_stream(route, messages):
            assert chunk.content == "已发送"
    assert spare.calls == 0 and not run_context.budget.model_fallback_reason

    run_context.budget = Budget(max_models=1)
    with pytest.raises(BudgetExceeded):
        await budgeted_call(route, messages)
    assert spare.calls == 0 and run_context.budget.snapshot()["models"] == 1


async def test_stream_fallback_before_output_and_no_fallback_on_401(run_context):
    messages = [HumanMessage(content="question")]
    primary, spare = FakeModel(502), FakeModel()
    route = ModelRoute(target("primary", primary), "main", "L3_main_answer", target("spare", spare))
    assert [part.content async for part in budgeted_stream(route, messages)] == ["可核验的回答"]
    assert [call["model"] for call in run_context.budget.model_calls] == ["primary", "spare"]

    run_context.budget = Budget()
    primary.fault = 401
    with pytest.raises(httpx.HTTPStatusError):
        await budgeted_call(route, messages)
    assert spare.calls == 1 and not run_context.budget.model_fallback_reason


@pytest.mark.parametrize(
    "decision,provider,level,expected",
    [
        (IntentDecision(intent="execute", tools=["read"]), None, "L0", []),
        (IntentDecision(intent="general"), None, "L1", ["fast"]),
        (IntentDecision(intent="execute"), "dependencies", "L2", ["main"]),
        (IntentDecision(intent="execute", complex_task=True), "single", "L3", ["main"]),
    ],
)
async def test_workflow_model_selection(run_context, decision, provider, level, expected):
    registry = ToolRegistry()

    async def read():
        return {"status": "ok", "scope": {}, "data": {"summary": "served"}, "provenance": [{"domain": "test", "source_table": "fake"}]}

    for name in ("read", "detail"):
        registry.register(ToolSpec(name=name, tool=read, description=name))
    router = IntentRouter().add_rule("test", lambda *_: True, lambda *_: decision)
    steps = [Step(step_id="s1", tool="read")]
    if provider == "dependencies":
        steps.append(Step(step_id="s2", tool="detail", dependencies=["s1"]))
    plan_provider = (lambda *_: Plan(steps=steps)) if provider else None
    models = {name: target(name, FakeModel()) for name in ("fast", "main")}
    result = await run_planned_agent(
        "question", gateway=ToolGateway(registry), intent_router=router, plan_provider=plan_provider,
        model_router=partial(chat_route, models, None),
    )
    assert result["trace"]["execution_level"] == level
    assert [item["model"] for item in result["trace"]["model_calls"]] == expected
    assert result["budget"]["models"] == len(expected)


def test_thinking_is_off_by_default_for_known_protocols():
    gateway = ModelConnection("admin-selected-model", "custom", "https://dashscope.aliyuncs.com/compatible-mode/v1", "test")
    assert thinking_options(gateway, {}) == {}
    assert thinking_options(gateway, {"thinking_protocol": "enable_thinking"}) == {"extra_body": {"enable_thinking": False}}
    deepseek = ModelConnection("admin-selected-model", "custom", "https://api.deepseek.com/v1", "test")
    assert thinking_options(deepseek, {}) == {"extra_body": {"thinking": {"type": "disabled"}}}
    assert thinking_options(ModelConnection("model", "custom", "https://gateway.invalid/v1", "test"), {}) == {}
    assert thinking_options(ModelConnection("model", "openai", "", "test"), {
        "thinking_protocol": "reasoning_effort", "thinking_mode": "on",
    }) == {"reasoning_effort": "high"}
    assert thinking_options(ModelConnection("model", "anthropic", "", "test"), {}) == {}
