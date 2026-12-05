"""AI 通用配置：模型接入与 Prompt 模板表

- `ai_model_config`：大模型接入配置，API Key 只存密文；
- `ai_prompt_template`：可复用 Prompt 模板。

Revision ID: 20261216_ai_config
Revises: 20261216_p8_summary_jsonb
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

from app.core.base_model import JSONType

revision: str = "20261216_ai_config"
down_revision: str = "20261216_p8_summary_jsonb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_model_config",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("name", sa.String(length=100), nullable=False, comment="配置名称（唯一）"),
        sa.Column("provider", sa.String(length=30), nullable=False, comment="提供方"),
        sa.Column("model_name", sa.String(length=200), nullable=False, comment="模型标识（如 gpt-4o）"),
        sa.Column("base_url", sa.String(length=500), nullable=False, comment="接口地址（空=提供方默认）"),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True, comment="API Key 密文（不返回明文）"),
        sa.Column("params", JSONType, nullable=False, comment="采样参数（temperature/max_tokens 等）"),
        sa.Column("is_default", sa.Boolean(), nullable=False, comment="是否默认模型（全局唯一）"),
        sa.Column("status", sa.Integer(), nullable=False, comment="状态（0启用 1停用）"),
        sa.Column("remark", sa.Text(), nullable=False, comment="备注"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_ai_model_config_name"),
        sa.CheckConstraint("NOT is_default OR (status = 0 AND NOT is_deleted)", name="ck_ai_model_config_default_active"),
        comment="AI 模型接入配置表",
    )
    for index_name, columns, unique in (
        ("ix_ai_model_config_id", ["id"], False),
        ("ix_ai_model_config_uuid", ["uuid"], True),
        ("ix_ai_model_config_is_deleted", ["is_deleted"], False),
        ("ix_ai_model_config_created_time", ["created_time"], False),
        ("ix_ai_model_config_created_id", ["created_id"], False),
        ("ix_ai_model_config_updated_id", ["updated_id"], False),
        ("ix_ai_model_config_deleted_id", ["deleted_id"], False),
        ("ix_ai_model_config_status_default", ["status", "is_default"], False),
        ("ix_ai_model_config_status_deleted", ["status", "is_deleted"], False),
        ("ix_ai_model_config_created_deleted", ["created_time", "is_deleted"], False),
    ):
        op.create_index(index_name, "ai_model_config", columns, unique=unique)

    if op.get_bind().dialect.name in {"postgresql", "sqlite"}:
        op.create_index(
            "uq_ai_model_config_single_default", "ai_model_config", ["is_default"], unique=True,
            postgresql_where=sa.text("is_default"), sqlite_where=sa.text("is_default"),
        )

    op.create_table(
        "ai_prompt_template",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("code", sa.String(length=100), nullable=False, comment="模板编码（唯一，英文小写）"),
        sa.Column("name", sa.String(length=200), nullable=False, comment="模板名称"),
        sa.Column("scene", sa.String(length=30), nullable=False, comment="使用场景"),
        sa.Column("content", sa.Text(), nullable=False, comment="模板内容（支持 {变量}）"),
        sa.Column("variables", JSONType, nullable=False, comment="变量名列表"),
        sa.Column("status", sa.Integer(), nullable=False, comment="状态（0启用 1停用）"),
        sa.Column("remark", sa.Text(), nullable=False, comment="备注"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_ai_prompt_template_code"),
        comment="AI Prompt 模板表",
    )
    for index_name, columns, unique in (
        ("ix_ai_prompt_template_id", ["id"], False),
        ("ix_ai_prompt_template_uuid", ["uuid"], True),
        ("ix_ai_prompt_template_is_deleted", ["is_deleted"], False),
        ("ix_ai_prompt_template_created_time", ["created_time"], False),
        ("ix_ai_prompt_template_created_id", ["created_id"], False),
        ("ix_ai_prompt_template_updated_id", ["updated_id"], False),
        ("ix_ai_prompt_template_deleted_id", ["deleted_id"], False),
        ("ix_ai_prompt_template_scene_status", ["scene", "status"], False),
        ("ix_ai_prompt_template_status_deleted", ["status", "is_deleted"], False),
        ("ix_ai_prompt_template_created_deleted", ["created_time", "is_deleted"], False),
    ):
        op.create_index(index_name, "ai_prompt_template", columns, unique=unique)


def downgrade() -> None:
    op.drop_table("ai_prompt_template")
    op.drop_table("ai_model_config")
