"""Add the account session revision.

Revision ID: 20261202_auth_revision
Revises: 89711e71e08d
"""

import sqlalchemy as sa
from alembic import op

revision = "20261202_auth_revision"
down_revision = "89711e71e08d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sys_user",
        sa.Column("auth_revision", sa.Integer(), server_default="0", nullable=False, comment="账号会话版本"),
    )


def downgrade() -> None:
    op.drop_column("sys_user", "auth_revision")
