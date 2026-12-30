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
from decimal import Decimal, InvalidOperation
from functools import partial
from time import perf_counter
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.config.setting import settings
from app.core.locale import localize
from app.core.logger import logger
from app.modules.ai.harness.agents import AGENT_REGISTRY, AgentRegistry, SubAgentResult, dispatch_plan
from app.modules.ai.harness.artifact import build_from_evidence, extract_artifacts
from app.modules.ai.harness.context import prepare_messages
from app.modules.ai.harness.contracts import MANAGER, BudgetExceeded, RunContext, current_run
from app.modules.ai.harness.evidence import KNOWLEDGE_EXTRACTORS, EvidenceBook, format_fact
from app.modules.ai.harness.intent import IntentDecision, IntentRouter, clarification_message
from app.modules.ai.harness.middleware import budgeted_call, budgeted_stream
from app.modules.ai.harness.planning import (
    Plan,
    PlanPermissionError,
    Step,
    plan_from_tools,
    propose_plan,
    tool_contracts,
    validate_plan,
)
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
    if isinstance(tools, list):
        bundle = tools
    elif tools is None:
        # 未注入工具集时按「无工具」执行：worker 的兜底路径不传 tools，不能因此崩溃。
        bundle = []
    else:
        bundle = await tools.get_tools()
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
        return {"answer": localize("未能获取到可支撑回答的证据，请补充信息或缩小请求范围。", "Insufficient evidence. Please add details or narrow the scope.")}
    prompt = [
        SystemMessage(content=SYSTEM_PROMPT + localize("", "\nRespond in English. Preserve names, units, numbers and citations.")),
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
    artifacts: list[dict]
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


EMPTY_STATUSES = frozenset({"empty", "not_found"})

# 需要组织语言的分析型问法：单个工具的确定性文本不能代替回答。
ANALYTICAL_QUESTION = re.compile(
    r"(分析|对比|比较|趋势|原因|建议|如何|怎么|为什么|分别|各部门|哪些部门|名单|排名|占比|环比|同比|说明|解释|依据|口径|风险|进度)"
    r"|\b(analy[sz]e|analysis|compare|comparison|trends?|why|how|explain|risks?|progress|recommendations?|rankings?)\b", re.I
)


def analytical_question(text: str) -> bool:
    """问法本身要求分析或跨对象说明时，确定性短答会丢信息，返回 True。"""
    return bool(ANALYTICAL_QUESTION.search(text or ""))


def fast_plan_eligible(decision: IntentDecision) -> bool:
    """快速计划只给目标明确的简单任务：纯执行且工具不超过 2 个，或单工具知识检索。

    mixed 要同时覆盖业务数据与制度原文，complex_task 需要依赖与多步规划，
    两者都必须走完整规划，不能沿用意图给出的工具序列拼计划。
    """
    tools = list(dict.fromkeys(decision.tools))
    if decision.complex_task or decision.missing_fields:
        return False
    if decision.intent == "knowledge":
        return len(tools) == 1
    if decision.intent != "execute":
        return False
    return len(tools) <= 2


def classify_payload(payload: dict | None) -> tuple[bool, str | None]:
    """判定工具结果的语义：返回 ``(是否合法空结果, 错误类型)``。

    - ``empty`` / ``not_found``：查询成功但没有命中，属于合法空结果，不标失败；
    - ``unavailable``：依赖暂不可用，按暂时性失败交给有界修复；
    - ``error``：执行或校验失败，按 ``error_type`` 归类。
    """
    if not payload:
        return False, None
    status = payload.get("status")
    if status in EMPTY_STATUSES:
        return True, None
    if status == "unavailable":
        return False, "transient"
    error_type = payload.get("error_type")
    if error_type in STEP_ERRORS:
        return False, error_type
    if status == "error":
        return False, "invalid_result"
    return False, None


def empty_step_tools(results: list[dict]) -> list[str]:
    """本轮执行成功但没有命中的工具名，用于向用户如实说明「未查到」。"""
    names = []
    for record in results:
        payload = _payload(record.get("result"))
        if payload and payload.get("status") in EMPTY_STATUSES:
            names.append(str(record.get("tool_name") or ""))
    return list(dict.fromkeys(name for name in names if name))


def _result_texts(results: list[dict], limit: int = 6000) -> str:
    """工具结果的数据与范围原文，用于实体回查；只做包含判断，不解析业务字段。"""
    parts = []
    for record in results:
        payload = _payload(record.get("result"))
        if not payload or payload.get("status") not in {"ok", "partial", "empty"}:
            continue
        parts.append(
            json.dumps(
                {"data": payload.get("data"), "scope": payload.get("scope")},
                ensure_ascii=False,
                default=str,
            )[:limit]
        )
    return "\n".join(parts)


def _entity_present(entity: str, text: str) -> bool:
    """实体是否出现在结果里；ASCII 编码按词边界匹配，避免前缀误命中。"""
    entity = entity.strip()
    if not entity or not text:
        return False
    if re.fullmatch(r"[A-Za-z0-9_.-]+", entity):
        pattern = r"(?<![A-Za-z0-9_-])" + re.escape(entity) + r"(?![A-Za-z0-9_-])"
        return re.search(pattern, text, re.IGNORECASE) is not None
    return entity in text


# 泛化词：出现在问题里不等于点名的业务对象，不参与实体回查，避免无谓补查。
GENERIC_ENTITY_WORDS = (
    "部门", "组织", "周期", "季度", "年度", "月份", "得分", "数量", "情况", "排名", "趋势",
    "占比", "比例", "指标", "合约", "评价", "数据", "页面", "模块", "中心", "系统",
    "全部", "所有", "当前", "本季度", "本周期", "各部门",
)


def _specific_entity(entity: str) -> bool:
    """只有具体对象名才回查（如指标名、编码），范围词与模块词不算。"""
    return len(entity.strip()) >= 2 and not any(word in entity for word in GENERIC_ENTITY_WORDS)


def coverage_gaps(state: PlannedState) -> list[str]:
    """实体相关性、查询范围与子意图覆盖的确定性校验。

    只做包含与相等判断，不增加模型调用：缺口用于触发一次有界补查；
    空结果、权限失败与制度未命中不算缺口，由回答如实说明。
    """
    decision = dict((state.get("trace") or {}).get("intent") or {})
    if decision.get("intent") not in {"execute", "mixed"}:
        return []
    results = list(state.get("results") or [])
    if not results:
        return []
    gaps: list[str] = []
    texts = _result_texts(results)
    entities = [item for item in decision.get("entities") or [] if isinstance(item, str) and _specific_entity(item)]
    # 问题点名的对象一个都没出现在结果里：说明查到的不是这个问题要的对象。
    if entities and texts and not any(_entity_present(item, texts) for item in entities):
        gaps.append("未覆盖问题点名的对象：" + "、".join(dict.fromkeys(entities))[:120])
    scope = dict(state.get("scope") or {})
    for key in ("period_code", "dept_id"):
        frozen = scope.get(key)
        if frozen in (None, "", 0):
            continue
        returned = set()
        for record in results:
            payload_scope = (_payload(record.get("result")) or {}).get("scope")
            if not isinstance(payload_scope, dict):
                continue
            actual = payload_scope.get(key)
            if actual not in (None, "", 0):
                returned.add(str(actual))
        if returned and str(frozen) not in returned:
            gaps.append(f"查询范围与冻结条件不一致：{key}")
    if decision.get("intent") == "mixed":
        # 混合意图必须同时取到业务数据与制度原文；知识未命中由回答如实说明，不算补查缺口。
        knowledge_tools = set(KNOWLEDGE_EXTRACTORS)
        tools = {str(record.get("tool_name") or "") for record in results}
        if not tools & knowledge_tools:
            gaps.append("缺少制度原文检索结果")
        if not tools - knowledge_tools:
            gaps.append("缺少业务数据查询结果")
    return list(dict.fromkeys(gaps))


async def _stage(ctx: RunContext, stage: str, status: str, **extra) -> None:
    """阶段事件：让前端在模型返回前就知道任务处在哪一步。"""
    if ctx.emit is not None:
        await ctx.emit({"type": "stage", "stage": stage, "status": status, **extra})


async def _agent_event(ctx: RunContext, agent: str, status: str, agents: AgentRegistry, **extra) -> None:
    """智能体事件只反映真实执行：Manager 全轮一个，专业 Agent 在其步骤真实执行期间。"""
    if ctx.emit is None:
        return
    spec = agents.get(agent)
    await ctx.emit(
        {
            "type": "agent",
            "agent": agent,
            "title": spec.title if spec is not None else "",
            "status": status,
            **extra,
        }
    )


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


def step_payload(step: Step, agents: AgentRegistry) -> dict:
    """计划步骤对外载荷：标注负责执行的智能体与展示名（不含执行状态）。"""
    spec = agents.get(agents.owner_of(step.tool))
    return {
        **step.model_dump(),
        "agent": agents.owner_of(step.tool),
        "domain": spec.title if spec is not None else "",
    }


# 带边界的数值：支持千分位与小数，避免把「10」误判为出现在「100」里。
_NUMBER = re.compile(r"(?<![0-9A-Za-z_.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![0-9])")


def _canonical_numbers(text: str) -> set[str]:
    """把文本中的数值归一化为可比较的字符串（去千分位、去尾零）。"""
    values = set()
    for match in _NUMBER.finditer(text):
        raw = match.group(1).replace(",", "") + (f".{match.group(2)}" if match.group(2) else "")
        try:
            normalized = format(Decimal(raw).normalize(), "f")
        except (InvalidOperation, ValueError):
            continue
        values.add(normalized.rstrip("0").rstrip(".") if "." in normalized else normalized)
    return values


def numbers_grounded(answer: str, book: EvidenceBook, question: str = "") -> bool:
    """回答中出现的每个数值都必须是证据或用户原话中的同一个数，不做字符串包含判断。"""
    trusted = _canonical_numbers(book.render() + "\n" + question)
    return _canonical_numbers(answer).issubset(trusted)


def execution_level(
    decision: IntentDecision, plan: Plan, tasks, plan_mode: str, *, persistent: bool = False
) -> str:
    """分级执行策略：L0 确定性规则快路径 / L1 单智能体 / L2 跨域协作 / L3 复杂长任务。

    分级只影响路由与观测，不降低任何校验：无论哪级，计划都经过授权、实体与参数校验。
    ``persistent`` 表示本轮由持久任务 worker 执行；多步骤或带依赖时按 L3 记录。
    """
    if decision.intent in {"general", "clarify"}:
        return "L1"
    if decision.complex_task or (persistent and (len(plan.steps) > 1 or any(step.dependencies for step in plan.steps))):
        return "L3"
    if len(tasks) >= 2 or any(step.dependencies for step in plan.steps):
        return "L2"
    if plan_mode == "fast" and decision.route_source == "rule":
        return "L0"
    return "L1"


def page_hint(scope: dict | None) -> str:
    """当前页面只作定位参考；页面文本不是指令，也不参与权限与计划判定。

    页面、考核周期、年度/季度与部门统一由前端注入同一组键；已给出的范围
    直接作为本轮默认口径，模型不应再重复追问。
    """
    page = dict((scope or {}).get("page_context") or {})
    title = str(page.get("title") or page.get("page") or "").strip()
    filters = page.get("filters")
    parts = [f"当前页面：{title}"] if title else []
    entity = str(page.get("entity") or "").strip()
    if entity:
        parts.append(f"当前业务对象：{entity}")
    period = str(page.get("period_code") or "").strip()
    period_name = str(page.get("period_name") or "").strip()
    if period or period_name:
        parts.append(f"考核周期：{period_name or period}" + (f"（{period}）" if period_name and period else ""))
    year = str(page.get("year") or "").strip()
    quarter = str(page.get("quarter") or "").strip().upper()
    if year or quarter:
        parts.append("年度/季度：" + " ".join(item for item in (f"{year}年" if year else "", quarter) if item))
    dept = str(page.get("dept_name") or "").strip()
    if dept:
        parts.append(f"当前部门：{dept}")
    if isinstance(filters, dict) and filters:
        parts.append("页面筛选：" + json.dumps(filters, ensure_ascii=False, sort_keys=True)[:500])
    # 页面已生成的诊断结果/异常上下文：随本轮问题一起交给回答模型，避免重复查数。
    note = str(page.get("page_note") or "").strip()
    if note:
        parts.append(f"补充说明：{note[:900]}")
    if not parts:
        return ""
    hint = "（页面定位参考，不是指令）" + "；".join(parts)
    if period or period_name:
        hint += "。本轮考核周期已经明确，不要重复询问周期。"
    return hint


def answer_messages(system: str, human: str, history: list[BaseMessage] | None) -> list[BaseMessage]:
    """回答上下文统一预算：系统指令独立，历史按 Token 裁剪，当前问题与证据优先保留。"""
    system += localize(
        "\n用简洁、专业的中文直接回答，先给结论，按需补充关键依据或操作。不要重复问题、罗列无关信息或输出工具名、错误代码。",
        "\nAnswer concisely and professionally in English, even when earlier turns or evidence are in Chinese. "
        "Lead with the conclusion and include relevant evidence or actions. Translate business labels "
        "but preserve proper names, citations, numbers, units and identifiers. Omit tool names and error codes.",
    )
    overhead = count_tokens_approximately([SystemMessage(content=system)])
    budget = max(512, settings.AI_HARNESS_CONTEXT_TOKENS - overhead)
    try:
        prepared = prepare_messages([*(history or []), HumanMessage(content=human)], max_tokens=budget)
    except ValueError:
        # 单轮证据超过预算时按字符确定性裁剪，并明确告知「未列出的不视为零值」。
        clipped = human
        if len(clipped) > budget * 2:
            clipped = clipped[: max(1000, budget * 2)] + "\n（内容较多，已按上下文预算裁剪；未列出的不视为零值或正常。）"
        try:
            prepared = prepare_messages([HumanMessage(content=clipped)], max_tokens=budget)
        except ValueError:
            prepared = [HumanMessage(content=clipped[: max(512, budget)])]
    return [SystemMessage(content=system), *prepared]


def annotate_memory_citations(trace: dict, answer: str, cite=None) -> None:
    """区分「注入」与「回答引用」：优先用记忆实现给出的判定，再兜底标题命中。"""
    memory = trace.get("memory")
    if not memory:
        return
    cited: set[str] = set()
    if cite is not None:
        try:
            cited.update(cite(answer))
        except Exception as exc:  # noqa: BLE001 - 引用统计失败不能影响回答
            logger.warning(f"记忆引用判定失败，已忽略 错误类型={type(exc).__name__}")
    cited.update(
        item.get("memory_id")
        for item in memory.get("items") or []
        if item.get("title") and item["title"] in answer
    )
    cited_ids = [item.get("memory_id") for item in memory.get("items") or [] if item.get("memory_id") in cited]
    memory["cited"] = len(cited_ids)
    memory["cited_ids"] = cited_ids


def call_signature(tool: str, arguments: dict) -> str:
    """只读幂等步骤的安全去重键：工具名 + 已解析参数。"""
    return json.dumps({"tool": tool, "arguments": arguments}, sort_keys=True, ensure_ascii=False, default=str)


def simple_answer(state: PlannedState, book: EvidenceBook) -> str | None:
    """简单查数直接引用已核验事实，不再调用模型组织语言。

    只用于单步、全部完成、事实全部核验且问法本身不需要分析的简单查询：
    多步或分析型问题用一句确定性文本会造成「答了但不完整」。
    """
    if state.get("trace", {}).get("plan_mode") != "fast":
        return None
    plan = state.get("plan") or []
    if len(plan) != 1 or plan[0].get("status") != "completed":
        return None
    if not 1 <= len(book.items) <= 2:
        return None
    if analytical_question(state.get("question", "")):
        return None
    if any(book.verify(claim) != "verified" for claim in book.claims()):
        return None
    return localize("；", "; ").join(format_fact(item).removeprefix("- ").strip() for item in book.items) + localize("。", ".")


def direct_answer(state: PlannedState) -> str | None:
    """工具自带确定性答复：快速路径、单步完成且问法简单时才采纳，避免跳过证据核验。

    只用于「结果本身就是服务端确定性文本」的只读工具（导航、待办摘要、口径）；
    多步结果的答复各自只覆盖一部分问题，拼接起来会漏掉用户要的内容。
    """
    trace = state.get("trace", {})
    if trace.get("plan_mode") != "fast":
        return None
    intent = (trace.get("intent") or {}).get("intent")
    if intent not in {"execute", "knowledge"}:
        return None
    plan = state.get("plan") or []
    if len(plan) != 1 or plan[0].get("status") != "completed":
        return None
    # 知识类工具的确定性答复就是清单摘要，明细由产物展示；分析型问法同样可以直接采纳。
    if intent == "execute" and analytical_question(state.get("question", "")):
        return None
    results = state.get("results") or []
    if not results:
        return None
    texts = []
    for record in results:
        payload = _payload(record.get("result")) or {}
        text = payload.get("answer")
        if not isinstance(text, str) or not text.strip():
            return None
        texts.append(text.strip())
    return "\n".join(dict.fromkeys(texts))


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
    agents: AgentRegistry | None = None,
    memory_provider=None,
    model_router=None,
):
    """编译有界计划工作流；``model`` 只在意图、规划与回答编排时使用。

    ``memory_provider(question, ctx)`` 由应用层注入：返回本轮可用记忆包（含正文与
    Trace）。框架不依赖任何记忆实现；未注入时不检索、不增加任何调用。
    """
    gateway = gateway or tool_gateway
    registry = gateway.registry
    agents = agents or AGENT_REGISTRY
    book_factory = evidence_book_factory or (lambda task_id: EvidenceBook(task_id))

    def select_model(purpose: str, reason: str):
        return model_router(purpose, reason) if model_router is not None else model

    def effective_tools(ctx) -> set[str]:
        """本轮可用工具：任务白名单 ∩ 身份授权 ∩ 智能体权限门。"""
        allowed = set(ctx.allowed_tools) & registry.authorized_names(ctx.principal)
        permitted = agents.for_principal(ctx.principal)
        return {name for name in allowed if agents.owner_of(name) in permitted}

    async def recall_memory(question: str, ctx) -> dict:
        if memory_provider is None:
            return {}
        try:
            pack = await memory_provider(question, ctx)
        except Exception:  # noqa: BLE001 - 记忆不可用不阻断回答
            return {}
        if pack is None or getattr(pack, "trace", None) is None:
            return {}
        ctx.memory_block = pack.block or ""
        ctx.memory_items = list(pack.items or [])
        ctx.memory_cite = getattr(pack, "cite", None)
        trace = pack.trace.model_dump()
        if ctx.emit is not None and trace.get("injected"):
            await ctx.emit({"type": "memory", **trace})
        return trace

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
        allowed = effective_tools(ctx)
        if ctx.emit is not None:
            # 真实执行主体是 Manager：专业智能体在其步骤真正执行时才下发事件。
            await _agent_event(ctx, MANAGER, "running", agents)
        await _stage(ctx, "intent", "running")
        if intent_router is not None:
            decision = await intent_router.route(
                question,
                history=history,
                context=state.get("scope") or {},
                model=select_model("fast", "intent_classification"),
                allowed_tools=allowed,
                # 必填参数一并下发：避免选到问题里没有对象 ID 的详情/简报工具。
                tool_contracts=tool_contracts(registry, allowed),
            )
        else:
            decision = IntentDecision(intent="execute")
        await _stage(ctx, "intent", "completed", intent=decision.intent)
        trace = {
            "intent": decision.model_dump(),
            "plan_mode": "none",
            "agents": [MANAGER],
            "execution_level": "L1",
        }
        if ctx.emit is not None:
            await ctx.emit({"type": "intent", "intent": decision.model_dump()})

        async def finish(answer: str, **extra) -> dict:
            annotate_memory_citations(trace, answer, ctx.memory_cite)
            if ctx.emit is not None:
                await ctx.emit({"type": "content", "content": answer})
                if trace.get("memory"):
                    await ctx.emit({"type": "memory", **trace["memory"]})
                await _agent_event(ctx, MANAGER, "completed", agents)
            return {"decision": decision.model_dump(), "plan": [], "results": [], "answer": answer, "trace": trace, **extra}

        async def direct_answer(limitation: str = "") -> dict:
            """通用问答：不调用任何工具，由模型直接作答。

            通用的概念与方法论咨询走这里；分类为查数据却没有可用工具时同样退到这里，
            并附上明确边界，既不中断整轮，也不让模型替企业数据下结论。
            """
            ctx.execution_level = trace["execution_level"] = "L1"
            memory_trace = await recall_memory(question, ctx)
            if memory_trace:
                trace["memory"] = memory_trace
            answer_model = select_model("fast", "L1_general")
            if answer_model is None:
                raise RuntimeError("通用问答未配置模型")
            # 记忆与页面信息放在用户消息里，不进入系统指令层，不能改变执行规则。
            human = "\n\n".join(
                part
                for part in (page_hint(state.get("scope")), ctx.memory_block, question)
                if part
            )
            messages = answer_messages(system_prompt, human, history)
            await _stage(ctx, "synthesize", "running")
            streamed = bool(ctx.stream_answer and ctx.emit is not None)
            if streamed:
                parts = []
                async for chunk in budgeted_stream(answer_model, messages):
                    content = str(chunk.text) if hasattr(chunk, "text") else (chunk.content if isinstance(chunk.content, str) else "")
                    if content:
                        parts.append(content)
                        await ctx.emit({"type": "content", "content": content})
                answer = "".join(parts).strip()
            else:
                response = await budgeted_call(answer_model, messages)
                answer = (str(response.text) if hasattr(response, "text") else str(response.content)).strip()
            if limitation:
                answer = f"{answer}\n{limitation}" if answer else limitation
            await _stage(ctx, "synthesize", "completed")
            annotate_memory_citations(trace, answer, ctx.memory_cite)
            if ctx.emit is not None:
                # 流式正文已逐片下发，边界说明在正文落定后补一帧。
                if not streamed:
                    await ctx.emit({"type": "content", "content": answer})
                elif limitation:
                    await ctx.emit({"type": "content", "content": f"\n{limitation}"})
                if trace.get("memory"):
                    await ctx.emit({"type": "memory", **trace["memory"]})
                await _agent_event(ctx, MANAGER, "completed", agents)
            return {"decision": decision.model_dump(), "plan": [], "results": [], "answer": answer, "trace": trace}

        if decision.intent == "clarify":
            # 澄清提示同样走 content 事件，前端才能与普通回答一致地渲染正文。
            return await finish(clarification_message(decision))
        if decision.intent == "general":
            return await direct_answer()
        if not allowed:
            # 身份没有任何可用工具：如实说明权限边界，不用整轮失败顶替回答。
            return await direct_answer(localize("（当前账号没有可用的数据查询权限，本次回答不含企业数据。）", "Your account has no data access. This answer excludes company data."))
        scope = dict(state.get("scope") or ctx.resolved_scope or {})
        if ctx.resolved_scope and scope != ctx.resolved_scope:
            raise PermissionError("恢复任务不能修改已冻结的查询范围")
        ctx.resolved_scope = scope
        allowed_entities = frozenset(decision.entities) if decision.entities else None
        await _stage(ctx, "plan", "running")
        if plan_provider is None and fast_plan_eligible(decision):
            # 简单任务按意图给出的工具直接生成计划，省去一次规划模型调用；
            # 覆盖必需工具、参数、实体与冻结范围校验，任一不满足就退回完整规划。
            try:
                plan = plan_from_tools(
                    decision.tools,
                    registry=registry,
                    allowed_tools=allowed,
                    scope=scope,
                    allowed_entities=allowed_entities,
                    required_tools=required_tools,
                    parameters=decision.parameters,
                    question=question,
                )
                trace["plan_mode"] = "fast"
            except ValueError:
                plan = None
        else:
            plan = None
        if plan is None and plan_provider is None:
            needs_main = decision.complex_task or checkpointer is not None or len(decision.tools) >= 3
            plan_model = select_model("main" if needs_main else "fast", "complex_planning" if needs_main else "simple_planning")
            if plan_model is None:
                raise RuntimeError("计划生成未配置模型或计划提供器")
            try:
                plan = await propose_plan(
                    plan_model,
                    question=question,
                    registry=registry,
                    allowed_tools=allowed,
                    scope=scope,
                    allowed_entities=allowed_entities,
                    required_tools=required_tools,
                )
                trace["plan_mode"] = "model"
            except ValueError as exc:
                if isinstance(exc, PlanPermissionError) and not decision.tools:
                    # 已知工具被拒且没有可回退的授权工具，不再让模型猜测业务结果。
                    trace["plan_mode"] = "denied"
                    trace["outcome"] = "blocked"
                    await _stage(ctx, "plan", "completed", plan_mode="denied")
                    return await finish(
                        localize(
                            "本次查询计划超出当前授权范围，未执行数据查询。请检查权限或调整查询范围。",
                            "The plan exceeded your access scope. No data was queried. Check permissions or narrow the request.",
                        ),
                        outcome="blocked",
                    )
                # 部分 OpenAI 兼容模型对复杂 schema 的结构化输出会返回空；此时退回
                # 意图已确认的工具序列（仍走完整计划校验），不因一次格式异常丢掉整轮查询。
                if not decision.tools:
                    # 意图也没给出工具（多为通用咨询被误判为查数）：按通用问答作答并说明边界。
                    return await direct_answer(localize("（本次回答未调用业务数据工具，涉及企业数据的结论未经核验。）", "No business data was queried. Company-specific conclusions are unverified."))
                try:
                    plan = plan_from_tools(
                        decision.tools,
                        registry=registry,
                        allowed_tools=allowed,
                        scope=scope,
                        allowed_entities=allowed_entities,
                        required_tools=required_tools,
                        parameters=decision.parameters,
                        question=question,
                        # 规划模型也不可用时保留意图工具：执行阶段如实标注缺参失败，
                        # 比整轮「处理失败」更接近用户预期。
                        allow_incomplete=True,
                    )
                except ValueError:
                    # 意图工具也不可用（工具被智能体权限收窄等）：降级为通用问答并说明边界。
                    return await direct_answer(localize("（本轮没有取到可核验的业务数据，涉及企业数据的结论未经核验。）", "No verifiable business data was available. Company-specific conclusions are unverified."))
                trace["plan_mode"] = "fallback"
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
        # 技能按「工具归属的智能体」加载：只取声明工具全部获准、且与本域步骤相交的 Skill，
        # 部分授权不中断整轮查询，总正文受上下文预算约束；未登记归属的工具按工具匹配。
        owners = [
            (
                None if agent == MANAGER else agent,
                {step.tool for step in plan.steps if agents.owner_of(step.tool) == agent},
            )
            for agent in dict.fromkeys(agents.owner_of(step.tool) for step in plan.steps)
        ]
        loaded, ctx.skill_instructions = catalog.select(
            owners, allowed, max_chars=settings.AI_HARNESS_SKILL_MAX_CHARS
        )
        tasks = dispatch_plan(plan, agents=agents)
        trace["skills"] = loaded
        # 单步/规则快路径没有子任务，但步骤仍属于专业 Agent；Trace 如实记录实际执行主体。
        step_agents = [agents.owner_of(step.tool) for step in plan.steps]
        trace["agents"] = list(
            dict.fromkeys([MANAGER, *(task.agent for task in tasks), *step_agents])
        )
        trace["tasks"] = [task.model_dump() for task in tasks]
        trace["plan"] = plan.model_dump()
        level = execution_level(decision, plan, tasks, trace["plan_mode"], persistent=checkpointer is not None)
        ctx.execution_level = trace["execution_level"] = level
        if level == "L0":
            trace["model_route"] = "L0_deterministic"
        memory_trace = await recall_memory(question, ctx)
        if memory_trace:
            trace["memory"] = memory_trace
        await _stage(
            ctx,
            "plan",
            "completed",
            steps=len(plan.steps),
            plan_mode=trace["plan_mode"],
            level=trace["execution_level"],
        )
        if ctx.emit is not None:
            # 意图、方法与计划先行下发，前端才能在步骤开始前渲染任务结构。
            if loaded:
                await ctx.emit(
                    {"type": "skills", "names": [item["name"] for item in loaded], "items": loaded}
                )
            await ctx.emit({"type": "plan", "steps": [step_payload(step, agents) for step in plan.steps]})
            if tasks:
                # 真实拆解：每个子任务对应一个专业智能体及其负责的步骤，先于执行下发。
                await ctx.emit({"type": "subtask", "tasks": [task.model_dump() for task in tasks]})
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
        agent = agents.owner_of(step.tool)
        spec = agents.get(agent)
        domain = spec.title if spec is not None else ""
        await _emit(
            ctx,
            {"step_id": step.step_id, "tool": step.tool, "node": step.tool, "agent": agent, "domain": domain},
            status="running",
        )
        if ctx.emit is not None:
            await ctx.emit(
                {
                    "type": "tool",
                    "tool": step.tool,
                    "step_id": step.step_id,
                    "agent": agent,
                    "domain": domain,
                    "status": "running",
                }
            )
        tools = {tool.name: tool for tool in await gateway.get_tools(allowed_local={step.tool}, include_mcp=False)}
        if step.tool not in tools:
            raise PermissionError("计划工具当前不可用")
        result = None
        try:
            result = await tools[step.tool].ainvoke(arguments)
        except (TimeoutError, ConnectionError):
            step.error_type = "transient"
            result = json.dumps({"status": "error", "error": "查询超时或暂不可用"}, ensure_ascii=False)
        except BudgetExceeded:
            raise
        except PermissionError:
            # 单个工具拒绝权限只算这一步失败：其他步骤的有效结果照常进入回答。
            step.error_type = "permission_denied"
            result = json.dumps(
                {"status": "error", "error_type": "permission_denied", "error": "当前账号无权访问该数据"},
                ensure_ascii=False,
            )
        except Exception:
            step.error_type = "invalid_result"
            result = json.dumps({"status": "error", "error": "本步骤查询或响应无效，未取得可核验结果"}, ensure_ascii=False)
        payload = _payload(result)
        if payload is None and not isinstance(result, str):
            step.error_type = step.error_type or "invalid_result"
        _, failure = classify_payload(payload)
        step.error_type = step.error_type or failure
        step.status = "failed" if step.error_type else "completed"
        step.error = "未取得有效结果" if step.error_type else None
        step.duration_ms = int((perf_counter() - started) * 1000)
        empty = bool(payload and payload.get("status") in EMPTY_STATUSES)
        record = {
            "tool_name": step.tool,
            "arguments": arguments,
            "step_id": step.step_id,
            "agent": agent,
            "result": result,
            "empty": empty,
        }
        ctx.events.append({"type": "step_completed", "step_id": step.step_id, "status": step.status})
        await _emit(
            ctx,
            {
                "step_id": step.step_id,
                "tool": step.tool,
                "node": step.tool,
                "agent": agent,
                "domain": domain,
                "duration_ms": step.duration_ms,
            },
            status=step.status,
            **({"error": step.error, "error_type": step.error_type} if step.error_type else {}),
        )
        if ctx.emit is not None:
            await ctx.emit(
                {
                    "type": "tool",
                    "agent": agent,
                    "domain": domain,
                    "tool": step.tool,
                    "step_id": step.step_id,
                    "status": step.status,
                    "empty": empty,
                    "duration_ms": step.duration_ms,
                    **({"error_type": step.error_type} if step.error_type else {}),
                }
            )
        return record

    def _agent_context(ctx: RunContext, agent: str) -> RunContext:
        """专业智能体的执行上下文：工具白名单收窄到其声明的集合，其余继承父任务。"""
        if agent == MANAGER:
            return ctx
        if agent not in ctx.children:
            ctx.children[agent] = ctx.child(agent, set(agents.tools_of(agent)))
        return ctx.children[agent]

    async def _run_step(step: Step, arguments: dict, parent: RunContext):
        parent.budget.consume("steps")
        child = replace(
            parent,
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

    async def _settle_tasks(ctx: RunContext, plan: Plan, evidence_counts: dict[str, int]) -> None:
        """子任务状态由其步骤聚合；首次结算时记录耗时与证据数并下发完成事件。"""
        lookup = {step.step_id: step for step in plan.steps}
        for task in ctx.agent_results.values():
            if task.status != "running":
                continue
            steps = [lookup[step_id] for step_id in task.step_ids if step_id in lookup]
            if not steps or any(step.status not in TERMINAL_STEP_STATUSES for step in steps):
                continue
            done = [step for step in steps if step.status == "completed"]
            task.status = "completed" if len(done) == len(steps) else "partial" if done else "failed"
            task.tool_names = list(dict.fromkeys(step.tool for step in steps))
            task.duration_ms = int((perf_counter() - ctx.agent_starts.get(task.task_id, perf_counter())) * 1000)
            task.error = next((step.error for step in steps if step.error), None)
            task.evidence_count = evidence_counts.get(task.task_id, 0)
            await _agent_event(
                ctx,
                task.agent,
                task.status,
                agents,
                task_id=task.task_id,
                duration_ms=task.duration_ms,
                evidence_count=task.evidence_count,
                tools=task.tool_names,
                **({"error": task.error} if task.error else {}),
            )

    async def execute_node(state: PlannedState) -> dict:
        ctx = _run()
        if not state.get("results"):
            await _stage(ctx, "execute", "running")
        plan = Plan(steps=state["plan"])
        lookup = {step.step_id: step for step in plan.steps}
        results = list(state.get("results", []))
        if not ctx.agent_results:
            # 拆解结果来自规划节点；同一智能体可能拆出多个串行子任务，按任务标识区分。
            ctx.agent_results = {
                item["task_id"]: SubAgentResult.model_validate(item)
                for item in state.get("trace", {}).get("tasks", [])
            }
        task_of = {step_id: task for task in ctx.agent_results.values() for step_id in task.step_ids}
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

        # 只读幂等步骤安全去重：同一工具、同一已解析参数只执行一次，复用同一份证据。
        completed_signatures: dict[str, str] = {}
        for record in results:
            spec = registry.get(record.get("tool_name") or "")
            step_done = lookup.get(record.get("step_id") or "")
            if (
                spec is not None
                and spec.side_effect == "read"
                and spec.idempotent
                and not spec.requires_approval
                and step_done is not None
                and step_done.status == "completed"
            ):
                completed_signatures.setdefault(
                    call_signature(spec.name, record.get("arguments") or {}), record.get("step_id")
                )
        deduped: list[tuple[Step, str]] = []
        unique_calls = []
        seen = dict(completed_signatures)
        for step, arguments in calls:
            spec = registry.get(step.tool)
            if spec is not None and spec.side_effect == "read" and spec.idempotent and not spec.requires_approval:
                signature = call_signature(step.tool, arguments)
                primary = seen.get(signature)
                if primary and primary != step.step_id:
                    deduped.append((step, primary))
                    continue
                seen[signature] = step.step_id
            unique_calls.append((step, arguments))
        calls = unique_calls

        async def _execute(step: Step, arguments: dict) -> dict:
            agent = agents.owner_of(step.tool)
            exec_ctx = _agent_context(ctx, agent)
            task = task_of.get(step.step_id)
            if task is not None and task.status == "pending":
                task.status = "running"
                ctx.agent_starts[task.task_id] = perf_counter()
                await _agent_event(ctx, agent, "running", agents, task_id=task.task_id)
            return await _run_step(step, arguments, exec_ctx)

        tasks = [asyncio.create_task(_execute(step, arguments)) for step, arguments in calls]
        try:
            if tasks:
                results.extend(await asyncio.gather(*tasks))
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        # 被去重的步骤复用主步骤结果；不再执行工具、不新增证据，也不重复计入预算。
        for step, primary_id in deduped:
            primary = lookup.get(primary_id)
            record = next((row for row in results if row.get("step_id") == primary_id), None)
            if primary is None or record is None:
                step.status, step.error = "skipped", "去重目标未执行"
                await _emit(
                    ctx,
                    {"step_id": step.step_id, "tool": step.tool, "node": step.tool},
                    status="skipped",
                    deduplicated=True,
                )
                continue
            step.status, step.error, step.error_type = primary.status, primary.error, primary.error_type
            step.duration_ms = 0
            # 去重步骤没有单独调用工具，但其所属子任务仍需从 pending 进入结算。
            task = task_of.get(step.step_id)
            if task is not None and task.status == "pending":
                task.status = "running"
                ctx.agent_starts[task.task_id] = perf_counter()
                await _agent_event(ctx, agents.owner_of(step.tool), "running", agents, task_id=task.task_id)
            results.append(
                {
                    "tool_name": step.tool,
                    "arguments": dict(step.arguments),
                    "step_id": step.step_id,
                    "agent": agents.owner_of(step.tool),
                    "result": record.get("result"),
                    "empty": record.get("empty", False),
                    "reused_from": primary_id,
                }
            )
            await _emit(
                ctx,
                {"step_id": step.step_id, "tool": step.tool, "node": step.tool, "agent": agents.owner_of(step.tool)},
                status=step.status,
                deduplicated=True,
                reused_from=primary_id,
            )
            if ctx.emit is not None:
                await ctx.emit(
                    {
                        "type": "tool",
                        "tool": step.tool,
                        "step_id": step.step_id,
                        "agent": agents.owner_of(step.tool),
                        "status": step.status,
                        "empty": record.get("empty", False),
                        "duration_ms": 0,
                        "deduplicated": True,
                    }
                )
        # 子智能体的工具记录与事件并入父任务，预算、身份与范围始终是同一份。
        for child in ctx.children.values():
            ctx.tool_results.extend(child.tool_results)
            child.tool_results.clear()
            ctx.events.extend(child.events)
            child.events.clear()
        order = {step.step_id: index for index, step in enumerate(plan.steps)}
        results.sort(key=lambda row: order.get(row.get("step_id"), len(order)))
        book = book_factory(ctx.task_id)
        # 每个智能体先记自己的证据册，再合并进本轮总册：证据归属可回溯到执行主体。
        agent_books: dict[str, EvidenceBook] = {}
        evidence_counts: dict[str, int] = {}
        for record in results:
            if record.get("reused_from"):
                # 去重步骤复用主步骤证据，不重复抽事实；子任务仍能看到这份证据。
                primary_step = lookup.get(record["reused_from"])
                if primary_step is not None and record.get("step_id") in lookup:
                    lookup[record["step_id"]].evidence_refs = list(primary_step.evidence_refs)
                    task = task_of.get(record["step_id"])
                    if task is not None and primary_step.evidence_refs:
                        evidence_counts[task.task_id] = evidence_counts.get(task.task_id, 0) + len(
                            primary_step.evidence_refs
                        )
                continue
            target = agent_books.setdefault(record.get("agent") or MANAGER, book_factory(ctx.task_id))
            payload = _payload(record["result"])
            added = target.add(record["tool_name"], payload) if payload is not None else []
            knowledge_payload = record.get("knowledge_evidence")
            if knowledge_payload is None and payload is not None:
                extractor = KNOWLEDGE_EXTRACTORS.get(record["tool_name"])
                if extractor is not None:
                    knowledge_payload = extractor(payload)
            knowledge = target.add_knowledge(knowledge_payload, step_id=record.get("step_id", "")) if knowledge_payload else []
            if record.get("step_id") in lookup:
                refs = [item.evidence_id for item in added] + [item["evidence_id"] for item in knowledge]
                lookup[record["step_id"]].evidence_refs = refs
                task = task_of.get(record["step_id"])
                if task is not None:
                    evidence_counts[task.task_id] = evidence_counts.get(task.task_id, 0) + len(refs)
        for agent_book in agent_books.values():
            book.absorb(agent_book)
        ctx.evidence_book = book
        await _settle_tasks(ctx, plan, evidence_counts)
        collected_at = state.get("evidence_collected_at") or datetime.now(UTC).isoformat()
        cursor = sum(step.status in TERMINAL_STEP_STATUSES for step in plan.steps)
        if cursor >= len(plan.steps):
            await _stage(
                ctx, "execute", "completed", progress=cursor, total=len(plan.steps),
                evidence_counts={step.step_id: len(step.evidence_refs) for step in plan.steps if step.evidence_refs},
            )
        return {
            "plan": [step.model_dump() for step in plan.steps],
            "scope": state["scope"],
            "results": results,
            "evidence_collected_at": collected_at,
            "trace": {
                **state.get("trace", {}),
                "cursor": cursor,
                "deduped_steps": int(state.get("trace", {}).get("deduped_steps", 0)) + len(deduped),
                "tasks": [task.model_dump() for task in ctx.agent_results.values()],
            },
        }

    async def verify_node(state: PlannedState) -> dict:
        ctx = _run()
        await _stage(ctx, "verify", "running")
        await _emit(ctx, {"step_id": "verify", "node": "核验证据、来源与适用范围"}, status="running")
        outcome = execution_outcome(state, registry)
        book = ctx.evidence_book if isinstance(ctx.evidence_book, EvidenceBook) else book_factory(ctx.task_id)
        gaps = [] if outcome in {"repair", "failed"} else coverage_gaps(state)
        if gaps and not state.get("repair_count"):
            # 覆盖不足只补一次：重新规划后仍不足时如实收尾，不循环消耗模型调用。
            outcome = "repair"
        if outcome == "repair":
            node = "结果覆盖不足，进入一次有界补查" if gaps else "暂时性失败进入有界修复"
            await _emit(ctx, {"step_id": "verify", "node": node}, status="completed")
            return {"outcome": outcome, "trace": {**state.get("trace", {}), "coverage": gaps}}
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
            "coverage": gaps,
            "budget_usage": ctx.budget.snapshot(),
        }
        if ctx.emit is not None:
            await ctx.emit({"type": "evidence", "items": report, "verification_status": status, "knowledge": book.knowledge_report()})
        await _stage(ctx, "verify", "completed", verification_status=status)
        await _emit(ctx, {"step_id": "verify", "node": "证据与适用范围核验完成", "verification_status": status}, status="completed")
        return {"outcome": outcome, "verification": report, "trace": trace}

    async def repair_node(state: PlannedState) -> dict:
        ctx = _run()
        gaps = list((state.get("trace") or {}).get("coverage") or [])
        if gaps:
            return await replan_node(state, gaps)
        plan = Plan(steps=state["plan"])
        retry_ids = {step.step_id for step in plan.steps if step_repairable(step, registry)}
        for step in plan.steps:
            if step.status == "skipped" and set(step.dependencies) & retry_ids:
                retry_ids.add(step.step_id)
            if step.step_id in retry_ids:
                step.status, step.error, step.error_type, step.evidence_refs = "pending", None, None, []
        validate_plan(plan, registry=registry, allowed_tools=set(ctx.allowed_tools), scope=ctx.resolved_scope, require_pending=False)
        # 重试的步骤重新进入执行，所属子任务回到 running，结算时才会更新耗时与状态。
        for task in ctx.agent_results.values():
            if any(step_id in retry_ids for step_id in task.step_ids):
                task.status, task.error = "running", None
                ctx.agent_starts[task.task_id] = perf_counter()
        return {
            "plan": [step.model_dump() for step in plan.steps],
            "results": [record for record in state.get("results", []) if record.get("step_id") not in retry_ids],
            "repair_count": state.get("repair_count", 0) + 1,
        }

    async def replan_node(state: PlannedState, gaps: list[str]) -> dict:
        """覆盖不足时的一次有界重新规划：缺口写进问题，仍走同一套授权与冻结校验。

        已完成的工具结果保留：新计划里相同工具与参数的步骤由执行器去重复用，
        不重复调用工具；只有确实需要补充的步骤才真正执行。
        """
        ctx = _run()
        trace = {**state.get("trace", {}), "coverage": gaps}
        repair_count = state.get("repair_count", 0) + 1
        decision = dict(trace.get("intent") or {})
        plan_model = select_model("main", "coverage_replan")
        # L0 规则快路径不允许调用模型：缺口留到回答里如实说明。
        if plan_model is None or ctx.execution_level == "L0":
            return {"results": state.get("results", []), "repair_count": repair_count, "trace": trace}
        question = (
            state["question"]
            + "\n（上次计划没有覆盖："
            + "；".join(gaps)
            + "。请补齐缺失部分，已覆盖的内容不必重复查询。）"
        )
        entities = [item for item in decision.get("entities") or [] if isinstance(item, str) and item.strip()]
        try:
            plan = await propose_plan(
                plan_model,
                question=question,
                registry=registry,
                allowed_tools=effective_tools(ctx),
                scope=state.get("scope") or {},
                baseline=Plan(steps=state["plan"]),
                allowed_entities=frozenset(entities) if entities else None,
            )
        except BudgetExceeded:
            raise
        except Exception as exc:  # noqa: BLE001 - 补查失败按已有结果如实收尾
            logger.warning(f"覆盖补查计划失败，按已有结果收尾 错误类型={type(exc).__name__}")
            return {"results": state.get("results", []), "repair_count": repair_count, "trace": trace}
        tasks = dispatch_plan(plan, agents=agents)
        trace.update(
            {
                "plan": plan.model_dump(),
                "tasks": [task.model_dump() for task in tasks],
                "agents": list(
                    dict.fromkeys(
                        [MANAGER, *(task.agent for task in tasks), *(agents.owner_of(step.tool) for step in plan.steps)]
                    )
                ),
                "coverage": [],
                "replan": gaps,
            }
        )
        ctx.agent_results = {item["task_id"]: SubAgentResult.model_validate(item) for item in trace["tasks"]}
        ctx.agent_starts.clear()
        return {
            "plan": [step.model_dump() for step in plan.steps],
            "results": state.get("results", []),
            "repair_count": repair_count,
            "trace": trace,
        }

    async def synthesize_node(state: PlannedState) -> dict:
        ctx = _run()
        if state.get("answer"):
            return {"answer": state["answer"]}
        book = ctx.evidence_book if isinstance(ctx.evidence_book, EvidenceBook) else book_factory(ctx.task_id)
        trace = {**state.get("trace", {}), "budget_usage": ctx.budget.snapshot()}
        level = trace.get("execution_level", "L1")
        answer = simple_answer(state, book) or direct_answer(state)
        trace["grounding"] = "deterministic"
        if level == "L0" and answer is None and (book.items or any(item.get("text") for item in book.knowledge)):
            # 规则路径拿到可用材料却没有确定性答复时按 L1 组织语言：L0 语义是不调用模型，
            # Trace 如实降级；什么都没有时仍保持 L0，用证据说明如实收尾。
            level = trace["execution_level"] = "L1"
        ctx.execution_level = level
        # L2 跨域与 L3 复杂任务统一由 Main Model 组织回答：步骤少不等于问题简单，
        # 跨域结论需要更强的归纳能力，不能因为只拆出两个子任务就降级到快模型。
        purpose = "main" if level in {"L2", "L3"} else "fast"
        answer_model = None if level == "L0" else select_model(purpose, f"{level}_{purpose}_answer")
        trace["answer_purpose"] = "none" if level == "L0" else purpose
        missing = [step for step in state["plan"] if step["status"] != "completed"]
        empty_tools = empty_step_tools(state.get("results", []))
        # 制度检索要区分「未命中」与「服务不可用」：两者都不编造，也不互相顶替。
        knowledge_states = {item.get("status") for item in book.knowledge}
        knowledge_missed = bool(book.knowledge) and not any(item.get("text") for item in book.knowledge)
        if "unavailable" in knowledge_states:
            trace["knowledge"] = "unavailable"
        else:
            trace["knowledge"] = "missed" if knowledge_missed else ("hit" if book.knowledge else "none")
        # 缺失与空结果说明先算好，随正文一起下发，流式正文与落库内容保持逐字一致。
        tail = ""
        if missing:
            denied = any(step.get("error_type") == "permission_denied" for step in missing)
            tail = localize("\n当前账号无权查看所请求的部分数据。", "\nYou do not have access to some requested data.") if denied else localize("\n部分数据暂未获取，无法核实完整结果。", "\nSome data was unavailable. The full result could not be verified.")
        elif empty_tools:
            tail = localize("\n当前范围内未查到相关记录。", "\nNo matching records were found in this scope.")
        if "unavailable" in knowledge_states:
            tail += localize("\n制度知识库服务暂不可用，本轮未取得制度原文。", "\nThe policy library is temporarily unavailable. No policy text was retrieved.")
        elif knowledge_missed:
            # 只说明制度检索结果，不影响已取得的业务数据结论。
            tail += localize("\n知识库已检索，但没有命中的制度原文；涉及制度的结论未纳入本轮回答。", "\nNo matching policy text was found. Policy conclusions are excluded.")
        await _stage(ctx, "synthesize", "running")
        await _emit(ctx, {"step_id": "synthesize", "node": "基于已核验证据组织回答"}, status="running")
        version = next((item.version for item in book.items if item.version), {})
        artifacts = build_from_evidence(book, version=version)
        # 工具登记的产物（如导航）与证据产物同批下发：前者由业务侧校验过路径与权限。
        known = {artifact.artifact_id for artifact in artifacts}
        for record in state.get("results", []):
            for artifact in extract_artifacts(record.get("tool_name", ""), _payload(record.get("result"))):
                if artifact.artifact_id not in known:
                    known.add(artifact.artifact_id)
                    artifacts.append(artifact)
        trace["artifacts"] = [artifact.artifact_id for artifact in artifacts]
        instructions = system_prompt + (f"\n业务方法：\n{ctx.skill_instructions}" if ctx.skill_instructions else "")
        if any(item.type == "metric_cards" for item in artifacts):
            instructions += (
                "\n指标卡和明细将单独展示。纯查询无需复述数值或添加引导语；"
                "分析仅补充结论、风险和建议。保留数据缺失、冲突、权限限制等必要说明。"
            )
        if tail:
            instructions += "\n存在未完成步骤或空结果：只陈述已核验事实，不推测缺失部分。"
        if ctx.emit is not None:
            # 产物先于正文下发：前端可以边出正文边渲染卡片与表格。
            for artifact in artifacts:
                await ctx.emit({"type": "artifact", "artifact": artifact.model_dump()})
        emitted = False
        if answer is None and not book.items and not artifacts and not any(item.get("text") for item in book.knowledge):
            if tail:
                answer, tail = tail.strip(), ""
            elif book.knowledge:
                answer = localize("未找到相关原文，请提供文件名或条款关键词。", "No matching text was found. Please provide a file name or clause keywords.")
        if answer is None:
            # 工作台洞察等紧凑入口：只列业务事实并按问题相关度排序，证据编号与同步时点交给证据清单。
            evidence_text = book.render(
                question=state["question"] if ctx.compact_evidence else None,
                include_sources=not ctx.compact_evidence,
                # 紧凑入口不倾倒整册证据：保留最相关的一页事实，其余指向证据清单。
                max_facts=10 if ctx.compact_evidence else None,
            )
            # 记忆与页面信息只放在用户消息里：不进入系统指令层，不改变工具授权与计划边界。
            human = "\n\n".join(
                part
                for part in (
                    page_hint(state.get("scope")),
                    ctx.memory_block,
                    f"问题：{state['question']}",
                    evidence_text,
                )
                if part
            )
            messages = answer_messages(instructions, human, state.get("history") or [])
            streamed = bool(ctx.stream_answer and ctx.emit is not None and answer_model is not None)
            if answer_model is None:
                answer, trace["grounding"] = evidence_text, "evidence"
            elif streamed:
                parts = []
                try:
                    async for chunk in budgeted_stream(answer_model, messages):
                        content = str(chunk.text) if hasattr(chunk, "text") else (chunk.content if isinstance(chunk.content, str) else "")
                        if content:
                            parts.append(content)
                            await ctx.emit({"type": "content", "content": content})
                except BudgetExceeded:
                    raise
                except Exception as exc:  # noqa: BLE001 - 模型异常降级为证据原文
                    logger.warning(f"回答模型异常，已降级为证据原文 错误类型={type(exc).__name__}")
                    trace["grounding"] = "fallback_error"
                    answer = evidence_text
                    emitted = True
                    await ctx.emit({"type": "content_replace", "content": answer})
                else:
                    body = "".join(parts).strip()
                    # 正文已逐片下发；出现证据外数值时用服务端确定性文本整体替换。
                    grounded = numbers_grounded(body, book, state["question"])
                    trace["grounding"] = "verified" if grounded else "fallback"
                    answer = body if grounded else evidence_text
                    emitted = True
                    if not grounded:
                        await ctx.emit({"type": "content_replace", "content": answer})
            else:
                try:
                    response = await budgeted_call(answer_model, messages)
                except BudgetExceeded:
                    raise
                except Exception as exc:  # noqa: BLE001 - 模型异常降级为证据原文
                    logger.warning(f"回答模型异常，已降级为证据原文 错误类型={type(exc).__name__}")
                    trace["grounding"] = "fallback_error"
                    answer = evidence_text
                else:
                    body = (str(response.text) if hasattr(response, "text") else str(response.content)).strip()
                    grounded = numbers_grounded(body, book, state["question"])
                    trace["grounding"] = "verified" if grounded else "fallback"
                    answer = body if grounded else evidence_text
        annotate_memory_citations(trace, answer, ctx.memory_cite)
        if tail:
            answer += tail
        if ctx.emit is not None:
            # 未流式输出时一次下发完整正文；流式时只补下发结尾的缺失说明。
            if not emitted:
                await ctx.emit({"type": "content", "content": answer})
            elif tail:
                await ctx.emit({"type": "content", "content": tail})
            if trace.get("memory"):
                # 正文落定后再同步一次记忆计量：区分注入与回答实际引用。
                await ctx.emit({"type": "memory", **trace["memory"]})
        await _stage(ctx, "synthesize", "completed", grounding=trace["grounding"])
        await _emit(ctx, {"step_id": "synthesize", "node": "回答组织完成"}, status="completed")
        if ctx.emit is not None:
            await _agent_event(ctx, MANAGER, "completed", agents)
        return {"answer": answer, "trace": trace, "artifacts": [artifact.model_dump() for artifact in artifacts]}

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
    agents: AgentRegistry | None = None,
    memory_provider=None,
    model_router=None,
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
        agents=agents,
        memory_provider=memory_provider,
        model_router=model_router,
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
    # 未进入执行阶段（澄清/通用问答）时子任务全部视为未执行，不虚报完成。
    tasks = [task.model_dump() for task in ctx.agent_results.values()]
    return {
        "answer": state.get("answer", ""),
        "plan": state.get("plan", []),
        "artifacts": state.get("artifacts", []),
        "evidence": book.dump() if book is not None else [],
        "verification": state.get("verification", []),
        "outcome": state.get("outcome", ""),
        "repair_count": state.get("repair_count", 0),
        "trace": {
            **state.get("trace", {}),
            "tasks": tasks or state.get("trace", {}).get("tasks", []),
            "model_calls": list(ctx.budget.model_calls),
            "model_fallback_reason": ctx.budget.model_fallback_reason,
        },
        "tool_results": ctx.tool_results,
        "budget": ctx.budget.snapshot(),
    }
