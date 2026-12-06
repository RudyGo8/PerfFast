"""AI Agent 运行时：会话与消息表。

Revision ID: fa5bf4821099
Revises: 20261218_drop_agno
Create Date: 2026-12-18

会话保存 owner 与业务身份快照，消息保存本轮 Trace、计划与证据；
不修改任何既有业务表。迁移对「表已被启动自检创建」的存量库保持幂等，
降级只删除本次新增的两张表。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "fa5bf4821099"
down_revision: str | None = "20261218_drop_agno"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite")


def _base_columns() -> list[sa.Column]:
    """与 ModelMixin 对齐的公共列。"""
    return [
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
    ]


def _existing_tables() -> set[str]:
    """存量库可能由启动自检先建过表；存在即跳过，避免重复建表。

    离线生成 SQL 时没有可检查的连接，按「全新库」输出建表语句。
    """
    if getattr(op.get_context(), "as_sql", False):
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _create_session_table() -> None:
    op.create_table(
        "ai_agent_session",
        sa.Column("session_id", sa.String(length=64), nullable=False, comment="对外会话标识（UUID）"),
        sa.Column("owner_id", sa.Integer(), nullable=False, comment="会话所属用户ID"),
        sa.Column("title", sa.String(length=200), nullable=False, comment="会话标题"),
        sa.Column("identity", JSON_TYPE, nullable=False, comment="创建时生效的业务身份快照"),
        sa.Column("page_context", JSON_TYPE, nullable=False, comment="页面上下文"),
        sa.Column("context", JSON_TYPE, nullable=False, comment="澄清状态与上下文摘要"),
        sa.Column("last_active_time", sa.DateTime(timezone=True), nullable=False, comment="最近一轮时间（UTC）"),
        sa.Column("status", sa.Integer(), nullable=False, comment="状态（0进行中 1已归档）"),
        *_base_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_agent_session")),
        sa.UniqueConstraint("session_id", name="uq_ai_agent_session_session_id"),
        comment="AI Agent 会话表",
    )
    for name, columns, unique in (
        ("ix_ai_agent_session_id", ["id"], False),
        ("ix_ai_agent_session_uuid", ["uuid"], True),
        ("ix_ai_agent_session_is_deleted", ["is_deleted"], False),
        ("ix_ai_agent_session_created_time", ["created_time"], False),
        ("ix_ai_agent_session_owner_id", ["owner_id"], False),
        ("ix_ai_agent_session_owner_updated", ["owner_id", "updated_time"], False),
        ("ix_ai_agent_session_status_deleted", ["status", "is_deleted"], False),
        ("ix_ai_agent_session_created_deleted", ["created_time", "is_deleted"], False),
    ):
        op.create_index(name, "ai_agent_session", columns, unique=unique)


def _create_message_table() -> None:
    op.create_table(
        "ai_agent_message",
        sa.Column("session_id", sa.String(length=64), nullable=False, comment="所属会话标识"),
        sa.Column("owner_id", sa.Integer(), nullable=False, comment="消息所属用户ID"),
        sa.Column("role", sa.String(length=20), nullable=False, comment="角色（user/assistant）"),
        sa.Column("content", sa.Text(), nullable=False, comment="消息正文"),
        sa.Column("extra", JSON_TYPE, nullable=False, comment="Trace、证据、计划与错误"),
        sa.Column("status", sa.Integer(), nullable=False, comment="状态（0正常）"),
        *_base_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_agent_message")),
        comment="AI Agent 会话消息表",
    )
    for name, columns, unique in (
        ("ix_ai_agent_message_id", ["id"], False),
        ("ix_ai_agent_message_uuid", ["uuid"], True),
        ("ix_ai_agent_message_is_deleted", ["is_deleted"], False),
        ("ix_ai_agent_message_created_time", ["created_time"], False),
        ("ix_ai_agent_message_owner_id", ["owner_id"], False),
        ("ix_ai_agent_message_session", ["session_id", "id"], False),
        ("ix_ai_agent_message_owner_created", ["owner_id", "created_time"], False),
        ("ix_ai_agent_message_status_deleted", ["status", "is_deleted"], False),
        ("ix_ai_agent_message_created_deleted", ["created_time", "is_deleted"], False),
    ):
        op.create_index(name, "ai_agent_message", columns, unique=unique)


def upgrade() -> None:
    existing = _existing_tables()
    if "ai_agent_session" not in existing:
        _create_session_table()
    if "ai_agent_message" not in existing:
        _create_message_table()


def downgrade() -> None:
    existing = _existing_tables()
    if "ai_agent_message" in existing:
        op.drop_table("ai_agent_message")
    if "ai_agent_session" in existing:
        op.drop_table("ai_agent_session")
