"""制度知识库模型：文档登记表 + 结构化条款表。

- ``ai_knowledge_document`` 记录文件本体、版本、生效时间、适用范围、访问范围与索引状态；
  是否参与回答只看这张表的有效状态，不依赖向量库。
- ``ai_knowledge_clause`` 是按章节/条款切分的正文，关键词检索与原文引用都走这张表；
  稠密向量仍存在通用向量表 ``ai_vector_chunk``（关闭向量检索时整表跳过），因此
  Embedding 不可用时知识库退化为关键词检索，而不是整体不可用。
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin

# ── 文档有效状态：只有 effective 参与现行制度回答 ──
STATUS_DRAFT = "draft"
STATUS_EFFECTIVE = "effective"
STATUS_SUPERSEDED = "superseded"
STATUS_EXPIRED = "expired"
DOCUMENT_STATUSES = (STATUS_DRAFT, STATUS_EFFECTIVE, STATUS_SUPERSEDED, STATUS_EXPIRED)

# ── 解析/索引状态：与有效状态分开，避免「旧版本已失效但仍需可查」被误判 ──
PARSE_PENDING = "pending"
PARSE_RUNNING = "running"
PARSE_INDEXED = "indexed"
PARSE_FAILED = "failed"
PARSE_STATUSES = (PARSE_PENDING, PARSE_RUNNING, PARSE_INDEXED, PARSE_FAILED)

# ── 适用范围：与组织记忆同一套三级作用域口径 ──
SCOPE_ORG = "org"
SCOPE_DEPT = "dept"
SCOPE_PERSONAL = "personal"
DOCUMENT_SCOPES = (SCOPE_ORG, SCOPE_DEPT, SCOPE_PERSONAL)

# ── 敏感级别：restricted 文档不送外部 Embedding 服务 ──
SENSITIVITY_PUBLIC = "public"
SENSITIVITY_INTERNAL = "internal"
SENSITIVITY_RESTRICTED = "restricted"
SENSITIVITIES = (SENSITIVITY_PUBLIC, SENSITIVITY_INTERNAL, SENSITIVITY_RESTRICTED)

# 制度类别：与业务验收场景一一对应，新增类别不影响检索，只影响过滤与展示。
CATEGORIES = ("contract", "performance", "appraisal", "index", "approval", "other")

# 索引口径版本：分块规则或分词规则变化时递增，旧索引会被判定为需要重建。
INDEX_VERSION = "knowledge/v1"


class KnowledgeDocumentModel(ModelMixin):
    """一份制度文件：来源、版本、适用范围、访问范围与索引状态。"""

    __tablename__: str = "ai_knowledge_document"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_ai_knowledge_document_document_id"),
        Index("ix_ai_knowledge_document_tenant_hash", "tenant_id", "file_hash"),
        Index("ix_ai_knowledge_document_scope", "scope_type", "is_current", "status"),
        Index("ix_ai_knowledge_document_category", "category", "is_current"),
        {"comment": "AI 制度知识库文档登记表"},
    )

    document_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="对外文档标识（UUID）")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="knowledge", comment="租户/项目隔离标识")
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="制度名称")
    filename: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    file_type: Mapped[str] = mapped_column(String(20), nullable=False, default="", comment="文件类型")
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="文件内容哈希（去重）")
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="文件字节数")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="", comment="原始文件落盘路径")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other", comment="制度类别")
    doc_no: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="制度文号")
    version_label: Mapped[str] = mapped_column(String(32), nullable=False, default="", comment="版本标识（如 V2.0）")
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True, comment="生效日期")
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True, comment="失效日期")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_DRAFT, comment="有效状态")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否现行版本")
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, default=SCOPE_ORG, comment="适用范围类型")
    scope_ids: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="部门/用户范围ID")
    required_permissions: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="访问所需权限标识")
    sensitivity: Mapped[str] = mapped_column(
        String(16), nullable=False, default=SENSITIVITY_INTERNAL, comment="敏感级别（restricted 不送外部向量服务）"
    )
    parse_status: Mapped[str] = mapped_column(String(20), nullable=False, default=PARSE_PENDING, comment="解析/索引状态")
    parse_error: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="解析失败原因")
    parse_warnings: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="解析提示")
    parser: Mapped[str] = mapped_column(String(32), nullable=False, default="", comment="实际使用的解析器")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="最大页码")
    clause_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="条款数")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="正文字符数")
    vector_indexed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否已建稠密向量")
    index_version: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="索引口径版本")
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="最近索引时间")
    supersedes: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="替代的旧制度标识")
    superseded_by: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="被哪份新制度替代")
    created_by: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="上传人用户ID")
    audit: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="操作轨迹（最多 50 条）")


class KnowledgeClauseModel(ModelMixin):
    """按章节/条款切分的正文：条款编号、章节路径、页码与来源位置都在这里。"""

    __tablename__: str = "ai_knowledge_clause"
    __table_args__ = (
        UniqueConstraint("clause_id", name="uq_ai_knowledge_clause_clause_id"),
        Index("ix_ai_knowledge_clause_document_seq", "document_id", "seq"),
        {"comment": "AI 制度知识库条款表"},
    )

    clause_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="条款唯一标识（稳定哈希）")
    document_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="所属文档标识")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="knowledge", comment="租户/项目隔离标识")
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="文档内顺序")
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="来源页码，0 表示无页码")
    location: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="来源位置原文")
    section_path: Mapped[str] = mapped_column(String(512), nullable=False, default="", comment="章节路径（章/节）")
    clause_no: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="条款编号（如第十二条）")
    text: Mapped[str] = mapped_column(Text, nullable=False, comment="条款正文")
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="词项串（检索预筛，可重建）")
    terms: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="词项权重（检索打分）")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="正文字符数")
