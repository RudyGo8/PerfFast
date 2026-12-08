"""AI Agent 运行时数据模型：会话与消息。

与业务表无关，只描述「谁在什么业务身份下、于哪个会话里说了什么」；
上下文与澄清状态放在会话的 ``context`` JSON 中，不额外建表。
"""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin


class AiAgentSessionModel(ModelMixin):
    """Agent 会话：按 owner + 业务身份隔离。"""

    __tablename__: str = "ai_agent_session"
    __table_args__ = (
        UniqueConstraint("session_id", name="uq_ai_agent_session_session_id"),
        Index("ix_ai_agent_session_owner_updated", "owner_id", "updated_time"),
        Index("ix_ai_agent_session_status_deleted", "status", "is_deleted"),
        Index("ix_ai_agent_session_created_deleted", "created_time", "is_deleted"),
        {"comment": "AI Agent 会话表"},
    )

    session_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="对外会话标识（UUID）")
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="会话所属用户ID")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="会话标题")
    identity: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="创建时生效的业务身份快照")
    page_context: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="页面上下文")
    context: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="澄清状态与上下文摘要")
    last_active_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="最近一轮时间（UTC）")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="状态（0进行中 1已归档）")
    # 会话执行锁：数据库级互斥，多 Worker 部署时防止同一会话被并发执行。
    lock_token: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="执行中的会话锁令牌")
    lock_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="会话锁过期时间（UTC，进程崩溃自动释放）")


class AiAgentMessageModel(ModelMixin):
    """会话消息：用户与助手各一条，附带本轮 Trace 与证据。"""

    __tablename__: str = "ai_agent_message"
    __table_args__ = (
        Index("ix_ai_agent_message_session", "session_id", "id"),
        Index("ix_ai_agent_message_owner_created", "owner_id", "created_time"),
        Index("ix_ai_agent_message_status_deleted", "status", "is_deleted"),
        Index("ix_ai_agent_message_created_deleted", "created_time", "is_deleted"),
        {"comment": "AI Agent 会话消息表"},
    )

    session_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="所属会话标识")
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="消息所属用户ID")
    role: Mapped[str] = mapped_column(String(20), nullable=False, comment="角色（user/assistant）")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="消息正文")
    extra: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="Trace、证据、计划与错误")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="状态（0正常）")
