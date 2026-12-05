"""P6.1 运营管理基础建设：数据合集闭环字段与关联表

- `biz_data_demand` 补充 `data_source`（数据来源）与 `feedback*`（运营反馈）；
- 新增 `biz_data_demand_index` / `biz_data_demand_dept`，把支撑指标与涉及应用部门
  从纯 JSON 快照升级为可检索的稳定关联（JSON 快照继续保留，口径同
  `biz_index_library.depts` + `biz_index_library_dept`）；
- 数据合集列表补 `(period_id, status, is_deleted)` 组合索引；
- 修正数据提供人/辅助编辑者在填报段字段上的历史种子配置：旧行是 read，
  与「承接部门填报」业务口径及 `BASELINE_EDIT_ROLES` 基线冲突，导致负责人实际无法填报。

历史 JSON 中没有 `index_id` 的引用无法建立外键，保持只在 JSON 中展示，不伪造关联。

Revision ID: 20261214_p61_operation_core
Revises: 20261213_contract_opinions
Create Date: 2026-12-14
"""

import json

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_p61_operation_core"
down_revision: str = "20261213_contract_opinions"
branch_labels = None
depends_on = None

FILL_FIELDS = ("updateNotes", "dataAttachments", "dataLinks", "remark", "status")
FILL_ROLES = ("data_provider", "editor")


def _as_list(value) -> list:
    """JSONB 在 psycopg 下已是 list，SQLite 下是字符串；统一成 list。"""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return []
    return value if isinstance(value, list) else []


def upgrade() -> None:
    with op.batch_alter_table("biz_data_demand", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("data_source", sa.String(length=200), nullable=True, comment="数据来源（系统/台账/手工统计等）")
        )
        batch_op.add_column(sa.Column("feedback", sa.Text(), nullable=True, comment="运营反馈/退回说明"))
        batch_op.add_column(
            sa.Column("feedback_by_id", sa.Integer(), nullable=True, comment="反馈人ID")
        )
        batch_op.add_column(
            sa.Column("feedback_by_name", sa.String(length=100), nullable=True, comment="反馈人姓名快照")
        )
        batch_op.add_column(
            sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True, comment="反馈时间")
        )
        batch_op.create_foreign_key(
            "fk_biz_data_demand_feedback_by_id_sys_user",
            "sys_user",
            ["feedback_by_id"],
            ["id"],
            ondelete="SET NULL",
            onupdate="CASCADE",
        )
        batch_op.create_index(
            "ix_biz_data_demand_period_status", ["period_id", "status", "is_deleted"], unique=False
        )
        batch_op.alter_column(
            "supporting_indexes",
            existing_type=sa.JSON(),
            comment="支撑指标引用 [{index_id, index_uuid, index_name, index_code}]（指标库稳定引用）",
            existing_nullable=True,
        )

    op.create_table(
        "biz_data_demand_index",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("demand_id", sa.Integer(), nullable=False, comment="数据需求ID"),
        sa.Column("index_id", sa.Integer(), nullable=False, comment="指标库ID"),
        sa.Column("index_uuid", sa.String(length=64), nullable=True, comment="指标库UUID（稳定引用）"),
        sa.Column("index_name", sa.String(length=500), nullable=False, comment="指标名称快照"),
        sa.Column("index_code", sa.String(length=50), nullable=True, comment="指标编号快照"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(["demand_id"], ["biz_data_demand.id"], ondelete="CASCADE", onupdate="CASCADE"),
        sa.ForeignKeyConstraint(["index_id"], ["biz_index_library.id"], ondelete="RESTRICT", onupdate="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("demand_id", "index_id", name="uq_biz_data_demand_index"),
        comment="数据需求支撑指标关联表",
    )
    op.create_index("ix_biz_data_demand_index_uuid", "biz_data_demand_index", ["uuid"], unique=True)
    op.create_index("ix_biz_data_demand_index_id", "biz_data_demand_index", ["id"], unique=False)
    op.create_index("ix_biz_data_demand_index_demand_id", "biz_data_demand_index", ["demand_id"], unique=False)
    op.create_index("ix_biz_data_demand_index_index_id", "biz_data_demand_index", ["index_id"], unique=False)
    op.create_index("ix_biz_data_demand_index_index_uuid", "biz_data_demand_index", ["index_uuid"], unique=False)
    op.create_index("ix_biz_data_demand_index_is_deleted", "biz_data_demand_index", ["is_deleted"], unique=False)
    op.create_index("ix_biz_data_demand_index_created_id", "biz_data_demand_index", ["created_id"], unique=False)
    op.create_index("ix_biz_data_demand_index_updated_id", "biz_data_demand_index", ["updated_id"], unique=False)
    op.create_index("ix_biz_data_demand_index_deleted_id", "biz_data_demand_index", ["deleted_id"], unique=False)
    op.create_index("ix_biz_data_demand_index_created_time", "biz_data_demand_index", ["created_time"], unique=False)

    op.create_table(
        "biz_data_demand_dept",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("demand_id", sa.Integer(), nullable=False, comment="数据需求ID"),
        sa.Column("dept_id", sa.Integer(), nullable=False, comment="应用部门ID"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(["demand_id"], ["biz_data_demand.id"], ondelete="CASCADE", onupdate="CASCADE"),
        sa.ForeignKeyConstraint(["dept_id"], ["sys_dept.id"], ondelete="CASCADE", onupdate="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("demand_id", "dept_id", name="uq_biz_data_demand_dept"),
        comment="数据需求应用部门关联表",
    )
    op.create_index("ix_biz_data_demand_dept_uuid", "biz_data_demand_dept", ["uuid"], unique=True)
    op.create_index("ix_biz_data_demand_dept_id", "biz_data_demand_dept", ["id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_demand_id", "biz_data_demand_dept", ["demand_id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_dept_id", "biz_data_demand_dept", ["dept_id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_is_deleted", "biz_data_demand_dept", ["is_deleted"], unique=False)
    op.create_index("ix_biz_data_demand_dept_created_id", "biz_data_demand_dept", ["created_id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_updated_id", "biz_data_demand_dept", ["updated_id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_deleted_id", "biz_data_demand_dept", ["deleted_id"], unique=False)
    op.create_index("ix_biz_data_demand_dept_created_time", "biz_data_demand_dept", ["created_time"], unique=False)

    # 既有数据回填：只在能解析出稳定 ID 时建关联，解析不了就保留 JSON 快照
    bind = op.get_bind()
    demands = bind.execute(
        sa.text("SELECT id, supporting_indexes, applied_depts, is_deleted FROM biz_data_demand")
    ).mappings()
    index_rows = []
    dept_rows = []
    for demand in demands:
        for ref in _as_list(demand["supporting_indexes"]):
            if not isinstance(ref, dict):
                continue
            index_id = ref.get("index_id") or ref.get("id")
            if not index_id:
                continue
            index_rows.append(
                {
                    "demand_id": demand["id"],
                    "index_id": int(index_id),
                    "index_uuid": ref.get("index_uuid"),
                    "index_name": ref.get("index_name") or ref.get("name") or "",
                    "index_code": ref.get("index_code"),
                }
            )
        for dept in _as_list(demand["applied_depts"]):
            if isinstance(dept, dict) and dept.get("dept_id"):
                dept_rows.append({"demand_id": demand["id"], "dept_id": int(dept["dept_id"])})
    existing_index_ids = set(bind.execute(sa.text("SELECT id FROM biz_index_library")).scalars())
    existing_dept_ids = set(bind.execute(sa.text("SELECT id FROM sys_dept")).scalars())
    seen_index: set[tuple[int, int]] = set()
    seen_dept: set[tuple[int, int]] = set()
    for row in index_rows:
        key = (row["demand_id"], row["index_id"])
        if row["index_id"] not in existing_index_ids or key in seen_index:
            continue
        seen_index.add(key)
        bind.execute(
            sa.text(
                "INSERT INTO biz_data_demand_index "
                "(uuid, demand_id, index_id, index_uuid, index_name, index_code, is_deleted, created_time, updated_time) "
                "VALUES (:uuid, :demand_id, :index_id, :index_uuid, :index_name, :index_code, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {**row, "uuid": f"p61-index-{row['demand_id']}-{row['index_id']}"},
        )
    for row in dept_rows:
        key = (row["demand_id"], row["dept_id"])
        if row["dept_id"] not in existing_dept_ids or key in seen_dept:
            continue
        seen_dept.add(key)
        bind.execute(
            sa.text(
                "INSERT INTO biz_data_demand_dept "
                "(uuid, demand_id, dept_id, is_deleted, created_time, updated_time) "
                "VALUES (:uuid, :demand_id, :dept_id, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {**row, "uuid": f"p61-dept-{row['demand_id']}-{row['dept_id']}"},
        )

    # 修正历史种子配置：承接负责人/辅助编辑者必须能填报（与 BASELINE_EDIT_ROLES 对齐）
    placeholders = ", ".join(f":f{i}" for i in range(len(FILL_FIELDS)))
    role_placeholders = ", ".join(f":r{i}" for i in range(len(FILL_ROLES)))
    bind.execute(
        sa.text(
            f"UPDATE biz_field_permission SET permission_level = 'edit' "
            f"WHERE object_code = 'data_collection' AND target_type = 'role' "
            f"AND field_code IN ({placeholders}) AND target_value IN ({role_placeholders})"
        ),
        {**{f"f{i}": value for i, value in enumerate(FILL_FIELDS)},
         **{f"r{i}": value for i, value in enumerate(FILL_ROLES)}},
    )


def downgrade() -> None:
    bind = op.get_bind()
    placeholders = ", ".join(f":f{i}" for i in range(len(FILL_FIELDS)))
    role_placeholders = ", ".join(f":r{i}" for i in range(len(FILL_ROLES)))
    bind.execute(
        sa.text(
            f"UPDATE biz_field_permission SET permission_level = 'read' "
            f"WHERE object_code = 'data_collection' AND target_type = 'role' "
            f"AND field_code IN ({placeholders}) AND target_value IN ({role_placeholders})"
        ),
        {**{f"f{i}": value for i, value in enumerate(FILL_FIELDS)},
         **{f"r{i}": value for i, value in enumerate(FILL_ROLES)}},
    )

    op.drop_table("biz_data_demand_dept")
    op.drop_table("biz_data_demand_index")
    with op.batch_alter_table("biz_data_demand", schema=None) as batch_op:
        batch_op.alter_column(
            "supporting_indexes",
            existing_type=sa.JSON(),
            comment="支撑指标引用（id/name 列表）",
            existing_nullable=True,
        )
        batch_op.drop_index("ix_biz_data_demand_period_status")
        batch_op.drop_constraint("fk_biz_data_demand_feedback_by_id_sys_user", type_="foreignkey")
        batch_op.drop_column("feedback_at")
        batch_op.drop_column("feedback_by_name")
        batch_op.drop_column("feedback_by_id")
        batch_op.drop_column("feedback")
        batch_op.drop_column("data_source")
