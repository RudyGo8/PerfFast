"""P7.2 合约自评：实际完成值、附件与指标库稳定 UUID

自评行补齐评价过程数据：
- `actual_value`：实际完成值（文本，保留单位/区间/多行口径）；
- `attachments`：附件引用（与数据合集同一存储约定，只保存引用）；
- `index_library_uuid`：签约快照中的指标库 UUID，供 P6 `data-collection-evidence/v1`
  精确匹配证据，指标改名/停用后仍可对账。

初审与校准分数不新增列：事实来源仍是 `biz_score_review.indicator_details`，
自评页只读回显，避免第二事实来源。

Revision ID: 20261215_p71_review_self_eval
Revises: 20261214_p61_operation_core
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261215_p71_review_self_eval"
down_revision: str = "20261214_p61_operation_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("biz_self_eval", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("index_library_uuid", sa.String(length=64), nullable=True, comment="指标库条目UUID快照（P6 证据匹配键）")
        )
        batch_op.add_column(
            sa.Column("actual_value", sa.Text(), nullable=False, server_default="", comment="实际完成值（文本，保留单位/区间/多行口径）")
        )
        batch_op.alter_column("actual_value", server_default=None)
        batch_op.add_column(
            sa.Column(
                "attachments",
                postgresql.JSONB(astext_type=sa.Text())
                .with_variant(sa.JSON(), "mysql")
                .with_variant(sa.JSON(), "sqlite"),
                nullable=True,
                comment="自评附件引用列表",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("biz_self_eval", schema=None) as batch_op:
        batch_op.drop_column("attachments")
        batch_op.drop_column("actual_value")
        batch_op.drop_column("index_library_uuid")
