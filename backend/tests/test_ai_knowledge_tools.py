"""智识知识库能力回归：文档清单工具、清单意图、复合问题、不可用与权限隔离。

不连接数据库、不调用真实模型：服务与工具结果用替身，模型用最小替身。
"""

import asyncio
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

import app.modules.ai.agent.tools as knowledge_tools
from app.config.setting import settings
from app.modules.ai.agent.rules import build_intent_router
from app.modules.ai.harness.agents import AGENT_REGISTRY, AgentRegistry, AgentSpec
from app.modules.ai.harness.contracts import Budget, Principal, RunContext, current_run
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.skills import SKILL_ROOT
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolRegistry, ToolSpec

LIST_TOOL = knowledge_tools.LIST_TOOL
SEARCH_TOOL = knowledge_tools.KNOWLEDGE_TOOL
RAG_PERMISSION = "module_ai:rag:query"

_DOC = {
    "document_id": "doc-1",
    "title": "经营合约管理制度",
    "filename": "经营合约管理制度.pdf",
    "category": "经营管理",
    "doc_no": "MJ-ZD-2026-01",
    "version_label": "V2.0",
    "effective_date": "2026-01-01",
    "status": "effective",
    "page_count": 12,
    "clause_count": 34,
}


class _Db:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


def _principal(permissions=frozenset({RAG_PERMISSION}), *, dept_id: int | None = 3) -> Principal:
    return Principal(user_id=7, username="reader", permissions=frozenset(permissions), dept_id=dept_id)


def _context(principal: Principal | None = None, *, tools: set[str] | None = None) -> RunContext:
    return RunContext(
        principal=principal or _principal(),
        allowed_tools=frozenset(tools or {LIST_TOOL, SEARCH_TOOL}),
        budget=Budget(),
    )


def _fake_service(rows=None, error: Exception | None = None, seen: dict | None = None):
    class Service:
        def __init__(self, access, db):
            if seen is not None:
                seen["access"] = access

        async def list_documents(self, *, category="", status="", keyword=""):
            if error is not None:
                raise error
            return list(rows or [])

    return Service


def _run_tool(coro, ctx: RunContext):
    token = current_run.set(ctx)
    try:
        return asyncio.run(coro)
    finally:
        current_run.reset(token)


# ─────────────────────────── 注册与权限 ───────────────────────────


def test_list_tool_is_registered_to_knowledge_agent():
    spec = TOOL_REGISTRY.get(LIST_TOOL)
    assert spec is not None
    assert spec.side_effect == "read"
    assert spec.required_permissions == frozenset({RAG_PERMISSION})
    assert AGENT_REGISTRY.owner_of(LIST_TOOL) == "knowledge"
    assert LIST_TOOL in AGENT_REGISTRY.get("knowledge").tools


def test_knowledge_agent_is_gated_by_rag_permission():
    """无 RAG 权限时智识不可用，工具不会进入本轮可用集合。"""
    assert "knowledge" not in AGENT_REGISTRY.for_principal(_principal(permissions=frozenset()))
    assert "knowledge" in AGENT_REGISTRY.for_principal(_principal())


def test_list_tool_inherits_principal_visibility(monkeypatch):
    """清单复用 KnowledgeService 的可见性过滤，身份来自执行上下文而不是参数。"""
    seen: dict = {}
    monkeypatch.setattr(knowledge_tools, "KnowledgeService", _fake_service([_DOC], seen=seen))
    monkeypatch.setattr(knowledge_tools, "async_db_session", lambda: _Db())
    result = _run_tool(knowledge_tools.list_knowledge_documents(), _context())
    assert result["status"] == "ok"
    assert result["data"]["total"] == 1
    assert result["data"]["documents"][0]["status"] == "现行"
    assert result["answer"] == "知识库共有 1 份可查看的制度文档（详见文档清单）。"
    access = seen["access"]
    assert access.user_id == 7
    assert access.dept_id == 3
    assert access.is_admin is False


def test_list_tool_reports_empty_and_unavailable_separately(monkeypatch):
    monkeypatch.setattr(knowledge_tools, "KnowledgeService", _fake_service([]))
    monkeypatch.setattr(knowledge_tools, "async_db_session", lambda: _Db())
    empty = _run_tool(knowledge_tools.list_knowledge_documents(), _context())
    assert empty["status"] == "empty"
    assert "没有可查看的制度文档" in empty["answer"]

    monkeypatch.setattr(knowledge_tools, "KnowledgeService", _fake_service(error=RuntimeError("db down")))
    unavailable = _run_tool(knowledge_tools.list_knowledge_documents(), _context())
    assert unavailable["status"] == "unavailable"
    assert unavailable["data"]["reason"] == "RuntimeError"
    assert "answer" not in unavailable

    # 没有执行身份时不猜权限范围，直接说明不可用。
    no_principal = asyncio.run(knowledge_tools.list_knowledge_documents())
    assert no_principal["status"] == "unavailable"
    assert no_principal["data"]["reason"] == "no_principal"


def test_list_tool_filters_by_category_and_keyword(monkeypatch):
    seen: dict = {}

    class Service:
        def __init__(self, access, db):
            seen["access"] = access

        async def list_documents(self, *, category="", status="", keyword=""):
            seen["filters"] = (category, keyword)
            return [_DOC]

    monkeypatch.setattr(knowledge_tools, "KnowledgeService", Service)
    monkeypatch.setattr(knowledge_tools, "async_db_session", lambda: _Db())
    _run_tool(knowledge_tools.list_knowledge_documents(category="经营管理", keyword="合约"), _context())
    assert seen["filters"] == ("经营管理", "合约")


# ─────────────────────────── 意图路由 ───────────────────────────


def test_catalog_question_routes_to_list_tool():
    decision = asyncio.run(build_intent_router().route("知识库里有哪些制度", context={}, model=None))
    assert decision.intent == "knowledge"
    assert decision.tools == [LIST_TOOL]


def test_catalog_rule_does_not_hijack_clause_questions():
    router = build_intent_router()
    # 「有哪些制度规定…」是在问条款内容，不能当作文档清单。
    with pytest.raises(RuntimeError):
        asyncio.run(router.route("有哪些制度规定年假怎么休", context={}, model=None))


def test_knowledge_pages_question_routes_to_navigation():
    """「知识库有哪些页面」是找入口，交给导航规则；页面上的数据问题不算导航。"""
    from app.modules.perf.ai_tools.rules import register_perf_intent_rules

    register_perf_intent_rules()
    router = build_intent_router()
    decision = asyncio.run(router.route("知识库有哪些页面", context={}, model=None))
    assert decision.tools == ["perf_navigate"]
    with pytest.raises(RuntimeError):
        asyncio.run(router.route("这个页面有哪些指标没填", context={}, model=None))


def test_compound_question_executes_knowledge_tool(monkeypatch):
    """身份 + 制度复合问题必须真的执行知识检索，而不是只做通用问答。"""
    _pin_retrieval(monkeypatch)
    calls = {"count": 0}

    async def _search(query: str = "", top_k: int = 5) -> dict:
        calls["count"] += 1
        return {"status": "empty", "query": query, "data": {"hits": []}}

    registry = ToolRegistry()
    registry.register(ToolSpec(name=SEARCH_TOOL, tool=_search, description=SEARCH_TOOL, side_effect="read"))
    agents = AgentRegistry()
    agents.register(AgentSpec(name="knowledge", title="智识", description="制度", tools=frozenset({SEARCH_TOOL})))
    result = _run(
        monkeypatch,
        registry,
        _context(),
        router=_rule_router(IntentDecision(intent="general")),
        model=_Model(answer="我是智汇；制度里年假按工龄计算"),
        question="你是谁？另外考核管理办法里年假怎么规定",
        agents=agents,
    )
    assert calls["count"] == 1
    assert result["trace"]["intent"]["intent"] == "knowledge"
    assert [step["tool"] for step in result["plan"]] == [SEARCH_TOOL]


def _rule_router(decision: IntentDecision) -> IntentRouter:
    return IntentRouter().add_rule("test", lambda *_: True, lambda *_: decision)


def _pin_retrieval(monkeypatch):
    """固定检索工具集合：其他测试模块会注册替身知识提取器，避免断言受执行顺序影响。"""
    monkeypatch.setattr(
        "app.modules.ai.harness.intent.KNOWLEDGE_EXTRACTORS", {"search_knowledge": lambda payload: None}
    )


def test_compound_question_with_identity_still_queries_knowledge(monkeypatch):
    """「你是谁 + 制度问题」不能整体按通用问答回答。"""
    _pin_retrieval(monkeypatch)
    router = _rule_router(IntentDecision(intent="general"))
    decision = asyncio.run(router.route("你是谁？另外考核管理办法里年假怎么规定", context={}, model=None))
    assert decision.intent == "knowledge"
    assert decision.tools == [SEARCH_TOOL]


def test_methodology_question_stays_general():
    router = _rule_router(IntentDecision(intent="general"))
    decision = asyncio.run(router.route("如何制定考核管理办法", context={}, model=None))
    assert decision.intent == "general"
    assert decision.tools == []


def test_knowledge_intent_with_business_tool_is_corrected(monkeypatch):
    _pin_retrieval(monkeypatch)
    router = _rule_router(IntentDecision(intent="knowledge", tools=["perf_data_definition"]))
    decision = asyncio.run(router.route("考核管理办法里考核周期怎么定义", context={}, model=None))
    assert decision.tools == [SEARCH_TOOL]


def test_knowledge_intent_keeps_business_tool_without_policy_words():
    """问指标口径（没有制度词）时不要强行换成制度检索。"""
    router = _rule_router(IntentDecision(intent="knowledge", tools=["perf_data_definition"]))
    decision = asyncio.run(router.route("研发交付率的口径怎么算", context={}, model=None))
    assert decision.tools == ["perf_data_definition"]


def test_skill_declares_both_knowledge_tools():
    metadata = (Path(SKILL_ROOT) / "knowledge-query" / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
    info = json.loads(metadata)
    assert set(info["tools"]) == {SEARCH_TOOL, LIST_TOOL}
    assert info["agents"] == ["knowledge"]


# ─────────────────────────── 执行与失败说明 ───────────────────────────


class _Model:
    model_name = "knowledge-tools"

    def __init__(self, *, intent=None, plan=None, answer="结论"):
        self.intent = intent
        self.plan = plan
        self.answer = answer
        self.calls = 0

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        payload = self.intent if schema.__name__ == "IntentDecision" else self.plan

        class Structured:
            async def ainvoke(self, messages, **_):
                if kwargs.get("include_raw"):
                    return {"parsed": payload, "raw": None, "parsing_error": None}
                return payload

        return Structured()

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        return AIMessage(content=self.answer)


async def _catalog_tool(**kwargs) -> dict:
    return {"status": "ok", "query": "", "data": {"documents": [], "total": 0}, "answer": "知识库共有 1 份可查看的制度文档（详见文档清单）。"}


async def _ok_payload(**kwargs) -> dict:
    return {"status": "ok", "query": "制度", "data": {}}


def _run(monkeypatch, registry, ctx, *, router, model, question, plan_provider=None, agents=None):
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
            )
        )
    finally:
        current_run.reset(token)


def test_catalog_fast_path_answers_without_model(monkeypatch):
    """清单类问题用工具自带答复直接回答：单步、快速计划、不调模型。"""
    registry = ToolRegistry()
    registry.register(ToolSpec(name=LIST_TOOL, tool=_catalog_tool, description=LIST_TOOL, side_effect="read"))
    model = _Model(answer="不应被调用")
    result = _run(
        monkeypatch,
        registry,
        _context(),
        router=_rule_router(IntentDecision(intent="knowledge", tools=[LIST_TOOL])),
        model=model,
        question="知识库里有哪些制度",
        agents=AgentRegistry(),
    )
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["grounding"] == "deterministic"
    assert result["answer"] == "知识库共有 1 份可查看的制度文档（详见文档清单）。"
    assert model.calls == 0


def test_catalog_answer_survives_analytical_phrasing(monkeypatch):
    """清单问题带「分别/说明」等分析词时仍用确定性摘要，明细交给表格产物。"""
    registry = ToolRegistry()
    registry.register(ToolSpec(name=LIST_TOOL, tool=_catalog_tool, description=LIST_TOOL, side_effect="read"))
    model = _Model(answer="不应被调用")
    result = _run(
        monkeypatch,
        registry,
        _context(),
        router=_rule_router(IntentDecision(intent="knowledge", tools=[LIST_TOOL])),
        model=model,
        question="分别说明知识库里有哪些制度",
        agents=AgentRegistry(),
    )
    assert result["answer"] == "知识库共有 1 份可查看的制度文档（详见文档清单）。"
    assert model.calls == 0


def test_knowledge_unavailable_is_declared_not_as_miss(monkeypatch):
    from app.modules.ai.harness.evidence import KNOWLEDGE_EXTRACTORS

    monkeypatch.setitem(
        KNOWLEDGE_EXTRACTORS, "kn_unavailable", lambda payload: {"status": "unavailable", "query": "制度", "docs": []}
    )
    registry = ToolRegistry()
    registry.register(ToolSpec(name="kn_unavailable", tool=_ok_payload, description="制度", side_effect="read"))
    agents = AgentRegistry()
    agents.register(AgentSpec(name="knowledge", title="智识", description="制度", tools=frozenset({"kn_unavailable"})))
    result = _run(
        monkeypatch,
        registry,
        _context(tools={"kn_unavailable"}),
        router=_rule_router(IntentDecision(intent="knowledge", tools=["kn_unavailable"])),
        model=_Model(answer="制度结论"),
        question="制度里年假怎么规定",
        agents=agents,
    )
    assert result["trace"]["knowledge"] == "unavailable"
    assert "制度知识库服务暂不可用" in result["answer"]


def test_knowledge_miss_is_declared_as_miss(monkeypatch):
    from app.modules.ai.harness.evidence import KNOWLEDGE_EXTRACTORS

    monkeypatch.setitem(
        KNOWLEDGE_EXTRACTORS, "kn_miss", lambda payload: {"status": "insufficient", "query": "制度", "docs": []}
    )
    registry = ToolRegistry()
    registry.register(ToolSpec(name="kn_miss", tool=_ok_payload, description="制度", side_effect="read"))
    agents = AgentRegistry()
    agents.register(AgentSpec(name="knowledge", title="智识", description="制度", tools=frozenset({"kn_miss"})))
    result = _run(
        monkeypatch,
        registry,
        _context(tools={"kn_miss"}),
        router=_rule_router(IntentDecision(intent="knowledge", tools=["kn_miss"])),
        model=_Model(answer="制度结论"),
        question="制度里年假怎么规定",
        agents=agents,
    )
    assert result["trace"]["knowledge"] == "missed"
    assert "没有命中的制度原文" in result["answer"]
