"""P4 战略与策略管理：回填三张主表的存量编号。

Revision ID: 20261225_p4_code_backfill
Revises: 145549625731
Create Date: 2026-12-25

`code` 列与唯一索引由 145549625731 建好，但存量行编号全空，页面与导入都无法按编号定位。
这里只补数据：按年度分组、按 (sort_order, id) 顺延生成 S-26-01 / L1-26-01 / L2-26-01，
已有编号的行与年度未知的行不动。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_p4_code_backfill"
down_revision: str | None = "145549625731"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

strategy = sa.table(
    "biz_strategy",
    sa.column("id", sa.Integer),
    sa.column("year", sa.Integer),
    sa.column("sort_order", sa.Integer),
    sa.column("code", sa.String),
    sa.column("is_deleted", sa.Boolean),
)
level1 = sa.table(
    "biz_strategy_l1",
    sa.column("id", sa.Integer),
    sa.column("strategy_id", sa.Integer),
    sa.column("sort_order", sa.Integer),
    sa.column("code", sa.String),
    sa.column("is_deleted", sa.Boolean),
)
level2 = sa.table(
    "biz_strategy_l2",
    sa.column("id", sa.Integer),
    sa.column("level1_id", sa.Integer),
    sa.column("sort_order", sa.Integer),
    sa.column("code", sa.String),
    sa.column("is_deleted", sa.Boolean),
)


def upgrade() -> None:
    bind = op.get_bind()
    parent = level1.join(strategy, strategy.c.id == level1.c.strategy_id)
    queries = (
        (
            "S",
            strategy,
            sa.select(strategy.c.id, strategy.c.year)
            .where(strategy.c.is_deleted.is_(False), strategy.c.year.is_not(None), strategy.c.code.is_(None))
            .order_by(strategy.c.year, strategy.c.sort_order, strategy.c.id),
        ),
        (
            "L1",
            level1,
            sa.select(level1.c.id, strategy.c.year)
            .select_from(parent)
            .where(level1.c.is_deleted.is_(False), strategy.c.year.is_not(None), level1.c.code.is_(None))
            .order_by(strategy.c.year, strategy.c.sort_order, level1.c.sort_order, level1.c.id),
        ),
        (
            "L2",
            level2,
            sa.select(level2.c.id, strategy.c.year)
            .select_from(level2.join(parent, level1.c.id == level2.c.level1_id))
            .where(level2.c.is_deleted.is_(False), strategy.c.year.is_not(None), level2.c.code.is_(None))
            .order_by(
                strategy.c.year, strategy.c.sort_order, level1.c.sort_order, level2.c.sort_order, level2.c.id
            ),
        ),
    )
    for prefix, table, stmt in queries:
        seq: dict[int, int] = {}
        updates = []
        for row_id, year in bind.execute(stmt):
            seq[year] = seq.get(year, 0) + 1
            updates.append({"row_id": row_id, "code": f"{prefix}-{year % 100:02d}-{seq[year]:02d}"})
        if updates:
            # 参数名不能复用列名 id：SQLAlchemy 会把它当成 SET 列表里的自动绑定参数
            bind.execute(
                table.update().where(table.c.id == sa.bindparam("row_id")).values(code=sa.bindparam("code")),
                updates,
            )


def downgrade() -> None:
    """数据回填不回收：清空编号会连同后续人工维护的编号一起抹掉。"""
