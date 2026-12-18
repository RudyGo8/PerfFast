"""P7.6 合约生命周期补齐：指标季度监控、合约归档标记

- 设计 §4.5 第二条线：被考核人对已签约指标按季度记录 `planContent / actualProgress /
  completionRate`，记录只追加、季度结束后锁定；新增 `biz_contract_tracking`
  （`revisions` 保存每次填报快照，主行只承载最新值）。
- 设计 §4.10.2/§4.10.3：管理员一键归档后合约只读；`biz_contract` 增加 `archived_at /
  archive_reason`。归属人变更复用合约甲乙双方字段，不新增表。
- 归档判定「已签约且考核完成」由服务层按 `biz_score_review.status='finalized'` 实时校验，
  不在迁移里回填历史归档，避免把未核定结果误标为归档。

Revision ID: 20261215_p73b_contract_tracking
Revises: 20261215_p73_review_field_perms
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_p73b_contract_tracking"
down_revision: str = "20261215_p73_review_field_perms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("biz_contract", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "archived_at",
                sa.DateTime(timezone=True),
                nullable=True,
                comment="归档时间（归档后只读）",
            )
        )
        batch_op.add_column(
            sa.Column("archive_reason", sa.Text(), nullable=True, comment="归档原因")
        )
        batch_op.create_index(
            "ix_biz_contract_archived_at", ["archived_at"], unique=False
        )

    op.create_table(
        "biz_contract_tracking",
        sa.Column(
            "id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"
        ),
        sa.Column(
            "uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"
        ),
        sa.Column("period_id", sa.Integer(), nullable=False, comment="考核周期ID"),
        sa.Column("dept_id", sa.Integer(), nullable=False, comment="考核部门ID"),
        sa.Column(
            "contract_id",
            sa.Integer(),
            nullable=False,
            comment="合约ID（只读快照来源）",
        ),
        sa.Column(
            "contract_target_id",
            sa.Integer(),
            nullable=False,
            comment="合约指标明细ID（稳定定位键）",
        ),
        sa.Column(
            "index_name", sa.String(length=500), nullable=False, comment="指标名称快照"
        ),
        sa.Column(
            "quarter",
            sa.String(length=10),
            nullable=False,
            comment="季度编码（如 2026Q3）",
        ),
        sa.Column(
            "plan_content",
            sa.Text(),
            nullable=False,
            server_default="",
            comment="季度计划",
        ),
        sa.Column(
            "actual_progress",
            sa.Text(),
            nullable=False,
            server_default="",
            comment="实际进展",
        ),
        sa.Column(
            "completion_rate",
            sa.Numeric(precision=5, scale=2),
            nullable=True,
            comment="完成率（0-100）",
        ),
        sa.Column(
            "revisions", sa.JSON(), nullable=True, comment="历史填报快照（只追加）"
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="draft",
            comment="状态（draft/submitted/locked）",
        ),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="最近提交时间",
        ),
        sa.Column(
            "locked_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="锁定时间（季度结束后只读）",
        ),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            nullable=False,
            comment="是否已删除(0:未删除 1:已删除)",
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="更新时间",
        ),
        sa.Column(
            "deleted_time",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="删除时间",
        ),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(
            ["period_id"], ["biz_period.id"], ondelete="CASCADE", onupdate="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["dept_id"], ["sys_dept.id"], ondelete="CASCADE", onupdate="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"], ["biz_contract.id"], ondelete="CASCADE", onupdate="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["contract_target_id"],
            ["biz_contract_target.id"],
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "contract_target_id",
            "quarter",
            name="uq_biz_contract_tracking_target_quarter",
        ),
        comment="合约指标季度监控表",
    )
    for name, columns, unique in (
        ("ix_biz_contract_tracking_uuid", ["uuid"], True),
        ("ix_biz_contract_tracking_id", ["id"], False),
        ("ix_biz_contract_tracking_period_id", ["period_id"], False),
        ("ix_biz_contract_tracking_dept_id", ["dept_id"], False),
        ("ix_biz_contract_tracking_contract_id", ["contract_id"], False),
        ("ix_biz_contract_tracking_contract_target_id", ["contract_target_id"], False),
        ("ix_biz_contract_tracking_quarter", ["quarter"], False),
        ("ix_biz_contract_tracking_status", ["status"], False),
        ("ix_biz_contract_tracking_is_deleted", ["is_deleted"], False),
        ("ix_biz_contract_tracking_created_id", ["created_id"], False),
        ("ix_biz_contract_tracking_updated_id", ["updated_id"], False),
        ("ix_biz_contract_tracking_deleted_id", ["deleted_id"], False),
        ("ix_biz_contract_tracking_created_time", ["created_time"], False),
        (
            "ix_biz_contract_tracking_period_dept",
            ["period_id", "dept_id", "quarter"],
            False,
        ),
    ):
        op.create_index(name, "biz_contract_tracking", columns, unique=unique)


def downgrade() -> None:
    op.drop_table("biz_contract_tracking")
    with op.batch_alter_table("biz_contract", schema=None) as batch_op:
        batch_op.drop_index("ix_biz_contract_archived_at")
        batch_op.drop_column("archive_reason")
        batch_op.drop_column("archived_at")
