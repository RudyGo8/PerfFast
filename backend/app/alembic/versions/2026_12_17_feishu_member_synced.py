"""飞书部门成员数增加已同步标记

Revision ID: 20261217_feishu_member_synced
Revises: 20261216_ai_config
Create Date: 2026-12-17 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_feishu_member_synced"
down_revision: str | None = "20261216_ai_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 存量镜像来自历史导入，成员数未知；默认 false，页面按「未同步」展示，不按 0 人统计。
    with op.batch_alter_table("biz_feishu_dept", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "member_count_synced",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
                comment="成员数是否由同步入参提供（false 表示未同步，不按 0 人展示）",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("biz_feishu_dept", schema=None) as batch_op:
        batch_op.drop_column("member_count_synced")
