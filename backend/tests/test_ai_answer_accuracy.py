"""回答准确性回归：快路径边界、跨域回答模型、覆盖补查、口径相关性与制度未命中。

不连接数据库、不调用真实模型：工具返回固定载荷，模型用最小替身。
覆盖跨部门查询、未签约部门名单、指标中心查询、制度检索与混合意图。
"""

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from app.config.setting import settings
from app.modules.ai.harness.agents import AgentRegistry, AgentSpec
from app.modules.ai.harness.contracts import Budget, Principal, RunContext, current_run
from app.modules.ai.harness.evidence import Fact, register_evidence_extractor, register_knowledge_extractor
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.planning import Plan, Step, tool_contracts
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec

_PROVENANCE = [{"domain": "perf", "batch_id": "26H2", "source_system": "db", "snapshot_at": "2026-12-06T10:00:00Z"}]


@register_evidence_extractor("acc_biz")
@register_evidence_extractor("acc_a")
@register_evidence_extractor("acc_b")
def _business_fact(payload: dict):
    yield Fact(
        metric="合约数量",
        subject="当前范围",
        value=Decimal(str((payload.get("data") or {}).get("value", 3))),
        unit="份",
        period="2026-11",
        required_domains=["perf"],
        path="data.value",
    )


@register_knowledge_extractor("acc_know")
def _knowledge_miss(payload: dict):
    """检索无命中：只回传空原文，不生成任何制度结论。"""
    return {"status": "insufficient", "query": "制度依据", "docs": []}


class _Structured:
    def __init__(self, model, parsed, name, include_raw=False):
        self.model = model
        self.parsed = parsed
        self.name = name
        self.include_raw = include_raw

    async def ainvoke(self, messages, **kwargs):
        self.model.structured.append(self.name)
        if self.include_raw:
            return {"parsed": self.parsed, "raw": None, "parsing_error": None}
        return self.parsed


class _Model:
    """记录调用次数，并按 schema 返回固定的意图/计划/回答。"""

    model_name = "accuracy"

    def __init__(self, *, intent=None, plan=None, answer="结论"):
        self.intent = intent
        self.plan = plan
        self.answer = answer
        self.calls = 0
        self.structured: list[str] = []

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        payload = self.intent if schema.__name__ == "IntentDecision" else self.plan
        return _Structured(self, payload, schema.__name__, include_raw=kwargs.get("include_raw", False))

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        return AIMessage(content=self.answer)


class _PlanSequence(_Model):
    """按顺序返回多个计划：模拟「首轮计划 → 覆盖不足 → 补查计划」。"""

    def __init__(self, plans, **kwargs):
        super().__init__(**kwargs)
        self.plans = list(plans)

    def with_structured_output(self, schema, **kwargs):
        if schema.__name__ == "Plan":
            return _Structured(self, self.plans.pop(0), schema.__name__, include_raw=kwargs.get("include_raw", False))
        return super().with_structured_output(schema, **kwargs)


def _principal() -> Principal:
    return Principal(user_id=1, username="tester", is_superuser=True)


def _ctx(tools: set[str], *, scope: dict | None = None) -> RunContext:
    return RunContext(
        principal=_principal(),
        allowed_tools=frozenset(tools),
        budget=Budget(),
        resolved_scope=dict(scope or {}),
    )


def _registry(*tools) -> ToolRegistry:
    registry = ToolRegistry()
    for name, func in tools:
        registry.register(ToolSpec(name=name, tool=func, description=name, side_effect="read"))
    return registry


def _agents() -> AgentRegistry:
    agents = AgentRegistry()
    agents.register(AgentSpec(name="data", title="智数", description="数据", tools=frozenset({"acc_biz", "acc_a"})))
    agents.register(AgentSpec(name="contract", title="智约", description="合约", tools=frozenset({"acc_b"})))
    agents.register(AgentSpec(name="knowledge", title="智识", description="制度", tools=frozenset({"acc_know"})))
    return agents


def _router(intent: str = "execute", tools: list[str] | None = None, **kwargs) -> IntentRouter:
    return IntentRouter().add_rule(
        "test",
        lambda text, history, context: True,
        lambda text, history, context: IntentDecision(intent=intent, tools=tools or [], **kwargs),
    )


def _run(monkeypatch, registry, ctx, *, router, model, question="查一下", plan_provider=None, agents=None, scope=None, model_router=None):
    monkeypatch.setattr(settings, "AI_HARNESS_ENABLE", True)
    token = current_run.set(ctx)
    try:
        return asyncio.run(
            run_planned_agent(
                question,
                model=model,
                gateway=ToolGateway(registry),
                scope=scope if scope is not None else ctx.resolved_scope,
                intent_router=router,
                plan_provider=plan_provider,
                agents=agents,
                model_router=model_router,
            )
        )
    finally:
        current_run.reset(token)


async def _value() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 2}, "provenance": _PROVENANCE, "facts": []}


async def _answer_a() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE, "answer": "第一项答案"}


async def _answer_b() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 1}, "provenance": _PROVENANCE, "answer": "第二项答案"}


async def _business() -> dict:
    return {"status": "ok", "scope": {}, "data": {"value": 3}, "provenance": _PROVENANCE}


async def _no_entity() -> dict:
    return {"status": "ok", "scope": {}, "data": {"items": [{"name": "其他指标"}]}, "provenance": _PROVENANCE}


async def _with_entity() -> dict:
    return {"status": "ok", "scope": {}, "data": {"items": [{"name": "研发交付率"}]}, "provenance": _PROVENANCE}


async def _wrong_period() -> dict:
    return {"status": "ok", "scope": {"period_code": "26H1"}, "data": {"value": 1}, "provenance": _PROVENANCE}


# ─────────────────────────── 快路径边界 ───────────────────────────


def test_mixed_intent_goes_through_full_planning(monkeypatch):
    """混合意图不能沿用意图给出的工具序列：必须走完整规划并同时覆盖两类来源。"""
    model = _Model(
        intent={"intent": "mixed", "tools": ["acc_biz"]},
        plan={"steps": [{"step_id": "s1", "tool": "acc_biz"}, {"step_id": "s2", "tool": "acc_know"}]},
        answer="合约 3 份；制度原文未命中",
    )
    result = _run(
        monkeypatch,
        _registry(("acc_biz", _business), ("acc_know", _value)),
        _ctx({"acc_biz", "acc_know"}),
        router=IntentRouter(),
        model=model,
        question="本季度合约数量和制度依据分别是什么",
        agents=_agents(),
    )
    assert result["trace"]["intent"]["intent"] == "mixed"
    assert result["trace"]["plan_mode"] == "model"
    # 一次意图分类 + 一次完整规划 + 一次回答。
    assert model.structured == ["IntentDecision", "Plan"]
    assert model.calls == 1


def test_mixed_intent_is_not_collapsed_into_single_tool(monkeypatch):
    """混合意图在快路径上只给一个业务工具时，不能直接按单工具出答案。"""
    model = _Model(
        intent={"intent": "mixed", "tools": ["acc_biz"]},
        plan={"steps": [{"step_id": "s1", "tool": "acc_biz"}, {"step_id": "s2", "tool": "acc_know"}]},
        answer="合约 3 份；制度未命中",
    )
    result = _run(
        monkeypatch,
        _registry(("acc_biz", _business), ("acc_know", _value)),
        _ctx({"acc_biz", "acc_know"}),
        router=IntentRouter(),
        model=model,
        question="合约数量和制度规定",
    )
    assert result["trace"]["plan_mode"] == "model"
    assert [step["tool"] for step in result["plan"]] == ["acc_biz", "acc_know"]


def test_l2_answer_uses_main_model_even_for_two_steps(monkeypatch):
    """跨域回答不能因为只有两个单工具子任务就降到快模型。"""
    fast = _Model(answer="快模型回答")
    main = _Model(answer="主模型跨域结论")
    result = _run(
        monkeypatch,
        _registry(("acc_a", _value), ("acc_b", _value)),
        _ctx({"acc_a", "acc_b"}),
        router=_router(),
        model=fast,
        question="对比指标数量和合约数量",
        plan_provider=lambda decision, allowed: Plan(
            steps=[Step(step_id="s1", tool="acc_a"), Step(step_id="s2", tool="acc_b")]
        ),
        agents=_agents(),
        model_router=lambda purpose, reason: {"fast": fast, "main": main}.get(purpose),
    )
    assert result["trace"]["execution_level"] == "L2"
    assert result["trace"]["answer_purpose"] == "main"
    assert main.calls == 1
    assert fast.calls == 0
    assert result["answer"] == "主模型跨域结论"


def test_analytical_question_is_not_answered_by_deterministic_text(monkeypatch):
    """分析型问法不能用一句事实罗列代替组织语言。"""
    model = _Model(answer="各部门数量存在差异，建议关注低覆盖部门")
    result = _run(
        monkeypatch,
        _registry(("acc_biz", _business)),
        _ctx({"acc_biz"}),
        router=_router(tools=["acc_biz"]),
        model=model,
        question="分析一下各部门的合约数量",
    )
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["grounding"] != "deterministic"
    assert result["answer"] == "各部门数量存在差异，建议关注低覆盖部门"
    assert model.calls == 1


def test_multi_step_answer_is_composed_instead_of_concatenated(monkeypatch):
    """多步计划不能用各工具自带的确定性答复拼接代替回答。"""
    model = _Model(answer="两项结果均已取得")
    result = _run(
        monkeypatch,
        _registry(("acc_a", _answer_a), ("acc_b", _answer_b)),
        _ctx({"acc_a", "acc_b"}),
        router=_router(tools=["acc_a", "acc_b"]),
        model=model,
        question="查一下两项答案",
    )
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["grounding"] != "deterministic"
    assert result["answer"] == "两项结果均已取得"


# ─────────────────────────── 覆盖校验与有界补查 ───────────────────────────


def test_entity_gap_triggers_one_bounded_replan(monkeypatch):
    """问题点名的指标没出现在结果里：重新规划一次补齐，不循环。"""
    model = _PlanSequence(
        # 首轮走意图快速计划（acc_a）；补查时模型只需给出覆盖实体的新计划。
        [{"steps": [{"step_id": "s1", "tool": "acc_b"}]}],
        intent={"intent": "execute", "tools": ["acc_a"], "entities": ["研发交付率"]},
        answer="研发交付率的计算口径见证据",
    )
    result = _run(
        monkeypatch,
        _registry(("acc_a", _no_entity), ("acc_b", _with_entity)),
        _ctx({"acc_a", "acc_b"}),
        router=IntentRouter(),
        model=model,
        question="研发交付率的计算口径是什么",
    )
    assert result["trace"]["replan"] == ["未覆盖问题点名的对象：研发交付率"]
    assert result["trace"]["coverage"] == []
    assert model.structured.count("Plan") == 1


def test_scope_mismatch_is_reported_without_repeat_repair(monkeypatch):
    """工具返回的周期与冻结条件不一致时只补查一次，然后如实收尾。"""
    model = _PlanSequence(
        [{"steps": [{"step_id": "s1", "tool": "acc_a"}]}],
        intent={"intent": "execute", "tools": ["acc_a"]},
        answer="本周期数据",
    )
    result = _run(
        monkeypatch,
        _registry(("acc_a", _wrong_period)),
        _ctx({"acc_a"}, scope={"period_code": "26H2"}),
        router=IntentRouter(),
        model=model,
        question="本周期合约数量",
    )
    assert "查询范围与冻结条件不一致：period_code" in result["trace"]["coverage"]
    assert model.structured.count("Plan") == 1
    assert result["trace"]["repair_count"] == 1


def test_mixed_without_knowledge_step_is_replanned_once(monkeypatch):
    """混合意图只查到业务数据时，补查一次制度原文。"""
    model = _PlanSequence(
        [
            {"steps": [{"step_id": "s1", "tool": "acc_biz"}, {"step_id": "s2", "tool": "acc_know"}]},
        ],
        answer="合约 3 份；制度原文未命中",
    )
    result = _run(
        monkeypatch,
        _registry(("acc_biz", _business), ("acc_know", _value)),
        _ctx({"acc_biz", "acc_know"}),
        router=_router(intent="mixed", tools=["acc_biz"]),
        model=model,
        question="合约数量和制度依据",
        agents=_agents(),
        plan_provider=lambda decision, allowed: Plan(steps=[Step(step_id="s1", tool="acc_biz")]),
    )
    assert result["trace"]["replan"] == ["缺少制度原文检索结果"]
    assert "acc_know" in [step["tool"] for step in result["plan"]]


# ─────────────────────────── 制度未命中 ───────────────────────────


def test_knowledge_miss_is_declared_next_to_business_results(monkeypatch):
    """制度未命中要明确说明，但不影响已取得的业务数据回答。"""
    result = _run(
        monkeypatch,
        _registry(("acc_biz", _business), ("acc_know", _value)),
        _ctx({"acc_biz", "acc_know"}),
        router=_router(intent="mixed", tools=["acc_biz", "acc_know"]),
        model=_Model(answer="本季度合约 3 份"),
        question="合约数量和制度依据",
        agents=_agents(),
    )
    assert result["trace"]["knowledge"] == "missed"
    assert "本季度合约 3 份" in result["answer"]
    assert "知识库已检索，但没有命中的制度原文" in result["answer"]


# ─────────────────────────── 口径相关性 ───────────────────────────


def _metric(name: str, index_id: int):
    return SimpleNamespace(
        id=index_id,
        uuid=f"u{index_id}",
        name=name,
        code=f"C{index_id}",
        index_type="result",
        category="经营",
        status=0,
        version=1,
    )


def test_definition_matches_drop_unrelated_indicators():
    from app.modules.perf.analytics_ai.service import definition_matches

    matches = definition_matches(
        [_metric("研发交付率", 1), _metric("成本节约率", 2), _metric("研发交付率达标率", 3)],
        "研发交付率",
    )
    # 名称不含关键词的指标不进入候选，避免无关指标进入证据与 Artifact。
    assert [item.name for item in matches] == ["研发交付率", "研发交付率达标率"]
    assert [item.score for item in matches] == [100, 80]


def test_definition_marks_equal_scores_as_ambiguous():
    from app.modules.perf.analytics_ai.service import definition_ambiguous, definition_matches

    matches = definition_matches([_metric("研发交付率A", 1), _metric("研发交付率B", 2)], "研发交付率")
    assert definition_ambiguous(matches) is True
    single = definition_matches([_metric("研发交付率", 1)], "研发交付率")
    assert definition_ambiguous(single) is False
    assert definition_matches([_metric("成本节约率", 1)], "研发交付率") == []


def test_definition_score_only_accepts_name_related_matches():
    from app.modules.perf.analytics_ai.service import definition_score

    assert definition_score("研发交付率", "研发交付率") == 100
    assert definition_score("研发交付率达标率", "研发交付率") == 80
    assert definition_score("季度研发交付率", "研发交付率") == 60
    assert definition_score("成本节约率", "研发交付率") == 0


# ─────────────────────────── 意图规则边界 ───────────────────────────


def test_rules_leave_roster_and_policy_questions_to_model():
    """名单与制度问答不能被待办/导航规则抢走。"""
    from app.modules.ai.agent.rules import build_intent_router
    from app.modules.perf.ai_tools.rules import register_perf_intent_rules

    register_perf_intent_rules()
    router = build_intent_router()
    for text in (
        "哪些部门还没签约",
        "考核管理办法里怎么规定考核周期",
        "这些指标的优先级排序依据是什么",
        "指标库里未达标的指标有多少",
    ):
        with pytest.raises(RuntimeError):
            asyncio.run(router.route(text, context={}, model=None))


def test_index_center_count_uses_list_tool():
    """指标中心查数量固定走列表工具，不再交给受控查询。"""
    from app.modules.ai.agent.rules import build_intent_router
    from app.modules.perf.ai_tools.rules import register_perf_intent_rules

    register_perf_intent_rules()
    decision = asyncio.run(build_intent_router().route("指标中心一共有多少指标", context={}, model=None))
    assert decision.intent == "execute"
    assert decision.tools == ["perf_query_indexes"]


def test_rules_still_route_navigation_and_todo():
    from app.modules.ai.agent.rules import build_intent_router
    from app.modules.perf.ai_tools.rules import register_perf_intent_rules

    register_perf_intent_rules()
    router = build_intent_router()
    navigation = asyncio.run(router.route("打开指标库页面", context={}, model=None))
    assert navigation.tools == ["perf_navigate"]
    todo = asyncio.run(router.route("我的待办有哪些", context={}, model=None))
    assert todo.tools == ["perf_todo_brief"]


def test_contract_tool_contract_exposes_roster_filters():
    """未签约部门名单依赖签约状态过滤：契约必须下发该参数，模型不能自行发明。"""
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY
    from app.modules.perf.ai_tools.tools import register_perf_tools

    register_perf_tools()
    contract = tool_contracts(TOOL_REGISTRY, {"perf_query_contracts"})["perf_query_contracts"]
    assert "sign_status" in contract["arguments"]
    assert "签约状态" in contract["arguments"]["sign_status"]["description"]
