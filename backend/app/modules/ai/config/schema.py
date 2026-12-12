"""AI 通用配置 · 请求/响应模型。"""

import re
from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.base_schema import BaseSchema

ModelProvider = Literal["openai", "anthropic", "custom", "local"]
ModelPurpose = Literal["fast", "main", "fallback", "embedding", "vision"]
PromptScene = Literal["chat", "rag", "agent", "custom"]

PROMPT_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]*$")
THINKING_PROTOCOLS = {"auto", "adaptive", "enable_thinking", "deepseek", "reasoning_effort", "none"}


def _validate_model_params(value: dict | None) -> dict | None:
    if value is None:
        return None
    mode = value.get("thinking_mode")
    protocol = value.get("thinking_protocol")
    timeout = value.get("timeout_seconds")
    if mode is not None and mode not in ("off", "on"):
        raise ValueError("思考模式必须为 off 或 on")
    if protocol is not None and (not isinstance(protocol, str) or protocol not in THINKING_PROTOCOLS):
        raise ValueError("未知思考协议")
    if timeout is not None and (type(timeout) not in (int, float) or not isfinite(timeout) or not 1 <= timeout <= 180):
        raise ValueError("单次模型超时须为 1 到 180 秒")
    return value


class AiModelConfigQueryParam(BaseModel):
    """模型配置查询条件。"""

    keyword: str | None = Field(default=None, max_length=200, description="名称/模型标识关键字")
    provider: ModelProvider | None = Field(default=None, description="提供方")
    status: int | None = Field(default=None, ge=0, le=1, description="状态（0启用 1停用）")
    is_default: bool | None = Field(default=None, description="只看默认模型")


class AiModelConfigCreateSchema(BaseModel):
    """新增模型配置；`api_key` 明文只进不出。"""

    name: str = Field(..., min_length=1, max_length=100, description="配置名称（唯一）")
    provider: ModelProvider = Field(default="openai", description="提供方")
    model_name: str = Field(..., min_length=1, max_length=200, description="模型标识")
    base_url: str = Field(default="", max_length=500, description="接口地址")
    api_key: str | None = Field(default=None, max_length=2000, description="API Key（写入后不可回读）")
    params: dict = Field(default_factory=dict, description="采样参数")
    is_default: bool = Field(default=False, description="是否设为默认模型")
    status: int = Field(default=0, ge=0, le=1, description="状态（0启用 1停用）")
    remark: str = Field(default="", max_length=2000, description="备注")
    _validate_params = field_validator("params")(_validate_model_params)


class AiModelConfigUpdateSchema(BaseModel):
    """修改模型配置；`api_key` 省略=保持不变，空字符串=清除。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider: ModelProvider | None = None
    model_name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=2000)
    params: dict | None = None
    is_default: bool | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=2000)
    _validate_params = field_validator("params")(_validate_model_params)


class AiModelConfigOutSchema(BaseSchema):
    """模型配置响应：只暴露密钥是否已配置。"""

    name: str = Field(description="配置名称")
    provider: str = Field(description="提供方")
    model_name: str = Field(description="模型标识")
    base_url: str = Field(default="", description="接口地址")
    api_key_masked: str = Field(default="", description="密钥展示（未配置为空，已配置为掩码）")
    params: dict = Field(default_factory=dict, description="采样参数")
    is_default: bool = Field(default=False, description="是否默认模型")
    status: int = Field(default=0, description="状态（0启用 1停用）")
    remark: str = Field(default="", description="备注")


class ModelBindingIn(BaseModel):
    purposes: set[ModelPurpose] = Field(max_length=5)


class ModelBindingOut(BaseModel):
    purpose: ModelPurpose
    model_id: int
    name: str
    model_name: str


class EffectiveModelOut(BaseModel):
    purpose: ModelPurpose
    model_name: str
    source: str
    model_id: int | None
    env_fields: list[str]
    thinking_mode: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    timeout_seconds: float | None = None


class ModelProbeOut(BaseModel):
    ok: bool
    model_name: str
    duration_ms: int
    reason: str = ""


class ModelUsageOut(BaseModel):
    model_id: int | None
    model: str
    purpose: str
    calls: int
    successes: int
    fallbacks: int
    p50_ms: float
    p95_ms: float
    total_tokens: int
    measured_tokens: int


class AiPromptTemplateQueryParam(BaseModel):
    """Prompt 模板查询条件。"""

    keyword: str | None = Field(default=None, max_length=200, description="编码/名称关键字")
    scene: PromptScene | None = Field(default=None, description="使用场景")
    status: int | None = Field(default=None, ge=0, le=1, description="状态（0启用 1停用）")


class AiPromptTemplateCreateSchema(BaseModel):
    """新增 Prompt 模板。"""

    code: str = Field(..., min_length=1, max_length=100, description="模板编码（唯一）")
    name: str = Field(..., min_length=1, max_length=200, description="模板名称")
    scene: PromptScene = Field(default="chat", description="使用场景")
    content: str = Field(default="", max_length=20000, description="模板内容")
    variables: list[str] = Field(default_factory=list, description="变量名列表")
    status: int = Field(default=0, ge=0, le=1, description="状态")
    remark: str = Field(default="", max_length=2000, description="备注")

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if not PROMPT_CODE_PATTERN.fullmatch(value):
            raise ValueError("模板编码只能包含小写字母、数字、下划线、点和连字符，且以字母开头")
        return value


class AiPromptTemplateUpdateSchema(BaseModel):
    """修改 Prompt 模板；编码创建后不建议变更。"""

    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    scene: PromptScene | None = None
    content: str | None = Field(default=None, max_length=20000)
    variables: list[str] | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=2000)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None) -> str | None:
        if value is not None and not PROMPT_CODE_PATTERN.fullmatch(value):
            raise ValueError("模板编码只能包含小写字母、数字、下划线、点和连字符，且以字母开头")
        return value


class AiPromptTemplateOutSchema(BaseSchema):
    """Prompt 模板响应。"""

    code: str = Field(description="模板编码")
    name: str = Field(description="模板名称")
    scene: str = Field(default="chat", description="使用场景")
    content: str = Field(default="", description="模板内容")
    variables: list[str] = Field(default_factory=list, description="变量名列表")
    status: int = Field(default=0, description="状态（0启用 1停用）")
    remark: str = Field(default="", description="备注")
