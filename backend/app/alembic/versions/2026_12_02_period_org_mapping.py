"""Store personnel mappings and mapping-owned grants by period."""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261202_period_org_mapping"
down_revision = "d2b576c4898c"
branch_labels = None
depends_on = None

ROLE_NAMES = (
    ("hrbp", "人力BP"),
    ("dept_head", "部门负责人"),
    ("emt", "分管EMT"),
    ("contract_party_a", "签约甲方"),
)


def upgrade() -> None:
    with op.batch_alter_table("sys_user") as batch:
        batch.add_column(sa.Column("employee_no", sa.String(64), nullable=True, comment="人员工号（保留前导零）"))
        batch.add_column(sa.Column("feishu_open_id", sa.String(64), nullable=True, comment="管理员核验的飞书 Open ID"))
        batch.create_index("ix_sys_user_employee_no", ["employee_no"], unique=True)
        batch.create_index("ix_sys_user_feishu_open_id", ["feishu_open_id"], unique=True)
    roles = sa.table(
        "sys_role",
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("order", sa.Integer()),
        sa.column("status", sa.Integer()),
        sa.column("data_scope", sa.Integer()),
        sa.column("is_deleted", sa.Boolean()),
        sa.column("uuid", sa.String()),
        sa.column("created_time", sa.DateTime(timezone=True)),
        sa.column("updated_time", sa.DateTime(timezone=True)),
    )
    bind = op.get_bind()
    existing = set(bind.scalars(sa.select(roles.c.code)))
    # Fresh installations run the full seed after migrations. Seeding now would suppress all default roles.
    if existing:
        now = datetime.now(UTC)
        for order, (code, name) in enumerate(ROLE_NAMES, start=90):
            if code not in existing:
                bind.execute(
                    sa.insert(roles).values(
                        code=code,
                        name=name,
                        order=order,
                        status=0,
                        data_scope=1,
                        is_deleted=False,
                        uuid=str(uuid4()),
                        created_time=now,
                        updated_time=now,
                    )
                )


def downgrade() -> None:
    with op.batch_alter_table("sys_user") as batch:
        batch.drop_index("ix_sys_user_feishu_open_id")
        batch.drop_index("ix_sys_user_employee_no")
        batch.drop_column("feishu_open_id")
        batch.drop_column("employee_no")
    # Keep role identities and any manually assigned role or menu associations.
