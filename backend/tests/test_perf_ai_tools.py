"""P4.1 绩效业务只读工具：注册契约、范围感知、权限与证据核验。"""

import asyncio
import inspect
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.common.enums import RET
from app.core.base_schema import PageResultSchema
from app.core.exceptions import CustomException
from app.modules.ai.harness.contracts import Principal, RunContext, current_run
from app.modules.ai.harness.evidence import EvidenceBook
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY
from app.modules.perf.ai_tools import TOOL_NAMES, register_perf_tools
from app.modules.perf.ai_tools import tools as perf_tools
from app.modules.perf.ai_tools.schemas import PerfToolResult

ADMIN = {"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None}


class _Item(BaseModel):
    id: int = 1
    name: str = "item"
    dept_id: int = 1
    dept_name: str = "部门A"
    period_code: str = "2026H2"
    comprehensive_score: str | None = "80"
    final_score: str | None = "85"


class _DummyDb:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _principal(*, superuser=True, permissions=frozenset()) -> Principal:
    return Principal(user_id=1, username="tester", permissions=permissions, is_superuser=superuser)


def _context(*, identity=None, filters=None, permissions=frozenset(), superuser=True) -> RunContext:
    return RunContext(
        principal=_principal(superuser=superuser, permissions=permissions),
        allowed_tools=frozenset(TOOL_NAMES),
        resolved_scope={
            "identity": dict(identity or ADMIN),
            "page_context": {"filters": dict(filters or {}), "title": "指标库"},
        },
    )


def _run(coro, ctx):
    token = current_run.set(ctx)
    try:
        return asyncio.run(coro)
    finally:
        current_run.reset(token)


def _fake_page(items=None, total=None):
    items = items or []
    return PageResultSchema(page_no=1, page_size=10, total=total if total is not None else len(items), has_next=False, items=items)


def test_tools_registered_as_readonly_with_schemas():
    register_perf_tools()
    for name in TOOL_NAMES:
        spec = TOOL_REGISTRY.get(name)
        assert spec is not None, name
        assert spec.side_effect == "read"
        assert spec.required_permissions, name
        assert spec.output_schema is PerfToolResult, name
        assert spec.evidence_domains == frozenset({"perf"}), name
        assert spec.tool is not None


def test_contract_tool_uses_page_scope_and_service(monkeypatch):
    register_perf_tools()
    captured = {}

    class _FakeContractService:
        def __init__(self, auth, db):
            captured["auth"] = auth

        async def page(self, page_no, page_size, search):
            captured["search"] = search
            return _fake_page([_Item()])

    monkeypatch.setattr(perf_tools, "ContractService", _FakeContractService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    ctx = _context(filters={"dept_id": "7", "period_id": "3", "period_code": "2026H2"})

    spec = TOOL_REGISTRY.get("perf_query_contracts")
    payload = _run(spec.tool.ainvoke({}), ctx)

    assert payload["status"] == "ok"
    assert captured["search"].dept_id == 7
    assert captured["search"].period_id == 3
    assert captured["search"].period_code == "2026H2"
    assert payload["scope"]["dept_id"] == 7
    assert payload["facts"][0]["metric"] == "经营合约数量"
    assert payload["provenance"][0]["domain"] == "perf"


class _ContractItem(_Item):
    approval_status: str = "pending_emt"
    sign_status: str = "unsigned"


def test_contract_tool_emits_approval_and_sign_status_facts(monkeypatch):
    register_perf_tools()

    class _FakeContractService:
        def __init__(self, auth, db):
            pass

        async def page(self, page_no, page_size, search):
            return _fake_page(
                [
                    _ContractItem(id=1),
                    _ContractItem(id=2, approval_status="ceo_approved", sign_status="both_signed"),
                ]
            )

    monkeypatch.setattr(perf_tools, "ContractService", _FakeContractService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    spec = TOOL_REGISTRY.get("perf_query_contracts")
    payload = _run(spec.tool.ainvoke({}), _context())

    metrics = {item["metric"]: item["value"] for item in payload["facts"]}
    assert metrics["经营合约数量"] == "2"
    assert metrics["审批状态·待分管EMT审批"] == "1"
    assert metrics["审批状态·已审批通过"] == "1"
    assert metrics["签约状态·未签约"] == "1"
    assert metrics["签约状态·双方已签"] == "1"


def test_contract_tool_skips_status_facts_when_truncated(monkeypatch):
    register_perf_tools()

    class _FakeContractService:
        def __init__(self, auth, db):
            pass

        async def page(self, page_no, page_size, search):
            return _fake_page([_ContractItem(id=1)], total=5)

    monkeypatch.setattr(perf_tools, "ContractService", _FakeContractService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    spec = TOOL_REGISTRY.get("perf_query_contracts")
    payload = _run(spec.tool.ainvoke({}), _context())

    assert [item["metric"] for item in payload["facts"]] == ["经营合约数量"]


def test_risk_followup_rule_uses_page_scope_and_single_tool():
    from app.modules.perf.ai_tools.rules import _decide_risk_followup, _match_risk_followup

    context = {"page_context": {"followup": "risk", "period_code": "26H2", "dept_id": 5, "org_type": ""}}
    assert _match_risk_followup("分析风险", [], context) is True
    assert _match_risk_followup("分析风险", [], {"page_context": {}}) is False

    decision = _decide_risk_followup("分析风险", [], context)
    assert decision.tools == ["perf_analytics_risks"]
    assert decision.parameters == {"period_code": "26H2", "dept_id": 5}
    assert decision.complex_task is False


def test_risk_answer_lists_checks_then_actions():
    from types import SimpleNamespace

    from app.modules.perf.ai_tools.analytics import _risk_answer

    result = SimpleNamespace(
        key_checks=["汇总结果校验异常：权重合计不等于 100%"],
        results=[
            SimpleNamespace(status="fail", suggestion="核对权重合计并重新提交"),
            SimpleNamespace(status="warn", suggestion="补齐未评价部门"),
            SimpleNamespace(status="pass", suggestion="这条不应出现"),
        ],
    )
    answer = _risk_answer(result)
    assert answer.startswith("- 汇总结果校验异常")
    assert "核对权重合计并重新提交" in answer
    assert "补齐未评价部门" in answer
    assert "这条不应出现" not in answer


def test_data_followup_rule_answers_from_page_context_without_tools():
    from app.modules.perf.ai_tools.rules import _decide_data_followup, _match_data_followup

    context = {"page_context": {"followup": "data", "page_note": "数据异常：数据证据缺失"}}
    assert _match_data_followup("分析异常", [], context) is True
    assert _match_data_followup("分析异常", [], {"page_context": {}}) is False

    decision = _decide_data_followup("分析异常", [], context)
    assert decision.intent == "general"
    assert decision.tools == []
    assert decision.complex_task is False


def test_insight_followup_rule_maps_fixed_questions_to_single_tool():
    from app.modules.perf.ai_tools.rules import _decide_insight_followup, _match_insight_followup

    context = {"page_context": {"followup": "insight", "followup_id": "fail", "period_code": "26H2"}}
    assert _match_insight_followup("有哪些风险", [], context) is True
    assert _match_insight_followup("有哪些风险", [], {"page_context": {}}) is False

    decision = _decide_insight_followup("有哪些风险", [], context)
    assert decision.tools == ["perf_analytics_risks"]
    assert decision.parameters == {"period_code": "26H2"}
    assert decision.complex_task is False

    summary = _decide_insight_followup("总结", [], {"page_context": {"followup": "insight", "followup_id": "summary"}})
    assert summary.tools == ["perf_analytics_overview"]


def test_resolve_scope_ignores_year_mistaken_for_period_code():
    # 模型把「2026 年度」写进 period_code 时，不能拿着 2026 去查周期，退回页面/当前周期。
    ctx = _context(filters={"period_code": "26H2"})
    token = current_run.set(ctx)
    try:
        scope = perf_tools.resolve_scope(period_code="2026")
        explicit = perf_tools.resolve_scope(period_code="26H1")
    finally:
        current_run.reset(token)
    assert scope["period_code"] == "26H2"
    assert explicit["period_code"] == "26H1"


def test_summary_tool_produces_verifiable_evidence(monkeypatch):
    register_perf_tools()

    class _FakeSummaryService:
        def __init__(self, auth, db):
            pass

        async def page(self, page_no, page_size, search):
            return _fake_page([_Item(dept_id=7, dept_name="部门A", period_code="2026H2", comprehensive_score="88.5", final_score="90")])

    monkeypatch.setattr(perf_tools, "SummaryService", _FakeSummaryService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    ctx = _context(filters={"period_code": "2026H2"})

    spec = TOOL_REGISTRY.get("perf_query_summary")
    payload = _run(spec.tool.ainvoke({}), ctx)
    book = EvidenceBook("task-t")
    added = book.add("perf_query_summary", payload)
    report = book.report()

    assert payload["status"] == "ok"
    assert {item.metric for item in added} == {"综合得分", "绩效最终得分"}
    assert all(item["verification_status"] == "verified" for item in report)
    assert any(item["value"] == "88.5" for item in report)


def test_tool_passes_identity_and_permissions_to_service(monkeypatch):
    register_perf_tools()
    seen = []

    class _FakeSummaryService:
        def __init__(self, auth, db):
            seen.append((auth.identity.get("role_code"), auth.permissions))

        async def page(self, page_no, page_size, search):
            return _fake_page([])

    monkeypatch.setattr(perf_tools, "SummaryService", _FakeSummaryService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    ctx = _context(
        identity={"kind": "role", "role_code": "dept_head", "dept_id": 7},
        permissions=frozenset({"module_perf:review:query"}),
        superuser=False,
    )
    spec = TOOL_REGISTRY.get("perf_query_summary")
    _run(spec.tool.ainvoke({}), ctx)
    assert seen == [("dept_head", ["module_perf:review:query"])]


def test_gateway_ignores_step_arguments_outside_tool_schema(monkeypatch):
    """规划器多写的参数已被 LangChain 丢弃，不应被误判成篡改绑定参数。"""
    register_perf_tools()

    class _FakeDeptService:
        def __init__(self, auth, db):
            pass

        async def tree(self, query):
            return []

    monkeypatch.setattr(perf_tools, "DeptService", _FakeDeptService)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    ctx = _context()
    ctx.step_tool = "perf_query_org"
    ctx.step_arguments = {"entity": "部门"}

    async def call():
        gateway = ToolGateway(TOOL_REGISTRY)
        tools = await gateway.get_tools(allowed_local={"perf_query_org"})
        tool = next(item for item in tools if item.name == "perf_query_org")
        return await tool.ainvoke({})

    payload = _run(call(), ctx)
    assert payload["status"] == "ok"
    assert payload["facts"][0]["value"] == "0"


def test_gateway_still_denies_changed_step_arguments():
    register_perf_tools()
    ctx = _context()
    ctx.step_tool = "perf_query_org"
    ctx.step_arguments = {"keyword": "A"}

    async def call():
        gateway = ToolGateway(TOOL_REGISTRY)
        tools = await gateway.get_tools(allowed_local={"perf_query_org"})
        tool = next(item for item in tools if item.name == "perf_query_org")
        await tool.ainvoke({"keyword": "B"})

    with pytest.raises(PermissionError):
        _run(call(), ctx)


def test_gateway_denies_tool_without_permission():
    register_perf_tools()
    ctx = _context(permissions=frozenset(), superuser=False)

    async def call():
        gateway = ToolGateway(TOOL_REGISTRY)
        tools = await gateway.get_tools(allowed_local={"perf_query_summary"})
        tool = next(item for item in tools if item.name == "perf_query_summary")
        await tool.ainvoke({})

    with pytest.raises(PermissionError):
        _run(call(), ctx)


def test_permission_error_maps_to_step_error(monkeypatch):
    register_perf_tools()

    class _Denied:
        def __init__(self, auth, db):
            pass

        async def page(self, *args, **kwargs):
            raise CustomException(msg="无权限查看绩效汇总", code=RET.FORBIDDEN.code)

    monkeypatch.setattr(perf_tools, "SummaryService", _Denied)
    monkeypatch.setattr(perf_tools, "async_db_session", lambda: _DummyDb())
    spec = TOOL_REGISTRY.get("perf_query_summary")
    payload = _run(spec.tool.ainvoke({}), _context())
    assert payload["status"] == "error"
    assert payload["error_type"] == "permission_denied"


def test_org_tool_reuses_real_service(test_client):
    """真实 SQLite 种子库：组织查询走 DeptService，不直接查表。"""
    register_perf_tools()
    ctx = _context()
    token = current_run.set(ctx)
    try:
        payload = asyncio.run(perf_tools._query_org())
    finally:
        current_run.reset(token)
    assert payload["status"] == "ok"
    assert payload["provenance"][0]["source_table"] == "sys_dept"
    assert payload["facts"][0]["metric"] == "组织部门数量"
    assert int(payload["facts"][0]["value"]) >= 1
    assert isinstance(payload["data"]["items"], list)


def test_tools_file_contains_no_direct_sql():
    source = Path(inspect.getsourcefile(perf_tools)).read_text(encoding="utf-8")
    for forbidden in ("select(", "db.execute(", "op.execute(", "text("):
        assert forbidden not in source, forbidden


def test_target_page_questions_follow_selected_sheet(monkeypatch):
    from types import SimpleNamespace

    from app.modules.ai.agent.rules import build_intent_router
    from app.modules.perf.ai_tools import contract

    register_perf_tools()
    router = build_intent_router()

    class Sheet:
        def __init__(self, auth, db):
            assert auth.identity is None

        async def target_sheet(self, contract_id, dept_id, period_id):
            assert period_id == 3
            if dept_id == 9:
                raise CustomException(msg="无权访问", code=RET.FORBIDDEN.code)
            return SimpleNamespace(
                targets=[_Item()] * (5 if dept_id == 7 else 0), dept=_Item(), period=_Item(),
                can_submit_section=False, can_edit=False,
            )

    monkeypatch.setattr(contract, "ContractService", Sheet)
    monkeypatch.setattr(contract, "async_db_session", _DummyDb)
    ctx = _context(filters={"dept_id": "7", "period_id": "3"})
    ctx.resolved_scope["identity"] = None
    page = ctx.resolved_scope["page_context"]
    page["path"] = "/contract/target"

    async def ask(text):
        decision = await router.route(text, context=ctx.resolved_scope)
        assert decision.tools == ["perf_contract_context"]
        return await TOOL_REGISTRY.get(decision.tools[0]).tool.ainvoke(decision.parameters)

    assert "只读" in _run(ask("经营合约编制怎么填嗯"), ctx)["answer"]
    assert _run(ask("目标制定有多少个"), ctx)["facts"][0]["value"] == "5"
    page["filters"]["dept_id"] = "8"
    assert _run(ask("当前有多少项指标？"), ctx)["facts"][0]["value"] == "0"
    page["filters"]["dept_id"] = "9"
    assert _run(ask("目标制定有多少个"), ctx)["error_type"] == "permission_denied"


def test_tool_auth_preserves_restricted_scope():
    from app.modules.perf.ai_tools.context import tool_auth

    ctx = _context()
    ctx.resolved_scope.update(identity=None, allowed_role_codes=[])
    token = current_run.set(ctx)
    try:
        assert tool_auth().allowed_role_codes == frozenset()
        ctx.resolved_scope["identity"] = {}
        assert tool_auth().identity == {}
    finally:
        current_run.reset(token)


def test_workbench_brief_uses_dashboard_kpis(monkeypatch):
    from types import SimpleNamespace

    from app.modules.ai.agent.rules import build_intent_router
    from app.modules.perf.dashboard.dashboard_schema import KpiItemSchema
    from app.modules.perf.dashboard.dashboard_service import workbench_brief

    register_perf_tools()
    ctx = _context(filters={"pending_review": "99"})
    decision = _run(build_intent_router().route("生成工作台简报", context=ctx.resolved_scope), ctx)
    assert decision.tools == ["perf_workbench_brief"]
    spec = TOOL_REGISTRY.get(decision.tools[0])
    assert spec.required_permissions == {"module_perf:dashboard:query"}

    async def dashboard(self):
        data = SimpleNamespace(
            welcome=SimpleNamespace(period_code="26H2"),
            kpis=[
                KpiItemSchema(key="pending_review", label="待我审批", value=0, unit="项"),
                KpiItemSchema(key="signing_rate", label="合约签约率", value=66.7, unit="%"),
                KpiItemSchema(key="overdue", label="逾期任务", value=None),
            ],
        )

        data.brief = workbench_brief(data.welcome.period_code, data.kpis)
        return data

    monkeypatch.setattr(perf_tools, "async_db_session", _DummyDb)
    monkeypatch.setattr(perf_tools.DashboardService, "get_dashboard", dashboard)
    payload = _run(spec.tool.ainvoke({}), ctx)
    assert "待我审批 0项" in payload["answer"] and "66.7%" in payload["answer"]
    assert "逾期任务" not in payload["answer"]
    assert len(payload["facts"]) == 2
