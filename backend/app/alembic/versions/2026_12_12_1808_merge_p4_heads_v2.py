"""再次汇合 P4 并发迁移头（运营菜单授权迁移与结构迁移并行）。

Revision ID: 20261212_merge_p4_heads_v2
Revises: 20261212_merge_p4_heads, 20261212_p6_ops_menu_grants
Create Date: 2026-12-12 18:08:00

空迁移，仅用于汇合 head；不改变表结构或数据。
"""
from typing import Sequence, Union

revision: str = "20261212_merge_p4_heads_v2"
down_revision: Union[str, Sequence[str], None] = (
    "20261212_merge_p4_heads",
    "20261212_p6_ops_menu_grants",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
