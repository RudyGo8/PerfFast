import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.locale import locale, parse_locale
from app.core.middlewares import LocaleMiddleware
from app.modules.ai.agent.model_runtime import DEFAULT_SYSTEM_PROMPT_EN, load_system_prompt
from app.modules.ai.harness.intent import IntentDecision, clarification_message
from app.modules.ai.harness.middleware import user_facing_messages
from app.modules.ai.harness.runtime import analytical_question, answer_messages
from app.modules.perf.ai_tools.todo import _answer
from app.modules.perf.contract_ai.service import ContractAiService


def test_language_negotiation():
    assert parse_locale("fr,zh-CN;q=0.2,en-US;q=0.9") == "en"
    assert parse_locale("en;q=0") == parse_locale("en;q=bad") == parse_locale(None) == "zh"
    assert parse_locale("en-GB,zh") == "en"


def test_concurrent_streaming_requests():
    async def app(scope, receive, send):
        for _ in range(2):
            await asyncio.sleep(0)
            await send(locale.get())

    async def request(language):
        send = AsyncMock()
        await LocaleMiddleware(app)({"type": "http", "headers": [(b"accept-language", language)]}, None, send)
        assert locale.get() == "zh"
        return [call.args[0] for call in send.await_args_list]

    async def run():
        assert await asyncio.gather(request(b"en-US"), request(b"zh-CN")) == [["en", "en"], ["zh", "zh"]]

    asyncio.run(run())


def test_switch_languages_preserves_history_and_separates_cached_reviews():
    detail = SimpleNamespace(id=1, dept_id=2, period_id=3, version_no=0)
    history = [HumanMessage(content="你好"), AIMessage(content="您好")]
    original = ContractAiService._content_hash(detail, [], {}, set(), {})
    token = locale.set("en")
    try:
        db = SimpleNamespace(scalar=AsyncMock(return_value=None))
        assert asyncio.run(load_system_prompt(db)) == (DEFAULT_SYSTEM_PROMPT_EN, "")
        db.scalar.return_value = SimpleNamespace(content="Custom prompt", code="agent.system.en")
        assert asyncio.run(load_system_prompt(db))[0] == "Custom prompt"
        assert "agent.system.en" in db.scalar.call_args.args[0].compile().params.values()
        assert "in English" in answer_messages("System", "Hello", history)[0].content
        assert history[1].content == "您好"
        assert original != ContractAiService._content_hash(detail, [], {}, set(), {})
        assert analytical_question("Compare revenue")
        assert "time period" in clarification_message(IntentDecision(intent="clarify", missing_fields=["period_code"]))
        assert _answer({"total": 0}, [], "") == "You have no pending tasks."
        messages = [SystemMessage(content="Keep schema"), HumanMessage(content="中文")]
        adapted = user_facing_messages(messages)
        assert "English" in adapted[0].content and messages[0].content == "Keep schema"
        assert adapted[1] == messages[1]
    finally:
        locale.reset(token)
    assert "中文" in answer_messages("System", "你好", history)[0].content


def test_fact_labels_preserve_units_numbers_and_names():
    from app.modules.perf.ai_tools.context import fact

    token = locale.set("en")
    try:
        assert fact("权重合计", "当前范围", "11.00", "%")["metric"] == "Total weight"
        amount = fact("销售收入", "华东", "123.45", "万元")
        assert (amount["value"], amount["unit"], amount["subject"]) == ("123.45", "ten thousand yuan", "华东")
        assert fact("指标数量", "全部", None) is None
    finally:
        locale.reset(token)
