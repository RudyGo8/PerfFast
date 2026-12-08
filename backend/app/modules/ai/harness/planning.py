"""有界计划契约：模型只提出计划，服务端按工具契约校验并冻结参数后执行。

计划是线性可拓扑排序的步骤列表：依赖必须指向更早的步骤，参数由工具声明的
``scope_keys`` 与任务范围合并，``entity_keys`` 不得超出意图已确认的对象。
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config.setting import settings
from app.modules.ai.harness.contracts import StepError
from app.modules.ai.harness.middleware import budgeted_call
from app.modules.ai.harness.tools.registry import ToolRegistry

StepStatus = Literal["pending", "running", "completed", "failed", "skipped", "cancelled"]

PLAN_PROMPT = """为通用 Agent 任务生成有界查询计划，只使用给定工具与已确认的对象，保持冻结筛选条件。
按拓扑顺序列出步骤：依赖只能指向更早的步骤；参数中不得写入执行状态、结果或证据。
需要引用上游结果中的字段时，用 bindings 声明（step_id + field），不要写死该参数。
不要生成业务事实，不要调用未授权工具。"""


class ResultBinding(BaseModel):
    """把上游步骤结果中的某个字段绑定为当前步骤参数。"""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1, max_length=64)
    field: str = Field(min_length=1, max_length=64)


class Step(BaseModel):
    """单个计划步骤；执行状态只能由服务端写入。"""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1, max_length=64)
    tool: str = Field(min_length=1, max_length=128)
    arguments: dict = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    bindings: dict[str, ResultBinding] = Field(default_factory=dict)
    status: StepStatus = "pending"
    evidence_refs: list[str] = Field(default_factory=list)
    error: str | None = None
    error_type: StepError | None = None
    attempts: int = 0
    duration_ms: int | None = None


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[Step] = Field(min_length=1, max_length=settings.AI_HARNESS_MAX_STEPS)


def _freeze_arguments(step: Step, spec, scope: dict) -> None:
    """范围参数由服务端补齐；显式值与冻结范围冲突时拒绝，避免工具默认值扩大范围。"""
    for key in spec.scope_keys:
        if key not in scope:
            continue
        if key in step.arguments and step.arguments[key] not in (None, "", scope[key]):
            raise ValueError(f"步骤 {step.step_id} 不能修改冻结范围 {key}")
        step.arguments[key] = scope[key]


def validate_plan(
    plan: Plan,
    *,
    registry: ToolRegistry,
    allowed_tools: set[str],
    scope: dict | None = None,
    allowed_entities: frozenset[str] | None = None,
    required_tools: set[str] | None = None,
    require_pending: bool = True,
) -> Plan:
    """校验依赖、授权、实体、冻结参数与结果绑定；通过后就地冻结参数。"""
    scope = scope or {}
    completed: set[str] = set()
    covered: set[str] = set()
    for step in plan.steps:
        if step.step_id in completed or not set(step.dependencies).issubset(completed):
            raise ValueError("计划依赖不存在、重复或形成循环")
        spec = registry.get(step.tool)
        if spec is None or not spec.agent_enabled or step.tool not in allowed_tools:
            raise ValueError(f"计划包含未授权工具：{step.tool}")
        if require_pending and (
            step.status != "pending" or step.attempts or step.evidence_refs or step.error or step.error_type
        ):
            raise ValueError("模型不能伪造步骤执行状态")
        _freeze_arguments(step, spec, scope)
        if allowed_entities is not None:
            for key in spec.entity_keys & step.arguments.keys():
                if str(step.arguments[key]) not in allowed_entities:
                    raise ValueError(f"步骤 {step.step_id} 的对象超出已确认范围")
        for argument, binding in step.bindings.items():
            if step.arguments.get(argument) not in (None, ""):
                raise ValueError(f"步骤 {step.step_id} 的结果绑定参数不能写死")
            if binding.step_id not in step.dependencies:
                raise ValueError(f"步骤 {step.step_id} 的结果绑定必须依赖上游步骤")
        completed.add(step.step_id)
        covered.add(step.tool)
    if len(plan.steps) > settings.AI_HARNESS_MAX_STEPS:
        raise ValueError("计划步骤数超过上限")
    if required_tools is not None and not set(required_tools).issubset(covered):
        raise ValueError("计划遗漏用户要求的工具")
    return plan


def _declared_arguments(spec, parameters: dict) -> dict:
    """只保留工具 schema 声明的参数，未声明的条件不写进计划。"""
    fields = set(getattr(getattr(spec.tool, "args_schema", None), "model_fields", {}) or {})
    return {
        key: value
        for key, value in (parameters or {}).items()
        if key in fields and value is not None and value != "" and value != []
    }


def plan_from_tools(
    tools: list[str],
    *,
    registry: ToolRegistry,
    allowed_tools: set[str],
    scope: dict | None = None,
    allowed_entities: frozenset[str] | None = None,
    required_tools: set[str] | None = None,
    parameters: dict | None = None,
) -> Plan:
    """按意图给出的工具序列生成无依赖计划：互不依赖的步骤由执行器同批并行。

    快路径同样走完整校验：必需工具覆盖、实体范围、冻结参数与依赖关系任一不满足
    都会抛 ``ValueError``，由调用方退回完整规划。
    """
    names = list(dict.fromkeys(tools))
    if not names:
        raise ValueError("意图未给出可用工具")
    steps = []
    for index, name in enumerate(names, start=1):
        spec = registry.get(name)
        if spec is None:
            raise ValueError(f"计划包含未登记工具：{name}")
        steps.append(Step(step_id=f"s{index}", tool=name, arguments=_declared_arguments(spec, parameters or {})))
    return validate_plan(
        Plan(steps=steps),
        registry=registry,
        allowed_tools=allowed_tools,
        scope=scope,
        allowed_entities=allowed_entities,
        required_tools=required_tools,
    )


async def propose_plan(
    model,
    *,
    question: str,
    registry: ToolRegistry,
    allowed_tools: set[str],
    scope: dict | None = None,
    baseline: Plan | None = None,
    allowed_entities: frozenset[str] | None = None,
    required_tools: set[str] | None = None,
    prompt: str = PLAN_PROMPT,
) -> Plan:
    """让模型在给定工具集内提出计划；服务端拒绝伪造状态、越权工具和越界参数。"""
    from langchain_core.messages import HumanMessage, SystemMessage

    payload = {
        "question": question,
        "scope": scope or {},
        "allowed_tools": sorted(allowed_tools),
        "allowed_entities": sorted(allowed_entities) if allowed_entities is not None else None,
        "baseline": baseline.model_dump() if baseline is not None else None,
    }
    result = await budgeted_call(
        model,
        [SystemMessage(content=prompt), HumanMessage(content=json.dumps(payload, ensure_ascii=False))],
        schema=Plan,
    )
    plan = Plan.model_validate(result)
    return validate_plan(
        plan,
        registry=registry,
        allowed_tools=allowed_tools,
        scope=scope,
        allowed_entities=allowed_entities,
        required_tools=required_tools,
    )
