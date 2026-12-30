"""有界计划契约：模型只提出计划，服务端按工具契约校验并冻结参数后执行。

计划是线性可拓扑排序的步骤列表：依赖必须指向更早的步骤，参数由工具声明的
``scope_keys`` 与任务范围合并，``entity_keys`` 不得超出意图已确认的对象。
"""

import inspect
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config.setting import settings
from app.modules.ai.harness.contracts import StepError
from app.modules.ai.harness.middleware import budgeted_call
from app.modules.ai.harness.tools.registry import ToolRegistry

StepStatus = Literal["pending", "running", "completed", "failed", "skipped", "cancelled"]

PLAN_PROMPT = """为通用 Agent 任务生成有界查询计划，只使用给定工具与已确认的对象，保持冻结筛选条件。
工具参数只能使用 tool_contracts 中声明的名称与类型，不得自行发明字段；范围参数已在 scope 中给出时不要重复判断。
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


class PlanPermissionError(ValueError):
    """计划要求调用已注册但本轮未获授权的工具。"""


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
        if spec is not None and (not spec.agent_enabled or step.tool not in allowed_tools):
            raise PlanPermissionError(f"计划包含未授权工具：{step.tool}")
        if spec is None:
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
    allow_incomplete: bool = False,
    question: str | None = None,
) -> Plan:
    """按意图给出的工具序列生成无依赖计划：互不依赖的步骤由执行器同批并行。

    快路径同样走完整校验：必需工具覆盖、实体范围、冻结参数与依赖关系任一不满足
    都会抛 ``ValueError``，由调用方退回完整规划。
    """
    names = list(dict.fromkeys(tools))
    if not names:
        raise ValueError("意图未给出可用工具")
    steps = []
    for name in names:
        spec = registry.get(name)
        if spec is None:
            raise ValueError(f"计划包含未登记工具：{name}")
        arguments = _declared_arguments(spec, parameters or {})
        _, required = _tool_fields(spec)
        # 自然语言查询类工具的 question/query 就是用户原话，直接补上，不必让规划模型复述。
        for field in ("question", "query"):
            if field in required and field not in arguments and question:
                arguments[field] = question[:500]
        # 必填参数缺失的工具必然执行失败；不进入计划，留给完整规划从问题里补齐。
        provided = set(arguments) | {key for key in spec.scope_keys if scope and key in scope}
        if any(field not in provided for field in required) and not allow_incomplete:
            continue
        steps.append(Step(step_id=f"s{len(steps) + 1}", tool=name, arguments=arguments))
    if not steps:
        raise ValueError("意图工具缺少必填参数")
    return validate_plan(
        Plan(steps=steps),
        registry=registry,
        allowed_tools=allowed_tools,
        scope=scope,
        allowed_entities=allowed_entities,
        required_tools=required_tools,
    )


def _tool_fields(spec) -> tuple[dict[str, dict], list[str]]:
    """工具参数契约：字段说明与必填项；未声明 args_schema 的工具按签名推断。"""
    schema = getattr(spec.tool, "args_schema", None)
    if schema is None:
        # 注册表允许直接登记普通函数（如内置检索工具）：没有 args_schema 时按函数签名
        # 推断必填项，否则规划器会把缺参的计划送到执行阶段才失败。
        return _signature_fields(spec.tool)
    if not hasattr(schema, "model_json_schema"):
        return {}, []
    try:
        json_schema = schema.model_json_schema()
    except Exception:  # noqa: BLE001 - 契约生成失败不影响规划
        return {}, []
    properties = json_schema.get("properties") or {}
    fields: dict[str, dict] = {}
    for key, value in properties.items():
        item: dict[str, object] = {
            "type": str(value.get("type") or ""),
            "description": str(value.get("description") or ""),
        }
        # 取值范围同样要下发：只给字段名时模型会写出超限的 limit，执行前才报校验错误。
        for constraint in ("minimum", "maximum", "enum", "default"):
            if constraint in value:
                item[constraint] = value[constraint]
        fields[key] = item
    return fields, list(json_schema.get("required") or [])


_SIGNATURE_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _signature_fields(func) -> tuple[dict[str, dict], list[str]]:
    """普通函数工具的必填参数：只认无默认值的关键字参数，类型按注解粗分。"""
    if not callable(func) or hasattr(func, "ainvoke"):
        return {}, []
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return {}, []
    fields: dict[str, dict] = {}
    required: list[str] = []
    for name, parameter in parameters.items():
        if parameter.kind not in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY):
            continue
        fields[name] = {
            "type": _SIGNATURE_TYPES.get(parameter.annotation, "string"),
            "description": "",
        }
        if parameter.default is inspect.Parameter.empty:
            required.append(name)
    return fields, required


def tool_contracts(registry: ToolRegistry, allowed_tools: set[str]) -> dict[str, dict]:
    """规划器需要的工具契约：参数名、类型与含义。

    只给工具名时模型会自行发明参数（如把 keyword 写成 topic），执行前才报校验
    错误，用户看到的就是「数据暂未获取」。这里直接把注册时的 args_schema 下发。
    """
    contracts: dict[str, dict] = {}
    for name in sorted(allowed_tools):
        spec = registry.get(name)
        if spec is None:
            continue
        fields, required = _tool_fields(spec)
        contracts[name] = {"description": spec.description, "arguments": fields, "required": required}
    return contracts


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
        "tool_contracts": tool_contracts(registry, allowed_tools),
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
