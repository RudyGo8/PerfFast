"""运行时模型与提示词加载：优先复用「模型配置 / Prompt 模板」，否则回退环境配置。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.modules.ai.config.model import AiModelConfigModel, AiPromptTemplateModel
from app.utils.crypto_util import CryptoUtil

# 通用默认提示词：不包含任何业务口径，业务规则由工具契约与证据册约束。
DEFAULT_SYSTEM_PROMPT = (
    "你是企业智能助手。回答只能基于本轮工具返回并经证据册核验的事实；"
    "证据不足时明确说明缺少什么，不要编造数字、来源或结论。"
)

OPENAI_COMPATIBLE_PROVIDERS = frozenset({"openai", "custom", "local"})


async def load_chat_model(db: AsyncSession):
    """返回 (ChatModel, 模型标识)：默认模型配置优先，缺失时回退 OPENAI_* 环境配置。"""
    from langchain_openai import ChatOpenAI

    row = await db.scalar(
        select(AiModelConfigModel).where(
            AiModelConfigModel.is_default.is_(True),
            AiModelConfigModel.status == 0,
            AiModelConfigModel.is_deleted.is_(False),
        )
    )
    params: dict = {}
    if row is not None:
        if row.provider not in OPENAI_COMPATIBLE_PROVIDERS:
            raise CustomException(msg=f"当前仅支持 OpenAI 兼容模型：{row.provider}", code=RET.BAD_REQUEST.code)
        model_name = row.model_name
        api_key = CryptoUtil.decrypt(row.api_key_encrypted) or settings.OPENAI_API_KEY
        base_url = row.base_url or settings.OPENAI_BASE_URL
        params = row.params or {}
    else:
        model_name = settings.OPENAI_MODEL
        api_key = settings.OPENAI_API_KEY
        base_url = settings.OPENAI_BASE_URL
    if not model_name or not api_key:
        raise CustomException(msg="未配置可用的 AI 模型：请设置默认模型配置或 OPENAI_MODEL/OPENAI_API_KEY", code=RET.BAD_REQUEST.code)
    options = {
        "model": model_name,
        "api_key": api_key,
        "base_url": base_url or None,
        "temperature": float(params.get("temperature", 0.2)),
        "timeout": settings.AI_HARNESS_TIMEOUT_SECONDS,
    }
    if params.get("max_tokens") is not None:
        options["max_tokens"] = int(params["max_tokens"])
    return ChatOpenAI(**options), model_name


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
