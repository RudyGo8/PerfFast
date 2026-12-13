"""AI 入口场景与会话范围：纯函数级回归，不依赖数据库。"""

from types import SimpleNamespace

from app.modules.ai.agent.service import AgentChatService
from app.modules.ai.harness.intent import (
    IntentDecision,
    IntentRouter,
    clarification_message,
    scope_summary,
)
from app.modules.ai.harness.runtime import page_hint


def _session(scene: str | None = None):
    page_context = {"scene": scene} if scene else {}
    return SimpleNamespace(page_context=page_context)


def test_page_hint_carries_period_and_scope() -> None:
    hint = page_hint(
        {
            "page_context": {
                "page": "perf-score",
                "title": "经营合约校准",
                "entity": "AI创新中心",
                "period_code": "26H2",
                "period_name": "2026年下半年",
                "year": "2026",
                "quarter": "q4",
                "dept_name": "AI创新中心",
                "filters": {"dept_id": "22"},
            }
        }
    )
    assert "当前页面：经营合约校准" in hint
    assert "当前业务对象：AI创新中心" in hint
    assert "考核周期：2026年下半年（26H2）" in hint
    assert "年度/季度：2026年 Q4" in hint
    assert "当前部门：AI创新中心" in hint
    assert "不要重复询问周期" in hint


def test_page_hint_carries_page_note() -> None:
    hint = page_hint(
        {
            "page_context": {
                "page": "ModulePerfDataQuality",
                "page_note": "数据异常：数据证据缺失；异常对象：行政运营中心 / 签约验收指标-3",
            }
        }
    )
    assert "补充说明：数据异常：数据证据缺失" in hint
    assert "行政运营中心" in hint


def test_page_hint_without_period_does_not_claim_one() -> None:
    hint = page_hint({"page_context": {"page": "perf-index"}})
    assert "当前页面：perf-index" in hint
    assert "不要重复询问周期" not in hint
    assert page_hint(None) == ""


def test_scene_mismatch_blocks_cross_entry_resume() -> None:
    assert AgentChatService.scene_mismatch(_session("floating"), {"scene": "assistant"}) is True
    assert AgentChatService.scene_mismatch(_session("floating"), {"scene": "floating"}) is False


def test_scene_mismatch_keeps_legacy_sessions_usable() -> None:
    # 历史会话没有场景字段：沿用调用方入口，不阻塞存量数据。
    assert AgentChatService.scene_mismatch(_session(None), {"scene": "assistant"}) is False
    assert AgentChatService.scene_mismatch(_session("assistant"), {}) is False


def _router() -> IntentRouter:
    return IntentRouter(rules=[], schema=IntentDecision, entity_pattern=None)


def _normalize(decision: IntentDecision, context: dict) -> IntentDecision:
    return _router()._normalize(decision, "查一下本期绩效", [], context, None, "model")


def test_page_period_stops_repeated_clarification() -> None:
    context = {
        "page_context": {"period_code": "26H2", "dept_id": 22, "filters": {"dept_id": "22"}},
        "identity": {"dept_id": None},
    }
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["period", "dept"]), context
    )
    # 页面已给出周期与部门：不再追问，直接执行。
    assert decision.intent == "execute"
    assert decision.missing_fields == []


def test_missing_scope_still_asks_in_business_language() -> None:
    decision = _normalize(IntentDecision(intent="clarify", missing_fields=["period_code"]), {})
    assert decision.intent == "clarify"
    message = clarification_message(decision)
    assert "明确的时间范围" in message
    assert "period_code" not in message


def test_identity_department_satisfies_dept_scope() -> None:
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["org_scope"]),
        {"identity": {"dept_id": 3}},
    )
    assert decision.intent == "execute"


def test_authorized_scope_satisfies_department_without_asking() -> None:
    # 页面没有选部门、身份也没有固定部门，但本轮授权范围已解析：按授权范围执行。
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["org_scope"]),
        {"page_context": {"period_code": "26H2"}, "identity": {"dept_id": None}, "authorized_scope": "global"},
    )
    assert decision.intent == "execute"


def test_unknown_scope_still_asks_for_department() -> None:
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["dept"]),
        {"page_context": {"period_code": "26H2"}, "identity": {"dept_id": None}},
    )
    assert decision.intent == "clarify"


def test_free_form_department_fields_use_authorized_scope() -> None:
    # 模型自拟的中文缺项（如「指标或数据对象范围」）同样按授权范围判定，不追问。
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["部门范围", "指标或数据对象范围"]),
        {"page_context": {"period_code": "26H2"}, "identity": {"dept_id": None}, "authorized_scope": "limited"},
    )
    assert decision.intent == "execute"
    assert decision.missing_fields == []


def test_free_form_period_field_uses_page_period() -> None:
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["时间范围"]),
        {"page_context": {"period_code": "26H2"}},
    )
    assert decision.intent == "execute"


def test_business_page_satisfies_entity_without_asking() -> None:
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["entity"]),
        {"page_context": {"page": "ModulePerfIndexLibrary", "title": "指标库", "path": "/index/library"}},
    )
    assert decision.intent == "execute"
    assert decision.missing_fields == []


def test_placeholder_page_without_path_still_asks_for_entity() -> None:
    # 只有 page 名、没有标题与路径的不是真实业务页，澄清状态仍需保留。
    decision = _normalize(
        IntentDecision(intent="clarify", missing_fields=["entity"]),
        {"page_context": {"page": "test"}},
    )
    assert decision.intent == "clarify"


def test_scope_summary_states_authorized_department_scope() -> None:
    summary = scope_summary(
        {
            "page_context": {"period_code": "26H2", "period_name": "2026年下半年"},
            "authorized_scope": "global",
        }
    )
    assert "2026年下半年（26H2）" in summary
    assert "无需询问" in summary
