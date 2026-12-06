"""P8.1 组织绩效汇总：稳定关联字段与结果快照表

- `biz_perf_summary` 增加 `contract_id/contract_uuid/score_review_id/presentation_score_id`
  四个稳定引用与 `evaluation_snapshot`（P7 评价结果输出契约快照），重算时固化本次使用的
  合约与评价结果，后续合约调整/评价重跑不回写已核定结果；
- 增加 `snapshot_version/archived_at`，归档后按版本回看且任何入口只读；
- 新增 `biz_perf_summary_snapshot`：每次 COO/CEO 核定、归档、人工冻结追加一条 JSON 快照
  （参考 Frappe Version / OpenMetadata entityHistory），历史版本只追加不修改；
- 汇总列表/统计共用 `(period_id, org_type, status)` 组合索引。

Revision ID: 20261215_p8_summary_snapshot
Revises: 20261215_p71_review_self_eval
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_p8_summary_snapshot"
down_revision: str = "20261215_p71_review_self_eval"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("biz_perf_summary", schema=None) as batch_op:
        batch_op.add_column(sa.Column("contract_id", sa.Integer(), nullable=True, comment="合约ID（计算时点）"))
        batch_op.add_column(sa.Column("contract_uuid", sa.String(length=64), nullable=True, comment="合约UUID快照"))
        batch_op.add_column(sa.Column("score_review_id", sa.Integer(), nullable=True, comment="得分评审ID（计算时点）"))
        batch_op.add_column(
            sa.Column("presentation_score_id", sa.Integer(), nullable=True, comment="述职打分ID（计算时点）")
        )
        batch_op.add_column(
            sa.Column("evaluation_snapshot", sa.JSON(), nullable=True, comment="评价结果输出契约快照（P7 输出：评审/述职/指标明细）")
        )
        batch_op.add_column(sa.Column("snapshot_version", sa.Integer(), nullable=True, comment="最近一次冻结快照版本"))
        batch_op.add_column(
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True, comment="归档时间（归档后只读）")
        )
        batch_op.create_index("ix_biz_perf_summary_contract_id", ["contract_id"], unique=False)
        batch_op.create_index(
            "ix_biz_perf_summary_period_org", ["period_id", "org_type", "status"], unique=False
        )

    op.create_table(
        "biz_perf_summary_snapshot",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("period_id", sa.Integer(), nullable=False, comment="考核周期ID"),
        sa.Column("dept_id", sa.Integer(), nullable=False, comment="考核部门ID"),
        sa.Column("summary_id", sa.Integer(), nullable=True, comment="汇总行ID（汇总被清理后仍保留快照）"),
        sa.Column("version", sa.Integer(), nullable=False, comment="版本号（周期内从 1 递增）"),
        sa.Column("kind", sa.String(length=30), nullable=False, comment="快照类型（manual/coo_reviewed/ceo_reviewed/archived）"),
        sa.Column("status", sa.String(length=30), nullable=False, comment="快照时汇总状态"),
        sa.Column("snapshot", sa.JSON(), nullable=False, comment="完整冻结内容（汇总行+评价输入+规则+校验）"),
        sa.Column("checksum", sa.String(length=64), nullable=False, comment="规范化 JSON 的 SHA-256，校验快照完整性"),
        sa.Column("note", sa.Text(), nullable=True, comment="冻结说明"),
        sa.Column("operator_id", sa.Integer(), nullable=True, comment="操作人ID"),
        sa.Column("operator_name", sa.String(length=100), nullable=False, comment="操作人姓名快照"),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=False, comment="冻结时点"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(["period_id"], ["biz_period.id"], ondelete="CASCADE", onupdate="CASCADE"),
        sa.ForeignKeyConstraint(["dept_id"], ["sys_dept.id"], ondelete="CASCADE", onupdate="CASCADE"),
        sa.ForeignKeyConstraint(["summary_id"], ["biz_perf_summary.id"], ondelete="SET NULL", onupdate="CASCADE"),
        sa.ForeignKeyConstraint(["operator_id"], ["sys_user.id"], ondelete="SET NULL", onupdate="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("period_id", "dept_id", "version", name="uq_biz_perf_summary_snapshot_version"),
        comment="绩效汇总结果快照表",
    )
    op.create_index("ix_biz_perf_summary_snapshot_uuid", "biz_perf_summary_snapshot", ["uuid"], unique=True)
    op.create_index("ix_biz_perf_summary_snapshot_id", "biz_perf_summary_snapshot", ["id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_period_id", "biz_perf_summary_snapshot", ["period_id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_dept_id", "biz_perf_summary_snapshot", ["dept_id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_summary_id", "biz_perf_summary_snapshot", ["summary_id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_is_deleted", "biz_perf_summary_snapshot", ["is_deleted"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_created_time", "biz_perf_summary_snapshot", ["created_time"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_created_id", "biz_perf_summary_snapshot", ["created_id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_updated_id", "biz_perf_summary_snapshot", ["updated_id"], unique=False)
    op.create_index("ix_biz_perf_summary_snapshot_deleted_id", "biz_perf_summary_snapshot", ["deleted_id"], unique=False)
    op.create_index(
        "ix_biz_perf_summary_snapshot_status_deleted", "biz_perf_summary_snapshot", ["status", "is_deleted"], unique=False
    )
    op.create_index(
        "ix_biz_perf_summary_snapshot_created_deleted", "biz_perf_summary_snapshot", ["created_time", "is_deleted"], unique=False
    )
    op.create_index(
        "ix_biz_perf_summary_snapshot_period_version", "biz_perf_summary_snapshot", ["period_id", "version"], unique=False
    )
    op.create_index(
        "ix_biz_perf_summary_snapshot_dept", "biz_perf_summary_snapshot", ["dept_id", "period_id", "version"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_biz_perf_summary_snapshot_dept", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_period_version", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_created_deleted", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_status_deleted", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_deleted_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_updated_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_created_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_created_time", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_is_deleted", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_summary_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_dept_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_period_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_id", table_name="biz_perf_summary_snapshot")
    op.drop_index("ix_biz_perf_summary_snapshot_uuid", table_name="biz_perf_summary_snapshot")
    op.drop_table("biz_perf_summary_snapshot")

    with op.batch_alter_table("biz_perf_summary", schema=None) as batch_op:
        batch_op.drop_index("ix_biz_perf_summary_period_org")
        batch_op.drop_index("ix_biz_perf_summary_contract_id")
        batch_op.drop_column("archived_at")
        batch_op.drop_column("snapshot_version")
        batch_op.drop_column("evaluation_snapshot")
        batch_op.drop_column("presentation_score_id")
        batch_op.drop_column("score_review_id")
        batch_op.drop_column("contract_uuid")
        batch_op.drop_column("contract_id")
