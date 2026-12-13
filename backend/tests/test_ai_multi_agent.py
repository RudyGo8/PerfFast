"""P5.3 多智能体测试：注册表、任务拆解、真实委派、权限/预算隔离与证据合并。

不依赖数据库与真实模型：工具返回固定载荷，模型用最小替身。
"""

import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from app.config.setting import settings
from app.modules.ai.harness.agents import AgentRegistry, AgentSpec, dispatch_plan
from app.modules.ai.harness.contracts import Budget, Principal, RunContext, current_run
from app.modules.ai.harness.evidence import Fact, register_evidence_extractor
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.planning import Plan, Step
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.skills import SkillCatalog
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec

_PROVENANCE = [{"domain": "perf", "batch_id": "26H2", "source_system": "db", "snapshot_at": "2026-12-06T10:00:00Z"}]


@register_evidence_extractor("index_query")
def _index_fact(payload: dict):
    yield Fact(
        metric="指标数量",
        subject="当前范围",
        value=Decimal(str((payload.get("data") or {}).get("value", 1))),
        unit="个",
        period="2026-11",
        required_domains=["perf"],
        path="data.value",
    )


@register_evidence_extractor("contract_query")
def _contract_fact(payload: dict):
    yield Fact(
        metric="经营合约数量",
        subject="当前范围",
        value=Decimal(str((payload.get("data") or {}).get("value", 2))),
        unit="份",
        period="2026-11",
        required_domains=["perf"],
        path="data.value",
    )


# ─────────────────────────── 替身 ───────────────────────────


class _Structured:
    def __init__(self, parsed, include_raw=False):
        self.parsed = parsed
        self.include_raw = include_raw

    async def ainvoke(self, messages, **kwargs):
        if self.include_raw:
            return {"parsed": self.parsed, "raw": None, "parsing_error": None}
        return self.parsed


class _CountingModel:
    """统计模型调用次数：多智能体不得额外增加模型调用。"""

    model_name = "counting"

    def __init__(self, content: str = "根据已核验证据给出结论"):
        self.content = content
        self.calls = 0

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return _Structured(None, include_raw=kwargs.get("include_raw", False))

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        return AIMessage(content=self.content)


def _principal(*, superuser: bool = True, permissions: frozenset[str] = frozenset()) -> Principal:
    return Principal(user_id=1, username="tester", permissions=permissions, is_superuser=superuser)


def _registry(**tools) -> ToolRegistry:
    registry = ToolRegistry()
    for name, func in tools.items():
        registry.register(ToolSpec(name=name, tool=func, description=name, side_effect="read"))
    return registry


async def index_query() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE}


async def contract_query() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 2}, "provenance": _PROVENANCE}


def _agents() -> AgentRegistry:
    agents = AgentRegistry()
    agents.register(AgentSpec(name="index", title="智标", description="指标", tools=frozenset({"index_query"})))
    agents.register(AgentSpec(name="contract", title="智约", description="合约", tools=frozenset({"contract_query"})))
    return agents


def _router() -> IntentRouter:
    return IntentRouter().add_rule("execute", lambda text, history, context: True, lambda text, history, context: IntentDecision(intent="execute"))


def _run(monkeypatch, registry, ctx, *, plan, agents, model=None, router=None):
    monkeypatch.setattr(settings, "AI_HARNESS_ENABLE", True)
    token = current_run.set(ctx)
    try:
        return asyncio.run(
            run_planned_agent(
                "查一下指标数量和合约数量",
                model=model or _CountingModel(),
                gateway=ToolGateway(registry),
                intent_router=router or _router(),
                plan_provider=lambda decision, allowed: plan,
                agents=agents,
            )
        )
    finally:
        current_run.reset(token)


def _events_ctx(tools: set[str], events: list[dict], **kwargs) -> RunContext:
    async def emit(event: dict) -> None:
        events.append(event)

    return RunContext(principal=_principal(**kwargs), allowed_tools=frozenset(tools), budget=Budget(), emit=emit)


# ─────────────────────────── 注册表 ───────────────────────────


def test_registry_rejects_duplicate_name_and_tool_ownership():
    agents = AgentRegistry()
    agents.register(AgentSpec(name="index", title="智标", description="指标", tools=frozenset({"a"})))
    with pytest.raises(ValueError, match="重复"):
        agents.register(AgentSpec(name="index", title="重复", description="重复"))
    with pytest.raises(ValueError, match="已有归属"):
        agents.register(AgentSpec(name="other", title="其他", description="其他", tools=frozenset({"a"})))
    # 未登记归属的工具由 Manager 直接执行，不虚构智能体。
    assert agents.owner_of("a") == "index" and agents.owner_of("unregistered") == "manager"


def test_registry_permission_gate_filters_agents():
    agents = _agents()
    agents.register(
        AgentSpec(
            name="governance",
            title="智治",
            description="治理",
            tools=frozenset({"governance_write"}),
            required_permissions=frozenset({"module_perf:index:audit"}),
        )
    )
    assert agents.for_principal(_principal(superuser=True)) >= {"index", "contract", "governance"}
    limited = agents.for_principal(_principal(superuser=False, permissions=frozenset({"module_perf:index:query"})))
    assert "governance" not in limited and "manager" in limited


# ─────────────────────────── 任务拆解 ───────────────────────────


def test_dispatch_groups_steps_and_links_cross_agent_dependencies():
    agents = _agents()
    plan = Plan(
        steps=[
            Step(step_id="s1", tool="index_query"),
            Step(step_id="s2", tool="contract_query", dependencies=["s1"]),
            Step(step_id="s3", tool="index_query", dependencies=["s2"]),
        ]
    )
    tasks = dispatch_plan(plan, agents=agents)
    # 步骤在两个智能体间交替：拆成串行子任务，依赖只指向更早的子任务。
    assert [(task.task_id, task.agent, task.step_ids, task.dependencies) for task in tasks] == [
        ("a1", "index", ["s1"], []),
        ("a2", "contract", ["s2"], ["a1"]),
        ("a3", "index", ["s3"], ["a2"]),
    ]
    assert [task.title for task in tasks] == ["智标", "智约", "智标"]


def test_dispatch_skips_single_step_and_manager_only_plans():
    agents = _agents()
    assert dispatch_plan(Plan(steps=[Step(step_id="s1", tool="index_query")]), agents=agents) == []
    manager_only = Plan(steps=[Step(step_id="s1", tool="unknown_a"), Step(step_id="s2", tool="unknown_b")])
    assert dispatch_plan(manager_only, agents=agents) == []


# ─────────────────────────── 真实委派 ───────────────────────────


def test_cross_domain_plan_runs_real_subagents(monkeypatch):
    events: list[dict] = []
    registry = _registry(index_query=index_query, contract_query=contract_query)
    ctx = _events_ctx({"index_query", "contract_query"}, events)
    model = _CountingModel()
    result = _run(
        monkeypatch,
        registry,
        ctx,
        plan=Plan(steps=[Step(step_id="s1", tool="index_query"), Step(step_id="s2", tool="contract_query")]),
        agents=_agents(),
        model=model,
    )
    # 计划先于执行下发拆解：每个子任务对应一个专业智能体的步骤集合。
    subtask = next(event for event in events if event["type"] == "subtask")
    assert [(task["agent"], task["step_ids"]) for task in subtask["tasks"]] == [("index", ["s1"]), ("contract", ["s2"])]
    agent_events = [(event["agent"], event["status"]) for event in events if event["type"] == "agent"]
    assert agent_events[:2] == [("manager", "running"), ("index", "running")]
    assert ("index", "completed") in agent_events and ("contract", "completed") in agent_events
    assert agent_events[-1] == ("manager", "completed")
    # 步骤事件带真实归属智能体，不是前端动画。
    steps = [event for event in events if event["type"] == "step" and event.get("tool")]
    assert {(event["agent"], event["domain"]) for event in steps} == {("index", "智标"), ("contract", "智约")}
    trace = result["trace"]
    assert trace["agents"] == ["manager", "index", "contract"]
    assert [(task["agent"], task["status"], task["evidence_count"]) for task in trace["tasks"]] == [
        ("index", "completed", 1),
        ("contract", "completed", 1),
    ]
    assert {item["tool_name"] for item in result["evidence"]} == {"index_query", "contract_query"}
    # 委派不增加模型调用：整轮只有一次回答组织调用。
    assert model.calls == 1


def test_interleaved_agents_become_serial_subtasks(monkeypatch):
    """同一智能体的步骤被别的智能体隔开时，必须拆成多个串行子任务而不是合并。"""
    events: list[dict] = []
    ctx = _events_ctx({"index_query", "contract_query"}, events)
    result = _run(
        monkeypatch,
        _registry(index_query=index_query, contract_query=contract_query),
        ctx,
        plan=Plan(
            steps=[
                Step(step_id="s1", tool="index_query"),
                Step(step_id="s2", tool="contract_query", dependencies=["s1"]),
                Step(step_id="s3", tool="index_query", dependencies=["s2"]),
            ]
        ),
        agents=_agents(),
    )
    assert [(task["task_id"], task["agent"], task["status"], task["dependencies"]) for task in result["trace"]["tasks"]] == [
        ("a1", "index", "completed", []),
        ("a2", "contract", "completed", ["a1"]),
        ("a3", "index", "completed", ["a2"]),
    ]
    assert all(task["evidence_count"] == 1 for task in result["trace"]["tasks"])
    assert [(event["task_id"], event["status"]) for event in events if event["type"] == "agent" and event.get("task_id")] == [
        ("a1", "running"),
        ("a1", "completed"),
        ("a2", "running"),
        ("a2", "completed"),
        ("a3", "running"),
        ("a3", "completed"),
    ]


def test_single_step_plan_keeps_fast_path_without_subagents(monkeypatch):
    events: list[dict] = []
    ctx = _events_ctx({"index_query"}, events)
    model = _CountingModel()
    result = _run(
        monkeypatch,
        _registry(index_query=index_query),
        ctx,
        plan=Plan(steps=[Step(step_id="s1", tool="index_query")]),
        agents=_agents(),
        model=model,
    )
    assert not any(event["type"] == "subtask" for event in events)
    assert {event["agent"] for event in events if event["type"] == "agent"} == {"manager"}
    assert result["trace"]["tasks"] == []
    # 没有子任务也要记录步骤归属，前端才能显示「智标」而不是「智汇」。
    assert result["trace"]["agents"] == ["manager", "index"]
    assert model.calls == 1


def test_subagent_failure_is_isolated(monkeypatch):
    async def broken() -> dict:
        return {"status": "error", "error_type": "invalid_result", "error": "查询失败"}

    events: list[dict] = []
    ctx = _events_ctx({"index_query", "contract_query"}, events)
    result = _run(
        monkeypatch,
        _registry(index_query=broken, contract_query=contract_query),
        ctx,
        plan=Plan(steps=[Step(step_id="s1", tool="index_query"), Step(step_id="s2", tool="contract_query")]),
        agents=_agents(),
    )
    tasks = {task["agent"]: task for task in result["trace"]["tasks"]}
    assert tasks["index"]["status"] == "failed" and tasks["index"]["error"]
    assert tasks["contract"]["status"] == "completed"
    # 另一个智能体的证据仍然可用，整轮不能因单域失败而丢结果。
    assert [item["tool_name"] for item in result["evidence"]] == ["contract_query"]
    assert result["answer"]


def test_agent_permission_gate_excludes_its_tools(monkeypatch):
    agents = _agents()
    agents.register(
        AgentSpec(
            name="governance",
            title="智治",
            description="治理",
            tools=frozenset({"governance_write"}),
            required_permissions=frozenset({"module_perf:index:audit"}),
        )
    )
    registry = _registry(index_query=index_query, governance_write=contract_query)
    ctx = _events_ctx({"index_query", "governance_write"}, [], superuser=False, permissions=frozenset({"module_perf:index:query"}))
    with pytest.raises(ValueError, match="未授权工具"):
        _run(
            monkeypatch,
            registry,
            ctx,
            plan=Plan(steps=[Step(step_id="s1", tool="governance_write")]),
            agents=agents,
        )


def test_child_context_narrows_tools_and_shares_budget_and_identity(monkeypatch):
    monkeypatch.setattr(settings, "AI_HARNESS_MAX_DEPTH", 1)
    ctx = RunContext(principal=_principal(), allowed_tools=frozenset({"a", "b"}), resolved_scope={"dept_id": 3})
    child = ctx.child("index", {"a", "other"})
    # 交集而不是并集：子智能体拿不到父任务未获准或未声明的工具。
    assert child.allowed_tools == frozenset({"a"})
    assert child.budget is ctx.budget and child.principal is ctx.principal
    assert child.resolved_scope == {"dept_id": 3} and child.depth == 1
    # 记忆只在 Manager 回答编排时注入，子智能体上下文不继承记忆正文。
    assert child.memory_block == "" and child.memory_items == []
    with pytest.raises(ValueError, match="递归委派"):
        child.child("deeper", {"a"})


def test_harness_never_acquires_session_lock():
    """子智能体复用父任务的会话锁：Harness 层不得自行加锁，否则同一轮必然死锁。"""
    root = Path(__file__).resolve().parents[1] / "app" / "modules" / "ai" / "harness"
    offenders = [path.name for path in root.rglob("*.py") if "AgentSessionLock" in path.read_text(encoding="utf-8")]
    assert offenders == []


# ─────────────────────────── Skills ───────────────────────────


def test_skill_catalog_selects_by_agent_ownership():
    catalog = SkillCatalog()
    allowed = {"perf_query_contracts", "perf_contract_detail", "perf_query_indexes", "perf_index_detail"}
    loaded, text = catalog.select([("contract", {"perf_query_contracts"}), ("index", {"perf_query_indexes"})], allowed, max_chars=4000)
    assert [(item["name"], item["agent"], item["version"]) for item in loaded] == [
        ("contract-analysis", "contract", "1.0.0"),
        ("index-management", "index", "1.0.0"),
    ]
    assert "经营合约" in text and "指标名称" in text
    # 只加载参与本轮的专业智能体的 Skill，不把整库塞进上下文。
    only_contract, _ = catalog.select([("contract", {"perf_query_contracts"})], allowed, max_chars=4000)
    assert [item["name"] for item in only_contract] == ["contract-analysis"]
    # 上下文预算不足时停止注入，而不是截断正文。
    assert catalog.select([("contract", {"perf_query_contracts"})], allowed, max_chars=10) == ([], "")
    # 部分授权不加载该 Skill。
    partial, _ = catalog.select([("contract", {"perf_query_contracts"})], {"perf_query_contracts"}, max_chars=4000)
    assert partial == []


def test_skill_catalog_matches_unowned_tools_without_ownership_filter():
    """工具未登记归属（Manager 直接执行）时按工具匹配，不因归属过滤丢失业务口径。"""
    catalog = SkillCatalog()
    allowed = {"perf_query_contracts", "perf_contract_detail"}
    loaded, _ = catalog.select([(None, {"perf_query_contracts"})], allowed, max_chars=4000)
    assert [(item["name"], item["agent"]) for item in loaded] == [("contract-analysis", "")]


def test_skill_metadata_declares_agent_and_scenarios():
    """Skill 归属必须指向已登记的智能体，避免出现没有执行主体的技能。"""
    from app.modules.ai.harness.agents import AGENT_REGISTRY
    from app.modules.perf.ai_tools import register_perf_tools

    register_perf_tools()
    registered = set(AGENT_REGISTRY.all())
    catalog = SkillCatalog()
    for item in catalog.describe():
        assert item["agents"] and item["scenarios"], item["name"]
        assert set(item["agents"]).issubset(registered), item["name"]
