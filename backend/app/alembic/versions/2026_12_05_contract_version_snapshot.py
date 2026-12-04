"""contract version snapshot and strategy target uniqueness

- `biz_contract.version_no`：当前冻结版本号，0 表示尚未签约冻结；
- `biz_contract_version`：签约时写入 V1 完整快照，后续合约调整追加 V2+（只追加不修改）；
- `biz_contract_target(contract_id, strategy_level2_id)` 战略行唯一索引：
  防止并发保存或历史数据导致同一二级策略重复带入；
- 审批时间轴按 `(contract_id, operated_time)` 建索引，避免详情页全表排序。

Revision ID: 20261205_contract_version
Revises: 4d586f8f8d6b
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261205_contract_version"
down_revision: str = "4d586f8f8d6b"
branch_labels = None
depends_on = None


def _dedupe_strategy_targets() -> None:
    """建唯一索引前清理重复战略行：同一合约同一二级策略只保留最早一行。"""
    conn = op.get_bind()
    duplicates = conn.execute(
        sa.text(
            """
            SELECT contract_id, strategy_level2_id, MIN(id) AS keep_id
            FROM biz_contract_target
            WHERE source = 'strategy'
              AND strategy_level2_id IS NOT NULL
              AND is_deleted = :deleted
            GROUP BY contract_id, strategy_level2_id
            HAVING COUNT(*) > 1
            """
        ),
        {"deleted": False},
    ).all()
    for contract_id, strategy_id, keep_id in duplicates:
        conn.execute(
            sa.text(
                """
                DELETE FROM biz_contract_target
                WHERE contract_id = :contract_id
                  AND strategy_level2_id = :strategy_id
                  AND source = 'strategy'
                  AND id <> :keep_id
                """
            ),
            {"contract_id": contract_id, "strategy_id": strategy_id, "keep_id": keep_id},
        )


def upgrade() -> None:
    with op.batch_alter_table("biz_contract", schema=None) as batch_op:
        batch_op.add_column(sa.Column("version_no", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="当前冻结版本号（0=未冻结）"))

    op.create_table(
        "biz_contract_version",
        sa.Column("contract_id", sa.Integer(), nullable=False, comment="合约ID"),
        sa.Column("version_no", sa.Integer(), nullable=False, comment="版本号（从 1 递增）"),
        sa.Column("version_type", sa.String(length=20), nullable=False, comment="版本类型（signed/amended）"),
        sa.Column("reason", sa.Text(), nullable=True, comment="版本原因（签约/调整说明）"),
        sa.Column("operator_name", sa.String(length=100), nullable=False, comment="操作人姓名快照"),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite"),
            nullable=False,
            comment="合约完整快照",
        ),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["biz_contract.id"],
            name=op.f("fk_biz_contract_version_contract_id_biz_contract"),
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_contract_version")),
        sa.UniqueConstraint("contract_id", "version_no", name="uq_biz_contract_version"),
        comment="经营合约版本表",
    )
    with op.batch_alter_table("biz_contract_version", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_biz_contract_version_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_deleted_id"), ["deleted_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_uuid"), ["uuid"], unique=True)
        batch_op.create_index(batch_op.f("ix_biz_contract_version_contract_id"), ["contract_id"], unique=False)
        batch_op.create_index("ix_biz_contract_version_contract", ["contract_id", "created_time"], unique=False)

    _dedupe_strategy_targets()
    with op.batch_alter_table("biz_contract_target", schema=None) as batch_op:
        batch_op.create_index(
            "uq_biz_contract_target_strategy",
            ["contract_id", "strategy_level2_id"],
            unique=True,
            postgresql_where=sa.text("source = 'strategy' AND NOT is_deleted"),
            sqlite_where=sa.text("source = 'strategy' AND NOT is_deleted"),
        )

    with op.batch_alter_table("biz_contract_approval", schema=None) as batch_op:
        batch_op.create_index("ix_biz_contract_approval_timeline", ["contract_id", "operated_time"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("biz_contract_approval", schema=None) as batch_op:
        batch_op.drop_index("ix_biz_contract_approval_timeline")
    with op.batch_alter_table("biz_contract_target", schema=None) as batch_op:
        batch_op.drop_index("uq_biz_contract_target_strategy")
    op.drop_table("biz_contract_version")
    with op.batch_alter_table("biz_contract", schema=None) as batch_op:
        batch_op.drop_column("version_no")
