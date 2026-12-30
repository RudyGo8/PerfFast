"""P10.3 编排与上下文工程：分级路由、并行、去重、冲突识别、降级与预算。

不连接数据库、不调用真实模型：工具返回固定载荷，模型用最小替身。
"""

import asyncio
import time
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.messages.utils import count_tokens_approximately

from app.config.setting import settings
from app.modules.ai.harness.agents import AgentRegistry, AgentSpec
from app.modules.ai.harness.contracts import Budget, BudgetExceeded, Principal, RunContext, current_run
from app.modules.ai.harness.evidence import Fact, register_evidence_extractor
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.planning import Plan, Step, plan_from_tools, tool_contracts
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec

_PROVENANCE = [{"domain": "perf", "batch_id": "26H2", "source_system": "db", "snapshot_at": "2026-12-06T10:00:00Z"}]


@register_evidence_extractor("orch_a")
@register_evidence_extractor("orch_b")
def _value_fact(payload: dict):
    yield Fact(
        metric="数量",
        subject="范围",
        value=Decimal(str((payload.get("data") or {}).get("value", 1))),
        unit="个",
        period="2026-11",
        required_domains=["perf"],
        path="data.value",
    )


@register_evidence_extractor("orch_slow")
def _slow_fact(payload: dict):
    yield Fact(
        metric="耗时",
        subject="范围",
        value=Decimal("1"),
        unit="次",
        period="2026-11",
        required_domains=["perf"],
        path="data.value",
    )


class _Structured:
    def __init__(self, model, parsed, include_raw=False):
        self.model = model
        self.parsed = parsed
        self.include_raw = include_raw

    async def ainvoke(self, messages, **kwargs):
        self.model.calls += 1
        self.model.messages = messages
        if self.include_raw:
            return {"parsed": self.parsed, "raw": None, "parsing_error": None}
        return self.parsed


class _Model:
    """记录模型调用次数，并按 schema 返回固定的意图/计划。"""

    model_name = "orchestration"

    def __init__(self, *, intent=None, plan=None, answer="结论", fail=False):
        self.intent = intent
        self.plan = plan
        self.answer = answer
        self.fail = fail
        self.calls = 0
        self.messages: list = []

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        payload = None
        if schema.__name__ == "IntentDecision":
            payload = self.intent
        elif schema.__name__ == "Plan":
            payload = self.plan
        return _Structured(self, payload, include_raw=kwargs.get("include_raw", False))

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        self.messages = messages
        if self.fail:
            raise RuntimeError("model unavailable")
        return AIMessage(content=self.answer)


def _principal() -> Principal:
    return Principal(user_id=1, username="tester", is_superuser=True)


def _registry(*tools) -> ToolRegistry:
    registry = ToolRegistry()
    for name, func in tools:
        registry.register(ToolSpec(name=name, tool=func, description=name, side_effect="read"))
    return registry


async def _value_one() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE}


async def _value_two() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 2}, "provenance": _PROVENANCE}


def _agents() -> AgentRegistry:
    agents = AgentRegistry()
    agents.register(AgentSpec(name="index", title="智标", description="指标", tools=frozenset({"orch_a"})))
    agents.register(AgentSpec(name="contract", title="智约", description="合约", tools=frozenset({"orch_b"})))
    return agents


def _router(intent: str = "execute", tools: list[str] | None = None, **kwargs) -> IntentRouter:
    return IntentRouter().add_rule(
        "test",
        lambda text, history, context: True,
        lambda text, history, context: IntentDecision(intent=intent, tools=tools or [], **kwargs),
    )


def _run(monkeypatch, registry, ctx, *, router, model, plan_provider=None, agents=None, history=None, question="查一下"):
    monkeypatch.setattr(settings, "AI_HARNESS_ENABLE", True)
    token = current_run.set(ctx)
    try:
        return asyncio.run(
            run_planned_agent(
                question,
                model=model,
                gateway=ToolGateway(registry),
                intent_router=router,
                plan_provider=plan_provider,
                agents=agents,
                history=history,
            )
        )
    finally:
        current_run.reset(token)


def _ctx(tools: set[str]) -> RunContext:
    return RunContext(principal=_principal(), allowed_tools=frozenset(tools), budget=Budget())


# ─────────────────────────── 分级路由 ───────────────────────────


def test_rule_fast_path_is_l0_without_model_calls(monkeypatch):
    model = _Model(answer="不应被调用")
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=_router(tools=["orch_a"]),
        model=model,
    )
    assert result["trace"]["execution_level"] == "L0"
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["intent"]["route_source"] == "rule"
    # 简单查数走确定性回答：意图、计划、回答都没有模型调用。
    assert model.calls == 0
    assert "数量" in result["answer"]


def test_general_question_is_l1_with_single_model_call(monkeypatch):
    model = _Model(answer="你好，我是智能助手")
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=_router(intent="general"),
        model=model,
    )
    assert result["trace"]["execution_level"] == "L1"
    assert model.calls == 1
    assert result["answer"] == "你好，我是智能助手"


def test_model_classified_single_domain_is_l1(monkeypatch):
    model = _Model(intent={"intent": "execute", "tools": ["orch_a"]}, answer="结论")
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=IntentRouter(),
        model=model,
    )
    assert result["trace"]["execution_level"] == "L1"
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["intent"]["route_source"] == "model"
    # 一次意图分类；工具事实完整时走确定性回答，不再调用回答模型。
    assert model.calls == 1


def test_cross_domain_plan_is_l2_and_shares_budget(monkeypatch):
    ctx = _ctx({"orch_a", "orch_b"})
    model = _Model(answer="两域结论")
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one), ("orch_b", _value_one)),
        ctx,
        router=_router(),
        model=model,
        plan_provider=lambda decision, allowed: Plan(
            steps=[Step(step_id="s1", tool="orch_a"), Step(step_id="s2", tool="orch_b")]
        ),
        agents=_agents(),
    )
    assert result["trace"]["execution_level"] == "L2"
    assert len(result["trace"]["tasks"]) == 2
    # 两个子智能体共享父任务预算，工具调用合计 2 次。
    assert ctx.budget.snapshot()["tools"] == 2
    assert model.calls == 1


def test_complex_task_is_l3(monkeypatch):
    model = _Model(plan={"steps": [{"step_id": "s1", "tool": "orch_a"}]}, answer="复杂结论")
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=_router(tools=["orch_a"], complex_task=True),
        model=model,
    )
    assert result["trace"]["execution_level"] == "L3"
    assert result["trace"]["plan_mode"] == "model"
    assert model.calls == 2  # 一次计划 + 一次回答


# ─────────────────────────── 并行与去重 ───────────────────────────


def test_independent_steps_run_in_parallel(monkeypatch):
    async def slow_a() -> dict:
        await asyncio.sleep(0.25)
        return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE}

    async def slow_b() -> dict:
        await asyncio.sleep(0.25)
        return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE}

    ctx = _ctx({"orch_slow", "orch_slow_b"})
    # 两个独立步骤挂在不同工具名下，但都用慢工具逻辑。
    registry = _registry(("orch_slow", slow_a))
    registry.register(ToolSpec(name="orch_slow_b", tool=slow_b, description="slow b", side_effect="read"))

    started = time.perf_counter()
    result = _run(
        monkeypatch,
        registry,
        ctx,
        router=_router(),
        model=_Model(answer="并行结论"),
        plan_provider=lambda decision, allowed: Plan(
            steps=[Step(step_id="s1", tool="orch_slow"), Step(step_id="s2", tool="orch_slow_b")]
        ),
        agents=None,
    )
    elapsed = time.perf_counter() - started
    assert result["outcome"] == "completed"
    # 串行至少 0.5s；有界并发应显著低于串行。
    assert elapsed < 0.45


def test_duplicate_read_only_steps_execute_once(monkeypatch):
    calls = {"count": 0}

    async def counted() -> dict:
        calls["count"] += 1
        return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE}

    ctx = _ctx({"orch_a"})
    result = _run(
        monkeypatch,
        _registry(("orch_a", counted)),
        ctx,
        router=_router(),
        model=_Model(answer="去重结论"),
        plan_provider=lambda decision, allowed: Plan(
            steps=[Step(step_id="s1", tool="orch_a"), Step(step_id="s2", tool="orch_a")]
        ),
    )
    assert calls["count"] == 1
    assert result["trace"]["deduped_steps"] == 1
    assert ctx.budget.snapshot()["tools"] == 1
    assert [step["status"] for step in result["plan"]] == ["completed", "completed"]
    assert len(result["evidence"]) == 1


# ─────────────────────────── 结果校验与降级 ───────────────────────────


def test_multi_source_value_conflict_is_not_rendered_as_fact(monkeypatch):
    ctx = _ctx({"orch_a", "orch_b"})
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one), ("orch_b", _value_two)),
        ctx,
        router=_router(),
        model=_Model(answer="1"),
        plan_provider=lambda decision, allowed: Plan(
            steps=[Step(step_id="s1", tool="orch_a"), Step(step_id="s2", tool="orch_b")]
        ),
    )
    assert all(item["conflicting"] for item in result["verification"])
    assert all(item["verification_status"] == "insufficient" for item in result["verification"])
    # 数值冲突时不能用模型回答里的 1；回退到证据原文并明确告知冲突。
    assert "冲突" in result["answer"]
    assert "数量：1" not in result["answer"] and "数量：2" not in result["answer"]


def test_shared_tool_budget_is_enforced_across_parallel_steps(monkeypatch):
    ctx = RunContext(principal=_principal(), allowed_tools=frozenset({"orch_a", "orch_b"}), budget=Budget(max_tools=1))
    with pytest.raises(BudgetExceeded):
        _run(
            monkeypatch,
            _registry(("orch_a", _value_one), ("orch_b", _value_one)),
            ctx,
            router=_router(),
            model=_Model(answer="不应完成"),
            plan_provider=lambda decision, allowed: Plan(
                steps=[Step(step_id="s1", tool="orch_a"), Step(step_id="s2", tool="orch_b")]
            ),
        )
    # 无论并发时序如何，整轮工具调用都不会超过预算上限。
    assert ctx.budget.snapshot()["tools"] == 1


def test_synthesis_model_failure_falls_back_to_evidence(monkeypatch):
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=_router(),
        model=_Model(fail=True),
        plan_provider=lambda decision, allowed: Plan(steps=[Step(step_id="s1", tool="orch_a")]),
    )
    assert result["outcome"] == "completed"
    assert result["trace"]["grounding"] == "fallback_error"
    assert "数量" in result["answer"] and "1" in result["answer"]


def test_identity_without_tools_answers_instead_of_failing(monkeypatch):
    """身份没有任何工具时按通用问答作答并说明边界，不用整轮失败顶替。"""
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx(set()),
        router=_router(tools=["orch_a"]),
        model=_Model(answer="这是通用回答"),
    )
    assert result["plan"] == []
    assert "这是通用回答" in result["answer"]
    assert "没有可用的数据查询权限" in result["answer"]
    # 降级只调用一次回答模型，不额外规划、不调用工具。
    assert len(result["trace"]["model_calls"]) == 1


def test_plain_function_tool_contract_fills_query_from_question():
    """普通函数工具按签名推断必填项，查询类参数直接复用用户原话。"""

    async def plain_search(query: str, top_k: int = 5) -> dict:
        return {"status": "ok", "query": query, "data": {"top_k": top_k}}

    registry = _registry(("plain_search", plain_search))
    contracts = tool_contracts(registry, {"plain_search"})
    assert contracts["plain_search"]["required"] == ["query"]
    plan = plan_from_tools(
        ["plain_search"], registry=registry, allowed_tools={"plain_search"}, question="制度怎么规定"
    )
    assert plan.steps[0].arguments == {"query": "制度怎么规定"}


# ─────────────────────────── 上下文工程 ───────────────────────────


def test_history_is_trimmed_but_current_question_kept(monkeypatch):
    monkeypatch.setattr(settings, "AI_HARNESS_CONTEXT_TOKENS", 2000)
    model = _Model(answer="记住了")
    history = []
    for index in range(80):
        history.append(HumanMessage(content=f"历史问题 {index} " + "说明" * 30))
        history.append(AIMessage(content=f"历史回答 {index} " + "结论" * 30))
    result = _run(
        monkeypatch,
        _registry(("orch_a", _value_one)),
        _ctx({"orch_a"}),
        router=_router(intent="general"),
        model=model,
        history=history,
        question="现在的问题是什么",
    )
    assert result["answer"] == "记住了"
    assert count_tokens_approximately(model.messages) <= 2000
    assert any("现在的问题是什么" in str(item.content) for item in model.messages)
    assert len(model.messages) < len(history)


def test_disallowed_model_plan_stops_before_answer_generation(monkeypatch):
    registry = _registry(("orch_a", _value_one), ("orch_b", _value_two))
    model = _Model(plan=Plan(steps=[Step(step_id="s1", tool="orch_b")]))
    result = _run(monkeypatch, registry, _ctx({"orch_a"}), router=_router(), model=model)
    assert result["outcome"] == "blocked"
    assert result["trace"]["plan_mode"] == "denied"
    assert not result["tool_results"] and not result["artifacts"]
    assert model.calls == 1
    assert "orch_b" not in result["answer"]


def test_unknown_model_tool_does_not_claim_permission_denial(monkeypatch):
    model = _Model(plan=Plan(steps=[Step(step_id="s1", tool="missing_tool")]))
    result = _run(monkeypatch, _registry(("orch_a", _value_one)), _ctx({"orch_a"}), router=_router(), model=model)
    assert result["outcome"] != "blocked"
    assert not result["tool_results"]
    assert "未调用业务数据工具" in result["answer"]
