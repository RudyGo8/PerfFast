"""制度知识库接口契约。"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.ai.knowledge.model import (
    CATEGORIES,
    DOCUMENT_SCOPES,
    DOCUMENT_STATUSES,
    SENSITIVITIES,
    STATUS_DRAFT,
)

ScopeType = Literal["org", "dept", "personal"]
DocumentStatus = Literal["draft", "effective", "superseded", "expired"]
Sensitivity = Literal["public", "internal", "restricted"]


class KnowledgeDocumentIn(BaseModel):
    """上传/更新制度的元数据；版本、生效时间与适用范围必须显式给出，不猜默认值。"""

    model_config = {"str_strip_whitespace": True}

    title: str = Field(default="", max_length=255, description="制度名称；留空取文件名")
    category: str = Field(default="other", max_length=32, description="制度类别")
    doc_no: str = Field(default="", max_length=64, description="制度文号，用于同文号版本隔离")
    version_label: str = Field(default="", max_length=32, description="版本标识，如 V2.0")
    effective_date: date | None = Field(default=None, description="生效日期")
    expiry_date: date | None = Field(default=None, description="失效日期")
    status: DocumentStatus = Field(default=STATUS_DRAFT, description="有效状态；草稿不参与现行制度回答")
    is_current: bool = Field(default=False, description="是否现行版本")
    scope_type: ScopeType = Field(default="org", description="适用范围类型")
    scope_ids: list[int] = Field(default_factory=list, max_length=200, description="部门/用户ID范围")
    required_permissions: list[str] = Field(default_factory=list, max_length=8, description="访问所需权限标识")
    sensitivity: Sensitivity = Field(default="internal", description="敏感级别；restricted 不送外部向量服务")
    supersedes: str = Field(default="", max_length=64, description="被替代的旧制度标识")

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        if value not in CATEGORIES:
            raise ValueError(f"制度类别必须是 {'、'.join(CATEGORIES)} 之一")
        return value

    @field_validator("required_permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        for item in value:
            parts = item.split(":")
            if len(parts) != 3 or not all(parts):
                raise ValueError("权限标识必须是三段式 模块:资源:操作")
        return list(dict.fromkeys(value))


class KnowledgeDocumentUpdate(BaseModel):
    """更新制度元数据；只传需要变更的字段。"""

    model_config = {"str_strip_whitespace": True}

    title: str | None = Field(default=None, max_length=255)
    category: str | None = Field(default=None, max_length=32)
    doc_no: str | None = Field(default=None, max_length=64)
    version_label: str | None = Field(default=None, max_length=32)
    effective_date: date | None = Field(default=None)
    expiry_date: date | None = Field(default=None)
    status: DocumentStatus | None = Field(default=None)
    is_current: bool | None = Field(default=None)
    scope_type: ScopeType | None = Field(default=None)
    scope_ids: list[int] | None = Field(default=None, max_length=200)
    required_permissions: list[str] | None = Field(default=None, max_length=8)
    sensitivity: Sensitivity | None = Field(default=None)

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is not None and value not in CATEGORIES:
            raise ValueError(f"制度类别必须是 {'、'.join(CATEGORIES)} 之一")
        return value


class KnowledgeDocumentOut(BaseModel):
    """文档视图：来源、版本、适用范围与索引状态全部可回溯。"""

    document_id: str
    title: str
    filename: str
    file_type: str = ""
    file_size: int = 0
    category: str = "other"
    doc_no: str = ""
    version_label: str = ""
    effective_date: str = ""
    expiry_date: str = ""
    status: str = STATUS_DRAFT
    is_current: bool = False
    scope_type: str = "org"
    scope_ids: list[int] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    sensitivity: str = "internal"
    parse_status: str = "pending"
    parse_error: str = ""
    parse_warnings: list[str] = Field(default_factory=list)
    parser: str = ""
    page_count: int = 0
    clause_count: int = 0
    char_count: int = 0
    vector_indexed: bool = False
    index_version: str = ""
    indexed_at: str = ""
    supersedes: str = ""
    superseded_by: str = ""
    created_by: int = 0
    audit: list[dict] = Field(default_factory=list)
    created_time: str = ""
    updated_time: str = ""


class KnowledgeDocumentListOut(BaseModel):
    documents: list[KnowledgeDocumentOut] = Field(default_factory=list)


class KnowledgeClauseOut(BaseModel):
    clause_id: str
    seq: int = 0
    clause_no: str = ""
    section_path: str = ""
    page_number: int = 0
    location: str = ""
    text: str = ""


class KnowledgeClauseListOut(BaseModel):
    items: list[KnowledgeClauseOut] = Field(default_factory=list)
    total: int = 0


class KnowledgeUploadOut(BaseModel):
    """上传结果：同步入库直接返回条款数，异步入库返回任务标识供轮询进度。"""

    document_id: str
    clauses: int = 0
    warnings: list[str] = Field(default_factory=list)
    vector_indexed: bool = False
    degraded: str = ""
    task_id: str = ""
    status: str = ""


class KnowledgeTaskOut(BaseModel):
    task_id: str = ""
    document_id: str = ""
    status: str = ""
    error: str = ""
    result: dict = Field(default_factory=dict)


class KnowledgeIndexOut(BaseModel):
    document_id: str
    clauses: int = 0
    warnings: list[str] = Field(default_factory=list)
    vector_indexed: bool = False
    degraded: str = ""
    skipped: bool = False


class KnowledgeSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="检索问题")
    top_k: int = Field(default=0, ge=0, le=20, description="召回条款数，0 表示用默认配置")
    category: str = Field(default="", max_length=32, description="限定制度类别")


class KnowledgeHitOut(BaseModel):
    document_id: str
    clause_id: str
    title: str
    filename: str
    category: str = ""
    version_label: str = ""
    effective_date: str = ""
    clause_no: str = ""
    section_path: str = ""
    page_number: int = 0
    location: str = ""
    text: str
    score: float
    indexed_at: str = ""


class KnowledgeConflictOut(BaseModel):
    category: str
    documents: list[dict] = Field(default_factory=list, description="并存的制度版本与适用范围")


class KnowledgeSearchOut(BaseModel):
    hits: list[KnowledgeHitOut] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    conflicts: list[KnowledgeConflictOut] = Field(default_factory=list)
    trace: dict = Field(default_factory=dict, description="检索计量：候选、降级原因与 Token 估算")


__all__ = [
    "DOCUMENT_SCOPES",
    "DOCUMENT_STATUSES",
    "SENSITIVITIES",
    "KnowledgeClauseListOut",
    "KnowledgeConflictOut",
    "KnowledgeDocumentIn",
    "KnowledgeDocumentListOut",
    "KnowledgeDocumentOut",
    "KnowledgeDocumentUpdate",
    "KnowledgeHitOut",
    "KnowledgeIndexOut",
    "KnowledgeSearchIn",
    "KnowledgeSearchOut",
    "KnowledgeTaskOut",
    "KnowledgeUploadOut",
]
