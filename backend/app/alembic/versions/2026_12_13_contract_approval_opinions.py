"""经营合约审批流水追加逐条意见快照

四列审批意见（初审/分管EMT/COO/CEO）只保留最新值，驳回重提后会被同列覆盖。
审批流水新增 `opinions`，按节点追加本次写入的逐条意见，历史轮次仍可追溯。

Revision ID: 20261213_contract_opinions
Revises: 20261205_contract_version_origin
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261213_contract_opinions"
down_revision: str = "20261205_contract_version_origin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("biz_contract_approval", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "opinions",
                postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite"),
                nullable=True,
                comment="本节点逐条审批意见快照",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("biz_contract_approval", schema=None) as batch_op:
        batch_op.drop_column("opinions")
