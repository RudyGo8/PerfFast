"""合并 P4 并发自动迁移与运营菜单迁移的分支头。

Revision ID: 20261212_merge_p4_heads
Revises: f5d9fc58a582, 20261212_p6_ops_menu
Create Date: 2026-12-12 18:01:00

两个分支互不依赖：f5d9 链为结构自动迁移，p6_ops_menu 为菜单/授权数据迁移。
空迁移仅用于汇合 head，不改变任何表结构或数据。
"""
from typing import Sequence, Union

revision: str = "20261212_merge_p4_heads"
down_revision: Union[str, Sequence[str], None] = ("f5d9fc58a582", "20261212_p6_ops_menu")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
