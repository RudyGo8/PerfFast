"""AI Agent 运行时请求/响应模型。"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema

SCENES = frozenset({"assistant", "floating", "workbench", "embedded", "strategy", "data"})


def _bounded_context(value: dict) -> dict:
    """页面上下文只接受小型结构化对象，避免客户端塞入超大载荷。

    场景标识在这里统一收敛：入口只能声明是哪个场景，未知值按完整问答页处理，
    身份、部门与周期等上下文仍由后端按登录会话重新校验。
    """
    import json

    if len(json.dumps(value, ensure_ascii=False)) > 4000:
        raise ValueError("页面上下文过大")
    scene = value.get("scene")
    return {**value, "scene": scene if isinstance(scene, str) and scene in SCENES else "assistant"}


class AgentSessionCreateSchema(BaseModel):
    """创建会话；标题为空时由首条用户消息生成。"""

    title: str = Field(default="", max_length=200, description="会话标题")
    page_context: dict = Field(default_factory=dict, description="页面上下文")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip()

    @field_validator("page_context")
    @classmethod
    def bounded_context(cls, value: dict) -> dict:
        return _bounded_context(value)


class AgentSessionUpdateSchema(BaseModel):
    """重命名或归档会话。"""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal[0, 1] | None = Field(default=None, description="0进行中 1已归档")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("会话标题不能为空")
        return value


class AgentMessageOutSchema(BaseSchema):
    """会话消息响应。"""

    session_id: str
    role: str
    content: str
    extra: dict = Field(default_factory=dict)


class AgentSessionOutSchema(BaseSchema):
    """会话响应；列表接口 messages 为空。"""

    session_id: str
    title: str = ""
    identity: dict = Field(default_factory=dict)
    page_context: dict = Field(default_factory=dict)
    context: dict = Field(default_factory=dict)
    status: int = 0
    last_active_time: Any = None
    message_count: int = 0
    messages: list[AgentMessageOutSchema] = Field(default_factory=list)


class AgentChatRequestSchema(BaseModel):
    """一轮对话请求。"""

    session_id: str = Field(..., min_length=1, max_length=64, description="会话标识")
    message: str = Field(..., min_length=1, max_length=20000, description="用户消息")
    page_context: dict = Field(default_factory=dict, description="本轮页面上下文")

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("消息内容不能为空")
        return value

    @field_validator("page_context")
    @classmethod
    def bounded_context(cls, value: dict) -> dict:
        return _bounded_context(value)


class AgentChatResponseSchema(BaseModel):
    """一轮对话的非流式结果。"""

    session_id: str
    answer: str = ""
    plan: list[dict] = Field(default_factory=list)
    artifacts: list[dict] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    verification: list[dict] = Field(default_factory=list)
    outcome: str = ""
    trace: dict = Field(default_factory=dict)
    budget: dict = Field(default_factory=dict)
    error: str | None = None


class AgentSuggestionRequestSchema(BaseModel):
    """快捷提问请求：只需要页面上下文，身份与权限取当前登录会话。"""

    page_context: dict = Field(default_factory=dict, description="页面上下文")

    @field_validator("page_context")
    @classmethod
    def bounded_context(cls, value: dict) -> dict:
        return _bounded_context(value)


class AgentSuggestionOutSchema(BaseModel):
    """一条快捷提问。"""

    id: str
    label: str
    prompt: str


class AgentSuggestionListOutSchema(BaseModel):
    """快捷提问列表；items 已按当前身份权限过滤。"""

    items: list[AgentSuggestionOutSchema] = Field(default_factory=list)


class AgentTaskCreateSchema(BaseModel):
    """创建持久 Agent 任务。"""

    session_id: str = Field(..., min_length=1, max_length=64, description="所属会话")
    message: str = Field(..., min_length=1, max_length=20000, description="任务请求")
    request_key: str | None = Field(default=None, max_length=128, description="会话内幂等键；留空由服务端生成")
    page_context: dict = Field(default_factory=dict, description="页面上下文快照")

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("任务请求不能为空")
        return value

    @field_validator("page_context")
    @classmethod
    def bounded_context(cls, value: dict) -> dict:
        return _bounded_context(value)


class AgentTaskOutSchema(BaseModel):
    """持久任务响应；字段与 TaskStore.serialize_task 对齐。"""

    model_config = ConfigDict(extra="allow")

    task_id: str
    owner_id: int
    username: str = ""
    session_id: str
    request_key: str = ""
    prompt: str = ""
    status: str
    generation: int = 0
    resolved_scope: dict = Field(default_factory=dict)
    steps: list = Field(default_factory=list)
    budget: dict = Field(default_factory=dict)
    result: dict | None = None
    approval: dict | None = None
    error: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    finished_at: str | None = None
    expires_at: str | None = None
