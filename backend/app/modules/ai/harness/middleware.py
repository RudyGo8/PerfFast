"""原生 Agent Middleware：所有模型调用共享同一份任务预算。

预算参数由配置或工厂传入，不推测模型窗口大小；Token 走「预留 → 结算」，
拿不到可靠用量时保留全部预留，不把未知消耗当零。
"""

import asyncio
import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import cached_property
from time import monotonic, perf_counter

import httpx
from anthropic import APIConnectionError as AnthropicConnectionError
from anthropic import APITimeoutError as AnthropicTimeoutError
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.utils.function_calling import convert_to_openai_tool
from openai import APIConnectionError, APITimeoutError

from app.config.setting import settings
from app.core.locale import english
from app.modules.ai.harness.context import prepare_messages
from app.modules.ai.harness.contracts import BudgetExceeded, current_run, persist_reserved_budget


def user_facing_messages(messages: list) -> list:
    """Localize narrative fields without changing the structured response contract."""
    if not english():
        return messages
    system, *rest = messages
    instruction = (
        "\nWrite all user-facing prose in professional English, regardless of the source language. "
        "Keep JSON keys, enum values, exact quotes, proper names, identifiers, numbers and units unchanged. "
        "Preserve the required schema and all evidence and authorization constraints."
    )
    return [system.model_copy(update={"content": system.content + instruction}), *rest]


def _reserve(messages, output_tokens, timeout_seconds, *, tools=None):
    if output_tokens <= 0 or timeout_seconds <= 0:
        raise ValueError("模型输出和超时预算必须为正数")
    run = current_run.get()
    if run is None:
        return None, None, timeout_seconds
    budget = run.budget
    budget.consume("models")
    reservation = budget.reserve_tokens(count_tokens_approximately(messages, tools=tools) + output_tokens)
    remaining = budget.max_seconds - (monotonic() - budget._started)
    if remaining <= 0:
        raise BudgetExceeded("任务执行时间已耗尽")
    return budget, reservation, min(timeout_seconds, remaining)


def _usage_tokens(result) -> int | None:
    """取一次模型调用的可靠 Token 用量；拿不到时返回 None。"""
    usage = getattr(result, "usage_metadata", None) or (getattr(result, "response_metadata", None) or {}).get("token_usage")
    if usage and isinstance(usage.get("total_tokens"), int) and usage["total_tokens"] >= 0:
        return usage["total_tokens"]
    return None


def _settle(budget, reservation, tokens: int | None) -> None:
    if budget is None or tokens is None:
        return
    # 没有可靠用量或调用失败时保留全部预留，不把未知消耗当零。
    budget.settle_tokens(reservation, tokens)


@dataclass(frozen=True)
class ModelTarget:
    name: str
    provider: str
    config_id: int | None
    endpoint: str
    build: Callable
    timeout_seconds: float
    source: str
    max_output_tokens: int | None = None

    @cached_property
    def client(self):
        return self.build()

    @property
    def identity(self) -> tuple[str, str, str]:
        return self.provider, self.endpoint, self.name


@dataclass(frozen=True)
class ModelRoute:
    primary: ModelTarget
    purpose: str
    reason: str
    fallback: ModelTarget | None = None


def model_error_reason(error: BaseException) -> tuple[str, bool]:
    if isinstance(error, (TimeoutError, httpx.TimeoutException, APITimeoutError, AnthropicTimeoutError)):
        return "timeout", True
    status = getattr(error, "status_code", None)
    if status is None and isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
    if isinstance(status, int):
        return f"http_{status}", status in {408, 429, 500, 502, 503, 504}
    if isinstance(error, (APIConnectionError, AnthropicConnectionError, httpx.NetworkError)):
        return "connection", True
    return type(error).__name__, False


def _target(model):
    run = current_run.get()
    reason = run.budget.model_fallback_reason if run else ""
    if isinstance(model, ModelRoute):
        return (model.fallback, reason) if reason and model.fallback is not None else (model.primary, "")
    return None, ""


def _switch_model(model, error) -> bool:
    run = current_run.get()
    if (
        not isinstance(model, ModelRoute)
        or model.fallback is None
        or model.fallback.identity == model.primary.identity
        or run is None
        or run.budget.model_fallback_reason
    ):
        return False
    reason, recoverable = model_error_reason(error)
    if recoverable:
        run.budget.model_fallback_reason = reason
    return recoverable


def _call_options(messages, output_tokens, timeout_seconds, context_tokens, tools=None):
    output = settings.AI_HARNESS_OUTPUT_TOKENS if output_tokens is None else output_tokens
    timeout = settings.AI_HARNESS_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
    capacity = settings.AI_HARNESS_CONTEXT_TOKENS if context_tokens is None else context_tokens
    messages = list(messages)
    if count_tokens_approximately(messages, tools=tools) > capacity:
        raise BudgetExceeded("辅助模型输入超过上下文预算")
    return messages, output, timeout


@asynccontextmanager
async def _model_attempt(route, messages, output, timeout, *, tools=None):
    target, fallback_reason = _target(route)
    if target:
        timeout = min(timeout, target.timeout_seconds)
        if target.max_output_tokens is not None:
            output = min(output, target.max_output_tokens)
    run = current_run.get()
    if run is not None and run.execution_level == "L0":
        raise BudgetExceeded("L0 不允许调用模型")
    budget, reservation, timeout = _reserve(messages, output, timeout, tools=tools)
    await persist_reserved_budget()
    call = {
        "config_id": target.config_id if target else None,
        "model": target.name if target else str(getattr(route, "model_name", "") or "custom"),
        "provider": target.provider if target else "",
        "purpose": route.purpose if target else "main",
        "route_reason": route.reason if target else "direct",
        "source": target.source if target else "direct",
        "fallback_reason": fallback_reason,
        "total_tokens": None,
        "status": "ok",
    }
    started = perf_counter()
    try:
        async with asyncio.timeout(timeout):
            yield (target.client if target else route), call, output
    except BaseException as exc:
        call.update(status="error", error=model_error_reason(exc)[0])
        raise
    finally:
        call["duration_ms"] = round((perf_counter() - started) * 1000, 2)
        if budget is not None:
            budget.model_calls.append(call)
        _settle(budget, reservation, call["total_tokens"])


async def budgeted_call(
    model,
    messages,
    *,
    schema=None,
    output_tokens: int | None = None,
    timeout_seconds: float | None = None,
    context_tokens: int | None = None,
):
    """每次请求独立扣减调用次数、Token 和剩余时间；可恢复异常只切换一次备用模型。"""
    tools = [convert_to_openai_tool(schema)] if schema is not None else None
    messages, output, timeout = _call_options(messages, output_tokens, timeout_seconds, context_tokens, tools)
    use_auto = False
    while True:
        try:
            async with _model_attempt(model, messages, output, timeout, tools=tools) as (client, call, limit):
                if schema is None:
                    configured = client.bind(max_tokens=limit) if hasattr(client, "bind") else client
                elif use_auto:
                    configured = client.bind(tools=tools, tool_choice="auto", max_tokens=limit) if hasattr(client, "bind") else client
                else:
                    if call["provider"] == "anthropic":
                        client = client.model_copy(update={"max_tokens": limit})
                    configured = client.with_structured_output(schema, method="function_calling", include_raw=True, max_tokens=limit)
                result = await configured.ainvoke(messages, **({} if hasattr(configured, "bind") else {"max_tokens": limit}))
                if schema is None:
                    call["total_tokens"] = _usage_tokens(result)
                    return result
                if use_auto:
                    call["total_tokens"] = _usage_tokens(result)
                    for tool_call in getattr(result, "tool_calls", None) or []:
                        if tool_call.get("name") == tools[0]["function"]["name"]:
                            return schema.model_validate(tool_call.get("args") or {})
                    raise ValueError("结构化模型未返回有效结果")
                call["total_tokens"] = _usage_tokens(result.get("raw"))
                if result.get("parsing_error"):
                    raise result["parsing_error"]
                if result.get("parsed") is not None:
                    return result["parsed"]
                call.update(status="error", error="empty_structured_output")
                use_auto = True
        except Exception as exc:
            if not _switch_model(model, exc):
                raise


async def budgeted_stream(
    model,
    messages,
    *,
    output_tokens: int | None = None,
    timeout_seconds: float | None = None,
    context_tokens: int | None = None,
):
    """首段正文之前可切换一次；一旦已输出正文，保留原流的错误处理。"""
    messages, output, timeout = _call_options(messages, output_tokens, timeout_seconds, context_tokens)
    emitted = False
    while True:
        try:
            async with _model_attempt(model, messages, output, timeout) as (client, call, limit):
                configured = client.bind(max_tokens=limit) if hasattr(client, "bind") else client
                async for chunk in configured.astream(messages):
                    usage = _usage_tokens(chunk)
                    if usage is not None:
                        call["total_tokens"] = usage
                    if getattr(chunk, "text", getattr(chunk, "content", "")):
                        emitted = True
                    yield chunk
            return
        except Exception as exc:
            if emitted or not _switch_model(model, exc):
                raise


def _project_tool(message, max_tokens):
    """把超长工具结果投影为带截断标记的预览，原始结果仍保存在 tool_results。"""
    if not isinstance(message, ToolMessage) or count_tokens_approximately([message]) <= max_tokens:
        return message
    text = message.content if isinstance(message.content, str) else json.dumps(message.content, ensure_ascii=False)
    preview = text[: max_tokens * 2]
    while True:
        content = json.dumps(
            {
                "truncated": True,
                "notice": "工具原始结果已保留；此处仅为预览，不能据此声称结果完整。",
                "content_preview": preview,
            },
            ensure_ascii=False,
        )
        projected = message.model_copy(update={"content": content})
        if count_tokens_approximately([projected]) <= max_tokens:
            return projected
        if not preview:
            raise BudgetExceeded("工具输出投影预算不足")
        preview = preview[: len(preview) // 2]


class HarnessMiddleware(AgentMiddleware):
    """应用预算参数由配置/工厂传入，不推测模型窗口大小。"""

    def __init__(
        self,
        *,
        context_tokens: int | None = None,
        output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        tool_output_tokens: int = 2048,
    ):
        self.context_tokens = settings.AI_HARNESS_CONTEXT_TOKENS if context_tokens is None else context_tokens
        self.output_tokens = settings.AI_HARNESS_OUTPUT_TOKENS if output_tokens is None else output_tokens
        self.timeout_seconds = settings.AI_HARNESS_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
        self.tool_output_tokens = tool_output_tokens

    async def awrap_model_call(self, request, handler):
        messages = [_project_tool(message, self.tool_output_tokens) for message in request.messages]
        system = [request.system_message] if isinstance(request.system_message, SystemMessage) else []
        overhead = count_tokens_approximately(system, tools=request.tools)
        messages = prepare_messages(messages, max_tokens=self.context_tokens - overhead)
        model_settings = {
            **request.model_settings,
            "max_tokens": min(self.output_tokens, request.model_settings.get("max_tokens", self.output_tokens)),
        }
        budget, reservation, timeout = _reserve(
            [*system, *messages], model_settings["max_tokens"], self.timeout_seconds, tools=request.tools
        )
        await persist_reserved_budget()
        async with asyncio.timeout(timeout):
            response = await handler(request.override(messages=messages, model_settings=model_settings))
        if response.result:
            _settle(budget, reservation, _usage_tokens(response.result[-1]))
        return response
