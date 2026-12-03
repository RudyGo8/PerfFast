"""建立指标编号流水表并按存量编号回填（P3.1 指标主数据治理）。

编号在提交申请时分配，流水只增不减；迁移把现有指标编号（含已停用/逻辑删除）
按类型前缀回填到流水表，保证新编号不撞历史编号，废弃编号不复用。

本迁移只挂在已提交的 `5831f90ec0d7`（P2.1 工作流协议）之后；P2 还在该节点上
继续追加迁移，集成分支合并时需对齐 heads（`alembic merge`）后再升级。
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261207_index_master_data"
down_revision = "5831f90ec0d7"
branch_labels = None
depends_on = None

_PREFIXES = ("S", "F", "B", "T", "X")


def upgrade() -> None:
    op.create_table(
        "biz_index_code_seq",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("prefix", sa.String(length=2), nullable=False, comment="编号前缀（S/F/B/T/X）"),
        sa.Column("current_value", sa.Integer(), nullable=False, comment="已分配的最大流水号"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_index_code_seq")),
        sa.UniqueConstraint("prefix", name="uq_biz_index_code_seq_prefix"),
        comment="指标编号流水表",
    )
    with op.batch_alter_table("biz_index_code_seq", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_biz_index_code_seq_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_code_seq_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_code_seq_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_code_seq_uuid"), ["uuid"], unique=True)

    # 回填只认「前缀 + 数字」的存量编号；其它历史格式不猜测。
    # 已逻辑删除的指标也计入，保证废弃编号不复用。
    connection = op.get_bind()
    used = dict.fromkeys(_PREFIXES, 0)
    codes = connection.execute(sa.text("SELECT code FROM biz_index_library WHERE code IS NOT NULL")).scalars()
    for code in codes:
        text = str(code).strip().upper()
        if len(text) < 2 or text[0] not in used or not text[1:].isdigit():
            continue
        used[text[0]] = max(used[text[0]], int(text[1:]))

    now = datetime.now(UTC)
    op.bulk_insert(
        sa.table(
            "biz_index_code_seq",
            sa.column("uuid", sa.String),
            sa.column("is_deleted", sa.Boolean),
            sa.column("created_time", sa.DateTime(timezone=True)),
            sa.column("updated_time", sa.DateTime(timezone=True)),
            sa.column("deleted_time", sa.DateTime(timezone=True)),
            sa.column("prefix", sa.String),
            sa.column("current_value", sa.Integer),
        ),
        [
            {
                "uuid": str(uuid4()),
                "is_deleted": False,
                "created_time": now,
                "updated_time": now,
                "deleted_time": None,
                "prefix": prefix,
                "current_value": value,
            }
            for prefix, value in used.items()
        ],
    )


def downgrade() -> None:
    with op.batch_alter_table("biz_index_code_seq", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_index_code_seq_uuid"))
        batch_op.drop_index(batch_op.f("ix_biz_index_code_seq_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_biz_index_code_seq_id"))
        batch_op.drop_index(batch_op.f("ix_biz_index_code_seq_created_time"))
    op.drop_table("biz_index_code_seq")
