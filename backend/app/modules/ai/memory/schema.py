"""记忆接口契约与检索载荷。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MemoryKind = Literal["episodic", "semantic", "procedural"]
MemoryScope = Literal["personal", "dept", "org"]


class MemoryOutSchema(BaseModel):
    """对外记忆视图：不返回向量，来源与审批状态可追溯。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    memory_id: str
    kind: str
    scope: str
    owner_id: int
    dept_id: int | None = None
    title: str
    content: str
    structured: dict = Field(default_factory=dict)
    identity: dict = Field(default_factory=dict)
    source_type: str
    source_ref: dict = Field(default_factory=dict)
    source_version: str = ""
    trust_level: str
    status: str
    required_permissions: list[str] = Field(default_factory=list)
    confirmed_by: int | None = None
    confirmed_at: datetime | None = None
    expires_at: datetime | None = None
    version: int = 1
    superseded_by: str | None = None
    keywords: str = ""
    use_count: int = 0
    last_used_at: datetime | None = None
    audit: list[dict] = Field(default_factory=list)
    created_time: datetime
    updated_time: datetime


class MemoryQueryParam(BaseModel):
    kind: str | None = Field(default=None, description="记忆类型")
    scope: str | None = Field(default=None, description="作用域")
    status: str | None = Field(default=None, description="状态")
    keyword: str = Field(default="", max_length=100, description="标题/正文关键词")


class MemoryCreateSchema(BaseModel):
    """手工登记候选记忆；登记后仍需确认才会参与检索。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    content: str = Field(min_length=4, max_length=2000, description="记忆正文")
    title: str = Field(default="", max_length=200, description="标题；缺省取正文前 40 字")
    kind: MemoryKind = Field(default="semantic", description="记忆类型")
    scope: MemoryScope = Field(default="personal", description="作用域")
    structured: dict = Field(default_factory=dict, description="结构化元数据（业务对象、周期等）")
    source_type: str = Field(default="manual", max_length=32, description="来源类型")
    source_ref: dict = Field(default_factory=dict, description="来源引用")
    source_version: str = Field(default="", max_length=100, description="来源版本；关联业务对象时用于读时校验")
    required_permissions: list[str] = Field(default_factory=list, max_length=8, description="检索所需权限")
    expires_at: datetime | None = Field(default=None, description="有效期")

    @field_validator("required_permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        for item in value:
            parts = item.split(":")
            if len(parts) != 3 or not all(parts):
                raise ValueError("权限标识必须是三段式 模块:资源:操作")
        return list(dict.fromkeys(value))


class MemoryUpdateSchema(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, min_length=4, max_length=2000)
    expires_at: datetime | None = Field(default=None)
    clear_expiry: bool = Field(default=False, description="清除有效期")


class MemoryIdsSchema(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50, description="记忆标识列表")
    reason: str = Field(default="", max_length=200, description="撤销/删除原因")


class MemoryStatsOut(BaseModel):
    total: int
    candidate: int
    active: int
    by_scope: dict[str, int] = Field(default_factory=dict)
    by_kind: dict[str, int] = Field(default_factory=dict)


class MemoryTraceItem(BaseModel):
    """进入本轮上下文的记忆；Trace 与前端引用展示共用。"""

    memory_id: str
    title: str
    kind: str
    scope: str
    trust_level: str
    version: int
    score: float
    source_type: str = ""


class MemoryTrace(BaseModel):
    """记忆链路计量：检索、命中、注入与回答引用分开记录，不虚报使用量。"""

    retrieved: int = 0  # 作用域内加载的候选数
    matched: int = 0  # 相关性大于 0、进入排序的候选数
    injected: int = 0  # 实际渲染进本轮上下文的条数（受字符预算裁剪）
    filtered: int = 0  # 权限不足被过滤的条数
    source_invalid: int = 0  # 来源缺失/变更/无法验证而排除的条数
    cited: int = 0  # 回答正文中实际引用的条数
    tokens: int = 0
    vector_used: bool = False
    cited_ids: list[str] = Field(default_factory=list)
    items: list[MemoryTraceItem] = Field(default_factory=list)


class MemoryRecallItem(BaseModel):
    """只读召回结果：给个性化推荐等下游使用，不含向量与治理字段。"""

    memory_id: str
    title: str
    content: str
    kind: str
    scope: str
    trust_level: str
    version: int
    score: float = 0.0
    source_type: str = ""


class MemoryRecallOut(BaseModel):
    """召回结果与计量；空列表表示当前身份没有可用记忆。"""

    items: list[MemoryRecallItem] = Field(default_factory=list)
    trace: MemoryTrace = Field(default_factory=MemoryTrace)
