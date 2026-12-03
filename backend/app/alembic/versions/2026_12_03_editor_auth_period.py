"""允许编制授权限定到考核周期。"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_editor_period"
down_revision = "20261203_unified_role_config"
branch_labels = None
depends_on = None

TABLE = "biz_editor_auth"
PERIOD_FK = "fk_biz_editor_auth_period_id_biz_period"


def upgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("period_id", sa.Integer(), nullable=True, comment="考核周期ID，空表示所有周期"))
        batch.add_column(
            sa.Column(
                "period_scope_id",
                sa.Integer(),
                sa.Computed("coalesce(period_id, 0)", persisted=True),
                nullable=False,
                comment="编制授权周期唯一键",
            )
        )
        batch.create_foreign_key(PERIOD_FK, "biz_period", ["period_id"], ["id"], ondelete="RESTRICT")
        batch.create_index("ix_biz_editor_auth_period_id", ["period_id"])
        batch.drop_constraint("uq_biz_editor_auth", type_="unique")
        batch.create_unique_constraint("uq_biz_editor_auth", ["dept_id", "user_id", "module", "period_scope_id"])


def downgrade() -> None:
    scoped = op.get_bind().scalar(sa.text("SELECT 1 FROM biz_editor_auth WHERE period_id IS NOT NULL LIMIT 1"))
    if scoped:
        raise RuntimeError("存在指定考核周期的编制授权，无法在保留授权边界的情况下回退")
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint("uq_biz_editor_auth", type_="unique")
        batch.drop_constraint(PERIOD_FK, type_="foreignkey")
        batch.drop_index("ix_biz_editor_auth_period_id")
        batch.drop_column("period_scope_id")
        batch.drop_column("period_id")
        batch.create_unique_constraint("uq_biz_editor_auth", ["dept_id", "user_id", "module"])
