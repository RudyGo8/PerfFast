"""LangGraph Agent Harness 通用工作流。

执行形状：``plan → execute → verify → synthesize``，其中：

- 简单请求可走 ``fast_path`` 单次调用，不必进多节点图；
- ``verify`` 只做「结果与证据一致性」检查，不生成新事实；
- 有界执行：步数、模型调用、工具调用、Token 与总时长全部受 ``Budget`` 约束；
- 失败可恢复：图状态由 Checkpoint 持久化，恢复时重新加载身份与权限。
"""

import asyncio
import inspect
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from time import perf_counter
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.config.setting import settings
from app.modules.ai.harness.contracts import BudgetExceeded, RunContext, current_run
from app.modules.ai.harness.evidence import KNOWLEDGE_EXTRACTORS, EvidenceBook, format_fact
from app.modules.ai.harness.intent import IntentDecision, IntentRouter, clarification_message
from app.modules.ai.harness.middleware import budgeted_call, budgeted_stream
from app.modules.ai.harness.planning import Plan, Step, plan_from_tools, propose_plan, validate_plan
from app.modules.ai.harness.skills import SkillCatalog
from app.modules.ai.harness.tools.gateway import tool_gateway
from app.modules.ai.harness.tools.registry import ToolRegistry

SYSTEM_PROMPT = (
    "你是一个严谨的智能助手。回答只能基于本轮工具返回的证据；"
    "证据不足时明确说明缺少什么，不要编造数字、来源或结论。"
)


class AgentState(TypedDict, total=False):
    """工作流共享状态；messages 使用 additive 通道便于多节点追加。"""

    messages: Annotated[list[BaseMessage], lambda left, right: [*left, *right]]
    plan: list[str]
    step: int
    evidence: list[str]
    answer: str
    error: str


def _run() -> RunContext:
    ctx = current_run.get()
    if ctx is None:
        raise RuntimeError("Agent 必须在 RunContext 中执行")
    return ctx


def _model_or_none(model):
    if model is not None:
        return model
    raise RuntimeError("未配置模型：请在调用时传入 LangChain ChatModel")


def build_model():
    """按系统配置构造 OpenAI 兼容 ChatModel。"""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL or None,
        temperature=0.2,
        timeout=settings.AI_HARNESS_TIMEOUT_SECONDS,
    )


async def plan_node(state: AgentState, *, model, tools) -> dict:
    """产出有界步骤计划；计划本身也计入预算。"""
    ctx = _run()
    ctx.budget.consume("steps")
    question = next((m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), "")
    tool_names = ", ".join(sorted(ctx.allowed_tools)) or "（当前无可用工具）"
    prompt = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"可用工具：{tool_names}\n"
                f"最多 {settings.AI_HARNESS_MAX_STEPS} 步。请给出完成该请求的步骤清单，每行一步，不要解释。\n\n"
                f"请求：{question}"
            )
        ),
    ]
    response = await budgeted_call(model, prompt, output_tokens=512)
    text = response.content if hasattr(response, "content") else str(response)
    steps = [line.strip("-• \t") for line in str(text).splitlines() if line.strip()][: settings.AI_HARNESS_MAX_STEPS]
    return {"plan": steps, "step": 0}


async def execute_node(state: AgentState, *, model, tools) -> dict:
    """按计划推进一次：调用模型（可带工具），把结果写入 evidence。"""
    ctx = _run()
    ctx.budget.consume("steps")
    bundle = tools if isinstance(tools, list) else await tools.get_tools()
    bound = model.bind_tools(bundle) if bundle else model
    response = await budgeted_call(bound, state["messages"])
    content = response.content if isinstance(response.content, str) else str(response.content)
    evidence = list(state.get("evidence", []))
    if content.strip():
        evidence.append(content.strip())
    return {
        "messages": [response],
        "evidence": evidence,
        "step": state.get("step", 0) + 1,
    }


async def verify_node(state: AgentState, *, model) -> dict:
    """一致性检查：有工具结果但没有任何证据时判为无效，交回补查。"""
    ctx = _run()
    evidence = state.get("evidence", [])
    has_tool_results = bool(ctx.tool_results)
    if has_tool_results and not evidence:
        return {"error": "工具已返回结果但未形成可用证据"}
    return {"error": ""}


async def synthesize_node(state: AgentState, *, model) -> dict:
    """基于证据收敛最终答案；证据为空时如实说明。"""
    _run()
    evidence = state.get("evidence", [])
    if not evidence:
        return {"answer": "未能获取到可支撑回答的证据，请补充信息或缩小请求范围。"}
    prompt = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content="以下是本轮收集到的证据，请据此给出结论；不确定处直接说明。\n\n"
            + "\n\n".join(f"[{index + 1}] {item}" for index, item in enumerate(evidence))
        ),
    ]
    response = await budgeted_call(model, prompt)
    content = response.content if isinstance(response.content, str) else str(response.content)
    return {"answer": content.strip(), "messages": [AIMessage(content=content)]}


def _route_after_execute(state: AgentState) -> Literal["execute", "verify"]:
    ctx = current_run.get()
    plan = state.get("plan") or []
    step = state.get("step", 0)
    if ctx is not None:
        try:
            ctx.budget.consume("steps", 0)  # 仅探测剩余预算，不实际扣减
        except BudgetExceeded:
            return "verify"
    return "execute" if step < len(plan) else "verify"


def build_workflow(model, tools, *, checkpointer: BaseCheckpointSaver | None = None):
    """编译 LangGraph 工作流；传入 checkpointer 即获得持久任务能力。"""
    graph = StateGraph(AgentState)
    # 用 partial 而非 lambda：lambda 会包成同步函数，LangGraph 不再等待其中的协程。
    graph.add_node("plan", partial(plan_node, model=model, tools=tools))
    graph.add_node("execute", partial(execute_node, model=model, tools=tools))
    graph.add_node("verify", partial(verify_node, model=model))
    graph.add_node("synthesize", partial(synthesize_node, model=model))
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "execute")
    graph.add_conditional_edges("execute", _route_after_execute, {"execute": "execute", "verify": "verify"})
    graph.add_edge("verify", "synthesize")
    graph.add_edge("synthesize", END)
    return graph.compile(checkpointer=checkpointer)


async def run_agent(
    question: str,
    *,
    model=None,
    tools=None,
    checkpointer: BaseCheckpointSaver | None = None,
    thread_id: str | None = None,
) -> dict:
    """在工作流中执行一次请求；调用方负责设置 ``current_run``。"""
    ctx = _run()
    if not settings.AI_HARNESS_ENABLE:
        raise RuntimeError("AI_HARNESS_ENABLE 未开启，LangGraph Harness 不可用")
    resolved_model = _model_or_none(model)
    workflow = build_workflow(resolved_model, tools, checkpointer=checkpointer)
    config = {"configurable": {"thread_id": thread_id or ctx.task_id}, "recursion_limit": settings.AI_HARNESS_MAX_STEPS * 2}
    initial: AgentState = {"messages": [HumanMessage(content=question)], "plan": [], "step": 0, "evidence": []}
    state = await workflow.ainvoke(initial, config)
    return {
        "answer": state.get("answer", ""),
        "plan": state.get("plan", []),
        "evidence": state.get("evidence", []),
        "steps": state.get("step", 0),
        "tool_results": ctx.tool_results,
        "budget": ctx.budget.snapshot(),
    }


# ==================================================================== #
# 有界计划工作流：plan → execute → verify → repair → synthesize
# ==================================================================== #

PLANNED_SYSTEM_PROMPT = (
    "你是一个严谨的智能助手。回答只能基于本轮证据册中已核验的事实；"
    "证据不足时明确说明缺少什么，不要编造数字、来源或结论。"
)

STEP_ERRORS = frozenset(
    {"transient", "invalid_result", "missing_data", "permission_denied", "budget_exceeded", "version_conflict"}
)
TERMINAL_STEP_STATUSES = frozenset({"completed", "failed", "skipped", "cancelled"})


class PlannedState(TypedDict, total=False):
    question: str
    history: list[BaseMessage]
    scope: dict
    decision: dict
    plan: list[dict]
    results: list[dict]
    answer: str
    verification: list[dict]
    outcome: str
    repair_count: int
    evidence_collected_at: str | None
    trace: dict


def _payload(result) -> dict | None:
    if isinstance(result, dict):
        return result
    try:
        parsed = json.loads(result)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def evidence_expired(collected_at: str | None) -> bool:
    """采集超过 TTL 的证据在恢复或重规划时失效，必须重新查询。"""
    if not collected_at:
        return False
    try:
        parsed = datetime.fromisoformat(collected_at)
    except ValueError:
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return (datetime.now(UTC) - parsed).total_seconds() > settings.AI_HARNESS_EVIDENCE_TTL_SECONDS


def step_repairable(step: Step, registry: ToolRegistry) -> bool:
    """只有暂时性失败、只读幂等且未达尝试上限的步骤允许修复。"""
    spec = registry.get(step.tool)
    return (
        step.status == "failed"
        and step.error_type == "transient"
        and step.attempts < settings.AI_HARNESS_REPAIR_MAX_ATTEMPTS
        and spec is not None
        and spec.idempotent
        and spec.side_effect == "read"
        and not spec.requires_approval
    )


def execution_outcome(state: PlannedState, registry: ToolRegistry) -> str:
    """聚合步骤状态：优先有界修复，其次完成/部分完成/失败；权限或预算失败不进入修复。"""
    plan = Plan(steps=state["plan"])
    blocked = any(step.error_type in {"permission_denied", "budget_exceeded"} for step in plan.steps)
    if not blocked and not state.get("repair_count", 0) and any(step_repairable(step, registry) for step in plan.steps):
        return "repair"
    payloads = [_payload(record["result"]) for record in state.get("results", [])]
    partial = any((payload or {}).get("status") == "partial" for payload in payloads)
    if all(step.status == "completed" for step in plan.steps) and not partial:
        return "completed"
    return "partial" if any(step.status == "completed" for step in plan.steps) else "failed"


def _verification_status(report: list[dict]) -> str:
    statuses = [item["verification_status"] for item in report]
    if statuses and all(status == "verified" for status in statuses):
        return "verified"
    return "partial" if any(status in {"verified", "partial"} for status in statuses) else "insufficient"


async def _resolve_plan(provider, decision, allowed):
    plan = provider(decision, allowed)
    return await plan if inspect.isawaitable(plan) else plan


_skill_catalog: SkillCatalog | None = None


def skill_catalog() -> SkillCatalog:
    """Skill 文件只随代码发布，进程内加载一次。"""
    global _skill_catalog
    if _skill_catalog is None:
        _skill_catalog = SkillCatalog()
    return _skill_catalog


def step_payload(registry: ToolRegistry, step: Step) -> dict:
    """计划步骤对外载荷：附带承担该步骤的专业智能体。"""
    spec = registry.get(step.tool)
    return {**step.model_dump(), "agent": spec.agent_role if spec is not None else ""}


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numbers_grounded(answer: str, book: EvidenceBook, question: str = "") -> bool:
    """回答中出现的每个数值都必须能在已核验证据或用户原话中找到。"""
    trusted = book.render() + "\n" + question
    return all(number in trusted for number in _NUMBER.findall(answer))


def simple_answer(state: PlannedState, book: EvidenceBook) -> str | None:
    """简单查数直接引用已核验事实，不再调用模型组织语言。"""
    if state.get("trace", {}).get("plan_mode") != "fast" or not 1 <= len(book.items) <= 2:
        return None
    if any(book.verify(claim) != "verified" for claim in book.claims()):
        return None
    return "；".join(format_fact(item).removeprefix("- ").split("（依据")[0].strip() for item in book.items) + "。"


def build_planned_workflow(
    model,
    gateway=None,
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    intent_router: IntentRouter | None = None,
    plan_provider=None,
    evidence_book_factory=None,
    required_tools: set[str] | None = None,
    system_prompt: str = PLANNED_SYSTEM_PROMPT,
):
    """编译有界计划工作流；``model`` 只在意图、规划与回答编排时使用。"""
    gateway = gateway or tool_gateway
    registry = gateway.registry
    book_factory = evidence_book_factory or (lambda task_id: EvidenceBook(task_id))

    async def _emit(ctx, step=None, **event):
        if ctx.emit is None:
            return
        await ctx.emit({"type": "step", "status": "running", **(step or {}), **event})

    async def plan_node(state: PlannedState) -> dict:
        ctx = _run()
        # 证据过期的恢复任务不能沿用旧计划结果，必须整轮重新查询。
        expired = evidence_expired(state.get("evidence_collected_at"))
        if not isinstance(ctx.evidence_book, EvidenceBook) or expired:
            ctx.evidence_book = book_factory(ctx.task_id)
        question = state["question"]
        history = state.get("history") or []
        allowed = set(ctx.allowed_tools) & registry.authorized_names(ctx.principal)
        if intent_router is not None:
            decision = await intent_router.route(
                question, history=history, context=state.get("scope") or {}, model=model, allowed_tools=allowed
            )
        else:
            decision = IntentDecision(intent="execute")
        trace = {"intent": decision.model_dump(), "plan_mode": "none"}
        if ctx.emit is not None:
            await ctx.emit({"type": "intent", "intent": decision.model_dump()})
        if decision.intent == "clarify":
            # 澄清提示同样走 content 事件，前端才能与普通回答一致地渲染正文。
            answer = clarification_message(decision)
            if ctx.emit is not None:
                await ctx.emit({"type": "content", "content": answer})
            return {"decision": decision.model_dump(), "plan": [], "results": [], "answer": answer, "trace": trace}
        if decision.intent == "general":
            if model is None:
                raise RuntimeError("通用问答未配置模型")
            messages = [SystemMessage(content=system_prompt), HumanMessage(content=question)]
            if ctx.stream_answer and ctx.emit is not None:
                parts = []
                async for chunk in budgeted_stream(model, messages):
                    content = chunk.content if isinstance(chunk.content, str) else ""
                    if content:
                        parts.append(content)
                        await ctx.emit({"type": "content", "content": content})
                answer = "".join(parts).strip()
            else:
                response = await budgeted_call(model, messages)
                answer = (response.content if isinstance(response.content, str) else str(response.content)).strip()
                if ctx.emit is not None:
                    await ctx.emit({"type": "content", "content": answer})
            return {"decision": decision.model_dump(), "plan": [], "results": [], "answer": answer, "trace": trace}
        if not allowed:
            raise PermissionError("当前执行身份没有可用工具")
        scope = dict(state.get("scope") or ctx.resolved_scope or {})
        if ctx.resolved_scope and scope != ctx.resolved_scope:
            raise PermissionError("恢复任务不能修改已冻结的查询范围")
        ctx.resolved_scope = scope
        allowed_entities = frozenset(decision.entities) if decision.entities else None
        if plan_provider is None and not decision.complex_task and decision.tools:
            # 简单任务按意图给出的工具直接生成计划，省去一次规划模型调用。
            try:
                plan = plan_from_tools(
                    decision.tools,
                    registry=registry,
                    allowed_tools=allowed,
                    scope=scope,
                    allowed_entities=allowed_entities,
                )
                trace["plan_mode"] = "fast"
            except ValueError:
                plan = None
        else:
            plan = None
        if plan is None and plan_provider is None:
            if model is None:
                raise RuntimeError("计划生成未配置模型或计划提供器")
            plan = await propose_plan(
                model,
                question=question,
                registry=registry,
                allowed_tools=allowed,
                scope=scope,
                allowed_entities=allowed_entities,
                required_tools=required_tools,
            )
            trace["plan_mode"] = "model"
        elif plan is None:
            plan = await _resolve_plan(plan_provider, decision, allowed)
            plan = validate_plan(
                Plan.model_validate(plan),
                registry=registry,
                allowed_tools=allowed,
                scope=scope,
                allowed_entities=allowed_entities,
                required_tools=required_tools,
            )
            trace["plan_mode"] = "provider"
        catalog = skill_catalog()
        skills = catalog.for_tools({step.tool for step in plan.steps})
        loaded, ctx.skill_instructions = catalog.load(skills, allowed) if skills else ([], "")
        trace["skills"] = loaded
        roles = [registry.get(step.tool).agent_role for step in plan.steps if registry.get(step.tool) is not None]
        trace["agents"] = list(dict.fromkeys(["manager", *(role for role in roles if role), "verify", "synthesize"]))
        trace["plan"] = plan.model_dump()
        if ctx.emit is not None:
            # 意图、方法与计划先行下发，前端才能在步骤开始前渲染任务结构。
            if loaded:
                await ctx.emit({"type": "skills", "names": loaded})
            await ctx.emit({"type": "plan", "steps": [step_payload(registry, step) for step in plan.steps]})
        return {
            "decision": decision.model_dump(),
            "scope": scope,
            "plan": [step.model_dump() for step in plan.steps],
            "results": [],
            "trace": trace,
        }

    async def _invoke_step(step: Step, arguments: dict, ctx: RunContext):
        step.status = "running"
        step.attempts += 1
        step.error = step.error_type = None
        started = perf_counter()
        spec = registry.get(step.tool)
        role = spec.agent_role if spec is not None else ""
        await _emit(ctx, {"step_id": step.step_id, "tool": step.tool, "node": step.tool, "agent": role}, status="running")
        if ctx.emit is not None:
            await ctx.emit({"type": "agent", "agent": role, "step_id": step.step_id, "tool": step.tool, "status": "running"})
            await ctx.emit({"type": "tool", "tool": step.tool, "step_id": step.step_id, "status": "running"})
        tools = {tool.name: tool for tool in await gateway.get_tools(allowed_local={step.tool}, include_mcp=False)}
        if step.tool not in tools:
            raise PermissionError("计划工具当前不可用")
        result = None
        try:
            result = await tools[step.tool].ainvoke(arguments)
        except (TimeoutError, ConnectionError):
            step.error_type = "transient"
            result = json.dumps({"status": "error", "error": "查询超时或暂不可用"}, ensure_ascii=False)
        except (PermissionError, BudgetExceeded):
            raise
        except Exception:
            step.error_type = "invalid_result"
            result = json.dumps({"status": "error", "error": "本步骤查询或响应无效，未取得可核验结果"}, ensure_ascii=False)
        payload = _payload(result)
        if payload is None and not isinstance(result, str):
            step.error_type = step.error_type or "invalid_result"
        failure = (payload or {}).get("error_type")
        if failure in STEP_ERRORS:
            step.error_type = failure
        elif payload and payload.get("status") in {"empty", "not_found", "unavailable"}:
            step.error_type = "missing_data"
        elif payload and payload.get("status") == "error":
            step.error_type = step.error_type or "invalid_result"
        step.status = "failed" if step.error_type else "completed"
        step.error = "未取得有效结果" if step.error_type else None
        step.duration_ms = int((perf_counter() - started) * 1000)
        record = {"tool_name": step.tool, "arguments": arguments, "step_id": step.step_id, "result": result}
        ctx.events.append({"type": "step_completed", "step_id": step.step_id, "status": step.status})
        await _emit(
            ctx,
            {"step_id": step.step_id, "tool": step.tool, "node": step.tool, "agent": role, "duration_ms": step.duration_ms},
            status=step.status,
            **({"error": step.error, "error_type": step.error_type} if step.error_type else {}),
        )
        if ctx.emit is not None:
            await ctx.emit(
                {
                    "type": "agent",
                    "agent": role,
                    "step_id": step.step_id,
                    "tool": step.tool,
                    "status": step.status,
                    "duration_ms": step.duration_ms,
                    **({"error_type": step.error_type} if step.error_type else {}),
                }
            )
            await ctx.emit(
                {
                    "type": "tool",
                    "tool": step.tool,
                    "step_id": step.step_id,
                    "status": step.status,
                    "duration_ms": step.duration_ms,
                    **({"error_type": step.error_type} if step.error_type else {}),
                }
            )
        return record

    async def _run_step(step: Step, arguments: dict):
        parent = current_run.get()
        parent.budget.consume("steps")
        child = replace(
            parent,
            agent_name=step.tool,
            step_id=step.step_id,
            step_tool=step.tool,
            step_arguments=arguments,
            allowed_tools=frozenset({step.tool}).intersection(parent.allowed_tools),
            resolved_scope=dict(parent.resolved_scope),
            tool_results=[],
            events=[],
            evidence=[],
            evidence_book=None,
        )
        token = current_run.set(child)
        try:
            return await _invoke_step(step, arguments, child)
        finally:
            parent.tool_results.extend(child.tool_results)
            parent.events.extend(child.events)
            current_run.reset(token)

    async def execute_node(state: PlannedState) -> dict:
        ctx = _run()
        plan = Plan(steps=state["plan"])
        lookup = {step.step_id: step for step in plan.steps}
        results = list(state.get("results", []))
        ready = []
        for step in plan.steps:
            if step.status in TERMINAL_STEP_STATUSES:
                continue
            dependencies = [lookup[name] for name in step.dependencies]
            if any(dep.status in {"failed", "skipped", "cancelled"} for dep in dependencies):
                step.status, step.error = "skipped", "依赖步骤失败，未执行本步骤"
                await _emit(ctx, {"step_id": step.step_id, "tool": step.tool, "node": step.tool}, status="skipped")
            elif all(dep.status == "completed" for dep in dependencies):
                ready.append(step)
        ready = ready[: settings.AI_HARNESS_TOOL_MAX_CONCURRENCY]
        calls = []
        for step in ready:
            arguments = dict(step.arguments)
            for argument, binding in step.bindings.items():
                record = next((row for row in results if row.get("step_id") == binding.step_id), None)
                value = ((_payload(record["result"]) or {}).get("data") or {}).get(binding.field) if record else None
                if not isinstance(value, str) or not value:
                    step.status, step.error = "skipped", f"上游未取得可用 {binding.field}"
                    await _emit(ctx, {"step_id": step.step_id, "tool": step.tool, "node": step.tool}, status="skipped")
                    break
                arguments[argument] = value
            if step.status != "skipped":
                calls.append((step, arguments))
        tasks = [asyncio.create_task(_run_step(step, arguments)) for step, arguments in calls]
        try:
            if tasks:
                results.extend(await asyncio.gather(*tasks))
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        order = {step.step_id: index for index, step in enumerate(plan.steps)}
        results.sort(key=lambda row: order.get(row.get("step_id"), len(order)))
        book = book_factory(ctx.task_id)
        for record in results:
            payload = _payload(record["result"])
            added = book.add(record["tool_name"], payload) if payload is not None else []
            knowledge_payload = record.get("knowledge_evidence")
            if knowledge_payload is None and payload is not None:
                extractor = KNOWLEDGE_EXTRACTORS.get(record["tool_name"])
                if extractor is not None:
                    knowledge_payload = extractor(payload)
            knowledge = book.add_knowledge(knowledge_payload, step_id=record.get("step_id", "")) if knowledge_payload else []
            if record.get("step_id") in lookup:
                lookup[record["step_id"]].evidence_refs = [item.evidence_id for item in added] + [item["evidence_id"] for item in knowledge]
        ctx.evidence_book = book
        collected_at = state.get("evidence_collected_at") or datetime.now(UTC).isoformat()
        cursor = sum(step.status in TERMINAL_STEP_STATUSES for step in plan.steps)
        return {
            "plan": [step.model_dump() for step in plan.steps],
            "scope": state["scope"],
            "results": results,
            "evidence_collected_at": collected_at,
            "trace": {**state.get("trace", {}), "cursor": cursor},
        }

    async def verify_node(state: PlannedState) -> dict:
        ctx = _run()
        await _emit(ctx, {"step_id": "verify", "node": "核验证据、来源与适用范围"}, status="running")
        outcome = execution_outcome(state, registry)
        if outcome == "repair":
            await _emit(ctx, {"step_id": "verify", "node": "暂时性失败进入有界修复"}, status="completed")
            return {"outcome": outcome}
        book = ctx.evidence_book if isinstance(ctx.evidence_book, EvidenceBook) else book_factory(ctx.task_id)
        report = book.report()
        status = _verification_status(report)
        missing = [step for step in state["plan"] if step["status"] != "completed"]
        if (missing or any((_payload(record["result"]) or {}).get("status") == "partial" for record in state.get("results", []))) and status == "verified":
            status = "partial"
        trace = {
            **state.get("trace", {}),
            "outcome": outcome,
            "repair_count": state.get("repair_count", 0),
            "verification_status": status,
            "verification": report,
            "budget_usage": ctx.budget.snapshot(),
        }
        if ctx.emit is not None:
            await ctx.emit({"type": "evidence", "items": report, "verification_status": status, "knowledge": book.knowledge_report()})
        await _emit(ctx, {"step_id": "verify", "node": "证据与适用范围核验完成", "verification_status": status}, status="completed")
        return {"outcome": outcome, "verification": report, "trace": trace}

    async def repair_node(state: PlannedState) -> dict:
        plan = Plan(steps=state["plan"])
        retry_ids = {step.step_id for step in plan.steps if step_repairable(step, registry)}
        for step in plan.steps:
            if step.status == "skipped" and set(step.dependencies) & retry_ids:
                retry_ids.add(step.step_id)
            if step.step_id in retry_ids:
                step.status, step.error, step.error_type, step.evidence_refs = "pending", None, None, []
        ctx = _run()
        validate_plan(plan, registry=registry, allowed_tools=set(ctx.allowed_tools), scope=ctx.resolved_scope, require_pending=False)
        return {
            "plan": [step.model_dump() for step in plan.steps],
            "results": [record for record in state.get("results", []) if record.get("step_id") not in retry_ids],
            "repair_count": state.get("repair_count", 0) + 1,
        }

    async def synthesize_node(state: PlannedState) -> dict:
        ctx = _run()
        if state.get("answer"):
            return {"answer": state["answer"]}
        book = ctx.evidence_book if isinstance(ctx.evidence_book, EvidenceBook) else book_factory(ctx.task_id)
        trace = {**state.get("trace", {}), "budget_usage": ctx.budget.snapshot()}
        missing = [step for step in state["plan"] if step["status"] != "completed"]
        # 缺失说明先算好，随正文一起下发，流式正文与落库内容保持逐字一致。
        tail = ""
        if missing:
            tail = "\n部分步骤未完成，不能据此判断对应结论：" + "；".join(
                f"{step['tool']}：{step.get('error') or '未完成'}" for step in missing
            )
        await _emit(ctx, {"step_id": "synthesize", "node": "基于已核验证据组织回答"}, status="running")
        instructions = system_prompt + (f"\n业务方法：\n{ctx.skill_instructions}" if ctx.skill_instructions else "")
        if tail:
            instructions += "\n存在未完成步骤：只陈述已核验事实，不推测缺失部分。"
        answer = simple_answer(state, book)
        trace["grounding"] = "deterministic"
        emitted = False
        if answer is None:
            evidence_text = book.render()
            messages = [
                SystemMessage(content=instructions),
                HumanMessage(content=f"问题：{state['question']}\n\n{evidence_text}"),
            ]
            streamed = bool(ctx.stream_answer and ctx.emit is not None and model is not None)
            if model is None:
                answer, trace["grounding"] = evidence_text, "evidence"
            elif streamed:
                parts = []
                async for chunk in budgeted_stream(model, messages):
                    content = chunk.content if isinstance(chunk.content, str) else ""
                    if content:
                        parts.append(content)
                        await ctx.emit({"type": "content", "content": content})
                body = "".join(parts).strip()
                # 正文已逐片下发；出现证据外数值时用服务端确定性文本整体替换。
                grounded = numbers_grounded(body, book, state["question"])
                trace["grounding"] = "verified" if grounded else "fallback"
                answer = body if grounded else evidence_text
                emitted = True
                if not grounded:
                    await ctx.emit({"type": "content_replace", "content": answer})
            else:
                response = await budgeted_call(model, messages)
                body = (response.content if isinstance(response.content, str) else str(response.content)).strip()
                grounded = numbers_grounded(body, book, state["question"])
                trace["grounding"] = "verified" if grounded else "fallback"
                answer = body if grounded else evidence_text
        if tail:
            answer += tail
        if ctx.emit is not None:
            # 未流式输出时一次下发完整正文；流式时只补下发结尾的缺失说明。
            if not emitted:
                await ctx.emit({"type": "content", "content": answer})
            elif tail:
                await ctx.emit({"type": "content", "content": tail})
        await _emit(ctx, {"step_id": "synthesize", "node": "回答组织完成"}, status="completed")
        return {"answer": answer, "trace": trace}

    graph = StateGraph(PlannedState)
    graph.add_node("plan", plan_node)
    graph.add_node("execute", execute_node)
    graph.add_node("verify", verify_node)
    graph.add_node("repair", repair_node)
    graph.add_node("synthesize", synthesize_node)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", lambda state: END if not state.get("plan") else "execute")
    graph.add_conditional_edges("execute", lambda state: "execute" if state.get("trace", {}).get("cursor", 0) < len(state["plan"]) else "verify")
    graph.add_conditional_edges("verify", lambda state: "repair" if state.get("outcome") == "repair" else "synthesize")
    graph.add_edge("repair", "execute")
    graph.add_edge("synthesize", END)
    return graph.compile(checkpointer=checkpointer)


async def run_planned_agent(
    question: str,
    *,
    model=None,
    gateway=None,
    scope: dict | None = None,
    history: list[BaseMessage] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    thread_id: str | None = None,
    intent_router: IntentRouter | None = None,
    plan_provider=None,
    evidence_book_factory=None,
    required_tools: set[str] | None = None,
    system_prompt: str = PLANNED_SYSTEM_PROMPT,
) -> dict:
    """在工作流中执行一次有界计划请求；调用方负责设置 ``current_run``。"""
    ctx = _run()
    if not settings.AI_HARNESS_ENABLE:
        raise RuntimeError("AI_HARNESS_ENABLE 未开启，LangGraph Harness 不可用")
    workflow = build_planned_workflow(
        model,
        gateway,
        checkpointer=checkpointer,
        intent_router=intent_router,
        plan_provider=plan_provider,
        evidence_book_factory=evidence_book_factory,
        required_tools=required_tools,
        system_prompt=system_prompt,
    )
    config = {"configurable": {"thread_id": thread_id or ctx.task_id}, "recursion_limit": settings.AI_HARNESS_MAX_STEPS * 2}
    initial: PlannedState = {
        "question": question,
        "history": history or [],
        "scope": scope or {},
        "plan": [],
        "results": [],
        "repair_count": 0,
    }
    state = await workflow.ainvoke(initial, config)
    book = ctx.evidence_book if isinstance(ctx.evidence_book, EvidenceBook) else None
    return {
        "answer": state.get("answer", ""),
        "plan": state.get("plan", []),
        "evidence": book.dump() if book is not None else [],
        "verification": state.get("verification", []),
        "outcome": state.get("outcome", ""),
        "repair_count": state.get("repair_count", 0),
        "trace": state.get("trace", {}),
        "tool_results": ctx.tool_results,
        "budget": ctx.budget.snapshot(),
    }
