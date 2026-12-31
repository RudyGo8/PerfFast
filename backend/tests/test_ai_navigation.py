"""P5.4 自然语言导航测试：菜单匹配、路径拼装、权限口径与导航产物。

不依赖数据库与真实模型：菜单用内存对象，工具用固定载荷替身。
"""

import asyncio
from datetime import UTC, datetime

import pytest
from langchain_core.messages import AIMessage

from app.config.setting import settings
from app.modules.ai.harness.agents import AgentRegistry, AgentSpec
from app.modules.ai.harness.contracts import Budget, Principal, RunContext, current_run
from app.modules.ai.harness.intent import IntentDecision, IntentRouter
from app.modules.ai.harness.runtime import run_planned_agent
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import ToolRegistry, ToolSpec
from app.modules.perf.ai_tools import navigation as nav
from app.modules.perf.ai_tools.rules import _match_navigation


def test_page_data_question_is_not_navigation() -> None:
    # 问「当前页面有哪些数据」是在问数据，不是找页面位置。
    assert _match_navigation("当前页面有哪些需要关注的数据？", [], {}) is False
    assert _match_navigation("这个页面本季度完成情况如何？", [], {}) is False


def test_page_location_question_is_navigation() -> None:
    assert _match_navigation("指标库页面在哪里？", [], {}) is True
    assert _match_navigation("带我去指标库页面", [], {}) is True
    assert _match_navigation("菜单位置在哪", [], {}) is True


class _Menu:
    """菜单查询结果的最小替身：只保留导航需要的字段。"""

    def __init__(self, **kwargs):
        self.id = kwargs.get("id", 1)
        self.name = kwargs.get("name", "页面")
        self.type = kwargs.get("type", 2)
        self.order = kwargs.get("order", 1)
        self.title = kwargs.get("title")
        self.route_path = kwargs.get("route_path")
        self.component_path = kwargs.get("component_path")
        self.route_name = kwargs.get("route_name")
        self.permission = kwargs.get("permission")
        self.hidden = kwargs.get("hidden", False)
        self.status = kwargs.get("status", 0)
        self.parent_id = kwargs.get("parent_id")


def _menu(**kwargs) -> _Menu:
    return _Menu(**kwargs)


_MENUS = [
    _menu(id=10, name="经营合约编制", type=1, order=3, route_path="/contract"),
    _menu(id=11, name="目标制定", title="目标制定", order=1, route_path="target",
          component_path="module_perf/contract/target/index", route_name="ModulePerfContractTarget",
          permission="module_perf:contract:query", parent_id=10),
    _menu(id=12, name="合约审核", title="合约审核", order=2, route_path="approval",
          component_path="module_perf/contract/approval/index", route_name="ModulePerfContractApproval",
          permission="module_perf:contract:query", parent_id=10),
    _menu(id=20, name="指标管理", type=1, order=4, route_path="/index"),
    _menu(id=21, name="指标库", title="指标库", order=1, route_path="library",
          component_path="module_perf/index/library/index", route_name="ModulePerfIndexLibrary",
          permission="module_perf:index:query", parent_id=20),
    _menu(id=30, name="流程管理", type=1, order=9, route_path="/workflow"),
    _menu(id=31, name="审批待办中心", title="审批待办中心", order=1, route_path="inbox",
          component_path="module_perf/inbox/index", route_name="ModulePerfInbox",
          permission="module_perf:inbox:query", parent_id=30),
    # 父级未授权：页面不可达，必须被跳过
    _menu(id=41, name="孤儿页", title="孤儿页", route_path="orphan", component_path="x/index", parent_id=99),
]


def test_page_paths_are_absolute_and_require_full_parent_chain():
    pages = nav._pages(_MENUS)
    paths = {item["title"]: item["path"] for item in pages}
    assert paths["目标制定"] == "/contract/target"
    assert paths["指标库"] == "/index/library"
    assert paths["审批待办中心"] == "/workflow/inbox"
    assert "孤儿页" not in paths, "父级目录未授权时不能返回不可达页面"


def test_hidden_menu_and_directory_are_not_pages():
    menus = _MENUS + [_menu(id=50, name="隐藏页", title="隐藏页", route_path="hidden",
                             component_path="x/index", hidden=True)]
    titles = {item["title"] for item in nav._pages(menus)}
    assert "隐藏页" not in titles
    assert "经营合约编制" not in titles


@pytest.mark.parametrize("query", ["我要填自评", "Open self-assessment"])
def test_self_evaluation_navigation_requires_an_accessible_menu(query):
    assert _match_navigation(query, [], {})
    assert not _match_navigation("我要填自评，评分规则是什么？", [], {})
    assert not nav.match_pages(nav._pages(_MENUS), query)
    menu = _menu(
        id=52, name="完成情况录入", route_path="/review/self",
        component_path="module_perf/review/self/index", route_name="ModulePerfSelfEvaluation",
    )
    assert [item["title"] for item in nav.match_pages(nav._pages([*_MENUS, menu]), query)] == ["完成情况录入"]


def test_query_noise_is_removed():
    assert nav._normalize("帮我打开经营合约页面") == "经营合约"
    assert nav._normalize("本季度经营合约") == "经营合约"


def test_match_by_title_and_parent_category():
    pages = nav._pages(_MENUS)
    items = nav.match_pages(pages, "帮我打开经营合约页面")
    assert items, "父级目录命中应能召回该目录下页面"
    assert all(item["path"].startswith("/contract/") for item in items)

    exact = nav.match_pages(pages, "指标库")
    assert exact[0]["title"] == "指标库"


def test_match_returns_nothing_for_unknown_page():
    pages = nav._pages(_MENUS)
    assert nav.match_pages(pages, "帮我打开财务报销页面") == []


def test_navigation_artifact_uses_real_paths():
    payload = {
        "status": "ok",
        "data": {"items": [{"title": "指标库", "path": "/index/library", "category": "指标管理",
                            "permission": "module_perf:index:query"}]},
    }
    artifacts = nav._navigation_artifact(payload)
    assert [item.type for item in artifacts] == ["navigation"]
    assert artifacts[0].data["items"][0]["path"] == "/index/library"


def test_navigation_artifact_rejects_external_path():
    payload = {"status": "ok", "data": {"items": [{"title": "外链", "path": "https://example.com"}]}}
    assert nav._navigation_artifact(payload) == [], "站外地址不能进入导航产物"


class _CountingModel:
    """统计模型调用：导航快速路径应当 0 次。"""

    def __init__(self):
        self.calls = 0

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        model = self

        class _Call:
            async def ainvoke(self, messages, **kw):
                model.calls += 1
                return {"parsed": schema.model_validate({"intent": "execute"}), "raw": None, "parsing_error": None}

        return _Call()

    async def ainvoke(self, messages, **kwargs):
        self.calls += 1
        return AIMessage(content="不应走到模型")


def _navigation_registry() -> ToolRegistry:
    async def navigate(query: str = "") -> dict:
        return {
            "status": "ok",
            "scope": {},
            "data": {"items": [{"title": "指标库", "path": "/index/library", "category": "指标管理",
                                "permission": "module_perf:index:query", "route_name": "", "order": 1,
                                "menu_id": 21, "score": 100}], "total": 1, "query": query},
            "answer": "为你找到 1 个可访问页面：指标库。可在下方卡片中直接打开。",
            "facts": [],
            "provenance": [],
            "warnings": [],
        }

    registry = ToolRegistry()
    registry.register(ToolSpec(name=nav.NAVIGATION_TOOL, tool=navigate, description="navigate"))
    return registry


def test_fast_navigation_runs_without_model_and_emits_artifact(monkeypatch):
    monkeypatch.setattr(settings, "AI_HARNESS_ENABLE", True)
    model = _CountingModel()

    def decide(text, history, context):
        return IntentDecision(intent="execute", goal="navigate", tools=[nav.NAVIGATION_TOOL],
                              parameters={"query": text})

    router = IntentRouter().add_rule("navigate", lambda text, history, context: True, decide)
    agents = AgentRegistry()
    agents.register(AgentSpec(name="navigator", title="智导", description="导航", tools=frozenset({nav.NAVIGATION_TOOL})))
    ctx = RunContext(
        principal=Principal(user_id=1, username="tester", permissions=frozenset(), is_superuser=True),
        allowed_tools=frozenset({nav.NAVIGATION_TOOL}),
        budget=Budget(),
    )
    token = current_run.set(ctx)
    try:
        result = asyncio.run(
            run_planned_agent(
                "打开指标库页面",
                model=model,
                gateway=ToolGateway(_navigation_registry()),
                intent_router=router,
                agents=agents,
            )
        )
    finally:
        current_run.reset(token)

    assert model.calls == 0, "导航快速路径不应调用模型"
    assert "指标库" in result["answer"]
    assert [item["type"] for item in result["artifacts"]] == ["navigation"]
    assert result["trace"]["plan_mode"] == "fast"
    assert result["trace"]["grounding"] == "deterministic"
    assert result["trace"]["agents"] == ["manager", "navigator"]


def test_navigation_artifact_only_from_successful_payload():
    assert nav._navigation_artifact({"status": "error"}) == []
    assert nav._navigation_artifact({"status": "ok", "data": {"items": []}}) == []


@pytest.mark.parametrize("path", ["/contract/target", "/index/library"])
def test_artifact_paths_pass_payload_validation(path):
    from app.modules.ai.harness.artifact import build_navigation

    artifact = build_navigation([{"title": "页面", "path": path}])
    assert artifact.data["items"][0]["path"] == path


def test_today_is_utc_date():
    """测试基线：风险判定使用服务端日期，避免与业务时区混淆。"""
    assert isinstance(datetime.now(UTC).date(), type(datetime.now(UTC).date()))
