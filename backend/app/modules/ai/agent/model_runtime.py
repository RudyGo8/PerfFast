"""运行时模型与提示词加载，配置按轮读取，调用仍由 Harness 统一计量。"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.modules.ai.config.model import AiModelBindingModel, AiModelConfigModel, AiPromptTemplateModel
from app.modules.ai.config.schema import ModelPurpose
from app.modules.ai.harness.middleware import ModelRoute, ModelTarget
from app.utils.crypto_util import CryptoUtil

DEFAULT_SYSTEM_PROMPT = (
    "你是企业智能助手。回答只能基于本轮工具返回并经证据册核验的事实；"
    "证据不足时明确说明缺少什么，不要编造数字、来源或结论。"
)

OPENAI_COMPATIBLE_PROVIDERS = frozenset({"openai", "custom", "local"})
CHAT_PURPOSES = ("fast", "main", "fallback")


@dataclass(frozen=True)
class ModelConnection:
    name: str
    provider: str
    base_url: str
    api_key: str


def embedding_defaults() -> ModelConnection:
    return ModelConnection(
        settings.RAG_EMBEDDING_MODEL,
        "openai",
        (settings.RAG_EMBEDDING_BASE_URL or settings.OPENAI_BASE_URL or "").rstrip("/"),
        settings.RAG_EMBEDDING_API_KEY or settings.OPENAI_API_KEY,
    )


def model_connection(row: AiModelConfigModel | None, purpose: ModelPurpose) -> ModelConnection:
    if purpose == "embedding":
        default = embedding_defaults()
    else:
        default = ModelConnection(
            (settings.KNOWLEDGE_VISION_MODEL if purpose == "vision" else "") or settings.OPENAI_MODEL,
            "openai", (settings.OPENAI_BASE_URL or "").rstrip("/"), settings.OPENAI_API_KEY,
        )
    if row is None:
        return default
    if purpose == "embedding":
        # 向量空间绑定既有模型和服务端点；后台可以绑定同一服务并独立轮换密钥。
        if row.provider not in OPENAI_COMPATIBLE_PROVIDERS or (
            row.model_name != default.name or (row.base_url or default.base_url).rstrip("/") != default.base_url
        ):
            raise CustomException(msg="Embedding 绑定必须使用现有嵌入模型及服务地址", code=RET.PARAMERR.code)
    url = (row.base_url or ("" if row.provider == "anthropic" else default.base_url)).rstrip("/")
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
        return {"extra_body": {"thinking": {"type": "enabled" if enabled else "disabled"}}}
    if protocol == "reasoning_effort":
        return {"reasoning_effort": "high" if enabled else "none"}
    return {}


def build_chat_client(row: AiModelConfigModel | None, purpose: ModelPurpose = "main", *, timeout: float | None = None):
    connection = model_connection(row, purpose)
    if not connection.name or not connection.api_key:
        raise CustomException(msg="未配置可用的 AI 模型或 API Key，请检查模型配置", code=RET.BAD_REQUEST.code)
    params = (row.params or {}) if row is not None else {}
    timeout = timeout if timeout is not None else attempt_timeout(params)
    thinking = thinking_options(connection, params)
    options = {
        "model": connection.name, "api_key": connection.api_key,
        "base_url": connection.base_url or None, "timeout": timeout, "max_retries": 0,
    }
    if connection.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            **options, **thinking, max_tokens=int(params.get("max_tokens") or settings.AI_HARNESS_OUTPUT_TOKENS),
            **({} if thinking else {"temperature": float(params.get("temperature", 0.2))}),
        )
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        **options, **thinking, temperature=None if "reasoning_effort" in thinking else float(params.get("temperature", 0.2)),
        max_tokens=int(params["max_tokens"]) if params.get("max_tokens") is not None else None,
        stream_usage=params.get("stream_usage", connection.provider == "openai"),
    )


def attempt_timeout(params: dict) -> float:
    return float(params.get("timeout_seconds") or settings.AI_MODEL_ATTEMPT_TIMEOUT_SECONDS)


async def bound_model(db: AsyncSession, purpose: ModelPurpose) -> AiModelConfigModel | None:
    return await db.scalar(
        select(AiModelConfigModel).join(AiModelBindingModel, AiModelBindingModel.model_id == AiModelConfigModel.id)
        .where(AiModelBindingModel.purpose == purpose, AiModelConfigModel.status == 0, AiModelConfigModel.is_deleted.is_(False))
    )


async def load_chat_model(db: AsyncSession, purpose: ModelPurpose = "main", *, timeout: float | None = None):
    """返回 (ChatModel, 模型标识)。用途未绑定时使用全局默认，再回退环境配置。"""
    if purpose == "embedding":
        raise ValueError("Embedding 请走现有向量服务")
    row = await bound_model(db, purpose)
    if row is None:
        row = await db.scalar(select(AiModelConfigModel).where(
            AiModelConfigModel.is_default.is_(True), AiModelConfigModel.status == 0, AiModelConfigModel.is_deleted.is_(False),
        ))
    model = build_chat_client(row, purpose, timeout=timeout)
    return model, row.model_name if row is not None else model_connection(None, purpose).name


def _target(row: AiModelConfigModel | None, source: str) -> ModelTarget | None:
    name = row.model_name if row is not None else settings.OPENAI_MODEL
    if not name or (row is None and not settings.OPENAI_API_KEY):
        return None
    provider = row.provider if row is not None else "openai"
    endpoint = row.base_url if row is not None else ""
    if not endpoint and provider != "anthropic":
        endpoint = settings.OPENAI_BASE_URL
    params = (row.params or {}) if row is not None else {}
    return ModelTarget(
        name=name,
        provider=provider,
        config_id=row.id if row is not None else None,
        endpoint=endpoint.rstrip("/"),
        build=lambda: build_chat_client(row),
        timeout_seconds=attempt_timeout(params),
        source=source,
        max_output_tokens=int(params["max_tokens"]) if params.get("max_tokens") is not None else None,
    )


def chat_route(models: dict[str, ModelTarget] | None, model, purpose: str, reason: str):
    if models is None:
        return model
    primary = models.get(purpose) or models.get("default")
    if primary is None:
        return None
    return ModelRoute(primary, purpose, reason, models.get("fallback"))


async def load_chat_models(db: AsyncSession) -> dict[str, ModelTarget]:
    """一条查询加载对话用途与默认配置，连接释放后按需创建模型客户端。"""
    rows = (await db.execute(
        select(AiModelConfigModel, AiModelBindingModel.purpose)
        .outerjoin(AiModelBindingModel, AiModelBindingModel.model_id == AiModelConfigModel.id)
        .where(AiModelConfigModel.status == 0, AiModelConfigModel.is_deleted.is_(False),
               or_(AiModelConfigModel.is_default.is_(True), AiModelBindingModel.purpose.in_(CHAT_PURPOSES)))
    )).all()
    models = {}
    for row, purpose in rows:
        if row.is_default and "default" not in models:
            models["default"] = _target(row, "global_default")
        if purpose in CHAT_PURPOSES:
            models[purpose] = _target(row, "binding")
    if "default" not in models:
        default = _target(None, "environment_default")
        if default is not None:
            models["default"] = default
    return models


async def load_system_prompt(db: AsyncSession) -> tuple[str, str]:
    """返回 (提示词, 模板编码)；未配置时使用通用默认提示词。"""
    row = await db.scalar(
        select(AiPromptTemplateModel).where(
            AiPromptTemplateModel.code == settings.AI_AGENT_SYSTEM_PROMPT_CODE,
            AiPromptTemplateModel.scene == "agent",
            AiPromptTemplateModel.status == 0,
            AiPromptTemplateModel.is_deleted.is_(False),
        )
    )
    if row is not None and row.content.strip():
        return row.content.strip(), row.code
    return DEFAULT_SYSTEM_PROMPT, ""
