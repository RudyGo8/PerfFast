"""AI Agent 编排基准：按问题集执行流式对话，记录首事件、首 Token、总耗时与预算。

用法（backend 目录，dev 环境）：
    ENVIRONMENT=dev .venv/bin/python scripts/bench_agent.py --tag before
    ENVIRONMENT=dev .venv/bin/python scripts/bench_agent.py --model fake --role limited --tag limited

数据边界：
- 会话与消息写入临时 SQLite（含合成身份及授权记录），不读取也不写入任何真实业务库；
- 工具返回本地合成载荷（``_SYNTHETIC``），不包含任何真实业务数据；
- ``--model real`` 只把问题与合成载荷发给已配置的外部模型；``--model fake`` 不发起任何外部调用。

真实业务工具的链路验证见 ``tests/test_ai_agent_runtime.py`` 与 ``tests/test_perf_ai_tools.py``。
每个问题输出一行 JSON，末尾打印汇总表；会话随临时库一起丢弃。
"""

# ruff: noqa: E402 -- 临时库配置必须早于应用模块导入

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from dataclasses import replace
from math import ceil
from pathlib import Path
from time import perf_counter
from typing import cast

# 必须在导入应用模块前锁定到临时 SQLite：引擎在 app.core.database 导入时创建。
os.environ["DATABASE_TYPE"] = "sqlite"
_default_db = Path(tempfile.gettempdir()) / "perffast_ai_bench.db"
# 默认临时库每次重建：模型字段变更后不能复用旧结构。
if not os.environ.get("BENCH_DB") and _default_db.exists():
    _default_db.unlink()
os.environ["DATABASE_NAME"] = os.environ.get("BENCH_DB") or str(_default_db)
os.environ["POOL_SIZE"] = "1"
os.environ["MAX_OVERFLOW"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.messages.ai import UsageMetadata
from langchain_core.tools import StructuredTool
from sqlalchemy import Table, select

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session, async_engine
from app.core.logger import logger
from app.modules.ai.agent.model import AiAgentMessageModel, AiAgentSessionModel
from app.modules.ai.agent.model_runtime import DEFAULT_SYSTEM_PROMPT
from app.modules.ai.agent.rules import build_intent_router
from app.modules.ai.agent.runner import AgentRunner
from app.modules.ai.agent.schema import AgentSessionCreateSchema
from app.modules.ai.agent.service import AgentChatService, AgentSessionService
from app.modules.ai.config.model import AiModelConfigModel, AiPromptTemplateModel
from app.modules.ai.harness.agents import AgentRegistry
from app.modules.ai.harness.intent import IntentDecision
from app.modules.ai.harness.tools.gateway import ToolGateway
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolRegistry
from app.modules.perf.ai_tools import register_perf_tools
from app.modules.perf.constants import ROLE_DEPT_HEAD, ROLE_SUPER_ADMIN
from app.modules.perf.org.model import UserRoleDeptModel
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

PAGE_CONTEXT = {
    "page": "contract",
    "title": "经营合约",
    "path": "/perf/contract",
    "filters": {"period_code": "26H2", "period_id": 3},
}

DEFAULT_CASES: list[dict] = [
    {"name": "simple_org", "turns": ["当前组织一共有多少个部门？"]},
    {"name": "simple_contract", "turns": ["26H2 有多少份经营合约？"]},
    {"name": "general", "turns": ["你好，你能帮我做什么？"]},
    {"name": "clarify", "turns": ["帮我查一下合约"]},
    {"name": "rule_evidence", "turns": ["基准规则：列出 26H2 的绩效汇总证据"]},
    {"name": "cross_domain", "turns": ["26H2 有多少份经营合约和多少个指标？"]},
    {"name": "complex_parallel", "turns": ["帮我看看 26H2 的合约数量、指标数量和绩效汇总得分"]},
    {"name": "knowledge", "turns": ["知识库里有哪些制度文档？"]},
    {"name": "todo_rule", "turns": ["我的待办有哪些？"]},
    {"name": "navigate_rule", "turns": ["打开审批待办中心页面"]},
    {"name": "multi_turn", "turns": ["当前组织一共有多少个部门？", "那用户呢？"]},
]

# 受限身份仅能查询组织和周期。按场景和轮次声明预期，避免把意外拦截计为通过。
LIMITED_DENIALS = {
    ("simple_contract", 1),
    ("clarify", 1),
    ("rule_evidence", 1),
    ("cross_domain", 1),
    ("complex_parallel", 1),
    ("knowledge", 1),
    ("todo_rule", 1),
    ("multi_turn", 2),
}


# ─────────────────────────── 合成工具数据（不含任何真实业务数据） ───────────────────────────

_SYNTHETIC: dict[str, tuple[str, dict, list[tuple[str, str, object, str]]]] = {
    "perf_query_periods": ("biz_period", {"items": [{"id": 3, "period_code": "26H2", "name": "示例周期"}], "total": 1}, [("考核周期数量", "全部", 1, "个")]),
    "perf_query_org": ("sys_dept", {"items": [{"id": 1, "name": "示例部门甲", "children": []}, {"id": 2, "name": "示例部门乙", "children": []}], "total": 2}, [("组织部门数量", "全部", 2, "个")]),
    "perf_query_users": ("sys_user", {"items": [{"id": 1, "name": "示例用户甲"}], "total": 1}, [("组织用户数量", "当前范围", 1, "人")]),
    "perf_query_indexes": ("biz_index_library", {"items": [{"id": 1, "name": "示例指标甲", "code": "S001"}], "total": 1}, [("指标数量", "当前范围", 1, "个")]),
    "perf_index_detail": ("biz_index_library", {"item": {"id": 1, "name": "示例指标甲", "version": 2, "usage_count": 4}}, [("指标版本", "示例指标甲", 2, "版"), ("指标历史使用次数", "示例指标甲", 4, "次")]),
    "perf_query_contracts": ("biz_contract", {"items": [{"id": 1, "dept_name": "示例部门甲"}], "total": 1}, [("经营合约数量", "当前范围", 1, "份")]),
    "perf_contract_detail": ("biz_contract", {"item": {"id": 1, "dept_name": "示例部门甲", "target_count": 3}}, [("合约目标条数", "示例部门甲", 3, "条")]),
    "perf_query_strategy": ("biz_strategy", {"items": [{"id": 1, "name": "示例战略主题"}], "total": 1}, [("战略主题数量", "当前年度", 1, "个")]),
    "perf_query_reviews": ("biz_perf_self_eval", {"review": {"dept_name": "示例部门甲", "groups": []}, "total": 0}, [("自评指标数量", "示例部门甲", 0, "项")]),
    "perf_query_summary": (
        "biz_perf_summary",
        {"items": [{"dept_id": 1, "dept_name": "示例部门甲", "period_code": "26H2", "comprehensive_score": 86.5, "final_score": 88}, {"dept_id": 2, "dept_name": "示例部门乙", "period_code": "26H2", "comprehensive_score": 79, "final_score": 80}], "total": 2},
        [("综合得分", "示例部门甲", 86.5, "分"), ("绩效最终得分", "示例部门甲", 88, "分"), ("综合得分", "示例部门乙", 79, "分"), ("绩效最终得分", "示例部门乙", 80, "分")],
    ),
    "perf_query_inbox": ("biz_approval_task", {"items": [], "total": 0}, [("待办/已办任务数量", "todo", 0, "条")]),
    "perf_todo_brief": ("perf_inbox", {"summary": {"total": 2, "analyzed": 2, "overdue": 1, "due_soon": 0, "high": 1}, "items": [], "links": []}, []),
    "perf_navigate": ("sys_menu", {"items": [], "total": 0, "query": ""}, []),
    "search_knowledge": ("ai_vector_chunk", {"hits": [], "sources": []}, []),
}


def _stub_gateway(auth: AuthSchema) -> ToolGateway:
    """按真实工具名与参数契约复制注册表，返回固定的合成载荷。"""
    registry = ToolRegistry()
    for name, (source_table, body, rows) in _SYNTHETIC.items():
        spec = TOOL_REGISTRY.get(name)
        if spec is None:
            continue

        async def stub(_tool=name, _fixed=(source_table, body, rows), **kwargs) -> dict:
            table, data, facts = _fixed
            if _tool == "search_knowledge":
                return {"status": "empty", "query": kwargs.get("query", ""), "data": data}
            scope = {"dept_id": kwargs.get("dept_id"), "period_id": kwargs.get("period_id") or 3, "period_code": kwargs.get("period_code") or "26H2", "identity": {}}
            if _tool == "perf_query_org" and not auth.is_admin:
                items = [item for item in data["items"] if item["id"] == auth.user.dept_id]
                data = {"items": items, "total": len(items)}
                facts = [("组织部门数量", "当前范围", len(data["items"]), "个")]
            if _tool == "perf_todo_brief":
                # P5.4：待办摘要带服务端确定性答复与待办入口，走快速路径不调用模型。
                return {
                    "status": "ok",
                    "scope": scope,
                    "data": {
                        "summary": data["summary"],
                        "items": [
                            {"key": "t1", "title": "示例合约审批", "risk": "overdue", "priority": "high", "score": 106, "waiting_days": 9, "period_end": "2026-06-30"}
                        ],
                        "links": [{"title": "审批待办中心", "path": "/workflow/inbox", "reason": "查看并处理全部待办"}],
                    },
                    "facts": [
                        {"metric": "我的待办总数", "subject": "当前身份", "value": "2", "unit": "条", "period": "", "required_domains": ["perf"], "path": ""},
                    ],
                    "provenance": [{"domain": "perf", "source_system": "synthetic", "source_table": table, "snapshot_at": "2026-12-01T00:00:00+00:00", "batch_id": "26H2"}],
                    "warnings": [],
                    "answer": "你有 2 条待办（已分析 2 条），其中已逾期 1 条。优先处理：示例合约审批。",
                }
            if _tool == "perf_navigate":
                if not auth.is_admin and "module_perf:inbox:query" not in auth.permissions:
                    return {
                        "status": "ok", "scope": scope, "data": {"items": [], "total": 0},
                        "facts": [], "provenance": [], "warnings": [],
                        "answer": "未找到当前身份可访问的匹配页面。",
                    }
                return {
                    "status": "ok",
                    "scope": scope,
                    "data": {
                        "items": [
                            {"title": "审批待办中心", "path": "/workflow/inbox", "category": "流程管理", "permission": "module_perf:inbox:query"}
                        ],
                        "total": 1,
                        "query": kwargs.get("query", ""),
                    },
                    "facts": [],
                    "provenance": [{"domain": "perf", "source_system": "synthetic", "source_table": table, "snapshot_at": "2026-12-01T00:00:00+00:00", "batch_id": "live"}],
                    "warnings": [],
                    "answer": "为你找到 1 个可访问页面：审批待办中心。可在下方卡片中直接打开。",
                }
            return {
                "status": "ok",
                "scope": scope,
                "data": data,
                "facts": [
                    {"metric": metric, "subject": subject, "value": str(value), "unit": unit, "period": "26H2" if unit == "分" else "", "required_domains": ["perf"], "path": ""}
                    for metric, subject, value, unit in facts
                ],
                "provenance": [{"domain": "perf", "source_system": "synthetic", "source_table": table, "snapshot_at": "2026-12-01T00:00:00+00:00", "batch_id": "26H2"}],
                "warnings": [],
            }

        registry.register(
            replace(
                spec,
                tool=StructuredTool.from_function(
                    coroutine=stub, name=name, description=spec.description,
                    args_schema=getattr(spec.tool, "args_schema", None),
                ),
            )
        )
    return ToolGateway(registry)


# ─────────────────────────── 脚本化模型（不发起任何外部调用） ───────────────────────────


class _Structured:
    def __init__(self, model, schema):
        self.model = model
        self.schema = schema

    async def ainvoke(self, messages, **kwargs):
        await asyncio.sleep(self.model.delay)
        return {"parsed": self.model.structured(self.schema, messages), "raw": None, "parsing_error": None}


class ScriptedModel:
    """按问题关键词给出固定意图、计划与回答；用于不依赖外部模型的链路验证。"""

    def __init__(self, name="scripted", delay: float = 0):
        self.model_name = name
        self.delay = delay

    def bind(self, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return _Structured(self, schema)

    async def ainvoke(self, messages, **kwargs):
        await asyncio.sleep(self.delay)
        return AIMessage(content=self._answer(messages))

    async def astream(self, messages, **kwargs):
        await asyncio.sleep(self.delay)
        text = self._answer(messages)
        for index in range(0, len(text), 6):
            part = text[index : index + 6]
            usage: UsageMetadata | None = {"total_tokens": 60, "input_tokens": 40, "output_tokens": 20} if index + 6 >= len(text) else None
            yield AIMessageChunk(content=part, usage_metadata=usage)

    @staticmethod
    def _question(messages) -> str:
        """取本轮用户问题：结构化调用的输入是 JSON 载荷，普通调用直接取正文。"""
        human = [str(getattr(item, "content", "")) for item in messages if getattr(item, "type", "") == "human"]
        text = human[-1] if human else ""
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            return text
        if isinstance(payload, dict):
            return str(payload.get("query") or payload.get("question") or text)
        return text

    @staticmethod
    def _tools(question: str) -> list[str]:
        if "知识" in question or "制度" in question:
            return ["search_knowledge"]
        mapping = (
            ("部门", "perf_query_org"),
            ("用户", "perf_query_users"),
            ("指标", "perf_query_indexes"),
            ("合约", "perf_query_contracts"),
            ("得分", "perf_query_summary"),
            ("绩效", "perf_query_summary"),
        )
        return [tool for word, tool in mapping if word in question][:3]

    def structured(self, schema, messages):
        name = schema.__name__
        question = self._question(messages)
        if name == "IntentDecision":
            if question.startswith("你好"):
                return schema.model_validate({"intent": "general", "goal": "问候"})
            if question.strip() == "帮我查一下合约":
                return schema.model_validate({"intent": "clarify", "goal": "查询", "missing_fields": ["period"]})
            tools = self._tools(question)
            return schema.model_validate({"intent": "execute", "goal": "查询", "tools": tools, "complex_task": "数量、指标" in question})
        if name == "Plan":
            steps = [{"step_id": "s1", "tool": "perf_query_contracts", "arguments": {"period_code": "26H2"}}]
            if "待办" in question:
                steps = [{"step_id": "s1", "tool": "perf_todo_brief", "arguments": {}}]
            if "知识" in question:
                steps = [{"step_id": "s1", "tool": "search_knowledge", "arguments": {"query": question}}]
            if "部门" in question:
                steps = [{"step_id": "s1", "tool": "perf_query_org", "arguments": {}}]
            if "用户" in question:
                steps = [{"step_id": "s1", "tool": "perf_query_users", "arguments": {}}]
            if "指标" in question:
                steps.append({"step_id": "s2", "tool": "perf_query_indexes", "arguments": {}})
            if "得分" in question or "绩效" in question:
                steps.append({"step_id": "s3", "tool": "perf_query_summary", "arguments": {"period_code": "26H2"}})
            return schema.model_validate({"steps": steps})
        raise ValueError(f"脚本化模型不支持的结构：{name}")

    def _answer(self, messages) -> str:
        if self._question(messages).endswith("你好，你能帮我做什么？"):
            return "你好，我能在当前权限范围内帮你查询数据或查找页面。"
        text = "\n".join(str(getattr(item, "content", "")) for item in messages)
        facts = [line for line in text.splitlines() if line.startswith("- ") and "依据" in line]
        if facts:
            return "根据本轮工具结果：\n" + "\n".join(facts[:3])
        return "本轮没有可核验的业务事实。"


# ─────────────────────────── 运行 ───────────────────────────


def build_auth(role: str) -> AuthSchema:
    """合成执行身份：不读取真实用户表；limited 只持有组织与周期查询权限。"""
    if role == "admin":
        return AuthSchema(
            user=CoreUserSchema(id=1, username="bench-admin", is_superuser=True),
            is_admin=True,
            permissions=[],
            identity={"kind": "admin", "role_code": ROLE_SUPER_ADMIN, "dept_id": None},
        )
    return AuthSchema(
        user=CoreUserSchema(id=2, username="bench-user", dept_id=1),
        is_admin=False,
        permissions=["module_perf:dept:query", "module_perf:period:query", "module_ai:agent:query"],
        identity={"kind": "dept", "role_code": "DEPT_HEAD", "dept_id": 1},
    )


def build_runner(auth: AuthSchema, *, model: str, authorized_scope: str, agents: str = "team", fast_ms: float | None = None, main_ms: float = 0) -> AgentRunner:
    register_perf_tools()
    gateway = _stub_gateway(auth)
    intent_router = build_intent_router()
    intent_router.add_rule(
        "bench_rule_evidence",
        lambda text, _history, _context: text.startswith("基准规则："),
        lambda _text, _history, _context: IntentDecision(
            intent="execute", tools=["perf_query_summary"], parameters={"period_code": "26H2"},
        ),
    )
    kwargs: dict = {"gateway": gateway, "allowed_tools": set(gateway.registry.names()), "intent_router": intent_router}
    if agents == "single":
        # 对照实验：清空智能体归属，所有工具回落到 Manager 直接执行（等价 P5.2 行为）。
        kwargs.update(agents=AgentRegistry())
    if model == "fake":
        kwargs["system_prompt"] = DEFAULT_SYSTEM_PROMPT
        main = ScriptedModel("scripted-main", main_ms / 1000)
        if fast_ms is None:
            kwargs.update(model=main, model_name=main.model_name)
        else:
            from app.modules.ai.harness.middleware import ModelTarget

            fast = ScriptedModel("scripted-fast", fast_ms / 1000)
            kwargs["models"] = {
                "fast": ModelTarget(fast.model_name, "fake", None, "", lambda: fast, 30, "binding"),
                "main": ModelTarget(main.model_name, "fake", None, "", lambda: main, 30, "binding"),
            }
    return AgentRunner(auth, None, authorized_scope=authorized_scope, **kwargs)


async def init_store() -> None:
    """临时 SQLite 建会话表与配置表：真实模型路径会回落到环境配置。"""
    async with async_engine.begin() as conn:
        for table in (
            DeptModel.__table__,
            UserModel.__table__,
            RoleModel.__table__,
            UserRolesModel.__table__,
            UserRoleDeptModel.__table__,
            PeriodModel.__table__,
            AiAgentSessionModel.__table__,
            AiAgentMessageModel.__table__,
            AiModelConfigModel.__table__,
            AiPromptTemplateModel.__table__,
        ):
            await conn.run_sync(cast(Table, table).create, checkfirst=True)
        if not await conn.scalar(select(UserModel.id).limit(1)):
            await conn.execute(cast(Table, DeptModel.__table__).insert().values(id=1, name="示例部门甲", code="A"))
            await conn.execute(cast(Table, UserModel.__table__).insert().values(
                id=2, username="bench-user", name="演示用户", password="!", dept_id=1,
            ))
            await conn.execute(cast(Table, RoleModel.__table__).insert().values(
                id=2, name="部门负责人", code="DEPT_HEAD", duty_code=ROLE_DEPT_HEAD,
            ))
            await conn.execute(cast(Table, UserRolesModel.__table__).insert().values(user_id=2, role_id=2))
            await conn.execute(cast(Table, UserRoleDeptModel.__table__).insert().values(user_id=2, role_id=2, dept_id=1))
        # 同一脚本可在升级前的代码上采集基线。
        from app.modules.ai.config import model as config_models

        binding_model = getattr(config_models, "AiModelBindingModel", None)
        if binding_model is not None:
            await conn.run_sync(binding_model.__table__.create, checkfirst=True)


async def run_turn(auth: AuthSchema, runner: AgentRunner, session_id: str, question: str, *, expect_denial: bool = False) -> dict:
    """跑一轮流式对话，返回首事件/首 Token/总耗时、事件分布、预算与一致性。"""
    started = perf_counter()
    first_event = first_content = None
    counts: dict[str, int] = {}
    order: list[str] = []
    content_parts: list[str] = []
    artifacts: list[str] = []
    agent_runs: list[str] = []
    done: dict = {}
    async for frame in AgentChatService(auth, runner=runner).stream(session_id, question, PAGE_CONTEXT):
        elapsed = (perf_counter() - started) * 1000
        payload = frame.removeprefix("data: ").strip()
        if payload == "[DONE]":
            continue  # 让流正常耗尽，等待服务释放会话锁和并发名额。
        event = json.loads(payload)
        kind = str(event.get("type") or "unknown")
        counts[kind] = counts.get(kind, 0) + 1
        if not order or order[-1] != kind:
            order.append(kind)
        first_event = elapsed if first_event is None else first_event
        if kind == "content":
            first_content = elapsed if first_content is None else first_content
            content_parts.append(str(event.get("content") or ""))
        if kind == "content_replace":
            content_parts = [str(event.get("content") or "")]
        if kind == "artifact":
            artifacts.append(str((event.get("artifact") or {}).get("type") or ""))
        if kind == "agent" and event.get("task_id"):
            agent_runs.append(f"{event.get('agent')}:{event.get('status')}")
        if kind == "done":
            done = event
    total = (perf_counter() - started) * 1000
    async with async_db_session() as db:
        persisted = await db.scalar(
            select(AiAgentMessageModel.content)
            .where(AiAgentMessageModel.session_id == session_id, AiAgentMessageModel.role == "assistant")
            .order_by(AiAgentMessageModel.id.desc())
            .limit(1)
        )
    streamed = "".join(content_parts)
    trace = done.get("trace") or {}
    outcome = trace.get("outcome") or trace.get("intent", {}).get("intent")
    valid_response = bool(
        done and not done.get("error") and not counts.get("error") and streamed and streamed == persisted
    )
    denied = (
        outcome == "blocked"
        and trace.get("plan_mode") == "denied"
        and (done.get("budget") or {}).get("tools") == 0
        and not trace.get("steps")
        and not artifacts
    )
    success = valid_response and outcome in {"completed", "general", "clarify"}
    return {
        "question": question,
        "answer": streamed,
        "tools": sorted({item["tool"] for item in trace.get("steps", []) if item.get("tool")}),
        "first_event_ms": round(first_event or 0),
        "first_content_ms": round(first_content) if first_content is not None else None,
        "total_ms": round(total),
        "event_counts": counts,
        "success": success,
        "expect_denial": expect_denial,
        "passed": (valid_response and denied) if expect_denial else success,
        "execution_level": trace.get("execution_level"),
        "models": [call.get("model") for call in trace.get("model_calls", [])],
        "event_order": order,
        "content_events": counts.get("content", 0),
        "artifacts": artifacts,
        "streamed_chars": len(streamed),
        "persisted_chars": len(persisted or ""),
        "stream_equals_persisted": streamed == (persisted or ""),
        "model_calls": (done.get("budget") or {}).get("models"),
        "tool_calls": (done.get("budget") or {}).get("tools"),
        "tokens": (done.get("budget") or {}).get("tokens"),
        "plan_mode": trace.get("plan_mode"),
        # 多智能体：真实参与的执行主体、子任务状态与并行度。
        "agents": trace.get("agents") or [],
        "tasks": [[item.get("title") or item.get("agent"), item.get("status"), len(item.get("step_ids") or [])] for item in trace.get("tasks") or []],
        "agent_events": len(agent_runs),
        "failed_steps": [[item.get("tool"), item.get("error_type")] for item in trace.get("steps", []) if item.get("status") == "failed"],
        "outcome": outcome,
        "verification": trace.get("verification_status"),
        "error": done.get("error"),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="AI Agent 编排基准")
    parser.add_argument("--role", choices=("admin", "limited"), default="admin", help="合成执行身份")
    parser.add_argument("--tag", default="run", help="结果标签")
    parser.add_argument("--model", choices=("real", "fake"), default="real", help="真实外部模型或本地脚本化模型")
    parser.add_argument("--cases", default="", help="只跑指定用例，逗号分隔")
    parser.add_argument("--agents", choices=("team", "single"), default="team", help="多智能体委派或单 Agent 对照")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--main-ms", type=float, default=0, help="脚本化主模型每次调用的固定延迟")
    parser.add_argument("--fast-ms", type=float, help="配置脚本化 Fast 模型，省略时使用单模型基线")
    parser.add_argument("--fast-model", help="真实 Fast 模型标识，使用当前测试环境提供方，在临时库创建绑定")
    parser.add_argument("--fast-thinking-protocol", default="auto", help="真实 Fast 模型的思考协议")
    args = parser.parse_args()
    if args.repeat < 1 or args.main_ms < 0 or (args.fast_ms is not None and args.fast_ms < 0):
        parser.error("重复次数必须为正数，模型延迟不得为负")
    if (args.fast_ms is not None or args.main_ms) and args.model != "fake":
        parser.error("固定延迟只适用于 --model fake")

    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    await init_store()
    if args.fast_model:
        if args.model != "real":
            parser.error("--fast-model 需要 --model real")
        from app.modules.ai.config.model import AiModelBindingModel

        async with async_db_session() as db, db.begin():
            fast = AiModelConfigModel(
                name="benchmark-fast", model_name=args.fast_model,
                params={"thinking_protocol": args.fast_thinking_protocol},
            )
            db.add(fast)
            await db.flush()
            db.add(AiModelBindingModel(purpose="fast", model_id=fast.id))
    selected = {name for name in args.cases.split(",") if name}
    cases = [case for case in DEFAULT_CASES if not selected or case["name"] in selected]
    auth = build_auth(args.role)
    async with async_db_session() as db:
        departments = await resolve_scope_dept_ids(auth, db)
    if departments != (None if args.role == "admin" else [1]):
        raise RuntimeError("合成身份的部门范围与预期不符")
    print(f"scope_check role={args.role} dept_ids={departments}")
    runner = build_runner(
        auth, model=args.model, agents=args.agents, fast_ms=args.fast_ms, main_ms=args.main_ms,
        authorized_scope="global" if departments is None else "limited",
    )
    results: list[dict] = []
    for sample in range(1, args.repeat + 1):
        async with async_db_session() as db:
            service = AgentSessionService(auth, db)
            created = [
                await service.create(AgentSessionCreateSchema(title=f"[bench:{args.tag}] {case['name']}", page_context=PAGE_CONTEXT))
                for case in cases
            ]
            await db.commit()
        for case, session in zip(cases, created, strict=True):
            for index, question in enumerate(case["turns"], start=1):
                record = await run_turn(
                    auth, runner, session.session_id, question,
                    expect_denial=args.role == "limited" and (case["name"], index) in LIMITED_DENIALS,
                )
                record = {"tag": args.tag, "sample": sample, "case": case["name"], "turn": index, "role": args.role, **record}
                results.append(record)
                print(json.dumps(record, ensure_ascii=False), flush=True)

    async with async_db_session() as db:
        held = await db.scalar(
            select(AiAgentSessionModel.id).where(AiAgentSessionModel.lock_token.is_not(None)).limit(1)
        )
        if held is not None:
            raise RuntimeError("基准结束后仍有会话锁未释放")
    await async_engine.dispose()
    print("session_locks_remaining=0")
    print(f"\n=== {args.tag} / {args.role} / model={args.model} / agents={args.agents} ===", flush=True)
    print(f"{'case':<18}{'turn':<5}{'first_evt':<11}{'first_tok':<11}{'total':<9}{'models':<8}{'tools':<7}{'content':<9}{'same':<6}{'agents':<7}", flush=True)
    for item in results:
        print(
            f"{item['case']:<18}{item['turn']:<5}{item['first_event_ms']:<11}{str(item['first_content_ms']):<11}"
            f"{item['total_ms']:<9}{str(item['model_calls']):<8}{str(item['tool_calls']):<7}"
            f"{item['content_events']:<9}{str(item['stream_equals_persisted']):<6}{len(item['agents']):<7}",
            flush=True,
        )
    def percentiles(key: str) -> list[int | None]:
        values = sorted(item[key] for item in results if item[key] is not None)
        return [values[ceil(len(values) * quantile) - 1] if values else None for quantile in (0.50, 0.95)]

    summary = {
        "samples": len(results),
        "first_event_p50_p95_ms": percentiles("first_event_ms"),
        "first_content_p50_p95_ms": percentiles("first_content_ms"),
        "total_p50_p95_ms": percentiles("total_ms"),
        "model_calls": sum(item["model_calls"] or 0 for item in results),
        "passed": sum(item["passed"] for item in results),
        "verified_denials": sum(item["expect_denial"] and item["passed"] for item in results),
        "successes": sum(item["success"] for item in results),
    }
    print(json.dumps({"tag": args.tag, "summary": summary}, ensure_ascii=False), flush=True)
    model_label = settings.OPENAI_MODEL.strip() if args.model == "real" else "scripted"
    print(f"llm={model_label} harness={settings.AI_HARNESS_ENABLE} vector={settings.VECTOR_STORE_ENABLE}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
