"""AI 组织记忆：统一记忆表。

Revision ID: 20261223_ai_memory
Revises: 55528d71e70d
Create Date: 2026-12-23

只新增 ``ai_memory`` 一张表，不修改任何既有业务表。工作记忆继续复用
``ai_agent_session`` / ``ai_agent_message`` / Checkpoint，不在此重复存储。
存量库可能由启动自检先建过表：存在即跳过，降级只删除本表。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261223_ai_memory"
down_revision: str | None = "55528d71e70d"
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
    if getattr(op.get_context(), "as_sql", False):
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _create_memory_table() -> None:
    op.create_table(
        "ai_memory",
        sa.Column("memory_id", sa.String(length=64), nullable=False, comment="对外记忆标识（UUID）"),
        sa.Column("kind", sa.String(length=20), nullable=False, comment="记忆类型（episodic/semantic/procedural）"),
        sa.Column("scope", sa.String(length=20), nullable=False, comment="作用域（personal/dept/org）"),
        sa.Column("owner_id", sa.Integer(), nullable=False, comment="拥有者/提出者用户ID"),
        sa.Column("dept_id", sa.Integer(), nullable=True, comment="部门级记忆的部门ID"),
        sa.Column("title", sa.String(length=200), nullable=False, comment="记忆标题"),
        sa.Column("content", sa.Text(), nullable=False, comment="记忆正文"),
        sa.Column("structured", JSON_TYPE, nullable=False, comment="结构化元数据"),
        sa.Column("identity", JSON_TYPE, nullable=False, comment="创建时业务身份快照"),
        sa.Column("source_type", sa.String(length=32), nullable=False, comment="来源类型"),
        sa.Column("source_ref", JSON_TYPE, nullable=False, comment="来源引用（会话/任务/证据/文档）"),
        sa.Column("source_version", sa.String(length=100), nullable=False, comment="来源版本或内容哈希"),
        sa.Column("trust_level", sa.String(length=24), nullable=False, comment="可信等级"),
        sa.Column("status", sa.String(length=20), nullable=False, comment="状态"),
        sa.Column("required_permissions", JSON_TYPE, nullable=False, comment="检索所需的权限标识"),
        sa.Column("confirmed_by", sa.Integer(), nullable=True, comment="确认人用户ID"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True, comment="确认时间"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True, comment="有效期截止时间"),
        sa.Column("version", sa.Integer(), nullable=False, comment="内容版本号"),
        sa.Column("superseded_by", sa.String(length=64), nullable=True, comment="被哪条记忆替代"),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False, comment="去重键（作用域+内容哈希）"),
        sa.Column("keywords", sa.Text(), nullable=False, comment="关键词（检索用，可重建）"),
        sa.Column("embedding", JSON_TYPE, nullable=True, comment="稠密向量；不可用时为空"),
        sa.Column("audit", JSON_TYPE, nullable=False, comment="操作轨迹（最多保留 50 条）"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True, comment="最近被检索使用时间"),
        sa.Column("use_count", sa.Integer(), nullable=False, comment="被检索使用次数"),
        *_base_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_memory")),
        sa.UniqueConstraint("memory_id", name="uq_ai_memory_memory_id"),
        comment="AI 组织记忆表",
    )
    for name, columns, unique in (
        ("ix_ai_memory_id", ["id"], False),
        ("ix_ai_memory_uuid", ["uuid"], True),
        ("ix_ai_memory_is_deleted", ["is_deleted"], False),
        ("ix_ai_memory_created_time", ["created_time"], False),
        ("ix_ai_memory_owner_id", ["owner_id"], False),
        ("ix_ai_memory_dept_id", ["dept_id"], False),
        ("ix_ai_memory_owner_status", ["owner_id", "status"], False),
        ("ix_ai_memory_scope_dept_status", ["scope", "dept_id", "status"], False),
        ("ix_ai_memory_kind_status", ["kind", "status"], False),
        ("ix_ai_memory_dedupe", ["dedupe_key"], False),
        ("ix_ai_memory_status_deleted", ["status", "is_deleted"], False),
        ("ix_ai_memory_created_deleted", ["created_time", "is_deleted"], False),
    ):
        op.create_index(name, "ai_memory", columns, unique=unique)


def upgrade() -> None:
    if "ai_memory" not in _existing_tables():
        _create_memory_table()


def downgrade() -> None:
    if "ai_memory" in _existing_tables():
        op.drop_table("ai_memory")
