"""用户飞书稳定身份字段与人员同步批次表。

Revision ID: 20261223_user_feishu_sync
Revises: c4473d164fb5
Create Date: 2026-12-23 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261223_user_feishu_sync"
down_revision: str | None = "c4473d164fb5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("sys_user", schema=None) as batch_op:
        batch_op.add_column(sa.Column("feishu_tenant_key", sa.String(length=64), nullable=True, comment="飞书租户标识（tenant_key）"))
        batch_op.add_column(sa.Column("feishu_user_id", sa.String(length=64), nullable=True, comment="飞书租户级用户标识（user_id）"))
        batch_op.add_column(
            sa.Column(
                "employment_status",
                sa.String(length=16),
                server_default="active",
                nullable=False,
                comment="在职状态（active:在职 resigned:离职）",
            )
        )
        batch_op.add_column(sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True, comment="最近一次主数据变更同步时间"))
        batch_op.alter_column(
            "feishu_open_id",
            existing_type=sa.String(length=64),
            existing_nullable=True,
            comment="当前飞书应用 Open ID 缓存",
        )
        batch_op.create_unique_constraint("uq_sys_user_feishu_identity", ["feishu_tenant_key", "feishu_user_id"])

    op.create_table(
        "sys_user_sync_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("task_no", sa.String(length=64), nullable=False, comment="任务编号"),
        sa.Column("trigger", sa.String(length=16), nullable=False, comment="触发方式（manual/scheduler/cli）"),
        sa.Column("mode", sa.String(length=16), nullable=False, comment="同步模式（full/incremental/single/batch）"),
        sa.Column("status", sa.String(length=16), nullable=False, comment="执行状态（running/success/failed/blocked）"),
        sa.Column("dry_run", sa.Boolean(), nullable=False, comment="是否仅预演"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, comment="开始时间"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True, comment="结束时间"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, comment="执行耗时（毫秒）"),
        sa.Column("scanned_count", sa.Integer(), nullable=False, comment="扫描人数"),
        sa.Column("created_count", sa.Integer(), nullable=False, comment="新增人数"),
        sa.Column("updated_count", sa.Integer(), nullable=False, comment="更新人数"),
        sa.Column("unchanged_count", sa.Integer(), nullable=False, comment="未变化人数"),
        sa.Column("deactivated_count", sa.Integer(), nullable=False, comment="停用（离职）人数"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, comment="跳过人数"),
        sa.Column("conflict_count", sa.Integer(), nullable=False, comment="冲突人数"),
        sa.Column("failed_count", sa.Integer(), nullable=False, comment="失败人数"),
        sa.Column("error", sa.Text(), nullable=True, comment="异常/阻断原因（不含敏感信息）"),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite"),
            nullable=True,
            comment="跳过/冲突/复核明细",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_user_sync_log")),
        comment="人员主数据同步批次表",
    )
    op.create_index(op.f("ix_sys_user_sync_log_id"), "sys_user_sync_log", ["id"], unique=False)
    op.create_index(op.f("ix_sys_user_sync_log_uuid"), "sys_user_sync_log", ["uuid"], unique=True)
    op.create_index(op.f("ix_sys_user_sync_log_is_deleted"), "sys_user_sync_log", ["is_deleted"], unique=False)
    op.create_index(op.f("ix_sys_user_sync_log_created_time"), "sys_user_sync_log", ["created_time"], unique=False)
    op.create_index(op.f("ix_sys_user_sync_log_task_no"), "sys_user_sync_log", ["task_no"], unique=True)
    op.create_index(op.f("ix_sys_user_sync_log_status"), "sys_user_sync_log", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_sys_user_sync_log_status"), table_name="sys_user_sync_log")
    op.drop_index(op.f("ix_sys_user_sync_log_task_no"), table_name="sys_user_sync_log")
    op.drop_index(op.f("ix_sys_user_sync_log_created_time"), table_name="sys_user_sync_log")
    op.drop_index(op.f("ix_sys_user_sync_log_is_deleted"), table_name="sys_user_sync_log")
    op.drop_index(op.f("ix_sys_user_sync_log_uuid"), table_name="sys_user_sync_log")
    op.drop_index(op.f("ix_sys_user_sync_log_id"), table_name="sys_user_sync_log")
    op.drop_table("sys_user_sync_log")

    with op.batch_alter_table("sys_user", schema=None) as batch_op:
        batch_op.drop_constraint("uq_sys_user_feishu_identity", type_="unique")
        batch_op.alter_column(
            "feishu_open_id",
            existing_type=sa.String(length=64),
            existing_nullable=True,
            comment="管理员核验的飞书 Open ID",
        )
        batch_op.drop_column("last_sync_at")
        batch_op.drop_column("employment_status")
        batch_op.drop_column("feishu_user_id")
        batch_op.drop_column("feishu_tenant_key")
