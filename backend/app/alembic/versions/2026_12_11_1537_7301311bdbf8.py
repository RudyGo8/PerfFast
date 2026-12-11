"""为现有模型配置增加 Fast、Main、Fallback、Embedding、Vision 用途绑定。"""

import sqlalchemy as sa
from alembic import op

revision = "7301311bdbf8"
down_revision = "a8182fd7e3cb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_model_binding",
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('fast', 'main', 'fallback', 'embedding', 'vision')",
            name=op.f("ck_ai_model_binding_ck_ai_model_binding_purpose"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["ai_model_config.id"], name=op.f("fk_ai_model_binding_model_id_ai_model_config"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("purpose", name=op.f("pk_ai_model_binding")),
    )
    op.create_index("ix_ai_model_binding_model_id", "ai_model_binding", ["model_id"])


def downgrade() -> None:
    op.drop_table("ai_model_binding")
