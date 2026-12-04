"""指标版本与生命周期治理（P3.2）。

- 版本表补充操作人、变更原因、上一版本快照与差异；
- 变更申请记录基准版本，落地前据此防止旧申请覆盖新版本；
- 为缺少版本记录的存量指标回填一条当前版本快照（存量指标均为 V1）。

本迁移接在 P3.1 的 `20261207_index_master_data` 之后；与 P2 工作流迁移仍为
并行 heads，集成分支合并时按约定统一对齐。
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261208_index_version_lifecycle"
down_revision = "20261207_index_master_data"
branch_labels = None
depends_on = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite")
_BACKFILL_REASON = "存量指标版本回填"
_LEGACY_TYPES = {"团队管理与个人成长指标": "团队管理指标"}


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _as_datetime(value) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def upgrade() -> None:
    with op.batch_alter_table("biz_index_library_version", schema=None) as batch_op:
        batch_op.add_column(sa.Column("before_snapshot", _JSON, nullable=True, comment="上一版本快照（V1 为空）"))
        batch_op.add_column(sa.Column("diff", _JSON, nullable=True, comment="变更差异（新增/修改/删除字段）"))
        batch_op.add_column(sa.Column("change_reason", sa.Text(), nullable=True, comment="变更原因"))
        batch_op.add_column(sa.Column("operator_id", sa.Integer(), nullable=True, comment="落地操作人ID（审批通过人）"))
        batch_op.add_column(sa.Column("operator_name", sa.String(length=100), nullable=True, comment="落地操作人姓名快照"))
        batch_op.create_foreign_key(
            op.f("fk_biz_index_library_version_operator_id_sys_user"),
            "sys_user",
            ["operator_id"],
            ["id"],
            ondelete="SET NULL",
            onupdate="CASCADE",
        )
        batch_op.create_index(batch_op.f("ix_biz_index_library_version_operator_id"), ["operator_id"], unique=False)
    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.add_column(sa.Column("base_version", sa.Integer(), nullable=True, comment="申请基准版本（更新/废弃时记录指标当前版本）"))

    # 存量指标补 V1：快照按当前字段还原，并带上部门关联与取数源名称
    connection = op.get_bind()
    now = datetime.now(UTC)
    indexes = connection.execute(
        sa.text(
            """
            SELECT i.id, i.uuid, i.version, i.name, i.code, i.index_type, i.attribute, i.category, i.depts,
                   i.depts_truncated, i.source_dept_id, d.name AS source_dept_name, i.definition,
                   i.target_ref, i.history, i.status, i.effective_at, i.expired_at, i.creator_id,
                   i.creator_name, i.sort_order, i.created_time
            FROM biz_index_library i
            LEFT JOIN sys_dept d ON d.id = i.source_dept_id
            WHERE NOT i.is_deleted
              AND NOT EXISTS (SELECT 1 FROM biz_index_library_version v WHERE v.index_id = i.id)
            ORDER BY i.id
            """
        )
    ).mappings().all()
    version_table = sa.table(
        "biz_index_library_version",
        sa.column("uuid", sa.String),
        sa.column("is_deleted", sa.Boolean),
        sa.column("created_time", sa.DateTime(timezone=True)),
        sa.column("updated_time", sa.DateTime(timezone=True)),
        sa.column("deleted_time", sa.DateTime(timezone=True)),
        sa.column("index_id", sa.Integer),
        sa.column("version", sa.Integer),
        sa.column("change_id", sa.Integer),
        sa.column("change_type", sa.String),
        sa.column("snapshot", _JSON),
        sa.column("before_snapshot", _JSON),
        sa.column("diff", _JSON),
        sa.column("change_reason", sa.Text),
        sa.column("operator_id", sa.Integer),
        sa.column("operator_name", sa.String),
        sa.column("effective_from", sa.DateTime(timezone=True)),
    )
    rows = []
    for row in indexes:
        dept_pairs = connection.execute(
            sa.text(
                """
                SELECT d.id, d.name
                FROM biz_index_library_dept ld
                JOIN sys_dept d ON d.id = ld.dept_id
                WHERE ld.index_id = :index_id
                ORDER BY d.id
                """
            ),
            {"index_id": row["id"]},
        ).all()
        index_type = str(row["index_type"] or "")
        snapshot = {
            "uuid": row["uuid"],
            "name": row["name"],
            "code": row["code"],
            "indexType": _LEGACY_TYPES.get(index_type, index_type),
            "attribute": row["attribute"],
            "category": row["category"],
            "depts": row["depts"],
            "deptsTruncated": row["depts_truncated"],
            "deptIds": [dept_id for dept_id, _ in dept_pairs],
            "deptNames": [name for _, name in dept_pairs],
            "dataSourceId": row["source_dept_id"],
            "dataSourceName": row["source_dept_name"],
            "definition": row["definition"],
            "targetRef": row["target_ref"],
            "history": row["history"],
            "status": row["status"],
            "version": max(int(row["version"] or 1), 1),
            "effectiveAt": _iso(row["effective_at"]),
            "expiredAt": _iso(row["expired_at"]),
            "creatorId": row["creator_id"],
            "creatorName": row["creator_name"],
            "sortOrder": row["sort_order"],
            "capturedAt": now.isoformat(),
        }
        rows.append(
            {
                "uuid": str(uuid4()),
                "is_deleted": False,
                "created_time": now,
                "updated_time": now,
                "deleted_time": None,
                "index_id": row["id"],
                "version": snapshot["version"],
                "change_id": None,
                "change_type": "create",
                "snapshot": snapshot,
                "before_snapshot": None,
                "diff": None,
                "change_reason": _BACKFILL_REASON,
                "operator_id": row["creator_id"],
                "operator_name": row["creator_name"] or "系统回填",
                "effective_from": _as_datetime(row["effective_at"]) or _as_datetime(row["created_time"]) or now,
            }
        )
    if rows:
        op.bulk_insert(version_table, rows)


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM biz_index_library_version WHERE change_id IS NULL AND change_reason = :reason").bindparams(
            reason=_BACKFILL_REASON
        )
    )
    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.drop_column("base_version")
    with op.batch_alter_table("biz_index_library_version", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_index_library_version_operator_id"))
        batch_op.drop_constraint(op.f("fk_biz_index_library_version_operator_id_sys_user"), type_="foreignkey")
        batch_op.drop_column("operator_name")
        batch_op.drop_column("operator_id")
        batch_op.drop_column("change_reason")
        batch_op.drop_column("diff")
        batch_op.drop_column("before_snapshot")
