"""backfill biz_strategy.year for imported history rows

旧库导入的战略主题没有年度（`year` 为 NULL），而战略树在选定年度时严格按
`year == 年度` 过滤，导致这些行在页面上完全不可见。按以下顺序回填：

1. 该战略下的一级策略季度监控记录里能解析出的最新年度；
2. 该战略没有任何跟踪记录、但全库跟踪记录只出现过唯一一个年度时，归入该年度；
3. 仍无法判断的行保持 NULL，沿用「待核实的历史行可为空」的约定。

只回填未删除的行，重复执行无副作用。

Revision ID: 20261206_strategy_year_backfill
Revises: 20261218_merge_agent_menu
Create Date: 2026-12-06
"""

import re
from collections.abc import Iterable

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_strategy_year_backfill"
down_revision: str = "20261218_merge_agent_menu"
branch_labels = None
depends_on = None

_PERIOD_YEAR = re.compile(r"^\s*(\d{4})")


def _years(periods: Iterable[str | None]) -> set[int]:
    return {
        int(match[1])
        for period in periods
        if (match := _PERIOD_YEAR.match(period or ""))
    }


def upgrade() -> None:
    bind = op.get_bind()
    tracking_periods = (
        bind.execute(
            sa.text(
                "SELECT DISTINCT period FROM biz_strategy_l1_tracking WHERE NOT is_deleted"
            )
        )
        .scalars()
        .all()
    )
    all_years = _years(tracking_periods)
    if not all_years:
        return
    shared_year = next(iter(all_years)) if len(all_years) == 1 else None

    strategy_ids = (
        bind.execute(
            sa.text(
                "SELECT id FROM biz_strategy WHERE year IS NULL AND NOT is_deleted ORDER BY id"
            )
        )
        .scalars()
        .all()
    )
    for strategy_id in strategy_ids:
        periods = (
            bind.execute(
                sa.text("""
                SELECT DISTINCT t.period
                FROM biz_strategy_l1 AS l1
                JOIN biz_strategy_l1_tracking AS t ON t.strategy_l1_id = l1.id AND NOT t.is_deleted
                WHERE l1.strategy_id = :strategy_id AND NOT l1.is_deleted
                """),
                {"strategy_id": strategy_id},
            )
            .scalars()
            .all()
        )
        years = _years(periods)
        year = max(years) if years else shared_year
        if year is None:
            continue
        bind.execute(
            sa.text("UPDATE biz_strategy SET year = :year WHERE id = :strategy_id"),
            {"year": year, "strategy_id": strategy_id},
        )


def downgrade() -> None:
    # 数据回填无法区分「回填值」与「人工填写值」，降级不做反向操作。
    pass
