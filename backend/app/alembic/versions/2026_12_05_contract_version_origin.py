"""distinguish signing snapshots from historical backfill snapshots

`biz_contract_version.snapshot_origin`：
- `signing`：真实双方签署完成时写入的 V1 快照（默认值，历史存量视为签约快照）；
- `backfill`：历史已签约合约按当前目标重建的快照，不能当作签约时证据使用。

已有行如可识别为补齐数据（原因文字），同步修正来源，重复执行无副作用。

Revision ID: 20261205_contract_version_origin
Revises: 20261205_contract_field_perms
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_contract_version_origin"
down_revision: str = "20261205_contract_field_perms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("biz_contract_version", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "snapshot_origin",
                sa.String(length=20),
                server_default="signing",
                nullable=False,
                comment="快照来源（signing=真实签约时写入；backfill=历史重建）",
            )
        )
    op.execute(
        sa.text(
            """
            UPDATE biz_contract_version
            SET snapshot_origin = 'backfill'
            WHERE snapshot_origin = 'signing'
              AND reason LIKE '历史签约合约版本快照补齐%'
            """
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("biz_contract_version", schema=None) as batch_op:
        batch_op.drop_column("snapshot_origin")
