"""组织记忆模型。

一张最小记忆表承载三类可沉淀记忆（情景/语义/程序）。工作记忆不落库：
当前任务与会话上下文复用 ``ai_agent_session`` / ``ai_agent_message`` / Checkpoint。
"""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin

KIND_EPISODIC = "episodic"
KIND_SEMANTIC = "semantic"
KIND_PROCEDURAL = "procedural"
MEMORY_KINDS = (KIND_EPISODIC, KIND_SEMANTIC, KIND_PROCEDURAL)

SCOPE_PERSONAL = "personal"
SCOPE_DEPT = "dept"
SCOPE_ORG = "org"
MEMORY_SCOPES = (SCOPE_PERSONAL, SCOPE_DEPT, SCOPE_ORG)

STATUS_CANDIDATE = "candidate"
STATUS_ACTIVE = "active"
STATUS_STALE = "stale"
STATUS_EXPIRED = "expired"
STATUS_SUPERSEDED = "superseded"
STATUS_REVOKED = "revoked"
STATUS_REJECTED = "rejected"
MEMORY_STATUSES = (
    STATUS_CANDIDATE,
    STATUS_ACTIVE,
    STATUS_STALE,
    STATUS_EXPIRED,
    STATUS_SUPERSEDED,
    STATUS_REVOKED,
    STATUS_REJECTED,
)
# 只有 active 记忆参与检索；其余状态保留用于审计与治理。
RETRIEVABLE_STATUSES = (STATUS_ACTIVE,)

TRUST_MODEL_CANDIDATE = "model_candidate"
TRUST_RULE_DERIVED = "rule_derived"
TRUST_USER_CONFIRMED = "user_confirmed"
TRUST_ADMIN_CONFIRMED = "admin_confirmed"
MEMORY_TRUST_LEVELS = (TRUST_MODEL_CANDIDATE, TRUST_RULE_DERIVED, TRUST_USER_CONFIRMED, TRUST_ADMIN_CONFIRMED)

SOURCE_USER_STATEMENT = "user_statement"
SOURCE_MANUAL = "manual"
SOURCE_TASK = "task"


class AiMemoryModel(ModelMixin):
    """一条组织记忆：内容、作用域、来源、可信等级与确认状态。"""

    __tablename__: str = "ai_memory"
    __table_args__ = (
        UniqueConstraint("memory_id", name="uq_ai_memory_memory_id"),
        Index("ix_ai_memory_owner_status", "owner_id", "status"),
        Index("ix_ai_memory_scope_dept_status", "scope", "dept_id", "status"),
        Index("ix_ai_memory_kind_status", "kind", "status"),
        Index("ix_ai_memory_dedupe", "dedupe_key"),
        {"comment": "AI 组织记忆表"},
    )

    memory_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="对外记忆标识（UUID）")
    kind: Mapped[str] = mapped_column(String(20), nullable=False, comment="记忆类型（episodic/semantic/procedural）")
    scope: Mapped[str] = mapped_column(String(20), nullable=False, comment="作用域（personal/dept/org）")
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="拥有者/提出者用户ID")
    dept_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="部门级记忆的部门ID")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="记忆标题")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="记忆正文")
    structured: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="结构化元数据")
    identity: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="创建时业务身份快照")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="来源类型")
    source_ref: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="来源引用（会话/任务/证据/文档）")
    source_version: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="来源版本或内容哈希")
    trust_level: Mapped[str] = mapped_column(String(24), nullable=False, comment="可信等级")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_CANDIDATE, comment="状态")
    required_permissions: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="检索所需的权限标识")
    confirmed_by: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="确认人用户ID")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="确认时间")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="有效期截止时间")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="内容版本号")
    superseded_by: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="被哪条记忆替代")
    dedupe_key: Mapped[str] = mapped_column(String(128), nullable=False, comment="去重键（作用域+内容哈希）")
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="关键词（检索用，可重建）")
    embedding: Mapped[list | None] = mapped_column(JSONType, nullable=True, comment="稠密向量；不可用时为空")
    audit: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="操作轨迹（最多保留 50 条）")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="最近被检索使用时间")
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="被检索使用次数")
