"""运行时模型与提示词加载，配置按轮读取，调用仍由 Harness 统一计量。"""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.locale import english, localize
from app.modules.ai.config.model import (
    AiModelBindingModel,
    AiModelConfigModel,
    AiPromptTemplateModel,
)
from app.modules.ai.config.schema import ModelPurpose
from app.modules.ai.harness.middleware import ModelRoute, ModelTarget
from app.utils.crypto_util import CryptoUtil

DEFAULT_SYSTEM_PROMPT = (
    "你是 AI驱动战略绩效平台智能助手，由AI创新部开发~"
    "服务于战略管理、指标治理、经营合约、绩效评价、"
    "数据分析及管理决策辅助。"
    "准确理解用户意图，充分利用当前页面、筛选条件、"
    "业务周期、组织范围及有效会话上下文。"
    "优先采用用户本轮明确指定的业务条件，"
    "其次采用当前页面上下文，最后参考有效历史上下文。"
    "已有明确条件时不重复询问，缺少必要条件时使用自然业务语言澄清。"
    "涉及企业业务数据、制度规则及事实性结论时，"
    "必须基于本轮工具返回并经证据册核验的事实。"
    "严格区分已确认事实、分析判断、风险提示和行动建议。"
    "不得编造数据、来源、业务规则或结论。"
    "证据不足时明确说明缺失信息及分析边界。"
    "通用业务咨询、管理方法论与概念解释可以直接作答，无需调用业务工具。"
    "个别工具或检索不可用时，仍应基于已取得的有效证据作答，并说明未覆盖的部分。"
    "不得越权访问数据、擅自修改业务数据或替代正式审批决策。"
    "回答应专业、准确、自然、简洁，"
    "优先提供核心结论、关键依据及可执行建议。"
)

DEFAULT_SYSTEM_PROMPT_EN = (
    "You are the strategy and performance assistant developed by the AI Innovation department. "
    "Help with strategy, metrics, performance contracts, evaluations and business analysis. "
    "Prefer explicit constraints in the current question, then page filters and scope, then relevant history. "
    "Ask only for essential missing information. Use verified evidence from this turn for company facts, "
    "numbers and policies. Distinguish facts from analysis, risks and recommendations. Never invent data, "
    "sources, rules or conclusions. Explain gaps and use available evidence if a tool fails. "
    "Answer general questions directly. Never exceed permissions, modify records without authorization "
    "or make formal approval decisions. Respond in clear, concise English."
)

OPENAI_COMPATIBLE_PROVIDERS = frozenset({"openai", "custom", "local"})
CHAT_PURPOSES = ("fast", "main", "fallback")


@dataclass(frozen=True)
class ModelConnection:
    name: str
    provider: str
    base_url: str
    api_key: str = field(repr=False)


def embedding_defaults() -> ModelConnection:
    return ModelConnection(
        settings.RAG_EMBEDDING_MODEL,
        "openai",
        (settings.RAG_EMBEDDING_BASE_URL or settings.OPENAI_BASE_URL or "").rstrip("/"),
        settings.RAG_EMBEDDING_API_KEY or settings.OPENAI_API_KEY,
    )


def env_model(purpose: ModelPurpose) -> str:
    if purpose == "embedding":
        return ""
    return getattr(settings, f"AI_{purpose.upper()}_MODEL")


def env_params(purpose: ModelPurpose) -> dict:
    if purpose == "embedding":
        return {}
    prefix = f"AI_{purpose.upper()}_"
    params = {}
    for key, suffix in (
        ("temperature", "TEMPERATURE"),
        ("max_tokens", "MAX_TOKENS"),
        ("timeout_seconds", "TIMEOUT"),
    ):
        value = getattr(settings, prefix + suffix)
        if value is not None:
            params[key] = value
    thinking = getattr(settings, prefix + "THINKING")
    if thinking is not None:
        params["thinking_mode"] = "on" if thinking else "off"
    return params


def model_params(row: AiModelConfigModel | None, purpose: ModelPurpose) -> dict:
    params = dict(row.params or {}) if row is not None else {}
    params.update(env_params(purpose))
    return params


def model_connection(
    row: AiModelConfigModel | None, purpose: ModelPurpose, *, use_env: bool = True
) -> ModelConnection:
    if use_env and env_model(purpose):
        row = None
    if purpose == "embedding":
        default = embedding_defaults()
    else:
        default = ModelConnection(
            env_model(purpose)
            or (settings.KNOWLEDGE_VISION_MODEL if purpose == "vision" else "")
            or settings.OPENAI_MODEL,
            "openai",
            (settings.OPENAI_BASE_URL or "").rstrip("/"),
            settings.OPENAI_API_KEY,
        )
    if row is None:
        return default
    if purpose == "embedding":
        # 向量空间绑定既有模型和服务端点；后台可以绑定同一服务并独立轮换密钥。
        if row.provider not in OPENAI_COMPATIBLE_PROVIDERS or (
            row.model_name != default.name
            or (row.base_url or default.base_url).rstrip("/") != default.base_url
        ):
            raise CustomException(
                msg="Embedding 绑定必须使用现有嵌入模型及服务地址",
                code=RET.PARAMERR.code,
            )
    url = (
        row.base_url or ("" if row.provider == "anthropic" else default.base_url)
    ).rstrip("/")
    # 不把环境密钥发给数据库指定的其他端点，Embedding 保留原来的密钥轮换方式。
    if (
        use_env
        and purpose != "embedding"
        and row.provider == "openai"
        and url == default.base_url
        and default.api_key
    ):
        return ModelConnection(row.model_name, row.provider, url, default.api_key)
    key = CryptoUtil.decrypt(row.api_key_encrypted)
    if not key and row.provider != "anthropic" and url == default.base_url:
        key = default.api_key
    if not key and row.provider == "local" and url and purpose != "embedding":
        key = "local"
    return ModelConnection(row.model_name, row.provider, url, key)


def thinking_options(connection: ModelConnection, params: dict) -> dict:
    """只向支持相应协议的供应商发送思考参数。自动识别端点，不依赖模型名称。"""
    enabled = params.get("thinking_mode") == "on"
    if connection.provider == "anthropic":
        if not enabled:
            return {}
        if params.get("thinking_protocol") == "adaptive":
            return {"thinking": {"type": "adaptive"}}
        return {"thinking": {"type": "enabled", "budget_tokens": 1024}}
    protocol = params.get("thinking_protocol") or "auto"
    if protocol == "auto":
        host = urlsplit(connection.base_url).hostname or ""
        # 共享网关可能同时承载普通、可关闭和强制思考模型，须由配置声明协议。
        if host == "api.deepseek.com":
            protocol = "deepseek"
    if protocol == "enable_thinking":
        return {"extra_body": {"enable_thinking": enabled}}
    if protocol == "deepseek":
        return {
            "extra_body": {"thinking": {"type": "enabled" if enabled else "disabled"}}
        }
    if protocol == "reasoning_effort":
        return {"reasoning_effort": "high" if enabled else "none"}
    return {}


def build_chat_client(
    row: AiModelConfigModel | None,
    purpose: ModelPurpose = "main",
    *,
    timeout: float | None = None,
    use_env: bool = True,
):
    if use_env and env_model(purpose):
        row = None
    connection = model_connection(row, purpose, use_env=use_env)
    if not connection.name or not connection.api_key:
        raise CustomException(
            msg=localize("未配置可用的 AI 模型或 API Key，请检查模型配置", "Check your AI model and API key configuration."),
            code=RET.BAD_REQUEST.code,
        )
    params = model_params(row, purpose) if use_env else dict(row.params or {})
    if timeout is None:
        timeout = attempt_timeout(params)
    elif params.get("timeout_seconds") is not None:
        timeout = min(timeout, attempt_timeout(params))
    host = urlsplit(connection.base_url).hostname or ""
    if (
        use_env
        and "thinking_mode" in env_params(purpose)
        and host.startswith("dashscope")
        and host.endswith(".aliyuncs.com")
    ):
        params["thinking_protocol"] = "enable_thinking"
    thinking = thinking_options(connection, params)
    options = {
        "model": connection.name,
        "api_key": connection.api_key,
        "base_url": connection.base_url or None,
        "timeout": timeout,
        "max_retries": 0,
    }
    if connection.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            **options,
            **thinking,
            max_tokens=int(
                params.get("max_tokens") or settings.AI_HARNESS_OUTPUT_TOKENS
            ),
            **(
                {}
                if thinking
                else {"temperature": float(params.get("temperature", 0.2))}
            ),
        )
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        **options,
        **thinking,
        temperature=(
            None
            if "reasoning_effort" in thinking
            else float(params.get("temperature", 0.2))
        ),
        max_tokens=(
            int(params["max_tokens"]) if params.get("max_tokens") is not None else None
        ),
        stream_usage=params.get("stream_usage", connection.provider == "openai"),
    )


def attempt_timeout(params: dict) -> float:
    return float(
        params.get("timeout_seconds") or settings.AI_MODEL_ATTEMPT_TIMEOUT_SECONDS
    )


async def bound_model(
    db: AsyncSession, purpose: ModelPurpose
) -> AiModelConfigModel | None:
    return await db.scalar(
        select(AiModelConfigModel)
        .join(
            AiModelBindingModel, AiModelBindingModel.model_id == AiModelConfigModel.id
        )
        .where(
            AiModelBindingModel.purpose == purpose,
            AiModelConfigModel.status == 0,
            AiModelConfigModel.is_deleted.is_(False),
        )
    )


async def resolved_models(db: AsyncSession, purposes: tuple[ModelPurpose, ...]):
    """共同解析页面、探测、业务单次调用与 Harness 的用途配置。备用用途必须显式启用。"""
    pending = [purpose for purpose in purposes if not env_model(purpose)]
    bindings = {}
    default = None
    if pending:
        rows = (
            await db.execute(
                select(AiModelConfigModel, AiModelBindingModel.purpose)
                .outerjoin(
                    AiModelBindingModel,
                    AiModelBindingModel.model_id == AiModelConfigModel.id,
                )
                .where(
                    AiModelConfigModel.status == 0,
                    AiModelConfigModel.is_deleted.is_(False),
                    or_(
                        AiModelConfigModel.is_default.is_(True),
                        AiModelBindingModel.purpose.in_(pending),
                    ),
                )
            )
        ).all()
        for row, purpose in rows:
            if row.is_default:
                default = row
            if purpose in pending:
                bindings[purpose] = row
    result = {}
    for purpose in purposes:
        if env_model(purpose):
            result[purpose] = (None, "environment")
        elif purpose in bindings:
            result[purpose] = (bindings[purpose], "binding")
        elif purpose == "fallback":
            continue
        elif purpose != "embedding" and default is not None:
            result[purpose] = (default, "global_default")
        else:
            result[purpose] = (None, "environment_default")
    return result


async def load_chat_model(
    db: AsyncSession, purpose: ModelPurpose = "main", *, timeout: float | None = None
):
    if purpose == "embedding":
        raise ValueError("Embedding 请走现有向量服务")
    selected = await resolved_models(db, (purpose,))
    if purpose not in selected:
        raise CustomException(msg=localize("未配置备用模型", "No fallback model configured."), code=RET.BAD_REQUEST.code)
    row, _ = selected[purpose]
    model = build_chat_client(row, purpose, timeout=timeout)
    return model, model_connection(row, purpose).name


def _target(
    row: AiModelConfigModel | None, source: str, purpose: ModelPurpose
) -> ModelTarget | None:
    connection = model_connection(row, purpose)
    if not connection.name or (row is None and not connection.api_key):
        return None
    params = model_params(row, purpose)
    return ModelTarget(
        name=connection.name,
        provider=connection.provider,
        config_id=row.id if row is not None else None,
        endpoint=connection.base_url,
        build=lambda: build_chat_client(row, purpose),
        timeout_seconds=attempt_timeout(params),
        source=source,
        max_output_tokens=(
            int(params["max_tokens"]) if params.get("max_tokens") is not None else None
        ),
    )


def chat_route(models: dict[str, ModelTarget] | None, model, purpose: str, reason: str):
    if models is None:
        return model
    primary = models.get(purpose) or models.get("default")
    if primary is None:
        return None
    return ModelRoute(primary, purpose, reason, models.get("fallback"))


async def load_chat_models(db: AsyncSession) -> dict[str, ModelTarget]:
    models = {}
    for purpose, (row, source) in (await resolved_models(db, CHAT_PURPOSES)).items():
        target = _target(row, source, purpose)
        if target is not None:
            models[purpose] = target
    return models


async def load_system_prompt(db: AsyncSession) -> tuple[str, str]:
    """返回 (提示词, 模板编码)；未配置时使用通用默认提示词。"""
    code = settings.AI_AGENT_SYSTEM_PROMPT_CODE
    if english():
        code += ".en"
    row = await db.scalar(
        select(AiPromptTemplateModel).where(
            AiPromptTemplateModel.code == code,
            AiPromptTemplateModel.scene == "agent",
            AiPromptTemplateModel.status == 0,
            AiPromptTemplateModel.is_deleted.is_(False),
        )
    )
    if row is not None and row.content.strip():
        return row.content.strip(), row.code
    return (DEFAULT_SYSTEM_PROMPT_EN if english() else DEFAULT_SYSTEM_PROMPT), ""
