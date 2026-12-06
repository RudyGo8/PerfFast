"""P8 组织绩效汇总：JSON 列统一为 JSONB，并同步字段注释

首版 P8 迁移用 `sa.JSON()` 建列，而模型统一使用 `JSONType`（PostgreSQL 下为 JSONB），
导致每次启动的 autogenerate 都想改列类型；同一批改动里还夹带快照表的索引差异，
被破坏性 DROP 守卫中止。这里把两个 JSON 列对齐到模型，并补齐列注释。

Revision ID: 20261216_p8_summary_jsonb
Revises: 20261215_p73b_contract_tracking
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261216_p8_summary_jsonb"
down_revision: str = "20261215_p73b_contract_tracking"
branch_labels = None
depends_on = None

SNAPSHOT_VERSION_COMMENT = "最近一次冻结快照版本（biz_perf_summary_snapshot.version）"
ARCHIVED_AT_COMMENT = "归档时间（归档后只读，管理员亦不可改）"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.alter_column(
        "biz_perf_summary",
        "evaluation_snapshot",
        type_=postgresql.JSONB(astext_type=sa.Text()),
        postgresql_using="evaluation_snapshot::jsonb",
    )
    op.alter_column(
        "biz_perf_summary_snapshot",
        "snapshot",
        type_=postgresql.JSONB(astext_type=sa.Text()),
        postgresql_using="snapshot::jsonb",
    )
    op.alter_column(
        "biz_perf_summary",
        "snapshot_version",
        comment=SNAPSHOT_VERSION_COMMENT,
        existing_type=sa.Integer(),
        existing_nullable=True,
    )
    op.alter_column(
        "biz_perf_summary",
        "archived_at",
        comment=ARCHIVED_AT_COMMENT,
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=True,
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.alter_column(
        "biz_perf_summary",
        "evaluation_snapshot",
        type_=sa.JSON(),
        postgresql_using="evaluation_snapshot::json",
    )
    op.alter_column(
        "biz_perf_summary_snapshot",
        "snapshot",
        type_=sa.JSON(),
        postgresql_using="snapshot::json",
    )
    op.alter_column(
        "biz_perf_summary",
        "snapshot_version",
        comment="最近一次冻结快照版本",
        existing_type=sa.Integer(),
        existing_nullable=True,
    )
    op.alter_column(
        "biz_perf_summary",
        "archived_at",
        comment="归档时间（归档后只读）",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=True,
    )
