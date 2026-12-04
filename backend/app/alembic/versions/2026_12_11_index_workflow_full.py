"""P3.4 指标四类审批闭环：责任部门、创建人、身份快照与请求指纹。

- 申请单补充申请责任部门、指标创建人、发起生效身份快照与请求内容指纹；
- 指标库补充申请责任部门（与取数源、推荐应用组织严格区分）；
- 回填存量申请/指标的责任部门与创建人；存量申请补当前周期用于数据范围，
  避免旧单据因缺周期而脱离部门授权不可见；
- 授予指标协同管理角色发起新增/变更/废弃/收录的权限。

存量在途申请没有公共流程实例时继续按旧三轮字段办结；本迁移不迁移状态，
也不改写审批历史与轮次字段。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261211_index_workflow_full"
down_revision = "20261210_index_workflow_merge"
branch_labels = None
depends_on = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "mysql").with_variant(sa.JSON(), "sqlite")

INDEX_COLLAB_PERMISSIONS = (
    "module_perf:index:add",
    "module_perf:index:edit",
    "module_perf:index:delete",
    "module_perf:index:submit",
)


def _grant(connection, code: str, permission: str) -> None:
    connection.execute(
        sa.text(
            """
            WITH RECURSIVE menus(id, parent_id) AS (
                SELECT id, parent_id FROM sys_menu WHERE permission = :permission AND status = 0 AND NOT is_deleted
                UNION
                SELECT m.id, m.parent_id FROM sys_menu m JOIN menus child ON m.id = child.parent_id
                WHERE m.status = 0 AND NOT m.is_deleted
            )
            INSERT INTO sys_role_menus (role_id, menu_id)
            SELECT r.id, m.id FROM menus m CROSS JOIN sys_role r
            WHERE r.code = :code AND r.status = 0 AND NOT r.is_deleted
            ON CONFLICT (role_id, menu_id) DO NOTHING
            """
        ),
        {"code": code, "permission": permission},
    )


def _dept_name(connection, dept_id) -> str | None:
    if dept_id is None:
        return None
    return connection.execute(
        sa.text("SELECT name FROM sys_dept WHERE id = :id AND NOT is_deleted"), {"id": int(dept_id)}
    ).scalar()


def _first_dept_id(connection, values) -> int | None:
    for value in values:
        try:
            dept_id = int(value) if value is not None else None
        except (TypeError, ValueError):
            continue
        if dept_id and _dept_name(connection, dept_id):
            return dept_id
    return None


def upgrade() -> None:
    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "period_id",
                sa.Integer(),
                sa.ForeignKey("biz_period.id", ondelete="SET NULL", onupdate="CASCADE", name="fk_biz_index_change_period"),
                nullable=True,
                comment="考核周期ID（发起时当前周期，用于数据范围）",
            )
        )
        batch_op.add_column(
            sa.Column(
                "responsible_dept_id",
                sa.Integer(),
                sa.ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE", name="fk_biz_index_change_responsible_dept"),
                nullable=True,
                comment="申请责任部门ID（审批责任部门，不等于取数源/推荐应用组织）",
            )
        )
        batch_op.add_column(
            sa.Column("responsible_dept_name", sa.String(length=200), nullable=True, comment="申请责任部门名称快照")
        )
        batch_op.add_column(
            sa.Column(
                "index_creator_id",
                sa.Integer(),
                sa.ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE", name="fk_biz_index_change_index_creator"),
                nullable=True,
                comment="指标创建人ID（候选收录保留原始创建人，区别于申请人）",
            )
        )
        batch_op.add_column(
            sa.Column("index_creator_name", sa.String(length=100), nullable=True, comment="指标创建人姓名快照")
        )
        batch_op.add_column(
            sa.Column("applicant_identity", _JSON, nullable=True, comment="发起时实际生效身份快照（身份类型/职责/部门/周期）")
        )
        batch_op.add_column(
            sa.Column("request_fingerprint", sa.String(length=64), nullable=True, comment="请求内容指纹（同一幂等键不可用于不同内容）")
        )
        batch_op.create_index(batch_op.f("ix_biz_index_change_period_id"), ["period_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_change_responsible_dept_id"), ["responsible_dept_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_index_change_index_creator_id"), ["index_creator_id"], unique=False)

    with op.batch_alter_table("biz_index_library", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "owner_dept_id",
                sa.Integer(),
                sa.ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE", name="fk_biz_index_library_owner_dept"),
                nullable=True,
                comment="申请责任部门ID（区分取数源与推荐应用组织）",
            )
        )
        batch_op.add_column(
            sa.Column("owner_dept_name", sa.String(length=200), nullable=True, comment="申请责任部门名称快照")
        )
        batch_op.create_index(batch_op.f("ix_biz_index_library_owner_dept_id"), ["owner_dept_id"], unique=False)

    connection = op.get_bind()
    current_period_id = connection.execute(
        sa.text(
            "SELECT id FROM biz_period WHERE is_current = true AND status = 0 AND NOT is_deleted ORDER BY id LIMIT 1"
        )
    ).scalar()
    if current_period_id is not None:
        connection.execute(
            sa.text("UPDATE biz_index_change SET period_id = :period_id WHERE period_id IS NULL"),
            {"period_id": current_period_id},
        )
    changes = connection.execute(
        sa.text(
            """
            SELECT id, after_data, applicant_id, applicant_name, is_pending_inclusion
            FROM biz_index_change ORDER BY id
            """
        )
    ).mappings().all()
    for row in changes:
        after = row["after_data"] if isinstance(row["after_data"], dict) else {}
        applicant_dept = connection.execute(
            sa.text("SELECT dept_id FROM sys_user WHERE id = :id"), {"id": row["applicant_id"]}
        ).scalar() if row["applicant_id"] else None
        responsible_dept_id = _first_dept_id(
            connection,
            (
                after.get("ownerDeptId"),
                applicant_dept,
            ),
        )
        creator_id = after.get("creatorId") or row["applicant_id"]
        creator_name = after.get("creatorName") or row["applicant_name"]
        connection.execute(
            sa.text(
                """
                UPDATE biz_index_change
                SET responsible_dept_id = :dept_id,
                    responsible_dept_name = :dept_name,
                    index_creator_id = :creator_id,
                    index_creator_name = :creator_name
                WHERE id = :id
                """
            ),
            {
                "dept_id": responsible_dept_id,
                "dept_name": _dept_name(connection, responsible_dept_id),
                "creator_id": creator_id,
                "creator_name": creator_name,
                "id": row["id"],
            },
        )

    # 指标库责任部门：优先来源申请，其次创建人当前部门（存量数据没有历史部门快照）。
    libraries = connection.execute(sa.text("SELECT id, source_change_id, creator_id FROM biz_index_library ORDER BY id")).mappings().all()
    for row in libraries:
        change_dept = None
        if row["source_change_id"]:
            change_dept = connection.execute(
                sa.text("SELECT responsible_dept_id FROM biz_index_change WHERE id = :id"),
                {"id": row["source_change_id"]},
            ).scalar()
        creator_dept = connection.execute(
            sa.text("SELECT dept_id FROM sys_user WHERE id = :id"), {"id": row["creator_id"]}
        ).scalar() if row["creator_id"] else None
        owner_dept_id = _first_dept_id(connection, (change_dept, creator_dept))
        connection.execute(
            sa.text(
                "UPDATE biz_index_library SET owner_dept_id = :dept_id, owner_dept_name = :dept_name WHERE id = :id"
            ),
            {"dept_id": owner_dept_id, "dept_name": _dept_name(connection, owner_dept_id), "id": row["id"]},
        )

    for permission in INDEX_COLLAB_PERMISSIONS:
        _grant(connection, "index_collab", permission)


def downgrade() -> None:
    connection = op.get_bind()
    for permission in INDEX_COLLAB_PERMISSIONS:
        connection.execute(
            sa.text(
                """
                DELETE FROM sys_role_menus
                WHERE role_id = (SELECT id FROM sys_role WHERE code = 'index_collab')
                  AND menu_id = (SELECT id FROM sys_menu WHERE permission = :permission AND NOT is_deleted LIMIT 1)
                """
            ),
            {"permission": permission},
        )

    with op.batch_alter_table("biz_index_library", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_index_library_owner_dept_id"))
        batch_op.drop_column("owner_dept_name")
        batch_op.drop_column("owner_dept_id")

    with op.batch_alter_table("biz_index_change", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_index_change_index_creator_id"))
        batch_op.drop_index(batch_op.f("ix_biz_index_change_responsible_dept_id"))
        batch_op.drop_index(batch_op.f("ix_biz_index_change_period_id"))
        batch_op.drop_column("period_id")
        batch_op.drop_column("request_fingerprint")
        batch_op.drop_column("applicant_identity")
        batch_op.drop_column("index_creator_name")
        batch_op.drop_column("index_creator_id")
        batch_op.drop_column("responsible_dept_name")
        batch_op.drop_column("responsible_dept_id")
