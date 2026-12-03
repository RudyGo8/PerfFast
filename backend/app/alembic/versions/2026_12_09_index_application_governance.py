"""指标申请与待确认指标库治理（P3.3）。

- 申请单补充单据号、名称归一值、幂等键、提交次数、完整操作历史与发起身份快照；
- 指标库补充名称归一值与来源申请ID，按申请ID幂等落地；
- 版本记录 `change_id` 唯一，同一申请只能生成一行版本；
- 回填存量申请的单据号/名称归一值/操作历史，清理历史重复落地产生的重复 change_id。

本迁移接在 P3.2 的 `20261208_index_version_lifecycle` 之后；与 P2 工作流迁移仍为
并行 heads，集成分支合并时按约定统一对齐。
"""

import unicodedata
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261209_index_app_governance"
down_revision = "20261208_index_version_lifecycle"
branch_labels = None
depends_on = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite")
_CHANGE_NO_PREFIX = "IC"
_CHANGE_NO_WIDTH = 6


def _normalize_name(value) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).strip().lower()
    return "".join(ch for ch in text if not ch.isspace() and not unicodedata.category(ch).startswith(("P", "S")))


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _legacy_history(row) -> list[dict]:
    """按现有审批字段还原存量申请的操作历史（创建 + 各轮通过/驳回）。"""
    entries: list[dict] = []
    submitted_at = row["applied_at"] or row["created_time"]
    entries.append(
        {
            "action": "submit" if not row["is_pending_inclusion"] or row["status"] != "pending" else "create",
            "fromStatus": None,
            "status": "pending_ops" if not row["is_pending_inclusion"] or row["status"] != "pending" else "pending",
            "round": 1,
            "operatorId": row["applicant_id"],
            "operatorName": row["applicant_name"],
            "reason": None,
            "detail": None,
            "at": _iso(submitted_at),
        }
    )
    for index, prefix in enumerate(("ops", "emt", "coo"), start=1):
        approver_id = row[f"{prefix}_approver_id"]
        approver_name = row[f"{prefix}_approver_name"]
        approved_at = row[f"{prefix}_approved_at"]
        reject_reason = row[f"{prefix}_reject_reason"]
        if approved_at is not None:
            entries.append(
                {
                    "action": "approve",
                    "fromStatus": None,
                    "status": "pending_emt" if index == 1 else "pending_coo" if index == 2 else "approved",
                    "round": index,
                    "operatorId": approver_id,
                    "operatorName": approver_name,
                    "reason": None,
                    "detail": None,
                    "at": _iso(approved_at),
                }
            )
        if reject_reason:
            entries.append(
                {
                    "action": "reject",
                    "fromStatus": None,
                    "status": "rejected",
                    "round": index,
                    "operatorId": approver_id,
                    "operatorName": approver_name,
                    "reason": reject_reason,
                    "detail": None,
                    "at": _iso(approved_at) or _iso(submitted_at),
                }
            )
    return sorted(entries, key=lambda item: item["at"] or "")


def _upsert_sequence(connection, prefix: str, current_value: int) -> None:
    existing = connection.execute(
        sa.text("SELECT id, current_value FROM biz_index_code_seq WHERE prefix = :prefix"),
        {"prefix": prefix},
    ).first()
    if existing is None:
        connection.execute(
            sa.text(
                """
                INSERT INTO biz_index_code_seq
                    (uuid, is_deleted, created_time, updated_time, deleted_time, prefix, current_value)
                VALUES (:uuid, :is_deleted, :now, :now, NULL, :prefix, :value)
                """
            ),
            {"uuid": uuid4().hex, "is_deleted": False, "now": datetime.now(UTC), "prefix": prefix, "value": current_value},
        )
    elif int(existing[1] or 0) < current_value:
        connection.execute(
            sa.text("UPDATE biz_index_code_seq SET current_value = :value WHERE id = :id"),
            {"value": current_value, "id": existing[0]},
        )


def upgrade() -> None:
    with op.batch_alter_table("biz_index_library", schema=None) as batch_op:
        batch_op.add_column(sa.Column("name_norm", sa.String(length=500), nullable=True, comment="名称归一值（查重用）"))
        batch_op.add_column(sa.Column("source_change_id", sa.Integer(), nullable=True, comment="来源审批单ID（按申请幂等落地）"))

    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.add_column(sa.Column("change_no", sa.String(length=32), nullable=True, comment="申请编号（提交时按全局流水分配）"))
        batch_op.add_column(sa.Column("name_norm", sa.String(length=500), nullable=True, comment="指标名称归一值（查重用）"))
        batch_op.add_column(sa.Column("request_id", sa.String(length=64), nullable=True, comment="客户端幂等键（同一申请人重复提交返回原申请）"))
        batch_op.add_column(sa.Column("submit_count", sa.Integer(), nullable=False, server_default="1", comment="提交次数（驳回后重新提交递增）"))
        batch_op.add_column(sa.Column("approval_history", _JSON, nullable=True, comment="完整操作/审批历史（每次提交、通过、驳回）"))
        batch_op.add_column(sa.Column("applicant_dept_name", sa.String(length=200), nullable=True, comment="申请人部门快照"))
        batch_op.add_column(sa.Column("applicant_role_names", _JSON, nullable=True, comment="申请人发起时的业务角色快照"))
        batch_op.add_column(sa.Column("duplicate_confirmed", sa.Boolean(), nullable=False, server_default=sa.false(), comment="同名指标是否已明确确认继续新增"))
        batch_op.add_column(sa.Column("duplicate_matches", _JSON, nullable=True, comment="确认继续新增时的同名指标快照"))

    connection = op.get_bind()

    # 名称归一值回填
    library_table = sa.table(
        "biz_index_library",
        sa.column("id", sa.Integer),
        sa.column("name", sa.String),
        sa.column("name_norm", sa.String),
    )
    for row in connection.execute(sa.text("SELECT id, name FROM biz_index_library")).mappings():
        connection.execute(library_table.update().where(library_table.c.id == row["id"]).values(name_norm=_normalize_name(row["name"])))

    change_table = sa.table(
        "biz_index_change",
        sa.column("id", sa.Integer),
        sa.column("change_no", sa.String),
        sa.column("index_name", sa.String),
        sa.column("after_data", _JSON),
        sa.column("name_norm", sa.String),
        sa.column("submit_count", sa.Integer),
        sa.column("approval_history", _JSON),
        sa.column("applicant_dept_name", sa.String),
        sa.column("is_pending_inclusion", sa.Boolean),
        sa.column("status", sa.String),
        sa.column("applied_at", sa.DateTime(timezone=True)),
        sa.column("created_time", sa.DateTime(timezone=True)),
        sa.column("applicant_id", sa.Integer),
        sa.column("applicant_name", sa.String),
    )
    rows = connection.execute(
        sa.text(
            """
            SELECT id, index_name, after_data, is_pending_inclusion, status, applied_at, created_time,
                   applicant_id, applicant_name,
                   ops_approver_id, ops_approver_name, ops_approved_at, ops_reject_reason,
                   emt_approver_id, emt_approver_name, emt_approved_at, emt_reject_reason,
                   coo_approver_id, coo_approver_name, coo_approved_at, coo_reject_reason
            FROM biz_index_change
            ORDER BY id
            """
        )
    ).mappings().all()
    for sequence, row in enumerate(rows, start=1):
        after = row["after_data"] if isinstance(row["after_data"], dict) else {}
        name = row["index_name"] or after.get("name")
        connection.execute(
            change_table.update()
            .where(change_table.c.id == row["id"])
            .values(
                change_no=f"{_CHANGE_NO_PREFIX}{sequence:0{_CHANGE_NO_WIDTH}d}",
                name_norm=_normalize_name(name),
                # 候选创建不算提交；已提交过的申请至少 1 次
                submit_count=0 if row["is_pending_inclusion"] and row["status"] == "pending" and row["applied_at"] is None else 1,
                approval_history=_legacy_history(row),
            )
        )
    if rows:
        _upsert_sequence(connection, _CHANGE_NO_PREFIX, len(rows))

    # 发起身份：存量申请尽量从用户当前部门回填（角色历史无法还原，保持为空）
    connection.execute(
        sa.text(
            """
            UPDATE biz_index_change
            SET applicant_dept_name = (
                SELECT d.name
                FROM sys_user u
                JOIN sys_dept d ON d.id = u.dept_id
                WHERE u.id = biz_index_change.applicant_id
            )
            WHERE applicant_dept_name IS NULL AND applicant_id IS NOT NULL
            """
        )
    )

    # 历史重复落地可能让同一 change_id 出现在多行版本：保留最早一行，其余置空后再建唯一约束
    connection.execute(
        sa.text(
            """
            UPDATE biz_index_library_version
            SET change_id = NULL
            WHERE change_id IS NOT NULL
              AND id NOT IN (
                  SELECT keep_id FROM (
                      SELECT MIN(id) AS keep_id
                      FROM biz_index_library_version
                      WHERE change_id IS NOT NULL
                      GROUP BY change_id
                  ) AS keepers
              )
            """
        )
    )
    connection.execute(
        sa.text(
            """
            UPDATE biz_index_library
            SET source_change_id = (
                SELECT v.change_id
                FROM biz_index_library_version v
                WHERE v.index_id = biz_index_library.id
                  AND v.change_type = 'create'
                  AND v.change_id IS NOT NULL
                ORDER BY v.version
                LIMIT 1
            )
            WHERE source_change_id IS NULL
            """
        )
    )

    with op.batch_alter_table("biz_index_library", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_biz_index_library_name_norm"), ["name_norm"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_library_source_change_id"), ["source_change_id"], unique=True)

    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.alter_column("change_no", existing_type=sa.String(length=32), nullable=False)
        batch_op.alter_column("submit_count", existing_type=sa.Integer(), server_default=None, nullable=False)
        batch_op.alter_column("duplicate_confirmed", existing_type=sa.Boolean(), server_default=None, nullable=False)
        batch_op.create_index(batch_op.f("ix_biz_index_change_change_no"), ["change_no"], unique=True)
        batch_op.create_index(batch_op.f("ix_biz_index_change_name_norm"), ["name_norm"], unique=False)
        batch_op.create_unique_constraint(
            "uq_biz_index_change_applicant_request",
            ["applicant_id", "request_id"],
        )

    with op.batch_alter_table("biz_index_library_version", schema=None) as batch_op:
        batch_op.create_unique_constraint("uq_biz_index_library_version_change_id", ["change_id"])


def downgrade() -> None:
    with op.batch_alter_table("biz_index_library_version", schema=None) as batch_op:
        batch_op.drop_constraint("uq_biz_index_library_version_change_id", type_="unique")

    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.drop_constraint("uq_biz_index_change_applicant_request", type_="unique")
        batch_op.drop_index(batch_op.f("ix_biz_index_change_name_norm"))
        batch_op.drop_index(batch_op.f("ix_biz_index_change_change_no"))
        batch_op.drop_column("duplicate_matches")
        batch_op.drop_column("duplicate_confirmed")
        batch_op.drop_column("applicant_role_names")
        batch_op.drop_column("applicant_dept_name")
        batch_op.drop_column("approval_history")
        batch_op.drop_column("submit_count")
        batch_op.drop_column("request_id")
        batch_op.drop_column("name_norm")
        batch_op.drop_column("change_no")

    with op.batch_alter_table("biz_index_library", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_index_library_source_change_id"))
        batch_op.drop_index(batch_op.f("ix_biz_index_library_name_norm"))
        batch_op.drop_column("source_change_id")
        batch_op.drop_column("name_norm")
