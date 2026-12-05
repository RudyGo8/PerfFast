"""AI 通用配置 · 请求/响应模型。"""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.base_schema import BaseSchema

ModelProvider = Literal["openai", "anthropic", "custom", "local"]
PromptScene = Literal["chat", "rag", "agent", "custom"]

PROMPT_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]*$")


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
